# -*- coding: utf-8 -*-
"""Audio Studio 設定檔管理（對標 Novel Studio 的多供應商與分階段指派結構）。"""
from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"

DEFAULT_CONFIG: dict[str, Any] = {
    "library": str(ROOT / "songs"),
    "language": "zh-TW",
    "port": 8030,
    "default_provider": "basalt_qwen4",
    "providers": [
        {
            "id": "basalt_qwen4",
            "type": "openai",
            "name": "Basalt · Qwen4-35B-A3B（本機預設）",
            "base_url": "http://127.0.0.1:8080/v1",
            "model": "Qwen4-35B-A3B-Uncensored-NVFP4",
            "key_env": "",
            "context_tokens": 32768,
            "max_output": 4096,
            "temperature": 0.8,
            "json_mode": False,
            "basalt_model_path": r"I:\AI\Basalt\models\Qwen4-35B-A3B-Uncensored-NVFP4.basalt",
            "basalt_config_path": r"I:\AI\Basalt\basalt_config.json",
        },
        {
            "id": "basalt_gemma4",
            "type": "openai",
            "name": "Basalt · Gemma-4-26B-A4B（本機對照）",
            "base_url": "http://127.0.0.1:8080/v1",
            "model": "TrevorJS_gemma-4-26B-A4B-it-uncensored-NVFP4-F8",
            "key_env": "",
            "context_tokens": 32768,
            "max_output": 4096,
            "temperature": 0.85,
            "json_mode": False,
            "basalt_model_path": r"E:\novel-studio\models\TrevorJS_gemma-4-26B-A4B-it-uncensored-NVFP4-F8.basalt",
            "basalt_config_path": "",
        },
        {
            "id": "deepseek",
            "type": "openai",
            "name": "DeepSeek API",
            "base_url": "https://api.deepseek.com",
            "model": "deepseek-chat",
            "key_env": "DEEPSEEK_API_KEY",
            "context_tokens": 128000,
            "max_output": 8192,
            "temperature": 0.85,
            "json_mode": True,
        },
        {
            "id": "gemini",
            "type": "gemini",
            "name": "Google Gemini API",
            "base_url": "https://generativelanguage.googleapis.com/v1beta",
            "model": "gemini-2.5-flash",
            "key_env": "GEMINI_API_KEY",
            "context_tokens": 1000000,
            "max_output": 8192,
            "temperature": 0.85,
            "json_mode": True,
        },
    ],
    "stage_providers": {
        "plan": "",
        "lyrics": "",
        "abc": "",
        "audit": "",
        "revise": "",
    },
    "basalt": {
        "bin": r"I:\AI\Basalt\bin\basalt.exe",
        "workdir": r"I:\AI\Basalt",
        "host": "127.0.0.1",
        "port": 8080,
        "args": "--max-context 32768 --fit-max-tokens",
        "idle_unload_minutes": 10,
        "auto_free_comfy_on_start": True,
        "auto_stop_on_comfy_render": True,
    },
    "comfy": {
        "url": "http://127.0.0.1:8188",
        "default_engine": "yue2",
        "timeout_sec": 900,
        "auto_start": True,
        "dir": r"I:\ComfyUI",
        "python": r"I:\ComfyUI\venv\Scripts\python.exe",
        "launch_cmd": "",
        "launch_args": "--disable-smart-memory --use-sage-attention --output-directory E:/output/",
        "start_timeout_sec": 120,
        "yue2": {
            "ckpt_name": "yue2_3b_int8_convrot.safetensors",
            "abc_planning": True,
            "mode": "full",
            "max_duration": 240,
            "steps": 32,
            "cfg": 1.0,
            "sampler": "dpm_2",
            "scheduler": "sgm_uniform",
            "temperature": 1.0,
            "top_p": 0.95,
            "top_k": 100,
            "repetition_penalty": 1.2,
        },
        "acestep": {
            "unet_name": "acestep_v1.5_xl_turbo_bf16.safetensors",
            "clip_name1": "qwen_0.6b_ace15.safetensors",
            "clip_name2": "qwen_1.7b_ace15.safetensors",
            "vae_name": "ace_1.5_vae.safetensors",
            "shift": 3.0,
            "duration": 180,
            "steps": 30,
            "cfg": 1.0,
            "sampler": "euler",
            "scheduler": "simple",
            "cfg_scale": 2.0,
            "temperature": 0.85,
            "top_p": 0.9,
            "generate_audio_codes": True,
        },
    },
    "defaults": {
        "candidate_count": 2,
        "auto_audit": True,
        "max_syllables_per_line": 18,
        "default_song_lang": "zh-TW",
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def load() -> dict[str, Any]:
    raw: dict[str, Any] = {}
    if CONFIG_PATH.is_file():
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            raw = {}
    cfg = _deep_merge(DEFAULT_CONFIG, raw)
    # 遵循 t2x-suite 環境變數契約（僅當設定檔未覆寫時套用）
    if not raw.get("comfy", {}).get("url") and os.environ.get("T2X_COMFYUI_URL"):
        cfg["comfy"]["url"] = os.environ["T2X_COMFYUI_URL"].rstrip("/")
    if not cfg.get("library"):
        cfg["library"] = str(ROOT / "songs")
    return cfg


def save(new_cfg: dict[str, Any]) -> dict[str, Any]:
    merged = _deep_merge(DEFAULT_CONFIG, new_cfg)
    lib = Path(merged["library"])
    lib.mkdir(parents=True, exist_ok=True)
    write_atomic(CONFIG_PATH, json.dumps(merged, ensure_ascii=False, indent=2) + "\n")
    return merged


def get_provider(cfg: dict[str, Any], provider_id: str | None = None, stage: str | None = None) -> dict[str, Any]:
    pid = provider_id or ""
    if not pid and stage:
        pid = (cfg.get("stage_providers") or {}).get(stage) or ""
    if not pid:
        pid = cfg.get("default_provider") or ""
    providers = cfg.get("providers") or []
    for p in providers:
        if p.get("id") == pid:
            return p
    if providers:
        return providers[0]
    raise RuntimeError("尚未設定任何 AI 執行者")


_KR_CACHE: Any = False
# SEC-02 修正：僅讀取 Audio Studio 自身 Keyring 服務，不跨 App 讀取其他工作台金鑰
KEYRING_SERVICES = ("audio-studio",)
# SEC-02 修正：精確白名單（不開放任意 *_API_KEY 萬用字元）
ALLOWED_KEY_ENVS = frozenset({
    "DEEPSEEK_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "OPENROUTER_API_KEY",
    "GROQ_API_KEY",
    "XAI_API_KEY",
})

ALLOWED_CONFIG_KEYS = frozenset({
    "port",
    "library",
    "default_provider",
    "stage_providers",
    "providers",
    "comfy",
    "basalt",
    "defaults",
    "theme",
})

_DANGEROUS_SHELL_RE = None


def is_allowed_key_env(env_name: str) -> bool:
    """SEC-02 修正：僅允許精確白名單內的 LLM 金鑰環境變數。"""
    name = (env_name or "").strip().upper()
    return bool(name and name in ALLOWED_KEY_ENVS)


def validate_provider_url(url: str) -> str:
    """SEC-02 修正：驗證 Provider base_url 僅允許 http/https，並封鎖雲端中繼資料與非法目標。"""
    import urllib.parse as _up
    u = (url or "").strip()
    if not u:
        raise ValueError("Provider base_url 不可為空")
    parsed = _up.urlparse(u)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"不允許的 URL 協定：{parsed.scheme!r}（僅限 http/https）")
    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError("Provider base_url 缺少主機名稱")
    if host in ("169.254.169.254", "metadata.google.internal", "0.0.0.0"):
        raise ValueError(f"禁止連線至敏感位址：{host}")
    if parsed.scheme == "http" and host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError(f"遠端 Provider 必須使用 HTTPS（不允許明文 HTTP 連線至 {host}）")
    return u.rstrip("/")


def validate_launch_cmd(cmd_str: str) -> str:
    """SEC-01 修正：驗證 ComfyUI launch_cmd，禁止 shell 控制字元並限制可執行檔類型。"""
    import shlex as _shlex
    s = (cmd_str or "").strip()
    if not s:
        return ""
    if any(ch in s for ch in ("&", "|", ";", ">", "<", "`", "$(")):
        raise ValueError("launch_cmd 不可包含 Shell 控制字元（& | ; > < `）")
    parts = _shlex.split(s, posix=False)
    if not parts:
        return ""
    exe = Path(parts[0]).name.lower()
    if exe not in ("python", "python.exe", "python3", "python3.exe") and not exe.endswith(".bat"):
        raise ValueError(f"launch_cmd 僅允許 python 或 .bat 啟動檔，拒絕執行：{exe}")
    return s


def sanitize_config_update(body: dict[str, Any]) -> dict[str, Any]:
    """SEC-01 修正：對 PUT /api/config 執行頂層欄位白名單與敏感欄位安全校驗。"""
    if not isinstance(body, dict):
        raise ValueError("設定內容必須為 JSON 物件")
    unknown = [k for k in body.keys() if k not in ALLOWED_CONFIG_KEYS]
    if unknown:
        raise ValueError(f"不允許修改未授權的設定欄位：{', '.join(unknown)}")
    cleaned = dict(body)
    if "providers" in cleaned:
        if not isinstance(cleaned["providers"], list):
            raise ValueError("providers 必須為陣列")
        for p in cleaned["providers"]:
            if not isinstance(p, dict):
                raise ValueError("provider 項目格式錯誤")
            if p.get("base_url"):
                p["base_url"] = validate_provider_url(str(p["base_url"]))
            ke = str(p.get("key_env") or "").strip()
            if ke and not is_allowed_key_env(ke):
                raise ValueError(f"不允許的環境變數名稱：{ke}（僅限白名單金鑰）")
    if "comfy" in cleaned and isinstance(cleaned["comfy"], dict):
        cmf = dict(cleaned["comfy"])
        if cmf.get("url"):
            cmf["url"] = validate_provider_url(str(cmf["url"]))
        if "launch_cmd" in cmf:
            cmf["launch_cmd"] = validate_launch_cmd(str(cmf.get("launch_cmd") or ""))
        cleaned["comfy"] = cmf
    return cleaned


def _get_keyring():
    global _KR_CACHE
    if _KR_CACHE is not False:
        return _KR_CACHE
    _KR_CACHE = None
    try:
        import keyring
        from keyring.backends import fail
        kr = keyring.get_keyring()
        if not isinstance(kr, fail.Keyring) and getattr(kr, "priority", 0) > 0:
            _KR_CACHE = keyring
    except Exception:
        _KR_CACHE = None
    return _KR_CACHE


def resolve_api_key(provider_id: str, key_env: str = "") -> tuple[str, str]:
    """依序從白名單環境變數 → 系統 Keyring（audio-studio → novel-studio / manga-studio / chat-studio）讀取金鑰。
    回傳 (api_key, source)。
    """
    env_name = (key_env or "").strip()
    if env_name:
        if not is_allowed_key_env(env_name):
            return "", ""
        val = os.environ.get(env_name, "").strip()
        if val:
            return val, f"env:{env_name}"
    kr = _get_keyring()
    if kr:
        keys_to_try = [x for x in (provider_id, env_name) if x]
        for svc in KEYRING_SERVICES:
            for kname in keys_to_try:
                try:
                    pw = (kr.get_password(svc, kname) or "").strip()
                    if pw:
                        return pw, f"keyring:{svc}"
                except Exception:
                    continue
    return "", ""


def set_keyring_key(provider_id: str, key: str) -> bool:
    kr = _get_keyring()
    if not kr:
        return False
    clean = (key or "").strip()
    try:
        if clean:
            kr.set_password("audio-studio", provider_id, clean)
        else:
            try:
                kr.delete_password("audio-studio", provider_id)
            except Exception:
                pass
        return True
    except Exception:
        return False


def key_status(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for p in cfg.get("providers") or []:
        pid = (p.get("id") or "").strip()
        env_name = (p.get("key_env") or "").strip()
        if env_name:
            val, src = resolve_api_key(pid, env_name)
            out[pid] = {"ok": bool(val), "source": src, "key_env": env_name}
    return out
