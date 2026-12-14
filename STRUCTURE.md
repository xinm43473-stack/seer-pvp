# 项目结构

这份文件只说明“东西放在哪、谁是源、改完该跑什么”。路径以仓库根 `seer-peak-pvp/` 为准。

## 顶层

```text
seer-peak-pvp/
├── SKILL.md                 # Agent Skill 入口：口径、速查、证据规则
├── README.md                # 使用与构建说明
├── STRUCTURE.md             # 本文件：目录职责与数据流向
├── 打开页面.bat              # 启动本地服务并打开页面
├── data/                    # 原始/派生数据（脚本写，人只读）
├── references/              # 数据目录、体系、阵容、可编辑状态、页面产物
├── scripts/                 # Python/Node 构建、抓取、校验脚本（扁平）
├── desktop/                 # Windows 桌面版启动器与打包脚本
├── assets/                  # 精灵/技能等本地图片资源
├── build/                   # 桌面版构建中间产物（含页面副本）
├── dist/                    # 桌面版发布目录与运行日志
```

## data/

| 目录 | 职责 | 是否手改 |
|---|---|---|
| `data/bwiki/` | BWIKI 全量图鉴：精灵、魂印、克制表 | 否，抓取/派生 |
| `data/seerapi/` | SeerAPI 结构化数据：六维、技能、魂印、资料 | 否，抓取/整理 |
| `data/derived/` | 派生数据：`spirit_library.json`、`soul_terms.json` 等 | 否，脚本生成 |

## references/

| 路径 | 职责 | 是否手改 |
|---|---|---|
| `references/systems/*.json` | **体系唯一真源**：一个体系一个文件，成员、核心/辅助/被克制、连线（`chain_edges`）、连线备注（`edge_meta`）、画布、正文全在里面 | 是；也可由页面保存 |
| `references/lineups/<阵容名>.json` | **阵容唯一真源**：一个阵容一个文件（12 主位 + 4 替补），文件名就是阵容名 | 是；页面保存 |
| `references/lineups/_index.json` | 只放列表顺序 `order` 与当前选中 `selected`，不复制阵容内容 | 页面保存 |
| `references/roles/*.json`、`references/counters/*.json` | 同定位 / 被克制分组，一个分组一个文件 | 是 |
| `references/state/` | 页面可编辑状态：精灵字段、软删除、库添加、定位/被克制补员 | 页面写，构建读 |
| `references/catalog/` | 名册、体系聚合、强度、编辑器 schema、巅峰池快照 | 部分是；`systems.json` 等是生成物 |
| `references/spirit_synergy_view.html` | 单文件前端构建产物（约 17 MB） | 否，重建生成 |

### 数据流向与落点

页面能改的东西，落点只有下面这些：

- 精灵字段编辑 → `references/state/edits/<字段>/<id>.json`（评级也是其中一个字段目录）
- 快捷特色词 → `references/state/role_presets.json`
- 主列表软删除 → `references/state/view_deletions.json`
- 从隐藏库加入主列表 → `references/state/view_library_adds.json`
- 相似定位补员 / 被克制补员 → `references/state/view_role_adds.json`、`references/state/view_counter_adds.json`（聚合表由 `pick_groups.py` 从 `references/roles|counter/` 生成）
- 体系（含连线） → `references/systems/<体系>.json`，一个体系一个文件
- 阵容 → `references/lineups/<阵容名>.json` + `_index.json`，一个阵容一个文件

`rebuild_view.py` 会把 `state/view_counter_adds.json` 和 `references/counters/owner-<id>.json` 按 mtime 双向合并（目录比 state 新就保留手改，否则以页面为准）再重建 `catalog/counter_groups.json`，所以“页面改的被克制”和“手改目录”都会生效，不会只在 state 里漂着。

不存在第二份全量快照：旧的 `state/lineups.json`、`state/view_edges.json` 都已删除。页面不再往 `localStorage` 存数据，也不再弹目录选择。

`references/catalog/systems.json` 是从 28 个单体系文件合并出的**聚合表**，只给查询、编辑器 schema 这类旧脚本读；它由 `scripts/merge_systems.py` 生成，不要手改。

### 本地服务

双击 HTML 不能读固定磁盘路径，所以本机服务可以随 Windows 登录静默启动（启动项 `SeerPeakStateBridge.vbs`，用 `desktop\tools\install_autostart.ps1` 安装/卸载；脚本本身留在仓库里，不再只存在于启动目录）。服务在时页面自动切到 `http://127.0.0.1:8765`，读写固定目录：

- `/api/state/<name>` → `references/state/`
- `/api/system/<name>`、`/api/system-delete/<name>` → `references/systems/`
- `/api/lineups`、`/api/lineup/<阵容名>.json`、`/api/lineups-index` → `references/lineups/`

手动启动：双击根目录 `打开页面.bat`（等于 `python scripts\state_bridge.py`）。

## scripts/

脚本保持扁平，是为了让 `python scripts/<name>.py` 和脚本之间的 `import systems_store` / `viewdata` 不因移动目录而断。完整清单与分类见 `scripts/README.md`。

日常只用到三条：

```powershell
python scripts\rebuild_view.py     # 重建页面（模板 + 现有 DATA + state/ + systems/）
python scripts\check_roster.py     # 一致性校验，提交前必跑
python scripts\smoke_test.py       # 无头浏览器冒烟测试
```

`build_synergy_view.py` 现在只是旧命令的兼容入口，内部直接转发 `rebuild_view.py`；旧全量实现已删除。

## 页面数据

`references/spirit_synergy_view.html` 内联一个 `DATA`：

- `nodes`：当前主列表；页面增删只改 `state/`，不直接改构建产物
- `library.spirits`：隐藏全量精灵库，“＋”选择器的数据源
- `systems` / `edges`：来自 `references/systems/`，构建时重算
- `editor.persisted`：从 `state/edits/<字段>/<id>.json` 聚合出的编辑覆盖层
- `deletions`：从 `state/view_deletions.json` 合并出的软删除标记
- `peak`：官方巅峰池快照（`catalog/peak_status.json`）
- 不内联阵容：页面启动时通过 `/api/lineups` 现读

### 巅峰池数据流

1. `python scripts/fetch_peak_pools.py` → 抓 `peak_pool` / `peak_expert_pool` / `peak_cost_pool`，写 `official_pool.json` 并生成 `peak_status.json`
2. `python scripts/build_peak_status.py` → 单独重整 `peak_status.json`（不联网）
3. `python scripts/weekly_peak_update.py --force` → 抓取 + 整形 + 重建页面；不加 `--force` 时只在最近一个周五 10:00 还没更新时执行
4. 页面左侧「巅峰池 MM-DD ↻」→ 本地服务 `/api/peak-refresh` → 执行第 3 步，完成后重载页面；不注册 Windows 任务计划

官网 SPA 接口有 403 反爬，抓取统一走 `seerapi` 官方资源。

## 构建产物

- `build/desktop/app/references/spirit_synergy_view.html`
- `dist/desktop/SeerPeak/_internal/app/references/spirit_synergy_view.html`

副本优先用硬链接指向 `references/spirit_synergy_view.html`，避免三份 17 MB 页面各占空间。`dist/` 目前只保留每周更新日志。
