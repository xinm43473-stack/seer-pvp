# -*- coding: utf-8 -*-
"""用最新模板 + 现有内联 DATA 重建单文件前端，并把 soul_tags 扩到全库。

这是「只改样式/逻辑」时的唯一正确入口：
- 现有 HTML 的 DATA 里是用户定制过的 218 只 / 21 体系 / 10 档评级，不能走 build_synergy_view.py。
- 模板与 HTML 同源（只差 DATA 行与行尾），所以「新模板 + 旧 DATA」可安全产出新 HTML。
- soul_tags：保留 nodes 的 media 主魂印标签，其余库精灵用 spirit_library 的魂印 id 反查补齐。

用法：python scripts/rebuild_view.py [--backup-dir DIR]
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

import systems_store
import viewdata

ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "references" / "spirit_synergy_view.html"
TPL = ROOT / "scripts" / "synergy_view_template.html"
LIB = ROOT / "data" / "derived" / "spirit_library.json"
MEDIA = ROOT / "data" / "seerapi" / "spirit_media.json"
INFO = ROOT / "data" / "seerapi" / "spirit_info.json"
SCHEMA = ROOT / "references" / "catalog" / "editor_schema.json"
TAG_RAW = ROOT / "data" / "seerapi_media" / "raw" / "soulmark_tag"
MARK_RAW = ROOT / "data" / "seerapi_media" / "raw" / "soulmark"
COMBO_RAW = ROOT / "data" / "seerapi_media" / "raw" / "element_type_combination"
SYSDIR = ROOT / "references" / "systems"
ROSTER = ROOT / "references" / "catalog" / "roster.json"
TERMS = ROOT / "data" / "derived" / "soul_terms.json"


def attr_type_map() -> dict:
    """属性名（去掉分隔符）→ element_type_combination id。

    单属性与双属性都在同一张表里，前端据此用「一枚组合图标」表示双属性，
    不必在两枚小图标之间留缝。
    """
    out: dict[str, int] = {}
    for path in sorted(glob.glob(str(COMBO_RAW / "*.json"))):
        d = json.load(open(path, encoding="utf-8"))
        name, tid = d.get("name"), d.get("id")
        if not name or not isinstance(tid, int):
            continue
        out[re.sub(r"[\s·・/、,，+]+", "", str(name))] = tid
    return out


def sync_editor_schema(payload: dict) -> str:
    """把 editor_schema.json 同步进内联 DATA。

    内联 schema 由历史构建脚本拼装，本脚本只换模板不动 DATA，于是改完
    editor_schema.json 会出现「inlined editor schema differs」。这里同步编辑器真正
    依赖的几块：fields（字段定义）、limits、schema_version、system_edit；
    terms/registries/scope/media_import 由别的来源拼装，保持原样。
    editable 跟着 fields 走，避免再出现「schema 里有字段、editable 里没有」的漂移。
    """
    editor = payload.get("editor")
    if editor is None:
        return "missing"
    inline = editor.get("schema") or {}
    disk = json.loads(SCHEMA.read_text(encoding="utf-8"))
    changed = []
    for key in ("schema_version", "fields", "limits", "system_edit", "system_fields"):
        if key in disk and inline.get(key) != disk[key]:
            inline[key] = disk[key]
            changed.append(key)
    editor["schema"] = inline
    extra = [k for k in (editor.get("editable") or []) if k in ("edge_state", "deletions")]
    editable = [f["key"] for f in (disk.get("fields") or [])] + extra
    dedup = []
    for k in editable:
        if k not in dedup:
            dedup.append(k)
    if editor.get("editable") != dedup:
        editor["editable"] = dedup
        changed.append("editable")
    return "updated(%s)" % ",".join(changed) if changed else "same"


def sync_spirit_profile(payload: dict) -> dict:
    """把 roster.json 的定位与备注注入 nodes。

    nodes 原先只有展示字段，classes/roles/note 从未注入，所以编辑器里定位是空的、
    图鉴也没有定位与备注可显示（2026-11-18 用户反馈）。这里按 id 对齐写入，
    浏览器里的 editors（localStorage 补丁）仍然优先于这里的基线值。
    """
    if not ROSTER.exists():
        return {"filled": 0}
    roster = json.loads(ROSTER.read_text(encoding="utf-8"))
    by_id = {}
    for row in roster.get("spirits") or []:
        try:
            by_id[int(row["id"])] = row
        except (KeyError, TypeError, ValueError):
            continue
    filled = 0
    for node in payload.get("nodes") or []:
        try:
            sid = int(node.get("id"))
        except (TypeError, ValueError):
            continue
        row = by_id.get(sid)
        if not row:
            continue
        classes = [str(x).strip() for x in (row.get("classes") or []) if str(x).strip()]
        roles = [str(x).strip() for x in (row.get("roles") or []) if str(x).strip()]
        note = str(row.get("note") or "").strip()
        if (node.get("classes") or []) != classes or (node.get("roles") or []) != roles \
                or (node.get("note") or "") != note:
            node["classes"] = classes
            node["roles"] = roles
            node["note"] = note
            filled += 1
    return {"filled": filled, "roster": len(by_id)}


SOUL_MARK_RE = re.compile(r"[ \t]*\[sprite[^\]]*\]", re.I)
SOUL_COLOR_RE = re.compile(r"[ \t]*\[/?color[^\]]*\]", re.I)
# SeerAPI analyze 文本的术语锚点：`当回合结束后(329)`。括号里是术语表条目 id，
# 客户端拿来给该词加下划线；正文本身已经写了这个词，页面上只会显示成一段不明数字，
# 所以一律删掉（2026-12-03 涂蝶 4861 的 `(329)`＝术语表「回合结束后」）。
SOUL_ANCHOR_RE = re.compile(r"[（(]\s*\d+\s*[)）]")


def strip_soul_versions(payload: dict) -> dict:
    """清掉节点上的魂印版本字段（前端只显示最新一版，2026-11-20 用户口径）。

    曾经这里会补 `soul_prev`／`soul_prev_id`／`advance`，让图鉴出「强化前／强化后」
    开关；开关已删，这三个字段只剩包袱：留着会被误读成「还有一版没显示」。
    `advance_forms.json` 保留在 catalog 里作口径记录（哪 22 只用强化后的魂印／种族值）。
    """
    removed = 0
    for node in payload.get("nodes") or []:
        for key in ("soul_prev", "soul_prev_id", "advance"):
            if key in node:
                node.pop(key, None)
                removed += 1
    return {"stripped": removed}


def clean_soul(text: str) -> str:
    """去掉魂印里的 BWIKI 图标标记（[sprite name=dot1] 之类）与术语锚点。

    图标是分条标记，页面上会原样显示成一段乱码，所以换成换行保留分条结构；
    顺手去掉 [color] 标签、`(329)` 这类术语锚点、折叠多余空行。幂等，可反复跑。
    """
    s = SOUL_MARK_RE.sub("\n", str(text or ""))
    s = SOUL_COLOR_RE.sub("", s)
    s = SOUL_ANCHOR_RE.sub("", s)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    return s


def soul_dirty(text: str) -> bool:
    """魂印文本是否需要过 clean_soul（有标记/锚点，或有多余空行）。"""
    if not isinstance(text, str) or not text:
        return False
    return bool(SOUL_MARK_RE.search(text) or SOUL_COLOR_RE.search(text)
                or SOUL_ANCHOR_RE.search(text)) or clean_soul(text) != text


def sanitize_soul_markup(payload: dict) -> dict:
    """清洗显示层与资料层的魂印标记，并把结果写回三个数据文件。

    nodes（218 只主列表）、library（1978 只隐藏源）、media（230 只资料层）都带
    魂印原文：既有 BWIKI 的 `[sprite name=dotN]` 分条图标，也有 SeerAPI analyze
    文本里的术语锚点 `(329)`（2026-12-03 涂蝶页面上那段不明数字）。都会在页面上
    原样显示，所以统一走 clean_soul。
    """
    def scrub(row: dict) -> int:
        """一只精灵的所有魂印文本字段：nodes 有 soul／soul_mark，资料层多一个 soulmark_text，
        各版本的正文都在 soulmarks[]／soul[] 里（text／desc／formatted）。"""
        n = 0
        for key in ("soul", "soul_mark", "soulmark_text"):
            val = row.get(key)
            if soul_dirty(val):
                row[key] = clean_soul(val)
                n += 1
        for key in ("soulmarks", "soul"):
            for mk in row.get(key) or []:
                if not isinstance(mk, dict):
                    continue
                for field in ("text", "desc", "formatted"):
                    if soul_dirty(mk.get(field)):
                        mk[field] = clean_soul(mk[field])
                        n += 1
        return n

    touched_nodes = 0
    for row in payload.get("nodes") or []:
        touched_nodes += 1 if scrub(row) else 0

    touched_lib = 0
    lib_rows = (payload.get("library") or {}).get("spirits") or []
    for row in lib_rows:
        touched_lib += 1 if scrub(row) else 0

    touched_media = 0
    media_rows = (payload.get("media") or {}).get("spirits") or {}
    for row in (media_rows.values() if isinstance(media_rows, dict) else media_rows):
        if isinstance(row, dict) and scrub(row):
            touched_media += 1

    # 落回数据层，避免下次从磁盘重建时又带回来（三个文件都按同一条规则清）
    def rewrite(path: Path) -> int:
        if not path.exists():
            return 0
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return 0
        changed = 0
        for row in (doc.get("spirits") or {}).values():
            if isinstance(row, dict) and scrub(row):
                changed += 1
        if changed:
            path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        return changed

    lib_changed = rewrite(LIB)
    media_changed = rewrite(MEDIA)
    info_changed = rewrite(INFO)
    print("soul markup: nodes", touched_nodes, "| library", touched_lib, "| media", touched_media,
          "| 写回 library.json", lib_changed, "media.json", media_changed, "info.json", info_changed)
    return {"nodes": touched_nodes, "library": touched_lib, "media": touched_media}


def sync_library(payload: dict) -> str:
    """按 data/derived/spirit_library.json 重建内联库（成员 + 每行内容）。

    2026-11-30：以前只同步技能，库成员永远停在构建时的 1977 只——新入库的精灵
    （ingest_pets.py 写入）进不了页面。这里以磁盘为准：已有行保持原顺序，新行按 id 追加。
    """
    if not LIB.exists():
        return "missing"
    try:
        doc = json.loads(LIB.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "unreadable"
    rows = doc.get("spirits") or {}
    if not isinstance(rows, dict) or not rows:
        return "empty"
    lib = payload.setdefault("library", {})
    cur = lib.get("spirits") or []
    order = [str(x.get("id")) for x in cur]
    seen = set(order)
    extra = sorted((k for k in rows if k not in seen), key=lambda s: int(s) if s.isdigit() else 0)
    merged = [rows[k] for k in order if k in rows] + [rows[k] for k in extra]
    lib["spirits"] = merged
    lib["total"] = len(merged)                    # 与 spirits 同源，避免 1977/1978 打架
    lib["stats"] = doc.get("stats") or lib.get("stats")
    if isinstance(lib.get("stats"), dict):
        lib["stats"]["total"] = len(merged)
    if len(merged) != len(cur):
        return "%d -> %d" % (len(cur), len(merged))
    if extra:
        return "+%d" % len(extra)
    return "same"


def sync_race(payload: dict) -> str:
    """把 base_stats 补进六维表：资料层没有的，用库行自带的 base_stats。"""
    race = payload.setdefault("race", {})
    rows = dict((payload.get("media") or {}).get("spirits") or {})
    # 新入库精灵不进 media（media 只服务主表可编辑精灵），base_stats 存在库行里
    for row in (payload.get("library") or {}).get("spirits") or []:
        if isinstance(row.get("base_stats"), dict):
            rows.setdefault(str(row.get("id")), {"base_stats": row["base_stats"]})
    added = 0
    for sid, row in rows.items():
        key = str(sid)
        if key in race:
            continue
        bs = row.get("base_stats") or {}
        vals = [bs.get("hp"), bs.get("atk"), bs.get("def"),
                bs.get("sp_atk"), bs.get("sp_def"), bs.get("spd"), bs.get("total")]
        if all(isinstance(v, (int, float)) for v in vals[:6]):
            race[key] = vals
            added += 1
    return "+%d" % added if added else "same"


def sync_soul_tags(payload: dict) -> str:
    """库行自带 tags 的（新收精灵）补进 soul_tags，前端筛选／标签浮层才认。"""
    tags = payload.setdefault("soul_tags", {})
    added = 0
    for row in (payload.get("library") or {}).get("spirits") or []:
        key = str(row.get("id"))
        if key in tags:
            continue
        vals = row.get("tags")
        if isinstance(vals, list) and vals:
            tags[key] = [str(x) for x in vals]
            added += 1
    return "+%d" % added if added else "same"


def sync_library_skills(payload: dict) -> dict:
    """把 data/derived/spirit_library.json 的技能行同步进内联库。

    build_synergy_view.py 负责整体注入 library 层，但它依赖已删除的 raw 抓取层；
    补抓脚本（fetch_missing_skills.py）改的是 spirit_library.json，若不同步，
    页面里这些精灵的技能表仍是空的（2026-11-18 「无限自由没有技能」即此）。
    只覆盖「库里有非空技能」的条目，空值一律保留内联原样。
    """
    rows = (payload.get("library") or {}).get("spirits") or []
    if not isinstance(rows, list) or not LIB.exists():
        return {"filled": 0, "skipped": 0}
    src = json.loads(LIB.read_text(encoding="utf-8")).get("spirits") or {}
    filled = 0
    for row in rows:
        key = str(row.get("id"))
        fresh = (src.get(key) or {}).get("skills") or []
        if fresh and row.get("skills") != fresh:
            row["skills"] = fresh
            filled += 1
    return {"filled": filled, "skipped": len(rows) - filled}


def soul_tags_by_library(payload: dict) -> dict:
    """全库魂印标签：先按魂印 id → 标签名建表，再用 spirit_library 的魂印反查。"""
    names: dict[int, str] = {}
    for path in sorted(glob.glob(str(TAG_RAW / "*.json"))):
        d = json.load(open(path, encoding="utf-8"))
        if isinstance(d.get("id"), int) and d.get("name"):
            names[d["id"]] = d["name"]

    mark_tags: dict[str, list[str]] = {}
    for path in glob.glob(str(MARK_RAW / "*.json")):
        d = json.load(open(path, encoding="utf-8"))
        ids = sorted({int(x["id"]) for x in (d.get("tag") or [])
                      if isinstance(x, dict) and isinstance(x.get("id"), int)})
        tags = [names[x] for x in ids if x in names]
        if tags:
            mark_tags[str(d.get("id"))] = tags

    tags = dict(payload.get("soul_tags") or {})
    if LIB.exists():
        try:
            lib = json.loads(LIB.read_text(encoding="utf-8")).get("spirits") or {}
        except (OSError, json.JSONDecodeError):
            lib = {}
    else:
        # 2026-11-30：库文件缺失时以前直接 open() 崩掉；这里退回内联已有的标签。
        lib = {}
    for sid, row in lib.items():
        if str(sid) in tags:
            continue
        marks = row.get("soulmarks") or []
        for pick in [x for x in marks if x.get("primary")] + marks:
            hit = mark_tags.get(str(pick.get("id")))
            if hit:
                tags[str(sid)] = hit[:8]
                break
    return tags


def sync_systems(payload: dict, only_existing: bool = False) -> dict:
    """把 references/systems/ 的单体系文件同步进内联 DATA。

    全量模式（默认）：DATA.systems 与 references/systems/ 目录严格对齐（项数以目录为准），
    并重算 edges 与统计，否则「体系管理」只看到前端内联的旧快照，比文件夹少。
    只覆盖模式（--only-existing-systems）：保留内联现有条目，仅替换同名内容。
    """
    if not SYSDIR.is_dir():
        print("WARN: references/systems/ 不存在，跳过体系同步（保留前端现有体系）")
        return {"systems": 0, "edges": 0, "added": 0, "updated": 0}
    info = systems_store.scan_dir(SYSDIR)
    systems = info["systems"]
    # 2026-11-26 用户口径：体系的名字与数量只由目录里的实际文件决定，元信息与展示顺序
    # 在 references/catalog/systems_meta.json；目录空了就按空处理，不再沿用旧前端快照。
    if info["legacy_index"]:
        print("WARN: references/systems/index.json 已不再读取，建议删掉")
    if info["keyless"]:
        print("WARN: 这些体系文件没有 key，会被忽略：", "、".join(info["keyless"]))
    if info["unindexed"]:
        print("WARN: %d 个体系不在展示顺序里，按文件名排到最后：%s"
              % (len(info["unindexed"]), "、".join(info["unindexed"])))
    if not info["meta"]:
        print("WARN: 找不到 references/catalog/systems_meta.json（缺少命名规则／证据等级等元信息）")
    if not systems:
        print("WARN: references/systems/ 里没有体系文件 —— 前端体系按目录清空（原内容见本次备份）")
    by_key = {str(s.get("key")): s for s in systems}
    current = payload.get("systems") or []

    if only_existing:
        updated = 0
        for i, s in enumerate(current):
            hit = by_key.get(str(s.get("key")))
            if hit is not None and hit != s:
                current[i] = hit
                updated += 1
        return {"systems": len(current), "edges": len(payload.get("edges") or []),
                "added": 0, "updated": updated}

    # 前端原有顺序在前（用户口径），其余按 index.json 顺序补在后面
    ordered, seen = [], set()
    for s in current:
        key = str(s.get("key"))
        if key in by_key and key not in seen:
            ordered.append(by_key[key])
            seen.add(key)
    added = 0
    for s in systems:
        key = str(s.get("key"))
        if key not in seen:
            ordered.append(s)
            seen.add(key)
            added += 1
    updated = sum(1 for s in current if str(s.get("key")) in by_key and by_key[str(s.get("key"))] != s)
    payload["systems"] = ordered

    # 显式边清单跟着体系走（前端「关系联动编辑」以它为基线）
    edges = []
    for s in ordered:
        meta_map = s.get("edge_meta") or {}
        for pair in (s.get("chain_edges") or []):
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                continue
            a, b = pair
            meta = meta_map.get("%s-%s" % (a, b)) or {}
            edges.append({
                "system_key": str(s.get("key")),
                "system_name": str(s.get("name") or s.get("key")),
                "a": int(a), "b": int(b),
                "type": meta.get("type") or "resource",
                "note": str(meta.get("note") or "").strip(),
            })
    payload["edges"] = edges

    stats = payload.setdefault("stats", {})
    stats["systems"] = len(ordered)
    stats["explicit_edges"] = len(edges)
    kinds = {}
    for s in ordered:
        kinds[str(s.get("kind") or "未分类")] = kinds.get(str(s.get("kind") or "未分类"), 0) + 1
    stats["kinds"] = kinds
    # 资料层与归档计数跟着内联数据走：media 只在删精灵/改体系时变，别让它留在旧值上误导接手人。
    media = payload.get("media") or {}
    mstats = media.get("stats") or {}
    stats["media_spirits"] = len(media.get("spirits") or {})
    if mstats.get("images") is not None:
        stats["media_images"] = mstats["images"]
    if mstats.get("skills") is not None:
        stats["media_skills"] = mstats["skills"]
    fa_path = ROOT / "references" / "catalog" / "full_audit.json"
    if fa_path.exists():
        try:
            fa = json.loads(fa_path.read_text(encoding="utf-8"))
            if isinstance(fa.get("stats"), dict) and fa["stats"].get("conflicts") is not None:
                stats["audit_conflicts"] = fa["stats"]["conflicts"]
        except (OSError, json.JSONDecodeError):
            pass
    leads_path = ROOT / "references" / "catalog" / "historical_leads.json"
    if leads_path.exists():
        try:
            leads = json.loads(leads_path.read_text(encoding="utf-8"))
            stats["archived_leads"] = len(leads.get("items") or [])
        except (OSError, json.JSONDecodeError):
            pass
    chain_path = ROOT / "references" / "catalog" / "chain_audit.json"
    if chain_path.exists():
        try:
            chain = json.loads(chain_path.read_text(encoding="utf-8"))
            stats["verified_pairs"] = len(chain.get("verified_pairs") or [])
            stats["verified_synergies"] = len(chain.get("items") or [])
        except (OSError, json.JSONDecodeError):
            pass
    return {"systems": len(ordered), "edges": len(edges), "added": added, "updated": updated}


def sync_media(payload: dict) -> str:
    """data/seerapi/spirit_media.json → 内联 DATA.media。

    2026-12-02：以前只有禁跑的 build_synergy_view.py 会写媒体层，补抓/入库后
    常规重建不会更新，check_roster 还会因「两处不一致」报错。这里按同一套短键
    结构重算，每次重建都跟磁盘对齐。
    """
    path = ROOT / "data" / "seerapi" / "spirit_media.json"
    if not path.exists():
        return "missing"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "unreadable"
    out: dict[str, dict] = {}
    for key, s in (doc.get("spirits") or {}).items():
        soul_rows = [{
            "id": r.get("id"), "text": r.get("text", ""), "desc": r.get("desc", ""),
            "formatted": r.get("formatted", ""), "field": r.get("source_field", ""),
            "primary": bool(r.get("is_primary")), "tags": r.get("tags", []),
            "api": r.get("api_url", ""),
        } for r in s.get("soulmarks", [])]
        skill_rows = []
        for r in s.get("skills", []):
            effect = "；".join(str(x).strip() for x in (r.get("effects") or []) if str(x).strip())[:300]
            desc = str(r.get("info") or "").strip()[:120]
            if not effect and desc and not r.get("effects"):
                effect, desc = desc, ""
            skill_rows.append({
                "id": r.get("id"), "n": r.get("name", ""), "p": r.get("power"),
                "pp": r.get("max_pp"), "pr": r.get("priority"),
                "cat": r.get("category", ""), "t": r.get("type", ""),
                "icon": r.get("type_icon", ""),
                "f": int(bool(r.get("is_fifth"))), "a": int(bool(r.get("is_advanced"))),
                "sp": int(bool(r.get("is_special"))), "lv": r.get("learning_level"),
                "e": effect, "d": desc, "api": r.get("api_url", ""),
            })
        out[str(key)] = {
            "name": s.get("name", ""), "rid": s.get("resource_id"),
            "type": (s.get("type") or {}).get("name", ""),
            "images": s.get("images", {}), "soul": soul_rows,
            "skills": skill_rows, "api": s.get("api_url", ""),
        }
    before = len((payload.get("media") or {}).get("spirits") or {})
    payload["media"] = {
        "status": doc.get("status", "placeholder"),
        "generated_at": doc.get("generated_at", ""),
        "source": doc.get("source", {}),
        "asset_root": doc.get("asset_root", "../assets/seerapi"),
        "field_policy": doc.get("field_policy", {}),
        "stats": doc.get("stats", {}),
        "spirits": out,
    }
    return "%d -> %d" % (before, len(out))


def sync_terms(payload: dict) -> str:
    """把 data/derived/soul_terms.json 同步进内联 DATA.terms。

    2026-11-30：名词表以前只由 build_synergy_view 注入，重建页面不会更新它——
    新术语（天机／洞天机）抓下来后页面仍是旧表。这里按 soul_terms.json 整块覆盖。

    注意**内联格式是数组** `[释义, 来源码, 类别]`（来源 g 术语表／b 异常状态／i 魂印原文，
    类别 ex 专属／eff 通用／timing 时点），不是 soul_terms.json 里的对象——前端
    `TERM_DATA[name][2]` 直接取类别，check_roster 也按这个格式校验。
    """
    if not TERMS.exists():
        return "missing"
    try:
        doc = json.loads(TERMS.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "unreadable"
    src_code = {"glossary": "g", "battle_effect": "b", "inline": "i"}
    terms: dict[str, list] = {}
    for name, row in (doc.get("terms") or {}).items():
        if not isinstance(row, dict):
            continue
        desc = str(row.get("d") or "").strip()
        if not desc:
            continue
        cat = row.get("c") if row.get("c") in ("ex", "eff", "timing") else "ex"
        terms[str(name)] = [desc, src_code.get(str(row.get("s")), "g"), cat]

    inline = payload.get("terms") or {}
    merged = dict(inline)
    merged["terms"] = terms
    merged["cats"] = doc.get("cats") or inline.get("cats")
    merged["rule"] = doc.get("rule") or inline.get("rule")
    merged["generated_at"] = doc.get("generated_at") or inline.get("generated_at")
    merged["stats"] = dict(doc.get("stats") or {}, terms=len(terms))
    changed = [k for k in ("terms", "cats", "rule", "stats") if inline.get(k) != merged.get(k)]
    if not changed:
        return "same"
    payload["terms"] = merged
    return "updated(%s)" % ",".join(changed)


def main() -> int:
    ap = argparse.ArgumentParser(description="用模板重建单文件前端（保留内联 DATA）")
    ap.add_argument("--backup-dir", default=None,
                    help="备份目录，默认 dist/backups（带时间戳，保留最近 5 份）")
    ap.add_argument("--no-sync-systems", action="store_true",
                    help="不从 references/systems/ 同步体系（默认会全量同步）")
    ap.add_argument("--only-existing-systems", action="store_true",
                    help="只替换同名体系，不把单文件里多出来的体系补进前端（旧口径）")
    args = ap.parse_args()

    # 2026-11-20：备份改到 dist/backups 并按时间戳命名。
    # 原来写系统临时目录 + 固定文件名：①每次覆盖成「上一次的产物」，回滚根本拿不到旧版；
    # ②temp 会被系统清理（当晚就没了，想要 11-19 的版本已经找不到）。现在每次重建都留一份。
    backup_dir = Path(args.backup_dir or (ROOT / "dist" / "backups"))
    backup_dir.mkdir(parents=True, exist_ok=True)
    bak = backup_dir / time.strftime("backup-%Y%m%d-%H%M%S.html")
    shutil.copyfile(HTML, bak)
    for old_bak in sorted(backup_dir.glob("backup-*.html"))[:-5]:
        old_bak.unlink(missing_ok=True)
    print("backup ->", bak, "| 保留", len(list(backup_dir.glob("backup-*.html"))), "份")

    payload = viewdata.read(HTML)

    # 这三项前端都不读，只是旧版内联数据里的死键（且带已废弃的统计）
    for _dead in ("chain_stats", "chain_rule", "evidence_grades"):
        payload.pop(_dead, None)
    print("nodes", len(payload.get("nodes", [])), "systems", len(payload.get("systems", [])))
    if args.no_sync_systems:
        print("systems sync: skipped")
    else:
        info = sync_systems(payload, only_existing=args.only_existing_systems)
        print("systems sync:", info["systems"], "systems /", info["edges"], "edges",
              "| 新增", info["added"], "更新", info["updated"], "| from", SYSDIR.name + "/")

    # 总数一律按实际节点重算：stats.spirits 长期停在 227（旧快照），名册 CSV 也是 227，
    # check_roster 又拿 CSV 当基准，于是 218 的现状永远查不出来（2026-11-30 体检发现）。
    stats = payload.setdefault("stats", {})
    stats["spirits"] = len(payload.get("nodes") or [])
    print("stats.spirits:", stats["spirits"])

    # 2026-11-18：顶部「精选拉取」改为「备注」开关，前端不再读这个字段；
    # 数据层 references/catalog/pull_selection.json 保留，将来要恢复功能再挂回按钮。
    payload.pop("pull_selection", None)
    print("editor schema sync:", sync_editor_schema(payload))
    print("soul terms sync:", sync_terms(payload))
    print("spirit profile sync:", sync_spirit_profile(payload))
    print("media sync:", sync_media(payload))
    print("library sync:", sync_library(payload))
    print("race sync:", sync_race(payload))
    print("soul tags sync:", sync_soul_tags(payload))
    print("library skills sync:", sync_library_skills(payload))
    sanitize_soul_markup(payload)
    print("soul versions:", strip_soul_versions(payload))
    payload["build"] = time.strftime("%Y-%m-%d %H:%M")   # 页头显示，便于确认看到的是哪一版

    before = len(payload.get("soul_tags") or {})
    payload["soul_tags"] = soul_tags_by_library(payload)
    # 2026-11-15：data/seerapi_media/raw（160MB 原始抓取层）已按用户要求删除。
    # attr_types / soul_tags 本来就是内联进前端的成品层，缺 raw 时必须以 payload 为准，
    # 否则重建一次页面会把 139 个属性图标映射清空。raw 存在时仍可增量补全。
    fresh = attr_type_map()
    merged = dict(payload.get("attr_types") or {})
    merged.update(fresh)
    payload["attr_types"] = merged
    print("soul_tags", before, "->", len(payload["soul_tags"]),
          "| attr_types", len(payload["attr_types"]), "(raw 补全", len(fresh), ")")

    tpl = io.open(TPL, encoding="utf-8", newline="").read()
    try:
        out = viewdata.build(tpl, payload)
    except viewdata.ViewDataError as exc:
        raise SystemExit(f"{exc}；拒绝重建")
    viewdata.write(HTML, out)
    print("written", HTML, os.path.getsize(HTML), "chars", len(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
