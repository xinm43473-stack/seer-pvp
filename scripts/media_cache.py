# -*- coding: utf-8 -*-
"""桌面本地图片缓存：与 Android LocalServer 的 /api/asset-cache、/media 同一契约。"""
from __future__ import annotations

import os
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

MEDIA_DIRS = ("pet/head", "pet/body", "pettype")
MEDIA_ID_RE = re.compile(r"^\d{1,12}$")
MEDIA_REL_PATH_RE = re.compile(r"^(?:pet/head|pet/body|pettype)/\d{1,12}\.png$")
MEDIA_JSD_HOSTS = ("gcore.jsdelivr.net", "cdn.jsdelivr.net")
MAX_MEDIA_BYTES = 6 * 1024 * 1024
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def allowed_media_url(raw, dir_name: str, pet_id: str) -> bool:
    """与 LocalServer.allowedMediaUrl 一致：仅放行白名单 https 域名与固定路径的指定 id PNG。"""
    if not isinstance(raw, str) or not raw or len(raw) > 600:
        return False
    if not pet_id or not MEDIA_ID_RE.match(pet_id):
        return False
    try:
        u = urllib.parse.urlsplit(raw)
        if (u.scheme or "").lower() != "https":
            return False
        if u.username is not None or u.password is not None or u.port not in (None, 443):
            return False
        host = (u.hostname or "").lower()
        path = u.path or ""
        if host in MEDIA_JSD_HOSTS:
            prefix = "/gh/SeerAPI/seer-unity-assets@"
            suffix = "/newseer/assets/art/ui/assets/" + dir_name + "/" + pet_id + ".png"
            if not path.startswith(prefix) or not path.endswith(suffix):
                return False
            ref = path[len(prefix):len(path) - len(suffix)]
            return bool(ref) and bool(re.fullmatch(r"[A-Za-z0-9._-]{1,80}", ref))
        if host == "seerh5.61.com":
            if dir_name == "pet/head":
                return path == "/resource/assets/pet/head/" + pet_id + ".png"
            if dir_name == "pet/body":
                return path == "/resource/assets/fightResource/pet/" + pet_id + ".png"
        return False
    except ValueError:
        return False


def resolve_media_file(cache_dir: Path, rel_after_media: str) -> str | None:
    """把 /media/ 之后的相对路径映射到缓存目录内的真实文件；不合法返回 None。"""
    if not isinstance(rel_after_media, str) or not MEDIA_REL_PATH_RE.match(rel_after_media):
        return None
    root = cache_dir.resolve()
    target = (root / rel_after_media).resolve()
    if root not in target.parents:
        return None
    return str(target)


def _fetch_media_bytes(urls, dir_name: str, pet_id: str) -> bytes | None:
    for start in urls:
        if not allowed_media_url(start, dir_name, pet_id):
            continue
        current = start
        for _ in range(4):
            if not allowed_media_url(current, dir_name, pet_id):
                break
            req = urllib.request.Request(current, headers={
                "User-Agent": "Mozilla/5.0 (Linux; Android) SeerPeak",
                "Accept": "image/png,image/webp,image/*;q=0.8",
                "Accept-Encoding": "identity",
            })
            try:
                with _OPENER.open(req, timeout=20) as resp:
                    ct = (resp.headers.get("Content-Type") or "").lower()
                    if ct and not ct.startswith("image/"):
                        return None
                    data = resp.read(MAX_MEDIA_BYTES + 1)
                if len(data) >= 16 and len(data) <= MAX_MEDIA_BYTES and data.startswith(PNG_MAGIC):
                    return data
                return None
            except urllib.error.HTTPError as exc:
                if exc.code in (301, 302, 303, 307, 308):
                    loc = exc.headers.get("Location") if exc.headers else None
                    if loc:
                        current = urllib.parse.urljoin(current, loc)
                        continue
                return None
            except Exception:
                return None
    return None


def _write_bytes_atomic(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name("%s.%d.tmp" % (target.name, threading.get_ident()))
    try:
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def cache_asset(cache_dir: Path, body: dict) -> tuple[int, dict]:
    """处理一次 POST /api/asset-cache 请求体，返回 (http_status, payload)。"""
    if not isinstance(body, dict):
        raise ValueError("请求体必须是 JSON 对象")
    dir_name = str(body.get("dir") or "").strip()
    pet_id = str(body.get("id") or "").strip()
    if dir_name not in MEDIA_DIRS or not MEDIA_ID_RE.match(pet_id):
        raise ValueError("asset-cache 参数无效")
    web_path = "/media/" + dir_name + "/" + pet_id + ".png"
    target = cache_dir / Path(dir_name) / (pet_id + ".png")
    force = body.get("force") is True
    if not force and target.is_file() and target.stat().st_size > 0:
        return 200, {"ok": True, "path": web_path, "cached": True}
    raw_urls = body.get("urls") if isinstance(body.get("urls"), list) else []
    data = _fetch_media_bytes(raw_urls, dir_name, pet_id)
    if data is None:
        return 502, {"ok": False, "error": "图片下载失败"}
    _write_bytes_atomic(target, data)
    return 200, {"ok": True, "path": web_path, "cached": True}
