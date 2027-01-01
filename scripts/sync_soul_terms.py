#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""魂印名词（专属／通用／时点）一条命令更新。

为什么要有它：名词表以前靠 `fetch_glossary.py` 写 `data/seerapi_media/raw/`，
那个原始层删掉后就再也生成不了，新精灵的专属词（天机／洞天机…）永远进不来。
现在固定成三步，任何新词都能自动进来，不需要逐只改：

    fetch_glossary.py   抓最新术语表（data/seerapi/glossary.json + battle_effects.json）
    build_soul_terms.py 术语表 + 魂印原文 → data/derived/soul_terms.json
    rebuild_view.py     内联进前端 DATA.terms（不重建页面就看不到）

用法：
  python scripts/sync_soul_terms.py            # 三步全跑
  python scripts/sync_soul_terms.py --no-build # 只更新词典，不重建页面
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TERMS = ROOT / "data" / "derived" / "soul_terms.json"
PY = sys.executable


def term_names() -> set[str]:
    try:
        doc = json.loads(TERMS.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    return set((doc.get("terms") or {}).keys())


def run(label: str, args: list[str]) -> None:
    print("\n== " + label)
    proc = subprocess.run([PY] + args, cwd=str(ROOT), capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    out = (proc.stdout or "").strip()
    if out:
        print(out)
    if proc.returncode != 0:
        err = (proc.stderr or "").strip()
        if err:
            print(err[-1000:])
        raise SystemExit(f"失败：{label}（退出码 {proc.returncode}）")


def main() -> int:
    ap = argparse.ArgumentParser(description="更新魂印名词词典并重建前端")
    ap.add_argument("--no-build", action="store_true", help="只更新词典，不重建页面")
    args = ap.parse_args()

    before = term_names()
    run("抓取 SeerAPI 术语表 / 异常状态", ["scripts/fetch_glossary.py"])
    run("重建名词词典（soul_terms.json）", ["scripts/build_soul_terms.py"])
    after = term_names()

    added = sorted(after - before)
    removed = sorted(before - after)
    print(f"\n名词：{len(before)} → {len(after)}")
    if added:
        print(f"  新增 {len(added)} 条：" + "、".join(added[:12]) + ("…" if len(added) > 12 else ""))
    if removed:
        print(f"  消失 {len(removed)} 条：" + "、".join(removed[:8]) + ("…" if len(removed) > 8 else ""))

    if not args.no_build:
        run("重建前端（内联 DATA.terms）", ["scripts/rebuild_view.py"])
        print("\n完成：页面里的名词已同步。新增精灵的魂印若含新词，刷新页面即可看到划线解释。")
    else:
        print("\n已跳过页面重建；要显示到前端请跑 python scripts/rebuild_view.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
