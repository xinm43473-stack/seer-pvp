# -*- coding: utf-8 -*-
"""项目级外部地址与本地服务常量。

这些值以前散落在多个脚本里（SeerAPI / 官方 Unity CDN / 账号登录地址 / 回流端口 /
精灵 ID 范围），任一处改动都要全局搜索。统一收口到这里，脚本只引用常量。
"""
from __future__ import annotations

import urllib.parse

SEERAPI_BASE = "https://api.seerapi.com/v1"
H5_ASSET_BASE = "https://seerh5.61.com/resource/assets/"
OFFICIAL_CDN_BASE = "https://newseer.61.com/Assets/StandaloneWindows64/ConfigPackage/"
LOGIN_PAGE_URL = "https://account-co.61.com/index.php"
LOGIN_SERVER_URL = "https://seer-login-ip.61.com/unity-ip.txt"

BRIDGE_HOST = "127.0.0.1"
BRIDGE_PORT_FIRST = 8765
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

SPIRIT_ID_MIN = 1
SPIRIT_ID_MAX = 999_999_999


def is_loopback_origin(origin: str | None) -> bool:
    """严格判断浏览器 Origin 是否是本机 http 页面（保留端口，拒绝 userinfo/path）。"""
    raw = (origin or "").strip()
    if not raw:
        return False
    try:
        parts = urllib.parse.urlsplit(raw)
        port = parts.port
    except ValueError:
        return False
    return (
        parts.scheme.lower() == "http"
        and parts.username is None
        and parts.password is None
        and not parts.path
        and not parts.query
        and not parts.fragment
        and (parts.hostname or "").lower() in {"127.0.0.1", "localhost"}
        and port is not None
        and 1 <= port <= 65535
    )