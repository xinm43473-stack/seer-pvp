#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build a single browsable index of every spirit recorded by this skill.

Outputs:
  references/catalog/spirit_master_list.csv  Excel-friendly full table (UTF-8 BOM)

Also exports collect(), shared by build_strength.py /
editor_schema.py -- keep this module importable.

Scope: current page nodes; ids present in the page are included even when the
roster/CSV has not caught up. Candidate entries whose ID is still unknown are kept.
Every page node gets a row; nothing is hidden behind a JSON file.

Usage: python scripts/build_spirit_index.py
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import page_list
import edits_store

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = ROOT / "data"
REF = ROOT / "references"

LAYERS = ["已录入", "候选池", "配置/攻略专题", "人工回捞",
          "旧理由作废", "全量图鉴", "剔除记录", "未收录序号"]
ACTIVE_LAYERS = set(LAYERS[:4])


def collect():
    roster = json.loads((REF / "catalog" / "roster.json").read_text(encoding="utf-8"))
    pool = json.loads((DATA / "bwiki/pool.json").read_text(encoding="utf-8"))
    idx = json.loads((REF / "catalog" / "creator_index.json").read_text(encoding="utf-8"))
    overrides = json.loads((REF / "catalog" / "manual_overrides.json").read_text(encoding="utf-8"))
    strength_path = REF / "catalog" / "strength.json"
    strength_doc = (json.loads(strength_path.read_text(encoding="utf-8"))
                    if strength_path.exists() else {})
    rated = {x["id"]: x["grade"] for x in strength_doc.get("ratings", [])}
    watch_ids = {x["id"] for x in strength_doc.get("watchlist", [])}
    bias_ids = {x["id"] for x in strength_doc.get("bias_review", {}).get("items", [])}

    def strength_of(sid):
        if sid in rated:
            return rated[sid]
        if sid in watch_ids:
            return "未评级（月榜观察名单）"
        if sid in bias_ids:
            return "未评级（功能位待复核）"
        return "未评级"

    souls = json.loads((DATA / "seerapi/soul_full.json").read_text(encoding="utf-8"))["souls"]
    raw_elves = {x["id"]: x for x in json.loads((DATA / "bwiki" / "elves.json").read_text(encoding="utf-8"))}
    elves = {x["id"]: x for x in pool["elves"]}
    dropped = {x["id"]: x for x in pool["dropped"] if isinstance(x, dict) and isinstance(x.get("id"), int)}
    themed = {x["id"]: x for x in idx["themed_spirits"]}
    spirit_map = {x["id"]: x for x in roster["spirits"]}
    pending_map = {x.get("id"): x for x in roster["pending_research"]}
    override_map = {x["id"]: x for x in overrides["spirits"]}

    ids = set(elves) | set(dropped) | set(spirit_map) | set(override_map)
    rows = []
    for sid in sorted(ids):
        layers = []
        if sid in spirit_map:
            layers.append("已录入")
        if sid in pending_map:
            layers.append("候选池")
        if sid in themed:
            layers.append("配置/攻略专题")
        if sid in override_map:
            layers.append("人工回捞")
            layers.append("旧理由作废")
        if sid in elves:
            layers.append("全量图鉴")
        if sid in dropped:
            layers.append("剔除记录")
        if not layers:
            layers.append("未收录序号")

        name = (spirit_map.get(sid, {}).get("name") or pending_map.get(sid, {}).get("name")
                or override_map.get(sid, {}).get("name") or themed.get(sid, {}).get("name")
                or elves.get(sid, {}).get("name")
                or dropped.get(sid, {}).get("name") or raw_elves.get(sid, {}).get("name") or "—")
        attr = (elves.get(sid, {}).get("attr") or spirit_map.get(sid, {}).get("attr")
                or override_map.get(sid, {}).get("attr") or raw_elves.get(sid, {}).get("attr") or "—")
        tier = elves.get(sid, {}).get("tier", "—")
        soul = souls.get(str(sid), {})
        notes = []
        if sid in spirit_map:
            notes.append("/".join(spirit_map[sid].get("roles", [])[:3]))
        if sid in themed:
            notes.append("专题：" + str(themed[sid].get("example_work", ""))[:26])
        if sid in pending_map:
            notes.append(str(pending_map[sid].get("source", "")))
        main = next((x for x in LAYERS if x in layers and x in ACTIVE_LAYERS), layers[0])
        rows.append({
            "id": sid, "name": name, "attr": attr, "tier": tier,
            "strength": strength_of(sid),
            "layers": layers, "main": main, "active": any(x in ACTIVE_LAYERS for x in layers),
            "soul_len": soul.get("full_len", 0), "note": "；".join(dict.fromkeys(notes))[:120],
        })

    # Candidate entries whose正式名/序号 still need verification.
    for item in roster["pending_research"]:
        if item.get("id") is not None:
            continue
        rows.append({"id": None, "name": item.get("name", "待核"), "attr": "待核", "tier": "—",
                     "strength": "未评级",
                     "layers": ["候选池"], "main": "候选池", "active": True,
                     "soul_len": 0, "note": item.get("note", "")[:110]})

    # 页面 nodes 是用户可编辑名单的唯一基准：增删、库添加、手工回捞都以页面为准，
    # roster 只提供名称/魂印等资料，不再决定 CSV 行数。页面不存在时才退回旧的
    # active 口径（首次生成/无页面环境）。
    page = page_list.PAGE
    page_ids = set()
    page_nodes = {}
    page_parsed = False
    if page.exists():
        try:
            doc = page_list.read(page)
            page_nodes = {str(n.get("id")): n for n in (doc.get("nodes") or []) if n.get("id") is not None}
            page_ids = set(page_nodes)
            page_parsed = True
        except Exception as exc:
            # 页面存在但读不出来时，绝不能悄悄回退到 roster 的 active 口径：
            # 那会把用户已经从页面删掉的精灵重新写回主表（空名单也会被“复活”）。
            raise RuntimeError(f"页面存在但解析失败，拒绝回退到 roster：{page}：{exc}") from exc
    if page_parsed:
        rows = [x for x in rows if x["id"] is not None and str(x["id"]) in page_ids]
        existing = {str(x["id"]) for x in rows}
        for sid, n in page_nodes.items():
            if sid in existing:
                continue
            s = n.get("strength")
            grade = s.get("grade") if isinstance(s, dict) else s
            rows.append({
                "id": int(sid) if sid.isdigit() else sid,
                "name": n.get("name", ""), "attr": n.get("attr", ""),
                "tier": n.get("tier", ""), "strength": str(grade or "未评级"),
                "layers": list(n.get("layers") or []), "main": n.get("main", ""),
                "active": True, "soul_len": n.get("soul_len") or len(str(n.get("soul_mark") or "")),
                "note": str(n.get("note") or "")[:120],
            })
    else:
        rows = [x for x in rows if x["active"]]
    for x in rows:
        x["layers"] = [l for l in x["layers"] if l in ACTIVE_LAYERS]
        if page_ids:
            x["active"] = True
    # 2026-11-09 用户口径：右侧/表内只显示可自维护的评级。
    # 2026-12-13：用户编辑按 state/edits/<字段>/<id>.json 拆分；评级读 rating 目录，
    # 目录里没有就沿用页面已有的评级，最后仍为空就留空，绝不写 T0。
    ratings = edits_store.read_rating_map()
    if not ratings:
        for node in page_nodes.values():
            val = str(node.get("rating") or "").strip()
            if val and val != "T0":
                ratings[str(node.get("id"))] = val[:8]
    for x in rows:
        x["rating"] = ratings.get(str(x["id"]), "")
    return rows, roster, idx


def write_csv(rows):
    path = REF / "catalog" / "spirit_master_list.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["序号", "名称", "属性", "评级", "人工强度", "BWIKI魂印全文字数", "备注/作品线索"])
        for x in rows:
            w.writerow([x["id"] if x["id"] is not None else "—", x["name"], x["attr"],
                        x.get("rating", ""), x["strength"], x["soul_len"], x["note"]])
    return path


def main():
    rows, _, _ = collect()
    paths = [write_csv(rows)]
    print(f"master list: {len(rows)} rows; active layers="
          f"{sum(1 for x in rows if x['active'])}")
    for p in paths:
        print(f"  {p.name}: {p.stat().st_size / 1024:.1f} KB")


if __name__ == "__main__":
    main()
