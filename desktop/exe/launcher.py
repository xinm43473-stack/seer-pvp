"""赛尔号：巅峰之战 —— Windows 桌面壳（本地静态服务 + WebView 窗口）。

打包后的目录结构（onedir）::

    SeerPeak.exe
    _internal/app/references/spirit_synergy_view.html
    _internal/app/assets/seerapi/...

开发模式直接指向项目根（含 references/ 与 assets/）。
"""
from __future__ import annotations

import argparse
import os
import socket
import sys
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APP_NAME = "赛尔号：巅峰之战"
ENTRY = "references/spirit_synergy_view.html"


class QuietHandler(SimpleHTTPRequestHandler):
    """只服务 app 目录，静默日志，给静态资源长缓存。"""

    def log_message(self, fmt, *args):  # noqa: D401 - 静默
        pass

    def end_headers(self):
        path = self.path.split("?", 1)[0].lower()
        if path.endswith((".html", ".htm")):
            # 入口页每次回源：WebView 的 HTML 缓存会把升级后的旧页面顶回来（安卓侧踩过）
            self.send_header("Cache-Control", "no-store")
        elif path.endswith((".webp", ".png", ".jpg", ".jpeg", ".svg", ".woff2", ".ico")):
            self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        super().end_headers()


def app_root() -> Path:
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        for cand in (base / "app", Path(sys.executable).parent / "app"):
            if (cand / ENTRY).is_file():
                return cand
        raise SystemExit("找不到 app/references/spirit_synergy_view.html")
    return Path(__file__).resolve().parent.parent.parent


# 固定端口基址：WebView 的 localStorage 按 origin(scheme+host+端口) 隔离。
# 端口每次变化会让用户上次的编辑"消失"（2026-11-19 真实事故），故优先固定端口。
BASE_PORT = 47821
PORT_ATTEMPTS = 16


class LocalHTTPServer(ThreadingHTTPServer):
    """监听回环口。Windows 上 SO_REUSEADDR 会允许第二个进程重复绑定同一端口，
    这里改用排他绑定，冲突时才能真正顺延。"""

    allow_reuse_address = False

    def server_bind(self):
        excl = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if excl is not None:
            self.socket.setsockopt(socket.SOL_SOCKET, excl, 1)
        super().server_bind()


def bind(root: Path, port: int):
    handler = partial(QuietHandler, directory=str(root))
    httpd = LocalHTTPServer(("127.0.0.1", port), handler)
    httpd.daemon_threads = True
    return httpd


def port_state_file() -> Path:
    """记住上次成功端口：即便被迫顺延，下次也优先回到同一 origin。"""
    base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    d = Path(base) / "SeerPeak"
    try:
        d.mkdir(parents=True, exist_ok=True)
        return d / "port.txt"
    except OSError:
        return Path(tempfile.gettempdir()) / "SeerPeak-port.txt"


def last_port() -> int | None:
    try:
        v = int(port_state_file().read_text(encoding="utf-8").strip())
        return v if 1024 < v < 65536 else None
    except (OSError, ValueError):
        return None


def remember_port(port: int) -> None:
    try:
        port_state_file().write_text(str(port), encoding="utf-8")
    except OSError:
        pass


def choose_port(root: Path, wanted: int | None):
    """返回 (httpd, 端口, 是否固定住)。顺序：指定端口 / 上次端口 / 基址顺延，全失败才随机。"""
    if wanted:
        candidates = [wanted]
    else:
        last = last_port()
        base = list(range(BASE_PORT, BASE_PORT + PORT_ATTEMPTS))
        candidates = ([last] if last else []) + [p for p in base if p != last]
    for p in candidates:
        try:
            httpd = bind(root, p)
        except OSError:
            continue
        remember_port(p)
        return httpd, p, True
    httpd = bind(root, 0)
    return httpd, httpd.server_address[1], False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=0, help="固定端口；0 = 默认固定端口，冲突就近顺延")
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--check", action="store_true", help="只自检路径与端口，不启动窗口")
    args = ap.parse_args()

    root = app_root()
    entry = root / ENTRY
    if not entry.is_file():
        raise SystemExit(f"缺少入口文件：{entry}")

    httpd, port, pinned = choose_port(root, args.port or None)
    if args.check:
        httpd.server_close()
        print(f"app_root={root}\nentry={entry}\nport={port}\norigin_stable={'yes' if pinned else 'no'}")
        return 0
    if not pinned:
        print("[warn] 固定端口全部被占用，已退回随机端口：本次会话的本机编辑不会出现在下次启动。")

    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/{ENTRY}"

    import webview  # 延迟导入，便于 --check

    window = webview.create_window(
        APP_NAME,
        url=url,
        width=1440,
        height=900,
        min_size=(1024, 640),
        background_color="#0B1220",
        text_select=True,
    )
    try:
        webview.start(debug=args.debug, private_mode=False)
    finally:
        httpd.shutdown()
        window.destroy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
