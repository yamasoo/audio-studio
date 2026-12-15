# -*- coding: utf-8 -*-
"""樂理護欄、詞曲音節/可唱性本地檢查，以及 ABC 樂譜正規化驗證。"""
from __future__ import annotations

import re
from typing import Any

_VALID_ROOTS = {
    "C", "C#", "Db", "D", "D#", "Eb", "E", "F", "F#", "Gb", "G", "G#", "Ab", "A", "A#", "Bb", "B",
}
_MODE_CANON = {
    "dorian": "Dorian",
    "phrygian": "Phrygian",
    "lydian": "Lydian",
    "mixolydian": "Mixolydian",
    "locrian": "Locrian",
    "harmonic minor": "Harmonic minor",
}
VALID_KEYSCALES = {f"{r} {q}" for r in _VALID_ROOTS for q in ("major", "minor", *_MODE_CANON.values())}

_CHORD_TOKEN_RE = re.compile(
    r"^(?:[A-G][#b]?(?:maj7|min7|m7b5|m7|dim7|dim|aug|sus4|sus2|add9|min|maj|m|7|9|11|13)?(?:/[A-G][#b]?)?|[ivIV]{1,3}[°o+]?7?)$"
)
_SECTION_RE = re.compile(r"^\s*\[([^\]]+)\]\s*$")
_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff\uac00-\ud7af]")
_EN_WORD_RE = re.compile(r"[A-Za-z]+")
_STAGE_NOTE_RE = re.compile(r"^\s*[\(（].*[\)）]\s*$")


def normalize_keyscale(raw: str) -> str:
    """P0 (MD-01) + MD-13 修正：最長匹配＋詞邊界，保留大調、小調與教會調式（Dorian / Phrygian 等）。"""
    s = (raw or "").strip()
    if not s:
        return "C major"
    m = re.match(
        r"^([A-Ga-g])([#b]?)\s*(?:(harmonic\s+minor|dorian|phrygian|lydian|mixolydian|locrian)|(major|maj|大調)|(minor|min|小調)|(m)(?![a-zA-Z]))?",
        s,
        flags=re.IGNORECASE,
    )
    if not m:
        return "C major"
    root = m.group(1).upper() + (m.group(2) or "")
    if root not in _VALID_ROOTS:
        return "C major"
    if m.group(3):
        mode_key = re.sub(r"\s+", " ", m.group(3).lower())
        return f"{root} {_MODE_CANON[mode_key]}"
    is_major = bool(m.group(4))
    is_minor = bool(m.group(5) or m.group(6))
    if is_minor and not is_major:
        return f"{root} minor"
    return f"{root} major"


_VALID_TIMESIGS = ("2/4", "3/4", "4/4", "5/4", "6/8", "7/8", "9/8", "12/8")


def normalize_timesig(raw: str) -> str:
    """MD-13 修正：支援常見複拍子與不規則拍號（含 12/8、9/8、5/4、7/8），不再一律折回 4/4。"""
    s = (raw or "4/4").strip()
    if s in _VALID_TIMESIGS:
        return s
    short_map = {"2": "2/4", "3": "3/4", "4": "4/4", "5": "5/4", "6": "6/8", "7": "7/8", "9": "9/8", "12": "12/8"}
    return short_map.get(s, "4/4")


def validate_chord_progression(raw: str) -> tuple[str, list[str]]:
    """MD-07 修正：驗證和弦進行符號（支援 C/G、Am7、Csus4 與羅馬級數 I-V-vi-IV），回傳 (清理後字串, 無效符號列表)。"""
    text = (raw or "").strip()
    if not text:
        return "", []
    tokens = [t.strip() for t in re.split(r"[\s,|→\u2192\-–—]+", text) if t.strip()]
    valid: list[str] = []
    invalid: list[str] = []
    for tok in tokens:
        if _CHORD_TOKEN_RE.match(tok):
            valid.append(tok)
        else:
            invalid.append(tok)
    return " - ".join(valid), invalid


def acestep_timesig(raw: str) -> str:
    ts = normalize_timesig(raw)
    return ts.split("/")[0]  # "4", "3", "2", "6"


def acestep_lang(lang: str) -> str:
    low = (lang or "zh-TW").lower()
    if low.startswith("ja") or low == "jp":
        return "ja"
    if low.startswith("en"):
        return "en"
    if low.startswith("ko"):
        return "ko"
    return "zh"


def clamp_bpm(val: Any, default: int = 120) -> int:
    try:
        n = int(round(float(val)))
    except Exception:
        return default
    return max(55, min(210, n))


def sanitize_style_prompt(prompt: str) -> str:
    """E7 修正：清理英文 Style Prompt 中誤混入的中日韓字元與多餘空白。"""
    s = (prompt or "").strip()
    if not s:
        return ""
    s = re.sub(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]+", " ", s)
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"\s+([,.;:])", r"\1", s)
    return s.strip(" ,")


def normalize_spec_proposal(raw: dict[str, Any]) -> dict[str, Any]:
    """把 LLM 產出的提案正規化，補齊所有欄位並套用樂理安全範圍。"""
    theory = raw.get("theory") if isinstance(raw.get("theory"), dict) else {}
    bpm = clamp_bpm(theory.get("bpm") or raw.get("bpm") or 120)
    key = normalize_keyscale(str(theory.get("key") or raw.get("key") or "C major"))
    ts = normalize_timesig(str(theory.get("time_signature") or raw.get("time_signature") or "4/4"))

    sections_in = raw.get("sections") or []
    sections: list[dict[str, Any]] = []
    for idx, sec in enumerate(sections_in):
        if not isinstance(sec, dict):
            continue
        energy = sec.get("energy", 5)
        try:
            energy = max(1, min(10, int(energy)))
        except Exception:
            energy = 5
        bars = sec.get("bars", 8)
        try:
            bars = max(2, min(32, int(bars)))
        except Exception:
            bars = 8
        sections.append({
            "name": str(sec.get("name") or f"Section {idx + 1}").strip(),
            "tag": str(sec.get("tag") or "[Verse]").strip(),
            "bars": bars,
            "energy": energy,
            "chords": str(sec.get("chords") or "").strip(),
            "role": str(sec.get("role") or "").strip(),
            "arrangement": str(sec.get("arrangement") or "").strip(),
            "max_lines": int(sec.get("max_lines") or (4 if bars >= 8 else 2)),
        })

    if not sections:
        sections = [
            {"name": "前奏", "tag": "[Intro]", "bars": 4, "energy": 4, "chords": "I - V", "role": "建立氛圍", "arrangement": "主樂器進場", "max_lines": 0},
            {"name": "主歌 1", "tag": "[Verse 1]", "bars": 8, "energy": 5, "chords": "I - V - vi - IV", "role": "鋪陳故事", "arrangement": "人聲主導、節奏穩定", "max_lines": 4},
            {"name": "導歌", "tag": "[Pre-Chorus]", "bars": 4, "energy": 7, "chords": "IV - V", "role": "拉升張力", "arrangement": "鼓組漸強", "max_lines": 2},
            {"name": "副歌", "tag": "[Chorus]", "bars": 8, "energy": 9, "chords": "I - V - vi - IV", "role": "情緒爆發與記憶點", "arrangement": "全樂器齊奏、高音爆發", "max_lines": 4},
            {"name": "尾奏", "tag": "[Outro]", "bars": 4, "energy": 4, "chords": "IV - I", "role": "收尾餘韻", "arrangement": "樂器漸弱", "max_lines": 1},
        ]

    # MD-07 修正：驗證核心與分段和弦符號、加總小節數並估算曲長
    theory_warnings: list[str] = []
    core_chords_raw = str(theory.get("chord_progression_core") or "").strip()
    core_chords_clean, bad_core = validate_chord_progression(core_chords_raw)
    if bad_core:
        theory_warnings.append(f"核心和弦含無效符號已略過：{', '.join(bad_core[:4])}")
    for sec in sections:
        if sec.get("chords"):
            c_clean, c_bad = validate_chord_progression(sec["chords"])
            if c_clean:
                sec["chords"] = c_clean
            if c_bad:
                theory_warnings.append(f"{sec.get('tag', '')} 和弦含無效符號：{', '.join(c_bad[:3])}")

    # MD-07 修正：驗證調性與羅馬級數一致性（例如 D minor 不應使用大調級數 I - V - vi - IV）
    is_minor_family = any(tok in key.lower() for tok in ("minor", "dorian", "phrygian", "locrian"))
    first_tok = (core_chords_clean.split(" - ")[0].strip() if core_chords_clean else "")
    if is_minor_family and first_tok == "I":
        theory_warnings.append(f"調性為 {key}（小調系），但核心和弦使用大調主和弦級數 I，建議改用小調進行（如 i - VI - III - VII）")
    elif not is_minor_family and first_tok == "i":
        theory_warnings.append(f"調性為 {key}（大調系），但核心和弦以小調主和弦 i 開頭，請確認是否為刻意借用")

    total_bars = sum(int(s.get("bars") or 0) for s in sections)
    _BEATS_PER_BAR = {
        "2/4": 2.0,
        "3/4": 3.0,
        "4/4": 4.0,
        "5/4": 5.0,
        "6/8": 3.0,
        "7/8": 3.5,
        "9/8": 4.5,
        "12/8": 6.0,
    }
    beats_per_bar = _BEATS_PER_BAR.get(ts, 4.0)
    est_sec = int(round((total_bars * beats_per_bar / max(55, bpm)) * 60.0))
    if total_bars < 16:
        theory_warnings.append(f"總小節數偏短（{total_bars} 小節，約 {est_sec} 秒），建議至少 24 小節以上")
    elif total_bars > 160:
        theory_warnings.append(f"總小節數過長（{total_bars} 小節，約 {est_sec} 秒），可能超出模型單次長度上限")

    return {
        "id": str(raw.get("id") or "A"),
        "label": str(raw.get("label") or "方案 A"),
        "title_suggestion": str(raw.get("title_suggestion") or "").strip(),
        "pitch_summary": str(raw.get("pitch_summary") or "").strip(),
        "vibe_highlights": [str(x).strip() for x in (raw.get("vibe_highlights") or []) if str(x).strip()],
        "contrast_design": str(raw.get("contrast_design") or "").strip(),
        "vocal_direction": str(raw.get("vocal_direction") or "").strip(),
        "style_prompt": sanitize_style_prompt(str(raw.get("style_prompt") or "")),
        "theory": {
            "bpm": bpm,
            "key": key,
            "time_signature": ts,
            "scale_mood": str(theory.get("scale_mood") or "").strip(),
            "chord_progression_core": core_chords_clean or core_chords_raw,
            "rhythm_feel": str(theory.get("rhythm_feel") or "").strip(),
            "total_bars": total_bars,
            "estimated_duration_sec": est_sec,
            "warnings": theory_warnings,
        },
        "sections": sections,
        "provider_id": str(raw.get("provider_id") or ""),
        "model_name": str(raw.get("model_name") or ""),
    }


def enrich_render_style(style: str, spec_active: dict[str, Any] | None) -> str:
    """MD-07 修正：渲染前將樂理和弦進行與段落能量摘要注入英文 style prompt，確保渲染器收到和聲與結構線索。"""
    base = sanitize_style_prompt(style)
    if not isinstance(spec_active, dict):
        return base
    th = spec_active.get("theory") or {}
    additions: list[str] = []
    chords = str(th.get("chord_progression_core") or "").strip()
    if chords and chords.lower() not in base.lower():
        additions.append(f"{chords} chord progression")
    secs = spec_active.get("sections") or []
    if secs:
        tags = [str(s.get("tag") or "").strip("[] ") for s in secs[:6] if s.get("tag")]
        if tags and "structure:" not in base.lower():
            additions.append("structure: " + "-".join(tags))
    if not additions:
        return base
    return sanitize_style_prompt(f"{base}, {', '.join(additions)}")


def count_singable_units(line: str) -> int:
    """估算一行歌詞的可唱音節數（中日韓字數 + 英文約略音節）。"""
    cleaned = re.sub(r"[\(（][^)）]*[\)）]", "", line or "")
    cjk = len(_CJK_RE.findall(cleaned))
    en_syl = 0
    for w in _EN_WORD_RE.findall(cleaned):
        groups = re.findall(r"[aeiouyAEIOUY]+", w)
        en_syl += max(1, len(groups))
    return cjk + en_syl


def parse_lyrics_sections(lyrics: str) -> list[dict[str, Any]]:
    sections: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for raw_line in (lyrics or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = _SECTION_RE.match(line)
        if m:
            cur = {"tag": m.group(1).strip(), "lines": []}
            sections.append(cur)
            continue
        if cur is None:
            cur = {"tag": "Verse 1", "lines": []}
            sections.append(cur)
        is_note = bool(_STAGE_NOTE_RE.match(line))
        cur["lines"].append({
            "text": line,
            "is_note": is_note,
            "units": 0 if is_note else count_singable_units(line),
        })
    return sections


def local_prosody_audit(lyrics: str, spec: dict[str, Any] | None = None, max_units: int = 18) -> dict[str, Any]:
    """零 Token 消耗的本地詞曲防雷檢查（字數、段落結構、副歌存在性、能量曲線）。"""
    sections = parse_lyrics_sections(lyrics)
    issues: list[dict[str, Any]] = []
    stats = {
        "section_count": len(sections),
        "lyric_line_count": 0,
        "max_line_units": 0,
        "avg_line_units": 0.0,
        "has_chorus": False,
    }

    if not sections:
        issues.append({
            "severity": "必須修",
            "category": "結構",
            "location": "全曲",
            "message": "歌詞目前是空的，請先生成或輸入歌詞。",
            "suggestion": "先點擊「生成歌詞」產出段落化初稿。",
        })
        return {"issues": issues, "stats": stats, "sections": sections}

    all_units: list[int] = []
    for sec in sections:
        tag_low = sec["tag"].lower()
        if "chorus" in tag_low:
            stats["has_chorus"] = True
        singable = [x for x in sec["lines"] if not x["is_note"]]
        for idx, item in enumerate(singable, 1):
            u = item["units"]
            all_units.append(u)
            if u > max_units:
                issues.append({
                    "severity": "建議修",
                    "category": "防唸經（字數過密）",
                    "location": f"[{sec['tag']}] 第 {idx} 行",
                    "message": f"這行有約 {u} 個音節（超過 {max_units}），AI 唱起來容易趕拍像唸經：「{item['text'][:24]}…」",
                    "suggestion": "把長句拆成兩行，或刪掉多餘的虛字與修飾語。",
                })
        if len(singable) > 8 and "intro" not in tag_low and "outro" not in tag_low:
            issues.append({
                "severity": "提醒",
                "category": "段落長度",
                "location": f"[{sec['tag']}]",
                "message": f"這段有 {len(singable)} 行歌詞，篇幅偏長，容易讓聽眾疲乏。",
                "suggestion": "一般主歌或副歌建議落在 4–6 行。",
            })

    if all_units:
        stats["lyric_line_count"] = len(all_units)
        stats["max_line_units"] = max(all_units)
        stats["avg_line_units"] = round(sum(all_units) / len(all_units), 1)

    if not stats["has_chorus"] and stats["lyric_line_count"] > 0:
        issues.append({
            "severity": "必須修",
            "category": "結構",
            "location": "全曲",
            "message": "找不到 [Chorus]（副歌）段落，整首歌會缺少記憶點與爆發高潮。",
            "suggestion": "加上 [Chorus] 段落並放入最抓耳的核心句。",
        })

    # 檢查製作單的副歌能量是否高於主歌
    if isinstance(spec, dict) and spec.get("sections"):
        verse_e = [s.get("energy", 5) for s in spec["sections"] if "verse" in str(s.get("tag", "")).lower()]
        chorus_e = [s.get("energy", 5) for s in spec["sections"] if "chorus" in str(s.get("tag", "")).lower()]
        if verse_e and chorus_e and max(chorus_e) <= max(verse_e):
            issues.append({
                "severity": "建議修",
                "category": "情緒落差",
                "location": "曲式能量",
                "message": "副歌的能量設計沒有高於主歌，渲染出來容易整首平平的。",
                "suggestion": "在微調中加強副歌配器厚度或人聲張力。",
            })

    return {"issues": issues, "stats": stats, "sections": sections}


def normalize_abc(abc_text: str, title: str = "Song", bpm: int = 120, key: str = "C major", ts: str = "4/4") -> str:
    """清理 LLM 產出的 ABC 樂譜，確保表頭完整可播放。"""
    text = (abc_text or "").strip()
    # 移除 markdown code fence
    text = re.sub(r"^```(?:abc|text)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text).strip()
    if not text:
        return ""

    lines = [ln.rstrip() for ln in text.splitlines()]
    has = {k: any(ln.startswith(f"{k}:") for ln in lines) for k in ("X", "T", "M", "L", "Q", "K")}
    abc_key = key.replace(" major", "").replace(" minor", "m").replace(" ", "")

    header: list[str] = []
    if not has["X"]:
        header.append("X:1")
    if not has["T"]:
        header.append(f"T:{title or 'Song'}")
    if not has["M"]:
        header.append(f"M:{normalize_timesig(ts)}")
    if not has["L"]:
        header.append("L:1/8")
    if not has["Q"]:
        header.append(f"Q:1/4={clamp_bpm(bpm)}")
    if not has["K"]:
        header.append(f"K:{abc_key or 'C'}")

    return ("\n".join(header) + "\n" if header else "") + "\n".join(lines)
