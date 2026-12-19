#!/usr/bin/env python3
"""啟動 Audio Studio：python run.py [--port 8030] [--no-open] [--strict-port]"""
from __future__ import annotations

import argparse
import asyncio
import signal
import socket
import sys
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

# Windows Python 3.13+ 避免瀏覽器中斷音訊串流／重整時 ProactorEventLoop 印出無害的 WinError 10054 雜訊
if sys.platform == "win32":
    try:
        from asyncio.proactor_events import _ProactorBasePipeTransport
        _orig_call_conn_lost = _ProactorBasePipeTransport._call_connection_lost

        def _quiet_call_conn_lost(self, exc):
            try:
                _orig_call_conn_lost(self, exc)
            except ConnectionResetError:
                pass

        _ProactorBasePipeTransport._call_connection_lost = _quiet_call_conn_lost
    except Exception:
        pass


def free_port(start: int, strict: bool = False) -> int:
    for port in ([start] if strict else range(start, start + 30)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    if strict:
        raise SystemExit("埠 %d 已被占用（--strict-port 不會自動換埠）。" % start)
    raise SystemExit("找不到空的埠（%d–%d）" % (start, start + 29))


def main():
    parser = argparse.ArgumentParser(description="Audio Studio AI 詞曲創作與本地音訊渲染工作台")
    parser.add_argument("--port", type=int, default=8030)
    parser.add_argument("--no-open", action="store_true", help="不要自動開瀏覽器")
    parser.add_argument("--strict-port", action="store_true", help="埠被占用時直接結束，不自動換埠")
    args = parser.parse_args()

    port = free_port(args.port, args.strict_port)
    url = "http://127.0.0.1:%d/" % port
    print("Audio Studio：%s" % url, flush=True)
    if not args.no_open:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    import uvicorn
    from app import app
    from studio import basalt, comfy

    def _shutdown():
        try:
            basalt.stop(probe=False)
        except BaseException:
            pass
        try:
            comfy.stop_comfy()
        except BaseException:
            pass

    if hasattr(signal, "SIGBREAK"):
        def _on_break(_sig, _frame):
            _shutdown()
            raise SystemExit(0)
        signal.signal(signal.SIGBREAK, _on_break)

    try:
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        _shutdown()


if __name__ == "__main__":
    main()
