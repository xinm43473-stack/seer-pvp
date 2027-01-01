#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""补齐手机端魂印图标：按魂印编号取 BWIKI 魂印:<id> 子页面的 160px 图。

- 本地已有的 png（assets/seerapi/soulmark/<id>.png）走本地路径，
  路径统一写成 ../assets/seerapi/soulmark/<id>.png，交给前端 fixAsset() 换成真实前缀；
- 本地没有的，写远端 160px 缩略图 URL（前端 onerror 兜底）；
- 主图鉴与隐藏库已加入的精灵优先把图下到本地，保证离线也能显示。

用法：python tools/extend_soul_icons.py
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

APK = Path(__file__).resolve().parent.parent
PEAK = APK                                  # 单工程目录：仓库根
LIB = APK / "assets/data/library.js"
ICONS_JS = APK / "assets/data/soul_icons.js"
ICON_DIR = PEAK / "assets/seerapi/soulmark"
CACHE = APK / "tools/.cache_soul_icons_wiki.json"
API = "https://wiki.biligame.com/seer/api.php"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
HEADERS = {"User-Agent": UA, "Accept": "application/json, text/plain, */*",
           "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
           "Referer": "https://wiki.biligame.com/seer/"}


def load_js(path: Path, var: str):
    raw = path.read_text(encoding="utf-8")
    m = re.search(r"window\." + var + r"\s*=\s*", raw)
    if not m:
        raise SystemExit(f"{path.name}: 找不到 window.{var}")
    body = raw[m.end():].rstrip().rstrip(";")
    return json.loads(body)


def get_json(url: str, tries: int = 3):
    last = None
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(1.0)
    raise last


def soul_ids(lib: dict) -> list[int]:
    ids = set()
    sp = lib.get("spirits") or {}
    rows = sp.values() if isinstance(sp, dict) else sp
    for row in rows:
        if not isinstance(row, dict):
            continue
        for sm in (row.get("soulmarks") or []):
            if isinstance(sm, dict) and isinstance(sm.get("id"), int):
                ids.add(sm["id"])
    return sorted(ids)


def pages(ids: list[int]) -> dict[int, str]:
    out = {}
    for i in range(0, len(ids), 40):
        chunk = ids[i:i + 40]
        titles = urllib.parse.quote("|".join(f"魂印:{sid}" for sid in chunk))
        data = get_json(f"{API}?action=query&format=json&redirects=1&prop=images&imlimit=100&titles={titles}")
        for page in ((data.get("query") or {}).get("pages") or {}).values():
            title = str(page.get("title") or "")
            m = re.search(r"魂印:(\d+)", title)
            if not m:
                continue
            files = [str(im.get("title") or "") for im in (page.get("images") or [])
                     if re.fullmatch(r"(?:File|文件):魂印-\d+\.png", str(im.get("title") or ""))]
            if files:
                out[int(m.group(1))] = files[0]
        print(f"  pages {min(i + 40, len(ids))}/{len(ids)} -> {len(out)}", flush=True)
        time.sleep(0.2)
    return out


def thumbs(titles: list[str]) -> dict[str, str]:
    out = {}
    uniq = sorted(set(titles))
    for i in range(0, len(uniq), 20):
        chunk = uniq[i:i + 20]
        q = urllib.parse.quote("|".join(chunk))
        data = get_json(f"{API}?action=query&format=json&prop=imageinfo&iiprop=url&iiurlwidth=160&titles={q}")
        for page in ((data.get("query") or {}).get("pages") or {}).values():
            title = str(page.get("title") or "")
            info = (page.get("imageinfo") or [{}])[0]
            url = info.get("thumburl") or info.get("url")
            if title and url:
                out[title] = url
        print(f"  urls {min(i + 20, len(uniq))}/{len(uniq)} -> {len(out)}", flush=True)
        time.sleep(0.3)
    return out


def download(sid_url: tuple[int, str]) -> tuple[int, str]:
    sid, url = sid_url
    dst = ICON_DIR / f"{sid}.png"
    if dst.exists() and dst.stat().st_size > 500:
        return sid, ""
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=30) as resp:
            blob = resp.read()
        if not blob.startswith(b"\x89PNG\r\n\x1a\n") or len(blob) < 500:
            return sid, "not png"
        dst.write_bytes(blob)
        return sid, ""
    except Exception as exc:  # noqa: BLE001
        return sid, str(exc)


def main() -> int:
    ICON_DIR.mkdir(parents=True, exist_ok=True)
    lib = load_js(LIB, "SEER_LIBRARY")
    old = load_js(ICONS_JS, "SEER_SOUL_ICONS").get("icons") or {}
    rows = lib.get("spirits") or []
    if isinstance(rows, dict):
        rows = list(rows.values())
    ids = soul_ids(lib)
    missing = [i for i in ids if not (ICON_DIR / f"{i}.png").exists()]
    print(f"soulmarks={len(ids)} local_missing={len(missing)}", flush=True)

    cache = {"files": {}, "urls": {}}
    if CACHE.exists():
        try:
            cache = json.loads(CACHE.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            cache = {"files": {}, "urls": {}}
    files = {int(k): v for k, v in (cache.get("files") or {}).items()}
    urls = dict(cache.get("urls") or {})

    need_pages = [i for i in missing if i not in files]
    if need_pages:
        f = pages(need_pages)
        for sid, title in f.items():
            files[sid] = title
        CACHE.write_text(json.dumps({
            "files": {str(k): v for k, v in files.items()}, "urls": urls,
        }, ensure_ascii=False), encoding="utf-8")
        print(f"wiki pages +{len(f)}", flush=True)

    file_of = {sid: files[sid] for sid in missing if sid in files}
    need_urls = [t for t in file_of.values() if t not in urls]
    if need_urls:
        u = thumbs(need_urls)
        urls.update(u)
        CACHE.write_text(json.dumps({
            "files": {str(k): v for k, v in files.items()}, "urls": urls,
        }, ensure_ascii=False), encoding="utf-8")
    got = {sid: urls.get(f) for sid, f in file_of.items() if urls.get(f)}
    print(f"wiki resolved={len(got)}", flush=True)

    # 主图鉴精灵与手动加入的隐藏库精灵优先落地成本地 png
    keep_ids = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        if row.get("listed") or row.get("id") in set(lib.get("adds") or []):
            for sm in (row.get("soulmarks") or []):
                if isinstance(sm, dict) and isinstance(sm.get("id"), int):
                    keep_ids.add(sm["id"])
    todo = [(sid, got[sid]) for sid in sorted(got) if not (ICON_DIR / f"{sid}.png").exists()]
    if todo:
        fails = []
        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = [pool.submit(download, item) for item in todo]
            for done, fut in enumerate(as_completed(futs), 1):
                sid, err = fut.result()
                if err:
                    fails.append((sid, err))
                if done % 30 == 0 or done == len(futs):
                    print(f"  download {done}/{len(futs)} fail={len(fails)}", flush=True)
        if fails:
            print("  download failures:", fails[:10], flush=True)

    icons = {}
    for sid in ids:
        local = ICON_DIR / f"{sid}.png"
        prev = old.get(str(sid)) or {}
        url = got.get(sid) or prev.get("url") or ""
        icons[str(sid)] = {
            "icon": f"../assets/seerapi/soulmark/{sid}.png" if local.exists() else "",
            "url": url,
        }
    payload = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": "wiki.biligame.com/seer 魂印:<id> 160px thumb；本地图优先",
        "count": len(icons),
        "icons": icons,
    }
    ICONS_JS.write_text("window.SEER_SOUL_ICONS = " + json.dumps(payload, ensure_ascii=False) + ";\n",
                        encoding="utf-8")
    withlocal = sum(1 for v in icons.values() if v["icon"])
    withurl = sum(1 for v in icons.values() if v["url"])
    print(f"done: icons={len(icons)} local={withlocal} remote={withurl}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
