# 项目总交接文档（赛尔号：巅峰之战 PvP 资料库）

> 更新：2027-01-01 目录合并重构（电脑端与手机端合为一个工程根，本地旧 `references/` 目录并入 `seerdata/`；远端 GitHub 仓库数据目录仍为 `seer-peak-pvp/references/`，代码兼容两种目录名；单服务 8765 同时提供电脑端页面与手机端预览）。本文是仓库总入口，只写接手先要弄清的平台、目录、真源、构建与当前状态；详细口径、模块和坑以两端交接文档为准：
> - 手机端：[`HANDOVER-mobile.md`](HANDOVER-mobile.md)
> - 电脑端：[`HANDOVER-desktop.md`](HANDOVER-desktop.md)
> - 电脑端结构：[`STRUCTURE.md`](STRUCTURE.md)
> - 使用说明：[`README.md`](README.md)（总览）、[`README-mobile.md`](README-mobile.md)（手机端使用指南）、[`README-desktop.md`](README-desktop.md)（电脑端使用说明）

## 1. 项目是什么

《赛尔号：巅峰之战》PvP 的本地资料库与配队工作台，包含两套并行的使用端：

- **手机端**：Android 安装包，离线可看可改，适合手机随时查图鉴、组阵容、编体系。
- **电脑端**：Windows 桌面程序和浏览器页面，适合大屏整理、编辑、批量维护与打包分发。

两端都读取本地数据、可离线运行，不依赖在线服务器；账号仓库数据只由使用者自己临时导入，不随项目分发。程序不上应用商店、不盈利，版权与分发边界见 §8。

## 2. 平台与技术栈

| 端 | 目标平台 | 形态 | 主要技术 |
|---|---|---|---|
| 手机端 | **Android** | APK 安装包 | Java Android 壳（`android/src/com/seerpeak/mobile/`）+ WebView + 本地 HTTP 服务 `LocalServer`；页面为原生 HTML / CSS / JavaScript，无 React / Vue / Flutter / uni-app |
| 电脑端 | **Windows** | 单文件网页 + 桌面程序 + 浏览器预览 | 原生 HTML / CSS / JavaScript 单文件页面；Python 本地服务 `scripts/state_bridge.py`；Windows 桌面启动器 `desktop/exe/launcher.py`（pywebview） |
| 构建工具 | Windows 本机 | 命令行脚本 | Python（抓取、构建、校验、APK 打包）、Node.js（魂印/技能等数据构建与回归）、JDK 17 + Android SDK（仅打包 APK 时需要） |

- 手机端包名 `com.seerpeak.mobile`：`android/AndroidManifest.xml` 当前为 `versionName="1.0.5-alpha"`、`versionCode="12"`（Manifest 不擅自回退；是否发版仍待用户明确出包指令）。最近已出包版本以用户记录为准：`1.0.4-alpha` / versionCode 11。`minSdk 24` / `targetSdk 34`，固定竖屏。
- 电脑端不是用 Android 或 Electron 套壳；它是本地静态 HTML 页面 + Python 服务 + pywebview 桌面窗口。
- 两端界面逻辑同源但页面文件各有一份：手机端在 `assets/js/` 分文件，电脑端内联进 `scripts/synergy_view_template.html` 构建为单文件页面。改公共口径时注意按两端交接文档同步。

## 3. 目录结构

```text
工程根目录/（单一工程根）
├── index.html                 # 手机端页面入口（预览 / 打进 APK）
├── 启动预览.bat / 打开页面.bat  # 启动单服务 state_bridge.py（8765）
├── README.md / HANDOVER.md / STRUCTURE.md / SKILL.md
├── README-desktop.md / HANDOVER-desktop.md      # 电脑端文档
├── README-mobile.md / HANDOVER-mobile.md        # 手机端文档
├── seerdata/                  # 唯一数据母库（电脑端与手机端共用）
│   ├── systems/ lineups/ roles/ counters/       # 体系/阵容/定位/对策卡
│   ├── state/                 # 编辑覆盖层 edits/、PVP 列表、spirit_updates 等可编辑状态
│   ├── catalog/               # 名册、schema、巅峰池快照等生成物
│   └── spirit_synergy_view.html                 # 电脑端单文件页面（构建产物，不入库）
├── assets/                    # 双端共享
│   ├── js/ css/ data/         # 手机端页面源码与构建数据
│   ├── img/app-icon.png        # 网页图标 192×192（脚本从图标真源生成，已入库）
│   └── seerapi/               # 图片素材唯一真源（不入库）
├── android/                   # Android 壳（src/、res/、icon-source.png 图标真源、AndroidManifest.xml、签名证书不入库）
├── tools/                     # 手机端 build_data / build_apk / 壳回归 / 配图脚本
├── scripts/                   # 电脑端构建、抓取、校验脚本与本地服务 state_bridge.py
├── data/                      # 原始与派生数据（脚本写）
├── desktop/                   # Windows 启动器与打包脚本（EXE 暂不管）
├── docs/images/               # 文档配图
├── build/                     # 构建临时产物（不入库）
└── dist/                      # APK / 桌面版产物与缓存（不入库）
```

## 4. 启动与常用入口

### 手机端

- 源码预览（与电脑端共用同一个 8765 服务，读写同一份 `seerdata/`）：

```powershell
cd 工程根目录
python scripts\state_bridge.py            # 或双击 启动预览.bat
# 手机端预览：http://127.0.0.1:8765/index.html
# 电脑端页面：http://127.0.0.1:8765/seerdata/spirit_synergy_view.html
```

- APK 调试/打包（仅用户明确要求时）：

```powershell
cd 工程根目录
python tools\build_apk.py
# 产物：dist\PVP图鉴-<versionName>.apk + .idsig
```

- 真机使用时页面由 APK 内置 `LocalServer` 提供，不依赖电脑上的 8765 服务。

### 电脑端

- 浏览器版：双击根目录 `打开页面.bat`（等价 `python scripts\state_bridge.py`），固定监听 `127.0.0.1:8765`；根目录 `启动预览.bat` 只打开手机端预览窗口（不自动打开电脑端页面）。
- 桌面版：`dist/desktop/SeerPeak/SeerPeak.exe`；重新打包运行 `pwsh desktop\exe\build_exe.ps1`（仅用户明确要求时）。
- 不要把多个实例同时绑到 8765；测试必须使用独立端口和独立数据目录，避免污染用户 `seerdata/state/`。

## 5. 数据真源与共享素材

- **电脑端数据母库**：`seerdata/`。
  - 体系：`systems/*.json`（一体系一文件）；阵容：`lineups/<名称>.json`（一阵容一文件）。
  - 同定位/对策卡：`roles/*.json`、`counters/*.json`。
  - 可编辑状态：`state/`（精灵编辑、软删除、库添加、角色补员等）。
  - 单文件页面：`seerdata/spirit_synergy_view.html` 是构建产物，不手改。
- **手机端数据**：由电脑端页面经 `tools/build_data.py` 生成 `assets/data/{core,library,effects}.js`、`manifest.json` 等；魂印/技能补充数据分别由 `tools/build_*.py`、`tools/build_*.mjs` 生成。
- **双端共享图片素材与图标**：图片素材唯一真源是根目录 `assets/seerapi/`；图标唯一真源是 `android/icon-source.png`（1024×1024）。`tools/make_launcher_icon.py` 从该源图单向派生 Android 各密度 `res/mipmap-*/ic_launcher.png`、`assets/img/app-icon.png`（192×192，页面 favicon/apple-touch/logo）与 `desktop/exe/seerpeak.ico`（多尺寸 ICO）；换图标只改源图后重跑该脚本，不要手改产物。旧电脑端图标目录 `assets/icon/` 已删除。
  - 手机端打包会把 `assets/seerapi/{pet_head,pet_body,pettype,effecticon,soulmark}` 复制进 APK 的 `assets/app/assets/seerapi/`；运行时 `LocalServer` 把 `/assets/` 映射到包内 `app/assets/`（`/` 映射 `app/index.html`）。
  - 电脑端 `state_bridge.py` 直接以工程根目录为根提供 `/assets/`、`/seerdata/` 静态文件；EXE 启动器的包内数据目录为 `app/seerdata/`，不在本次重构范围内。
  - 改素材只改 `assets/` 一处，不要在别处另放实体文件。
- **电脑端运行期读取口径（2027-01-01 统一）**：网页版本地服务（`STATE_BRIDGE`）与桌面壳启动时都直接读 `seerdata/` 下的同一份文件，读完以磁盘为准整体替换内存状态，不再拿 localStorage 旧副本去合并：
  - `state/edits`（聚合快照）、`state/view_deletions.json`、`state/view_library_adds.json`、`state/view_role_adds.json`、`state/view_counter_adds.json`、`state/role_presets.json`、`state/spirit_updates.json`（与手机端 `core.js` 读取列表一致；`state/peak_status.json` 与手机端 `loadPeakOverride`、桌面壳 `read_peak` 同口径优先于内联 `DATA.peak`）；
  - `systems/*.json` 全部体系文件整体载入（替换内联 `BASE_SYSTEMS`，连线按各体系 `chain_edges/edge_meta` 重算），不再只补缺不更新；桌面壳目录为空时先保留内联并照旧迁移落盘；
  - 页面状态类 localStorage 键（`EDIT_KEY/DEL_KEY/SYS_KEY/LIB_KEY/ROLE_KEY/COUNTER_KEY/EDGE_KEY`、`spirit_updates` 副本）仅在**未连接本地服务且非桌面壳**时作离线兜底；连上磁盘后会被清理且不再回写（桌面壳例外保留 `systemState.delete` 体系删除墓碑）。主题/缩放/开关等界面偏好仍可放 localStorage。
  - 巅峰池 `weekly_peak_update.py` 重建后会同步 `catalog/peak_status.json` → `state/peak_status.json`，避免运行期读到旧快照。
- **魂印官方事实表**：`data/seerapi/soulmarks_official.json` → `node tools/build_soul_official.mjs` 同时生成 `assets/data/soul_official.js` 与电脑端 `soul_official_compact.json`，不要只改一边。

## 6. 当前状态（2027-01-01）

- **APK 产物**：当前 `dist/` 下只有 `cache/`（巅峰池 bundle 缓存等）与 `logs/`，**没有 APK 产物**（发布包已被清理，包名/大小以实际 `dist/` 为准，不要在文档里虚构已出包版本）。Manifest 为 `1.0.5-alpha` / versionCode 12，是否出包待用户明确指令；最近已出包版本以用户记录为准：`1.0.4-alpha` / versionCode 11。旧包曾采用 `assets/apkmedia/` 素材布局（历史记录，现行 staging 结构见下）。
- **手机端源码状态**：`index.html` 缓存版本串以 `python tools/cache_ver.py --check` 输出为准（当前 `0101gu`，共 24 处引用）；不要手动改 `index.html` 版本串。源目录中累计的未打包改动（新精灵远端兜底、数据重建、仓库同步修复、更新精灵本地头像缓存与运行时知识层修复等）详见 `HANDOVER-mobile.md` §1。未收到用户明确打包指令时不要自动打包。
- **2026-12-26 无内置素材试用方案已回退（2026-12-27）**：曾试做“APK 不带原始素材、只带清单按需下载缓存”，用户要求撤回后已完整恢复：
  - 已删除 `MediaCache.java`，移除 `LocalServer` 的 `/api/media/status`、`/api/media/sync`、`media-cache` 特性与静态缓存分支；
  - 移除 `core.js` / `shared.js` / `page-detail.js` / `page-more.js` 的素材缓存与相关兜底接线，并还原 `build_apk.py` 的 `stage_media()`；
  - 还原 `TestServer.java` 的素材测试与 `index.html` 的 `1218db`；
  - `dist` 已用原备份覆盖恢复（SHA-256 `C77086A0C4038FC88B74062B8E4849DA30134B6DCB72E433D6A233FE4EA588E7`）；共享素材真源 `assets/seerapi` 完好。
  - 以后不要按“无内置素材 + 运行时下载”理解当前代码；若重新尝试，需要作为独立方案另开分支或先征得用户同意。
- **电脑端**：页面为 `seerdata/spirit_synergy_view.html` 构建产物（构建时间/大小以实际文件与 `rebuild_view.py` 输出为准）；仓库同步按合并口径：体系/阵容同名跳过、不同内容新增，相似定位/对策卡/定位标签合并远端新增、保留本机独有分组/成员/备注。桌面 exe 尚未按最新页面重新打包。电脑端本地 `seerdata/state/` 可能含用户个人编辑/仓库数据，属于运行数据，不要提交、回滚或外泄。
- **已确认的产品约束**：
  - 不上应用商店、不盈利；第三方素材/数据来源与协议边界需保留说明。
  - 不恢复已删除的新手拖拽引导/全屏遮罩引导。
  - 未经用户明确指令不自动打包 APK / exe；Manifest 已预先到 versionCode 12 / `1.0.5-alpha`，是否发版待用户确认（不擅自回退 Manifest）；版本号默认每次迭代 +0.0.1，用户指定时严格按指定值。
  - 不把个人测试账号、密码、`warehouse.json` 写进源码、文档或安装包。

## 7. 构建与验证速查

### 手机端

```powershell
cd 工程根目录
python tools\cache_ver.py --check        # 检查缓存版本串
node tools\check_soul_boss.js            # 魂印 boss/内联词条判定回归
python tools\audit_systems.py            # 体系 JSON 自检
node --check assets\js\*.js              # 逐个检查 JS（PowerShell 可循环）
# 改 JS/CSS 后推进缓存版本串：
python tools\cache_ver.py --bump
# 打包（仅用户明确要求）：
python tools\build_apk.py
```

- 数据重建顺序、打包环境、签名变量见 `HANDOVER-mobile.md` §9。
- 跨端契约对拍：`python scripts\test_cross_end_contract.py`（临时目录/临时端口，不碰运行中服务）；壳回归：`tools/test_server` 使用构建产物启动同一 `LocalServer` 跑接口测试，应以 `ALL PASS` 结束。

### 电脑端

```powershell
cd 工程根目录
python scripts\rebuild_view.py      # 重建单文件页面并同步桌面副本
python scripts\check_roster.py      # 一致性与 schema 校验
python scripts\smoke_test.py        # 无头浏览器冒烟（断言数以脚本当前输出为准）
python scripts\doctor.py --json     # 全量体检，ok=true 再看结果
```

- 改动顺序固定：模板/数据改动 → `rebuild_view.py` → `check_roster.py` → `smoke_test.py` → `doctor.py`；数字与告警以最新输出为准，不沿用旧数字。

## 8. 隐私、分发与版权边界

- 仓库**不收录**：图片素材 `assets/seerapi/`、原始截图、签名密钥、`dist/`、`build/`、`release/`、单文件页面、APK/exe/zip、`tools/.cache_*`、个人 `warehouse.json` 等运行数据。
- 打包前检查 `seed.zip`：会自动跳过 `state/warehouse.json`，但当前本机的阵容/体系/编辑仍会被带入种子；对外分发前确认是否适合公开，清理测试账号与个人仓库残留。
- 第三方来源与致谢（SeerAPI、SeerAPI/seer-unity-assets、BWIKI、坚果、聿聿、B 站 UP「颤于不是鳝鱼」及相关吧友）必须保留，不删除来源说明。
- 文档分层不要混：`README.md` 面向使用者，`HANDOVER.md` 面向开发者接手，`STRUCTURE.md` 写目录职责；不要把开发细节、版本号、测试账号写进用户使用说明。

## 9. 接手先看这几条

1. 所有命令都在工程根目录下执行：电脑端脚本在 `scripts/`，手机端构建在 `tools/`，壳源码在 `android/`，布局与手机端页面在 `assets/`，数据母库在 `seerdata/`。目录合并前的旧双目录结构（本地空 `apk/`、本地 `seer-peak-pvp/`）已废弃，不要恢复。注意：远端 GitHub 仓库数据路径为 `seer-peak-pvp/references/`（2027-01-01 联网核实），本地单根为 `seerdata/`，两端代码兼容 `references` / `seerdata` 两种目录名。
2. 动页面/数据前先读对应端 `HANDOVER.md`；改魂印解析后由 `scripts/rebuild_view.py` 构建期把 `shared.js` 解析段注入桌面页面（模板内是占位符，不要手改），改完需重建 `seerdata/spirit_synergy_view.html` 并跑 `node tools/check_soul_boss.js` 回归。
3. 不要把 `build/`、`dist/` 或历史调试副本当真源；真源是源码目录与 `seerdata/`。
4. 用户未明确要求打包时，只改源码与文档，不自动构建 APK / exe。
5. 不主动恢复已否定功能（新手遮罩引导、无内置素材下载方案）；涉及跨端改动先说明方案，再按用户选择执行。