#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""评级数据迁移：旧带称号/自由文本 → 九档标准星级（可复现）。

档位唯一口径：seerdata/catalog/editor_schema.json#rating（terms.rating），
与手机端、桌面端编辑器共用同一份词表，不在脚本里另藏档位列表。

规则（2027-01-01 用户口径）：
  - 标准星级原样保留；
  - 带称号/分隔符/空格的旧文本（如「九星·唯一真神」「五星·旧时代强者·次世代新星」）
    解析回对应星级；
  - 「暂无评级」与空串统一为空串（展示层仍回落「暂无评级」）；
  - 「暂定六星」含六星，映射为「六星」；
  - 「论外」及其带称号形式保留为「论外」；
  - 无法对应星级的自定义文本（如「特殊」「草王真可爱」）原样保留，列入报告待人工定夺。

用法::

    python scripts/migrate_rating_stars.py            # 备份 + 迁移 + 落盘报告
    python scripts/migrate_rating_stars.py --dry-run  # 只统计与出报告，不写数据
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RATING_DIR = ROOT / "seerdata" / "state" / "edits" / "rating"
BACKUP_ROOT = ROOT / "_backup"
CSV_PATH = ROOT / "seerdata" / "catalog" / "spirit_master_list.csv"
SCHEMA_PATH = ROOT / "seerdata" / "catalog" / "editor_schema.json"
REPORT_PATH = ROOT / "docs" / "rating_migration_report.json"

CN_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
          "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
# 档位 → 数值（半星 +0.5），用于把带称号文本解析回标准星级。
VALUE_BY_LABEL = {}
SPLIT_RE = re.compile(r"[·•・:：\s/／\-—]+")
STAR_RE = re.compile(r"^([一二三四五六七八九十]|\d+)(半)?星$")


def load_canonical() -> list[str]:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    labels = list(schema.get("rating", []))
    for label in labels:
        half = label.endswith("半")
        head = label[:-1] if half else label
        head = head[:-1] if head.endswith("星") else head
        num = CN_NUM.get(head) if not head.isdigit() else int(head)
        VALUE_BY_LABEL[label] = num + (0.5 if half else 0)
    return labels


def load_names() -> dict[int, str]:
    names: dict[int, str] = {}
    if CSV_PATH.is_file():
        with CSV_PATH.open(encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                try:
                    names[int(row["序号"])] = row.get("名称", "") or ""
                except (KeyError, TypeError, ValueError):
                    continue
    # 主表 CSV 未覆盖的隐藏库/新精灵：名字回退到手机端数据包 core.js 节点表，再回退 library.js。
    for rel in (r"assets\data\core.js", r"assets\data\library.js"):
        data_js = ROOT / rel
        if not data_js.is_file():
            continue
        text = data_js.read_text(encoding="utf-8")
        eq = text.find("=")
        try:
            doc = json.loads(text[eq + 1:].strip().rstrip(";"))
            spirits = doc.get("nodes") if "nodes" in doc else doc.get("spirits")
            for node in spirits or []:
                try:
                    names.setdefault(int(node["id"]), node.get("name") or "")
                except (KeyError, TypeError, ValueError):
                    continue
        except (json.JSONDecodeError, ValueError):
            pass
    # 最新更新精灵的名字最后回退到 state/spirit_updates.json。
    updates = ROOT / "seerdata" / "state" / "spirit_updates.json"
    if updates.is_file():
        try:
            doc = json.loads(updates.read_text(encoding="utf-8"))
            for node in (doc.get("spirits") or {}).values():
                try:
                    names.setdefault(int(node["id"]), node.get("name") or "")
                except (KeyError, TypeError, ValueError):
                    continue
        except (json.JSONDecodeError, ValueError):
            pass
    return names


def map_value(raw: str) -> tuple[str, str, str]:
    """返回 (新值, 处置类别, 说明)。类别：keep / map / clear / preserve。"""
    s = (raw or "").strip()
    if s == "" or s == "暂无评级":
        return "", "clear", "无评级：统一为空串（展示层回落「暂无评级」）"
    if s in VALUE_BY_LABEL:
        return s, "keep", "标准星级，原样保留"
    if s == "论外" or s.startswith("论外"):
        return "论外", "preserve", "「论外」非星级，按口径原样保留"
    if s == "暂定六星":
        return "六星", "map", "「暂定六星」含六星，映射为「六星」"
    head = SPLIT_RE.split(s)[0].strip()
    m = STAR_RE.match(head)
    if m:
        token = m.group(1)
        num = CN_NUM.get(token) if not token.isdigit() else int(token)
        val = num + (0.5 if m.group(2) else 0)
        for label, v in VALUE_BY_LABEL.items():
            if v == val:
                return label, "map", f"旧带称号文本「{s}」解析为「{label}」"
    return s, "preserve", "非星级自定义文本，无法对应星级，原样保留待人工定夺"


def main() -> int:
    ap = argparse.ArgumentParser(description="评级数据迁移到九档标准星级")
    ap.add_argument("--dry-run", action="store_true", help="只统计与出报告，不写数据")
    args = ap.parse_args()

    canonical = load_canonical()
    names = load_names()

    files = sorted(RATING_DIR.glob("*.json"))
    if not files:
        print("rating 目录为空，无需迁移。")
        return 0

    backup_dir = None
    if not args.dry_run:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_dir = BACKUP_ROOT / f"rating-{stamp}"
        shutil.copytree(RATING_DIR, backup_dir)

    changed: list[dict] = []
    preserved: list[dict] = []
    cleared: list[dict] = []
    mapping: dict[str, dict[str, int]] = {}
    missing_names: list[int] = []

    for path in files:
        doc = json.loads(path.read_text(encoding="utf-8"))
        sid = int(doc["id"])
        old = str(doc.get("rating") or "")
        new, kind, note = map_value(old)
        name = names.get(sid, "")
        if not name:
            missing_names.append(sid)
        row = {"id": sid, "name": name, "old": old, "new": new, "note": note}

        bucket = mapping.setdefault(old, {"new": new, "count": 0})
        bucket["count"] += 1

        if kind == "preserve":
            preserved.append(row)
        elif kind == "clear":
            cleared.append(row)
        elif new != old:
            changed.append(row)

        if not args.dry_run and new != old:
            doc["rating"] = new
            path.write_text(
                json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "dry_run": args.dry_run,
        "canonical": canonical,
        "backup_dir": str(backup_dir) if backup_dir else None,
        "total_files": len(files),
        "mapping": {
            old: {"new": v["new"], "count": v["count"]}
            for old, v in sorted(mapping.items(), key=lambda kv: kv[0])
        },
        "changed": changed,
        "preserved": preserved,
        "cleared": cleared,
        "missing_names": missing_names,
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print(f"文件总数: {len(files)}  迁移改动: {len(changed)}  清空: {len(cleared)}  保留未改: {len(preserved)}")
    if backup_dir:
        print(f"备份目录: {backup_dir}")
    print(f"报告: {REPORT_PATH}")
    if missing_names:
        print(f"警告: {len(missing_names)} 只精灵在主表 CSV 中缺名字: {missing_names[:20]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
