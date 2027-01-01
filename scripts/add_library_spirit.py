#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把一只 SeerAPI 精灵补进隐藏精灵库（列表末尾「＋」的选择器）。

隐藏库 `data/derived/spirit_library.json` 的常规来源是已删除的 raw 抓取层，
所以后来的单只补录需要一条可复现的联网通道：按名称/序号取 pet、魂印、技能、
属性/分类与头像立绘，按库内既有字段格式写入，并更新统计。

用法：
  python scripts/add_library_spirit.py 幻影蝶
  python scripts/add_library_spirit.py --id 2724
  python scripts/add_library_spirit.py 幻影蝶 --force   # 已存在时覆盖重建
"""
from __future__ import annotations

import argparse
import json
import os
import re
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

from site_config import H5_ASSET_BASE, SEERAPI_BASE

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "data" / "derived" / "spirit_library.json"
API = SEERAPI_BASE
H5 = H5_ASSET_BASE.rstrip("/")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) SeerPeak/1.0"
SOUL_CAP = 900
EFFECT_CAP = 300
DESC_CAP = 120
SKILL_CAP = 30
ANCHOR_RE = re.compile(r"[（(]\s*\d+\s*[)）]")
BANNED = ("剔除", "作废", "自动留痕", "种族值过低", "单条魂印", "全量图鉴")


def get(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=45) as resp:
        return json.load(resp)


def get_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def safe(text) -> str:
    s = str(text or "")
    s = re.sub(r"\[/?color[^\]]*\]", "", s)
    s = ANCHOR_RE.sub("", s)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    for word in BANNED:
        s = s.replace(word, "—")
    return s


def effect_entries(raw) -> list[dict]:
    if isinstance(raw, dict):
        return [raw]
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]
    return []


def find_pet(keyword: str) -> int:
    url = f"{API}/pet?name={urllib.parse.quote(keyword)}&limit=5"
    doc = get(url)
    rows = doc.get("results") or []
    if not rows:
        raise SystemExit(f"SeerAPI 没有名为「{keyword}」的精灵")
    if len(rows) > 1:
        raise SystemExit(f"「{keyword}」命中多只：{rows}，请改用 --id")
    return int(rows[0]["id"])


def image(kind: str, sid: int) -> str:
    """下载官方 H5 头像/立绘，返回相对页面根目录的路径。"""
    rel = Path("assets/seerapi") / kind / f"{sid}.png"
    path = ROOT / rel
    if not path.exists() or path.stat().st_size <= 100:
        url = f"{H5}/{'pet/head' if kind == 'pet_head' else 'fightResource/pet'}/{sid}.png"
        blob = get_bytes(url)
        if not blob.startswith(b"\x89PNG\r\n\x1a\n"):
            raise RuntimeError(f"{kind}/{sid} 不是 PNG（{len(blob)} 字节）")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)
    return "../" + rel.as_posix()


def build_entry(sid: int) -> dict:
    pet = get(f"{API}/pet/{sid}?expand=true")
    type_name = get(f"{API}/element_type_combination/{pet['type']['id']}").get("name", "")
    category_cache: dict[int, str] = {}
    type_cache: dict[int, str] = {}

    def type_of(ref) -> str:
        rid = (ref or {}).get("id")
        if not rid:
            return ""
        if rid not in type_cache:
            type_cache[rid] = get(f"{API}/element_type_combination/{rid}").get("name", "")
        return type_cache[rid]

    def category_of(ref) -> str:
        rid = (ref or {}).get("id")
        if not rid:
            return ""
        if rid not in category_cache:
            category_cache[rid] = get(f"{API}/skill_category/{rid}").get("name", "")
        return category_cache[rid]

    souls = []
    for ref in pet.get("soulmark") or []:
        soul = get(f"{API}/soulmark/{ref['id']}?expand=true")
        text = safe(soul.get("analyze_desc") or soul.get("desc") or "")
        souls.append({
            "id": int(soul["id"]), "text": text[:SOUL_CAP],
            "source_field": "analyze_desc" if soul.get("analyze_desc") else "desc",
            "primary": False,
            "has_format": bool(soul.get("desc_formatting_adjustment")),
        })
    if souls:
        max(souls, key=lambda x: x["id"])["primary"] = True

    skills = []
    for ref in pet.get("skill") or []:
        sr = ref.get("skill") or {}
        sid_skill = sr.get("id")
        if not sid_skill:
            continue
        sk = get(f"{API}/skill/{sid_skill}?expand=true")
        effects = [safe(x.get("info", "")) for x in effect_entries(sk.get("skill_effect")) if x.get("info")]
        effects += [safe(x.get("info", "")) for x in effect_entries(sk.get("hide_effect")) if x.get("info")]
        skills.append({
            "id": int(sk["id"]), "n": safe(sk.get("name", "")),
            "p": sk.get("power"), "pp": sk.get("max_pp"), "pr": sk.get("priority"),
            "cat": category_of(sk.get("category")), "t": type_of(sk.get("type")),
            "e": "；".join(e for e in effects if e)[:EFFECT_CAP],
            "d": safe(sk.get("info") or "")[:DESC_CAP],
            "f": int(bool(ref.get("is_fifth"))), "a": int(bool(ref.get("is_advanced"))),
            "sp": int(bool(ref.get("is_special"))), "lv": ref.get("learning_level"),
        })
    skills.sort(key=lambda x: (x["f"], x["a"], x["sp"], int(x["lv"] or 0)), reverse=True)

    return {
        "id": sid,
        "name": pet.get("name") or "—",
        "attr": (type_name or "—").replace(" ", ""),
        "soul": next((x["text"] for x in souls if x["primary"]), "")[:SOUL_CAP],
        "soulmarks": souls,
        "skills": skills[:SKILL_CAP],
        "avatar": image("pet_head", sid),
        "portrait": image("pet_body", sid),
        "listed": False,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("name", nargs="?", help="精灵名称（与 --id 二选一）")
    ap.add_argument("--id", type=int, help="SeerAPI 精灵序号")
    ap.add_argument("--force", action="store_true", help="已存在时覆盖重建")
    args = ap.parse_args()
    if not args.id and not args.name:
        ap.error("需要精灵名称或 --id")
    sid = args.id or find_pet(args.name)

    doc = json.loads(LIB.read_text(encoding="utf-8"))
    spirits = doc.setdefault("spirits", {})
    key = str(sid)
    if key in spirits and not args.force:
        print(f"#{sid} {spirits[key].get('name')} 已在隐藏库；要重建加 --force")
        return 0

    entry = build_entry(sid)
    spirits[key] = entry
    doc["generated_at"] = date.today().isoformat()
    scope = doc.setdefault("scope", {})
    scope["min_id"] = min(int(scope.get("min_id") or sid), sid)
    stats = doc.setdefault("stats", {})
    stats.update({
        "total": len(spirits),
        "listed": sum(1 for x in spirits.values() if x.get("listed")),
        "with_soul": sum(1 for x in spirits.values() if x.get("soul")),
        "with_skills": sum(1 for x in spirits.values() if x.get("skills")),
        "skill_rows": sum(len(x.get("skills") or []) for x in spirits.values()),
        "with_local_images": sum(1 for x in spirits.values()
                                 if str(x.get("avatar", "")).startswith("../")),
    })
    LIB.parent.mkdir(parents=True, exist_ok=True)
    tmp = LIB.with_name(LIB.name + ".tmp")
    try:
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, LIB)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    print(f"已补入隐藏库：#{sid} {entry['name']}｜{entry['attr']}｜"
          f"魂印 {len(entry['soulmarks'])} 版｜技能 {len(entry['skills'])} 条｜库内共 {len(spirits)} 只")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
