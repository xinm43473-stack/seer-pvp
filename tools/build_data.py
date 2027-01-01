#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从主站页面 DATA 生成手机端数据包。

数据唯一真源仍是 seerdata/spirit_synergy_view.html 里的内联 DATA
（再由 seerdata/state、systems、counters、peak 构建而来）。本脚本只做两件事：

1. 读 DATA，按手机端需要拆成三份：
   - assets/data/core.js   首屏必需（主列表/体系/巅峰池/名词/技能效果编号/编辑器 schema）
   - assets/data/library.js 隐藏精灵库（约 10 MB，点「添加到列表」时才加载）
   - assets/data/effects.js 效果代码反查索引（点技能代码时才加载）
2. 统一图片路径前缀为 "../assets/..."：单工程下手机页面（根 index.html）、
   手机端预览（8765 /index.html）与电脑端页面读的素材都是同一份 assets/。

用法::

    python tools\\build_data.py
    python tools\\build_data.py --repo <仓库根路径>
    python tools\\build_data.py --out <数据包输出目录>
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent                     # 单工程仓库根
DEFAULT_REPO = ROOT
PAGE_REL = Path("seerdata") / "spirit_synergy_view.html"
ASSET_PREFIX = "../assets/"

# 首屏核心层：顺序固定，便于 diff
CORE_KEYS = [
    "generated_at", "build", "build_id", "stats",
    "nodes", "systems", "media", "race", "race_adv", "soul_tags", "terms",
    "role_adds", "counter_adds", "peak", "editor", "deletions", "attr_types",
]


def fix_paths(value, prefix: str):
    """把页面素材路径统一到手机页面（根 index.html）视角：../assets/..."""
    if isinstance(value, dict):
        return {k: fix_paths(v, prefix) for k, v in value.items()}
    if isinstance(value, list):
        return [fix_paths(v, prefix) for v in value]
    if isinstance(value, str) and value.startswith("../assets/"):
        return prefix + value[len("../assets/"):]
    return value


def _skill_text_map(payload) -> dict[str, str]:
    """技能 id → 已合并的效果文本；用于和官方效果编号逐条对齐。"""
    out: dict[str, str] = {}

    def take(skills):
        for sk in skills or []:
            if isinstance(sk, dict) and sk.get("id") is not None:
                out[str(sk["id"])] = str(sk.get("e") or "")

    for row in ((payload.get("media") or {}).get("spirits") or {}).values():
        take(row.get("skills"))
    for row in ((payload.get("library") or {}).get("spirits") or []):
        take(row.get("skills"))
    return out


def _effect_parts(text) -> list[str]:
    return [x.strip() for x in re.split(r"[；;\n]+", str(text or "")) if x.strip()]


def _effect_pair(row):
    if isinstance(row, (list, tuple)):
        return [str(row[0] or "").strip(), row[1] if len(row) > 1 else ""]
    if isinstance(row, dict):
        return [str(row.get("i") or row.get("t") or row.get("text") or "").strip(),
                row.get("id", "")]
    return ["", row]


def compact_skill_effects(payload):
    """官方效果编号压成 id 数组；只有文本分段和编号数量对不上的技能才保留全文。"""
    raw = payload.get("skill_effects") or {}
    if not isinstance(raw, dict) or not raw:
        return {}, {}
    texts = _skill_text_map(payload)
    ids_map: dict[str, list] = {}
    rows_map: dict[str, list] = {}
    for sid, rows in raw.items():
        pairs = [_effect_pair(x) for x in (rows or [])]
        pairs = [x for x in pairs if x[0] or x[1] != ""]
        if not pairs:
            continue
        key = str(sid)
        ids_map[key] = [x[1] for x in pairs]
        parts = _effect_parts(texts.get(key, ""))
        # 正常技能：文本用页面里的 e 字段按分号拆；数量或文字对不上时保留原始成对数据。
        if len(parts) != len(pairs) or any(
                " ".join(part.split()) != " ".join(pair[0].split())
                for part, pair in zip(parts, pairs)):
            rows_map[key] = pairs
    return ids_map, rows_map


def compact_effect_index(payload, prefix: str):
    """效果编号 → 技能 → 拥有精灵。单独成文件，点效果代码时才加载。

    结构：
      codes[code]   = [skill_id, ...]
      skills[sid]   = [名称, 威力, PP, 分类, 属性, [[code, 文本序号], ...]]
      texts[]       = 去重后的效果文本
      owners[sid]   = [精灵 id, ...]
      owner_names   = {精灵 id: 名称}
      owner_avatars = {精灵 id: 头像}
    """
    raw = payload.get("skill_effects") or {}
    if not isinstance(raw, dict) or not raw:
        return None

    codes: dict[str, list] = {}
    skills: dict[str, list] = {}
    owners: dict[str, list] = {}
    owner_names: dict[str, str] = {}
    owner_avatars: dict[str, str] = {}
    texts: list[str] = []
    text_index: dict[str, int] = {}

    def text_id(text: str) -> int:
        if text not in text_index:
            text_index[text] = len(texts)
            texts.append(text)
        return text_index[text]

    def avatar_of(row) -> str:
        images = row.get("images") if isinstance(row.get("images"), dict) else {}
        path = images.get("avatar") or row.get("avatar") or row.get("portrait") or ""
        return fix_paths(str(path or ""), prefix)

    def effect_pairs(skill_id: str, skill: dict):
        rows = [_effect_pair(x) for x in (raw.get(skill_id) or [])]
        if not rows:
            return []
        parts = _effect_parts(skill.get("e"))
        if len(parts) == len(rows):
            for i, pair in enumerate(rows):
                if not pair[0]:
                    pair[0] = parts[i]
        return [[str(code), str(text or "")] for text, code in rows if str(code) != ""]

    def item_id(value):
        text = str(value)
        return int(text) if text.isdigit() else text

    def take(sid, row):
        owner_id = item_id(sid)
        owner_names[str(sid)] = str(row.get("name") or "#" + str(sid))
        owner_avatars[str(sid)] = avatar_of(row)
        for sk in row.get("skills") or []:
            if not isinstance(sk, dict) or sk.get("id") is None:
                continue
            skill_id = str(sk["id"])
            pairs = effect_pairs(skill_id, sk)
            if not pairs:
                continue
            if skill_id not in skills:
                skills[skill_id] = [
                    str(sk.get("n") or "—"), sk.get("p"), sk.get("pp"),
                    str(sk.get("cat") or ""), str(sk.get("t") or ""),
                    [[code, text_id(text)] for code, text in pairs],
                ]
            owners.setdefault(skill_id, [])
            if owner_id not in owners[skill_id]:
                owners[skill_id].append(owner_id)
            for code, _text in pairs:
                codes.setdefault(code, [])
                skill_num = item_id(skill_id)
                if skill_num not in codes[code]:
                    codes[code].append(skill_num)

    for sid, row in ((payload.get("media") or {}).get("spirits") or {}).items():
        if isinstance(row, dict):
            take(sid, row)
    for row in ((payload.get("library") or {}).get("spirits") or []):
        if isinstance(row, dict) and row.get("id") is not None:
            take(row["id"], row)

    if not codes:
        return None
    return {
        "codes": codes,
        "skills": skills,
        "texts": texts,
        "owners": owners,
        "owner_names": owner_names,
        "owner_avatars": owner_avatars,
    }



def write_js(path: Path, var: str, payload) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    text = (
        "/* 自动生成，不要手改：python tools/build_data.py */\n"
        "/* 数据源：seerdata/spirit_synergy_view.html（DATA） */\n"
        f"window.{var}={body};\n"
    )
    path.write_text(text, encoding="utf-8")
    return len(text.encode("utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser(description="生成手机端数据包")
    ap.add_argument("--repo", default=str(DEFAULT_REPO), help="仓库根路径（默认脚本上一级）")
    ap.add_argument("--out", default="", help="数据包输出目录（默认跟随 --repo 的 assets/data）")
    args = ap.parse_args()

    repo = Path(args.repo).resolve()
    page = repo / PAGE_REL
    if not page.is_file():
        raise SystemExit(f"找不到页面：{page}")

    # 输出目录：默认不传 --repo 时仍写主根 ROOT/assets/data（行为不变）；
    # --repo 指向其它仓库时输入输出一致，写 repo/assets/data；--out 显式覆盖。
    if args.out:
        data_dir = Path(args.out).resolve()
    elif repo != DEFAULT_REPO.resolve():
        data_dir = repo / "assets" / "data"
    else:
        data_dir = ROOT / "assets" / "data"

    sys.path.insert(0, str(repo / "scripts"))
    import viewdata  # noqa: E402  （仓库自带模块，只读页面）

    payload = viewdata.read(str(page))
    prefix = ASSET_PREFIX
    core = {k: fix_paths(payload.get(k), prefix) for k in CORE_KEYS if k in payload}
    core["asset_prefix"] = prefix  # 与前端 fixAsset() 共用，避免两处硬编码路径漂移
    core["built_at"] = int(time.time() * 1000)  # 供手机端与页面 mtime 比较，判断资料是否落后
    effect_ids, effect_rows = compact_skill_effects(payload)
    if effect_ids:
        core["skill_effects"] = effect_ids
        if effect_rows:
            core["skill_effect_rows"] = effect_rows
    effect_index = compact_effect_index(payload, prefix)
    # 库只保留手机端用得到的字段；adds 是页面内已加入主列表的序号
    lib = payload.get("library") or {}
    library = {
        "status": lib.get("status"),
        "total": lib.get("total"),
        "listed": lib.get("listed"),
        "adds": lib.get("adds") or [],
        "stats": lib.get("stats") or {},
        "spirits": fix_paths(lib.get("spirits") or [], prefix),
    }
    core["library_meta"] = {
        "total": library["total"], "listed": library["listed"],
        "stats": library["stats"], "adds": library["adds"],
    }
    # 静态全量库的紧凑 id 表：手机端自动检测精灵更新时拼「已知集合」要用，
    # 有了它首屏不必为了检测加载 15 MB 的 library.js（完整库行仍由 library.js 懒加载）。
    core["library_ids"] = [it["id"] for it in library["spirits"]
                           if isinstance(it, dict) and it.get("id") is not None]
    # 已加入主列表的隐藏库条目，首屏就要能渲染，不必等 10 MB 的 library.js
    adds = {str(x) for x in (library["adds"] or [])}
    core["library_add_details"] = [it for it in library["spirits"] if str(it.get("id")) in adds]

    n_core = write_js(data_dir / "core.js", "SEER_CORE", core)
    n_lib = write_js(data_dir / "library.js", "SEER_LIBRARY", library)
    n_eff = write_js(data_dir / "effects.js", "SEER_EFFECTS", effect_index) if effect_index else 0

    manifest = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": page.relative_to(repo).as_posix(),
        "build": payload.get("build"),
        "build_id": payload.get("build_id"),
        "built_at": core["built_at"],
        "nodes": len(payload.get("nodes") or []),
        "systems": len(payload.get("systems") or []),
        "library": len(library["spirits"]),
        "bytes": {"core.js": n_core, "library.js": n_lib, "effects.js": n_eff},
    }
    (data_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 数据重建后必须换掉 index.html 里的 ?v=：否则浏览器继续用旧 core.js 的 built_at，
    # 刷新后仍认为资料落后，反复弹「更新资料」（预览服务和 WebView 都按 URL 缓存）。
    # 走 cache_ver.try_bump：缓存串异常只告警到 stderr，数据文件已落盘，不让构建进程非零退出。
    try:
        import cache_ver  # noqa: E402  （同目录脚本）
        ok, message = cache_ver.try_bump(repo / "index.html")
        if ok:
            print(f"cache      {message}")
        else:
            print(f"cache      bump skipped: {message}", file=sys.stderr)
    except Exception as exc:  # 兜底：缓存串异常不该阻断数据生成，服务端仍有 no-store 兜底
        print(f"cache      bump skipped: {exc}", file=sys.stderr)

    print(f"core.js    {n_core / 1048576:6.2f} MB  nodes={manifest['nodes']} systems={manifest['systems']}")
    print(f"library.js {n_lib / 1048576:6.2f} MB  library={manifest['library']}")
    if n_eff:
        print(f"effects.js {n_eff / 1048576:6.2f} MB  codes={len(effect_index['codes'])} skills={len(effect_index['skills'])}")
    print(f"build      {manifest['build']}  build_id={manifest['build_id']}")
    print(f"written    {data_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
