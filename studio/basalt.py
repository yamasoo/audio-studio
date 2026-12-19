# -*- coding: utf-8 -*-
"""本機 Basalt 伺服器狀態偵測與一鍵切換啟動／停止管理。"""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from . import config

_LOCK = threading.Lock()
_PROC: subprocess.Popen | None = None
_ACTIVE_PROVIDER_ID: str = ""
_ACTIVE_MODEL_NAME: str = ""
_LAST_USED: float = 0.0
_IDLE_MINUTES: int = 10
_WATCHDOG_STARTED: bool = False


def touch(idle_minutes: int | None = None) -> None:
    """更新最後使用時間（比照 Novel Studio llama_hub.py 閒置自動釋放機制）。"""
    global _LAST_USED, _IDLE_MINUTES
    _LAST_USED = time.time()
    if idle_minutes is not None:
        try:
            _IDLE_MINUTES = max(0, int(idle_minutes))
        except Exception:
            pass
    _start_watchdog_once()


def _start_watchdog_once() -> None:
    global _WATCHDOG_STARTED
    if _WATCHDOG_STARTED:
        return
    _WATCHDOG_STARTED = True

    def _loop():
        while True:
            time.sleep(20)
            try:
                idle_min = int(_IDLE_MINUTES or 0)
                if idle_min <= 0:
                    continue
                with _LOCK:
                    running = _PROC is not None and _PROC.poll() is None
                    last = _LAST_USED
                if running and last > 0 and (time.time() - last) >= idle_min * 60:
                    stop()
            except Exception:
                pass

    threading.Thread(target=_loop, name="as-basalt-idle-watchdog", daemon=True).start()


def _probe_models(base_url: str, timeout: float = 2.0) -> tuple[bool, list[str]]:
    url = base_url.rstrip("/") + "/models"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
            items = data.get("data") or []
            ids = [str(x.get("id", "")) for x in items if isinstance(x, dict) and x.get("id")]
            return True, ids
    except Exception:
        return False, []


_GPU_CACHE: tuple[float, dict[str, Any] | None] = (0.0, None)


def _probe_gpu() -> dict[str, Any] | None:
    """呼叫 nvidia-smi 取得目前 GPU 顯存使用量（快取 4 秒避免頻繁呼叫）。"""
    global _GPU_CACHE
    now = time.time()
    if now - _GPU_CACHE[0] < 4.0:
        return _GPU_CACHE[1]
    res: dict[str, Any] | None = None
    try:
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL,
            timeout=2.5,
            creationflags=creationflags,
        ).decode("utf-8", "replace").strip()
        if out:
            line = out.splitlines()[0]
            parts = [x.strip() for x in line.split(",")]
            if len(parts) >= 3:
                res = {
                    "name": parts[0],
                    "used_gb": round(float(parts[1]) / 1024.0, 2),
                    "total_gb": round(float(parts[2]) / 1024.0, 2),
                }
    except Exception:
        res = None
    _GPU_CACHE = (now, res)
    return res


def status(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or config.load()
    b = cfg.get("basalt") or {}
    host = b.get("host") or "127.0.0.1"
    port = int(b.get("port") or 8080)
    base_url = f"http://{host}:{port}/v1"
    alive, models = _probe_models(base_url)

    with _LOCK:
        running_ours = _PROC is not None and _PROC.poll() is None
        active_pid = _ACTIVE_PROVIDER_ID if running_ours else ""
        active_name = _ACTIVE_MODEL_NAME if running_ours else ""

    if not active_name and models:
        active_name = models[0]

    bin_path = Path(b.get("bin") or "")
    return {
        "bin_exists": bin_path.is_file() if str(bin_path) else False,
        "bin": str(bin_path),
        "host": host,
        "port": port,
        "base_url": base_url,
        "alive": alive,
        "ready": alive,
        "running_ours": running_ours,
        "external": alive and not running_ours,
        "active_provider_id": active_pid,
        "model_name": active_name,
        "models": models,
        "gpu": _probe_gpu(),
    }


def stop(probe: bool = True) -> dict[str, Any]:
    global _PROC, _ACTIVE_PROVIDER_ID, _ACTIVE_MODEL_NAME
    with _LOCK:
        proc = _PROC
        _PROC = None
        _ACTIVE_PROVIDER_ID = ""
        _ACTIVE_MODEL_NAME = ""
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    if not probe:
        return {"ok": True, "alive": False, "running_ours": False}
    return status()


def start(provider_id: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """啟動指定的 Basalt 模型（若由 Audio Studio 啟動舊模型會先停掉再切換）。"""
    global _PROC, _ACTIVE_PROVIDER_ID, _ACTIVE_MODEL_NAME
    cfg = cfg or config.load()
    b = cfg.get("basalt") or {}
    bin_path = Path(b.get("bin") or "")
    if not bin_path.is_file():
        raise RuntimeError(f"找不到 Basalt 執行檔：{bin_path}")

    prov = config.get_provider(cfg, provider_id=provider_id)
    model_path = Path(prov.get("basalt_model_path") or "")
    cfg_path = Path(prov.get("basalt_config_path") or "") if prov.get("basalt_config_path") else None

    if not model_path.is_file():
        raise RuntimeError(f"找不到模型檔：{model_path}")

    st = status(cfg)
    if st["running_ours"]:
        stop()
        time.sleep(0.6)
        st = status(cfg)

    if st["external"]:
        raise RuntimeError(
            f"連接埠 {st['port']} 目前被外部程式占用（可能是手動開的 .bat 或 Chat Studio）。"
            f"請先關閉外部視窗，或直接在這個頁籤使用它目前的模型。"
        )

    # 參照 NS 顯存互斥控管：啟動本機 Basalt 前先請 ComfyUI 卸載模型釋放 VRAM
    if b.get("auto_free_comfy_on_start", True):
        comfy_url = ((cfg.get("comfy") or {}).get("url") or "").strip()
        if comfy_url:
            try:
                from . import comfy as _comfy
                _comfy.free_memory(comfy_url)
                time.sleep(0.5)
            except Exception:
                pass

    host = b.get("host") or "127.0.0.1"
    port = str(int(b.get("port") or 8080))
    extra = shlex.split(b.get("args") or "--max-context 32768 --fit-max-tokens", posix=False)

    if cfg_path and cfg_path.is_file():
        cmd = [str(bin_path), "serve", "--config", str(cfg_path), "--host", host, "--port", port, *extra]
    else:
        cmd = [str(bin_path), "serve", str(model_path), "--host", host, "--port", port, *extra]

    workdir = Path(b.get("workdir") or bin_path.parent)
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.Popen(
        cmd,
        cwd=str(workdir) if workdir.is_dir() else None,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
    )
    with _LOCK:
        _PROC = proc
        _ACTIVE_PROVIDER_ID = prov.get("id") or provider_id
        _ACTIVE_MODEL_NAME = prov.get("model") or model_path.stem
    touch(b.get("idle_unload_minutes", 10))

    # 等待最多 20 秒讓 Basalt 把端口開起來
    deadline = time.time() + 20.0
    while time.time() < deadline:
        if proc.poll() is not None:
            stop()
            raise RuntimeError(f"Basalt 啟動失敗（結束代碼 {proc.returncode}），請檢查模型路徑與顯存。")
        st = status(cfg)
        if st["alive"]:
            return st
        time.sleep(0.5)

    return status(cfg)
