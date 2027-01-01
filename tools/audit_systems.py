#!/usr/bin/env python3
"""体系 JSON 结构自检：画布节点/连线/名词/备注是否自洽，坐标是否越界。"""
import json
import pathlib

REPO = pathlib.Path(__file__).resolve().parents[1]
ROOT = REPO / "seerdata" / "systems"
PROJECT = REPO
bad = []
files = list(ROOT.glob("*.json"))
print("systems", len(files))


def keys_of_systems(items):
    return {str(x.get("key")) for x in (items or []) if isinstance(x, dict) and x.get("key")}


def page_keys():
    page = ROOT.parent / "spirit_synergy_view.html"
    for line in page.read_text(encoding="utf-8").splitlines():
        if line.startswith("const DATA = "):
            return keys_of_systems(json.loads(line[len("const DATA = "):].rstrip().rstrip(";"))["systems"])
    return None


def core_keys():
    core = PROJECT / "assets" / "data" / "core.js"
    text = core.read_text(encoding="utf-8")
    return keys_of_systems(json.loads(text.split("window.SEER_CORE=", 1)[1].rstrip().rstrip(";"))["systems"])


dir_keys = {str(d.get("key")) for d in
            (json.loads(f.read_text(encoding="utf-8")) for f in files) if d.get("key")}
for label, keys in (("桌面页面", page_keys()), ("手机 core", core_keys())):
    if keys is None:
        bad.append((label, "systems missing"))
    elif keys != dir_keys:
        bad.append((label, "systems mismatch",
                    "页面多", sorted(keys - dir_keys), "页面少", sorted(dir_keys - keys)))

for f in files:
    d = json.loads(f.read_text(encoding="utf-8"))
    members = {str(x) for x in (d.get("core") or []) + (d.get("support") or []) + (d.get("counter") or [])}
    c = d.get("canvas") or {}
    nodes = c.get("nodes") or []
    note_ids = {str(n.get("id")) for n in (c.get("notes") or [])}
    ids = {str(n.get("id")) for n in nodes}
    for n in nodes:
        if str(n.get("id")) not in members:
            bad.append((f.stem, "node not member", n.get("id")))
        for ax in "xy":
            v = n.get(ax)
            if not isinstance(v, (int, float)) or not 0 <= v <= 4000:
                bad.append((f.stem, "node coord", n.get("id"), ax, v))
    terms = c.get("terms") or []
    tnames = {t.get("t") for t in terms}
    for t in terms:
        for ax in "xy":
            v = t.get(ax)
            if not isinstance(v, (int, float)) or not 0 <= v <= 4000:
                bad.append((f.stem, "term coord", t.get("t"), ax, v))
    skeys = {s.get("key") for s in (c.get("skills") or [])}
    for e in c.get("edges") or []:
        for end in e:
            k = str(end)
            if k.startswith("T:"):
                if k[2:] not in tnames:
                    bad.append((f.stem, "edge term dangling", k))
            elif k.startswith("S:"):
                if k[2:] not in skeys:
                    bad.append((f.stem, "edge skill dangling", k))
            elif k.startswith("N:"):
                if k[2:] not in note_ids:
                    bad.append((f.stem, "edge note dangling", k))
            elif k not in ids:
                bad.append((f.stem, "edge node dangling", k))
    for p in c.get("term_links") or []:
        if len(p) != 2:
            bad.append((f.stem, "term_link len", p))
        else:
            for end in p:
                k = str(end)
                if k.startswith("T:") and k[2:] not in tnames:
                    bad.append((f.stem, "term_link dangling", k))
    for key, v in (c.get("board") or {}).items():
        if not isinstance(v, dict) or not all(isinstance(v.get(a), (int, float)) for a in "xy"):
            bad.append((f.stem, "board entry", key))
        elif not (0 <= v["x"] <= 1 and 0 <= v["y"] <= 1):
            bad.append((f.stem, "board range", key, v))
print("bad", len(bad))
for x in bad[:30]:
    print(x)
