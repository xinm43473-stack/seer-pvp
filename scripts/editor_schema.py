#!/usr/bin/env python3
"""前端可编辑字段的唯一口径源（schema 驱动，2026-11-08 重构）

    seerdata/catalog/editor_schema.json   声明可编辑字段、类型、词表来源与限制
    本文件                          加载 + 通用校验 + 可编辑精灵集合解析

调用方：
    rebuild_view.py         -> sync_editor_schema() 同步进内联 DATA.editor.schema
    check_roster.py         -> check_invariants() 防 schema 与前端漂移

新增可编辑字段只需改 editor_schema.json；只有引入全新的字段类型时才需要
在本文件的 _FIELD_VALIDATORS 里加一个分支。
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import viewdata
import page_list
import edits_store

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "seerdata"
SCHEMA_PATH = REF / "catalog" / "editor_schema.json"
MASTER_CSV = REF / "catalog" / "spirit_master_list.csv"
CORE_ROLES = REF / "catalog" / "core_roles.json"
SYSTEMS = REF / "catalog" / "systems.json"
ROLE_GROUPS = REF / "catalog" / "role_groups.json"
POOL = ROOT / "data" / "bwiki" / "pool.json"

SCHEMA_VERSION = 3.1          # 最低兼容版本：新增字段类型/字段不必再改这里
FIELD_TYPES = {"multi_enum", "enum", "textarea", "lines", "text", "roles"}


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_schema() -> dict:
    return _load(SCHEMA_PATH)


def _systems_items() -> list[dict]:
    """体系对象：目录优先；目录缺失才回退历史聚合表。"""
    systems_dir = REF / "systems"
    if systems_dir.is_dir():
        import systems_store  # 避免顶层循环依赖
        return list(systems_store.scan_dir(systems_dir).get("systems") or [])
    return list(_load(SYSTEMS).get("systems") or [])


def _systems_registry() -> dict[str, str]:
    """体系注册表以 seerdata/systems/ 的实际文件为准。

    聚合表 systems.json 是历史产物，改完单文件而不跑 merge_systems.py 时
    会停在旧名单，内联 schema 就会让编辑器少一个可选的体系（这是体系
    连线错位的来源之一）。目录存在就用目录；只有目录缺失才回退聚合表。
    """
    registry: dict[str, str] = {}
    for item in _systems_items():
        key = str(item.get("key") or "").strip()
        if not key:
            continue
        label = str(item.get("name") or key)
        kind = str(item.get("kind") or "")
        if kind and kind not in label:
            label = "%s（%s）" % (label, kind)
        registry[key] = label
    return registry


def terms(schema: dict | None = None) -> dict:
    """词表统一出口：classes 来自 core_roles.json，其余在 schema 内联。"""
    s = schema or load_schema()
    core = _load(CORE_ROLES)
    return {
        "classes": core.get("role_classes", {}),
        "systems": _systems_registry(),
        "edge_types": dict(s.get("edge_types", {})),
        "rating": list(s.get("rating", [])),
    }


def library_add_ids() -> set[int]:
    """用户在列表末尾点＋从隐藏精灵库添加的序号（不属于 SeerAPI 资料层目标）。"""
    path = REF / "state" / "view_library_adds.json"
    if not path.exists():
        return set()
    try:
        return {int(x) for x in (_load(path).get("ids") or [])}
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return set()


def editable_ids() -> set[int]:
    """所有前端可编辑节点：当前页面名单 + 资料层参照。"""
    active = page_list.ids()
    system_ids: set[int] = set()
    for item in _systems_items():
        for field in ("core", "support", "counter"):
            system_ids.update(int(x) for x in item.get(field, []) if isinstance(x, int))
    role_ids = {int(x) for g in _load(ROLE_GROUPS).get("groups", [])
                for x in g.get("members", [])}
    outside = (system_ids | role_ids) - active
    # 用户在列表末尾点＋从隐藏精灵库添加的序号也要能当联动边端点。
    return active | outside | library_add_ids()


def spirit_update_ids() -> set[int]:
    """手机端官方更新表里的精灵序号（可能尚未进入桌面页名单/资料库）。"""
    path = REF / "state" / "spirit_updates.json"
    if not path.exists():
        return set()
    try:
        spirits = (_load(path).get("spirits") or {})
        return {int(k) for k in spirits if str(k).lstrip("-").isdigit()}
    except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError):
        return set()


def state_edit_ids() -> set[int]:
    """可写 state/edits 覆盖层、可作体系成员的精灵序号全集。

    手机端全量库任意精灵都能进详情并写入内联编辑；资料层参照和资料抓取目标仍是
    editable_ids()（不把全量库 4900+ 只都拉进 SeerAPI 抓取目标）。官方更新表里的
    新精灵只在手机端按更新表显示，不在桌面页名单/资料库中，也要允许其编辑覆盖层。
    """
    return editable_ids() | page_list.library_ids() | spirit_update_ids()


def editable_keys() -> set[str]:
    """2026-11-09：4 只待核候选已解析为正式序号，总表全部是整数 id，
    因此这里通常返回空集合；保留函数以兼容旧补丁里的 pending-* key。"""
    from build_spirit_index import collect  # noqa: PLC0415
    rows, _, _ = collect()
    return {"pending-%02d" % pos for pos, row in enumerate(rows) if row.get("id") is None}


def spirit_names() -> dict[int, str]:
    out = page_list.names()
    if MASTER_CSV.exists():
        with MASTER_CSV.open(encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                try:
                    out.setdefault(int(row["序号"]), row.get("名称", ""))
                except (KeyError, TypeError, ValueError):
                    continue
    pool = _load(POOL)
    for entry in pool.get("elves", []) + [x for x in pool.get("dropped", []) if isinstance(x, dict)]:
        if entry.get("id") is not None and entry.get("name"):
            out.setdefault(int(entry["id"]), entry["name"])
    return out


def limits(schema: dict | None = None) -> dict:
    return dict((schema or load_schema()).get("limits", {}))


def check_invariants() -> list[str]:
    """给 check_roster.py 用：schema 自身、前端内联 schema、落库 id 的一致性。"""
    errors: list[str] = []
    if not SCHEMA_PATH.exists():
        return ["seerdata/catalog/editor_schema.json is missing"]
    s = load_schema()
    ver = float(s.get("schema_version", 0) or 0)
    if ver < SCHEMA_VERSION:
        errors.append(f"editor_schema.json schema_version must be >= {SCHEMA_VERSION}, got {ver}")
    keys = [f.get("key") for f in s.get("fields", [])]
    if len(keys) != len(set(keys)) or not keys:
        errors.append("editor_schema.json fields have duplicate or empty keys")
    tm = terms(s)
    for f in s.get("fields", []):
        if f.get("type") not in FIELD_TYPES:
            errors.append(f"editor_schema.json field {f['key']}: unsupported type {f.get('type')}")
        if f.get("terms") and f["terms"] not in tm:
            errors.append(f"editor_schema.json field {f['key']}: unknown terms {f['terms']}")
    if not s.get("edge_types"):
        errors.append("editor_schema.json edge_types is empty")

    for name, spec in (s.get("registries") or {}).items():
        if name.startswith("_"):
            continue
        if not isinstance(spec, dict) or not spec.get("select_only"):
            errors.append(f"editor_schema.json registry {name} must declare select_only=true")
    registry_systems = set(terms(s).get("systems", {}))
    if not registry_systems:
        errors.append("editor_schema.json systems registry is empty")
    # 2026-11-08：体系注册表从「只读」放宽为「可新增、不可删除/改名」。
    sys_reg = (s.get("registries") or {}).get("systems") or {}
    if not sys_reg.get("creatable"):
        errors.append("editor_schema.json registries.systems must declare creatable=true")
    if sys_reg.get("deletable") or sys_reg.get("rename"):
        errors.append("editor_schema.json registries.systems must be non-deletable and non-renamable")
    sys_cfg = s.get("system_edit") or {}
    if not sys_cfg.get("enabled"):
        errors.append("editor_schema.json system_edit.enabled must be true")
    if (sys_cfg.get("create_key") or "") in set(s.get("forbidden_patch_keys", [])):
        errors.append("editor_schema.json system_edit.create_key must not be a forbidden patch key")
    field_keys = {f.get("key") for f in s.get("system_fields", [])}
    required_fields = {"name", "kind", "core", "support", "counter"}
    if not required_fields.issubset(field_keys):
        errors.append(f"editor_schema.json system_fields missing: {sorted(required_fields - field_keys)}")

    view_path = REF / "spirit_synergy_view.html"
    if view_path.exists():
        text = view_path.read_text(encoding="utf-8")
        try:
            payload = viewdata.parse(text)
            inline = (payload.get("editor") or {}).get("schema") or {}
            if inline.get("schema_version") != s["schema_version"] or \
                    [f["key"] for f in inline.get("fields", [])] != keys:
                errors.append("synergy view inlined editor schema differs from editor_schema.json; rebuild it")
            if inline.get("system_edit") != s.get("system_edit") or \
                    [f.get("key") for f in inline.get("system_fields", [])] != \
                    [f.get("key") for f in s.get("system_fields", [])]:
                errors.append("synergy view inlined system manager schema differs; rebuild it")
            inline_systems = set((inline.get("terms") or {}).get("systems", {}))
            if inline_systems and inline_systems != registry_systems:
                errors.append("synergy view inlined system registry differs from systems.json; rebuild it")
            for name, spec in (inline.get("registries") or {}).items():
                if not name.startswith("_") and not (isinstance(spec, dict) and spec.get("select_only")):
                    errors.append(f"synergy view registry {name} is not marked select_only")
        except (viewdata.ViewDataError, KeyError, TypeError) as exc:
            errors.append(f"synergy view inlined editor schema unreadable: {exc}")

    allowed = state_edit_ids()
    keys = editable_keys()
    # 2026-12-13：编辑覆盖层按 state/edits/<字段>/<id>.json 存放。
    try:
        edit_rows = edits_store.read_doc().get("edits", [])
    except OSError as exc:
        errors.append(f"edits directory unreadable: {exc}")
        edit_rows = []
    for item in edit_rows:
        raw = item.get("id")
        if raw is None:
            if str(item.get("key")) not in keys:
                errors.append(f"edits key {item.get('key')!r} is not editable")
        else:
            try:
                sid = int(raw)
            except (TypeError, ValueError):
                errors.append(f"edits id {raw!r} is not a number")
                continue
            if sid not in allowed:
                errors.append(f"edits id {raw} is not an editable spirit")
        for sys_key in item.get("system_keys", []) or []:
            if sys_key not in registry_systems:
                errors.append(f"edits #{raw} seerdata unknown system {sys_key!r}")
    return errors


if __name__ == "__main__":
    s = load_schema()
    print("schema %.1f | %d fields | %d editable spirits | edge types %d" %
          (s["schema_version"], len(s["fields"]), len(editable_ids()), len(s["edge_types"])))
    problems = check_invariants()
    print("invariants:", problems or "OK")
    raise SystemExit(1 if problems else 0)
