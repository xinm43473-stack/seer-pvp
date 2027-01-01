# -*- coding: utf-8 -*-
"""当前页面名单的唯一读取入口。

`seerdata/spirit_synergy_view.html` 的 nodes 是用户维护的名单；roster.json /
spirit_master_list.csv 都只是资料或导出副本，不参与“谁在名单里”的判断。
其它脚本不要再各自拼页面路径、各自解析 DATA。
"""
from __future__ import annotations

from pathlib import Path

import viewdata

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "seerdata" / "spirit_synergy_view.html"


def read(path: Path | str | None = None) -> dict:
    return viewdata.read(path or PAGE)


def nodes(path: Path | str | None = None) -> list[dict]:
    return list(read(path).get("nodes") or [])


def ids(path: Path | str | None = None) -> set[int]:
    out: set[int] = set()
    for node in nodes(path):
        try:
            out.add(int(node["id"]))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def names(path: Path | str | None = None) -> dict[int, str]:
    out: dict[int, str] = {}
    for node in nodes(path):
        try:
            out[int(node["id"])] = str(node.get("name") or "")
        except (KeyError, TypeError, ValueError):
            continue
    return out


def library_ids(path: Path | str | None = None) -> set[int]:
    """全量资料库（DATA.library.spirits）里的精灵序号。"""
    library = read(path).get("library")
    spirits = library.get("spirits") if isinstance(library, dict) else None
    out: set[int] = set()
    for item in spirits or []:
        if not isinstance(item, dict):
            continue
        try:
            out.add(int(item["id"]))
        except (KeyError, TypeError, ValueError):
            continue
    return out
