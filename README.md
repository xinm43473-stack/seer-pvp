# 赛尔号：巅峰之战 PvP 资料库

**端切换：** [电脑端说明](README-desktop.md) ｜ [手机端说明](README-mobile.md)

面向《赛尔号：巅峰之战》PvP 的本地资料库与配队工作台。电脑端页面、手机端页面、Android 壳与数据母库同处一个工程根目录，共用同一份 `seerdata/` 与 `assets/`。

## 目录

| 路径 | 内容 |
|---|---|
| `seerdata/` | **唯一数据母库**：体系、阵容、定位、对策卡、编辑状态（`state/`）、图鉴目录（`catalog/`），以及电脑端单文件页面构建产物 |
| `assets/` | 手机端页面源码与数据（`js/`、`css/`、`data/`）；共享图片素材 `seerapi/` 仅本地准备、不入库；`img/app-icon.png` 为脚本生成的 192×192 网页图标 |
| `android/` | Android 壳源码（`src/`、`res/`、`AndroidManifest.xml`）；签名证书 `seerpeak.jks` 仅本地自备、不入库 |
| `tools/` | 手机端数据构建、APK 打包、壳回归测试、文档配图脚本 |
| `scripts/` | 电脑端构建、抓取、校验脚本与本地服务 `state_bridge.py` |
| `data/` | 原始 / 派生数据（BWIKI、SeerAPI、derived） |
| `desktop/` | Windows 桌面版启动器与打包脚本 |
| `docs/images/` | 文档配图 |
| `index.html` | 手机端页面入口（预览、打进 APK 都用它） |

## 文档

- 总览：[HANDOVER（总交接）](HANDOVER.md) · [STRUCTURE（目录与数据流）](STRUCTURE.md) · [SKILL](SKILL.md)
- 电脑端：[README](README-desktop.md) · [HANDOVER](HANDOVER-desktop.md)
- 手机端：[README](README-mobile.md) · [HANDOVER](HANDOVER-mobile.md)

## 快速开始

```powershell
git clone https://github.com/xinm43473-stack/seer-pvp.git
cd seer-pvp
```

- **只预览手机端**：在根目录双击 `启动预览.bat`——只启动一个 `scripts\state_bridge.py`（`127.0.0.1:8765`），只打开手机端预览窗口（`/index.html`，Chrome 手机尺寸窗口），不再自动打开电脑端页面；两端仍读写同一份 `seerdata/`。
- **只开电脑端**：双击 `打开页面.bat`（等价 `python scripts\state_bridge.py`）。首次需先运行 `python scripts\rebuild_view.py` 生成 `seerdata/spirit_synergy_view.html`（构建产物，不入库）。
- **手机端打包**：按 [HANDOVER-mobile.md](HANDOVER-mobile.md) 在本地运行 `python tools\build_apk.py`（仅用户明确要求时打包）。

## 仓库不包含

- 图片素材：`assets/seerapi/`、`docs/images/raw/`（标注成品 `docs/images/annotated/` 已入库）；图标真源 `android/icon-source.png`（1024×1024），`assets/img/app-icon.png`（192×192）与各端启动图标/ICO 由 `tools/make_launcher_icon.py` 从真源生成，已入库。
- 签名密钥：`android/seerpeak.jks`（本地自备；打包密码通过环境变量 `SEERPEAK_STORE_PASS` / `SEERPEAK_KEY_PASS` 提供）。
- 构建产物与缓存：`dist/`、`build/`、`release/`、单文件页面、APK / exe / zip、`tools/.cache_*`。
- 个人运行数据：`seerdata/state/warehouse.json` 等账号仓库数据。

## 数据与贡献

阵容（`seerdata/lineups/`）、对策卡（`seerdata/counters/`）、定位（`seerdata/roles/`）、体系（`seerdata/systems/`）及精灵编辑数据（`seerdata/state/`）均随仓库同步；各目录的字段与真源关系见 [STRUCTURE](STRUCTURE.md)。修改后按对应端的自检命令验证。
