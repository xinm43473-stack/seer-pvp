#!/usr/bin/env python3
"""维护 index.html 里的 ?v= 缓存开关。

所有 <script src="assets/...?v=xxxx"> 共用同一个版本串。改过 assets/js/*.js、
assets/css/app.css 或 assets/data/*.js 之后不推进它，真机 WebView 会继续命中旧缓存，
表现为「改了代码但界面没变」。

用法::

    python tools/cache_ver.py --check   # 只体检：版本串是否唯一、是否覆盖全部资源引用
    python tools/cache_ver.py --bump    # 推进一位（1215h -> 1215i），并回写 index.html

约定：版本串形如 ``1215h``，前段是日期（月日），后段是小写字母序号；序号段允许大写
输入，比对/进位时统一规范化为小写。只改 index.html，不碰任何业务代码。

库接口（供 build_data.py 等调用，不抛 SystemExit）：
  - ``try_bump(index=INDEX, today=None) -> (ok, message)``
  - ``bump_index(index=INDEX, today=None) -> (old, new) | None``（内部失败抛 ValueError/OSError）
CLI 的 ``--bump`` 保持对用户抛 SystemExit 的既有行为。
"""
from __future__ import annotations

import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

INDEX = Path(__file__).resolve().parent.parent / "index.html"
VER_RE = re.compile(r"\?v=([0-9A-Za-z]+)")
SPLIT_RE = re.compile(r"^(?P<date>\d+)(?P<seq>[a-zA-Z]+)?$")
LOCK_TIMEOUT = 5.0          # 等排他锁的秒数
LOCK_STALE_AFTER = 30.0     # 锁文件存活超过该秒数视为残留，可被抢占


def today_str() -> str:
    """本地时间月日（%m%d），抽成函数便于注入固定值做隔离单测。"""
    return datetime.now().strftime("%m%d")


def letters_to_int(seq: str) -> int:
    value = 0
    for ch in seq:
        value = value * 26 + (ord(ch) - 96)
    return value


def int_to_letters(value: int) -> str:
    out = ""
    while value > 0:
        value, rem = divmod(value - 1, 26)
        out = chr(97 + rem) + out
    return out


def bump(ver: str, today: str | None = None) -> str:
    """推进一位版本串。序号段大写规范化为小写；跨日时日期段重置为今天、序号回到 a。

    形状不认识时抛 ``ValueError``（不再抛 SystemExit，便于库调用方兜底）。
    """
    m = SPLIT_RE.match(ver)
    if not m:
        raise ValueError(f"版本串形状不认识：{ver}（期望 1215h 这种 日期+字母）")
    date = m.group("date")
    seq = (m.group("seq") or "").lower()
    today = today or today_str()
    if date != today:
        # 跨日：旧日期段直接作废，重置为「今天 + a」，避免串上残留昨天的月日
        return today + "a"
    return date + int_to_letters(letters_to_int(seq) + 1)


class _FileLock:
    """跨进程排他锁：O_CREAT|O_EXCL 自旋等待；纯 Python，无第三方依赖。

    锁文件紧邻被改文件，崩溃残留后超过 ``LOCK_STALE_AFTER`` 秒可被后来者抢占。
    """

    def __init__(self, index: Path, timeout: float = LOCK_TIMEOUT):
        self.lock = index.parent / (index.name + ".cache_ver.lock")
        self.timeout = timeout
        self._acquired = False

    def __enter__(self) -> "_FileLock":
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                fd = os.open(str(self.lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode("utf-8"))
                os.close(fd)
                self._acquired = True
                return self
            except FileExistsError:
                # 锁文件可能是上一进程崩溃留下的残留：超龄则先删再抢
                try:
                    age = time.monotonic() - self.lock.stat().st_mtime
                except OSError:
                    age = 0.0
                if age > LOCK_STALE_AFTER:
                    try:
                        self.lock.unlink()
                    except OSError:
                        pass
                    continue
                if time.monotonic() >= deadline:
                    raise OSError(f"等待缓存串文件锁超时：{self.lock}")
                time.sleep(0.05)

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._acquired:
            try:
                self.lock.unlink()
            except OSError:
                pass
            self._acquired = False


def bump_index(index: Path = INDEX, today: str | None = None) -> tuple[str, str] | None:
    """推进一次 index.html 的版本串并回写，返回 (旧, 新)；没有版本串时返回 None。

    build_data.py 每次重建资料后都会调用：数据内容变了但 URL 不变时，浏览器会按
    旧缓存里的 core.js 读取 built_at，页面刷新后仍误判资料落后、反复弹「更新资料」。
    读改写全程持排他锁，两个构建并行不会重复推进或交错截断写回。
    """
    with _FileLock(index):
        text = index.read_text(encoding="utf-8")
        found = VER_RE.findall(text)
        if not found:
            return None
        uniq = sorted(set(found))
        if len(uniq) > 1:
            raise ValueError("版本串不一致：" + ", ".join(uniq))
        current = uniq[0]
        new = bump(current, today)
        text = text.replace(f"?v={current}", f"?v={new}")
        index.write_text(text, encoding="utf-8", newline="")
    return current, new


def try_bump(index: Path = INDEX, today: str | None = None) -> tuple[bool, str]:
    """不抛 SystemExit 的 bump 接口：返回 (是否成功, 消息)。

    供 build_data.py 兜底调用：缓存串异常只告警，不让数据生成进程非零退出。
    """
    try:
        bumped = bump_index(index, today)
    except (ValueError, OSError) as exc:
        return False, str(exc)
    if bumped is None:
        return False, "index.html 里没有任何 ?v= 版本串"
    return True, f"{bumped[0]} -> {bumped[1]}（index.html 已更新）"


def main() -> int:
    args = set(sys.argv[1:])
    if not args & {"--check", "--bump"}:
        print(__doc__.strip())
        return 2
    text = INDEX.read_text(encoding="utf-8")
    found = VER_RE.findall(text)
    if not found:
        print("index.html 里没有任何 ?v= 版本串")
        return 1
    uniq = sorted(set(found))
    if len(uniq) > 1:
        print("版本串不一致：" + ", ".join(uniq))
        for m in re.finditer(r'(?:src|href)="([^"]*\?v=[^"]*)"', text):
            print("  " + m.group(1))
        return 1
    current = uniq[0]
    bare = re.findall(r'(?:src|href)="assets/[^"?]*"', text)
    print(f"当前版本串 {current}，共 {len(found)} 处引用")
    if bare:
        print("以下本地资源没有 ?v=（APK 内 LocalServer 发 no-store，只在预览里可能吃缓存）：")
        for item in bare:
            print("  " + item)
    if "--check" in args:
        return 0
    if "--bump" in args:
        try:
            old, new = bump_index()
        except (ValueError, OSError) as exc:
            raise SystemExit(str(exc))
        print(f"已推进：{old} -> {new}（index.html 已更新）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
