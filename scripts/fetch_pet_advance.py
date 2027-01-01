# -*- coding: utf-8 -*-
"""抓 SeerAPI 觉醒（pet_advance）种族值：觉醒前后六维不同，页面按魂印强化开关切。

产物 data/seerapi/pet_advance.json：
    {"count": 29, "pets": {"3994": {"soul_id": 2176, "stats": [183,160,115,80,115,137,790]}}}
stats 顺序与 DATA.race 一致：体力/攻击/防御/特攻/特防/速度/总和。

用法::

    python scripts/fetch_pet_advance.py
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

from site_config import SEERAPI_BASE
API = SEERAPI_BASE
UA = {"User-Agent": "Mozilla/5.0"}
OUT = Path(__file__).resolve().parents[1] / "data" / "seerapi" / "pet_advance.json"


def get(url: str):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def stats_list(bs: dict) -> list:
    keys = ("hp", "atk", "def", "sp_atk", "sp_def", "spd", "total")
    vals = [bs.get(k) for k in keys]
    return vals if all(isinstance(v, (int, float)) for v in vals[:6]) else []


def main() -> int:
    rows, url = [], f"{API}/pet_advance?expand=true&limit=100&offset=0"
    while url:
        doc = get(url)
        rows += doc.get("results") or []
        url = doc.get("next")
    pets = {}
    for row in rows:
        pet = (row.get("pet") or {}).get("id")
        sm = (row.get("soulmark") or {}).get("id")
        st = stats_list(row.get("base_stats") or {})
        if pet and sm and st:
            pets[str(pet)] = {"soul_id": int(sm), "stats": st}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc = {"source": f"{API}/pet_advance?expand=true", "count": len(pets), "pets": pets}
    OUT.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"觉醒 {len(pets)} 只 -> {OUT}（{OUT.stat().st_size} 字节）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
