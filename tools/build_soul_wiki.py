# -*- coding: utf-8 -*-
"""生成 assets/data/soul_wiki.js：BWIKI 魂印描述（逐条带 boss 有效/无效 标注）。

为什么单独做这份：APK 现有的魂印文本来自 seerapi 的 desc/media 字段，
大量条目的「(boss无效)」标注在采集时被丢掉（例如重生之翼整条都没有标注），
只按那句文本判断必然大面积判错。BWIKI 的魂印文本是逐条写明 boss 有效性的，
这里把它单独落库，详情页优先用它作为展示与判定文本。

用法：python tools/build_soul_wiki.py
"""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "data", "seerapi", "soul_full.json")
OUT = os.path.join(ROOT, "assets", "data", "soul_wiki.js")

# 外部资料校准：BWIKI 个别页面缺逐条标注时的覆盖表。唯一来源在 data/derived，
# 由桌面 rebuild_view.py 与本脚本共用，避免两端各写一份字典后漂移。
OVERRIDES_PATH = os.path.join(ROOT, "data", "derived", "soul_wiki_overrides.json")
try:
    with open(OVERRIDES_PATH, encoding="utf-8") as _f:
        OVERRIDES = json.load(_f).get("overrides") or {}
except (OSError, json.JSONDecodeError) as exc:
    raise SystemExit(f"无法读取 {OVERRIDES_PATH}: {exc}")

def main():
    with open(SRC, encoding="utf-8") as f:
        raw = json.load(f)
    souls = raw.get("souls") or {}

    table = {}
    ids = {}
    stats = {"total": 0, "kept": 0, "with_boss": 0}
    # soul_full.souls 的键是精灵 id（pid），item["sid"] 才是魂印 id；__ids__ 保存 pid -> sid 供旧版匹配。
    for pid, item in souls.items():
        stats["total"] += 1
        text = (item.get("text") or "").strip()
        if not text:
            continue
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        text = OVERRIDES.get(str(pid), text)
        table[str(pid)] = text
        if item.get("sid") is not None:
            ids[str(pid)] = item.get("sid")
        stats["kept"] += 1
        if re.search(r"boss\s*[>＞:：]?\s*(?:效果|特效)?\s*(?:有效|无效)", text, re.I):
            stats["with_boss"] += 1

    if ids:
        table["__ids__"] = ids
    body = json.dumps(table, ensure_ascii=False, separators=(",", ":"))
    header = (
        "/* 自动生成，不要手改：python tools/build_soul_wiki.py */\n"
        "/* 数据源：BWIKI 魂印页（逐条标注 boss 有效/无效），只用于魂印展示与 boss 判定 */\n"
    )
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(header)
        f.write("window.SEER_SOUL_WIKI=")
        f.write(body)
        f.write(";\n")

    size = os.path.getsize(OUT)
    print("[soul-wiki] 源 %d 条 → 写入 %d 条（含 boss 标注 %d 条）  %.1f KB"
          % (stats["total"], stats["kept"], stats["with_boss"], size / 1024))


if __name__ == "__main__":
    main()