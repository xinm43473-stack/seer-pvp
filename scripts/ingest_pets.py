#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 SeerAPI 上的新精灵增量并入本地数据层（库／资料层／图鉴池／魂印全文）。

为什么需要它（2026-11-30）：项目里所有“资料层”都是构建期快照——pool.json 只到
4950、spirit_library.json 只能由已删除的 raw 层重建、sync_latest_soul.py 遇到库里
没有的 id 直接跳过。结果：游戏出新精灵（如 4971 黄月英）时，浏览器能拉、能看，但
data/ 永远不增长，query.py 查不到，换台机器就丢。

本脚本没有序号上限：给什么 id 就抓什么，抓到的写进四个文件并重算统计：

    data/derived/spirit_library.json   库行（技能短键格式，前端内联来源）
    data/seerapi/spirit_media.json     资料层行（base_stats／技能全量／魂印）
    data/bwiki/pool.json               图鉴池行（query.py 的数据源）
    data/seerapi/soul_full.json        魂印全文（名词抽取与查询回显）

属性表、技能分类、魂印标签会缓存到 data/seerapi/，之后离线可用。

用法：
  python scripts/ingest_pets.py --ids 4971             # 指定序号入库
  python scripts/ingest_pets.py --ids 4971 --force     # 已存在也重抓覆盖
  python scripts/ingest_pets.py --all-new              # 扫库最大序号之后的全部新精灵
  python scripts/ingest_pets.py --fill-pool            # 离线：库里有、图鉴池没有的补进去
  python scripts/ingest_pets.py --fill-skills          # 离线：库行技能为空但资料层有的补进去
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

from site_config import H5_ASSET_BASE, SEERAPI_BASE

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
API = SEERAPI_BASE
UA = {"User-Agent": "Mozilla/5.0 (compatible; seer-peak-pvp/1.0)"}
H5 = H5_ASSET_BASE
MARKUP = re.compile(r"\[[^\]]*\]")
# SeerAPI analyze 文本的术语锚点：`当回合结束后(329)`，括号里是术语表 id，
# 只作客户端划线锚点，正文已含该词 → 删掉，别混进正文。
ANCHOR = re.compile(r"[（(]\s*\d+\s*[)）]")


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
            time.sleep(1.2 * (i + 1))
    raise SystemExit(f"抓取失败：{url} → {last}")


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def dump(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class Lookups:
    """属性／技能分类／魂印标签：抓一次缓存到 data/seerapi/，之后离线可用。"""

    def __init__(self, dry: bool = False):
        self.dry = dry
        self.types = self._map("element_types.json", "element_type_combination")
        self.cats = self._map("skill_categories.json", "skill_category")
        self.tags = self._map("soulmark_tags.json", "soulmark_tag")

    def _map(self, name: str, resource: str) -> dict[str, str]:
        path = DATA / "seerapi" / name
        rows = (load(path, {}) or {}).get("entries") or {}
        if rows:
            return {str(k): str(v) for k, v in rows.items()}
        rows = {}
        offset = 0
        while True:
            d = get(f"{API}/{resource}?expand=true&offset={offset}&limit=200")
            batch = d.get("results") or []
            for row in batch:
                if row.get("id") is not None and str(row.get("name") or "").strip():
                    rows[str(row["id"])] = str(row["name"]).strip()
            offset += len(batch)
            total = d.get("count")
            if not batch or (total and offset >= total):
                break
        if rows and not self.dry:
            dump(path, {"source": f"{API}/{resource}?expand=true",
                        "fetched_at": date.today().isoformat(), "entries": rows})
        return rows

    def type_name(self, ref) -> str:
        tid = ref.get("id") if isinstance(ref, dict) else ref
        return self.types.get(str(tid), "")

    def cat_name(self, ref) -> str:
        cid = ref.get("id") if isinstance(ref, dict) else ref
        return self.cats.get(str(cid), "")


def skill_effect_text(sk: dict) -> str:
    """技能效果全文：skill_effect 是**列表**，每项有 analyze_info / info。

    2026-11-30：以前直接把整个列表 str() 进 e，页面上会显示成
    "技能使用成功时…', 'args': [4, 100, -1], 'effect': {...}" 这种 Python repr。
    """
    parts: list[str] = []
    for eff in sk.get("skill_effect") or []:
        raw = (eff.get("analyze_info") or eff.get("info") or "") if isinstance(eff, dict) else str(eff)
        text = clean(raw)
        if text and text not in parts:
            parts.append(text)
    return "；".join(parts)


def clean(text: str) -> str:
    t = MARKUP.sub("", str(text or ""))
    t = ANCHOR.sub("", t)
    return t.replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n").strip()


def pet_ids_after(max_id: int) -> list[int]:
    """列出 API 上大于 max_id 的全部宠物（无上限，避免再出现 4950 那种边界）。"""
    out: list[int] = []
    offset = 0
    while True:
        d = get(f"{API}/pet?offset={offset}&limit=200")
        batch = d.get("results") or []
        for row in batch:
            try:
                pid = int(row.get("id"))
            except (TypeError, ValueError):
                continue
            if pid > max_id:
                out.append(pid)
        offset += len(batch)
        total = d.get("count")
        if not batch or (total and offset >= total):
            break
        time.sleep(0.2)
    return sorted(out)


def fetch_pet(pid: int, look: Lookups) -> dict:
    pet = get(f"{API}/pet/{pid}?expand=true")
    name = str(pet.get("name") or "").strip()
    if not name:
        raise SystemExit(f"#{pid} 没有名称，可能不存在")
    attr = look.type_name(pet.get("type"))
    stats = pet.get("base_stats") or {}
    six = {"体力": stats.get("hp"), "攻击": stats.get("atk"), "防御": stats.get("def"),
           "特攻": stats.get("sp_atk"), "特防": stats.get("sp_def"), "速度": stats.get("spd")}

    skills_lib, skills_media = [], []
    for entry in pet.get("skill") or []:
        sid = (entry.get("skill") or {}).get("id")
        if sid is None:
            continue
        sk = get(f"{API}/skill/{sid}?expand=true")
        cat = look.cat_name(sk.get("category"))
        typ = look.type_name(sk.get("type"))
        eff = skill_effect_text(sk)
        flavor = clean(sk.get("info") or "")         # 战报描述（短），与效果全文分开
        lv = entry.get("learning_level")
        skills_lib.append({
            "id": int(sid), "n": str(sk.get("name") or ""), "p": sk.get("power"),
            "pp": sk.get("max_pp"), "pr": sk.get("priority"), "cat": cat, "t": typ,
            "e": eff, "d": flavor, "f": int(bool(entry.get("is_fifth"))),
            "a": int(bool(entry.get("is_advanced"))), "sp": int(bool(entry.get("is_special"))),
            "lv": lv,
        })
        skills_media.append({
            "id": int(sid), "name": str(sk.get("name") or ""), "power": sk.get("power"),
            "max_pp": sk.get("max_pp"), "priority": sk.get("priority"),
            "accuracy": sk.get("accuracy"), "category": cat, "type": typ,
            "type_icon": "../assets/seerapi/pettype/%s.png" % (sk.get("type") or {}).get("id"),
            "info": flavor, "effects": [eff] if eff else [], "learning_level": lv,
            "is_fifth": bool(entry.get("is_fifth")), "is_advanced": bool(entry.get("is_advanced")),
            "is_special": bool(entry.get("is_special")), "api_url": f"{API}/skill/{sid}",
        })

    marks, tag_names = [], []
    for ref in pet.get("soulmark") or []:
        sid = ref.get("id")
        if sid is None:
            continue
        sm = get(f"{API}/soulmark/{sid}?expand=true")
        text = clean(sm.get("desc_formatting_adjustment") or sm.get("desc") or "")
        if not text:
            continue
        marks.append({"id": int(sid), "text": text.replace("|", "|\n"),
                      "source_field": "desc_formatting_adjustment", "primary": False,
                      "has_format": bool(sm.get("desc_formatting_adjustment"))})
        for tag in sm.get("tag") or []:
            nm = look.tags.get(str(tag.get("id") if isinstance(tag, dict) else tag))
            if nm and nm not in tag_names:
                tag_names.append(nm)

    newest = max(marks, key=lambda m: m["id"]) if marks else None
    if newest:
        newest["primary"] = True      # 最新一版才算主魂印，别落在最旧的那条
    return {
        "id": int(pid), "name": name, "attr": attr, "stats": six,
        "total": stats.get("total") or sum(v for v in six.values() if isinstance(v, int)),
        "base_stats": stats, "pet": pet,
        "skills_lib": skills_lib, "skills_media": skills_media,
        "marks": marks, "soul": newest["text"] if newest else "",
        "soul_id": newest["id"] if newest else None, "tags": tag_names,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="把新精灵并入本地数据层")
    ap.add_argument("--ids", default="", help="逗号分隔的序号，如 4971,4972")
    ap.add_argument("--all-new", action="store_true", help="扫描库最大序号之后的全部新精灵")
    ap.add_argument("--force", action="store_true", help="已在库内也重新抓取覆盖")
    ap.add_argument("--fill-pool", action="store_true",
                    help="离线补齐：库里有、图鉴池没有的精灵（不联网）")
    ap.add_argument("--fill-skills", action="store_true",
                    help="离线补齐：库行技能为空但资料层有技能（不联网）")
    ap.add_argument("--dry-run", action="store_true", help="只打印，不写文件")
    args = ap.parse_args()

    lib_path = DATA / "derived" / "spirit_library.json"
    media_path = DATA / "seerapi" / "spirit_media.json"
    pool_path = DATA / "bwiki" / "pool.json"
    soul_path = DATA / "seerapi" / "soul_full.json"

    lib = load(lib_path, {}) or {}
    media = load(media_path, {}) or {}
    pool = load(pool_path, {}) or {}
    soul_doc = load(soul_path, {}) or {}
    lib_rows = lib.setdefault("spirits", {})
    media_rows = media.setdefault("spirits", {})
    soul_rows = soul_doc.setdefault("souls", {})
    pool_by_id = {int(e["id"]): e for e in pool.get("elves") or [] if str(e.get("id", "")).isdigit()}
    pool_had = len(pool_by_id)
    known = {int(x) for x in lib_rows if str(x).isdigit()} | set(pool_by_id)

    def dump_all() -> None:
        # 保持原顺序，只把新条目按 id 追加到末尾——整表重排会让 diff 变成几万行
        base = [e for e in pool.get("elves") or []]
        have = {int(e["id"]) for e in base if str(e.get("id", "")).isdigit()}
        fresh = [pool_by_id[pid] for pid in sorted(pool_by_id) if pid not in have]
        pool["elves"] = [pool_by_id.get(int(e["id"]), e) for e in base] + fresh
        ids_all = sorted(int(x) for x in lib_rows if str(x).isdigit())
        if ids_all:
            lib["scope"] = {"min_id": min(ids_all), "max_id": max(ids_all)}
        lib["generated_at"] = date.today().isoformat()
        lib["stats"] = {
            "total": len(lib_rows),
            "listed": sum(1 for x in lib_rows.values() if x.get("listed")),
            "with_soul": sum(1 for x in lib_rows.values() if str(x.get("soul") or "").strip()),
            "with_skills": sum(1 for x in lib_rows.values() if x.get("skills")),
            "skill_rows": sum(len(x.get("skills") or []) for x in lib_rows.values()),
            "with_local_images": sum(1 for x in lib_rows.values()
                                     if str(x.get("avatar") or "").startswith("../assets/")),
        }
        media["generated_at"] = date.today().isoformat()
        dump(lib_path, lib)
        dump(media_path, media)
        dump(pool_path, pool)
        dump(soul_path, soul_doc)

    # ---- 离线补齐：库 → 图鉴池 / 资料层技能 → 库行 ----
    if args.fill_pool or args.fill_skills:
        skill_filled = 0
        if args.fill_pool:
            for row in lib_rows.values():
                try:
                    pid = int(row.get("id"))
                except (TypeError, ValueError):
                    continue
                if pid in pool_by_id:
                    continue
                if not str(row.get("soul") or "").strip():
                    continue          # 池子规则：无魂印不进全量图鉴层
                med = media_rows.get(str(pid)) or {}
                bs = med.get("base_stats") or {}
                six = {"体力": bs.get("hp"), "攻击": bs.get("atk"), "防御": bs.get("def"),
                       "特攻": bs.get("sp_atk"), "特防": bs.get("sp_def"), "速度": bs.get("spd")}
                pool_by_id[pid] = {
                    "id": pid, "name": row.get("name"), "attr": row.get("attr"),
                    "total": sum(v for v in six.values() if isinstance(v, int)),
                    "stats": six, "intro": "", "series": "",
                    "skill_ids": ";".join("%s-%s" % (s.get("id"), s.get("lv") or "")
                                          for s in row.get("skills") or []),
                    "soul": row.get("soul") or "",
                    "soul_id": (row.get("soulmarks") or [{}])[-1].get("id"),
                    "clauses": [], "tags": row.get("tags") or [], "score": 0,
                    "auto_tier": "", "tier": "未评级", "meta": {}, "beats": [], "weak_to": [],
                    "_ingested_at": date.today().isoformat(),
                }
        if args.fill_skills:
            for row in lib_rows.values():
                if row.get("skills"):
                    continue
                med = media_rows.get(str(row.get("id"))) or {}
                ms = med.get("skills") or []
                if not ms:
                    continue
                def _eff(sk):
                    effs = [x for x in (sk.get("effects") or []) if isinstance(x, str) and x.strip()]
                    eff = "；".join(effs)
                    info = str(sk.get("info") or "").strip()
                    return eff, (info if eff and info and info != eff else "")

                row["skills"] = [{
                    "id": s.get("id"), "n": s.get("name"), "p": s.get("power"),
                    "pp": s.get("max_pp"), "pr": s.get("priority"), "cat": s.get("category"),
                    "t": s.get("type"), "e": _eff(s)[0], "d": _eff(s)[1],
                    "f": int(bool(s.get("is_fifth"))), "a": int(bool(s.get("is_advanced"))),
                    "sp": int(bool(s.get("is_special"))), "lv": s.get("learning_level"),
                } for s in ms]
                skill_filled += 1
        if not args.dry_run:
            dump_all()
        print("图鉴池 %d → %d｜库技能补齐 %d 只%s"
              % (pool_had, len(pool_by_id), skill_filled,
                 "（dry-run，未写）" if args.dry_run else ""))
        return 0

    # ---- 联网入库 ----
    ids: list[int] = []
    if args.ids.strip():
        ids = [int(x) for x in re.split(r"[,\s]+", args.ids.strip()) if x.strip().isdigit()]
    if args.all_new:
        # 图鉴主库序号上限 4950；库里个别高序号（如 13311 圣光灵神SP）不能当抓取起点
        base = max([i for i in known if i <= 6000] + [4950])
        ids += pet_ids_after(base)
    ids = sorted({i for i in ids if i >= 2987})
    if not ids:
        print("没有要入库的精灵（库最大序号 %d）" % (max(known) if known else 2987))
        return 0

    look = Lookups(dry=args.dry_run)
    added = []
    for pid in ids:
        if pid in known and not args.force:
            print(f"#{pid} 已在库内，跳过（要覆盖加 --force）")
            continue
        try:
            p = fetch_pet(pid, look)
        except SystemExit as exc:
            print(f"#{pid} 失败：{exc}")
            continue
        print(f"#{pid} {p['name']}｜{p['attr']}｜技能 {len(p['skills_lib'])}｜"
              f"魂印 {len(p['marks'])}｜标签 {len(p['tags'])}")
        if args.dry_run:
            continue
        lib_rows[str(pid)] = {
            "id": p["id"], "name": p["name"], "attr": p["attr"], "soul": p["soul"],
            "soulmarks": p["marks"], "skills": p["skills_lib"],
            "avatar": H5 + "pet/head/%d.png" % pid,
            "portrait": H5 + "fightResource/pet/%d.png" % pid,
            "listed": False, "tags": p["tags"], "base_stats": p["base_stats"],
        }
        pool_by_id[pid] = {
            "id": p["id"], "name": p["name"], "attr": p["attr"], "total": p["total"],
            "stats": p["stats"], "intro": "", "series": "",
            "skill_ids": ";".join("%d-%s" % (s["id"], s.get("lv") or "") for s in p["skills_lib"]),
            "soul": p["soul"], "soul_id": p["soul_id"], "clauses": [], "tags": p["tags"],
            "score": 0, "auto_tier": "", "tier": "未评级", "meta": {}, "beats": [], "weak_to": [],
            "_ingested_at": date.today().isoformat(),
        }
        media_rows[str(pid)] = {
            "id": p["id"], "name": p["name"], "resource_id": pid,
            "type": {"id": (p["pet"].get("type") or {}).get("id"), "name": p["attr"], "icon": ""},
            "base_stats": p["base_stats"],
            "peak_pool": {"id": None, "expert": None, "cost": None},
            "soulmarks": [{"id": m.get("id"), "text": m.get("text", ""),
                           "desc": m.get("text", ""), "formatted": "",
                           "source_field": m.get("source_field", ""),
                           "is_primary": bool(m.get("primary")),
                           "tags": [], "api_url": f"{API}/soulmark/{m.get('id')}"}
                          for m in p["marks"]],
            "soulmark_text": p["soul"],
            "skills": p["skills_media"],
            "images": {
                "portrait": "", "portrait_url": H5 + "fightResource/pet/%d.png" % pid,
                "avatar": "", "avatar_url": H5 + "pet/head/%d.png" % pid,
                "soul_icon": "", "soul_icon_url": "", "type_icon": "",
            },
            "api_url": f"{API}/pet/{pid}",
        }
        soul_rows[str(pid)] = {"text": p["soul"], "source": "SeerAPI ingest"}
        added.append(pid)

    if args.dry_run:
        print("dry-run：未写文件")
        return 0
    if not added:
        print("没有新增")
        return 0

    dump_all()
    print("\n入库 %d 只：%s" % (len(added), "、".join(map(str, added))))
    print("库 %d 只｜图鉴池 %d 只" % (len(lib_rows), len(pool_by_id)))
    print("下一步：python scripts/sync_catalog.py（池/魂印变了要重算统计）"
          " → python scripts/rebuild_view.py（新精灵才会进页面）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
