# -*- coding: utf-8 -*-
"""ComfyUI 音訊渲染橋接：支援 YuE2（含 ABC 樂譜規劃）與 ACE-Step 1.5。"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import random
import shlex
import socket
import struct
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable

from . import theory

_COMFY_LOCK = threading.Lock()
_COMFY_PROC: subprocess.Popen | None = None


class ComfyError(Exception):
    pass


def _req(base: str, path: str, data: Any = None, timeout: int = 15, raw: bool = False) -> Any:
    url = base.rstrip("/") + path
    body = json.dumps(data).encode("utf-8") if data is not None else None
    headers = {"Content-Type": "application/json"} if body else {}
    req = urllib.request.Request(url, data=body, headers=headers, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            content = resp.read()
            if raw:
                return content
            return json.loads(content.decode("utf-8", "replace")) if content else {}
    except urllib.error.HTTPError as e:
        text = e.read().decode("utf-8", "replace")[:400]
        raise ComfyError(f"ComfyUI 回應錯誤 ({e.code})：{text}")
    except Exception as e:
        raise ComfyError(f"連不到 ComfyUI（{base}）：{e}。請確認 ComfyUI 已啟動。")


def is_alive(base: str, timeout: float = 2.0) -> bool:
    try:
        _req(base, "/system_stats", timeout=int(max(1, timeout)))
        return True
    except Exception:
        return False


def comfy_status(comfy_cfg: dict[str, Any]) -> dict[str, Any]:
    base = (comfy_cfg.get("url") or "http://127.0.0.1:8188").rstrip("/")
    alive = is_alive(base)
    with _COMFY_LOCK:
        running_ours = _COMFY_PROC is not None and _COMFY_PROC.poll() is None
    return {
        "url": base,
        "alive": alive,
        "running_ours": running_ours,
        "external": alive and not running_ours,
    }


def stop_comfy() -> dict[str, Any]:
    global _COMFY_PROC
    with _COMFY_LOCK:
        proc = _COMFY_PROC
        _COMFY_PROC = None
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=6)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    return {"ok": True}


def ensure_started(comfy_cfg: dict[str, Any], on_poll: Callable[[], None] | None = None) -> dict[str, Any]:
    """確認 ComfyUI 已啟動；若未啟動則依設定自動拉起並等待就緒。"""
    global _COMFY_PROC
    base = (comfy_cfg.get("url") or "http://127.0.0.1:8188").rstrip("/")
    if is_alive(base):
        return comfy_status(comfy_cfg)

    launch_cmd = (comfy_cfg.get("launch_cmd") or "").strip()
    cdir_str = (comfy_cfg.get("dir") or "").strip()
    cdir = Path(cdir_str) if cdir_str else None
    py_str = (comfy_cfg.get("python") or "").strip()
    py_path = Path(py_str) if py_str else ((cdir / "venv" / "Scripts" / "python.exe") if cdir else None)
    main_py = (cdir / "main.py") if cdir else None
    extra = shlex.split(comfy_cfg.get("launch_args") or "--listen 127.0.0.1 --port 8188", posix=False)

    if launch_cmd:
        from . import config as _cfg
        try:
            safe_cmd = _cfg.validate_launch_cmd(launch_cmd)
        except ValueError as e:
            raise ComfyError(str(e))
        cmd = shlex.split(safe_cmd, posix=False)
    else:
        if not cdir or not py_path or not main_py:
            raise ComfyError("ComfyUI 未啟動，且尚未在 config.json 設定 comfy.dir 目錄。")
        if not py_path.is_file():
            raise ComfyError(f"ComfyUI 未啟動，且找不到自動啟動用的 Python：{py_path}（請檢查 config.json 的 comfy.python）。")
        if not main_py.is_file():
            raise ComfyError(f"ComfyUI 未啟動，且找不到 main.py：{main_py}。")
        cmd = [str(py_path), str(main_py), *extra]

    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    # E9 修正：log 超過 5 MB 自動輪替，且子程序建立後立即關閉父程序檔案控制代碼
    log_dir = Path(__file__).resolve().parent.parent / ".studio"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "comfy.log"
    try:
        if log_path.is_file() and log_path.stat().st_size > 5 * 1024 * 1024:
            bak = log_dir / "comfy.log.old"
            if bak.is_file():
                bak.unlink()
            log_path.rename(bak)
    except OSError:
        pass
    with open(log_path, "a", encoding="utf-8", errors="replace") as log_file:
        proc = subprocess.Popen(
            cmd,
            cwd=str(cdir) if cdir.is_dir() else None,
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            creationflags=creationflags,
        )
    with _COMFY_LOCK:
        _COMFY_PROC = proc

    timeout_sec = max(20, int(comfy_cfg.get("start_timeout_sec") or 120))
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        if on_poll:
            on_poll()
        if proc.poll() is not None:
            stop_comfy()
            raise ComfyError(f"自動啟動 ComfyUI 失敗（結束代碼 {proc.returncode}），請檢查 ComfyUI 路徑或手動啟動確認。")
        if is_alive(base):
            return comfy_status(comfy_cfg)
        time.sleep(1.5)

    raise ComfyError(f"等待 ComfyUI 啟動逾時（超過 {timeout_sec} 秒），請確認 ComfyUI 是否正常載入。")


def cancel_prompt(base: str, prompt_id: str) -> str:
    """E4 修正：精準取消指定的 prompt_id：
    1. 先查 GET /queue；若還在 queue_pending，直接 POST /queue {"delete": [prompt_id]} 移除（不誤殺別人的任務）。
    2. 只有確認我們的 prompt_id 正在 queue_running 裡時，才呼叫 POST /interrupt。
    """
    try:
        q = _req(base, "/queue", timeout=5)
    except Exception:
        return "unreachable"
    pending = q.get("queue_pending") or []
    running = q.get("queue_running") or []
    in_pending = any(isinstance(item, list) and len(item) > 1 and item[1] == prompt_id for item in pending)
    in_running = any(isinstance(item, list) and len(item) > 1 and item[1] == prompt_id for item in running)
    if in_pending:
        try:
            _req(base, "/queue", data={"delete": [prompt_id]}, timeout=5)
            return "deleted_from_queue"
        except Exception:
            pass
    if in_running:
        try:
            _req(base, "/interrupt", data={}, timeout=5)
            return "interrupted"
        except Exception:
            pass
    return "not_found"


def interrupt(base: str) -> None:
    try:
        _req(base, "/interrupt", data={}, timeout=5)
    except Exception:
        pass


def free_memory(base: str) -> dict[str, Any]:
    """通知 ComfyUI 卸載模型並釋放 VRAM（給本機 Basalt 讓位或手動回收顯存）。"""
    _req(base, "/free", data={"unload_models": True, "free_memory": True}, timeout=10)
    return {"ok": True, "url": base.rstrip("/")}


def check_connection(base: str) -> dict[str, Any]:
    stats = _req(base, "/system_stats", timeout=5)
    nodes = _req(base, "/object_info", timeout=10)
    has_yue2 = "YuE2GenerateMusic" in nodes
    has_yue2_abc = "YuE2GenerateABC" in nodes
    has_acestep = "TextEncodeAceStepAudio1.5" in nodes
    has_save_audio = "SaveAudio" in nodes
    dev = ((stats.get("devices") or [{}])[0]) if isinstance(stats, dict) else {}
    return {
        "ok": True,
        "url": base.rstrip("/"),
        "device": dev.get("name", ""),
        "vram_free_gb": round(float(dev.get("vram_free", 0)) / (1024**3), 1) if dev.get("vram_free") else 0.0,
        "vram_total_gb": round(float(dev.get("vram_total", 0)) / (1024**3), 1) if dev.get("vram_total") else 0.0,
        "has_yue2": has_yue2,
        "has_yue2_abc": has_yue2_abc,
        "has_acestep": has_acestep,
        "has_save_audio": has_save_audio,
    }


def _ensure_clean_intro(lyrics: str, style: str) -> tuple[str, str]:
    """防斷頭護欄：確保歌詞以 [Intro] 器樂前奏起頭、Style Prompt 含前奏鋪陳，避免 YuE2 第 0 秒直接切入人聲造成斷頭。"""
    lyr = (lyrics or "").strip()
    sty = (style or "").strip()
    if lyr and not lyr.lower().startswith("[intro]"):
        lyr = "[Intro]\n(Clean instrumental intro buildup, 4 bars, establishing rhythm and atmosphere before vocals enter)\n\n" + lyr
    if sty and "intro" not in sty.lower():
        sty = sty.rstrip("., ") + ", clean 4-bar instrumental intro before vocals enter."
    return lyr, sty


def build_yue2_graph(
    *,
    style: str,
    lyrics: str,
    yue2_cfg: dict[str, Any],
    seed: int | None = None,
    abc_text: str = "",
    use_abc_planning: bool | None = None,
    duration_preset: str = "full",
) -> tuple[dict[str, Any], int]:
    """組裝 YuE2 API workflow（精準對應本機 ComfyUI 的 YuE2 節點規格）。"""
    lyrics, style = _ensure_clean_intro(lyrics, style)
    sd = int(seed if seed is not None else random.randint(1, 2**50))
    # E5 修正：使用者選「精簡版 (short)」時優先於設定檔預設的 full
    mode = "short" if duration_preset == "short" else (yue2_cfg.get("mode") or "full")
    max_dur = float(yue2_cfg.get("max_duration") or (150 if duration_preset == "short" else 240))
    if duration_preset == "short":
        max_dur = min(max_dur, 150.0)

    graph: dict[str, Any] = {
        "1": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": yue2_cfg.get("ckpt_name") or "yue2_3b_int8_convrot.safetensors"},
        },
    }

    clean_abc = (abc_text or "").strip()
    plan_abc = bool(yue2_cfg.get("abc_planning", True)) if use_abc_planning is None else bool(use_abc_planning)
    if clean_abc:
        abc_input: Any = clean_abc
    elif plan_abc:
        graph["2"] = {
            "class_type": "YuE2GenerateABC",
            "inputs": {
                "clip": ["1", 1],
                "style": style,
                "lyrics": lyrics,
                "seed": sd,
                "mode": mode,
                "max_abc_tokens": 8192,
                "temperature": 0.7,
                "top_p": 0.9,
                "top_k": 30,
                "repetition_penalty": 1.005,
                "penalty_window": 100,
            },
        }
        abc_input = ["2", 0]
    else:
        abc_input = ""

    graph["3"] = {
        "class_type": "YuE2GenerateMusic",
        "inputs": {
            "clip": ["1", 1],
            "style": style,
            "lyrics": lyrics,
            "abc": abc_input,
            "seed": sd,
            "mode": mode,
            "max_duration": max_dur,
            "temperature": float(yue2_cfg.get("temperature", 1.0)),
            "top_p": float(yue2_cfg.get("top_p", 0.95)),
            "top_k": int(yue2_cfg.get("top_k", 100)),
            "repetition_penalty": float(yue2_cfg.get("repetition_penalty", 1.2)),
            "cfg_scale": 1.0,
        },
    }
    graph["4"] = {
        "class_type": "ConditioningZeroOut",
        "inputs": {"conditioning": ["3", 0]},
    }
    graph["5"] = {
        "class_type": "EmptyYuE2LatentAudio",
        "inputs": {"seconds": ["3", 1], "batch_size": 1},
    }
    graph["6"] = {
        "class_type": "KSampler",
        "inputs": {
            "model": ["1", 0],
            "positive": ["3", 0],
            "negative": ["4", 0],
            "latent_image": ["5", 0],
            "seed": sd,
            "steps": int(yue2_cfg.get("steps", 32)),
            "cfg": float(yue2_cfg.get("cfg", 1.0)),
            "sampler_name": yue2_cfg.get("sampler") or "dpm_2",
            "scheduler": yue2_cfg.get("scheduler") or "sgm_uniform",
            "denoise": 1.0,
        },
    }
    graph["7"] = {
        "class_type": "VAEDecodeAudio",
        "inputs": {"samples": ["6", 0], "vae": ["1", 2]},
    }
    graph["8"] = {
        "class_type": "SaveAudio",
        "inputs": {"audio": ["7", 0], "filename_prefix": "audio_studio/yue2"},
    }
    return graph, sd


def upload_audio(base: str, audio_bytes: bytes, filename: str) -> str:
    """上傳參考音檔至 ComfyUI input 目錄（走標準 /upload/image multipart，零外部依賴）。"""
    boundary = "----AudioStudioBoundary" + uuid.uuid4().hex[:12]
    safe_name = Path(filename or "ref.flac").name
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="image"; filename="{safe_name}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode("utf-8") + audio_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

    url = base.rstrip("/") + "/upload/image"
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
            name = data.get("name") or safe_name
            sub = (data.get("subfolder") or "").strip("/")
            return f"{sub}/{name}" if sub else name
    except Exception as e:
        raise ComfyError(f"上傳參考音檔至 ComfyUI 失敗：{e}")


def build_yue2_cover_graph(
    *,
    ref_audio_name: str,
    style: str,
    lyrics: str,
    yue2_cfg: dict[str, Any],
    sheetsage_model: str = "sheetsage2_bf16.safetensors",
    seed: int | None = None,
    duration_preset: str = "full",
) -> tuple[dict[str, Any], int]:
    """跨引擎黃金管線：從選中的試聽稿音檔經 SheetSage2AudioToABC 抽取主旋律 ABC，再交給 YuE2 正式渲染！"""
    lyrics, style = _ensure_clean_intro(lyrics, style)
    sd = int(seed if seed is not None else random.randint(1, 2**50))
    mode = "melody"
    max_dur = float(yue2_cfg.get("max_duration") or (150 if duration_preset == "short" else 240))
    if duration_preset == "short":
        max_dur = min(max_dur, 150.0)

    graph: dict[str, Any] = {
        "1": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": yue2_cfg.get("ckpt_name") or "yue2_3b_int8_convrot.safetensors"},
        },
        "2": {
            "class_type": "AudioEncoderLoader",
            "inputs": {"audio_encoder_name": sheetsage_model},
        },
        "3": {
            "class_type": "LoadAudio",
            "inputs": {"audio": ref_audio_name},
        },
        "4": {
            "class_type": "SheetSage2AudioToABC",
            "inputs": {
                "audio_encoder": ["2", 0],
                "audio": ["3", 0],
                "mode": "melody",
            },
        },
        "5": {
            "class_type": "YuE2GenerateMusic",
            "inputs": {
                "clip": ["1", 1],
                "style": style,
                "lyrics": lyrics,
                "abc": ["4", 0],
                "seed": sd,
                "mode": mode,
                "max_duration": max_dur,
                "temperature": float(yue2_cfg.get("temperature", 1.0)),
                "top_p": float(yue2_cfg.get("top_p", 0.95)),
                "top_k": int(yue2_cfg.get("top_k", 100)),
                "repetition_penalty": float(yue2_cfg.get("repetition_penalty", 1.2)),
                "cfg_scale": 1.0,
            },
        },
        "6": {
            "class_type": "ConditioningZeroOut",
            "inputs": {"conditioning": ["5", 0]},
        },
        "7": {
            "class_type": "EmptyYuE2LatentAudio",
            "inputs": {"seconds": ["5", 1], "batch_size": 1},
        },
        "8": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["1", 0],
                "positive": ["5", 0],
                "negative": ["6", 0],
                "latent_image": ["7", 0],
                "seed": sd,
                "steps": int(yue2_cfg.get("steps", 32)),
                "cfg": float(yue2_cfg.get("cfg", 1.0)),
                "sampler_name": yue2_cfg.get("sampler") or "dpm_2",
                "scheduler": yue2_cfg.get("scheduler") or "sgm_uniform",
                "denoise": 1.0,
            },
        },
        "9": {
            "class_type": "VAEDecodeAudio",
            "inputs": {"samples": ["8", 0], "vae": ["1", 2]},
        },
        "10": {
            "class_type": "SaveAudio",
            "inputs": {"audio": ["9", 0], "filename_prefix": "audio_studio/yue2_ref"},
        },
    }
    return graph, sd


def build_acestep_graph(
    *,
    style: str,
    lyrics: str,
    acestep_cfg: dict[str, Any],
    bpm: int = 120,
    keyscale: str = "C major",
    time_signature: str = "4/4",
    lang: str = "zh-TW",
    seed: int | None = None,
    duration_preset: str = "full",
) -> tuple[dict[str, Any], int]:
    """組裝 ACE-Step 1.5 API workflow（吃進樂理 BPM / 調性 / 拍號 / 語言）。"""
    sd = int(seed if seed is not None else random.randint(1, 2**50))
    dur = float(acestep_cfg.get("duration") or 180)
    if duration_preset == "short":
        dur = min(dur, 110.0)

    graph: dict[str, Any] = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": acestep_cfg.get("unet_name") or "acestep_v1.5_xl_turbo_bf16.safetensors",
                "weight_dtype": "default",
            },
        },
        "2": {
            "class_type": "ModelSamplingAuraFlow",
            "inputs": {"model": ["1", 0], "shift": float(acestep_cfg.get("shift", 3.0))},
        },
        "3": {
            "class_type": "DualCLIPLoader",
            "inputs": {
                "clip_name1": acestep_cfg.get("clip_name1") or "qwen_0.6b_ace15.safetensors",
                "clip_name2": acestep_cfg.get("clip_name2") or "qwen_1.7b_ace15.safetensors",
                "type": "ace",
                "device": "default",
            },
        },
        "4": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": acestep_cfg.get("vae_name") or "ace_1.5_vae.safetensors"},
        },
        "5": {
            "class_type": "TextEncodeAceStepAudio1.5",
            "inputs": {
                "clip": ["3", 0],
                "tags": style,
                "lyrics": lyrics,
                "seed": sd,
                "bpm": theory.clamp_bpm(bpm),
                "duration": dur,
                "timesignature": theory.acestep_timesig(time_signature),
                "language": theory.acestep_lang(lang),
                "keyscale": theory.normalize_keyscale(keyscale),
                "generate_audio_codes": bool(acestep_cfg.get("generate_audio_codes", True)),
                "cfg_scale": float(acestep_cfg.get("cfg_scale", 2.0)),
                "temperature": float(acestep_cfg.get("temperature", 0.85)),
                "top_p": float(acestep_cfg.get("top_p", 0.9)),
                "top_k": 0,
                "min_p": 0.0,
            },
        },
        "6": {
            "class_type": "ConditioningZeroOut",
            "inputs": {"conditioning": ["5", 0]},
        },
        "7": {
            "class_type": "EmptyAceStep1.5LatentAudio",
            "inputs": {"seconds": dur, "batch_size": 1},
        },
        "8": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["2", 0],
                "positive": ["5", 0],
                "negative": ["6", 0],
                "latent_image": ["7", 0],
                "seed": sd,
                "steps": int(acestep_cfg.get("steps", 30)),
                "cfg": float(acestep_cfg.get("cfg", 1.0)),
                "sampler_name": acestep_cfg.get("sampler") or "euler",
                "scheduler": acestep_cfg.get("scheduler") or "simple",
                "denoise": 1.0,
            },
        },
        "9": {
            "class_type": "VAEDecodeAudio",
            "inputs": {"samples": ["8", 0], "vae": ["4", 0]},
        },
        "10": {
            "class_type": "SaveAudio",
            "inputs": {"audio": ["9", 0], "filename_prefix": "audio_studio/acestep"},
        },
    }
    return graph, sd


def _extract_audio_output(history_entry: dict[str, Any]) -> dict[str, str] | None:
    outputs = history_entry.get("outputs") or {}
    for _nid, out in outputs.items():
        if not isinstance(out, dict):
            continue
        for key in ("audio", "audios"):
            items = out.get(key)
            if isinstance(items, list) and items:
                first = items[0]
                if isinstance(first, dict) and first.get("filename"):
                    return {
                        "filename": first["filename"],
                        "subfolder": first.get("subfolder", ""),
                        "type": first.get("type", "output"),
                    }
    return None


class _ComfyProgressListener:
    """零依賴極簡 RFC 6455 WebSocket 監聽器，用來即時接收 ComfyUI KSampler 步數進度。"""

    def __init__(
        self,
        base: str,
        client_id: str,
        graph: dict[str, Any],
        on_progress: Callable[[int, int, str], None] | None,
    ) -> None:
        self.base = base
        self.client_id = client_id
        self.graph = graph
        self.on_progress = on_progress
        self.prompt_id: str = ""
        self._stop = threading.Event()
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._cur_node: str = ""

    def start(self) -> None:
        if not self.on_progress:
            return
        self._thread = threading.Thread(target=self._run, name="as-comfy-ws", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        sock = self._sock
        self._sock = None
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass

    def _recv_exact(self, sock: socket.socket, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n and not self._stop.is_set():
            chunk = sock.recv(n - len(buf))
            if not chunk:
                raise EOFError()
            buf.extend(chunk)
        return bytes(buf)

    def _run(self) -> None:
        try:
            parsed = urllib.parse.urlparse(self.base)
            if parsed.scheme != "http":
                return
            host = parsed.hostname or "127.0.0.1"
            port = parsed.port or 8188
            path = f"/ws?clientId={urllib.parse.quote(self.client_id)}"
            sock = socket.create_connection((host, port), timeout=5.0)
            self._sock = sock
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            req = (
                f"GET {path} HTTP/1.1\r\n"
                f"Host: {host}:{port}\r\n"
                f"Upgrade: websocket\r\n"
                f"Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\n"
                f"Sec-WebSocket-Version: 13\r\n\r\n"
            )
            sock.sendall(req.encode("ascii"))
            hdr = b""
            while b"\r\n\r\n" not in hdr and len(hdr) < 8192:
                chunk = sock.recv(1024)
                if not chunk:
                    return
                hdr += chunk
            if b" 101 " not in hdr.split(b"\r\n", 1)[0]:
                return
            sock.settimeout(2.0)
            while not self._stop.is_set():
                try:
                    head = self._recv_exact(sock, 2)
                except socket.timeout:
                    continue
                opcode = head[0] & 0x0F
                masked = (head[1] & 0x80) != 0
                length = head[1] & 0x7F
                if length == 126:
                    length = struct.unpack("!H", self._recv_exact(sock, 2))[0]
                elif length == 127:
                    length = struct.unpack("!Q", self._recv_exact(sock, 8))[0]
                mask_key = self._recv_exact(sock, 4) if masked else b""
                payload = self._recv_exact(sock, length) if length else b""
                if masked and payload:
                    payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
                if opcode == 0x8:
                    break
                if opcode != 0x1 or not payload:
                    continue
                try:
                    msg = json.loads(payload.decode("utf-8", "replace"))
                except Exception:
                    continue
                mtype = msg.get("type")
                data = msg.get("data") or {}
                pid = data.get("prompt_id") or ""
                if self.prompt_id and pid and pid != self.prompt_id:
                    continue
                if mtype == "executing":
                    nid = str(data.get("node") or "")
                    node_obj = self.graph.get(nid) if isinstance(self.graph, dict) else None
                    self._cur_node = str((node_obj or {}).get("class_type") or nid)
                elif mtype == "progress" and self.on_progress:
                    val = int(data.get("value") or 0)
                    mx = int(data.get("max") or 0)
                    if mx > 0:
                        try:
                            self.on_progress(val, mx, self._cur_node or "Sampler")
                        except Exception:
                            pass
        except Exception:
            return
        finally:
            self.close()


def submit_and_wait_audio(
    base: str,
    graph: dict[str, Any],
    *,
    timeout_sec: int = 900,
    on_poll: Callable[[], None] | None = None,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> tuple[bytes, str]:
    """送出 ComfyUI 任務並等待音檔回傳（附即時 WebSocket 步數進度回報）。"""
    client_id = uuid.uuid4().hex
    ws = _ComfyProgressListener(base, client_id, graph, on_progress)
    ws.start()
    try:
        res = _req(base, "/prompt", data={"prompt": graph, "client_id": client_id}, timeout=20)
        prompt_id = res.get("prompt_id")
        if not prompt_id:
            raise ComfyError(f"ComfyUI 沒有回傳 prompt_id：{res}")
        ws.prompt_id = prompt_id

        deadline = time.time() + max(60, int(timeout_sec))
        while time.time() < deadline:
            if on_poll:
                try:
                    on_poll()
                except BaseException:
                    # E4 修正：精準比對 prompt_id 後再刪佇列或中斷
                    cancel_prompt(base, prompt_id)
                    raise
            hist = _req(base, f"/history/{prompt_id}", timeout=15)
            entry = hist.get(prompt_id) if isinstance(hist, dict) else None
            if isinstance(entry, dict):
                status_obj = entry.get("status") or {}
                if status_obj.get("status_str") == "error":
                    msgs = status_obj.get("messages") or []
                    raise ComfyError(f"ComfyUI 執行失敗：{msgs}")
                audio_ref = _extract_audio_output(entry)
                if audio_ref:
                    qs = urllib.parse.urlencode(audio_ref)
                    raw = _req(base, f"/view?{qs}", timeout=60, raw=True)
                    ext = "." + audio_ref["filename"].rsplit(".", 1)[-1] if "." in audio_ref["filename"] else ".flac"
                    return raw, ext
            time.sleep(1.5)

        raise ComfyError(f"等待 ComfyUI 渲染逾時（超過 {timeout_sec} 秒）")
    finally:
        ws.close()


# ---------------------------------------------------------------------------
# MOSS-Image 專輯封面出圖（與 Novel Studio moss.api.json 完全對齊）
# ---------------------------------------------------------------------------
MOSS_ASPECTS: dict[str, tuple[int, int]] = {
    "1:1": (1024, 1024),
    "16:9": (1280, 720),
    "9:16": (768, 1344),
}

MOSS_NEGATIVE_DEFAULT = "nsfw, worst quality, bad anatomy, watermark, jpeg artifact"


def _pick_model_match(candidates: list[str], needles: tuple[str, ...]) -> str:
    for needle in needles:
        nl = needle.lower()
        for item in candidates:
            if nl in str(item).lower():
                return str(item)
    return ""


def _list_node_choices(base: str, node_class: str, field: str) -> list[str]:
    try:
        info = _req(base, f"/object_info/{node_class}", timeout=8)
        req = ((info.get(node_class) or {}).get("input") or {}).get("required") or {}
        spec = req.get(field)
        if isinstance(spec, list) and spec and isinstance(spec[0], list):
            return [str(x) for x in spec[0]]
    except Exception:
        pass
    return []


def guess_moss_models(base: str) -> dict[str, Any]:
    """從 ComfyUI /object_info 自動偵測並回傳全部可選的 UNET / CLIP / VAE / LoRA / Sampler / Scheduler 清單。"""
    unets = _list_node_choices(base, "UNETLoader", "unet_name")
    clips = _list_node_choices(base, "CLIPLoader", "clip_name")
    vaes = _list_node_choices(base, "VAELoader", "vae_name")
    loras = _list_node_choices(base, "LoraLoaderModelOnly", "lora_name")
    samplers = _list_node_choices(base, "KSampler", "sampler_name")
    schedulers = _list_node_choices(base, "KSampler", "scheduler")
    return {
        "unet_name": _pick_model_match(unets, ("hassakumoss", "moss_image", "moss")),
        "clip_name": _pick_model_match(clips, ("qwen3.5_9b_w4a8", "qwen3.5_9b", "qwen3.5", "qwen_3.5")),
        "vae_name": _pick_model_match(vaes, ("flux2-vae_small", "flux2-vae", "flux2", "ae.safetensors")),
        "lora_4step": _pick_model_match(loras, ("moss_image_sft_4step", "moss_4step", "moss")),
        "available": {
            "unets": unets,
            "clips": clips,
            "vaes": vaes,
            "loras": loras,
            "samplers": samplers or ["euler", "er_sde", "dpmpp_2m", "uni_pc"],
            "schedulers": schedulers or ["simple", "sgm_uniform", "normal", "beta"],
        },
    }


def guess_audio_models(base: str) -> dict[str, Any]:
    """從 ComfyUI /object_info 自動偵測 YuE2 與 ACE-Step 1.5 可用模型清單。"""
    ckpts = _list_node_choices(base, "CheckpointLoaderSimple", "ckpt_name")
    unets = _list_node_choices(base, "UNETLoader", "unet_name")
    clips = _list_node_choices(base, "DualCLIPLoader", "clip_name1") or _list_node_choices(base, "CLIPLoader", "clip_name")
    vaes = _list_node_choices(base, "VAELoader", "vae_name")
    return {
        "yue2_ckpt": _pick_model_match(ckpts, ("yue2_3b", "yue2", "yue")),
        "acestep_unet": _pick_model_match(unets, ("acestep_v1.5", "acestep", "ace_step", "ace-step")),
        "acestep_clip1": _pick_model_match(clips, ("qwen_0.6b_ace", "ace15")),
        "acestep_clip2": _pick_model_match(clips, ("qwen_1.7b_ace", "ace15")),
        "acestep_vae": _pick_model_match(vaes, ("ace_1.5_vae", "ace_vae", "ace")),
        "available": {
            "ckpts": ckpts,
            "unets": unets,
            "clips": clips,
            "vaes": vaes,
        },
    }


def _active_moss_loras(moss_cfg: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for x in (moss_cfg.get("loras") or []):
        if not isinstance(x, dict):
            continue
        name = str(x.get("name") or "").strip()
        if not name or not x.get("on", True):
            continue
        try:
            strength = float(x.get("strength", 1.0))
        except Exception:
            strength = 1.0
        out.append({
            "name": name,
            "strength": max(-2.0, min(2.0, strength)),
            "trigger": str(x.get("trigger") or "").strip(),
        })
    return out


def _apply_lora_triggers(prompt: str, loras: list[dict[str, Any]]) -> str:
    p = (prompt or "").strip()
    extra: list[str] = []
    low = p.lower()
    for lo in loras:
        trig = lo.get("trigger") or ""
        if trig and trig.lower() not in low:
            extra.append(trig)
    if not extra:
        return p
    return f"{p}, {', '.join(extra)}" if p else ", ".join(extra)


def build_moss_cover_graph(
    *,
    prompt: str,
    moss_cfg: dict[str, Any],
    aspect: str = "1:1",
    seed: int | None = None,
) -> tuple[dict[str, Any], int]:
    """組裝 MOSS-Image / MOSS-ALT 專輯封面 API Graph（支援多組 LoraLoaderModelOnly 串接）。"""
    unet_name = str(moss_cfg.get("unet_name") or "").strip()
    clip_name = str(moss_cfg.get("clip_name") or "").strip()
    vae_name = str(moss_cfg.get("vae_name") or "").strip()
    if not (unet_name and clip_name and vae_name):
        raise ComfyError("尚未設定完整的 MOSS-Image 模型檔名（UNET / Qwen3.5 9B CLIP / Flux2 VAE），請先在設定頁按「🔍 讀取 ComfyUI 模型與 LoRA 清單」。")

    w, h = MOSS_ASPECTS.get(aspect, (1024, 1024))
    sd = int(seed) if seed is not None else random.randint(1, 2**48 - 1)
    neg = str(moss_cfg.get("negative") or "").strip()
    loras = _active_moss_loras(moss_cfg)
    pos_text = _apply_lora_triggers(prompt, loras)

    graph: dict[str, Any] = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": unet_name, "weight_dtype": "default"},
        },
        "2": {
            "class_type": "CLIPLoader",
            "inputs": {"clip_name": clip_name, "type": "moss_image", "device": "default"},
        },
        "3": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": vae_name},
        },
    }

    # 依序串接所有啟用的 LoRA（LoraLoaderModelOnly，對齊 Novel Studio comfy.py）
    model_ref: list[Any] = ["1", 0]
    for idx, lo in enumerate(loras):
        nid = str(20 + idx)
        graph[nid] = {
            "class_type": "LoraLoaderModelOnly",
            "_meta": {"title": f"LoRA：{lo['name']}"},
            "inputs": {
                "model": model_ref,
                "lora_name": lo["name"],
                "strength_model": lo["strength"],
            },
        }
        model_ref = [nid, 0]

    graph.update({
        "5": {
            "class_type": "CLIPTextEncode",
            "inputs": {"clip": ["2", 0], "text": pos_text},
        },
        "6": {
            "class_type": "CLIPTextEncode",
            "inputs": {"clip": ["2", 0], "text": neg},
        },
        "7": {
            "class_type": "EmptyFlux2LatentImage",
            "inputs": {"width": w, "height": h, "batch_size": 1},
        },
        "8": {
            "class_type": "KSampler",
            "inputs": {
                "model": model_ref,
                "positive": ["5", 0],
                "negative": ["6", 0],
                "latent_image": ["7", 0],
                "seed": sd,
                "steps": int(moss_cfg.get("steps", 6)),
                "cfg": float(moss_cfg.get("cfg", 1.5)),
                "sampler_name": moss_cfg.get("sampler") or "euler",
                "scheduler": moss_cfg.get("scheduler") or "simple",
                "denoise": 1.0,
            },
        },
        "9": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["8", 0], "vae": ["3", 0]},
        },
        "10": {
            "class_type": "SaveImage",
            "inputs": {"images": ["9", 0], "filename_prefix": "audio_studio/moss_cover"},
        },
    })
    return graph, sd


def _extract_image_output(history_entry: dict[str, Any]) -> dict[str, str] | None:
    outputs = history_entry.get("outputs") or {}
    for _nid, out in outputs.items():
        if not isinstance(out, dict):
            continue
        items = out.get("images")
        if isinstance(items, list) and items:
            first = items[0]
            if isinstance(first, dict) and first.get("filename"):
                return {
                    "filename": first["filename"],
                    "subfolder": first.get("subfolder", ""),
                    "type": first.get("type", "output"),
                }
    return None


def submit_and_wait_image(
    base: str,
    graph: dict[str, Any],
    *,
    timeout_sec: int = 360,
    on_poll: Callable[[], None] | None = None,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> tuple[bytes, str]:
    """送出 ComfyUI MOSS-Image 任務並等待成品圖片回傳（附即時 WebSocket 步數進度回報）。"""
    client_id = uuid.uuid4().hex
    ws = _ComfyProgressListener(base, client_id, graph, on_progress)
    ws.start()
    try:
        res = _req(base, "/prompt", data={"prompt": graph, "client_id": client_id}, timeout=20)
        prompt_id = res.get("prompt_id")
        if not prompt_id:
            raise ComfyError(f"ComfyUI 沒有回傳 prompt_id：{res}")
        ws.prompt_id = prompt_id

        deadline = time.time() + max(60, int(timeout_sec))
        while time.time() < deadline:
            if on_poll:
                try:
                    on_poll()
                except BaseException:
                    cancel_prompt(base, prompt_id)
                    raise
            hist = _req(base, f"/history/{prompt_id}", timeout=15)
            entry = hist.get(prompt_id) if isinstance(hist, dict) else None
            if isinstance(entry, dict):
                status_obj = entry.get("status") or {}
                if status_obj.get("status_str") == "error":
                    msgs = status_obj.get("messages") or []
                    raise ComfyError(f"ComfyUI MOSS-Image 出圖失敗：{msgs}")
                img_ref = _extract_image_output(entry)
                if img_ref:
                    qs = urllib.parse.urlencode(img_ref)
                    raw = _req(base, f"/view?{qs}", timeout=60, raw=True)
                    ext = "." + img_ref["filename"].rsplit(".", 1)[-1] if "." in img_ref["filename"] else ".png"
                    return raw, ext
            time.sleep(1.2)

        raise ComfyError(f"等待 MOSS-Image 出圖逾時（超過 {timeout_sec} 秒）")
    finally:
        ws.close()
