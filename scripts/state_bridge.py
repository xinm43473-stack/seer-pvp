# -*- coding: utf-8 -*-
"""本地页面 + 固定状态文件服务（电脑端网页版与手机端预览共用）。

单工程目录下启动本服务后：
- 电脑端页面：http://127.0.0.1:8765/seerdata/spirit_synergy_view.html
- 手机端预览：http://127.0.0.1:8765/index.html（与电脑端读写同一份 seerdata/）
- 页面写状态走 /api/state/*，固定落到 seerdata/state/
- 页面写体系走 /api/system/*，固定落到 seerdata/systems/
- 页面读写阵容走 /api/lineups、/api/lineup/*，固定落到 seerdata/lineups/（一个阵容一个文件）
- 页面刷新巅峰池走 /api/peak-refresh，调 scripts/weekly_peak_update.py --force
- 手机端预览请求更新数据走 /api/rebuild，调 tools/build_data.py 重新导出 assets/data/

只监听 127.0.0.1，不做外网访问；状态文件名限制在 state/ 下，体系文件名限制在 systems/ 下。
用法：python scripts/state_bridge.py [--port 8765] [--no-open]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import urllib.parse
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import edits_store
import media_cache
import state_merge
from site_config import (BRIDGE_HOST, BRIDGE_PORT_FIRST, LOOPBACK_HOSTS,
                         SPIRIT_ID_MAX, SPIRIT_ID_MIN, is_loopback_origin)

ROOT = Path(__file__).resolve().parents[1]
# 单工程目录：图片素材唯一真源就是 ROOT/assets（电脑端 `/assets/...` 与手机端同一份文件）
SHARED_ASSETS = ROOT / "assets"
STATE_DIR = ROOT / "seerdata" / "state"
SYSTEM_DIR = ROOT / "seerdata" / "systems"
LINEUP_DIR = ROOT / "seerdata" / "lineups"
ENTRY = "seerdata/spirit_synergy_view.html"
ENTRY_PATH = ROOT / ENTRY
MOBILE_ENTRY = "index.html"
MOBILE_ENTRY_PATH = ROOT / MOBILE_ENTRY
BUILD_DATA_SCRIPT = ROOT / "tools" / "build_data.py"
PEAK_UPDATE_SCRIPT = ROOT / "scripts" / "weekly_peak_update.py"
PEAK_STATUS = ROOT / "seerdata" / "catalog" / "peak_status.json"
PEAK_UPDATE_LOCK = threading.Lock()
REBUILD_LOCK = threading.Lock()
SPIRIT_UPDATE_LOCK = threading.Lock()
WAREHOUSE_LOCK = threading.Lock()
OFFICIAL_CACHE_DIR = ROOT / "dist" / "cache" / "official_peak"
MEDIA_CACHE_DIR = ROOT / "dist" / "cache" / "media"
SPIRIT_UPDATES_NAME = "spirit_updates.json"
SPIRIT_UPDATES_MERGE_LOCK = threading.Lock()
_BUILD_CACHE_LOCK = threading.Lock()
_BUILD_CACHE: dict[str, object] = {}


def _entry_fingerprint(path: Path) -> str:
    """读取文件头尾各 64KB 做短哈希，作为缓存键的内容指纹（A16）。

    局限：若改动只发生在文件中段、且 mtime/size/ctime 与头尾字节都不变，缓存不会失效
    （复制工具保留时间戳 + 同尺寸改写的极端场景）。本机单用户单页，rebuild 必改 mtime 与
    头尾字节，该风险可接受；如需绝对正确，可去掉缓存每次流式读 marker（实测全量 25MB 约 70–90ms）。
    """
    size = path.stat().st_size
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read(65536))
        if size > 131072:
            f.seek(max(0, size - 65536))
            h.update(f.read(65536))
    return h.hexdigest()


def current_build_id() -> int:
    """读磁盘页面里的 build_id；缓存键含 mtime/size/ctime 与头尾内容指纹，加锁保护并发。

    测速（真实 ENTRY 约 25.4MB，marker 在 75.8% 处）：整文件读 ~92ms、流式读到 marker ~74ms，
    均高于 ~30ms 阈值，故保留缓存；多线程下用 _BUILD_CACHE_LOCK 串行化缓存读写。
    """
    try:
        st = ENTRY_PATH.stat()
        fp = _entry_fingerprint(ENTRY_PATH)
    except OSError:
        return 0
    key = (st.st_mtime_ns, st.st_size, st.st_ctime_ns, fp)
    with _BUILD_CACHE_LOCK:
        if _BUILD_CACHE.get("key") == key:
            return int(_BUILD_CACHE.get("id") or 0)
    try:
        text = ENTRY_PATH.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return 0
    found = re.search(r'"build_id"\s*:\s*(\d{6,})', text)
    build_id = int(found.group(1)) if found else 0
    with _BUILD_CACHE_LOCK:
        _BUILD_CACHE.update(key=key, id=build_id)
    return build_id


def systems_items():
    """seerdata/systems 的实际文件清单，供页面判断“已在磁盘上”的体系。"""
    items = []
    if not SYSTEM_DIR.is_dir():
        return items
    for p in sorted(SYSTEM_DIR.glob("*.json")):
        if p.name.lower() == "index.json":
            continue
        key = title = ""
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
            sys = obj.get("system") if isinstance(obj.get("system"), dict) else obj
            key = str(sys.get("key") or "")
            title = str(sys.get("name") or key)
        except Exception:
            pass
        items.append({"name": p.name, "key": key, "title": title})
    return items
HOST = BRIDGE_HOST
DEFAULT_PORT = BRIDGE_PORT_FIRST
SERVICE_VERSION = 3
# ping features：与 Android LocalServer.java 共有 8 项必须集合相等（契约#2，两端同步，改动本词表时 Java 侧对齐）；
# `rebuild` 仅桌面预览桥能力位：Java /api/rebuild 恒返回 400，不声明该能力位；契约为 set(Python) == set(Java) | {"rebuild"}。
FEATURES = {
    "peak-refresh", "peak-refresh-json", "systems-scan",
    "lineups", "official-spirits", "warehouse-import",
    "warehouse-clear", "asset-cache", "rebuild",
}
MAX_BODY = 8 * 1024 * 1024
# Origin 拒绝统一文案（与 Android LocalServer.java 全部方法 403 同口径；Host 拒绝仍是 Forbidden Host）。
ERR_ORIGIN = "禁止跨站访问"
# POST-only 端点被非 POST 访问时的统一文案（契约#2，与 Java 对齐）。
ERR_METHOD_POST = "请使用 POST"
# 旧标签页守卫 409 文案（与 Java isStalePage 两端逐字一致）。
ERR_STALE = "页面是旧构建（磁盘页面已更新），请先刷新页面再改"
# 只接受 POST 的端点：GET/HEAD 访问时在静态回落前统一回 405（Java 同口径）。
# 注：`peak-refresh-json` 只是 ping feature 位，两端均无独立路由，故不列入。
POST_ONLY_ENDPOINTS = frozenset({
    "/api/warehouse-clear", "/api/warehouse/import", "/api/peak-refresh",
    "/api/official-spirits", "/api/asset-cache", "/api/rebuild",
})
STATE_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}\.json$")
_NUMERIC_BUILD_ID = re.compile(r"^[0-9]+$")
# Windows 保留设备名（去扩展名后大小写不敏感），与 LocalServer.safeName 同一口径
RESERVED_DEVICE_NAMES = ({"CON", "PRN", "AUX", "NUL"}
                         | {f"COM{i}" for i in range(1, 10)}
                         | {f"LPT{i}" for i in range(1, 10)})
# Windows 文件名非法字符（斜杠/反斜杠已在下方单独拦截）
WINDOWS_ILLEGAL_CHARS = set(':*?"<>|')


def _pop_page_stamp(obj: dict) -> tuple[object, object]:
    """取走页面带来的构建号与 mtime，后续落盘只保留业务字段。"""
    return obj.pop("__build_id", None), obj.pop("__page_mtime", None)


def _page_is_stale(build_id: object, stamp: object) -> bool:
    """旧标签页守卫：优先比对 build_id，老页面没有构建号时退回 mtime。

    与 Android LocalServer.isStalePage 同口径（契约#3/A17）：
    - current_build > 0：bool / float / None / dict / list / 非数字字符串 → 判旧(stale)；
      JSON 整数（非 bool、非浮点）或纯数字字符串 `^[0-9]+$` 才与当前 build_id 比较。
    - current_build == 0（页面未构建/manifest 缺失）：保留既有 mtime 回退逻辑原样不动；
      Java 侧 buildId==0 直接放行（两端差异在此注明）。
    """
    current_build = current_build_id()
    if current_build:
        if isinstance(build_id, bool):
            return True
        if isinstance(build_id, int):
            return build_id != current_build
        if isinstance(build_id, str) and _NUMERIC_BUILD_ID.match(build_id.strip()):
            try:
                return int(build_id) != current_build
            except ValueError:
                return True
        return True
    try:
        current_mtime = ENTRY_PATH.stat().st_mtime
    except OSError:
        current_mtime = 0.0
    return (not isinstance(stamp, (int, float)) or not current_mtime
            or abs(float(stamp) - current_mtime) > 3)


def rel_path(path: Path) -> str:
    """API 里只回项目相对路径，别再泄露本机绝对安装路径。"""
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.name


def host_allowed(raw: str | None) -> bool:
    """只接受回环地址的 Host，挡住 DNS rebinding 的同源读取。"""
    host = (raw or "").strip()
    if not host:
        return False
    try:
        parts = urllib.parse.urlsplit("//" + host)
        parts.port  # 非法端口（如 :abc）在这里抛 ValueError
    except ValueError:
        return False
    if parts.username is not None or parts.password is not None or parts.path:
        return False
    return (parts.hostname or "").lower() in LOOPBACK_HOSTS


def write_atomic(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # 临时文件名带线程后缀：ThreadingHTTPServer 下并发写同名 .tmp 会互相截断
    tmp = path.with_name("%s.%d.tmp" % (path.name, threading.get_ident()))
    try:
        tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def origin_allowed(origin: str | None, write: bool = False) -> bool:
    """本机页面来源一律放行；file://（Origin: null）只允许读。

    写接口必须来自 http://127.0.0.1 / http://localhost 的页面：
    否则任何本机 file:// 页或沙箱 iframe 都能改写 state/ 里的阵容与体系。
    入口先 strip()（A12），与 Java LoopbackPolicy.originAllowed 对齐：
    纯空白、带空格的 "null " 都按空/null 判定。
    """
    origin = (origin or "").strip()
    if is_loopback_origin(origin):
        return True
    if write:
        return False
    return not origin or origin == "null" or origin.startswith("file://")


# 以下 safe_* 均为纯文件名校验函数，不接收 URL 编码串；URL 解码只在 Handler 入口做一次，
# 避免名字里含字面量 %（如「50%25」）被二次解码成空格/别的文件名。
def safe_state_name(name: str) -> str:
    if not name or not STATE_RE.match(name):
        raise ValueError("状态文件名不合法")
    return name


def safe_lineup_name(name: str) -> str:
    """阵容文件名：允许中文的「阵容名.json」，只拦目录穿越和非法字符。"""
    name = name or ""
    if not name.lower().endswith(".json"):
        name += ".json"
    return safe_system_name(name)


def run_peak_refresh(force: bool = True) -> tuple[int, str]:
    """手动刷新巅峰池：抓取 → 整形 → 重建页面。返回 (exit, 日志尾部)。"""
    cmd = [sys.executable, str(PEAK_UPDATE_SCRIPT)]
    if force:
        cmd.append("--force")
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    proc = subprocess.run(cmd, cwd=str(ROOT), env=env, capture_output=True,
                          timeout=1800)
    out = (proc.stdout or b"").decode("utf-8", "replace")
    err = (proc.stderr or b"").decode("utf-8", "replace")
    lines = (out + ("\n" + err if err else "")).strip().splitlines()
    return proc.returncode, "\n".join(lines[-20:])


def lineups_payload() -> dict:
    """seerdata/lineups/ 的真实内容：一个阵容一个文件（文件名 = 阵容名）+ _index.json 顺序与选中项。

    文件名才是阵容文件的身份，所以每个 *.json 都原样返回；不同文件里写了同一个 id 时
    只记进 duplicates 提示，不再丢掉其中一套（否则别人拷进来的同 id 文件会消失）。
    """
    teams = []
    duplicates = []
    seen_ids = set()
    if LINEUP_DIR.is_dir():
        for p in sorted(LINEUP_DIR.glob("*.json")):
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
    ip = LINEUP_DIR / "_index.json"
    if ip.is_file():
        try:
            doc = json.loads(ip.read_text(encoding="utf-8-sig"))
            if isinstance(doc, dict):
                index = {"order": [str(x) for x in (doc.get("order") or [])],
                         "selected": str(doc.get("selected") or "")}
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            pass
    return {"ok": True, "dir": rel_path(LINEUP_DIR), "teams": teams, "index": index,
            "duplicates": duplicates}


def safe_system_name(name: str) -> str:
    # 与 LocalServer.safeName 同一规则：纯校验已解码文件名，拦路径分隔符、控制字符、
    # Windows 非法字符与保留设备名；可省略 .json 后缀，允许省略号，拒绝空名/纯点干文件。
    name = name or ""
    if "/" in name or "\\" in name or any(ord(c) < 32 for c in name):
        raise ValueError("体系文件名不合法")
    if any(c in WINDOWS_ILLEGAL_CHARS for c in name):
        raise ValueError("体系文件名不合法")
    if name != name.rstrip(" ."):
        raise ValueError("体系文件名不合法")
    if not name.lower().endswith(".json"):
        name += ".json"
    if len(name) > 140 or Path(name).name != name or name in (".json", "..json"):
        raise ValueError("体系文件名不合法")
    stem = Path(name).stem
    if stem != stem.rstrip(" .") or stem.upper() in RESERVED_DEVICE_NAMES:
        raise ValueError("体系文件名不合法")
    return name


def allowed_cors_origin(origin: str | None, path: str = "") -> str | None:
    """只回显本机页面来源，别用 ``*`` 把本地项目暴露给任意网站。

    ``file://`` 页面和任意站点里的 ``<iframe sandbox>`` 都以 ``Origin: null`` 发请求，
    所以 null 只对 ``/api/ping`` 放行（它只是 file:// 页面跳到 http 页面的判断依据，
    不带任何仓库数据）。其余读接口一律要求同源：同源请求不带 Origin，本来就不看这里。
    """
    origin = (origin or "").strip()
    if not origin:
        return None
    if is_loopback_origin(origin):
        return origin
    if path == "/api/ping" and (origin == "null" or origin.startswith("file://")):
        return "null"
    return None


class Handler(SimpleHTTPRequestHandler):
    # 只对外服务页面和素材；data/、scripts/、.git/ 一律不暴露（以前 directory=ROOT
    # 会把 .git/config、全部数据文件都挂在 127.0.0.1 上，任何本机页面都能读）。
    # 允许：seerdata/（屏蔽 state|lineups|systems|roles|counters；catalog 为派生词表保留）、assets/、根 index.html、/media/ 缓存。
    ALLOWED_STATIC = ("seerdata", "assets")
    BLOCKED_STATIC = ("seerdata/state", "seerdata/lineups", "seerdata/systems",
                       "seerdata/roles", "seerdata/counters")
    STATIC_FILES = (MOBILE_ENTRY,)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def _host_ok(self) -> bool:
        if host_allowed(self.headers.get("Host")):
            return True
        self.send_error(403, "Forbidden Host")
        return False

    def _static_forbidden(self) -> str:
        return str(ROOT / "__static_forbidden__")

    def translate_path(self, path: str) -> str:
        base = super().translate_path(path)
        try:
            rel = os.path.relpath(base, str(ROOT)).replace("\\", "/")
        except ValueError:
            return self._static_forbidden()
        if rel in self.STATIC_FILES:
            return base
        first = rel.split("/", 1)[0]
        if rel == "media" or rel.startswith("media/"):
            rel_media = rel[len("media/"):] if rel.startswith("media/") else ""
            target_media = media_cache.resolve_media_file(MEDIA_CACHE_DIR, rel_media)
            return target_media or self._static_forbidden()
        if rel in (".", "..") or rel.startswith("../") or first not in self.ALLOWED_STATIC:
            # 指向一个不存在的路径 → 标准 404，不额外泄露仓库结构
            return self._static_forbidden()
        for blocked in self.BLOCKED_STATIC:
            if rel == blocked or rel.startswith(blocked + "/"):
                return self._static_forbidden()
        # 图片等素材统一从共享目录 assets/ 读取（电脑端与手机端同一份文件）
        if first == "assets":
            sub = rel[len("assets/"):] if rel.startswith("assets/") else ""
            if SHARED_ASSETS.is_dir():
                try:
                    root = SHARED_ASSETS.resolve()
                    target = (root / sub).resolve()
                    if target == root or root in target.parents:
                        if target.exists():
                            return str(target)
                except OSError:
                    pass
        return base

    def list_directory(self, path: str):
        # 目录索引会列出 state/ 备份和全部阵容文件名；直接从入口关掉。
        self.send_error(404, "Not Found")
        return None

    def log_message(self, fmt, *args):
        pass

    def end_headers(self):
        path = self.path.split("?", 1)[0].lower()
        # HTML 与手机端构建数据（assets/data/）不缓存：预览里 /api/rebuild 会原地重写
        # core.js 等文件，但 index.html 里的 ?v= 版本串不会跟着变；若浏览器按启发式缓存
        # 旧 core.js，built_at 仍是旧值，页面会反复弹「更新资料」。
        if path.endswith((".html", ".htm")) or path.startswith("/assets/data/"):
            self.send_header("Cache-Control", "no-store")
        allow = allowed_cors_origin(self.headers.get("Origin"), path)
        if allow:
            self.send_header("Access-Control-Allow-Origin", allow)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Private-Network", "true")
        super().end_headers()

    def _json(self, code: int, obj: dict) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if getattr(self, "_head_only", False):
            return  # HEAD：头（含 Content-Length）与 GET 相同，仅不写响应体
        self.wfile.write(body)

    def _origin_ok(self, write: bool = False) -> bool:
        return origin_allowed(self.headers.get("Origin"), write)

    def _reject_origin(self) -> None:
        self._json(403, {"ok": False, "error": ERR_ORIGIN})

    def _read_body(self, allow_empty: bool) -> dict | None:
        """读 JSON body；allow_empty=False 时空 body 抛 ValueError（state 接口原有 400 行为）；
        allow_empty=True 时空 body 返回 None（删除/索引类端点再从 query 回退取 stamp）。"""
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            if allow_empty:
                return None
            raise ValueError("请求体为空")
        if length > MAX_BODY:
            raise ValueError(f"请求体超过 {MAX_BODY // (1024 * 1024)} MB")
        raw = self.rfile.read(length)
        try:
            obj = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"不是合法 JSON：{exc}")
        if not isinstance(obj, dict):
            raise ValueError("顶层必须是 JSON 对象")
        return obj

    def _body(self) -> dict:
        return self._read_body(allow_empty=False)

    def _stamp_for_write(self, body: dict | None) -> tuple[dict | None, object, object]:
        """从 body 顶层取走 `__build_id`/`__page_mtime`（落盘对象不得残留）；body 为空/非 dict 时
        从 query `?__build_id=&__page_mtime=` 回退（契约#1：POST 空体与 DELETE 走 query）。

        返回 (body 或 None, build_id, page_mtime)。body 是 dict 时 stamp 已被 pop；
        body 为 None 时两个 stamp 仅来自 query（query 永不落盘）。
        """
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)

        def _q(name: str) -> object | None:
            vals = query.get(name)
            return vals[0] if vals else None

        if isinstance(body, dict):
            build_id = body.pop("__build_id", None)
            stamp = body.pop("__page_mtime", None)
            if build_id is None:
                build_id = _q("__build_id")
            if stamp is None:
                stamp = _q("__page_mtime")
            return body, build_id, stamp
        return None, _q("__build_id"), _q("__page_mtime")

    def _guard_stale(self, body: dict | None) -> bool:
        """旧页守卫：body/query 取 stamp 后判定；True 表示旧构建，调用方回 409。"""
        _, build_id, stamp = self._stamp_for_write(body)
        return _page_is_stale(build_id, stamp)

    def do_OPTIONS(self):
        if not self._host_ok():
            return
        if not self._origin_ok(write=True):
            self._reject_origin()
            return
        self.send_response(204)
        self.end_headers()

    def do_HEAD(self):
        if not self._host_ok():
            return
        path = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
        if path.startswith("/api/"):
            # 读接口的 HEAD 与 GET 完全同口径（Origin 校验、状态码、CORS/PNA 头、Content-Length），
            # 只由 _json 抑制响应体；不再落到静态文件处理器（那样 HEAD /api/ping 会 404，与 Java 漂移）。
            self._head_only = True
            try:
                self.do_GET()
            finally:
                self._head_only = False
            return
        super().do_HEAD()

    def do_GET(self):
        if not self._host_ok():
            return
        path = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
        if path.startswith("/api/") and not self._origin_ok(write=False):
            # 读接口 Origin 口径与 Android Java 端一致：无 Origin（同源导航/curl）、本机 http、
            # null、file:// 放行；外站网页发来的 Origin 直接 403（不靠“不回 CORS 头”这一层兜底）。
            self._json(403, {"ok": False, "error": ERR_ORIGIN})
            return
        if path in POST_ONLY_ENDPOINTS:
            # A13：POST-only 端点非 POST 访问统一 405（静态回落之前拦截），POST 行为不变。
            self._json(405, {"ok": False, "error": ERR_METHOD_POST})
            return
        if path == "/":
            # 根路径原来会列出整个仓库（directory=ROOT）；现在直接进电脑端页面
            self.send_response(302)
            self.send_header("Location", "/" + ENTRY)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path in ("/m", "/mobile", "/mobile/"):
            # 手机端预览快捷入口（页面资源用相对路径，实际页面固定在根 /index.html）
            self.send_response(302)
            self.send_header("Location", "/" + MOBILE_ENTRY)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path == "/api/ping":
            try:
                mtime = int(ENTRY_PATH.stat().st_mtime)
            except OSError:
                mtime = 0          # 页面还没构建出来时也别把 ping 打成 500
            self._json(200, {"ok": True, "page_mtime": mtime,
                             "build_id": current_build_id(),
                             "version": SERVICE_VERSION,
                             "features": sorted(FEATURES)})
            return
        if path == "/api/systems":
            items = systems_items()
            self._json(200, {"ok": True, "dir": rel_path(SYSTEM_DIR),
                             "count": len(items), "items": items})
            return
        if path.startswith("/api/system-file/"):
            raw = path[len("/api/system-file/"):]
            try:
                name = safe_system_name(raw)
            except ValueError as exc:
                self._json(400, {"ok": False, "error": str(exc)})
                return
            target = SYSTEM_DIR / name
            if not target.is_file():
                self._json(404, {"ok": False, "error": "没有这个体系文件", "file": rel_path(target)})
                return
            try:
                text = target.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                self._json(500, {"ok": False, "error": f"读取失败：{exc}", "file": rel_path(target)})
                return
            self._json(200, {"ok": True, "name": name, "text": text})
            return
        if path == "/api/lineups":
            self._json(200, lineups_payload())
            return
        if path.startswith("/api/lineup/"):
            raw = path[len("/api/lineup/"):]
            try:
                name = safe_lineup_name(raw)
            except ValueError as exc:
                self._json(400, {"ok": False, "error": str(exc)})
                return
            target = LINEUP_DIR / name
            if not target.is_file():
                self._json(404, {"ok": False, "error": "没有这个阵容文件", "file": rel_path(target)})
                return
            try:
                text = target.read_text(encoding="utf-8-sig")
            except (OSError, UnicodeDecodeError) as exc:
                self._json(500, {"ok": False, "error": f"读取失败：{exc}"})
                return
            self._json(200, {"ok": True, "name": name, "text": text})
            return
        if path == "/api/state/edits":
            # 编辑覆盖层按字段目录拆分；这里聚合给页面读，不暴露目录细节。
            self._json(200, edits_store.read_doc())
            return
        if path.startswith("/api/state/"):
            # 页面读唯一真源：state/<name>。只读、限定 state/ 下、不带缓存。
            try:
                name = safe_state_name(path[len("/api/state/"):])
            except ValueError as exc:
                self._json(400, {"ok": False, "error": str(exc)})
                return
            target = STATE_DIR / name
            if not target.is_file():
                self._json(404, {"ok": False, "error": "没有这个状态文件", "file": rel_path(target)})
                return
            try:
                obj = json.loads(target.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._json(500, {"ok": False, "error": f"读取失败：{exc}", "file": rel_path(target)})
                return
            self._json(200, obj if isinstance(obj, dict) else {"ok": True, "data": obj})
            return
        if path.startswith("/api/"):
            # 未匹配的 /api/* 一律 JSON 404（与 Java routeApi 对齐，也避免 HEAD 落入静态处理器写响应体）。
            self._json(404, {"ok": False, "error": "not found"})
            return
        super().do_GET()

    def do_POST(self):
        if not self._host_ok():
            return
        if not self._origin_ok(write=True):
            self._reject_origin()
            return
        path = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
        try:
            if path == "/api/peak-refresh":
                force = True
                json_only = False
                try:
                    body = self._body()
                    force = body.get("force", True) is not False
                    json_only = body.get("json_only") is True
                except ValueError:
                    pass
                if not PEAK_UPDATE_LOCK.acquire(blocking=False):
                    self._json(409, {"ok": False, "error": "巅峰池正在刷新，请稍候"})
                    return
                rebuild_held = False
                try:
                    # 与 /api/rebuild 互斥：两者都读写桌面 HTML/数据包，非阻塞抢 REBUILD_LOCK，
                    # 抢不到就释放 PEAK 锁并 409，避免锁序反转变死锁。
                    if not REBUILD_LOCK.acquire(blocking=False):
                        self._json(409, {"ok": False, "error": "正在更新资料，请稍后再试"})
                        return
                    rebuild_held = True
                    if json_only:
                        # 手机端等只要官方池 JSON 的调用方：直接解析官方配置包返回，不重建桌面 HTML。
                        try:
                            import official_peak
                            doc = official_peak.fetch_official_peak(cache_dir=OFFICIAL_CACHE_DIR)
                            self._json(200, {**doc, "ok": True, "mode": "json"})
                        except Exception as exc:
                            self._json(500, {"ok": False, "error": "官方配置源获取失败：" + (str(exc) or type(exc).__name__)})
                        return
                    try:
                        code, tail = run_peak_refresh(force)
                    except subprocess.TimeoutExpired:
                        self._json(504, {"ok": False, "error": "刷新超时（30 分钟），请看 dist/logs/peak-weekly.log"})
                        return
                    if code != 0:
                        self._json(500, {"ok": False, "error": "刷新失败，日志：\n" + tail})
                        return
                    stamp = ""
                    try:
                        stamp = str(json.loads(PEAK_STATUS.read_text(encoding="utf-8")).get("source_fetched_at") or "")
                    except (OSError, ValueError):
                        pass
                    try:
                        mtime = int(ENTRY_PATH.stat().st_mtime)
                    except OSError:
                        mtime = 0
                    self._json(200, {"ok": True, "updated": ("skip:" not in tail), "stamp": stamp,
                                     "page_mtime": mtime, "log": tail})
                    return
                finally:
                    if rebuild_held:
                        REBUILD_LOCK.release()
                    PEAK_UPDATE_LOCK.release()
            if path == "/api/rebuild":
                # 手机端预览的「更新资料」：用电脑端最新页面 DATA 重新导出 assets/data/。
                # 非阻塞抢 REBUILD_LOCK；与 peak-refresh 互斥：再非阻塞抢 PEAK_UPDATE_LOCK，
                # 抢不到就释放已持有的锁并 409，两把锁都不阻塞等待，避免锁序反转变死锁。
                if not REBUILD_LOCK.acquire(blocking=False):
                    self._json(409, {"ok": False, "error": "正在更新资料，请稍后再试"})
                    return
                peak_held = False
                try:
                    if not PEAK_UPDATE_LOCK.acquire(blocking=False):
                        self._json(409, {"ok": False, "error": "巅峰池正在刷新，请稍候"})
                        return
                    peak_held = True
                    if not BUILD_DATA_SCRIPT.is_file():
                        self._json(500, {"ok": False, "error": "缺少 tools/build_data.py，无法重建数据"})
                        return
                    try:
                        proc = subprocess.run(
                            [sys.executable, str(BUILD_DATA_SCRIPT)],
                            cwd=str(ROOT), capture_output=True, text=True, timeout=180,
                            env=dict(os.environ, PYTHONIOENCODING="utf-8"),
                        )
                    except subprocess.TimeoutExpired:
                        self._json(504, {"ok": False, "error": "重建数据超时（180 秒）"})
                        return
                    except Exception as exc:
                        self._json(500, {"ok": False, "error": str(exc)})
                        return
                    ok = proc.returncode == 0
                    self._json(200 if ok else 500, {
                        "ok": ok,
                        "code": proc.returncode,
                        "output": (proc.stdout or "").strip()[-4000:],
                        "error": "" if ok else (proc.stderr or "")[-4000:],
                    })
                    return
                finally:
                    if peak_held:
                        PEAK_UPDATE_LOCK.release()
                    REBUILD_LOCK.release()
            if path == "/api/asset-cache":
                code, payload = media_cache.cache_asset(MEDIA_CACHE_DIR, self._body())
                self._json(code, payload)
                return
            if path == "/api/official-spirits":
                body = {}
                try:
                    body = self._body()
                except ValueError:
                    pass
                known = body.get("known") if isinstance(body, dict) else None
                try:
                    min_id = int(body.get("min_id", SPIRIT_ID_MIN)) if isinstance(body, dict) else SPIRIT_ID_MIN
                    max_id = int(body.get("max_id", SPIRIT_ID_MAX)) if isinstance(body, dict) else SPIRIT_ID_MAX
                except (TypeError, ValueError):
                    min_id, max_id = SPIRIT_ID_MIN, SPIRIT_ID_MAX
                min_id = max(SPIRIT_ID_MIN, min_id)
                if max_id < min_id:
                    max_id = SPIRIT_ID_MAX
                if not SPIRIT_UPDATE_LOCK.acquire(blocking=False):
                    self._json(409, {"ok": False, "error": "精灵数据正在更新，请稍候"})
                    return
                try:
                    import official_peak
                    doc = official_peak.fetch_official_spirits(
                        known_ids=known if isinstance(known, list) else [],
                        min_id=min_id, max_id=max_id,
                        cache_dir=OFFICIAL_CACHE_DIR,
                    )
                except Exception as exc:
                    self._json(500, {"ok": False, "error": "官方精灵数据更新失败：" + (str(exc) or type(exc).__name__)})
                    return
                finally:
                    SPIRIT_UPDATE_LOCK.release()
                self._json(200, doc)
                return
            if path == "/api/warehouse/import":
                body = {}
                try:
                    body = self._body()
                except ValueError:
                    pass
                if not isinstance(body, dict):
                    body = {}
                account = str(body.get("account") or "").strip()
                password = str(body.get("password") or "")
                if not account or not password:
                    self._json(400, {"ok": False, "error": "请输入米米号和密码"})
                    return
                if len(account) > 32 or len(password) > 128:
                    self._json(400, {"ok": False, "error": "米米号或密码长度无效"})
                    return
                if not WAREHOUSE_LOCK.acquire(blocking=False):
                    self._json(409, {"ok": False, "error": "正在导入仓库，请稍候"})
                    return
                try:
                    import official_warehouse
                    doc = official_warehouse.fetch_warehouse(account, password)
                except ValueError as exc:
                    self._json(400, {"ok": False, "error": str(exc)})
                    return
                except Exception as exc:
                    self._json(502, {"ok": False, "error": "导入仓库失败：" + (str(exc) or type(exc).__name__)})
                    return
                finally:
                    WAREHOUSE_LOCK.release()
                try:
                    write_atomic(STATE_DIR / "warehouse.json", doc)
                except OSError as exc:
                    self._json(500, {"ok": False, "error": "保存仓库数据失败：" + str(exc)})
                    return
                summary = {k: v for k, v in doc.items() if k != "pets"}
                self._json(200, {"ok": True, **summary})
                return
            if path == "/api/warehouse-clear":
                if not WAREHOUSE_LOCK.acquire(blocking=False):
                    self._json(409, {"ok": False, "error": "正在导入仓库，请稍后再试"})
                    return
                cleared = False
                try:
                    target = STATE_DIR / "warehouse.json"
                    if target.is_file():
                        try:
                            target.unlink()
                        except OSError as exc:
                            self._json(500, {"ok": False, "error": "清除仓库数据失败：" + str(exc)})
                            return
                        cleared = True
                finally:
                    WAREHOUSE_LOCK.release()
                self._json(200, {"ok": True, "cleared": cleared})
                return
            if path == "/api/state/edits":
                obj = self._body()
                build_id, stamp = _pop_page_stamp(obj)
                if _page_is_stale(build_id, stamp):
                    self._json(409, {"ok": False, "error": ERR_STALE})
                    return
                result = edits_store.write_all((obj or {}).get("edits") or [],
                                                replace=bool((obj or {}).get("replace")))
                self._json(200, {"ok": True, **result})
                return
            if path.startswith("/api/state/"):
                name = safe_state_name(path[len("/api/state/"):])
                obj = self._body()
                # 旧标签页守卫：页面重建后旧 DATA 一保存就会把新存档盖回去（2026-12-11 实测多次）。
                build_id, stamp = _pop_page_stamp(obj)
                if _page_is_stale(build_id, stamp):
                    self._json(409, {"ok": False, "error": ERR_STALE})
                    return
                target_state = STATE_DIR / name
                if name == SPIRIT_UPDATES_NAME:
                    with SPIRIT_UPDATES_MERGE_LOCK:
                        merged_obj = obj
                        if target_state.is_file():
                            try:
                                cur_obj = json.loads(target_state.read_text(encoding="utf-8"))
                                if isinstance(cur_obj, dict):
                                    merged_obj = state_merge.merge_spirit_updates(cur_obj, obj)
                            except (OSError, json.JSONDecodeError):
                                merged_obj = obj
                        write_atomic(target_state, merged_obj)
                else:
                    write_atomic(target_state, obj)
                self._json(200, {"ok": True, "file": rel_path(STATE_DIR / name)})
                return
            if path == "/api/lineups-index":
                # A7/契约#1：索引写纳入旧页守卫；空 body 允许，stamp 从 query 回退。
                body = self._read_body(allow_empty=True)
                obj, build_id, stamp = self._stamp_for_write(body)
                if _page_is_stale(build_id, stamp):
                    self._json(409, {"ok": False, "error": ERR_STALE})
                    return
                write_atomic(LINEUP_DIR / "_index.json", obj if isinstance(obj, dict) else {})
                self._json(200, {"ok": True, "file": rel_path(LINEUP_DIR / "_index.json")})
                return
            if path.startswith("/api/lineup-delete/"):
                # A7/契约#1：删除类 POST 纳入守卫；stamp 可在 JSON body 或 query。
                name = safe_lineup_name(path[len("/api/lineup-delete/"):])
                body = self._read_body(allow_empty=True)
                if self._guard_stale(body):
                    self._json(409, {"ok": False, "error": ERR_STALE})
                    return
                target = LINEUP_DIR / name
                if target.is_file():
                    target.unlink()
                self._json(200, {"ok": True, "deleted": True, "file": rel_path(target)})
                return
            if path.startswith("/api/lineup/"):
                name = safe_lineup_name(path[len("/api/lineup/"):])
                obj = self._body()
                # A7/契约#1：阵容保存纳入守卫，落盘前剔除 stamp 字段。
                _, build_id, stamp = self._stamp_for_write(obj)
                if _page_is_stale(build_id, stamp):
                    self._json(409, {"ok": False, "error": ERR_STALE})
                    return
                write_atomic(LINEUP_DIR / name, obj)
                self._json(200, {"ok": True, "file": rel_path(LINEUP_DIR / name)})
                return
            if path.startswith("/api/system-delete/"):
                # A7/契约#1：体系删除 POST 纳入守卫；stamp 可在 JSON body 或 query。
                name = safe_system_name(path[len("/api/system-delete/"):])
                body = self._read_body(allow_empty=True)
                if self._guard_stale(body):
                    self._json(409, {"ok": False, "error": ERR_STALE})
                    return
                target = SYSTEM_DIR / name
                if target.is_file():
                    target.unlink()
                self._json(200, {"ok": True, "deleted": True, "file": rel_path(target)})
                return
            if path.startswith("/api/system/"):
                name = safe_system_name(path[len("/api/system/"):])
                obj = self._body()
                # A7/契约#1：体系保存纳入守卫，落盘前剔除 stamp 字段。
                _, build_id, stamp = self._stamp_for_write(obj)
                if _page_is_stale(build_id, stamp):
                    self._json(409, {"ok": False, "error": ERR_STALE})
                    return
                write_atomic(SYSTEM_DIR / name, obj)
                self._json(200, {"ok": True, "file": rel_path(SYSTEM_DIR / name)})
                return
            self._json(404, {"ok": False, "error": "not found"})
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
        except OSError as exc:
            self._json(500, {"ok": False, "error": f"写入失败：{exc}"})
        except Exception as exc:
            # 防御兜底：未被端点内部捕获的 TypeError/KeyError/UnicodeDecodeError 等也回 JSON，
            # 不让异常逃出处理器裸断连接（前端 fetch 拿到空响应）。
            self._json(500, {"ok": False, "error": f"服务器内部错误：{type(exc).__name__}: {exc}"})

    def do_DELETE(self):
        if not self._host_ok():
            return
        if not self._origin_ok(write=True):
            self._reject_origin()
            return
        path = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
        if path.startswith("/api/lineup/"):
            # A7/契约#1：DELETE 纳入守卫；无 body，stamp 仅从 query 解析。
            if self._guard_stale(None):
                self._json(409, {"ok": False, "error": ERR_STALE})
                return
            try:
                name = safe_lineup_name(path[len("/api/lineup/"):])
                target = LINEUP_DIR / name
                if target.is_file():
                    target.unlink()
                self._json(200, {"ok": True, "deleted": True, "file": rel_path(target)})
            except ValueError as exc:
                self._json(400, {"ok": False, "error": str(exc)})
            except OSError as exc:
                self._json(500, {"ok": False, "error": f"删除失败：{exc}"})
            except Exception as exc:
                self._json(500, {"ok": False, "error": f"服务器内部错误：{type(exc).__name__}: {exc}"})
            return
        if not path.startswith("/api/system/"):
            self._json(404, {"ok": False, "error": "not found"})
            return
        # A7/契约#1：DELETE 纳入守卫；无 body，stamp 仅从 query 解析。
        if self._guard_stale(None):
            self._json(409, {"ok": False, "error": ERR_STALE})
            return
        try:
            name = safe_system_name(path[len("/api/system/"):])
            target = SYSTEM_DIR / name
            if target.is_file():
                target.unlink()
            self._json(200, {"ok": True, "deleted": True, "file": rel_path(target)})
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
        except OSError as exc:
            self._json(500, {"ok": False, "error": f"删除失败：{exc}"})
        except Exception as exc:
            self._json(500, {"ok": False, "error": f"服务器内部错误：{type(exc).__name__}: {exc}"})


def bind_server(port: int):
    class Server(ThreadingHTTPServer):
        allow_reuse_address = True

    return Server((HOST, port), Handler)


def main() -> int:
    ap = argparse.ArgumentParser(description="本地页面 + 固定状态文件服务")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    args = ap.parse_args()

    if not (ROOT / ENTRY).is_file():
        raise SystemExit(f"缺少页面：{ROOT / ENTRY}")

    httpd = None
    port = 0
    for cand in range(args.port, args.port + 10):
        try:
            httpd = bind_server(cand)
            port = cand
            break
        except OSError:
            continue
    if httpd is None:
        raise SystemExit(f"{args.port}~{args.port + 9} 端口都被占用")

    url = f"http://{HOST}:{port}/{ENTRY}"
    mobile_url = f"http://{HOST}:{port}/{MOBILE_ENTRY}"
    print(f"固定目录：{STATE_DIR}")
    # 启动时先把分字段编辑读进缓存，页面第一次 /api/state/edits 不再等 1 秒。
    try:
        edits_store.read_doc()
    except OSError:
        pass
    print(f"电脑端页面：{url}")
    print(f"手机端预览：{mobile_url}")
    print("按 Ctrl+C 停止")
    if not args.no_open:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
