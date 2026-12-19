# -*- coding: utf-8 -*-
"""MOSS-Image 專輯封面工坊 REST 路由（由 server/api.py 掛載）。"""
from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from fekit.jobs import Job, JobError, JobRunner

from studio import basalt, comfy, config, project, prompts, providers

IMAGE_MIME = {
    "png": "image/png",
    "webp": "image/webp",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
}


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
            basalt.stop(probe=False)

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

            def _on_cov_step(step: int, mx: int, node: str, _i: int = i) -> None:
                pct = int(step * 100 / max(1, mx))
                job.set(
                    phase="rendering",
                    note=f"MOSS-Image 繪製封面第 {_i + 1}/{total} 張 · {node} {step}/{mx} 步 ({pct}%)",
                    progress=(_i * 100 + pct, total * 100),
                )

            img_bytes, ext = comfy.submit_and_wait_image(
                base_url, graph, timeout_sec=timeout_sec, on_poll=job.checkpoint, on_progress=_on_cov_step,
            )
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


def register_cover_routes(router: APIRouter, runner: JobRunner) -> None:
    """將 MOSS-Image 專輯封面與封面回收桶路由掛載至主 API Router。"""

    @router.get("/songs/{song_id}/trash/covers")
    def api_list_trashed_covers(song_id: str):
        try:
            return {"items": project.list_trashed_covers(song_id)}
        except (FileNotFoundError, ValueError) as e:
            raise HTTPException(404, str(e))

    @router.post("/songs/{song_id}/trash/covers/{cov_id}/restore")
    def api_restore_trashed_cover(song_id: str, cov_id: str):
        try:
            cov = project.restore_trashed_cover(song_id, cov_id)
            return {"cover": cov}
        except (FileNotFoundError, ValueError) as e:
            raise HTTPException(404, str(e))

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
            try:
                obj = providers.parse_json_response(raw_text)
                final_prompt = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
            except Exception:
                final_prompt = raw_text.strip()
            project.save_cover_prompt(song_id, final_prompt)
            return {"prompt": final_prompt, "model": prov.get("model", "")}
        except Exception as e:
            raise HTTPException(400, str(e))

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
