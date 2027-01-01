# scripts 目录

脚本保持扁平，是为了让 `python scripts/<name>.py` 和脚本间的 `import systems_store` / `viewdata` 不被目录层级打断。按职责查下面这张表。已废弃、无调用方的历史脚本归档到 `legacy/`，不参与日常流程。

## 日常校验

```powershell
python scripts\rebuild_view.py              # 模板 + 现有 DATA + state/ + systems/ → 重建页面
python scripts\check_roster.py              # 一致性校验（名册/体系/页面），提交前必跑
python scripts\smoke_test.py                # 无头浏览器冒烟测试（断言计数以脚本输出为准）
python scripts\test_cross_end_contract.py    # 跨端后端契约对拍（Python 桥 ↔ Java 壳）
node tools\check_soul_boss.js               # 魂印 boss 判定回归
```

## 构建（读数据 → 写 references）

| 脚本 | 产物/用途 |
|---|---|
| `rebuild_view.py` | **页面唯一构建入口**：用 `synergy_view_template.html` + 现有 DATA 重建页面，并同步体系、资料层、巅峰池、编辑器 schema；`--default <id>` 改首页默认精灵，默认还会把 `state/view_counter_adds.json` 落回 `seerdata/counters/` |
| `build_spirit_library.py` | `data/derived/spirit_library.json` |
| `build_spirit_index.py` | 精灵主表 `spirit_master_list.csv` |
| `build_spirit_media.py` | 资料层、技能、图像清单 |
| `build_strength.py` | `catalog/strength.json` |
| `build_soul_terms.py` | 魂印名词表 |
| `build_peak_status.py` | `catalog/peak_status.json`（禁止 / 2ban / 3ban / 专家禁 / 竞技点，不联网） |
| `build_synergy_view.py` | 旧命令兼容入口，内部直接转发 `rebuild_view.py`；旧全量实现已删除，不要再依赖它 |

## 抓取 / 入库

`fetch_glossary.py`、`fetch_missing_skills.py`、`fetch_peak_pools.py`、`fetch_pet_advance.py`、`fetch_raw.py`、`fetch_seerapi.py`、`fetch_seerapi_media.py`、`fetch_skill_effects.py`、`fetch_skills.py`、`fetch_soulmark_tags.py`、`ingest_pets.py`、`import_spirit_info.py`。

`add_library_spirit.py`：按名称或 `--id` 把单只 SeerAPI 精灵补进隐藏精灵库（魂印、技能、属性、头像/立绘），并更新 `data/derived/spirit_library.json` 统计；已存在时加 `--force` 覆盖。补完跑 `rebuild_view.py`。

`fetch_pet_advance.py`：抓 SeerAPI `pet_advance` 觉醒种族值，写 `data/seerapi/pet_advance.json`（精灵 id → {soul_id, stats}）。觉醒是精灵形态，和有觉醒数据就显示觉醒后六维；页面「魂印强化」UP/-- 只切魂印正文，不再改种族值；改完跑 `rebuild_view.py`。

`fetch_skill_effects.py`：按页面与精灵库用到的技能 id 批量抓 `skill_effect[].info` 与 `[].effect.id`，写 `data/seerapi/skill_effects.json`（技能 id → [[效果原文, 编号]]，只存效果与编号、不存来源），供图鉴技能表「一条效果一行、编号靠右」显示；默认断点续抓，`--force` 全量重抓，改完记得 `rebuild_view.py`。

## 巅峰池更新

| 脚本 | 用途 |
|---|---|
| `fetch_peak_pools.py` | 抓官方 `peak_pool` / `peak_expert_pool` / `peak_cost_pool`，写 `catalog/official_pool.json`，并自动生成 `catalog/peak_status.json` |
| `build_peak_status.py` | 把 `official_pool.json` 整形成页面用的 `peak_status.json`（不联网） |
| `weekly_peak_update.py` | 查询上次更新时间；最近一个周五 10:00 还没更新时，才抓取 → 整形 → `rebuild_view.py`；`--force` 立即执行。页面「巅峰池 ↻」按钮通过 `/api/peak-refresh` 调它 |

手动更新 / 程序内刷新：

```powershell
python scripts\weekly_peak_update.py --force
```

也可以直接用「打开页面.bat」启动后点左侧列表上方的「巅峰池 MM-DD ↻」，不再走 Windows 计划任务。

## 同步

`sync_catalog.py`、`sync_derived.py`、`sync_latest_soul.py`、`sync_soul_terms.py`、`sync_systems_from_github.py`、`update_systems.py`、`merge_systems.py`。

## 校验 / 健康检查

| 脚本 | 用途 |
|---|---|
| `check_roster.py` | 名册、体系、页面一致性；提交前必须跑 |
| `smoke_test.py` | 页面与数据链路无头浏览器冒烟测试；条数以脚本末尾汇总为准，数据样本不满足的条目显式记 SKIP，SKIP 不计入通过 |
| `test_cross_end_contract.py` | 跨端后端契约对拍：edits 三端存储、ping `features`/`version`、`/api/warehouse-clear` 四分支、`safeName` 新边界、官方 bundle 解析 parity；旧页守卫覆盖 state/edits/system/system-delete/lineup/lineup-delete/lineups-index 七类端点（错号/缺号/bool/float/非数字串→409，数字串与正确 int→200，删除类空 body 带 query stamp→200，落盘无 `__build_id`/`__page_mtime`）；`spirit_updates.json` 三夹具服务端合并对拍（meta/knowledge 非 dict 不崩、element_types/term_owners 混合类型保序并集、ISO 时间戳矩阵，结果对齐 `state_merge.py`）；Origin 矩阵含 GET/HEAD/POST/OPTIONS，trim 后 null/file/空白、https 回环等行，403 文案逐字 `禁止跨站访问`，ACAO 与 PNA 头分别断言；POST-only 端点 GET→405 `请使用 POST`，未知方法 PUT→501。JDK/json/android jar 路径可用环境变量 `SEER_JDK_HOME`/`SEER_JSON_JAR`/`SEER_ANDROID_JAR` 覆盖，缺省在 `.buildtools` 下自动发现。`--bundle PATH` 指定本地缓存包。bundle/meta 缺失时相关用例记 SKIP 且**不算全部通过**（退出码 2），断言失败退出码 1 |

ping 契约口径：Python 桥 `version=3`、`features` 9 项（含 `rebuild`）、回 `build_id`/`page_mtime`；Java 壳 `version=3`、`features` 8 项（不含 `rebuild`）、无 `page_mtime`；两端共有 8 项集合相等。
| `doctor.py` | 环境与依赖检查 |
| `audit_mechanics.py`、`seerapi_cli.py` | 按需机制审计，默认只写 stdout |

## 工具链回归（Node / Java）

| 命令 | 用途 |
|---|---|
| `node tools\check_soul_boss.js` | 魂印 boss 有效性符号解析回归（样例来自外部资料核对）；另内置守卫规则漂移断言：`assets/js/core.js`、`tools/build_soul_official.mjs`、`scripts/synergy_view_template.html` 三处的 `SINGLE_TERM_GUARD`/`SINGLE_TERM_PREV`/`slashSeriesNames` 归一化比对，不一致退出非零。改动 `shared.js` 解析逻辑后必跑 |
| `tools/test_server/com/seerpeak/mobile/TestServer.java` | Java 壳真实服务接口回归（ping/edits/lineups/system/媒体缓存/七类端点旧页守卫/`spirit_updates` 合并/Origin 矩阵/405/501 等）。编译：`.buildtools\jdk\jdk-17.0.21.1+2\bin\javac.exe -encoding UTF-8 -sourcepath android\src;tools\test_server -cp <json-20240303.jar>;<android.jar> -d <临时目录> tools\test_server\com\seerpeak\mobile\TestServer.java`（**classpath 中 json jar 必须排在 android.jar 前**）；运行：`java -cp <临时目录>;<json jar>;<android.jar> com.seerpeak.mobile.TestServer [assetsDir] [dataDir]`，数据根默认落系统临时目录，不碰真实 `seerdata/`。客户端走原始 socket 显式带同源 loopback Origin；测试预占 8765-8774 端口让服务落到 ephemeral 端口，不碰正在运行的真实 8765 服务；缺省 assetsDir 回退 staging `build/android/assets`，与源 manifest 构建号不一致时打印 `[warn] 使用旧 staging`，目录不存在 fail-closed |

## 修复

`repair_skill_effects.py`、`repair_skill_info.py`、`repair_soul_primary.py`、`repair_soul_text.py`。

## 体系与分组

| 脚本 | 用途 |
|---|---|
| `systems_store.py` | `seerdata/systems/` 单文件读写 |
| `merge_systems.py` | 28 个单体系文件 → `catalog/systems.json` 聚合表（给查询读，别手改） |
| `update_systems.py` | 标准链：merge → rebuild → systems_index |
| `systems_index.py` | 体系索引快照 |
| `pick_groups.py` | 相似定位 / 被克制聚合（`seerdata/roles|counter/` → catalog 聚合表） |
| `edge_consts.py` | 边类型常量 |

## 查询与工具

`query.py`（精灵查询）、`seerapi_cli.py`（SeerAPI CLI）、`page_list.py` / `viewdata.py`（页面 DATA 读写）、`editor_schema.py`（编辑器 schema）、`media_payload.py`（资料层载荷）。

## 归档（legacy/）

`legacy/pack_skill.py`：早期按“整包 Skill”口径打包的脚本，当前交付方式已不适用、也无任何脚本或文档调用它，仅留作历史参考；不要在新的流程里引用。

## 页面脚本（Node）

`build_readme_images.mjs`、`cdp_shots.mjs`、`doc_shots.mjs`、`dump_ui_text.mjs` 只用于截图/文档/UI 文本导出，不参与数据构建。

## 常用顺序

重建默认不再生成 HTML 备份：旧页面会被浏览器恢复标签页或手动打开，用旧 DATA 覆盖新存档。需要临时对比时显式加 `--backup-dir`，用完立刻删。
