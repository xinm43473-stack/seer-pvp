#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把库行的魂印文本对齐资料层（同一魂印 id 只保留一份文本），幂等。

为什么要有它（2026-12-05）：同一只精灵的同一条魂印，`spirit_library.json` 与
`spirit_media.json` 各存一份文本，两条生成路径不同——

    media      analyze_desc → desc_formatting_adjustment → desc（取当前生效版，带「登场效果：」分段）
    library    analyze_desc → desc（自拼一整段）

实测 133 只同 id 文本不同（4~22 字差、分段结构完全不同），页面显示哪一份取决于
该精灵走资料层还是走库回退。现在统一为「资料层文本优先」，库只作缺资料时的兜底。

用法::

    python scripts/repair_soul_text.py --dry-run
    python scripts/repair_soul_text.py
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "data" / "derived" / "spirit_library.json"
MEDIA = ROOT / "data" / "seerapi" / "spirit_media.json"


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def dump(path: Path, doc: dict) -> None:
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="库魂印文本对齐资料层")
    ap.add_argument("--dry-run", action="store_true", help="只统计，不写文件")
    args = ap.parse_args()

    lib = load(LIB)
    media = load(MEDIA) if MEDIA.exists() else {}
    shared: dict[str, dict[int, str]] = {}
    for key, row in (media.get("spirits") or {}).items():
        shared[key] = {int(m["id"]): str(m.get("text") or "").strip()
                       for m in (row.get("soulmarks") or [])
                       if isinstance(m, dict) and m.get("id") is not None}

    changed: list[tuple[str, int]] = []
    for key, row in (lib.get("spirits") or {}).items():
        texts = shared.get(key) or {}
        if not texts:
            continue
        for mark in row.get("soulmarks") or []:
            if not isinstance(mark, dict) or mark.get("id") is None:
                continue
            ref = texts.get(int(mark["id"]))
            if ref and str(mark.get("text") or "").strip() != ref:
                mark["text"] = ref
                mark["source_field"] = "media"
                changed.append((str(row.get("name") or key), int(mark["id"])))
        prim = next((m for m in row.get("soulmarks") or [] if m.get("primary")), None)
        if prim is not None:
            row["soul"] = prim.get("text") or ""

    print("魂印文本对齐：%d 条（%d 只精灵）" % (len(changed), len({x[0] for x in changed})))
    for name, mid in changed[:10]:
        print("  %-16s 魂印 %s" % (name, mid))
    if len(changed) > 10:
        print("  …其余 %d 条" % (len(changed) - 10))

    if args.dry_run:
        print("dry-run：未写文件")
        return 0
    if not changed:
        print("已与资料层一致，无需改动")
        return 0
    dump(LIB, lib)
    print("已写回：data/derived/spirit_library.json（下一步 python scripts/rebuild_view.py）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
