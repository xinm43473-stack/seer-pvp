# -*- coding: utf-8 -*-
"""跨端后端契约对拍测试（只在临时目录与临时进程/端口运行，不碰真实数据与 8765 服务）。

覆盖：
1. edits 存储契约三端对拍：edits_store.py、desktop/exe/launcher.py、手机 LocalServer.java。
   - 同一 fixture 初始目录 + 同一串写请求（数组/字典形式、null 与空 skills 墓碑、非法字段、
     system_keys、非数字 id、replace=True 部分快照），断言读回结果、落盘文件树完全一致；
     白名单外陌生字段目录与 system_keys 在 replace=True 下不被误删。
2. Python /api/peak-refresh json_only 轻量模式：返回 ok:true + pools，不调用桌面 HTML 重建；
   锁占用时返回 409；FEATURES 带 peak-refresh-json。safe_system_name 与 Java safeName 边界一致。
3. 官方解析对拍：同一个真实官方 ConfigPackage bundle（本地缓存或 --bundle 指定）喂给
   official_peak.py 与 OfficialPeak.java（反射调用私有 parseBundle / parseSpiritBundle），
   断言 pools / cost_pools / period / 精灵与技能字段完全一致。

用法：python scripts/test_cross_end_contract.py [--bundle PATH]
"""
from __future__ import annotations

import argparse
import copy
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
WORKSPACE = ROOT                       # 单工程目录：仓库根即工作区
APK = ROOT
JAVA_SRC = ROOT / "android" / "src" / "com" / "seerpeak" / "mobile"


def _find_first(base: Path, pattern: str) -> Path | None:
    """在 base 下 glob 第一项；找不到返回 None（调用方按缺失报错）。"""
    if not base.is_dir():
        return None
    hits = sorted(base.glob(pattern))
    return hits[0] if hits else None


def _resolve_toolchain() -> tuple[Path, Path, Path, Path]:
    """A51：JDK / json jar / android.jar 路径优先环境变量，缺省在 .buildtools 下自动发现。

    环境变量：SEER_JDK_HOME（JDK 根，含 bin/javac.exe）、SEER_JSON_JAR、SEER_ANDROID_JAR。
    自动发现：.buildtools/jdk/jdk-17*、.buildtools/json-*.jar、.buildtools/sdk/platforms/android-*/android.jar。
    默认行为保持与旧硬编码一致（jdk-17.0.21.1+2 / json-20240303.jar / android-34）。
    """
    bt = WORKSPACE / ".buildtools"
    jdk_home = os.environ.get("SEER_JDK_HOME", "").strip()
    if jdk_home:
        jdk = Path(jdk_home)
    else:
        jdk_dir = _find_first(bt / "jdk", "jdk-17*") or _find_first(bt, "jdk-17*")
        jdk = jdk_dir if jdk_dir else bt / "jdk" / "jdk-17.0.21.1+2"
    javac = jdk / "bin" / "javac.exe"
    java = jdk / "bin" / "java.exe"
    json_jar = Path(os.environ["SEER_JSON_JAR"]) if os.environ.get("SEER_JSON_JAR") else (
        _find_first(bt, "json-*.jar") or bt / "json-20240303.jar")
    android_jar = Path(os.environ["SEER_ANDROID_JAR"]) if os.environ.get("SEER_ANDROID_JAR") else (
        _find_first(bt / "sdk" / "platforms", "android-*/android.jar")
        or bt / "sdk" / "platforms" / "android-34" / "android.jar")
    return javac, java, json_jar, android_jar


JAVAC, JAVA, JSON_JAR, ANDROID_JAR = _resolve_toolchain()
LOCAL_BUNDLE = ROOT / "dist" / "cache" / "official_peak" / "official_config.bundle"
LOCAL_META = ROOT / "dist" / "cache" / "official_peak" / "official_config.meta"
SCHEMA_JSON = ROOT / "seerdata" / "catalog" / "editor_schema.json"

# 契约 B/C 对拍夹具：spirit_updates 合并 base/incoming（预期由 state_merge.merge_spirit_updates 现算）。
MERGE_BASE = {
    "spirits": {
        "1": {"name": "一", "updated_at": "2024-01-01T00:00:00Z"},
        "2": {"name": "二", "updated_at": "2024-01-03T00:00:00Z"},
        "3": {"name": "三"},
        "5": {"name": "五", "updated_at": "2024-01-01T00:00:00Z"},
        "9": {"name": "九", "updated_at": "2024-01-01T00:00:00Z"},
    },
    "knowledge": {
        "element_types": ["水", "火"],
        "term_owners": {"术语A": [1, 2]},
        "extra_map": {"x": 1},
        "keep_null": {"z": 1},
    },
    "meta": {"a": 1, "shared": "base"},
    "top_base": "keep",
    "top_override": "base",
}
MERGE_INCOMING = {
    "spirits": {
        "1": {"name": "一新", "updated_at": "2024-01-02T00:00:00Z"},
        "2": {"name": "二等", "updated_at": "2024-01-03T00:00:00Z"},
        "3": {"name": "三入"},
        "4": {"name": "四入", "updated_at": "2024-01-04T00:00:00Z"},
        "5": None,
    },
    "knowledge": {
        "element_types": ["火", "草"],
        "term_owners": {"术语A": [2, 3]},
        "extra_map": {"y": 2},
        "keep_null": None,
    },
    "meta": {"shared": "in"},
    "top_override": "in",
}
# Java 夹具 manifest / Python 夹具 ENTRY_PATH 使用的非 0 构建号（两端同一值）。
R4_BUILD_ID = 777001

# 契约#3/A4/A6 追加夹具：meta/knowledge 非 dict 不崩；element_types/term_owners 混合类型并集；
# 时间戳矩阵（更新 newer/older 方向与各种 ISO 写法；预期由 state_merge.merge_spirit_updates 现算）。
MERGE2_SPIRITS = {}
MERGE2_CASES = [
    # (label, base updated_at, incoming updated_at)
    ("z", "2024-01-01T00:00:00Z", "2024-01-02T00:00:00Z"),
    ("frac_z", "2024-01-01T00:00:00.123Z", "2024-01-01T00:00:00.456Z"),
    ("offset_colon", "2024-01-01T08:00:00+08:00", "2024-01-01T09:00:00+08:00"),
    ("offset_compact", "2024-01-01T08:00:00+0800", "2024-01-01T09:00:00+0800"),
    ("frac6", "2024-01-01T00:00:00.123456Z", "2024-01-01T00:00:00.456789Z"),
    ("frac4", "2024-01-01T00:00:00.1234Z", "2024-01-01T00:00:00.4567Z"),
    ("space", "2024-01-01 08:00:00+08:00", "2024-01-01 09:00:00+08:00"),
    ("naive", "2024-01-01 08:00:00", "2024-01-01 09:00:00"),
    ("naive_ms", "2024-01-01 08:00:00.123", "2024-01-01 09:00:00.456"),
    ("lower_z", "2024-01-01T00:00:00z", "2024-01-02T00:00:00z"),
    ("date_only", "2024-01-01", "2024-01-02"),
    ("illegal", "not-a-date", "also-bad"),
    ("base_newer", "2024-01-03T00:00:00Z", "2024-01-02T00:00:00Z"),
]
for _i, (_label, _b, _inc) in enumerate(MERGE2_CASES, start=101):
    MERGE2_SPIRITS[str(_i)] = {"name": f"case-{_label}", "updated_at": _b}
MERGE2_BASE = {
    "spirits": MERGE2_SPIRITS,
    "knowledge": {
        "element_types": ["火", 1],
        "term_owners": {"术语A": [1, 2, None]},
        "note": {"keep": "yes"},
    },
    "meta": "x",  # A4：meta 为字符串，非 dict 不崩
}
MERGE2_INCOMING = {
    "spirits": {str(i): {"name": f"inc-{label}", "updated_at": inc}
                for i, (label, _b, inc) in enumerate(MERGE2_CASES, start=101)},
    "knowledge": {
        "element_types": [1, "水", 0, False, ""],
        "term_owners": {"术语A": [2, 0, False]},
    },
    "meta": ["a"],  # A4：meta 为数组，非 dict 不崩
    "knowledge_str": "ignored",
}

# A4/knowledge 非 dict：incoming knowledge/meta 为非 dict，保持 base 对应内容，不崩。
MERGE3_BASE = {
    "spirits": {"201": {"name": "基", "updated_at": "2024-01-01T00:00:00Z"}},
    "knowledge": {"element_types": ["火"]},
    "meta": {"a": 1},
}
MERGE3_INCOMING = {"knowledge": "broken", "meta": ["x"]}


def http_req(port: int, method: str, path: str, body=None, timeout=60.0,
             origin: str | None = None, raw_body: bytes | None = None):
    """返回 (status, doc, acao, raw, headers)。

    acao 为响应头 Access-Control-Allow-Origin（可能为 None）；headers 为归一化后的响应头 dict。
    origin=None 表示不带 Origin 头；origin="" 与 Python/Java 服务端口径一致按「无 Origin」处理。
    raw_body 非 None 时按字节直接发送（用于空体删除类 POST 的 Content-Length 0）。
    """
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        if raw_body is not None:
            raw = raw_body
        else:
            raw = b"" if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "text/plain;charset=UTF-8"} if body is not None or raw_body is not None else {}
        if origin is not None:
            headers["Origin"] = origin
        conn.request(method, path, body=raw, headers=headers)
        resp = conn.getresponse()
        data = resp.read()
        acao = resp.getheader("Access-Control-Allow-Origin")
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        try:
            doc = json.loads(data.decode("utf-8")) if data else {}
        except ValueError:
            doc = {"_raw": data[:200].decode("utf-8", "replace")}
        return resp.status, doc, acao, data[:200].decode("utf-8", "replace"), resp_headers
    finally:
        conn.close()


def http_json(port: int, method: str, path: str, body=None, timeout=60.0, origin: str = ""):
    status, doc, _acao, _raw, _hdrs = http_req(port, method, path, body=body, timeout=timeout, origin=origin or None)
    return status, doc


def seed_fixture(edits_dir: Path, catalog_dir: Path | None) -> None:
    edits = edits_dir
    files = {
        "rating/1001.json": {"id": 1001, "rating": "六星半"},
        "note/1001.json": {"id": 1001, "note": "旧备注"},
        "skills/1002.json": {"id": 1002, "skills": []},
        "note/1003.json": {"id": 1003, "note": None},
        "stat_marks/1004.json": {"id": 1004, "stat_marks": {"attack": True}},
        "system_keys/1005.json": {"id": 1005, "system_keys": ["hidden"]},
        "custom_stranger/1006.json": {"id": 1006, "custom_stranger": "other-end"},
        "rating/manual.json": {"id": -1, "rating": "手工备份"},
    }
    for rel, obj in files.items():
        p = edits / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(obj, ensure_ascii=False) + "\n", encoding="utf-8")
    if catalog_dir is not None:
        catalog_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SCHEMA_JSON, catalog_dir / "editor_schema.json")


OPS = [
    ("op_write_array", {
        "replace": False,
        "edits": [
            {"id": 1001, "note": "新备注", "stat_marks": {"speed": True}, "system_keys": ["hack"], "bogus_field": 1},
            {"key": "007", "id": 7, "rating": "五星"},
            {"id": "../../evil", "note": "路径穿越"},
            {"id": 1002, "skills": [37666]},
            {"id": 1003, "note": None},
            {"id": 1004, "rating": "六星"},
        ],
    }),
    ("op_write_dict", {
        "replace": False,
        "edits": {
            "1005": {"portrait": "新立绘", "system_keys": ["x"]},
            "1006": {"note": "一千零六备注"},
        },
    }),
    ("op_replace_partial", {
        "replace": True,
        "edits": [{"id": 1001, "note": "replace后保留"}],
    }),
]


def snapshot_tree(base: Path) -> dict:
    out = {}
    for p in sorted(base.rglob("*")):
        if p.is_file():
            rel = p.relative_to(base).as_posix()
            out[rel] = json.loads(p.read_text(encoding="utf-8"))
    return out


def edits_to_map(doc: dict) -> dict:
    out = {}
    for row in doc.get("edits") or []:
        key = str(row.get("key") if row.get("key") is not None else row.get("id"))
        out[key] = {k: v for k, v in row.items() if k not in ("key", "id")}
    return out


def test_python_and_launcher_edits(tmp: Path) -> tuple[dict, dict]:
    runner_py = tmp / "py_edits_worker.py"
    runner_py.write_text(
        r'''
import importlib.util, json, os, sys, types
from pathlib import Path

mode, state_dir_s, out_path = sys.argv[1], sys.argv[2], sys.argv[3]
sys.modules["dialogs"] = types.ModuleType("dialogs")
sys.path.insert(0, r"%s")
sys.path.insert(0, r"%s")
os.environ["SEERPEAK_STATE_DIR"] = state_dir_s

if mode == "store":
    import edits_store as mod
    mod.STATE = Path(state_dir_s)
    mod.EDITS = Path(state_dir_s) / "edits"
    mod._FILE_CACHE.clear()
else:
    spec = importlib.util.spec_from_file_location("launcher_under_test", r"%s")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod._STATE_DIR = Path(state_dir_s)
    mod._EDITS_CACHE.clear()

ops = json.loads(Path(sys.argv[4]).read_text(encoding="utf-8"))
steps = []
read_doc = (lambda: mod.read_doc()) if mode == "store" else (lambda: mod.read_edits_doc())
for item in ops:
    kind, body = item["kind"], item["body"]
    wres = None
    if kind != "read":
        if mode == "store":
            wres = mod.write_all(body.get("edits"), bool(body.get("replace")))
        else:
            wres = mod.write_edits_doc(body)
        if mode == "store":
            mod._FILE_CACHE.clear()
        else:
            mod._EDITS_CACHE.clear()
    doc = read_doc()
    steps.append({"kind": kind, "wres": wres, "edits_map": {}})
    rows_map = {}
    for row in doc.get("edits") or []:
        k = str(row["key"])
        rows_map[k] = {fk: fv for fk, fv in row.items() if fk not in ("key", "id")}
    steps[-1]["edits_map"] = rows_map

snap_base = Path(state_dir_s)
tree = {}
for p in sorted(snap_base.rglob("*")):
    if p.is_file():
        tree[p.relative_to(snap_base).as_posix()] = json.loads(p.read_text(encoding="utf-8"))
Path(out_path).write_text(json.dumps({"steps": steps, "tree": tree}, ensure_ascii=False), encoding="utf-8")
''' % (str(HERE), str(HERE), str(ROOT / "desktop" / "exe" / "launcher.py")),
        encoding="utf-8",
    )
    op_file = tmp / "ops.json"
    op_file.write_text(json.dumps([{"kind": k, "body": b} for k, b in OPS], ensure_ascii=False), encoding="utf-8")

    results = {}
    for mode, sub in (("store", "py_state"), ("launcher", "launcher_state")):
        sdir = tmp / sub
        seed_fixture(sdir / "edits", None)
        out_file = tmp / (sub + ".json")
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(runner_py), mode, str(sdir), str(out_file), str(op_file)],
            capture_output=True, text=True, timeout=120,
        )
        if proc.returncode != 0:
            raise AssertionError(f"{mode} worker failed:\n{proc.stdout}\n{proc.stderr}")
        results[mode] = json.loads(out_file.read_text(encoding="utf-8"))
    return results["store"], results["launcher"]


JAVA_RUNNER_SRC = r'''
import com.seerpeak.mobile.AssetSource;
import com.seerpeak.mobile.LocalServer;
import com.seerpeak.mobile.OfficialPeak;
import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

public class CrossContractRunner {
    public static void main(String[] args) throws Exception {
        if (args.length > 0 && args[0].equals("parse")) {
            JSONObject job = new JSONObject(new String(Files.readAllBytes(Paths.get(args[1])), StandardCharsets.UTF_8));
            byte[] bundle = Files.readAllBytes(Paths.get(job.getString("bundle")));
            Method mp = OfficialPeak.class.getDeclaredMethod("parseBundle", byte[].class, String.class, String.class);
            mp.setAccessible(true);
            JSONObject peak = (JSONObject) mp.invoke(null, bundle, job.optString("version", ""), job.optString("hash", ""));
            Method ms = OfficialPeak.class.getDeclaredMethod("parseSpiritBundle", byte[].class, String.class, String.class,
                    Set.class, int.class, int.class);
            ms.setAccessible(true);
            Set<Integer> known = new LinkedHashSet<Integer>();
            JSONArray ka = job.optJSONArray("known");
            if (ka != null) for (int i = 0; i < ka.length(); i++) known.add(ka.getInt(i));
            JSONObject spirits = (JSONObject) ms.invoke(null, bundle, job.optString("version", ""), job.optString("hash", ""),
                    known, job.optInt("min_id", 1), job.optInt("max_id", 999999999));
            outWrite(job.getString("out"), new JSONObject().put("peak", peak).put("spirits", spirits));
            return;
        }
        final File assetsDir = new File(args[1]);
        File root = new File(args[0]);
        Files.write(Paths.get(root.getPath(), ".seeded"), new byte[0]);
        // 预占 8765-8774：LocalServer 扫描该端口段时全部失败，落到 ephemeral 端口，
        // 绝不触碰正在运行的真实 8765 服务。
        List<ServerSocket> occupied = new ArrayList<ServerSocket>();
        for (int p = 8765; p <= 8774; p++) {
            try {
                occupied.add(new ServerSocket(p, 48, InetAddress.getByName("127.0.0.1")));
            } catch (IOException e) {
                // 已被真实桥接占用则跳过
            }
        }
        AssetSource as = new AssetSource() {
            @Override
            public InputStream open(String path) throws java.io.IOException {
                if ("app/assets/data/manifest.json".equals(path)) {
                    return new ByteArrayInputStream(
                            ("{\"build_id\":777001}").getBytes(StandardCharsets.UTF_8));
                }
                return new FileInputStream(new File(assetsDir, path));
            }
        };
        LocalServer server = new LocalServer(as, root);
        int port = server.start();
        System.out.println("PORT=" + port);
        System.out.flush();
        BufferedReader br = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        // 契约测试钩子：lock / unlock 经反射占/放 warehouseBusy，用于触发 409 忙分支；quit 退出。
        java.lang.reflect.Field busyField = LocalServer.class.getDeclaredField("warehouseBusy");
        busyField.setAccessible(true);
        while (true) {
            String cmd = br.readLine();
            if (cmd == null || "quit".equals(cmd)) break;
            if ("lock".equals(cmd)) {
                ((java.util.concurrent.atomic.AtomicBoolean) busyField.get(server)).set(true);
                System.out.println("LOCKED");
            } else if ("unlock".equals(cmd)) {
                ((java.util.concurrent.atomic.AtomicBoolean) busyField.get(server)).set(false);
                System.out.println("UNLOCKED");
            }
            System.out.flush();
        }
        server.stop();
        for (ServerSocket s : occupied) {
            try { s.close(); } catch (IOException ignored) { }
        }
    }

    private static void outWrite(String path, JSONObject doc) throws Exception {
        Files.write(Paths.get(path), doc.toString().getBytes(StandardCharsets.UTF_8));
    }
}
'''


def compile_java_and_run_parity(tmp: Path) -> tuple[int, subprocess.Popen, Path]:
    classes = tmp / "classes"
    classes.mkdir(parents=True, exist_ok=True)
    runner_java = tmp / "CrossContractRunner.java"
    runner_java.write_text(JAVA_RUNNER_SRC, encoding="utf-8")

    java_files = [
        JAVA_SRC / "AssetSource.java",
        JAVA_SRC / "LoopbackPolicy.java",
        JAVA_SRC / "OfficialPeak.java",
        JAVA_SRC / "OfficialWarehouse.java",
        JAVA_SRC / "LocalServer.java",
        runner_java,
    ]
    cp = os.pathsep.join([str(JSON_JAR), str(ANDROID_JAR)])
    cmd = [str(JAVAC), "-encoding", "UTF-8", "-cp", cp, "-d", str(classes)] + [str(p) for p in java_files]
    comp = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if comp.returncode != 0:
        raise AssertionError("javac failed:\n" + comp.stdout + comp.stderr)

    runtime_cp = os.pathsep.join([str(classes), str(JSON_JAR), str(ANDROID_JAR)])
    jroot = tmp / "java_state"
    # LocalServer 的数据根下 edits 位于 <root>/state/edits；catalog 位于 <root>/catalog
    seed_fixture(jroot / "state" / "edits", jroot / "catalog")
    assets_dir = tmp / "empty_assets"
    assets_dir.mkdir(exist_ok=True)

    proc = subprocess.Popen(
        [str(JAVA), "-Dfile.encoding=UTF-8", "-cp", runtime_cp, "CrossContractRunner", str(jroot), str(assets_dir)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    port_line = proc.stdout.readline().strip()
    if not port_line.startswith("PORT="):
        out, err = proc.communicate(timeout=5)
        raise AssertionError(f"Java server failed to start: {port_line}\n{out}\n{err}")
    port = int(port_line.split("=", 1)[1])
    return port, proc, jroot


def test_java_edits_http(port: int, jroot: Path, py_res: dict, launcher_res: dict) -> None:
    origin = f"http://127.0.0.1:{port}"
    st0, ping0, _, _, _ = http_req(port, "GET", "/api/ping")
    assert st0 == 200, (st0, ping0)
    build = ping0.get("build_id")
    # op0：读初始快照
    st, doc = http_json(port, "GET", "/api/state/edits")
    assert st == 200 and doc.get("schema_version") == "1.0", (st, doc)
    java_steps = [{"kind": "read", "wres": None, "edits_map": edits_to_map(doc)}]
    for kind, body in OPS:
        stamped = dict(body)
        if build:
            stamped["__build_id"] = build
        st, wdoc = http_json(port, "POST", "/api/state/edits", stamped, origin=origin)
        assert st == 200 and wdoc.get("ok") is True, (kind, st, wdoc)
        st, rdoc = http_json(port, "GET", "/api/state/edits")
        assert st == 200, (st, rdoc)
        java_steps.append({"kind": kind, "wres": {k: wdoc[k] for k in ("written", "removed", "files")},
                          "edits_map": edits_to_map(rdoc)})

    # 给 Python/launcher 侧补 read step（与上面 4 步对齐）
    # 初始 read 直接从 seed 推导并与两端之前 worker 结果单独比对：
    for label, res in (("edits_store", py_res), ("launcher", launcher_res)):
        for idx, (kind, _body) in enumerate(OPS, start=1):
            js = java_steps[idx]
            ps = res["steps"][idx - 1]
            assert js["edits_map"] == ps["edits_map"], (
                f"{kind} merged map mismatch between Java and {label}:\n"
                + first_diff(js["edits_map"], ps["edits_map"])
            )
            assert js["wres"] == ps["wres"], f"{kind} write result mismatch {label}: {js['wres']} vs {ps['wres']}"

    jtree_raw = snapshot_tree(jroot / "state" / "edits")
    jtree = {"edits/" + k: v for k, v in jtree_raw.items()}
    # Java 树与 launcher / edits_store 树应完全一致
    ptree = {k: v for k, v in py_res["tree"].items() if k.startswith("edits/")}
    ltree = {k: v for k, v in launcher_res["tree"].items() if k.startswith("edits/")}
    if not (jtree == ptree == ltree):
        keys = sorted(set(jtree) | set(ptree) | set(ltree))
        detail = "\n".join(f"  {k}: java={jtree.get(k)!r} py={ptree.get(k)!r} launcher={ltree.get(k)!r}"
                           for k in keys if not (jtree.get(k) == ptree.get(k) == ltree.get(k)))
        raise AssertionError("disk tree differs among Java / launcher / edits_store:\n" + detail)
    # 核心安全断言：陌生字段目录、system_keys、非数字手工文件在 replace=True 后仍在
    assert jtree.get("edits/custom_stranger/1006.json") == {"id": 1006, "custom_stranger": "other-end"}
    assert "edits/system_keys/1005.json" in jtree
    assert "edits/rating/manual.json" in jtree
    assert not (jroot / "evil.json").exists() and not (jroot.parent / "evil.json").exists()
    # replace=True 只留白名单里提交过的数字 id 行
    assert "edits/rating/7.json" not in jtree and "edits/skills/1002.json" not in jtree
    print("  [OK] 三端 edits 读回合并结果、written/removed/files 计数、落盘文件树完全一致；陌生字段与非法键零越界")


def first_diff(a, b, path="$"):
    if type(a) is not type(b):
        return f"{path}: type {type(a).__name__} ({a!r}) != {type(b).__name__} ({b!r})"
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a:
                return f"{path}.{k}: missing on left (right={b[k]!r})"
            if k not in b:
                return f"{path}.{k}: missing on right (left={a[k]!r})"
            if a[k] != b[k]:
                return first_diff(a[k], b[k], f"{path}.{k}")
    elif isinstance(a, list):
        if len(a) != len(b):
            return f"{path}: len {len(a)} != {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            if x != y:
                return first_diff(x, y, f"{path}[{i}]")
    return f"{path}: {a!r} != {b!r}"


def test_java_constants_and_safename(port: int, tmp: Path) -> None:
    # 临时 Java 根删掉 schema 后验证 DEFAULT_EDIT_FIELDS 兜底：stat_marks 收、custom_stranger 拒收
    schema_file = tmp / "java_state" / "catalog" / "editor_schema.json"
    assert schema_file.is_file()
    schema_text = schema_file.read_text(encoding="utf-8")
    schema_file.unlink()
    try:
        st0, ping0, _, _, _ = http_req(port, "GET", "/api/ping")
        stamp_body = {"replace": False,
                      "edits": [{"id": 7777, "stat_marks": {"hp": 1}, "custom_stranger": "nope", "system_keys": ["nope"]}]}
        if ping0.get("build_id"):
            stamp_body["__build_id"] = ping0["build_id"]
        st, wdoc = http_json(port, "POST", "/api/state/edits", stamp_body,
                              origin=f"http://127.0.0.1:{port}")
        assert st == 200 and wdoc["ok"] is True and wdoc["written"] == 1 and wdoc["files"] == 1, (st, wdoc)
    finally:
        schema_file.write_text(schema_text, encoding="utf-8")

    # safeName 边界：含省略号允许、无后缀补 .json、路径穿越与点干名拒绝（路径经 quote 编码一次，handle 只解码一次）。
    # 写 body 携带与 ping 一致的 build_id 过旧页守卫，守卫放行后才到 safeName 判定。
    java_build = ping0.get("build_id")
    def _stamp(body: dict) -> dict:
        out = dict(body)
        if java_build:
            out["__build_id"] = java_build
        return out
    st, _ = http_json(port, "POST", "/api/lineup/" + urllib.parse.quote("省略…双..点", safe=""), _stamp({"name": "t"}),
                      origin=f"http://127.0.0.1:{port}")
    assert st == 200, f"省略号阵容名应允许: {st}"
    st2, _ = http_json(port, "POST", "/api/lineup/" + urllib.parse.quote("../../evil.json", safe=""), _stamp({"name": "t"}),
                       origin=f"http://127.0.0.1:{port}")
    assert st2 == 400, f"目录穿越必须 400，实得 {st2}"
    st3, _ = http_json(port, "POST", "/api/lineup/" + urllib.parse.quote("..json", safe=""), _stamp({"name": "t"}),
                       origin=f"http://127.0.0.1:{port}")
    assert st3 == 400, f"..json 必须拒绝，实得 {st3}"

    # Java HTTP 单次解码与精确路由回归
    jroot = schema_file.parent.parent
    check_single_decode_and_routes(port, jroot / "lineups", jroot / "systems", f"http://127.0.0.1:{port}")

    sys.path.insert(0, str(HERE))
    import state_bridge
    assert state_bridge.safe_system_name("省略…双..点.json") == "省略…双..点.json"
    assert state_bridge.safe_system_name("省略…双..点") == "省略…双..点.json"
    for bad in ("../evil.json", "..json", ".json", "a/b.json", "a\x00b.json"):
        try:
            state_bridge.safe_system_name(bad)
            raise AssertionError(f"safe_system_name 应拒绝 {bad!r}")
        except ValueError:
            pass
    assert "peak-refresh-json" in state_bridge.FEATURES
    print("  [OK] Java 无 schema 兜底白名单（9 字段）与 Python 一致；safeName / safe_system_name 边界一致")


def check_single_decode_and_routes(port: int, lineups_dir: Path, systems_dir: Path, origin_hdr: str) -> None:
    """验证 URL 只 percent 解码一次，且精确路由不误匹配前缀后缀。写请求带 ping build_id 过守卫。"""
    pct = "含%20与%25符号.json"
    pct_enc = urllib.parse.quote(pct, safe="")
    _, ping0, _, _, _ = http_req(port, "GET", "/api/ping")
    build = ping0.get("build_id")
    def _stamp(body: dict) -> dict:
        out = dict(body)
        if build:
            out["__build_id"] = build
        return out
    # 1) lineups：写 -> 磁盘精确文件名 -> 按名删 -> 磁盘精确移除
    st, doc = http_json(port, "POST", "/api/lineup/" + pct_enc, _stamp({"name": pct, "tag": 1}), origin=origin_hdr)
    assert st == 200 and doc.get("ok") is True, (st, doc)
    wrong_name = lineups_dir / "含 与%符号.json"
    assert (lineups_dir / pct).is_file() and not wrong_name.exists(), sorted(p.name for p in lineups_dir.iterdir())
    # 2) systems：写 -> system-file 读回 -> 删
    st, doc = http_json(port, "POST", "/api/system/" + pct_enc, _stamp({"name": pct, "tag": 2}), origin=origin_hdr)
    assert st == 200 and doc.get("ok") is True, (st, doc)
    st, doc = http_json(port, "GET", "/api/system-file/" + pct_enc, origin=origin_hdr)
    assert st == 200 and doc.get("name") == pct and json.loads(doc["text"])["tag"] == 2, (st, doc)
    assert (systems_dir / pct).is_file() and not (systems_dir / "含 与%符号.json").exists()

    q = urllib.parse.urlencode({"__build_id": build}) if build else ""
    st_del, _ = http_json(port, "POST", "/api/system-delete/" + pct_enc + ("?" + q if q else ""), {}, origin=origin_hdr)
    assert st_del == 200 and not (systems_dir / pct).exists(), st_del

    # 3) 精确路由：/api/lineups-index-extra 不得覆写 _index.json
    before_idx = (lineups_dir / "_index.json").read_bytes() if (lineups_dir / "_index.json").is_file() else None
    st_idx, _ = http_json(port, "POST", "/api/lineups-index-extra", {"order": ["should_not_write"]}, origin=origin_hdr)
    assert st_idx == 404, f"/api/lineups-index-extra 应 404，实得 {st_idx}"
    after_idx = (lineups_dir / "_index.json").read_bytes() if (lineups_dir / "_index.json").is_file() else None
    assert after_idx == before_idx

    st_l, _ = http_json(port, "POST", "/api/lineup-delete/" + pct_enc + ("?" + q if q else ""), {}, origin=origin_hdr)
    assert st_l == 200 and not (lineups_dir / pct).exists(), st_l


_PY_SINGLE_DECODE_WORKER = r'''
import json, sys, threading
from http.server import ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, sys.argv[2])
import state_bridge

sys_dir = Path(sys.argv[1])
l_dir = sys_dir / "systems"
lu_dir = sys_dir / "lineups"
l_dir.mkdir(parents=True)
lu_dir.mkdir(parents=True)
state_bridge.SYSTEM_DIR = l_dir
state_bridge.LINEUP_DIR = lu_dir
srv = ThreadingHTTPServer(("127.0.0.1", 0), state_bridge.Handler)
t = threading.Thread(target=srv.serve_forever, daemon=True)
t.start()
port = srv.server_address[1]
try:
    pct = "含%20与%25符号.json"
    import urllib.parse
    enc = urllib.parse.quote(pct, safe="")
    origin = f"http://127.0.0.1:{port}"
    def req(method, p, body=None):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        h = {"Origin": origin, "Content-Type": "application/json"}
        c.request(method, p, body=json.dumps(body or {}).encode("utf-8") if method != "GET" else None, headers=h)
        r = c.getresponse(); raw = r.read(); st = r.status; c.close()
        try: d = json.loads(raw.decode("utf-8"))
        except Exception: d = {}
        return st, d
    _, ping0 = req("GET", "/api/ping")
    build = ping0.get("build_id")
    def stamp(body):
        out = dict(body)
        if build: out["__build_id"] = build
        return out
    q = ("?" + urllib.parse.urlencode({"__build_id": build})) if build else ""
    st1, d1 = req("POST", "/api/lineup/" + enc, stamp({"name": pct, "tag": 1}))
    assert st1 == 200 and d1.get("ok") is True and (lu_dir / pct).is_file() and not (lu_dir / "含 与%符号.json").exists(), (st1, d1)
    st2, d2 = req("POST", "/api/system/" + enc, stamp({"name": pct, "tag": 2}))
    assert st2 == 200 and d2.get("ok") is True and (l_dir / pct).is_file(), (st2, d2)
    st3, d3 = req("GET", "/api/system-file/" + enc)
    assert st3 == 200 and d3.get("name") == pct and json.loads(d3["text"])["tag"] == 2, (st3, d3)
    st4, _ = req("POST", "/api/system-delete/" + enc + q, {})
    assert st4 == 200 and not (l_dir / pct).exists(), st4
    st5, _ = req("POST", "/api/lineups-index-extra", {"order": ["bad"]})
    assert st5 == 404, st5
    st6, _ = req("POST", "/api/lineup-delete/" + enc + q, {})
    assert st6 == 200 and not (lu_dir / pct).exists(), st6
finally:
    srv.shutdown()
    srv.server_close()
print("PY_SINGLE_DECODE_OK")
'''


def test_python_bridge_single_decode(tmp: Path) -> None:
    code_file = tmp / "sb_decode_worker.py"
    code_file.write_text(_PY_SINGLE_DECODE_WORKER, encoding="utf-8")
    run = subprocess.run(
        [sys.executable, "-X", "utf8", str(code_file), str(tmp / "py_decode_http"), str(HERE)],
        capture_output=True, text=True, timeout=60,
    )
    assert run.returncode == 0, f"python bridge single-decode worker failed:\n{run.stdout}\n{run.stderr}"


_PY_CONTRACT_WORKER_CODE = r'''
import sys, threading, json
import http.client
from http.server import ThreadingHTTPServer
from pathlib import Path

state_dir = Path(sys.argv[1])
state_dir.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, sys.argv[2])
import state_bridge

state_bridge.STATE_DIR = state_dir
state_bridge.SYSTEM_DIR = state_dir / "systems"
state_bridge.LINEUP_DIR = state_dir / "lineups"

srv = ThreadingHTTPServer(("127.0.0.1", 0), state_bridge.Handler)
port = srv.server_address[1]
t = threading.Thread(target=srv.serve_forever, daemon=True)
t.start()
out = {"ping": {}, "warehouse": {}}


def req(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    h = {"Origin": "http://127.0.0.1:" + str(port), "Content-Type": "text/plain;charset=UTF-8"}
    c.request(method, path, body=json.dumps(body).encode("utf-8") if body is not None else None, headers=h)
    r = c.getresponse()
    raw = r.read()
    st = r.status
    c.close()
    try:
        d = json.loads(raw.decode("utf-8"))
    except Exception:
        d = {}
    return st, d


try:
    st, d = req("GET", "/api/ping")
    out["ping"] = {"status": st, "version": d.get("version"), "features": sorted(d.get("features") or []),
                   "build_id": d.get("build_id"), "has_page_mtime": "page_mtime" in d}

    # 契约#1：非 POST → 405
    st, d = req("GET", "/api/warehouse-clear")
    out["warehouse"]["get"] = {"status": st, "ok": d.get("ok"), "error": d.get("error")}
    # 文件不存在 → 200 cleared:false
    st, d = req("POST", "/api/warehouse-clear", {})
    out["warehouse"]["post_empty"] = {"status": st, "ok": d.get("ok"), "cleared": d.get("cleared")}
    # 文件存在 → 200 cleared:true 且文件被删
    (state_dir / "warehouse.json").write_text("{}", encoding="utf-8")
    st, d = req("POST", "/api/warehouse-clear", {})
    out["warehouse"]["post_existing"] = {
        "status": st, "ok": d.get("ok"), "cleared": d.get("cleared"),
        "file_gone": not (state_dir / "warehouse.json").exists(),
    }
    # 锁忙 → 409
    state_bridge.WAREHOUSE_LOCK.acquire(blocking=False)
    try:
        st, d = req("POST", "/api/warehouse-clear", {})
        out["warehouse"]["busy"] = {"status": st, "ok": d.get("ok"), "error": d.get("error")}
    finally:
        state_bridge.WAREHOUSE_LOCK.release()
finally:
    srv.shutdown()
    srv.server_close()
print("RESULT=" + json.dumps(out, ensure_ascii=False))
'''


def _extract_worker_result(run: subprocess.CompletedProcess) -> dict:
    line = next((x for x in run.stdout.splitlines() if x.startswith("RESULT=")), "")
    assert line, f"worker 未返回 RESULT：\n{run.stdout}\n{run.stderr}"
    return json.loads(line[len("RESULT="):])


_PY_R4_WORKER_CODE = r'''
import sys, threading, json, http.client, urllib.parse
from http.server import ThreadingHTTPServer
from pathlib import Path

state_dir = Path(sys.argv[1])
here = sys.argv[2]
state_dir.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, here)
import state_bridge

state_bridge.STATE_DIR = state_dir
state_bridge.SYSTEM_DIR = state_dir / "systems"
state_bridge.LINEUP_DIR = state_dir / "lineups"
entry = state_dir / "entry.html"
entry.write_text('{"build_id": %d}', encoding="utf-8")
state_bridge.ENTRY_PATH = entry
state_bridge._BUILD_CACHE.clear()

srv = ThreadingHTTPServer(("127.0.0.1", 0), state_bridge.Handler)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
loopback = "http://127.0.0.1:" + str(port)
BUILD = %d


def req(method, path, body=None, origin=None, raw_body=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    has_body = body is not None or raw_body is not None
    h = {"Content-Type": "application/json; charset=utf-8"} if has_body else {}
    if origin is not None:
        h["Origin"] = origin
    data = raw_body if raw_body is not None else (
        json.dumps(body).encode("utf-8") if body is not None else None)
    c.request(method, path, body=data, headers=h)
    r = c.getresponse()
    raw = r.read()
    hdrs = {k.lower(): v for k, v in r.getheaders()}
    acao = r.getheader("Access-Control-Allow-Origin")
    st = r.status
    c.close()
    try:
        d = json.loads(raw.decode("utf-8"))
    except Exception:
        d = {}
    return st, d, acao, hdrs, raw


out = {}
try:
    st, ping, _, _, _ = req("GET", "/api/ping")
    out["ping"] = {"status": st, "version": ping.get("version"),
                   "features": sorted(ping.get("features") or []),
                   "build_id": ping.get("build_id"), "has_page_mtime": "page_mtime" in ping}

    # ---- 契约#1：旧页守卫 7 类端点 ----
    GUARD_ENDPOINTS = [
        ("state", "POST", "/api/state/guard_probe.json", {"v": "d"}),
        ("edits", "POST", "/api/state/edits", {"edits": [{"key": "4364", "note": "r4"}]}),
        ("system", "POST", "/api/system/guard_sys.json", {"name": "guard"}),
        ("system_delete", "POST", "/api/system-delete/guard_sys.json", {}),
        ("lineup", "POST", "/api/lineup/guard_lu.json", {"name": "guard"}),
        ("lineup_delete", "POST", "/api/lineup-delete/guard_lu.json", {}),
        ("index", "POST", "/api/lineups-index", {"order": ["a"]}),
    ]
    CASES = [
        ("wrong", 1), ("missing", None), ("bool", True), ("float", 1.0),
        ("nan", "abc"), ("right_str", str(BUILD)), ("right_int", BUILD),
    ]
    guard = {}
    for label, method, path, payload in GUARD_ENDPOINTS:
        cells = {}
        for case, stamp in CASES:
            body = dict(payload)
            if stamp is not None:
                body["__build_id"] = stamp
            st, d, _, _, _ = req(method, path, body, loopback)
            cells[case] = {"status": st, "ok": d.get("ok"), "error": d.get("error")}
        # 删除类：空 body + query stamp 放行；空 body 无 query → 409
        if label in ("system_delete", "lineup_delete"):
            q = urllib.parse.urlencode({"__build_id": BUILD})
            st, d, _, _, _ = req(method, path + "?" + q, None, loopback, raw_body=b"")
            cells["empty_query_right"] = {"status": st, "ok": d.get("ok"), "error": d.get("error")}
            st, d, _, _, _ = req(method, path, None, loopback, raw_body=b"")
            cells["empty_query_none"] = {"status": st, "ok": d.get("ok"), "error": d.get("error")}
        guard[label] = cells
    # 落盘文件不得残留 stamp
    disk = {}
    for rel in ("guard_probe.json",):
        p = state_dir / rel
        disk["state/" + rel] = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None
    for rel in ("guard_sys.json",):
        p = state_dir / "systems" / rel
        disk["systems/" + rel] = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None
    for rel in ("guard_lu.json",):
        p = state_dir / "lineups" / rel
        disk["lineups/" + rel] = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None
    p = state_dir / "lineups" / "_index.json"
    disk["lineups/_index.json"] = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None
    out["guard"] = guard
    out["guard_disk"] = disk

    # ---- 契约#C：spirit_updates 服务端合并（三夹具）----
    def merge_flow(fixture_in, fixture_out):
        base = json.loads((state_dir / fixture_in[0]).read_text(encoding="utf-8"))
        incoming = json.loads((state_dir / fixture_in[1]).read_text(encoding="utf-8"))
        (state_dir / "spirit_updates.json").write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
        body = dict(incoming)
        body["__build_id"] = BUILD
        st, d, _, _, _ = req("POST", "/api/state/spirit_updates.json", body, loopback)
        out[fixture_out] = {"write": {"status": st, "ok": d.get("ok")}}
        st, rb, _, _, _ = req("GET", "/api/state/spirit_updates.json", origin=loopback)
        out[fixture_out]["back"] = {"status": st, "obj": rb}

    merge_flow(("base.json", "incoming.json"), "merge")
    merge_flow(("base2.json", "incoming2.json"), "merge2")
    merge_flow(("base3.json", "incoming3.json"), "merge3")

    # ---- 契约#2：POST-only 端点非 POST → 405 ----
    post_only = ["/api/warehouse-clear", "/api/warehouse/import", "/api/peak-refresh",
                 "/api/official-spirits", "/api/asset-cache", "/api/rebuild"]
    methods = {}
    for ep in post_only:
        st, d, _, _, _ = req("GET", ep, origin=loopback)
        methods[ep] = {"status": st, "ok": d.get("ok"), "error": d.get("error")}
    # 未知方法 PUT → 501（Python 仅断言 status；文案两端分别核对）
    st, d, _, hdrs, _ = req("PUT", "/api/state/guard_probe.json", {"v": "x"}, loopback)
    methods["put_state"] = {"status": st, "ok": d.get("ok"), "error": d.get("error")}
    out["methods"] = methods

    # ---- 契约#2：Origin 矩阵（GET/HEAD/POST/OPTIONS）----
    org_rows = [
        ("none", None), ("loopback", loopback), ("null", "null"),
        ("trim_null", " null "), ("file", "file:///x"), ("trim_file", " file:///x "),
        ("blank", "   "), ("evil", "http://evil.example"),
        ("https_loop", "https://127.0.0.1:" + str(port)), ("trim_loop", " " + loopback + " "),
    ]
    matrix = {"get": {}, "head": {}, "post": {}, "options": {}}
    for label, org in org_rows:
        st, d, acao, hdrs, _ = req("GET", "/api/ping", origin=org)
        matrix["get"][label] = {"status": st, "ok": d.get("ok"), "error": d.get("error"),
                                "acao": acao, "pna": hdrs.get("access-control-allow-private-network")}
        st, d, acao, hdrs, raw_head = req("HEAD", "/api/ping", origin=org)
        matrix["head"][label] = {"status": st, "ok": d.get("ok"), "error": d.get("error"),
                                 "acao": acao, "pna": hdrs.get("access-control-allow-private-network"),
                                 "content_length": hdrs.get("content-length")}
        st, d, acao, hdrs, _ = req("POST", "/api/state/origin_probe.json",
                                   {"__build_id": BUILD, "v": 1}, org)
        matrix["post"][label] = {"status": st, "ok": d.get("ok"), "error": d.get("error"),
                                 "acao": acao, "pna": hdrs.get("access-control-allow-private-network")}
        st, d, acao, hdrs, _ = req("OPTIONS", "/api/ping", origin=org)
        matrix["options"][label] = {"status": st, "ok": d.get("ok"), "error": d.get("error"),
                                    "acao": acao, "pna": hdrs.get("access-control-allow-private-network")}
    # HEAD /api/unknown → 404 JSON（不再静态回落写 HTML）
    st, d, acao, hdrs, _ = req("HEAD", "/api/nope-unknown", origin=loopback)
    matrix["head"]["unknown"] = {"status": st, "ok": d.get("ok"), "error": d.get("error"), "acao": acao}
    # GET 未匹配的 /api/* → 404 JSON（此前落到静态 404 HTML）
    st, d, acao, hdrs, _ = req("GET", "/api/nope-unknown", origin=loopback)
    matrix["get"]["unknown"] = {"status": st, "ok": d.get("ok"), "error": d.get("error"), "acao": acao}
    # GET body 长度基准
    st, d, _, hdrs, body = req("GET", "/api/ping", origin=loopback)
    matrix["get"]["ping_body_len"] = len(body)
    out["origin"] = matrix
finally:
    srv.shutdown()
    srv.server_close()
print("RESULT=" + json.dumps(out, ensure_ascii=False))
''' % (R4_BUILD_ID, R4_BUILD_ID)


def test_python_bridge_contract(tmp: Path) -> dict:
    """契约#1/#2：Python 桥 ping 与 warehouse-clear 四分支隔离实例对拍。"""
    code_file = tmp / "sb_contract_worker.py"
    code_file.write_text(_PY_CONTRACT_WORKER_CODE, encoding="utf-8")
    run = subprocess.run(
        [sys.executable, "-X", "utf8", str(code_file), str(tmp / "py_contract_state"), str(HERE)],
        capture_output=True, text=True, timeout=60,
    )
    assert run.returncode == 0, f"python contract worker failed:\n{run.stdout}\n{run.stderr}"
    res = _extract_worker_result(run)

    sys.path.insert(0, str(HERE))
    import state_bridge
    ping = res["ping"]
    assert ping["status"] == 200 and ping["version"] == 3, ping
    assert set(ping["features"]) == state_bridge.FEATURES, ping["features"]
    # 契约 A：Python 桥 9 项含 rebuild；共有 8 项与 Java 端相等。
    assert len(ping["features"]) == 9 and "rebuild" in ping["features"], ping["features"]
    assert "peak-refresh" in ping["features"], ping["features"]

    wh = res["warehouse"]
    assert wh["get"] == {"status": 405, "ok": False, "error": "请使用 POST"}, wh["get"]
    assert wh["post_empty"] == {"status": 200, "ok": True, "cleared": False}, wh["post_empty"]
    assert wh["post_existing"]["status"] == 200 and wh["post_existing"]["ok"] is True
    assert wh["post_existing"]["cleared"] is True and wh["post_existing"]["file_gone"] is True, wh["post_existing"]
    assert wh["busy"]["status"] == 409 and wh["busy"]["ok"] is False, wh["busy"]
    assert wh["busy"]["error"] == "正在导入仓库，请稍后再试", wh["busy"]
    print("  [OK] Python ping features=9（含 rebuild）；warehouse-clear 405/无文件/已清除/锁忙 409 四分支一致")
    return ping


def test_python_r4_contract(tmp: Path) -> dict:
    """R4：Python 桥隔离实例跑旧页守卫 / spirit_updates 合并 / Origin 矩阵，返回原始结果供双端对拍。"""
    code_file = tmp / "sb_r4_worker.py"
    code_file.write_text(_PY_R4_WORKER_CODE, encoding="utf-8")
    state_tmp = tmp / "py_r4_state"
    state_tmp.mkdir(parents=True, exist_ok=True)
    (state_tmp / "base.json").write_text(json.dumps(MERGE_BASE, ensure_ascii=False), encoding="utf-8")
    (state_tmp / "incoming.json").write_text(json.dumps(MERGE_INCOMING, ensure_ascii=False), encoding="utf-8")
    (state_tmp / "base2.json").write_text(json.dumps(MERGE2_BASE, ensure_ascii=False), encoding="utf-8")
    (state_tmp / "incoming2.json").write_text(json.dumps(MERGE2_INCOMING, ensure_ascii=False), encoding="utf-8")
    (state_tmp / "base3.json").write_text(json.dumps(MERGE3_BASE, ensure_ascii=False), encoding="utf-8")
    (state_tmp / "incoming3.json").write_text(json.dumps(MERGE3_INCOMING, ensure_ascii=False), encoding="utf-8")
    run = subprocess.run(
        [sys.executable, "-X", "utf8", str(code_file), str(state_tmp), str(HERE)],
        capture_output=True, text=True, timeout=60,
    )
    assert run.returncode == 0, f"python r4 worker failed:\n{run.stdout}\n{run.stderr}"
    return _extract_worker_result(run)


# 守卫端点（label, method, path, 业务载荷），与 _PY_R4_WORKER_CODE 内列表一一对应。
GUARD_ENDPOINTS = [
    ("state", "POST", "/api/state/guard_probe.json", {"v": "d"}),
    ("edits", "POST", "/api/state/edits", {"edits": [{"key": "4364", "note": "r4"}]}),
    ("system", "POST", "/api/system/guard_sys.json", {"name": "guard"}),
    ("system_delete", "POST", "/api/system-delete/guard_sys.json", {}),
    ("lineup", "POST", "/api/lineup/guard_lu.json", {"name": "guard"}),
    ("lineup_delete", "POST", "/api/lineup-delete/guard_lu.json", {}),
    ("index", "POST", "/api/lineups-index", {"order": ["a"]}),
]
GUARD_CASES = [
    ("wrong", 1), ("missing", None), ("bool", True), ("float", 1.0),
    ("nan", "abc"), ("right_str", str(R4_BUILD_ID)), ("right_int", R4_BUILD_ID),
]
# 守卫落盘文件（Java 根 jroot 下相对路径）。
GUARD_DISK = {
    "state/guard_probe.json": lambda j: j / "state" / "guard_probe.json",
    "systems/guard_sys.json": lambda j: j / "systems" / "guard_sys.json",
    "lineups/guard_lu.json": lambda j: j / "lineups" / "guard_lu.json",
    "lineups/_index.json": lambda j: j / "lineups" / "_index.json",
}
# Origin 矩阵预期状态集合。
READ_OK = {"none", "loopback", "null", "trim_null", "file", "trim_file", "blank", "trim_loop"}
READ_403 = {"evil", "https_loop"}
WRITE_OK = {"loopback", "trim_loop"}
WRITE_403 = {"none", "null", "trim_null", "file", "trim_file", "blank", "evil", "https_loop"}
ORIGIN_ERROR = "禁止跨站访问"
STALE_ERROR = "页面是旧构建（磁盘页面已更新），请先刷新页面再改"


def test_java_r4_contract(port: int, jroot: Path, py_r4: dict) -> None:
    """R5：Java 壳同夹具对拍旧页守卫（7 端点全类型）、三夹具合并、Origin/方法/405 矩阵。"""
    origin = f"http://127.0.0.1:{port}"
    sys.path.insert(0, str(HERE))
    import state_merge

    # 契约 A：Java ping features=8 无 rebuild，无 page_mtime。
    st, jping, _, _, _ = http_req(port, "GET", "/api/ping")
    assert st == 200 and jping.get("version") == 3, (st, jping)
    jf = set(jping.get("features") or [])
    assert jf == set(py_r4["ping"]["features"]) - {"rebuild"}, jf
    assert len(jf) == 8 and "rebuild" not in jf and "page_mtime" not in jping, jping

    # ---- 契约#1：守卫 7 端点 × 类型矩阵，逐格与 Python 对拍 ----
    py_guard = py_r4["guard"]
    for label, method, path, payload in GUARD_ENDPOINTS:
        for case, stamp in GUARD_CASES:
            body = dict(payload)
            if stamp is not None:
                body["__build_id"] = stamp
            st, d, _, _, _ = http_req(port, method, path, body, origin=origin)
            jc = {"status": st, "ok": d.get("ok"), "error": d.get("error")}
            pc = py_guard[label][case]
            assert jc["status"] == pc["status"], (label, case, jc, pc)
            assert jc["ok"] == pc["ok"], (label, case, jc, pc)
            if jc["status"] == 409:
                assert jc["error"] == STALE_ERROR == pc["error"], (label, case, jc, pc)
            else:
                assert jc["status"] == 200, (label, case, jc)
        # 删除类：空 body + query stamp 放行；空 body 无 query → 409。
        if label in ("system_delete", "lineup_delete"):
            q = urllib.parse.urlencode({"__build_id": R4_BUILD_ID})
            st, d, _, _, _ = http_req(port, method, path + "?" + q, origin=origin, raw_body=b"")
            jc = {"status": st, "ok": d.get("ok"), "error": d.get("error")}
            pc = py_guard[label]["empty_query_right"]
            assert jc["status"] == pc["status"] == 200, (label, jc, pc)
            st, d, _, _, _ = http_req(port, method, path, origin=origin, raw_body=b"")
            jc = {"status": st, "ok": d.get("ok"), "error": d.get("error")}
            pc = py_guard[label]["empty_query_none"]
            assert jc["status"] == pc["status"] == 409, (label, jc, pc)

    # 落盘文件无 stamp（Java 侧 + Python 侧分别核对）。
    for rel, maker in GUARD_DISK.items():
        p = maker(jroot)
        rec = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None
        if isinstance(rec, dict):
            assert "__build_id" not in rec and "__page_mtime" not in rec, (rel, rec)
        prec = py_r4["guard_disk"].get(rel)
        if isinstance(prec, dict):
            assert "__build_id" not in prec and "__page_mtime" not in prec, (rel, prec)

    # ---- 契约#3：三夹具合并，两端结果都等于 state_merge 现算值 ----
    state_dir = jroot / "state"
    state_dir.mkdir(parents=True, exist_ok=True)

    def java_merge(base: dict, incoming: dict, py_back: dict) -> None:
        expected = state_merge.merge_spirit_updates(base, incoming)
        (state_dir / "spirit_updates.json").write_text(
            json.dumps(base, ensure_ascii=False), encoding="utf-8")
        body = dict(incoming)
        body["__build_id"] = R4_BUILD_ID
        st, d, _, _, _ = http_req(port, "POST", "/api/state/spirit_updates.json", body, origin=origin)
        assert st == 200 and d.get("ok") is True, (st, d)
        st, rb, _, _, _ = http_req(port, "GET", "/api/state/spirit_updates.json", origin=origin)
        obj = rb if isinstance(rb, dict) and "spirits" in rb else json.loads(rb["text"])
        assert obj == expected == py_back, first_diff(obj, expected)

    java_merge(MERGE_BASE, MERGE_INCOMING, py_r4["merge"]["back"]["obj"])
    java_merge(MERGE2_BASE, MERGE2_INCOMING, py_r4["merge2"]["back"]["obj"])
    java_merge(MERGE3_BASE, MERGE3_INCOMING, py_r4["merge3"]["back"]["obj"])

    # ---- 契约#2：POST-only 端点 GET → 405；未知方法 PUT → 501 ----
    py_methods = py_r4["methods"]
    for ep in ("/api/warehouse-clear", "/api/warehouse/import", "/api/peak-refresh",
               "/api/official-spirits", "/api/asset-cache", "/api/rebuild"):
        st, d, _, _, _ = http_req(port, "GET", ep, origin=origin)
        jc = {"status": st, "ok": d.get("ok"), "error": d.get("error")}
        pc = py_methods[ep]
        assert jc["status"] == 405 == pc["status"], (ep, jc, pc)
        assert jc["ok"] is False and pc["ok"] is False, (ep, jc, pc)
        assert jc["error"] == "请使用 POST" == pc["error"], (ep, jc, pc)
    st, d, _, _, _ = http_req(port, "PUT", "/api/state/guard_probe.json", {"v": "x"}, origin=origin)
    assert st == 501 == py_methods["put_state"]["status"], (st, py_methods["put_state"])

    # ---- 契约#2：Origin 矩阵 GET/HEAD/POST/OPTIONS ----
    jm = {"get": {}, "head": {}, "post": {}, "options": {}}
    org_rows = [
        ("none", None), ("loopback", origin), ("null", "null"),
        ("trim_null", " null "), ("file", "file:///x"), ("trim_file", " file:///x "),
        ("blank", "   "), ("evil", "http://evil.example"),
        ("https_loop", f"https://127.0.0.1:{port}"), ("trim_loop", " " + origin + " "),
    ]
    for label, org in org_rows:
        st, d, acao, _, hdrs = http_req(port, "GET", "/api/ping", origin=org)
        jm["get"][label] = {"status": st, "ok": d.get("ok"), "error": d.get("error"),
                            "acao": acao, "pna": hdrs.get("access-control-allow-private-network")}
        st, d, acao, _, hdrs = http_req(port, "HEAD", "/api/ping", origin=org)
        jm["head"][label] = {"status": st, "ok": d.get("ok"), "error": d.get("error"),
                             "acao": acao, "pna": hdrs.get("access-control-allow-private-network")}
        st, d, acao, _, hdrs = http_req(port, "POST", "/api/state/origin_probe.json",
                                        {"__build_id": R4_BUILD_ID, "v": 1}, origin=org)
        jm["post"][label] = {"status": st, "ok": d.get("ok"), "error": d.get("error"),
                             "acao": acao, "pna": hdrs.get("access-control-allow-private-network")}
        st, d, acao, _, hdrs = http_req(port, "OPTIONS", "/api/ping", origin=org)
        jm["options"][label] = {"status": st, "ok": d.get("ok"), "error": d.get("error"),
                                "acao": acao, "pna": hdrs.get("access-control-allow-private-network")}
    st, d, acao, _, hdrs = http_req(port, "HEAD", "/api/nope-unknown", origin=origin)
    jm["head"]["unknown"] = {"status": st, "ok": d.get("ok"), "error": d.get("error"), "acao": acao}
    st, d, acao, _, hdrs = http_req(port, "GET", "/api/nope-unknown", origin=origin)
    jm["get"]["unknown"] = {"status": st, "ok": d.get("ok"), "error": d.get("error"), "acao": acao}

    pm = py_r4["origin"]
    for label, _org in org_rows:
        # 状态码跨端一致。
        for method in ("get", "head", "post", "options"):
            jc, pc = jm[method][label], pm[method][label]
            assert jc["status"] == pc["status"], (method, label, jc, pc)
            if jc["status"] == 403:
                if method == "head":
                    # HEAD 不回响应体，ok/error 无法逐字比对，只核对状态码。
                    continue
                assert jc["ok"] is False and pc["ok"] is False, (method, label, jc, pc)
                assert jc["error"] == ORIGIN_ERROR == pc["error"], (method, label, jc, pc)
        # 预期状态集合核对。
        assert jm["get"][label]["status"] == (200 if label in READ_OK else 403), (label, jm["get"])
        assert jm["head"][label]["status"] == (200 if label in READ_OK else 403), (label, jm["head"])
        assert jm["post"][label]["status"] == (200 if label in WRITE_OK else 403), (label, jm["post"])
        assert jm["options"][label]["status"] == (204 if label in WRITE_OK else 403), (label, jm["options"])
        # ACAO：loopback 系两端回显；Python ping null/file 回显 null，Java 不回显（现状差异，分别断言）。
        for method in ("get", "head", "post", "options"):
            jc, pc = jm[method][label], pm[method][label]
            if label in WRITE_OK or label == "loopback":
                assert jc["acao"] is not None and jc["acao"].startswith("http://127.0.0.1:"), (method, label, jc)
                assert pc["acao"] is not None and pc["acao"].startswith("http://127.0.0.1:"), (method, label, pc)
            elif label in ("null", "trim_null", "file", "trim_file") and method in ("get", "head", "options"):
                # Python allowed_cors_origin 按路径放行 ping 的 null/file 回显，与写校验结果独立，
                # 故 403 响应仍可能带 ACAO: null；Java 不回显。现状分别断言，不跨端强对齐。
                assert pc["acao"] == "null", (method, label, pc)
                assert jc["acao"] is None, (method, label, jc)
            else:
                assert jc["acao"] is None and pc["acao"] is None, (method, label, jc, pc)
            # PNA：跟随 ACAO 回显——任一端 ACAO 非空即带 PNA: true；无 Origin / 403 不带。
            want_pna_j = "true" if jc["acao"] else None
            want_pna_p = "true" if pc["acao"] else None
            assert jc["pna"] == want_pna_j, (method, label, "java", jc["pna"])
            assert pc["pna"] == want_pna_p, (method, label, "py", pc["pna"])
    # HEAD /api/unknown 两端均 404 JSON。
    assert jm["head"]["unknown"]["status"] == pm["head"]["unknown"]["status"] == 404
    # GET 未匹配 /api/* 两端均 404 JSON（error: not found）。
    assert jm["get"]["unknown"]["status"] == pm["get"]["unknown"]["status"] == 404
    assert jm["get"]["unknown"]["ok"] is False and pm["get"]["unknown"]["ok"] is False
    assert jm["get"]["unknown"]["error"] == pm["get"]["unknown"]["error"] == "not found"
    # Python HEAD Content-Length 与 GET body 长度一致；Java HEAD 仅核对状态（实现口径允许省略 CL）。
    head_len = pm["head"]["none"].get("content_length")
    assert head_len is None or int(head_len) == pm["get"]["ping_body_len"], pm["head"]["none"]
    print("  [OK] R5 守卫 7 端点 / 三夹具合并 / Origin·405·501 矩阵双端对拍一致")


def _runner_command(proc: subprocess.Popen, cmd: str) -> str:
    proc.stdin.write(cmd + "\n")
    proc.stdin.flush()
    return proc.stdout.readline().strip()


def test_java_contract(port: int, jroot: Path, py_ping: dict) -> None:
    """契约#1/#2：Java 壳 ping 与 warehouse-clear 同分支对拍（含反射钩子触发的 409）。"""
    origin = f"http://127.0.0.1:{port}"
    st, doc = http_json(port, "GET", "/api/ping")
    assert st == 200 and doc.get("version") == 3, (st, doc)
    java_features = set(doc.get("features") or [])
    py_features = set(py_ping["features"])
    # 契约 A：Python 9 项（含 rebuild），Java 8 项不含 rebuild；共有 8 项集合相等。
    assert java_features == py_features - {"rebuild"}, (java_features, py_features)
    assert len(java_features) == 8 and "rebuild" not in java_features, java_features
    assert "peak-refresh" in java_features, java_features
    assert "page_mtime" not in doc, doc

    wstate = jroot / "state"
    wstate.mkdir(parents=True, exist_ok=True)
    wh = wstate / "warehouse.json"
    if wh.exists():
        wh.unlink()

    st, d = http_json(port, "GET", "/api/warehouse-clear")
    assert st == 405 and d.get("ok") is False and d.get("error") == "请使用 POST", (st, d)
    st, d = http_json(port, "POST", "/api/warehouse-clear", {}, origin=origin)
    assert st == 200 and d.get("ok") is True and d.get("cleared") is False, (st, d)
    wh.write_text("{}", encoding="utf-8")
    st, d = http_json(port, "POST", "/api/warehouse-clear", {}, origin=origin)
    assert st == 200 and d.get("ok") is True and d.get("cleared") is True and not wh.exists(), (st, d)

    # L9-02 契约侧：APK 端无重建链路，rebuild 恒 400；media 越权路径 404
    st, d = http_json(port, "POST", "/api/rebuild", {}, origin=origin)
    assert st == 400, (st, d)
    st, _ = http_json(port, "GET", "/media/../x")
    assert st == 404, st

    # 409 忙分支：runner 反射钩子占住 warehouseBusy
    proc = getattr(test_java_contract, "_proc", None)
    if proc is not None:
        assert _runner_command(proc, "lock") == "LOCKED"
        try:
            st, d = http_json(port, "POST", "/api/warehouse-clear", {}, origin=origin)
            assert st == 409 and d.get("ok") is False, (st, d)
            assert d.get("error") == "正在导入仓库，请稍后再试", d
        finally:
            assert _runner_command(proc, "unlock") == "UNLOCKED"
    else:
        print("  [SKIP] Java warehouse-clear 409：runner 未注入进程句柄，忙分支未外部触发")
    print("  [OK] Java ping features=8（无 rebuild）与 Python 共有 8 项一致；warehouse-clear 405/无文件/已清除/锁忙 409 一致")


# 契约#3 边界：Python safe_system_name ↔ Java safeName 判定对拍
SAFENAME_CASES = [
    "a:b.json", "a*b.json", "a?b.json", 'a"b.json',
    "a<b.json", "a>b.json", "a|b.json",
    "CON.json", "con.json", "NUL.json", "COM1.json", "LPT9.json", "aux",
    "abc .json", "abc.json.",
]


def test_safename_boundaries(port: int) -> list[str]:
    """返回两端判定不一致的用例名；main() 中不一致即判失败（契约#3 两端规则必须一致）。"""
    sys.path.insert(0, str(HERE))
    import state_bridge
    py_dec: dict[str, str] = {}
    java_dec: dict[str, str] = {}
    _, ping0, _, _, _ = http_req(port, "GET", "/api/ping")
    build = ping0.get("build_id")
    for name in SAFENAME_CASES:
        try:
            state_bridge.safe_system_name(name)
            py_dec[name] = "allow"
        except ValueError:
            py_dec[name] = "reject"
        enc = urllib.parse.quote(name, safe="")
        body = {"name": "t"}
        if build:
            body["__build_id"] = build
        st, _ = http_json(port, "POST", "/api/lineup/" + enc, body,
                          origin=f"http://127.0.0.1:{port}")
        java_dec[name] = "reject" if st == 400 else ("allow" if st == 200 else f"http{st}")
    mismatches = [n for n in SAFENAME_CASES if py_dec[n] != java_dec[n]]
    for n in mismatches:
        print(f"  [PARITY FAIL] safeName {n!r}: Python={py_dec[n]} Java={java_dec[n]}（两端规则必须一致）")
    return mismatches


def read_local_bundle(bundle_arg: str) -> tuple[bytes, str, str]:
    bpath = Path(bundle_arg) if bundle_arg else LOCAL_BUNDLE
    if not bpath.is_file():
        return b"", "", ""
    b = bpath.read_bytes()
    ver, bhash = "", ""
    if not bundle_arg and LOCAL_META.is_file():
        lines = LOCAL_META.read_text(encoding="utf-8").splitlines()
        if lines:
            ver = lines[0].strip()
        if len(lines) > 1:
            bhash = lines[1].strip()
    return b, ver, bhash


def test_parser_parity(tmp: Path, bundle_path: Path, ver: str, bhash: str, java_runtime: tuple) -> None:
    sys.path.insert(0, str(HERE))
    import official_peak

    b = bundle_path.read_bytes()
    py_peak = official_peak.fetch_official_peak(bundle_bytes=b, version=ver, bundle_hash=bhash)

    # 选 10 个分布各处的真实精灵 id 做窄窗口对拍（避免全量几千只拖慢常规测试）
    texts = official_peak.extract_text_assets(b, set(official_peak.SPIRIT_TEXT_ASSETS))
    cands, _total = official_peak._scan_monsters(texts["monsters"], set(), 1, official_peak.SPIRIT_ID_MAX)
    assert len(cands) >= 20, f"官方包内扫描到的精灵太少: {len(cands)}"
    ids_sorted = sorted({int(getattr(m, "id", None) or (m.get("id") if isinstance(m, dict) else 0)) for m in cands} - {0})
    step = max(1, len(ids_sorted) // 10)
    picked = ids_sorted[::step][:10]
    lo, hi = min(picked), max(picked)
    known = sorted(set(range(lo, hi + 1)) - set(picked))
    py_spirits = official_peak.parse_spirit_bundle(b, ver, bhash, set(known), lo, hi)

    job_file = tmp / "java_parse_job.json"
    out_file = tmp / "java_parse_out.json"
    job_file.write_text(json.dumps({
        "bundle": str(bundle_path), "version": ver, "hash": bhash,
        "known": known, "min_id": lo, "max_id": hi, "out": str(out_file),
    }, ensure_ascii=False), encoding="utf-8")

    classes_dir, runtime_cp = java_runtime
    proc = subprocess.run(
        [str(JAVA), "-Dfile.encoding=UTF-8", "-cp", runtime_cp, "CrossContractRunner", "parse", str(job_file)],
        capture_output=True, text=True, timeout=180,
    )
    assert proc.returncode == 0, f"Java parse failed:\n{proc.stdout}\n{proc.stderr}"
    jv = json.loads(out_file.read_text(encoding="utf-8"))

    for k in ("count", "label", "ids"):
        for pk in ("ban", "limit", "semi_limit", "expert"):
            a, bb = py_peak["pools"][pk][k], jv["peak"]["pools"][pk][k]
            assert a == bb, f"pools.{pk}.{k} diff: {first_diff(a, bb)}"
    for ck in ("6", "10", "20", "35"):
        assert py_peak["cost_pools"][ck] == jv["peak"]["cost_pools"][ck], (
            f"cost_pools.{ck} diff: {first_diff(py_peak['cost_pools'][ck], jv['peak']['cost_pools'][ck])}"
        )
    assert py_peak["period"] == jv["peak"]["period"], f"period diff: {first_diff(py_peak['period'], jv['peak']['period'])}"
    assert py_peak["source_version"] == jv["peak"]["source_version"]
    assert py_peak["source_hash"] == jv["peak"]["source_hash"]
    print("  [OK] 巅峰池解析对拍：pools 4 档 / cost_pools 4 档 / period / source_version / source_hash 全等")

    assert py_spirits["total"] == jv["spirits"]["total"], (py_spirits["total"], jv["spirits"]["total"])
    assert py_spirits["candidates"] == jv["spirits"]["candidates"]
    ps_map = {s["id"]: s for s in py_spirits["spirits"]}
    js_map = {s["id"]: s for s in jv["spirits"]["spirits"]}
    assert set(ps_map) == set(js_map) and picked and set(picked).issubset(set(ps_map)), (
        f"spirit id sets differ: only_py={set(ps_map)-set(js_map)} only_java={set(js_map)-set(ps_map)}"
    )
    for sid in sorted(ps_map):
        a, bb = ps_map[sid], js_map[sid]
        # missing_skills 只在非空时落键，比较时统一成列表（缺省视为空）
        a_cmp = dict(a, missing_skills=a.get("missing_skills") or [])
        b_cmp = dict(bb, missing_skills=bb.get("missing_skills") or [])
        if a_cmp != b_cmp:
            raise AssertionError(f"spirit {sid} ({a.get('name')}) diff:\n" + first_diff(a_cmp, b_cmp))
    py_recs = {int(r["id"]): r.get("skill_ids") or [] for r in (py_spirits.get("recommendations") or [])}
    js_recs = {int(r["id"]): r.get("skill_ids") or [] for r in (jv["spirits"].get("recommendations") or [])}
    assert py_recs == js_recs, f"官方图鉴推荐技能对拍不一致:\n{first_diff(py_recs, js_recs)}"
    print(f"  [OK] 新增精灵解析对拍：{len(ps_map)} 只精灵（抽样 {picked[:4]}…）的 name/type/stats/soul_mark/skills/missing_skills 深度全等；推荐技能 {len(py_recs)} 条全等")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", default="", help="指定本地官方 ConfigPackage bundle 路径（默认用 dist 缓存）")
    args = ap.parse_args()

    for p in (JAVAC, JAVA, JSON_JAR, ANDROID_JAR):
        if not p.is_file():
            raise SystemExit(f"缺少构建工具: {p}")
    bundle_b, ver, bhash = read_local_bundle(args.bundle)
    bundle_ready = bool(bundle_b and (args.bundle or LOCAL_META.is_file()))

    passed = 0
    skipped = 0
    mismatches: list[str] = []
    try:
        with tempfile.TemporaryDirectory(prefix="seer_contract_test_") as td:
            tmp = Path(td)
            print("[1/4] 三端 edits 存储契约对拍...")
            py_res, launcher_res = test_python_and_launcher_edits(tmp)
            port, proc, jroot = compile_java_and_run_parity(tmp)
            test_java_contract._proc = proc
            try:
                test_java_edits_http(port, jroot, py_res, launcher_res)
                print("[2/4] 兜底白名单、safeName 边界、ping/warehouse-clear 契约与单次解码 HTTP 测试...")
                test_java_constants_and_safename(port, tmp)
                py_ping = test_python_bridge_contract(tmp)
                test_java_contract(port, jroot, py_ping)
                py_r4 = test_python_r4_contract(tmp)
                test_java_r4_contract(port, jroot, py_r4)
                mismatches.extend(test_safename_boundaries(port))
                print("  [..] Python 桥单次 URL 解码与精确路由 HTTP 测试...")
                test_python_bridge_single_decode(tmp)
                print("  [OK] Java / Python 含字面 %20/%25 文件名与路由精确匹配全部通过")
                passed += 2

                # 把 runner 的工作进程留着，直接用相同 classes 跑 parser parity
                classes_dir = tmp / "classes"
                runtime_cp = os.pathsep.join([str(classes_dir), str(JSON_JAR), str(ANDROID_JAR)])

                if bundle_ready:
                    print("[3/4] Python state_bridge json_only HTTP 测试...")
                    bundle_tmp_path = tmp / "official_config.bundle"
                    bundle_tmp_path.write_bytes(bundle_b)
                    # 在临时进程里跑 state_bridge 测试（脚本路径和变量通过 argv 传入）
                    code_file = tmp / "sb_worker.py"
                    code_file.write_text(_SB_WORKER_CODE, encoding="utf-8")
                    run = subprocess.run(
                        [sys.executable, "-X", "utf8", str(code_file), str(bundle_tmp_path), ver, bhash, str(HERE)],
                        capture_output=True, text=True, timeout=120,
                    )
                    assert run.returncode == 0, f"state_bridge worker failed:\n{run.stdout}\n{run.stderr}"
                    print("  [OK] Python /api/peak-refresh json_only 返回 ok+pools、不触发 HTML 重建、锁冲突 409")

                    print("[4/4] 同一真实官方 bundle 对拍 Python / Java 解析器...")
                    test_parser_parity(tmp, args.bundle and Path(args.bundle) or LOCAL_BUNDLE, ver, bhash,
                                       (classes_dir, runtime_cp))
                    passed += 2
                else:
                    skipped += 2
                    print("  [SKIP] [3/4] json_only 刷新 HTTP 测试：未找到本地缓存 bundle（可用 --bundle 指定）")
                    print("  [SKIP] [4/4] 官方 bundle 解析器对拍：未找到本地缓存 bundle（可用 --bundle 指定）")
            finally:
                try:
                    if proc.stdin:
                        proc.stdin.write("quit\n")
                        proc.stdin.flush()
                        proc.stdin.close()
                    proc.wait(timeout=15)
                except Exception:
                    proc.kill()
    except AssertionError as exc:
        print(f"\n契约对拍失败（PASS {passed} / SKIP {skipped}）：{exc}")
        return 1

    if mismatches:
        print(f"\n契约对拍失败：safeName 两端判定不一致 {len(mismatches)} 例：{', '.join(mismatches)}")
        return 1
    if skipped:
        print(f"\n部分用例跳过（SKIP {skipped}），不算全部通过（PASS {passed}）。"
              "bundle/meta 在位时本应全部执行。")
        return 2
    print(f"\n全部跨端契约对拍断言通过 ✓（PASS {passed}）")
    return 0


_SB_WORKER_CODE = r'''
import sys, threading, json
here, bundle_file, ver, bhash = sys.argv[4], sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, here)
import http.client, state_bridge, official_peak

b = open(bundle_file, "rb").read()
calls = {"html": 0}
def fake_html(*a, **kw):
    calls["html"] += 1
    return 0, "should-not-run"
state_bridge.run_peak_refresh = fake_html
srv = state_bridge.ThreadingHTTPServer(("127.0.0.1", 0), state_bridge.Handler)
port = srv.server_address[1]
t = threading.Thread(target=srv.serve_forever, daemon=True)
t.start()
try:
    orig_fetch = official_peak.fetch_official_peak
    official_peak.fetch_official_peak = lambda **kw: orig_fetch(bundle_bytes=b, version=ver, bundle_hash=bhash)
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    hdr = {"Content-Type": "text/plain", "Origin": "http://127.0.0.1:" + str(port)}
    c.request("POST", "/api/peak-refresh", json.dumps({"force": True, "json_only": True}), hdr)
    r = c.getresponse(); body = json.loads(r.read().decode("utf-8")); code1 = r.status
    assert code1 == 200 and body.get("ok") is True and body.get("mode") == "json", (code1, body)
    assert set(body["pools"]) == {"ban", "limit", "semi_limit", "expert"}, body["pools"].keys()
    assert set(body["cost_pools"]) == {"6", "10", "20", "35"}
    assert calls["html"] == 0, "json_only 不应调用桌面 HTML 重建"
    state_bridge.PEAK_UPDATE_LOCK.acquire()
    try:
        c2 = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c2.request("POST", "/api/peak-refresh", json.dumps({"json_only": True}), hdr)
        r2 = c2.getresponse(); r2.read(); assert r2.status == 409, r2.status
        c2.close()
    finally:
        state_bridge.PEAK_UPDATE_LOCK.release()
    c.close()
finally:
    srv.shutdown()
'''


if __name__ == "__main__":
    raise SystemExit(main())
