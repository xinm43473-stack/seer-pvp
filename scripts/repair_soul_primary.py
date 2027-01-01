#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把「最新魂印」统一成 **id 最大那条**（幂等，纯离线）。

为什么要有它（2026-12-05）：同一只精灵的当前魂印，仓库里有两套判定规则——

    build_spirit_media / build_spirit_library   「有 desc_formatting_adjustment 的优先」
    sync_latest_soul / ingest_pets              「id 最大」

SeerAPI 的 soulmark id 是递增的（老魂印在前、强化/新版在后），所以 id 最大才是最新一版。
前一套规则在「老版带格式化文本、新版只有 desc」时会退回老版，实测 21 只图鉴精灵显示旧魂印
（月冕 4147 显示 1376 冰封版，实际最新是 2110 血月版；圣灵守护奥斯卡 3425 显示 740 的旧数值）。

本脚本按 id 最大重算 library / media 两层的 primary 与顶层的 soul / soulmark_text，
并把资料位（spirit_info.soul_mark）拉齐到同一文本——编辑面板读的是资料位，以前它停在旧版
（银月狼王 3171 资料位还写着 32 字的老魂印，资料层已是 113 字的新版）。跑完 `rebuild_view.py`
才会进前端。

用法::

    python scripts/repair_soul_primary.py --dry-run
    python scripts/repair_soul_primary.py
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "data" / "derived" / "spirit_library.json"
MEDIA = ROOT / "data" / "seerapi" / "spirit_media.json"
INFO = ROOT / "data" / "seerapi" / "spirit_info.json"


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def dump(path: Path, doc: dict) -> None:
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def repick(row: dict, id_key: str, primary_key: str) -> tuple[int, int] | None:
    """把 primary 标到 id 最大的那条上；返回 (旧 primary id, 新 primary id)，没变化返回 None。"""
    marks = [m for m in (row.get("soulmarks") or []) if isinstance(m, dict) and m.get("id") is not None]
    if len(marks) < 2:
        return None
    old = next((int(m[id_key]) for m in marks if m.get(primary_key)), None)
    new = max(int(m[id_key]) for m in marks)
    if old == new:
        return None
    for m in marks:
        m[primary_key] = int(m[id_key]) == new
    return (old or 0, new)


def main() -> int:
    ap = argparse.ArgumentParser(description="统一「最新魂印＝id 最大」")
    ap.add_argument("--dry-run", action="store_true", help="只统计，不写文件")
    args = ap.parse_args()

    lib = load(LIB)
    media = load(MEDIA) if MEDIA.exists() else {}

    changed: list[tuple[str, str, int, int]] = []

    for key, row in (lib.get("spirits") or {}).items():
        got = repick(row, "id", "primary")
        if got:
            changed.append(("library", str(row.get("name") or key), got[0], got[1]))
            prim = next((m for m in row["soulmarks"] if m.get("primary")), None)
            if prim is not None:
                row["soul"] = prim.get("text") or ""

    for key, row in (media.get("spirits") or {}).items():
        got = repick(row, "id", "is_primary")
        if got:
            changed.append(("media", str(row.get("name") or key), got[0], got[1]))
            prim = next((m for m in row["soulmarks"] if m.get("is_primary")), None)
            if prim is not None:
                row["soulmark_text"] = prim.get("text") or ""

    # 资料位同步：编辑面板读 spirit_info.soul_mark，必须和「最新一版」同一份文本。
    # 不能只抄资料层——资料层可能比库旧（灾厄女神 3396：资料层停在 709，库里已有 2170），
    # 所以两边各取 primary，按 id 更大者获胜，再写资料位。
    info = load(INFO) if INFO.exists() else {}
    best: dict[str, tuple[int, str]] = {}
    for src in (media.get("spirits") or {}, lib.get("spirits") or {}):
        for key, row in src.items():
            marks = [m for m in (row.get("soulmarks") or [])
                     if isinstance(m, dict) and m.get("id") is not None]
            prim = next((m for m in marks if m.get("primary") or m.get("is_primary")), None)
            if prim is None:
                continue
            cur = best.get(key)
            if cur is None or int(prim["id"]) > cur[0]:
                best[key] = (int(prim["id"]), str(prim.get("text") or ""))
    info_fixed = 0
    for key, row in (info.get("spirits") or {}).items():
        text = (best.get(key) or (0, ""))[1]
        if text and str(row.get("soul_mark") or "").strip() != text.strip():
            row["soul_mark"] = text
            info_fixed += 1

    print("重算 primary：%d 处（library %d / media %d）；资料位对齐 %d" % (
        len(changed),
        sum(1 for x in changed if x[0] == "library"),
        sum(1 for x in changed if x[0] == "media"), info_fixed))
    for where, name, old, new in changed[:15]:
        print("  %-8s %-16s %s → %s" % (where, name, old, new))
    if len(changed) > 15:
        print("  …其余 %d 处" % (len(changed) - 15))

    if args.dry_run:
        print("dry-run：未写文件")
        return 0
    if not changed and not info_fixed:
        print("已全部是 id 最大，无需改动")
        return 0

    dump(LIB, lib)
    if MEDIA.exists():
        dump(MEDIA, media)
    if info_fixed and INFO.exists():
        dump(INFO, info)
    print("已写回：data/derived/spirit_library.json、data/seerapi/spirit_media.json"
          + ("、data/seerapi/spirit_info.json" if info_fixed else ""))
    print("下一步：python scripts/rebuild_view.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
