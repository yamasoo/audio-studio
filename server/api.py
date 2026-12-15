# -*- coding: utf-8 -*-
"""Audio Studio FastAPI REST 路由與背景任務調度。"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fekit.jobs import Job, JobError, JobRunner

from studio import basalt, comfy, config, project, prompts, providers, references, styles, theory

router = APIRouter(prefix="/api")
runner = JobRunner()

MAX_UPLOAD_AUDIO_BYTES = 50 * 1024 * 1024  # 50 MB
MAX_UPLOAD_CSV_BYTES = 20 * 1024 * 1024    # 20 MB


async def _read_limited_body(request: Request, max_bytes: int, label: str = "檔案") -> bytes:
    """E13 修正：先檢查 Content-Length，再透過 request.stream() 分段讀取，超過上限立即拒絕不爆記憶體。"""
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > max_bytes:
        raise HTTPException(413, f"{label}超過 {max_bytes // (1024 * 1024)} MB 上限。")
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(413, f"{label}超過 {max_bytes // (1024 * 1024)} MB 上限。")
        chunks.append(chunk)
    return b"".join(chunks)

STAGE_LABELS = [
    ["plan", "音樂總監提案"],
    ["lyrics", "詞曲寫作"],
    ["abc", "ABC 旋律骨架"],
    ["audit", "防雷體檢"],
    ["revise", "說人話微調"],
]


# ---------------------------------------------------------------------------
# 系統、設定、Basalt、ComfyUI
# ---------------------------------------------------------------------------
@router.get("/config")
def api_get_config():
    cfg = config.load()
    lib_path = Path(cfg.get("library") or "")
    return {
        "config": cfg,
        "library_exists": lib_path.is_dir(),
        "key_status": config.key_status(cfg),
        "stage_labels": STAGE_LABELS,
        "feedback_presets": prompts.FEEDBACK_PRESETS,
        "feedback_groups": prompts.FEEDBACK_GROUPS,
        "cover_style_presets": prompts.COVER_STYLE_PRESETS,
        "suite": {
            "suite_url": os.environ.get("SUITE_URL", "").rstrip("/"),
            "ns_url": os.environ.get("NS_URL", "").rstrip("/"),
            "ms_url": os.environ.get("MS_URL", "").rstrip("/"),
            "cs_url": os.environ.get("CS_URL", "").rstrip("/"),
            "t2vn_url": os.environ.get("T2VN_URL", "").rstrip("/"),
        },
    }


@router.put("/config")
def api_save_config(body: dict[str, Any]):
    try:
        cleaned = config.sanitize_config_update(body)
        saved = config.save(cleaned)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True, "config": saved, "key_status": config.key_status(saved)}


@router.post("/providers/test")
def api_test_provider(body: dict[str, Any]):
    pid = str(body.get("provider_id") or "")
    try:
        return providers.test_provider(pid)
    except Exception as e:
        raise HTTPException(400, str(e))


@router.post("/keys")
def api_set_key(body: dict[str, Any]):
    pid = str(body.get("provider_id") or "").strip()
    key = str(body.get("key") or "")
    if not pid:
        raise HTTPException(400, "缺少 provider_id")
    if not config.set_keyring_key(pid, key):
        raise HTTPException(400, "目前環境不支援系統 Keyring，請改用環境變數設定。")
    return {"ok": True, "key_status": config.key_status(config.load())}


@router.get("/basalt/status")
def api_basalt_status():
    return basalt.status()


@router.post("/basalt/start")
def api_basalt_start(body: dict[str, Any]):
    pid = str(body.get("provider_id") or "basalt_qwen4")
    try:
        return basalt.start(pid)
    except Exception as e:
        raise HTTPException(400, str(e))


@router.post("/basalt/stop")
def api_basalt_stop():
    return basalt.stop()


@router.post("/comfy/check")
def api_comfy_check(body: dict[str, Any] | None = None):
    cfg = config.load()
    url = (body or {}).get("url") or (cfg.get("comfy") or {}).get("url") or "http://127.0.0.1:8188"
    try:
        safe_url = config.validate_provider_url(str(url))
        return comfy.check_connection(safe_url)
    except Exception as e:
        raise HTTPException(400, str(e))


@router.post("/comfy/free")
def api_comfy_free(body: dict[str, Any] | None = None):
    cfg = config.load()
    url = (body or {}).get("url") or (cfg.get("comfy") or {}).get("url") or "http://127.0.0.1:8188"
    try:
        safe_url = config.validate_provider_url(str(url))
        return comfy.free_memory(safe_url)
    except Exception as e:
        raise HTTPException(400, str(e))


@router.get("/comfy/status")
def api_comfy_status():
    cfg = config.load()
    return comfy.comfy_status(cfg.get("comfy") or {})


@router.post("/comfy/start")
def api_comfy_start():
    cfg = config.load()
    try:
        if (cfg.get("basalt") or {}).get("auto_stop_on_comfy_render", True):
            if basalt.status(cfg).get("running_ours"):
                basalt.stop()
        return comfy.ensure_started(cfg.get("comfy") or {})
    except Exception as e:
        raise HTTPException(400, str(e))


@router.post("/comfy/stop")
def api_comfy_stop():
    return comfy.stop_comfy()


# ---------------------------------------------------------------------------
# 風格積木卡庫（Style Cards）＋ 抽卡引擎 ＋ 參考曲資料庫（Reference DB）
# ---------------------------------------------------------------------------
@router.get("/styles")
def api_get_styles():
    data = styles.load_styles()
    cats: list[str] = []
    for c in data.get("cards") or []:
        cat = c.get("category") or "其他"
        if cat not in cats:
            cats.append(cat)
    return {"cards": data.get("cards") or [], "moods": data.get("moods") or [], "categories": cats}


@router.post("/styles")
def api_add_style(body: dict[str, Any]):
    card = styles.add_custom_card(body)
    return {"card": card}


@router.delete("/styles/{card_id}")
def api_delete_style(card_id: str):
    return {"ok": styles.delete_card(card_id)}


@router.post("/styles/gacha")
def api_roll_gacha(body: dict[str, Any] | None = None):
    body = body or {}
    mode = str(body.get("mode") or "mashup")
    locked = body.get("locked_ids") or []
    cat = str(body.get("category") or "")
    return styles.roll_gacha(mode=mode, locked_ids=locked, category=cat)


@router.post("/styles/reimport")
def api_reimport_styles():
    # E1 修正：備份舊檔並完整保留使用者自訂風格卡
    data = styles.reimport_preserving_custom()
    return {"ok": True, "count": len(data.get("cards") or []), "moods": len(data.get("moods") or [])}


@router.get("/ref-packs")
def api_list_ref_packs():
    return {"packs": references.list_packs()}


@router.post("/ref-packs/{pack_id}/toggle")
def api_toggle_ref_pack(pack_id: str, body: dict[str, Any]):
    try:
        return references.toggle_pack(pack_id, bool(body.get("enabled", True)))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))


@router.delete("/ref-packs/{pack_id}")
def api_delete_ref_pack(pack_id: str):
    if not references.delete_pack(pack_id):
        raise HTTPException(400, "無法刪除內建曲庫包或找不到該包")
    return {"ok": True}


def _job_scan_folder(job: Job, folder_path: str, pack_name: str, max_files: int) -> dict[str, Any]:
    job.set(phase="scanning", note=f"正在掃描資料夾音檔：{folder_path}")

    def _on_prog(done: int, total: int, fname: str):
        job.checkpoint()
        job.set(progress=(done, total), note=f"分析中 ({done}/{total})：{fname}")

    try:
        pack = references.scan_folder_to_pack(folder_path, pack_name=pack_name, max_files=max_files, on_progress=_on_prog)
    except Exception as e:
        raise JobError(str(e))
    return {"pack_id": pack["id"], "name": pack["name"], "count": len(pack.get("tracks") or [])}


@router.post("/ref-packs/scan-folder")
def api_scan_folder_pack(body: dict[str, Any]):
    folder = str(body.get("folder") or "").strip()
    if not folder:
        raise HTTPException(400, "請輸入本機音樂資料夾路徑")
    pack_name = str(body.get("pack_name") or "").strip()
    max_files = int(body.get("max_files") or 50)
    return runner.start(_job_scan_folder, folder, pack_name, max_files, kind="scan", title="批次掃描音樂資料夾").summary()


@router.post("/ref-packs/import-csv")
async def api_import_csv_pack(request: Request):
    import urllib.parse
    raw = await _read_limited_body(request, MAX_UPLOAD_CSV_BYTES, label="CSV 檔案")
    if not raw:
        raise HTTPException(400, "CSV 內容為空")
    text = raw.decode("utf-8-sig", "replace")
    pack_name = urllib.parse.unquote(request.headers.get("x-pack-name") or "📄 CSV 匯入曲庫包")
    genre_filter = urllib.parse.unquote(request.headers.get("x-genre-filter") or "")
    try:
        max_rows = int(request.headers.get("x-max-rows") or 80)
    except Exception:
        max_rows = 80
    try:
        pack = references.import_csv_to_pack(text, pack_name=pack_name, genre_filter=genre_filter, max_rows=max_rows)
        return {"pack": {"id": pack["id"], "name": pack["name"], "count": len(pack.get("tracks") or [])}}
    except Exception as e:
        raise HTTPException(400, str(e))


@router.get("/references")
def api_get_references(
    pack_id: str = "",
    q: str = "",
    era: str = "",
    role: str = "",
    tempo: str = "",
    only_fav: bool = False,
):
    items = references.query_references(pack_id=pack_id, q=q, era=era, role=role, tempo=tempo, only_fav=only_fav)
    return {"references": items, "packs": references.list_packs()}


@router.post("/references")
def api_save_reference(body: dict[str, Any]):
    item = references.upsert_reference(body, pack_id=str(body.get("pack_id") or ""))
    return {"reference": item}


@router.post("/references/roll")
def api_roll_reference(body: dict[str, Any] | None = None):
    body = body or {}
    picked = references.roll_reference(
        pack_id=str(body.get("pack_id") or ""),
        q=str(body.get("q") or ""),
        era=str(body.get("era") or ""),
        role=str(body.get("role") or ""),
        tempo=str(body.get("tempo") or ""),
        only_fav=bool(body.get("only_fav", False)),
    )
    if not picked:
        raise HTTPException(404, "目前篩選條件下沒有符合的參考曲")
    return {"reference": picked}


@router.post("/references/{ref_id}/favorite")
def api_toggle_ref_favorite(ref_id: str):
    try:
        return references.toggle_favorite(ref_id)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))


@router.delete("/references/{ref_id}")
def api_delete_reference(ref_id: str):
    return {"ok": references.delete_reference(ref_id)}


@router.post("/references/lookup")
def api_lookup_reference(body: dict[str, Any]):
    query = str(body.get("query") or "").strip()
    pid = body.get("provider_id") or None
    try:
        draft = references.lookup_web_reference(query, provider_id=pid)
        return {"draft": draft}
    except Exception as e:
        raise HTTPException(400, str(e))


@router.post("/references/analyze")
async def api_analyze_reference_audio(request: Request):
    try:
        raw = await _read_limited_body(request, MAX_UPLOAD_AUDIO_BYTES, label="音檔")
        if not raw:
            raise HTTPException(400, "音檔內容為空")
        import urllib.parse
        fname = urllib.parse.unquote(request.headers.get("x-filename") or "reference.mp3")
        draft = references.analyze_audio_bytes(raw, filename=fname)
        return {"draft": draft}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, str(e))


# ---------------------------------------------------------------------------
# 歌曲作品庫 CRUD
# ---------------------------------------------------------------------------
@router.get("/songs")
def api_list_songs():
    return {"songs": project.list_songs()}


@router.post("/songs")
def api_create_song(body: dict[str, Any]):
    cfg = config.load()
    defaults = cfg.get("defaults") or {}
    comfy_cfg = cfg.get("comfy") or {}
    song = project.create_song(
        title=str(body.get("title") or "未命名歌曲"),
        brief=str(body.get("brief") or ""),
        lang=str(body.get("lang") or defaults.get("default_song_lang") or "zh-TW"),
        duration_preset=str(body.get("duration_preset") or "full"),
        engine=str(body.get("engine") or comfy_cfg.get("default_engine") or "yue2"),
        style_ids=body.get("style_ids") or [],
        mood_id=str(body.get("mood_id") or ""),
        reference_id=str(body.get("reference_id") or ""),
    )
    return {"song": song}


@router.get("/songs/{song_id}")
def api_get_song(song_id: str):
    try:
        song = project.load_song(song_id)
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(404, str(e))
    cfg = config.load()
    max_u = int((cfg.get("defaults") or {}).get("max_syllables_per_line") or 18)
    song["local_audit"] = theory.local_prosody_audit(song.get("lyrics") or "", (song.get("spec") or {}).get("active"), max_units=max_u)
    return {"song": song}


@router.delete("/songs/{song_id}")
def api_delete_song(song_id: str):
    try:
        project.delete_song(song_id)
        return {"ok": True}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.put("/songs/{song_id}/brief")
def api_save_brief(song_id: str, body: dict[str, Any]):
    try:
        song = project.save_brief(
            song_id,
            title=str(body.get("title") or "未命名歌曲"),
            brief=str(body.get("brief") or ""),
            lang=str(body.get("lang") or "zh-TW"),
            duration_preset=str(body.get("duration_preset") or "full"),
            engine=str(body.get("engine") or "yue2"),
            style_ids=body.get("style_ids") if "style_ids" in body else None,
            mood_id=str(body["mood_id"]) if "mood_id" in body else None,
            reference_id=str(body["reference_id"]) if "reference_id" in body else None,
        )
        return {"song": song}
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(404, str(e))


@router.put("/songs/{song_id}/spec")
def api_save_spec(song_id: str, body: dict[str, Any]):
    try:
        song = project.load_song(song_id)
        spec = song.get("spec") or {"proposals": [], "active": None}
        if "active" in body and isinstance(body["active"], dict):
            spec["active"] = theory.normalize_spec_proposal(body["active"])
        if "select_id" in body:
            sid = str(body["select_id"])
            for p in spec.get("proposals") or []:
                if p.get("id") == sid:
                    spec["active"] = p
                    break
        updated = project.save_spec(song_id, spec)
        return {"song": updated}
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(404, str(e))


@router.put("/songs/{song_id}/lyrics")
def api_save_lyrics(song_id: str, body: dict[str, Any]):
    try:
        song = project.save_lyrics(song_id, str(body.get("lyrics") or ""))
        return {"song": song}
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(404, str(e))


@router.put("/songs/{song_id}/abc")
def api_save_abc(song_id: str, body: dict[str, Any]):
    try:
        song = project.save_abc(song_id, str(body.get("abc") or ""))
        return {"song": song}
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(404, str(e))


# ---------------------------------------------------------------------------
# 背景 AI 任務：提案、寫詞、ABC、防雷體檢、說人話微調、ComfyUI 渲染
# ---------------------------------------------------------------------------
def _job_plan(job: Job, song_id: str, count: int, provider_id: str | None) -> dict[str, Any]:
    job.set(phase="planning", note="音樂總監正在依風格卡／參考曲與你的點子拆解樂理結構…")
    song = project.load_song(song_id)
    brief = song.get("brief") or ""
    meta = song["meta"]
    style_cards = styles.get_cards_by_ids(meta.get("style_ids") or [])
    mood_card = styles.get_mood_by_id(meta.get("mood_id") or "")
    ref_card = references.get_reference(meta.get("reference_id") or "")
    if not brief.strip() and not style_cards and not ref_card:
        raise JobError("請先在步驟 ① 輸入你的情境點子，或挑選風格卡／參考曲！")
    sys_p, usr_p = prompts.build_plan_prompts(
        brief or "依指定的風格卡與參考曲發揮原創故事與情緒。",
        meta.get("lang", "zh-TW"),
        meta.get("duration_preset", "full"),
        count=count,
        style_cards=style_cards,
        mood_card=mood_card,
        reference_card=ref_card,
    )
    job.checkpoint()
    raw_text, prov = providers.chat(sys_p, usr_p, provider_id=provider_id, stage="plan", max_tokens=3600, want_json=True)
    job.checkpoint()
    parsed = providers.parse_json_response(raw_text)
    raw_list = parsed.get("proposals") if isinstance(parsed, dict) else parsed
    if not isinstance(raw_list, list) or not raw_list:
        raise JobError("模型沒有回傳提案陣列，請重試一次。")

    proposals = []
    for i, item in enumerate(raw_list):
        if isinstance(item, dict):
            item["id"] = item.get("id") or chr(ord("A") + i)
            item["provider_id"] = prov.get("id", "")
            item["model_name"] = prov.get("model", "")
            proposals.append(theory.normalize_spec_proposal(item))

    spec_data = {"proposals": proposals, "active": proposals[0]}
    project.save_spec(song_id, spec_data)
    return {"song_id": song_id, "proposals": len(proposals), "model": prov.get("model", "")}


def _job_lyrics(job: Job, song_id: str, provider_id: str | None) -> dict[str, Any]:
    job.set(phase="writing", note="作詞人正在依段落與節拍寫詞…")
    cfg = config.load()
    song = project.load_song(song_id)
    active = (song.get("spec") or {}).get("active")
    if not active:
        raise JobError("請先完成步驟 ② 的製作提案。")
    max_u = int((cfg.get("defaults") or {}).get("max_syllables_per_line") or 18)
    sys_p, usr_p = prompts.build_lyrics_prompts(song.get("brief") or "", active, song["meta"].get("lang", "zh-TW"), max_units=max_u)
    job.checkpoint()
    text, prov = providers.chat(sys_p, usr_p, provider_id=provider_id, stage="lyrics", max_tokens=2400, want_json=False)
    job.checkpoint()
    project.save_lyrics(song_id, text)
    # E14 修正：若設定頁開啟 auto_audit，寫完詞自動跑一次本地防唸經／結構檢查並寫入初步報告
    if (cfg.get("defaults") or {}).get("auto_audit", True):
        local_rep = theory.local_prosody_audit(text, active, max_units=max_u)
        issues = local_rep.get("issues") or []
        score = max(50, 95 - len(issues) * 8)
        verdict = "自動初檢通過，可直接出試聽稿！" if not issues else f"自動初檢發現 {len(issues)} 項字數／結構提醒，可先微調或直接試聽。"
        project.save_audit(song_id, {"score": score, "verdict": verdict, "issues": issues, "stats": local_rep.get("stats") or {}, "model": "local-auto"})
    return {"song_id": song_id, "chars": len(text), "model": prov.get("model", "")}


def _job_abc(job: Job, song_id: str, provider_id: str | None) -> dict[str, Any]:
    job.set(phase="composing", note="作曲家正在編寫 ABC 旋律骨架…")
    song = project.load_song(song_id)
    active = (song.get("spec") or {}).get("active")
    if not active:
        raise JobError("請先完成步驟 ② 的製作提案。")
    sys_p, usr_p = prompts.build_abc_prompts(active, song.get("lyrics") or "")
    job.checkpoint()
    text, prov = providers.chat(sys_p, usr_p, provider_id=provider_id, stage="abc", max_tokens=2048, want_json=False)
    job.checkpoint()
    th = active.get("theory") or {}
    clean = theory.normalize_abc(
        text,
        title=song["meta"].get("title") or active.get("title_suggestion") or "Song",
        bpm=th.get("bpm", 120),
        key=th.get("key", "C major"),
        ts=th.get("time_signature", "4/4"),
    )
    project.save_abc(song_id, clean)
    return {"song_id": song_id, "lines": len(clean.splitlines()), "model": prov.get("model", "")}


def _job_audit(job: Job, song_id: str, provider_id: str | None) -> dict[str, Any]:
    job.set(phase="auditing", note="監製正在掃描技術硬傷（尊重你的混搭意圖）…")
    cfg = config.load()
    song = project.load_song(song_id)
    meta = song["meta"]
    active = (song.get("spec") or {}).get("active") or {}
    lyrics = song.get("lyrics") or ""
    max_u = int((cfg.get("defaults") or {}).get("max_syllables_per_line") or 18)
    local_rep = theory.local_prosody_audit(lyrics, active, max_units=max_u)

    style_cards = styles.get_cards_by_ids(meta.get("style_ids") or [])
    ref_card = references.get_reference(meta.get("reference_id") or "")
    sys_p, usr_p = prompts.build_audit_prompts(
        song.get("brief") or "", active, lyrics, local_rep, style_cards=style_cards, reference_card=ref_card
    )
    job.checkpoint()
    try:
        raw_text, prov = providers.chat(sys_p, usr_p, provider_id=provider_id, stage="audit", temperature=0.3, max_tokens=2048, want_json=True)
        parsed = providers.parse_json_response(raw_text)
    except providers.ProviderError as e:
        raise JobError(str(e))
    job.checkpoint()
    if not isinstance(parsed, dict):
        parsed = {"score": 75, "verdict": "體檢完成", "issues": []}

    merged_issues = list(local_rep.get("issues") or []) + list(parsed.get("issues") or [])
    audit_data = {
        "score": int(parsed.get("score") or 75),
        "verdict": str(parsed.get("verdict") or "體檢完成"),
        "issues": merged_issues,
        "stats": local_rep.get("stats") or {},
        "model": prov.get("model", ""),
    }
    project.save_audit(song_id, audit_data)
    return {"song_id": song_id, "score": audit_data["score"], "issue_count": len(merged_issues)}


def _job_revise(job: Job, song_id: str, feedback: str, display_title: str, provider_id: str | None) -> dict[str, Any]:
    job.set(phase="revising", note="總監正在依你的意見修改曲風與歌詞…")
    song = project.load_song(song_id)
    spec = song.get("spec") or {"proposals": [], "active": None}
    active = spec.get("active")
    if not active:
        raise JobError("請先完成製作提案再微調。")
    sys_p, usr_p = prompts.build_revise_prompts(song.get("brief") or "", active, song.get("lyrics") or "", song.get("abc") or "", feedback)
    job.checkpoint()
    try:
        raw_text, prov = providers.chat(sys_p, usr_p, provider_id=provider_id, stage="revise", max_tokens=3200, want_json=True)
        parsed = providers.parse_json_response(raw_text)
    except providers.ProviderError as e:
        raise JobError(str(e))
    job.checkpoint()
    if not isinstance(parsed, dict):
        raise JobError("模型沒有回傳有效的修改 JSON。")

    if parsed.get("style_prompt"):
        active["style_prompt"] = theory.sanitize_style_prompt(str(parsed["style_prompt"]))
    # E3 完整修正：同步更新完整 theory（bpm / key / time_signature / rhythm_feel / chord_progression_core）、pitch_summary 與 sections
    th = active.setdefault("theory", {})
    pt = parsed.get("theory") if isinstance(parsed.get("theory"), dict) else {}
    if pt.get("bpm") or parsed.get("bpm"):
        th["bpm"] = theory.clamp_bpm(pt.get("bpm") or parsed.get("bpm"), th.get("bpm", 120))
    if pt.get("key"):
        th["key"] = theory.normalize_keyscale(str(pt["key"]))
    if pt.get("time_signature"):
        th["time_signature"] = theory.normalize_timesig(str(pt["time_signature"]))
    if pt.get("rhythm_feel") or parsed.get("rhythm_feel"):
        th["rhythm_feel"] = str(pt.get("rhythm_feel") or parsed.get("rhythm_feel")).strip()
    if pt.get("chord_progression_core"):
        th["chord_progression_core"] = str(pt["chord_progression_core"]).strip()
    if parsed.get("pitch_summary"):
        active["pitch_summary"] = str(parsed["pitch_summary"]).strip()
    if isinstance(parsed.get("sections"), list) and parsed["sections"]:
        norm = theory.normalize_spec_proposal({**active, "sections": parsed["sections"]})
        active["sections"] = norm["sections"]
    spec["active"] = active
    project.save_spec(song_id, spec)

    if parsed.get("lyrics"):
        project.save_lyrics(song_id, str(parsed["lyrics"]).strip())

    summary = str(parsed.get("change_summary") or "已依回饋完成修改")
    short_title = (display_title or feedback.splitlines()[0])[:60]
    project.append_feedback(song_id, {"title": short_title, "feedback": feedback, "change_summary": summary, "model": prov.get("model", "")})
    # 修改完詞曲後清除舊體檢報告，避免誤以為還沒修
    sdir = project.safe_song_dir(song_id)
    audit_file = sdir / "audit.json"
    if audit_file.is_file():
        project.backup_file(sdir, "audit.json")
        try:
            audit_file.unlink()
        except OSError:
            pass
    return {"song_id": song_id, "change_summary": summary}


def _job_render(
    job: Job,
    song_id: str,
    engine: str,
    count: int,
    abc_mode: str,
    is_draft: bool = False,
    ref_cand_id: str = "",
    round_note: str = "",
) -> dict[str, Any]:
    cfg = config.load()
    comfy_cfg = cfg.get("comfy") or {}
    base_url = comfy_cfg.get("url") or "http://127.0.0.1:8188"
    timeout_sec = int(comfy_cfg.get("timeout_sec") or 900)

    # 參照 NS 顯存互斥控管：送 ComfyUI 渲染前自動停掉 AS 啟動的 Basalt，把 16G VRAM 完整讓給音訊模型
    if (cfg.get("basalt") or {}).get("auto_stop_on_comfy_render", True):
        bst = basalt.status(cfg)
        if bst.get("running_ours"):
            job.set(phase="vram", note="正在停止本機 Basalt 以釋放 VRAM 給 ComfyUI…")
            basalt.stop()
            import time as _t
            _t.sleep(1.0)

    # 若 ComfyUI 尚未啟動，依設定自動拉起並等待就緒
    if not comfy.is_alive(base_url):
        if comfy_cfg.get("auto_start", True):
            job.set(phase="boot", note="偵測到 ComfyUI 未啟動，正在自動開啟並等待就緒（約 15–40 秒）…")
            try:
                comfy.ensure_started(comfy_cfg, on_poll=job.checkpoint)
            except comfy.ComfyError as e:
                raise JobError(str(e))
        else:
            raise JobError(f"連不到 ComfyUI（{base_url}）。請先啟動 ComfyUI，或在設定頁開啟「渲染時自動啟動 ComfyUI」。")

    song = project.load_song(song_id)
    active = (song.get("spec") or {}).get("active") or {}
    style = active.get("style_prompt") or ""
    lyrics = song.get("lyrics") or ""
    if not style.strip():
        raise JobError("缺少英文 Style Prompt，請先完成步驟 ② 製作提案。")

    eng = (engine or song["meta"].get("engine") or comfy_cfg.get("default_engine") or "yue2").lower()
    th = active.get("theory") or {}
    created_ids: list[str] = []

    # 試聽稿分輪次追蹤（Round 1, 2, 3...），方便多趟 LOOP 摺疊整理
    cur_round = project.bump_draft_round(song_id) if is_draft else 0

    # 若指定 ref_cand_id，先將該試聽稿音檔上傳至 ComfyUI，透過 SheetSage2 抽取主旋律 ABC 給 YuE2 正式渲染
    uploaded_ref_name = ""
    if ref_cand_id:
        cid = project.validate_cand_id(ref_cand_id)
        sdir = project.safe_song_dir(song_id)
        ref_path = None
        for ext in ("flac", "wav", "mp3", "ogg", "opus"):
            p = sdir / "candidates" / f"{cid}.{ext}"
            if p.is_file():
                ref_path = p
                break
        if ref_path is None:
            raise JobError(f"找不到參考試聽稿：{cid}")
        job.set(phase="upload", note="正在上傳試聽稿至 ComfyUI（將透過 SheetSage2 抽取主旋律）…")
        try:
            uploaded_ref_name = comfy.upload_audio(base_url, ref_path.read_bytes(), ref_path.name)
        except comfy.ComfyError as e:
            raise JobError(str(e))
        eng = "yue2"

    total_count = max(1, min(4, int(count)))
    for i in range(total_count):
        job.checkpoint()
        if uploaded_ref_name:
            label = f"以試聽稿為參考旋律（SheetSage2→YuE2）第 {i + 1}/{total_count} 版"
        elif is_draft:
            label = f"Round {cur_round} 試聽稿 第 {i + 1}/{total_count} 版"
        else:
            label = f"正式母帶 第 {i + 1}/{total_count} 版"
        job.set(phase="rendering", note=f"ComfyUI ({eng.upper()}) 正在渲染{label}…", progress=(i, total_count))
        try:
            render_style = theory.enrich_render_style(style, active)
            if uploaded_ref_name:
                graph, seed = comfy.build_yue2_cover_graph(
                    ref_audio_name=uploaded_ref_name,
                    style=render_style,
                    lyrics=lyrics,
                    yue2_cfg=comfy_cfg.get("yue2") or {},
                    duration_preset=song["meta"].get("duration_preset", "full"),
                )
            elif eng == "acestep":
                ace_cfg = dict(comfy_cfg.get("acestep") or {})
                if is_draft:
                    ace_cfg["steps"] = min(int(ace_cfg.get("steps") or 30), 14)
                graph, seed = comfy.build_acestep_graph(
                    style=render_style,
                    lyrics=lyrics,
                    acestep_cfg=ace_cfg,
                    bpm=th.get("bpm", 120),
                    keyscale=th.get("key", "C major"),
                    time_signature=th.get("time_signature", "4/4"),
                    lang=song["meta"].get("lang", "zh-TW"),
                    duration_preset=song["meta"].get("duration_preset", "full"),
                )
            else:
                abc_text = (song.get("abc") or "") if abc_mode == "custom" else ""
                plan_abc = abc_mode in ("auto", "custom")
                graph, seed = comfy.build_yue2_graph(
                    style=render_style,
                    lyrics=lyrics,
                    yue2_cfg=comfy_cfg.get("yue2") or {},
                    abc_text=abc_text,
                    use_abc_planning=plan_abc,
                    duration_preset=song["meta"].get("duration_preset", "full"),
                )

            audio_bytes, ext = comfy.submit_and_wait_audio(
                base_url,
                graph,
                timeout_sec=timeout_sec,
                on_poll=job.checkpoint,
            )
        except comfy.ComfyError as e:
            raise JobError(str(e))

        rec = project.add_candidate(
            song_id,
            audio_bytes,
            ext,
            {
                "engine": eng,
                "is_draft": is_draft,
                "round": cur_round,
                "round_note": round_note or ("初次試聽" if cur_round == 1 else ""),
                "ref_cand_id": ref_cand_id or "",
                "seed": seed,
                "style_prompt": style,
                "lyrics_snapshot": lyrics,
                "bpm": th.get("bpm", 120),
                "key": th.get("key", "C major"),
                "used_abc": bool((abc_mode != "off" or uploaded_ref_name) and eng == "yue2"),
                "abc_mode": "sheetsage2" if uploaded_ref_name else (abc_mode if eng == "yue2" else "n/a"),
            },
        )
        created_ids.append(rec["id"])
        job.set(progress=(i + 1, total_count))

    return {"song_id": song_id, "engine": eng, "round": cur_round, "created": created_ids}


def _job_revise_and_draft(
    job: Job,
    song_id: str,
    feedback: str,
    display_title: str,
    provider_id: str | None,
    draft_count: int,
) -> dict[str, Any]:
    """一鍵閉環：先依微調卡修詞曲與規格，再立刻產出下一輪 ACE-Step 試聽稿！"""
    rev = _job_revise(job, song_id, feedback, display_title, provider_id)
    job.checkpoint()
    ren = _job_render(job, song_id, "acestep", draft_count, "off", is_draft=True, ref_cand_id="", round_note=display_title)
    return {"song_id": song_id, "change_summary": rev.get("change_summary", ""), "round": ren.get("round", 0), "created": ren.get("created", [])}


@router.post("/songs/{song_id}/plan")
def api_plan_song(song_id: str, body: dict[str, Any] | None = None):
    body = body or {}
    count = max(1, min(2, int(body.get("count") or 2)))
    pid = body.get("provider_id") or None
    return runner.start(_job_plan, song_id, count, pid, kind="plan", title="音樂總監提案").summary()


@router.post("/songs/{song_id}/lyrics/generate")
def api_gen_lyrics(song_id: str, body: dict[str, Any] | None = None):
    pid = (body or {}).get("provider_id") or None
    return runner.start(_job_lyrics, song_id, pid, kind="lyrics", title="生成詞曲初稿").summary()


@router.post("/songs/{song_id}/abc/generate")
def api_gen_abc(song_id: str, body: dict[str, Any] | None = None):
    pid = (body or {}).get("provider_id") or None
    return runner.start(_job_abc, song_id, pid, kind="abc", title="生成 ABC 旋律骨架").summary()


@router.post("/songs/{song_id}/audit")
def api_audit_song(song_id: str, body: dict[str, Any] | None = None):
    pid = (body or {}).get("provider_id") or None
    return runner.start(_job_audit, song_id, pid, kind="audit", title="詞曲防雷體檢").summary()


@router.post("/songs/{song_id}/feedback-cards")
def api_gen_feedback_cards(song_id: str, body: dict[str, Any] | None = None):
    """針對這首歌當下的規格與歌詞，即時生成 5 張「因歌而生的客製微調卡」。"""
    try:
        song = project.load_song(song_id)
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(404, str(e))
    active = (song.get("spec") or {}).get("active") or {}
    sys_p, usr_p = prompts.build_custom_feedback_cards_prompt(
        song.get("brief") or "", active, song.get("lyrics") or "", song.get("audit")
    )
    try:
        raw_text, prov = providers.chat(sys_p, usr_p, provider_id=(body or {}).get("provider_id"), stage="audit", temperature=0.5, max_tokens=1024, want_json=True)
        parsed = providers.parse_json_response(raw_text)
        cards = parsed.get("cards") if isinstance(parsed, dict) else []
        return {"cards": cards[:6], "model": prov.get("model", "")}
    except Exception as e:
        raise HTTPException(400, str(e))


@router.post("/songs/{song_id}/revise")
def api_revise_song(song_id: str, body: dict[str, Any]):
    preset = str(body.get("preset") or "").strip()
    presets = body.get("presets") or []
    custom_cards = body.get("custom_instructions") or []
    custom = str(body.get("feedback") or "").strip()
    display_title = str(body.get("display_title") or "").strip()

    parts: list[str] = []
    if preset and preset in prompts.FEEDBACK_PRESETS:
        parts.append(prompts.FEEDBACK_PRESETS[preset])
    for pk in presets:
        if pk in prompts.FEEDBACK_PRESETS:
            parts.append(prompts.FEEDBACK_PRESETS[pk])
    for ci in custom_cards:
        if str(ci).strip():
            parts.append(str(ci).strip())
    if custom:
        parts.append(custom)
    fb = "\n".join(parts).strip()
    if not fb:
        raise HTTPException(400, "請選擇至少一張微調卡片或輸入修改意見")
    if not display_title:
        display_title = custom[:48] if custom else (f"多卡疊加微調（{len(parts)} 項）" if len(parts) > 1 else (preset or "微調"))
    pid = body.get("provider_id") or None
    if body.get("and_draft"):
        draft_count = max(1, min(3, int(body.get("draft_count") or 2)))
        return runner.start(_job_revise_and_draft, song_id, fb, display_title, pid, draft_count, kind="revise_draft", title=f"修改並出下一輪試聽（{draft_count} 版）").summary()
    return runner.start(_job_revise, song_id, fb, display_title, pid, kind="revise", title="依回饋微調詞曲").summary()


@router.post("/songs/{song_id}/lock-draft")
def api_lock_draft(song_id: str, body: dict[str, Any]):
    try:
        song = project.lock_draft_candidate(song_id, str(body.get("cand_id") or ""))
        return {"song": song}
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(400, str(e))


@router.post("/songs/{song_id}/render")
def api_render_song(song_id: str, body: dict[str, Any] | None = None):
    body = body or {}
    cfg = config.load()
    is_draft = bool(body.get("draft", False))
    ref_cand_id = str(body.get("ref_cand_id") or "").strip()
    if ref_cand_id:
        engine = "yue2"
        count = int(body.get("count") or 1)
        title = "SheetSage2→YuE2 參考旋律正式渲染"
    elif is_draft:
        engine = "acestep"
        count = int(body.get("count") or 3)
        title = f"ACE-Step 輪換試聽稿（{count} 版）"
    else:
        engine = str(body.get("engine") or (cfg.get("comfy") or {}).get("default_engine") or "yue2")
        count = int(body.get("count") or (cfg.get("defaults") or {}).get("candidate_count") or 2)
        title = f"ComfyUI 渲染 ({engine.upper()})"
    abc_mode = str(body.get("abc_mode") or ("auto" if body.get("use_abc", True) else "off"))
    return runner.start(_job_render, song_id, engine, count, abc_mode, is_draft, ref_cand_id, kind="render", title=title).summary()


AUDIO_MIME = {
    "flac": "audio/flac",
    "wav": "audio/wav",
    "mp3": "audio/mpeg",
    "ogg": "audio/ogg",
    "opus": "audio/opus",
}


# ---------------------------------------------------------------------------
# 候選音檔串流、評分、採用定稿
# ---------------------------------------------------------------------------
@router.get("/songs/{song_id}/candidates/{cand_id}/audio")
def api_candidate_audio(song_id: str, cand_id: str):
    try:
        cid = project.validate_cand_id(cand_id)
        sdir = project.safe_song_dir(song_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    for ext in ("flac", "wav", "mp3", "ogg", "opus"):
        p = sdir / "candidates" / f"{cid}.{ext}"
        if p.is_file():
            return FileResponse(
                str(p),
                media_type=AUDIO_MIME.get(ext, "audio/flac"),
                headers={"Accept-Ranges": "bytes"},
            )
    raise HTTPException(404, "找不到候選音檔")


@router.delete("/songs/{song_id}/candidates/{cand_id}")
def api_delete_candidate(song_id: str, cand_id: str):
    try:
        ok = project.delete_candidate(song_id, cand_id)
        return {"ok": ok}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/songs/{song_id}/candidates/prune")
def api_prune_candidates(song_id: str):
    try:
        removed = project.prune_candidates(song_id)
        return {"ok": True, "removed": removed}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/songs/{song_id}/export")
def api_export_song(song_id: str, format: str = "mp3", cand_id: str = "", allow_draft: bool = False):
    import urllib.parse
    try:
        zip_bytes, filename, emeta = project.export_song_zip(song_id, audio_format=format, cand_id=cand_id, allow_draft=allow_draft)
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(404, str(e))
    encoded = urllib.parse.quote(filename)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded}",
            "X-Export-Source": emeta["source"],
            "X-Export-Format": emeta["format"],
            "X-Export-Fallback": emeta["fallback"],
        },
    )


@router.post("/songs/{song_id}/candidates/{cand_id}/rate")
def api_rate_candidate(song_id: str, cand_id: str, body: dict[str, Any]):
    try:
        rec = project.rate_candidate(song_id, cand_id, int(body.get("rating") or 0), str(body.get("note") or ""))
        return {"candidate": rec}
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(404, str(e))


@router.post("/songs/{song_id}/candidates/{cand_id}/adopt")
def api_adopt_candidate(song_id: str, cand_id: str):
    try:
        song = project.adopt_candidate(song_id, cand_id)
        return {"song": song}
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(404, str(e))


@router.get("/songs/{song_id}/final/audio")
def api_final_audio(song_id: str):
    try:
        sdir = project.safe_song_dir(song_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    for ext in ("flac", "wav", "mp3", "ogg", "opus"):
        p = sdir / "final" / f"master.{ext}"
        if p.is_file():
            return FileResponse(
                str(p),
                media_type=AUDIO_MIME.get(ext, "audio/flac"),
                headers={"Accept-Ranges": "bytes"},
            )
    raise HTTPException(404, "尚未採用定稿")


# ---------------------------------------------------------------------------
# P2：回收桶管理（歌曲與候選版本還原／永久清理）
# ---------------------------------------------------------------------------
@router.get("/trash/songs")
def api_list_trashed_songs():
    return {"items": project.list_trashed_songs()}


@router.post("/trash/songs/{trash_id}/restore")
def api_restore_trashed_song(trash_id: str):
    try:
        song = project.restore_trashed_song(trash_id)
        return {"song": song}
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(404, str(e))


@router.delete("/trash/songs/{trash_id}")
def api_purge_trashed_song(trash_id: str):
    try:
        ok = project.purge_trashed_song(trash_id)
        return {"ok": ok}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/songs/{song_id}/trash/candidates")
def api_list_trashed_candidates(song_id: str):
    try:
        return {"items": project.list_trashed_candidates(song_id)}
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(404, str(e))


@router.post("/songs/{song_id}/trash/candidates/{cand_id}/restore")
def api_restore_trashed_candidate(song_id: str, cand_id: str):
    try:
        cand = project.restore_trashed_candidate(song_id, cand_id)
        return {"candidate": cand}
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(404, str(e))


# ---------------------------------------------------------------------------
# MOSS-Image 專輯封面工坊 API（自動偵測模型、AI 視覺構圖、MOSS 出圖、採用定稿）
# ---------------------------------------------------------------------------
IMAGE_MIME = {
    "png": "image/png",
    "webp": "image/webp",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
}


@router.post("/comfy/moss/detect")
def api_detect_moss_models(body: dict[str, Any] | None = None):
    cfg = config.load()
    url = (body or {}).get("url") or (cfg.get("comfy") or {}).get("url") or "http://127.0.0.1:8188"
    try:
        safe_url = config.validate_provider_url(str(url))
        if not comfy.is_alive(safe_url):
            raise HTTPException(400, "ComfyUI 目前未啟動，請先開啟 ComfyUI 再偵測 MOSS 模型。")
        detected = comfy.guess_moss_models(safe_url)
        return {"ok": True, **detected}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, str(e))


@router.post("/songs/{song_id}/cover/prompt")
def api_gen_cover_prompt(song_id: str, body: dict[str, Any] | None = None):
    body = body or {}
    try:
        song = project.load_song(song_id)
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(404, str(e))
    meta = song["meta"]
    active = (song.get("spec") or {}).get("active") or {}
    title = str(body.get("title") or meta.get("title") or "未命名歌曲").strip()
    subtitle = str(body.get("subtitle") or "").strip()
    style_preset = str(body.get("style_preset") or "anime_poster")
    include_title = bool(body.get("include_title", True))
    aspect = str(body.get("aspect") or "1:1")
    extra_note = str(body.get("extra_note") or "")
    provider_id = body.get("provider_id") or None

    sys_p, usr_p = prompts.build_cover_prompt_prompts(
        title=title,
        subtitle=subtitle,
        brief=song.get("brief") or "",
        spec=active,
        lyrics=song.get("lyrics") or "",
        style_preset_id=style_preset,
        include_title=include_title,
        aspect=aspect,
        extra_note=extra_note,
    )
    try:
        raw_text, prov = providers.chat(sys_p, usr_p, provider_id=provider_id, stage="plan", temperature=0.7, max_tokens=1600, want_json=True)
        # 確保為乾淨的單行 MOSS Layout JSON；若模型輸出普通自然語言亦相容保留
        try:
            obj = providers.parse_json_response(raw_text)
            final_prompt = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
        except Exception:
            final_prompt = raw_text.strip()
        project.save_cover_prompt(song_id, final_prompt)
        return {"prompt": final_prompt, "model": prov.get("model", "")}
    except Exception as e:
        raise HTTPException(400, str(e))


def _job_render_cover(
    job: Job,
    song_id: str,
    prompt_text: str,
    aspect: str,
    count: int,
    style_preset: str,
) -> dict[str, Any]:
    cfg = config.load()
    comfy_cfg = cfg.get("comfy") or {}
    base_url = (comfy_cfg.get("url") or "http://127.0.0.1:8188").rstrip("/")
    timeout_sec = int(comfy_cfg.get("timeout_sec") or 360)

    if (cfg.get("basalt") or {}).get("auto_stop_on_comfy_render", True):
        if basalt.status(cfg).get("running_ours"):
            job.set(phase="vram", note="先釋放本機 Basalt 顯存給 MOSS-Image 出圖…")
            basalt.stop()

    if not comfy.is_alive(base_url):
        if comfy_cfg.get("auto_start", True):
            job.set(phase="starting", note="偵測到 ComfyUI 尚未啟動，正在自動開啟 ComfyUI…")
            try:
                comfy.ensure_started(comfy_cfg, on_poll=job.checkpoint)
            except comfy.ComfyError as e:
                raise JobError(str(e))
        else:
            raise JobError(f"連不到 ComfyUI（{base_url}），請先啟動 ComfyUI 或於設定頁開啟自動啟動。")

    moss_cfg = dict(comfy_cfg.get("moss") or {})
    if not (moss_cfg.get("unet_name") and moss_cfg.get("clip_name") and moss_cfg.get("vae_name")):
        job.set(phase="detect", note="自動偵測 ComfyUI 內的 MOSS-Image 模型（UNET / Qwen3.5 9B / Flux2 VAE）…")
        detected = comfy.guess_moss_models(base_url)
        for k in ("unet_name", "clip_name", "vae_name"):
            if not moss_cfg.get(k) and detected.get(k):
                moss_cfg[k] = detected[k]

    p_clean = (prompt_text or "").strip()
    if not p_clean:
        raise JobError("請先按「✨ AI 視覺總監寫構圖」或輸入 MOSS 封面提示詞！")
    project.save_cover_prompt(song_id, p_clean)

    total = max(1, min(3, int(count)))
    created_ids: list[str] = []
    for i in range(total):
        job.checkpoint()
        job.set(phase="rendering", note=f"MOSS-Image 正在繪製專輯封面第 {i + 1}/{total} 張（{aspect}）…", progress=(i, total))
        try:
            graph, seed = comfy.build_moss_cover_graph(prompt=p_clean, moss_cfg=moss_cfg, aspect=aspect)
            img_bytes, ext = comfy.submit_and_wait_image(base_url, graph, timeout_sec=timeout_sec, on_poll=job.checkpoint)
        except comfy.ComfyError as e:
            raise JobError(str(e))
        rec = project.add_cover(
            song_id,
            img_bytes,
            ext,
            {"engine": "moss", "aspect": aspect, "seed": seed, "style_preset": style_preset, "prompt": p_clean},
        )
        created_ids.append(rec["id"])
        job.set(progress=(i + 1, total))

    # 若歌曲尚無正式封面，自動採用第一張方便立刻在作品櫃顯示
    song = project.load_song(song_id)
    if created_ids and not song.get("has_cover"):
        project.adopt_cover(song_id, created_ids[0])
    return {"song_id": song_id, "created": created_ids, "aspect": aspect}


@router.post("/songs/{song_id}/cover/render")
def api_render_cover(song_id: str, body: dict[str, Any] | None = None):
    body = body or {}
    prompt_text = str(body.get("prompt") or "").strip()
    aspect = str(body.get("aspect") or "1:1")
    count = int(body.get("count") or 1)
    style_preset = str(body.get("style_preset") or "anime_poster")
    return runner.start(
        _job_render_cover, song_id, prompt_text, aspect, count, style_preset,
        kind="cover", title=f"MOSS-Image 封面出圖（{aspect}）",
    ).summary()


@router.get("/songs/{song_id}/covers/{cov_id}/image")
def api_cover_image(song_id: str, cov_id: str):
    try:
        cid = project.validate_cover_id(cov_id)
        sdir = project.safe_song_dir(song_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    for ext in ("png", "webp", "jpg", "jpeg"):
        p = sdir / "covers" / f"{cid}.{ext}"
        if p.is_file():
            return FileResponse(str(p), media_type=IMAGE_MIME.get(ext, "image/png"))
    raise HTTPException(404, "找不到封面圖片")


@router.get("/songs/{song_id}/final/cover")
def api_final_cover(song_id: str):
    try:
        sdir = project.safe_song_dir(song_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    p = project.get_final_cover_path(sdir)
    if p is None:
        raise HTTPException(404, "尚未設定正式封面")
    ext = p.suffix.lstrip(".").lower()
    return FileResponse(str(p), media_type=IMAGE_MIME.get(ext, "image/png"))


@router.post("/songs/{song_id}/covers/{cov_id}/adopt")
def api_adopt_cover(song_id: str, cov_id: str):
    try:
        song = project.adopt_cover(song_id, cov_id)
        return {"song": song}
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(404, str(e))


@router.delete("/songs/{song_id}/covers/{cov_id}")
def api_delete_cover(song_id: str, cov_id: str):
    try:
        ok = project.delete_cover(song_id, cov_id)
        return {"ok": ok}
    except ValueError as e:
        raise HTTPException(400, str(e))
