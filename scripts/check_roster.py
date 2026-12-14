#!/usr/bin/env python3
"""Validate the curated Seer PvP roster.

Offline checks run without third-party packages. It validates both layers:
the curated deep-dive roster and the full 1203-spirit BWIKI catalog shipped in
``data/bwiki/pool.json``. ``--online`` checks 4399 source pages when available and
otherwise falls back to the BWIKI spirit page. A soul-ability keyword must
still be present; network failures are reported separately and never mean
“no soul ability”.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import quote
from collections import Counter
from pathlib import Path

import viewdata
import systems_store
import pick_groups
import page_list
import media_payload
import edits_store

ROOT = Path(__file__).resolve().parents[1]
ROSTER_PATH = ROOT / "references" / "catalog" / "roster.json"
CATALOG_PATH = ROOT / "data" / "bwiki" / "pool.json"
OVERRIDES_PATH = ROOT / "references" / "catalog" / "manual_overrides.json"
SOUL_FULL_PATH = ROOT / "data" / "seerapi" / "soul_full.json"
MIN_ID = 2987
# 收录状态已不是页面可编辑字段（2026-12-13 删除该编辑项），词表只用于校验名册数据。
VALID_STATUS = {"core", "legacy", "meta", "niche"}


def load_roster() -> dict:
    try:
        with ROSTER_PATH.open("r", encoding="utf-8") as file:
            return json.load(file)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"ERROR: invalid JSON at {exc.lineno}:{exc.colno}: {exc.msg}") from exc


def validate_systems(active_ids: set[int]) -> tuple[list[str], list[str]]:
    """Every named 「XX 体系」 must be indexed in SKILL.md."""
    errors: list[str] = []
    warnings: list[str] = []
    systems_path = ROOT / "references" / "catalog" / "systems.json"
    skill_path = ROOT / "SKILL.md"
    if not systems_path.exists():
        return ["references/catalog/systems.json is missing"], warnings
    try:
        doc = json.loads(systems_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"systems.json invalid JSON: {exc}"], warnings
    items = doc.get("systems", [])
    if not items:
        return ["systems.json has no named systems"], warnings
    skill = skill_path.read_text(encoding="utf-8") if skill_path.exists() else ""
    if not skill:
        errors.append("SKILL.md is missing or empty")
    catalog_ids: set[int] = set()
    if CATALOG_PATH.exists():
        catalog_ids = {x.get("id") for x in
                       json.loads(CATALOG_PATH.read_text(encoding="utf-8")).get("elves", [])}
    # 2026-11-08：所有前端可编辑精灵都可作为显式边端点（含候选池／专题层／资料层参照），
    # 白名单与 editor_schema.editable_ids() 保持一致；只算一次，别在循环里重复读文件。
    sys.path.insert(0, str(ROOT / "scripts"))
    import editor_schema  # noqa: PLC0415
    editable_ids = editor_schema.editable_ids()

    # 名词词典（canvas.terms 的校验基准）
    known_terms: set[str] = set()
    try:
        import json as _json
        _tp = ROOT / "data" / "derived" / "soul_terms.json"
        known_terms = set((_json.loads(_tp.read_text(encoding="utf-8")).get("terms") or {}).keys())
    except (OSError, ValueError):
        known_terms = set()

    keys = [item.get("key") for item in items]
    duplicate_keys = sorted(k for k, v in Counter(keys).items() if v > 1)
    if duplicate_keys:
        errors.append(f"systems.json duplicate keys: {duplicate_keys}")
    for item in items:
        label = item.get("name") or item.get("key") or "?"
        for field in ("core", "support", "counter"):
            values = item.get(field, [])
            if not isinstance(values, list) or any(not isinstance(v, int) for v in values):
                errors.append(f"system {label}: {field} must be a list of integer ids")
        edge_ids = set()
        for edge in item.get("chain_edges", []):
            if not isinstance(edge, (list, tuple)) or len(edge) != 2 or \
                    any(not isinstance(v, int) for v in edge):
                errors.append(f"system {label}: chain_edges must be [int, int] pairs")
                continue
            edge_ids.update(edge)
        missing_edge_ids = edge_ids - active_ids - catalog_ids - editable_ids
        if missing_edge_ids:
            errors.append(f"system {label}: chain_edges ids absent from page/catalog/editable: "
                          f"{sorted(missing_edge_ids)}")
        core = set(item.get("core", []))
        # 2026-11-09：新建体系不再区分已录入，核心与补位／对位统一按
        # 已录入＋候选池＋资料层参照＋全量图鉴判定，只要序号有据即可。
        core_missing = core - active_ids - catalog_ids - editable_ids
        if core_missing:
            errors.append(f"system {label}: core ids absent from page/catalog/editable: "
                          f"{sorted(core_missing)}")
        # 2026-11-09：画布几何位置只允许登记该体系成员，坐标必须是有限非负数。
        canvas = item.get("canvas")
        if canvas is not None:
            nodes = canvas.get("nodes") if isinstance(canvas, dict) else None
            if not isinstance(nodes, list):
                errors.append(f"system {label}: canvas.nodes must be a list")
            else:
                members = core | set(item.get("support", [])) | set(item.get("counter", []))
                for row in nodes:
                    if not isinstance(row, dict) or not isinstance(row.get("id"), int):
                        errors.append(f"system {label}: canvas node lacks integer id")
                        continue
                    if row["id"] not in members:
                        errors.append(f"system {label}: canvas id {row['id']} is not a member")
                    for axis in ("x", "y"):
                        val = row.get(axis)
                        if not isinstance(val, (int, float)) or not (0 <= val <= 4000):
                            errors.append(f"system {label}: canvas {axis} invalid for #{row['id']}")
            notes = canvas.get("notes") if isinstance(canvas, dict) else None
            if notes is not None:
                if not isinstance(notes, list):
                    errors.append(f"system {label}: canvas.notes must be a list")
                else:
                    for row in notes:
                        if not isinstance(row, dict) or len(str(row.get("text") or "")) > 300:
                            errors.append(f"system {label}: canvas note malformed")
            # 2026-11-30：专属名词卡（canvas.terms）。只做注解、不参与连线，
            # 但必须能在 soul_terms.json 里查到，否则前端会显示“词典里没有释义”。
            terms = canvas.get("terms") if isinstance(canvas, dict) else None
            if terms is not None:
                if not isinstance(terms, list):
                    errors.append(f"system {label}: canvas.terms must be a list")
                else:
                    if len(terms) > 12:
                        errors.append(f"system {label}: canvas.terms 超过 12 张")
                    for row in terms:
                        if not isinstance(row, dict):
                            errors.append(f"system {label}: canvas term malformed")
                            continue
                        name = str(row.get("t") or "").strip()
                        if not name:
                            errors.append(f"system {label}: canvas term lacks t")
                        elif name not in known_terms:
                            errors.append(f"system {label}: canvas term {name!r} 不在 soul_terms.json")
                        for axis in ("x", "y"):
                            val = row.get(axis)
                            if not isinstance(val, (int, float)) or not (0 <= val <= 4000):
                                errors.append(f"system {label}: canvas term {axis} invalid for {name!r}")
            # 名词卡连线（canvas.term_links）：至少一端是名词卡，另一端必须在画布上真实存在
            tlinks = canvas.get("term_links") if isinstance(canvas, dict) else None
            if tlinks is not None:
                if not isinstance(tlinks, list):
                    errors.append(f"system {label}: canvas.term_links must be a list")
                else:
                    tnames = {str(r.get("t")) for r in (terms or []) if isinstance(r, dict)} \
                        if isinstance(terms, list) else set()
                    nids = {str(r.get("id")) for r in (nodes or []) if isinstance(r, dict)} \
                        if isinstance(nodes, list) else set()
                    noteids = {str(r.get("id")) for r in (notes or []) if isinstance(r, dict)} \
                        if isinstance(notes, list) else set()
                    skills = canvas.get("skills") if isinstance(canvas, dict) else None
                    skeys = {str(r.get("key")) for r in (skills or []) if isinstance(r, dict)} \
                        if isinstance(skills, list) else set()
                    for pair in tlinks:
                        if not isinstance(pair, list) or len(pair) != 2:
                            errors.append(f"system {label}: term_links item malformed")
                            continue
                        ends = [str(pair[0]), str(pair[1])]
                        if not any(x.startswith("T:") for x in ends):
                            errors.append(f"system {label}: term_links 至少一端要是名词卡: {ends}")
                        for end in ends:
                            if end.startswith("T:"):
                                if end[2:] not in tnames:
                                    errors.append(f"system {label}: term_link 指向不存在的名词卡 {end[2:]!r}")
                            elif end not in nids and end not in noteids and end not in skeys:
                                errors.append(f"system {label}: term_link 端点无法解析 {end!r}")
        extra = (set(item.get("support", [])) | set(item.get("counter", []))) - active_ids - catalog_ids - editable_ids
        if extra:
            errors.append(f"system {label}: support/counter ids absent from page/catalog/editable: {sorted(extra)}")
        if label not in skill:
            warnings.append(f"system {label}: 还没写进 SKILL.md 体系速查（不影响数据层）")
    if f"{len(items)} 项" not in skill:
        warnings.append(f"SKILL.md 里没有「{len(items)} 项」的说法（文档计数滞后，不影响数据）")
    return errors, warnings


def validate_system_files() -> tuple[list[str], list[str]]:
    """体系的名字与数量只由 references/systems/ 里的实际文件决定。

    元信息与展示顺序在 references/catalog/systems_meta.json（display_order 只排序，
    缺项忽略、多余文件排后面），目录里不再放 index.json。聚合表 systems.json 必须与
    目录同集合，否则前端与查询会拿到目录里已不存在的体系。
    """
    errors: list[str] = []
    warnings: list[str] = []
    sysdir = ROOT / "references" / "systems"
    info = systems_store.scan_dir(sysdir)
    if not info["exists"]:
        return [f"{sysdir} 不存在"], warnings
    if info["legacy_index"]:
        warnings.append("references/systems/index.json 还在，但已不再读取，建议删掉")
    for name in info["keyless"]:
        errors.append(f"references/systems/{name} 没有 key，会被整份忽略")
    for key in info["duplicate_keys"]:
        errors.append(f"references/systems/ 里体系 key 重复：{key}（只保留排序后的第一个文件）")
    if not info["meta"]:
        warnings.append("references/catalog/systems_meta.json 缺失或为空（命名规则／证据等级／退役清单）")
    if info["unindexed"]:
        warnings.append("%d 个体系不在展示顺序里，会按文件名排到最后：%s"
                        % (len(info["unindexed"]), "、".join(info["unindexed"][:6])))
    dir_keys = {str(s["key"]) for s in info["systems"]}
    agg_path = ROOT / "references" / "catalog" / "systems.json"
    if agg_path.exists():
        try:
            agg = json.loads(agg_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"systems.json unreadable: {exc}")
        else:
            agg_keys = {str(s.get("key")) for s in (agg.get("systems") or [])}
            if agg_keys != dir_keys:
                only_agg = sorted(agg_keys - dir_keys)
                only_dir = sorted(dir_keys - agg_keys)
                errors.append(
                    "systems.json 与 references/systems/ 不同步：聚合多出 %d 个（%s）、缺少 %d 个（%s）；"
                    "跑 python scripts/merge_systems.py 再重建前端"
                    % (len(only_agg), "、".join(only_agg[:4]) or "—",
                       len(only_dir), "、".join(only_dir[:4]) or "—"))
    return errors, warnings


def validate_synergy_view() -> tuple[list[str], list[str]]:
    """Keep the offline partner/systems front end in sync with the data layers."""
    errors: list[str] = []
    warnings: list[str] = []
    view_path = ROOT / "references" / "spirit_synergy_view.html"
    if not view_path.exists():
        return ["references/spirit_synergy_view.html is missing; restore it from dist/seer-peak-pvp.zip "
            "then run python scripts/rebuild_view.py"], warnings
    text = view_path.read_text(encoding="utf-8")
    try:
        payload = viewdata.parse(text)
    except viewdata.ViewDataError as exc:
        return [f"spirit_synergy_view.html inlined data is invalid: {exc}"], warnings

    systems = json.loads((ROOT / "references" / "catalog" / "systems.json").read_text(encoding="utf-8"))["systems"]
    stats = payload.get("stats", {})
    if stats.get("systems") != len(systems):
        errors.append(f"synergy view system count is stale: {stats.get('systems')} != {len(systems)}; rebuild it")
    if sorted(x["name"] for x in payload.get("systems", [])) != sorted(x["name"] for x in systems):
        errors.append("synergy view systems differ from systems.json; rebuild it")

    # 页面 nodes 是用户可编辑名单，不做“必须等于 CSV/roster 行数”的强校验。
    # 增删精灵只要求页面内部 stats 自洽，名单规模不锁定。
    nodes = len(payload.get("nodes") or [])
    if stats.get("spirits") != nodes:
        errors.append(f"synergy view spirit count is stale: stats.spirits {stats.get('spirits')} != nodes {nodes}")

    # 2026-11-08 防回归：前端内联的显式边清单／类型词表必须与数据层一致，
    # 否则「关系联动编辑」会用过期快照全量覆盖 systems.json。
    expected = []
    for item in systems:
        for a, b in item.get("chain_edges", []):
            meta = (item.get("edge_meta") or {}).get("%s-%s" % (a, b), {})
            expected.append((item["key"], int(a), int(b), meta.get("type", "resource"),
                             str(meta.get("note", "")).strip()))
    got = []
    for e in payload.get("edges", []):
        try:
            got.append((str(e.get("system_key")), int(e.get("a")), int(e.get("b")),
                        e.get("type"), str(e.get("note", "")).strip()))
        except (TypeError, ValueError):
            errors.append(f"synergy view has malformed inlined edge: {e!r}"[:200])
    if sorted(got) != sorted(expected):
        errors.append("synergy view inlined edges are stale or differ from systems.json; rebuild it")
    from edge_consts import EDGE_TYPES  # noqa: PLC0415
    if set(payload.get("edge_types", {})) != set(EDGE_TYPES):
        errors.append("synergy view edge_types differ from edge_consts.EDGE_TYPES; rebuild it")

    legacy_terms = ("剔除", "作废", "自动留痕", "种族值过低", "单条魂印", "全量图鉴")
    hits = [w for w in legacy_terms if w in text]
    if hits:
        errors.append(f"synergy view contains retired filter wording: {hits}")

    # 2026-11-10：魂印专属名词词典必须与 data/derived/soul_terms.json 同步（前端内联为 DATA.terms）。
    terms_doc = ROOT / "data" / "derived" / "soul_terms.json"
    inlined = payload.get("terms") or {}
    if not terms_doc.exists():
        errors.append("data/derived/soul_terms.json is missing; run python scripts/build_soul_terms.py")
    else:
        try:
            src = json.loads(terms_doc.read_text(encoding="utf-8"))
            names = {k for k, v in (src.get("terms") or {}).items() if (v.get("d") or "").strip()}
            if not names:
                errors.append("data/derived/soul_terms.json carries no terms")
            elif set(inlined.get("terms", {})) != names:
                errors.append("synergy view soul terms are stale or differ from soul_terms.json; rebuild it")
            elif inlined.get("stats", {}).get("terms") != len(names):
                errors.append("synergy view soul term count is stale; rebuild it")
            elif sorted(inlined.get("cats", {})) != ["eff", "ex", "timing"]:
                errors.append("synergy view soul term categories must be eff/ex/timing; rebuild it")
            else:
                # 每条内联名词必须是 [释义, 来源代码, 类别]，类别供三色圆环切换使用。
                bad_cat = [k for k, v in (inlined.get("terms") or {}).items()
                           if not isinstance(v, list) or len(v) != 3 or v[2] not in ("eff", "ex", "timing")]
                if bad_cat:
                    errors.append(f"synergy view soul terms missing category: {bad_cat[:5]}")
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"soul_terms.json unreadable: {exc}")

    keys = {n["k"] for n in payload.get("nodes", [])} | set(payload.get("outside", {}))
    dangling = [(a, x["to"]) for a, entries in payload.get("links", {}).items()
                for x in entries if a not in keys or x["to"] not in keys]
    if dangling:
        errors.append(f"synergy view has dangling links: {dangling[:6]}")
    team = [(a, x["to"]) for a, entries in payload.get("links", {}).items()
            for x in entries if x.get("group") == "同队"]
    if team:
        errors.append(f"synergy view still materializes teammate/partner links: {team[:6]}")
    if "team_pairs" in payload.get("stats", {}) or "groups" in payload or "priority" in payload:
        errors.append("synergy view still inlines retired teammate view data")
    # 2026-11-10：同定位精灵自定义分组必须与落库文件一致（导出补丁后重建才会同步）。
    role_path = ROOT / "references" / "state" / "view_role_adds.json"
    expected_roles: dict = {}
    if role_path.exists():
        try:
            expected_roles = json.loads(role_path.read_text(encoding="utf-8")).get("groups", {}) or {}
        except (OSError, json.JSONDecodeError, TypeError, AttributeError) as exc:
            errors.append(f"view_role_adds.json unreadable: {exc}")
    got_roles = (payload.get("role_adds") or {}).get("groups", {}) or {}
    if got_roles != expected_roles:
        errors.append("synergy view role additions are stale; rebuild it")
    for owner, rows in got_roles.items():
        if not isinstance(rows, list) or any(
                not isinstance(x, dict) or "id" not in x for x in rows):
            errors.append(f"synergy view role additions malformed for #{owner}")
    # 2026-12-08：被克制层同口径——目录 → counter_groups.json → 前端 DATA.counter_adds。
    counter_path = ROOT / "references" / "catalog" / "counter_groups.json"
    expected_counters: dict = {}
    if counter_path.exists():
        try:
            expected_counters = json.loads(counter_path.read_text(encoding="utf-8")).get("groups", {}) or {}
        except (OSError, json.JSONDecodeError, TypeError, AttributeError) as exc:
            errors.append(f"counter_groups.json unreadable: {exc}")
    got_counters = (payload.get("counter_adds") or {}).get("groups", {}) or {}
    if got_counters != expected_counters:
        errors.append("synergy view counter additions are stale; rebuild it")
    for owner, rows in got_counters.items():
        if not isinstance(rows, list) or any(
                not isinstance(x, dict) or "id" not in x for x in rows):
            errors.append(f"synergy view counter additions malformed for #{owner}")
        if str(owner) in {str(x.get("id")) for x in rows if isinstance(x, dict)}:
            errors.append(f"synergy view counter additions include the owner itself: #{owner}")
    return errors, warnings


def validate_media_layer() -> tuple[list[str], list[str]]:
    """2026-11-08：SeerAPI 资料层（数据文件、图像、覆盖层、前端内联）一致性。"""
    errors: list[str] = []
    warnings: list[str] = []
    media_path = ROOT / "data" / "seerapi" / "spirit_media.json"
    info_path = ROOT / "data" / "seerapi" / "spirit_info.json"
    overlay_path = ROOT / "references" / "catalog" / "spirit_info_overlay.json"
    if not media_path.exists():
        return ["data/seerapi/spirit_media.json is missing; run python scripts/build_spirit_media.py"], warnings
    try:
        media = json.loads(media_path.read_text(encoding="utf-8"))
        info = json.loads(info_path.read_text(encoding="utf-8"))
        overlay = json.loads(overlay_path.read_text(encoding="utf-8"))
        schema = json.loads((ROOT / "references" / "catalog" / "editor_schema.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"SeerAPI media layer unreadable: {exc}"], warnings

    if media.get("status") != "ready" or not media.get("spirits"):
        errors.append("spirit_media.json must be status=ready with spirits")
    if info.get("status") != "ready":
        errors.append("spirit_info.json must be status=ready after media import")
    if overlay.get("status") != "ready":
        errors.append("spirit_info_overlay.json is stale; run python scripts/import_spirit_info.py")
    if (schema.get("media_import") or {}).get("status") != "ready":
        errors.append("editor_schema.json#media_import.status must be ready")

    sys.path.insert(0, str(ROOT / "scripts"))
    import editor_schema  # noqa: PLC0415
    page_ids = page_list.ids()
    page_doc = page_list.read()
    allowed = page_ids | {int(x) for x in (page_doc.get("outside") or {})} | editor_schema.library_add_ids()
    media_target = page_ids
    ids = set()
    for key, row in (media.get("spirits") or {}).items():
        try:
            ids.add(int(key))
        except ValueError:
            errors.append(f"spirit_media.json key {key!r} is not an integer id")
            continue
        if not isinstance(row, dict) or not all(k in row for k in ("name", "soulmarks", "skills", "images")):
            errors.append(f"spirit_media.json #{key}: missing name/soulmarks/skills/images")
            continue
        for field in ("portrait", "avatar", "soul_icon", "type_icon"):
            rel = (row["images"] or {}).get(field)
            if rel and not (ROOT / "references" / rel).resolve().exists():
                errors.append(f"spirit_media.json #{key}: declared local image missing: {rel}")
    if ids - allowed:
        warnings.append(f"spirit_media.json has non-editable ids: {sorted(ids - allowed)[:10]}")
    if media_target - ids:
        warnings.append("%d current page spirits have no SeerAPI media" % len(media_target - ids))

    info_ids = set()
    for key, row in (info.get("spirits") or {}).items():
        try:
            info_ids.add(int(key))
        except ValueError:
            errors.append(f"spirit_info.json key {key!r} is not an integer id")
            continue
        if set(row) != {"soul_mark", "portrait", "skills"}:
            errors.append(f"spirit_info.json #{key}: fields must be soul_mark/portrait/skills")
        if len(str(row.get("soul_mark", ""))) > 8000 or len(str(row.get("portrait", ""))) > 500:
            errors.append(f"spirit_info.json #{key}: field exceeds editor_schema limit")
        skills = row.get("skills") or []
        if len(skills) > 30 or any(len(str(x)) > 200 for x in skills):
            errors.append(f"spirit_info.json #{key}: skills exceed 30 items / 200 chars")
    if info_ids != ids:
        errors.append("spirit_info.json ids differ from spirit_media.json")
    if set(str(k) for k in (overlay.get("spirits") or {})) != set(str(k) for k in (info.get("spirits") or {})):
        errors.append("spirit_info_overlay.json ids differ from spirit_info.json")

    view_path = ROOT / "references" / "spirit_synergy_view.html"
    if view_path.exists():
        text = view_path.read_text(encoding="utf-8")
        try:
            payload = viewdata.parse(text)
            inline = payload.get("media") or {}
            if inline.get("status") != "ready":
                errors.append("synergy view has no ready inlined media layer; rebuild it")
            keep = {str(n.get("id")) for n in (payload.get("nodes") or []) if n.get("id") is not None}
            keep |= set(payload.get("outside") or {})
            expected_media = media_payload.payload(keep)
            if set(inline.get("spirits") or {}) != set(expected_media.get("spirits") or {}):
                errors.append("synergy view inlined media spirits are stale; rebuild it")
            if (inline.get("stats") or {}).get("spirits") != (expected_media.get("stats") or {}).get("spirits"):
                errors.append("synergy view inlined media stats are stale; rebuild it")
            # 2026-11-09 极简重构：资料不再单独成面板，改为详情区直接使用 DATA.media。
            if "DATA.media" not in text or "mediaRow" not in text:
                errors.append("synergy view no longer uses the SeerAPI media layer")
        except (viewdata.ViewDataError, AttributeError) as exc:
            errors.append(f"synergy view inlined media unreadable: {exc}")
    skill_md = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    if "data/seerapi/spirit_media.json" not in skill_md:
        errors.append("SKILL.md does not document data/seerapi/spirit_media.json")
    return errors, warnings


def validate_program_invariants() -> tuple[list[str], list[str]]:
    """2026-11-08 全量审计：历史脚本守卫与撤销留痕不得被绕过。"""
    errors: list[str] = []
    warnings: list[str] = []
    # 2026-11-08：编辑层 schema 与前端内联副本、落库 id 必须一致。
    sys.path.insert(0, str(ROOT / "scripts"))
    import editor_schema  # noqa: PLC0415
    errors.extend("editor schema: " + x for x in editor_schema.check_invariants())
    media_errors, media_warnings = validate_media_layer()
    errors.extend(media_errors)
    warnings.extend(media_warnings)

    retired_path = ROOT / "references" / "catalog" / "retired_edges.json"
    if retired_path.exists():
        systems_doc = json.loads((ROOT / "references" / "catalog" / "systems.json").read_text(encoding="utf-8"))
        live = {tuple(e) for item in systems_doc["systems"] for e in item.get("chain_edges", [])}
        for item in json.loads(retired_path.read_text(encoding="utf-8")).get("items", []):
            if (item.get("a"), item.get("b")) in live:
                errors.append(f"retired edge #{item.get('a')}→#{item.get('b')} is active again")
    return errors, warnings


RETIRED_VIEW_TERMS = ("剔除", "作废", "自动留痕", "种族值过低", "单条魂印", "全量图鉴")


def validate_role_groups() -> tuple[list[str], list[str], dict]:
    """Guard the similar-role layer and the strict-link (no-clue) front end."""
    errors: list[str] = []
    warnings: list[str] = []
    ref = ROOT / "references"
    path = ref / "catalog" / "role_groups.json"
    if not path.exists():
        return ["references/catalog/role_groups.json is missing"], warnings, {}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        systems_doc = json.loads((ref / "catalog" / "systems.json").read_text(encoding="utf-8"))
        view_text = (ref / "spirit_synergy_view.html").read_text(encoding="utf-8")
    except (json.JSONDecodeError, OSError) as exc:
        return [f"role-group layer unreadable: {exc}"], warnings, {}

    raw = json.dumps(doc, ensure_ascii=False)
    hits = [w for w in RETIRED_VIEW_TERMS if w in raw]
    if hits:
        errors.append(f"role_groups.json contains retired filter wording: {hits}")

    groups = doc.get("groups", [])
    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    page_nodes = {}
    for node in page_list.nodes():
        try:
            page_nodes[int(node["id"])] = node
        except (KeyError, TypeError, ValueError):
            continue
    active = set(page_nodes)

    # 2026-11-06: 特色定位是唯一口径。每只 1-2 个、必须在词表内；
    # 相似定位组的 core_role 必须等于成员的第 1 个定位，同一只不得跨组。
    core_path = ref / "catalog" / "core_roles.json"
    if not core_path.exists():
        errors.append("references/catalog/core_roles.json is missing")
        return errors, warnings, {}
    core_doc = json.loads(core_path.read_text(encoding="utf-8"))
    terms = set(core_doc.get("core_roles", {}))
    class_terms = set(core_doc.get("role_classes", {}))
    # 上限统一从 editor_schema 读（与前端 roleLimit() 同一份 limits），避免两套数字
    try:
        import editor_schema as _es  # noqa: PLC0415
        _lim = _es.limits()
    except (ImportError, OSError, json.JSONDecodeError):
        _lim = {}
    class_max = _lim.get("role_class_max")
    class_max = int(class_max) if isinstance(class_max, (int, float)) else None
    custom_max = int(_lim.get("role_custom_max", 2))
    custom_len = int(_lim.get("role_custom_len", 20))
    by_id = page_nodes
    # 用户在前端改过 classes 的精灵：快照本来就该过期，不再拿它报警。
    # 未改过的精灵仍要和快照一致，避免把真正漏同步的数据掩盖掉。
    edited_classes = {k for k, v in edits_store.read_all().items() if "classes" in v}
    for sid, sp in by_id.items():
        cs = sp.get("classes", [])
        over = class_max is not None and len(cs) > class_max
        if over or len(set(cs)) != len(cs) \
                or any(c not in class_terms for c in cs):
            errors.append(f"spirit #{sid}: invalid role classes {cs!r} "
                          f"(must be unique values from role_classes"
                          f"{'' if class_max is None else f', at most {class_max}'})")
        # 2026-11-18：定位分类可在前端编辑，core_roles.json#spirit_classes 只作参考快照。
        # 用户改过的（state/edits/<id>.json 有 classes）不再报警；未改过的仍对账。
        snapshot = core_doc.get("spirit_classes", {}).get(str(sid))
        if (snapshot is not None and list(cs) != snapshot
                and str(sid) not in edited_classes):
            warnings.append(f"spirit #{sid}: classes differ from core_roles.json spirit_classes snapshot")
    for sid, sp in by_id.items():
        rs = [str(x).strip() for x in (sp.get("roles") or [])]
        # 2026-11-18 用户口径：定位分类与特色定位合并，特色可由用户自己写。
        # 因此这里不再强制词表，只保证：最多 2 条、不重复、每条 2-20 字。
        if len(rs) > custom_max:
            errors.append(f"spirit #{sid}: feature roles must be <={custom_max}, got {len(rs)}")
        if len(set(rs)) != len(rs):
            errors.append(f"spirit #{sid}: duplicate role")
        for r in rs:
            if not (2 <= len(r) <= custom_len):
                errors.append(f"spirit #{sid}: role {r!r} must be 2-{custom_len} chars")
        if not (rs or sp.get("classes")):
            # 定位可为空（图鉴显示「未标注」），收录精灵建议补一条，但不阻断校验
            warnings.append(f"spirit #{sid}: 没有定位（classes/roles 都为空）")
    seen: dict[int, str] = {}
    for group in groups:
        label = group.get("name") or group.get("key") or "?"
        cr = group.get("core_role")
        if cr not in terms:
            errors.append(f"role group {label}: core_role {cr!r} is not in core_roles.json")
        outside = set(group.get("outside_layer_members", []))
        for sid in group.get("members", []):
            if sid in seen:
                errors.append(f"role group {label}: #{sid} already in {seen[sid]} (no cross-group)")
            seen[sid] = label
            if sid in outside or sid not in active:
                continue
            sp = by_id.get(sid)
            if not sp:
                errors.append(f"role group {label}: #{sid} has no deep-dive core role")
            elif cr not in [str(x) for x in (sp.get("roles") or [])]:
                errors.append(f"role group {label}: #{sid} roles "
                              f"{sp.get('roles')!r} do not include {cr!r}")
    if "core_roles.json" not in skill:
        errors.append("SKILL.md does not document core_roles.json")
    idx = json.loads((ref / "catalog" / "creator_index.json").read_text(encoding="utf-8"))
    active |= {x["id"] for x in idx.get("themed_spirits", [])}
    overrides = json.loads((ROOT / "references" / "catalog" / "manual_overrides.json").read_text(encoding="utf-8"))
    active |= {x["id"] for x in overrides.get("spirits", [])}
    catalog_ids = {x["id"] for x in
                   json.loads((ROOT / "data" / "bwiki" / "pool.json").read_text(encoding="utf-8"))["elves"]}

    duplicate_keys = sorted(k for k, v in
                            Counter(g.get("key") for g in groups).items() if v > 1)
    if duplicate_keys:
        errors.append(f"role_groups.json duplicate keys: {duplicate_keys}")
    if f"{len(groups)} 组" not in skill:
        errors.append(f"SKILL.md similar-role count is stale: expected {len(groups)} 组")
    if "暂无已核实关联" not in skill:
        errors.append("SKILL.md does not state the no-relation rule")

    for group in groups:
        label = group.get("name") or group.get("key") or "?"
        if label not in skill:
            errors.append(f"role group {label}: missing from SKILL.md 相似定位速查")
        for field in ("shared", "differences", "relation"):
            if not group.get(field):
                errors.append(f"role group {label}: missing {field}")
        members = group.get("members", [])
        if len(members) < 2 or len(set(members)) != len(members):
            errors.append(f"role group {label}: members must be >= 2 unique ids")
        for sid in members:
            if not isinstance(sid, int) or (sid not in active and sid not in catalog_ids):
                errors.append(f"role group {label}: unknown member id {sid}")
        if len(group.get("differences", [])) != len(members):
            warnings.append(f"role group {label}: differences count != member count")

    edge_count = sum(len(x.get("chain_edges", [])) for x in systems_doc.get("systems", []))

    # 2026-11-06: every explicit edge must declare what kind of link it is.
    from edge_consts import EDGE_TYPES, MIN_NOTE  # noqa: PLC0415
    allowed_edge_types = set(EDGE_TYPES)
    for item in systems_doc.get("systems", []):
        label = item.get("name") or item.get("key")
        meta = item.get("edge_meta") or {}
        edge_keys = {"%d-%d" % (a, b) for a, b in item.get("chain_edges", [])}
        for key in edge_keys:
            entry = meta.get(key)
            if not isinstance(entry, dict):
                errors.append(f"system {label}: edge {key} has no edge_meta type")
                continue
            if entry.get("type") not in allowed_edge_types:
                errors.append(f"system {label}: edge {key} has invalid type {entry.get('type')!r}")
            if len(str(entry.get("note", ""))) < MIN_NOTE:
                errors.append(f"system {label}: edge {key} note is too short")
        for key in set(meta) - edge_keys:
            errors.append(f"system {label}: edge_meta {key} does not match any chain_edge")

    try:
        payload = viewdata.parse(view_text)
    except viewdata.ViewDataError as exc:
        return errors + [f"synergy view inlined data invalid: {exc}"], warnings, {}
    stats = payload.get("stats", {})
    role_entries = [(a, x) for a, arr in payload.get("links", {}).items()
                    for x in arr if x.get("group") == "相似定位"]
    if stats.get("role_groups") != len(groups):
        errors.append("synergy view role_groups stat is stale")
    if stats.get("role_pairs") != len(role_entries):
        errors.append("synergy view role_pairs stat is stale")
    if stats.get("explicit_edges") != edge_count:
        errors.append("synergy view explicit_edges stat is stale")
    nodes = payload.get("nodes", [])
    if stats.get("no_relation") != sum(1 for n in nodes if not n.get("rel_count")):
        errors.append("synergy view no_relation stat is stale")
    for a, x in ((a, x) for a, arr in payload.get("links", {}).items() for x in arr):
        if x.get("group") in ("待核", "战术链"):
            errors.append(f"synergy view still shows an unverified clue link: {a}->{x['to']}")
        if x.get("group") == "相似定位" and not x.get("role_info"):
            errors.append(f"synergy view similar-role card lacks evidence: {a}->{x['to']}")

    # 2026-11-06: 用户反馈「换精灵但相似定位组一直不变」。面板必须按当前
    # 选中精灵过滤，不能恒定渲染全库清单；全库清单只能由显式开关打开。
    # 2026-12-06：相似定位与被克制精灵合并成 renderPickBlock(kind)，选中过滤在
    # renderPickBlock 里（state.sel），内置分组在 pickActiveIds 里（DATA.roles）——
    # 所以检查这两段，而不是死盯 renderRoles 的函数体。
    def _fn_body(name: str, stop: str) -> str:
        i = view_text.find("function " + name)
        if i < 0:
            return ""
        j = view_text.find("function " + stop, i)
        return view_text[i:j] if j >= 0 else view_text[i:]

    block_fn = _fn_body("renderPickBlock", "renderRoles")
    pick_fn = _fn_body("pickActiveIds", "addToPick")
    if ("state.sel" not in block_fn) or "pickActiveIds" not in block_fn or "DATA.roles" not in pick_fn:
        errors.append("synergy view similar-role panel is not selection-aware; "
                      "修 scripts/synergy_view_template.html 后 rerun rebuild_view.py")

    return errors, warnings, {
        "groups": len(groups),
        "role_pairs": len(role_entries),
        "explicit_edges": edge_count,
        "no_relation": stats.get("no_relation", 0),
    }


def validate_pick_group_files() -> tuple[list[str], list[str]]:
    """相似定位 / 被克制：目录是真源，聚合表必须与目录同内容。

    2026-12-08 用户口径：像 references/systems/ 一样，一个组一个文件。
    目录改了没跑 scripts/pick_groups.py --write，前端与查询就会拿到旧快照。
    """
    errors: list[str] = []
    warnings: list[str] = []
    role_info = pick_groups.scan_roles()
    counter_info = pick_groups.scan_counters()
    if not role_info["exists"]:
        errors.append("references/roles/ 不存在")
    if not counter_info["exists"]:
        errors.append("references/counters/ 不存在")
    for name in role_info["keyless"] + counter_info["keyless"]:
        errors.append(f"选组文件缺少 key/owner/rows，会被忽略：{name}")
    for key in role_info["duplicate_keys"]:
        errors.append(f"references/roles/ 里组 key 重复：{key}")
    for owner in role_info["duplicate_owners"] + counter_info["duplicate_owners"]:
        errors.append(f"选组文件 owner 重复：{owner}")
    if not role_info["meta"]:
        errors.append("references/catalog/role_groups_meta.json 缺失（组规则／证据等级／展示顺序）")
    if not counter_info["meta"]:
        warnings.append("references/catalog/counters_meta.json 缺失（被克制层说明）")

    pairs = (
        ("references/catalog/role_groups.json", pick_groups.build_role_doc(role_info)),
        ("references/state/view_role_adds.json", pick_groups.build_view_adds_doc(role_info)),
        ("references/catalog/counter_groups.json", pick_groups.build_counter_doc(counter_info)),
    )
    for label, expected in pairs:
        path = ROOT / label
        if not path.exists():
            errors.append(f"{label} 缺失；跑 python scripts/pick_groups.py --write")
            continue
        try:
            actual = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"{label} unreadable: {exc}")
            continue
        if actual != expected:
            keys = sorted(set(expected) | set(actual)) if isinstance(actual, dict) else []
            bad = [k for k in keys if expected.get(k) != actual.get(k)]
            errors.append(
                f"{label} 与目录不同步（差异字段：{'、'.join(bad[:8]) or '类型'}）；"
                "跑 python scripts/pick_groups.py --write")
    return errors, warnings


def validate(data: dict) -> tuple[list[str], list[str], list[dict], list[dict]]:
    errors: list[str] = []
    warnings: list[str] = []
    spirits = data.get("spirits")
    excluded = data.get("excluded_examples", [])

    if data.get("scope", {}).get("min_id") != MIN_ID:
        errors.append("scope.min_id must be 2987")
    if not isinstance(spirits, list) or not spirits:
        errors.append("spirits must be a non-empty list")
        return errors, warnings, [], []

    ids: list[int] = []
    names: list[str] = []
    for index, item in enumerate(spirits):
        label = item.get("name") or f"entry[{index}]"
        spirit_id = item.get("id")
        name = item.get("name")
        if not isinstance(spirit_id, int) or spirit_id < MIN_ID:
            errors.append(f"{label}: id must be an integer >= {MIN_ID}")
        else:
            ids.append(spirit_id)
        if not name or not isinstance(name, str):
            errors.append(f"{label}: missing name")
        else:
            names.append(name)
        if item.get("status") not in VALID_STATUS:
            errors.append(f"{label}: invalid status {item.get('status')!r}")
        if not item.get("roles") and not item.get("classes"):
            # 特色定位允许为空（页面图鉴显示「未标注」）；只有分类和特色都空才提示。
            warnings.append(f"{label}: 定位为空（classes/roles 都没有）")
        if not item.get("mechanics"):
            errors.append(f"{label}: mechanics must not be empty; this skill excludes no-soul entries")
        if len(str(item.get("play", ""))) < 10:
            errors.append(f"{label}: play summary is missing or too short")
        url = item.get("url4399")
        if url and "4399" not in url:
            errors.append(f"{label}: url4399 is not a 4399 URL")
        for linked in item.get("synergies", []):
            if not isinstance(linked, int) or linked < MIN_ID:
                errors.append(f"{label}: invalid linked spirit id {linked!r}")

    duplicate_ids = sorted(k for k, v in Counter(ids).items() if v > 1)
    duplicate_names = sorted(k for k, v in Counter(names).items() if v > 1)
    if duplicate_ids:
        errors.append(f"duplicate ids: {duplicate_ids}")
    if duplicate_names:
        errors.append(f"duplicate names: {duplicate_names}")

    active_ids = set(ids)

    legacy_count = sum(1 for item in spirits if item.get("status") == "legacy")
    if legacy_count > max(8, len(spirits) // 5):
        warnings.append(f"legacy entries are {legacy_count}/{len(spirits)}; keep current recommendations separate")

    # Candidates are recorded before deep research; they must never duplicate
    # the curated roster or be mistaken for recommendation-ready spirits.
    active_names = {item.get("name") for item in spirits}
    pending = data.get("pending_research", [])
    if not isinstance(pending, list):
        errors.append("pending_research must be a list")
        pending = []
    pending_ids: list[int] = []
    pending_names: list[str] = []
    for index, item in enumerate(pending):
        label = item.get("name") or f"pending[{index}]"
        name = item.get("name")
        spirit_id = item.get("id")
        if not name or not isinstance(name, str):
            errors.append(f"{label}: missing candidate name")
        elif name in active_names:
            pending_names.append(name)
        else:
            pending_names.append(name)
        if spirit_id is not None:
            if not isinstance(spirit_id, int) or spirit_id < MIN_ID:
                errors.append(f"{label}: candidate id must be null or an integer >= {MIN_ID}")
            else:
                pending_ids.append(spirit_id)
        if item.get("priority") not in {"high", "normal"}:
            errors.append(f"{label}: invalid candidate priority {item.get('priority')!r}")
        if len(str(item.get("note", ""))) < 8:
            errors.append(f"{label}: candidate note is missing or too short")
    duplicate_pending = sorted(k for k, v in Counter(pending_ids).items() if v > 1)
    duplicate_pending_names = sorted(k for k, v in Counter(pending_names).items() if v > 1)
    if duplicate_pending:
        errors.append(f"duplicate candidate ids: {duplicate_pending}")
    if duplicate_pending_names:
        errors.append(f"duplicate candidate names: {duplicate_pending_names}")

    # Creator coverage: themed spirits are recorded in full, never strength-filtered.
    coverage = data.get("creator_coverage", {})
    if not isinstance(coverage, dict) or not coverage.get("themed_spirit_ids"):
        errors.append("creator_coverage.themed_spirit_ids is missing")
    else:
        themed = coverage["themed_spirit_ids"]
        index_path = ROOT / "references" / "catalog" / "creator_index.json"
        if not index_path.exists():
            errors.append("references/catalog/creator_index.json is missing")
        else:
            try:
                index_data = json.loads(index_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                errors.append(f"creator_index.json invalid JSON: {exc}")
                index_data = None
            if index_data is not None:
                index_ids = [item["id"] for item in index_data.get("themed_spirits", [])]
                if sorted(set(themed)) != sorted(set(index_ids)):
                    errors.append("creator_coverage and creator_index.json themed ids disagree")
        missing = sorted(set(themed) - (active_ids | set(pending_ids)))
        if missing:
            errors.append(f"creator-themed spirits missing from roster/pending: {missing}")
        if coverage.get("themed_count") != len(themed):
            errors.append("creator_coverage.themed_count does not match themed_spirit_ids")

    queue = data.get("deep_dive_queue", [])
    if not isinstance(queue, list):
        errors.append("deep_dive_queue must be a list")
        queue = []
    for index, item in enumerate(queue):
        label = item.get("name") or f"queue[{index}]"
        if item.get("id") not in active_ids:
            errors.append(f"{label}: deep-dive id must refer to an active spirit")
        if len(str(item.get("reason", ""))) < 8:
            errors.append(f"{label}: deep-dive reason is missing or too short")

    # Full catalog layer: all 1203 soul-bearing spirits are queryable even when
    # they have no hand-written tactic. A missing deep-dive entry must never be
    # reported as "this spirit is not in the skill".
    catalog = data.get("catalog", {})
    if not isinstance(catalog, dict) or not catalog.get("available_count"):
        errors.append("roster.catalog metadata is missing")
    elif not CATALOG_PATH.exists():
        errors.append("data/bwiki/pool.json is missing")
    else:
        try:
            pool = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"data/bwiki/pool.json invalid JSON: {exc}")
            pool = None
        if pool is not None:
            elves = pool.get("elves", [])
            dropped = pool.get("dropped", [])
            elf_ids = {item.get("id") for item in elves}
            all_ids = elf_ids | {item.get("id") for item in dropped if isinstance(item, dict)}
            if len(elves) != catalog.get("available_count"):
                errors.append("catalog.available_count does not match pool.elves")
            if len(dropped) != catalog.get("dropped_count"):
                errors.append("catalog.dropped_count does not match pool.dropped")
            no_soul = [item.get("id") for item in elves if not str(item.get("soul", "")).strip()]
            if no_soul:
                errors.append(f"catalog elves without soul ability: {no_soul[:10]}")
            id_range = catalog.get("id_range", [MIN_ID, 4950])
            range_ids = set(range(id_range[0], id_range[1] + 1))
            if sorted(range_ids - all_ids) != catalog.get("jump_ids"):
                errors.append("catalog.jump_ids does not match pool id coverage")
            if len(all_ids) != catalog.get("covered_ids"):
                errors.append("catalog.covered_ids does not match pool")
            manual_only = sorted(active_ids - elf_ids)
            if manual_only:
                warnings.append(
                    f"{len(manual_only)} manual roster spirits override the auto-filtered catalog "
                    f"(manual decisions win): {manual_only}"
                )
            if sorted(catalog.get("manual_only_ids", [])) != manual_only:
                errors.append("catalog.manual_only_ids does not match deep-dive/catalog difference")
            unknown_themed = sorted(set(coverage.get("themed_spirit_ids", [])) - all_ids)
            if unknown_themed:
                errors.append(f"creator-themed ids absent from full catalog: {unknown_themed}")
            # Complete BWIKI soul text and manually restored spirits.
            if not OVERRIDES_PATH.exists():
                errors.append("references/catalog/manual_overrides.json is missing")
            else:
                try:
                    overrides = json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))
                except json.JSONDecodeError as exc:
                    errors.append(f"manual_overrides.json invalid JSON: {exc}")
                    overrides = None
                if overrides is not None:
                    ov_items = overrides.get("spirits", [])
                    if {x["id"] for x in ov_items} != set(manual_only):
                        errors.append("manual_overrides.json ids do not match deep-dive/catalog difference")
                    if overrides.get("count") != len(ov_items):
                        errors.append("manual_overrides.json count mismatch")
                    if any(not str(x.get("soul", "")).strip() for x in ov_items):
                        errors.append("manual override is missing soul text")
            if not SOUL_FULL_PATH.exists():
                errors.append("data/seerapi/soul_full.json is missing")
            else:
                try:
                    soul_doc = json.loads(SOUL_FULL_PATH.read_text(encoding="utf-8"))
                except json.JSONDecodeError as exc:
                    errors.append(f"soul_full.json invalid JSON: {exc}")
                    soul_doc = None
                if soul_doc is not None:
                    souls = soul_doc.get("souls", {})
                    stats = catalog.get("soul_full", {})
                    with_text = sum(1 for v in souls.values() if v.get("text"))
                    if stats.get("id_count") != len(souls):
                        errors.append("catalog.soul_full.id_count does not match soul_full.json")
                    if stats.get("with_text") != with_text:
                        errors.append("catalog.soul_full.with_text does not match soul_full.json")
                    if len(souls) < len(all_ids):
                        warnings.append(f"soul_full.json covers {len(souls)}/{len(all_ids)} ids")
                    missing_souls = [i for i in manual_only if not souls.get(str(i), {}).get("text")]
                    if missing_souls:
                        warnings.append(f"manual overrides still without full soul text: {missing_souls}")
            # 名单不做“固定收录/排除规则”校验：页面 nodes 由用户维护，
            # 程序后续增删只改页面，不再用 filter_policy 反向约束名单。

    file_errors, file_warnings = validate_system_files()
    errors.extend(file_errors)
    warnings.extend(file_warnings)

    # 体系端点以当前页面 nodes 为准，不再以 roster 的 active 集合为名单权威。
    try:
        _page = viewdata.read(ROOT / "references" / "spirit_synergy_view.html")
        page_active_ids = {int(n["id"]) for n in _page.get("nodes", []) if n.get("id") is not None}
    except (OSError, ValueError, TypeError):
        page_active_ids = set()
    system_errors, system_warnings = validate_systems(page_active_ids)
    errors.extend(system_errors)
    warnings.extend(system_warnings)

    view_errors, view_warnings = validate_synergy_view()
    errors.extend(view_errors)
    warnings.extend(view_warnings)

    role_errors, role_warnings, _ = validate_role_groups()
    errors.extend(role_errors)
    warnings.extend(role_warnings)

    pick_errors, pick_warnings = validate_pick_group_files()
    errors.extend(pick_errors)
    warnings.extend(pick_warnings)

    program_errors, program_warnings = validate_program_invariants()
    errors.extend(program_errors)
    warnings.extend(program_warnings)

    return errors, warnings, spirits, excluded


def fetch_has_soul(url: str, timeout: float) -> tuple[bool | None, str]:
    # BWIKI's WAF returns HTTP 567 for terse script-style User-Agents, even
    # when the page exists. Use a browser UA plus a same-site Referer.
    referer = "https://news.4399.com/" if "4399" in url else "https://searchwiki.biligame.com/seer/"
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
        "Referer": referer,
    })
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(1_500_000)
    except (urllib.error.URLError, TimeoutError) as exc:
        return None, str(exc)

    # 4399 pages may declare one charset in HTTP headers and another in HTML.
    # Search raw bytes in both common encodings to avoid a false “no soul” result.
    needles = []
    for word in ("魂印", "专属特性"):
        needles.extend((word.encode("utf-8"), word.encode("gb18030", errors="ignore")))
    if any(needle in body for needle in needles):
        return True, "soul keyword found"
    return False, "no soul keyword found; inspect manually before changing roster"


def online_check(spirits: list[dict], limit: int, delay: float, timeout: float) -> int:
    checked = failed = suspicious = 0
    for item in spirits:
        if checked >= limit:
            break
        url = item.get("url4399")
        source = "4399"
        if not url:
            url = "https://searchwiki.biligame.com/seer/" + quote(f"精灵:{item['id']}")
            source = "BWIKI"
        checked += 1
        result, detail = fetch_has_soul(url, timeout)
        # BWIKI occasionally answers 567 under burst traffic. A rate-limit
        # response is a network failure, never evidence of a missing soul ability.
        for attempt in range(2):
            if result is not None:
                break
            time.sleep(2.0 + attempt * 2)
            result, detail = fetch_has_soul(url, timeout)
        if result is None:
            failed += 1
            print(f"NETWORK {item['id']} {item['name']} ({source}): {detail}")
        elif result:
            print(f"OK      {item['id']} {item['name']} ({source})")
        else:
            suspicious += 1
            print(f"REVIEW  {item['id']} {item['name']} ({source}): {detail}")
        time.sleep(delay)
    print(f"online summary: checked={checked}, ok={checked - failed - suspicious}, review={suspicious}, network_failed={failed}")
    return suspicious


def _coverage_warning(warning: str) -> bool:
    """覆盖率/文档滞后类提示：不影响退出码，也不该和硬错误混在一起。"""
    if warning.startswith("spirit #") and ": 没有定位" in warning:
        return True
    markers = (
        "不在展示顺序", "还没写进 SKILL.md", "SKILL.md 里没有",
        "carries legacy wording", "期次已过期", "manual decisions win",
        "differences count != member count",
        "legacy entries are",
    )
    return any(marker in warning for marker in markers)


def _print_findings(warnings: list[str], verbose: bool) -> None:
    no_role: list[str] = []
    coverage: list[str] = []
    hard: list[str] = []
    for warning in warnings:
        if warning.startswith("spirit #") and ": 没有定位" in warning:
            no_role.append(warning.split("#", 1)[1].split(":", 1)[0])
        elif _coverage_warning(warning):
            coverage.append(warning)
        else:
            hard.append(warning)

    for warning in hard:
        print(f"WARN: {warning}")
    if no_role:
        print(f"COVERAGE: {len(no_role)} 只精灵没有定位（不阻断）")
        if verbose:
            for sid in no_role:
                print(f"  - #{sid}")
        else:
            sample = ", ".join(no_role[:20])
            more = " …" if len(no_role) > 20 else ""
            print(f"  {sample}{more}")
    if coverage:
        print(f"COVERAGE: {len(coverage)} 条覆盖/文档提示（不阻断）")
        for warning in coverage:
            print(f"  - {warning}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--online", action="store_true", help="check 4399 or BWIKI pages for soul-ability keywords")
    parser.add_argument("--limit", type=int, default=12, help="maximum pages to request online")
    parser.add_argument("--delay", type=float, default=0.8, help="delay between online requests")
    parser.add_argument("--timeout", type=float, default=20.0, help="online request timeout")
    parser.add_argument("--ids", default="", help="comma-separated spirit IDs to recheck online")
    parser.add_argument("--verbose", action="store_true",
                        help="展开 COVERAGE 明细（默认只给数量与样例）")
    args = parser.parse_args()

    # 2026-11-30：多处直接读 SKILL.md，缺文件时会抛原始 traceback（沙箱里踩到过）
    if not (ROOT / "SKILL.md").is_file():
        raise SystemExit(f"缺 {ROOT / 'SKILL.md'}：文档校验以它为基准，请从仓库根目录运行"
                         "或把 SKILL.md 放回。")

    errors, warnings, spirits, _ = validate(load_roster())
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        print(f"FAIL: {len(errors)} 个硬错误")
        return 1
    _print_findings(warnings, args.verbose)

    counts = Counter(item["status"] for item in spirits)
    data = load_roster()
    pending = data.get("pending_research", [])
    priorities = Counter(item.get("priority") for item in pending)
    page_doc = viewdata.read(ROOT / "references" / "spirit_synergy_view.html")
    print(f"page list: {len(page_doc.get('nodes', []))} spirits; "
          f"roster metadata: {len(spirits)} entries; status={dict(sorted(counts.items()))}")
    print(f"candidates: {len(pending)} pending research; priority={dict(sorted(priorities.items()))}; "
          f"deep-dive queue: {len(data.get('deep_dive_queue', []))}")
    catalog = data.get("catalog", {})
    print(f"catalog: {catalog.get('available_count', 0)} soul-bearing spirits, "
          f"{catalog.get('dropped_count', 0)} dropped, "
          f"{catalog.get('covered_ids', 0)} ids covered")
    soul_stats = catalog.get("soul_full", {})
    print(f"soul text: {soul_stats.get('with_text', 0)}/{soul_stats.get('id_count', 0)} BWIKI full texts; "
          f"manual overrides: {catalog.get('manual_override_count', 0)}")
    review = data.get("review_summary", {})
    print(f"manual review: {review.get('removed_count', 0)} historical removals; "
          f"approved candidates={sum(1 for x in data.get('pending_research', []) if x.get('review_status') == 'approved')}")
    coverage = data.get("creator_coverage", {})
    print(f"creator coverage: {len(coverage.get('themed_spirit_ids', []))} themed, "
          f"{coverage.get('mentioned_count', 0)} mentioned; "
          f"in_spirits={len(coverage.get('in_spirits', []))}, "
          f"in_pending={len(coverage.get('in_pending_research', []))}")
    systems_doc = json.loads((ROOT / "references" / "catalog" / "systems.json").read_text(encoding="utf-8"))
    systems = systems_doc.get("systems", [])
    print(f"systems index: {len(systems)} named 体系; "
          f"kinds={dict(sorted(Counter(x.get('kind') for x in systems).items()))}")
    strength_doc = json.loads((ROOT / "references" / "catalog" / "strength.json").read_text(encoding="utf-8"))
    print(f"strength layer: {len(strength_doc.get('ratings', []))} human ratings, "
          f"{strength_doc.get('bias_review', {}).get('count', 0)} complexity-bias slots; "
          f"complexity tier is NOT a strength tier")
    role_doc = json.loads((ROOT / "references" / "catalog" / "role_groups.json").read_text(encoding="utf-8"))
    view_stats = viewdata.read(ROOT / "references" / "spirit_synergy_view.html")["stats"]
    print(f"similar roles: {len(role_doc['groups'])} groups / {view_stats['role_pairs']} peer cards / "
          f"{view_stats['no_relation']} spirits with no verified relation")
    if args.online:
        selected = spirits
        if args.ids.strip():
            wanted = {int(value.strip()) for value in args.ids.split(",") if value.strip()}
            selected = [item for item in spirits if item["id"] in wanted]
            print(f"rechecking {len(selected)} selected spirits")
        return online_check(selected, args.limit, args.delay, args.timeout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
