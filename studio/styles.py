# -*- coding: utf-8 -*-
"""風格積木卡庫（Style Cards）與抽卡引擎：整合 ComfyUI 既有詞庫 + 精選風格卡 + 情緒卡。"""
from __future__ import annotations

import ast
import json
import random
import re
from pathlib import Path
from typing import Any

from . import config

DATA_DIR = config.ROOT / "data"
STYLES_PATH = DATA_DIR / "styles.json"


def _default_comfy_prompt_data() -> Path | None:
    cdir = ((config.load().get("comfy") or {}).get("dir") or "").strip()
    if not cdir:
        return None
    return Path(cdir) / "custom_nodes" / "comfyui-AI-Music-prompts" / "prompt_data.py"

FEATURED_CARDS: list[dict[str, Any]] = [
    {
        "id": "anime_mecha_op",
        "name": "熱血機戰動畫 OP",
        "en_name": "Symphonic Mecha Anime OP",
        "category": "動漫與特色",
        "featured": True,
        "bpm": [168, 184],
        "time_signature": "4/4",
        "scale_hint": "Minor",
        "instruments": [
            "distorted electric guitars with soaring lead riffs",
            "fast double-kick drums",
            "dramatic sweeping symphonic strings",
            "driving melodic bass",
            "passionate high-register female lead vocal",
        ],
        "vibes": ["tragic yet fiercely heroic", "urgent and explosive", "high-stakes anime opening energy"],
        "dynamics": ["explosive 4-bar string-and-guitar intro, tense restrained verse, rapid pre-chorus snare buildup, soaring anthemic chorus"],
        "avoid": ["slow lounge beat", "mellow whisper vocals", "minimalist ambient"],
        "summary": "急促弦樂切入失真電吉他與雙踏鼓，悲壯又極度熱血的高亢動漫片頭曲。",
    },
    {
        "id": "anime_classic_ed",
        "name": "80–90s 史詩抒情動畫 ED",
        "en_name": "Classic Symphonic Anime Ballad ED",
        "category": "動漫與特色",
        "featured": True,
        "bpm": [68, 86],
        "time_signature": "4/4",
        "scale_hint": "Minor",
        "instruments": [
            "warm acoustic grand piano",
            "lush classical string orchestra (violins, cellos)",
            "gentle harp arpeggios",
            "subtle warm woodwinds and soft timpani swells",
            "expressive tender bittersweet vocal",
        ],
        "vibes": ["nostalgic and bittersweet", "vast starry sky melancholy", "dignified gentle reflection"],
        "dynamics": ["gentle 4-bar piano and string intro, intimate storytelling verse, warm emotional string swell in chorus, lingering peaceful outro"],
        "avoid": ["fast double-kick drums", "heavy distorted metal guitars", "aggressive shouting", "hyperactive battle energy"],
        "summary": "慢板溫柔、帶歷史滄桑與星海餘韻的古典鋼琴弦樂片尾曲（完全不熱血）。",
    },
    {
        "id": "dprk_march",
        "name": "北韓／蘇聯莊嚴進行曲",
        "en_name": "Monumental State Parade March",
        "category": "動漫與特色",
        "featured": True,
        "bpm": [116, 130],
        "time_signature": "2/4",
        "scale_hint": "Major",
        "instruments": [
            "triumphant brass fanfare (trumpets, French horns, trombones)",
            "crisp military snare drum and marching bass drum",
            "bright Russian/Korean-style accordion",
            "sweeping orchestral strings",
            "resolute operatic lead vocal backed by monumental mixed choir",
        ],
        "vibes": ["solemn and grandiose", "crisp syllabic martial articulation", "unwavering heroic parade spirit"],
        "dynamics": ["grand 4-bar timpani roll and brass fanfare intro, crisp marching verse, thunderous full-choir chorus"],
        "avoid": ["soft lo-fi chill", "mumbled vocals", "trap hi-hats", "casual pop"],
        "summary": "銅管號角、軍鼓、手風琴與男女大合唱，一字一頓鏗鏘有力的國家級閱兵進行曲。",
    },
    {
        "id": "boss_choir",
        "name": "魂系史詩 Boss 戰交響合唱",
        "en_name": "Dark Fantasy Boss Orchestral Choir",
        "category": "動漫與特色",
        "featured": True,
        "bpm": [128, 152],
        "time_signature": "3/4",
        "scale_hint": "Minor",
        "instruments": [
            "massive cathedral pipe organ",
            "thundering timpani and war drums",
            "ominous low brass and sharp staccato strings",
            "dramatic Latin-style operatic mixed choir",
        ],
        "vibes": ["apocalyptic and majestic", "dark gothic grandeur", "relentless tension"],
        "dynamics": ["ominous organ intro, rising choral tension, overwhelming orchestral climax"],
        "avoid": ["upbeat pop synths", "happy major pop", "acoustic folk strumming"],
        "summary": "管風琴、定音鼓與拉丁風格莊嚴合唱交織的奇幻史詩最終頭目戰配樂。",
    },
    {
        "id": "city_pop_80s",
        "name": "80s 東京深夜 City Pop",
        "en_name": "80s Japanese City Pop",
        "category": "動漫與特色",
        "featured": True,
        "bpm": [104, 120],
        "time_signature": "4/4",
        "scale_hint": "Major",
        "instruments": [
            "funky slap electric bass",
            "warm Rhodes electric piano and DX7 bell synths",
            "clean chorus-drenched rhythm guitar",
            "crisp punchy 80s drum groove with brass stabs",
            "breezy silky Japanese-style vocal",
        ],
        "vibes": ["urban midnight nostalgia", "sleek and breezy", "warm analog shimmer"],
        "dynamics": ["groovy 4-bar bass-and-synth intro, smooth cruising verse, sparkling upbeat chorus"],
        "avoid": ["heavy distortion", "dark metal", "orchestral march"],
        "summary": "Slap 貝斯、電鋼琴與銅管點綴，帶著 80 年代都會霓虹與微醺懷舊感的順耳律動。",
    },
    {
        "id": "folk_opera_rock",
        "name": "台式草根搖滾／廟口戲劇風",
        "en_name": "Taiwanese Folk-Rock Theatrical",
        "category": "動漫與特色",
        "featured": True,
        "bpm": [108, 134],
        "time_signature": "4/4",
        "scale_hint": "Minor",
        "instruments": [
            "gritty overdriven electric guitar",
            "expressive suona horn and erhu accents",
            "punchy live rock drums and festive percussion",
            "raw emotional theatrical vocal delivery",
        ],
        "vibes": ["earthy and fiercely expressive", "streetwise theatrical drama", "bittersweet humor and grit"],
        "dynamics": ["distinctive folk-horn intro, storytelling groove verse, roaring sing-along chorus"],
        "avoid": ["sterile EDM", "minimal ambient"],
        "summary": "搖滾樂團結合嗩吶／二胡色彩與草根江湖腔，極適合講市井小人物與戲劇張力故事。",
    },
]


def _categorize_genre(raw_key: str) -> str:
    low = raw_key.lower()
    if any(k in low for k in ("symphon", "orchestr", "baroque", "cinematic", "epic", "classical", "opera")):
        return "交響與配樂"
    if any(k in low for k in ("j-pop", "waanime", "wapop", "jidaigeki", "k-pop", "anime", "c-pop", "enka")):
        return "日韓與亞洲"
    if any(k in low for k in ("rock", "metal", "punk", "grunge", "indie")):
        return "搖滾與金屬"
    if any(k in low for k in ("edm", "house", "techno", "drum_bass", "synthwave", "trap", "lo-fi", "ambient", "electro", "dubstep", "trance")):
        return "電子與氛圍"
    if any(k in low for k in ("jazz", "blues", "randb", "soul", "funk", "hip-hop", "bossa", "reggae")):
        return "爵士與律動"
    if any(k in low for k in ("folk", "country", "celtic", "greek", "turkish", "latin", "flamenco", "arabic", "irish", "world", "shanty", "tango")):
        return "世界與民謠"
    return "流行與其他"


def _split_bilingual_key(raw_key: str) -> tuple[str, str]:
    """把 'Symphonic_Classical_古典交響樂' 拆成 (中文名, 英文名)。"""
    parts = raw_key.split("_")
    cjk_parts = [p for p in parts if re.search(r"[\u4e00-\u9fff\u3040-\u30ff]", p)]
    en_parts = [p for p in parts if p not in cjk_parts]
    zh = " ".join(cjk_parts).strip() or raw_key
    en = " ".join(en_parts).strip() or raw_key
    return zh, en


def _extract_dict_literals_from_py(src: Path, names: tuple[str, ...]) -> dict[str, Any]:
    """SEC-05 修正：僅以 AST 靜態解析文字常數，絕不執行外部 Python 檔案程式碼。"""
    found: dict[str, Any] = {}
    try:
        tree = ast.parse(src.read_text(encoding="utf-8", errors="replace"), filename=str(src))
    except SyntaxError:
        return found
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in names:
                    try:
                        val = ast.literal_eval(node.value)
                        if isinstance(val, dict):
                            found[target.id] = val
                    except (ValueError, SyntaxError):
                        pass
    return found


def import_from_comfy_prompt_data(py_path: Path | None = None) -> dict[str, Any]:
    """從使用者 ComfyUI 的 prompt_data.py 以安全 AST 解析 GENRE_DATA 與 MOOD_DATA（不執行外部程式碼）。"""
    src = py_path or _default_comfy_prompt_data()
    genres_out: list[dict[str, Any]] = []
    moods_out: list[dict[str, Any]] = []
    if not src or not src.is_file():
        return {"genres": genres_out, "moods": moods_out, "source_found": False}

    extracted = _extract_dict_literals_from_py(src, ("GENRE_DATA", "MOOD_DATA"))
    gdata = extracted.get("GENRE_DATA") or {}
    for raw_key, info in gdata.items():
        if not isinstance(info, dict):
            continue
        zh, en = _split_bilingual_key(str(raw_key))
        bpm_raw = info.get("bpm") or (90, 130)
        bpm_pair = [int(bpm_raw[0]), int(bpm_raw[1])] if isinstance(bpm_raw, (list, tuple)) and len(bpm_raw) >= 2 else [90, 130]
        insts = [str(x) for x in (info.get("instruments") or [])][:6]
        vibes = [str(x) for x in (info.get("vibes") or [])][:4]
        dyns = [str(x) for x in (info.get("dynamics") or [])][:3]
        cid = "comfy_" + re.sub(r"[^a-zA-Z0-9]+", "_", en.lower()).strip("_")
        genres_out.append({
            "id": cid,
            "name": zh,
            "en_name": en,
            "category": _categorize_genre(raw_key),
            "featured": False,
            "source": "comfyui",
            "bpm": bpm_pair,
            "time_signature": "4/4",
            "scale_hint": "",
            "instruments": insts,
            "vibes": vibes,
            "dynamics": dyns,
            "avoid": [],
            "summary": f"{zh}（{en}），{bpm_pair[0]}–{bpm_pair[1]} BPM；代表配器：{'、'.join(insts[:3])}",
        })

    mdata = extracted.get("MOOD_DATA") or {}
    for raw_key, info in mdata.items():
        if not isinstance(info, dict):
            continue
        zh, en = _split_bilingual_key(str(raw_key))
        mid = "mood_" + re.sub(r"[^a-zA-Z0-9]+", "_", en.lower()).strip("_")
        moods_out.append({
            "id": mid,
            "name": zh,
            "en_name": en,
            "scale": str(info.get("scale") or ""),
            "adjs": [str(x) for x in (info.get("adjs") or [])][:5],
            "balances": [str(x) for x in (info.get("balances") or [])][:3],
        })

    return {"genres": genres_out, "moods": moods_out, "source_found": True}


def _bootstrap_styles() -> dict[str, Any]:
    imported = import_from_comfy_prompt_data()
    cards = list(FEATURED_CARDS) + imported["genres"]
    moods = imported["moods"] or [
        {"id": "mood_epic", "name": "史詩", "en_name": "Epic", "scale": "Minor", "adjs": ["epic", "grand", "sweeping"], "balances": ["power and drama"]},
        {"id": "mood_melancholic", "name": "惆悵", "en_name": "Melancholic", "scale": "Minor", "adjs": ["melancholic", "bittersweet", "wistful"], "balances": ["sorrow and beauty"]},
        {"id": "mood_energetic", "name": "熱血活力", "en_name": "Energetic", "scale": "Major", "adjs": ["energetic", "driving", "passionate"], "balances": ["speed and power"]},
        {"id": "mood_playful", "name": "俏皮反差", "en_name": "Playful", "scale": "Major", "adjs": ["playful", "theatrical", "witty"], "balances": ["humor and rhythm"]},
    ]
    data = {"cards": cards, "moods": moods}
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.write_atomic(STYLES_PATH, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return data


def reimport_preserving_custom(py_path: Path | None = None) -> dict[str, Any]:
    """E1 修正：重新同步 ComfyUI 詞庫前先備份舊檔，並完整保留使用者自訂卡（source == 'custom'）。"""
    custom_cards: list[dict[str, Any]] = []
    if STYLES_PATH.is_file():
        try:
            old = json.loads(STYLES_PATH.read_text(encoding="utf-8"))
            custom_cards = [c for c in (old.get("cards") or []) if isinstance(c, dict) and c.get("source") == "custom"]
            # 備份舊檔至 data/.backup/
            bdir = DATA_DIR / ".backup"
            bdir.mkdir(parents=True, exist_ok=True)
            import time as _t
            bak = bdir / f"styles.{_t.strftime('%Y%m%d_%H%M%S')}.json.bak"
            bak.write_text(STYLES_PATH.read_text(encoding="utf-8"), encoding="utf-8")
        except Exception:
            pass

    imported = import_from_comfy_prompt_data(py_path)
    cards = custom_cards + list(FEATURED_CARDS) + imported["genres"]
    moods = imported["moods"] or load_styles().get("moods") or []
    return save_styles({"cards": cards, "moods": moods})


def load_styles() -> dict[str, Any]:
    if not STYLES_PATH.is_file():
        return _bootstrap_styles()
    try:
        data = json.loads(STYLES_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("cards"), list):
            return data
    except Exception:
        pass
    return _bootstrap_styles()


def save_styles(data: dict[str, Any]) -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.write_atomic(STYLES_PATH, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return data


def add_custom_card(card: dict[str, Any]) -> dict[str, Any]:
    data = load_styles()
    name = str(card.get("name") or "自訂風格").strip()
    cid = str(card.get("id") or ("custom_" + re.sub(r"[^a-zA-Z0-9]+", "_", name.lower()).strip("_") or "style"))
    if any(c.get("id") == cid for c in data["cards"]):
        cid = f"{cid}_{random.randint(100, 999)}"
    bpm = card.get("bpm") or [90, 130]
    new_card = {
        "id": cid,
        "name": name,
        "en_name": str(card.get("en_name") or name).strip(),
        "category": str(card.get("category") or "自訂風格").strip(),
        "featured": True,
        "source": "custom",
        "bpm": [int(bpm[0]), int(bpm[1])] if isinstance(bpm, list) and len(bpm) >= 2 else [90, 130],
        "time_signature": str(card.get("time_signature") or "4/4"),
        "scale_hint": str(card.get("scale_hint") or ""),
        "instruments": [str(x).strip() for x in (card.get("instruments") or []) if str(x).strip()],
        "vibes": [str(x).strip() for x in (card.get("vibes") or []) if str(x).strip()],
        "dynamics": [str(x).strip() for x in (card.get("dynamics") or []) if str(x).strip()],
        "avoid": [str(x).strip() for x in (card.get("avoid") or []) if str(x).strip()],
        "summary": str(card.get("summary") or "").strip(),
    }
    data["cards"].insert(0, new_card)
    save_styles(data)
    return new_card


def delete_card(card_id: str) -> bool:
    data = load_styles()
    before = len(data["cards"])
    data["cards"] = [c for c in data["cards"] if c.get("id") != card_id]
    if len(data["cards"]) != before:
        save_styles(data)
        return True
    return False


def get_cards_by_ids(card_ids: list[str]) -> list[dict[str, Any]]:
    if not card_ids:
        return []
    by_id = {c["id"]: c for c in load_styles().get("cards") or []}
    return [by_id[i] for i in card_ids if i in by_id]


def get_mood_by_id(mood_id: str) -> dict[str, Any] | None:
    if not mood_id:
        return None
    for m in load_styles().get("moods") or []:
        if m.get("id") == mood_id:
            return m
    return None


def roll_gacha(mode: str = "mashup", locked_ids: list[str] | None = None, category: str = "") -> dict[str, Any]:
    """抽卡引擎：
    - single: 抽 1 張風格卡 + 1 張情緒卡
    - mashup: 抽 2 張不同分類的風格卡（玩跨界混搭！）+ 1 張情緒卡
    """
    data = load_styles()
    cards = data.get("cards") or []
    moods = data.get("moods") or []
    if category:
        pool = [c for c in cards if c.get("category") == category] or cards
    else:
        pool = cards

    locked = get_cards_by_ids(locked_ids or [])
    picked = list(locked)
    target = 2 if mode == "mashup" else 1

    while len(picked) < target and pool:
        picked_ids = {c["id"] for c in picked}
        picked_cats = {c.get("category") for c in picked}
        # 混搭抽卡優先跨分類，製造有趣反差
        cands = [c for c in pool if c["id"] not in picked_ids and (mode != "mashup" or c.get("category") not in picked_cats)]
        if not cands:
            cands = [c for c in pool if c["id"] not in picked_ids]
        if not cands:
            break
        picked.append(random.choice(cands))

    mood = random.choice(moods) if moods else None
    return {
        "mode": mode,
        "cards": picked,
        "mood": mood,
    }
