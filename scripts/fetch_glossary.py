#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""抓取 SeerAPI 术语表与异常状态表，落成两个稳定文件。

2026-11-30 改造：以前写到 `data/seerapi_media/raw/glossary_entry/{id}.json`，
那个 160MB 原始层已删除，导致 `build_soul_terms.py` 直接退出、名词表永远停在
548 条（新精灵的「天机」「洞天机」等专属词进不来）。现在改成单文件：

    data/seerapi/glossary.json        术语表（约 600 条，name/desc/kind/pets）
    data/seerapi/battle_effects.json  异常状态表（约 43 条）

两个文件都是**原文搬运**，不改写释义。抓到什么写什么，条数变化由构建脚本统计。
术语表条目保留官方 `pet` 归属（归一为整数 id 列表 `pets`），专属名词归属以此为准，
不再由前端从魂印文本反推。

用法：
  python scripts/fetch_glossary.py            # 抓最新
  python scripts/fetch_glossary.py --dry-run  # 只统计条数，不写文件
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

from site_config import SEERAPI_BASE

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "seerapi"
API = SEERAPI_BASE
UA = {"User-Agent": "Mozilla/5.0 (compatible; seer-peak-pvp/1.0)"}
PAGE = 200


def get(url: str, tries: int = 4):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError,
                json.JSONDecodeError) as exc:
            last = exc
            time.sleep(1.5 * (i + 1))
    raise SystemExit(f"抓取失败：{url} → {last}")


def paged(resource: str) -> list[dict]:
    rows: list[dict] = []
    offset = 0
    while True:
        doc = get(f"{API}/{resource}?expand=true&offset={offset}&limit={PAGE}")
        batch = doc.get("results") or []
        rows.extend(batch)
        offset += len(batch)
        total = doc.get("count")
        print(f"  {resource} {offset}/{total}")
        if not batch or (total and offset >= total):
            break
        time.sleep(0.3)
    return rows


def slim(rows: list[dict], fields: tuple[str, ...]) -> list[dict]:
    out = []
    for row in rows:
        if row.get("id") is None:
            continue
        out.append({k: row.get(k) for k in fields})
    return out


def pet_ids(row: dict) -> list[int]:
    """把官方 pet 引用归一成去重排序的整数精灵 id 列表。"""
    raw = row.get("pets")
    if not isinstance(raw, list):
        raw = row.get("pet")
    out: set[int] = set()
    for item in raw if isinstance(raw, list) else []:
        pid = item.get("id") if isinstance(item, dict) else item
        try:
            n = int(pid)
        except (TypeError, ValueError):
            continue
        if n > 0:
            out.add(n)
    return sorted(out)


def slim_glossary(rows: list[dict]) -> list[dict]:
    out = []
    for row in rows:
        if row.get("id") is None:
            continue
        item = {k: row.get(k) for k in ("id", "name", "desc", "kind", "hash")}
        item["pets"] = pet_ids(row)
        out.append(item)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="抓取 SeerAPI 术语表 / 异常状态表")
    ap.add_argument("--dry-run", action="store_true", help="只统计，不写文件")
    args = ap.parse_args()

    glossary = slim_glossary(paged("glossary_entry"))
    effects = slim(paged("battle_effect"), ("id", "name", "desc"))
    named = sum(1 for r in glossary if str(r.get("name") or "").strip())
    owned = sum(1 for r in glossary if r.get("kind") == 1 and r.get("pets"))
    print(f"术语表 {len(glossary)} 条（有名称 {named}，带精灵归属 {owned}）｜异常状态 {len(effects)} 条")
    if args.dry_run:
        return 0

    OUT.mkdir(parents=True, exist_ok=True)
    today = date.today().isoformat()
    (OUT / "glossary.json").write_text(json.dumps({
        "source": f"{API}/glossary_entry?expand=true",
        "fetched_at": today,
        "count": len(glossary),
        "entries": glossary,
    }, ensure_ascii=False) + "\n", encoding="utf-8")
    (OUT / "battle_effects.json").write_text(json.dumps({
        "source": f"{API}/battle_effect?expand=true",
        "fetched_at": today,
        "count": len(effects),
        "entries": effects,
    }, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"写出 {OUT / 'glossary.json'} 与 battle_effects.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
