# -*- coding: utf-8 -*-
"""本地页面 + 固定状态文件服务。

目的：浏览器版不再让用户选 references 目录。启动本服务后：
- 打开 http://127.0.0.1:8765/references/spirit_synergy_view.html
- 页面写状态走 /api/state/*，固定落到 references/state/
- 页面写体系走 /api/system/*，固定落到 references/systems/
- 页面读写阵容走 /api/lineups、/api/lineup/*，固定落到 references/lineups/（一个阵容一个文件）
- 页面刷新巅峰池走 /api/peak-refresh，调 scripts/weekly_peak_update.py --force

只监听 127.0.0.1，不做外网访问；状态文件名限制在 state/ 下，体系文件名限制在 systems/ 下。
用法：python scripts/state_bridge.py [--port 8765] [--no-open]
"""
from __future__ import annotations

import argparse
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

ROOT = Path(__file__).resolve().parents[1]
STATE_DIR = ROOT / "references" / "state"
SYSTEM_DIR = ROOT / "references" / "systems"
LINEUP_DIR = ROOT / "references" / "lineups"
ENTRY = "references/spirit_synergy_view.html"
ENTRY_PATH = ROOT / ENTRY
PEAK_UPDATE_SCRIPT = ROOT / "scripts" / "weekly_peak_update.py"
PEAK_STATUS = ROOT / "references" / "catalog" / "peak_status.json"
PEAK_UPDATE_LOCK = threading.Lock()
_BUILD_CACHE: dict[str, object] = {}


def current_build_id() -> int:
    """读磁盘页面里的 build_id；按 mtime+size 缓存，避免每次保存都扫 9MB。"""
    try:
        st = ENTRY_PATH.stat()
    except OSError:
        return 0
    key = (st.st_mtime_ns, st.st_size)
    if _BUILD_CACHE.get("key") == key:
        return int(_BUILD_CACHE.get("id") or 0)
    try:
        text = ENTRY_PATH.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return 0
    found = re.search(r'"build_id"\s*:\s*(\d{6,})', text)
    build_id = int(found.group(1)) if found else 0
    _BUILD_CACHE.update(key=key, id=build_id)
    return build_id


def systems_items():
    """references/systems 的实际文件清单，供页面判断“已在磁盘上”的体系。"""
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
HOST = "127.0.0.1"
DEFAULT_PORT = 8765
SERVICE_VERSION = 2
FEATURES = {"peak-refresh", "systems-scan", "lineups"}
MAX_BODY = 8 * 1024 * 1024
STATE_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}\.json$")


def rel_path(path: Path) -> str:
    """API 里只回项目相对路径，别再泄露 E:\\ 绝对安装路径。"""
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
        name = (urllib.parse.urlsplit("//" + host).hostname or "").lower()
    except ValueError:
        return False
    return name in {"127.0.0.1", "localhost", "::1"}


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
    """
    if origin and (origin.startswith(f"http://{HOST}:") or origin.startswith("http://localhost:")):
        return True
    if write:
        return False
    return not origin or origin == "null" or origin.startswith("file://")


def safe_state_name(raw: str) -> str:
    name = urllib.parse.unquote(raw)
    if not STATE_RE.match(name):
        raise ValueError("状态文件名不合法")
    return name


def safe_lineup_name(raw: str) -> str:
    """阵容文件名：允许中文的「阵容名.json」，只拦目录穿越和非法字符。"""
    name = urllib.parse.unquote(raw)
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
    """references/lineups/ 的真实内容：一个阵容一个文件（文件名 = 阵容名）+ _index.json 顺序与选中项。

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


def safe_system_name(raw: str) -> str:
    name = urllib.parse.unquote(raw)
    if "/" in name or "\\" in name or not name.lower().endswith(".json"):
        raise ValueError("体系文件名不合法")
    if len(name) > 140 or Path(name).name != name:
        raise ValueError("体系文件名不合法")
    return name


def allowed_cors_origin(origin: str | None, path: str = "") -> str | None:
    """只回显本机页面来源，别用 ``*`` 把本地项目暴露给任意网站。

    ``file://`` 页面和任意站点里的 ``<iframe sandbox>`` 都以 ``Origin: null`` 发请求，
    所以 null 只对 ``/api/ping`` 放行（它只是 file:// 页面跳到 http 页面的判断依据，
    不带任何仓库数据）。其余读接口一律要求同源：同源请求不带 Origin，本来就不看这里。
    """
    if not origin:
        return None
    if origin.startswith(f"http://{HOST}:") or origin.startswith("http://localhost:"):
        return origin
    if path == "/api/ping" and (origin == "null" or origin.startswith("file://")):
        return "null"
    return None


class Handler(SimpleHTTPRequestHandler):
    # 只对外服务页面和素材；data/、scripts/、.git/ 一律不暴露（以前 directory=ROOT
    # 会把 .git/config、全部数据文件都挂在 127.0.0.1 上，任何本机页面都能读）。
    ALLOWED_STATIC = ("references", "assets")
    BLOCKED_STATIC = ("references/state", "references/lineups", "references/systems")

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
        first = rel.split("/", 1)[0]
        if rel in (".", "..") or rel.startswith("../") or first not in self.ALLOWED_STATIC:
            # 指向一个不存在的路径 → 标准 404，不额外泄露仓库结构
            return self._static_forbidden()
        for blocked in self.BLOCKED_STATIC:
            if rel == blocked or rel.startswith(blocked + "/"):
                return self._static_forbidden()
        return base

    def list_directory(self, path: str):
        # 目录索引会列出 state/ 备份和全部阵容文件名；直接从入口关掉。
        self.send_error(404, "Not Found")
        return None

    def log_message(self, fmt, *args):
        pass

    def end_headers(self):
        path = self.path.split("?", 1)[0].lower()
        if path.endswith((".html", ".htm")):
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
        self.wfile.write(body)

    def _origin_ok(self, write: bool = False) -> bool:
        return origin_allowed(self.headers.get("Origin"), write)

    def _reject_origin(self) -> None:
        self._json(403, {"ok": False, "error": "只允许页面内保存：请用「打开页面.bat」启动服务后在该页面里改阵容"})

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            raise ValueError("请求体为空")
        if length > MAX_BODY:
            raise ValueError("请求体超过 8 MB")
        raw = self.rfile.read(length)
        try:
            obj = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"不是合法 JSON：{exc}")
        if not isinstance(obj, dict):
            raise ValueError("顶层必须是 JSON 对象")
        return obj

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
        super().do_HEAD()

    def do_GET(self):
        if not self._host_ok():
            return
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html"):
            # 根路径原来会列出整个仓库（directory=ROOT）；现在直接进页面
            self.send_response(302)
            self.send_header("Location", "/" + ENTRY)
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
            raw = urllib.parse.unquote(path[len("/api/system-file/"):])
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
        super().do_GET()

    def do_POST(self):
        if not self._host_ok():
            return
        if not self._origin_ok(write=True):
            self._reject_origin()
            return
        path = urllib.parse.urlparse(self.path).path
        try:
            if path == "/api/peak-refresh":
                force = True
                try:
                    body = self._body()
                    force = body.get("force", True) is not False
                except ValueError:
                    pass
                if not PEAK_UPDATE_LOCK.acquire(blocking=False):
                    self._json(409, {"ok": False, "error": "巅峰池正在刷新，请稍候"})
                    return
                try:
                    code, tail = run_peak_refresh(force)
                except subprocess.TimeoutExpired:
                    self._json(504, {"ok": False, "error": "刷新超时（30 分钟），请看 dist/logs/peak-weekly.log"})
                    return
                finally:
                    PEAK_UPDATE_LOCK.release()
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
            if path == "/api/state/edits":
                obj = self._body()
                build_id = obj.pop("__build_id", None) if isinstance(obj, dict) else None
                stamp = obj.pop("__page_mtime", None) if isinstance(obj, dict) else None
                current_build = current_build_id()
                if current_build:
                    try:
                        stale = int(build_id) != current_build
                    except (TypeError, ValueError):
                        stale = True
                else:
                    try:
                        current_mtime = ENTRY_PATH.stat().st_mtime
                    except OSError:
                        current_mtime = 0.0
                    stale = (not isinstance(stamp, (int, float)) or not current_mtime
                             or abs(float(stamp) - current_mtime) > 3)
                if stale:
                    self._json(409, {"ok": False,
                                     "error": "页面是旧构建（磁盘页面已更新），请先刷新页面再改"})
                    return
                result = edits_store.write_all((obj or {}).get("edits") or [],
                                                replace=bool((obj or {}).get("replace")))
                self._json(200, {"ok": True, **result})
                return
            if path.startswith("/api/state/"):
                name = safe_state_name(path[len("/api/state/"):])
                obj = self._body()
                # 旧标签页守卫：页面带 build_id，与磁盘页面里的构建号不一致就拒绝写。
                # 否则页面重建后，旧 DATA 一保存就把新存档整段盖回去（2026-12-11 实测多次）。
                build_id = obj.pop("__build_id", None) if isinstance(obj, dict) else None
                stamp = obj.pop("__page_mtime", None) if isinstance(obj, dict) else None
                current_build = current_build_id()
                if current_build:
                    try:
                        stale = int(build_id) != current_build
                    except (TypeError, ValueError):
                        stale = True
                else:
                    # 老页面没有 build_id 时退回 mtime 校验。
                    try:
                        current_mtime = ENTRY_PATH.stat().st_mtime
                    except OSError:
                        current_mtime = 0.0
                    stale = (not isinstance(stamp, (int, float)) or not current_mtime
                             or abs(float(stamp) - current_mtime) > 3)
                if stale:
                    self._json(409, {"ok": False,
                                     "error": "页面是旧构建（磁盘页面已更新），请先刷新页面再改"})
                    return
                write_atomic(STATE_DIR / name, obj)
                self._json(200, {"ok": True, "file": rel_path(STATE_DIR / name)})
                return
            if path.startswith("/api/lineups-index"):
                obj = self._body()
                write_atomic(LINEUP_DIR / "_index.json", obj)
                self._json(200, {"ok": True, "file": rel_path(LINEUP_DIR / "_index.json")})
                return
            if path.startswith("/api/lineup-delete/"):
                name = safe_lineup_name(path[len("/api/lineup-delete/"):])
                target = LINEUP_DIR / name
                if target.is_file():
                    target.unlink()
                self._json(200, {"ok": True, "deleted": True, "file": rel_path(target)})
                return
            if path.startswith("/api/lineup/"):
                name = safe_lineup_name(path[len("/api/lineup/"):])
                obj = self._body()
                write_atomic(LINEUP_DIR / name, obj)
                self._json(200, {"ok": True, "file": rel_path(LINEUP_DIR / name)})
                return
            if path.startswith("/api/system-delete/"):
                name = safe_system_name(path[len("/api/system-delete/"):])
                target = SYSTEM_DIR / name
                if target.is_file():
                    target.unlink()
                self._json(200, {"ok": True, "deleted": True, "file": rel_path(target)})
                return
            if path.startswith("/api/system/"):
                name = safe_system_name(path[len("/api/system/"):])
                obj = self._body()
                write_atomic(SYSTEM_DIR / name, obj)
                self._json(200, {"ok": True, "file": rel_path(SYSTEM_DIR / name)})
                return
            self._json(404, {"ok": False, "error": "not found"})
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
        except OSError as exc:
            self._json(500, {"ok": False, "error": f"写入失败：{exc}"})

    def do_DELETE(self):
        if not self._host_ok():
            return
        if not self._origin_ok(write=True):
            self._reject_origin()
            return
        path = urllib.parse.urlparse(self.path).path
        if path.startswith("/api/lineup/"):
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
            return
        if not path.startswith("/api/system/"):
            self._json(404, {"ok": False, "error": "not found"})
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
    print(f"固定目录：{STATE_DIR}")
    # 启动时先把分字段编辑读进缓存，页面第一次 /api/state/edits 不再等 1 秒。
    try:
        edits_store.read_doc()
    except OSError:
        pass
    print(f"页面地址：{url}")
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
