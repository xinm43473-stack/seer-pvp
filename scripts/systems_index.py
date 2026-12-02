#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""读取 references/systems/ 里的纯体系文件，生成/打印体系索引。

2026-11-26 用户口径：`render` 不再依赖目录里的 index.json ——
体系的名字与数量**只由目录里的 *.json 文件决定**，展示顺序由
`references/catalog/systems_meta.json` 的 `display_order` 提示（缺项忽略、多余的文件
排在后面）。本脚本是这条口径的唯一"读取程序"，索引是它的**产物**，不是输入。

用法：
  python scripts/systems_index.py                # 打印清单（人名可读）
  python scripts/systems_index.py --json         # 只输出 JSON
  python scripts/systems_index.py --write        # 写 references/catalog/systems_index.json
  python scripts/systems_index.py --check        # 有漂移时退出码 1（供 CI / 提交前用）
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import systems_store  # noqa: E402

SYSDIR = ROOT / "references" / "systems"
OUT = ROOT / "references" / "catalog" / "systems_index.json"


def build() -> dict:
    info = systems_store.scan_dir(SYSDIR)
    rows = []
    for s in info["systems"]:
        rows.append({
            "key": str(s.get("key")),
            "name": str(s.get("name") or s.get("key")),
            "file": None,
            "kind": str(s.get("kind") or ""),
            "evidence_grade": str(s.get("evidence_grade") or ""),
            "members": len({str(x) for x in
                            list(s.get("core") or []) + list(s.get("support") or [])
                            if str(x).strip()}),
            "edges": len(s.get("chain_edges") or []),
            "sources": len(s.get("sources") or []),
        })
    # 文件名单独补：scan_dir 已经按展示顺序排好，这里按 key 回填文件名
    by_key = {str(p.stem): p.name for p in sorted(SYSDIR.glob("*.json")) if p.name != "index.json"}
    for row in rows:
        row["file"] = by_key.get(row["key"], "")
    return {
        "generated_at": time.strftime("%Y-%m-%d %H:%M"),
        "source": "references/systems/*.json",
        "meta": "references/catalog/systems_meta.json",
        "count": len(rows),
        "drift": {
            "missing_in_dir": info["missing"],
            "not_in_display_order": info["unindexed"],
            "keyless_files": info["keyless"],
            "legacy_index": info["legacy_index"],
        },
        "systems": rows,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="读取纯体系文件夹并生成索引")
    ap.add_argument("--json", action="store_true", help="只输出 JSON")
    ap.add_argument("--write", action="store_true", help="写 references/catalog/systems_index.json")
    ap.add_argument("--check", action="store_true", help="有漂移时退出码 1")
    args = ap.parse_args()

    if not SYSDIR.is_dir():
        raise SystemExit(f"{SYSDIR} 不存在")
    doc = build()

    if args.json or args.write:
        text = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
        if args.write:
            OUT.write_text(text, encoding="utf-8")
            print(f"wrote {OUT}（{doc['count']} 个体系）")
        if args.json:
            print(text, end="")
    else:
        print(f"references/systems/ 共 {doc['count']} 个体系文件（顺序来自 systems_meta.json 的 display_order）")
        for i, row in enumerate(doc["systems"], 1):
            print("  %2d. %-22s %-10s 成员%2d 边%2d  %s" % (
                i, row["key"], row["kind"] or "—", row["members"], row["edges"],
                "成员 %d／%d／%d" % (len(row.get("core") or []), len(row.get("support") or []), len(row.get("counter") or []))))

    drift = doc["drift"]
    problems = 0
    if drift["legacy_index"]:
        print("WARN: references/systems/index.json 已不再读取，建议删掉")
    if drift["keyless_files"]:
        print("ERROR: 这些文件没有 key，会被忽略：" + "、".join(drift["keyless_files"]))
        problems += 1
    if drift["not_in_display_order"]:
        print("WARN: %d 个体系不在展示顺序里，按文件名排到最后：%s"
              % (len(drift["not_in_display_order"]), "、".join(drift["not_in_display_order"])))
    return 1 if (args.check and problems) else 0


if __name__ == "__main__":
    raise SystemExit(main())
