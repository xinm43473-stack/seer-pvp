# references/state

这里放页面可编辑状态。它们是**真实文件**，不是浏览器缓存。

| 路径 | 写入方 | 读取方 |
|---|---|---|
| `edits/<字段>/<id>.json` | 页面保存（本地固定服务） | `edits_store.py`，再由重建脚本聚合 |
| `role_presets.json` | 页面保存 | `rebuild_view.py`、页面启动读取 |
| `view_deletions.json` | 同上 | `rebuild_view.py`、`build_synergy_view.py` |
| `view_library_adds.json` | 同上 | `rebuild_view.py`、`build_synergy_view.py`、`editor_schema.py` |
| `view_role_adds.json` | `pick_groups.py` 从 `references/roles/` 生成 | `check_roster.py`、`rebuild_view.py` |
| `view_counter_adds.json` | 被克制补员 | `rebuild_view.py`、`build_synergy_view.py` |

可编辑字段按 **一类字段一个文件夹、一只精灵一个文件** 存放，例如：

```text
edits/rating/2987.json     {"id": 2987, "rating": "六星半"}
edits/note/2987.json       {"id": 2987, "note": "……"}
edits/roles/2987.json      {"id": 2987, "roles": ["复活"]}
```

字段名来自 `catalog/editor_schema.json`；`system_keys` 是只读字段，不落用户目录。隐藏精灵库只作为补员来源，不预先创建这些编辑文件。页面通过 `/api/state/edits` 读写聚合快照；服务端只在页面提交完整快照（`replace: true`）时才删除已撤掉的字段文件，局部写入不会清空其它存档。

阵容不在这里：改成 `references/lineups/` 下一个阵容一个 `<阵容名>.json`，另加 `_index.json` 只放顺序与选中项。页面通过服务的 `/api/lineups`、`/api/lineup/*` 读写；`rebuild_view.py` 只做校验。

页面不再显示“连接项目目录”按钮，也不会弹目录选择。本机的固定目录服务随 Windows 登录静默启动，页面固定写这里；服务没起来时双击根目录 `打开页面.bat`，不会回退到选文件夹。`file://` 直开且服务在运行时，页面会自动切到 `http://127.0.0.1:<端口>`。

阵容的唯一真源是 `references/lineups/` 里的单阵容文件：页面启动只读它们，手改文件刷新即生效；目录缺失就从空阵容开始，**不会**回退到旧的合集 `lineups.json`、构建内联快照或浏览器 localStorage。旧的 `state/lineups.json` 已删除（备份在 `%TEMP%`），不要再往磁盘上留这种全量副本。

体系的连线（含类型与备注）不在本目录：它们写在各自的 `references/systems/<体系>.json` 里（`chain_edges` + `edge_meta`）。曾经的全量快照 `view_edges.json` 会在重建时整段盖掉文件里的边，已于 2026-12-10 删除，页面也不再写它。

不要手工把 `references/state/` 当作构建产物删除；它和 `references/systems/` 是重建时的用户状态来源。
