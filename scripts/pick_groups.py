# -*- coding: utf-8 -*-
"""相似定位 / 被克制 的选组文件仓库：一个组一个文件，聚合表由目录生成。

目录结构（与 references/systems/ 同一套口径）::

    references/roles/                    相似定位组（只在目录里放数据文件）
        反弹伤害位.json                  一个组一个文件（$schema seer-role-group/1）
        owner-4861.json                  用户给某只精灵补的同定位成员
                                         （$schema seer-role-adds/1）
    references/counters/                 被克制组（整组都由用户维护，没有内置数据）
        owner-4861.json                  （$schema seer-counter-adds/1）
    references/catalog/role_groups_meta.json
                                         组层级的规则／证据等级／退役清单／展示顺序
    references/catalog/counters_meta.json
                                         被克制层的说明与 owner 字段规则

程序读取的是下面三个**产物**（不是输入）::

    references/catalog/role_groups.json       全部策展组
    references/state/view_role_adds.json    用户补的同定位成员（owner → rows）
    references/catalog/counter_groups.json    用户补的被克制成员（owner → rows）

口径与体系一致：组/成员的名字与数量**只由目录里的 *.json 文件决定**；
展示顺序来自 role_groups_meta.json 的 display_order（缺项忽略、多出的排后面）。
改完目录必须跑 `--write` 生成聚合表，否则 check_roster 会报「聚合与目录不同步」。

用法::

    python scripts/pick_groups.py                 # 清点目录
    python scripts/pick_groups.py --write         # 由目录生成三个聚合文件
    python scripts/pick_groups.py --check         # 聚合过期时退出码 1
    python scripts/pick_groups.py --split-legacy  # 一次性：旧聚合拆成一文件一组
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "references"
ROLES_DIR = REF / "roles"
COUNTERS_DIR = REF / "counters"
CATALOG = REF / "catalog"
STATE = REF / "state"

ROLE_META = CATALOG / "role_groups_meta.json"
COUNTER_META = CATALOG / "counters_meta.json"
ROLE_AGG = CATALOG / "role_groups.json"
VIEW_ADDS_AGG = STATE / "view_role_adds.json"
COUNTER_AGG = CATALOG / "counter_groups.json"

ROLE_SCHEMA = "seer-role-group/1"
ROLE_ADDS_SCHEMA = "seer-role-adds/1"
COUNTER_SCHEMA = "seer-counter-adds/1"

_BAD = re.compile(r'[\\/:*?"<>|\r\n\t]+')


def slug(name: str) -> str:
    """组名 / owner → 文件名（去掉非法字符，中文保留）。"""
    s = _BAD.sub("_", str(name or "")).strip().strip(".")
    return s or "group"


def read_json(path: Path) -> dict:
    """坏 JSON 指名叫文件，不要丢原始 traceback。"""
    p = Path(path)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(
            f"JSON 格式错误：{p}\n"
            f"  第 {exc.lineno} 行第 {exc.colno} 列：{exc.msg}\n"
            "  改好再跑——坏文件跳过会构建出少一项的假结果。"
        ) from None
    except (OSError, UnicodeDecodeError) as exc:
        raise SystemExit(f"读不了文件：{p}（{exc}）") from None


def write_json(path: Path, data) -> None:
    """原子写：中途失败不留下截断的聚合表。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    p = Path(path)
    tmp = p.with_name(p.name + ".tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, p)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _owner_key(value) -> str:
    try:
        return str(int(value))
    except (TypeError, ValueError):
        return str(value).strip()


def scan_roles() -> dict:
    """清点 references/roles/，返回 (组列表, owner 成员表, 元信息)。"""
    info: dict = {
        "exists": ROLES_DIR.is_dir(), "groups": [], "adds": {}, "meta": {},
        "files": [], "keyless": [], "duplicate_keys": [], "duplicate_owners": [],
    }
    if ROLE_META.exists():
        info["meta"] = read_json(ROLE_META)
    if not info["exists"]:
        return info

    groups: dict[str, dict] = {}
    adds: dict[str, list] = {}
    for p in sorted(ROLES_DIR.glob("*.json")):
        if p.name in ("index.json", "_meta.json") or p.name.startswith(("_", "~$")):
            continue
        d = read_json(p)
        if not isinstance(d, dict):
            info["keyless"].append(p.name)
            continue
        rows = d.get("rows")
        if d.get("$schema") == ROLE_ADDS_SCHEMA or (
                isinstance(rows, list) and "owner" in d and "core_role" not in d):
            owner = _owner_key(d.get("owner"))
            if not owner or not owner.lstrip("-").isdigit():
                info["keyless"].append(p.name)
                continue
            if owner in adds:
                info["duplicate_owners"].append(owner)
                continue
            if not isinstance(rows, list):
                info["keyless"].append(p.name)
                continue
            adds[owner] = rows
            info["files"].append(p.name)
            continue

        key = str(d.get("key") or "").strip()
        if not key:
            info["keyless"].append(p.name)
            continue
        if key in groups:
            info["duplicate_keys"].append(key)
            continue
        d.pop("$schema", None)
        d["key"] = key
        groups[key] = d
        info["files"].append(p.name)

    order = [str(x) for x in (info["meta"].get("display_order") or [])]
    rank = {k: i for i, k in enumerate(order)}
    info["groups"] = sorted(groups.values(),
                            key=lambda g: (rank.get(str(g["key"]), 10 ** 6), str(g["key"])))
    info["adds"] = {k: adds[k] for k in sorted(adds, key=lambda x: (len(x), x))}
    return info


def scan_counters() -> dict:
    """清点 references/counters/；被克制没有策展组，只有 owner 成员表。"""
    info: dict = {
        "exists": COUNTERS_DIR.is_dir(), "adds": {}, "meta": {},
        "files": [], "keyless": [], "duplicate_owners": [],
    }
    if COUNTER_META.exists():
        info["meta"] = read_json(COUNTER_META)
    if not info["exists"]:
        return info
    for p in sorted(COUNTERS_DIR.glob("*.json")):
        if p.name in ("index.json", "_meta.json") or p.name.startswith(("_", "~$")):
            continue
        d = read_json(p)
        rows = d.get("rows") if isinstance(d, dict) else None
        owner = _owner_key(d.get("owner")) if isinstance(d, dict) else ""
        if not owner or not owner.lstrip("-").isdigit() or not isinstance(rows, list):
            info["keyless"].append(p.name)
            continue
        if owner in info["adds"]:
            info["duplicate_owners"].append(owner)
            continue
        info["adds"][owner] = rows
        info["files"].append(p.name)
    info["adds"] = {k: info["adds"][k] for k in sorted(info["adds"], key=lambda x: (len(x), x))}
    return info


def _core_role_count() -> int:
    path = CATALOG / "core_roles.json"
    if not path.exists():
        return 0
    try:
        return len(read_json(path).get("core_roles") or {})
    except SystemExit:
        return 0


def build_role_doc(info: dict | None = None) -> dict:
    info = info or scan_roles()
    meta = info["meta"]
    groups = info["groups"]
    stats = {
        "groups": len(groups),
        "members": sum(len(g.get("members") or []) for g in groups),
        "retired_groups": len(meta.get("retired_groups") or []),
        "core_roles": _core_role_count(),
    }
    return {
        "schema_version": meta.get("schema_version", 2.0),
        "generated_at": meta.get("generated_at", ""),
        "grade_defs": meta.get("grade_defs", {}),
        "groups": groups,
        "retired_groups": meta.get("retired_groups", []),
        "stats": stats,
    }


def build_view_adds_doc(info: dict | None = None) -> dict:
    info = info or scan_roles()
    header = info["meta"].get("view_adds") or {}
    return {
        "schema_version": header.get("schema_version", 1.0),
        "updated_at": header.get("updated_at", ""),
        "source": header.get("source", "baseline"),
        "groups": info["adds"],
    }


def build_counter_doc(info: dict | None = None) -> dict:
    info = info or scan_counters()
    meta = info["meta"]
    return {
        "$schema": "seer-counter-groups/1",
        "updated_at": meta.get("updated_at", ""),
        "groups": info["adds"],
        "stats": {
            "owners": len(info["adds"]),
            "rows": sum(len(v) for v in info["adds"].values()),
        },
    }


def docs() -> tuple[dict, dict, dict]:
    role_info = scan_roles()
    return build_role_doc(role_info), build_view_adds_doc(role_info), build_counter_doc()


def _diff(label: str, expected, actual) -> bool:
    if expected == actual:
        return False
    if isinstance(expected, dict) and isinstance(actual, dict):
        keys = sorted(set(expected) | set(actual))
        bad = [k for k in keys if expected.get(k) != actual.get(k)]
        print(f"ERROR: {label} 与目录不同步（差异字段：{'、'.join(bad[:8]) or '顶层类型'}）")
    else:
        print(f"ERROR: {label} 与目录不同步")
    return True


def check() -> int:
    role_info = scan_roles()
    counter_info = scan_counters()
    problems = 0
    for name in role_info["keyless"] + counter_info["keyless"]:
        print(f"ERROR: 文件缺少 key/owner/rows，会被忽略：{name}")
        problems += 1
    for key in role_info["duplicate_keys"]:
        print(f"ERROR: roles 里 key 重复：{key}")
        problems += 1
    for owner in role_info["duplicate_owners"] + counter_info["duplicate_owners"]:
        print(f"ERROR: owner 文件重复：{owner}")
        problems += 1

    pairs = (
        (ROLE_AGG, build_role_doc(role_info), "references/catalog/role_groups.json"),
        (VIEW_ADDS_AGG, build_view_adds_doc(role_info), "references/catalog/view_role_adds.json"),
        (COUNTER_AGG, build_counter_doc(counter_info), "references/catalog/counter_groups.json"),
    )
    for path, expected, label in pairs:
        if not path.exists():
            print(f"ERROR: 缺少 {label}；跑 python scripts/pick_groups.py --write")
            problems += 1
            continue
        try:
            actual = read_json(path)
        except SystemExit:
            problems += 1
            continue
        problems += 1 if _diff(label, expected, actual) else 0
    return 1 if problems else 0


def write() -> int:
    role_doc, view_doc, counter_doc = docs()
    changed = 0
    for path, payload, label in (
        (ROLE_AGG, role_doc, "role_groups.json"),
        (VIEW_ADDS_AGG, view_doc, "view_role_adds.json"),
        (COUNTER_AGG, counter_doc, "counter_groups.json"),
    ):
        payload = json.loads(json.dumps(payload, ensure_ascii=False))
        old = read_json(path) if path.exists() else None
        if old != payload:
            write_json(path, payload)
            changed += 1
        print(f"{label}: {len(payload.get('groups') or [])} 组"
              f"{'（已更新）' if old != payload else '（无变化）'}")
    print(f"wrote {changed} 个聚合文件；目录：references/roles/（{len(role_doc['groups'])} 组）"
          f" references/counters/（{len(counter_doc['groups'])} 组）")
    return 0


def split_legacy(force: bool = False) -> int:
    """一次性迁移：旧 role_groups.json / view_role_adds.json → 一文件一组。"""
    if not ROLE_AGG.exists():
        raise SystemExit(f"{ROLE_AGG} 不存在，没有可拆的旧数据")
    role_doc = read_json(ROLE_AGG)
    view_doc = read_json(VIEW_ADDS_AGG) if VIEW_ADDS_AGG.exists() else {"groups": {}}
    ROLES_DIR.mkdir(parents=True, exist_ok=True)
    COUNTERS_DIR.mkdir(parents=True, exist_ok=True)
    existing = [p for p in ROLES_DIR.glob("*.json")
                if p.name not in ("index.json", "_meta.json")
                and not p.name.startswith(("_", "~$"))]
    if existing and not force:
        raise SystemExit(f"references/roles/ 已有 {len(existing)} 个文件；"
                         "确认要覆盖重拆请加 --force")

    meta = {
        "$schema": "seer-role-groups-meta/1",
        "schema_version": role_doc.get("schema_version", 2.0),
        "generated_at": role_doc.get("generated_at", ""),
        "grade_defs": role_doc.get("grade_defs", {}),
        "retired_groups": role_doc.get("retired_groups", []),
        "display_order": [str(g.get("key")) for g in role_doc.get("groups", []) if g.get("key")],
        "view_adds": {
            "schema_version": view_doc.get("schema_version", 1.0),
            "updated_at": view_doc.get("updated_at", ""),
            "source": view_doc.get("source", "baseline"),
        },
    }
    write_json(ROLE_META, meta)

    for p in existing:
        p.unlink()
    for g in role_doc.get("groups", []):
        key = str(g.get("key") or "").strip()
        if not key:
            raise SystemExit("旧 role_groups.json 里有组没有 key，先修好再拆")
        name = slug(g.get("name") or key) + ".json"
        payload = {"$schema": ROLE_SCHEMA}
        payload.update(g)
        write_json(ROLES_DIR / name, payload)

    for p in ROLES_DIR.glob("owner-*.json"):
        p.unlink()
    for owner, rows in (view_doc.get("groups") or {}).items():
        write_json(ROLES_DIR / f"owner-{slug(owner)}.json",
                   {"$schema": ROLE_ADDS_SCHEMA, "owner": int(owner)
                    if str(owner).lstrip("-").isdigit() else owner, "rows": rows})

    if not COUNTER_META.exists():
        write_json(COUNTER_META, {
            "$schema": "seer-counters-meta/1",
            "updated_at": time.strftime("%Y-%m-%d"),
        })
    for p in COUNTERS_DIR.glob("owner-*.json"):
        p.unlink()

    print(f"拆分完成：{len(role_doc.get('groups', []))} 个组文件 → references/roles/；"
          f"{len(view_doc.get('groups') or {})} 个 owner 文件")
    print("接着跑 python scripts/pick_groups.py --write 生成聚合表")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="相似定位 / 被克制：目录 → 聚合表")
    ap.add_argument("--write", action="store_true", help="由目录生成三个聚合文件")
    ap.add_argument("--check", action="store_true", help="聚合与目录不一致时退出码 1")
    ap.add_argument("--split-legacy", action="store_true", help="一次性把旧聚合拆成一文件一组")
    ap.add_argument("--force", action="store_true", help="配合 --split-legacy 覆盖已有文件")
    args = ap.parse_args()

    if args.split_legacy:
        return split_legacy(args.force)
    if args.write:
        return write()
    if args.check:
        return check()

    role_info = scan_roles()
    counter_info = scan_counters()
    print(f"references/roles/：{len(role_info['groups'])} 组，"
          f"{len(role_info['adds'])} 个 owner 添加文件")
    for g in role_info["groups"]:
        print(f"  - {g.get('name') or g['key']}（{g['key']}，{len(g.get('members') or [])} 只）")
    print(f"references/counters/：{len(counter_info['adds'])} 个 owner 文件")
    if role_info["keyless"] or counter_info["keyless"]:
        print("WARN: 有文件缺少 key/owner/rows：" + "、".join(
            role_info["keyless"] + counter_info["keyless"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
