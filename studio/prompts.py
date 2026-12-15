# -*- coding: utf-8 -*-
"""Audio Studio 系統提示詞：音樂總監提案、作詞、ABC 樂譜骨架、防雷體檢、說人話微調。"""
from __future__ import annotations

import json
from typing import Any

LANG_LABELS = {
    "zh-TW": "繁體中文（台灣自然用語，絕不使用簡體字）",
    "ja": "日文（自然日語歌詞，符合日文歌曲韻律）",
    "en": "英文（自然英語歌詞，押韻流暢）",
    "instrumental": "純器樂（無人聲歌詞，段落內用英文括號寫編曲動態提示）",
}

DURATION_GUIDES = {
    "short": "約 90–120 秒（精簡版：Intro → Verse 1 → Pre-Chorus → Chorus → Outro）",
    "full": "約 180–240 秒（完整版：Intro → Verse 1 → Pre-Chorus → Chorus → Verse 2 → Pre-Chorus → Chorus → Bridge → Final Chorus → Outro）",
}

FEEDBACK_GROUPS: list[dict[str, Any]] = [
    {
        "group": "速度與律動",
        "cards": [
            {"id": "tempo_faster", "label": "⚡ 再快一點", "layer": "theory", "instruction": "把整體速度（BPM）提高約 10–15 BPM，讓律動更緊湊有推進力。"},
            {"id": "tempo_slower", "label": "🐢 再慢一點", "layer": "theory", "instruction": "把整體速度（BPM）放慢約 10–15 BPM，讓歌聲與樂器更有呼吸與抒情空間。"},
            {"id": "groove_bouncier", "label": "🥁 節奏更跳更活潑", "layer": "prompt", "instruction": "加強切分音與彈跳律動感，讓聽眾會跟著點頭打拍子。"},
            {"id": "groove_steadier", "label": "🌊 節奏更穩更莊重", "layer": "prompt", "instruction": "減少碎拍花樣，改成穩重、工整、有份量的節奏推進。"},
        ],
    },
    {
        "group": "段落與結構",
        "cards": [
            {"id": "shorter_intro", "label": "✂️ 前奏太長改短", "layer": "all", "instruction": "縮短前奏成 2–4 小節俐落破題，不要鋪陳太久，迅速進主歌或記憶點。"},
            {"id": "longer_intro", "label": "🎼 前奏多點鋪陳", "layer": "all", "instruction": "前奏加長成 6–8 小節漸進式器樂開場，先完整建立畫面氛圍再進人聲。"},
            {"id": "earlier_chorus", "label": "🚀 副歌再早點進", "layer": "lyrics", "instruction": "精簡 Verse 1 行數，讓副歌更早進來抓耳。"},
            {"id": "extra_final_chorus", "label": "🔁 結尾加一遍大副歌", "layer": "lyrics", "instruction": "在尾奏前補上情緒更炸裂的 Final Chorus（升調或全樂器齊奏）。"},
            {"id": "softer_outro", "label": "🌙 結尾太突然改餘韻", "layer": "all", "instruction": "在 [Outro] 加上明確的樂器漸弱收尾指示，避免結尾被硬切斷。"},
        ],
    },
    {
        "group": "人聲與唱腔",
        "cards": [
            {"id": "vocal_female", "label": "👩 換成女聲主唱", "layer": "prompt", "instruction": "在 Style Prompt 明確改為女聲主唱（expressive female lead vocal），移除男聲描述。"},
            {"id": "vocal_male", "label": "👨 換成男聲主唱", "layer": "prompt", "instruction": "在 Style Prompt 明確改為男聲主唱（expressive male lead vocal），移除女聲描述。"},
            {"id": "vocal_softer", "label": "🌸 唱腔更溫柔細膩", "layer": "prompt", "instruction": "人聲改為溫柔、貼耳、帶有氣息與細膩情感的抒情唱法，不要嘶吼。"},
            {"id": "vocal_stronger", "label": "🔥 唱腔更激昂爆發", "layer": "prompt", "instruction": "人聲加強爆發力、高音穿透力與戲劇張力，副歌要唱出衝破雲霄的感覺。"},
            {"id": "vocal_choir", "label": "🎶 副歌加厚大合唱", "layer": "prompt", "instruction": "在副歌加入壯闊和聲／男女大合唱幫腔，拉高史詩或洗腦齊唱感。"},
        ],
    },
    {
        "group": "配器與編曲",
        "cards": [
            {"id": "more_drums", "label": "🥁 鼓組再更重更炸", "layer": "prompt", "instruction": "強化鼓組打擊力度、低頻衝擊與過門滾奏，讓副歌更有重量。"},
            {"id": "less_drums", "label": "🪶 減少鼓組更純粹", "layer": "prompt", "instruction": "大幅降低或拿掉重鼓，改以鋼琴、弦樂或原聲樂器撐起節奏。"},
            {"id": "more_strings", "label": "🎻 加強弦樂史詩感", "layer": "prompt", "instruction": "加入寬闊流暢的交響弦樂群鋪底與拉高張力。"},
            {"id": "more_guitar", "label": "🎸 加強電吉他存在感", "layer": "prompt", "instruction": "突出失真／主奏電吉他 Riff 與間奏爆發。"},
            {"id": "more_acoustic", "label": "🎹 更偏原聲木吉他鋼琴", "layer": "prompt", "instruction": "減少電子合成器，改以溫暖原聲鋼琴、木吉他與真實管弦樂器為主。"},
            {"id": "more_electronic", "label": "🎛️ 更偏電子合成器", "layer": "prompt", "instruction": "強化類比／現代合成器音色、電音貝斯與科技空間感。"},
        ],
    },
    {
        "group": "情緒與張力",
        "cards": [
            {"id": "chorus_bigger", "label": "💥 副歌不夠炸再拉高", "layer": "all", "instruction": "大幅拉高副歌的情緒爆發力、配器厚度與高音張力，讓副歌一進來就有強烈爽感。"},
            {"id": "mood_sadder", "label": "💔 更悲傷滄桑", "layer": "all", "instruction": "情緒轉向深沉、哀愁、帶著失落與歷史滄桑感，詞句與和聲色彩更小調化。"},
            {"id": "mood_brighter", "label": "☀️ 更明亮熱血", "layer": "all", "instruction": "情緒轉向陽光、希望、激昂正向，副歌更有勝利與突破感。"},
            {"id": "wider_contrast", "label": "📈 主副歌落差拉大", "layer": "all", "instruction": "主歌刻意收斂安靜、配器精簡，等到副歌才讓全樂器與人聲一次炸開。"},
        ],
    },
    {
        "group": "歌詞與咬字",
        "cards": [
            {"id": "less_rap", "label": "🗣️ 太像唸經精簡字數", "layer": "lyrics", "instruction": "精簡每一行歌詞字數（控制在 8–13 音節內），增加換氣留白，絕不趕拍。"},
            {"id": "more_rhyme", "label": "🎵 押韻更工整順口", "layer": "lyrics", "instruction": "強化句尾押韻與對仗節奏，讓副歌更洗腦好上口。"},
            {"id": "more_imagery", "label": "🖼️ 意象更有畫面感", "layer": "lyrics", "instruction": "刪掉空洞口號，改用具體可看見的物件、光影、動作來寫故事。"},
        ],
    },
    {
        "group": "風格與混搭",
        "cards": [
            {"id": "stronger_style", "label": "🎯 原曲風味道加重", "layer": "prompt", "instruction": "大幅強化目標曲風的標誌性樂器、節奏型與唱腔，不要聽起來像普通流行歌。"},
            {"id": "more_contrast", "label": "😂 混搭反差感拉滿", "layer": "all", "instruction": "讓編曲風格更一本正經、氣勢更宏大，同時讓歌詞故事更荒謬日常／更具戲劇反差。"},
            {"id": "drop_conflict", "label": "🧹 拿掉突兀衝突元素", "layer": "all", "instruction": "移除 Style Prompt 與歌詞裡互相打架的雜亂配器，讓全曲風格統一聚焦。"},
        ],
    },
]

FEEDBACK_PRESETS: dict[str, str] = {
    card["id"]: card["instruction"]
    for grp in FEEDBACK_GROUPS
    for card in grp["cards"]
}


def build_plan_prompts(
    brief: str,
    lang: str,
    duration_preset: str,
    count: int = 2,
    style_cards: list[dict[str, Any]] | None = None,
    mood_card: dict[str, Any] | None = None,
    reference_card: dict[str, Any] | None = None,
) -> tuple[str, str]:
    lang_desc = LANG_LABELS.get(lang, LANG_LABELS["zh-TW"])
    dur_desc = DURATION_GUIDES.get(duration_preset, DURATION_GUIDES["full"])

    system = """你是一位頂尖的跨界音樂製作人、編曲師與樂理監製，專門協助「沒有樂理背景、但很有創意點子」的創作者做歌。

你的核心工作：
1. **嚴守風格卡與參考曲規格（最高優先級，禁止看名字瞎猜！）**：
   - 若使用者有指定【風格積木卡】或【查證過的參考曲卡】，你必須**嚴格遵守卡片指定的 BPM 區間、配器、氛圍與避雷禁忌（avoid）**。
   - **嚴格區分 OP（片頭曲）與 ED（片尾曲）**：看到「ED／片尾曲／抒情」時絕對禁止因為作品名帶「戰爭／英雄／傳說」就腦補成熱血軍歌！
   - 若使用者選了 2 張風格卡（混搭），必須清楚說明這兩種風格怎麼在配器與段落上融合製造反差。
2. **用大白話向總監提案**：使用者看不懂和弦級數，所以 `pitch_summary`、`vibe_highlights`、`contrast_design`、`vocal_direction` 一律用**繁體中文、有畫面感的大白話**說明這首歌聽起來會是什麼感覺。
3. **後台嚴守樂理護欄**：
   - `theory` 必須給出合理且互相一致的 `bpm`（55–210）、`key`（標準英文格式如 `D minor` 或 `C major`）、`time_signature`（`4/4`、`3/4`、`2/4`、`6/8`）、和弦進行與律動感。
   - `sections` 必須規劃清楚的能量曲線（1–10），**副歌能量必須高於主歌**（抒情 ED 也是柔和推進，不必強衝到 10）。
   - `style_prompt` 必須是一段**純英文**、精煉且高資訊密度的風格編曲提示詞（60–110 字，直接可用於 YuE2 與 ACE-Step 1.5；不要出現作品專有名詞，改寫成實際聲音特徵；不要出現無意義的 quality/masterpiece 垃圾詞）。
   - **語言、人聲性別與防斷頭強制規則**：`style_prompt` 必須明確標註**演唱語言**（例如 `Mandarin Chinese lyrics, sung in Chinese` / `Japanese lyrics, sung in Japanese` / `English lyrics`）、明確指定**主唱性別與唱腔**（如 `powerful female lead vocal`、`gentle tender male vocal`、`dramatic mixed choir`），以及加上 `clean 4-bar instrumental intro buildup` 避免 AI 第 0 秒突然開口斷頭！

請嚴格只輸出 JSON，不要有任何多餘說明或前言。"""

    schema = """{
  "proposals": [
    {
      "id": "A",
      "label": "方案 A：（4–10字風格定位）",
      "title_suggestion": "建議歌名",
      "pitch_summary": "2–3 句白話總結這首歌聽起來的感覺與亮點",
      "vibe_highlights": ["亮點1（白話）", "亮點2（白話）", "亮點3（白話）"],
      "contrast_design": "如果是混搭題材，說明曲風與故事如何製造反差；否則說明情緒推進設計",
      "vocal_direction": "白話說明人聲唱腔、性別/合唱配置、情緒變化",
      "style_prompt": "Pure English music style prompt for YuE2 / ACE-Step (genre, BPM, key feel, signature instruments, vocal delivery, production texture, mood progression).",
      "theory": {
        "bpm": 140,
        "key": "D minor",
        "time_signature": "4/4",
        "scale_mood": "自然小調配戲劇性導音，營造悲壯感",
        "chord_progression_core": "主歌 i - bVI - bIII - bVII；副歌 bVI - bVII - i - V",
        "rhythm_feel": "疾走八分音符貝斯與雙踏鼓推動"
      },
      "sections": [
        {"name": "前奏", "tag": "[Intro]", "bars": 4, "energy": 5, "chords": "i - bVI", "role": "瞬間抓住注意力", "arrangement": "弦樂急奏切入電吉他", "max_lines": 0},
        {"name": "主歌 1", "tag": "[Verse 1]", "bars": 8, "energy": 5, "chords": "i - bVI - bIII - bVII", "role": "鋪陳場景", "arrangement": "節奏收斂，突出主唱敘事", "max_lines": 4},
        {"name": "導歌", "tag": "[Pre-Chorus]", "bars": 4, "energy": 7, "chords": "iv - bVI - V", "role": "拉升張力", "arrangement": "軍鼓滾奏漸強", "max_lines": 2},
        {"name": "副歌", "tag": "[Chorus]", "bars": 8, "energy": 10, "chords": "bVI - bVII - i - V", "role": "情緒全面爆發與記憶點", "arrangement": "全樂器滿載、高亢主唱配和聲", "max_lines": 4}
      ]
    }
  ]
}"""

    extra_blocks: list[str] = []
    if style_cards:
        lines = []
        for sc in style_cards:
            bpm_r = sc.get("bpm") or [90, 130]
            lines.append(
                f"- 【{sc.get('name')} ({sc.get('en_name')})】BPM: {bpm_r[0]}–{bpm_r[1]}, 拍號: {sc.get('time_signature', '4/4')}, "
                f"配器: {', '.join(sc.get('instruments') or [])}, 氛圍: {', '.join(sc.get('vibes') or [])}"
                + (f", 禁止出現: {', '.join(sc.get('avoid') or [])}" if sc.get("avoid") else "")
            )
        extra_blocks.append("【使用者鎖定的風格積木卡（必須遵守）】\n" + "\n".join(lines))

    if mood_card:
        extra_blocks.append(
            f"【指定情緒卡】{mood_card.get('name')} ({mood_card.get('en_name')}): "
            f"調式傾向 {mood_card.get('scale', '')}, 形容詞 {', '.join(mood_card.get('adjs') or [])}"
        )

    if reference_card:
        src_kind = reference_card.get("source") or reference_card.get("provenance") or "curated_seed"
        if src_kind == "audio_analyzed":
            ref_hdr = "【本機音檔實測參考曲（BPM 與能量曲線為實測數據，請忠實貼近其聽感）】"
            bpm_lbl = "實測 BPM"
        elif src_kind == "web_assisted":
            ref_hdr = "【網路資料輔助整理之參考曲（背景來自公開資料，BPM／調性為輔助估計）】"
            bpm_lbl = "參考 BPM（估計）"
        elif src_kind == "ai_estimated":
            ref_hdr = "【AI 推估參考曲（未查得外部實測資料，僅作大方向參考）】"
            bpm_lbl = "推估 BPM"
        else:
            ref_hdr = "【風格範本參考曲（作為曲風與結構基準）】"
            bpm_lbl = "參考 BPM"
        extra_blocks.append(
            f"{ref_hdr}\n"
            f"- 曲目：{reference_card.get('title')}（{reference_card.get('work', '')} / {reference_card.get('role', '')}）\n"
            f"- {bpm_lbl}：{reference_card.get('bpm')} | 調性：{reference_card.get('key')} | 能量曲線：{reference_card.get('energy_curve')}\n"
            f"- 白話聽感：{reference_card.get('mood_summary')}\n"
            f"- 英文音樂特徵：{reference_card.get('style_traits')}\n"
            + (f"- 避免出現的衝突元素：{', '.join(reference_card.get('avoid') or [])}" if reference_card.get("avoid") else "")
        )

    cards_section = ("\n\n" + "\n\n".join(extra_blocks)) if extra_blocks else ""

    user = (
        f"【使用者的情境與創意點子】\n{brief}{cards_section}\n\n"
        f"【目標歌詞語言】{lang_desc}\n"
        f"【目標篇幅】{dur_desc}\n"
        f"【提案數量】請產出 {count} 個**切入角度明顯不同**的方案（在遵守風格卡與參考曲基調的前提下，做出不同的編曲層次或敘事切入），讓使用者可以二選一。\n\n"
        f"請嚴格依照以下 JSON 結構輸出：\n{schema}"
    )
    return system, user


def build_lyrics_prompts(brief: str, spec: dict[str, Any], lang: str, max_units: int = 16) -> tuple[str, str]:
    lang_desc = LANG_LABELS.get(lang, LANG_LABELS["zh-TW"])
    sec_lines = []
    for s in spec.get("sections") or []:
        sec_lines.append(
            f"- {s.get('tag')} ({s.get('name')}): {s.get('bars')}小節, 能量 {s.get('energy')}/10, "
            f"建議行數 {s.get('max_lines')} 行, 任務：{s.get('role')}（編曲：{s.get('arrangement')}）"
        )
    sec_block = "\n".join(sec_lines)

    system = f"""你是頂尖的職業作詞人，專精把創意點子寫成「**真的能唱、好上口、情緒有層次**」的結構化歌詞。

硬性規則：
1. **目標語言**：{lang_desc}。
2. **段落標籤**：一律使用英文方括號標籤（如 `[Intro]`, `[Verse 1]`, `[Pre-Chorus]`, `[Chorus]`, `[Bridge]`, `[Outro]`），並嚴格依照製作單的段落順序與行數寫作。
3. **防唸經字數護欄**：每一行可唱歌詞控制在 **6 到 {max_units} 個音節（中文字或英文音節）以內**，句子有節奏感、留換氣點、副歌要有洗腦記憶句（Hook）。
4. **防斷頭前奏與編曲提示**：開頭**必須**先寫 `[Intro]` 與一行具體的英文圓括號器樂前奏描述（例如 `(4-bar dramatic brass fanfare and snare drum roll, building tension before vocals enter)`），絕對不要第 0 秒直接開口唱；其餘純音樂間奏／尾奏亦用英文圓括號標示。
5. **只輸出歌詞本文**，不要加任何前言、結語或解說。"""

    user = (
        f"【原始創意點子】\n{brief}\n\n"
        f"【核可的製作單】\n"
        f"- 歌名方向：{spec.get('title_suggestion', '')}\n"
        f"- 風格摘要：{spec.get('pitch_summary', '')}\n"
        f"- 反差／敘事設計：{spec.get('contrast_design', '')}\n"
        f"- 人聲方向：{spec.get('vocal_direction', '')}\n"
        f"- 節奏與調性：{spec.get('theory', {}).get('bpm', 120)} BPM, {spec.get('theory', {}).get('key', 'C major')}, {spec.get('theory', {}).get('time_signature', '4/4')}\n\n"
        f"【段落結構表】\n{sec_block}\n\n"
        f"請直接輸出完整結構化歌詞："
    )
    return system, user


def build_abc_prompts(spec: dict[str, Any], lyrics: str) -> tuple[str, str]:
    th = spec.get("theory") or {}
    bpm = th.get("bpm", 120)
    key = th.get("key", "C major")
    ts = th.get("time_signature", "4/4")

    system = """你是專業作曲家，專門輸出乾淨、標準、可直接被合成器播放與 YuE2 讀取的 **ABC 樂譜（ABC notation）**。

硬性規則：
1. 必須包含完整表頭：`X:1`, `T:...`, `M:...`, `L:1/8`, `Q:1/4=...`, `K:...`。
2. 每個小節都要加上和弦標記（例如 `"Dm"D2 F2 A2 d2 |`），且和弦必須符合指定調性與製作單的和弦進行。
3. 用 `% [Verse 1]`、`% [Chorus]` 註解標示段落。
4. **副歌旋律音域必須明顯高於主歌**（例如主歌在中音區 `C`–`A`，副歌拉高到 `c`–`g`），讓外行人一聽試聽就能立刻聽出副歌衝上去的層次感。
5. 只輸出純 ABC 樂譜文字，不要加任何解說或 markdown 符號。"""

    user = (
        f"【製作單】\n"
        f"- 歌名：{spec.get('title_suggestion') or 'Song'}\n"
        f"- BPM：{bpm} | 調性：{key} | 拍號：{ts}\n"
        f"- 核心和弦：{th.get('chord_progression_core', '')}\n"
        f"- 律動：{th.get('rhythm_feel', '')}\n"
        f"- 曲式段落：{json.dumps(spec.get('sections') or [], ensure_ascii=False)}\n\n"
        f"【歌詞參考（用來抓段落情緒與節奏）】\n{lyrics[:1800]}\n\n"
        f"請寫出一份 24–40 小節、旋律抓耳且主副歌層次分明的標準 ABC 樂譜："
    )
    return system, user


def build_audit_prompts(
    brief: str,
    spec: dict[str, Any],
    lyrics: str,
    local_report: dict[str, Any],
    style_cards: list[dict[str, Any]] | None = None,
    reference_card: dict[str, Any] | None = None,
) -> tuple[str, str]:
    system = """你是務實、講大白話的音樂製作監製，負責在花費 GPU 渲染前幫外行創作者掃「技術硬傷」。

最高原則（防平庸化、防吹毛求疵）：
1. **絕對尊重使用者的刻意混搭**：如果使用者明確裝備了多張風格卡（例如「魂系 Boss × R&B」或「北韓進行曲 × 菜市場罵街」），這是創作者**故意要的反差靈魂**，**嚴禁建議把其中一種風格刪掉或改回安全平庸的單一曲風**！你只能幫它檢查有沒有自相矛盾的指令（例如一邊寫 `no drums` 一邊寫 `drum beat`）。
2. **只抓真正會影響成曲的硬傷**：
   - `必須修`：只限真正會導致渲染失敗或難聽的硬傷（缺前奏會斷頭、語言與唱腔嚴重錯配、Prompt 與歌詞自相矛盾、主副歌完全沒區分）。
   - `建議修`：明顯字數太擠會像唸經、或副歌 hook 偏弱。
   - **不要為了證明自己很認真而硬找碴！** 若稿件已無明顯硬傷（80 分以上），`issues` 可以是空陣列 `[]`，直接在 `verdict` 鼓勵使用者送去渲染用耳朵聽。

輸出 JSON：
{
  "score": 82,
  "verdict": "一句白話總評（直接告訴外行人現在能不能直接去渲染）",
  "issues": [
    {
      "severity": "必須修 | 建議修 | 提醒",
      "category": "可唱性 | 副歌張力 | 風格融合 | Prompt精準度",
      "location": "段落名稱或 Style Prompt",
      "message": "用白話說明聽起來會哪裡怪",
      "suggestion": "具體怎麼改"
    }
  ]
}
只輸出 JSON。"""

    locked_info = []
    if style_cards:
        locked_info.append("使用者刻意裝備的風格卡（禁止建議刪除）：" + " × ".join(f"{c.get('name')} ({c.get('en_name')})" for c in style_cards))
    if reference_card:
        locked_info.append(f"鎖定參考曲：{reference_card.get('title')}（{reference_card.get('role')} · {reference_card.get('bpm')} BPM）")
    locked_block = ("\n【已鎖定創作意圖】\n" + "\n".join(locked_info) + "\n") if locked_info else ""

    user = (
        f"【原始點子】\n{brief}\n"
        f"{locked_block}\n"
        f"【英文 Style Prompt】\n{spec.get('style_prompt', '')}\n\n"
        f"【歌詞】\n{lyrics}\n\n"
        f"【系統本地字數檢查結果】\n{json.dumps(local_report.get('stats'), ensure_ascii=False)}\n"
        f"本地發現的問題：{json.dumps(local_report.get('issues'), ensure_ascii=False)}\n"
    )
    return system, user


def build_custom_feedback_cards_prompt(brief: str, spec: dict[str, Any], lyrics: str, audit: dict[str, Any] | None = None) -> tuple[str, str]:
    """針對這首歌當下的規格、歌詞與體檢，產生 5 張「因歌而生的客製微調卡片」。"""
    system = """你是音樂製作人，請針對「這首歌目前的版本」預先擬出 5 張使用者聽完後**最可能想按**的客製「說人話微調卡片」。
規則：
1. 每張卡片要非常具體地對應這首歌的實際樂器、段落或故事（例如「拿掉 R&B 鼓機只留管風琴」「副歌拉丁語和聲再加厚」「把主歌老太婆台詞縮短」），不要寫空泛通用語。
2. 輸出嚴格 JSON：
{"cards": [{"label": "簡短按鈕文字（10字內含 emoji）", "layer": "prompt | lyrics | theory | all", "instruction": "具體修改指令（繁體中文 1–2 句）"}]}"""

    user = (
        f"【創意簡報】{brief}\n"
        f"【目前 Style Prompt】{spec.get('style_prompt', '')}\n"
        f"【目前樂理】{json.dumps(spec.get('theory') or {}, ensure_ascii=False)}\n"
        f"【目前歌詞】\n{lyrics[:1500]}\n"
        + (f"【最近體檢總評】{audit.get('verdict', '')}\n" if isinstance(audit, dict) else "")
    )
    return system, user


def build_revise_prompts(brief: str, spec: dict[str, Any], lyrics: str, abc: str, feedback: str) -> tuple[str, str]:
    system = """你是音樂製作總監，使用者聽完歌曲（或看完初稿）後給你修改意見。
你必須精準判斷應該修改哪幾層（英文 `style_prompt`、歌詞 `lyrics`、以及同步更新完整 `theory`、`pitch_summary` 與 `sections`），避免規格彼此自相矛盾。

規則：
1. 沒被要求大改的優點要保留，不要整個寫偏題。
2. 保持原歌詞語言與 `[Verse]`/`[Chorus]` 英文段落標籤格式。
3. `style_prompt` 必須維持**純英文**（禁止夾雜任何中文或日文字元），且不要出現作品名。
4. 若你刪除了某種配器、改了節奏、調性或段落結構，`theory`（含 `bpm`、`key`、`time_signature`、`rhythm_feel`、`chord_progression_core`）、`pitch_summary` 與 `sections` 必須同步更新一致（避免下一輪體檢抓到舊規格矛盾）。
5. 用繁體中文在 `change_summary` 簡短向使用者說明「你幫他動了哪些地方、為什麼這樣改會更有感」。

嚴格只輸出 JSON：
{
  "change_summary": "2–3 句白話說明這次改了什麼",
  "style_prompt": "Pure English updated Style Prompt",
  "pitch_summary": "同步更新後的白話風格摘要（繁體中文）",
  "theory": {
    "bpm": 140,
    "key": "D minor",
    "time_signature": "4/4",
    "rhythm_feel": "同步更新後的節奏律動描述（繁體中文）",
    "chord_progression_core": "同步更新後的和弦進行"
  },
  "sections": [
    {"name": "前奏", "tag": "[Intro]", "bars": 4, "energy": 5, "chords": "i - bVI", "role": "開場", "arrangement": "更新後的編曲", "max_lines": 0}
  ],
  "lyrics": "更新後的完整結構化歌詞"
}"""

    user = (
        f"【原始點子】\n{brief}\n\n"
        f"【目前 Style Prompt】\n{spec.get('style_prompt', '')}\n"
        f"【目前樂理與段落】\n{json.dumps({'theory': spec.get('theory') or {}, 'sections': spec.get('sections') or []}, ensure_ascii=False)}\n\n"
        f"【目前歌詞】\n{lyrics}\n\n"
        f"【使用者的白話回饋】\n{feedback}\n"
    )
    return system, user


# ---------------------------------------------------------------------------
# MOSS-Image 專輯封面視覺總監（8 款唱片畫風預設 ＋ MOSS 原生版面 JSON）
# ---------------------------------------------------------------------------
COVER_STYLE_PRESETS: list[dict[str, str]] = [
    {
        "id": "anime_poster",
        "label": "🎬 日系動畫單曲封面",
        "en_style": "High-contrast Japanese cel-shaded anime key visual illustration, dramatic rim lighting, dynamic sweeping clouds and motion particles, crisp clean ink lines, vivid theatrical color palette",
    },
    {
        "id": "citypop_vinyl",
        "label": "🌇 80s 復古黑膠／City Pop",
        "en_style": "1980s Japanese City Pop vinyl album cover painting by Hiroshi Nagai inspired aesthetic, crisp gouache acrylic flatness, turquoise twilight sky, neon palm reflections, nostalgic sunset palette",
    },
    {
        "id": "propaganda_poster",
        "label": "🚩 復古宣傳海報／進行曲風",
        "en_style": "Bold mid-century socialist constructivist lithograph propaganda poster art, strong diagonal heroic composition, vermilion red, ochre gold and charcoal ink palette, textured vintage screenprint grain",
    },
    {
        "id": "dark_fantasy_oil",
        "label": "⚔️ 暗黑魂系奇幻油畫",
        "en_style": "Monumental dark fantasy classical oil painting, dramatic chiaroscuro candlelight, ancient gothic cathedral ruins, heavy painterly impasto brushwork, muted ash gold and deep obsidian tones",
    },
    {
        "id": "cyberpunk_neon",
        "label": "🌃 賽博龐克雨夜霓虹",
        "en_style": "Cinematic cyberpunk rain-soaked metropolis photography-illustration hybrid, glowing magenta and cyan neon reflections on wet asphalt, atmospheric mist, anamorphic lens bokeh",
    },
    {
        "id": "ukiyoe_ink",
        "label": "🌊 浮世繪／水墨和風",
        "en_style": "Traditional Japanese woodblock ukiyo-e and sumi-e ink wash fusion on textured washi paper, expressive calligraphic brush strokes, indigo Prussian blue, vermilion seal accents, gold leaf highlights",
    },
    {
        "id": "indie_minimal",
        "label": "💿 極簡獨立唱片設計",
        "en_style": "Minimalist modern indie record sleeve graphic design, Swiss grid typography sensibility, subtle matte paper texture, single evocative central motif with generous negative space",
    },
    {
        "id": "cinematic_photo",
        "label": "🎞️ 35mm 電影劇照質感",
        "en_style": "35mm analog film still photography, Kodak Portra grain, natural golden-hour backlighting, shallow depth of field, intimate candid storytelling composition",
    },
]


def build_cover_prompt_prompts(
    *,
    title: str,
    subtitle: str,
    brief: str,
    spec: dict[str, Any] | None,
    lyrics: str,
    style_preset_id: str = "anime_poster",
    include_title: bool = True,
    aspect: str = "1:1",
    extra_note: str = "",
) -> tuple[str, str]:
    """產出 MOSS-Image 原生版面 JSON（對齊 Novel Studio moss_layout_json 規範，支援原生多語歌名排版）。"""
    preset = next((p for p in COVER_STYLE_PRESETS if p["id"] == style_preset_id), COVER_STYLE_PRESETS[0])
    aspect_desc = {
        "1:1": "square 1:1 album cover",
        "16:9": "widescreen 16:9 music video thumbnail",
        "9:16": "vertical 9:16 short-video cover poster",
    }.get(aspect, "square 1:1 album cover")

    system = """You are an Art Director creating a MOSS-Image native layout JSON prompt for an album/single cover.

Output format (STRICT single-line JSON object, exact keys, no Markdown fences):
{"summary":{"caption":"<60-150 words plain English prose describing the entire finished album cover>"},"items":[{"label":"character|object|text","caption":"<visual description and position>","text":"<only for label=text, exact verbatim string>"}]}

Rules:
1. Dominant art style: open summary.caption with the requested art medium/style and aspect framing; keep lighting, brushwork, and palette 100% faithful to that medium.
2. items: 2 to 5 separate JSON objects. Each object has "label" ("character", "object", or "text") and "caption" describing appearance, materials, and frame position (top, bottom, left, right, center, foreground, background).
3. Typography (CRITICAL):
   - If visible title text IS requested, include a dedicated {"label":"text","caption":"...","text":"..."} item for the title (and optionally one for the subtitle).
   - Copy the exact text VERBATIM in its original language (Traditional Chinese stays Traditional Chinese, Japanese stays Japanese). NEVER translate, shorten, or alter it.
   - Specify clear typography placement, contrast color, and typeface style (e.g., bold condensed serif, brush calligraphy, clean sans-serif) so it integrates naturally as professional record-sleeve graphic design.
   - If visible text is NOT requested, include NO "text" item and explicitly design a clean text-free illustration.
4. No quality buzzwords ("masterpiece", "8k"), no bounding boxes, no negative prompt, no explanations. Reply with the JSON object ONLY."""

    spec_summary = (spec or {}).get("pitch_summary") or ""
    style_en = (spec or {}).get("style_prompt") or ""
    th = (spec or {}).get("theory") or {}
    lyric_excerpt = "\n".join((lyrics or "").splitlines()[:16])

    text_instruction = (
        f"YES — render the exact title verbatim: \"{title}\""
        + (f" and subtitle verbatim: \"{subtitle}\"" if subtitle.strip() else "")
        if include_title
        else "NO — pure artwork with ZERO text, letters, logos, or watermarks."
    )

    user = (
        f"Format: {aspect_desc}\n"
        f"Target Visual Art Style: {preset['en_style']}\n"
        f"Visible Text on Cover: {text_instruction}\n"
        f"Song Title: {title}\n"
        f"Song Concept / Brief: {brief}\n"
        f"Musical Mood & Direction: {spec_summary}\n"
        f"Musical Style Traits: {style_en} ({th.get('bpm', '')} BPM, {th.get('key', '')})\n"
        f"Lyrics Excerpt (for visual imagery):\n{lyric_excerpt}\n"
        + (f"Director Extra Visual Note: {extra_note}\n" if extra_note.strip() else "")
    )
    return system, user
