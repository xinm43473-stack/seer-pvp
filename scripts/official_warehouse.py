# -*- coding: utf-8 -*-
"""官方账号精灵仓库读取（仅用 Python 标准库，按 Unity 服协议查询 45873 仓库列表与 43706 背包精灵）。"""
from __future__ import annotations

import functools
import hashlib
import json
import socket
import struct
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from site_config import LOGIN_PAGE_URL, LOGIN_SERVER_URL

CMD_COMMEND_ONLINE = 105
CMD_RANGE_ONLINE = 106
CMD_LOGIN_IN = 1001
CMD_PET_LIST = 45873
CMD_PET_BAG = 43706
PAGE_SIZE = 800
MAX_PAGES = 20
# 登录包尾部固定的 Android/Unity 设备信息（与服务端握手需要的协议常量）。
_DEVICE_BLOB = bytes.fromhex(
    "74616F6D65650000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000B38000000015043000000000000000000000000000000002710000000010000000100000002756E6974795F6170705F74616F6D656500000000000000000000000000000000636F6D2E74616F6D65652E736565722E6D6F62696C65000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000004E6974726F414E3531352D35352841636572290000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000"
)


def _md5_hex(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def _http_get(url: str, timeout: float = 15.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Linux; Android 12) SeerMobile"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_session(account: str, password: str) -> tuple[int, bytes]:
    account = str(account or "").strip()
    password = str(password or "")
    if not account:
        raise ValueError("请输入米米号")
    if not password:
        raise ValueError("请输入密码")
    ts = str(int(time.time() * 1000))
    callback = "jQuery19008830978978300397_" + ts
    params = {
        "r": "userIdentity/authenticate",
        "callback": callback,
        "account": account,
        "rememberAcc": "false",
        "passwd": _md5_hex(password),
        "rememberPwd": "true",
        "vericode": "",
        "game": "02",
        "tad": "none",
        "_": ts,
    }
    url = LOGIN_PAGE_URL + "?" + urllib.parse.urlencode(params)
    raw = _http_get(url).decode("utf-8", "replace").strip()
    try:
        left = raw.find("(")
        right = raw.rfind(")")
        if left < 0 or right <= left:
            raise ValueError("登录服务返回格式异常")
        payload = json.loads(raw[left + 1:right])
    except json.JSONDecodeError as exc:
        raise ValueError("登录服务返回格式异常") from exc
    if not isinstance(payload, dict):
        raise ValueError("登录服务返回格式异常")
    if payload.get("result") != 0:
        msg = payload.get("err_desc") or payload.get("err_msg") or payload.get("msg") or payload.get("result")
        raise ValueError("账号登录失败：" + str(msg))
    data = payload.get("data") or {}
    session_hex = str(data.get("session") or "")
    try:
        session = bytes.fromhex(session_hex)
    except ValueError as exc:
        raise ValueError("登录返回的会话凭据无效") from exc
    if len(session) != 16:
        raise ValueError("登录返回的会话凭据长度无效")
    uid_raw = data.get("uid") or account
    try:
        uid = int(uid_raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("米米号格式无效") from exc
    return uid, session


def _fetch_login_servers() -> list[tuple[str, int]]:
    raw = _http_get(LOGIN_SERVER_URL, timeout=10.0).decode("utf-8", "replace")
    out = []
    for part in raw.strip().split("|"):
        part = part.strip()
        if not part or ":" not in part:
            continue
        host, port_s = part.rsplit(":", 1)
        try:
            out.append((host.strip(), int(port_s)))
        except ValueError:
            continue
    if not out:
        raise RuntimeError("获取官方登录服务器地址失败")
    return out


def _crc8(data: bytes) -> int:
    val = 0
    for b in data:
        val ^= b & 0xFF
    return val


def _next_result(last: int, cmd: int, body: bytes) -> int:
    return last - int(last / 3) + 113 + len(body) % 17 + cmd % 23 + _crc8(body) + 7


class _Connection:
    def __init__(self, host: str, port: int, timeout: float = 20.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        self.result = 0

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass

    def _recv_exact(self, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("官方服务器断开连接")
            buf.extend(chunk)
        return bytes(buf)

    def recv_packet(self) -> tuple[int, int, int, bytes]:
        length_raw = self._recv_exact(4)
        length = struct.unpack(">I", length_raw)[0]
        if length < 17 or length > 16 * 1024 * 1024:
            raise ConnectionError("官方服务器返回的封包长度异常")
        rest = self._recv_exact(length - 4)
        _version, cmd, uid, result = struct.unpack(">BIII", rest[:13])
        if result >= 0x80000000:
            result -= 0x100000000
        return cmd, uid, result, rest[13:]

    def send_packet(self, cmd: int, uid: int, body: bytes, use_result: bool = False) -> None:
        if use_result and cmd > 1000:
            self.result = _next_result(self.result, cmd, body)
            result = self.result
        else:
            result = 0
        head = struct.pack(">1sIII", b"1", cmd, uid, result & 0xFFFFFFFF)
        packet = head + body
        self.sock.sendall(struct.pack(">I", len(packet) + 4) + packet)

    def request(self, cmd: int, uid: int, body: bytes, use_result: bool = False,
                match_cmd: int | None = None, timeout: float = 20.0) -> tuple[int, int, bytes]:
        self.send_packet(cmd, uid, body, use_result=use_result)
        deadline = time.time() + timeout
        want = cmd if match_cmd is None else match_cmd
        while time.time() < deadline:
            got_cmd, got_uid, result, resp_body = self.recv_packet()
            if got_cmd == want:
                if use_result and got_cmd == CMD_LOGIN_IN:
                    self.result = result
                return result, got_uid, resp_body
        raise TimeoutError("等待官方服务器响应超时")


def _parse_server_list(body: bytes) -> list[dict]:
    if len(body) < 20:
        raise RuntimeError("官方登录服务器返回的区服列表为空")
    _max_online_id, _vip, _online_time, _net, cnt = struct.unpack_from(">5I", body, 0)
    servers = []
    off = 20
    for _ in range(cnt):
        if off + 30 > len(body):
            break
        online_id, user_cnt = struct.unpack_from(">II", body, off)
        ip_raw = body[off + 8:off + 24]
        port, _friends = struct.unpack_from(">HI", body, off + 24)
        off += 30
        ip = ip_raw.split(b"\0", 1)[0].decode("utf-8", "ignore").strip()
        if online_id > 0 and ip and port > 0:
            servers.append({"online_id": online_id, "ip": ip, "port": port, "user_cnt": user_cnt})
    return servers


def _parse_pets_page(body: bytes) -> list[tuple[int, int, int]]:
    """返回 [(精灵图鉴ID, 唯一ID, 等级), ...]。"""
    if len(body) < 4:
        raise RuntimeError("官方宠物列表封包为空")
    count = struct.unpack_from(">I", body, 0)[0]
    total_len = len(body)
    if count > 2000 or total_len > 4 + count * 52:
        raise RuntimeError("官方宠物列表封包结构异常")

    def plausible(pos: int) -> bool:
        if pos + 8 > total_len:
            return False
        sp, uid = struct.unpack_from(">II", body, pos)
        return 1 <= sp <= 10000 and uid >= 1000000

    @functools.lru_cache(maxsize=None)
    def solve(pos: int, remain: int):
        if remain == 0:
            return () if pos == total_len else None
        if pos + 28 > total_len or not plausible(pos):
            return None
        for rec_len in (52, 28):
            if pos + rec_len > total_len:
                continue
            tail = solve(pos + rec_len, remain - 1)
            if tail is not None:
                return ((rec_len, pos),) + tail
        return None

    layout = solve(4, count)
    if layout is None:
        raise RuntimeError("官方宠物列表记录解析失败")
    pets = []
    for rec_len, pos in layout:
        sp, uid, level = struct.unpack_from(">III", body, pos)[0], struct.unpack_from(">I", body, pos + 4)[0], struct.unpack_from(">I", body, pos + 12)[0]
        pets.append((int(sp), int(uid), int(level)))
    return pets


def _connect_game_server(uid: int, session: bytes) -> _Connection:
    login_addrs = _fetch_login_servers()
    last_err: Exception | None = None
    for host, port in login_addrs[:4]:
        login_conn = None
        try:
            login_conn = _Connection(host, port, timeout=20.0)
            body = session + struct.pack(">I", 0)
            result, _uid, resp = login_conn.request(CMD_COMMEND_ONLINE, uid, body, timeout=15.0)
            if result >= 1000:
                raise RuntimeError("官方登录服务器认证失败（错误码 %s）" % result)
            servers = _parse_server_list(resp)
            if not servers:
                raise RuntimeError("官方登录服务器未返回可用区服")
            server = servers[0]
            range_body = struct.pack(">III", server["online_id"], server["online_id"], 0)
            login_conn.send_packet(CMD_RANGE_ONLINE, uid, range_body)
            try:
                login_conn.sock.settimeout(2.0)
                login_conn.recv_packet()
            except (OSError, ConnectionError):
                pass
            login_conn.close()
            login_conn = None

            game = _Connection(server["ip"], server["port"], timeout=20.0)
            time.sleep(0.2)
            login_body = session + _DEVICE_BLOB
            try:
                result, _uid2, resp2 = game.request(
                    CMD_LOGIN_IN, uid, login_body, use_result=True, timeout=20.0
                )
            except Exception:
                game.close()
                raise
            if result >= 1000 or not resp2:
                game.close()
                raise RuntimeError("进入官方游戏服务器失败（错误码 %s）" % result)
            return game
        except Exception as exc:
            last_err = exc
            if login_conn is not None:
                login_conn.close()
            continue
    if isinstance(last_err, RuntimeError):
        raise last_err
    raise RuntimeError("连接官方服务器失败：" + (str(last_err) or type(last_err).__name__))


def _parse_bag_pets(body: bytes) -> list[tuple[int, int, int]]:
    """解析 43706 精灵背包详情封包（含出战与待命精灵），返回 (物种ID, 0, 等级)。"""
    if not body:
        raise RuntimeError("官方精灵背包封包为空")
    if len(body) <= 8 and not any(body):
        return []
    pets: list[tuple[int, int, int]] = []
    total_len = len(body)
    for i in range(0, total_len - 48):
        sp = struct.unpack_from(">I", body, i)[0]
        if not 1 <= sp <= 10000:
            continue
        # 记录头固定为：物种ID + 5 个空字段 + 性格 + 天赋 + 0 + 等级 + 体力/攻击。
        if any(struct.unpack_from(">I", body, i + off)[0] != 0 for off in (4, 8, 12, 16, 20)):
            continue
        nature, talent, zero, level, stat0, stat1 = struct.unpack_from(">IIIIII", body, i + 24)
        if nature > 255 or talent > 31 or zero != 0 or not 1 <= level <= 100:
            continue
        if not (1 <= stat0 <= 10000000 and 1 <= stat1 <= 10000000):
            continue
        pets.append((sp, 0, level))
    if not pets:
        raise RuntimeError("官方精灵背包记录解析失败")
    return pets


def fetch_warehouse(account: str, password: str) -> dict:
    uid, session = fetch_session(account, password)
    game = _connect_game_server(uid, session)
    try:
        all_pets: list[tuple[int, int, int]] = []
        start = 0
        for _page in range(MAX_PAGES):
            end = start + PAGE_SIZE - 1
            body = struct.pack(">II", start, end)
            try:
                result, _u, resp = game.request(
                    CMD_PET_LIST, uid, body, use_result=True, timeout=20.0
                )
            except (ConnectionError, OSError) as exc:
                raise RuntimeError("读取精灵仓库时官方服务器断开连接，请稍后重试") from exc
            if result >= 1000:
                raise RuntimeError("读取精灵仓库失败（错误码 %s）" % result)
            page_pets = _parse_pets_page(resp)
            all_pets.extend(page_pets)
            if len(page_pets) < PAGE_SIZE:
                break
            start += PAGE_SIZE
        else:
            raise RuntimeError("精灵仓库数据过多，未能完整读取")
        try:
            bag_result, _u2, bag_resp = game.request(
                CMD_PET_BAG, uid, b"", use_result=True, timeout=20.0
            )
        except (ConnectionError, OSError) as exc:
            raise RuntimeError("读取精灵背包时官方服务器断开连接，请稍后重试") from exc
        if bag_result >= 1000:
            raise RuntimeError("读取精灵背包失败（错误码 %s）" % bag_result)
        all_pets.extend(_parse_bag_pets(bag_resp))
        counts: dict[str, int] = {}
        for sp, _pet_uid, _level in all_pets:
            key = str(sp)
            counts[key] = counts.get(key, 0) + 1
        species = sorted(int(k) for k in counts.keys())
        pets = [{"id": sp, "uid": pet_uid, "level": level} for sp, pet_uid, level in all_pets]
        return {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "account": str(uid),
            "source": "官方服务器仓库（含背包）",
            "total": len(all_pets),
            "unique_count": len(species),
            "ids": species,
            "counts": counts,
            "pets": pets,
        }
    finally:
        game.close()


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 3:
        raise SystemExit("usage: official_warehouse.py <account> <password>")
    doc = fetch_warehouse(sys.argv[1], sys.argv[2])
    summary = {k: v for k, v in doc.items() if k not in ("ids", "counts", "pets")}
    summary["sample_ids"] = doc["ids"][:10]
    print(json.dumps(summary, ensure_ascii=False, indent=2))

