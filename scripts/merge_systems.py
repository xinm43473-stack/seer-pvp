# -*- coding: utf-8 -*-
"""把 references/systems/ 的单体系文件合回 references/catalog/systems.json。

改完某个体系后的标准流程::

    python scripts/merge_systems.py     # 单文件 → 聚合
    python scripts/rebuild_view.py      # 聚合 → 前端内联 DATA（自动同步 systems/）

聚合文件保留给 check_roster / editor_schema / audit 等旧脚本使用。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import systems_store as store  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "references" / "systems"
DST = ROOT / "references" / "catalog" / "systems.json"


def main() -> int:
    info = store.scan_dir(SRC)
    if not info["exists"]:
        raise SystemExit(f"{SRC} 不存在")
    # 2026-11-26 用户口径：体系的名字与数量只由目录里的实际文件决定；
    # 元信息（含展示顺序提示）在 references/catalog/systems_meta.json，缺了也不影响成员。
    if info["legacy_index"]:
        print("WARN: references/systems/index.json 还在，但已不再读取，建议删掉")
    if info["keyless"]:
        print("WARN: 这些文件没有 key，会被忽略：", "、".join(info["keyless"]))
    if info["duplicate_keys"]:
        print("WARN: 这些体系 key 重复，只保留排序后的第一个文件：",
              "、".join(info["duplicate_keys"]))
    if not info["meta"]:
        print("WARN: 找不到 systems_meta.json（元信息：命名规则／证据等级／退役清单）")
    if info["unindexed"]:
        print("WARN: %d 个体系不在展示顺序里，按文件名排到最后：%s"
              % (len(info["unindexed"]), "、".join(info["unindexed"])))
    systems = info["systems"]
    if not systems:
        # 2026-11-30：目录被搬空／盘符没挂上时，按目录为准会把体系清成 0，
        # 页面随即变成空体系。这里默认拒绝，确认要清空再加 --allow-empty。
        prev = 0
        if DST.exists():
            try:
                prev = len(json.loads(DST.read_text(encoding="utf-8")).get("systems") or [])
            except Exception:  # noqa: BLE001 - 旧表坏了也不该阻止本次判断
                prev = 0
        if prev and "--allow-empty" not in sys.argv:
            raise SystemExit(
                f"{SRC} 里一个体系文件都没有，但聚合表里有 {prev} 个。\n"
                "  为防误清空，本次已停止；确实要清空请加 --allow-empty。")
        print(f"WARN: {SRC} 里没有体系文件，按目录为准清空聚合表")
    out = dict(info["meta"])
    out["systems"] = systems
    store.write_json(DST, out)
    print(f"merged {len(systems)} systems -> {DST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
