# 电脑端交接文档（原 seer-peak-pvp，已并入单工程根）

**端切换：** 电脑端（当前） ｜ [手机端交接文档](../HANDOVER-mobile.md) ｜ [仓库总交接](../HANDOVER.md)

> 更新：2026-12-27。本文只写接手必需的事实、数据真源、改动流程与坑；完整功能说明看 `README.md`，目录与数据流看 `STRUCTURE.md`，脚本分类看 `scripts/README.md`，给 AI 用的口径看 `SKILL.md`。
> 本文件记录电脑端（单文件网页 + Windows 桌面版）开发口径；手机端见 `HANDOVER-mobile.md`，两端口径与目录见 `STRUCTURE.md`。
> 文档不写本机绝对路径、账号密码或 token。数字以 `scripts/doctor.py` 和实际数据为准。

## 1. 当前状态（2026-12-25 22:50 实测）

- 深研名册 / 页面主表：**226 只**（`doctor.py` PASS）。这是 `DATA.nodes` 名册口径；页面运行时列表还要叠加 `state/view_library_adds.json` 补入与 `view_deletions.json` 软删除——2026-12-25 傍晚实测页面显示「共 238 只」（226 − 1 只软删除 3398 + 13 只补入），属正常状态叠加，不是数据错误。
- 体系：**28 个**（另有 8 个未进展示顺序的体系会按文件名排到最后）；魂印名词条数与分档以 `data/derived/soul_terms.json` 的 `stats` 为准；魂印标签覆盖库内 **1597 只**（页面 226 只全覆盖）；属性图标映射 **118 种**；六维与技能字段一致。
- 全量精灵库：**4952 只**都有技能（`data/derived/spirit_library.json`，ID 1–13311，其中 1608 只有魂印）；其中 3748 只不在图鉴主列表，查询与精灵库仍可查、可拉入主列表。
- 巅峰池：**118 只**，来源为官方 Unity CDN ConfigPackage（`seerdata/catalog/peak_status.json`；赛程 2026-12-11 ~ 2027-01-08，快照抓取于 2026-12-21）。
- 页面构建：`seerdata/spirit_synergy_view.html` 的构建时间与大小以实际文件为准（构建产物，不手改）。
- 校验基线：`doctor.py --json`、`check_roster.py`、`smoke_test.py` 的通过/告警项与断言数以脚本最新输出为准，不沿用旧的 PASS/125 之类计数。
- **仓库同步口径（2027-01-01）**：页面从 git tree 自动识别数据目录前缀（`ensureRepoRoot/repoDetectPrefix`，兼容 `seerdata/` 与 `references/` 两种目录名），不再写死 `seerdata/...`；现行合并规则：体系/阵容同名跳过、不同内容新增；相似定位/对策卡合并远端新增，保留本机独有分组/成员/备注（远端只补缺成员与字段，本机墓碑成员若远端仍可见则解除隐藏；单文件失败只用已成功部分合并，不用残缺集合清空本机）；定位/分类标签按字符串并集合并。旧的「整份替换 + 覆盖确认弹窗」口径已废弃。
- 接手时的已知状态：
  - `seerdata/state/` 有用户本地编辑、个人阵容与个人仓库数据（属于运行数据，不是源码）；工作区出现 `seerdata/state/**`、`seerdata/lineups/**` 等 dirty 是常态，不要回滚、提交或外泄账号信息；个人仓库 `warehouse.json` 仅在存在时使用。
  - 桌面 exe（`dist/desktop/SeerPeak/SeerPeak.exe`）未按最新页面重新打包，仍是旧版；**未收到用户明确打包指令时不要自动构建 APK/exe**。Manifest 当前为 versionCode 12 / `1.0.5-alpha`，是否发版待用户确认（不擅自回退）。需要发布时按指令运行 `pwsh desktop\exe\build_exe.ps1`。
  - `check_roster.py` 若出现 `edits id 4977 / 4978 is not an editable spirit`，说明本地新精灵编辑文件超出页面 schema，先确认是否为预期新精灵数据，再重建/同步，不要直接删除；若出现 `view_role_adds.json 与目录不同步`，按上面第 1 节跑 `pick_groups.py --write` / `rebuild_view.py` 同步即可。
  - 其他会话可能同时改模板、`scripts/editor_schema.py`、`desktop/exe/dialogs.py` 等；动手前先 `git diff` / 读现状，不要覆盖未提交改动。

## 2. 启动与入口

- 浏览器版：双击根目录 `打开页面.bat`（等价 `python scripts\state_bridge.py`），固定服务 `127.0.0.1:8765`，页面自动切到本地服务读写 `seerdata/`。
- 画面文件：`seerdata/spirit_synergy_view.html`（构建时间与大小以实际文件为准，**构建产物，不要手改**）。
- 桌面版：Windows `SeerPeak-win64.zip`（版本以 Releases 页实际发布为准，文档不写死版本号）；`desktop/` 是启动器与打包脚本，pywebview `js_api` 占 `47821–47836`，与 `state_bridge` 的 8765 是两条写通道，不要同时开两份写同一状态。
- 开机自启用 `desktop\tools\install_autostart.ps1` 管理 `SeerPeakStateBridge.vbs`。
- **双端共享素材与图标（2027-01-01 单工程合并后）**：图片素材唯一真源在根目录 `assets/seerapi/`；图标唯一真源是 `android/icon-source.png`（1024×1024），`tools/make_launcher_icon.py` 从该源图生成 Android 各密度启动图标、`assets/img/app-icon.png`（192×192，电脑端页面 favicon 由 `rebuild_view.py` 内联该图）与 `desktop/exe/seerpeak.ico`；旧 `assets/icon/`（机器人图标）已删除。`scripts/state_bridge.py` 以工程根目录为根直接提供 `/assets/...`、`/seerdata/...` 与 `/index.html`；`desktop/exe` 的 EXE 打包/启动器未在本次重构范围内（包内数据目录为 `app/seerdata/`）。
- 同一端口不要重复起多个 `state_bridge`：Windows 的 `SO_REUSEADDR` 可能让第二个进程也绑上 8765，请求会落到错误实例并改写生产 `seerdata/state/`。做隔离测试时改用独立端口和独立数据目录，不要占用用户的 8765。

## 3. 数据真源与落点

页面能改的东西，真源只在这些地方（页面不存 localStorage）：

| 内容 | 真源 / 落点 | 谁写 |
|---|---|---|
| 精灵字段编辑（备注、评级、定位、技能重点等） | `seerdata/state/edits/<字段>/<id>.json` | 页面保存 |
| 种族值重点标注 | `seerdata/state/edits/stat_marks/<id>.json` | 详情页点击六项种族值 |
| 重点技能 | `seerdata/state/edits/key_skills/<id>.json` | 详情页点击技能设置/取消 |
| 快捷定位预设 | `seerdata/state/role_presets.json` | 页面保存 |
| 主列表软删除 / 从全量库加入 | `seerdata/state/view_deletions.json`、`seerdata/state/view_library_adds.json` | 页面保存 |
| 相似定位 / 被克制补员 | `seerdata/state/view_role_adds.json`、`seerdata/state/view_counter_adds.json` | 页面保存；`rebuild_view.py` 与 `seerdata/{roles,counters}/` 双向同步 |
| 新增精灵更新记录 | `seerdata/state/spirit_updates.json` | 更新流程写 |
| 官方仓库导入结果（个人数据） | `seerdata/state/warehouse.json` | 仅后端 `/api/warehouse/import` 写入，不提交 |
| 体系（含连线、坐标、备注） | `seerdata/systems/<体系名>.json` | 页面保存 / 导入；一体系一文件 |
| 阵容 | `seerdata/lineups/<阵容名>.json` + `_index.json` | 页面保存 / 导入；一阵容一文件 |
| 同定位 / 被克制分组 | `seerdata/roles/*.json`、`seerdata/counters/*.json` | 页面 / 手改 |
| 巅峰池快照 | `seerdata/catalog/peak_status.json` | 官方 CDN 抓取脚本生成 |
| 原始 / 派生资料 | `data/bwiki/`、`data/seerapi/`、`data/derived/` | 抓取脚本写，人只读 |
| 魂印官方事实表（条数以 `data/seerapi/soulmarks_official.json` 实际为准） | `data/seerapi/soulmarks_official.json`（SeerAPI 原始缓存：`id/desc/formatted/pve_effective/intensified/is_adv/pet`）→ `tools/build_soul_official.mjs` 生成 `assets/data/soul_official.js` 与本仓库 `data/seerapi/soul_official_compact.json`（`{魂印id:{d,p,x?}}`） | `node tools\build_soul_official.mjs [--online]`，**不要手改**；`rebuild_view.py` 的 `sync_soul_wiki()` 读入 compact 表并内联为 `DATA.soul_official` |

- `seerdata/catalog/systems.json`、`seerdata/catalog/counter_groups.json` 等是聚合产物，连同 `data/derived/spirit_library.json` 由 `merge_systems.py` / `pick_groups.py` / `rebuild_view.py` 生成，**不要手改**。
- `rebuild_view.py` 会重算体系/连线、合并 state、内联 `DATA`（nodes、library、systems、峰值池、editor schema、`soul_wiki`、`soul_official`（由 `data/seerapi/soul_official_compact.json` 读入）、`skill_hit`、`skill_crit` 等），并执行 `sync_peak_library_adds` 把巅峰池 ban/专家禁/竞技点精灵并入 `DATA.library.adds`。`apply_view_files` 可能把 `state/view_role_adds.json` 等文件的头部元字段规范成 baseline 格式（groups 内容不变），这是既有脚本行为，不要误当用户数据丢失。
- 页面数据不再走目录选择，也不再从 `localStorage` 读改；旧的 `state/lineups.json`、`state/view_edges.json` 已删除。
- 工作树内无常驻 HTML 副本；桌面 EXE 打包后包内页面位于 `_internal/app/seerdata/spirit_synergy_view.html`。`rebuild_view.py` 通过 `_link_or_copy` 把页面及 `peak_status.json` 同步到已存在的打包副本目录（跨卷/无权限时回退普通复制；目标目录不存在则跳过）；**不要手改 build/dist 副本**。若回退成普通复制或桌面打包，仍需重新构建/打包确认最新。

## 4. 构建、校验与提交流程

```powershell
python scripts\rebuild_view.py      # 模板 + 数据 + state + systems 重建单文件页面
python scripts\check_roster.py      # 一致性 / schema 校验
python scripts\smoke_test.py        # 无头浏览器冒烟（断言数以脚本当前输出为准）
python scripts\doctor.py --json     # 全量体检，ok=true 才提交
```

- 改动后顺序固定：`rebuild_view.py` → `check_roster.py` → `smoke_test.py` → `doctor.py`。只改模板也要重建页面（重建会尝试把页面与 `peak_status.json` 同步到已存在的打包副本目录；目标目录不存在则跳过）。基线状态（`doctor.py` 是否 ok、`smoke_test.py` 断言数、`check_roster.py` 告警项）以脚本最新输出为准，不沿用旧数字；历史上 `view_role_adds.json 与目录不同步` 一类告警，用 `rebuild_view.py` / `pick_groups.py --write` 同步即消。
- 魂印/名词口径回归：`node tools\check_soul_boss.js`（wiki 样例 + 官方 desc 样例 + 全量图标/备注矛盾审计 + 内联释义完整性审计，组数以脚本结尾输出为准）。桌面页面的 SoulBoss 解析段由 `scripts/rebuild_view.py` 构建期按 `@@SOUL_PARSER_BEGIN/END@@`、`@@INLINE_SOUL_PARSER_FROM_SHARED@@` 等标记从 `assets/js/shared.js` 注入；模板内是占位符，**不要手改模板 IIFE**，改了 `shared.js` 解析段后需重建 `seerdata/spirit_synergy_view.html`。改了 `parseInlineDefs` 还要先跑 `node tools\build_soul_official.mjs`，让 `soul_official_compact.json` 跟着更新。
- `rebuild_view.py` 会执行 `sync_role_files` / `apply_view_files` 等写盘合并，动到 `seerdata/state/*`、`seerdata/systems/*`；如果这些正好有用户未提交的本地改动、且你只想刷新页面的模板/内联数据，可以先用 `python -c "import viewdata; ..."` 只调 `viewdata.read/build/write` 写回 `seerdata/spirit_synergy_view.html`（保留现有内联 `DATA`，仅注入新的 `soul_official`），再同步两份桌面端副本，最后再按需跑完整 `rebuild_view.py`。
- `build_synergy_view.py` 只是兼容入口，转发到 `rebuild_view.py`；不要再基于旧全量实现改。
- 电脑端与手机端同处工程根目录；提交前在根目录跑 `git status` 看清楚：用户本地数据文件（`seerdata/state/**`、`seerdata/lineups/**` 等）经常处于 dirty 状态，不要把它们混进功能提交或随手回滚。
- 数据更新入口：
  - 巅峰池：`python scripts\weekly_peak_update.py --force` → `fetch_peak_pools.py`（内部先走 `official_peak.py` 抓官方 Unity CDN ConfigPackage，SeerAPI 兜底）→ `build_peak_status.py` 整形 → `rebuild_view.py` 重建页面；页面「巅峰池 MM-DD ↻」走 `/api/peak-refresh`。
  - 新增精灵：`/api/official-spirits` 调 `official_peak.fetch_official_spirits()`，官方 CDN 优先、SeerAPI 回退；支持 `known`、`min_id`、`max_id`，已取消 ID 下限。响应同时带 `recommendations`（官方 `monsters` 技能槽 0/1 + 顺序 1..4 的图鉴推荐 4 技能 id），供手机端给 `is_new` 更新新精灵回填默认重点技能，不写静态库、不覆盖用户手改。
  - 图鉴池并入：`python scripts\ingest_pets.py --fill-pool`（只收有魂印的）。
  - 官方仓库导入：`scripts/official_warehouse.py`（登录 CMD 1001、区服 105/106、仓库分页 45873、背包 43706，合并后写 `source="官方服务器仓库（含背包）"`）。后端接口 `POST /api/warehouse/import` 已存在，**但电脑端页面目前没有「导入仓库 / 拥有筛选」UI 入口**，不要误以为桌面端已有该功能；手机端有完整界面。

## 5. 本地服务（state_bridge.py）

- 固定只服务 `seerdata/` 下白名单目录与白名单文件，静态文件也有允许列表；静态屏蔽 `state/`、`lineups/`、`systems/`、`roles/`、`counters/`（只能走接口），`catalog/` 为派生词表保留；`Origin` 入口先 trim 再按读写区分校验：写请求（POST/DELETE/OPTIONS）只接受本机 http loopback Origin（`http://127.0.0.1:端口` / `http://localhost:端口`），无 Origin、空白、`null`、`file://` 或外站一律 403；读请求（GET/HEAD）放行无 Origin、空白、`null`、`file://` 与本机 loopback，外站 Origin 403；HEAD 与 GET 同口径（放行后同状态码与响应头，仅不写响应体）。所有 Origin 拒绝 403 文案统一为「禁止跨站访问」；CORS 回显仅本机 http（Python `/api/ping` 额外对 `null` 回显 `null`，Java 不回显，差异保留），回显 ACAO 时附带 `Access-Control-Allow-Private-Network: true`。未匹配的 `/api/*` 无论 GET/HEAD 统一 JSON 404；静态页面不拦 Origin；Host 头必须为回环地址，防其它网页跨站改本地数据。
- 主要接口：
  - 读写状态：`GET/POST /api/state/<name>`、`/api/state/edits`
  - 体系：`/api/systems`、`/api/system-file/<name>`、`/api/system/<name>`、`/api/system-delete/<name>`
  - 阵容：`/api/lineups`、`/api/lineups-index`、`/api/lineup/<name>`、`/api/lineup-delete/<name>`
  - 功能：`/api/peak-refresh`、`/api/official-spirits`、`/api/warehouse/import`、`/api/warehouse-clear`、`/api/asset-cache`
- `FEATURES` 白名单控制可选功能：Python 桌面预览桥 9 项、Android `LocalServer` 8 项，共有 8 项集合相等（`peak-refresh`、`peak-refresh-json`、`systems-scan`、`lineups`、`official-spirits`、`warehouse-import`、`warehouse-clear`、`asset-cache`）；`rebuild` 仅 Python 桥声明（Java `/api/rebuild` 恒 400、ping 不返回 `page_mtime`），契约 `set(Python) == set(Java) | {"rebuild"}`；ping `version=3`。
- 方法与请求体：POST-only 端点（`warehouse-clear`、`warehouse/import`、`peak-refresh`、`official-spirits`、`asset-cache`、`rebuild`）被非 POST 访问返回 405「请使用 POST」；`/api/*` 上的未知方法（PUT/PATCH/TRACE 等）返回 501「不支持的方法」；请求体顶层非 JSON 对象返回 400。`/api/official-spirits` 失败文案两端统一为「官方精灵数据更新失败：」。
- 旧页构建守卫（覆盖全部用户存档写端点）：POST `/api/state/edits`、`/api/state/<name>`、`/api/system/<name>`、`/api/system-delete/<name>`、`/api/lineup/<name>`、`/api/lineup-delete/<name>`、`/api/lineups-index`，以及 Python DELETE `/api/lineup/<name>`、`/api/system/<name>`。stamp `__build_id`/`__page_mtime` 放在 JSON body 顶层，空 body/DELETE 可回退 query `?__build_id=&__page_mtime=`（query 永不落盘）；当前 build_id>0 时仅接受整数（非 bool/非浮点）或纯数字字符串，缺失/不匹配/非法 → 409「页面是旧构建（磁盘页面已更新），请先刷新页面再改」；校验通过后落盘对象剔除两个 stamp 字段。Python build_id=0 退回 ENTRY 页面 mtime 比较；Java build_id=0 直接放行。`peak-refresh`/`rebuild`/`asset-cache`/`official-spirits`/`warehouse/import`/`warehouse-clear` 不纳入守卫。
- `POST /api/state/spirit_updates.json` 与磁盘已有文件按 `scripts/state_merge.py` 的 `merge_spirit_updates` 规则合并后原子写盘：`spirits` 按 id 取 `updated_at` 较新者；`meta` 非 dict 不参与合并（不报错）；`knowledge.element_types`/`term_owners` 元素统一 `str()`（`None`/空串跳过，保留 `"0"`/`"False"`），base 先 incoming 后去重保序；时间戳解析两端对齐（naive 本地时区、空格分隔、date-only 本地零点、小数截毫秒、拒绝小写 z、支持 `+0800`/`+08:00`/`Z`；Java 毫秒精度亚毫秒 ties 偏 incoming）；Java 合并锁覆盖读-改-写全程；其余 state 文件整对象覆盖。
- 写文件走原子替换；新增状态名必须同步加 `safe_state_name` / 白名单，别放开任意路径。
- `/api/warehouse/import` 接收账号密码、只把结果写入 `warehouse.json`，不保存密码；不写死任何测试账号。

## 6. 页面口径与已确认细节

- 列表与筛选：主筛选与精灵库筛选共用属性/魂印标签口径；属性面板有「全部」按钮，只清属性；魂印标签按出现次数倒序并显示计数；ban 支持「无标记」。
- 属性筛选双属性显示（2026-12-20，与手机端 `shared.js` 的 `paintChips` / `attrComboKey` 同口径）：只选中 1 个属性时，能与之组成双属性的伙伴按钮高亮加 `.mate`；「双属性显示」开关（挨着「包含该属性」同一行，三处筛选面板共用，localStorage `STORAGE + "_attr_combo_icon"`，默认开，不藏设置页）开着时伙伴图标直接换成「当前属性+它」的组合图标，关掉恢复元素图标；选 2 个或清空属性时全部还原。
- 定位数量限制已全部取消（2026-12-22）：`editor_schema.json` 移除 `fields[roles].max / custom_max` 与 `limits.role_max / role_custom_max / pick_max`（`role_custom_len: 20` 保留）；前端 `roleLimit` 只剩 `class_max / custom_len`，`commitEditor` / `addChip` / `roleRoomError` 不再拦定位或特色条数（`roleRoomError` 恒返回空串，仅保留单条 20 字截断）；相似定位与对策卡（`addToPick` / `renderPickBlock`）成员数量不设上限，行尾永远显示「＋」，`ROLE_GRID_BASE = 6` 只作为最少 6 格的排布基准，超过后列数 `cards.length + 1` 自动增长保持单行；`check_roster.py` 仅在 schema 显式给出 `role_custom_max` 时才校验特色条数。smoke 断言已同步。
- 属性网格与「全部」按钮（2026-12-21）：属性选项区 `.fopts.attrgrid` 用等宽 grid（`repeat(auto-fill,minmax(51px,1fr))`，560 宽面板正好 9 列×3 行=27 格）；「全部」不再是无图标胶囊，`foptHtml` 给 `ALL_ATTR` 生成 `allAttrIconHtml()`（`.allfic` 2×2 小图标：地面 水 / 飞行 火）并带 `.hasic`，与其它属性同款方块；`syncAttrMates` 对 `ALL_ATTR` 直接跳过不改图标。
- 名单自动入列（2026-12-21，与手机端 `core.js autoLibFromPeak` 同口径）：巅峰池里有 `ban / ban2 / ban3 / expert` 任一状态或 `cost > 0` 的精灵，不在当前名单且全量库里有这只，就自动补进 `libraryAdds`（列表运行时 `DATA.nodes` 随之增加，stats 同步），并写回 `state/view_library_adds.json`；页面启动、桌面 `desktopBoot` / `desktopLoadPeak`、桌面刷新巅峰池都会调用，构建时 `rebuild_view.py sync_peak_library_adds` 也会把这类精灵并入 `DATA.library.adds`。列表加载 state 的 `view_library_adds.json` 会并回 `libraryAdds`（网页走 `/api/state/`，桌面走 `read_state`），手机端新增的入列 PC 也能看到。
- 全量库：不再限制低序号精灵，取消官方更新 ID 下限；精灵库查询不回退旧边界。
- 详情页：
  - 六维/种族值左对齐；可点击六项标注，被标注项右侧空位显示 `◀`，按精灵独立存 `edits/stat_marks/<id>.json`。
  - 技能表每行一条：上行技能行顺序（2026-12-19）：属性图标 → 技能名 → 威力 · PP · 先制 · 命中 · 暴击率 · 技能类型（物理攻击 / 特殊攻击 / 属性技能）；下排整行技能效果；隔行底色/悬停/重点高亮作用在整行 `tr`。
  - 第五技能单独成块置顶（参考手机端）：多版时标题行右侧 `‹ 1/2 ›` 切换、默认 id 最大；主表不再包含第五技能。
  - 技能表默认全量显示（不读 localStorage、不记忆上次状态），标题行右侧是「只看重点」小按钮（不是滑块开关）；开启后只显示重点行、标题变「N / 总数 条」，并取消技能表内滚动直接全部撑开（无右侧滚动条）；重点行始终前置并整行高亮。
  - 重点技能只保留整行高亮：**没有左竖条，也没有“重点”胶囊标签**（手机端同口径）。
  - 技能效果右侧 `#编号` 可点开效果编号反查，弹层支持多层入栈/返回/关闭，点拥有精灵头像可跳主列表或精灵库定位。
  - 点立绘打开全屏大图；魂印图来自 `DATA.media.spirits[id].images.soul_icon(_url)`；魂印全文由 `sync_soul_wiki()` 内联（wiki `SOUL_WIKI` + `DATA.soul_official` 全量 2177 魂印官方 `desc`/`pve_effective`/`<sprite=5>` 内联释义，旧 `soul_pve` 表已废弃删除）。
  - 魂印显示逻辑与手机端 `page-detail.js` 的 `soulViewOf` 同口径：`SoulBoss` IIFE 的解析块与手机端 `shared.js` 字面一致（改 `shared.js` 魂印解析块时必须同步 PC `SoulBoss`）；按当前魂印版本匹配 wiki（`SOUL_WIKI[pid]` 的 `[sid,text]` 对应 `chosen.id` 且相似度达标）与官方 `desc` 清洗正文，`stripSoulDefs` 剥专属定义块后由 `resolveSoulSegs` 对齐合并官方与原文结论；每条效果前显示三态菱形 `◆`（有效，`.yes` 绿）/ `◇`（无效，`.no` 灰）/ `◈`（部分有效，`.mid` 金，配范围备注），点符号只改对应段；专属名词默认优先 `ex` 档（空则 `eff`/`timing`），`ex` 档用内联释义并做 `termOwns` 归属过滤，正文高亮与下方卡片词条一致。
  - 立绘大图沿用当前显示地址并带剩余 `data-fb` 兜底链（2026-12-25，参考手机端）；未加载完或失败时按剩余链继续重试，全部失败关闭大图并 toast。
  - 详情底部单按钮导出自定义信息 ZIP：文件名 `精灵名 序号.zip`，内含 `state/edits/<field>/<id>.json`（roles/classes/note/key_skills/stat_marks）、`roles/owner-<id>.json`、`counters/owner-<id>.json`，结构可直接解压覆盖 `seerdata/`；不导出 portrait、rating、catalog、强度、别名等非自定义字段。
- 跨端取舍：手机端 2026-12-25 新增的新手拖拽引导**不移植**到电脑端（用户明确不要），也不要在电脑端自动弹引导层；只保留手机端立绘大图兜底链等有效改动。技能布局、第五置顶与切换、只看重点、魂印三态/专属名词、属性双属性显示与网格、定位不限数量、巅峰池自动入列均已按前文与手机端同步。
- 技能命中/暴击小字来自 `sync_skill_combat()`（`DATA.skill_hit` / `DATA.skill_crit`）；属性技能不显示暴击。
- 通用效果名词区 `#termSlot` 固定在魂印下方右列，不横跨整行。
- 体系与阵容：保存/导入/导出按一文件一实体；同名体系/阵容由用户确认是否覆盖。从仓库更新的合并规则见 §7 与 README：体系/阵容同名跳过、不同内容新增；相似定位/对策卡/定位标签合并远端新增，保留本机独有分组/成员/备注。
- 更新数据/桌面版：`rebuild_view.py` 生成页面后，桌面版需手动重新打包（`pwsh desktop\exe\build_exe.ps1`）才会更新；打包产物在 `dist/desktop/`，工作树内无常驻副本。

## 7. 数据源与致谢

- 数据与图源：SeerAPI 项目（结构化数据、立绘/技能/魂印资源）、官方 Unity CDN（巅峰池与最新精灵 ConfigPackage）、BWIKI 赛尔号（魂印全文与部分技能文本）。
- 外部仓库同步来源：GitHub `xinm43473-stack/seer-pvp`（远端数据目录示例为 `seer-peak-pvp/references/`，页面从文件树自动识别前缀，兼容 `seerdata/` 与 `references/` 两种目录名，不写死远端布局）：体系/阵容同名跳过、本机优先、不删本机独有；相似定位/对策卡合并远端新增，保留本机分组/成员/备注与独有分组，定位/分类标签按并集合并；文件树读取失败即中止报错（不静默回落），前缀无命中时保底 `seer-peak-pvp/references/`；单个文件失败只记失败项，不用残缺集合清空本机；GitHub 返回 403/429 时提示访问受限、稍后再试；下载失败回退 raw → jsDelivr → GitHub blob API。
- 强度评级参考贴吧吧主「叫颤于不是鳝鱼」与当季官方限制池/赛季榜单；页面致谢与条目以 README 为准。

## 8. 常见坑与禁止项

- 不要手改 `seerdata/spirit_synergy_view.html` 或 `catalog/` 聚合产物；改源后重建。
- `data/seerapi/soul_official_compact.json` 与 `../assets/data/soul_official.js` 由手机端脚本 `build_soul_official.mjs` 联动生成，不要手改单边；魂印内联释义来自官方 `<sprite=5>` 块的 `<sprite=6>` 说明行 + 多层 `<sprite=4>` 子项（输出带「· 」缩进的列表），不是 `soul_pve` 或任何手工词表。
- 不要删除或提交 `seerdata/state/warehouse.json`、个人阵容、个人编辑等本地数据。
- 改 `state_bridge.py` 时不要放宽静态文件/写入路径白名单；写操作必须保留同源校验。
- 不要把手机端的新手拖拽引导/全屏引导遮罩照搬到电脑端（2026-12-25 用户明确否定）；不要自动弹引导层。
- Windows 控制台编码可能让中文 stdout 报错；脚本已统一处理，手工跑 Node/Python 检查时保持 UTF-8。
- `smoke_test.py` 依赖本机 Edge/Chrome（见脚本说明）；无头浏览器断言改 UI 时若结构有变，同步更新测试而不是删断言。
- 历史 500 余行逐轮流水账已精简；需要追溯用 `git log` / `git show <commit>:HANDOVER.md`。

## 9. 跨端后端统一契约（2026-12-31，源码已改未重打包）

- **`edits` 覆盖层三端统一**（`scripts/edits_store.py`、`desktop/exe/launcher.py`、`android/src/com/seerpeak/mobile/LocalServer.java`）：
  - 字段白名单统一读 `seerdata/catalog/editor_schema.json`（排除 `system_keys`），缺失时用同一组 9 字段 `DEFAULT_*`（含 `stat_marks`）兜底。`build_exe.ps1` 会把 schema 复制进 `app/seerdata/catalog/`；`tools/build_apk.py` 的 `stage_seed()` 会把它写进种子 `catalog/editor_schema.json`，由 `LocalServer` 解压到数据根 `catalog/`。
  - 读取统一：只读白名单目录与纯数字 id 文件（键归一化 `str(int(k))`），跳过 `null` 值与空 `skills` 数组（不生成无字段空行）。
  - 写入统一：支持数组与字典形式；非白名单字段（含 `system_keys`）静默跳过不报错；`null` 与 `[]` 允许写入作为清空墓碑（读时忽略）；只写值变化文件；只动白名单目录且 `replace=True` 只删未提交的数字 id 文件——**陌生字段目录与 `manual.json` 永不删除**。
- **`/api/peak-refresh` 轻量 JSON 模式**：Python `state_bridge.py` 识别 `json_only: true`，加 `PEAK_UPDATE_LOCK` 互斥锁直接调 `official_peak.fetch_official_peak` 返回 `{ok: True, mode: "json", pools, cost_pools, ...}`，不重建桌面 HTML；`FEATURES` 加 `peak-refresh-json`。手机 `core.js` `refreshPeak` 改传 `{ force: true, json_only: true }`（Java `LocalServer` 本就返回 `pools` 天然兼容，旧 Python 桥忽略该参数仍走原回退链），缓存串推进至 **`1218dk`**。Python `FEATURES` 也加了 `peak-refresh-json`。
- **并发互斥**：`LocalServer` 的 `/api/official-spirits` 与 `/api/peak-refresh` 加了 `AtomicBoolean` 非阻塞互斥锁（忙时返回 409，与 Python 一致）；`OfficialPeak.buildSpirit` 原本就已输出 `missing_skills`，无需补。
- **`safeName` 对齐**：`LocalServer.safeName` 与 `state_bridge.safe_system_name` 两端同一规则（允许名字含省略号；拦 `/`、`\`、控制字符 <32 与 Windows 非法字符 `: * ? " < > |`，空名/纯点干 `.json`/`..json`，长度 >140，`Path(name).name == name`，保留设备名 CON/PRN/AUX/NUL/COM1-9/LPT1-9 大小写不敏感，结尾为空格或点），未带 `.json` 后缀自动补上。
- **URL 单次解码与精确路由（非 EXE 续查根因修复）**：Java `safeName`/`safeState` 去掉重复 `percentDecode`；Python `safe_state_name`/`safe_lineup_name`/`safe_system_name` 改为纯文件名校验，`Handler` 的 GET/POST/DELETE 统一在 `urlparse` 剥离 query 后 `unquote` 一次（修复字面 `%20`/`%25` 文件名被解两次后写错/删错文件）。两端 `/api/lineups-index` 改为精确路径相等（`==`），`lineups-index-extra` 返回 404 不再误写 `_index.json`。`test_cross_end_contract.py` 已加入 Java/Python 双端 `%20`/`%25` 文件名 HTTP 往返与精确路由回归。手机前端缓存串随之推进至 `1218dl`（`core.js` `Bridge.ping` 改为优先 `location.origin` 再扫端口兜底，`app.js` `/api/rebuild` 走 `Bridge.post`）。
- **全功能隔离测试与未拥有黑白补齐（`1218dm`）**：沿用阵容页同一 `M.hasOwnedData() && !M.isOwned(id)` + `.unowned` 机制，把未拥有黑白（`grayscale(1)`）补齐到图鉴列表卡片头像（`page-list.js` `cardHtml`）与详情页立绘前景图（`page-detail.js` `heroHtml` 的 `img.art`，含浅色主题 `drop-shadow` 组合，不影响模糊垫图与属性图标）。已在临时隔离环境实测：Chrome 真实点击流 52/52 通过（属性/魂印标签三模式/全局搜索/详情标签跳转与 UP、boss 段切换/内联编辑全字段与 roles 和 classes 目录分离及刷新持久化/仓库禁用飘窗与拥有覆盖持久化/未拥有黑白/手动导入校验与手改保护/导出 ZIP 结构与解压覆盖 `edits_store` 回读/阵容增改加精灵导出删除/体系画布与新建保存删除/新精灵入全量库与双属性图标加载），Python `state_bridge.py` 桥 HTTP 11/11 通过（Origin 403、edits 数组/字典/replace 保护/旧页 409、阵容体系读写删、`json_only` 离线 bundle 返回 pools）。
- **桌面属性全量拉新**：`rebuild_view.py` 新增 `fetch_element_types()` / `refresh_element_types()`，在 `rebuild_view.py` 重建时（默认开启，`--skip-type-refresh` 可关）从 SeerAPI `element_type_combination?limit=200&expand=true` 拉全量，合并刷新 `data/seerapi/element_types.json` 的 `entries`（保留官方原始名如 `草 超能`），并向已存在的共享 `assets/seerapi/pettype/` 补缺失图标（校验 PNG 魔数、原子写；失败非致命，不回写已删除的 `data/seerapi_media/raw` 目录）。已实跑一次把 `134 远古 超能` 补入 `element_types.json`（`attr_type_map()` 现返回 140 项），未重建桌面 HTML。
- **回归与对拍测试**：`python scripts/test_cross_end_contract.py`（全部在临时目录/临时端口运行，只读本地 `dist/cache/official_peak/official_config.bundle`，也可用 `--bundle` 指定；不碰 8765 等运行中服务）。覆盖三端 `edits` 序列一致性与文件树全等、`json_only` HTTP 与 409、`/api/warehouse-clear` 响应契约与锁忙/非 POST 分支、ping `features` 集合与 `version`、`safeName` 边界、同一真实 bundle 下 Python/Java 巅峰池与抽样精灵深度全等。另有 `node tools/check_soul_boss.js`（魂印解析回归）与 `tools/test_server`（Java 壳接口回归，`ALL PASS` 结束）。
- **生效范围提醒**：Python 桥改动需重启已运行的 `state_bridge.py` 进程才会加载；`launcher.py` 改动需重打桌面 EXE 才对 EXE 生效；`LocalServer.java` / `core.js` 改动需重打 APK 才对安装包生效（未收到指令均未打包）。