# -*- coding: utf-8 -*-
"""spirit_updates.json 服务端并发合并规则（与共享 domain.js 的 mergeUpdateDocs 保持一致）。

两端各自持有内存快照先后落盘时，服务端按键合并而不是整文件覆盖：
- spirits：同 id 记录按 updated_at 时间戳取新，相等或缺失时偏向本次提交；
- knowledge：element_types 去重并集、term_owners 按词合并 id 列表、各映射表浅合并；
- meta：字段级合并（本次提交字段覆盖旧值）。

同步说明（契约#3/A4/A6）：本文件规则与
``android/src/com/seerpeak/mobile/LocalServer.java`` 的 ``mergeSpiritUpdates`` /
``mergeKnowledge`` / ``mergeOwners`` / ``addUnionIds`` / ``copyAll`` 必须保持同口径：
- meta：仅当两侧值为 JSONObject(dict) 才参与合并，非 dict 视为空对象，不抛异常；
- element_types / term_owners 元素：跳过 None；其余 ``str(v)`` 后空串跳过，非空保留
  （含 ``"0"``、``"False"``），按 base 先、incoming 后保序去重。
改动本文件时请同步核对 Java 侧对应方法。
"""
from __future__ import annotations

from datetime import datetime


def _time_of(value) -> float:
    if not isinstance(value, str) or not value.strip():
        return 0.0
    try:
        return datetime.fromisoformat(value.strip().replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _merge_owners(a, b) -> dict:
    ka = a if isinstance(a, dict) else {}
    kb = b if isinstance(b, dict) else {}
    out = {}
    keys = list(ka.keys()) + [k for k in kb.keys() if k not in ka]
    for name in keys:
        arr = []
        for src in (ka.get(name), kb.get(name)):
            if not isinstance(src, list):
                continue
            for v in src:
                if v is None:
                    continue
                sv = str(v)
                if sv and sv not in arr:
                    arr.append(sv)
        out[name] = arr
    return out


def _rec_time(obj) -> float:
    return _time_of(obj.get("updated_at")) if isinstance(obj, dict) else 0.0


def merge_key_maps(a, b) -> dict:
    ka = a if isinstance(a, dict) else {}
    kb = b if isinstance(b, dict) else {}
    out = dict(ka)
    for k, inc in kb.items():
        cur = out.get(k)
        if inc and (not cur or _rec_time(inc) >= _rec_time(cur)):
            out[k] = inc
    return out


def merge_spirit_updates(base, incoming) -> dict:
    a = base if isinstance(base, dict) else {}
    b = incoming if isinstance(incoming, dict) else {}
    out = dict(a)
    out.update(b)
    out["spirits"] = merge_key_maps(a.get("spirits"), b.get("spirits"))

    ka = a.get("knowledge") if isinstance(a.get("knowledge"), dict) else {}
    kb = b.get("knowledge") if isinstance(b.get("knowledge"), dict) else {}
    if ka or kb:
        kn = {}
        keys = list(ka.keys()) + [k for k in kb.keys() if k not in ka]
        for key in keys:
            va, vb = ka.get(key), kb.get(key)
            if key == "element_types":
                # A6：元素统一 str 化；跳过 None 与空串，保留 "0"/"False"，base 先 incoming 后保序去重。
                arr = []
                for src in (va, vb):
                    if isinstance(src, list):
                        for x in src:
                            if x is None:
                                continue
                            sv = str(x)
                            if sv and sv not in arr:
                                arr.append(sv)
                kn[key] = arr
            elif key == "term_owners":
                kn[key] = _merge_owners(va, vb)
            elif isinstance(va, dict) and isinstance(vb, dict):
                d = dict(va)
                d.update(vb)
                kn[key] = d
            else:
                kn[key] = vb if vb is not None else va
        out["knowledge"] = kn
    # A4：meta 仅在为 dict 时参与合并；truthy 非 dict（字符串/列表等）按 {} 处理，避免
    # dict.update 崩 ValueError（Java optJSONObject 落空键集遍历，不抛异常，口径对齐）。
    ma = a.get("meta") if isinstance(a.get("meta"), dict) else {}
    mb = b.get("meta") if isinstance(b.get("meta"), dict) else {}
    if ma or mb:
        m = dict(ma)
        m.update(mb)
        out["meta"] = m
    return out
