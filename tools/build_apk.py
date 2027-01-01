#!/usr/bin/env python3
"""把单工程打成可安装的 Android APK。

这里不止塞静态页面，还把「页面 + 本地读写服务 + 种子数据（体系 / 阵容 / 编辑覆盖层）+ 精灵图」
一起打进包内，装到手机后离线可看、可改，改动落在应用私有目录，不再依赖电脑上的 8765。

用法::

    python tools/build_apk.py
    python tools/build_apk.py --jdk <jdk路径> --sdk-root <sdk路径>
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
APK = HERE.parent                     # 单工程：仓库根（index.html / assets / android 都在根下）
REPO = APK
PEAK = REPO                           # 数据目录 seerdata/ 也在根下
ANDROID = APK / "android"
BUILD = APK / "build" / "android"
DIST = APK / "dist"

MANIFEST = ANDROID / "AndroidManifest.xml"
SRC = ANDROID / "src"
RES = ANDROID / "res"
KEYSTORE = Path(os.environ.get("SEERPEAK_KEYSTORE", str(ANDROID / "seerpeak.jks")))

MIN_SDK = "24"
TARGET_SDK = "34"
BUILD_TOOLS = "34.0.0"
PLATFORM = "android-34"
KEY_ALIAS = os.environ.get("SEERPEAK_KEY_ALIAS", "seerpeak")
KEY_STORE_PASS = os.environ.get("SEERPEAK_STORE_PASS", "")
KEY_PASS = os.environ.get("SEERPEAK_KEY_PASS", KEY_STORE_PASS)

SEED_DIRS = ("systems", "lineups", "state")


def require_signing_password() -> None:
    if not KEY_STORE_PASS:
        raise SystemExit(
            "缺少签名密码：请先设置环境变量 SEERPEAK_STORE_PASS（keystore 密码；"
            "密钥密码与 keystore 密码不同时再设 SEERPEAK_KEY_PASS）。"
            "seerpeak.jks 是本地签名凭据，不入库、不随仓库分发。"
        )


def log(msg: str) -> None:
    print(f"[apk] {msg}", flush=True)


def redact(cmd: list[str]) -> str:
    shown: list[str] = []
    hide_next = False
    for token in cmd:
        if hide_next:
            shown.append("***")
            hide_next = False
        elif token in ("-storepass", "-keypass"):
            shown.append(token)
            hide_next = True
        elif token.startswith("pass:"):
            shown.append("pass:***")
        else:
            shown.append(token)
    return " ".join(shown)


def run(cmd: list[str], cwd: Path | None = None) -> None:
    shown = redact(cmd)
    log("$ " + shown)
    proc = subprocess.run(cmd, cwd=str(cwd) if cwd else None, text=True,
                          capture_output=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise SystemExit(f"命令失败（{proc.returncode}）：{shown}\n{proc.stdout[-3000:]}\n{proc.stderr[-3000:]}")


def as_cmd(exe: Path, *args: str) -> list[str]:
    if exe.suffix.lower() in (".bat", ".cmd"):
        return ["cmd", "/c", str(exe), *args]
    return [str(exe), *args]


def find_jdk(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit)
    env = os.environ.get("JAVA_HOME")
    if env and (Path(env) / "bin" / "javac.exe").is_file():
        return Path(env)
    for base in (REPO / ".buildtools" / "jdk",):
        for cand in sorted(base.glob("*/bin/javac.exe")):
            return cand.parent.parent
    raise SystemExit("找不到 JDK，请用 --jdk 指定")


def find_sdk(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit)
    for base in (REPO / ".buildtools" / "sdk",):
        if (base / "platforms" / PLATFORM).is_dir():
            return base
    raise SystemExit("找不到 Android SDK，请用 --sdk-root 指定")


def core_data() -> dict:
    text = (APK / "assets" / "data" / "core.js").read_text(encoding="utf-8")
    return json.loads(text[text.index("{"):text.rindex("}") + 1])


def copy_tree(src: Path, dst: Path, skip=(), skip_top=()) -> int:
    """复制整棵树，跳过文件名命中 skip 的条目 / 顶层名为 skip_top 的目录，返回字节数。"""
    total = 0
    for item in src.rglob("*"):
        rel = item.relative_to(src)
        if rel.parts and rel.parts[0] in skip_top:
            continue
        name = item.name
        if any(s in name for s in skip):
            continue
        target = dst / item.relative_to(src)
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, target)
        total += item.stat().st_size
    return total


def stage_www() -> None:
    www = BUILD / "assets" / "app"
    if www.exists():
        shutil.rmtree(www)
    www.mkdir(parents=True)
    shutil.copy2(APK / "index.html", www / "index.html")
    # assets/ 同时是双端共享素材根目录：seerapi 由 stage_media 放到 app/assets/seerapi
    #（页面素材前缀统一为 ../assets/，APK 内 /assets/** 直接落到 app/assets/**）。
    # skip_top 只排除顶层 seerapi（stage_media 单独打包）与顶层 icon 目录；
    # favicon/logo 位于 assets/img/app-icon.png，不在跳过名单内，随页面一并入包。
    size = copy_tree(APK / "assets", www / "assets", skip_top=("seerapi", "icon"))
    log(f"页面 {size / 1048576:.1f} MB")


def stage_media() -> None:
    # 与页面素材前缀 ../assets/seerapi/... 对齐：APK 内 /assets/** → app/assets/**
    media = BUILD / "assets" / "app" / "assets"
    if (media / "seerapi").exists():
        shutil.rmtree(media / "seerapi")
    media.mkdir(parents=True, exist_ok=True)
    api = APK / "assets" / "seerapi"  # 双端共享素材唯一真源
    total = 0
    for folder in ("pet_head", "pettype", "effecticon", "soulmark"):
        total += copy_tree(api / folder, media / "seerapi" / folder)
    ids = {str(n["id"]) for n in core_data()["nodes"]}
    body = media / "seerapi" / "pet_body"
    body.mkdir(parents=True)
    # 立绘只带主图鉴用到的 webp（png 原图近百 MB，手机端不需要）
    for p in (api / "pet_body").glob("*.webp"):
        if p.stem in ids:
            shutil.copy2(p, body / p.name)
            total += p.stat().st_size
    # 页面数据、资料更新与状态覆盖里实际引用到的立绘（更新精灵/体系成员等可能不在主图鉴），按名字补齐。
    # 注意：数据明确引用 png 时不能因为暂存目录已有同名 webp 就跳过，否则 APK 里该地址会 404。
    data_dir = BUILD / "assets" / "app" / "assets" / "data"
    refs = set()
    for js in data_dir.glob("*.js"):
        refs.update(re.findall(r"pet_body/([0-9]+\.(?:webp|png))", js.read_text(encoding="utf-8")))
    state_dir = PEAK / "seerdata" / "state"
    if state_dir.is_dir():
        for jp in state_dir.rglob("*.json"):
            try:
                refs.update(re.findall(r"pet_body/([0-9]+\.(?:webp|png))", jp.read_text(encoding="utf-8")))
            except OSError:
                continue
    for name in sorted(refs):
        dst = body / name
        src = api / "pet_body" / name
        if src.is_file() and not dst.exists():
            shutil.copy2(src, dst)
            total += src.stat().st_size
    log(f"精灵图 {total / 1048576:.1f} MB")

def stage_seed() -> None:
    """种子数据打成单个 zip：aapt2 不接受 assets 里的中文文件名（阵容名是中文）。"""
    assets = BUILD / "assets"
    tmp = BUILD / "seed-tmp"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    total = 0
    for name in SEED_DIRS:
        src = PEAK / "seerdata" / name
        if not src.is_dir():
            continue
        skip = (".bak", ".tmp", "README")
        # 仓库导入数据属于本机个人账号数据，不随安装包种子分发
        if name == "state":
            skip = skip + ("warehouse.json",)
        total += copy_tree(src, tmp / name, skip=skip)
    # 三端统一的 edits 字段白名单（LocalServer 从 root/catalog/editor_schema.json 读取）
    schema_src = PEAK / "seerdata" / "catalog" / "editor_schema.json"
    if schema_src.is_file():
        (tmp / "catalog").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(schema_src, tmp / "catalog" / "editor_schema.json")
    (tmp / "seed.json").write_text(
        json.dumps({"build": core_data().get("build")}, ensure_ascii=False, indent=2), encoding="utf-8")
    zpath = assets / "seed.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
        for item in tmp.rglob("*"):
            if item.is_file():
                zf.write(item, item.relative_to(tmp).as_posix())
    shutil.rmtree(tmp)
    log(f"种子数据 {total / 1048576:.1f} MB → {zpath.stat().st_size / 1048576:.1f} MB zip")


def manifest_version(text: str) -> tuple[int, str]:
    """版本号唯一真源是 AndroidManifest.xml，构建脚本不再另存一份。"""
    codes = re.findall(r'android:versionCode="(\d+)"', text)
    names = re.findall(r'android:versionName="([^"]*)"', text)
    if len(codes) != 1 or len(names) != 1 or not names[0].strip():
        raise SystemExit("AndroidManifest.xml 需要唯一的 versionCode / versionName 声明")
    return int(codes[0]), names[0]


def stage_manifest() -> tuple[Path, int, str]:
    text = MANIFEST.read_text(encoding="utf-8")
    version_code, version_name = manifest_version(text)
    out = BUILD / "AndroidManifest.xml"
    out.write_text(text, encoding="utf-8")
    log(f"版本 {version_name} ({version_code})")
    return out, version_code, version_name


def build(jdk: Path, sdk: Path) -> Path:
    os.environ["JAVA_HOME"] = str(jdk)
    os.environ["PATH"] = str(jdk / "bin") + os.pathsep + os.environ.get("PATH", "")
    javac = jdk / "bin" / "javac.exe"
    keytool = jdk / "bin" / "keytool.exe"
    bt = sdk / "build-tools" / BUILD_TOOLS
    d8 = bt / "d8.bat"
    aapt2 = bt / "aapt2.exe"
    zipalign = bt / "zipalign.exe"
    apksigner = bt / "apksigner.bat"
    android_jar = sdk / "platforms" / PLATFORM / "android.jar"
    for f in (javac, keytool, d8, aapt2, zipalign, apksigner, android_jar):
        if not f.is_file():
            raise SystemExit(f"缺少构建组件：{f}")

    if BUILD.exists():
        shutil.rmtree(BUILD)
    BUILD.mkdir(parents=True)
    DIST.mkdir(parents=True, exist_ok=True)

    manifest, version_code, version_name = stage_manifest()
    stage_www()
    stage_media()
    stage_seed()

    classes = BUILD / "classes"
    classes.mkdir()
    java_files = sorted(str(p) for p in SRC.rglob("*.java"))
    run([str(javac), "-source", "8", "-target", "8", "-encoding", "UTF-8",
         "-bootclasspath", str(android_jar), "-d", str(classes), *java_files])

    dex = BUILD / "dex"
    dex.mkdir()
    class_files = sorted(str(p) for p in classes.rglob("*.class"))
    if not class_files:
        raise SystemExit("javac 未产出 class 文件")
    run(as_cmd(d8, "--release", "--min-api", MIN_SDK, "--lib", str(android_jar),
               "--output", str(dex), *class_files))
    if not (dex / "classes.dex").is_file():
        raise SystemExit("d8 未产出 classes.dex")

    res_zip = BUILD / "res.zip"
    run([str(aapt2), "compile", "--dir", str(RES), "-o", str(res_zip)])
    unsigned = BUILD / "unsigned.apk"
    gen = BUILD / "gen"
    gen.mkdir()
    assets_dir = BUILD / "assets"
    run([str(aapt2), "link", "-o", str(unsigned), "-I", str(android_jar),
         "--manifest", str(manifest), "-A", str(assets_dir),
         "--java", str(gen), "--min-sdk-version", MIN_SDK, "--target-sdk-version", TARGET_SDK,
         "--version-code", str(version_code), "--version-name", version_name, str(res_zip)])

    with zipfile.ZipFile(unsigned, "a", zipfile.ZIP_DEFLATED) as zf:
        zf.write(dex / "classes.dex", "classes.dex")

    aligned = BUILD / "aligned.apk"
    run([str(zipalign), "-p", "-f", "4", str(unsigned), str(aligned)])

    require_signing_password()
    if not KEYSTORE.is_file():
        run([str(keytool), "-genkeypair", "-keystore", str(KEYSTORE), "-alias", KEY_ALIAS,
             "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
             "-storepass", KEY_STORE_PASS, "-keypass", KEY_PASS,
             "-dname", "CN=Seer Peak, OU=DSH, O=Local, L=Local, ST=Local, C=CN"])
    out = DIST / f"PVP图鉴-{version_name}.apk"
    run(as_cmd(apksigner, "sign", "--ks", str(KEYSTORE), "--ks-key-alias", KEY_ALIAS,
               "--ks-pass", "pass:" + KEY_STORE_PASS, "--key-pass", "pass:" + KEY_PASS,
               "--out", str(out), str(aligned)))
    run(as_cmd(apksigner, "verify", "--print-certs", str(out)))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jdk", default=None)
    ap.add_argument("--sdk-root", default=None)
    args = ap.parse_args()
    require_signing_password()
    start = time.time()
    jdk = find_jdk(args.jdk)
    sdk = find_sdk(args.sdk_root)
    log(f"JDK  {jdk}")
    log(f"SDK  {sdk}")
    out = build(jdk, sdk)
    log(f"完成 {out}  {out.stat().st_size / 1048576:.1f} MB  {time.time() - start:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

