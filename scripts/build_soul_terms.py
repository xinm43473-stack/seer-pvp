#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""魂印专属名词词典：只搬运可溯源释义，不生成任何解释。

来源（按优先级）：
1. SeerAPI 术语表 `glossary_entry`（`scripts/fetch_glossary.py` 落盘，官方释义）
   - kind 1 专属效果名 / 2 异常状态 / 3 吸取体力 / 6 特殊机制 全部收录
   - kind 4 规则名词只收 4 字及以上（`回合类效果`、`技能先制`、`真实伤害` 等），
     1-3 字通用词（`以`/`转`/`合`/`当回合`/`己方`）不收，避免整段文字被划线
   - `待补` 占位条目丢弃
2. SeerAPI `battle_effect`（异常状态官方释义，术语表未收时补位）
3. 魂印原文自带定义：`名称：释义` 段（如 `帝君之赐：…`、`太阳牌：…`），
   逐字取自魂印文本，来源标记 inline

产物：data/derived/soul_terms.json

2026-12-03：单字专属名词（术语表 kind 1 里只有 1 个字的机制名）以前被 `len>=2`
一律丢掉，涂蝶的「幕」因此整段魂印查不到释义（只标出「白幕」）。现在改为白名单：
只有确认是独立机制名、且不会和别的词撞的单字才收（见 SINGLE_OK）。
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date
from pathlib import Path

from site_config import SEERAPI_BASE

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RAW = DATA / "seerapi_media" / "raw"
OUT = DATA / "derived/soul_terms.json"

# 官方术语表 kind 语义 → 三档名词解释类别（前端三色圆环切换）
#   ex     精灵专属名词：1 专属效果名（该精灵独有机制，如「神魂之器」）+ 魂印原文自带定义
#   eff    通用效果名词：2 异常状态 / 3 吸取体力 / 6 特殊机制（跨精灵通用效果）
#   timing 时点名词：5（回合开始时、登场时、被击败…）
#   kind 4 规则词（回合类效果、固定伤害、先制）仍不收：属语法性通用规则词，
#          在魂印里几乎逐句出现，划线无信息量。
KIND_CAT = {1: "ex", 2: "eff", 3: "eff", 6: "eff", 5: "timing"}
KIND_KEEP = set(KIND_CAT)
CAT_NAME = {"eff": "通用效果名词", "ex": "精灵专属名词", "timing": "时点名词"}
PLACEHOLDER = "待补"

# 单字专属名词白名单：术语表里 kind 1 只有 1 个字的条目，本身是独立机制名，
# 魂印里就是单字出现（涂蝶的「幕」、堕息·迹的「痕」、孤烛灯使的「烛」、4532 的「刻」、混元天尊的「辛」…）。
# 前端的匹配是「长词优先」交替式，所以「白幕」「谧夜之幕」「致命裂痕」不会被子串命中。
# 「起/承/转/合」是珀萝（4956）谋死链的四个单字阶段名（术语表 kind 1）。它们会撞上「回合」「转化」「转移」等常用词，
# 不能只靠普通交替正则；前端复用 SINGLE_TERM_GUARD（core.js / synergy_view_template.html）做上下文校验，构建归属表也走同一校验。
# 「刻」「辛」同理：core.js 与 build_soul_official.mjs 中的 SINGLE_TERM_GUARD/PREV 已限定只命中机制上下文
# （刻：排除立刻/刻印/刻度/爵刻/之刻；辛：排除辛克斯/辛之印记/辛之契约），全库魂印语料验证零误伤。
SINGLE_OK = {"幕", "痕", "烛", "曝", "仐", "叵", "乂", "卌", "卪", "讨", "起", "承", "转", "合", "刻", "辛"}
# 被刻意排除的单字（需同时在前端/归属脚本 SINGLE_TERM_GUARD 配好守卫后才能移出并加入 SINGLE_OK）
SINGLE_BLOCKED = set()

STOP_PREFIX = (
    "自身", "对手", "己方", "对方", "我方", "双方", "若", "则", "当", "每", "该", "此",
    "其", "且", "并", "同时", "如果", "否则", "以上", "以下", "所有", "每次", "每回合",
    "攻击", "技能", "属性", "能力", "体力", "伤害", "效果", "回合", "回合开始", "回合结束",
    "进入", "存在", "拥有", "获得", "消耗", "使用", "造成", "受到",
    "处于", "位于", "拥有", "携带", "视为", "视为处于",
)
# 换行/分号截断出来的通用词碎片，不能当成专属名词（原文列如 `…异常状态：…`）
STOP_SUFFIX = ("状态", "效果", "技能", "能力", "伤害", "体力", "精灵", "属性", "等级")
# 名字以这些结尾说明是被截断的半截词（`狩杀之`），丢弃
BAD_TAIL = ("之", "的", "与", "和", "或")
NAME_RE = re.compile(r"^([\u4e00-\u9fa5·]{2,8})[：:](.{8,})$")
CLEAN_RE = re.compile(r"\[sprite[^\]]*\]|\[color=[^\]]*\]|\[/color\]|\[/?b\]")
# SeerAPI analyze 文本里的术语锚点：`当回合结束后(329)` 的 `(329)` 是术语表 id 占位，
# 只作客户端划线锚点，正文本就含该词，渲染时一律删掉（见 rebuild_view.clean_soul）。
ANCHOR_RE = re.compile(r"[（(]\s*\d+\s*[)）]")
LEVEL_RE = re.compile(r"^\d+层$")


def clean(text: str) -> str:
    t = str(text or "")
    t = CLEAN_RE.sub("", t)
    t = ANCHOR_RE.sub("", t)                          # (329) 之类的术语锚点
    t = t.replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n")
    t = t.replace("{", "").replace("}", "")          # {吸取} → 吸取（原文术语标记）
    t = t.replace("\u3000", " ").replace("\xa0", " ")
    return t


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def souls() -> list[tuple[str, str]]:
    """所有可扫的魂印文本：(来源标签, 文本)。"""
    out: list[tuple[str, str]] = []

    media = load_json(DATA / "seerapi/spirit_media.json") or {}
    for sid, row in (media.get("spirits") or {}).items():
        for ver in row.get("soulmarks") or []:
            for field in ("formatted", "text", "desc"):
                if ver.get(field):
                    out.append((f"media:{sid}", clean(ver[field])))

    lib = load_json(DATA / "derived/spirit_library.json") or {}
    for sid, row in (lib.get("spirits") or {}).items():
        if row.get("soul"):
            out.append((f"library:{sid}", clean(row["soul"])))
        # 强化版可能只落在 soulmarks 里（库的 soul 字段还是老文本），
        # 不一起扫就会漏掉强化后新增的专属名词。
        for ver in row.get("soulmarks") or []:
            if isinstance(ver, dict) and ver.get("text"):
                out.append((f"library:{sid}:{ver.get('id')}", clean(ver["text"])))

    full = load_json(DATA / "seerapi/soul_full.json") or {}
    for sid, row in (full.get("souls") or {}).items():
        if row.get("text"):
            out.append((f"bwiki:{sid}", clean(row["text"])))

    pool = load_json(DATA / "bwiki/pool.json") or {}
    for row in (pool.get("elves") or []):
        if row.get("soul"):
            out.append((f"pool:{row.get('id')}", clean(row["soul"])))
    return out


def glossary_rows() -> list[dict]:
    """术语表原始行：优先读 data/seerapi/glossary.json（单文件），回退旧 raw 目录。"""
    doc = load_json(DATA / "seerapi/glossary.json")
    if isinstance(doc, dict) and isinstance(doc.get("entries"), list):
        return [r for r in doc["entries"] if isinstance(r, dict)]
    folder = RAW / "glossary_entry"
    if not folder.exists():
        raise SystemExit("缺 data/seerapi/glossary.json；先跑 python scripts/fetch_glossary.py")
    rows = []
    for path in sorted(folder.glob("*.json")):
        if not path.name.startswith("_"):
            rows.append(load_json(path) or {})
    return rows


def effect_rows() -> list[dict]:
    """异常状态表：优先 data/seerapi/battle_effects.json，回退旧 raw 目录。"""
    doc = load_json(DATA / "seerapi/battle_effects.json")
    if isinstance(doc, dict) and isinstance(doc.get("entries"), list):
        return [r for r in doc["entries"] if isinstance(r, dict)]
    rows = []
    for path in sorted((RAW / "battle_effect").glob("*.json")):
        rows.append(load_json(path) or {})
    return rows


def glossary_pets(row: dict) -> list[int]:
    """官方术语表一条记录里的精灵归属（兼容新缓存 pets 与旧缓存 pet 结构）。"""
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


def glossary_terms() -> tuple[dict[str, dict], dict[str, list[int]]]:
    terms: dict[str, dict] = {}
    owner_sets: dict[str, set[int]] = {}
    for row in glossary_rows():
        name = str(row.get("name") or "").strip()
        desc = str(row.get("desc") or "").strip()
        kind = row.get("kind")
        if not name or name == PLACEHOLDER or desc in ("", PLACEHOLDER):
            continue
        if not isinstance(kind, int):
            continue
        if kind in KIND_KEEP:
            keep = len(name) >= 2 or (name in SINGLE_OK and name not in SINGLE_BLOCKED)
        else:
            keep = False          # 4 规则词：语法性通用词，不在魂印里逐句划线
        if not keep:
            continue
        # 官方 kind=1 里夹着「该效果为回合类效果」这类通用句，它不是精灵专属名词；
        # 在数据分类阶段归回通用效果，前端不再靠显示层特判排除。
        cat = "eff" if (kind == 1 and re.match(r"^(该|此)", name)) else KIND_CAT[kind]
        if kind == 1 and cat == "ex":
            pets = glossary_pets(row)
            if pets:
                owner_sets.setdefault(name, set()).update(pets)
        # 同一名称可能多条（如「驱逐」同时有 kind 1 与 kind 6）：
        # 分类按 kind 1 专属名词优先保留 ex，不能因别的 kind 释义更长就把专属名词挤成通用效果；
        # 同分类内取长版释义，kind 1 优先于其它类时保留 kind 1 自身的官方专属释义。
        old = terms.get(name)
        if not old:
            terms[name] = {"d": desc, "s": "glossary", "k": kind, "c": cat}
        elif old.get("c") == "ex" and cat != "ex":
            continue
        elif cat == "ex" and old.get("c") != "ex":
            terms[name] = {"d": desc, "s": "glossary", "k": kind, "c": "ex"}
        elif len(desc) > len(old["d"]):
            terms[name] = {"d": desc, "s": "glossary", "k": kind, "c": old["c"]}

    for row in effect_rows():
        name = str(row.get("name") or "").strip()
        desc = str(row.get("desc") or "").strip()
        if name and desc and name not in terms:
            terms[name] = {"d": desc, "s": "battle_effect", "k": 0, "c": "eff"}
    owners = {
        name: sorted(pets)
        for name, pets in owner_sets.items()
        if name in terms and terms[name].get("c") == "ex" and pets
    }
    return terms, owners


def spirit_names() -> set[str]:
    lib = load_json(DATA / "derived/spirit_library.json") or {}
    return {str(v.get("name") or "").strip() for v in (lib.get("spirits") or {}).values()} - {""}


def inline_terms(terms: dict[str, dict], corpus: list[tuple[str, str]]) -> int:
    """从魂印原文的 `名称：释义` 段抽取，逐字引用，不改写。"""
    found: dict[str, list[tuple[str, int]]] = {}
    names = spirit_names()          # 精灵名不是名词，别当成术语
    for _src, text in corpus:
        for seg in re.split(r"[\n|;；]", text):
            seg = seg.strip()
            m = NAME_RE.match(seg)
            if not m:
                continue
            name, body = m.group(1).strip(), m.group(2).strip()
            name = name.replace("BUFF说明", "").replace("Buff说明", "").replace("buff说明", "").strip()
            name = name.rstrip("的")
            if name in terms or LEVEL_RE.match(name) or len(name) < 2:
                continue
            if name.startswith(STOP_PREFIX) or name.endswith(STOP_SUFFIX) or name.endswith(BAD_TAIL):
                continue
            if name in names:
                continue
            body = body.split("，若")[0].strip() if len(body) > 90 else body
            if len(body) < 8:
                continue
            found.setdefault(name, []).append((body, len(body)))

    added = 0
    for name, rows in found.items():
        best = max(rows, key=lambda x: x[1] if x[1] <= 140 else 0)
        terms[name] = {"d": best[0][:140], "s": "inline", "k": 0, "n": len(rows), "c": "ex"}
        added += 1
    return added


def main() -> None:
    terms, owners = glossary_terms()
    corpus = souls()
    inline = inline_terms(terms, corpus)

    # 覆盖率自检：词典能被多少条魂印命中
    texts = [t for _, t in corpus]
    hit = sum(1 for t in texts if any(name in t for name in terms))
    payload = {
        "generated_at": date.today().isoformat(),
        "source": {
            "glossary": f"{SEERAPI_BASE}/glossary_entry（SeerAPI 官方术语表，原文搬运）",
            "battle_effect": f"{SEERAPI_BASE}/battle_effect",
            "inline": "魂印原文 `名称：释义` 段（逐字引用，不改写）",
        },
        "cats": CAT_NAME,
        "rule": "只收可溯源释义；按官方术语表 kind 分三档：1 专属效果名→ex（精灵专属名词），"
                "2 异常状态／3 吸取体力／6 特殊机制→eff（通用效果名词），5 时点词→timing（时点名词）；"
                "`待补` 丢弃；4 规则词（回合类效果、固定伤害、先制…）属语法性通用词不收；"
                "1 字词只收白名单里的独立机制名（幕／痕／烛…），撞词的不收（刻／辛）；"
                "原文自带定义仅当名称未被术语表收录时补位，归 ex。"
                "owners 为官方术语表 kind=1 的 pet 归属（精灵 id 列表），ui 以此为准列出精灵专属名词。",
        "stats": {
            "terms": len(terms),
            "glossary": sum(1 for v in terms.values() if v["s"] == "glossary"),
            "battle_effect": sum(1 for v in terms.values() if v["s"] == "battle_effect"),
            "inline": inline,
            "ex": sum(1 for v in terms.values() if v.get("c") == "ex"),
            "eff": sum(1 for v in terms.values() if v.get("c") == "eff"),
            "timing": sum(1 for v in terms.values() if v.get("c") == "timing"),
            "owners": len(owners),
            "soul_texts": len(texts),
            "soul_texts_hit": hit,
        },
        "owners": owners,
        "terms": dict(sorted(terms.items())),
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    st = payload["stats"]
    print(f"soul_terms: {st['terms']} 条（术语表 {st['glossary']} / 异常状态 {st['battle_effect']} / 原文定义 {st['inline']}）")
    print(f"  分类：精灵专属 {st['ex']} / 通用效果 {st['eff']} / 时点 {st['timing']}")
    print(f"  魂印文本 {st['soul_texts']} 条，命中 {st['soul_texts_hit']} 条；{OUT.stat().st_size/1024:.0f}KB")
    freq = Counter()
    for t in texts:
        for name in terms:
            if name in t:
                freq[name] += 1
    print("  常见名词:", freq.most_common(8))


if __name__ == "__main__":
    main()
