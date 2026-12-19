# -*- coding: utf-8 -*-
"""Audio Studio 端對端（E2E）煙霧測試：驗證靜態資源、JS 語法與五階段完整寫歌／回收桶還原流程。"""
from __future__ import annotations

import io
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for extra in (ROOT, ROOT / "vendor" / "fekit" / "py"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from fastapi.testclient import TestClient  # noqa: E402
import app as as_app  # noqa: E402
from server import api  # noqa: E402
from studio import config, project, providers  # noqa: E402


class TestE2ESmoke(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(as_app.app, base_url="http://127.0.0.1:8030")
        self.headers = {"X-FE-Token": as_app.fe.token}

    def test_index_and_all_static_assets_load_ok(self):
        """驗證 index.html 內所有引用的 CSS / JS 靜態檔皆回 200 且非空。"""
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(r.headers.get("x-frame-options"), "DENY")
        self.assertIn("frame-ancestors 'none'", r.headers.get("content-security-policy") or "")
        # SEC-03 回歸測試：/api/comfy/check 拒絕非白名單 SSRF 位址
        ssrf = self.client.post("/api/comfy/check", json={"url": "http://169.254.169.254/latest"}, headers=self.headers)
        self.assertEqual(ssrf.status_code, 400)
        assets = re.findall(r'(?:src|href)="(/static/[^"]+|/fekit/[^"]+)"', r.text)
        self.assertGreaterEqual(len(assets), 10)
        self.assertIn("/static/waveform_player.js", assets)
        for url in assets:
            with self.subTest(asset=url):
                ar = self.client.get(url)
                self.assertEqual(ar.status_code, 200, f"Failed to load {url}")
                self.assertGreater(len(ar.content), 50)

    def test_frontend_js_syntax_check(self):
        """若本機有 node，對所有 web/static/*.js 執行 node --check 靜態語法檢查。"""
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node not installed")
        js_files = sorted((ROOT / "web" / "static").glob("*.js"))
        self.assertGreaterEqual(len(js_files), 8)
        for jf in js_files:
            with self.subTest(js=jf.name):
                proc = subprocess.run([node_bin, "--check", str(jf)], capture_output=True, text=True, timeout=10)
                self.assertEqual(proc.returncode, 0, f"JS syntax error in {jf.name}: {proc.stderr}")

    def test_frontend_abc_chords_and_toast_signature(self):
        """MD-03 & UX-03 回歸測試：用 Node 驗證 Csus4 / C/G 和弦解析，以及 AS.fail 傳給 FE.toast 的正確簽名。"""
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node not installed")
        js_code = (
            "const fs = require('fs');\n"
            "global.window = global;\n"
            "const calls = [];\n"
            "global.FE = { toast: (m, k, o) => calls.push({m, k, o}), h: () => ({}) };\n"
            "eval(fs.readFileSync(process.argv[1], 'utf8'));\n"
            "eval(fs.readFileSync(process.argv[2], 'utf8'));\n"
            "const c1 = window.ASAbcPlayer.chordToMidis('Csus4');\n"
            "const c2 = window.ASAbcPlayer.chordToMidis('C/G');\n"
            "const c3 = window.ASAbcPlayer.chordToMidis('Cmaj7');\n"
            "if (JSON.stringify(c1) !== '[48,53,55]') throw new Error('Csus4 bad: ' + JSON.stringify(c1));\n"
            "if (JSON.stringify(c2) !== '[43,48,52,55]') throw new Error('C/G bad: ' + JSON.stringify(c2));\n"
            "if (JSON.stringify(c3) !== '[48,52,55,59]') throw new Error('Cmaj7 bad: ' + JSON.stringify(c3));\n"
            "window.AS.fail(new Error('boom'));\n"
            "if (!calls.length || calls[0].k !== 'err' || !calls[0].o || calls[0].o.duration < 8000) {\n"
            "  throw new Error('UX-03 toast signature bad: ' + JSON.stringify(calls));\n"
            "}\n"
            "console.log('JS_ASSERT_OK');\n"
        )
        proc = subprocess.run(
            [node_bin, "-e", js_code, str(ROOT / "web" / "static" / "abc_player.js"), str(ROOT / "web" / "static" / "common.js")],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(proc.returncode, 0, f"Frontend assertion failed: {proc.stderr}")
        self.assertIn("JS_ASSERT_OK", proc.stdout)

    def test_full_five_step_song_and_trash_restore_journey(self):
        """端對端模擬：開歌 → 提案(大調保留) → 寫詞/ABC → 試聽刪除與還原 → 鎖定 → 定稿匯出 → 歌曲軟刪/還原/永久清理。"""
        with tempfile.TemporaryDirectory(prefix="as_e2e_") as tmp_lib:
            fake_cfg = {**config.DEFAULT_CONFIG, "library": tmp_lib}
            with mock.patch.object(config, "load", return_value=fake_cfg):
                # Step ①：建立歌曲並更新簡報
                cr = self.client.post(
                    "/api/songs",
                    json={"title": "E2E 破曉行軍", "brief": "大調明亮進行曲", "lang": "zh-TW", "engine": "yue2"},
                    headers=self.headers,
                )
                self.assertEqual(cr.status_code, 200)
                sid = cr.json()["song"]["meta"]["id"]

                # Step ②：執行 AI 提案（驗證 C major 不被誤判成 minor）
                fake_plan = (
                    '{"proposals":[{"id":"A","title":"明亮進行曲","pitch_summary":"大調熱血進軍",'
                    '"style_prompt":"Bright triumphant orchestral march, 128 bpm, C major",'
                    '"theory":{"bpm":128,"key":"C major","time_signature":"4/4","rhythm_feel":"進行曲大鼓"}}]}'
                )

                class _FakeJob:
                    def set(self, **_kw): pass
                    def checkpoint(self): pass

                with mock.patch.object(providers, "chat", return_value=(fake_plan, {"id": "mock", "model": "mock-llm"})):
                    api._job_plan(_FakeJob(), sid, 1, None)

                song_res = self.client.get(f"/api/songs/{sid}")
                self.assertEqual(song_res.status_code, 200)
                self.assertEqual(song_res.json()["song"]["spec"]["active"]["theory"]["key"], "C major")

                # Step ③：儲存歌詞與 ABC
                lr = self.client.put(
                    f"/api/songs/{sid}/lyrics",
                    json={"lyrics": "[Verse 1]\n天光初現\n\n[Chorus]\n向前邁進不回頭"},
                    headers=self.headers,
                )
                self.assertEqual(lr.status_code, 200)
                ar = self.client.put(
                    f"/api/songs/{sid}/abc",
                    json={"abc": "X:1\nM:4/4\nQ:1/4=128\nK:C\nC2 E2 G2 c2 |"},
                    headers=self.headers,
                )
                self.assertEqual(ar.status_code, 200)

                # Step ④：產出試聽稿 → 刪除進候選回收桶 → 查回收桶 → 還原 → 鎖定進步驟 ⑤
                draft = project.add_candidate(
                    sid, b"FAKE_DRAFT_FLAC", ".flac",
                    {"engine": "acestep", "seed": 101, "is_draft": True, "round": 1, "bpm": 128, "key": "C major"},
                    cfg=fake_cfg,
                )
                del_c = self.client.delete(f"/api/songs/{sid}/candidates/{draft['id']}", headers=self.headers)
                self.assertEqual(del_c.status_code, 200)

                tr_c = self.client.get(f"/api/songs/{sid}/trash/candidates")
                self.assertEqual(tr_c.status_code, 200)
                self.assertEqual(len(tr_c.json()["items"]), 1)
                self.assertEqual(tr_c.json()["items"][0]["id"], draft["id"])

                res_c = self.client.post(f"/api/songs/{sid}/trash/candidates/{draft['id']}/restore", headers=self.headers)
                self.assertEqual(res_c.status_code, 200)
                self.assertEqual(res_c.json()["candidate"]["id"], draft["id"])

                lk = self.client.post(f"/api/songs/{sid}/lock-draft", json={"cand_id": draft["id"]}, headers=self.headers)
                self.assertEqual(lk.status_code, 200)
                self.assertEqual(lk.json()["song"]["meta"]["locked_draft_id"], draft["id"])

                # Step ⑤：產出正式母帶 → 採用定稿 → 串流 final/audio → 匯出 ZIP
                master = project.add_candidate(
                    sid, b"FAKE_MASTER_FLAC", ".flac",
                    {"engine": "yue2", "seed": 202, "is_draft": False, "bpm": 128, "key": "C major", "lyrics_snapshot": "[Chorus]\n正式定稿快照歌詞"},
                    cfg=fake_cfg,
                )
                ad = self.client.post(f"/api/songs/{sid}/candidates/{master['id']}/adopt", headers=self.headers)
                self.assertEqual(ad.status_code, 200)

                fa = self.client.get(f"/api/songs/{sid}/final/audio")
                self.assertEqual(fa.status_code, 200)
                self.assertEqual(fa.content, b"FAKE_MASTER_FLAC")

                # 候選快照回溯：改寫歌詞後一鍵回溯 master 的 lyrics_snapshot
                self.client.put(f"/api/songs/{sid}/lyrics", json={"lyrics": "[Verse]\n暫時改掉的歌詞"}, headers=self.headers)
                snap_res = self.client.post(f"/api/songs/{sid}/candidates/{master['id']}/restore-snapshot", headers=self.headers)
                self.assertEqual(snap_res.status_code, 200)
                self.assertIn("正式定稿快照歌詞", snap_res.json()["song"]["lyrics"])

                ex = self.client.get(f"/api/songs/{sid}/export?format=flac")
                self.assertEqual(ex.status_code, 200)
                self.assertEqual(ex.headers.get("x-export-source"), "final")
                with zipfile.ZipFile(io.BytesIO(ex.content), "r") as zf:
                    lyr_name = next(n for n in zf.namelist() if n.endswith("_lyrics.txt"))
                    self.assertIn("正式定稿快照歌詞", zf.read(lyr_name).decode("utf-8"))

                # 封面回收桶生命週期：新增封面 → 刪除進回收桶 → 列出 → 還原
                cov = project.add_cover(
                    sid, b"\x89PNG\r\n\x1a\nFAKE_COVER", ".png",
                    {"aspect": "1:1", "style_preset": "anime_poster"},
                    cfg=fake_cfg,
                )
                del_cov = self.client.delete(f"/api/songs/{sid}/covers/{cov['id']}", headers=self.headers)
                self.assertEqual(del_cov.status_code, 200)

                tr_cov = self.client.get(f"/api/songs/{sid}/trash/covers")
                self.assertEqual(tr_cov.status_code, 200)
                self.assertEqual(len(tr_cov.json()["items"]), 1)
                self.assertEqual(tr_cov.json()["items"][0]["id"], cov["id"])

                res_cov = self.client.post(f"/api/songs/{sid}/trash/covers/{cov['id']}/restore", headers=self.headers)
                self.assertEqual(res_cov.status_code, 200)
                self.assertEqual(res_cov.json()["cover"]["id"], cov["id"])

                # YouTube 上架助手文案產生驗證
                yt_meta = self.client.get(f"/api/songs/{sid}/youtube/metadata")
                self.assertEqual(yt_meta.status_code, 200)
                ytj = yt_meta.json()
                self.assertIn("E2E 破曉行軍", ytj["title"])
                self.assertIn("正式定稿快照歌詞", ytj["description"])
                self.assertIn("原創音樂", ytj["tags"])
                self.assertTrue(ytj["has_cover"])

                # 歌曲複製分支與外部 Demo 上傳驗證
                dup = self.client.post(f"/api/songs/{sid}/duplicate", json={"title": "E2E 破曉行軍分支"}, headers=self.headers)
                self.assertEqual(dup.status_code, 200)
                dup_id = dup.json()["song"]["meta"]["id"]
                self.assertEqual(dup.json()["song"]["meta"]["forked_from"], sid)
                self.assertEqual(len(dup.json()["song"]["candidates"]), 0)

                up_demo = self.client.post(
                    f"/api/songs/{dup_id}/upload-demo",
                    content=b"FAKE_UPLOAD_DEMO",
                    headers={**self.headers, "X-Filename": "my_hum.wav"},
                )
                self.assertEqual(up_demo.status_code, 200)
                self.assertEqual(up_demo.json()["candidate"]["engine"], "upload")
                self.assertEqual(up_demo.json()["song"]["meta"]["locked_draft_id"], up_demo.json()["candidate"]["id"])
                self.client.delete(f"/api/songs/{dup_id}", headers=self.headers)
                for _ti in self.client.get("/api/trash/songs").json().get("items", []):
                    self.client.delete(f"/api/trash/songs/{_ti['trash_id']}", headers=self.headers)

                # 設定欄位白名單驗證：含 language 的設定可正常通過 sanitize_config_update
                sanitized = config.sanitize_config_update({**fake_cfg, "language": "zh-TW"})
                self.assertEqual(sanitized.get("language"), "zh-TW")

                # 歌曲回收桶完整生命週期：軟刪除 → 列出 → 還原 → 再軟刪 → 永久刪除
                ds = self.client.delete(f"/api/songs/{sid}", headers=self.headers)
                self.assertEqual(ds.status_code, 200)

                ts = self.client.get("/api/trash/songs")
                self.assertEqual(ts.status_code, 200)
                titems = ts.json()["items"]
                self.assertEqual(len(titems), 1)
                trash_id = titems[0]["trash_id"]

                rs = self.client.post(f"/api/trash/songs/{trash_id}/restore", headers=self.headers)
                self.assertEqual(rs.status_code, 200)
                self.assertEqual(rs.json()["song"]["meta"]["title"], "E2E 破曉行軍")

                # 再軟刪並永久清空
                self.client.delete(f"/api/songs/{sid}", headers=self.headers)
                titems2 = self.client.get("/api/trash/songs").json()["items"]
                self.assertEqual(len(titems2), 1)
                pg = self.client.delete(f"/api/trash/songs/{titems2[0]['trash_id']}", headers=self.headers)
                self.assertEqual(pg.status_code, 200)
                self.assertTrue(pg.json()["ok"])
                self.assertEqual(len(self.client.get("/api/trash/songs").json()["items"]), 0)

                # 安全防護：非法 trash_id 路徑穿越阻擋
                bad = self.client.delete("/api/trash/songs/..evil", headers=self.headers)
                self.assertEqual(bad.status_code, 400)


if __name__ == "__main__":
    unittest.main()
