# -*- coding: utf-8 -*-
"""歌曲專案資料夾管理：純本機檔案、原子寫入、自動備份與候選/定稿隔離。"""
from __future__ import annotations

import array
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import config

MAX_BACKUPS_PER_FILE = 30
_SAFE_SLUG_RE = re.compile(r"[^a-zA-Z0-9\u4e00-\u9fff\u3040-\u30ff_-]+")
_SAFE_CAND_ID_RE = re.compile(r"^cand_[0-9]{8}_[0-9]{6}_[a-f0-9]{4,12}$")

_SONG_LOCKS_GUARD = threading.Lock()
_SONG_LOCKS: dict[str, threading.RLock] = {}


def _song_lock(song_id: str) -> threading.RLock:
    key = (song_id or "").strip()
    with _SONG_LOCKS_GUARD:
        lk = _SONG_LOCKS.get(key)
        if lk is None:
            lk = threading.RLock()
            _SONG_LOCKS[key] = lk
        return lk


def write_bytes_atomic(path: Path, data: bytes) -> None:
    """二進位檔原子寫入（先寫同目錄暫存檔再 os.replace，避免中斷產生半成品）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def validate_cand_id(cand_id: str) -> str:
    """E11 修正：嚴格正規式驗證候選 ID，阻擋任何路徑字元。"""
    cid = (cand_id or "").strip()
    if not _SAFE_CAND_ID_RE.match(cid):
        raise ValueError("不合法的候選版本 ID")
    return cid


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def library_dir(cfg: dict[str, Any] | None = None) -> Path:
    cfg = cfg or config.load()
    p = Path(cfg.get("library") or (config.ROOT / "songs")).resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def safe_song_dir(song_id: str, cfg: dict[str, Any] | None = None) -> Path:
    if not song_id or "/" in song_id or "\\" in song_id or ".." in song_id:
        raise ValueError("不合法的歌曲 ID")
    base = library_dir(cfg)
    target = (base / song_id).resolve()
    if target.parent != base:
        raise ValueError("路徑超出作品庫範圍")
    return target


def _require_song_dir(song_id: str, cfg: dict[str, Any] | None = None) -> Path:
    """A-01 修正：寫入歌曲資料前強制確認 song.json 存在，杜絕幽靈資料夾。"""
    sdir = safe_song_dir(song_id, cfg)
    if not (sdir / "song.json").is_file():
        raise FileNotFoundError(f"找不到歌曲：{song_id}")
    return sdir


def make_slug(title: str) -> str:
    cleaned = _SAFE_SLUG_RE.sub("-", (title or "").strip()).strip("-_")[:36]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    suffix = uuid.uuid4().hex[:4]
    return f"{stamp}-{cleaned or 'song'}-{suffix}"


def backup_file(song_dir: Path, rel_path: str) -> None:
    src = song_dir / rel_path
    if not src.is_file():
        return
    bdir = song_dir / ".studio" / "backup"
    bdir.mkdir(parents=True, exist_ok=True)
    safe_name = rel_path.replace("/", "__").replace("\\", "__")
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    dst = bdir / f"{safe_name}.{ts}.bak"
    shutil.copy2(src, dst)
    # 每組檔案保留最新 30 份
    siblings = sorted(bdir.glob(f"{safe_name}.*.bak"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in siblings[MAX_BACKUPS_PER_FILE:]:
        try:
            old.unlink()
        except OSError:
            pass


def _write_text(song_dir: Path, rel_path: str, text: str) -> None:
    backup_file(song_dir, rel_path)
    config.write_atomic(song_dir / rel_path, text)


def _write_json(song_dir: Path, rel_path: str, data: Any) -> None:
    _write_text(song_dir, rel_path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def _read_json(path: Path, default: Any = None) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def create_song(
    title: str,
    brief: str = "",
    lang: str = "zh-TW",
    duration_preset: str = "full",
    engine: str = "yue2",
    style_ids: list[str] | None = None,
    mood_id: str = "",
    reference_id: str = "",
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    slug = make_slug(title)
    sdir = safe_song_dir(slug, cfg)
    for sub in ("candidates", "final", ".studio/backup"):
        (sdir / sub).mkdir(parents=True, exist_ok=True)

    meta = {
        "id": slug,
        "format_version": 1,
        "title": (title or "未命名歌曲").strip(),
        "lang": lang or "zh-TW",
        "duration_preset": duration_preset or "full",
        "engine": engine or "yue2",
        "style_ids": list(style_ids or []),
        "mood_id": mood_id or "",
        "reference_id": reference_id or "",
        "stage": "brief",
        "draft_round": 0,
        "locked_draft_id": "",
        "adopted_candidate": "",
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    _write_json(sdir, "song.json", meta)
    _write_text(sdir, "brief.md", (brief or "").strip() + "\n")
    return load_song(slug, cfg)


def duplicate_song(song_id: str, new_title: str | None = None, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """複製歌曲專案為新分支（保留簡報、製作提案、歌詞、ABC 與封面提示詞，清空候選與定稿指標）。"""
    with _song_lock(song_id):
        src_dir = _require_song_dir(song_id, cfg)
        src_meta = _read_json(src_dir / "song.json") or {}
        title = (new_title or "").strip() or f"{src_meta.get('title') or song_id}（分支）"
        slug = make_slug(title)
        dst_dir = safe_song_dir(slug, cfg)
        for sub in ("candidates", "final", ".studio/backup"):
            (dst_dir / sub).mkdir(parents=True, exist_ok=True)

        has_lyrics = (src_dir / "lyrics.md").is_file() and bool((src_dir / "lyrics.md").read_text(encoding="utf-8").strip())
        has_spec = bool((_read_json(src_dir / "spec.json") or {}).get("active"))
        stage = "lyrics" if has_lyrics else ("plan" if has_spec else "brief")

        meta = {
            "id": slug,
            "format_version": 1,
            "title": title,
            "lang": src_meta.get("lang") or "zh-TW",
            "duration_preset": src_meta.get("duration_preset") or "full",
            "engine": src_meta.get("engine") or "yue2",
            "style_ids": list(src_meta.get("style_ids") or []),
            "mood_id": src_meta.get("mood_id") or "",
            "reference_id": src_meta.get("reference_id") or "",
            "stage": stage,
            "draft_round": 0,
            "locked_draft_id": "",
            "adopted_candidate": "",
            "forked_from": song_id,
            "created_at": now_iso(),
            "updated_at": now_iso(),
        }
        _write_json(dst_dir, "song.json", meta)
        for fname in ("brief.md", "spec.json", "lyrics.md", "score.abc", "cover_prompt.txt"):
            src_f = src_dir / fname
            if src_f.is_file():
                shutil.copy2(src_f, dst_dir / fname)
        return load_song(slug, cfg)


def list_songs(cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    base = library_dir(cfg)
    items: list[dict[str, Any]] = []
    for d in sorted(base.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if not d.is_dir() or d.name.startswith("."):
            continue
        meta = _read_json(d / "song.json")
        if not isinstance(meta, dict):
            continue
        cands = list_candidates(d)
        spec = _read_json(d / "spec.json") or {}
        items.append({
            **meta,
            "id": d.name,
            "candidate_count": len(cands),
            "has_spec": bool(spec.get("active")),
            "has_lyrics": (d / "lyrics.md").is_file() and bool((d / "lyrics.md").read_text(encoding="utf-8").strip()),
            "has_abc": (d / "score.abc").is_file() and bool((d / "score.abc").read_text(encoding="utf-8").strip()),
            "has_final": bool(meta.get("adopted_candidate")),
            "has_cover": get_final_cover_path(d) is not None,
            "summary": (spec.get("active") or {}).get("pitch_summary", ""),
        })
    items.sort(key=lambda x: x.get("updated_at") or "", reverse=True)
    return items


def list_candidates(song_dir: Path) -> list[dict[str, Any]]:
    cdir = song_dir / "candidates"
    if not cdir.is_dir():
        return []
    out: list[tuple[str, float, dict[str, Any]]] = []
    for meta_file in cdir.glob("*.json"):
        info = _read_json(meta_file)
        if not isinstance(info, dict):
            continue
        audio_name = info.get("audio_file") or ""
        audio_path = cdir / audio_name if audio_name else None
        if audio_path and audio_path.is_file():
            # 以建立時間＋音檔 mtime 排序，避免修改評分/筆記時把舊版頂成「最新一版」
            out.append((str(info.get("created_at") or ""), audio_path.stat().st_mtime, info))
    out.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [x[2] for x in out]


def load_song(song_id: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    sdir = safe_song_dir(song_id, cfg)
    meta = _read_json(sdir / "song.json")
    if not isinstance(meta, dict):
        raise FileNotFoundError(f"找不到歌曲：{song_id}")
    brief = (sdir / "brief.md").read_text(encoding="utf-8") if (sdir / "brief.md").is_file() else ""
    spec = _read_json(sdir / "spec.json", {"proposals": [], "active": None})
    lyrics = (sdir / "lyrics.md").read_text(encoding="utf-8") if (sdir / "lyrics.md").is_file() else ""
    abc = (sdir / "score.abc").read_text(encoding="utf-8") if (sdir / "score.abc").is_file() else ""
    audit = _read_json(sdir / "audit.json", None)
    history = _read_json(sdir / "feedback_history.json", [])
    tdir = sdir / ".studio" / "trash"
    trashed_cnt = len(list(tdir.glob("cand_*.json"))) if tdir.is_dir() else 0
    trashed_cov_cnt = len(list(tdir.glob("cov_*.json"))) if tdir.is_dir() else 0
    cover_prompt = (sdir / "cover_prompt.txt").read_text(encoding="utf-8").strip() if (sdir / "cover_prompt.txt").is_file() else ""
    return {
        "meta": {**meta, "id": song_id},
        "brief": brief.strip(),
        "spec": spec,
        "lyrics": lyrics.strip(),
        "abc": abc.strip(),
        "audit": audit,
        "candidates": list_candidates(sdir),
        "covers": list_covers(sdir),
        "has_cover": get_final_cover_path(sdir) is not None,
        "cover_prompt": cover_prompt,
        "trashed_candidates_count": trashed_cnt,
        "trashed_covers_count": trashed_cov_cnt,
        "feedback_history": history,
    }


def _touch_meta(song_dir: Path, **updates: Any) -> dict[str, Any]:
    with _song_lock(song_dir.name):
        meta = _read_json(song_dir / "song.json") or {}
        meta.update(updates)
        meta["updated_at"] = now_iso()
        _write_json(song_dir, "song.json", meta)
        return meta


def save_brief(
    song_id: str,
    title: str,
    brief: str,
    lang: str,
    duration_preset: str,
    engine: str,
    style_ids: list[str] | None = None,
    mood_id: str | None = None,
    reference_id: str | None = None,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    sdir = _require_song_dir(song_id, cfg)
    _write_text(sdir, "brief.md", (brief or "").strip() + "\n")
    updates: dict[str, Any] = {
        "title": (title or "未命名歌曲").strip(),
        "lang": lang,
        "duration_preset": duration_preset,
        "engine": engine,
    }
    if style_ids is not None:
        updates["style_ids"] = list(style_ids)
    if mood_id is not None:
        updates["mood_id"] = mood_id
    if reference_id is not None:
        updates["reference_id"] = reference_id
    _touch_meta(sdir, **updates)
    return load_song(song_id, cfg)


def save_spec(song_id: str, spec_data: dict[str, Any], cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    sdir = _require_song_dir(song_id, cfg)
    _write_json(sdir, "spec.json", spec_data)
    _touch_meta(sdir, stage="plan")
    return load_song(song_id, cfg)


def save_lyrics(song_id: str, lyrics: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    sdir = _require_song_dir(song_id, cfg)
    _write_text(sdir, "lyrics.md", (lyrics or "").strip() + "\n")
    _touch_meta(sdir, stage="lyrics")
    return load_song(song_id, cfg)


def save_abc(song_id: str, abc: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    sdir = _require_song_dir(song_id, cfg)
    _write_text(sdir, "score.abc", (abc or "").strip() + "\n")
    _touch_meta(sdir)
    return load_song(song_id, cfg)


def save_audit(song_id: str, audit_data: dict[str, Any], cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    sdir = _require_song_dir(song_id, cfg)
    _write_json(sdir, "audit.json", audit_data)
    _touch_meta(sdir)
    return load_song(song_id, cfg)


def append_feedback(song_id: str, entry: dict[str, Any], cfg: dict[str, Any] | None = None) -> None:
    sdir = _require_song_dir(song_id, cfg)
    hist = _read_json(sdir / "feedback_history.json", [])
    hist.append({**entry, "at": now_iso()})
    _write_json(sdir, "feedback_history.json", hist[-50:])


def lock_draft_candidate(song_id: str, cand_id: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """將某版試聽稿鎖定為「推進至步驟 ⑤ 正式錄製」的參考稿（傳空字串則解除鎖定）。"""
    sdir = _require_song_dir(song_id, cfg)
    cid = validate_cand_id(cand_id) if (cand_id or "").strip() else ""
    if cid:
        if not (sdir / "candidates" / f"{cid}.json").is_file():
            raise FileNotFoundError("找不到指定的試聽稿")
    _touch_meta(sdir, locked_draft_id=cid, stage="render" if cid else "draft")
    return load_song(song_id, cfg)


def bump_draft_round(song_id: str, cfg: dict[str, Any] | None = None) -> int:
    """試聽輪次 +1，並回傳新輪次編號（Round 1, 2, 3...）。"""
    sdir = _require_song_dir(song_id, cfg)
    meta = _read_json(sdir / "song.json") or {}
    nxt = int(meta.get("draft_round") or 0) + 1
    _touch_meta(sdir, draft_round=nxt, stage="draft")
    return nxt


def _compute_waveform_peaks(audio_path: Path, bars: int = 120) -> list[float] | None:
    """使用本機 ffmpeg 預先計算 120 點正規化波形峰值（0.08–1.0），避免前端載入整份 FLAC 解碼。"""
    ff = shutil.which("ffmpeg")
    if not ff or not audio_path.is_file():
        return None
    try:
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        proc = subprocess.run(
            [ff, "-v", "error", "-i", str(audio_path), "-ac", "1", "-ar", "4000", "-f", "s16le", "-"],
            capture_output=True,
            timeout=25,
            creationflags=creationflags,
        )
        if proc.returncode != 0 or len(proc.stdout) < bars * 2:
            return None
        raw_bytes = proc.stdout[: (len(proc.stdout) // 2) * 2]
        samples = array.array("h")
        samples.frombytes(raw_bytes)
        n = len(samples)
        if n < bars:
            return None
        block = max(1, n // bars)
        step = max(1, block // 64)
        vals: list[float] = []
        max_v = 1.0
        for i in range(bars):
            s0 = i * block
            s1 = min(n, s0 + block)
            total = 0
            cnt = 0
            for j in range(s0, s1, step):
                v = samples[j]
                total += -v if v < 0 else v
                cnt += 1
            avg = (total / cnt) if cnt else 0.0
            vals.append(avg)
            if avg > max_v:
                max_v = avg
        return [round(max(0.08, v / max_v), 3) for v in vals]
    except Exception:
        return None


def add_candidate(
    song_id: str,
    audio_bytes: bytes,
    ext: str,
    meta_info: dict[str, Any],
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    with _song_lock(song_id):
        sdir = _require_song_dir(song_id, cfg)
        cdir = sdir / "candidates"
        cdir.mkdir(parents=True, exist_ok=True)
        cid = f"cand_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:5]}"
        clean_ext = (ext or ".flac").lstrip(".")
        audio_file = f"{cid}.{clean_ext}"
        audio_path = cdir / audio_file
        write_bytes_atomic(audio_path, audio_bytes)
        peaks = meta_info.get("peaks")
        if not peaks:
            peaks = _compute_waveform_peaks(audio_path)
        record = {
            "id": cid,
            "audio_file": audio_file,
            "created_at": now_iso(),
            "rating": 0,
            "note": "",
            **meta_info,
        }
        if peaks:
            record["peaks"] = peaks
        config.write_atomic(cdir / f"{cid}.json", json.dumps(record, ensure_ascii=False, indent=2) + "\n")
        _touch_meta(sdir, stage="draft" if meta_info.get("is_draft") else "render")
        return record


def rate_candidate(song_id: str, cand_id: str, rating: int, note: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cid = validate_cand_id(cand_id)
    sdir = safe_song_dir(song_id, cfg)
    meta_path = sdir / "candidates" / f"{cid}.json"
    info = _read_json(meta_path)
    if not isinstance(info, dict):
        raise FileNotFoundError("找不到候選版本")
    info["rating"] = max(0, min(5, int(rating)))
    info["note"] = (note or "").strip()
    config.write_atomic(meta_path, json.dumps(info, ensure_ascii=False, indent=2) + "\n")
    return info


def restore_candidate_snapshot(song_id: str, cand_id: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """從候選版本快照回溯歌詞與 Style Prompt／樂理規格（原檔自動備份）。"""
    cid = validate_cand_id(cand_id)
    sdir = _require_song_dir(song_id, cfg)
    info = _read_json(sdir / "candidates" / f"{cid}.json")
    if not isinstance(info, dict):
        raise FileNotFoundError("找不到候選版本")
    restored_parts: list[str] = []
    lyr = str(info.get("lyrics_snapshot") or "").strip()
    if lyr:
        _write_text(sdir, "lyrics.md", lyr + "\n")
        restored_parts.append("歌詞")
    sty = str(info.get("style_prompt") or "").strip()
    spec = _read_json(sdir / "spec.json", {"proposals": [], "active": None})
    active = spec.get("active") if isinstance(spec, dict) else None
    if isinstance(active, dict) and (sty or info.get("bpm") or info.get("key")):
        if sty:
            active["style_prompt"] = sty
            restored_parts.append("Style Prompt")
        th = active.get("theory")
        if isinstance(th, dict):
            if info.get("bpm"):
                th["bpm"] = info["bpm"]
            if info.get("key"):
                th["key"] = info["key"]
        spec["active"] = active
        _write_json(sdir, "spec.json", spec)
    if not restored_parts:
        raise ValueError("這個候選版本沒有儲存可回溯的歌詞或 Style Prompt 快照。")
    append_feedback(
        song_id,
        {
            "feedback": f"回溯候選版本 {cid}",
            "change_summary": f"已從候選版本（Seed {info.get('seed') or '-'}）回溯：{'、'.join(restored_parts)}",
            "title": f"⏪ 回溯快照（{'＋'.join(restored_parts)}）",
        },
        cfg=cfg,
    )
    return load_song(song_id, cfg)


TRASH_RETENTION_DAYS = 7


def _cleanup_old_trash(song_dir: Path) -> None:
    tdir = song_dir / ".studio" / "trash"
    if not tdir.is_dir():
        return
    cutoff = time.time() - TRASH_RETENTION_DAYS * 86400
    for p in list(tdir.iterdir()):
        try:
            if p.stat().st_mtime < cutoff:
                p.unlink()
        except OSError:
            pass


def delete_candidate(song_id: str, cand_id: str, cfg: dict[str, Any] | None = None) -> bool:
    """N2 & A-02 修正：刪除候選時先移入 .studio/trash/（保留 7 天），定稿與已鎖定試聽稿皆不可刪。"""
    cid = validate_cand_id(cand_id)
    sdir = _require_song_dir(song_id, cfg)
    meta = _read_json(sdir / "song.json") or {}
    if meta.get("adopted_candidate") == cid:
        raise ValueError("這個版本目前是已採用的定稿，無法刪除。請先採用其他版本再刪除。")
    if meta.get("locked_draft_id") == cid:
        raise ValueError("這個版本目前是步驟 ⑤ 已鎖定的參考試聽稿，請先解除鎖定再刪除。")
    cdir = sdir / "candidates"
    tdir = sdir / ".studio" / "trash"
    tdir.mkdir(parents=True, exist_ok=True)
    _cleanup_old_trash(sdir)
    removed = False
    for p in list(cdir.glob(f"{cid}.*")):
        try:
            shutil.move(str(p), str(tdir / p.name))
            removed = True
        except OSError:
            pass
    return removed


def prune_candidates(song_id: str, cfg: dict[str, Any] | None = None) -> int:
    """N2 & A-02 修正：清理舊版時永遠保留「最新一版」、已鎖定試聽稿、所有已評分版本與已定稿版本。"""
    sdir = _require_song_dir(song_id, cfg)
    meta = _read_json(sdir / "song.json") or {}
    adopted = meta.get("adopted_candidate") or ""
    locked = meta.get("locked_draft_id") or ""
    cands = list_candidates(sdir)
    newest_id = cands[0].get("id") if cands else ""
    removed = 0
    for c in cands:
        cid = c.get("id") or ""
        if not cid or cid in (adopted, locked, newest_id) or int(c.get("rating") or 0) > 0:
            continue
        if delete_candidate(song_id, cid, cfg=cfg):
            removed += 1
    return removed


def export_song_zip(
    song_id: str,
    audio_format: str = "mp3",
    cand_id: str = "",
    allow_draft: bool = False,
    cfg: dict[str, Any] | None = None,
) -> tuple[bytes, str, dict[str, str]]:
    """N1 & N3 & A-03 修正：匯出時優先使用該音檔對應的快照；指定不存在的 cand_id 直接報錯，無母帶時除非 allow_draft=True 不偷匯草稿。"""
    sdir = safe_song_dir(song_id, cfg)
    song = load_song(song_id, cfg)
    meta = song["meta"]
    safe_title = _SAFE_SLUG_RE.sub("_", meta.get("title") or song_id).strip("_")[:40] or "song"

    src_audio: Path | None = None
    snap: dict[str, Any] = {}
    source_kind = ""

    if cand_id:
        cid = validate_cand_id(cand_id)
        for ext in ("flac", "wav", "mp3", "ogg", "opus"):
            p = sdir / "candidates" / f"{cid}.{ext}"
            if p.is_file():
                src_audio = p
                snap = _read_json(sdir / "candidates" / f"{cid}.json") or {}
                source_kind = f"candidate:{cid}"
                break
        if src_audio is None:
            raise FileNotFoundError(f"找不到指定的候選版本：{cid}")
    if src_audio is None:
        for ext in ("flac", "wav", "mp3", "ogg", "opus"):
            p = sdir / "final" / f"master.{ext}"
            if p.is_file():
                src_audio = p
                snap = _read_json(sdir / "final" / "master.json") or {}
                source_kind = "final"
                break
    if src_audio is None:
        # A-03 修正：無定稿時優先挑「最新正式母帶 (not is_draft)」；若只有草稿則需明確 allow_draft=True
        cands = song.get("candidates") or []
        masters = [c for c in cands if not c.get("is_draft")]
        pick = masters[0] if masters else (cands[0] if (allow_draft and cands) else None)
        if pick:
            p = sdir / "candidates" / pick["audio_file"]
            if p.is_file():
                src_audio = p
                snap = pick
                prefix = "latest_master" if not pick.get("is_draft") else "latest_draft"
                source_kind = f"{prefix}:{pick.get('id', '')}"
        elif cands and not allow_draft:
            raise FileNotFoundError("目前僅有試聽草稿，尚未產出正式母帶；若確定要匯出試聽稿，請勾選／加上 allow_draft=true。")
    if src_audio is None:
        raise FileNotFoundError("這首歌還沒有任何渲染好的音檔可匯出。")

    fmt = (audio_format or "mp3").lower()
    audio_bytes = src_audio.read_bytes()
    out_ext = src_audio.suffix.lstrip(".") or "flac"
    format_fallback = False

    cover_path = get_final_cover_path(sdir)
    if fmt == "mp3" and out_ext != "mp3":
        ffmpeg_bin = shutil.which("ffmpeg")
        if ffmpeg_bin:
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tf:
                tmp_mp3 = tf.name
            try:
                creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                ff_cmd = [ffmpeg_bin, "-y", "-v", "error", "-i", str(src_audio)]
                if cover_path is not None:
                    ff_cmd += [
                        "-i", str(cover_path),
                        "-map", "0:a", "-map", "1:v",
                        "-b:a", "320k", "-c:v", "mjpeg",
                        "-id3v2_version", "3",
                        "-metadata:s:v", "title=Album cover",
                        "-metadata:s:v", "comment=Cover (front)",
                        "-metadata", f"title={meta.get('title') or safe_title}",
                        tmp_mp3,
                    ]
                else:
                    ff_cmd += ["-b:a", "320k", "-metadata", f"title={meta.get('title') or safe_title}", tmp_mp3]
                proc = subprocess.run(
                    ff_cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=60,
                    creationflags=creationflags,
                )
                if proc.returncode != 0 and cover_path is not None:
                    # 若封面內嵌失敗，自動降級為純音訊 320k MP3
                    proc = subprocess.run(
                        [ffmpeg_bin, "-y", "-v", "error", "-i", str(src_audio), "-b:a", "320k", tmp_mp3],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        timeout=60,
                        creationflags=creationflags,
                    )
                if proc.returncode == 0 and Path(tmp_mp3).is_file():
                    audio_bytes = Path(tmp_mp3).read_bytes()
                    out_ext = "mp3"
                else:
                    format_fallback = True
            finally:
                try:
                    os.unlink(tmp_mp3)
                except OSError:
                    pass
        else:
            format_fallback = True

    # N1 關鍵修正：使用該候選／定稿渲染當時的快照，而不是被後續修改蓋掉的現行版本
    active = (song.get("spec") or {}).get("active") or {}
    th = active.get("theory") or {}
    snap_lyrics = (snap.get("lyrics_snapshot") if isinstance(snap.get("lyrics_snapshot"), str) and snap.get("lyrics_snapshot").strip() else song.get("lyrics", "")) or ""
    snap_style = snap.get("style_prompt") or active.get("style_prompt", "")
    snap_bpm = snap.get("bpm") or th.get("bpm", "")
    snap_key = snap.get("key") or th.get("key", "")
    snap_seed = snap.get("seed", "")
    snap_engine = snap.get("engine", "")

    info_md = (
        f"# {meta.get('title', safe_title)}\n\n"
        f"- 匯出來源：{source_kind}\n"
        f"- 語言：{meta.get('lang', '')} | 引擎：{snap_engine} | Seed：{snap_seed}\n"
        f"- BPM：{snap_bpm} | 調性：{snap_key} | 拍號：{th.get('time_signature', '')}\n"
        f"- 風格摘要：{active.get('pitch_summary', '')}\n"
        f"- 渲染當時的英文 Style Prompt：{snap_style}\n\n"
        f"## 原始創意簡報\n\n{song.get('brief', '')}\n"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{safe_title}.{out_ext}", audio_bytes)
        if snap_lyrics:
            zf.writestr(f"{safe_title}_lyrics.txt", snap_lyrics + "\n")
        zf.writestr(f"{safe_title}_info.md", info_md)
        if song.get("abc"):
            zf.writestr(f"{safe_title}_score.abc", song["abc"] + "\n")
        if cover_path is not None and cover_path.is_file():
            zf.writestr(f"{safe_title}_cover{cover_path.suffix or '.png'}", cover_path.read_bytes())

    export_meta = {
        "source": source_kind,
        "format": out_ext,
        "fallback": "1" if format_fallback else "0",
    }
    return buf.getvalue(), f"{safe_title}_{out_ext}.zip", export_meta


def _resolve_export_audio(
    sdir: Path,
    song: dict[str, Any],
    cand_id: str = "",
    allow_draft: bool = False,
) -> tuple[Path, dict[str, Any], str]:
    """共用匯出音檔定位邏輯：指定候選 → 定稿母帶 → 最新正式母帶 → (allow_draft)最新試聽稿。"""
    if cand_id:
        cid = validate_cand_id(cand_id)
        for ext in ("flac", "wav", "mp3", "ogg", "opus"):
            p = sdir / "candidates" / f"{cid}.{ext}"
            if p.is_file():
                return p, (_read_json(sdir / "candidates" / f"{cid}.json") or {}), f"candidate:{cid}"
        raise FileNotFoundError(f"找不到指定的候選版本：{cid}")

    for ext in ("flac", "wav", "mp3", "ogg", "opus"):
        p = sdir / "final" / f"master.{ext}"
        if p.is_file():
            return p, (_read_json(sdir / "final" / "master.json") or {}), "final"

    cands = song.get("candidates") or []
    masters = [c for c in cands if not c.get("is_draft")]
    pick = masters[0] if masters else (cands[0] if (allow_draft and cands) else None)
    if pick:
        p = sdir / "candidates" / pick["audio_file"]
        if p.is_file():
            prefix = "latest_master" if not pick.get("is_draft") else "latest_draft"
            return p, pick, f"{prefix}:{pick.get('id', '')}"
    elif cands and not allow_draft:
        raise FileNotFoundError("目前僅有試聽草稿，尚未產出正式母帶；若確定要匯出試聽稿，請勾選／加上 allow_draft=true。")
    raise FileNotFoundError("這首歌還沒有任何渲染好的音檔可匯出。")


def build_youtube_metadata(
    song_id: str,
    cand_id: str = "",
    allow_draft: bool = False,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """自動組合 YouTube / YouTube Music 上架用標題、含歌詞說明欄與推薦標籤。"""
    sdir = safe_song_dir(song_id, cfg)
    song = load_song(song_id, cfg)
    meta = song["meta"]
    raw_title = (meta.get("title") or song_id).strip()

    snap: dict[str, Any] = {}
    source_kind = "none"
    try:
        _, snap, source_kind = _resolve_export_audio(sdir, song, cand_id=cand_id, allow_draft=allow_draft)
    except FileNotFoundError:
        pass

    active = (song.get("spec") or {}).get("active") or {}
    th = active.get("theory") or {}
    snap_lyrics = (
        snap.get("lyrics_snapshot")
        if isinstance(snap.get("lyrics_snapshot"), str) and snap.get("lyrics_snapshot").strip()
        else song.get("lyrics", "")
    ) or ""
    snap_style = str(snap.get("style_prompt") or active.get("style_prompt") or "").strip()
    snap_bpm = snap.get("bpm") or th.get("bpm") or ""
    snap_key = snap.get("key") or th.get("key") or ""
    pitch = str(active.get("pitch_summary") or "").strip()

    yt_title = f"{raw_title}｜原創音樂 (Official Audio)"
    desc_lines: list[str] = [f"🎵 {raw_title}"]
    if pitch:
        desc_lines.append("")
        desc_lines.append(pitch)

    spec_parts = []
    if snap_bpm:
        spec_parts.append(f"BPM: {snap_bpm}")
    if snap_key:
        spec_parts.append(f"Key: {snap_key}")
    if meta.get("lang"):
        spec_parts.append(f"Language: {meta['lang']}")
    if spec_parts:
        desc_lines.append("")
        desc_lines.append(" | ".join(spec_parts))

    if snap_lyrics.strip():
        desc_lines.append("")
        desc_lines.append("【歌詞 Lyrics】")
        desc_lines.append(snap_lyrics.strip())

    desc_lines.extend([
        "",
        "────────────────────",
        "本作品由創作者發想企劃與詞曲微調，搭配 Audio Studio 本機 AI 音樂工作台製作。",
        "#原創音樂 #AIMusic #OriginalSong #AudioStudio",
    ])

    tag_list = [raw_title, "原創音樂", "AI音樂", "AI Music", "Original Song", "Audio Studio"]
    for tok in re.split(r"[,，;/|]+", snap_style):
        t = tok.strip()
        if 2 <= len(t) <= 28 and t not in tag_list:
            tag_list.append(t)
        if len(tag_list) >= 14:
            break

    cover_path = get_final_cover_path(sdir)
    if cover_path is None:
        covers = song.get("covers") or []
        if covers:
            cand_cov = sdir / "covers" / covers[0].get("image_file", "")
            if cand_cov.is_file():
                cover_path = cand_cov

    return {
        "title": yt_title,
        "description": "\n".join(desc_lines),
        "tags": ", ".join(tag_list),
        "source": source_kind,
        "has_cover": cover_path is not None,
        "has_ffmpeg": bool(shutil.which("ffmpeg")),
        "category_tip": "上傳時在 YouTube Studio 將類別設為「音樂 (Music)」，影片就會自動收錄進 YouTube Music 搜尋結果。",
    }


def export_youtube_mp4(
    song_id: str,
    cand_id: str = "",
    allow_draft: bool = False,
    aspect: str = "16:9",
    cfg: dict[str, Any] | None = None,
) -> tuple[bytes, str, dict[str, str]]:
    """使用本機 ffmpeg 將正式母帶與正式封面合成 YouTube 1080p MP4（16:9 橫式或 9:16 Shorts 直式）。"""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("找不到 ffmpeg，無法合成 YouTube MP4 影片（請先安裝 ffmpeg 並加入系統 PATH）。")

    sdir = safe_song_dir(song_id, cfg)
    song = load_song(song_id, cfg)
    meta = song["meta"]
    safe_title = _SAFE_SLUG_RE.sub("_", meta.get("title") or song_id).strip("_")[:40] or "song"
    src_audio, _, source_kind = _resolve_export_audio(sdir, song, cand_id=cand_id, allow_draft=allow_draft)

    use_vertical = str(aspect or "16:9").strip() == "9:16"
    w, h = (1080, 1920) if use_vertical else (1920, 1080)
    aspect_tag = "shorts_9x16" if use_vertical else "1080p"

    cover_path = get_final_cover_path(sdir)
    if cover_path is None:
        covers = song.get("covers") or []
        if covers:
            cand_cov = sdir / "covers" / covers[0].get("image_file", "")
            if cand_cov.is_file():
                cover_path = cand_cov

    with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tf:
        tmp_mp4 = tf.name

    try:
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        if cover_path is not None and cover_path.is_file():
            # 高斯模糊滿版底圖 + 居中銳利封面，無論 1:1 / 16:9 / 9:16 封面皆無黑邊
            vf = (
                f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,"
                f"crop={w}:{h},boxblur=25:5,eq=brightness=-0.12[bg];"
                f"[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease[fg];"
                f"[bg][fg]overlay=(W-w)/2:(H-h)/2,format=yuv420p[vout]"
            )
            cmd = [
                ffmpeg_bin, "-y", "-v", "error",
                "-loop", "1", "-framerate", "2", "-i", str(cover_path),
                "-i", str(src_audio),
                "-filter_complex", vf,
                "-map", "[vout]", "-map", "1:a",
                "-c:v", "libx264", "-tune", "stillimage", "-crf", "20", "-r", "2",
                "-c:a", "aac", "-b:a", "320k", "-ar", "48000",
                "-shortest", "-movflags", "+faststart",
                tmp_mp4,
            ]
        else:
            cmd = [
                ffmpeg_bin, "-y", "-v", "error",
                "-f", "lavfi", "-i", f"color=c=#141824:s={w}x{h}:r=2",
                "-i", str(src_audio),
                "-map", "0:v", "-map", "1:a",
                "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p", "-crf", "20", "-r", "2",
                "-c:a", "aac", "-b:a", "320k", "-ar", "48000",
                "-shortest", "-movflags", "+faststart",
                tmp_mp4,
            ]

        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=180,
            creationflags=creationflags,
        )
        if proc.returncode != 0 or not Path(tmp_mp4).is_file():
            err = proc.stderr.decode("utf-8", "replace")[:260]
            raise RuntimeError(f"ffmpeg 合成 YouTube MP4 失敗：{err}")
        mp4_bytes = Path(tmp_mp4).read_bytes()
    finally:
        try:
            os.unlink(tmp_mp4)
        except OSError:
            pass

    return mp4_bytes, f"{safe_title}_youtube_{aspect_tag}.mp4", {
        "source": source_kind,
        "aspect": "9:16" if use_vertical else "16:9",
        "has_cover": "1" if cover_path is not None else "0",
    }


def adopt_candidate(song_id: str, cand_id: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """採用定稿：把候選音檔與當時的詞曲快照複製到 final/（並清理不同副檔名的舊 master.* 防殘留 MD-06）。"""
    cid = validate_cand_id(cand_id)
    sdir = _require_song_dir(song_id, cfg)
    cdir = sdir / "candidates"
    info = _read_json(cdir / f"{cid}.json")
    if not isinstance(info, dict):
        raise FileNotFoundError("找不到候選版本")
    audio_src = cdir / info["audio_file"]
    if not audio_src.is_file():
        raise FileNotFoundError("候選音檔不存在")
    fdir = sdir / "final"
    fdir.mkdir(parents=True, exist_ok=True)
    ext = audio_src.suffix or ".flac"
    dst_audio = fdir / f"master{ext}"
    # MD-06 修正：備份並清理所有既有 master.<audio_ext>（包含不同副檔名的舊定稿），避免殘留誤讀
    for old_ext in ("flac", "wav", "mp3", "ogg", "opus"):
        old_p = fdir / f"master.{old_ext}"
        if old_p.is_file():
            backup_file(sdir, f"final/master.{old_ext}")
            if old_p != dst_audio:
                try:
                    old_p.unlink()
                except OSError:
                    pass
    shutil.copy2(audio_src, dst_audio)
    _write_json(sdir, "final/master.json", {**info, "adopted_at": now_iso()})
    _touch_meta(sdir, stage="final", adopted_candidate=cand_id)
    return load_song(song_id, cfg)


def delete_song(song_id: str, cfg: dict[str, Any] | None = None) -> None:
    """UX-08 修正：刪除歌曲改移至 <library>/.trash/ 回收桶，不再永久 rmtree。"""
    sdir = safe_song_dir(song_id, cfg)
    if sdir.is_dir():
        trash_root = library_dir(cfg) / ".trash"
        trash_root.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        dst = trash_root / f"{sdir.name}_{stamp}"
        shutil.move(str(sdir), str(dst))


def _safe_trash_song_dir(trash_id: str, cfg: dict[str, Any] | None = None) -> Path:
    tid = (trash_id or "").strip()
    if not tid or "/" in tid or "\\" in tid or ".." in tid or tid in (".", ".."):
        raise ValueError("無效的回收桶項目 ID")
    troot = (library_dir(cfg) / ".trash").resolve()
    p = (troot / tid).resolve()
    try:
        p.relative_to(troot)
    except ValueError:
        raise ValueError("非法的回收桶路徑")
    return p


def list_trashed_songs(cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """列出 <library>/.trash/ 中可還原的軟刪除歌曲。"""
    troot = library_dir(cfg) / ".trash"
    if not troot.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for p in troot.iterdir():
        if not p.is_dir():
            continue
        meta = _read_json(p / "song.json")
        if not isinstance(meta, dict):
            continue
        try:
            mtime = p.stat().st_mtime
        except OSError:
            mtime = 0.0
        out.append({
            "trash_id": p.name,
            "song_id": meta.get("id") or p.name,
            "title": meta.get("title") or p.name,
            "stage": meta.get("stage") or "brief",
            "candidate_count": len(list_candidates(p)),
            "deleted_at": time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime)) if mtime else "",
            "_mtime": mtime,
        })
    out.sort(key=lambda x: x.get("_mtime", 0.0), reverse=True)
    for item in out:
        item.pop("_mtime", None)
    return out


def restore_trashed_song(trash_id: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """從 <library>/.trash/ 還原歌曲專案；若同名目錄已存在，自動加上後綴避免覆蓋。"""
    src = _safe_trash_song_dir(trash_id, cfg)
    if not src.is_dir() or not (src / "song.json").is_file():
        raise FileNotFoundError("找不到指定的回收桶歌曲")
    meta = _read_json(src / "song.json") or {}
    base_id = str(meta.get("id") or re.sub(r"_\d{8}_\d{6}$", "", src.name)).strip()
    if not base_id or "/" in base_id or "\\" in base_id or ".." in base_id:
        base_id = f"restored_{time.strftime('%Y%m%d_%H%M%S')}"
    root = library_dir(cfg)
    target_id = base_id
    if (root / target_id).exists():
        target_id = f"{base_id}_r{int(time.time()) % 10000}"
    dst = root / target_id
    shutil.move(str(src), str(dst))
    if meta.get("id") != target_id:
        meta["id"] = target_id
        meta["updated_at"] = now_iso()
        config.write_atomic(dst / "song.json", json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    return load_song(target_id, cfg)


def purge_trashed_song(trash_id: str, cfg: dict[str, Any] | None = None) -> bool:
    """永久刪除回收桶中的單一歌曲。"""
    src = _safe_trash_song_dir(trash_id, cfg)
    if not src.is_dir():
        return False
    shutil.rmtree(src, ignore_errors=True)
    return not src.exists()


def list_trashed_candidates(song_id: str, cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """列出單曲 .studio/trash/ 內可還原的候選音檔。"""
    sdir = _require_song_dir(song_id, cfg)
    tdir = sdir / ".studio" / "trash"
    if not tdir.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for p in tdir.glob("cand_*.json"):
        info = _read_json(p)
        if not isinstance(info, dict):
            continue
        af = info.get("audio_file") or ""
        if not af or not (tdir / af).is_file():
            continue
        try:
            mtime = (tdir / af).stat().st_mtime
        except OSError:
            mtime = 0.0
        items.append({
            **info,
            "deleted_at": time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime)) if mtime else "",
            "_mtime": mtime,
        })
    items.sort(key=lambda x: x.get("_mtime", 0.0), reverse=True)
    for it in items:
        it.pop("_mtime", None)
    return items


def restore_trashed_candidate(song_id: str, cand_id: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """把 .studio/trash/ 中的候選版本（音檔 + JSON）還原回 candidates/。"""
    cid = validate_cand_id(cand_id)
    sdir = _require_song_dir(song_id, cfg)
    tdir = sdir / ".studio" / "trash"
    cdir = sdir / "candidates"
    cdir.mkdir(parents=True, exist_ok=True)
    files = list(tdir.glob(f"{cid}.*"))
    if not files:
        raise FileNotFoundError("回收桶中找不到此候選版本")
    for p in files:
        shutil.move(str(p), str(cdir / p.name))
    info = _read_json(cdir / f"{cid}.json")
    if not isinstance(info, dict):
        raise FileNotFoundError("還原後缺少候選詮釋資料")
    return info


# ---------------------------------------------------------------------------
# MOSS-Image 專輯封面管理（covers/ 候選與 final/cover.png 定稿）
# ---------------------------------------------------------------------------
_SAFE_COV_ID_RE = re.compile(r"^cov_\d{8}_\d{6}_[a-f0-9]{5}$")


def validate_cover_id(cov_id: str) -> str:
    cid = (cov_id or "").strip()
    if not _SAFE_COV_ID_RE.match(cid):
        raise ValueError(f"無效的封面版本 ID：{cov_id!r}")
    return cid


def get_final_cover_path(song_dir: Path) -> Path | None:
    fdir = song_dir / "final"
    for ext in ("png", "webp", "jpg", "jpeg"):
        p = fdir / f"cover.{ext}"
        if p.is_file():
            return p
    return None


def list_covers(song_dir: Path) -> list[dict[str, Any]]:
    cdir = song_dir / "covers"
    if not cdir.is_dir():
        return []
    out: list[tuple[str, float, dict[str, Any]]] = []
    for meta_file in cdir.glob("cov_*.json"):
        info = _read_json(meta_file)
        if not isinstance(info, dict):
            continue
        img_name = info.get("image_file") or ""
        img_path = cdir / img_name if img_name else None
        if img_path and img_path.is_file():
            out.append((str(info.get("created_at") or ""), img_path.stat().st_mtime, info))
    out.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [x[2] for x in out]


def save_cover_prompt(song_id: str, prompt_text: str, cfg: dict[str, Any] | None = None) -> str:
    sdir = _require_song_dir(song_id, cfg)
    cleaned = (prompt_text or "").strip()
    config.write_atomic(sdir / "cover_prompt.txt", cleaned + ("\n" if cleaned else ""))
    _touch_meta(sdir)
    return cleaned


def add_cover(song_id: str, image_bytes: bytes, ext: str, info: dict[str, Any], cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    with _song_lock(song_id):
        sdir = _require_song_dir(song_id, cfg)
        cdir = sdir / "covers"
        cdir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        cid = f"cov_{stamp}_{uuid.uuid4().hex[:5]}"
        safe_ext = (ext or ".png").lower()
        if not safe_ext.startswith("."):
            safe_ext = "." + safe_ext
        if safe_ext not in (".png", ".webp", ".jpg", ".jpeg"):
            safe_ext = ".png"
        img_name = f"{cid}{safe_ext}"
        write_bytes_atomic(cdir / img_name, image_bytes)
        rec = {
            "id": cid,
            "image_file": img_name,
            "created_at": now_iso(),
            **info,
        }
        config.write_atomic(cdir / f"{cid}.json", json.dumps(rec, ensure_ascii=False, indent=2) + "\n")
        _touch_meta(sdir)
        return rec


def adopt_cover(song_id: str, cov_id: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cid = validate_cover_id(cov_id)
    sdir = _require_song_dir(song_id, cfg)
    cdir = sdir / "covers"
    info = _read_json(cdir / f"{cid}.json")
    if not isinstance(info, dict):
        raise FileNotFoundError("找不到封面版本")
    img_src = cdir / info["image_file"]
    if not img_src.is_file():
        raise FileNotFoundError("封面圖片檔不存在")
    fdir = sdir / "final"
    fdir.mkdir(parents=True, exist_ok=True)
    ext = img_src.suffix or ".png"
    dst = fdir / f"cover{ext}"
    for old_ext in ("png", "webp", "jpg", "jpeg"):
        old_p = fdir / f"cover.{old_ext}"
        if old_p.is_file():
            backup_file(sdir, f"final/cover.{old_ext}")
            if old_p != dst:
                try:
                    old_p.unlink()
                except OSError:
                    pass
    shutil.copy2(img_src, dst)
    _write_json(sdir, "final/cover.json", {**info, "adopted_at": now_iso()})
    _touch_meta(sdir, adopted_cover=cid)
    return load_song(song_id, cfg)


def delete_cover(song_id: str, cov_id: str, cfg: dict[str, Any] | None = None) -> bool:
    cid = validate_cover_id(cov_id)
    sdir = _require_song_dir(song_id, cfg)
    meta = _read_json(sdir / "song.json") or {}
    if meta.get("adopted_cover") == cid:
        raise ValueError("這張圖片目前是正式封面，無法刪除。請先設其他版本為正式封面。")
    cdir = sdir / "covers"
    tdir = sdir / ".studio" / "trash"
    tdir.mkdir(parents=True, exist_ok=True)
    removed = False
    for p in list(cdir.glob(f"{cid}.*")):
        try:
            shutil.move(str(p), str(tdir / p.name))
            removed = True
        except OSError:
            pass
    return removed


def list_trashed_covers(song_id: str, cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """列出單曲 .studio/trash/ 內可還原的封面版本。"""
    sdir = _require_song_dir(song_id, cfg)
    tdir = sdir / ".studio" / "trash"
    if not tdir.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for p in tdir.glob("cov_*.json"):
        info = _read_json(p)
        if not isinstance(info, dict):
            continue
        imf = info.get("image_file") or ""
        if not imf or not (tdir / imf).is_file():
            continue
        try:
            mtime = (tdir / imf).stat().st_mtime
        except OSError:
            mtime = 0.0
        items.append({
            **info,
            "deleted_at": time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime)) if mtime else "",
            "_mtime": mtime,
        })
    items.sort(key=lambda x: x.get("_mtime", 0.0), reverse=True)
    for it in items:
        it.pop("_mtime", None)
    return items


def restore_trashed_cover(song_id: str, cov_id: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """把 .studio/trash/ 中的封面版本（圖檔 + JSON）還原回 covers/。"""
    cid = validate_cover_id(cov_id)
    sdir = _require_song_dir(song_id, cfg)
    tdir = sdir / ".studio" / "trash"
    cdir = sdir / "covers"
    cdir.mkdir(parents=True, exist_ok=True)
    files = list(tdir.glob(f"{cid}.*"))
    if not files:
        raise FileNotFoundError("回收桶中找不到此封面版本")
    for p in files:
        shutil.move(str(p), str(cdir / p.name))
    info = _read_json(cdir / f"{cid}.json")
    if not isinstance(info, dict):
        raise FileNotFoundError("還原後缺少封面詮釋資料")
    return info
