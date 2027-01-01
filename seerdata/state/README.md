# references/state

这里放页面可编辑状态，都是真实文件，不是浏览器缓存。

| 路径 | 写入方 | 读取方 |
|---|---|---|
| `edits/<字段>/<id>.json` | 页面保存（本地固定服务） | `edits_store.py`，再由重建脚本聚合 |
| `role_presets.json` | 页面保存 | `rebuild_view.py`、页面启动读取 |
| `view_deletions.json` | 页面保存 | `rebuild_view.py` |
| `view_library_adds.json` | 页面保存 | `rebuild_view.py`、`editor_schema.py` |
| `view_role_adds.json` | `pick_groups.py` 从 `references/roles/` 生成 | `check_roster.py`、`rebuild_view.py` |
| `view_counter_adds.json` | 页面保存 / `references/counters/` 合并 | `rebuild_view.py` |

可编辑字段按「一类字段一个文件夹、一只精灵一个文件」存放：

```text
edits/rating/2987.json     {"id": 2987, "rating": "六星半"}
edits/note/2987.json       {"id": 2987, "note": "……"}
edits/roles/2987.json      {"id": 2987, "roles": ["复活"]}
```

字段名来自 `catalog/editor_schema.json`；`system_keys` 是只读字段，不落用户目录。隐藏精灵库只作为补员来源，不预先创建编辑文件。页面通过 `/api/state/edits` 读写聚合快照；服务端只在页面提交完整快照（`replace: true`）时才删除已撤掉的字段文件，局部写入不会清空其它存档。

## 不在这里的数据

- **阵容**：真源是 `references/lineups/<阵容名>.json` 与 `_index.json`，页面通过 `/api/lineups`、`/api/lineup/*` 读写；不要在本目录保留合集副本。
- **体系连线**：成员、连线（`chain_edges`）与备注（`edge_meta`）都在 `references/systems/<体系名>.json`，不在这里。

## 连接方式

页面默认把本机固定目录服务（`scripts/state_bridge.py`，127.0.0.1:8765）当作写入目标，不弹目录选择；服务没启动时双击根目录 `打开页面.bat`。`file://` 直开且探测到服务时，页面会自动切到 `http://127.0.0.1:<端口>`。

不要手工删除本目录：`references/state/` 与 `references/systems/`、`references/lineups/` 都是重建时的数据来源。
