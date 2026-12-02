#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按目录/池子实际内容重算 roster.json 的 catalog 统计块。

为什么需要它（2026-11-30）：`sync_derived.py` 依赖的 `build_dataset.py` 已被删除，
catalog 的 available_count / covered_ids / jump_ids / soul_full 统计再也没人能更新。
一旦池子里加一只新精灵，`check_roster.py` 就报一串 "does not match"——不是数据错，
是统计块僵死了。

本脚本只做一件事：从 pool.json、roster.json、soul_full.json 现算现写，不带任何常量：

  available_count  = len(pool.elves)
  dropped_count    = len(pool.dropped)
  covered_ids      = |elves ∪ dropped|
  id_range         = [2987, 当前最大 id]（随新精灵自动延伸）
  jump_ids         = id_range 内没有条目的序号
  soul_full        = {id_count, with_text}
  manual_only_ids  = 深研层里有、池子里没有的 id

用法：
  python scripts/sync_catalog.py
  python scripts/sync_catalog.py --dry-run
"""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROSTER = ROOT / "references" / "catalog" / "roster.json"
POOL = ROOT / "data" / "bwiki" / "pool.json"
SOUL = ROOT / "data" / "seerapi" / "soul_full.json"
GAPS = ROOT / "references" / "catalog" / "soul_text_gaps.json"
MIN_ID = 2987


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def main() -> int:
    ap = argparse.ArgumentParser(description="重算 roster.catalog 统计块")
    ap.add_argument("--dry-run", action="store_true", help="只打印，不写文件")
    args = ap.parse_args()

    roster = load(ROSTER, {}) or {}
    pool = load(POOL, {}) or {}
    souls = (load(SOUL, {}) or {}).get("souls") or {}
    gaps = load(GAPS, {}) or {}

    elves = [e for e in pool.get("elves") or [] if str(e.get("id", "")).isdigit()]
    dropped = [d for d in pool.get("dropped") or [] if isinstance(d, dict) and str(d.get("id", "")).isdigit()]
    elf_ids = {int(e["id"]) for e in elves}
    all_ids = elf_ids | {int(d["id"]) for d in dropped}
    if not all_ids:
        raise SystemExit("pool.json 里没有条目")

    lo, hi = MIN_ID, max(all_ids)
    cat = roster.setdefault("catalog", {})
    before = {k: cat.get(k) for k in ("available_count", "covered_ids", "id_range")}
    cat.update({
        "available_count": len(elves),
        "dropped_count": len(dropped),
        "covered_ids": len(all_ids),
        "id_range": [lo, hi],
        "jump_ids": sorted(set(range(lo, hi + 1)) - all_ids),
        "soul_full": dict(cat.get("soul_full") or {}, **{
            "id_count": len(souls),
            "with_text": sum(1 for v in souls.values() if str((v or {}).get("text") or "").strip()),
            "suspect_review": len(gaps.get("suspects") or []),
        }),
        "manual_only_ids": sorted({int(s["id"]) for s in roster.get("spirits") or []
                                   if str(s.get("id", "")).isdigit()} - elf_ids),
        "snapshot": date.today().isoformat(),
    })
    print("catalog：%s → available=%d dropped=%d covered=%d id_range=%s"
          % (before, cat["available_count"], cat["dropped_count"], cat["covered_ids"], cat["id_range"]))
    if not args.dry_run:
        ROSTER.write_text(json.dumps(roster, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
