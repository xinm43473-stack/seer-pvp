#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓取当前官方巅峰池，写入 seerdata/catalog/official_pool.json

数据来源优先走官方 Unity CDN（最上游，更新最快）：

  https://newseer.61.com/Assets/StandaloneWindows64/ConfigPackage/
    PackageManifest_ConfigPackage.version → 清单 → 配置包 → pvp_ban / pvp_ban_expert / pvpCostMode_cost

官方源不可用时自动回退 SeerAPI（GitHub: SeerAPI/seerapi）：

  peak_pool/{0,2,3}          count=0 禁止池 / count=2 限制池 / count=3 准限制池
  peak_expert_pool/0         专家池
  peak_cost_pool/{6,10,20,35} 费用池（6/10/20/35 点）

每期带 start_time / end_time。本脚本只记录当前期次，不做梯度换算——
池只证明 BP 成本与环境地位。

用法:
  python scripts/fetch_peak_pools.py                 # 官方 CDN 优先，失败回退 SeerAPI
  python scripts/fetch_peak_pools.py --source official
  python scripts/fetch_peak_pools.py --source seerapi
"""
import argparse
import json
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from site_config import SEERAPI_BASE

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "seerdata"
DATA = ROOT / "data"
API = SEERAPI_BASE
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
SEERAPI_SOURCE = f"{SEERAPI_BASE}/peak_pool（GitHub: SeerAPI/seerapi）"

POOL_LABEL = {
    0: ("ban", "禁止池（一只都不能带）"),
    2: ("limit", "限制池（最多带 2 只）"),
    3: ("semi_limit", "准限制池（最多带 3 只）"),
}


def get(url, retry=4):
    for i in range(retry):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as resp:
                return json.load(resp)
        except Exception:
            if i == retry - 1:
                raise
            time.sleep(1.5 * (i + 1))


def load_names():
    names = {}
    for f in (DATA / "bwiki/pool.json", REF / "catalog" / "manual_overrides.json"):
        if not f.exists():
            continue
        doc = json.loads(f.read_text(encoding="utf-8"))
        for e in doc.get("elves", doc.get("spirits", [])):
            if isinstance(e, dict) and e.get("id"):
                names[e["id"]] = e.get("name")

    api_doc = DATA / "seerapi/seerapi.json"
    if api_doc.exists():
        for pid, p in json.loads(api_doc.read_text(encoding="utf-8"))["pets"].items():
            names.setdefault(int(pid), p.get("name"))
    return names


def fill_official_names(doc, names):
    """给 official_peak 的池子补上本地精灵名，保持和 SeerAPI 文档同一结构。"""
    pools = {}
    for key, pool in (doc.get("pools") or {}).items():
        ids = [int(i) for i in (pool.get("ids") or [])]
        pools[key] = {
            "count": pool.get("count"),
            "label": pool.get("label") or ("专家池" if key == "expert" else key),
            "ids": ids,
            "names": [names.get(i, str(i)) for i in ids],
        }
    costs = {}
    for key, pool in (doc.get("cost_pools") or {}).items():
        ids = [int(i) for i in (pool.get("ids") or [])]
        costs[key] = {"count": len(ids), "ids": ids}
    return pools, costs


def fetch_from_official(cache_dir=None):
    import official_peak
    doc = official_peak.fetch_official_peak(cache_dir=cache_dir)
    return doc


def fetch_from_seerapi(names):
    pools = {}
    period = None
    for pid, (key, label) in POOL_LABEL.items():
        d = get(f"{API}/peak_pool/{pid}")
        ids = [x["id"] for x in (d.get("pet") or [])]
        pools[key] = {
            "count": d.get("count"),
            "label": label,
            "ids": ids,
            "names": [names.get(i, str(i)) for i in ids],
        }
        period = period or {"start": d.get("start_time"), "end": d.get("end_time")}
        time.sleep(0.2)

    expert = get(f"{API}/peak_expert_pool/0")
    eids = [x["id"] for x in (expert.get("pet") or [])]
    pools["expert"] = {
        "count": expert.get("count"),
        "label": "专家池",
        "ids": eids,
        "names": [names.get(i, str(i)) for i in eids],
    }

    costs = {}
    for c in (6, 10, 20, 35):
        d = get(f"{API}/peak_cost_pool/{c}")
        cids = [x["id"] for x in (d.get("pet") or [])]
        costs[str(c)] = {"count": len(cids), "ids": cids}
        time.sleep(0.2)

    return {
        "generated_at": time.strftime("%Y-%m-%d"),
        "fetched_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": SEERAPI_SOURCE,
        "period": period,
        "pools": pools,
        "cost_pools": costs,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="抓取官方巅峰池并生成 peak_status.json")
    ap.add_argument("--source", choices=("auto", "official", "seerapi"), default="auto",
                    help="auto=官方 Unity CDN 优先，失败回退 SeerAPI")
    ap.add_argument("--cache-dir", default=str(ROOT / "dist" / "cache" / "official_peak"),
                    help="官方配置包缓存目录")
    args = ap.parse_args(argv)

    names = load_names()

    doc = None
    if args.source in ("auto", "official"):
        try:
            raw = fetch_from_official(args.cache_dir)
            pools, costs = fill_official_names(raw, names)
            doc = {
                "generated_at": time.strftime("%Y-%m-%d"),
                "fetched_at": raw.get("fetched_at") or datetime.now().astimezone().isoformat(timespec="seconds"),
                "source": raw.get("source") or "官方 Unity CDN ConfigPackage",
                "source_version": raw.get("source_version") or "",
                "source_hash": raw.get("source_hash") or "",
                "period": raw.get("period") or {},
                "pools": pools,
                "cost_pools": costs,
            }
        except Exception as exc:
            if args.source == "official":
                raise
            print("warn: 官方 Unity CDN 获取失败，回退 SeerAPI：", exc)

    if doc is None:
        doc = fetch_from_seerapi(names)

    out = REF / "catalog" / "official_pool.json"
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("source:", doc.get("source"))
    print("period:", doc["period"])
    for k in ("ban", "limit", "semi_limit", "expert"):
        print("  %-10s count=%s pets=%d" % (k, doc["pools"][k]["count"], len(doc["pools"][k]["ids"])))
    for k in ("6", "10", "20", "35"):
        print("  cost %-5s pets=%d" % (k, len(doc["cost_pools"][k]["ids"])))
    print("written ->", out)

    # 页面实际读的是整形后的 peak_status.json；抓完立即生成，避免两份文件口径漂移。
    try:
        import build_peak_status
        build_peak_status.main([])
    except Exception as exc:  # 生成失败不掩盖抓取结果，留给 --status 单独重跑
        print("warn: peak_status 生成失败:", exc)


if __name__ == "__main__":
    main()