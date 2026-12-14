# -*- coding: utf-8 -*-
"""体系文件仓库：一个体系一个 JSON 文件。

目录结构（默认 references/systems/）::

    references/systems/         只放体系文件，不放索引
        清PP体系.json           单个体系（扁平存 system 对象，首键 $schema）
    references/catalog/systems_meta.json
                                全局元信息（命名规则／证据等级／退役清单／展示顺序提示）

2026-11-26 用户口径：体系的名字与数量**只由目录里的文件决定**，
`systems_meta.json` 的 `display_order` 只影响展示顺序，缺项忽略、多出的文件按
文件名补在后面。这样单个体系可以独立拷贝／转发，前端「导入体系文件」读的也是这种格式。
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

# 元信息文件（2026-11-26 起从 systems/index.json 迁出）；display_order 只影响展示顺序
META_NAME = "systems_meta.json"


def meta_path_for(root: Path) -> Path | None:
    """体系目录 → 对应的元信息文件：references/systems → references/catalog/systems_meta.json。"""
    root = Path(root)
    if root.parent.name == "references":
        return root.parent / "catalog" / META_NAME
    return None


_BAD = re.compile(r'[\\/:*?"<>|\r\n\t]+')


def slug(key: str) -> str:
    """体系名 → 文件名（去掉非法字符，中文保留）。"""
    s = _BAD.sub("_", str(key or "")).strip().strip(".")
    return s or "system"


def read_json(path: Path) -> dict:
    """读 JSON；坏文件要给可操作的报错，不能让调用方吃原始 traceback。

    2026-11-30：手工改体系文件时写坏一个引号，merge_systems 会抛
    JSONDecodeError 堆栈，看不出是哪个文件；更糟的是如果改成“跳过”，
    会静默构建出少一个体系的假结果。这里直接停，并指名道姓。
    """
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
    """原子写：构建中途失败不会留下半份 JSON。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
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


def load_system_file(path: Path) -> dict:
    """读一个体系文件；兼容扁平对象与 {system: {...}} 两种写法。"""
    d = read_json(path)
    if isinstance(d, dict) and isinstance(d.get("system"), dict):
        d = d["system"]
    if not isinstance(d, dict):
        raise ValueError(f"{path}: 不是对象")
    d.pop("$schema", None)
    d.pop("exported_at", None)
    d.pop("members", None)
    return d


def scan_dir(root: Path, meta_path: Path | None = None) -> dict:
    """按目录里的**实际文件**清点体系；元信息与展示顺序来自目录外的 systems_meta.json。

    2026-11-26 用户口径：体系的名字与数量只由 `*.json` 文件决定。`display_order`
    只决定展示顺序——缺的 key 直接忽略（不再当成"体系丢了"），多出来的文件按文件名
    排在后面。这样即使元信息过期，也不会影响"有哪些体系"。

    返回::

        {
          "root": str, "exists": bool, "meta": dict, "meta_path": str|None,
          "systems": list, "files": [文件名],
          "missing": [display_order 里有、没有文件的 key]（仅提示顺序过期）,
          "unindexed": [有文件、不在 display_order 的 key]（排在最后）,
          "keyless": [没有 key 的文件名],
          "legacy_index": 目录里还留着旧的 index.json（会被忽略，建议删掉）,
        }
    """
    root = Path(root)
    mp = Path(meta_path) if meta_path else meta_path_for(root)
    report: dict = {"root": str(root), "exists": root.is_dir(), "meta": {},
                    "meta_path": str(mp) if mp else None, "systems": [], "files": [],
                    "missing": [], "unindexed": [], "keyless": [], "duplicate_keys": [],
                    "legacy_index": False}
    if not root.is_dir():
        return report
    report["legacy_index"] = (root / "index.json").exists()
    meta: dict = {}
    order: list[str] = []
    if mp and mp.exists():
        d = read_json(mp)
        meta = {k: v for k, v in d.items()
                if k not in ("$schema", "display_order", "order", "systems")}
        raw = d.get("display_order")
        if raw is None:
            raw = d.get("order")          # 兼容旧字段名
        order = [str(x) for x in (raw or [])]
    items: dict[str, dict] = {}
    files: list[str] = []
    keyless: list[str] = []
    for p in sorted(root.glob("*.json")):
        if p.name == "index.json":        # 旧索引：不再读取，只标记
            continue
        s = load_system_file(p)
        key = str(s.get("key") or "").strip()
        if not key:
            keyless.append(p.name)
            continue
        if key in items:
            report["duplicate_keys"].append(key)
            continue
        s["key"] = key
        items[key] = s
        files.append(p.name)
    rank = {k: i for i, k in enumerate(order)}
    systems = sorted(items.values(), key=lambda s: (rank.get(str(s["key"]), 10 ** 6), str(s["key"])))
    report.update(meta=meta, systems=systems, files=files,
                  missing=[k for k in order if k not in items],
                  unindexed=[k for k in items if k not in rank],
                  keyless=keyless)
    return report
