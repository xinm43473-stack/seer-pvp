#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""修回资料层技能的 `info`（战报短句）字段，清掉「info 被写成效果全文」的污染（幂等）。

背景（2026-12-05）：字段约定是 `info`＝战报短句（可空）、`effects`＝效果句数组。
`repair_skill_effects.py` 在补效果时把 `media.info` 直接覆盖成了效果全文（并把原战报句
塞进 `desc`），于是前端 `skillsOf()` → `d = info`、`e = effects.join()` 两列显示同一段话：
实测 2610/4488 条媒体技能 `info == effects 拼接`，技能表里「技能效果」和「战报描述」重复。

修法：`info == effects 拼接` 时——`desc` 里有战报句就还原成 `info`，否则清空 `info`。
`effects` 一律不动（效果的唯一来源）。跑完 `rebuild_view.py` 才会进前端。

用法::

    python scripts/repair_skill_info.py --dry-run
    python scripts/repair_skill_info.py
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MEDIA = ROOT / "data" / "seerapi" / "spirit_media.json"
LIB = ROOT / "data" / "derived" / "spirit_library.json"


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def dump(path: Path, doc: dict) -> None:
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def looks_like_flavor(text: str) -> bool:
    """战报短句：短、没有分句符号、通常不含数字（与 repair_skill_effects 同一判据）。"""
    t = str(text or "").strip()
    if not t or len(t) > 18:
        return False
    return not any(ch in t for ch in "；。，,、") and not any(ch.isdigit() for ch in t)


def main() -> int:
    ap = argparse.ArgumentParser(description="修回资料层技能 info（战报短句）")
    ap.add_argument("--dry-run", action="store_true", help="只统计，不写文件")
    args = ap.parse_args()

    media = load(MEDIA)
    lib = load(LIB)
    restored = cleared = dup_lib = 0
    samples: list[tuple[str, str, str]] = []

    for row in (media.get("spirits") or {}).values():
        for sk in row.get("skills") or []:
            effs = [str(x).strip() for x in (sk.get("effects") or []) if str(x).strip()]
            info = str(sk.get("info") or "").strip()
            if not effs or not info or info != "；".join(effs):
                continue
            desc = str(sk.get("desc") or "").strip()
            if desc and looks_like_flavor(desc):
                sk["info"] = desc
                restored += 1
            else:
                sk["info"] = ""
                cleared += 1
            if len(samples) < 6:
                samples.append((row.get("name") or "", sk.get("name") or "", sk["info"] or "（清空）"))

    # 库行同一条规则（build 时 e=效果、d=战报句）；只处理 e 与 d 一模一样的行
    for row in (lib.get("spirits") or {}).values():
        for sk in row.get("skills") or []:
            e = str(sk.get("e") or "").strip()
            d = str(sk.get("d") or "").strip()
            if e and d and e == d:
                sk["d"] = ""
                dup_lib += 1

    print("媒体技能：还原战报句 %d 条，清空重复 info %d 条；库行 e==d 清 d %d 条"
          % (restored, cleared, dup_lib))
    for name, sk, info in samples:
        print("  %-12s %-10s → %s" % (name, sk, info))

    if args.dry_run:
        print("dry-run：未写文件")
        return 0
    if not (restored or cleared or dup_lib):
        print("无需改动")
        return 0
    dump(MEDIA, media)
    dump(LIB, lib)
    print("已写回：data/seerapi/spirit_media.json、data/derived/spirit_library.json")
    print("下一步：python scripts/rebuild_view.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
