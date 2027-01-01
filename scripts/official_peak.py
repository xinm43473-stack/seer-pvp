#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""直接从官方 Unity CDN 读取当前巅峰池配置（不依赖 SeerAPI）。

数据链（是 SeerAPI 的上游，通常周五更新后很快就能拿到）：

  https://newseer.61.com/Assets/StandaloneWindows64/ConfigPackage/
    PackageManifest_ConfigPackage.version
    PackageManifest_ConfigPackage_<version>.bytes   （YooAsset 清单，找到配置包 FileHash）
    <FileHash>                                      （UnityFS 资源包，内含 pgame_configs_bytes）

配置包里的 TextAsset：
  pvp_ban             普通禁止池 / 竞技池（2ban）/ 准竞技池（3ban）
  pvp_ban_expert      专家模式禁止池（name 为分号分隔的精灵 id）
  pvpCostMode_cost    各费用池（pet 为分号分隔的精灵 id）

这里全部用 Python 标准库实现（含 UnityFS / LZ4 block / SerializedFile v22 解析），
不引入 UnityPy，方便桌面壳和本地服务直接复用。

用法:
  python scripts/official_peak.py                 # 联网抓取并打印摘要
  python scripts/official_peak.py --json          # 输出 official_pool 兼容 JSON
  python scripts/official_peak.py --bundle X      # 解析本地已下载的 ConfigPackage.bundle
"""
from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from site_config import OFFICIAL_CDN_BASE, SPIRIT_ID_MAX, SPIRIT_ID_MIN

CDN_BASE = OFFICIAL_CDN_BASE
VERSION_NAME = "PackageManifest_ConfigPackage.version"
MANIFEST_NAME = "PackageManifest_ConfigPackage_{version}.bytes"
CONFIG_BUNDLE_NAME = "pgame_configs_bytes"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

TEXT_ASSETS = ("pvp_ban", "pvp_ban_expert", "pvpCostMode_cost")

POOL_LABEL = {
    "ban": (0, "禁止池（一只都不能带）"),
    "limit": (2, "限制池（最多带 2 只）"),
    "semi_limit": (3, "准限制池（最多带 3 只）"),
}
COST_ORDER = ("6", "10", "20", "35")
TZ_CN = timezone(timedelta(hours=8))


class OfficialPeakError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

def _http_get(url: str, timeout: float = 60.0, retry: int = 3) -> bytes:
    last = None
    for i in range(retry):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Cache-Control": "no-cache",
                "Pragma": "no-cache",
            })
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as exc:  # noqa: BLE001 - 统一重试
            last = exc
            if i == retry - 1:
                break
            time.sleep(1.2 * (i + 1))
    raise OfficialPeakError("下载失败: %s (%s)" % (url, last))


def fetch_remote_version(timeout: float = 20.0) -> str:
    url = CDN_BASE + VERSION_NAME + "?t=%d" % int(time.time() * 1000)
    raw = _http_get(url, timeout=timeout).decode("utf-8-sig", "replace").strip()
    if not re.fullmatch(r"\d{8,20}", raw):
        raise OfficialPeakError("官方版本号格式异常: %r" % raw[:80])
    return raw


# ---------------------------------------------------------------------------
# YooAsset 清单（Newseer 配置）
# ---------------------------------------------------------------------------

class _Reader:
    def __init__(self, data: bytes, pos: int = 0):
        self.d = data
        self.p = pos

    def _need(self, n: int) -> None:
        if self.p + n > len(self.d):
            raise OfficialPeakError("数据被截断（偏移 %d，需要 %d 字节）" % (self.p, n))

    def u8(self) -> int:
        self._need(1)
        v = self.d[self.p]
        self.p += 1
        return v

    def boolean(self) -> bool:
        return bool(self.u8())

    def u16(self) -> int:
        self._need(2)
        v = struct.unpack_from("<H", self.d, self.p)[0]
        self.p += 2
        return v

    def i32(self) -> int:
        self._need(4)
        v = struct.unpack_from("<i", self.d, self.p)[0]
        self.p += 4
        return v

    def u32(self) -> int:
        self._need(4)
        v = struct.unpack_from("<I", self.d, self.p)[0]
        self.p += 4
        return v

    def i64(self) -> int:
        self._need(8)
        v = struct.unpack_from("<q", self.d, self.p)[0]
        self.p += 8
        return v

    def text(self) -> str:
        n = self.u16()
        self._need(n)
        raw = self.d[self.p:self.p + n]
        self.p += n
        return raw.decode("utf-8", "replace")

    def int_list(self) -> list[int]:
        n = self.i32()
        if n < 0 or n > 10_000_000:
            raise OfficialPeakError("清单列表长度异常: %d" % n)
        return [self.i32() for _ in range(n)]

    def text_list(self) -> list[str]:
        n = self.i32()
        if n < 0 or n > 10_000_000:
            raise OfficialPeakError("清单列表长度异常: %d" % n)
        return [self.text() for _ in range(n)]


def parse_manifest_hash(data: bytes, bundle_name: str = CONFIG_BUNDLE_NAME) -> str:
    """从 Newseer 的 PackageManifest 二进制里取出指定 Bundle 的 FileHash。"""
    if len(data) < 32 or data[:4] != b"OOY\x00":
        raise OfficialPeakError("官方清单格式异常（缺少 OOY 头）")
    r = _Reader(data, 4)
    text_version = r.text()
    try:
        ver = tuple(int(x) for x in text_version.split(".")[:3])
    except ValueError:
        raise OfficialPeakError("官方清单版本号无法解析: %r" % text_version)
    if len(ver) < 2:
        raise OfficialPeakError("官方清单版本号无法解析: %r" % text_version)
    newer = ver >= (1, 4, 17)
    r.boolean()                       # EnableAddressable
    if newer:
        r.boolean()                   # LocationToLower
        r.boolean()                   # IncludeAssetGUID
    r.i32()                           # OutputNameType
    r.text()                          # PackageName
    r.text()                          # PackageVersion
    asset_count = r.i32()
    if asset_count < 0 or asset_count > 1_000_000:
        raise OfficialPeakError("清单资源数量异常: %d" % asset_count)
    # Newseer 线上清单的资产项：AssetPath(text) + 6 字节附加字段。
    # 兼容标准 YooAsset 布局（Address/AssetPath/GUID/Tags/BundleID/DependIDs）。
    for mode in ("newseer", "standard"):
        rr = _Reader(data, r.p)
        try:
            for _ in range(asset_count):
                if mode == "newseer":
                    rr.text()             # AssetPath
                    rr.p += 6             # GUID(空) + Tags(空) 等固定字段
                else:
                    rr.text()             # Address
                    rr.text()             # AssetPath
                    if newer:
                        rr.text()         # AssetGUID
                    rr.text_list()        # AssetTags
                    rr.i32()              # BundleID
                    rr.int_list()         # DependIDs
            break
        except OfficialPeakError:
            continue
    else:
        raise OfficialPeakError("无法解析官方清单的资产列表")
    bundle_count = rr.i32()
    if bundle_count < 0 or bundle_count > 100_000:
        raise OfficialPeakError("清单包数量异常: %d" % bundle_count)
    for _ in range(bundle_count):
        name = rr.text()
        if ver > (1, 5, 1):
            rr.u32()                      # UnityCRC
        file_hash = rr.text()
        if name == bundle_name:
            if not re.fullmatch(r"[0-9a-fA-F]{16,128}", file_hash or ""):
                raise OfficialPeakError("清单里的 FileHash 异常: %r" % file_hash)
            return file_hash
        # 跳过当前记录剩余字段：FileCRC(text), FileSize(i64), IsRaw(bool), LoadMethod(byte), ReferenceIDs(int_list)
        rr.text()
        rr.i64()
        rr.boolean()
        rr.u8()
        rr.int_list()
    raise OfficialPeakError("官方清单里找不到 %s" % bundle_name)


# ---------------------------------------------------------------------------
# LZ4 block（标准库实现，与 lz4.block.decompress 输出一致）
# ---------------------------------------------------------------------------

def lz4_block_decompress(src: bytes | bytearray | memoryview, expected_size: int) -> bytearray:
    src = bytes(src) if not isinstance(src, bytes) else src
    dst = bytearray(expected_size)
    i = 0
    o = 0
    n = len(src)
    while i < n:
        token = src[i]
        i += 1
        lit_len = token >> 4
        if lit_len == 15:
            while True:
                if i >= n:
                    raise OfficialPeakError("LZ4 字面量长度被截断")
                b = src[i]
                i += 1
                lit_len += b
                if b != 255:
                    break
        if lit_len:
            if i + lit_len > n or o + lit_len > expected_size:
                raise OfficialPeakError("LZ4 字面量越界")
            dst[o:o + lit_len] = src[i:i + lit_len]
            i += lit_len
            o += lit_len
        if i >= n:
            break
        if i + 2 > n:
            raise OfficialPeakError("LZ4 偏移字段被截断")
        offset = src[i] | (src[i + 1] << 8)
        i += 2
        if offset == 0 or offset > o:
            raise OfficialPeakError("LZ4 回溯偏移非法: %d" % offset)
        match_len = (token & 15) + 4
        if (token & 15) == 15:
            while True:
                if i >= n:
                    raise OfficialPeakError("LZ4 匹配长度被截断")
                b = src[i]
                i += 1
                match_len += b
                if b != 255:
                    break
        if o + match_len > expected_size:
            raise OfficialPeakError("LZ4 匹配长度越界")
        start = o - offset
        if offset >= match_len:
            dst[o:o + match_len] = dst[start:start + match_len]
            o += match_len
        else:
            for j in range(match_len):
                dst[o + j] = dst[start + j]
            o += match_len
    if o != expected_size:
        raise OfficialPeakError("LZ4 解压长度不符: %d != %d" % (o, expected_size))
    return dst


# ---------------------------------------------------------------------------
# UnityFS + SerializedFile v22
# ---------------------------------------------------------------------------

def _read_cstr(data: bytes, pos: int) -> tuple[str, int]:
    end = data.index(0, pos)
    return data[pos:end].decode("utf-8", "replace"), end + 1


def unpack_unityfs(data: bytes) -> tuple[list[tuple[int, int, str]], bytearray]:
    """返回 (nodes[(offset, size, path)], data_stream)。"""
    if len(data) < 32 or not data.startswith(b"UnityFS\x00"):
        raise OfficialPeakError("不是 UnityFS 资源包")
    pos = 8
    version = struct.unpack_from(">I", data, pos)[0]
    pos += 4
    _, pos = _read_cstr(data, pos)   # player version
    _, pos = _read_cstr(data, pos)   # engine version
    if version >= 7:
        if pos + 20 > len(data):
            raise OfficialPeakError("UnityFS 头被截断")
        _bundle_size = struct.unpack_from(">q", data, pos)[0]
        pos += 8
    else:
        _bundle_size = struct.unpack_from(">I", data, pos)[0]
        pos += 4
    compressed_size, uncompressed_size, flags = struct.unpack_from(">III", data, pos)
    pos += 12

    if flags & 0x1400:   # UsesAssetBundleEncryption
        raise OfficialPeakError("官方配置包启用了加密标记，暂不支持")

    if version >= 7:
        pos = (pos + 15) // 16 * 16
    start = pos
    blocks_info_at_end = bool(flags & 0x80)
    if blocks_info_at_end:
        info_pos = len(data) - compressed_size
        if info_pos < 0:
            raise OfficialPeakError("UnityFS 块信息偏移非法")
        info_raw = data[info_pos:info_pos + compressed_size]
    else:
        if pos + compressed_size > len(data):
            raise OfficialPeakError("UnityFS 块信息被截断")
        info_raw = data[pos:pos + compressed_size]
        pos += compressed_size

    comp = flags & 0x3F
    if comp == 0:
        info = info_raw
    elif comp in (2, 3):   # LZ4 / LZ4HC
        info = bytes(lz4_block_decompress(info_raw, uncompressed_size))
    elif comp == 1:
        import lzma
        info = lzma.decompress(info_raw)
    else:
        raise OfficialPeakError("未知的 UnityFS 压缩方式: %d" % comp)

    if flags & 0x200:   # BlockInfoNeedPaddingAtStart
        if blocks_info_at_end:
            pos = start
        pos = (pos + 15) // 16 * 16
    elif blocks_info_at_end:
        pos = start

    if len(info) < 20:
        raise OfficialPeakError("UnityFS 块信息过短")
    # 前 16 字节是数据哈希
    block_count = struct.unpack_from(">I", info, 16)[0]
    bp = 20
    blocks = []
    for _ in range(block_count):
        if bp + 10 > len(info):
            raise OfficialPeakError("UnityFS 块表被截断")
        us, cs, fl = struct.unpack_from(">IIH", info, bp)
        bp += 10
        blocks.append((us, cs, fl))
    if bp + 4 > len(info):
        raise OfficialPeakError("UnityFS 节点表被截断")
    node_count = struct.unpack_from(">I", info, bp)[0]
    bp += 4
    nodes = []
    for _ in range(node_count):
        if bp + 20 > len(info):
            raise OfficialPeakError("UnityFS 节点表被截断")
        off, size, _fl = struct.unpack_from(">qqI", info, bp)
        bp += 20
        path, bp = _read_cstr(info, bp)
        nodes.append((off, size, path))

    # 解压全部块到连续数据流（节点 offset/size 是相对这个流的）
    total = sum(us for us, _cs, _fl in blocks)
    stream = bytearray(total)
    write_off = 0
    for us, cs, fl in blocks:
        if pos + cs > len(data):
            raise OfficialPeakError("UnityFS 块数据被截断")
        raw = data[pos:pos + cs]
        pos += cs
        ctype = fl & 0x3F
        if ctype == 0:
            chunk = raw
        elif ctype in (2, 3):
            chunk = bytes(lz4_block_decompress(raw, us))
        elif ctype == 1:
            import lzma
            chunk = lzma.decompress(raw)
        else:
            raise OfficialPeakError("未知的块压缩方式: %d" % ctype)
        if len(chunk) != us:
            raise OfficialPeakError("块解压长度不符")
        stream[write_off:write_off + us] = chunk
        write_off += us
    return nodes, stream


def _le_i32(buf: bytes | bytearray, pos: int) -> int:
    return struct.unpack_from("<i", buf, pos)[0]


def extract_text_assets_from_cab(cab: bytes, names: set[str]) -> dict[str, bytes]:
    """解析 SerializedFile（当前官方为 v22，小端对象数据），按名字取 TextAsset。"""
    if len(cab) < 64:
        raise OfficialPeakError("SerializedFile 过短")
    legacy_version = struct.unpack_from(">I", cab, 8)[0]
    if legacy_version != 22:
        raise OfficialPeakError("只支持 SerializedFile v22，实际 v%d" % legacy_version)

    try:
        p = 20
        if p + 28 > len(cab):
            raise OfficialPeakError("SerializedFile 头被截断")
        _metadata_size, _file_size, data_offset, _unknown = struct.unpack_from(">Iqqq", cab, p)
        p += 28
        _unity_version, p = _read_cstr(cab, p)
        if p + 5 > len(cab):
            raise OfficialPeakError("SerializedFile 头部被截断")
        p += 4   # target platform
        enable_type_tree = cab[p]
        p += 1
        type_count = _le_i32(cab, p)
        p += 4
        if type_count < 0 or type_count > 10000:
            raise OfficialPeakError("类型表数量异常: %d" % type_count)
        types: list[int] = []
        for _ in range(type_count):
            if p + 23 > len(cab):
                raise OfficialPeakError("类型表被截断")
            cid = _le_i32(cab, p)
            p += 4
            p += 1 + 2   # is_stripped + script_type_index
            if cid == 114:
                p += 16
            p += 16       # old_type_hash
            if enable_type_tree:
                if p + 8 > len(cab):
                    raise OfficialPeakError("类型树被截断")
                node_count, sb_size = struct.unpack_from("<ii", cab, p)
                p += 8
                if node_count < 0 or sb_size < 0:
                    raise OfficialPeakError("类型树长度异常")
                p += node_count * 32 + sb_size
                if p + 4 > len(cab):
                    raise OfficialPeakError("类型依赖被截断")
                dep_count = _le_i32(cab, p)
                p += 4
                if dep_count < 0 or dep_count > 100000:
                    raise OfficialPeakError("类型依赖数量异常")
                p += dep_count * 4
            types.append(cid)
        if p + 4 > len(cab):
            raise OfficialPeakError("对象表被截断")
        object_count = _le_i32(cab, p)
        p += 4
        if object_count < 0 or object_count > 100000:
            raise OfficialPeakError("对象数量异常: %d" % object_count)

        found: dict[str, bytes] = {}
        for _ in range(object_count):
            p = (p + 3) // 4 * 4
            if p + 24 > len(cab):
                raise OfficialPeakError("对象表被截断")
            _path_id, byte_start, byte_size, type_id = struct.unpack_from("<qqIi", cab, p)
            p += 24
            if type_id < 0 or type_id >= len(types):
                continue
            if types[type_id] != 49:   # TextAsset
                continue
            if byte_start < 0 or byte_start + byte_size > len(cab) - data_offset:
                continue
            base = data_offset + byte_start
            if base + 4 > len(cab):
                continue
            name_len = struct.unpack_from("<I", cab, base)[0]
            if name_len > 1000 or base + 4 + name_len > len(cab):
                continue
            name = cab[base + 4:base + 4 + name_len].decode("utf-8", "replace")
            if name not in names:
                continue
            q = (4 + name_len + 3) // 4 * 4
            hdr = base + q
            if hdr + 4 > len(cab):
                continue
            script_len = struct.unpack_from("<I", cab, hdr)[0]
            script_start = hdr + 4
            if script_start + script_len > len(cab):
                continue
            found[name] = cab[script_start:script_start + script_len]
        return found
    except (struct.error, ValueError, IndexError) as exc:
        raise OfficialPeakError("SerializedFile 解析失败: %s" % exc)


def extract_text_assets(bundle: bytes, names: set[str]) -> dict[str, bytes]:
    nodes, stream = unpack_unityfs(bundle)
    found: dict[str, bytes] = {}
    for node_off, node_size, _ in nodes:
        if node_off < 0 or node_size <= 0 or node_off + node_size > len(stream):
            continue
        # CAB 文件以 UnityFS 内节点裁出；保留为 bytes 以便找 \0 字符串
        cab = bytes(stream[node_off:node_off + node_size])
        try:
            got = extract_text_assets_from_cab(cab, names)
        except OfficialPeakError:
            continue
        found.update(got)
    missing = sorted(names - set(found))
    if missing:
        raise OfficialPeakError("配置包里缺少 TextAsset: %s" % ", ".join(missing))
    return found


# ---------------------------------------------------------------------------
# PVP 配置解码
# ---------------------------------------------------------------------------

class _PvpReader:
    def __init__(self, data: bytes):
        self.d = data
        self.p = 0

    def _need(self, n: int) -> None:
        if self.p + n > len(self.d):
            raise OfficialPeakError("PVP 配置数据被截断")

    def boolean(self) -> bool:
        self._need(1)
        v = self.d[self.p] != 0
        self.p += 1
        return v

    def i32(self) -> int:
        self._need(4)
        v = struct.unpack_from("<i", self.d, self.p)[0]
        self.p += 4
        return v

    def utf(self) -> str:
        self._need(2)
        n = struct.unpack_from("<H", self.d, self.p)[0]
        self.p += 2
        self._need(n)
        s = self.d[self.p:self.p + n].decode("utf-8", "replace")
        self.p += n
        return s


def parse_pvp_ban(data: bytes) -> list[dict]:
    r = _PvpReader(data)
    _has = r.boolean()
    count = r.i32()
    if count < 0 or count > 1000:
        raise OfficialPeakError("pvp_ban 数量异常: %d" % count)
    rows = []
    for _ in range(count):
        row = {"id": r.i32()}
        if r.boolean():
            n = r.i32()
            if n < 0 or n > 10000:
                raise OfficialPeakError("pvp_ban 名单数量异常")
            row["names"] = [r.i32() for _ in range(n)]
        row["quantity"] = r.i32()
        row["subkey"] = r.i32()
        row["type"] = r.i32()
        rows.append(row)
    return rows


def parse_pvp_ban_expert(data: bytes) -> list[dict]:
    r = _PvpReader(data)
    _has = r.boolean()
    count = r.i32()
    if count < 0 or count > 1000:
        raise OfficialPeakError("pvp_ban_expert 数量异常: %d" % count)
    rows = []
    for _ in range(count):
        rows.append({
            "id": r.i32(),
            "name": r.utf(),
            "quantity": r.i32(),
            "reward": r.utf(),
            "seasonopen": r.i32(),
            "subkey_month": r.i32(),
            "subkey_total": r.i32(),
            "type": r.i32(),
        })
    return rows


def parse_pvp_cost(data: bytes) -> list[dict]:
    r = _PvpReader(data)
    _has = r.boolean()
    count = r.i32()
    if count < 0 or count > 1000:
        raise OfficialPeakError("pvpCostMode_cost 数量异常: %d" % count)
    rows = []
    for _ in range(count):
        rows.append({
            "cost": r.i32(),
            "id": r.i32(),
            "name": r.utf(),
            "pet": r.utf(),
            "subkeyMonth": r.i32(),
            "subkeyTotal": r.i32(),
            "time": r.utf(),
        })
    return rows


def _split_ids(text: str) -> list[int]:
    out: list[int] = []
    for part in str(text or "").split(";"):
        part = part.strip()
        if not part:
            continue
        try:
            sid = int(part)
        except ValueError:
            continue
        if sid not in out:
            out.append(sid)
    return out


def period_from_subkey(subkey) -> dict:
    """subkey 例 1020261211 → 2026-12-11 10:00 +08:00，一期 4 周。"""
    s = str(subkey or "")
    m = re.search(r"20\d{6}", s)
    if not m:
        raise OfficialPeakError("无法从 subkey 解析期次: %r" % subkey)
    day = m.group(0)
    try:
        start = datetime.strptime(day, "%Y%m%d").replace(hour=10, tzinfo=TZ_CN)
    except ValueError as exc:
        raise OfficialPeakError("subkey 日期非法: %r" % subkey) from exc
    end = start + timedelta(days=28)
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
    }


def build_official_doc(texts: dict[str, bytes], version: str = "", bundle_hash: str = "") -> dict:
    ban_rows = parse_pvp_ban(texts["pvp_ban"])
    expert_rows = parse_pvp_ban_expert(texts["pvp_ban_expert"])
    cost_rows = parse_pvp_cost(texts["pvpCostMode_cost"])

    buckets: dict[str, list[int]] = {"ban": [], "limit": [], "semi_limit": []}
    subkey = None
    for row in ban_rows:
        qty = row.get("quantity")
        key = {0: "ban", 2: "limit", 3: "semi_limit"}.get(qty)
        if key:
            buckets[key] = _dedupe(row.get("names") or [])
            if subkey is None:
                subkey = row.get("subkey")
    missing = [k for k, ids in buckets.items() if not ids]
    if missing:
        raise OfficialPeakError("官方 pvp_ban 缺少池子: %s" % ", ".join(missing))

    expert_ids: list[int] = []
    for row in expert_rows:
        expert_ids.extend(_split_ids(row.get("name", "")))
    expert_ids = _dedupe(expert_ids)
    if not expert_ids:
        raise OfficialPeakError("官方专家池为空")
    if subkey is None and expert_rows:
        subkey = expert_rows[0].get("subkey_month")

    cost_ids: dict[str, list[int]] = {k: [] for k in COST_ORDER}
    for row in cost_rows:
        key = str(row.get("cost"))
        if key in cost_ids:
            cost_ids[key].extend(_split_ids(row.get("pet", "")))
    cost_ids = {k: _dedupe(v) for k, v in cost_ids.items()}

    pools = {}
    for key, (qty, label) in POOL_LABEL.items():
        pools[key] = {
            "count": qty,
            "label": label,
            "ids": buckets[key],
        }
    pools["expert"] = {
        "count": 0,
        "label": "专家池",
        "ids": expert_ids,
    }
    costs = {k: {"count": len(cost_ids[k]), "ids": cost_ids[k]} for k in COST_ORDER}

    source = "官方 Unity CDN ConfigPackage %s" % version if version else "官方 Unity CDN ConfigPackage"
    if bundle_hash:
        source += "（%s）" % bundle_hash[:12]
    return {
        "generated_at": time.strftime("%Y-%m-%d"),
        "fetched_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": source,
        "source_version": version,
        "source_hash": bundle_hash,
        "period": period_from_subkey(subkey),
        "pools": pools,
        "cost_pools": costs,
    }


def _dedupe(values) -> list[int]:
    out: list[int] = []
    for value in values or []:
        try:
            sid = int(value)
        except (TypeError, ValueError):
            continue
        if sid not in out:
            out.append(sid)
    return out


# ---------------------------------------------------------------------------
# 下载 + 缓存 + 总入口
# ---------------------------------------------------------------------------

def bundle_url(bundle_hash: str) -> str:
    return CDN_BASE + bundle_hash


def _load_cached(cache_dir: Path | None, version: str, bundle_hash: str) -> bytes | None:
    if not cache_dir:
        return None
    bundle_path = cache_dir / "official_config.bundle"
    meta_path = cache_dir / "official_config.meta"
    try:
        meta = meta_path.read_text(encoding="utf-8").splitlines()
        if len(meta) >= 2 and meta[0].strip() == version and meta[1].strip() == bundle_hash:
            data = bundle_path.read_bytes()
            if data.startswith(b"UnityFS\x00"):
                return data
    except OSError:
        pass
    return None


def _save_cache(cache_dir: Path | None, version: str, bundle_hash: str, data: bytes) -> None:
    if not cache_dir:
        return
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = cache_dir / ("official_config.bundle.%d.tmp" % os.getpid())
        tmp.write_bytes(data)
        os.replace(tmp, cache_dir / "official_config.bundle")
        (cache_dir / "official_config.meta").write_text(
            "%s\n%s\n" % (version, bundle_hash), encoding="utf-8")
    except OSError:
        pass


def fetch_official_peak(cache_dir: str | Path | None = None, version: str | None = None,
                        bundle_bytes: bytes | None = None,
                        bundle_hash: str = "") -> dict:
    """返回与 official_pool.json 兼容的官方池文档（names 由上层补）。

    cache_dir 给定时缓存官方配置包（10MB 左右），同一版本/hash 直接复用。
    bundle_bytes 用于离线解析本地包（测试/CLI --bundle）。
    """
    cache_path = Path(cache_dir) if cache_dir else None
    ver = str(version or "").strip()
    downloaded = None
    used_cache = False
    if bundle_bytes is None:
        if not ver:
            ver = fetch_remote_version()
        if not bundle_hash:
            manifest_url = CDN_BASE + MANIFEST_NAME.format(version=ver) + "?t=%d" % int(time.time() * 1000)
            manifest = _http_get(manifest_url, timeout=40.0)
            bundle_hash = parse_manifest_hash(manifest).lower()
        cached = _load_cached(cache_path, ver, bundle_hash)
        if cached is not None:
            bundle_bytes = cached
            used_cache = True
        else:
            downloaded = bytes(_http_get(bundle_url(bundle_hash), timeout=180.0, retry=3))
            if not downloaded.startswith(b"UnityFS\x00"):
                raise OfficialPeakError("官方配置包不是有效的 UnityFS 文件")
            bundle_bytes = downloaded
    try:
        texts = extract_text_assets(bundle_bytes, set(TEXT_ASSETS))
    except OfficialPeakError:
        if not used_cache:
            raise
        # 缓存包损坏：删除后重新下载一次
        if cache_path:
            for name in ("official_config.bundle", "official_config.meta"):
                try:
                    (cache_path / name).unlink()
                except OSError:
                    pass
        downloaded = bytes(_http_get(bundle_url(bundle_hash), timeout=180.0, retry=3))
        if not downloaded.startswith(b"UnityFS\x00"):
            raise OfficialPeakError("官方配置包不是有效的 UnityFS 文件")
        texts = extract_text_assets(downloaded, set(TEXT_ASSETS))
    doc = build_official_doc(texts, version=ver, bundle_hash=bundle_hash)
    if downloaded is not None and cache_path is not None and ver and bundle_hash:
        _save_cache(cache_path, ver, bundle_hash, downloaded)
    return doc


# ---------------------------------------------------------------------------
# 新增精灵（monsters / moves / effectIcon / skill_effect）
# ---------------------------------------------------------------------------

SPIRIT_TEXT_ASSETS = ("monsters", "moves", "effectIcon", "skill_effect")


def _read_u16(d: bytes, p: int) -> int:
    if p < 0 or p + 2 > len(d):
        return -1
    return struct.unpack_from("<H", d, p)[0]


def _read_u32_or_neg(d: bytes, p: int) -> int:
    if p < 0 or p + 4 > len(d):
        return -1
    return struct.unpack_from("<I", d, p)[0]


def _read_u32_at(d: bytes, p: int) -> int:
    if p < 0 or p + 4 > len(d):
        raise OfficialPeakError("数据被截断")
    return struct.unpack_from("<I", d, p)[0]


def _utf8_strict(d: bytes, off: int, length: int) -> str | None:
    if off < 0 or length < 0 or off + length > len(d):
        return None
    try:
        return d[off:off + length].decode("utf-8", "strict")
    except UnicodeDecodeError:
        return None


def _printable_text(s: str, allow_newline: bool) -> bool:
    for ch in s:
        c = ord(ch)
        if c >= 32:
            continue
        if allow_newline and ch in ("\r", "\n", "\t"):
            continue
        return False
    return True


def _valid_monster_name(s: str | None) -> bool:
    if not s or len(s) > 40:
        return False
    for ch in s:
        if ord(ch) < 32 or ch in "{}[]":
            return False
    return True


def _contains_cjk(s: str) -> bool:
    return any(0x4E00 <= ord(ch) <= 0x9FFF for ch in s)


def _find_soul_text(d: bytes, pet_id: int) -> str:
    if not d:
        return ""
    needle = struct.pack("<I", pet_id & 0xFFFFFFFF)
    p = d.find(needle)
    while p >= 0:
        n = len(d)
        if p + 10 <= n and d[p + 4:p + 10] == b"\x00" * 6 and p + 12 <= n:
            ln = _read_u16(d, p + 10)
            if 2 <= ln <= 2000 and p + 12 + ln <= n:
                s = _utf8_strict(d, p + 12, ln)
                if s is not None and _printable_text(s, True) and _contains_cjk(s):
                    return s
        p = d.find(needle, p + 1)
    return ""


def _find_effect_template(d: bytes, eid: int) -> str | None:
    if not d:
        return None
    best = None
    best_score = -1
    needle = struct.pack("<I", eid & 0xFFFFFFFF)
    p = d.find(needle)
    n = len(d)
    while p >= 0:
        try:
            if p + 8 <= n:
                l1 = _read_u16(d, p + 4)
                if 0 <= l1 <= 1000 and p + 6 + l1 + 2 <= n:
                    t1 = _utf8_strict(d, p + 6, l1) if l1 > 0 else ""
                    q = p + 6 + l1
                    l2 = _read_u16(d, q)
                    if 0 <= l2 <= 1000 and q + 2 + l2 <= n:
                        t2 = _utf8_strict(d, q + 2, l2) if l2 > 0 else ""
                        if (t1 is not None and t2 is not None
                                and _printable_text(t1, True) and _printable_text(t2, True)):
                            tpl = (t2 if t2 else t1).replace("\ufeff", "").strip()
                            if tpl:
                                score = (100000 if "{" in tpl else 0) + len(tpl)
                                if score > best_score:
                                    best_score = score
                                    best = tpl
        except Exception:
            pass
        p = d.find(needle, p + 1)
    return best


def _scan_recommendations(d: bytes, known: set[int], min_id: int, max_id: int) -> dict[int, list[int]]:
    """独立于完整精灵档案，直接读取 monsters 技能槽里的「图鉴推荐」4 技能（按推荐顺序）。

    新精灵的推荐标记就在每个技能槽后 8 字节（0/1 + 1..4），不依赖后续种族值/类型区布局；
    因此即使完整档案解析因新结构失败，也能稳定拿到官方图鉴携带的 4 个推荐技能。
    """
    out: dict[int, list[int]] = {}
    if not d:
        return out
    n = len(d)
    needle = b"\x01\x00\x01\x01"
    q = d.find(needle)
    while q >= 0:
        if q < 12 or any(d[q - 12:q]):
            q = d.find(needle, q + 1)
            continue
        ne = q - 12
        name_start = -1
        for ln in range(2, 81):
            s = ne - ln
            if s - 2 < 0:
                continue
            if _read_u16(d, s - 2) != ln:
                continue
            t = _utf8_strict(d, s, ln)
            if t is None or not _valid_monster_name(t):
                continue
            name_start = s
            break
        if name_start < 0 or ne + 52 > n:
            q = d.find(needle, q + 1)
            continue
        spirit_id = _read_u32_or_neg(d, ne + 48)
        if spirit_id < min_id or spirit_id > max_id or spirit_id in known or spirit_id in out:
            q = d.find(needle, q + 1)
            continue
        recs: list[tuple[int, int, int, int]] = []
        p = ne + 59
        for _ in range(64):
            if p + 16 > n:
                break
            sid = _read_u32_or_neg(d, p)
            lv = _read_u32_or_neg(d, p + 4)
            if not (1000 <= sid < 50000 and 1 <= lv <= 100):
                break
            if _read_u32_or_neg(d, p + 8) == 1:
                order = _read_u32_or_neg(d, p + 12)
                if order > 0:
                    recs.append((order, -lv, -sid, int(sid)))
            p += 16
        if recs:
            recs.sort()
            ids: list[int] = []
            for _o, _nlv, _nsid, sid in recs:
                if sid not in ids:
                    ids.append(sid)
            if ids:
                out[int(spirit_id)] = ids
        q = d.find(needle, q + 1)
    return out


def _scan_monsters(d: bytes, known: set[int], min_id: int, max_id: int) -> tuple[list[dict], int]:
    out: list[dict] = []
    seen: set[int] = set()
    checked = 0
    if not d:
        return out, checked
    n = len(d)
    needle = b"\x01\x00\x01\x01"
    q = d.find(needle)
    while q >= 0:
        if q < 12 or any(d[q - 12:q]):
            q = d.find(needle, q + 1)
            continue
        ne = q - 12
        name_start = -1
        name = None
        for ln in range(2, 81):
            s = ne - ln
            if s - 2 < 0:
                continue
            if _read_u16(d, s - 2) != ln:
                continue
            t = _utf8_strict(d, s, ln)
            if t is None or not _valid_monster_name(t):
                continue
            name_start = s
            name = t
            break
        if name_start < 0 or name is None or ne + 59 > n:
            q = d.find(needle, q + 1)
            continue
        spirit_id = _read_u32_or_neg(d, ne + 48)
        if spirit_id < min_id or spirit_id > max_id:
            q = d.find(needle, q + 1)
            continue
        checked += 1
        if spirit_id in known or spirit_id in seen:
            q = d.find(needle, q + 1)
            continue
        # 每个技能槽 16 字节：技能 id / 学习等级 / 图鉴推荐标记(0/1) / 推荐顺序(1..4)。
        slots: list[tuple[int, int, bool, int]] = []
        p = ne + 59
        for _ in range(64):
            if p + 16 > n:
                break
            sid = _read_u32_or_neg(d, p)
            lv = _read_u32_or_neg(d, p + 4)
            if not (1000 <= sid < 50000 and 1 <= lv <= 100):
                break
            recommended = _read_u32_or_neg(d, p + 8) == 1
            recommend_order = _read_u32_or_neg(d, p + 12)
            slots.append((sid, lv, recommended, recommend_order))
            p += 16
        e = -1
        for j in range(p, min(p + 80, n - 33 + 1)):
            if d[j] != 0x0E:
                continue
            if d[j + 1:j + 7] == b"\x00" * 6:
                e = j
                break
        if e < 0:
            q = d.find(needle, q + 1)
            continue
        try:
            if name_start - 18 < 0 or name_start - 6 < 0:
                raise ValueError("offset")
            m = {
                "id": int(spirit_id),
                "name": name,
                "hp": int(_read_u32_or_neg(d, ne + 44)),
                "atk": d[name_start - 18],
                "def": d[name_start - 6],
                "sp_atk": int(_read_u32_or_neg(d, e + 8)),
                "sp_def": int(_read_u32_or_neg(d, e + 12)),
                "spd": int(_read_u32_or_neg(d, e + 17)),
                "type": int(_read_u32_or_neg(d, e + 29)),
                "fifth_id": int(_read_u32_or_neg(d, ne + 19)),
                "fifth_level": int(_read_u32_or_neg(d, ne + 23)),
                "slots": slots,
            }
            if (m["hp"] < 1 or m["hp"] > 999 or m["atk"] < 1 or m["atk"] > 999
                    or m["def"] < 1 or m["def"] > 999
                    or m["sp_atk"] > 999 or m["sp_def"] > 999 or m["spd"] > 999
                    or m["type"] < 1 or m["type"] > 500):
                raise ValueError("stats")
            seen.add(int(spirit_id))
            out.append(m)
        except Exception:
            pass
        q = d.find(needle, q + 1)
    return out, checked


def _try_parse_skill_at(moves: bytes, effect_bytes: bytes, sid: int, level: int,
                        is_fifth: bool, p: int) -> dict | None:
    try:
        if p < 26 or p + 18 > len(moves):
            return None
        pp = int(_read_u32_at(moves, p + 4))
        must_hit = int(_read_u32_at(moves, p + 12))
        name_len = _read_u16(moves, p + 16)
        if pp < 0 or pp > 99 or must_hit < 0 or must_hit > 1 or name_len < 2 or name_len > 80:
            return None
        name = _utf8_strict(moves, p + 18, name_len)
        if name is None or not name or not _printable_text(name, False):
            return None
        base = p + 18 + name_len
        if base + 13 > len(moves):
            return None
        power = int(_read_u32_at(moves, base))
        if power > 600:
            return None
        priority = int(_read_u32_or_neg(moves, base + 4))
        if priority > 0x7FFFFFFF:
            priority -= 0x100000000
        if priority < -10 or priority > 20:
            return None
        has_effects = moves[base + 8]
        effect_count = int(_read_u32_at(moves, base + 9))
        if has_effects not in (0, 1) or effect_count > 10:
            return None
        cur = base + 13
        effect_ids: list[int] = []
        args: list[int] = []
        if has_effects == 1:
            ec = effect_count
            if cur + ec * 4 > len(moves):
                return None
            for i in range(ec):
                effect_ids.append(int(_read_u32_at(moves, cur + i * 4)))
            cur += ec * 4
            if cur >= len(moves):
                return None
            cur += 1
            if cur + 4 > len(moves):
                return None
            ac = int(_read_u32_at(moves, cur))
            if ac > 40:
                return None
            cur += 4
            if cur + ac * 4 > len(moves):
                return None
            for i in range(ac):
                args.append(int(_read_u32_at(moves, cur + i * 4)))
            cur += ac * 4
        else:
            if effect_count != 0:
                return None
            cur += 1
        if cur + 9 > len(moves):
            return None
        if _read_u32_at(moves, cur) == 0:
            cand = _read_u32_at(moves, cur + 4)
            if 1 <= cand <= 300:
                cur += 4
        if cur + 6 > len(moves):
            return None
        type_id = int(_read_u32_at(moves, cur))
        cur += 4
        if type_id < 1 or type_id > 300:
            return None
        desc_len = _read_u16(moves, cur)
        cur += 2
        if desc_len > 1000 or cur + desc_len > len(moves):
            return None
        desc = _utf8_strict(moves, cur, desc_len) if desc_len > 0 else ""
        if desc is None:
            desc = ""
        accuracy = int(_read_u32_at(moves, p - 22))
        category = int(_read_u32_at(moves, p - 10))
        if accuracy < 0 or accuracy > 100 or category < 1 or category > 4:
            return None
        templates = []
        for eid in effect_ids:
            tpl = _find_effect_template(effect_bytes, eid)
            templates.append(tpl if tpl is not None else "")
        return {
            "id": int(sid),
            "name": name,
            "power": power,
            "pp": pp,
            "priority": priority,
            "accuracy": accuracy,
            "must_hit": bool(must_hit),
            "category": category,
            "type": type_id,
            "desc": desc,
            "learning_level": int(level),
            "is_fifth": bool(is_fifth),
            "effect_ids": effect_ids,
            "args": args,
            "effect_templates": templates,
        }
    except Exception:
        return None


def _parse_skill(moves: bytes, effect_bytes: bytes, sid: int, level: int,
                 is_fifth: bool) -> dict | None:
    needle = struct.pack("<I", sid & 0xFFFFFFFF)
    p = moves.find(needle)
    while p >= 0:
        sk = _try_parse_skill_at(moves, effect_bytes, sid, level, is_fifth, p)
        if sk is not None:
            return sk
        p = moves.find(needle, p + 1)
    return None


def _build_spirit(m: dict, moves: bytes, effect_icon: bytes, skill_effect: bytes) -> dict:
    stats = {
        "hp": m["hp"], "atk": m["atk"], "def": m["def"],
        "sp_atk": m["sp_atk"], "sp_def": m["sp_def"], "spd": m["spd"],
    }
    stats["total"] = sum(stats.values())
    slots = list(m["slots"])
    if m["fifth_id"] > 0 and not any(sid == m["fifth_id"] for sid, _lv, _rec, _order in slots):
        slots.append((m["fifth_id"], m["fifth_level"] if m["fifth_level"] > 0 else 76, False, 0))
    ordered_slots = sorted(slots, key=lambda x: (-x[1], -x[0]))
    skills = []
    skill_names: dict[int, str] = {}
    missing = []
    used: set[int] = set()
    for sid, level, _rec, _order in ordered_slots:
        if sid in used:
            continue
        used.add(sid)
        sk = _parse_skill(moves, skill_effect, sid, level, sid == m["fifth_id"])
        if sk is None:
            missing.append(sid)
            continue
        skills.append(sk)
        skill_names[int(sid)] = str(sk.get("name") or "")
    # 官方图鉴推荐 4 技能：monsters 技能槽自带推荐标记与顺序，仅跟随新精灵档案输出，不覆盖用户手改重点技能。
    recommended_ids: list[int] = []
    recommended_names: list[str] = []
    rec_slots = [s for s in slots if s[2] and s[3] > 0 and int(s[0]) in skill_names]
    rec_slots.sort(key=lambda x: (x[3], -x[1], -x[0]))
    for sid, _level, _rec, _order in rec_slots:
        sid = int(sid)
        if sid in recommended_ids:
            continue
        recommended_ids.append(sid)
        recommended_names.append(skill_names[sid])
    spirit = {
        "id": m["id"],
        "name": m["name"],
        "type": m["type"],
        "stats": stats,
        "soul_mark": _find_soul_text(effect_icon, m["id"]),
        "skills": skills,
    }
    if recommended_ids:
        spirit["recommended_skill_ids"] = recommended_ids
        spirit["recommended_skills"] = recommended_names
    if missing:
        spirit["missing_skills"] = missing
    return spirit


def parse_spirit_bundle(bundle: bytes, version: str, bundle_hash: str,
                        known: set[int], min_id: int, max_id: int) -> dict:
    texts = extract_text_assets(bundle, set(SPIRIT_TEXT_ASSETS))
    monsters = texts["monsters"]
    moves = texts["moves"]
    effect_icon = texts["effectIcon"]
    skill_effect = texts["skill_effect"]
    candidates, total = _scan_monsters(monsters, known, min_id, max_id)
    spirits = []
    for m in candidates:
        try:
            spirits.append(_build_spirit(m, moves, effect_icon, skill_effect))
        except Exception:
            pass
    rec_map = _scan_recommendations(monsters, known, min_id, max_id)
    recommendations = [{"id": pid, "skill_ids": ids} for pid, ids in rec_map.items()]
    source = "官方 Unity CDN ConfigPackage %s" % version
    if bundle_hash:
        source += "（%s）" % bundle_hash[:12]
    return {
        "ok": True,
        "generated_at": datetime.now(TZ_CN).strftime("%Y-%m-%d"),
        "fetched_at": datetime.now(TZ_CN).isoformat(timespec="seconds"),
        "source": source,
        "source_version": version,
        "source_hash": bundle_hash,
        "total": total,
        "candidates": len(candidates),
        "spirits": spirits,
        "recommendations": recommendations,
    }


def fetch_official_spirits(known_ids=None, min_id: int = SPIRIT_ID_MIN, max_id: int = SPIRIT_ID_MAX,
                           cache_dir: str | Path | None = None, version: str | None = None,
                           bundle_bytes: bytes | None = None, bundle_hash: str = "") -> dict:
    """从官方 Unity CDN 解析缺失的新增精灵，输出结构给手机端/预览页更新精灵数据。"""
    known: set[int] = set()
    for x in known_ids or []:
        try:
            v = int(x)
        except (TypeError, ValueError):
            continue
        if v > 0:
            known.add(v)
    cache_path = Path(cache_dir) if cache_dir else None
    ver = str(version or "").strip()
    downloaded = None
    used_cache = False
    if bundle_bytes is None:
        if not ver:
            ver = fetch_remote_version()
        if not bundle_hash:
            manifest_url = CDN_BASE + MANIFEST_NAME.format(version=ver) + "?t=%d" % int(time.time() * 1000)
            manifest = _http_get(manifest_url, timeout=40.0)
            bundle_hash = parse_manifest_hash(manifest).lower()
        cached = _load_cached(cache_path, ver, bundle_hash)
        if cached is not None:
            bundle_bytes = cached
            used_cache = True
        else:
            downloaded = bytes(_http_get(bundle_url(bundle_hash), timeout=180.0, retry=3))
            if not downloaded.startswith(b"UnityFS\x00"):
                raise OfficialPeakError("官方配置包不是有效的 UnityFS 文件")
            bundle_bytes = downloaded
    try:
        doc = parse_spirit_bundle(bundle_bytes, ver, bundle_hash, known, min_id, max_id)
    except Exception:
        if not used_cache or bundle_bytes is None:
            raise
        if cache_path:
            for name in ("official_config.bundle", "official_config.meta"):
                try:
                    (cache_path / name).unlink()
                except OSError:
                    pass
        downloaded = bytes(_http_get(bundle_url(bundle_hash), timeout=180.0, retry=3))
        if not downloaded.startswith(b"UnityFS\x00"):
            raise OfficialPeakError("官方配置包不是有效的 UnityFS 文件")
        doc = parse_spirit_bundle(downloaded, ver, bundle_hash, known, min_id, max_id)
    if downloaded is not None and cache_path is not None and ver and bundle_hash:
        _save_cache(cache_path, ver, bundle_hash, downloaded)
    return doc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="从官方 Unity CDN 解析当前巅峰池")
    ap.add_argument("--bundle", default="", help="直接解析本地 ConfigPackage.bundle（不联网）")
    ap.add_argument("--cache", default="", help="配置包缓存目录")
    ap.add_argument("--json", action="store_true", help="输出 official_pool 兼容 JSON")
    ap.add_argument("--out", default="", help="写入 JSON 文件")
    args = ap.parse_args(argv)

    cache = args.cache or None
    try:
        if args.bundle:
            raw = Path(args.bundle).read_bytes()
            doc = fetch_official_peak(cache_dir=cache, version="local", bundle_bytes=raw)
        else:
            doc = fetch_official_peak(cache_dir=cache)
    except OfficialPeakError as exc:
        print("error:", exc, file=sys.stderr)
        return 1
    text = json.dumps(doc, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
        print("written ->", args.out)
    if args.json:
        print(text)
    else:
        print("source:", doc.get("source"))
        print("period:", doc["period"]["start"], "→", doc["period"]["end"])
        for k in ("ban", "limit", "semi_limit", "expert"):
            p = doc["pools"][k]
            print("  %-10s count=%s pets=%d" % (k, p["count"], len(p["ids"])))
        for k in COST_ORDER:
            print("  cost %-8s pets=%d" % (k, len(doc["cost_pools"][k]["ids"])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())