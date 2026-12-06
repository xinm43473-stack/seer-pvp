# -*- coding: utf-8 -*-
"""用本地技能缓存修回「技能效果」字段（e）。

背景（2026-12-02）：一批精灵入库时把 SeerAPI 的 `info`（战报短句，如「命中降低了」）
写进了 `e`，真正的效果全文留在 `skill_effect[].info`／缓存 `effect` 里。后果是
名词检索、技能表、术语高亮都读不到「红幕／蓝幕」这类只出现在技能效果里的词。

做法：以 `data/seerapi/skills_full.json` 的 `effect` 为准（离线，不联网），
只在缓存有非空 effect 且与当前 `e` 不同时改写：

    e = 缓存 effect（效果全文）
    d = 原来的 e（若原来那串像战报短句且 d 为空，移到 d 保留）

用法::

    python scripts/repair_skill_effects.py --dry-run     # 只统计
    python scripts/repair_skill_effects.py               # 写回库与资料层
    python scripts/repair_skill_effects.py --ids 4861,4364
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "data" / "derived" / "spirit_library.json"
MEDIA = ROOT / "data" / "seerapi" / "spirit_media.json"
CACHE = ROOT / "data" / "seerapi" / "skills_full.json"

sys.path.insert(0, str(ROOT / "scripts"))


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def dump(path: Path, doc: dict) -> None:
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def looks_like_flavor(text: str) -> bool:
    """战报短句：很短、没有分句符号、通常不含数字。"""
    t = text.strip()
    if not t:
        return False
    if len(t) > 18:
        return False
    return not any(ch in t for ch in "；。，,、") and not any(ch.isdigit() for ch in t)


def main() -> int:
    ap = argparse.ArgumentParser(description="用缓存修回技能效果字段")
    ap.add_argument("--dry-run", action="store_true", help="只统计，不写文件")
    ap.add_argument("--ids", default="", help="只修这些精灵，逗号分隔")
    args = ap.parse_args()

    cache = (load(CACHE).get("skills") or {}) if CACHE.exists() else {}
    if not cache:
        raise SystemExit("skills_full.json 缺失或为空")

    lib = load(LIB)
    rows = lib.get("spirits") or {}
    media = load(MEDIA) if MEDIA.exists() else {}
    mrows = media.get("spirits") or {}

    only = {x.strip() for x in args.ids.split(",") if x.strip()}
    changed = same = missing = 0
    touched_spirits: set[str] = set()
    for key, row in rows.items():
        if only and str(key) not in only:
            continue
        for sk in row.get("skills") or []:
            hit = cache.get(str(sk.get("id")))
            if not hit:
                missing += 1
                continue
            eff = str(hit.get("effect") or "").strip()
            cur = str(sk.get("e") or "").strip()
            if not eff or eff == cur:
                same += 1
                continue
            # 原 e 若像战报短句，挪到 d；否则保持 d 原样
            if looks_like_flavor(cur) and not str(sk.get("d") or "").strip():
                sk["d"] = cur
            sk["e"] = eff
            changed += 1
            touched_spirits.add(str(key))

        # 资料层同步（页面技能表读的是 media）
        # 2026-12-05：这里以前把 media.info 直接覆盖成效果全文，等于把「战报短句」字段写成了
        # 「效果」，前端 skillsOf() 的 d 与 e 就变成同一段话（技能表里效果＋战报描述重复，
        # 实测 2610/4488 条）。字段约定是 info＝战报短句（可空）、effects＝效果句数组，
        # 所以这里只写 effects；info 若已经不是战报短句（长句/含标点），清空而不是塞效果。
        med = mrows.get(str(key))
        if med:
            for msk in med.get("skills") or []:
                hit = cache.get(str(msk.get("id")))
                if not hit:
                    continue
                eff = str(hit.get("effect") or "").strip()
                if not eff:
                    continue
                cur = str(msk.get("info") or "").strip()
                if eff == cur:
                    continue
                if cur and not looks_like_flavor(cur):
                    msk["info"] = ""
                msk["effects"] = [eff]

    print("技能 %d 条：改 %d，已一致 %d，缓存缺 %d；涉及精灵 %d 只"
          % (changed + same + missing, changed, same, missing, len(touched_spirits)))
    if args.dry_run:
        print("dry-run：未写文件")
        return 0
    if not changed:
        print("无需改动")
        return 0
    dump(LIB, lib)
    if MEDIA.exists():
        dump(MEDIA, media)
    print("已写回：data/derived/spirit_library.json"
          + ("、data/seerapi/spirit_media.json" if MEDIA.exists() else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
