# scripts 目录

脚本保持扁平，是为了让 `python scripts/<name>.py` 和脚本间的 `import systems_store` / `viewdata` 不被目录层级打断。按职责查下面这张表。

## 日常三条

```powershell
python scripts\rebuild_view.py     # 模板 + 现有 DATA + state/ + systems/ → 重建页面
python scripts\check_roster.py     # 一致性校验（名册/体系/页面），提交前必跑
python scripts\smoke_test.py       # 无头浏览器冒烟测试（117 项）
```

## 构建（读数据 → 写 references）

| 脚本 | 产物/用途 |
|---|---|
| `rebuild_view.py` | **页面唯一构建入口**：用 `synergy_view_template.html` + 现有 DATA 重建页面，并同步体系、资料层、巅峰池、编辑器 schema；`--default <id>` 改首页默认精灵，默认还会把 `state/view_counter_adds.json` 落回 `references/counters/` |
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
| `smoke_test.py` | 页面与数据链路的 117 项冒烟测试 |
| `doctor.py` | 环境与依赖检查 |
| `audit_mechanics.py`、`seerapi_cli.py` | 按需机制审计，默认只写 stdout |

## 修复

`repair_skill_effects.py`、`repair_skill_info.py`、`repair_soul_primary.py`、`repair_soul_text.py`。

## 体系与分组

| 脚本 | 用途 |
|---|---|
| `systems_store.py` | `references/systems/` 单文件读写 |
| `merge_systems.py` | 28 个单体系文件 → `catalog/systems.json` 聚合表（给查询读，别手改） |
| `update_systems.py` | 标准链：merge → rebuild → systems_index |
| `systems_index.py` | 体系索引快照 |
| `pick_groups.py` | 相似定位 / 被克制聚合（`references/roles|counter/` → catalog 聚合表） |
| `edge_consts.py` | 边类型常量 |

## 查询与工具

`query.py`（精灵查询）、`seerapi_cli.py`（SeerAPI CLI）、`pack_skill.py`（打包 Skill）、`page_list.py` / `viewdata.py`（页面 DATA 读写）、`editor_schema.py`（编辑器 schema）、`media_payload.py`（资料层载荷）。

## 页面脚本（Node）

`build_readme_images.mjs`、`cdp_shots.mjs`、`doc_shots.mjs`、`dump_ui_text.mjs` 只用于截图/文档/UI 文本导出，不参与数据构建。

## 常用顺序

重建默认不再生成 HTML 备份：旧页面会被浏览器恢复标签页或手动打开，用旧 DATA 覆盖新存档。需要临时对比时显式加 `--backup-dir`，用完立刻删。
