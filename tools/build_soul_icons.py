from __future__ import annotations

import json
import time
from pathlib import Path

APK = Path(__file__).resolve().parent.parent
REPO = APK                                  # 单工程目录：仓库根
MEDIA = REPO / "data/seerapi/spirit_media.json"
OUT = APK / "assets/data/soul_icons.js"

# 单工程后页面素材路径 "../assets/..." 对手机页面（根 index.html）与电脑端通用，无需换前缀。

media = json.loads(MEDIA.read_text(encoding="utf-8"))
icons = {}
for row in (media.get("spirits") or {}).values():
    for sm in row.get("soulmarks") or []:
        sid = sm.get("id")
        icon = str(sm.get("soul_icon") or "")
        if not isinstance(sid, int) or not icon:
            continue
        filename = icon.rsplit("/", 1)[-1]
        if not (REPO / "assets/seerapi/soulmark" / filename).is_file():
            continue
        icons[str(sid)] = {"icon": icon, "url": str(sm.get("soul_icon_url") or "")}

# 本脚本只覆盖 media 中能直接定位的条目（历史约 283 条），全量由 extend_soul_icons.py 补齐；
# 写入前合并已有图标表，避免误跑本脚本把已补齐的旧版/远端图标条目抹掉。
existing = {}
if OUT.is_file():
    try:
        prev = json.loads(OUT.read_text(encoding="utf-8").split("=", 1)[1].strip().rstrip(";"))
        existing = prev.get("icons") if isinstance(prev.get("icons"), dict) else {}
    except (OSError, ValueError, IndexError):
        existing = {}
for sid, row in existing.items():
    icons.setdefault(str(sid), row)
icons = {k: icons[k] for k in sorted(icons, key=lambda x: (not x.isdigit(), int(x) if x.isdigit() else 0, x))}

payload = {
    "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    "source": "data/seerapi/spirit_media.json + 保留已有图标条目",
    "count": len(icons),
    "icons": icons,
}
OUT.write_text(
    "window.SEER_SOUL_ICONS = "
    + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    + ";\n",
    encoding="utf-8",
)
print(f"written {OUT} count={len(icons)} bytes={OUT.stat().st_size}")
