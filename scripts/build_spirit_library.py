"""Build the hidden full spirit library used by the "+" picker.

2026-11-09 user request: 增加全量精灵库，但是不显示 / 只要添加就都有，格式为 seerapi 格式。
The library is a *data source*, never a display layer: nothing from it is rendered
in the spirit list until the user explicitly adds a spirit.  Every entry carries
the same SeerAPI-format payload as data/seerapi/spirit_media.json (soul marks + complete
skill rows), so an added spirit immediately shows a full skill table offline.

Local sources (no network at build time):
  * data/bwiki/elves.json                     - full game index (id / name / attr)
  * data/bwiki/pool.json#elves                    - BWIKI soul text
  * data/seerapi_media/raw/pet/*.json      - full SeerAPI pet catalogue
  * data/seerapi_media/raw/soulmark/*.json - all soul mark versions
  * data/seerapi_media/raw/skill/*.json    - all 27414 skills
  * data/seerapi_media/raw/{element_type_combination,skill_category}/*.json
  * data/seerapi/spirit_media.json                 - local WebP images
  * seerdata/catalog/spirit_master_list.csv      - whether the id is already listed

（原始缓存已落盘；重建直接运行：）
    python scripts/build_spirit_library.py
"""

from __future__ import annotations

import csv
import json
import re
from datetime import date
from pathlib import Path

from site_config import H5_ASSET_BASE, SPIRIT_ID_MAX, SPIRIT_ID_MIN

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
REF = ROOT / "seerdata"
RAW = DATA / "seerapi_media" / "raw"
OUT = DATA / "derived/spirit_library.json"
# 2026-12-19 用户要求：全量库不再限制低序号精灵（1–2986 的远古精灵也要收录）。
MIN_ID, MAX_ID = SPIRIT_ID_MIN, SPIRIT_ID_MAX
SOUL_CAP = 900
EFFECT_CAP = 300
DESC_CAP = 120
SKILL_CAP = 30
H5 = H5_ASSET_BASE

def local_image(kind: str, sid: int) -> str:
    """本地已下载的头像/立绘（assets/seerapi/pet_*，离线落盘）。"""
    for ext in (".webp", ".png"):
        rel = f"assets/seerapi/pet_{kind}/{sid}{ext}"
        path = ROOT / rel
        if path.exists() and path.stat().st_size > 100:
            return "../" + rel
    return ""

def effect_entries(raw) -> list[dict]:
    """SeerAPI 的 skill_effect / hide_effect 有时是数组、有时是单个对象。"""
    if isinstance(raw, dict):
        return [raw]
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]
    return []


# 前端禁用词（总表口径 F20261104）；库内文本一律不把它们带到页面上。
BANNED = ("剔除", "作废", "自动留痕", "种族值过低", "单条魂印", "全量图鉴")
# SeerAPI analyze 文本的术语锚点：`当回合结束后(329)`，括号里是术语表 id，
# 只作客户端划线锚点，正文已含该词，页面上只会显示成不明数字 → 删掉。
ANCHOR_RE = re.compile(r"[（(]\s*\d+\s*[)）]")


def safe(text: str) -> str:
    s = re.sub(r"\[/?color[^\]]*\]", "", str(text or ""))
    s = ANCHOR_RE.sub("", s)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    for word in BANNED:
        s = s.replace(word, "—")
    return s


def load(path: Path, default=None):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def raw_index(resource: str) -> dict[int, dict]:
    out: dict[int, dict] = {}
    for path in (RAW / resource).glob("*.json"):
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(row, dict) and isinstance(row.get("id"), int):
                out[row["id"]] = row
        except (OSError, json.JSONDecodeError, ValueError):
            continue
    return out


def ref_id(obj) -> int | None:
    return obj.get("id") if isinstance(obj, dict) and isinstance(obj.get("id"), int) else None


def main() -> int:
    raw_elves = load(DATA / "bwiki" / "elves.json", [])
    pool = load(DATA / "bwiki/pool.json", {})
    media = load(DATA / "seerapi/spirit_media.json", {})
    usable = {int(x["id"]): x for x in pool.get("elves", []) if isinstance(x.get("id"), int)}
    history = {int(x["id"]): x for x in pool.get("dropped", [])
               if isinstance(x, dict) and isinstance(x.get("id"), int)}
    media_rows = media.get("spirits", {}) or {}

    pets = raw_index("pet")
    souls = raw_index("soulmark")
    skills = raw_index("skill")
    types = raw_index("element_type_combination")
    cats = raw_index("skill_category")

    listed = set()
    csv_path = REF / "catalog" / "spirit_master_list.csv"
    if csv_path.exists():
        with csv_path.open(encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                try:
                    listed.add(int(row["序号"]))
                except (KeyError, TypeError, ValueError):
                    continue

    def type_name(obj) -> str:
        tid = ref_id(obj)
        return str(types.get(tid, {}).get("name", "")) if tid else ""

    def cat_name(obj) -> str:
        cid = ref_id(obj)
        return str(cats.get(cid, {}).get("name", "")) if cid else ""

    def soul_rows(pet: dict, mrow: dict) -> list[dict]:
        # 同一只精灵的魂印文本只有一份口径：资料层（spirit_media）的当前版结算文本优先。
        # 2026-12-05：以前库自己按 analyze_desc→desc 再拼一遍，于是「同一条魂印 id」在库与资料层
        # 是两种文本（133 只，格式化结算版有「登场效果：」这类分段标题、库版是一整段），
        # 页面显示哪份取决于该精灵走 media 还是走库回退。现在同 id 直接取资料层文本。
        media_text = {int(x["id"]): str(x.get("text") or "").strip()
                      for x in (mrow.get("soulmarks") or [])
                      if isinstance(x, dict) and x.get("id") is not None}
        out = []
        for ref in pet.get("soulmark") or []:
            sid = ref_id(ref)
            row = souls.get(sid) if sid else None
            if not row:
                continue
            shared = media_text.get(int(sid)) if sid is not None else ""
            text = shared or safe(row.get("analyze_desc") or row.get("desc") or "")
            out.append({"id": sid, "text": text[:SOUL_CAP],
                        "source_field": "media" if shared else
                        ("analyze_desc" if row.get("analyze_desc") else "desc"),
                        "primary": False,
                        "has_format": bool(row.get("desc_formatting_adjustment"))})
        if out:
            # 同一只精灵会挂多条魂印：老版在前、新版在后（SeerAPI 的 soulmark id 递增）。
            # 口径是「只显示最新一版」＝ **id 最大**。
            # 2026-12-05：以前「有 desc_formatting_adjustment 的优先」，与 sync_latest_soul.py
            # 的 max(id) 是两套规则；老版带格式化、新版只有 desc 时会退回老版（月冕 4147、
            # 圣灵守护奥斯卡 3425 等 21 只图鉴精灵都显示了旧魂印）。has_format 只是字段，不参与判定。
            primary = max(out, key=lambda x: int(x["id"]))
            primary["primary"] = True
        return out

    def skill_rows(pet: dict) -> list[dict]:
        out = []
        for ref in pet.get("skill") or []:
            sid = ref_id(ref.get("skill") if isinstance(ref, dict) else None)
            sk = skills.get(sid) if sid else None
            if not sk:
                continue
            # sk["info"] 是战报描述，另存 d；e 只放实际生效的效果（skill_effect / hide_effect）。
            effects = [safe(x.get("info", "")) for x in effect_entries(sk.get("skill_effect"))
                       if x.get("info")]
            effects += [safe(x.get("info", "")) for x in effect_entries(sk.get("hide_effect"))
                        if x.get("info")]
            effect = "；".join(e for e in effects if e)
            desc = safe(sk.get("info") or "")
            out.append({
                "id": sid, "n": safe(sk.get("name", "")),
                "p": sk.get("power"), "pp": sk.get("max_pp"), "pr": sk.get("priority"),
                "cat": cat_name(sk.get("category")), "t": type_name(sk.get("type")),
                "e": effect[:EFFECT_CAP], "d": desc[:DESC_CAP],
                "f": int(bool(ref.get("is_fifth"))), "a": int(bool(ref.get("is_advanced"))),
                "sp": int(bool(ref.get("is_special"))),
                "lv": ref.get("learning_level"),
            })
        out.sort(key=lambda x: (x["f"], x["a"], x["sp"], int(x["lv"] or 0)), reverse=True)
        return out[:SKILL_CAP]

    # 现有派生库里的 2987+ 条目来自已删除的 raw 快照，必须原样保留；这里只补缺失的低序号精灵。
    existing_doc = load(OUT, {}) or {}
    existing_spirits = existing_doc.get("spirits") if isinstance(existing_doc.get("spirits"), dict) else {}
    spirit_skill_cache = load(DATA / "seerapi" / "seerapi_skills_cache.json", {}) or {}
    type_entries = (load(DATA / "seerapi" / "element_types.json", {}) or {}).get("entries") or {}
    cat_entries = (load(DATA / "seerapi" / "skill_categories.json", {}) or {}).get("entries") or {}

    def cached_skill_rows(row: dict) -> list[dict]:
        """没有 raw/pet 的低序号精灵：用 BWIKI 的技能引用 + 本地 SeerAPI 技能缓存补齐技能行。"""
        out = []
        for part in str(row.get("skills") or "").split(";"):
            bits = part.strip().split("-")
            if len(bits) < 2 or not bits[0].strip().isdigit():
                continue
            sid = int(bits[0].strip())
            sk = spirit_skill_cache.get(str(sid))
            if not isinstance(sk, dict):
                continue
            try:
                lv = int(bits[1].strip())
            except ValueError:
                lv = 0
            effects = [safe(x.get("info", "")) for x in effect_entries(sk.get("skill_effect"))
                       if isinstance(x, dict) and x.get("info")]
            effects += [safe(x.get("info", "")) for x in effect_entries(sk.get("hide_effect"))
                        if isinstance(x, dict) and x.get("info")]
            typ = sk.get("type") if isinstance(sk.get("type"), dict) else {}
            cat = sk.get("category") if isinstance(sk.get("category"), dict) else {}
            out.append({
                "id": sid, "n": safe(sk.get("name", "")),
                "p": sk.get("power"), "pp": sk.get("max_pp"), "pr": sk.get("priority"),
                "cat": str(cat_entries.get(str(cat.get("id")), "") or ""),
                "t": str(type_entries.get(str(typ.get("id")), "") or ""),
                "e": "；".join(e for e in effects if e)[:EFFECT_CAP],
                "d": safe(sk.get("info") or "")[:DESC_CAP],
                "f": 0, "a": 0, "sp": 0, "lv": lv,
            })
        out.sort(key=lambda x: (x["f"], x["a"], x["sp"], int(x["lv"] or 0)), reverse=True)
        return out[:SKILL_CAP]

    spirits: dict[str, dict] = dict(existing_spirits)
    # BWIKI elves.json 落后于 SeerAPI 时，用 raw/pet 补齐新增条目（如 SP 形态）；
    # 名称取 SeerAPI，属性从 element_type_combination 解析，魂印/技能仍走本地 raw。
    seen_ids = {r.get("id") for r in raw_elves if isinstance(r.get("id"), int)}
    extra_rows = [
        {"id": pid, "name": pet.get("name") or "—",
         "attr": (type_name(pet.get("type")).replace(" ", "") or "—")}
        for pid, pet in pets.items()
        if isinstance(pid, int) and pid >= MIN_ID and pid not in seen_ids
    ]
    for row in list(raw_elves) + extra_rows:
        sid = row.get("id")
        if not isinstance(sid, int) or not (MIN_ID <= sid <= MAX_ID):
            continue
        key = str(sid)
        if key in spirits:
            continue
        u, h, m = usable.get(sid, {}), history.get(sid, {}), media_rows.get(key, {})
        pet = pets.get(sid, {})
        srows = soul_rows(pet, m)
        soul = next((x["text"] for x in srows if x["primary"]),
                    srows[0]["text"] if srows else "") or safe(u.get("soul", ""))[:SOUL_CAP]
        images = m.get("images") or {}
        stats = row.get("stats") if isinstance(row.get("stats"), dict) else {}
        race = None
        if stats:
            race = [int(stats.get(k) or 0) for k in ("体力", "攻击", "防御", "特攻", "特防", "速度")]
            race.append(int(row.get("total") or sum(race)))
        spirits[key] = {
            "id": sid,
            "name": row.get("name") or u.get("name") or h.get("name") or "—",
            "attr": row.get("attr") or u.get("attr") or "—",
            "soul": soul[:SOUL_CAP],
            "soulmarks": srows,
            "skills": [] if m else (skill_rows(pet) or cached_skill_rows(row)),   # 已有资料层的精灵不重复内联
            "avatar": images.get("avatar") or local_image("head", sid) or f"{H5}pet/head/{sid}.png",
            "portrait": images.get("portrait") or local_image("body", sid) or f"{H5}fightResource/pet/{sid}.png",
            "listed": sid in listed,
        }
        if race:
            spirits[key]["race"] = race
    # 保持稳定顺序：原有序号在前的保持原位，新增的按序号从小到大追加
    ordered = {k: spirits[k] for k in existing_spirits if k in spirits}
    ordered.update({k: spirits[k] for k in sorted((x for x in spirits if x not in ordered), key=lambda s: int(s))})
    spirits = ordered

    doc = {
        "status": "ready",
        "generated_at": date.today().isoformat(),
        "scope": {"min_id": MIN_ID, "max_id": max((x["id"] for x in spirits.values()), default=MAX_ID)},
        "source": ["data/bwiki/elves.json", "data/bwiki/pool.json#elves", "data/bwiki/pool.json#dropped",
                   "data/seerapi_media/raw/{pet,soulmark,skill}", "data/seerapi/spirit_media.json",
                   "data/seerapi/seerapi_skills_cache.json", "seerdata/catalog/spirit_master_list.csv"],
        "format": "skill rows use the same keys as DATA.media.skills (n/p/pp/pr/cat/t/e/f/a/sp/lv)",
        "rule": "全量精灵库：手机端全量库与阵容选人共用，不限制低序号；全量库中拖到切换按钮可加入 PVP 库。",
        "stats": {
            "total": len(spirits),
            "listed": sum(1 for x in spirits.values() if x.get("listed")),
            "with_soul": sum(1 for x in spirits.values() if x.get("soul")),
            "with_skills": sum(1 for x in spirits.values() if x.get("skills")),
            "skill_rows": sum(len(x.get("skills") or []) for x in spirits.values()),
            "with_local_images": sum(1 for x in spirits.values()
                                     if str(x.get("avatar") or "").startswith("../")),
        },
        "spirits": spirits,
    }
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    st = doc["stats"]
    print("spirit library: %d spirits (listed %d, soul %d, skills %d / %d rows, local images %d) -> %s"
          % (st["total"], st["listed"], st["with_soul"], st["with_skills"],
             st["skill_rows"], st["with_local_images"], OUT.relative_to(ROOT)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
