"""抓技能的效果编号与逐条效果（SeerAPI skill_effect[]），产出 data/seerapi/skill_effects.json。

背景：图鉴技能表要按行显示「效果文字 + 官方效果编号」。
SeerAPI 的 /v1/skill/<id> 里 `skill_effect[].info` 是逐条效果原文，
`skill_effect[].effect.id` 就是官方效果编号；本项目 data/ 里只有零散缓存（84 条），
所以这里按页面真正用到的技能 id 批量补齐。

只存编号与效果原文，不存来源（用户 2026-12-12 要求）。

用法：
    python scripts\\fetch_skill_effects.py            # 只补缺失的
    python scripts\\fetch_skill_effects.py --force    # 全部重抓
    python scripts\\fetch_skill_effects.py --limit 50  # 调试：只抓 50 个
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from site_config import SEERAPI_BASE

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
LIB = DATA / "derived" / "spirit_library.json"
MEDIA = DATA / "seerapi" / "spirit_media.json"
OUT = DATA / "seerapi" / "skill_effects.json"
API = SEERAPI_BASE
UA = "seerapi-skill-effects/1.0 (+local project)"
FORMAT = 3


def get_json(url: str, retry: int = 4) -> dict:
    last = None
    for i in range(retry):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=25) as fh:
                return json.loads(fh.read().decode("utf-8"))
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, ValueError) as exc:
            last = exc
            time.sleep(1.2 * (i + 1))
    raise RuntimeError("GET %s failed: %s" % (url, last))


def effect_items(skill: dict) -> list[list]:
    """逐条效果：[[原文, 官方编号]]，按原顺序、去重。"""
    out: list[list] = []
    raw = skill.get("skill_effect")
    rows = raw if isinstance(raw, list) else ([raw] if isinstance(raw, dict) else [])
    for row in rows:
        if not isinstance(row, dict):
            continue
        eff = row.get("effect")
        eid = eff.get("id") if isinstance(eff, dict) else None
        info = row.get("info")
        if not isinstance(info, str):
            info = ""
        info = info.strip()
        if not isinstance(eid, int):
            if not info:
                continue
            eid = None
        item = [info, eid]
        if item not in out:
            out.append(item)
    return out


def collect_skill_ids() -> list[int]:
    ids: set[int] = set()

    def take(rows):
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            sid = row.get("id")
            if isinstance(sid, int):
                ids.add(sid)

    media = json.loads(MEDIA.read_text(encoding="utf-8")) if MEDIA.exists() else {}
    for row in (media.get("spirits") or {}).values():
        take(row.get("skills"))
    lib = json.loads(LIB.read_text(encoding="utf-8")) if LIB.exists() else {}
    for row in (lib.get("spirits") or {}).values():
        take(row.get("skills"))
    return sorted(ids)


def main() -> int:
    ap = argparse.ArgumentParser(description="补齐技能逐条效果与编号")
    ap.add_argument("--force", action="store_true", help="忽略已有结果，全部重抓")
    ap.add_argument("--limit", type=int, default=0, help="只抓前 N 个（调试用）")
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()

    ids = collect_skill_ids()
    if args.limit:
        ids = ids[: args.limit]
    doc = {"format": FORMAT, "generated_at": "", "source": API + "/skill/<id>", "skills": {}}
    if OUT.exists():
        try:
            old = json.loads(OUT.read_text(encoding="utf-8"))
            if isinstance(old.get("skills"), dict) and old.get("format") == FORMAT:
                doc["skills"] = old["skills"]
        except (OSError, ValueError):
            pass
    have = {} if args.force else {str(k): v for k, v in doc["skills"].items()}
    todo = [sid for sid in ids if str(sid) not in have]
    print("skills", len(ids), "cached", len(have), "todo", len(todo))

    done = 0
    failed: list[int] = []

    def work(sid: int):
        try:
            return sid, effect_items(get_json(f"{API}/skill/{sid}"))
        except RuntimeError:
            return sid, None

    if todo:
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            for sid, items in pool.map(work, todo):
                if items is None:
                    failed.append(sid)
                    continue
                have[str(sid)] = items
                done += 1
                if done % 300 == 0:
                    print("  ...", done, "/", len(todo), flush=True)
    # 没抓到的也记成空数组：下次不重复请求，需要重试先删掉这一条
    for sid in failed:
        have.setdefault(str(sid), [])

    doc["skills"] = {k: have[k] for k in sorted(have, key=lambda x: int(x))}
    doc["generated_at"] = time.strftime("%Y-%m-%d %H:%M")
    doc["count"] = len(doc["skills"])
    with_eff = sum(1 for v in doc["skills"].values() if v)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("written", OUT, "| skills", doc["count"], "| with effects", with_eff,
          "| failed", len(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
