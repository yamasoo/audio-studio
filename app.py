#!/usr/bin/env python3
"""Audio Studio 的 FastAPI 主程式：fekit 本機保護、API、前端頁面。"""
from __future__ import annotations

import html
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent
for extra in (ROOT, ROOT / "vendor" / "fekit" / "py"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from fastapi import FastAPI                                  # noqa: E402
from fastapi.staticfiles import StaticFiles                  # noqa: E402

from fekit import install                                    # noqa: E402
from server import api                                       # noqa: E402
from studio import basalt, comfy, config                            # noqa: E402

WEB = ROOT / "web"
KIT = ROOT / "vendor" / "fekit"
SUPPORTED_LANGS = ("zh-TW", "en", "ja")


class NoCacheStaticFiles(StaticFiles):
    """靜態檔一律 no-cache，更新後不需要強制重新整理。"""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers.setdefault("cache-control", "no-cache")
        return response


@asynccontextmanager
async def lifespan(_app):
    try:
        yield
    finally:
        basalt.stop(probe=False)
        comfy.stop_comfy()


app = FastAPI(title="Audio Studio", docs_url=None, redoc_url=None, lifespan=lifespan)


@app.middleware("http")
async def _security_headers(request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("Content-Security-Policy", "frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
    return resp


fe = install(app, app_name="audio-studio", jobs={"/api/jobs": api.runner}, fs=False)
app.include_router(api.router)

for sub in ("css", "fe", "vendor"):
    if (KIT / sub).is_dir():
        app.mount("/fekit/" + sub, NoCacheStaticFiles(directory=str(KIT / sub)), name="fekit-" + sub)
app.mount("/static", NoCacheStaticFiles(directory=str(WEB / "static")), name="static")


def default_lang() -> str:
    for value in (config.load().get("language"), os.environ.get("T2X_LANG", "")):
        if value in SUPPORTED_LANGS:
            return value
    return ""


@app.get("/", include_in_schema=False)
def index():
    text = (WEB / "index.html").read_text(encoding="utf-8")
    lang = default_lang()
    if lang:
        text = text.replace("<head>", '<head><meta name="fe-default-lang" content="%s">' % html.escape(lang), 1)
    return fe.page(text)
