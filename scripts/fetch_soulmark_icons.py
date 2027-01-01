#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按魂印编号抓赛尔号 WIKI 的魂印图。

关键：WIKI 的图片文件名「魂印-<数字>.png」里的数字**不是魂印编号**。
例如魂印 574（重生之翼强化版）对应的是「魂印:574」页面里的「魂印-556.png」。
所以必须按魂印子页面 `魂印:<魂印编号>` 的 `prop=images` 取文件，再取 160px 缩略图。

抓完：
- 存到 assets/seerapi/soulmark/<魂印编号>.png，并覆盖旧的错误图；
- 回填 data/seerapi/spirit_media.json 每个 soulmark 的 soul_icon / soul_icon_url；
- 同步 seerdata/spirit_synergy_view.html 的 DATA.media（每版魂印都带图）。

用法：python scripts/fetch_soulmark_icons.py
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MEDIA = ROOT / "data/seerapi/spirit_media.json"
ICON_MANIFEST = ROOT / "data/seerapi/soulmark_icons.json"
AWAKENING_MANIFEST = ROOT / "data/seerapi/awakening_soulmarks.json"
VIEW = ROOT / "seerdata/spirit_synergy_view.html"
ICONS = ROOT / "assets/seerapi/soulmark"
API = "https://wiki.biligame.com/seer/api.php"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
HEADERS = {
    "User-Agent": UA,
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Referer": "https://wiki.biligame.com/seer/",
}


def get_json(url: str):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_json_retry(url: str, label: str = ""):
    last = None
    for attempt in range(3):
        try:
            return get_json(url)
        except Exception as exc:  # noqa: BLE001
            last = exc
            print(f"  {label} retry {attempt + 1}: {exc}", flush=True)
            time.sleep(0.8 * (attempt + 1))
    raise last


def soul_ids(media: dict) -> list[int]:
    return sorted({
        int(s["id"])
        for row in (media.get("spirits") or {}).values()
        for s in (row.get("soulmarks") or [])
        if isinstance(s, dict) and isinstance(s.get("id"), int)
    })


def query_soul_pages(ids: list[int]) -> dict[int, str]:
    """魂印编号 -> WIKI 图片标题（File:魂印-xxx.png）。"""
    out: dict[int, str] = {}
    for i in range(0, len(ids), 40):
        chunk = ids[i:i + 40]
        titles = "|".join(f"魂印:{sid}" for sid in chunk)
        url = (API + "?action=query&format=json&redirects=1&prop=images&imlimit=100&titles="
               + urllib.parse.quote(titles))
        data = get_json_retry(url, "pages")
        for page in ((data.get("query") or {}).get("pages") or {}).values():
            title = str(page.get("title") or "")
            m = re.search(r"魂印:(\d+)", title)
            if not m or page.get("missing") is not None:
                continue
            sid = int(m.group(1))
            files = [
                str(im.get("title") or "")
                for im in (page.get("images") or [])
                if re.fullmatch(r"(?:File|文件):魂印-\d+\.png", str(im.get("title") or ""))
            ]
            if files:
                out[sid] = files[0]
        print(f"  pages {min(i + 40, len(ids))}/{len(ids)} -> {len(out)}", flush=True)
        time.sleep(0.15)
    return out


def query_file_urls(file_titles: list[str]) -> dict[str, str]:
    """WIKI 文件标题 -> 160px 缩略图 URL。"""
    out: dict[str, str] = {}
    unique = sorted(set(file_titles))
    for i in range(0, len(unique), 20):
        chunk = unique[i:i + 20]
        titles = "|".join(chunk)
        url = (API + "?action=query&format=json&prop=imageinfo&iiprop=url&iiurlwidth=160&titles="
               + urllib.parse.quote(titles))
        data = get_json_retry(url, "urls")
        for page in ((data.get("query") or {}).get("pages") or {}).values():
            title = str(page.get("title") or "")
            info = (page.get("imageinfo") or [{}])[0]
            thumb = info.get("thumburl") or info.get("url")
            if title and thumb:
                out[title] = thumb
        print(f"  urls {min(i + 20, len(unique))}/{len(unique)} -> {len(out)}", flush=True)
        time.sleep(0.35)
    return out


def download(item: tuple[int, str]) -> tuple[int, str]:
    sid, url = item
    dst = ICONS / f"{sid}.png"
    last = ""
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as resp:
                blob = resp.read()
            if not blob.startswith(b"\x89PNG\r\n\x1a\n") or len(blob) < 500:
                last = f"not png ({len(blob)}B)"
                time.sleep(1)
                continue
            dst.write_bytes(blob)
            return sid, ""
        except Exception as exc:  # noqa: BLE001
            last = str(exc)
            time.sleep(1.2 * (attempt + 1))
    return sid, last


def update_media(media: dict, icon_map: dict[int, dict]) -> None:
    for row in (media.get("spirits") or {}).values():
        marks = row.get("soulmarks") or []
        for sm in marks:
            sid = sm.get("id")
            if not isinstance(sid, int):
                continue
            info = icon_map.get(sid)
            if not info:
                continue
            sm["soul_icon"] = info["local"]
            sm["soul_icon_url"] = info["url"]
            sm["soul_icon_file"] = info["file"]
            sm["soul_icon_source"] = f"wiki.biligame.com/seer 魂印:{sid} 160px"
        primary = max(marks, key=lambda x: int(x.get("id") or 0)) if marks else None
        if primary and primary.get("soul_icon"):
            images = row.setdefault("images", {})
            images["soul_icon"] = primary["soul_icon"]
            images["soul_icon_url"] = primary.get("soul_icon_url", "")
            images["soul_icon_file"] = primary.get("soul_icon_file", "")
            images["soul_icon_source"] = primary.get("soul_icon_source", "")


def write_icon_manifest(icon_map: dict[int, dict]) -> None:
    payload = {
        "generated_at": date.today().isoformat(),
        "source": "wiki.biligame.com/seer 魂印:<魂印编号> 子页面 prop=images + 160px thumb",
        "rule": "文件名里的数字是 WIKI 文件编号，不是魂印编号；按魂印子页面匹配。",
        "count": len(icon_map),
        "icons": {
            str(sid): {"file": info.get("file", ""), "local": info.get("local", f"../assets/seerapi/soulmark/{sid}.png"), "url": info.get("url", "")}
            for sid, info in sorted(icon_map.items())
        },
    }
    ICON_MANIFEST.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def update_view(media: dict) -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    import viewdata  # noqa: E402

    data = viewdata.read(VIEW)
    vspirits = (data.get("media") or {}).get("spirits") or {}
    for pid, vrow in vspirits.items():
        src = (media.get("spirits") or {}).get(pid) or {}
        smap = {int(s["id"]): s for s in (src.get("soulmarks") or [])
                if isinstance(s, dict) and isinstance(s.get("id"), int)}
        for soul in (vrow.get("soul") or []):
            sid = soul.get("id")
            info = smap.get(int(sid)) if isinstance(sid, int) else None
            if not info:
                continue
            soul["soul_icon"] = info.get("soul_icon", "")
            soul["soul_icon_url"] = info.get("soul_icon_url", "")
        images = src.get("images") or {}
        if images.get("soul_icon"):
            vim = vrow.setdefault("images", {})
            vim["soul_icon"] = images["soul_icon"]
            vim["soul_icon_url"] = images.get("soul_icon_url", "")
            vim["soul_icon_source"] = images.get("soul_icon_source", "")
    viewdata.save_payload(VIEW, data)


def main() -> int:
    ICONS.mkdir(parents=True, exist_ok=True)
    media = json.loads(MEDIA.read_text(encoding="utf-8"))
    # manifest 已是全库清单（含不在 spirit_media 里的魂印）。保留既有全量条目，
    # 只向 WIKI 查询 media 缺失项 / 本地缺图项，避免重跑把清单缩回 media 的规模。
    existing: dict[int, dict] = {}
    if ICON_MANIFEST.is_file():
        try:
            doc = json.loads(ICON_MANIFEST.read_text(encoding="utf-8")) or {}
            for k, v in (doc.get("icons") or {}).items():
                if str(k).isdigit() and isinstance(v, dict):
                    existing[int(k)] = v
        except (OSError, json.JSONDecodeError):
            existing = {}
    media_ids = set(soul_ids(media))
    ids = sorted(media_ids | set(existing))
    if AWAKENING_MANIFEST.is_file():
        extra = (json.loads(AWAKENING_MANIFEST.read_text(encoding="utf-8"))
                 or {}).get("soulmark_ids") or []
        ids = sorted(set(ids) | {int(x) for x in extra})
    print(f"soulmarks={len(ids)} (media={len(media_ids)}, manifest={len(existing)})", flush=True)

    icon_map: dict[int, dict] = {}
    for sid in ids:
        info = existing.get(sid)
        local_path = ICONS / f"{sid}.png"
        if info and local_path.is_file():
            icon_map[sid] = {
                "local": info.get("local") or f"../assets/seerapi/soulmark/{sid}.png",
                "url": info.get("url", ""),
                "file": info.get("file", ""),
            }
    need_query = sorted(sid for sid in ids if sid not in icon_map or sid in media_ids)
    # 已存在但缺 url/file 的条目也补查一次
    need_query = sorted(set(need_query) | {sid for sid in ids if not icon_map.get(sid, {}).get("url")})
    print(f"wiki query ids={len(need_query)} existing complete={len(icon_map)}", flush=True)

    page_files = query_soul_pages(need_query)
    print(f"wiki pages with soul image={len(page_files)} missing={len(need_query) - len(page_files)}", flush=True)
    missing = [sid for sid in need_query if sid not in page_files]
    if missing:
        print("  missing soul image:", missing[:30], flush=True)

    urls = query_file_urls(list(page_files.values()))
    for sid, file_title in page_files.items():
        url = urls.get(file_title)
        if not url:
            continue
        icon_map[sid] = {
            "local": f"../assets/seerapi/soulmark/{sid}.png",
            "url": url,
            "file": file_title,
        }
    print(f"resolved urls={len(icon_map)}", flush=True)
    missing_png = [sid for sid in ids if not (ICONS / f"{sid}.png").is_file() and not icon_map.get(sid, {}).get("url")]
    if missing_png:
        print(f"ABORT: {len(missing_png)} 个魂印缺本地图且无远程 url，未写盘: {missing_png[:20]}", flush=True)
        return 1

    to_download = [(sid, icon_map[sid]["url"]) for sid in ids
                   if icon_map.get(sid, {}).get("url") and (sid in need_query or not (ICONS / f"{sid}.png").is_file())]
    fails: list[tuple[int, str]] = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(download, item) for item in to_download]
        for done, fut in enumerate(as_completed(futs), 1):
            sid, err = fut.result()
            if err:
                fails.append((sid, err))
            if done % 50 == 0 or done == len(futs):
                print(f"  download {done}/{len(futs)} fail={len(fails)}", flush=True)
    if fails:
        print("DOWNLOAD FAILED", fails[:20], flush=True)
        return 1

    # 清掉不属于当前魂印编号的旧文件；觉醒魂印（如 2176）不在主媒体清单，单独保留。
    keep = {str(sid) for sid in icon_map}
    if AWAKENING_MANIFEST.is_file():
        extra = (json.loads(AWAKENING_MANIFEST.read_text(encoding="utf-8"))
                 or {}).get("soulmark_ids") or []
        keep.update(str(int(x)) for x in extra)
    for p in ICONS.glob("*.png"):
        if p.stem not in keep:
            p.unlink(missing_ok=True)

    update_media(media, icon_map)
    write_icon_manifest(icon_map)
    MEDIA.write_text(json.dumps(media, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    update_view(media)
    print(f"done: local icons={len(list(ICONS.glob('*.png')))} media updated, view updated", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
