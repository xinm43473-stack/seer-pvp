# -*- coding: utf-8 -*-
"""用户可编辑字段的分文件存储。

目录约定（2026-12-13 用户要求：除 SeerAPI 原始资料外，其余按类拆文件）：

    seerdata/state/edits/<field>/<id>.json
    {"id": 2987, "rating": "六星半"}

- 只存用户编辑覆盖层，不碰 `data/seerapi/`、`data/bwiki/` 的原始/派生资料。
- 隐藏精灵库（1979 只）没有这些文件：它只是补员来源，用户把它加进主列表并编辑后
  才会出现对应 id 的文件。
- `system_keys` 是只读派生字段，不落盘。
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = ROOT / "seerdata" / "state"
EDITS = STATE / "edits"
SCHEMA = ROOT / "seerdata" / "catalog" / "editor_schema.json"
FIELD_RE = re.compile(r"^[a-z][a-z0-9_]{0,40}$")
KEY_RE = re.compile(r"^[0-9]+$")

# 逐文件缓存：1450 个小 JSON 每次全读在 Windows 上要 1 秒以上，页面启动会明显变慢。
# 扫描时只 stat 每个文件，mtime/size 没变就复用上次解析的值；外部手改文件也能立刻命中。
_FILE_CACHE: dict[tuple[str, str], tuple[int, int, object]] = {}
_CACHE_LOCK = threading.Lock()
_LAST_MTIME = 0.0

# 与 editor_schema.json 去掉只读 system_keys 一致；schema 缺失时的统一兜底。
DEFAULT_FIELDS = (
    "rating", "note", "roles", "classes",
    "soul_mark", "portrait", "skills", "key_skills", "stat_marks",
)


def fields() -> list[str]:
    """以 editor_schema 为唯一字段表；只读/派生字段不落盘。"""
    try:
        doc = json.loads(SCHEMA.read_text(encoding="utf-8"))
        keys = [str(f.get("key") or "") for f in doc.get("fields") or []]
        keys = [k for k in keys if FIELD_RE.match(k) and k != "system_keys"]
        if keys:
            return keys
    except (OSError, json.JSONDecodeError, AttributeError):
        pass
    return list(DEFAULT_FIELDS)


def _atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def read_all() -> dict[str, dict]:
    """返回 {id: {field: value}}；坏文件跳过，不阻断构建。

    按文件 mtime/size 做缓存：只解析变化的文件。
    """
    global _LAST_MTIME
    out: dict[str, dict] = {}
    if not EDITS.is_dir():
        return out
    allowed = set(fields())
    seen: set[tuple[str, str]] = set()
    latest = 0.0
    with _CACHE_LOCK:
        try:
            field_dirs = list(os.scandir(EDITS))
        except OSError:
            return out
        for field_dir in field_dirs:
            if (not field_dir.is_dir() or not FIELD_RE.match(field_dir.name)
                    or field_dir.name not in allowed):
                continue
            field = field_dir.name
            try:
                entries = list(os.scandir(field_dir.path))
            except OSError:
                continue
            for entry in entries:
                name = entry.name
                if not name.endswith(".json"):
                    continue
                key = name[:-5].strip()
                if not KEY_RE.match(key):
                    continue
                key = str(int(key))
                try:
                    st = entry.stat()
                except OSError:
                    continue
                latest = max(latest, st.st_mtime)
                sig = (st.st_mtime_ns, st.st_size)
                ck = (field, key)
                seen.add(ck)
                cached = _FILE_CACHE.get(ck)
                if cached and cached[0] == sig[0] and cached[1] == sig[1]:
                    val = cached[2]
                else:
                    try:
                        item = json.loads(Path(entry.path).read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        _FILE_CACHE[ck] = (sig[0], sig[1], None)
                        continue
                    if not isinstance(item, dict):
                        _FILE_CACHE[ck] = (sig[0], sig[1], None)
                        continue
                    if field in item:
                        val = item[field]
                    elif "value" in item:
                        val = item["value"]
                    else:
                        val = None
                    _FILE_CACHE[ck] = (sig[0], sig[1], val)
                if val is not None:
                    # 「技能（每行一条）」的空数组等于没有自定义技能，不能当成覆盖层去顶掉全量库标准技能。
                    if field == "skills" and isinstance(val, list) and not val:
                        continue
                    out.setdefault(key, {})[field] = val
        # 删掉/移走的文件不要留在缓存里
        for ck in [k for k in _FILE_CACHE if k not in seen]:
            _FILE_CACHE.pop(ck, None)
        _LAST_MTIME = latest
    return out


def read_doc() -> dict:
    """聚合成页面/旧脚本需要的一份只读快照。"""
    merged = read_all()
    rows = []
    for key in sorted(merged, key=lambda x: int(x)):
        row = {"key": key, "id": int(key)}
        row.update(merged[key])
        rows.append(row)
    latest = _LAST_MTIME
    stamp = datetime.fromtimestamp(latest).isoformat(timespec="seconds") if latest else ""
    return {"schema_version": "1.0", "generated_at": stamp, "edits": rows}


def write_all(edits, replace: bool = False) -> dict:
    """同步编辑覆盖层；只写有变化的文件。

    只有调用方明确声明 ``replace=True``（页面提交的是完整快照）时才删除已撤掉的
    字段文件。缺省不全量删，避免单个字段/单只精灵的局部写入把其余存档清空。
    """
    allowed = set(fields())
    desired: dict[tuple[str, str], object] = {}
    if isinstance(edits, dict):
        iterable = []
        for key, vals in edits.items():
            row = {"key": key}
            if isinstance(vals, dict):
                row.update(vals)
            iterable.append(row)
    else:
        iterable = list(edits or [])
    for row in iterable:
        if not isinstance(row, dict):
            continue
        raw_key = row.get("key") if row.get("key") is not None else row.get("id")
        key = str(raw_key).strip() if raw_key is not None and not isinstance(raw_key, bool) else ""
        if not KEY_RE.match(key):
            continue
        key = str(int(key))
        for field, val in row.items():
            if field in ("key", "id") or field not in allowed:
                continue
            desired[(field, key)] = val

    existing: dict[tuple[str, str], object] = {}
    for field, key in desired:
        path = EDITS / field / (key + ".json")
        if path.is_file():
            try:
                old = json.loads(path.read_text(encoding="utf-8"))
                existing[(field, key)] = old.get(field, old.get("value"))
            except (OSError, json.JSONDecodeError):
                pass

    written = removed = 0
    for (field, key), val in desired.items():
        if (field, key) in existing and existing[(field, key)] == val:
            continue
        path = EDITS / field / (key + ".json")
        _atomic(path, json.dumps({"id": int(key), field: val}, ensure_ascii=False, indent=2) + "\n")
        written += 1

    if replace:
        # 只清理白名单字段目录里的数字 id 文件：陌生字段目录（其它端写入）和非标准文件一律不动。
        for field in sorted(allowed):
            field_dir = EDITS / field
            if not field_dir.is_dir():
                continue
            for path in field_dir.glob("*.json"):
                key = path.stem
                if KEY_RE.match(key) and (field, str(int(key))) not in desired:
                    try:
                        path.unlink()
                        removed += 1
                    except OSError:
                        pass
    return {"written": written, "removed": removed, "files": len(desired)}


def read_rating_map() -> dict[str, str]:
    return {k: str(v.get("rating") or "").strip()[:8]
            for k, v in read_all().items()
            if str(v.get("rating") or "").strip()}
