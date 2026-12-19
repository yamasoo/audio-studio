# -*- coding: utf-8 -*-
"""CS 分包式參考曲知識庫（Reference Packs）：
- 7 大內建跨領域經典包（data/ref_packs/*.json）
- 全球總音樂庫查證（MusicBrainz + Wikipedia + AnimeThemes.moe）
- 本機音檔單首／整個資料夾批次聲學分析（ffmpeg）
- 公開音樂 CSV（如 Spotify 聲學資料集）一鍵匯入建包
"""
from __future__ import annotations

import array
import csv
import io
import json
import math
import os
import random
import re
import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable

from . import config, providers, ref_seeds, theory

DATA_DIR = config.ROOT / "data"
PACKS_DIR = DATA_DIR / "ref_packs"
LEGACY_REFS_PATH = DATA_DIR / "references.json"
USER_PACK_ID = "pack_user_favs"
USER_AGENT = "AudioStudio/1.0 (local songwriting workbench)"

AUDIO_EXTS = {".mp3", ".flac", ".wav", ".ogg", ".m4a", ".opus"}
PITCH_CLASSES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]


def _pack_path(pack_id: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_-]+", "_", pack_id).strip("_") or "pack"
    return PACKS_DIR / f"{safe}.json"


def _save_pack(pack: dict[str, Any]) -> dict[str, Any]:
    PACKS_DIR.mkdir(parents=True, exist_ok=True)
    p = _pack_path(pack["id"])
    config.write_atomic(p, json.dumps(pack, ensure_ascii=False, indent=2) + "\n")
    return pack


SEED_SCHEMA_VERSION = 2


def _ensure_packs_bootstrapped() -> None:
    """MD-05 修正：若內建經典包不存在或版本低於 SEED_SCHEMA_VERSION，自動合併最新 provenance／field_confidence／調性修正，並保留使用者 favorite 與 enabled 設定。"""
    PACKS_DIR.mkdir(parents=True, exist_ok=True)
    for seed in ref_seeds.CLASSIC_PACKS:
        p = _pack_path(seed["id"])
        if not p.is_file():
            _save_pack({**seed, "seed_version": SEED_SCHEMA_VERSION})
            continue
        try:
            existing = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            _save_pack({**seed, "seed_version": SEED_SCHEMA_VERSION})
            continue
        if int(existing.get("seed_version") or 0) < SEED_SCHEMA_VERSION:
            fav_by_id = {
                t.get("id"): bool(t.get("favorite"))
                for t in (existing.get("tracks") or [])
                if isinstance(t, dict) and t.get("id")
            }
            seed_ids = {t["id"] for t in seed["tracks"]}
            merged_tracks = [
                {**t, "favorite": fav_by_id.get(t["id"], bool(t.get("favorite")))}
                for t in seed["tracks"]
            ]
            # 保留使用者手動加進該包的非種子曲目
            for t in (existing.get("tracks") or []):
                if isinstance(t, dict) and t.get("id") and t["id"] not in seed_ids:
                    merged_tracks.append(t)
            _save_pack({
                **seed,
                "enabled": bool(existing.get("enabled", True)),
                "seed_version": SEED_SCHEMA_VERSION,
                "tracks": merged_tracks,
            })

    user_p = _pack_path(USER_PACK_ID)
    if not user_p.is_file():
        migrated: list[dict[str, Any]] = []
        if LEGACY_REFS_PATH.is_file():
            try:
                old = json.loads(LEGACY_REFS_PATH.read_text(encoding="utf-8"))
                seed_ids = {t["id"] for pk in ref_seeds.CLASSIC_PACKS for t in pk["tracks"]}
                if isinstance(old, list):
                    for item in old:
                        if isinstance(item, dict) and item.get("id") not in seed_ids:
                            item.setdefault("era", "其他")
                            item.setdefault("favorite", True)
                            migrated.append(item)
            except Exception:
                pass
        _save_pack({
            "id": USER_PACK_ID,
            "name": "⭐ 我的查證與收藏包",
            "description": "透過網路查證或上傳音檔建立的個人參考曲卡片",
            "builtin": True,
            "enabled": True,
            "tracks": migrated,
        })


def list_packs() -> list[dict[str, Any]]:
    _ensure_packs_bootstrapped()
    packs: list[dict[str, Any]] = []
    for f in sorted(PACKS_DIR.glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("id"):
                tracks = data.get("tracks") or []
                packs.append({
                    "id": data["id"],
                    "name": data.get("name") or data["id"],
                    "description": data.get("description") or "",
                    "builtin": bool(data.get("builtin", False)),
                    "enabled": data.get("enabled", True) is not False,
                    "count": len(tracks),
                })
        except Exception:
            continue
    # 排序：我的收藏包在前，其次 7 大經典包，最後自建匯入包
    order = {USER_PACK_ID: 0}
    for idx, sp in enumerate(ref_seeds.CLASSIC_PACKS, 1):
        order[sp["id"]] = idx
    packs.sort(key=lambda x: (order.get(x["id"], 100), x["name"]))
    return packs


def load_pack(pack_id: str) -> dict[str, Any] | None:
    _ensure_packs_bootstrapped()
    p = _pack_path(pack_id)
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def toggle_pack(pack_id: str, enabled: bool) -> dict[str, Any]:
    pk = load_pack(pack_id)
    if not pk:
        raise FileNotFoundError(f"找不到曲庫包：{pack_id}")
    pk["enabled"] = bool(enabled)
    _save_pack(pk)
    return {"id": pk["id"], "enabled": pk["enabled"]}


def delete_pack(pack_id: str) -> bool:
    pk = load_pack(pack_id)
    if not pk or pk.get("builtin"):
        return False
    p = _pack_path(pack_id)
    if p.is_file():
        p.unlink()
        return True
    return False


def create_custom_pack(name: str, description: str, tracks: list[dict[str, Any]]) -> dict[str, Any]:
    _ensure_packs_bootstrapped()
    pid = "pack_" + uuid.uuid4().hex[:8]
    pack = {
        "id": pid,
        "name": (name or "自建參考曲包").strip(),
        "description": (description or "").strip(),
        "builtin": False,
        "enabled": True,
        "tracks": tracks,
    }
    return _save_pack(pack)


def load_references(pack_id: str = "", only_enabled: bool = True) -> list[dict[str, Any]]:
    _ensure_packs_bootstrapped()
    out: list[dict[str, Any]] = []
    for meta in list_packs():
        if pack_id and meta["id"] != pack_id:
            continue
        if only_enabled and not pack_id and not meta["enabled"]:
            continue
        pk = load_pack(meta["id"])
        if not pk:
            continue
        for t in pk.get("tracks") or []:
            if isinstance(t, dict):
                out.append({**t, "pack_id": pk["id"], "pack_name": pk.get("name", pk["id"])})
    return out


def query_references(
    *,
    pack_id: str = "",
    q: str = "",
    era: str = "",
    role: str = "",
    tempo: str = "",
    only_fav: bool = False,
) -> list[dict[str, Any]]:
    items = load_references(pack_id=pack_id, only_enabled=not bool(pack_id))
    ql = (q or "").strip().lower()
    out: list[dict[str, Any]] = []
    for r in items:
        if only_fav and not r.get("favorite"):
            continue
        if era and (r.get("era") or "") != era:
            continue
        if role and (r.get("role") or "") != role:
            continue
        bpm = int(r.get("bpm") or 100)
        if tempo == "slow" and bpm >= 90:
            continue
        if tempo == "mid" and not (90 <= bpm < 125):
            continue
        if tempo == "fast" and not (125 <= bpm < 155):
            continue
        if tempo == "extreme" and bpm < 155:
            continue
        if ql:
            hay = f"{r.get('title','')} {r.get('work','')} {r.get('artist','')} {r.get('mood_summary','')} {r.get('style_traits','')} {r.get('pack_name','')}".lower()
            if ql not in hay:
                continue
        out.append(r)
    return out


def roll_reference(**filters: Any) -> dict[str, Any] | None:
    pool = query_references(**filters)
    return random.choice(pool) if pool else None


def get_reference(ref_id: str) -> dict[str, Any] | None:
    if not ref_id:
        return None
    for item in load_references(only_enabled=False):
        if item.get("id") == ref_id:
            return item
    return None


def _normalize_track(ref: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(ref.get("id") or f"ref_{uuid.uuid4().hex[:8]}"),
        "title": str(ref.get("title") or "未命名參考曲").strip(),
        "work": str(ref.get("work") or "").strip(),
        "artist": str(ref.get("artist") or "").strip(),
        "era": str(ref.get("era") or "其他").strip(),
        "role": str(ref.get("role") or "單曲").strip(),
        "bpm": theory.clamp_bpm(ref.get("bpm") or 100),
        "key": "未偵測" if str(ref.get("key") or "").strip() in ("", "未偵測", "unknown") else theory.normalize_keyscale(str(ref.get("key"))),
        "time_signature": theory.normalize_timesig(str(ref.get("time_signature") or "4/4")),
        "energy_curve": [max(1, min(10, int(x))) for x in (ref.get("energy_curve") or [4, 5, 6, 8, 5, 7, 9, 4])][:12],
        "mood_summary": str(ref.get("mood_summary") or "").strip(),
        "style_traits": str(ref.get("style_traits") or "").strip(),
        "avoid": [str(x).strip() for x in (ref.get("avoid") or []) if str(x).strip()],
        "favorite": bool(ref.get("favorite", False)),
        "source": str(ref.get("source") or "manual"),
        "sources": [str(x).strip() for x in (ref.get("sources") or []) if str(x).strip()],
    }


def upsert_reference(ref: dict[str, Any], pack_id: str = "") -> dict[str, Any]:
    _ensure_packs_bootstrapped()
    target_pid = pack_id or str(ref.get("pack_id") or USER_PACK_ID)
    pk = load_pack(target_pid) or load_pack(USER_PACK_ID)
    assert pk is not None
    clean = _normalize_track(ref)
    tracks = pk.get("tracks") or []
    replaced = False
    for idx, old in enumerate(tracks):
        if old.get("id") == clean["id"]:
            tracks[idx] = clean
            replaced = True
            break
    if not replaced:
        tracks.insert(0, clean)
    pk["tracks"] = tracks
    _save_pack(pk)
    return {**clean, "pack_id": pk["id"], "pack_name": pk.get("name", pk["id"])}


def toggle_favorite(ref_id: str) -> dict[str, Any]:
    _ensure_packs_bootstrapped()
    for meta in list_packs():
        pk = load_pack(meta["id"])
        if not pk:
            continue
        for t in pk.get("tracks") or []:
            if t.get("id") == ref_id:
                t["favorite"] = not bool(t.get("favorite", False))
                _save_pack(pk)
                return {"id": ref_id, "favorite": t["favorite"]}
    raise FileNotFoundError("找不到參考曲")


def delete_reference(ref_id: str) -> bool:
    _ensure_packs_bootstrapped()
    for meta in list_packs():
        pk = load_pack(meta["id"])
        if not pk:
            continue
        before = len(pk.get("tracks") or [])
        pk["tracks"] = [t for t in (pk.get("tracks") or []) if t.get("id") != ref_id]
        if len(pk["tracks"]) != before:
            _save_pack(pk)
            return True
    return False


# ---------------------------------------------------------------------------
# 管道 A：全球總音樂庫查證（MusicBrainz + Wikipedia + AnimeThemes.moe）
# ---------------------------------------------------------------------------
def _http_get_json(url: str, timeout: float = 8.0) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def _search_wikipedia(query: str, lang: str = "zh") -> list[dict[str, str]]:
    qs = urllib.parse.urlencode({
        "action": "query",
        "list": "search",
        "srsearch": query,
        "srlimit": 3,
        "format": "json",
        "utf8": 1,
    })
    url = f"https://{lang}.wikipedia.org/w/api.php?{qs}"
    out: list[dict[str, str]] = []
    try:
        data = _http_get_json(url)
        hits = ((data.get("query") or {}).get("search") or [])[:3]
        for h in hits:
            title = h.get("title") or ""
            snippet = re.sub(r"<[^>]+>", "", h.get("snippet") or "")
            extract = snippet
            try:
                eqs = urllib.parse.urlencode({
                    "action": "query",
                    "prop": "extracts",
                    "exintro": 1,
                    "explaintext": 1,
                    "exchars": 600,
                    "titles": title,
                    "format": "json",
                })
                ed = _http_get_json(f"https://{lang}.wikipedia.org/w/api.php?{eqs}", timeout=6.0)
                pages = (ed.get("query") or {}).get("pages") or {}
                for pv in pages.values():
                    if pv.get("extract"):
                        extract = pv["extract"][:600]
                        break
            except Exception:
                pass
            out.append({"source": f"Wikipedia ({lang}): {title}", "title": title, "extract": extract})
    except Exception:
        pass
    return out


def _search_musicbrainz(query: str) -> list[dict[str, Any]]:
    qs = urllib.parse.urlencode({"query": query, "fmt": "json", "limit": 4})
    url = f"https://musicbrainz.org/ws/2/recording/?{qs}"
    out: list[dict[str, Any]] = []
    try:
        data = _http_get_json(url, timeout=8.0)
        for rec in (data.get("recordings") or [])[:4]:
            artists = [a.get("name", "") for a in (rec.get("artist-credit") or []) if isinstance(a, dict) and a.get("name")]
            tags = [t.get("name", "") for t in (rec.get("tags") or []) if isinstance(t, dict) and t.get("name")]
            out.append({
                "source": "MusicBrainz",
                "title": rec.get("title") or "",
                "artist": ", ".join(artists),
                "first_release_date": rec.get("first-release-date") or "",
                "tags": tags[:10],
            })
    except Exception:
        pass
    return out


def _search_animethemes(query: str) -> list[dict[str, Any]]:
    qs = urllib.parse.urlencode({"q": query, "include": "animethemes.song.artists", "page[size]": 2})
    url = f"https://api.animethemes.moe/anime?{qs}"
    out: list[dict[str, Any]] = []
    try:
        data = _http_get_json(url, timeout=6.0)
        for anime in (data.get("anime") or [])[:2]:
            aname = anime.get("name") or ""
            year = anime.get("year") or ""
            for th in (anime.get("animethemes") or [])[:6]:
                song = th.get("song") or {}
                artists = [a.get("name", "") for a in (song.get("artists") or []) if isinstance(a, dict)]
                out.append({
                    "source": "AnimeThemes.moe",
                    "anime": aname,
                    "year": year,
                    "type": th.get("slug") or th.get("type") or "",
                    "title": song.get("title") or "",
                    "artist": ", ".join(artists),
                })
    except Exception:
        pass
    return out


def lookup_web_reference(query: str, provider_id: str | None = None) -> dict[str, Any]:
    """從全球總音樂庫（MusicBrainz + Wikipedia + AnimeThemes.moe）查證並整理成參考曲草稿卡。"""
    q = (query or "").strip()
    if not q:
        raise ValueError("請輸入要查證的作品名或歌名")

    facts: list[dict[str, Any]] = []
    for lang in ("zh", "ja", "en"):
        facts.extend(_search_wikipedia(q, lang=lang))
        if len(facts) >= 4:
            break
    mb = _search_musicbrainz(q)
    at = _search_animethemes(q)

    sources_list = (
        [f["source"] for f in facts]
        + [f"MusicBrainz: {m['title']} ({m['artist']})" for m in mb if m.get("title")]
        + [f"AnimeThemes: {a['anime']} {a['type']} - {a['title']}" for a in at[:3] if a.get("title")]
    )

    system = """你是嚴謹的音樂資料查證員，負責把公開總音樂庫查回來的事實整理成「參考曲卡片」JSON。

最高鐵律：
1. **嚴禁看標題腦補**！必須依查證資料老實還原真實速度、配器與氛圍。
2. 明確區分 **OP / ED / BGM / 單曲**，並在 `era` 填入年代（`古典`、`70-80s`、`90s`、`00s`、`10s`、`20s` 之一）。
3. `style_traits` 用精準純英文描述真實配器、速度、唱腔與氛圍（不可出現作品專有名詞）。
4. `mood_summary` 用繁體中文大白話寫 1–2 句，讓外行使用者一眼確認是不是他要找的感覺。

只輸出 JSON：
{
  "title": "曲名",
  "work": "所屬作品或專輯",
  "artist": "演唱／作曲者",
  "era": "70-80s | 90s | 00s | 10s | 20s | 古典",
  "role": "OP | ED | BGM | 單曲",
  "bpm": 76,
  "key": "D minor",
  "time_signature": "4/4",
  "energy_curve": [2, 3, 4, 6, 4, 5, 7, 3],
  "mood_summary": "白話聽感摘要（繁體中文）",
  "style_traits": "Pure English musical characteristics (tempo, instruments, vocal style, mood, production).",
  "avoid": ["should avoid 1", "should avoid 2"]
}"""

    user = (
        f"【使用者想查證的參考曲】\n{q}\n\n"
        f"【Wikipedia 查證資料】\n{json.dumps(facts, ensure_ascii=False, indent=2)}\n\n"
        f"【MusicBrainz 查證資料】\n{json.dumps(mb, ensure_ascii=False, indent=2)}\n\n"
        f"【AnimeThemes.moe 查證資料】\n{json.dumps(at, ensure_ascii=False, indent=2)}\n\n"
        f"請嚴格根據以上查證事實整理成參考曲卡片 JSON："
    )

    raw_text, prov = providers.chat(system, user, provider_id=provider_id, stage="plan", temperature=0.25, max_tokens=1600, want_json=True)
    parsed = providers.parse_json_response(raw_text)
    if not isinstance(parsed, dict):
        raise RuntimeError("查證整理失敗，模型未回傳 JSON")

    fact_count = len(facts) + len(mb) + len(at)
    # MD-04 修正：區分 web_assisted（曲名背景有外部事實，BPM/調性為 AI 估計）與 ai_estimated（0 筆外部事實）
    parsed["source"] = "web_assisted" if fact_count > 0 else "ai_estimated"
    parsed["field_confidence"] = {
        "title": "web_sourced" if fact_count > 0 else "ai_estimated",
        "artist": "web_sourced" if fact_count > 0 else "ai_estimated",
        "bpm": "ai_estimated",
        "key": "ai_estimated",
        "style_traits": "web_assisted" if fact_count > 0 else "ai_estimated",
    }
    parsed["sources"] = sources_list if fact_count > 0 else ["⚠️ 未在公開資料庫查到條目，以下為 AI 推估（建議上傳本機 MP3 實測）"]
    parsed["model_name"] = prov.get("model", "")
    parsed["fact_count"] = fact_count
    return parsed


# ---------------------------------------------------------------------------
# 管道 B：本機 MP3 / FLAC / WAV 單首與資料夾批次聲學分析（ffmpeg + ffprobe）
# ---------------------------------------------------------------------------
def _year_to_era(date_str: str) -> str:
    m = re.search(r"(19\d{2}|20\d{2})", date_str or "")
    if not m:
        return "其他"
    y = int(m.group(1))
    if y >= 2020:
        return "2020s"
    if y >= 2010:
        return "2010s"
    if y >= 2000:
        return "2000s"
    if y >= 1990:
        return "1990s"
    if y >= 1980:
        return "1980s"
    return "經典老歌"


def _probe_audio_tags(file_path: str) -> dict[str, str]:
    """若本機有 ffprobe，讀取音檔內建 ID3 / Vorbis / MP4 標籤（歌名、演出者、專輯、年份、曲風）。"""
    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin:
        return {}
    try:
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        proc = subprocess.run(
            [ffprobe_bin, "-v", "error", "-show_entries", "format_tags", "-of", "json", file_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=10,
            creationflags=creationflags,
        )
        if proc.returncode != 0 or not proc.stdout:
            return {}
        data = json.loads(proc.stdout.decode("utf-8", "replace"))
        raw_tags = (data.get("format") or {}).get("tags") or {}
        if not isinstance(raw_tags, dict):
            return {}
        low = {str(k).strip().lower(): str(v).strip() for k, v in raw_tags.items() if str(v or "").strip()}
        return {
            "title": low.get("title") or "",
            "artist": low.get("artist") or low.get("album_artist") or low.get("composer") or "",
            "album": low.get("album") or "",
            "date": low.get("date") or low.get("year") or low.get("originaldate") or "",
            "genre": low.get("genre") or "",
        }
    except Exception:
        return {}


def analyze_audio_bytes(audio_bytes: bytes, filename: str = "reference.mp3") -> dict[str, Any]:
    """用本機 ffmpeg/ffprobe 解碼並算出真實長度、BPM、8 段能量曲線、音色明亮度與內嵌標籤（100% 離線）。"""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("找不到 ffmpeg，無法在本機解碼音檔（請確認已安裝 ffmpeg 並在 PATH 中）。")

    suffix = Path(filename or "ref.mp3").suffix or ".mp3"
    sr = 11025
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tf:
        tf.write(audio_bytes)
        tmp_path = tf.name

    tags: dict[str, str] = {}
    try:
        tags = _probe_audio_tags(tmp_path)
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        proc = subprocess.run(
            [ffmpeg_bin, "-v", "error", "-i", tmp_path, "-f", "s16le", "-ac", "1", "-ar", str(sr), "-"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
            creationflags=creationflags,
        )
        if proc.returncode != 0 or not proc.stdout:
            err = proc.stderr.decode("utf-8", "replace")[:200]
            raise RuntimeError(f"ffmpeg 解碼失敗：{err}")
        raw_pcm = proc.stdout
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass

    hop = 256
    fps = sr / hop
    min_lag = int(fps * 60.0 / 186.0)
    max_lag = int(fps * 60.0 / 64.0)

    try:
        import numpy as np  # type: ignore
    except Exception:
        np = None  # type: ignore

    if np is not None:
        arr = np.frombuffer(raw_pcm, dtype=np.int16)
        total_samples = int(arr.size)
        if total_samples < sr:
            raise RuntimeError("音檔太短（不足 1 秒），無法分析。")
        duration_sec = round(total_samples / sr, 1)
        n_frames = total_samples // hop
        frames = arr[: n_frames * hop].reshape(n_frames, hop).astype(np.float32)
        energies_arr = np.sqrt(np.mean(frames * frames, axis=1)) / 32768.0
        energies = energies_arr.tolist()
        signs = frames >= 0
        avg_zcr = float(np.mean(signs[:, 1:] != signs[:, :-1]))
        avg_rms = float(np.mean(energies_arr)) if n_frames else 0.0
        peak_rms = float(np.max(energies_arr)) if n_frames else 1e-6
        if peak_rms <= 0:
            peak_rms = 1e-6

        onset_arr = np.maximum(0.0, np.diff(energies_arr)) if n_frames > 1 else np.zeros(1, dtype=np.float32)
        max_odf = min(int(onset_arr.size), int(90 * fps))
        odf_arr = onset_arr[:max_odf]
        best_lag = min_lag
        best_score = -1.0
        upper_lag = min(max_lag + 1, int(odf_arr.size) // 2)
        for lag in range(min_lag, upper_lag):
            score = float(np.dot(odf_arr[:-lag], odf_arr[lag:]))
            if score > best_score:
                best_score = score
                best_lag = lag
    else:
        pcm = array.array("h")
        pcm.frombytes(raw_pcm)
        total_samples = len(pcm)
        if total_samples < sr:
            raise RuntimeError("音檔太短（不足 1 秒），無法分析。")
        duration_sec = round(total_samples / sr, 1)

        energies = []
        zcr_sum = 0.0
        n_frames = total_samples // hop
        for i in range(n_frames):
            base = i * hop
            s2 = 0.0
            zc = 0
            prev = pcm[base]
            for j in range(1, hop):
                v = pcm[base + j]
                s2 += v * v
                if (v >= 0) != (prev >= 0):
                    zc += 1
                prev = v
            energies.append(math.sqrt(s2 / hop) / 32768.0)
            zcr_sum += zc / hop

        avg_zcr = zcr_sum / max(1, n_frames)
        avg_rms = sum(energies) / max(1, len(energies))
        peak_rms = max(energies) or 1e-6

        onset = [max(0.0, energies[i] - energies[i - 1]) for i in range(1, len(energies))]
        max_odf = min(len(onset), int(90 * fps))
        odf = onset[:max_odf]
        best_lag = min_lag
        best_score = -1.0
        for lag in range(min_lag, min(max_lag + 1, len(odf) // 2)):
            acc = 0.0
            limit = len(odf) - lag
            for i in range(0, limit, 2):
                acc += odf[i] * odf[i + lag]
            if acc > best_score:
                best_score = acc
                best_lag = lag

    seg_len = max(1, len(energies) // 8)
    raw_segs = []
    for k in range(8):
        chunk = energies[k * seg_len : (k + 1) * seg_len] if k < 7 else energies[k * seg_len :]
        raw_segs.append(sum(chunk) / max(1, len(chunk)))
    max_seg = max(raw_segs) or 1e-6
    energy_curve = [max(1, min(10, int(round((v / max_seg) * 9)) + 1)) for v in raw_segs]

    bpm_est = theory.clamp_bpm(round(60.0 * fps / max(1, best_lag)))

    if bpm_est < 88:
        tempo_zh, tempo_en = "慢板抒情", f"slow lyrical tempo around {bpm_est} bpm"
    elif bpm_est < 120:
        tempo_zh, tempo_en = "中板敘事", f"moderate steady tempo around {bpm_est} bpm"
    elif bpm_est < 150:
        tempo_zh, tempo_en = "中高板推進", f"driving upbeat tempo around {bpm_est} bpm"
    else:
        tempo_zh, tempo_en = "高速高能量", f"fast high-energy tempo around {bpm_est} bpm"

    if avg_zcr < 0.09:
        tone_zh, tone_en = "溫潤偏暗、弦樂/鋼琴感強", "warm mellow acoustic and orchestral texture, smooth restrained high frequencies"
    elif avg_zcr < 0.16:
        tone_zh, tone_en = "均衡清晰、人聲與樂器平衡", "balanced clear mix with expressive vocals and rich harmonic backing"
    else:
        tone_zh, tone_en = "明亮銳利、打擊樂／失真吉他感強", "bright punchy energetic production with crisp percussion and prominent high-end drive"

    dyn_ratio = peak_rms / max(1e-5, avg_rms)
    dyn_zh = "動態起伏大（有明顯靜與爆的層次）" if dyn_ratio > 2.4 else "整體能量飽滿穩定"

    avoid = ["fast double-kick drums", "aggressive heavy metal shouting"] if bpm_est < 95 else []
    stem = Path(filename or "reference").stem
    probed_title = tags.get("title") or stem
    probed_artist = tags.get("artist") or ""
    probed_work = tags.get("album") or f"本機音檔分析（{duration_sec} 秒）"
    probed_era = _year_to_era(tags.get("date") or "")
    genre_note = f" 內嵌曲風標籤：{tags['genre']}。" if tags.get("genre") else ""

    return {
        "title": probed_title,
        "work": probed_work,
        "artist": probed_artist,
        "era": probed_era,
        "role": "單曲",
        "bpm": bpm_est,
        "key": "未偵測",
        "time_signature": "4/4",
        "duration_sec": duration_sec,
        "energy_curve": energy_curve,
        "mood_summary": f"實測約 {bpm_est} BPM（{tempo_zh}），{tone_zh}，{dyn_zh}。{genre_note}".strip(),
        "style_traits": f"{tempo_en}, {tone_en}, dynamic arc matching reference energy curve {energy_curve}.",
        "avoid": avoid,
        "source": "audio_analyzed",
        "sources": [f"本機音檔實測：{filename}（{duration_sec}s, {bpm_est} BPM, ZCR={round(avg_zcr, 3)}）"],
    }


def scan_folder_to_pack(
    folder_path: str,
    pack_name: str = "",
    max_files: int = 50,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> dict[str, Any]:
    """批次掃描本機音樂資料夾（MP3/FLAC/WAV...），自動分析真實 BPM 與能量曲線並建為獨立曲庫包。"""
    root = Path((folder_path or "").strip())
    if not root.is_dir():
        raise FileNotFoundError(f"找不到資料夾：{root}")
    files = [p for p in sorted(root.rglob("*")) if p.is_file() and p.suffix.lower() in AUDIO_EXTS][: max(1, min(200, int(max_files)))]
    if not files:
        raise ValueError("資料夾內找不到任何支援的音檔（mp3 / flac / wav / ogg / m4a / opus）。")

    tracks: list[dict[str, Any]] = []
    for idx, f in enumerate(files, 1):
        if on_progress:
            on_progress(idx, len(files), f.name)
        try:
            draft = analyze_audio_bytes(f.read_bytes(), filename=f.name)
            draft["work"] = f"本機資料夾：{root.name}"
            tracks.append(_normalize_track(draft))
        except Exception:
            continue

    if not tracks:
        raise RuntimeError("掃描完成但沒有成功分析任何音檔。")

    name = (pack_name or f"📂 {root.name}").strip()
    return create_custom_pack(name, f"從本機資料夾批次掃描（共 {len(tracks)} 首）：{root}", tracks)


# ---------------------------------------------------------------------------
# 管道 C：公開 CSV 總音樂庫匯入（相容 Kaggle / Spotify 聲學資料集）
# ---------------------------------------------------------------------------
def import_csv_to_pack(
    csv_text: str,
    pack_name: str = "📄 CSV 匯入曲庫包",
    genre_filter: str = "",
    max_rows: int = 80,
) -> dict[str, Any]:
    """解析 Spotify / 通用音樂 CSV（含 tempo/key/mode/energy/valence/genre），轉為獨立參考曲包。"""
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise ValueError("CSV 檔案沒有標題列。")

    gf = (genre_filter or "").strip().lower()
    tracks: list[dict[str, Any]] = []
    seen_titles: set[str] = set()

    for row in reader:
        if len(tracks) >= max(1, min(500, int(max_rows))):
            break
        # 容錯抓常見欄位名
        title = (row.get("track_name") or row.get("title") or row.get("name") or "").strip()
        if not title or title.lower() in seen_titles:
            continue
        artist = (row.get("artists") or row.get("artist") or row.get("artist_name") or "").strip()
        genre = (row.get("track_genre") or row.get("genre") or row.get("playlist_genre") or "").strip()
        album = (row.get("album_name") or row.get("work") or genre or "CSV 匯入").strip()
        if gf and gf not in genre.lower() and gf not in title.lower() and gf not in artist.lower():
            continue

        bpm = theory.clamp_bpm(row.get("tempo") or row.get("bpm") or 110)
        try:
            k_idx = int(float(row.get("key") or 0)) % 12
            mode_val = int(float(row.get("mode") if row.get("mode") not in (None, "") else 1))
            key_str = f"{PITCH_CLASSES[k_idx]} {'major' if mode_val == 1 else 'minor'}"
        except Exception:
            key_str = theory.normalize_keyscale(str(row.get("key") or "C major"))

        try:
            energy = float(row.get("energy") or 0.6)
        except Exception:
            energy = 0.6
        try:
            valence = float(row.get("valence") or 0.5)
        except Exception:
            valence = 0.5
        try:
            acoustic = float(row.get("acousticness") or 0.3)
        except Exception:
            acoustic = 0.3

        base_e = max(2, min(9, int(round(energy * 9)) + 1))
        curve = [max(1, base_e - 2), max(1, base_e - 1), base_e, min(10, base_e + 1), max(1, base_e - 1), base_e, min(10, base_e + 1), max(1, base_e - 2)]
        mood_zh = "明亮歡快" if valence >= 0.6 else ("深沉憂鬱" if valence <= 0.35 else "情緒均衡")
        tex_zh = "原聲樂器為主" if acoustic >= 0.55 else "現代電聲／樂團編制"
        tex_en = "warm acoustic instrumentation" if acoustic >= 0.55 else "modern band and electronic production"
        mood_en = "bright uplifting mood" if valence >= 0.6 else ("melancholic dramatic mood" if valence <= 0.35 else "expressive balanced mood")

        seen_titles.add(title.lower())
        tracks.append(_normalize_track({
            "title": title,
            "work": album,
            "artist": artist,
            "era": "其他",
            "role": "單曲",
            "bpm": bpm,
            "key": key_str,
            "energy_curve": curve,
            "mood_summary": f"{genre or '經典'} · {bpm} BPM，{mood_zh}、{tex_zh}（能量 {int(energy*100)}%）。",
            "style_traits": f"{genre or 'Pop'} style, {bpm} bpm, {key_str}, {mood_en}, {tex_en}.",
            "avoid": ["aggressive heavy metal"] if energy < 0.4 else [],
            "source": "csv_import",
            "sources": [f"CSV 匯入：{genre or 'general'} (BPM={bpm}, energy={round(energy,2)}, valence={round(valence,2)})"],
        }))

    if not tracks:
        raise ValueError("CSV 中找不到符合條件的歌曲（請確認有 track_name / title 欄位）。")

    return create_custom_pack(pack_name, f"從 CSV 匯入（共 {len(tracks)} 首" + (f"，篩選：{genre_filter}" if genre_filter else "") + "）", tracks)
