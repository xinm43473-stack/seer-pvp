# -*- coding: utf-8 -*-
"""用最新模板 + 现有内联 DATA 重建单文件前端，并把 soul_tags 扩到全库。

这是「只改样式/逻辑」时的入口：
- 主列表以 seerdata/spirit_synergy_view.html 的 nodes 为准；roster 只补资料，
  不再决定名单规模。
- 模板与 HTML 同源（只差 DATA 行与行尾），所以「新模板 + 旧 DATA」可安全产出新 HTML。
- soul_tags：保留 nodes 的 media 主魂印标签，其余库精灵用 spirit_library 的魂印 id 反查补齐。

用法：python scripts/rebuild_view.py [--backup-dir DIR]
"""
from __future__ import annotations

import argparse
import base64
import glob
import io
import json
import os
import re
import shutil
import time
from pathlib import Path

import systems_store
import viewdata
import page_list
import editor_schema
import pick_groups
import edits_store
from media_payload import payload as media_payload

ROOT = Path(__file__).resolve().parents[1]
HTML = page_list.PAGE
TPL = ROOT / "scripts" / "synergy_view_template.html"
SOUL_PARSER_SRC = ROOT / "assets" / "js" / "shared.js"
SOUL_PARSER_BEGIN = "/* @@SOUL_PARSER_BEGIN@@ */"
SOUL_PARSER_END = "/* @@SOUL_PARSER_END@@ */"
SOUL_PARSER_PLACEHOLDER = "/* @@INLINE_SOUL_PARSER_FROM_SHARED@@ */"
# 电脑端页面 favicon 与手机端共用同一张图标（assets/img/app-icon.png），重建时内联成 data URI，
# 单文件页面单独拷走也还能显示图标；图标文件缺失时回退为相对路径。
APP_ICON = ROOT / "assets" / "img" / "app-icon.png"
APP_ICON_TOKEN = "__APP_ICON_DATA_URI__"


def app_icon_data_uri() -> str:
    try:
        raw = APP_ICON.read_bytes()
    except OSError:
        return "../assets/img/app-icon.png"
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")

SHARED_JS_DIR = ROOT / "assets" / "js"
SHARED_MODULES = (
    ("domain.js", "/* @@DOMAIN_BEGIN@@ */", "/* @@DOMAIN_END@@ */",
     "/* @@INLINE_DOMAIN_FROM_SHARED@@ */", "SpiritDomain"),
    ("spirit-link.js", "/* @@SPIRIT_LINK_BEGIN@@ */", "/* @@SPIRIT_LINK_END@@ */",
     "/* @@INLINE_SPIRIT_LINK_FROM_SHARED@@ */", "SpiritLink"),
)
LIB = ROOT / "data" / "derived" / "spirit_library.json"
MEDIA = ROOT / "data" / "seerapi" / "spirit_media.json"
SKILL_EFFECTS = ROOT / "data" / "seerapi" / "skill_effects.json"
INFO = ROOT / "data" / "seerapi" / "spirit_info.json"
SCHEMA = ROOT / "seerdata" / "catalog" / "editor_schema.json"
SOUL_VARIANTS = ROOT / "seerdata" / "catalog" / "soul_variants.json"
TAG_RAW = ROOT / "data" / "seerapi_media" / "raw" / "soulmark_tag"
MARK_RAW = ROOT / "data" / "seerapi_media" / "raw" / "soulmark"
COMBO_RAW = ROOT / "data" / "seerapi_media" / "raw" / "element_type_combination"
SYSDIR = ROOT / "seerdata" / "systems"
ROSTER = ROOT / "seerdata" / "catalog" / "roster.json"
TERMS = ROOT / "data" / "derived" / "soul_terms.json"
PEAK = ROOT / "seerdata" / "catalog" / "peak_status.json"
LINEUPS = ROOT / "seerdata" / "lineups"
COUNTERS = ROOT / "seerdata" / "counters"
ROLES = ROOT / "seerdata" / "roles"


TYPE_SEP_RE = re.compile(r"[\s·・/、,，+]+")
PETTYPE_DIR = ROOT / "assets" / "seerapi" / "pettype"
PETTYPE_CDN_ROOTS = (
    "https://gcore.jsdelivr.net/gh/SeerAPI/seer-unity-assets@main/newseer/assets/art/ui/assets/pettype/",
    "https://fastly.jsdelivr.net/gh/SeerAPI/seer-unity-assets@main/newseer/assets/art/ui/assets/pettype/",
)


def fetch_element_types(timeout: float = 20.0, get_json=None) -> dict[int, str]:
    """从 SeerAPI 分页拉全量 element_type_combination，返回 {组合id: 去分隔符属性名}。

    与手机端 core.js ensureTypeTable 同源；分页只跟随同一 SEERAPI_BASE 的 next 链接。
    空结果视为失败抛异常，调用方据此保留本地旧表，绝不拿空表覆盖。
    """
    import urllib.parse
    import urllib.request
    from site_config import SEERAPI_BASE

    base = SEERAPI_BASE.rstrip("/")
    base_host = urllib.parse.urlparse(base).netloc

    def default_get_json(url: str):
        return json.loads(urllib.request.urlopen(url, timeout=timeout).read().decode("utf-8"))

    get_json = get_json or default_get_json
    url = base + "/element_type_combination?limit=200&expand=true"
    out: dict[int, str] = {}
    for _ in range(20):
        if not url:
            break
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https") or parsed.netloc != base_host:
            break
        doc = get_json(url) or {}
        for row in doc.get("results") or []:
            try:
                tid = int((row or {}).get("id"))
            except (TypeError, ValueError):
                continue
            # entries 保留官方原始名（如「草 超能」，与原缓存一致），由 attr_type_map 等消费方自行去分隔符
            raw_name = str((row or {}).get("name") or "").strip()
            if tid > 0 and TYPE_SEP_RE.sub("", raw_name):
                out[tid] = raw_name
        nxt = doc.get("next") or ""
        if nxt.startswith("/"):
            url = base + nxt if nxt.startswith("/v1/") else ""
        else:
            url = nxt
    if not out:
        raise RuntimeError("SeerAPI element_type_combination 返回空表")
    return out


def _write_json_atomic(path: Path, obj: dict) -> None:
    import tempfile
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with io.open(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def refresh_element_types(cache_path: Path | None = None, pettype_dir: Path | None = None,
                          timeout: float = 20.0, get_json=None, download=None) -> dict:
    """全量拉取属性表并刷新本地 element_types.json，同时把缺失 pettype 图标补进共享素材目录。

    - 只合并新增/改名，保留本地有而 API 本次未返回的旧键；内容没变不重写缓存文件。
    - 只往已存在的 pettype 目录补缺失图标（不新建目录），下载校验 PNG 魔数并原子替换。
    - 单个图标失败不影响表刷新（桌面页面自带 CDN data-fb 兜底链）。
    测试可通过 get_json / download / cache_path / pettype_dir 注入到临时目录。
    """
    import urllib.request

    cache_path = Path(cache_path) if cache_path else (ROOT / "data" / "seerapi" / "element_types.json")
    pettype_dir = Path(pettype_dir) if pettype_dir else PETTYPE_DIR

    fetched = fetch_element_types(timeout=timeout, get_json=get_json)

    doc: dict = {}
    if cache_path.is_file():
        try:
            loaded = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                doc = loaded
        except (OSError, json.JSONDecodeError):
            doc = {}
    entries = {str(k): str(v) for k, v in (doc.get("entries") or {}).items()
               if str(v).strip() and str(k).isdigit()} if isinstance(doc.get("entries") or {}, dict) else {}
    added = updated = 0
    for tid, name in fetched.items():
        key = str(tid)
        if key not in entries:
            added += 1
        elif entries[key] != name:
            updated += 1
        entries[key] = name

    if added or updated or not cache_path.is_file():
        from site_config import SEERAPI_BASE
        doc.setdefault("source", SEERAPI_BASE.rstrip("/") + "/element_type_combination?expand=true")
        doc["fetched_at"] = time.strftime("%Y-%m-%d")
        doc["entries"] = dict(sorted(entries.items(), key=lambda kv: int(kv[0])))
        _write_json_atomic(cache_path, doc)

    icons_dl = icons_fail = 0
    if pettype_dir.is_dir():
        def fetch_png(url: str) -> bytes:
            return urllib.request.urlopen(url, timeout=timeout).read()

        get_png = download or fetch_png
        for tid in sorted(fetched):
            target = pettype_dir / (str(tid) + ".png")
            if target.is_file():
                continue
            saved = False
            for root_url in PETTYPE_CDN_ROOTS:
                try:
                    blob = get_png(root_url + str(tid) + ".png")
                    if not blob or not blob.startswith(b"\x89PNG\r\n\x1a\n") or len(blob) < 64:
                        continue
                    _write_bytes_atomic(target, blob)
                    icons_dl += 1
                    saved = True
                    break
                except Exception:
                    continue
            if not saved:
                icons_fail += 1

    return {
        "total": len(fetched), "entries": len(entries),
        "added": added, "updated": updated,
        "icons_downloaded": icons_dl, "icons_failed": icons_fail,
    }


def _write_bytes_atomic(path: Path, blob: bytes) -> None:
    import tempfile
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(blob)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def attr_type_map() -> dict:
    """属性名（去掉分隔符）→ element_type_combination id。

    单属性与双属性都在同一张表里，前端据此用「一枚组合图标」表示双属性，
    不必在两枚小图标之间留缝。

    优先读 raw 原始层；raw 被清理后回落到 data/seerapi/element_types.json。
    否则每次重建都会把已有 attr_types 合并进空表，139 个双属性图标全丢。
    """
    out: dict[str, int] = {}
    cache = ROOT / "data" / "seerapi" / "element_types.json"
    if cache.is_file():
        try:
            entries = (json.loads(cache.read_text(encoding="utf-8")) or {}).get("entries") or {}
        except (OSError, json.JSONDecodeError):
            entries = {}
        if not isinstance(entries, dict):
            entries = {}
        for tid, name in entries.items():
            if not name or not str(tid).isdigit():
                continue
            out[re.sub(r"[\s·・/、,，+]+", "", str(name))] = int(tid)
    for path in sorted(glob.glob(str(COMBO_RAW / "*.json"))):
        d = json.load(open(path, encoding="utf-8"))
        name, tid = d.get("name"), d.get("id")
        if not name or not isinstance(tid, int):
            continue
        out[re.sub(r"[\s·・/、,，+]+", "", str(name))] = tid
    return out


def sync_editor_schema(payload: dict) -> str:
    """把 editor_schema.json 同步进内联 DATA。

    内联 schema 由历史构建脚本拼装，本脚本只换模板不动 DATA，于是改完
    editor_schema.json 会出现「inlined editor schema differs」。这里同步编辑器真正
    依赖的几块：fields（字段定义）、limits、schema_version、system_edit；
    terms/registries 由别的来源拼装；说明块（scope/media_import/extension_slots）
    已废弃，同步时从内联 schema 移除。
    editable 跟着 fields 走，避免再出现「schema 里有字段、editable 里没有」的漂移。
    """
    editor = payload.get("editor")
    if editor is None:
        return "missing"
    inline = editor.get("schema") or {}
    disk = json.loads(SCHEMA.read_text(encoding="utf-8"))
    changed = []
    for key in ("schema_version", "fields", "limits", "system_edit", "system_fields"):
        if key in disk and inline.get(key) != disk[key]:
            inline[key] = disk[key]
            changed.append(key)
    # 体系词表按目录实时重算：内联旧词表会把已删体系（鬼婵）或旧名留在页面上。
    live_terms = editor_schema.terms(disk)
    if inline.get("terms") != live_terms:
        inline["terms"] = live_terms
        changed.append("terms")
    for dead in ("scope", "media_import", "extension_slots", "purpose", "design", "term_sources"):
        if dead in inline:
            inline.pop(dead)
            changed.append("drop:" + dead)
    editor["schema"] = inline
    # editable 是早期「字段白名单」的副本，前端已改为按 FIELDS/EDIT_FIELDS 渲染，
    # 留着只会和 schema 漂移，重建时直接丢掉。
    if "editable" in editor:
        editor.pop("editable", None)
        changed.append("drop:editable")
    return "updated(%s)" % ",".join(changed) if changed else "same"


def sync_spirit_profile(payload: dict) -> dict:
    """把 roster.json 的定位与备注注入 nodes。

    nodes 原先只有展示字段，classes/roles/note 从未注入，所以编辑器里定位是空的、
    图鉴也没有定位与备注可显示（2026-11-18 用户反馈）。这里按 id 对齐写入，
    浏览器里的 editors（localStorage 补丁）仍然优先于这里的基线值。
    """
    if not ROSTER.exists():
        return {"filled": 0}
    roster = json.loads(ROSTER.read_text(encoding="utf-8"))
    by_id = {}
    for row in roster.get("spirits") or []:
        try:
            by_id[int(row["id"])] = row
        except (KeyError, TypeError, ValueError):
            continue
    filled = 0
    for node in payload.get("nodes") or []:
        try:
            sid = int(node.get("id"))
        except (TypeError, ValueError):
            continue
        row = by_id.get(sid)
        if not row:
            continue
        classes = [str(x).strip() for x in (row.get("classes") or []) if str(x).strip()]
        roles = [str(x).strip() for x in (row.get("roles") or []) if str(x).strip()]
        note = str(row.get("note") or "").strip()
        if (node.get("classes") or []) != classes or (node.get("roles") or []) != roles \
                or (node.get("note") or "") != note:
            node["classes"] = classes
            node["roles"] = roles
            node["note"] = note
            filled += 1
    return {"filled": filled, "roster": len(by_id)}


SOUL_MARK_RE = re.compile(r"[ \t]*\[sprite[^\]]*\]", re.I)
SOUL_COLOR_RE = re.compile(r"[ \t]*\[/?color[^\]]*\]", re.I)
# SeerAPI analyze 文本的术语锚点：`当回合结束后(329)`。括号里是术语表条目 id，
# 客户端拿来给该词加下划线；正文本身已经写了这个词，页面上只会显示成一段不明数字，
# 所以一律删掉（2026-12-03 涂蝶 4861 的 `(329)`＝术语表「回合结束后」）。
SOUL_ANCHOR_RE = re.compile(r"[（(]\s*\d+\s*[)）]")


def strip_soul_versions(payload: dict) -> dict:
    """清掉节点上的魂印版本字段（前端只显示最新一版，2026-11-20 用户口径）。

    曾经这里会补 `soul_prev`／`soul_prev_id`／`advance`，让图鉴出「强化前／强化后」
    开关；开关已删，这三个字段只剩包袱：留着会被误读成「还有一版没显示」。
    `advance_forms.json` 保留在 catalog 里作口径记录（哪 22 只用强化后的魂印／种族值）。
    """
    removed = 0
    for node in payload.get("nodes") or []:
        for key in ("soul_prev", "soul_prev_id", "advance"):
            if key in node:
                node.pop(key, None)
                removed += 1
    return {"stripped": removed}


def clean_soul(text: str) -> str:
    """去掉魂印里的 BWIKI 图标标记（[sprite name=dot1] 之类）与术语锚点。

    图标是分条标记，页面上会原样显示成一段乱码，所以换成换行保留分条结构；
    顺手去掉 [color] 标签、`(329)` 这类术语锚点、折叠多余空行。幂等，可反复跑。
    """
    s = SOUL_MARK_RE.sub("\n", str(text or ""))
    s = SOUL_COLOR_RE.sub("", s)
    s = SOUL_ANCHOR_RE.sub("", s)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    return s


def soul_dirty(text: str) -> bool:
    """魂印文本是否需要过 clean_soul（有标记/锚点，或有多余空行）。"""
    if not isinstance(text, str) or not text:
        return False
    return bool(SOUL_MARK_RE.search(text) or SOUL_COLOR_RE.search(text)
                or SOUL_ANCHOR_RE.search(text)) or clean_soul(text) != text


def sanitize_soul_markup(payload: dict) -> dict:
    """清洗显示层与资料层的魂印标记，并把结果写回三个数据文件。

    nodes（当前页面名单）、library（隐藏源）、media（资料层）都带
    魂印原文：既有 BWIKI 的 `[sprite name=dotN]` 分条图标，也有 SeerAPI analyze
    文本里的术语锚点 `(329)`（2026-12-03 涂蝶页面上那段不明数字）。都会在页面上
    原样显示，所以统一走 clean_soul。
    """
    def scrub(row: dict) -> int:
        """一只精灵的所有魂印文本字段：nodes 有 soul／soul_mark，资料层多一个 soulmark_text，
        各版本的正文都在 soulmarks[]／soul[] 里（text／desc／formatted）。"""
        n = 0
        for key in ("soul", "soul_mark", "soulmark_text"):
            val = row.get(key)
            if soul_dirty(val):
                row[key] = clean_soul(val)
                n += 1
        for key in ("soulmarks", "soul"):
            for mk in row.get(key) or []:
                if not isinstance(mk, dict):
                    continue
                for field in ("text", "desc", "formatted"):
                    if soul_dirty(mk.get(field)):
                        mk[field] = clean_soul(mk[field])
                        n += 1
        return n

    touched_nodes = 0
    for row in payload.get("nodes") or []:
        touched_nodes += 1 if scrub(row) else 0

    touched_lib = 0
    lib_rows = (payload.get("library") or {}).get("spirits") or []
    for row in lib_rows:
        touched_lib += 1 if scrub(row) else 0

    touched_media = 0
    media_rows = (payload.get("media") or {}).get("spirits") or {}
    for row in (media_rows.values() if isinstance(media_rows, dict) else media_rows):
        if isinstance(row, dict) and scrub(row):
            touched_media += 1

    # 落回数据层，避免下次从磁盘重建时又带回来（三个文件都按同一条规则清）
    def rewrite(path: Path) -> int:
        if not path.exists():
            return 0
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return 0
        changed = 0
        for row in (doc.get("spirits") or {}).values():
            if isinstance(row, dict) and scrub(row):
                changed += 1
        if changed:
            tmp = path.with_name(path.name + ".tmp")
            try:
                tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
                os.replace(tmp, path)
            finally:
                if tmp.exists():
                    try:
                        tmp.unlink()
                    except OSError:
                        pass
        return changed

    lib_changed = rewrite(LIB)
    media_changed = rewrite(MEDIA)
    info_changed = rewrite(INFO)
    print("soul markup: nodes", touched_nodes, "| library", touched_lib, "| media", touched_media,
          "| 写回 library.json", lib_changed, "media.json", media_changed, "info.json", info_changed)
    return {"nodes": touched_nodes, "library": touched_lib, "media": touched_media}


def sync_library(payload: dict) -> str:
    """按 data/derived/spirit_library.json 重建内联库（成员 + 每行内容）。

    2026-11-30：以前只同步技能，库成员永远停在构建时的 1977 只——新入库的精灵
    （ingest_pets.py 写入）进不了页面。这里以磁盘为准：已有行保持原顺序，新行按 id 追加。
    """
    if not LIB.exists():
        raise RuntimeError(f"隐藏库文件不存在：{LIB}（页面需要它，不能用旧内联数据顶替）")
    try:
        doc = json.loads(LIB.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"隐藏库读不了：{LIB}（{exc}）") from exc
    rows = doc.get("spirits") or {}
    if not isinstance(rows, dict) or not rows:
        raise RuntimeError(f"隐藏库为空或结构不对：{LIB}")
    lib = payload.setdefault("library", {})
    cur = lib.get("spirits") or []
    order = [str(x.get("id")) for x in cur]
    seen = set(order)
    extra = sorted((k for k in rows if k not in seen), key=lambda s: int(s) if s.isdigit() else 0)
    merged = [rows[k] for k in order if k in rows] + [rows[k] for k in extra]
    lib["spirits"] = merged
    lib["total"] = len(merged)                    # 与 spirits 同源，避免 1977/1978 打架
    lib["stats"] = doc.get("stats") or lib.get("stats")
    if isinstance(lib.get("stats"), dict):
        lib["stats"]["total"] = len(merged)
    if len(merged) != len(cur):
        return "%d -> %d" % (len(cur), len(merged))
    if extra:
        return "+%d" % len(extra)
    return "same"


def sync_soul_variants(payload: dict) -> str:
    """把确实存在的新老魂印补进库行。

    2026-12-11：3592 幽冥帝尊·修罗在 SeerAPI 有 886（老）和 2169（新）
    两条魂印，但派生库只保留了老版。这里用独立覆盖文件补全，页面才有多版本
    可切换；没有多版本的精灵完全不受影响。
    """
    if not SOUL_VARIANTS.is_file():
        return "missing"
    try:
        doc = json.loads(SOUL_VARIANTS.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "unreadable"
    variants = doc.get("variants") or {}
    if not isinstance(variants, dict):
        return "empty"
    rows = (payload.get("library") or {}).get("spirits") or []
    touched = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        sid = str(row.get("id"))
        got = variants.get(sid)
        if not isinstance(got, list) or not got:
            continue
        rows_out = []
        for item in got:
            if not isinstance(item, dict) or item.get("id") is None:
                continue
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            out = dict(item)
            out["id"] = int(item["id"])
            out["text"] = text
            if isinstance(out.get("tags"), list):
                out["tags"] = [str(x) for x in out["tags"] if x]
            rows_out.append(out)
        if not rows_out:
            continue
        rows_out.sort(key=lambda x: x["id"])
        newest = rows_out[-1]
        row["soulmarks"] = rows_out
        row["soul"] = newest["text"]
        row["soul_id"] = newest["id"]
        tags = newest.get("tags")
        if isinstance(tags, list) and tags:
            payload.setdefault("soul_tags", {})[sid] = tags
        touched += 1
    return "+%d" % touched if touched else "same"


# BWIKI 个别页面缺逐条 boss 标注：外部逐条文案的覆盖表由桌面/手机构建脚本共用一份 JSON，避免双写漂移。
SOUL_WIKI_OVERRIDES_PATH = ROOT / "data" / "derived" / "soul_wiki_overrides.json"
try:
    SOUL_WIKI_OVERRIDES = json.loads(SOUL_WIKI_OVERRIDES_PATH.read_text(encoding="utf-8")).get("overrides") or {}
except (OSError, json.JSONDecodeError) as exc:
    raise SystemExit(f"无法读取 {SOUL_WIKI_OVERRIDES_PATH}：{exc}")

def sync_soul_wiki(payload: dict) -> str:
    """内联 BWIKI 魂印全文（逐条带 boss 有效/无效标注），键＝精灵 id → [魂印 id, 文本]。

    SeerAPI 的 analyze_desc（text）会抹掉 boss 括注，官方 desc 则保留；页面在 wiki 全文匹配当前魂印 id
    时优先用 wiki 逐条标注，并叠加 DATA.soul_official（按魂印 id 索引的官方 desc / pve_effective / 内联释义）合并判定。
    """
    path = ROOT / "data" / "seerapi" / "soul_full.json"
    if not path.is_file():
        payload["soul_wiki"] = {}
        return "missing"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "unreadable"
    souls = doc.get("souls") or {}
    if not isinstance(souls, dict):
        payload["soul_wiki"] = {}
        return "empty"
    out = {}
    for pid, item in souls.items():
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip().replace("\r\n", "\n").replace("\r", "\n")
        text = SOUL_WIKI_OVERRIDES.get(str(pid), text)
        if not text:
            continue
        sid = item.get("sid")
        try:
            sid = int(sid)
        except (TypeError, ValueError):
            sid = None
        out[str(pid)] = [sid, text]
    payload["soul_wiki"] = out
    # 缺 BWIKI 全文的精灵用 SeerAPI 魂印 desc 兜底（自带 boss 有效/无效括注）：
    # 取 spirit_media.json 里该精灵 primary（没有则 id 最大）那条魂印的 desc。
    pve = {}
    media_path = ROOT / "data" / "seerapi" / "spirit_media.json"
    if media_path.is_file():
        try:
            media = (json.loads(media_path.read_text(encoding="utf-8")).get("spirits") or {})
        except (OSError, json.JSONDecodeError):
            media = {}
        for pid, row in media.items():
            if str(pid) in out or not isinstance(row, dict):
                continue
            best = None
            for m in row.get("soulmarks") or []:
                if not isinstance(m, dict) or m.get("id") is None:
                    continue
                if best is None:
                    best = m
                elif bool(m.get("primary")) != bool(best.get("primary")):
                    if m.get("primary"):
                        best = m
                elif int(m["id"]) > int(best["id"]):
                    best = m
            desc = str((best or {}).get("desc") or "").strip()
            if desc and best is not None:
                pve[str(pid)] = [int(best["id"]), desc]
    payload["soul_pve"] = pve
    # 全量官方魂印事实表（每个魂印版本 id 自己的官方 desc / pve_effective / sprite=5 内联释义）：
    # 由 tools/build_soul_official.mjs 统一生成，切旧版魂印也有官方原文与 boss 括注。
    official_path = ROOT / "data" / "seerapi" / "soul_official_compact.json"
    official = {}
    if official_path.is_file():
        try:
            official = json.loads(official_path.read_text(encoding="utf-8")) or {}
        except (OSError, json.JSONDecodeError):
            official = {}
    payload["soul_official"] = official
    return "%d（+desc 兜底 %d，官方全量 %d）" % (len(out), len(pve), len(official))


def sync_soulmark_icons(payload: dict) -> str:
    """内联老版本魂印图像映射（soul id → {local, url}）。

    资料层 images 只带当前最新魂印的图标；切到旧版魂印时按这里的映射取图。
    """
    path = ROOT / "data" / "seerapi" / "soulmark_icons.json"
    if not path.is_file():
        payload.pop("soulmark_icons", None)
        return "missing"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "unreadable"
    icons = doc.get("icons") or {}
    if not isinstance(icons, dict):
        payload.pop("soulmark_icons", None)
        return "empty"
    out = {}
    for sid, row in icons.items():
        if not isinstance(row, dict):
            continue
        local = str(row.get("local") or "").strip()
        url = str(row.get("url") or "").strip()
        if not local and not url:
            continue
        out[str(sid)] = {"local": local, "url": url}
    payload["soulmark_icons"] = out
    return "%d" % len(out)


def sync_race(payload: dict) -> str:
    """把 base_stats 补进六维表：资料层没有的，用库行自带的 base_stats。"""
    race = payload.setdefault("race", {})
    rows = dict((payload.get("media") or {}).get("spirits") or {})
    # media 的压缩层不带 base_stats；缺六维时直接读完整资料源补。
    media_path = ROOT / "data" / "seerapi" / "spirit_media.json"
    if media_path.is_file():
        try:
            media_doc = json.loads(media_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            media_doc = {}
        for sid, row in (media_doc.get("spirits") or {}).items():
            if isinstance(row, dict):
                current = rows.get(str(sid))
                if not isinstance(current, dict):
                    current = {}
                # 压缩层可能已经有该 id（但没有 base_stats），不能 setdefault
                current = dict(current)
                if row.get("base_stats"):
                    current["base_stats"] = row["base_stats"]
                rows[str(sid)] = current
    # 新入库精灵不进 media（media 只服务主表可编辑精灵），base_stats 存在库行里
    for row in (payload.get("library") or {}).get("spirits") or []:
        if isinstance(row.get("base_stats"), dict):
            rows.setdefault(str(row.get("id")), {"base_stats": row["base_stats"]})
    added = updated = 0
    for sid, row in rows.items():
        key = str(sid)
        bs = row.get("base_stats") or {}
        vals = [bs.get("hp"), bs.get("atk"), bs.get("def"),
                bs.get("sp_atk"), bs.get("sp_def"), bs.get("spd"), bs.get("total")]
        if not all(isinstance(v, (int, float)) for v in vals[:6]):
            continue
        old = race.get(key)
        if old == vals:
            continue
        race[key] = vals
        if old is None:
            added += 1
        else:
            updated += 1
    if updated:
        return "+%d / 更新 %d" % (added, updated)
    return "+%d" % added if added else "same"


def sync_race_adv(payload: dict) -> str:
    """觉醒种族值：觉醒是精灵形态，不随「魂印强化」UP/-- 变化。
    data/seerapi/pet_advance.json 由 fetch_pet_advance.py 生成，键＝精灵 id。"""
    path = ROOT / "data" / "seerapi" / "pet_advance.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "none"
    pets = doc.get("pets") or {}
    if not isinstance(pets, dict):
        return "none"
    out = {}
    for sid, row in pets.items():
        if not isinstance(row, dict):
            continue
        stats = row.get("stats")
        soul_id = row.get("soul_id")
        if isinstance(stats, list) and len(stats) >= 7 and soul_id is not None:
            out[str(sid)] = {"s": int(soul_id), "v": stats[:7]}
    payload["race_adv"] = out
    return "%d" % len(out)


def sync_soul_tags(payload: dict) -> str:
    """库行自带 tags 的（新收精灵）补进 soul_tags，前端筛选／标签浮层才认。"""
    tags = payload.setdefault("soul_tags", {})
    added = 0
    for row in (payload.get("library") or {}).get("spirits") or []:
        key = str(row.get("id"))
        if key in tags:
            continue
        vals = row.get("tags")
        if isinstance(vals, list) and vals:
            tags[key] = [str(x) for x in vals]
            added += 1
    return "+%d" % added if added else "same"


def sync_library_skills(payload: dict) -> dict:
    """把 data/derived/spirit_library.json 的技能行同步进内联库。

    库文件是技能唯一真源：有则覆盖，空也覆盖（不能用旧内联技能顶着，
    否则补抓/删技能后页面永远显示旧表）。"""
    rows = (payload.get("library") or {}).get("spirits") or []
    if not isinstance(rows, list) or not LIB.exists():
        return {"filled": 0, "skipped": 0}
    src = json.loads(LIB.read_text(encoding="utf-8")).get("spirits") or {}
    filled = 0
    for row in rows:
        key = str(row.get("id"))
        fresh = (src.get(key) or {}).get("skills") or []
        if row.get("skills") != fresh:
            row["skills"] = fresh
            filled += 1
    return {"filled": filled, "skipped": len(rows) - filled}


def sync_peak(payload: dict) -> str:
    """把 seerdata/catalog/peak_status.json 同步进内联 DATA.peak。

    周五自动更新只改 JSON，页面若不同步就会继续显示旧池；这里让 rebuild_view
    每次重建都把最新快照带上，并在页头/面板显示数据期次。
    """
    if not PEAK.exists():
        payload.pop("peak", None)
        return "missing（先跑 scripts/fetch_peak_pools.py）"
    doc = json.loads(PEAK.read_text(encoding="utf-8"))
    doc.setdefault("status", "ready")
    payload["peak"] = doc
    return "%d pets / %d banned / %s" % (
        len(doc.get("pets") or {}),
        (doc.get("stats") or {}).get("banned", 0),
        (doc.get("period") or {}).get("start", "-"))


def sync_peak_library_adds(payload: dict) -> str:
    """巅峰池自动入列（2026-12-21，与手机端 core.js autoLibFromPeak 同口径）。

    巅峰池里有 ban / ban2 / ban3 / 专家禁 或 竞技点 > 0 的精灵，不在当前页面名单
    就自动补进 library.adds；只改构建内联数据，不直接写 state，页面运行时会落盘到
    view_library_adds.json。"""
    peak_keys = ("ban", "ban2", "ban3", "expert")
    pets = (payload.get("peak") or {}).get("pets") or {}
    lib = payload.setdefault("library", {})
    adds = [int(x) for x in (lib.get("adds") or [])]
    page = {str(n.get("k")) for n in (payload.get("nodes") or [])}
    lib_ids = {str(r.get("id")) for r in (lib.get("spirits") or [])}
    have = {str(x) for x in adds}
    added = []
    for sid, row in pets.items():
        if not isinstance(row, dict):
            continue
        states = [str(s) for s in (row.get("states") or [])]
        try:
            cost = float(row.get("cost") or 0)
        except (TypeError, ValueError):
            cost = 0
        if not any(s in peak_keys for s in states) and cost <= 0:
            continue
        key = str(sid)
        if key in page or key in have:
            continue
        if lib_ids and key not in lib_ids:
            continue
        adds.append(int(sid))
        have.add(key)
        added.append(key)
    lib["adds"] = adds
    if added:
        outside = payload.get("outside")
        if isinstance(outside, dict):
            for key in added:
                outside.pop(key, None)
        return "added %d (%s)" % (len(added), ",".join(added[:10]) + ("…" if len(added) > 10 else ""))
    return "same"


def sync_lineups(payload: dict) -> str:
    """检查 seerdata/lineups/（一个阵容一个文件 + _index.json），不内联进页面。

    页面启动时通过 /api/lineups（桌面版走 list_lineups）直接读这些文件，
    它们就是唯一真源。合集 lineups.json 已删除：那种「一份全量快照」既会
    沉淀旧阵容，也会让两个人同时改时互相覆盖。这里只做校验和汇报。
    """
    payload.pop("lineups", None)
    if not LINEUPS.is_dir():
        return "missing"
    teams, broken = [], 0
    for path in sorted(LINEUPS.glob("*.json")):
        if path.name.lower() == "_index.json":
            continue
        try:
            doc = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            print("WARN: 阵容文件读不了:", path.name, exc)
            broken += 1
            continue
        if not isinstance(doc, dict) or not doc.get("id"):
            broken += 1
            continue
        teams.append(doc)
    selected = "-"
    index_path = LINEUPS / "_index.json"
    if index_path.is_file():
        try:
            index = json.loads(index_path.read_text(encoding="utf-8-sig"))
            selected = str(index.get("selected") or "-")
            order = [str(x) for x in (index.get("order") or [])]
            rank = {k: i for i, k in enumerate(order)}
            teams.sort(key=lambda t: rank.get(str(t.get("id")), len(rank)))
        except (OSError, json.JSONDecodeError):
            pass
    if broken:
        print("WARN: %d 个阵容文件不合格（缺 id 或读不了）" % broken)
    return "%d teams / selected %s%s" % (len(teams), selected,
                                         "（坏文件 %d）" % broken if broken else "")


def soul_tags_by_library(payload: dict) -> dict:
    """全库魂印标签：先按魂印 id → 标签名建表，再用 spirit_library 的魂印反查。
    raw 文件被清理后，退回 fetch_soulmark_tags.py 落盘的 soulmark_tags.json。"""
    names: dict[int, str] = {}
    for path in sorted(glob.glob(str(TAG_RAW / "*.json"))):
        d = json.load(open(path, encoding="utf-8"))
        if isinstance(d.get("id"), int) and d.get("name"):
            names[d["id"]] = d["name"]

    mark_tags: dict[str, list[str]] = {}
    for path in glob.glob(str(MARK_RAW / "*.json")):
        d = json.load(open(path, encoding="utf-8"))
        ids = sorted({int(x["id"]) for x in (d.get("tag") or [])
                      if isinstance(x, dict) and isinstance(x.get("id"), int)})
        tags = [names[x] for x in ids if x in names]
        if tags:
            mark_tags[str(d.get("id"))] = tags

    # raw 没了以后，用标签接口反查出来的成品表（20 个请求覆盖全库）
    live_path = ROOT / "data" / "seerapi" / "soulmark_tags.json"
    if live_path.is_file():
        try:
            live = (json.loads(live_path.read_text(encoding="utf-8")).get("marks") or {})
            for sid, tags in live.items():
                if isinstance(tags, list) and tags and str(sid) not in mark_tags:
                    mark_tags[str(sid)] = [str(x) for x in tags]
        except (OSError, json.JSONDecodeError):
            pass

    tags = dict(payload.get("soul_tags") or {})
    if LIB.exists():
        try:
            lib = json.loads(LIB.read_text(encoding="utf-8")).get("spirits") or {}
        except (OSError, json.JSONDecodeError):
            lib = {}
    else:
        # 2026-11-30：库文件缺失时以前直接 open() 崩掉；这里退回内联已有的标签。
        lib = {}
    for sid, row in lib.items():
        if str(sid) in tags:
            continue
        marks = row.get("soulmarks") or []
        for pick in [x for x in marks if x.get("primary")] + marks:
            hit = mark_tags.get(str(pick.get("id")))
            if hit:
                tags[str(sid)] = hit[:8]
                break
    return tags


def sync_systems(payload: dict, only_existing: bool = False) -> dict:
    """把 seerdata/systems/ 的单体系文件同步进内联 DATA。

    全量模式（默认）：DATA.systems 与 seerdata/systems/ 目录严格对齐（项数以目录为准），
    并重算 edges 与统计，否则「体系管理」只看到前端内联的旧快照，比文件夹少。
    只覆盖模式（--only-existing-systems）：保留内联现有条目，仅替换同名内容。
    """
    if not SYSDIR.is_dir():
        print("WARN: seerdata/systems/ 不存在，跳过体系同步（保留前端现有体系）")
        return {"systems": 0, "edges": 0, "added": 0, "updated": 0}
    info = systems_store.scan_dir(SYSDIR)
    systems = info["systems"]
    # 2026-11-26 用户口径：体系的名字与数量只由目录里的实际文件决定，元信息与展示顺序
    # 在 seerdata/catalog/systems_meta.json；目录空了就按空处理，不再沿用旧前端快照。
    if info["legacy_index"]:
        print("WARN: seerdata/systems/index.json 已不再读取，建议删掉")
    if info["keyless"]:
        print("WARN: 这些体系文件没有 key，会被忽略：", "、".join(info["keyless"]))
    if info["duplicate_keys"]:
        print("WARN: 这些体系 key 重复，只保留排序后的第一个文件：",
              "、".join(info["duplicate_keys"]))
    if info["unindexed"]:
        print("WARN: %d 个体系不在展示顺序里，按文件名排到最后：%s"
              % (len(info["unindexed"]), "、".join(info["unindexed"])))
    if not info["meta"]:
        print("WARN: 找不到 seerdata/catalog/systems_meta.json（缺少命名规则／证据等级等元信息）")
    if not systems:
        print("WARN: seerdata/systems/ 里没有体系文件 —— 前端体系按目录清空（原内容见本次备份）")
    by_key = {str(s.get("key")): s for s in systems}
    current = payload.get("systems") or []

    if only_existing:
        updated = 0
        for i, s in enumerate(current):
            hit = by_key.get(str(s.get("key")))
            if hit is not None and hit != s:
                current[i] = hit
                updated += 1
        return {"systems": len(current), "edges": len(payload.get("edges") or []),
                "added": 0, "updated": updated}

    # 前端原有顺序在前（用户口径），其余按 index.json 顺序补在后面
    ordered, seen = [], set()
    for s in current:
        key = str(s.get("key"))
        if key in by_key and key not in seen:
            ordered.append(by_key[key])
            seen.add(key)
    added = 0
    for s in systems:
        key = str(s.get("key"))
        if key not in seen:
            ordered.append(s)
            seen.add(key)
            added += 1
    updated = sum(1 for s in current if str(s.get("key")) in by_key and by_key[str(s.get("key"))] != s)
    payload["systems"] = ordered

    # 显式边清单跟着体系走（前端「关系联动编辑」以它为基线）
    edges = []
    for s in ordered:
        meta_map = s.get("edge_meta") or {}
        for pair in (s.get("chain_edges") or []):
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                continue
            a, b = pair
            meta = meta_map.get("%s-%s" % (a, b)) or {}
            edges.append({
                "system_key": str(s.get("key")),
                "system_name": str(s.get("name") or s.get("key")),
                "a": int(a), "b": int(b),
                "type": meta.get("type") or "resource",
                "note": str(meta.get("note") or "").strip(),
            })
    payload["edges"] = edges
    sync_outside(payload)
    # 节点上不再保留「所属体系」副本：页面按系统文件现算，避免旧值在重建后继续流传。
    for node in list(payload.get("nodes") or []) + list((payload.get("outside") or {}).values()):
        node.pop("systems", None)
        node.pop("system_keys", None)

    stats = payload.setdefault("stats", {})
    stats["systems"] = len(ordered)
    stats["explicit_edges"] = len(edges)
    kinds = {}
    for s in ordered:
        kinds[str(s.get("kind") or "未分类")] = kinds.get(str(s.get("kind") or "未分类"), 0) + 1
    stats["kinds"] = kinds
    # 资料层与归档计数跟着内联数据走：media 只在删精灵/改体系时变，别让它留在旧值上误导接手人。
    media = payload.get("media") or {}
    mstats = media.get("stats") or {}
    stats["media_spirits"] = len(media.get("spirits") or {})
    if mstats.get("images") is not None:
        stats["media_images"] = mstats["images"]
    if mstats.get("skills") is not None:
        stats["media_skills"] = mstats["skills"]
    return {"systems": len(ordered), "edges": len(edges), "added": added, "updated": updated}


def sync_outside(payload: dict) -> str:
    """把体系成员/连线端点/画布点名的精灵对账成 outside 参照节点。

    真源只有 seerdata/systems/*.json 的成员名单：每次重建都按它重算，
    缺的补进来，不再被任何体系点名的旧 outside 删掉。成员 id 不是正整数
    就直接让构建失败，避免又出现「体系里有、页面里悄悄没有」。
    """
    page = {int(n["id"]) for n in payload.get("nodes") or [] if isinstance(n.get("id"), int)}
    # 用户从库里加进列表的精灵（library.adds）运行时也是正式节点，
    # 不能再给它们建 outside 副本，否则同 key 的参照节点会盖住正式节点。
    for sid in ((payload.get("library") or {}).get("adds") or []):
        try:
            page.add(int(sid))
        except (TypeError, ValueError):
            pass
    need = set()
    problems = []

    def add(value, where, strict=True):
        try:
            sid = int(value)
        except (TypeError, ValueError):
            sid = None
        if sid is None or sid <= 0:
            if strict:
                problems.append("%s: %r" % (where, value))
            return
        need.add(sid)

    for sys_item in payload.get("systems") or []:
        name = str(sys_item.get("name") or sys_item.get("key"))
        for field in ("core", "support", "counter"):
            for sid in sys_item.get(field) or []:
                add(sid, "%s.%s" % (name, field))
        for pair in sys_item.get("chain_edges") or []:
            if isinstance(pair, (list, tuple)) and len(pair) == 2:
                add(pair[0], "%s.chain_edges" % name)
                add(pair[1], "%s.chain_edges" % name)
            else:
                problems.append("%s.chain_edges: %r" % (name, pair))
        canvas = sys_item.get("canvas") or {}
        nodes = canvas.get("nodes")
        if isinstance(nodes, dict):
            for key in nodes:
                add(key, "%s.canvas" % name, strict=False)
        elif isinstance(nodes, list):
            for row in nodes:
                if isinstance(row, dict):
                    add(row.get("id", row.get("k")), "%s.canvas" % name, strict=False)

    if problems:
        raise SystemExit("体系成员 id 非法，构建中止：\n  - " + "\n  - ".join(problems))

    for a, entries in (payload.get("links") or {}).items():
        add(a, "links", strict=False)
        for entry in entries or []:
            if isinstance(entry, dict):
                add(entry.get("to"), "links.%s" % a, strict=False)
    outside = payload.setdefault("outside", {})
    want = need - page
    existing = {}
    for key, node in list(outside.items()):
        try:
            existing[int(key)] = node
        except (TypeError, ValueError):
            outside.pop(key, None)
    added = sorted(want - set(existing))
    removed = sorted(set(existing) - want)
    for sid in removed:
        outside.pop(str(sid), None)
    if added:
        elves, dropped = {}, {}
        try:
            pool = json.loads((ROOT / "data" / "bwiki" / "pool.json").read_text(encoding="utf-8"))
            elves = {x["id"]: x for x in pool.get("elves", []) if isinstance(x, dict)}
            dropped = {x["id"]: x for x in pool.get("dropped", []) if isinstance(x, dict)}
        except (OSError, json.JSONDecodeError):
            pass
        for sid in added:
            src = elves.get(sid) or dropped.get(sid) or {}
            outside[str(sid)] = {
                "k": str(sid), "id": sid,
                "name": src.get("name") or ("序号 %d" % sid),
                "attr": src.get("attr") or "—",
                "hint": "体系/连线点名的组件或对位对象，未进入可选精灵列表，仅作参照",
                "outside": True,
                "classes": [], "key_skills": [],
                "marked_deleted": False, "note": "", "portrait": "",
                "rating": "", "rel_count": 0, "roles": [], "skills": [], "soul_mark": "",
            }
    # 不变量：体系点名的每个成员都必须能在页面里找到（正式节点或参照节点）。
    unresolved = sorted(need - page - set(int(k) for k in outside))
    if unresolved:
        raise SystemExit("以下体系成员在页面里没有节点：%s" % unresolved)
    return "+%d / -%d" % (len(added), len(removed))


def sync_media(payload: dict) -> str:
    """data/seerapi/spirit_media.json → 内联 DATA.media。

    只保留当前 page nodes 与资料层参照；旧名单里多出来的媒体不再带进页面。
    """
    before = len((payload.get("media") or {}).get("spirits") or {})
    keep = {str(n.get("id")) for n in (payload.get("nodes") or []) if n.get("id") is not None}
    keep |= set(payload.get("outside") or {})
    info = media_payload(keep)
    if info.get("status") != "ready" or not info.get("spirits"):
        raise RuntimeError(
            "资料层不是 ready：data/seerapi/spirit_media.json 缺失或为空；"
            "先跑 build_spirit_media.py，不能用空媒体顶掉页面画像。"
        )
    payload["media"] = info
    stats = payload.setdefault("stats", {})
    stats["media_spirits"] = len(info.get("spirits") or {})
    stats["media_images"] = (info.get("stats") or {}).get("images", stats.get("media_images", 0))
    stats["media_skills"] = (info.get("stats") or {}).get("skills", stats.get("media_skills", 0))
    return "%d -> %d" % (before, len(info.get("spirits") or {}))


def sync_skill_effects(payload: dict) -> str:
    """data/seerapi/skill_effects.json → 内联 DATA.skill_effects（技能 id → 逐条效果与官方编号）。

    2026-12-12：图鉴技能表按「一条效果一行、编号靠右」显示。
    页面只用媒体层/库里出现的技能，所以这里按当前页面的技能 id 过滤，避免把整张表塞进页面。
    """
    if not SKILL_EFFECTS.exists():
        payload.pop("skill_effects", None)
        return "no data/seerapi/skill_effects.json（先跑 scripts\\fetch_skill_effects.py）"
    doc = json.loads(SKILL_EFFECTS.read_text(encoding="utf-8"))
    all_map = doc.get("skills") or {}
    keep = set()
    for row in (payload.get("media") or {}).get("spirits", {}).values():
        for sk in row.get("skills") or []:
            if isinstance(sk, dict) and sk.get("id") is not None:
                keep.add(str(sk["id"]))
    for row in (payload.get("library") or {}).get("spirits") or []:
        for sk in (row or {}).get("skills") or []:
            if isinstance(sk, dict) and sk.get("id") is not None:
                keep.add(str(sk["id"]))
    out = {k: v for k, v in all_map.items() if k in keep and v}
    payload["skill_effects"] = out
    return "%d 个技能有编号 / 页面用到 %d 个技能" % (len(out), len(keep))


def sync_skill_combat(payload: dict) -> str:
    """技能命中率 / 基础暴击率（对齐手机端技能元信息）。

    数据源：data/seerapi/seerapi_skills_cache.json 的 accuracy / must_hit / crit_rate。
    页面只用当前图片层与精灵库出现的技能，按技能 id 过滤后内联：
    - DATA.skill_hit：技能 id → 命中率数值（-1 表示必中）
    - DATA.skill_crit：只存非默认（6.25 = 1/16）的暴击率，缺省就是 1/16
    """
    path = ROOT / "data" / "seerapi" / "seerapi_skills_cache.json"
    if not path.is_file():
        payload.pop("skill_hit", None)
        payload.pop("skill_crit", None)
        return "missing"
    try:
        cache = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        payload.pop("skill_hit", None)
        payload.pop("skill_crit", None)
        return "unreadable"
    keep = set()
    for row in (payload.get("media") or {}).get("spirits", {}).values():
        for sk in (row or {}).get("skills") or []:
            if isinstance(sk, dict) and sk.get("id") is not None:
                keep.add(str(sk["id"]))
    for row in (payload.get("library") or {}).get("spirits") or []:
        for sk in (row or {}).get("skills") or []:
            if isinstance(sk, dict) and sk.get("id") is not None:
                keep.add(str(sk["id"]))
    hit, crit = {}, {}
    for sid in keep:
        row = cache.get(sid)
        if not isinstance(row, dict):
            continue
        if row.get("must_hit") is True:
            hit[sid] = -1
        else:
            acc = row.get("accuracy")
            if isinstance(acc, (int, float)) and acc > 0:
                hit[sid] = int(acc) if float(acc).is_integer() else acc
        cr = row.get("crit_rate")
        if isinstance(cr, (int, float)) and cr != 6.25:
            crit[sid] = int(cr) if float(cr).is_integer() else cr
    payload["skill_hit"] = hit
    payload["skill_crit"] = crit
    return "命中 %d / 暴击(非默认) %d / 页面用到 %d 个技能" % (len(hit), len(crit), len(keep))


def sync_terms(payload: dict) -> str:
    """把 data/derived/soul_terms.json 同步进内联 DATA.terms。

    2026-11-30：名词表以前只由 build_synergy_view 注入，重建页面不会更新它——
    新术语（天机／洞天机）抓下来后页面仍是旧表。这里按 soul_terms.json 整块覆盖。

    注意**内联格式是数组** `[释义, 来源码, 类别]`（来源 g 术语表／b 异常状态／i 魂印原文，
    类别 ex 专属／eff 通用／timing 时点），不是 soul_terms.json 里的对象——前端
    `TERM_DATA[name][2]` 直接取类别，check_roster 也按这个格式校验。
    """
    if not TERMS.exists():
        return "missing"
    try:
        doc = json.loads(TERMS.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "unreadable"
    src_code = {"glossary": "g", "battle_effect": "b", "inline": "i"}
    terms: dict[str, list] = {}
    for name, row in (doc.get("terms") or {}).items():
        if not isinstance(row, dict):
            continue
        desc = str(row.get("d") or "").strip()
        if not desc:
            continue
        cat = row.get("c") if row.get("c") in ("ex", "eff", "timing") else "ex"
        terms[str(name)] = [desc, src_code.get(str(row.get("s")), "g"), cat]

    inline = payload.get("terms") or {}
    merged = dict(inline)
    merged["terms"] = terms
    merged["cats"] = doc.get("cats") or inline.get("cats")
    merged["rule"] = doc.get("rule") or inline.get("rule")
    merged["owners"] = doc.get("owners") or {}
    merged["generated_at"] = doc.get("generated_at") or inline.get("generated_at")
    merged["stats"] = dict(doc.get("stats") or {}, terms=len(terms))
    changed = [k for k in ("terms", "cats", "rule", "owners", "stats") if inline.get(k) != merged.get(k)]
    if not changed:
        return "same"
    payload["terms"] = merged
    return "updated(%s)" % ",".join(changed)


def sync_counter_files() -> str:
    """state/view_counter_adds.json 与 seerdata/counters/ 双向合并，再重建聚合表。

    页面只能写 state（浏览器不碰 seerdata/counters/），但「被克制」的真源是
    一个 owner 一个 .json，而且允许手写/导入。两份各存一份的后果是：页面里加的
    成员只在 state，catalog 没有，check_roster 永远报「counter additions are stale」。

    合并规则按 mtime，谁新谁算数，避免把任何一种改法吞掉：

    - state 里的 owner，目录里没有 → 落成 owner-<id>.json；
    - state 里有、目录里也有：目录文件比 state 新 → 保留文件（手改/导入优先），
      否则用页面值覆盖；
    - 目录里有、state 里没有：文件比 state 新 → 保留并带进页面（手加的 owner），
      否则视为页面里删掉了这个 owner，删文件。

    最后用目录重建 catalog/counter_groups.json；页面会读这份合并结果，
    所以手改目录和页面里改都能生效。state 缺失或为空时不动目录。
    """
    path = ROOT / "seerdata" / "state" / "view_counter_adds.json"
    if not path.exists():
        return "skipped(state 缺失)"
    try:
        state_mtime = path.stat().st_mtime
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return "unreadable(%s)" % exc
    groups = doc.get("groups") if isinstance(doc, dict) else None
    if not isinstance(groups, dict) or not groups:
        return "skipped(state 为空)"

    COUNTERS.mkdir(parents=True, exist_ok=True)
    existing: dict[str, Path] = {}
    for p in COUNTERS.glob("owner-*.json"):
        owner = p.stem[len("owner-"):]
        try:
            got = json.loads(p.read_text(encoding="utf-8-sig")).get("owner")
            if got is not None:
                owner = str(got)
        except (OSError, json.JSONDecodeError, AttributeError):
            pass
        existing[owner] = p

    def rows_of(p: Path) -> list | None:
        try:
            got = json.loads(p.read_text(encoding="utf-8-sig")).get("rows")
            return got if isinstance(got, list) else None
        except (OSError, json.JSONDecodeError):
            return None

    wanted = {str(k) for k in groups}
    written = removed = kept = 0
    for owner, rows in groups.items():
        owner = str(owner)
        target = existing.get(owner) or COUNTERS / ("owner-%s.json" % pick_groups.slug(owner))
        file_rows = rows_of(target) if target.is_file() else None
        if file_rows == rows:
            continue                              # 两边一致，什么都不用做
        if file_rows is not None and target.stat().st_mtime > state_mtime + 1:
            kept += 1                             # 目录比 state 新：手改优先
            continue
        if not isinstance(rows, list) or not rows:
            if target.is_file():                  # 页面里清空某个 owner = 删掉文件
                target.unlink()
                removed += 1
            continue
        payload = {
            "$schema": "seer-counter-adds/1",
            "owner": int(owner) if owner.lstrip("-").isdigit() else owner,
            "rows": rows,
        }
        if target.is_file():
            try:
                if json.loads(target.read_text(encoding="utf-8-sig")) == payload:
                    continue
            except (OSError, json.JSONDecodeError):
                pass
        tmp = target.with_name(target.name + ".tmp")
        try:
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
            os.replace(tmp, target)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
        written += 1
    for owner, p in existing.items():
        if owner in wanted or not p.is_file():
            continue
        if p.stat().st_mtime > state_mtime + 1:
            kept += 1                            # 手加/导入的 owner，保留
        else:
            p.unlink()
            removed += 1

    # 目录 → 聚合表；只重写 counter_groups.json，不碰 roles 那两份（避免覆盖页面里的同定位编辑）
    agg = pick_groups.build_counter_doc(pick_groups.scan_counters())
    agg_path = ROOT / "seerdata" / "catalog" / "counter_groups.json"
    old = None
    try:
        old = json.loads(agg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        pass
    if old != json.loads(json.dumps(agg, ensure_ascii=False)):
        tmp = agg_path.with_name(agg_path.name + ".tmp")
        try:
            tmp.write_text(json.dumps(agg, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
            os.replace(tmp, agg_path)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
    return "files +%d -%d kept %d / owners %d" % (
        written, removed, kept, len(agg.get("groups") or {}))


def sync_role_files() -> str:
    """state/view_role_adds.json 与 seerdata/roles/owner-*.json 双向合并。

    相似定位的真源是「一只精灵一个文件」（owner-<id>.json），但页面只能写 state
    （浏览器没有写 seerdata/roles/ 的接口）。两份各存一份的后果：`pick_groups.py
    --write` 拿目录重建 state 时会吞掉页面里新加的成员——check_roster 报的
    「view_role_adds.json 与目录不同步」就是这件事。

    规则与 sync_counter_files 一致，按 mtime 谁新谁算数：
      - state 有、目录没有 → 落成 owner-<id>.json；
      - 两边都有、目录更新 → 用文件（手改/导入优先），并回 state；
      - 目录有、state 没有 → 文件更新就并回 state，否则视为页面里删了这个 owner，删文件。
    只处理 owner-*.json，不碰 roles/ 下的策展组文件。
    """
    path = ROOT / "seerdata" / "state" / "view_role_adds.json"
    if not path.exists():
        return "skipped(state 缺失)"
    try:
        state_mtime = path.stat().st_mtime
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return "unreadable(%s)" % exc
    groups = doc.get("groups") if isinstance(doc, dict) else None
    if not isinstance(groups, dict) or not groups:
        return "skipped(state 为空)"

    ROLES.mkdir(parents=True, exist_ok=True)
    existing: dict[str, Path] = {}
    for p in ROLES.glob("owner-*.json"):
        owner = p.stem[len("owner-"):]
        try:
            got = json.loads(p.read_text(encoding="utf-8-sig")).get("owner")
            if got is not None:
                owner = str(got)
        except (OSError, json.JSONDecodeError, AttributeError):
            pass
        existing[owner] = p

    def rows_of(p: Path) -> list | None:
        try:
            got = json.loads(p.read_text(encoding="utf-8-sig")).get("rows")
            return got if isinstance(got, list) else None
        except (OSError, json.JSONDecodeError):
            return None

    def write_atomic(target: Path, payload: dict) -> None:
        tmp = target.with_name(target.name + ".tmp")
        try:
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
            os.replace(tmp, target)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass

    wanted = {str(k) for k in groups}
    written = removed = kept = pulled = 0
    for owner, rows in list(groups.items()):
        owner = str(owner)
        target = existing.get(owner) or ROLES / ("owner-%s.json" % pick_groups.slug(owner))
        file_rows = rows_of(target) if target.is_file() else None
        if file_rows == rows:
            continue                              # 两边一致，什么都不用做
        if file_rows is not None and target.stat().st_mtime > state_mtime + 1:
            kept += 1                             # 目录比 state 新：手改优先，并回 state
            groups[owner] = file_rows
            continue
        if not isinstance(rows, list) or not rows:
            if target.is_file():                  # 页面里清空某个 owner = 删掉文件
                target.unlink()
                removed += 1
            continue
        payload = {
            "$schema": "seer-role-adds/1",
            "owner": int(owner) if owner.lstrip("-").isdigit() else owner,
            "rows": rows,
        }
        if target.is_file():
            try:
                if json.loads(target.read_text(encoding="utf-8-sig")) == payload:
                    continue
            except (OSError, json.JSONDecodeError):
                pass
        write_atomic(target, payload)
        written += 1
    for owner, p in existing.items():
        if owner in wanted or not p.is_file():
            continue
        if p.stat().st_mtime > state_mtime + 1:
            rows = rows_of(p)
            if rows is not None:                  # 手加/导入的 owner：并回页面
                groups[owner] = rows
                pulled += 1
            kept += 1
        else:
            p.unlink()
            removed += 1
    # 目录此时已是权威副本（上两轮已按 mtime 合并完），按 pick_groups 的口径
    # 重生成 state，连信封字段（schema_version/updated_at/source）一起对齐，
    # 这样 check_roster 的「与目录不同步」才真会消失，而不只是成员对齐。
    # 内容一致时 write_atomic 不会触发（先比对），不会每次构建都改 mtime。
    try:
        canonical = pick_groups.build_view_adds_doc(pick_groups.scan_roles())
    except BaseException:
        canonical = None
    if canonical is not None and canonical != doc:
        write_atomic(path, canonical)
    return "files +%d -%d kept %d pulled %d / owners %d" % (
        written, removed, kept, pulled, len(groups))


def sync_pick_groups(payload: dict) -> str:
    """把 catalog 里的相似定位 / 被克制聚合表同步进内联 DATA。

    目录 seerdata/roles/、seerdata/counters/ 是真源，先跑
    `python scripts/pick_groups.py --write` 生成聚合表，再重建。
    组数变化会影响连线与统计，这里只同步展示字段并提示重跑 rebuild_view.py；
    owner 添加（role_adds / counter_adds）只影响展示层，可直接同步。
    """
    role_path = ROOT / "seerdata" / "catalog" / "role_groups.json"
    adds_path = ROOT / "seerdata" / "state" / "view_role_adds.json"
    counter_path = ROOT / "seerdata" / "catalog" / "counter_groups.json"
    try:
        role_doc = json.loads(role_path.read_text(encoding="utf-8"))
        adds_doc = json.loads(adds_path.read_text(encoding="utf-8")) if adds_path.exists() else {"groups": {}}
        counter_doc = json.loads(counter_path.read_text(encoding="utf-8")) if counter_path.exists() else {"groups": {}}
    except (OSError, json.JSONDecodeError) as exc:
        return "unreadable(%s)" % exc

    groups = role_doc.get("groups") or []
    payload["roles"] = groups
    payload["role_adds"] = {"groups": adds_doc.get("groups") or {}}
    payload["counter_adds"] = {"groups": counter_doc.get("groups") or {}}

    stats = payload.setdefault("stats", {})
    before = stats.get("role_groups")
    stats["role_groups"] = len(groups)
    stats["role_pairs"] = sum(
        1 for arr in (payload.get("links") or {}).values()
        for x in arr if x.get("group") == "相似定位")
    return "updated" if before == len(groups) else ("updated(role_groups %s -> %s)"
                                                    % (before, len(groups)))


def _purge_deprecated_text(value):
    """把审计里残留的旧分层措辞换成中性说法，页面不再出现“深研”。"""
    if isinstance(value, str):
        for old, new in (("已深研精灵", "已完成核验精灵"), ("逐只深研", "逐只核验"),
                         ("深研层", "已录入"), ("深研精灵", "已录入精灵"),
                         ("深研战术", "战术"), ("深研说明", "说明"),
                         ("深研定位", "战术定位"), ("深研状态", "战术状态"),
                         ("深研完成", "战术完成"), ("深研中", "战术核验中"),
                         ("深研", "战术")):
            value = value.replace(old, new)
        return value
    if isinstance(value, list):
        return [_purge_deprecated_text(x) for x in value]
    if isinstance(value, dict):
        return {k: _purge_deprecated_text(v) for k, v in value.items()}
    return value


def strip_deprecated_layers(payload: dict) -> int:
    """删除已弃用的「层级」字段，页面不再出现已录入等分层文案。"""
    removed = 0
    for node in list(payload.get("nodes") or []) + list((payload.get("outside") or {}).values()):
        for key in ("main", "layers", "play", "status"):
            if key in node:
                node.pop(key, None)
                removed += 1
        audit = node.get("audit")
        if isinstance(audit, dict):
            for key in ("main_layer", "layers", "roles", "play_chars", "review_priority"):
                if key in audit:
                    # roles 是旧复核文件的副本，页面不读；留着会把已删定位词带回来。
                    audit.pop(key, None)
                    removed += 1
            conflicts = audit.get("conflicts")
            if isinstance(conflicts, list):
                keep = [x for x in conflicts if "战术说明" not in str(x)]
                if len(keep) != len(conflicts):
                    audit["conflicts"] = keep
                    removed += 1
            node["audit"] = _purge_deprecated_text(audit)
    for key in ("layers", "deep_labels"):
        if key in payload:
            payload.pop(key, None)
            removed += 1
    editor = payload.get("editor")
    if isinstance(editor, dict):
        schema = editor.get("schema")
        if isinstance(schema, dict):
            for key in ("layers", "deep_labels", "deep_layer"):
                if key in schema:
                    schema.pop(key, None)
                    removed += 1
            registries = schema.get("registries")
            if isinstance(registries, dict) and "layers" in registries:
                registries.pop("layers")
                removed += 1
            forbidden = schema.get("forbidden_patch_keys")
            if isinstance(forbidden, list) and "layers" in forbidden:
                forbidden.remove("layers")
                removed += 1
    stats = payload.get("stats")
    if isinstance(stats, dict) and "layers" in stats:
        stats.pop("layers", None)
        removed += 1
    return removed


def role_class_vocab():
    """当前分类词表：只认 core_roles.json#role_classes 里还在的词。"""
    try:
        doc = json.loads((ROOT / "seerdata" / "catalog" / "core_roles.json").read_text(encoding="utf-8"))
        return set((doc.get("role_classes") or {}).keys())
    except (OSError, json.JSONDecodeError):
        return set()


def normalize_classes(values, vocab=None):
    """按当前词表过滤分类，并去重。

    老标签页/旧存档可能把已经删掉的分类（2026-12-11 删掉的「特殊」「其他」）写回 state，
    这里滤掉，免得内联进页面又被 check_roster 判成非法分类。
    """
    vocab = role_class_vocab() if vocab is None else vocab
    out = []
    for v in values or []:
        s = str(v).strip()
        if not s or (vocab and s not in vocab):
            continue
        if s not in out:
            out.append(s)
    return out


def apply_view_files(payload: dict) -> str:
    """把浏览器写出的真实文件合并进内联 DATA。

    页面连接 seerdata 目录后写 seerdata/state/；编辑字段按
    edits/<字段>/<id>.json 存放，这里聚合成覆盖层，不再依赖 localStorage。
    """
    # 字段顺序固定成编辑器 schema 的顺序：之前用 set 遍历，Python 每次哈希种子不同，
    # 同一份编辑目录会构建出键顺序不同的内联 JSON，check/对比永远不幂等。
    fields, seen_fields = [], set()
    for f in (json.loads(SCHEMA.read_text(encoding="utf-8")).get("fields") or []):
        key = str(f.get("key"))
        if key not in seen_fields:
            seen_fields.add(key)
            fields.append(key)
    by_key = {str(n.get("k")): n for n in (payload.get("nodes") or [])}
    # 2026-12-13 用户口径：除 SeerAPI 原始资料外，用户可编辑字段按
    # state/edits/<字段>/<id>.json 存放；这里读目录聚合成覆盖层。
    try:
        edit_doc = edits_store.read_doc()
    except OSError as exc:
        return "edits unreadable: %s" % exc
    changed = 0
    persisted = {}
    for item in edit_doc.get("edits") or []:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key") or item.get("id") or "").strip()
        if not key:
            continue
        values = {k: item[k] for k in fields if k in item and k not in ("key", "id")}
        if "classes" in values:
            values["classes"] = normalize_classes(values["classes"])
        # 不在当前列表里的编辑（隐藏库精灵等）也要原样保留：页面保存是完整快照，
        # 漏掉它们会在下次保存时被当成「已撤掉」删文件。
        persisted[key] = values
        node = by_key.get(key)
        if not node or not values:
            continue
        for k, v in values.items():
            node[k] = v
        changed += 1
    editor = payload.setdefault("editor", {})
    if changed or persisted:
        editor["persisted"] = persisted
    # 快捷特色词独立成 state/role_presets.json。
    presets = None
    preset_path = ROOT / "seerdata" / "state" / "role_presets.json"
    if preset_path.exists():
        try:
            presets = json.loads(preset_path.read_text(encoding="utf-8")).get("role_presets")
        except (OSError, json.JSONDecodeError):
            presets = None
    if isinstance(presets, list):
        clean = []
        for v in presets:
            s = str(v).strip()
            if s and s not in clean:
                clean.append(s)
        editor["role_presets"] = clean

    del_path = ROOT / "seerdata" / "state" / "view_deletions.json"
    deleted = set()
    if del_path.exists():
        try:
            doc = json.loads(del_path.read_text(encoding="utf-8"))
            deleted = {int(x) for x in (doc.get("deleted") or doc.get("ids") or [])}
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            deleted = set()
    if del_path.exists():
        payload["deletions"] = {str(x): True for x in deleted}
        for node in payload.get("nodes") or []:
            node["marked_deleted"] = node.get("id") in deleted

    lib_path = ROOT / "seerdata" / "state" / "view_library_adds.json"
    if lib_path.exists():
        try:
            ids = [int(x) for x in (json.loads(lib_path.read_text(encoding="utf-8")).get("ids") or [])]
            payload.setdefault("library", {})["adds"] = ids
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass

    role_path = ROOT / "seerdata" / "state" / "view_role_adds.json"
    if role_path.exists():
        try:
            payload["role_adds"] = {"groups": (json.loads(role_path.read_text(encoding="utf-8")).get("groups") or {})}
        except (OSError, json.JSONDecodeError):
            pass
    # 被克制不在这里覆盖：sync_counter_files() 已经按 mtime 把 state 和
    # seerdata/counters/ 合并进 catalog，页面应当读合并结果而不是裸 state。
    updates_path = ROOT / "seerdata" / "state" / "spirit_updates.json"
    if updates_path.exists():
        try:
            upd_doc = json.loads(updates_path.read_text(encoding="utf-8"))
            if isinstance(upd_doc, dict) and isinstance(upd_doc.get("spirits"), dict):
                payload["spirit_updates"] = upd_doc
        except (OSError, ValueError):
            pass
    return "edits=%d fields=%d deletions=%d library=%d" % (
        changed, sum(len(v) for v in persisted.values()),
        len(deleted), len((payload.get("library") or {}).get("adds") or []))



def inline_soul_parser(tpl: str) -> str:
    """把 assets/js/shared.js 的魂印解析段注入桌面模板，避免两端维护两份解析器而漂移。"""
    try:
        src = SOUL_PARSER_SRC.read_text(encoding="utf-8")
        a = src.index(SOUL_PARSER_BEGIN) + len(SOUL_PARSER_BEGIN)
        b = src.index(SOUL_PARSER_END, a)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"无法从 {SOUL_PARSER_SRC} 读取魂印解析段：{exc}")
    if SOUL_PARSER_PLACEHOLDER not in tpl:
        raise SystemExit("桌面模板缺少魂印解析注入点 " + SOUL_PARSER_PLACEHOLDER)
    body = src[a:b].strip("\n")
    block = (
        "/* 以下 SoulBoss 由 scripts/rebuild_view.py 从 assets/js/shared.js 解析段生成，勿在模板手改 */\n"
        "const SoulBoss = (() => {\n" + body +
        "\n\n  return { parseSoulBoss, bossVerdict, soulClean, parseInlineDefs, resolveSoulSegs };\n})();"
    )
    return tpl.replace(SOUL_PARSER_PLACEHOLDER, block, 1)


def inline_shared_modules(tpl: str) -> str:
    """把共用 domain.js / spirit-link.js 标记段单源内联进桌面模板（与手机端同源）。

    每个文件只改 assets/js/ 下的这一份，手机 <script> 直接加载、桌面由本函数注入；
    模板缺少占位符时直接拒绝构建，避免悄悄生成两份逻辑不一致的页面。
    """
    out = tpl
    for fname, begin_m, end_m, placeholder, global_name in SHARED_MODULES:
        if placeholder not in out:
            raise SystemExit("桌面模板缺少共用模块注入点 " + placeholder)
        src_path = SHARED_JS_DIR / fname
        try:
            src = src_path.read_text(encoding="utf-8")
            a = src.index(begin_m) + len(begin_m)
            b = src.index(end_m, a)
        except (OSError, ValueError) as exc:
            raise SystemExit("读取共用模块失败 " + str(src_path) + "：" + str(exc))
        body = src[a:b].strip("\n")
        block = ("/* 以下 " + global_name + " 由 scripts/rebuild_view.py 从 " + fname + " 生成，勿在模板手改 */\n"
                 + body + "\nwindow." + global_name + " = " + global_name + ";")
        out = out.replace(placeholder, block, 1)
    return out

def main() -> int:
    ap = argparse.ArgumentParser(description="用模板重建单文件前端（保留内联 DATA）")
    ap.add_argument("--backup-dir", default="",
                    help="可选：把旧页面备份到该目录；默认不备份（旧 HTML 会被误开并覆盖新存档）")
    ap.add_argument("--no-sync-systems", action="store_true",
                    help="不从 seerdata/systems/ 同步体系（默认会全量同步）")
    ap.add_argument("--only-existing-systems", action="store_true",
                    help="只替换同名体系，不把单文件里多出来的体系补进前端（旧口径）")
    ap.add_argument("--default", default="",
                    help="指定首页默认打开的精灵 id（必须已在主列表里；不传则保留现值）")
    ap.add_argument("--skip-type-refresh", action="store_true",
                    help="跳过重建前从 SeerAPI 全量拉取属性组合表（默认自动拉取，失败保留本地旧表）")
    args = ap.parse_args()

    # 2026-12-10：默认不再产生 HTML 备份。旧页面是不可控的写入口——被浏览器恢复标签页或
    # 手动打开，就会用旧 DATA 覆盖新存档。需要临时对比时显式传 --backup-dir，用完就删。
    if args.backup_dir:
        backup_dir = Path(args.backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True)
        bak = backup_dir / time.strftime("backup-%Y%m%d-%H%M%S.html")
        shutil.copyfile(HTML, bak)
        print("backup ->", bak)

    payload = viewdata.read(HTML)

    # 2026-12-11：默认精灵以前只能靠 build_synergy_view.py（已废弃）写进 DATA，
    # rebuild_view 原样保留旧值，等于改一次要把 HTML 手改一遍。现在走参数。
    if args.default:
        want = str(args.default).strip()
        if not any(str(n.get("k")) == want for n in (payload.get("nodes") or [])):
            raise SystemExit("--default %s 不在主列表里，换一个已收录的 id" % want)
        payload["default"] = want
        print("default spirit:", want)

    # 前端不读的旧内联键（说明文字与废弃统计）
    for _dead in ("chain_stats", "chain_rule", "evidence_grades", "strength_policy",
                  "role_rule", "role_policy", "deletion_policy", "pull_selection"):
        payload.pop(_dead, None)
    print("nodes", len(payload.get("nodes", [])), "systems", len(payload.get("systems", [])))
    print("counter files sync:", sync_counter_files())
    print("role files sync:", sync_role_files())
    print("pick groups sync:", sync_pick_groups(payload))
    print("roster node sync: skipped（页面 nodes 是唯一名单基准，roster 不覆盖）")
    if args.no_sync_systems:
        print("systems sync: skipped")
    else:
        info = sync_systems(payload, only_existing=args.only_existing_systems)
        print("systems sync:", info["systems"], "systems /", info["edges"], "edges",
              "| 新增", info["added"], "更新", info["updated"], "| from", SYSDIR.name + "/")

    # 名册是主列表的唯一来源；统计按刚同步的 nodes 重算，不再假设旧规模。
    stats = payload.setdefault("stats", {})
    stats["spirits"] = len(payload.get("nodes") or [])
    print("stats.spirits:", stats["spirits"])
    # 2026-12-11：linked / pairs / warn_pairs 是旧页面留下的死统计（前端与校验都不读），
    # 保留只会像 226 只里 linked=3 这种明显过期的数字被当成有效数据。
    for _dead_stat in ("linked", "pairs", "warn_pairs"):
        stats.pop(_dead_stat, None)

    # 2026-11-18：顶部「精选拉取」改为「备注」开关，前端不再读这个字段；
    # 2026-12-09 已同时删除 seerdata/catalog/pull_selection.json，不再保留旧数据。
    payload.pop("pull_selection", None)
    # 2026-12-11：定位分类的解释文案已按用户要求全删（core_roles.json#role_classes 值清空），
    # 页面顶层的 class_terms / role_terms 是旧构建脚本塞进来的词表副本，模板里 0 处引用，
    # 留着只会让删掉的解释继续藏在页面里，一并丢弃。
    for _dead_terms in ("class_terms", "role_terms"):
        payload.pop(_dead_terms, None)
    print("deprecated layers removed:", strip_deprecated_layers(payload))
    print("editor schema sync:", sync_editor_schema(payload))
    print("soul terms sync:", sync_terms(payload))
    print("spirit profile sync:", sync_spirit_profile(payload))
    print("media sync:", sync_media(payload))
    print("library sync:", sync_library(payload))
    print("soul variants sync:", sync_soul_variants(payload))
    print("soul wiki sync:", sync_soul_wiki(payload))
    print("soulmark icons sync:", sync_soulmark_icons(payload))
    print("race sync:", sync_race(payload))
    print("race adv sync:", sync_race_adv(payload))
    print("soul tags sync:", sync_soul_tags(payload))
    print("library skills sync:", sync_library_skills(payload))
    print("skill effects sync:", sync_skill_effects(payload))
    print("skill combat sync:", sync_skill_combat(payload))
    print("peak sync:", sync_peak(payload))
    print("lineups sync:", sync_lineups(payload))
    print("view files apply:", apply_view_files(payload))
    print("peak library adds:", sync_peak_library_adds(payload))
    sanitize_soul_markup(payload)
    print("soul versions:", strip_soul_versions(payload))
    payload["build"] = time.strftime("%Y-%m-%d %H:%M")   # 页头显示，便于确认看到的是哪一版
    payload["build_id"] = int(time.time() * 1000)        # 旧标签页写盘守卫：每次构建唯一

    before = len(payload.get("soul_tags") or {})
    payload["soul_tags"] = soul_tags_by_library(payload)
    # 2026-11-15：data/seerapi_media/raw（160MB 原始抓取层）已按用户要求删除。
    # attr_types / soul_tags 本来就是内联进前端的成品层，缺 raw 时必须以 payload 为准，
    # 否则重建一次页面会把 139 个属性图标映射清空。raw 存在时仍可增量补全。
    if not args.skip_type_refresh:
        try:
            stat = refresh_element_types()
            print("element_type_combination full refresh:", stat)
        except Exception as exc:
            print("element_type_combination 拉新失败，沿用本地缓存表：", exc)
    fresh = attr_type_map()
    merged = dict(payload.get("attr_types") or {})
    merged.update(fresh)
    payload["attr_types"] = merged
    print("soul_tags", before, "->", len(payload["soul_tags"]),
          "| attr_types", len(payload["attr_types"]), "(raw 补全", len(fresh), ")")

    tpl = inline_shared_modules(inline_soul_parser(io.open(TPL, encoding="utf-8", newline="").read()))
    tpl = tpl.replace(APP_ICON_TOKEN, app_icon_data_uri())
    try:
        out = viewdata.build(tpl, payload)
    except viewdata.ViewDataError as exc:
        raise SystemExit(f"{exc}；拒绝重建")
    viewdata.write(HTML, out)
    print("written", HTML, os.path.getsize(HTML), "chars", len(out))
    sync_app_copies()
    return 0


def sync_app_copies() -> None:
    """把新页面同步到本地桌面包，避免 exe 还带着上一版旧页面。

    优先用硬链接：三个目录共用同一份 13 MB 页面数据，不再实际复制三份；
    跨卷或没有硬链接权限时回退为普通复制。只覆盖已经存在的构建产物，
    不主动创建新的发行目录；文件被运行中的 exe 占用时只提示。
    """
    targets = [
        ROOT / "build" / "desktop" / "app" / "seerdata" / "spirit_synergy_view.html",
        ROOT / "dist" / "desktop" / "SeerPeak" / "_internal" / "app" / "seerdata" / "spirit_synergy_view.html",
    ]
    for target in targets:
        if not target.exists() or target.resolve() == HTML.resolve():
            continue

        # 桌面壳启动时会读 app/seerdata/catalog/peak_status.json；只同步 HTML
        # 会让桌面版继续看到打包时的旧池。页面本身的内联 DATA.peak 仍是兜底。
        # 2026-12-11：改成和页面同一套硬链接，避免副本各存一份、之后互相不同步。
        _link_or_copy(PEAK, target.parent / "catalog" / "peak_status.json", "peak")

        _link_or_copy(HTML, target, "app")


def _link_or_copy(src: Path, dst: Path, label: str) -> None:
    """同一份数据多挂一个目录项：优先硬链接，跨卷/无权限时回退普通复制。"""
    if not src.is_file():
        return
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists() and os.path.samefile(src, dst):
            return
    except OSError:
        pass
    tmp = dst.with_name(dst.name + ".linktmp")
    try:
        tmp.unlink(missing_ok=True)
        os.link(src, tmp)
        os.replace(tmp, dst)
        print("hardlinked %s ->" % label, dst)
    except OSError:
        tmp.unlink(missing_ok=True)
        try:
            shutil.copyfile(src, dst)
            print("copied %s ->" % label, dst)
        except OSError as exc:
            print("sync %s skipped:" % label, dst, exc)


if __name__ == "__main__":
    raise SystemExit(main())
