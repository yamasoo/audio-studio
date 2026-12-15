# -*- coding: utf-8 -*-
"""Audio Studio 隔離單元測試：絕不污染正式 config.json / data/ / songs/。"""
from __future__ import annotations

import io
import math
import struct
import sys
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for extra in (ROOT, ROOT / "vendor" / "fekit" / "py"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from studio import comfy, config, project, providers, references, styles, theory  # noqa: E402

_TMP_ROOT = tempfile.TemporaryDirectory(prefix="as_test_isolated_")
_TMP_PATH = Path(_TMP_ROOT.name)


def setUpModule():
    """E2 修正：把所有資料與設定路徑隔離至暫存目錄，避免測試污染正式資料。"""
    config.CONFIG_PATH = _TMP_PATH / "config.json"
    styles.DATA_DIR = _TMP_PATH / "data"
    styles.STYLES_PATH = styles.DATA_DIR / "styles.json"
    references.DATA_DIR = _TMP_PATH / "data"
    references.PACKS_DIR = references.DATA_DIR / "ref_packs"
    references.LEGACY_REFS_PATH = references.DATA_DIR / "references.json"


def tearDownModule():
    _TMP_ROOT.cleanup()


class TestTheoryAndProviders(unittest.TestCase):
    def test_keyscale_and_bpm(self):
        # MD-01 回歸測試：所有英文 major/maj 不得被誤判為 minor
        cases = [
            ("C major", "C major"),
            ("D major", "D major"),
            ("Bb major", "Bb major"),
            ("F# major", "F# major"),
            ("G maj", "G major"),
            ("G大調", "G major"),
            ("C", "C major"),
            ("Dm", "D minor"),
            ("E minor", "E minor"),
            ("F#m", "F# minor"),
            ("A min", "A minor"),
            ("A小調", "A minor"),
            ("D Dorian", "D Dorian"),
            ("E Phrygian", "E Phrygian"),
            ("F Lydian", "F Lydian"),
            ("", "C major"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(theory.normalize_keyscale(raw), expected)
        # MD-13 回歸測試：12/8、9/8、5/4、7/8 不被強制折回 4/4
        self.assertEqual(theory.normalize_timesig("12/8"), "12/8")
        self.assertEqual(theory.normalize_timesig("9/8"), "9/8")
        self.assertEqual(theory.normalize_timesig("5/4"), "5/4")
        self.assertEqual(theory.clamp_bpm(999), 210)
        self.assertEqual(theory.clamp_bpm(10), 55)

    def test_md07_chord_and_bar_validation(self):
        # MD-07 回歸測試：驗證和弦進行符號與總小節數／預估曲長
        clean, bad = theory.validate_chord_progression("Cmaj7 - C/G - Csus4 - INVALID_XYZ - Am7")
        self.assertEqual(clean, "Cmaj7 - C/G - Csus4 - Am7")
        self.assertEqual(bad, ["INVALID_XYZ"])
        prop = theory.normalize_spec_proposal({
            "theory": {"bpm": 120, "key": "D Dorian", "time_signature": "12/8", "chord_progression_core": "I - V - vi - IV - NOPE"},
            "sections": [{"name": "短歌", "tag": "[Chorus]", "bars": 4, "energy": 8, "chords": "Dm7 - BAD!"}],
        })
        self.assertEqual(prop["theory"]["key"], "D Dorian")
        self.assertEqual(prop["theory"]["time_signature"], "12/8")
        self.assertEqual(prop["theory"]["total_bars"], 4)
        # 12/8 為 6.0 四分音符拍/小節：4 小節 * 6 拍 / 120 BPM * 60 = 12 秒（不再錯算成 8 秒）
        self.assertEqual(prop["theory"]["estimated_duration_sec"], 12)
        self.assertTrue(any("無效符號" in w for w in prop["theory"]["warnings"]))
        self.assertTrue(any("小調系" in w for w in prop["theory"]["warnings"]))
        self.assertTrue(any("偏短" in w for w in prop["theory"]["warnings"]))
        enriched = theory.enrich_render_style("Epic march", prop)
        self.assertIn("chord progression", enriched)
        self.assertIn("structure: Chorus", enriched)

    def test_resolve_api_key_env_allowlist(self):
        # SEC-02 回歸測試：精確白名單、不跨 App 讀 Keyring、封鎖任意第三方 HTTPS 主機
        with mock.patch.dict("os.environ", {"AWS_SECRET_ACCESS_KEY": "leaked!", "DEEPSEEK_API_KEY": "sk-ok", "RANDOM_CUSTOM_API_KEY": "sk-blocked"}, clear=False):
            self.assertEqual(config.resolve_api_key("test_sec_prov", "AWS_SECRET_ACCESS_KEY"), ("", ""))
            self.assertEqual(config.resolve_api_key("test_sec_prov", "RANDOM_CUSTOM_API_KEY"), ("", ""))
            self.assertEqual(config.resolve_api_key("test_sec_prov", "DEEPSEEK_API_KEY"), ("sk-ok", "env:DEEPSEEK_API_KEY"))
        self.assertEqual(config.KEYRING_SERVICES, ("audio-studio",))
        self.assertEqual(config.validate_provider_url("http://127.0.0.1:8080/v1/"), "http://127.0.0.1:8080/v1")
        self.assertEqual(config.validate_provider_url("https://api.deepseek.com/v1"), "https://api.deepseek.com/v1")
        for bad_url in ("file:///etc/passwd", "http://169.254.169.254/latest", "http://evil.example.com/v1", "https://evil.example/v1"):
            with self.assertRaises(ValueError):
                config.validate_provider_url(bad_url)

    def test_sec01_config_whitelist_and_launch_cmd(self):
        # SEC-01 回歸測試：禁止寫入未授權鍵、禁止透過 Web API 改 basalt.bin / comfy.launch_cmd / comfy.python、禁止 python -c 與 .bat
        with self.assertRaises(ValueError):
            config.sanitize_config_update({"evil_key": 123})
        with self.assertRaises(ValueError):
            config.sanitize_config_update({"basalt": {"bin": "C:/tmp/evil.exe", "args": "--x"}})
        with self.assertRaises(ValueError):
            config.sanitize_config_update({"basalt": {"workdir": "C:/tmp/evil", "host": "0.0.0.0"}})
        with self.assertRaises(ValueError):
            config.sanitize_config_update({"library": "C:/Windows/System32"})
        with self.assertRaises(ValueError):
            config.sanitize_config_update({"comfy": {"launch_cmd": "C:/tmp/evil.bat"}})
        with self.assertRaises(ValueError):
            config.validate_launch_cmd("cmd.exe /c calc.exe")
        with self.assertRaises(ValueError):
            config.validate_launch_cmd('python -c "__import__(\'os\').system(\'calc\')"')
        with self.assertRaises(ValueError):
            config.validate_launch_cmd("C:/tmp/evil.bat")
        with self.assertRaises(ValueError):
            config.validate_launch_cmd("python.exe main.py & calc.exe")
        self.assertEqual(config.validate_launch_cmd("python.exe main.py --port 8188"), "python.exe main.py --port 8188")

    def test_sec05_ast_style_import_never_executes_code(self):
        # SEC-05 回歸測試：惡意 prompt_data.py 不可被執行，僅解析字面量 dict
        with tempfile.TemporaryDirectory() as tmp:
            evil_py = Path(tmp) / "prompt_data.py"
            marker = Path(tmp) / "pwned.txt"
            evil_py.write_text(
                f"import pathlib\npathlib.Path(r'{marker}').write_text('pwned')\n"
                "GENRE_DATA = {'Rock_搖滾': {'bpm': (120, 140), 'instruments': ['guitar'], 'vibes': ['energetic']}}\n",
                encoding="utf-8",
            )
            res = styles.import_from_comfy_prompt_data(evil_py)
            self.assertFalse(marker.exists(), "AST parser must NEVER execute external Python code!")
            self.assertEqual(len(res["genres"]), 1)

    def test_sanitize_style_prompt_strips_cjk(self):
        # E7 驗證：移除誤混入的簡繁中文與日文字元
        dirty = "Dark gothic choir, 压迫感 strong brass, 悲壯 strings"
        clean = theory.sanitize_style_prompt(dirty)
        self.assertNotIn("压", clean)
        self.assertNotIn("悲", clean)
        self.assertIn("Dark gothic choir", clean)
        self.assertIn("strong brass", clean)

    def test_prosody_audit_flags_long_line_and_missing_chorus(self):
        lyrics = "[Verse 1]\n這是一句超級無敵霹靂無敵長到歌手完全沒有辦法換氣肯定會唱成唸經的歌詞測試"
        rep = theory.local_prosody_audit(lyrics, max_units=16)
        cats = [x["category"] for x in rep["issues"]]
        self.assertIn("防唸經（字數過密）", cats)
        self.assertIn("結構", cats)

    def test_normalize_abc_adds_headers(self):
        abc = '"Dm"D2 F2 A2 d2 | "G"G2 B2 d2 g2 |'
        out = theory.normalize_abc(abc, title="Test", bpm=140, key="D minor", ts="4/4")
        self.assertIn("X:1", out)
        self.assertIn("Q:1/4=140", out)
        self.assertIn("K:Dm", out)

    def test_parse_json_strips_think_block(self):
        raw = "<think>let me think...</think>\n```json\n{\"ok\": true, \"bpm\": 132}\n```"
        obj = providers.parse_json_response(raw)
        self.assertEqual(obj["bpm"], 132)


class TestComfyGraphs(unittest.TestCase):
    def test_yue2_graph_with_auto_abc_and_short_override(self):
        # E5 驗證：精簡版 (short) 優先於 yue2_cfg.mode = "full"
        g, sd = comfy.build_yue2_graph(
            style="Epic orchestral march, 122 bpm",
            lyrics="[Chorus]\n青蔥為什麼漲五塊",
            yue2_cfg=config.DEFAULT_CONFIG["comfy"]["yue2"],
            seed=12345,
            abc_text="",
            use_abc_planning=True,
            duration_preset="short",
        )
        self.assertEqual(sd, 12345)
        self.assertIn("2", g)
        self.assertEqual(g["2"]["inputs"]["mode"], "short")
        self.assertEqual(g["3"]["inputs"]["mode"], "short")
        self.assertLessEqual(g["3"]["inputs"]["max_duration"], 150.0)
        self.assertEqual(g["8"]["class_type"], "SaveAudio")

    def test_yue2_graph_with_user_abc(self):
        g, _ = comfy.build_yue2_graph(
            style="J-rock anime opening",
            lyrics="[Chorus]\nFly high",
            yue2_cfg=config.DEFAULT_CONFIG["comfy"]["yue2"],
            abc_text="X:1\nK:Dm\nD2 F2 A2 d2 |",
            use_abc_planning=True,
        )
        self.assertNotIn("2", g)
        self.assertIn("X:1", g["3"]["inputs"]["abc"])

    def test_acestep_graph_carries_theory(self):
        g, sd = comfy.build_acestep_graph(
            style="Symphonic J-rock",
            lyrics="[Chorus]\nGo!",
            acestep_cfg=config.DEFAULT_CONFIG["comfy"]["acestep"],
            bpm=175,
            keyscale="E minor",
            time_signature="4/4",
            lang="ja",
            seed=777,
        )
        self.assertEqual(sd, 777)
        enc = g["5"]["inputs"]
        self.assertEqual(enc["bpm"], 175)
        self.assertEqual(enc["keyscale"], "E minor")
        self.assertEqual(enc["language"], "ja")
        self.assertEqual(enc["timesignature"], "4")

    def test_yue2_cover_graph_uses_sheetsage2(self):
        g, sd = comfy.build_yue2_cover_graph(
            ref_audio_name="draft_01.flac",
            style="Epic orchestral march",
            lyrics="[Chorus]\nForward!",
            yue2_cfg=config.DEFAULT_CONFIG["comfy"]["yue2"],
            seed=999,
        )
        self.assertEqual(sd, 999)
        self.assertEqual(g["3"]["class_type"], "LoadAudio")
        self.assertEqual(g["3"]["inputs"]["audio"], "draft_01.flac")
        self.assertEqual(g["4"]["class_type"], "SheetSage2AudioToABC")
        self.assertEqual(g["5"]["inputs"]["abc"], ["4", 0])

    def test_cancel_prompt_respects_queue_vs_running(self):
        # E4 驗證：在 pending 佇列時只刪佇列不誤殺 interrupt；在 running 時才 interrupt
        calls = []

        def fake_req(base, path, data=None, timeout=5, raw=False):
            calls.append((path, data))
            if path == "/queue" and data is None:
                return {"queue_pending": [[1, "pid_pending"]], "queue_running": [[0, "pid_running"]]}
            return {}

        with mock.patch.object(comfy, "_req", side_effect=fake_req):
            r1 = comfy.cancel_prompt("http://127.0.0.1:8188", "pid_pending")
            self.assertEqual(r1, "deleted_from_queue")
            self.assertIn(("/queue", {"delete": ["pid_pending"]}), calls)
            self.assertNotIn(("/interrupt", {}), calls)

            calls.clear()
            r2 = comfy.cancel_prompt("http://127.0.0.1:8188", "pid_running")
            self.assertEqual(r2, "interrupted")
            self.assertIn(("/interrupt", {}), calls)

    def test_moss_cover_graph_and_model_guess(self):
        # 驗證 MOSS-ALT 封面 Graph（含 LoraLoaderModelOnly 串接與觸發詞）與 /object_info 自動偵測
        g, sd = comfy.build_moss_cover_graph(
            prompt='{"summary":{"caption":"Anime poster"},"items":[{"label":"text","caption":"top","text":"破曉"}]}',
            moss_cfg={
                "unet_name": "hassakuMoss2_int8_convrot.safetensors",
                "clip_name": "qwen3.5_9b_w4a8_gptq.safetensors",
                "vae_name": "flux2-vae_small.safetensors",
                "steps": 6,
                "cfg": 1.5,
                "sampler": "euler",
                "scheduler": "simple",
                "loras": [
                    {"name": "moss_image_sft_4step_v2.0.safetensors", "strength": 1.0, "on": True, "trigger": ""},
                    {"name": "style_retro.safetensors", "strength": 0.75, "on": True, "trigger": "retro_vinyl"},
                    {"name": "disabled.safetensors", "strength": 1.0, "on": False, "trigger": "ignored"},
                ],
            },
            aspect="16:9",
            seed=4242,
        )
        self.assertEqual(sd, 4242)
        self.assertEqual(g["2"]["inputs"]["type"], "moss_image")
        self.assertEqual(g["20"]["class_type"], "LoraLoaderModelOnly")
        self.assertEqual(g["20"]["inputs"]["lora_name"], "moss_image_sft_4step_v2.0.safetensors")
        self.assertEqual(g["21"]["inputs"]["model"], ["20", 0])
        self.assertEqual(g["8"]["inputs"]["model"], ["21", 0])
        self.assertEqual(g["8"]["inputs"]["steps"], 6)
        self.assertEqual(g["8"]["inputs"]["sampler_name"], "euler")
        self.assertIn("retro_vinyl", g["5"]["inputs"]["text"])
        self.assertNotIn("ignored", g["5"]["inputs"]["text"])
        self.assertEqual(g["7"]["class_type"], "EmptyFlux2LatentImage")
        self.assertEqual((g["7"]["inputs"]["width"], g["7"]["inputs"]["height"]), (1280, 720))

        def fake_obj(base, path, data=None, timeout=8, raw=False):
            if "UNETLoader" in path:
                return {"UNETLoader": {"input": {"required": {"unet_name": [["other.safetensors", "hassakuMoss2_int8_convrot.safetensors"]]}}}}
            if "CLIPLoader" in path:
                return {"CLIPLoader": {"input": {"required": {"clip_name": [["qwen3.5_9b_w4a8_gptq.safetensors"]]}}}}
            if "VAELoader" in path:
                return {"VAELoader": {"input": {"required": {"vae_name": [["flux2-vae_small.safetensors"]]}}}}
            if "LoraLoaderModelOnly" in path:
                return {"LoraLoaderModelOnly": {"input": {"required": {"lora_name": [["moss_image_sft_4step_v2.0.safetensors"]]}}}}
            return {}

        with mock.patch.object(comfy, "_req", side_effect=fake_obj):
            det = comfy.guess_moss_models("http://127.0.0.1:8188")
        self.assertEqual(det["unet_name"], "hassakuMoss2_int8_convrot.safetensors")
        self.assertEqual(det["clip_name"], "qwen3.5_9b_w4a8_gptq.safetensors")
        self.assertEqual(det["vae_name"], "flux2-vae_small.safetensors")
        self.assertEqual(det["lora_4step"], "moss_image_sft_4step_v2.0.safetensors")
        self.assertIn("moss_image_sft_4step_v2.0.safetensors", det["available"]["loras"])


class TestProjectLifecycle(unittest.TestCase):
    def test_cand_id_validation(self):
        # E11 驗證：阻擋任何路徑穿越字元
        self.assertEqual(project.validate_cand_id("cand_20261215_093000_ab12c"), "cand_20261215_093000_ab12c")
        for bad in ("../evil", "cand_1\\..\\x", "master", "cand_20261215_093000_ZZZZ"):
            with self.assertRaises(ValueError):
                project.validate_cand_id(bad)

    def test_candidate_adopt_delete_prune_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = {"library": tmp}
            song = project.create_song("蔥價保衛戰", brief="北韓進行曲罵街", cfg=cfg)
            sid = song["meta"]["id"]
            project.save_lyrics(sid, "[Intro]\n(Brass)\n\n[Chorus]\n舊版快照歌詞", cfg=cfg)

            c1 = project.add_candidate(sid, b"FAKEFLAC1", ".flac", {"engine": "yue2", "seed": 1, "lyrics_snapshot": "[Chorus]\n渲染當下的真實歌詞", "style_prompt": "Original march style", "bpm": 122, "key": "C major"}, cfg=cfg)
            import time as _t
            _t.sleep(0.02)
            c2 = project.add_candidate(sid, b"FAKEFLAC2", ".flac", {"engine": "yue2", "seed": 2}, cfg=cfg)
            _t.sleep(0.02)
            c3 = project.add_candidate(sid, b"FAKEFLAC3", ".flac", {"engine": "yue2", "seed": 3}, cfg=cfg)
            _t.sleep(0.02)
            c4 = project.add_candidate(sid, b"FAKEFLAC4", ".flac", {"engine": "yue2", "seed": 4}, cfg=cfg)  # 最新一版（未評分）

            # 評分 c2、採用 c1
            project.rate_candidate(sid, c2["id"], 4, "不錯", cfg=cfg)
            project.adopt_candidate(sid, c1["id"], cfg=cfg)

            # 模擬渲染後又改寫歌詞（驗證 N1：匯出仍必須使用 c1 的快照歌詞！）
            project.save_lyrics(sid, "[Chorus]\n後來改掉的新歌詞（不該出現在 c1 匯出檔）", cfg=cfg)

            # 定稿不可刪
            with self.assertRaises(ValueError):
                project.delete_candidate(sid, c1["id"], cfg=cfg)

            # N2 驗證：prune 只移走 c3（c1 定稿、c2 已評分、c4 最新版全部保留），且移到 .studio/trash/
            removed = project.prune_candidates(sid, cfg=cfg)
            self.assertEqual(removed, 1)
            remain_ids = {c["id"] for c in project.load_song(sid, cfg=cfg)["candidates"]}
            self.assertEqual(remain_ids, {c1["id"], c2["id"], c4["id"]})
            sdir = project.safe_song_dir(sid, cfg=cfg)
            self.assertTrue((sdir / ".studio" / "trash" / c3["audio_file"]).is_file())

            # N1 & N3 驗證：匯出 ZIP 內含 c1 渲染當下的快照歌詞與 metadata
            zip_bytes, fname, emeta = project.export_song_zip(sid, audio_format="flac", cfg=cfg)
            self.assertTrue(fname.endswith(".zip"))
            self.assertEqual(emeta["source"], "final")
            with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
                names = zf.namelist()
                lyr_name = next(n for n in names if n.endswith("_lyrics.txt"))
                lyr_content = zf.read(lyr_name).decode("utf-8")
                self.assertIn("渲染當下的真實歌詞", lyr_content)
                self.assertNotIn("後來改掉的新歌詞", lyr_content)

            # 驗證試聽輪次遞增與鎖定試聽稿進入步驟 ⑤
            r1 = project.bump_draft_round(sid, cfg=cfg)
            r2 = project.bump_draft_round(sid, cfg=cfg)
            self.assertEqual((r1, r2), (1, 2))
            locked = project.lock_draft_candidate(sid, c4["id"], cfg=cfg)
            self.assertEqual(locked["meta"]["locked_draft_id"], c4["id"])
            self.assertEqual(locked["meta"]["stage"], "render")

            # A-02 回歸測試：鎖定試聽稿不可刪除，且 prune 不得誤刪
            with self.assertRaises(ValueError):
                project.delete_candidate(sid, c4["id"], cfg=cfg)
            _t.sleep(0.02)
            c5 = project.add_candidate(sid, b"FAKEFLAC5", ".flac", {"engine": "acestep", "seed": 5, "is_draft": True}, cfg=cfg)
            _t.sleep(0.02)
            c6 = project.add_candidate(sid, b"FAKEFLAC6", ".flac", {"engine": "yue2", "seed": 6}, cfg=cfg)
            project.prune_candidates(sid, cfg=cfg)
            after_prune = {c["id"] for c in project.load_song(sid, cfg=cfg)["candidates"]}
            self.assertIn(c4["id"], after_prune)
            self.assertIn(c6["id"], after_prune)
            self.assertNotIn(c5["id"], after_prune)

    def test_ghost_folder_guard_soft_delete_and_master_cleanup(self):
        # A-01 / A-03 / MD-06 / UX-08 回歸測試
        with tempfile.TemporaryDirectory() as tmp:
            cfg = {"library": tmp}
            # A-01：不存在的 song_id 不得建立幽靈資料夾
            with self.assertRaises(FileNotFoundError):
                project.save_lyrics("ghost-song-999", "[Chorus]\nHello", cfg=cfg)
            self.assertFalse((Path(tmp) / "ghost-song-999").exists())

            song = project.create_song("防呆測試曲", cfg=cfg)
            sid = song["meta"]["id"]
            import time as _t
            # A-03：不存在的 cand_id 必須直接報 404/FileNotFoundError（不靜默 fall through）
            with self.assertRaises(FileNotFoundError):
                project.export_song_zip(sid, audio_format="flac", cand_id="cand_20261215_000000_aaaaa", cfg=cfg)

            # A-03：只有草稿時未帶 allow_draft 禁止匯出，帶 allow_draft=True 才允許
            c_only_draft = project.add_candidate(sid, b"DRAFT_ONLY", ".flac", {"engine": "acestep", "seed": 99, "is_draft": True}, cfg=cfg)
            with self.assertRaises(FileNotFoundError):
                project.export_song_zip(sid, audio_format="flac", cfg=cfg)
            _, _, emeta_d = project.export_song_zip(sid, audio_format="flac", allow_draft=True, cfg=cfg)
            self.assertEqual(emeta_d["source"], f"latest_draft:{c_only_draft['id']}")

            # A-03：有正式母帶時優先挑正式版而非較新的草稿
            c_master = project.add_candidate(sid, b"MASTER_WAV", ".wav", {"engine": "yue2", "seed": 1, "is_draft": False, "lyrics_snapshot": "[Chorus]\n正式版歌詞"}, cfg=cfg)
            _t.sleep(0.02)
            _c_draft = project.add_candidate(sid, b"DRAFT_FLAC", ".flac", {"engine": "acestep", "seed": 2, "is_draft": True, "lyrics_snapshot": "[Chorus]\n草稿版歌詞"}, cfg=cfg)
            zip_bytes, _, emeta = project.export_song_zip(sid, audio_format="flac", cfg=cfg)
            self.assertEqual(emeta["source"], f"latest_master:{c_master['id']}")

            # MD-06：先採用 .wav，再採用 .flac，舊 final/master.wav 必須被清除
            project.adopt_candidate(sid, c_master["id"], cfg=cfg)
            sdir = project.safe_song_dir(sid, cfg=cfg)
            self.assertTrue((sdir / "final" / "master.wav").is_file())
            c_flac = project.add_candidate(sid, b"MASTER_FLAC", ".flac", {"engine": "yue2", "seed": 3, "is_draft": False}, cfg=cfg)
            project.adopt_candidate(sid, c_flac["id"], cfg=cfg)
            self.assertTrue((sdir / "final" / "master.flac").is_file())
            self.assertFalse((sdir / "final" / "master.wav").exists())

            # UX-08：delete_song 軟刪除移入 .trash/
            project.delete_song(sid, cfg=cfg)
            self.assertFalse(sdir.exists())
            trash_hits = list((Path(tmp) / ".trash").glob(f"{sid}_*"))
            self.assertEqual(len(trash_hits), 1)
            self.assertTrue((trash_hits[0] / "song.json").is_file())

    def test_moss_cover_lifecycle_and_zip_embedding(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = {"library": tmp}
            song = project.create_song("專輯封面測試", cfg=cfg)
            sid = song["meta"]["id"]
            c_master = project.add_candidate(sid, b"FAKE_FLAC", ".flac", {"engine": "yue2", "seed": 1, "is_draft": False}, cfg=cfg)
            project.adopt_candidate(sid, c_master["id"], cfg=cfg)

            cov1 = project.add_cover(sid, b"\x89PNG\r\n\x1a\nFAKE1", ".png", {"engine": "moss", "aspect": "1:1", "seed": 11}, cfg=cfg)
            cov2 = project.add_cover(sid, b"\x89PNG\r\n\x1a\nFAKE2", ".png", {"engine": "moss", "aspect": "1:1", "seed": 22}, cfg=cfg)
            project.adopt_cover(sid, cov1["id"], cfg=cfg)
            # 正式封面不可刪除
            with self.assertRaises(ValueError):
                project.delete_cover(sid, cov1["id"], cfg=cfg)
            # 非正式封面可移入回收桶
            self.assertTrue(project.delete_cover(sid, cov2["id"], cfg=cfg))
            # 作品櫃 list_songs 顯示 has_cover=True，且匯出 ZIP 內含 cover.png
            listed = project.list_songs(cfg=cfg)
            self.assertTrue(listed[0]["has_cover"])
            zip_bytes, _, _ = project.export_song_zip(sid, audio_format="flac", cfg=cfg)
            with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
                cov_names = [n for n in zf.namelist() if n.endswith("_cover.png")]
                self.assertEqual(len(cov_names), 1)
                self.assertEqual(zf.read(cov_names[0]), b"\x89PNG\r\n\x1a\nFAKE1")


class TestStylesAndReferences(unittest.TestCase):
    def test_reimport_preserves_custom_styles(self):
        # E1 驗證：重新同步 ComfyUI 詞庫時保留使用者自訂卡
        custom = styles.add_custom_card({"name": "我的獨門混搭", "en_name": "My Custom", "bpm": [100, 120]})
        styles.reimport_preserving_custom()
        all_ids = {c["id"] for c in styles.load_styles()["cards"]}
        self.assertIn(custom["id"], all_ids)

    def test_csv_import_and_cleanup(self):
        sample_csv = (
            "track_name,artists,album_name,track_genre,tempo,key,mode,energy,valence,acousticness\n"
            "Blue in Green,Miles Davis,Kind of Blue,jazz,68.5,2,0,0.22,0.18,0.88\n"
            "Plastic Love,Mariya Takeuchi,Variety,j-pop,102.0,9,0,0.74,0.71,0.15\n"
        )
        pack = references.import_csv_to_pack(sample_csv, pack_name="Test CSV Pack", max_rows=10)
        try:
            self.assertEqual(len(pack["tracks"]), 2)
            self.assertEqual(pack["tracks"][0]["key"], "D minor")
            self.assertEqual(pack["tracks"][0]["bpm"], 68)
        finally:
            self.assertTrue(references.delete_pack(pack["id"]))

    def test_gacha_mashup_cross_category(self):
        res = styles.roll_gacha(mode="mashup")
        self.assertEqual(len(res["cards"]), 2)
        self.assertNotEqual(res["cards"][0]["id"], res["cards"][1]["id"])
        self.assertIsNotNone(res["mood"])

    def test_audio_analyzer_honest_unknown_key(self):
        # E8 驗證：音檔分析不硬猜假的 C major，誠實標註「未偵測」
        buf = io.BytesIO()
        sr = 11025
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            frames = bytearray()
            for i in range(sr * 3):
                t = i / sr
                env = math.exp(-((t * 2.0) % 1.0) * 12.0)
                val = int(24000 * env * math.sin(2 * math.pi * 440 * t))
                frames.extend(struct.pack("<h", val))
            wf.writeframes(bytes(frames))
        draft = references.analyze_audio_bytes(buf.getvalue(), filename="test_120bpm.wav")
        self.assertAlmostEqual(draft["duration_sec"], 3.0, delta=0.2)
        self.assertEqual(len(draft["energy_curve"]), 8)
        self.assertEqual(draft["key"], "未偵測")
        self.assertTrue(110 <= draft["bpm"] <= 130)

    def test_web_lookup_marks_ai_estimated_when_zero_facts(self):
        # MD-04 回歸測試：網路查無事實時不得假冒 web_verified
        fake_llm = (
            '{"title":"虛構測試曲","work":"測試作品","artist":"測試歌手","role":"OP",'
            '"bpm":128,"key":"C major","time_signature":"4/4","mood":"熱血",'
            '"summary":"AI 推估摘要","style_hints":"rock"}'
        )
        with mock.patch.object(references, "_search_musicbrainz", return_value=[]), \
             mock.patch.object(references, "_search_wikipedia", return_value=[]), \
             mock.patch.object(references, "_search_animethemes", return_value=[]), \
             mock.patch.object(providers, "chat", return_value=(fake_llm, {"model": "mock"})):
            res = references.lookup_web_reference("完全查不到的測試曲")
        self.assertEqual(res["fact_count"], 0)
        self.assertEqual(res["source"], "ai_estimated")
        self.assertEqual(res["field_confidence"]["bpm"], "ai_estimated")
        self.assertIn("AI 推估", res["sources"][0])

        # MD-04：有外部事實時標為 web_assisted 並區分逐欄位信心
        with mock.patch.object(references, "_search_musicbrainz", return_value=[{"title": "Test", "artist": "Art", "tags": []}]), \
             mock.patch.object(references, "_search_wikipedia", return_value=[]), \
             mock.patch.object(references, "_search_animethemes", return_value=[]), \
             mock.patch.object(providers, "chat", return_value=(fake_llm, {"model": "mock"})):
            res2 = references.lookup_web_reference("有查到條目的測試曲")
        self.assertEqual(res2["source"], "web_assisted")
        self.assertEqual(res2["field_confidence"]["title"], "web_sourced")
        self.assertEqual(res2["field_confidence"]["bpm"], "ai_estimated")

    def test_md05_seed_provenance_and_flamenco_key(self):
        # MD-05 回歸測試：內建種子曲與實際磁碟 data/ref_packs/pack_world.json 皆已遷移至 E Phrygian + provenance
        import json as _json
        from studio import ref_seeds
        all_tracks = [t for p in ref_seeds.CLASSIC_PACKS for t in p["tracks"]]
        self.assertTrue(all(t.get("provenance") == "curated_seed" for t in all_tracks))
        flam = next(t for t in all_tracks if t["id"] == "ref_flamenco")
        self.assertEqual(flam["key"], "E Phrygian")
        real_world = _json.loads((ROOT / "data" / "ref_packs" / "pack_world.json").read_text(encoding="utf-8"))
        real_flam = next(t for t in real_world["tracks"] if t["id"] == "ref_flamenco")
        self.assertEqual(real_flam["key"], "E Phrygian")
        self.assertEqual(real_flam["provenance"], "curated_seed")
        self.assertIn("field_confidence", real_flam)


class TestFastAPIAndJobs(unittest.TestCase):
    def test_routes_and_static(self):
        from fastapi.testclient import TestClient
        import app as as_app

        blocked = TestClient(as_app.app).get("/")
        self.assertEqual(blocked.status_code, 403)

        client = TestClient(as_app.app, base_url="http://127.0.0.1:8030")
        r = client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Audio Studio", r.text)

        cfg_res = client.get("/api/config")
        self.assertEqual(cfg_res.status_code, 200)
        cfg_json = cfg_res.json()
        pids = [p["id"] for p in cfg_json["config"]["providers"]]
        self.assertIn("basalt_qwen4", pids)
        self.assertIn("basalt_gemma4", pids)
        # 驗證 30 張分組說人話微調卡片
        total_fb_cards = sum(len(g["cards"]) for g in cfg_json["feedback_groups"])
        self.assertGreaterEqual(total_fb_cards, 28)

        # E13 驗證：Content-Length 超過 20MB 立刻回 413
        big_csv = client.post(
            "/api/ref-packs/import-csv",
            content=b"x",
            headers={"X-FE-Token": as_app.fe.token, "Content-Length": str(25 * 1024 * 1024)},
        )
        self.assertEqual(big_csv.status_code, 413)

        r_api = client.get("/api/references")
        self.assertEqual(r_api.status_code, 200)
        self.assertGreaterEqual(len(r_api.json()["references"]), 40)
        self.assertGreaterEqual(len(r_api.json()["packs"]), 8)

        roll_api = client.post("/api/references/roll", json={"pack_id": "pack_game"}, headers={"X-FE-Token": as_app.fe.token})
        self.assertEqual(roll_api.status_code, 200)
        self.assertEqual(roll_api.json()["reference"]["pack_id"], "pack_game")

        # 驗證新增的候選 HTTP 路由（刪除 / 清理 / 匯出）於隔離目錄下運作正常
        with tempfile.TemporaryDirectory() as tmp_lib:
            with mock.patch.object(config, "load", return_value={**config.DEFAULT_CONFIG, "library": tmp_lib}):
                song = project.create_song("路由測試歌", cfg={"library": tmp_lib})
                sid = song["meta"]["id"]
                c1 = project.add_candidate(sid, b"FLAC_A", ".flac", {"engine": "yue2", "seed": 11, "lyrics_snapshot": "[Chorus]\nHTTP測試歌詞"}, cfg={"library": tmp_lib})
                c2 = project.add_candidate(sid, b"FLAC_B", ".flac", {"engine": "yue2", "seed": 22}, cfg={"library": tmp_lib})
                exp = client.get(f"/api/songs/{sid}/export?format=flac")
                self.assertEqual(exp.status_code, 200)
                self.assertIn("X-Export-Source", exp.headers)
                pr = client.post(f"/api/songs/{sid}/candidates/prune", headers={"X-FE-Token": as_app.fe.token})
                self.assertEqual(pr.status_code, 200)
                self.assertEqual(pr.json()["removed"], 1)
                dl = client.delete(f"/api/songs/{sid}/candidates/{c2['id']}", headers={"X-FE-Token": as_app.fe.token})
                self.assertEqual(dl.status_code, 200)

    def test_revise_job_syncs_theory_with_mock_llm(self):
        # E3 驗證：微調同步回寫 theory.rhythm_feel、pitch_summary 並過濾 CJK
        from server import api

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(config, "load", return_value={**config.DEFAULT_CONFIG, "library": tmp}):
                song = project.create_song("灰燼王座", brief="魂系 Boss 合唱", cfg={"library": tmp})
                sid = song["meta"]["id"]
                project.save_spec(
                    sid,
                    {"proposals": [], "active": theory.normalize_spec_proposal({
                        "pitch_summary": "舊摘要含 R&B",
                        "style_prompt": "Gothic choir with R&B drums",
                        "theory": {"bpm": 130, "key": "D minor", "rhythm_feel": "舊的 R&B 電子鼓"},
                    })},
                    cfg={"library": tmp},
                )
                fake_reply = (
                    '{"change_summary":"已移除 R&B 並改為管風琴與定音鼓",'
                    '"style_prompt":"Dark gothic pipe organ and timpani choir, 壓迫感 removed",'
                    '"bpm":138,'
                    '"rhythm_feel":"莊嚴三拍子定音鼓與管風琴推進",'
                    '"pitch_summary":"純粹的哥德教堂 Boss 戰交響合唱",'
                    '"lyrics":"[Intro]\\n(Organ)\\n\\n[Chorus]\\nAh-oh-AH"}'
                )

                class _FakeJob:
                    def set(self, **_kw): pass
                    def checkpoint(self): pass

                with mock.patch.object(providers, "chat", return_value=(fake_reply, {"model": "mock-llm"})):
                    api._job_revise(_FakeJob(), sid, "拿掉 R&B", "修 R&B", None)

                updated = project.load_song(sid, cfg={"library": tmp})
                act = updated["spec"]["active"]
                self.assertEqual(act["theory"]["bpm"], 138)
                self.assertEqual(act["theory"]["rhythm_feel"], "莊嚴三拍子定音鼓與管風琴推進")
                self.assertEqual(act["pitch_summary"], "純粹的哥德教堂 Boss 戰交響合唱")
                self.assertNotIn("壓迫感", act["style_prompt"])


if __name__ == "__main__":
    unittest.main()
