# -*- coding: utf-8 -*-
"""統一 LLM 呼叫層：支援本機 Basalt / llama.cpp（OpenAI 相容）、DeepSeek 與 Google Gemini。"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any

from . import config


class ProviderError(Exception):
    pass


def _strip_thinking(text: str) -> str:
    """移除推理模型可能輸出的 <think>...</think> 思考區塊。"""
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", text or "", flags=re.IGNORECASE)
    return cleaned.strip()


def parse_json_response(text: str) -> Any:
    """從 LLM 回覆中穩健萃取 JSON 物件或陣列。"""
    cleaned = _strip_thinking(text)
    # 優先抓 ```json ... ``` 區塊
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, flags=re.IGNORECASE)
    if m:
        cleaned = m.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    # 尋找第一個 { 或 [ 到最後一個對應括號
    for opener, closer in (("{", "}"), ("[", "]")):
        start = cleaned.find(opener)
        end = cleaned.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(cleaned[start : end + 1])
            except json.JSONDecodeError:
                continue
    raise ProviderError(f"模型沒有回傳有效的 JSON 格式，原始開頭：{cleaned[:220]}")


def _call_openai(prov: dict[str, Any], system: str, user: str, temperature: float | None, max_tokens: int, want_json: bool) -> str:
    try:
        base = config.validate_provider_url(prov.get("base_url") or "http://127.0.0.1:8080/v1")
    except ValueError as e:
        raise ProviderError(str(e))
    url = base if base.endswith("/chat/completions") else (base + "/chat/completions")
    headers = {"Content-Type": "application/json"}
    key_env = (prov.get("key_env") or "").strip()
    if key_env:
        api_key, _src = config.resolve_api_key(prov.get("id") or "", key_env)
        if not api_key:
            raise ProviderError(f"找不到 {key_env}（環境變數與系統 Keyring 皆無），請在設定頁輸入或改用本機 Basalt 模型。")
        headers["Authorization"] = f"Bearer {api_key}"

    payload: dict[str, Any] = {
        "model": prov.get("model") or "default",
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": float(temperature if temperature is not None else prov.get("temperature", 0.8)),
        "max_tokens": int(min(max_tokens, int(prov.get("max_output") or 4096))),
    }
    if want_json and prov.get("json_mode"):
        payload["response_format"] = {"type": "json_object"}

    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=240) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:400]
        raise ProviderError(f"AI 服務回應錯誤 ({e.code})：{body}")
    except Exception as e:
        raise ProviderError(f"連不到 AI 服務（{url}）：{e}。若使用本機 Basalt，請確認已啟動。")

    choices = data.get("choices") or []
    if not choices:
        raise ProviderError("AI 服務沒有回傳任何內容。")
    msg = choices[0].get("message") or {}
    content = msg.get("content") or ""
    return _strip_thinking(content)


def _call_gemini(prov: dict[str, Any], system: str, user: str, temperature: float | None, max_tokens: int, want_json: bool) -> str:
    key_env = (prov.get("key_env") or "GEMINI_API_KEY").strip()
    api_key, _src = config.resolve_api_key(prov.get("id") or "gemini", key_env)
    if not api_key:
        raise ProviderError(f"找不到 {key_env}（環境變數與系統 Keyring 皆無），請在設定頁輸入 Gemini API Key。")
    try:
        base = config.validate_provider_url(prov.get("base_url") or "https://generativelanguage.googleapis.com/v1beta")
    except ValueError as e:
        raise ProviderError(str(e))
    model = prov.get("model") or "gemini-2.5-flash"
    # E12 修正：改用 x-goog-api-key header 傳遞金鑰，不放在 URL query
    url = f"{base}/models/{model}:generateContent"

    gen_cfg: dict[str, Any] = {
        "temperature": float(temperature if temperature is not None else prov.get("temperature", 0.85)),
        "maxOutputTokens": int(min(max_tokens, int(prov.get("max_output") or 8192))),
    }
    if want_json:
        gen_cfg["responseMimeType"] = "application/json"

    payload = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": gen_cfg,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=240) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:400]
        raise ProviderError(f"Gemini 回應錯誤 ({e.code})：{body}")
    except Exception as e:
        raise ProviderError(f"連不到 Gemini：{e}")

    cands = data.get("candidates") or []
    if not cands:
        raise ProviderError("Gemini 沒有回傳內容。")
    parts = (cands[0].get("content") or {}).get("parts") or []
    text = "".join(str(p.get("text") or "") for p in parts if not p.get("thought"))
    return _strip_thinking(text)


def chat(
    system: str,
    user: str,
    *,
    cfg: dict[str, Any] | None = None,
    provider_id: str | None = None,
    stage: str | None = None,
    temperature: float | None = None,
    max_tokens: int = 3200,
    want_json: bool = False,
) -> tuple[str, dict[str, Any]]:
    cfg = cfg or config.load()
    prov = config.get_provider(cfg, provider_id=provider_id, stage=stage)
    # 若使用本機端點，刷新 Basalt 閒置計時器（同 NS llama_hub.touch）
    base_url = str(prov.get("base_url") or "")
    if "127.0.0.1" in base_url or "localhost" in base_url:
        try:
            from . import basalt
            basalt.touch((cfg.get("basalt") or {}).get("idle_unload_minutes", 10))
        except Exception:
            pass
    ptype = (prov.get("type") or "openai").lower()
    if ptype == "gemini":
        text = _call_gemini(prov, system, user, temperature, max_tokens, want_json)
    else:
        text = _call_openai(prov, system, user, temperature, max_tokens, want_json)
    return text, prov


def test_provider(provider_id: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    text, prov = chat(
        "你是連線測試助手。請只回覆 OK。",
        "回覆 OK",
        cfg=cfg,
        provider_id=provider_id,
        temperature=0.0,
        max_tokens=16,
        want_json=False,
    )
    return {"ok": True, "provider_id": prov.get("id"), "model": prov.get("model"), "reply": text[:60]}
