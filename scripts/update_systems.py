#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一条命令把 references/systems/ 的变化走完整条构建链。

为什么需要它（2026-11-26）：体系从 21 变 22、23 时，只改文件是不够的——
`systems.json` 聚合、`chain_audit.json`（含每项的 chain_review）、`full_audit.json`、
前端内联数据、体系索引快照都要跟着重算，否则 `check_roster.py` 会报一串
"stale"。手工记顺序容易漏，这里固定成一条链：

    [--from-github] 同步文件 → merge_systems → build_chain_audit → build_full_audit
    → rebuild_view → systems_index --write → check_roster（只报结果，不中断）

口径：体系的名字与数量只由 `references/systems/*.json` 决定，没有数量上限；
`systems_meta.json` 的 display_order 只影响排序，新体系会自动排到后面。

用法：
  python scripts/update_systems.py                       # 用本地文件跑完整链
  python scripts/update_systems.py --from-github         # 先从 GitHub 补文件
  python scripts/update_systems.py --from-github --overwrite   # 同名也用仓库版本覆盖
  python scripts/update_systems.py --audit               # 连同链路审计一起重算（会改动已核等级）
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


def run(label: str, args: list[str], allow_fail: bool = False) -> subprocess.CompletedProcess:
    print("\n== " + label)
    proc = subprocess.run([PY] + args, cwd=str(ROOT), capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    out = (proc.stdout or "").strip()
    if out:
        print(out)
    if proc.returncode != 0 and not allow_fail:
        err = (proc.stderr or "").strip()
        if err:
            print(err[-1200:])
        raise SystemExit(f"失败：{label}（退出码 {proc.returncode}）")
    return proc


def system_count() -> int:
    p = ROOT / "references" / "catalog" / "systems.json"
    if not p.exists():
        return 0
    try:
        return len(json.loads(p.read_text(encoding="utf-8")).get("systems") or [])
    except (OSError, json.JSONDecodeError):
        return 0


def sync_display_order() -> dict:
    """把新增的体系追加到 systems_meta.json 的 display_order 末尾。

    display_order 只决定展示顺序，不影响收录；追加是为了让新体系有确定位置，
    也避免每次更新都报「不在展示顺序里」的 WARN。已删体系的 key 保留不动，
    万一文件回来顺序还在。键直接从目录扫，所以可以放在 merge 之前。
    """
    import systems_store

    meta_path = ROOT / "references" / "catalog" / "systems_meta.json"
    sysdir = ROOT / "references" / "systems"
    info = systems_store.scan_dir(sysdir)
    keys = [str(s.get("key")) for s in info["systems"]]
    if not keys:
        return {"added": []}
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    except (OSError, json.JSONDecodeError):
        return {"added": []}
    order = [str(x) for x in (meta.get("display_order") or [])]
    added = [k for k in keys if k not in order]
    if added:
        meta.setdefault("$schema", "seer-systems-meta/1")
        meta["display_order"] = order + added
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"added": added}


def main() -> int:
    ap = argparse.ArgumentParser(description="体系更新链：同步 → 聚合 → 审计 → 重建 → 校验")
    ap.add_argument("--from-github", action="store_true", help="先从 GitHub 补 references/systems 文件")
    ap.add_argument("--overwrite", action="store_true", help="配合 --from-github：同名覆盖本机文件")
    ap.add_argument("--audit", action="store_true",
                    help="重算 chain_audit / full_audit（会按脚本规则重算 evidence_grade、version、link_rule，改动已核等级）")
    ap.add_argument("--no-check", action="store_true", help="最后不跑 check_roster")
    args = ap.parse_args()

    before = system_count()
    if args.from_github:
        cmd = ["scripts/sync_systems_from_github.py"] + (["--overwrite"] if args.overwrite else [])
        run("从 GitHub 同步体系文件", cmd)

    order = sync_display_order()
    if order["added"]:
        print("\n== 展示顺序：新体系追加到末尾：" + "、".join(order["added"]))
    run("聚合体系（单文件 → systems.json）", ["scripts/merge_systems.py"])
    if args.audit:
        run("重算链路审计（chain_audit + systems.json 的 chain_review）", ["scripts/build_chain_audit.py"])
        run("重算全量复查（full_audit.json）", ["scripts/build_full_audit.py"])
    else:
        print("\n== 跳过链路审计重算（默认不动已核等级）")
        print("   新增/删改体系后如 check_roster 报 chain_audit / full_audit stale，"
              "加 --audit 重算；")
        print("   注意 build_chain_audit 会按脚本规则重算 evidence_grade 与 version/link_rule。")
    run("重建前端（references/spirit_synergy_view.html）", ["scripts/rebuild_view.py"])
    run("生成体系索引快照（catalog/systems_index.json）", ["scripts/systems_index.py", "--write"])

    after = system_count()
    print(f"\n体系数：{before} → {after}")
    if args.no_check:
        return 0

    proc = run("校验（check_roster）", ["scripts/check_roster.py"], allow_fail=True)
    lines = (proc.stdout or "").splitlines()
    errors = [ln for ln in lines if ln.startswith("ERROR")]
    warnings = [ln for ln in lines if ln.startswith("WARN")]
    print(f"\n校验结果：{len(errors)} 条 ERROR / {len(warnings)} 条 WARN")
    for ln in errors[:12]:
        print("  " + ln)
    if len(errors) > 12:
        print(f"  ……另有 {len(errors) - 12} 条，完整输出见上")
    if errors:
        print("\n提示：新增体系后若报 section/SKILL.md 相关，先补 SKILL.md 与 SKILL.md 速查表；"
              "其余 stale 报错重跑本脚本即可。")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
