#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查上次更新时间；如果最近一个周五还没更新，就抓取并重建页面。

判定口径：
  - “该更新”的时间点 = 最近一个已经过去的周五 10:00（官网池更新时间）。
  - “上次更新”优先读 `official_pool.json#fetched_at`，其次读
    `peak_status.json#source_fetched_at / generated_at`，再退回文件 mtime。
  - 上次更新 >= 最近周五 10:00 → 跳过；否则补更新。
  这样周五电脑没开、任务延后到周六/下周运行时，会自动补上上次漏掉的周五；
  同一周内重复运行也不会重复抓取。

流程：
  1. fetch_peak_pools.py   抓 peak_pool / peak_expert_pool / peak_cost_pool
  2. build_peak_status.py  整形成 seerdata/catalog/peak_status.json
  3. rebuild_view.py       同步 DATA.peak 并重建单文件页面

用法：
  python scripts/weekly_peak_update.py              # 按上次更新时间判断，缺就补
  python scripts/weekly_peak_update.py --check      # 只打印判定，不抓取
  python scripts/weekly_peak_update.py --force      # 忽略判定，立即更新
  python scripts/weekly_peak_update.py --no-rebuild # 只更新 JSON，不重建页面

程序内入口：
  页面左下角「巅峰池 12-11 ↻」按钮 → POST /api/peak-refresh → 本脚本 --force。
  不再注册 Windows 任务计划。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, time as dtime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
LOG_DIR = ROOT / "dist" / "logs"
LOG = LOG_DIR / "peak-weekly.log"
OFFICIAL = ROOT / "seerdata" / "catalog" / "official_pool.json"
STATUS = ROOT / "seerdata" / "catalog" / "peak_status.json"
# 页面运行期统一读 seerdata/state/peak_status.json（电脑端网页/桌面壳/手机端同一份），
# 每次巅峰池重建后把 catalog 里的最新快照同步过去，不再让 state 里留旧快照。
STATE_STATUS = ROOT / "seerdata" / "state" / "peak_status.json"
SCHEDULE_WEEKDAY = 4          # 周五
SCHEDULE_TIME = dtime(10, 0)  # 官网池 10:00 更新


def log(text: str) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    line = "[%s] %s" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), text)
    print(line)
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def parse_time(value, tzinfo) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tzinfo)
    return dt


def sync_state_status() -> bool:
    """把 catalog/peak_status.json 同步到 state/peak_status.json（页面运行期统一读这份）。"""
    try:
        text = STATUS.read_text(encoding="utf-8")
        STATE_STATUS.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_STATUS.with_name(STATE_STATUS.name + ".tmp")
        try:
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, STATE_STATUS)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
        log("sync: seerdata/state/peak_status.json")
        return True
    except OSError as exc:
        log("warn: 同步 state/peak_status.json 失败：%s" % exc)
        return False


def last_update_time(now: datetime) -> tuple[datetime | None, str]:
    official = read_json(OFFICIAL)
    status = read_json(STATUS)
    for value, label in (
        (official.get("fetched_at"), "official_pool.json#fetched_at"),
        (status.get("source_fetched_at"), "peak_status.json#source_fetched_at"),
        (status.get("generated_at"), "peak_status.json#generated_at"),
    ):
        dt = parse_time(value, now.tzinfo)
        if dt:
            return dt, label
    if OFFICIAL.exists():
        return datetime.fromtimestamp(OFFICIAL.stat().st_mtime, now.tzinfo), "official_pool.json mtime"
    return None, "missing"


def last_due_time(now: datetime) -> datetime:
    """最近一个已经过去的周五 10:00。"""
    day = now.date()
    offset = (day.weekday() - SCHEDULE_WEEKDAY) % 7
    candidate = datetime.combine(day - timedelta(days=offset), SCHEDULE_TIME, tzinfo=now.tzinfo)
    if candidate > now:
        candidate -= timedelta(days=7)
    return candidate


def fmt(dt: datetime | None) -> str:
    return dt.strftime("%Y-%m-%d %H:%M") if dt else "—"


def run(script: str, *args: str) -> int:
    cmd = [sys.executable, str(SCRIPTS / script), *args]
    log("run: " + " ".join(cmd))
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    proc = subprocess.run(cmd, cwd=str(ROOT), env=env, capture_output=True)
    out = (proc.stdout or b"").decode("utf-8", "replace").strip()
    err = (proc.stderr or b"").decode("utf-8", "replace").strip()
    if out:
        for line in out.splitlines():
            log("  " + line)
    if err:
        for line in err.splitlines():
            log("  ! " + line)
    if proc.returncode:
        log("%s failed (exit %d)" % (script, proc.returncode))
    return proc.returncode


def main() -> int:
    ap = argparse.ArgumentParser(description="检查上次更新；漏了周五才更新巅峰池并重建页面")
    ap.add_argument("--force", action="store_true", help="忽略上次更新时间，立即执行")
    ap.add_argument("--check", action="store_true", help="只打印判定结果，不执行更新")
    ap.add_argument("--no-rebuild", action="store_true", help="只更新 JSON，不重建页面")
    args = ap.parse_args()

    now = datetime.now().astimezone()
    due = last_due_time(now)
    last, last_from = last_update_time(now)
    log("last update: %s (%s)" % (fmt(last), last_from))
    log("last friday due: %s" % fmt(due))

    if not args.force and last is not None and last >= due:
        log("skip: 最近一个周五已更新过（%s >= %s）" % (fmt(last), fmt(due)))
        return 0
    if last is None:
        log("update: 找不到上次更新时间，按缺失处理")
    elif not args.force:
        log("update: 最近一个周五未更新（%s < %s）" % (fmt(last), fmt(due)))

    if args.check:
        return 0

    log("start weekly peak update")
    started = time.time()
    if run("fetch_peak_pools.py") != 0:
        log("abort: fetch_peak_pools.py 失败")
        return 1
    if run("build_peak_status.py") != 0:
        log("abort: build_peak_status.py 失败")
        return 1
    sync_state_status()
    if args.no_rebuild:
        log("done (JSON only) in %.1fs" % (time.time() - started))
        return 0
    if run("rebuild_view.py") != 0:
        log("abort: rebuild_view.py 失败（JSON 已更新，页面未重建）")
        return 1
    log("done in %.1fs" % (time.time() - started))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
