# -*- coding: utf-8 -*-
"""抓 SeerAPI 魂印标签（soulmark_tag 20 类）→ 反查成「魂印 id → 标签名」。

原始 raw 文件在 2026-12-11 清理来源资料时删掉了，导致 rebuild 的
`soul_tags_by_library()` 反查不到标签、除主表 227 只以外的精灵都没有魂印标签。
这里按标签接口自带的 soulmark 成员列表反查，20 个请求搞定全库。

产物 data/seerapi/soulmark_tags.json：
    {"source": "...", "count": 1966, "marks": {"1253": ["强攻","额外伤害"], ...}}

用法::

    python scripts/fetch_soulmark_tags.py
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

from site_config import SEERAPI_BASE
API = SEERAPI_BASE
UA = {"User-Agent": "Mozilla/5.0"}
OUT = Path(__file__).resolve().parents[1] / "data" / "seerapi" / "soulmark_tags.json"


def get(url: str):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def main() -> int:
    doc = get(f"{API}/soulmark_tag?expand=true&limit=100&offset=0")
    marks: dict[str, list[str]] = {}
    for row in doc.get("results") or []:
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        for ref in row.get("soulmark") or []:
            sid = ref.get("id") if isinstance(ref, dict) else None
            if isinstance(sid, int):
                marks.setdefault(str(sid), []).append(name)
    for sid in marks:
        marks[sid] = sorted(set(marks[sid]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"source": f"{API}/soulmark_tag?expand=true",
                               "count": len(marks), "marks": marks},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"魂印标签 {len(marks)} 条魂印 / {OUT.stat().st_size} 字节 -> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
