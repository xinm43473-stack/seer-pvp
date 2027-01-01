# 项目结构

这份文件只说明“东西放在哪、谁是源、改完该跑什么”。电脑端与手机端共用同一个工程根目录，共用一份 `seerdata/` 数据母库与 `assets/` 图片素材。

## 顶层

```text
工程根目录/
├── index.html               # 手机端页面入口（预览 / 打进 APK）
├── 启动预览.bat              # 启动单服务 state_bridge.py，只打开手机端预览窗口
├── 打开页面.bat              # 只打开电脑端页面（复用或启动 8765 服务）
├── README.md                # 仓库总览
├── README-desktop.md        # 电脑端使用说明
├── README-mobile.md         # 手机端使用说明
├── HANDOVER.md              # 总交接
├── HANDOVER-desktop.md      # 电脑端开发交接
├── HANDOVER-mobile.md       # 手机端开发交接
├── STRUCTURE.md             # 本文件：目录职责与数据流向
├── SKILL.md                 # Agent Skill 入口：口径、速查、证据规则
├── seerdata/                # 唯一数据母库：体系/阵容/定位/对策卡/state/catalog + 电脑端页面产物
├── assets/                  # 手机端页面源码与数据（js/ css/ data/）+ 图片素材（seerapi/）；img/app-icon.png 为脚本生成的 192×192 网页图标
├── android/                 # Android 壳源码（src/ res/ AndroidManifest.xml 签名证书）
├── tools/                   # 手机端数据构建、APK 打包、壳回归、文档配图脚本
├── scripts/                 # 电脑端构建、抓取、校验脚本与本地服务 state_bridge.py（扁平）
├── data/                    # 原始/派生数据（bwiki、seerapi、derived，脚本写、人只读）
├── desktop/                 # Windows 桌面版启动器与打包脚本
├── docs/images/             # 文档配图（raw/ 与标注成品）
├── build/                   # 构建中间产物（不入库）
└── dist/                    # APK / 桌面版发布目录与运行缓存（不入库）
```

## data/

| 目录 | 职责 | 是否手改 |
|---|---|---|
| `data/bwiki/` | BWIKI 全量图鉴：精灵、魂印、克制表 | 否，抓取/派生 |
| `data/seerapi/` | SeerAPI 结构化数据：六维、技能、魂印、资料 | 否，抓取/整理 |
| `data/derived/` | 派生数据：`spirit_library.json`、`soul_terms.json` 等 | 否，脚本生成 |

## seerdata/

| 路径 | 职责 | 是否手改 |
|---|---|---|
| `seerdata/systems/*.json` | **体系唯一真源**：一个体系一个文件，成员、核心/辅助/被克制、连线（`chain_edges`）、连线备注（`edge_meta`）、画布、正文全在里面 | 是；也可由页面保存 |
| `seerdata/lineups/<阵容名>.json` | **阵容唯一真源**：一个阵容一个文件（12 主位 + 8 替补），文件名就是阵容名 | 是；页面保存 |
| `seerdata/lineups/_index.json` | 只放列表顺序 `order` 与当前选中 `selected`，不复制阵容内容 | 页面保存 |
| `seerdata/roles/*.json`、`seerdata/counters/*.json` | 同定位 / 被克制分组，一个分组一个文件 | 是 |
| `seerdata/state/` | 页面可编辑状态：精灵字段编辑（`edits/`）、软删除、库添加、定位/被克制补员、`spirit_updates.json`、`role_presets.json`、`peak_status.json` | 页面写，构建读 |
| `seerdata/catalog/` | 名册、体系聚合、强度、编辑器 schema、巅峰池快照 | 部分是；`systems.json` 等是生成物 |
| `seerdata/spirit_synergy_view.html` | 电脑端单文件前端构建产物（约 25 MB） | 否，重建生成 |

### 数据流向与落点

页面能改的东西，落点只有下面这些（电脑端页面与手机端预览写的是同一份文件）：

- 精灵字段编辑 → `seerdata/state/edits/<字段>/<id>.json`（评级、备注、技能、定位、分类、魂印、头像、种族标记等按字段分目录）
- 快捷特色词 → `seerdata/state/role_presets.json`
- 主列表软删除 → `seerdata/state/view_deletions.json`
- 从全量精灵库加入主列表 → `seerdata/state/view_library_adds.json`
- 相似定位补员 / 被克制补员 → `seerdata/state/view_role_adds.json`、`seerdata/state/view_counter_adds.json`（聚合表由 `pick_groups.py` 从 `seerdata/roles|counter/` 生成）
- 体系（含连线） → `seerdata/systems/<体系>.json`，一个体系一个文件
- 阵容 → `seerdata/lineups/<阵容名>.json` + `_index.json`，一个阵容一个文件
- 更新精灵资料 → `seerdata/state/spirit_updates.json`（服务端按合并规则写盘，见上表注）

`rebuild_view.py` 会把 `state/view_counter_adds.json` 和 `seerdata/counters/owner-<id>.json` 按 mtime 双向合并（目录比 state 新就保留手改，否则以页面为准）再重建 `catalog/counter_groups.json`，所以“页面改的被克制”和“手改目录”都会生效，不会只在 state 里漂着。

不存在第二份全量快照：旧的 `state/lineups.json`、`state/view_edges.json` 都已删除。页面不再往 `localStorage` 存数据，也不再弹目录选择。

`seerdata/catalog/systems.json` 是从单体系文件合并出的**聚合表**，只给查询、编辑器 schema 这类旧脚本读；它由 `scripts/merge_systems.py` 生成，不要手改。

### 本地服务（单服务双页面）

本项目只有一个本地服务 `scripts/state_bridge.py`（双击 `启动预览.bat` 或 `打开页面.bat` 启动），同时提供电脑端页面、手机端预览页与全部 `/api/*` 接口，读写同一份 `seerdata/`。也可随 Windows 登录静默启动（启动项 `SeerPeakStateBridge.vbs` 由 `desktop/tools/install_autostart.ps1` 生成，用 `pythonw.exe scripts\state_bridge.py --no-open` 常驻 8765）。服务在时页面自动切到 `http://127.0.0.1:8765`（被占用时按 `8765–8774` 顺延；`打开页面.bat` 会先扫描这一段端口复用已启动的服务，不重复起第二个进程）。

| 路径 | 落点 / 作用 |
|---|---|
| `/` | 302 → `/seerdata/spirit_synergy_view.html`（电脑端页面） |
| `/m`、`/mobile` | 302 → `/index.html`（手机端预览页） |
| `/api/state/<name>`、`/api/state/edits` | `seerdata/state/`、`seerdata/state/edits/`（用户存档写端点，带旧构建守卫，不符返回 409） |
| `/api/system/<name>`、`/api/system-delete/<name>`、`/api/lineup/<name>`、`/api/lineup-delete/<name>`、`/api/lineups-index` | `seerdata/systems/`、`seerdata/lineups/`（同属用户存档写端点，纳入旧构建守卫；Python 另有 DELETE `/api/lineup/<name>`、`/api/system/<name>`） |
| `/api/systems`、`/api/lineups` | 体系/阵容列表读取 |
| `/assets/*`、`/seerdata/*`（静态白名单） | `assets/`、`seerdata/`（`state/`、`lineups/`、`systems/`、`roles/`、`counters/` 已屏蔽，只能走接口；`catalog/` 为派生词表保留） |
| `/media/*` | 精灵图 / 属性图等按需缓存素材（Python 桥落 `dist/cache/media`，APK 壳落 `filesDir/media`） |
| `POST /api/rebuild` | 重新运行 `tools/build_data.py`，把最新页面 DATA 导出到 `assets/data/`；仅桌面预览 Python 桥声明 `rebuild` 能力位，APK 桥不提供、不调用 |
| 功能接口 | `/api/peak-refresh`、`/api/official-spirits`、`/api/warehouse/import`、`/api/warehouse-clear`、`/api/asset-cache`（`FEATURES` 白名单：两端共有 8 项一致，Python 桥另多 `rebuild`；这些 POST-only 端点被非 POST 访问返回 405「请使用 POST」） |

- 旧构建守卫：写请求在 JSON body 顶层带 `__build_id`/`__page_mtime`（空 body/DELETE 可回退 query `?__build_id=&__page_mtime=`，query 不落盘）；当前 build_id>0 时仅接受整数（非 bool/非浮点）或纯数字字符串，缺失/不匹配/非法 → 409「页面是旧构建（磁盘页面已更新），请先刷新页面再改」；落盘前剔除两个 stamp 字段。Python build_id=0 退回页面文件 mtime 比较，Java build_id=0 直接放行。`peak-refresh`/`rebuild`/`asset-cache`/`official-spirits`/`warehouse/import`/`warehouse-clear` 不纳入守卫。
- `spirit_updates.json` 服务端按 `scripts/state_merge.py` 的 `merge_spirit_updates` 规则与磁盘文件合并后原子写盘：`spirits` 按 id 取 `updated_at` 较新者；`meta` 非 dict 不参与合并（不报错）；`knowledge.element_types`/`term_owners` 元素统一 `str()`（`None`/空串跳过，保留 `"0"`/`"False"`），去重保序；时间戳解析两端对齐。其余 state 文件整对象覆盖。

## assets/

| 路径 | 职责 |
|---|---|
| `assets/js/`、`assets/css/` | 手机端页面源码（`core.js`、`shared.js`、`domain.js`、`spirit-link.js`、`page-*.js` 等） |
| `assets/data/` | 手机端构建数据（`core.js`、`library.js`、`effects.js` 等），由 `tools/build_data.py` 从 `seerdata/spirit_synergy_view.html` 生成 |
| `assets/seerapi/` | 双端共享图片素材唯一真源（不入库），电脑端页面与 APK 都读这一份 |
| `assets/img/app-icon.png` | 脚本生成的 192×192 网页图标（已入库）：手机端页面 logo/favicon，电脑端页面 favicon 重建时由 `rebuild_view.py` 内联；唯一真源 `android/icon-source.png`（1024×1024），`tools/make_launcher_icon.py` 同步生成 Android 启动图标、本文件与 `desktop/exe/seerpeak.ico` |

## scripts/

脚本保持扁平，是为了让 `python scripts/<name>.py` 和脚本之间的 `import systems_store` / `viewdata` 不因移动目录而断。完整清单与分类见 `scripts/README.md`。

日常只用到三条：

```powershell
python scripts\rebuild_view.py     # 重建页面（模板 + 现有 DATA + state/ + systems/）
python scripts\check_roster.py     # 一致性校验，提交前必跑
python scripts\smoke_test.py       # 无头浏览器冒烟测试
```

`build_synergy_view.py` 现在只是旧命令的兼容入口，内部直接转发 `rebuild_view.py`；旧全量实现已删除。

## 手机端预览与打包

- 预览：`启动预览.bat` 用同一个 8765 服务只打开 `http://127.0.0.1:8765/index.html`（Chrome 手机尺寸窗口，不自动打开电脑端页面；电脑端页面走 `打开页面.bat`），写盘落到同一份 `seerdata/`。
- 数据重建：电脑端页面有改动后，桌面预览里弹窗点「更新资料」→ `POST /api/rebuild` → `tools/build_data.py` 重新导出 `assets/data/`；APK 桥无 `rebuild` 能力位，不弹该弹窗、不请求该接口。
- 打包：`python tools\build_apk.py`（仅用户明确要求时）把 `index.html` + `assets/` 拷进 `build/android/assets/app/`，共享素材拷贝到 `build/android/assets/app/assets/seerapi/`，并从 `seerdata/{systems,lineups,state}` 打 `seed.zip`（跳过 `warehouse.json`）。真机运行时由 APK 内置 `LocalServer` 提供 `/`、`/assets/*`、`/media/*` 与 `/api/*`。

## 页面数据

`seerdata/spirit_synergy_view.html` 内联一个 `DATA`：

- `nodes`：当前主列表；页面增删只改 `state/`，不直接改构建产物
- `library.spirits`：全量精灵库，“＋”选择器的数据源；`library.adds` 是巅峰池自动并入与补入的 id
- `systems` / `edges`：来自 `seerdata/systems/`，构建时重算
- `editor.persisted`：从 `state/edits/<字段>/<id>.json` 聚合出的编辑覆盖层
- `deletions`：从 `state/view_deletions.json` 合并出的软删除标记
- `peak`：官方巅峰池快照（`seerdata/catalog/peak_status.json`）
- 不内联阵容：页面启动时通过 `/api/lineups` 现读

### 巅峰池数据流

1. `python scripts/weekly_peak_update.py --force` → 依次调用 `fetch_peak_pools.py`（内部先走 `official_peak.py` 抓官方 Unity CDN ConfigPackage：禁止 / 2ban / 3ban / 专家禁 / 竞技点，官方不可用时回退 SeerAPI）→ `build_peak_status.py` 重整为 `peak_status.json`（不联网）→ `rebuild_view.py` 同步 `DATA.peak` 并重建页面；不加 `--force` 时只在最近一个周五 10:00 还没更新时执行
2. 页面左侧「巅峰池 MM-DD ↻」→ 本地服务 `/api/peak-refresh` → 执行上述更新链路，完成后重载页面；不注册 Windows 任务计划

官网 SPA 接口有 403 反爬，巅峰池统一走官方 Unity CDN ConfigPackage；新增精灵查询 `/api/official-spirits` 同样官方 CDN 优先、SeerAPI 回退。

## 构建产物

- `seerdata/spirit_synergy_view.html`（工作树内唯一页面产物，无常驻副本）
- 桌面 EXE 打包后，包内页面位于 `_internal/app/seerdata/spirit_synergy_view.html`，编辑器字段白名单在 `app/seerdata/catalog/`；工作树内不存在 `build/desktop`、`dist/desktop` 常驻副本

打包/重建时由 `rebuild_view.py` 的 `_link_or_copy`（不可硬链接则回退复制）把页面与 `peak_status.json` 同步到打包副本目录，**不要手改副本**。`dist/desktop/SeerPeak/` 是 Windows 桌面版打包产物（exe + `_internal`），`dist/logs/` 存每周更新日志；桌面 exe 未按最新页面重新打包时仍是旧版，需按指令运行 `pwsh desktop\exe\build_exe.ps1`。
