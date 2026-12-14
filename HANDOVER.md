# 交接文档

> 本仓库只包含电脑端（单文件网页 + Windows 桌面版）；手机端代码与产物不在仓库中。

更新：2026-12-14

## 一分钟了解项目

`seer-peak-pvp` 是《赛尔号：巅峰之战》的本地 PvP 资料库与配队工作台：Python 脚本负责抓取、整理、校验数据，单文件网页（约 17 MB）负责浏览与编辑，Windows 桌面版用 pywebview 包一层本地静态服务。

当前规模（以 `python scripts\doctor.py` 和 `references/catalog/*.json` 为准）：

- 深研名册 226 只，页面主列表 241 只（226 已录入 + 16 库添加 − 1 软删除）；全量图鉴 1204 只（ID 2987–4971，全部有魂印）。
- 体系 28 套、显式联动边 47 条、核心机制位 17 个、角色大类 6 个；相似定位组当前为 0 组（角色层迁移中）。
- SeerAPI 资料层覆盖 226 只：魂印各版本 283 条、技能 4439 条、图像 4249 张。

## 先读哪几份

1. `README.md`：功能、安装启动、界面操作、数据格式、构建命令、FAQ。
2. `STRUCTURE.md`：目录职责、数据真源、写入落点、本地服务与构建产物。
3. `SKILL.md`：给 Agent 用的数据口径、证据规则、体系速查、查询与维护命令。
4. `scripts/README.md`：脚本分类清单。

## 启动与日常命令

```powershell
# 启动本地固定目录服务并打开页面（http://127.0.0.1:8765）
python scripts\state_bridge.py

# 重建页面 → 校验 → 冒烟
python scripts\rebuild_view.py
python scripts\check_roster.py
python scripts\smoke_test.py        # 117 项；建议先 $env:PYTHONIOENCODING='utf-8'
```

Windows 桌面版是 `SeerPeak-win64.zip`（v1.0.3 见 Releases），默认端口 47821–47836；网页版服务默认 8765。`doctor.py` 检查环境与数据一致性。脚本参数见各脚本 `--help`。

## 数据真源与落点

| 改什么 | 真源 / 落点 | 注意 |
|---|---|---|
| 体系（成员、正文、连线、备注） | `references/systems/<体系名>.json` | `catalog/systems.json` 是 `merge_systems.py` 生成的聚合表，不要手改 |
| 阵容（12 主位 + 4 替补） | `references/lineups/<阵容名>.json` + `_index.json` | 不要放合集副本；页面通过 `/api/lineups` 现读，不内联进页面 |
| 精灵字段编辑（评级、备注、角色等） | `references/state/edits/<字段>/<id>.json` | 字段定义见 `catalog/editor_schema.json`；页面写，构建读 |
| 软删除 / 库添加 / 角色预设 | `references/state/view_deletions.json`、`view_library_adds.json`、`role_presets.json` | 同上 |
| 相似定位 / 被克制分组 | `references/roles/*.json`、`references/counters/*.json` | `pick_groups.py` 聚合到 `catalog/role_groups.json`、`counter_groups.json` 并生成 `state/view_*_adds.json` |
| 全量图鉴 / 魂印全文 / 资料层 | `data/bwiki/`、`data/seerapi/`、`data/derived/` | 脚本写、人只读 |
| 页面 | `references/spirit_synergy_view.html` | 构建产物，默认不备份旧页面；`build/`、`dist/` 下是硬链接副本 |

改完体系或页面后按顺序跑：`merge_systems.py` → `rebuild_view.py` → `check_roster.py` →（可选）`smoke_test.py`。

## 本地服务速览

`scripts/state_bridge.py` 只绑定 `127.0.0.1`，静态白名单只放 `references/` 与 `assets/`，写接口校验 `Origin` 与页面 `build_id`。主要端点：`/api/state/<name>`、`/api/state/edits`、`/api/lineups`、`/api/lineup/<阵容名>.json`、`/api/lineups-index`、`/api/ping`。页面在 `127.0.0.1`/`localhost` 下直接使用 `location.origin` 作为桥地址，`file://` 打开时会探测 8765–8774 并自动跳转。

桌面版另有 pywebview `js_api`（读写 `state/`、`systems/`、`lineups/`，导入导出等），默认端口 47821。两种模式不要同时写入同一目录。

## 已知问题与注意事项

- **角色层迁移中**：`role_groups.json` 的 `groups` 为空（0 组），`references/roles/` 目前是 `owner-<id>.json` 形式的单只定位文件。`pick_groups.py --write` 会重算 `view_role_adds.json`；在此之前 `check_roster.py` 可能报角色补充不同步、`view_role_adds.json` 与目录不同步，以及若干 `editor_schema` 里非可编辑精灵的编辑残留（当前本地数据会报 6 条硬错误）。这些是本地数据状态，不是文档或脚本语法问题；修数据按报错提示跑 `pick_groups.py --write` 或清理对应 state 文件。
- **浏览器临时态**：没有本地服务时（如直接 `file://` 且未启动桥），体系等改动只写 localStorage 并提示「本机暂存」，换域名或清缓存会丢；要落盘必须走固定目录服务或桌面版。
- **数据含个人内容**：`references/state/`（备注、编辑）与 `references/lineups/`（阵容）是真实使用数据，会随仓库公开；新增前留意隐私。
- **文档口径**：`SKILL.md` 的体系速查、计数与口径字符串被 `check_roster.py` 检查（体系名、「28 项」、「0 组」、「core_roles.json」、「data/seerapi/spirit_media.json」、「暂无已核实关联」）。改数据后同步更新，不要只改数据不改文档。
- **控制台编码**：中文 Windows 下 `smoke_test.py` 直接运行可能在打印结果时触发 GBK `UnicodeEncodeError`；设 `$env:PYTHONIOENCODING='utf-8'` 即可。
- **开发模式静态范围**：`desktop/exe/launcher.py` 在源码直跑时静态根是项目根，会暴露 `.git/`、`data/` 等本机目录；打包后静态根仅含 `app/`（`references/` + `assets/`）。不要把开发模式直接暴露到公网。
- **旧手机端**：`desktop/android/` 已从索引移除并写入 `.gitignore`。旧公开历史里可能仍能找到旧签名文件，不要复用其中的 keystore；若曾泄露应视为失效并轮换。
- **仓库内容**：`assets/`、`build/`、`dist/`、`references/spirit_synergy_view.html`、`desktop/android/`、`.workbuddy/` 等不入库；运行页面/脚本前需要本地存在 `assets/`，页面/资源可由脚本重建或另行获取。

## 不要做的事

- 不手改 `references/catalog/systems.json`、`counter_groups.json` 等聚合产物；改真源后重跑脚本。
- 不删 `references/state/`、`references/systems/`、`references/lineups/`；它们是重建时的数据来源。
- 不把旧的 `state/lineups.json`、`state/view_edges.json` 之类的合集快照加回来；页面只认单文件真源。
- 不在文档里写本机绝对路径、密钥或 token；不要提交 `references/state/` 之外的个人环境文件。
- 重建默认不生成 HTML 备份；临时对比可用 `--backup-dir`，用完即删，避免旧页面覆盖新存档。

## 关键文件

- 构建：`scripts/rebuild_view.py`（唯一入口）、`scripts/synergy_view_template.html`（页面源码）、`scripts/merge_systems.py`、`scripts/state_bridge.py`（网页版服务）。
- 校验：`scripts/check_roster.py`、`scripts/doctor.py`、`scripts/smoke_test.py`、`scripts/audit_mechanics.py`。
- 查询：`scripts/query.py`（`--full`、`--id`、`--system`、`--role`、`--media`）。
- 桌面：`desktop/exe/launcher.py`（pywebview 壳与打包入口）、`desktop/tools/`（自启动安装等）。
- 历史：此前 500 余行的逐轮交接流水账已精简；需要追溯可查 git 历史（例如 `git show 30da00d:HANDOVER.md`）。
