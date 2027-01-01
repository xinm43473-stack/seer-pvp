#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把官方巅峰池快照整理成页面直接可用的 `seerdata/catalog/peak_status.json`。

`fetch_peak_pools.py` 负责抓官方 Unity CDN（失败回退 SeerAPI 的
`peak_pool` / `peak_expert_pool` / `peak_cost_pool`），
本脚本只做本地整形，不联网，方便单独重跑：

  ban     普通模式禁止池（peak_pool/0，count=0）
  ban2    普通模式竞技池（peak_pool/2，count=2）
  ban3    普通模式准竞技池（peak_pool/3，count=3）
  expert  专家模式禁止池（peak_expert_pool/0）

每只精灵只记一份 `states` 与 `cost`，页面左侧/右侧都从 `pets` 取，不再各写一套判断。

用法:
  python scripts/build_peak_status.py
  python scripts/build_peak_status.py --official seerdata/catalog/official_pool.json
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "seerdata"
DEFAULT_OFFICIAL = REF / "catalog" / "official_pool.json"
DEFAULT_LIBRARY = ROOT / "data" / "derived" / "spirit_library.json"
DEFAULT_OUT = REF / "catalog" / "peak_status.json"

STATE_LABELS = {
    "ban": "普通模式禁止池",
    "ban2": "普通模式竞技池（最多带 2 只）",
    "ban3": "普通模式准竞技池（最多带 3 只）",
    "expert": "专家模式禁止池",
}
COST_ORDER = ("6", "10", "20", "35")


def load(path: Path):
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def library_names(path: Path) -> dict[int, str]:
    doc = load(path)
    rows = doc.get("spirits") if isinstance(doc, dict) else None
    if isinstance(rows, dict):
        return {int(k): str(v.get("name") or "") for k, v in rows.items()
                if str(k).isdigit() and isinstance(v, dict)}
    if isinstance(rows, list):
        return {int(r["id"]): str(r.get("name") or "") for r in rows
                if isinstance(r, dict) and str(r.get("id", "")).isdigit()}
    return {}


def normalize_ids(values) -> list[int]:
    out: list[int] = []
    for value in values or []:
        try:
            sid = int(value)
        except (TypeError, ValueError):
            continue
        if sid not in out:
            out.append(sid)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="生成 peak_status.json（不联网）")
    ap.add_argument("--official", default=str(DEFAULT_OFFICIAL))
    ap.add_argument("--library", default=str(DEFAULT_LIBRARY))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--now", default="", help="覆盖 generated_at，便于测试")
    args = ap.parse_args(argv)

    official = load(Path(args.official))
    names = library_names(Path(args.library))

    pools_doc = official.get("pools") or {}
    pool_ids = {
        "ban": normalize_ids((pools_doc.get("ban") or {}).get("ids")),
        "ban2": normalize_ids((pools_doc.get("limit") or {}).get("ids")),
        "ban3": normalize_ids((pools_doc.get("semi_limit") or {}).get("ids")),
        "expert": normalize_ids((pools_doc.get("expert") or {}).get("ids")),
    }
    costs_doc = official.get("cost_pools") or {}
    cost_ids: dict[str, list[int]] = {
        key: normalize_ids((costs_doc.get(key) or {}).get("ids"))
        for key in COST_ORDER
    }

    # 池里自带的 names 只做兜底：库里的名字更新，优先用库。
    pool_names: dict[int, str] = {}
    for key in ("ban", "limit", "semi_limit", "expert"):
        pool = pools_doc.get(key) or {}
        for sid, name in zip(pool.get("ids") or [], pool.get("names") or []):
            try:
                pool_names[int(sid)] = str(name)
            except (TypeError, ValueError):
                pass

    ids: list[int] = []
    for key in ("ban", "ban2", "ban3", "expert"):
        for sid in pool_ids[key]:
            if sid not in ids:
                ids.append(sid)
    for key in COST_ORDER:
        for sid in cost_ids[key]:
            if sid not in ids:
                ids.append(sid)

    pets = {}
    for sid in ids:
        states = [key for key in ("ban", "ban2", "ban3", "expert")
                  if sid in pool_ids[key]]
        cost = next((int(key) for key in COST_ORDER if sid in cost_ids[key]), None)
        pets[str(sid)] = {
            "id": sid,
            "name": names.get(sid) or pool_names.get(sid) or ("#%d" % sid),
            "states": states,
            "cost": cost,
        }

    generated_at = args.now or datetime.now().astimezone().isoformat(timespec="seconds")
    doc = {
        "schema_version": 1,
        "generated_at": generated_at,
        "source_fetched_at": official.get("fetched_at", ""),
        "source": official.get("source") or "SeerAPI peak_pool / peak_expert_pool / peak_cost_pool",
        "period": official.get("period") or {},
        "labels": STATE_LABELS,
        "pools": {key: {"label": STATE_LABELS[key], "ids": pool_ids[key]}
                  for key in ("ban", "ban2", "ban3", "expert")},
        "costs": {key: {"label": key + " 点", "ids": cost_ids[key]}
                  for key in COST_ORDER},
        "pets": pets,
        "stats": {
            "pets": len(pets),
            "banned": sum(1 for row in pets.values() if row["states"]),
            "with_cost": sum(1 for row in pets.values() if row["cost"] is not None),
        },
    }

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("period:", doc["period"].get("start"), "→", doc["period"].get("end"))
    for key in ("ban", "ban2", "ban3", "expert"):
        print("  %-7s %d" % (key, len(pool_ids[key])))
    for key in COST_ORDER:
        print("  cost %-3s %d" % (key, len(cost_ids[key])))
    print("pets: %d (banned %d, with cost %d)" % (
        len(pets), doc["stats"]["banned"], doc["stats"]["with_cost"]))
    print("written ->", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
