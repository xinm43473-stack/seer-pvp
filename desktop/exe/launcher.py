r"""赛尔号：巅峰之战 —— Windows 桌面壳（本地静态服务 + WebView 窗口）。

打包后的目录结构（onedir）::

    SeerPeak.exe
    _internal/app/references/spirit_synergy_view.html
    _internal/app/assets/seerapi/...

开发模式直接指向项目根（含 references/ 与 assets/）。

页面在 WebView2 里跑，浏览器自带的两条写盘路都不通：<a download> 没有下载
处理器，「导出体系」按下去什么都不会发生；File System Access API 也不存在，
写不进 references/systems。所以壳给页面挂了一组本机接口（js_api）：导出走
系统「另存为」、导入走系统文件选择；体系文件长期存在程序旁边的 systems/
文件夹（一个体系一个 .json，可以直接复制走），页面保存体系时自动落一个。
"""
from __future__ import annotations

import argparse
import json
import os
import posixpath
import re
import socket
import sys
import tempfile
import threading
import urllib.parse
from functools import partial, wraps
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import dialogs

APP_NAME = "赛尔号：巅峰之战"
ENTRY = "references/spirit_synergy_view.html"

MAX_SYSTEM_BYTES = 4 * 1024 * 1024      # 单个体系文件上限：正常 3~8 KB，4 MB 足够防呆
MAX_FOLDER_FILES = 500                  # 一次导入文件夹最多读多少个 .json


class QuietHandler(SimpleHTTPRequestHandler):
    """只服务 app 目录，静默日志，给静态资源长缓存。

    `/assets/...` 例外：先在 app 目录里找，找不到就去**外部素材目录**（exe 旁边的
    assets/，或 SEERPEAK_ASSETS_DIR 指定的目录）——「纯程序没素材」的包不用把
    93 MB 立绘/头像/属性图标打进来，用户把 assets 文件夹放到 exe 旁边就能离线看图。
    """

    def log_message(self, fmt, *args):  # noqa: D401 - 静默
        pass

    def translate_path(self, path: str) -> str:
        base = super().translate_path(path)
        if os.path.exists(base):
            return base
        rel = _assets_subpath(path)
        if not rel:
            return base
        for root in assets_dirs():
            cand = root / rel
            try:
                real = cand.resolve()
            except OSError:
                continue
            # 只允许落在素材目录内部，挡掉 ../ 穿越
            if real.is_file() and (root == real or root in real.parents):
                return str(real)
        return base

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


# ---------- 素材目录（纯程序包不带 assets，靠这里读外部文件夹） ----------

_ASSETS_DIRS: list[Path] | None = None


def _assets_subpath(url_path: str) -> str:
    """URL → assets 目录下的相对路径；不是 /assets/... 或带穿越就返回空串。"""
    clean = url_path.split("?", 1)[0].split("#", 1)[0]
    try:
        clean = urllib.parse.unquote(clean, errors="strict")
    except (UnicodeDecodeError, ValueError):
        return ""
    rel = posixpath.normpath(clean).replace("\\", "/").lstrip("/")
    if not rel.startswith("assets/"):
        return ""
    sub = rel[len("assets/"):]
    if not sub or sub.startswith("..") or "/../" in f"/{sub}/":
        return ""
    return sub


def assets_dirs() -> list[Path]:
    """外部素材目录搜索链（第一个命中的文件获胜）：

    1. ``SEERPEAK_ASSETS_DIR`` 环境变量（想指到仓库的 assets/ 就用它）
    2. exe 旁边的 ``assets/``（开发模式＝项目根的 assets/，与 HTML 版同一份）
    3. 打包内置的 ``app/assets/``（只有用 ``build_exe.ps1 -WithAssets`` 构建时才有）

    一个都不存在就是「纯程序」：页面取不到本地图会自动走 CDN 兜底。
    """
    global _ASSETS_DIRS
    if _ASSETS_DIRS is not None:
        return _ASSETS_DIRS
    cands: list[Path] = []
    env = os.environ.get("SEERPEAK_ASSETS_DIR", "").strip()
    if env:
        cands.append(Path(env))
    cands.append(program_dir() / "assets")
    try:
        cands.append(app_root() / "assets")
    except SystemExit:      # 入口缺失时 app_root 会直接退出，这里不该因此崩
        pass
    out: list[Path] = []
    seen: set[Path] = set()
    for p in cands:
        try:
            rp = p.resolve()
        except OSError:
            continue
        if rp in seen or not rp.is_dir():
            continue
        seen.add(rp)
        out.append(rp)
    _ASSETS_DIRS = out
    return out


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


# ---------- 本机数据目录 ----------

def data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    return Path(base) / "SeerPeak"


_SYSTEMS_DIR: Path | None = None


def program_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent.parent


def systems_dir() -> Path:
    """体系文件夹：与 HTML 版 references/systems/ 同一套结构，一个体系一个 .json。

    打包后默认用 exe 旁边的 systems/：用户能直接打开、复制、备份，也能把别人给的
    .json 拖进去。只有那里写不进去（装进 Program Files 之类只读位置）才退回
    %LOCALAPPDATA%/SeerPeak/systems。开发模式直接用项目的 references/systems/，
    跟浏览器里那份完全一致。
    """
    global _SYSTEMS_DIR
    if _SYSTEMS_DIR is not None:
        return _SYSTEMS_DIR

    override = os.environ.get("SEERPEAK_SYSTEMS_DIR", "").strip()
    if override:
        cand = Path(override)
        cand.mkdir(parents=True, exist_ok=True)
        _SYSTEMS_DIR = cand
        return cand

    base = program_dir()
    primary = (base / "systems") if getattr(sys, "frozen", False) else (
        base / "references" / "systems"
    )
    for cand in (primary, data_dir() / "systems"):
        try:
            cand.mkdir(parents=True, exist_ok=True)
            probe = cand / ".write-test"
            probe.write_text("", encoding="utf-8")
            probe.unlink()
        except OSError:
            continue
        _SYSTEMS_DIR = cand
        return cand
    raise SystemExit(f"体系文件夹不可写：{primary}")


def systems_mode() -> str:
    """program = exe 旁边的 systems/；fallback = 用户目录；override = 环境变量指定。"""
    if os.environ.get("SEERPEAK_SYSTEMS_DIR", "").strip():
        return "override"
    if getattr(sys, "frozen", False):
        return "program" if systems_dir() == program_dir() / "systems" else "fallback"
    return "program"


def port_state_file() -> Path:
    """记住上次成功端口：即便被迫顺延，下次也优先回到同一 origin。"""
    try:
        d = data_dir()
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


# ---------- 体系文件 ----------

_WIN_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {
    f"LPT{i}" for i in range(1, 10)
}


def safe_system_name(name) -> str:
    """把体系键名变成安全的文件名：去路径分隔符/非法字符，强制 .json。"""
    s = str(name or "").strip()
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", s)
    s = s.strip().strip(".").strip()
    if s.lower().endswith(".json"):
        s = s[:-5].strip().strip(".")
    if not s:
        s = "体系"
    if s.upper() in _WIN_RESERVED:
        s = "_" + s
    return s[:100] + ".json"


def validate_system_text(text) -> str:
    """写盘前校验：必须是 JSON 对象，且带 key 或 name（兼容 {system:{...}}）。"""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("体系内容是空的")
    if len(text.encode("utf-8")) > MAX_SYSTEM_BYTES:
        raise ValueError("体系文件超过 4 MB，没有写入")
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"不是合法 JSON：{e}")
    if not isinstance(obj, dict):
        raise ValueError("不是体系文件：顶层不是对象")
    inner = obj.get("system")
    body = inner if isinstance(inner, dict) else obj
    if not isinstance(body, dict) or not (body.get("key") or body.get("name")):
        raise ValueError("不是体系文件：缺少 key / name")
    return text


def write_atomic(target: Path, text: str) -> None:
    """先写临时文件再替换，避免写一半的应用崩溃留下坏 .json。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, target)


def read_system_file(path: Path) -> str:
    """读一个体系文件：超限直接拒、容忍 BOM。

    BOM 很要紧：用记事本「另存为 UTF-8」会带 BOM，``read_text("utf-8")`` 会把
    ``\\ufeff`` 留在串首，``json.loads`` 报 Unexpected UTF-8 BOM、前端 JSON.parse
    也抛错——表现就是「文件明明在、导入却静默跳过」。这里统一用 utf-8-sig 读。

    体积上限与写盘侧同一个常量：导入路径以前漏了这道闸，选中一个几百 MB 的
    .json 会整份读进内存再塞给 WebView。
    """
    if path.stat().st_size > MAX_SYSTEM_BYTES:
        raise ValueError(f"文件超过 {MAX_SYSTEM_BYTES // 1024 // 1024} MB，已跳过")
    return path.read_text(encoding="utf-8-sig")


def count_systems() -> int:
    """体系库里的可用文件数：与 list_systems 同一口径（超限文件不算）。"""
    try:
        return sum(1 for p in systems_dir().glob("*.json")
                   if p.stat().st_size <= MAX_SYSTEM_BYTES)
    except OSError:
        return 0


def _dialog_guard(fn):
    """同一时刻只允许一个原生文件对话框。

    连点两次「导出」/「导入」会叠出两个一模一样的模态框：关掉上面那个，
    下面还压着一个在等，看起来就像「点了保存没反应」。这里直接挡掉第二个。
    """
    @wraps(fn)
    def wrapper(self, *args, **kwargs):
        if not self._dialog_lock.acquire(blocking=False):
            return {"ok": False, "busy": True,
                    "error": "已经有一个文件对话框开着，先处理它再点"}
        try:
            return fn(self, *args, **kwargs)
        finally:
            self._dialog_lock.release()
    return wrapper


class Api:
    """暴露给页面的本机接口，前端用 window.pywebview.api.<方法> 调用。

    每个方法都返回 dict，不抛异常：前端拿 {ok:false, error} 弹提示，
    比 rejected promise 好排查。
    """

    def __init__(self):
        # 必须是私有名：pywebview 注入 api 时会 dir() 遍历所有公开属性并递归
        # 展开非 callable 对象，self.window = Window(...) 会一路递归到 RecursionError，
        # 结果是页面里 window.pywebview.api 一个方法都没有。
        self._window = None
        self._lock = threading.Lock()
        self._dialog_lock = threading.Lock()

    # ---- 基本信息

    def info(self):
        return {
            "ok": True,
            "systems_dir": str(systems_dir()),
            "app_root": str(app_root()),
            "frozen": bool(getattr(sys, "frozen", False)),
            "file_dialogs": dialogs.available(),
            "systems_mode": systems_mode(),
            "assets_dirs": [str(p) for p in assets_dirs()],
        }

    def open_systems_dir(self):
        d = systems_dir()
        try:
            os.startfile(str(d))  # noqa: S606 - 桌面壳，打开资源管理器
        except (OSError, AttributeError) as e:   # 非 Windows 没有 os.startfile
            return {"ok": False, "error": f"打不开文件夹：{e}", "dir": str(d)}
        return {"ok": True, "dir": str(d)}

    # ---- 本机体系库（无对话框，页面自动落盘用）

    def list_systems(self):
        d = systems_dir()
        files = []
        try:
            entries = sorted(d.glob("*.json"))
        except OSError as e:
            return {"ok": False, "error": f"读不了体系库：{e}", "dir": str(d), "files": []}
        for p in entries:
            try:
                files.append({
                    "name": p.name,
                    "mtime": int(p.stat().st_mtime),
                    "text": read_system_file(p),
                })
            except (OSError, UnicodeDecodeError, ValueError):
                continue
        return {"ok": True, "dir": str(d), "files": files}

    def count_systems(self):
        """只数个数、不读内容：页面标题旁的「体系 N 个」用这个。

        以前前端为了拿个数走 list_systems()，把文件夹里每个 .json 的全文都读一遍
        再经 IPC 传回 WebView，纯粹浪费；这里与 list_systems 共用同一个 glob 口径
        （超限文件同样不计）。
        """
        d = systems_dir()
        return {"ok": True, "dir": str(d), "count": count_systems()}

    def save_system(self, name="", text=""):
        try:
            text = validate_system_text(text)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        target = systems_dir() / safe_system_name(name)
        try:
            with self._lock:
                write_atomic(target, text)
        except OSError as e:
            return {"ok": False, "error": f"写入失败：{e}"}
        return {"ok": True, "name": target.name, "path": str(target), "count": count_systems()}

    def delete_system(self, name=""):
        target = systems_dir() / safe_system_name(name)
        try:
            if target.is_file():
                target.unlink()
                return {"ok": True, "deleted": True, "name": target.name, "count": count_systems()}
        except OSError as e:
            return {"ok": False, "error": f"删除失败：{e}"}
        return {"ok": True, "deleted": False, "name": target.name, "count": count_systems()}

    # ---- 带对话框的导入 / 导出

    @_dialog_guard
    def export_system(self, name="", text=""):
        try:
            text = validate_system_text(text)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        if not dialogs.available():
            return {"ok": False, "error": "当前系统不支持文件对话框"}
        fname = safe_system_name(name)
        target = dialogs.pick_save_file(
            "导出体系文件", str(systems_dir()), fname,
            (("体系文件 (*.json)", "*.json"), ("所有文件 (*.*)", "*.*")),
        )
        if not target:
            return {"ok": False, "canceled": True}
        try:
            write_atomic(Path(target), text)
        except OSError as e:
            return {"ok": False, "error": f"写入失败：{e}"}
        return {"ok": True, "path": target}

    @_dialog_guard
    def import_systems(self):
        if not dialogs.available():
            return {"ok": False, "error": "当前系统不支持文件对话框", "files": []}
        picked = dialogs.pick_open_files(
            "导入体系文件（可多选）", str(systems_dir()), True,
            (("体系文件 (*.json)", "*.json"), ("所有文件 (*.*)", "*.*")),
        )
        if not picked:
            return {"ok": True, "canceled": True, "files": []}
        files, failed = [], []
        for p in picked:
            try:
                files.append({"name": Path(p).name, "text": read_system_file(Path(p))})
            except (OSError, UnicodeDecodeError, ValueError) as e:
                failed.append({"name": Path(p).name, "error": str(e)})
        return {"ok": True, "files": files, "failed": failed}

    @_dialog_guard
    def import_folder(self):
        if not dialogs.available():
            return {"ok": False, "error": "当前系统不支持文件对话框", "files": []}
        folder = dialogs.pick_folder("选择体系文件夹（里面的 .json 会全部导入）", str(systems_dir()))
        if not folder:
            return {"ok": True, "canceled": True, "files": []}
        root = Path(folder)
        files, failed = [], []
        try:
            entries = sorted(root.rglob("*.json"))
        except OSError as e:
            return {"ok": False, "error": f"读不了文件夹：{e}", "files": []}
        for p in entries[:MAX_FOLDER_FILES]:
            try:
                files.append({"name": p.name, "text": read_system_file(p)})
            except (OSError, UnicodeDecodeError, ValueError) as e:
                failed.append({"name": p.name, "error": str(e)})
        return {"ok": True, "dir": str(root), "files": files, "failed": failed,
                "truncated": len(entries) > MAX_FOLDER_FILES}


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
        dirs = assets_dirs()
        print(f"app_root={root}\nentry={entry}\nport={port}\n"
              f"origin_stable={'yes' if pinned else 'no'}\n"
              f"systems_dir={systems_dir()}\nsystems_mode={systems_mode()}\n"
              f"file_dialogs={'yes' if dialogs.available() else 'no'}\n"
              f"assets_dirs={'; '.join(str(p) for p in dirs) if dirs else '(none, images fall back to CDN)'}")
        return 0
    if not pinned:
        print("[warn] 固定端口全部被占用，已退回随机端口：本次会话的本机编辑不会出现在下次启动。")

    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/{ENTRY}"

    import webview  # 延迟导入，便于 --check

    api = Api()
    window = webview.create_window(
        APP_NAME,
        url=url,
        width=1440,
        height=900,
        min_size=(1024, 640),
        background_color="#0B1220",
        text_select=True,
        js_api=api,
    )
    api._window = window
    try:
        webview.start(debug=args.debug, private_mode=False)
    finally:
        httpd.shutdown()
        window.destroy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
