#!/usr/bin/env python3
"""旧全量重建命令的兼容入口（只转发，不保留旧实现）。

历史上这个脚本自己从 catalog 聚合表重算整页；2026-12 起唯一重建入口是
``scripts/rebuild_view.py``。旧实现已经删除，避免两套逻辑继续漂移，也避免
误跑旧逻辑把只存在于单体系文件／state 里的内容覆盖掉。

    python scripts/build_synergy_view.py   # 等价于 python scripts/rebuild_view.py
"""
from __future__ import annotations

from rebuild_view import main as rebuild_view_main


def main() -> int:
    print("!! build_synergy_view.py 已废弃，本次调用转发到 rebuild_view.py")
    return int(rebuild_view_main() or 0)


if __name__ == "__main__":
    raise SystemExit(main())
