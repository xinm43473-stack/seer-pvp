#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 GitHub 仓库的 seer-peak-pvp/seerdata/systems/ 拉体系文件到本地目录。

为什么需要它（2026-11-26）：前端「更新体系」只能写 localStorage，不会落回
`seerdata/systems/`；而体系的真源是目录里的实际文件（见 systems_store.scan_dir）。
所以「用 GitHub 上的文件更新体系」这条链必须由本脚本完成：拉目录 → 写文件 →
merge_systems → rebuild_view。

注意：仓库目录层级变更过多次（现在本地单工程里是 `seerdata/systems`；
远端历史上有 `seer-peak-pvp/references/systems`、`seer-peak-pvp/seerdata/systems`），
不传 --subdir 时按候选顺序自动探测第一个能列出文件的目录。

口径：
  * 清单只认 GitHub contents API 返回的**实际文件**，不读 index.json 猜名单；
  * 默认**同名不覆盖**（本机文件优先），要覆盖显式加 --overwrite；
  * 写入的是远端原始字节，不重新格式化，避免无意义 diff；
  * 跑完打印目录清点（体系数以实际文件为准，展示顺序只是 systems_meta.json 的提示）。

用法：
  python scripts/sync_systems_from_github.py --dry-run     # 只看会拉哪些
  python scripts/sync_systems_from_github.py               # 补缺（同名跳过）
  python scripts/sync_systems_from_github.py --overwrite    # 强制覆盖本机文件
  python scripts/sync_systems_from_github.py --ref v1.0.0   # 指定 tag/分支

拉完按提示跑：
  python scripts/merge_systems.py
  python scripts/rebuild_view.py
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import systems_store  # noqa: E402

DEFAULT_REPO = "xinm43473-stack/seer-pvp"
REMOTE_SUBDIR_CANDIDATES = ("seerdata/systems", "seer-peak-pvp/seerdata/systems",
                            "seer-peak-pvp/references/systems")
UA = "seer-peak-pvp/systems-sync (+https://github.com/xinm43473-stack/seer-pvp)"


def get(url: str, timeout: float = 20.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def list_remote(repo: str, ref: str, subdir: str) -> list[dict]:
    """GitHub contents API → 目录里的实际 .json 文件（排除 index.json）。"""
    url = "https://api.github.com/repos/%s/contents/%s?ref=%s" % (
        repo, urllib.parse.quote(subdir), urllib.parse.quote(ref))
    try:
        doc = json.loads(get(url).decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:200]
        raise SystemExit(f"读取仓库目录失败：HTTP {exc.code} {body}")
    except (urllib.error.URLError, TimeoutError) as exc:
        raise SystemExit(f"读取仓库目录失败：{exc}")
    if not isinstance(doc, list):
        raise SystemExit("读取仓库目录失败：%s" % str(doc)[:200])
    return [x for x in doc
            if x.get("type") == "file"
            and str(x.get("name", "")).lower().endswith(".json")
            and str(x.get("name", "")).lower() != "index.json"]


def main() -> int:
    ap = argparse.ArgumentParser(description="从 GitHub 拉取 seerdata/systems/ 到本地")
    ap.add_argument("--repo", default=DEFAULT_REPO, help="owner/repo，默认 %s" % DEFAULT_REPO)
    ap.add_argument("--ref", default="main", help="分支或 tag，默认 main")
    ap.add_argument("--subdir", default=None, help="仓库内目录，默认自动探测 seerdata/systems")
    ap.add_argument("--dest", default=None, help="本地目录，默认项目 seerdata/systems")
    ap.add_argument("--overwrite", action="store_true", help="同名也覆盖（默认保留本机文件）")
    ap.add_argument("--dry-run", action="store_true", help="只列清单，不写文件")
    args = ap.parse_args()

    dest = Path(args.dest) if args.dest else (ROOT / "seerdata" / "systems")
    subdir = args.subdir
    files = None
    if subdir:
        files = list_remote(args.repo, args.ref, subdir)
    else:
        last = ""
        for cand in REMOTE_SUBDIR_CANDIDATES:
            try:
                got = list_remote(args.repo, args.ref, cand)
            except SystemExit as exc:
                last = str(exc)
                continue
            if got:
                subdir, files = cand, got
                break
        if not files:
            raise SystemExit("仓库里没有找到体系目录（%s）；%s" % ("、".join(REMOTE_SUBDIR_CANDIDATES), last))
    if not files:
        raise SystemExit("仓库里没有体系文件（%s@%s/%s）" % (args.repo, args.ref, subdir))
    if not args.dry_run:
        dest.mkdir(parents=True, exist_ok=True)   # 2026-12-01：dry-run 必须零写入

    pulled, skipped, failed = [], [], []
    for item in files:
        name = str(item.get("name"))
        target = dest / name
        if target.exists() and not args.overwrite:
            skipped.append(name)
            continue
        if args.dry_run:
            pulled.append(name)
            continue
        # download_url 里的中文是未转义的 UTF-8，urllib 的请求行只接受 ASCII，
        # 所以一律自己拼 raw 地址并对路径段做 percent-encode。
        url = "https://raw.githubusercontent.com/%s/%s/%s/%s" % (
            args.repo, urllib.parse.quote(args.ref),
            urllib.parse.quote(subdir), urllib.parse.quote(name))
        try:
            target.write_bytes(get(url))
            pulled.append(name)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
            failed.append("%s（%s）" % (name, exc))

    verb = "将拉取" if args.dry_run else "已拉取"
    print("%s %d 个；同名跳过 %d 个%s" % (
        verb, len(pulled), len(skipped),
        "" if not args.overwrite else "（--overwrite 已生效，不跳过同名）"))
    for name in pulled:
        print("  +", name)
    if skipped:
        print("  跳过（本机已有）：" + "、".join(skipped))
    if failed:
        print("  失败 %d 个：" % len(failed) + "、".join(failed))

    info = systems_store.scan_dir(dest)
    print("\n目录清点：%d 个体系文件" % len(info["systems"]))
    if info["legacy_index"]:
        print("  WARN seerdata/systems/index.json 已不再读取，建议删掉")
    if info["keyless"]:
        print("  WARN 没有 key、会被忽略：" + "、".join(info["keyless"]))
    if info["missing"]:
        print("  WARN 展示顺序里有 %d 个 key 没有对应文件（只影响排序）：%s"
              % (len(info["missing"]), "、".join(info["missing"])))
    if info["unindexed"]:
        print("  WARN %d 个文件不在展示顺序里，按文件名排到最后：%s"
              % (len(info["unindexed"]), "、".join(info["unindexed"])))
    if not args.dry_run and pulled:
        print("\n下一步：python scripts/merge_systems.py && python scripts/rebuild_view.py")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
