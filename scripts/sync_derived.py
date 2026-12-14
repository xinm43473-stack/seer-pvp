#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Refresh every derived layer after spirits are promoted or soul text changes.

Typical order after editing ``references/catalog/roster.json``:
  python scripts/sync_derived.py
  python scripts/build_overrides.py
  python scripts/check_roster.py

It rebuilds creator coverage, catalog statistics, and the manual-override ID list.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = ROOT / "data"
REF = ROOT / "references"


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write_roster(roster):
    # 2026-11-08 全量审计：统一为标准 json.dumps(indent=2)，与 apply_core_roles.py /
    # apply_link_cleanup.py 一致。旧版自定义紧凑格式会让 roster.json 在两种格式间
    # 来回抖动（每次重跑产生 5000+ 行无意义 diff）。
    (REF / "catalog" / "roster.json").write_text(
        json.dumps(roster, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    # 2026-12-01：build_soul_gaps.py 已删除；有就重建，没有就沿用现有体检结果
    if (HERE / "build_soul_gaps.py").exists():
        load_module("bsg", "build_soul_gaps.py").main()
    soul_doc = json.loads((DATA / "seerapi/soul_full.json").read_text(encoding="utf-8"))
    pool = json.loads((DATA / "bwiki/pool.json").read_text(encoding="utf-8"))
    roster = json.loads((REF / "catalog" / "roster.json").read_text(encoding="utf-8"))

    active = {x["id"] for x in roster["spirits"]}
    pending = {x["id"] for x in roster["pending_research"] if x.get("id")}
    elf_ids = {x["id"] for x in pool["elves"]}
    dropped_ids = {x["id"] for x in pool["dropped"]
                   if isinstance(x, dict) and isinstance(x.get("id"), int)}
    all_catalog_ids = elf_ids | dropped_ids
    # Keep catalog counts in sync if build_dataset.py rebuilt the pool under
    # the F20261104 rules (no stat-total / soul-clause drops).
    roster["catalog"]["available_count"] = len(pool["elves"])
    id_range = (roster.get("catalog") or {}).get("id_range") or [2987, 4950]
    roster["scope"]["max_id"] = int(id_range[1])       # 跟着 catalog 的范围走，别用全库 max（会被 13311 之类带偏）
    roster["scope"]["catalog_available"] = roster["catalog"]["available_count"]
    # 魂印条目数不在这里回写：soul_full.json 只读不写，条目数由下面
    # roster["catalog"]["soul_full"]["id_count"] 统一出（2026-12-06：以前这里写
    # soul_doc["count"] = len(souls)，而 souls 要到第 5 步才赋值，脚本必崩）。
    roster["catalog"]["dropped_count"] = len(pool["dropped"])
    roster["catalog"]["covered_ids"] = len(all_catalog_ids)
    roster["catalog"]["jump_ids"] = sorted(set(range(id_range[0], id_range[1] + 1)) - all_catalog_ids)

    # 1. Manual overrides = every deep-dive spirit the auto filter had dropped.
    manual_only = sorted(active - elf_ids)
    roster["catalog"]["manual_only_ids"] = manual_only
    roster["catalog"]["manual_override_count"] = len(manual_only)


    # 3. Creator coverage after promotions.
    themed = roster.get("creator_coverage", {}).get("themed_spirit_ids", [])
    roster.setdefault("creator_coverage", {})["in_spirits"] = sorted(set(themed) & active)
    roster["creator_coverage"]["in_pending_research"] = sorted(set(themed) & pending)


    # 5. Soul-text statistics.
    souls = soul_doc["souls"]
    with_text = sum(1 for v in souls.values() if v.get("text"))
    expanded = sum(1 for v in souls.values()
                   if v.get("text") and v.get("full_len", 0) > v.get("raw_len", 0) * 1.3 + 30)
    roster["catalog"]["soul_full"] = {
        "file": "data/seerapi/soul_full.json", "id_count": len(souls), "with_text": with_text,
        "expanded_vs_raw": expanded,
    }
    write_roster(roster)

    print(f"sync: spirits={len(active)}, pending={len(roster['pending_research'])}, "
          f"manual_overrides={len(manual_only)}, "
          f"ids={len(souls)}, with_text={with_text}, expanded={expanded}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
