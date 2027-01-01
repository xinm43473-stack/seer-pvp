# -*- coding: utf-8 -*-
"""SeerAPI 媒体资料层的唯一压缩实现。

`data/seerapi/spirit_media.json` 是完整资料源；前端只内联当前页面需要的短键结构。
历史上 build_synergy_view.py 和 rebuild_view.py 各写了一份转换逻辑，字段口径容易漂移；
现在只保留这一个实现，两个入口都走这里。
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MEDIA_PATH = ROOT / "data" / "seerapi" / "spirit_media.json"


def _read(path: Path | str | None) -> dict:
    p = Path(path) if path else MEDIA_PATH
    if not p.exists():
        return {"status": "placeholder", "spirits": {}, "stats": {}}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        # 存在但读不出来时必须失败：以前返回空 placeholder，重建会把 226 只
        # 资料层悄悄清空，页面只剩 CDN 兜底，看起来像「图片全挂了」。
        raise RuntimeError(f"资料层读不了：{p}（{exc}）") from exc


def _short_row(row: dict) -> dict:
    soul_rows = [{
        "id": r.get("id"), "text": r.get("text", ""), "desc": r.get("desc", ""),
        "formatted": r.get("formatted", ""), "field": r.get("source_field", ""),
        "primary": bool(r.get("is_primary")), "tags": r.get("tags", []),
        "api": r.get("api_url", ""),
    } for r in row.get("soulmarks", [])]
    skill_rows = []
    for r in row.get("skills", []):
        effect = "；".join(str(x).strip() for x in (r.get("effects") or []) if str(x).strip())[:300]
        desc = str(r.get("info") or "").strip()[:120]
        if not effect and desc and not r.get("effects"):
            effect, desc = desc, ""
        skill_rows.append({
            "id": r.get("id"), "n": r.get("name", ""), "p": r.get("power"),
            "pp": r.get("max_pp"), "pr": r.get("priority"),
            "cat": r.get("category", ""), "t": r.get("type", ""),
            "icon": r.get("type_icon", ""),
            "f": int(bool(r.get("is_fifth"))), "a": int(bool(r.get("is_advanced"))),
            "sp": int(bool(r.get("is_special"))), "lv": r.get("learning_level"),
            "e": effect, "d": desc, "api": r.get("api_url", ""),
        })
    return {
        "name": row.get("name", ""), "rid": row.get("resource_id"),
        "type": (row.get("type") or {}).get("name", ""),
        "images": row.get("images", {}), "soul": soul_rows,
        "skills": skill_rows, "api": row.get("api_url", ""),
    }


def payload(keep_ids: set[int] | set[str] | None = None,
            path: Path | str | None = None) -> dict:
    """把完整媒体资料压成前端短键结构。

    keep_ids 为 None 时保留全部；否则只保留当前页面 nodes 与资料层参照序号。
    统计字段按过滤后的结果重算，避免页面显示“230 只资料”但实际只内联 147 只。
    """
    doc = _read(path)
    keep = None if keep_ids is None else {str(x) for x in keep_ids}
    out: dict[str, dict] = {}
    for key, row in (doc.get("spirits") or {}).items():
        if keep is not None and str(key) not in keep:
            continue
        if isinstance(row, dict):
            out[str(key)] = _short_row(row)
    stats = dict(doc.get("stats") or {})
    stats["spirits"] = len(out)
    stats["with_soulmark"] = sum(1 for x in out.values() if x.get("soul"))
    stats["with_portrait"] = sum(1 for x in out.values() if (x.get("images") or {}).get("portrait"))
    stats["with_avatar"] = sum(1 for x in out.values() if (x.get("images") or {}).get("avatar"))
    stats["soulmark_versions"] = sum(len(x.get("soul") or []) for x in out.values())
    stats["skills"] = sum(len(x.get("skills") or []) for x in out.values())
    stats["images"] = sum(len(x.get("images") or {}) for x in out.values())
    return {
        "status": doc.get("status", "placeholder"),
        "generated_at": doc.get("generated_at", ""),
        "source": doc.get("source", {}),
        "asset_root": doc.get("asset_root", "../assets/seerapi"),
        "field_policy": doc.get("field_policy", {}),
        "stats": stats,
        "spirits": out,
    }
