#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""项目体检：找出「会随时间腐坏」的地方，给出可执行的修法。

起因（2026-11-30）：名词表停在 548 条、新专属词（天机）进不来。排查发现这不是孤例——
项目里有一批**构建期快照**，生成脚本依赖已删除的 `data/seerapi_media/raw/`，
或者只允许更新已存在的行，于是"游戏出了新精灵/新词，页面能拉、data/ 不会长"。
本脚本把这类问题固定成一次检查，长期使用每周跑一次即可。

检查项：
  1 页面规模：节点数 vs stats.spirits vs 名册 CSV
  2 体系：目录文件 vs 聚合 systems.json vs 前端内联
  3 名词：soul_terms.json vs 前端内联（键集合）
  4 魂印覆盖：节点是否至少有一个来源（node → media → library）
  5 标签／属性／种族值覆盖率
  6 库内技能为空的数量
  7 收录边界：库与全量图鉴的最大序号（超过它的新精灵进不了 query.py）
  8 残留：references/ 下的临时探针页
  9 构建新鲜度：state／systems／counters／lineups 是否有文件比页面新（改了没重建）

用法：
  python scripts/doctor.py            # 人看
  python scripts/doctor.py --json     # 机读
  python scripts/doctor.py --strict   # WARN 也返回 1（提交前用）
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import viewdata  # noqa: E402

VIEW = ROOT / "references" / "spirit_synergy_view.html"
LIB = ROOT / "data" / "derived" / "spirit_library.json"
POOL = ROOT / "data" / "bwiki" / "pool.json"
TERMS = ROOT / "data" / "derived" / "soul_terms.json"
SYSDIR = ROOT / "references" / "systems"
AGG = ROOT / "references" / "catalog" / "systems.json"
CSV = ROOT / "references" / "catalog" / "spirit_master_list.csv"


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def main() -> int:
    ap = argparse.ArgumentParser(description="项目体检")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--strict", action="store_true", help="WARN 也返回 1")
    args = ap.parse_args()

    rows: list[dict] = []

    def add(level: str, item: str, detail: str, fix: str = "") -> None:
        rows.append({"level": level, "item": item, "detail": detail, "fix": fix})

    if not VIEW.exists():
        add("FAIL", "前端产物", "references/spirit_synergy_view.html 不存在", "python scripts/rebuild_view.py")
        return report(rows, args)
    try:
        d = viewdata.read(VIEW)
    except viewdata.ViewDataError as exc:
        add("FAIL", "前端产物", f"内联 DATA 读取失败：{exc}", "python scripts/rebuild_view.py")
        return report(rows, args)

    nodes = d.get("nodes") or []
    librows = (d.get("library") or {}).get("spirits") or []
    stats = d.get("stats") or {}
    media = (d.get("media") or {}).get("spirits") or {}
    tags = d.get("soul_tags") or {}
    race = d.get("race") or {}
    attrs = d.get("attr_types") or {}

    n = len(nodes)
    # 1 规模
    if stats.get("spirits") != n:
        add("FAIL", "规模", f"stats.spirits={stats.get('spirits')}，实际节点 {n}", "python scripts/rebuild_view.py")
    else:
        add("PASS", "规模", f"页面 {n} 只，stats 一致")
    # 名册与全量复查跟的是「主表」（build_spirit_index.collect），不是页面节点：
    # 两者本来就不是同一层。和主表比对才能查出真过期，页面差异单独提示。
    master_n = None
    try:
        sys.path.insert(0, str(ROOT / "scripts"))
        from build_spirit_index import collect
        master_n = len(collect()[0])
    except Exception as exc:  # noqa: BLE001 - 主表读不出来就跳过这层
        add("WARN", "主表", f"build_spirit_index.collect() 失败：{exc}")
    csv_rows = None
    if CSV.exists():
        csv_rows = max(0, sum(1 for _ in CSV.open(encoding="utf-8-sig")) - 1)
        if master_n and csv_rows != master_n:
            add("WARN", "名册", f"spirit_master_list.csv {csv_rows} 行 ≠ 主表 {master_n}",
                "名册是主表导出，重跑 build_spirit_index.py")
        else:
            add("PASS", "名册", f"{csv_rows} 行，与主表一致")
    if master_n and master_n != n:
        only_m = only_p = None
        try:
            from build_spirit_index import collect as _collect
            master_ids = {str(r.get("id")) for r in _collect()[0] if isinstance(r, dict)}
            node_ids = {str(x.get("id")) for x in nodes}
            only_m, only_p = len(master_ids - node_ids), len(node_ids - master_ids)
        except Exception:  # noqa: BLE001
            pass
        detail = f"页面 {n} 只 vs 主表 {master_n} 只"
        if only_m is not None:
            detail += f"（主表多 {only_m} 只、页面多 {only_p} 只，不是同一批）"
        add("INFO", "层间差异", detail,
            "需人工确认以谁为准；不要用其中一层的计数去校验另一层")

    # 2 体系
    files = [p for p in SYSDIR.glob("*.json")] if SYSDIR.is_dir() else []
    dir_keys = set()
    keyless = []
    for p in files:
        try:
            o = json.loads(p.read_text(encoding="utf-8"))
            k = str((o.get("system") or o).get("key") or "")
            (dir_keys.add(k) if k else keyless.append(p.name))
        except (OSError, json.JSONDecodeError):
            keyless.append(p.name)
    agg_keys = {str(s.get("key")) for s in (load(AGG, {}) or {}).get("systems") or []}
    view_keys = {str(s.get("key")) for s in d.get("systems") or []}
    if keyless:
        add("FAIL", "体系", f"没有 key 的文件：{'、'.join(keyless[:4])}", "补 key 或删除文件")
    if dir_keys != agg_keys:
        add("FAIL", "体系", f"目录 {len(dir_keys)} 个 ≠ 聚合 {len(agg_keys)} 个", "python scripts/merge_systems.py")
    if agg_keys != view_keys:
        add("FAIL", "体系", f"聚合 {len(agg_keys)} 个 ≠ 前端 {len(view_keys)} 个", "python scripts/rebuild_view.py")
    if dir_keys == agg_keys == view_keys:
        add("PASS", "体系", f"{len(dir_keys)} 个，目录/聚合/前端一致")

    # 3 名词
    disk_terms = (load(TERMS, {}) or {}).get("terms") or {}
    inline_terms = (d.get("terms") or {}).get("terms") or {}
    if set(disk_terms) != set(inline_terms):
        miss = len(set(disk_terms) - set(inline_terms))
        add("FAIL", "名词", f"磁盘 {len(disk_terms)} 条 vs 内联 {len(inline_terms)} 条（差 {miss}）", "python scripts/rebuild_view.py")
    else:
        add("PASS", "名词", f"{len(inline_terms)} 条，内联与磁盘一致")

    # 4 魂印覆盖（node → media → library）
    libmap = {str(x.get("id")): x for x in librows}
    src_count = Counter()
    no_soul = []
    for node in nodes:
        if str(node.get("soul_mark") or node.get("soul") or "").strip():
            src_count["节点自带"] += 1
            continue
        marks = (media.get(str(node["id"])) or {}).get("soulmarks") or []
        if any(str(m.get("text") or "").strip() for m in marks):
            src_count["资料层"] += 1
            continue
        if str((libmap.get(str(node["id"])) or {}).get("soul") or "").strip():
            src_count["库回退"] += 1
            continue
        no_soul.append(node.get("k"))
    if no_soul:
        add("FAIL", "魂印", f"{len(no_soul)} 只没有任何魂印来源：{no_soul[:5]}", "检查 soul_full.json / 库魂印")
    else:
        add("PASS", "魂印", f"{n} 只都有来源（节点 {src_count['节点自带']}／资料层 {src_count['资料层']}／库 {src_count['库回退']}）")

    # 5 标签／属性／种族值
    no_tag = [x.get("k") for x in nodes if not tags.get(str(x.get("id")))]
    if no_tag:
        add("WARN", "魂印标签", f"{len(no_tag)} 只无标签（新拉取的精灵不会有）", "标签只能由 fetch_seerapi_media ＋ build_spirit_media 生成")
    else:
        add("PASS", "魂印标签", f"{n} 只都有标签")
    used = set()
    for node in nodes:
        for part in str(node.get("attr") or "").split("/"):
            if part.strip():
                used.add(part.strip())
    miss_attr = sorted(a for a in used if a not in attrs)
    if miss_attr:
        add("WARN", "属性图标", f"缺映射：{miss_attr[:5]}", "补 DATA.attr_types")
    else:
        add("PASS", "属性图标", f"{len(used)} 种属性都有映射")
    miss_race = [x.get("k") for x in nodes if str(x.get("id")) not in race]
    if miss_race:
        add("WARN", "种族值", f"{len(miss_race)} 只无六维：{miss_race[:5]}", "补 DATA.race")
    else:
        add("PASS", "种族值", "全部有六维")

    # 6 库技能
    empty_sk = [x.get("id") for x in librows if not (x.get("skills") or [])]
    if empty_sk:
        add("WARN", "库技能", f"{len(empty_sk)}/{len(librows)} 只技能为空", "python scripts/fetch_missing_skills.py")
    else:
        add("PASS", "库技能", f"{len(librows)} 只都有技能")

    # 6b 魂印版本口径：primary 必须是 id 最大那条（2026-12-05 统一）
    # 以前 build_* 用「有格式化文本的优先」，与 sync_latest_soul 的 max(id) 是两套规则，
    # 21 只图鉴精灵因此显示旧魂印（月冕 1376 而不是 2110）。这里守住，别让数据再退回去。
    stale_primary = []
    for group in (librows, list((media or {}).values())):
        for row in group:
            marks = [m for m in (row.get("soulmarks") or [])
                     if isinstance(m, dict) and m.get("id") is not None]
            if len(marks) < 2:
                continue
            prim = next((m for m in marks if m.get("primary") or m.get("is_primary")), None)
            if prim is None:
                continue
            if int(prim["id"]) != max(int(m["id"]) for m in marks):
                stale_primary.append((row.get("name"), prim["id"], max(int(m["id"]) for m in marks)))
    if stale_primary:
        add("FAIL", "魂印版本", f"{len(stale_primary)} 只的 primary 不是 id 最大：{stale_primary[:3]}",
            "python scripts/repair_soul_primary.py → rebuild_view.py")
    else:
        add("PASS", "魂印版本", "primary 均为 id 最大（最新一版）")

    # 6c 技能字段口径：media 的 info 只能是战报短句，不能等于 effects 拼接
    # （2026-12-05：repair_skill_effects 曾把 info 写成效果全文，前端技能表把同一段话显示两遍）
    dup_info = 0
    for row in (media or {}).values():
        for sk in row.get("skills") or []:
            effs = [str(x).strip() for x in (sk.get("effects") or []) if str(x).strip()]
            info = str(sk.get("info") or "").strip()
            if info and effs and info == "；".join(effs):
                dup_info += 1
    if dup_info:
        add("WARN", "技能字段", f"{dup_info} 条技能的 info 与 effects 相同（技能表会重复显示）",
            "python scripts/repair_skill_info.py → rebuild_view.py")
    else:
        add("PASS", "技能字段", "info=战报短句、effects=效果，不重复")

    # 7 收录边界：图鉴池是筛选层，库里比它多出来的属于「只入库」，
    #    query.py 已加库回退，仍然可查——这里只报数量，不再当告警。
    pool = load(POOL, {}) or {}
    pool_ids = {int(e["id"]) for e in (pool.get("elves") or []) if str(e.get("id", "")).isdigit()}
    lib_ids = {int(x["id"]) for x in librows if str(x.get("id", "")).isdigit()}
    outside = lib_ids - pool_ids
    if outside:
        add("INFO", "收录边界", f"库内 {len(outside)} 只不在图鉴池（query 走库回退仍可查）",
            "要并入图鉴池：python scripts/ingest_pets.py --fill-pool（只收有魂印的）")
    elif pool_ids:
        add("PASS", "收录边界", f"库 {len(lib_ids)} 只全部在图鉴池")

    # 8b 构建新鲜度：页面是构建产物，源文件比它新就说明「改了没重建」，页面读到的还是旧 DATA
    page_mtime = VIEW.stat().st_mtime
    sources = []
    for sub in ("state", "systems", "counters", "lineups"):
        folder = ROOT / "references" / sub
        if folder.is_dir():
            sources.extend(p for p in folder.glob("*.json") if p.is_file())
    newer = [p for p in sources if p.stat().st_mtime > page_mtime + 1]
    if newer:
        newest = max(newer, key=lambda p: p.stat().st_mtime)
        add("WARN", "构建新鲜度",
            f"{len(newer)} 个源文件比页面新（最新 {newest.relative_to(ROOT)}）",
            "python scripts/rebuild_view.py（不重建的话页面里还是旧 DATA）")
    else:
        add("PASS", "构建新鲜度", "state/systems/counters/lineups 都不比页面新")

    # 8 残留
    stray = sorted(p.name for p in (ROOT / "references").glob("_*.html"))
    if stray:
        add("WARN", "残留文件", f"references/ 下有无用页面：{'、'.join(stray[:5])}", "删掉")
    else:
        add("PASS", "残留文件", "无临时探针页")

    return report(rows, args)


def report(rows: list[dict], args) -> int:
    fails = [r for r in rows if r["level"] == "FAIL"]
    warns = [r for r in rows if r["level"] == "WARN"]
    infos = [r for r in rows if r["level"] == "INFO"]
    if args.json:
        print(json.dumps({"ok": not fails, "items": rows}, ensure_ascii=False, indent=2))
    else:
        width = max((len(r["item"]) for r in rows), default=4)
        for r in rows:
            mark = {"PASS": "OK  ", "WARN": "WARN", "FAIL": "FAIL", "INFO": "NOTE"}[r["level"]]
            line = f"{mark} {r['item'].ljust(width)}  {r['detail']}"
            print(line)
            if r["fix"] and r["level"] != "PASS":
                print(" " * 6 + "→ " + r["fix"])
        print(f"\n{len(rows) - len(fails) - len(warns) - len(infos)} 项正常 / {len(warns)} 项警告 / "
              f"{len(fails)} 项失败 / {len(infos)} 项待定")
    if fails:
        return 1
    return 1 if (args.strict and warns) else 0


if __name__ == "__main__":
    raise SystemExit(main())
