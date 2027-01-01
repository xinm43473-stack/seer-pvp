r"""赛尔号：巅峰之战 —— Windows 桌面壳（本地静态服务 + WebView 窗口）。

打包后的目录结构（onedir）::

    SeerPeak.exe
    _internal/app/seerdata/spirit_synergy_view.html
    _internal/app/assets/seerapi/...

开发模式直接指向项目根（含 seerdata/），图片素材的唯一真源是工程根 ``assets/``
（电脑端与手机端共用同一份文件）；打包时由 build_exe.ps1 复制到包内 / exe 旁。

页面在 WebView2 里跑，浏览器自带的两条写盘路都不通：<a download> 没有下载
处理器，「导出体系」按下去什么都不会发生；File System Access API 也不存在，
写不进 seerdata/systems。所以壳给页面挂了一组本机接口（js_api）：导出走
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
ENTRY = "seerdata/spirit_synergy_view.html"

MAX_SYSTEM_BYTES = 4 * 1024 * 1024      # 单个体系文件上限：正常 3~8 KB，4 MB 足够防呆
MAX_FOLDER_FILES = 500                  # 一次导入文件夹最多读多少个 .json
MAX_STATE_BYTES = 8 * 1024 * 1024       # 页面状态文件（阵容等）上限，正常几十 KB

# exe 旁边的 <exe>.config：允许 .NET Framework 加载带「来自网络」标记的程序集。
# 用户从网盘 / 聊天工具 / Release 下载解压后，_internal 里每个文件都会带
# Zone.Identifier（Mark-of-the-Web）；.NET Framework 默认拒绝加载这类程序集，
# 于是 Python.Runtime.dll 解析失败、pywebview 窗口起不来，只报一句
# 「Failed to resolve Python.Runtime.Loader.Initialize」（2026-12-06 实际事故）。
EXE_CONFIG_XML = """<?xml version="1.0" encoding="utf-8"?>
<configuration>
  <!-- 允许加载带下载标记（Zone.Identifier）的程序集，否则解压后的包起不来窗口 -->
  <runtime>
    <loadFromRemoteSources enabled="true" />
  </runtime>
</configuration>
"""

# 启动时顺手解除下载标记的关键文件（相对 _MEIPASS）。只挑真正会被 .NET / WebView2 加载的，
# 不去扫整个 _internal（几千个文件，逐个查 ADS 太慢）。
CRITICAL_BINARIES = (
    "pythonnet/runtime/Python.Runtime.dll",
    "clr_loader/ffi/dlls/amd64/ClrLoader.dll",
    "clr_loader/ffi/dlls/x86/ClrLoader.dll",
    "webview/lib/Microsoft.Web.WebView2.Core.dll",
    "webview/lib/Microsoft.Web.WebView2.WinForms.dll",
    "webview/lib/WebBrowserInterop.x64.dll",
    "webview/lib/WebBrowserInterop.x86.dll",
    "webview/lib/runtimes/win-x64/native/WebView2Loader.dll",
    "webview/lib/runtimes/win-x86/native/WebView2Loader.dll",
    "webview/lib/runtimes/win-arm64/native/WebView2Loader.dll",
    "python314.dll",
)


def _meipass() -> Path | None:
    base = getattr(sys, "_MEIPASS", None)
    return Path(base) if base else None


def has_zone_identifier(path) -> bool:
    """这个文件带不带下载标记（Zone.Identifier 备用数据流）。"""
    try:
        with open(str(path) + ":Zone.Identifier", "rb"):
            return True
    except OSError:
        return False


def unblock_critical() -> list[str]:
    """解除关键 DLL 的下载标记，返回处理掉的文件名（删不掉就算了，不影响启动）。"""
    base = _meipass()
    if base is None:
        return []
    done: list[str] = []
    for rel in CRITICAL_BINARIES:
        p = base / rel
        if not p.is_file():
            continue
        try:
            os.remove(str(p) + ":Zone.Identifier")
            done.append(p.name)
        except OSError:
            continue
    return done


def ensure_exe_config() -> str:
    """保证 exe 旁边有 <exe 全名>.config（缺了就写一份）。返回状态，写不进去只报告不拦启动。

    注意是 ``SeerPeak.exe.config``（exe 全名再加 .config），不是 ``SeerPeak.config`` ——
    .NET 只认前者。
    """
    if not getattr(sys, "frozen", False):
        return "skip(开发模式)"
    cfg = Path(str(sys.executable) + ".config")
    try:
        if cfg.is_file() and "loadFromRemoteSources" in cfg.read_text(encoding="utf-8", errors="ignore"):
            return f"ok({cfg.name})"
        cfg.write_text(EXE_CONFIG_XML, encoding="utf-8")
        return f"written({cfg.name})"
    except OSError as e:
        return f"fail({e})"


def host_allowed(raw: str | None) -> bool:
    """只接受回环地址的 Host，挡住 DNS rebinding 的同源读取。"""
    host = (raw or "").strip()
    if not host:
        return False
    try:
        name = (urllib.parse.urlsplit("//" + host).hostname or "").lower()
    except ValueError:
        return False
    return name in {"127.0.0.1", "localhost", "::1"}


class QuietHandler(SimpleHTTPRequestHandler):
    """只服务 app 目录，静默日志，给静态资源长缓存。

    `/assets/...` 例外：先在 app 目录里找，找不到就去**外部素材目录**（exe 旁边的
    assets/，或 SEERPEAK_ASSETS_DIR 指定的目录）——「纯程序没素材」的包不用把
    93 MB 立绘/头像/属性图标打进来，用户把 assets 文件夹放到 exe 旁边就能离线看图。
    """
    ALLOWED_STATIC = ("seerdata", "assets")
    BLOCKED_STATIC = ("seerdata/state", "seerdata/lineups", "seerdata/systems",
                      "seerdata/roles", "seerdata/counters")

    def log_message(self, fmt, *args):  # noqa: D401 - 静默
        pass

    def _host_ok(self) -> bool:
        if host_allowed(self.headers.get("Host")):
            return True
        self.send_error(403, "Forbidden Host")
        return False

    def _static_forbidden(self) -> str:
        return str(Path(self.directory) / "__static_forbidden__")

    def _assets_fallback(self, path: str) -> str | None:
        rel = _assets_subpath(path)
        if not rel:
            return None
        for root in assets_dirs():
            cand = root / rel
            try:
                real = cand.resolve()
            except OSError:
                continue
            # 只允许落在素材目录内部，挡掉 ../ 穿越
            if real.is_file() and (root == real or root in real.parents):
                return str(real)
        return None

    def translate_path(self, path: str) -> str:
        base = super().translate_path(path)
        try:
            rel = os.path.relpath(base, str(self.directory)).replace("\\", "/")
        except ValueError:
            return self._static_forbidden()
        first = rel.split("/", 1)[0]
        if rel in (".", "..") or rel.startswith("../") or first not in self.ALLOWED_STATIC:
            return self._static_forbidden()
        for blocked in self.BLOCKED_STATIC:
            if rel == blocked or rel.startswith(blocked + "/"):
                return self._static_forbidden()
        if os.path.exists(base):
            return base
        fallback = self._assets_fallback(path)
        return fallback or base

    def list_directory(self, path: str):
        self.send_error(404, "Not Found")
        return None

    def do_HEAD(self):
        if not self._host_ok():
            return
        super().do_HEAD()

    def do_GET(self):
        if not self._host_ok():
            return
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html"):
            self.send_response(302)
            self.send_header("Location", "/" + ENTRY)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        super().do_GET()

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
        raise SystemExit("找不到 app/" + ENTRY)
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

    1. ``SEERPEAK_ASSETS_DIR`` 环境变量（想指到任意 assets 目录就用它）
    2. 程序目录下的 ``assets/``（开发模式 = 工程根 ``assets/``；打包后 = exe 旁 ``assets/``，
       ``assets/seerapi`` 就在这一层下面）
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

    def handle_error(self, request, client_address):
        """客户端中途断开（WebView 取消图片请求 / 关窗口）不算错误，别刷一屏堆栈。"""
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, BrokenPipeError, ConnectionAbortedError)):
            return
        super().handle_error(request, client_address)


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
    """体系文件夹：与 HTML 版 seerdata/systems/ 同一套结构，一个体系一个 .json。

    打包后默认用 exe 旁边的 systems/：用户能直接打开、复制、备份，也能把别人给的
    .json 拖进去。只有那里写不进去（装进 Program Files 之类只读位置）才退回
    %LOCALAPPDATA%/SeerPeak/systems。开发模式直接用项目的 seerdata/systems/，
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
        base / "seerdata" / "systems"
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


_STATE_DIR: Path | None = None


def state_dir() -> Path:
    """页面状态目录（阵容、界面偏好等），优先放在程序文件夹里。

    开发模式 = 项目 seerdata/state/，与浏览器版同一份；
    打包后 = exe 旁边的 state/，用户能直接看到、复制、备份。
    程序目录不可写（例如装进 Program Files）才退回 %LOCALAPPDATA%/SeerPeak/state。
    """
    global _STATE_DIR
    if _STATE_DIR is not None:
        return _STATE_DIR

    override = os.environ.get("SEERPEAK_STATE_DIR", "").strip()
    if override:
        cand = Path(override)
        cand.mkdir(parents=True, exist_ok=True)
        _STATE_DIR = cand
        return cand

    base = program_dir()
    primary = (base / "state") if getattr(sys, "frozen", False) else (
        base / "seerdata" / "state"
    )
    for cand in (primary, data_dir() / "state"):
        try:
            cand.mkdir(parents=True, exist_ok=True)
            probe = cand / ".write-test"
            probe.write_text("", encoding="utf-8")
            probe.unlink()
        except OSError:
            continue
        _STATE_DIR = cand
        return cand
    raise SystemExit(f"状态文件夹不可写：{primary}")


def state_mode() -> str:
    if os.environ.get("SEERPEAK_STATE_DIR", "").strip():
        return "override"
    if getattr(sys, "frozen", False):
        return "program" if state_dir() == program_dir() / "state" else "fallback"
    return "project"


def official_peak_module():
    """加载 scripts/official_peak.py（开发模式手动补 sys.path，打包时由 PyInstaller 静态分析带入）。"""
    try:
        import official_peak
        return official_peak
    except ImportError:
        scripts = Path(__file__).resolve().parent.parent.parent / "scripts"
        if str(scripts) not in sys.path:
            sys.path.insert(0, str(scripts))
        import official_peak
        return official_peak


def peak_cache_dir() -> Path:
    return data_dir() / "cache" / "official_peak"


def safe_state_name(name) -> str:
    """状态文件名只允许 ASCII 字母数字、下划线和短横，避免目录穿越。"""
    s = str(name or "").strip()
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("._-")
    if s.lower().endswith(".json"):
        s = s[:-5].strip("._-")
    if not s:
        s = "state"
    return s[:80] + ".json"


EDIT_FIELD_RE = re.compile(r"^[a-z][a-z0-9_]{0,40}$")
EDIT_KEY_RE = re.compile(r"^[0-9]+$")
# 与 edits_store.py / LocalServer.java 同一套字段兜底（editor_schema.json 去掉只读 system_keys）。
DEFAULT_EDIT_FIELDS = (
    "rating", "note", "roles", "classes",
    "soul_mark", "portrait", "skills", "key_skills", "stat_marks",
)
# 与网页版 edits_store 同口径的逐文件缓存：桌面版启动读 1450 个小 JSON
# 也要 1 秒左右，缓存后只 stat 未变化的文件。
_EDITS_CACHE: dict[tuple[str, str], tuple[int, int, object]] = {}
_EDITS_LOCK = threading.Lock()


def edits_root() -> Path:
    return state_dir() / "edits"


def allowed_edit_fields() -> list[str]:
    """唯一字段白名单：editor_schema.json（排除 system_keys），缺失时用 9 字段兜底。"""
    candidates = []
    env_schema = os.environ.get("SEERPEAK_EDITOR_SCHEMA")
    if env_schema:
        candidates.append(Path(env_schema))
    try:
        candidates.append(app_root() / "seerdata" / "catalog" / "editor_schema.json")
    except Exception:
        pass
    for schema_path in candidates:
        try:
            doc = json.loads(schema_path.read_text(encoding="utf-8"))
            keys = [str(f.get("key") or "") for f in (doc.get("fields") or []) if isinstance(f, dict)]
            keys = [k for k in keys if EDIT_FIELD_RE.match(k) and k != "system_keys"]
            if keys:
                return keys
        except (OSError, ValueError, AttributeError):
            continue
    return list(DEFAULT_EDIT_FIELDS)


def read_edits_doc() -> dict:
    """把 edits/<字段>/<id>.json 聚合成页面读的一份快照（与 edits_store.read_doc 同契约）。

    按文件 mtime/size 缓存：只 stat 未变化的文件；白名单外字段目录、null 值、
    空 skills 数组一律不当作覆盖层返回。
    """
    merged: dict[str, dict] = {}
    root = edits_root()
    if not root.is_dir():
        return {"schema_version": "1.0", "edits": []}
    allowed = set(allowed_edit_fields())
    seen: set[tuple[str, str]] = set()
    with _EDITS_LOCK:
        try:
            field_dirs = list(os.scandir(root))
        except OSError:
            return {"schema_version": "1.0", "edits": []}
        for field_dir in field_dirs:
            if not field_dir.is_dir() or field_dir.name not in allowed:
                continue
            field = field_dir.name
            try:
                entries = list(os.scandir(field_dir.path))
            except OSError:
                continue
            for entry in entries:
                if not entry.name.endswith(".json"):
                    continue
                raw_key = entry.name[:-5].strip()
                if not EDIT_KEY_RE.match(raw_key):
                    continue
                key = str(int(raw_key))
                try:
                    st = entry.stat()
                except OSError:
                    continue
                sig = (st.st_mtime_ns, st.st_size)
                ck = (field, key)
                seen.add(ck)
                cached = _EDITS_CACHE.get(ck)
                if cached and cached[0] == sig[0] and cached[1] == sig[1]:
                    val = cached[2]
                else:
                    try:
                        item = json.loads(Path(entry.path).read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        _EDITS_CACHE[ck] = (sig[0], sig[1], None)
                        continue
                    if not isinstance(item, dict):
                        _EDITS_CACHE[ck] = (sig[0], sig[1], None)
                        continue
                    if field in item:
                        val = item[field]
                    elif "value" in item:
                        val = item["value"]
                    else:
                        val = None
                    _EDITS_CACHE[ck] = (sig[0], sig[1], val)
                if val is not None and not (field == "skills" and isinstance(val, list) and not val):
                    merged.setdefault(key, {})[field] = val
        for ck in [k for k in _EDITS_CACHE if k not in seen]:
            _EDITS_CACHE.pop(ck, None)
    rows = []
    for key in sorted(merged, key=lambda x: int(x)):
        row = {"key": key, "id": int(key)}
        row.update(merged[key])
        rows.append(row)
    return {"schema_version": "1.0", "edits": rows}


def write_edits_doc(obj: dict) -> dict:
    """同步字段文件（与 edits_store.write_all 同契约）；只写变化项。

    只接受白名单字段（非法/system_keys 静默跳过）；null 与空 skills 允许写入作为清空墓碑，
    读取时忽略。只有 replace=true 才清理白名单目录内未提交的数字 id 文件，不动陌生字段目录。
    """
    allowed = set(allowed_edit_fields())
    raw_edits = obj.get("edits")
    if isinstance(raw_edits, dict):
        iterable = []
        for k, vals in raw_edits.items():
            row = {"key": k}
            if isinstance(vals, dict):
                row.update(vals)
            iterable.append(row)
    elif isinstance(raw_edits, list):
        iterable = raw_edits
    else:
        iterable = []
    desired: dict[tuple[str, str], object] = {}
    for row in iterable:
        if not isinstance(row, dict):
            continue
        raw_key = row.get("key") if row.get("key") is not None else row.get("id")
        key = str(raw_key).strip() if raw_key is not None and not isinstance(raw_key, bool) else ""
        if not EDIT_KEY_RE.match(key):
            continue
        key = str(int(key))
        for field, val in row.items():
            if field in ("key", "id") or field not in allowed:
                continue
            desired[(str(field), key)] = val
    root = edits_root()
    written = removed = 0
    for (field, key), val in desired.items():
        path = root / field / (key + ".json")
        old = object()
        if path.is_file():
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
                old = doc.get(field, doc.get("value")) if isinstance(doc, dict) else object()
            except (OSError, json.JSONDecodeError):
                old = object()
        if old == val:
            continue
        write_atomic(path, json.dumps({"id": int(key), field: val}, ensure_ascii=False, indent=2) + "\n")
        written += 1
    if root.is_dir() and obj.get("replace") is True:
        for field in sorted(allowed):
            field_dir = root / field
            if not field_dir.is_dir():
                continue
            for path in field_dir.glob("*.json"):
                stem = path.stem
                if EDIT_KEY_RE.match(stem) and (field, str(int(stem))) not in desired:
                    try:
                        path.unlink()
                        removed += 1
                    except OSError:
                        pass
    return {"written": written, "removed": removed, "files": len(desired)}


def safe_lineup_name(name) -> str:
    """阵容文件名：允许中文「阵容名.json」，只拦路径穿越/非法字符。"""
    s = str(name or "").strip()
    if not s.lower().endswith(".json"):
        s += ".json"
    return safe_system_name(s)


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
            "state_dir": str(state_dir()),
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

    def read_peak(self):
        """页面启动时直接读巅峰池 JSON：优先读本机刷新后的 state/peak_status.json，
        没有时再读打包自带的 seerdata/catalog/peak_status.json。"""
        candidates = [
            state_dir() / "peak_status.json",
            app_root() / "seerdata" / "catalog" / "peak_status.json",
        ]
        errors = []
        for p in candidates:
            try:
                if not p.is_file():
                    continue
                if p.stat().st_size > 2 * 1024 * 1024:
                    errors.append(f"{p.name} 过大")
                    continue
                text = p.read_text(encoding="utf-8")
                if text.strip():
                    return {"ok": True, "path": str(p), "text": text}
            except (OSError, UnicodeDecodeError) as e:
                errors.append(f"{p}: {e}")
        return {"ok": False, "error": "读不了 peak_status.json：" + ("；".join(errors) or "文件不存在"),
                "path": str(candidates[0])}

    def refresh_peak(self):
        """从官方 Unity CDN 下载并解析当前巅峰池，返回原始池数据 JSON 给页面整形保存。"""
        try:
            mod = official_peak_module()
            doc = mod.fetch_official_peak(cache_dir=peak_cache_dir())
            return {"ok": True, **doc}
        except Exception as e:  # noqa: BLE001 - 页面按 {ok:false,error} 提示
            return {"ok": False, "error": str(e) or type(e).__name__}

    # ---- 页面状态文件（阵容等，不放浏览器 localStorage）

    def read_state(self, name=""):
        """读 seerdata/state/ 或程序旁 state/ 下的状态 JSON。"""
        if str(name or "").strip() == "edits":
            try:
                doc = read_edits_doc()
                return {"ok": True, "exists": bool(doc.get("edits")),
                        "path": str(edits_root()),
                        "text": json.dumps(doc, ensure_ascii=False) if doc.get("edits") else ""}
            except OSError as e:
                return {"ok": False, "error": f"读不了编辑目录：{e}", "path": str(edits_root())}
        p = state_dir() / safe_state_name(name)
        try:
            if not p.is_file():
                return {"ok": True, "exists": False, "path": str(p), "text": ""}
            if p.stat().st_size > MAX_STATE_BYTES:
                return {"ok": False, "error": "状态文件超过 8 MB", "path": str(p)}
            return {"ok": True, "exists": True, "path": str(p),
                    "text": p.read_text(encoding="utf-8-sig")}
        except (OSError, UnicodeDecodeError) as e:
            return {"ok": False, "error": f"读不了状态文件：{e}", "path": str(p)}

    def save_state(self, name="", text=""):
        """原子写页面状态文件；只接受 JSON 对象，避免把坏内容落盘。"""
        if not isinstance(text, str) or not text.strip():
            return {"ok": False, "error": "状态内容是空的"}
        if len(text.encode("utf-8")) > MAX_STATE_BYTES:
            return {"ok": False, "error": "状态文件超过 8 MB，没有写入"}
        try:
            obj = json.loads(text)
        except json.JSONDecodeError as e:
            return {"ok": False, "error": f"不是合法 JSON：{e}"}
        if not isinstance(obj, dict):
            return {"ok": False, "error": "状态文件顶层必须是对象"}
        if str(name or "").strip() == "edits":
            try:
                with self._lock:
                    result = write_edits_doc(obj)
                return {"ok": True, "path": str(edits_root()), **result}
            except OSError as e:
                return {"ok": False, "error": f"写入编辑目录失败：{e}", "path": str(edits_root())}
        target = state_dir() / safe_state_name(name)
        try:
            with self._lock:
                write_atomic(target, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")
        except OSError as e:
            return {"ok": False, "error": f"写入失败：{e}", "path": str(target)}
        return {"ok": True, "name": target.name, "path": str(target)}

    # ---- 阵容：一个阵容一个文件（与网页版 seerdata/lineups/ 同一套结构）

    def lineup_dir(self) -> Path:
        """阵容文件夹：state 目录的兄弟目录 lineups/，一个阵容一个 <阵容名>.json。

        开发模式 = 项目 seerdata/lineups/；打包后 = exe 旁边 lineups/。
        """
        d = state_dir().parent / "lineups"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def list_lineups(self):
        """返回全部阵容文件 + _index.json 的顺序与选中项。"""
        d = self.lineup_dir()
        teams = []
        duplicates = []
        seen_ids = set()
        try:
            entries = sorted(d.glob("*.json"))
        except OSError as e:
            return {"ok": False, "error": f"读不了阵容文件夹：{e}", "dir": str(d)}
        for p in entries:
            if p.name.lower() == "_index.json":
                continue
            try:
                obj = json.loads(p.read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                continue
            if not isinstance(obj, dict) or not obj.get("id"):
                continue
            tid = str(obj.get("id"))
            row = {
                "id": tid,
                "file": p.name,
                "name": str(obj.get("name") or p.stem),
                "slots": obj.get("slots") if isinstance(obj.get("slots"), list) else [],
                "bench": obj.get("bench") if isinstance(obj.get("bench"), list) else [],
                "updated_at": str(obj.get("updated_at") or ""),
            }
            teams.append(row)
            if tid in seen_ids:
                duplicates.append(p.name)
            seen_ids.add(tid)
        index = {}
        ip = d / "_index.json"
        if ip.is_file():
            try:
                doc = json.loads(ip.read_text(encoding="utf-8-sig"))
                if isinstance(doc, dict):
                    index = {"order": [str(x) for x in (doc.get("order") or [])],
                             "selected": str(doc.get("selected") or "")}
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                pass
        return {"ok": True, "dir": str(d), "teams": teams, "index": index,
                "duplicates": duplicates}

    def save_lineup(self, lineup_id="", text=""):
        """写单个阵容文件；lineup_id 是文件名（通常是阵容名）。"""
        return self._save_lineup_doc(str(lineup_id), text)

    def save_lineups_index(self, text=""):
        """写 _index.json（顺序与选中项）。"""
        return self._save_lineup_doc("_index.json", text)

    def _save_lineup_doc(self, name: str, text: str):
        if not isinstance(text, str) or not text.strip():
            return {"ok": False, "error": "阵容内容是空的"}
        if len(text.encode("utf-8")) > MAX_STATE_BYTES:
            return {"ok": False, "error": "阵容文件超过 8 MB，没有写入"}
        try:
            obj = json.loads(text)
        except json.JSONDecodeError as e:
            return {"ok": False, "error": f"不是合法 JSON：{e}"}
        if not isinstance(obj, dict):
            return {"ok": False, "error": "阵容文件顶层必须是对象"}
        safe = safe_lineup_name(name)
        target = self.lineup_dir() / safe
        try:
            with self._lock:
                write_atomic(target, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")
        except OSError as e:
            return {"ok": False, "error": f"写入失败：{e}", "path": str(target)}
        return {"ok": True, "name": target.name, "path": str(target)}

    def delete_lineup(self, lineup_id=""):
        """删除一个阵容文件（lineup_id 是文件名，通常是阵容名）。"""
        safe = safe_lineup_name(lineup_id)
        target = self.lineup_dir() / safe
        try:
            if target.is_file():
                target.unlink()
        except OSError as e:
            return {"ok": False, "error": f"删除失败：{e}", "path": str(target)}
        return {"ok": True, "deleted": True, "path": str(target)}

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
    def export_zip(self, name="", b64=""):
        """把页面生成的 ZIP（base64）另存为 .zip：单只精灵自定义信息导出。"""
        import base64 as _b64
        if not isinstance(b64, str) or not b64.strip():
            return {"ok": False, "error": "导出内容是空的"}
        try:
            raw = _b64.b64decode(b64, validate=True)
        except Exception as e:
            return {"ok": False, "error": f"导出内容解码失败：{e}"}
        if len(raw) < 4 or raw[:2] != b"PK":
            return {"ok": False, "error": "导出内容不是 ZIP 文件"}
        if not dialogs.available():
            return {"ok": False, "error": "当前系统不支持文件对话框"}
        fname = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", str(name or "").strip()).strip().strip(".") or "导出"
        if fname.upper() in _WIN_RESERVED:
            fname = "_" + fname
        if not fname.lower().endswith(".zip"):
            fname += ".zip"
        export_dir = state_dir().parent / "exports"
        export_dir.mkdir(parents=True, exist_ok=True)
        target = dialogs.pick_save_file(
            "导出本精灵自定义信息", str(export_dir), fname,
            (("ZIP 压缩包 (*.zip)", "*.zip"), ("所有文件 (*.*)", "*.*")),
        )
        if not target:
            return {"ok": False, "canceled": True}
        try:
            target_path = Path(target)
            target_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = target_path.with_name(target_path.name + ".tmp")
            tmp.write_bytes(raw)
            os.replace(tmp, target_path)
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

    def lineup_export_dir(self) -> Path:
        """阵容导出目录：单独放，绝不和正在使用的 lineups/ 混在一起。

        导出的文件内容仍带原阵容 id；若直接放进 lineups/，会和同 id 的现有文件
        抢同一个文件名，加载时还会出现两个文件同一 id。导出只作为「传输件」。
        """
        d = state_dir().parent / "exports" / "lineups"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @_dialog_guard
    def export_lineup(self, name="", text=""):
        """把一个阵容导出成单个 .json（跨电脑直接传这个文件）。"""
        if not isinstance(text, str) or not text.strip():
            return {"ok": False, "error": "阵容内容是空的"}
        try:
            obj = json.loads(text)
        except json.JSONDecodeError as e:
            return {"ok": False, "error": f"不是合法 JSON：{e}"}
        if not isinstance(obj, dict) or not isinstance(obj.get("slots"), list):
            return {"ok": False, "error": "不是阵容文件（缺 slots）"}
        if not dialogs.available():
            return {"ok": False, "error": "当前系统不支持文件对话框"}
        fname = safe_system_name(name)
        target = dialogs.pick_save_file(
            "导出阵容文件", str(self.lineup_export_dir()), fname,
            (("阵容文件 (*.json)", "*.json"), ("所有文件 (*.*)", "*.*")),
        )
        if not target:
            return {"ok": False, "canceled": True}
        target_path = Path(target).resolve()
        if target_path.parent == self.lineup_dir().resolve():
            return {"ok": False,
                    "error": "不能导出到正在使用的 lineups/ 目录：同名文件会覆盖现有阵容。"
                             "请导出到 exports/lineups/，需要时再复制到目标电脑。"}
        try:
            write_atomic(target_path, text)
        except OSError as e:
            return {"ok": False, "error": f"写入失败：{e}"}
        return {"ok": True, "path": str(target_path)}

    @_dialog_guard
    def import_lineup(self):
        """选一个阵容 .json 读成文本，由页面决定落成哪一套。"""
        if not dialogs.available():
            return {"ok": False, "error": "当前系统不支持文件对话框"}
        picked = dialogs.pick_open_files(
            "导入阵容文件", str(self.lineup_dir()), False,
            (("阵容文件 (*.json)", "*.json"), ("所有文件 (*.*)", "*.*")),
        )
        if not picked:
            return {"ok": True, "canceled": True}
        p = Path(picked[0])
        try:
            text = p.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as e:
            return {"ok": False, "error": f"读不了文件：{e}"}
        return {"ok": True, "file": {"name": p.name, "text": text}}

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


UNBLOCK_HINT = (
    "如果这个文件夹是从网上下载后解压的（每个文件都带「下载标记」），请任选其一：\n"
    "  · 右键文件夹 → 属性 → 勾选「解除锁定」→ 确定\n"
    "  · 在终端里执行：Get-ChildItem -Path . -Recurse | Unblock-File\n"
    "  · 把文件夹移到「文档」等本地目录再试（桌面/下载目录有时会被安全策略拦）"
)


def _fatal(msg: str) -> None:
    """窗口起不来时弹个能看懂的框。

    打包后是 GUI 程序、没有控制台，用户双击只会看到「什么都没发生」；
    2026-12-06 的事故就是从网盘解压后静默失败，排查全靠猜。
    """
    print(msg)
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, msg, APP_NAME, 0x10)  # MB_ICONERROR
        except Exception:
            pass


def prepare_dotnet() -> str:
    """让 pythonnet 能加载 Python.Runtime.dll，返回 "netfx" 或 "fail(...)"。

    只做两件事：写 exe.config（允许加载带下载标记的程序集）＋ 解除关键 DLL 的下载标记。
    试过用 .NET Core 兜底：coreclr 不受下载标记影响，但 pywebview 的 edgechromium /
    winforms 后端在 .NET Core 下会抛
    「Failed to create Python type for Microsoft.Web.WebView2.WinForms.WebView2」，
    只剩 mshtml（IE 内核）能用 —— 页面是现代 JS，落到 IE 上等于坏掉，所以不做自动切换。
    """
    import pythonnet

    ensure_exe_config()
    unblock_critical()
    try:
        pythonnet.load()
        return "netfx"
    except Exception as exc:
        return f"fail({type(exc).__name__}: {exc})"


def _selftest(fixup: bool = True) -> int:
    """不启动窗口，把 .NET / pythonnet / pywebview 后端逐项试一遍并打印结果。

    Windows 上 pywebview 的两个后端（edgechromium / winforms）都靠 pythonnet 加载
    Python.Runtime.dll；打包后一旦解析不了，窗口起不来，只抛一句
    「Failed to resolve Python.Runtime.Loader.Initialize」，看不出是运行时、依赖还是路径问题。
    这个开关把每一步单独跑一遍，方便定位（也用来验证打包产物）。

    ``fixup=False``（``--no-fixup``）时**不**写 exe.config、不解除下载标记，
    用来复现「刚解压、还带着下载标记」时的原始故障。
    """
    import traceback

    print("frozen:", getattr(sys, "frozen", False), "| exe:", sys.executable)
    print("cwd:", os.getcwd())
    print("PYTHONNET_*:", {k: v for k, v in os.environ.items() if k.startswith("PYTHONNET")})
    if fixup:
        print("exe.config:", ensure_exe_config())
        print("解除下载标记:", unblock_critical() or "（无）")
    else:
        print("exe.config / 下载标记：按原样检查（--no-fixup）")
    if fixup:
        print("运行时:", prepare_dotnet())
    base = _meipass()
    dll = (base / "pythonnet" / "runtime" / "Python.Runtime.dll") if base else None
    if dll is None:
        import pythonnet
        dll = Path(pythonnet.__file__).resolve().parent / "runtime" / "Python.Runtime.dll"
    print("dll:", dll, "| exists:", dll.is_file(),
          "| size:", dll.stat().st_size if dll.is_file() else 0,
          "| 带下载标记:", has_zone_identifier(dll) if dll.is_file() else "-")

    try:
        import clr_loader
    except Exception as exc:
        print("clr_loader 不可用：", type(exc).__name__, exc)
        return 1

    try:
        print("find_dotnet_root:", clr_loader.find_dotnet_root())
    except Exception:
        traceback.print_exc()
    specs = []
    try:
        specs = list(clr_loader.find_runtimes())
        print("coreclr runtimes:", [str(getattr(s, "runtime_config", s)) for s in specs][:5])
    except Exception:
        traceback.print_exc()

    def try_runtime(label, make):
        try:
            rt = make()
            asm = rt.get_assembly(str(dll))
            fn = asm.get_function("Python.Runtime.Loader.Initialize")
            print(f"[{label}] resolve OK ->", fn)
            return True
        except Exception as exc:
            print(f"[{label}] FAIL -> {type(exc).__name__}: {exc}")
            traceback.print_exc()
            return False

    try_runtime("netfx", lambda: clr_loader.get_netfx())
    if specs:
        try_runtime("coreclr", lambda: clr_loader.get_coreclr(runtime_spec=specs[0]))

    for gui in ("edgechromium", "winforms", "mshtml"):
        try:
            __import__("webview.platforms." + gui)
            print("backend import OK:", gui)
        except Exception as exc:
            print("backend import FAIL:", gui, "->", type(exc).__name__, exc)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=0, help="固定端口；0 = 默认固定端口，冲突就近顺延")
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--check", action="store_true", help="只自检路径与端口，不启动窗口")
    ap.add_argument("--selftest", action="store_true",
                    help="只自检 .NET / pythonnet / pywebview 后端，不启动窗口")
    ap.add_argument("--no-fixup", action="store_true",
                    help="配合 --selftest：不写 exe.config、不解除下载标记，复现原始故障")
    args = ap.parse_args()

    root = app_root()
    entry = root / ENTRY
    if not entry.is_file():
        raise SystemExit(f"缺少入口文件：{entry}")

    if args.selftest:
        return _selftest(fixup=not args.no_fixup)

    httpd, port, pinned = choose_port(root, args.port or None)
    if args.check:
        httpd.server_close()
        dirs = assets_dirs()
        print(f"app_root={root}\nentry={entry}\nport={port}\n"
              f"origin_stable={'yes' if pinned else 'no'}\n"
              f"systems_dir={systems_dir()}\nsystems_mode={systems_mode()}\n"
              f"state_dir={state_dir()}\nstate_mode={state_mode()}\n"
              f"file_dialogs={'yes' if dialogs.available() else 'no'}\n"
              f"assets_dirs={'; '.join(str(p) for p in dirs) if dirs else '(none, images fall back to CDN)'}")
        return 0
    if not pinned:
        print("[warn] 固定端口全部被占用，已退回随机端口：本次会话的本机编辑不会出现在下次启动。")

    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/{ENTRY}"

    # 必须在导入 webview（→ pythonnet → .NET）之前做：写 exe.config、解除关键 DLL 的下载标记。
    # 否则从网盘/聊天工具下载解压的包会卡在
    # 「Failed to resolve Python.Runtime.Loader.Initialize」，窗口根本起不来（2026-12-06 实际事故）。
    runtime = prepare_dotnet()
    if runtime.startswith("fail") or runtime.endswith("-fail"):
        _fatal("加载 .NET 运行时失败，窗口起不来。\n\n%s\n\n详细信息：%s" % (UNBLOCK_HINT, runtime))
        return 1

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
    except Exception as exc:
        _fatal("窗口启动失败：%s\n\n%s" % (exc, UNBLOCK_HINT))
        return 1
    finally:
        httpd.shutdown()
        window.destroy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
