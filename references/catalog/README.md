# references/catalog

结构化目录，按用途分四类：

| 类别 | 代表文件 | 说明 |
|---|---|---|
| 名册 / 强度 | `roster.json`、`strength.json`、`manual_overrides.json`、`official_pool.json` | 人工维护的收录、战术与强度口径 |
| 巅峰池 | `peak_status.json` | 从 `official_pool.json` 整形的页面快照：禁止 / 2ban / 3ban / 专家禁 / 竞技点 |
| 体系 / 关系 | `systems.json`、`systems_meta.json`、`systems_index.json`、`role_groups.json`、`core_roles.json`、`counter_groups.json`、`matchups.json` | 体系与显式关系；`references/systems/` 是体系正文真源 |
| 索引 / 资料 | `creator_index.json`、`spirit_info_overlay.json`、`soul_variants.json`、`advance_forms.json`、`spirit_master_list.csv`、`aliases.json` | 作品覆盖、资料补层、新老魂印补层、形态记录、精确别名 |

编辑器字段定义在 `editor_schema.json`。页面用户状态不放在这里，统一放 `references/state/`。
