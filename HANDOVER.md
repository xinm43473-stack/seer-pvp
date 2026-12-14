# 赛尔号巅峰 PvP · 交接文档

> 注：本仓库只收录电脑端（单文件网页 + Windows 桌面版）；文中出现的手机端 / `apk/` 条目是开发过程记录，其代码与产物不在本仓库。为便于公开，本文档中的本机绝对路径已脱敏。

更新：2026-12-14 18:35  
仓库：`seer-peak-pvp`  
当前页面：`references/spirit_synergy_view.html`  
最近构建：2026-12-14 18:32  
页面 SHA-256：`E462875AC33B5D72B9FA523C87827302E8CB206F861306B087BE3531A00636B4`  
页面体积：17,700,416 字节  
当前规模：**226 只名册 / 28 套体系 / 47 条显式联动**（页面另含 16 只库添加、1 只软删除，列表显示 241）  
编辑目录：`references/state/edits/<字段>/<id>.json`（评级等字段按精灵拆分）
---

## 1. 交接先读什么

按这个顺序看，基本不会走偏：

1. `README.md`：功能、启动方式、构建命令。
2. `STRUCTURE.md`：目录职责、数据流向、哪些文件能改。
3. `SKILL.md`：精灵/魂印/定位/强度的数据口径和证据规则。
4. `scripts/README.md`：脚本分类和常用命令。
5. 本文档：当前版本状态、最近改动、已知坑和交接注意事项。

规模数字（226 / 28 / 47）以 `python scripts\doctor.py` 的输出为准。README 里的表已经对齐这一版；以后改数据先跑 doctor，再抄数字，别手抄三份文档。

---

## 2. 项目是什么

这是一个《赛尔号：巅峰之战》PvP 本地资料库和配队工作台：

- 精灵图鉴：立绘、六维、定位、魂印全文、名词释义、备注、技能表。
- 全量图鉴与隐藏精灵库：用于补员和查询。
- 体系画布：精灵卡、技能卡、名词卡、连线、备注，可编辑保存。
- 阵容：12 主位 + 4 替补，ban 位与竞技点校验，一队一个 JSON。
- 巅峰池：官方 ban / 2ban / 3ban / 专家禁 / 竞技点，支持页面内刷新。
- 单文件网页 + Windows 桌面壳，数据尽量离线内联。

页面里的 `DATA` 是构建时快照；用户可编辑的内容落在 `references/` 下的 JSON，不存 localStorage。

---

## 3. 怎么启动

### 3.1 网页版（最常用）

双击根目录：

```text
打开页面.bat
```

它现在会先在 `8765`–`8774` 里找已经跑着的服务：找到就直接开页面，**不会再起第二个进程**；都没有才执行 `python scripts\state_bridge.py`。

等价于：

```powershell
python scripts\state_bridge.py
```

默认从 `127.0.0.1:8765` 起本地服务，端口被占用会顺延到 8774。

本机服务也可以随 Windows 登录静默启动（启动项 `SeerPeakStateBridge.vbs`）。这个启动项由仓库里的脚本生成，不在仓库里也不要手改：

```powershell
pwsh desktop\tools\install_autostart.ps1            # 安装/刷新（优先 py -3 指向的正式安装）
pwsh desktop\tools\install_autostart.ps1 -PythonPath 'C:\...\pythonw.exe'
pwsh desktop\tools\install_autostart.ps1 -Remove    # 卸载
```

脚本解析到临时/沙箱解释器时（路径含 `sandbox_runtime`、`Temp`）会直接拒绝，避免把一次性路径写进启动项。

如果只想浏览、不保存：

```text
直接双击 references\spirit_synergy_view.html
```

但 `file://` 页面的写接口是只读的，刷新巅峰池、保存编辑等操作需要本地服务。

### 3.2 桌面版

当前发布目录：

```text
dist\desktop\SeerPeak\SeerPeak.exe
```

桌面壳自带一个只读静态服务，端口从 `47821` 起，主要提供页面和 WebView2 窗口；导入/导出走 `pywebview` 的本机文件对话框。

注意桌面壳和网页版不是同一套后端：

- 桌面壳的 `desktop\exe\launcher.py` 没有 `/api/peak-refresh`。
- 桌面版点“巅峰池 ↻”时，如果没有外部的 `state_bridge.py` 服务可用，会提示用 `打开页面.bat` 启动本地服务。
- 如果桌面版要独立支持巅峰池刷新，需要在 `launcher.py` 里补同样的接口，然后重新打包 exe。

桌面版 exe 当前构建时间是 2026-12-11 14:20。之后**页面和 `state_bridge.py` 有更新，`launcher.py` 没有**（launcher 最后修改是 12-10 22:06，早于打包），所以壳代码本身没变，但页面变了；`dist\desktop\SeerPeak\_internal\app\references\spirit_synergy_view.html` 和 `...\catalog\peak_status.json` 都是硬链接跟随当前产物的，所以内容会更新。交接后如果要交付桌面版，仍然要重新跑打包脚本（见 8.2）。

已知边界（暂不处理）：桌面版和本机 `state_bridge` 同时存在时，桌面页面也会连上 8765（硬链接 mtime 相同，旧构建检查会通过），此时“巅峰池 ↻”会打到仓库服务而不是 exe 旁边。需要时再单独处理。

---

## 4. 本地服务与保存接口

`scripts/state_bridge.py` 是网页版的后端，负责静态页面和固定目录读写。

### 4.1 主要接口

| 接口 | 作用 |
|---|---|
| `GET /api/ping` | 页面探测服务；返回 `ok / root / state / page_mtime / version=2 / features` |
| `POST /api/peak-refresh` | 页面内刷新巅峰池，执行 `weekly_peak_update.py --force` |
| `POST /api/state/<name>` | 写 `references/state/` 下的编辑状态 |
| `GET /api/state/<name>` | 读单个状态文件 |
| `GET /api/systems` | 列 `references/systems/` 的实际文件清单 |
| `GET /api/system-file/<name>` | 读单个体系文件 |
| `POST /api/system/<name>` | 写单个体系 JSON |
| `POST /api/system-delete/<name>` | 删除单个体系 JSON |
| `GET /api/lineups` | 读阵容目录（一个阵容一个文件 + `_index.json`） |
| `POST /api/lineup/<name>` | 写单个阵容 JSON |
| `POST /api/lineups-index` | 写阵容顺序和当前选中 |
| `POST /api/lineup-delete/<name>` 或 `DELETE /api/lineup/<name>` | 删除单个阵容 |

根路径 `/` 现在 302 到页面；`data/`、`scripts/`、`.git/` 不在服务范围内（见 4.3）。

### 4.2 服务版本与旧进程

`/api/ping` 现在带 `version` 和 `features`（`peak-refresh` / `systems-scan` / `lineups`）。页面点刷新拿到 `not found` / `HTTP 404` 时会直接提示“本地服务是旧版本（没有刷新接口）：关掉启动窗口后重新双击 `打开页面.bat`”，不再把 404 原样抛给用户。

这个坑仍然存在：页面 `bridgeBoot()` 只用 `/api/ping` 判断“服务在不在”。所以**改完 `state_bridge.py` 必须重启服务**，否则 8765 上还是旧进程。

```powershell
# 查 8765 是哪个进程
Get-NetTCPConnection -LocalPort 8765 -State Listen

# 结束旧进程后用固定解释器重新启动
Stop-Process -Id <PID> -Force
$py = 'pythonw.exe'
Start-Process $py -ArgumentList 'scripts\state_bridge.py --no-open' `
  -WorkingDirectory 'seer-peak-pvp' -WindowStyle Hidden
```

注意：**别用 PATH 上的 `pythonw`**。IDE、沙箱或虚拟环境也会往 PATH 里塞 `pythonw.exe`，写进启动项后换环境就失效（这次就踩到了：PATH 解析到的是临时沙箱解释器）。启动项和重启都应指向正式安装的绝对路径。

验证：

```powershell
Invoke-RestMethod http://127.0.0.1:8765/api/ping
Invoke-WebRequest http://127.0.0.1:8765/api/peak-refresh `
  -Method Post -ContentType 'text/plain;charset=UTF-8' `
  -Body '{"force":false}' -Headers @{Origin='http://127.0.0.1:8765'}
```

`force:false` 只做“本周是否已经更新”的检查，不会重复抓取，适合验证接口。

注意：页面上的按钮固定发 `force:true`（点一次就重抓），所以服务返回的 `updated` 在这种调用下恒为 true，页面不再拿它做判断。

### 4.3 静态范围与 CORS

静态服务只放行两个目录：

- `references/`（页面、状态、体系、阵容）
- `assets/`（立绘、头像、属性图标）

`data/`、`scripts/`、`.git/` 一律 404。以前 `directory=ROOT` 会把 `.git/config` 和全部数据文件都挂在 `127.0.0.1` 上，任何本机页面都能读。

写接口只允许本机页面来源：

- `http://127.0.0.1:*`
- `http://localhost:*`

读接口的 CORS 只回显上面两个来源；`Origin: null`（`file://` 页面、任意站点里的 sandbox iframe）**只对 `/api/ping` 放行**，其它接口不带 `Access-Control-Allow-Origin`。改 CORS 时不要退回通配符，也不要把 null 放给全站。

---

## 5. 数据源与构建链路

### 5.1 页面源文件

**不要直接改**：

```text
references\spirit_synergy_view.html
```

它是构建产物。真正的源文件是：

```text
scripts\synergy_view_template.html
scripts\build_*.py
scripts\rebuild_view.py
```

### 5.2 重建页面

```powershell
python scripts\rebuild_view.py
```

它会：

1. 读取模板、`references/state/`、`references/systems/` 等；
2. 把 `state/view_counter_adds.json` 与 `references/counters/` 按 mtime 双向合并（谁新谁算数，手改目录不会被页面值吞掉），再重建 `references/catalog/counter_groups.json`；
3. 生成 `references/spirit_synergy_view.html`；
4. 更新 `build/desktop/app/references/` 和 `dist/desktop/SeerPeak/_internal/app/references/` 的副本；页面和 `peak_status.json` 都用硬链接，三份内容保持一致。

改首页默认精灵：

```powershell
python scripts\rebuild_view.py --default 3613
```

不传就保留当前值；传了必须已在主列表里，否则直接报错。不要再跑已废弃的 `build_synergy_view.py`。

构建完成后建议核对三份文件哈希一致：

```powershell
Get-FileHash references\spirit_synergy_view.html -Algorithm SHA256
Get-FileHash build\desktop\app\references\spirit_synergy_view.html -Algorithm SHA256
Get-FileHash dist\desktop\SeerPeak\_internal\app\references\spirit_synergy_view.html -Algorithm SHA256
```

### 5.3 可编辑数据的落点

| 用户操作 | 落点 |
|---|---|
| 精灵字段编辑 | `references/state/edits/<字段>/<id>.json`（评级也是其中一个字段目录） |
| 快捷特色词 | `references/state/role_presets.json` |
| 主列表软删除 | `references/state/view_deletions.json` |
| 从隐藏库加入主列表 | `references/state/view_library_adds.json` |
| 相似定位补员 | `references/state/view_role_adds.json` |
| 被克制补员 | `references/state/view_counter_adds.json` →（重建时）`references/counters/owner-<id>.json` |
| 体系 | `references/systems/<体系名>.json` |
| 阵容 | `references/lineups/<阵容名>.json` + `_index.json` |

`references/catalog/systems.json` 是聚合表，由 `merge_systems.py` 生成；`references/catalog/counter_groups.json` 由 `pick_groups.py` 从 `references/counters/` 生成（`rebuild_view.py` 会自动更新它）。这两个都不要手改。

---

## 6. 2026-12-11 这轮改了什么

### 6.1 页面缩放：内容层缩放（未改动）

结构是 `#pageScale` 只缩内容，`#zoomDock` 在它外面固定右下角；范围 75%–150%，步进 5%，点百分比重置 100%，用 `localStorage["seer_peak_page_zoom"]` 记忆。

**交接约束**：不要改回“根节点 zoom + 控件反向缩放”。

### 6.2 左侧精灵列表：固定、紧凑、首行对齐（未改动）

`.picker` 吸顶、`syncPickerTop()` 写 `--picker-top`、`syncPickerListHeight()` 按缩放后视口算高度、`snapPickerScroll()` 把列表顶部对齐整行。改行高/头像尺寸后要重新看 100% / 120% / 手机断点。

### 6.3 巅峰池刷新改为程序内（未改动）

页面左侧“巅峰池 MM-DD ↻” → `POST /api/peak-refresh` → `weekly_peak_update.py --force` → 页面重载。日志 `dist/logs/peak-weekly.log`；不注册 Windows 计划任务。

### 6.4 默认精灵

`DATA.default` 现在由 `rebuild_view.py --default <id>` 维护，不再依赖已废弃的 `build_synergy_view.py`。

### 6.5 交接前修的（这一轮）

1. **被克制数据链修通**（`check_roster.py` 恢复 0 错误）  
   页面只写 `state/view_counter_adds.json`，而真源是 `references/counters/owner-*.json`；之前页面里给 `3516`、`4163` 加的两个 owner 只存在 state，catalog 没有，`check_roster` 于是硬失败。现在 `rebuild_view.py` 会按 mtime 双向合并两边（目录比 state 新就保留手改，否则以页面为准），补出缺失的 owner 文件并重建 catalog。页面读的是合并结果，不再是裸 state。
2. **旧页面提示修对**（`bridgeStale`）  
   以前这个变量只赋值不读：页面是旧构建时，用户看到的是“未连接固定目录服务，请双击打开页面.bat”，实际原因是该刷新。现在会提示“这个页面是旧构建（磁盘上的页面已更新），改动不会落盘：先刷新页面再改”，并在保存路径上直接短路，不再反复探测服务。
3. **静态服务收紧**  
   只服务 `references/` 和 `assets/`；`/` 302 到页面；`.git`、`data/` 不再暴露。
4. **CORS 收紧**  
   `Origin: null` 只对 `/api/ping` 回显，sandbox iframe 读不到状态文件；写接口仍然只认 `127.0.0.1` / `localhost`。
5. **`/api/ping` 增加版本标识**，页面在刷新接口 404 时提示“服务是旧版本，重启”。
6. **去掉死代码**：页面里“巅峰池已是最新”分支（`force:true` 下永远走不到）；`DATA.stats` 里没人读的 `linked / pairs / warn_pairs`。
7. **`打开页面.bat` 先探活**，避免开机自启服务在跑时又起一个 8766 实例。
8. **冒烟测试加了隔离标记**：`smoke_test.py` 注入 `window.__SEER_SMOKE__`，页面看到它就不做 `file:// → http` 跳转，避免服务在跑时探针被跳走。
9. **`doctor.py` 新增“构建新鲜度”**：`state / systems / counters / lineups` 里有文件比页面新就提示重跑 `rebuild_view.py`。
10. **文档数字对齐**：README 226 只 / 4439 条技能 / 227 条标签；scripts/README 冒烟 99 项；本文档哈希与构建时间。
11. **`peak_status.json` 的 build/dist 副本改用硬链接**，不再每次复制一份可能不同步的快照。
12. **打包脚本去掉历史硬编码 venv 路径**（`<旧工具目录>\...`），只认 `-Venv` / `SEERPEAK_BUILD_VENV` / 项目内 `.buildtools`。
13. **启动项可复现**：新增 `desktop\tools\install_autostart.ps1`，vbs 不再只存在于启动目录。
14. **拉取后魂印强化切换消失**（本轮新增）  
   三个原因叠在一起：① `soulVersionsOf` 只读内联 `DATA.media` 和库行，完全不看 `rawSoul` 覆盖层，而拉取到的新版本只写进了 `soul_mark`（一段文本），节点重建后版本仍是构建期那一条，`<2` 就不出 `UP/--`；② `mergePulled` 用 `Object.assign` 直接把库行 `soulmarks` 换成本次拉回的数组，接口某次只回当前版时老版被冲掉，还会持久化进 `PULL_KEY`；③ 版本缓存是两个 `WeakMap`，库行和 `rawSoul` 都是就地改的，节点对象没换新，旧结果一直命中。现在 `rawSoul` 连 `versions` 一起存、`applyLibraryAdds` 叠到 `node.soul_r`、`soulVersionsOf` 先吃 `soul_r`；合并改成按 id 并集且不许变少；缓存加 `soulCacheEpoch`，动过魂印数据就整体失效。
15. **旧 seerapi 数据不背这个锅**（已实测）  
   把 `<旧备份目录>`（media 12-05、230 只）的 `spirit_media.json` + `spirit_info.json` 复制进临时仓库覆盖后重建：多版本魂印仍是 57 只，集合与每只的版本列表跟当前数据**差异为 0**。旧数据恢复不了任何开关，不是数据被覆盖丢的。
16. **拉取链路加固（“拉取没更新”）**  
   ① `apiJSON` 加 `cache:"no-store"`，避免接口/CDN 回旧快照；注意**不能**手写 `Cache-Control` 请求头（会触发 CORS 预检，接口不放行时整轮拉取直接失败，实测踩过）。② `seerPages` 单页失败不再中断整轮，已取到的照常合并，并记录 `pullPartial`；提示里会写“分页第 N 页失败，本轮数据不完整”。③ 魂印索引为空时直接报“魂印接口没返回数据”，不再出现“拉取完成但 0 更新”的假成功。④ 完成提示增加“魂印索引 N 条”，方便判断是不是真的拉到了。
17. **线上数据与页面已对平（全量核对）**  
   按 `pullAll` 同一套规则重放线上 API（魂印索引 2171 条 / 11 页 + 226 只逐只取详情）：线上多版而页面少版 **0 只**，页面多版而线上少版 **0 只**，魂印索引缺文本 **0 条**。真浏览器端到端拉一次：4 秒、1986 只、新增 8 只、魂印更新 226 只、覆盖层 57 只带多版本、页面 58 只有强化开关。页头原有的“构建 YYYY-MM-DD HH:MM”标记已按用户要求移除（12-12 17:12）；确认是否最新请看文件 mtime 或本文件头部的 SHA-256。
18. **列表评级徽标换行**（20:25）  
   左栏 `.rt` 在桌面档的列宽被 `@media (min-width:641px)` 覆盖成 54px，而“暂无评级”四个 11px 字加边框正好 54px，浏览器一取整就折成两行。现在列宽 60px、`white-space:nowrap`、`overflow:hidden + text-overflow:ellipsis`，并给徽标加 `title`；5 字以上的自定评级（如“草王真可爱”）加 `rt-long` 缩到 9.5px，仍在 60px 内整串显示。三档视口（1440/1280/1100）实测：`暂无评级`、`六星半`、`草王真可爱` 都是单行且 `scrollWidth ≤ 宽度`，`meta` 无横向溢出。证据图 `docs/images/rating-one-line.png`。
19. **定位在英雄区与筛选/搜索里不一致**（20:46）  
   英雄区走 `effective()`（项目值 + 本页编辑），筛选面板的定位选项和 `filtered()` 却只读 `DATA.nodes` 的项目值。于是改了定位（比如把“兑子拦截”改成“亡语拦截”）之后，右侧显示新值、筛选列表里还是旧值，按新定位也筛不到。现在统一收口到 `effNode()`：筛选面板统计、定位/属性/评级过滤、`searchTextOf` 都认编辑后的值。旧问题还有一半来自构建滞后：`state/view_edits.json` 20:42 才写入 3033 的定位，而页面是 20:25 构建的，重建后筛选列表才出现“亡语拦截”。证据图 `docs/images/roles-consistent.png`。
20. **取消定位分类「最多 3 个」的上限**（21:14）  
   用户加第 4 个定位分类时被“定位分类最多 3 个”挡住。3 这个数是 `editor_schema.json` 里的 `limits.role_class_max` 与 `fields[roles].class_max`，前端 `commitEditor`/`addChip`、Python 侧 `editor_schema._validate_roles`、`check_roster.py` 四处都在读它。现在把这两项从 schema 删掉，四处都改成“schema 没写就不校验个数”（`class_max: null` 兜底），只保留词表校验、去重、特色 2 条 / 20 字，以及合计上限 `role_max = 5`。提示文案同步成“定位分类不限个数、特色最多 2 条，合计最多 5 条”。无头实测：给一只精灵连加 4 个分类不再报错、`commitEditor()` 返回 true。`smoke_test` 99/99、`doctor` 14 正常 / 0 警告、`check_roster` exit 0。
21. **定位分类的解释文案全删**（21:20）  
   编辑精灵里「＋分类」的菜单原来每条都挂一句解释（“主力＝队伍的赢法核心…”等），用户要求全删。现在 `roleEditor()` 只渲染分类名，不再输出 `<small>`；`core_roles.json#role_classes` 的值一并清空（键是词表本身，保留；值只是这句解释）。另外发现页面顶层还留着旧构建脚本塞进来的 `class_terms` / `role_terms` 词表副本（模板 0 处引用，删掉的解释还藏在里面），在 `rebuild_view.py` 里一并丢弃，页面体积少了约 11KB。验证：无头实测分类菜单 6 项、`<small>` 0 个、HTML 里搜不到解释原文；`smoke_test` 99/99、`doctor` 14 正常、`check_roster` exit 0。
22. **备注区右键直接打开编辑**（21:27）  
   以前改备注要先开「编辑精灵」再滚到长表单里的备注框。现在右栏备注块 `.dnote` 上右键（`oncontextmenu` → `editNoteFromHero()`）会打开编辑弹窗并直接落到备注字段：`openEditor("note")` 支持可选的聚焦键，会 `scrollIntoView` 到该字段、聚焦并把光标放到末尾；`title="右键编辑备注"` 作为提示，不改任何视觉。保存仍是原来的“关弹窗即保存”。无头实测：右键阻止默认菜单、弹窗打开、`activeElement` 是备注 textarea、光标在末尾、关闭正常；`smoke_test` 99/99、`doctor` 14 正常、`check_roster` exit 0。
23. **备注修改不保存（桌面版）**（21:39）  
   症状：改完备注、关弹窗显示是对的，但重启程序 / 重建页面后就回到旧内容。根因不在备注本身，是**桌面版从来没把编辑写进文件**：`scheduleProjectSave()` 里 `if(isDesktop()) return;` 直接短路，桌面壳的 `state/view_edits.json` 从打包那次之后就没再更新过（实测 `dist/desktop/SeerPeak/state/view_edits.json` 停在 14:14），编辑只活在 WebView 的 localStorage 缓存里，缓存一清就全没了。浏览器 + 本机服务那条路是好的（端到端实测：编辑后 `references/state/view_edits.json` 里的 `note` 立即更新，刷新仍在）。修法：① `projectSaveNow()` 增加桌面分支，走壳已有的 `save_state("view_edits.json", …)` 真写程序旁 `state/`；② 新增 `desktopLoadEdits()`，启动时 `read_state` 读回 `view_edits.json` 合并进 `DATA.editor.persisted` 并重渲染，这样重建页面、换机器、清缓存都不会丢；③ `scheduleProjectSave()` 去掉桌面短路。验证：模拟壳接口的无头实测——启动时读到磁盘备注并显示、编辑后 `save_state` 被调用且内容含新备注；浏览器端到端仍通过；`smoke_test` 99/99、`doctor` 14 正常、`check_roster` exit 0。
24. **在备注框里拖选文字会误关编辑弹窗**（21:42）  
   在备注 textarea 里按住拖动选字，鼠标划到弹窗外面再松手，浏览器会在遮罩上补一次 `click`，旧代码只看 `e.target === e.currentTarget` 就 `closeEditor()`，选中的文字白改。现在遮罩关闭改成 mousedown/click 配对：只有「按下点也在遮罩上」才关（`editBackdropDown`），在字段里起手拖出去一律不动；ESC、× 关闭路径不变。无头实测：textarea 起手拖到遮罩松手后弹窗仍开着、选中区还在，正常点遮罩能关。
25. **备注框空白、保存像没记住 / 删不掉**（21:47）  
   右栏备注有 3 行（如 3665 厉魇魔王·咤克斯：咤克斯魂印／消回合／概率突破），点开编辑却是**空 textarea**。原因是显示走 `note || mechanics || editor_note` 兜底，编辑器只读 `note`：框里没内容，一保存就等于把兜底文本当成空覆盖；反过来把框清空保存，兜底文本又顶回来，看着像「备注删不掉」。现在抽出 `displayNoteOf()` + `noteIsSet()`：右栏与编辑器共用同一口径；只要 `edits`/`persisted` 里**存过 note 键**（哪怕值是空串＝明确删光），就只认 note，不再退回 mechanics/editor_note；从没存过的才走兜底。无头实测：3665 清空保存后右栏备注块消失、再打开是空框、写回文字能恢复；4000 的正常备注不受影响；`smoke_test` 99/99、`doctor` 14 正常、`check_roster` exit 0。
26. **定位标签按词表顺序排列**（21:53）  
   定位标签原来按数据里的写入顺序显示（如 3665 显示“干扰 主力 控场 高红压制”），用户要求跟「＋分类」菜单从上到下（主力→突破手→拦截→肉盾→辅助→干扰→其他，即截图从左到右）一致。`roleTagsOf()` 改成先按 `ROLE_CLASS_KEYS` 索引给 classes 排序，词表外的自定义「特色」按原顺序排在后面；右栏、编辑 chips、筛选统计、搜索都用这一处，所以只改一个函数就全同步。无头实测：3665 变成“主力 干扰 控场 高红压制”，编辑 chips 同序；`smoke_test` 99/99、`doctor` 14 正常、`check_roster` exit 0。
27. **没备注时也保留备注框（一行空）**（22:06）  
   原来模板写的是 `noteText && showNote ? 备注块 : ""`：备注一空，整个「备注」板块连标题一起消失，看不出“这只没备注”还是“开关没开”。现在只要备注开关开着就渲染板块，内容为空也留一行（`.dnote:empty{min-height:calc(1.8em + 21px)}`，实测 44px 一行高），空框同样能右键进编辑。冒烟里“图鉴显示备注”原写死 2987，而它的 note 被清空后已按删除处理，改成动态挑真正有备注的精灵断言，并新增“空备注保留一行”。`smoke_test` 100/100、`doctor` 14 正常、`check_roster` exit 0。
28. **定位词表：特殊→其他、新增肉盾、「特色」给快捷项**（22:14）  
   用户要求：① 定位分类「特殊」改名「其他」；② 分类加「肉盾」；③ 「＋特色」除了手写，也要像分类一样点一下给常用项（先给 控场／亡语辅助／亡语拦截／封属）。词表改在 `core_roles.json#role_classes`：主力、突破手、拦截、**肉盾**、辅助、干扰、**其他**，`role_classes` 计数 7；历史值 `特殊` 在 `roster.json`（29 只）、`core_roles.json#spirit_classes`、`state/view_edits.json` 的 `classes` 里全部迁移成 `其他`（文本字段里的“特殊”不动）。「特色」快捷项走 schema：`editor_schema.json#fields[roles].custom_presets`，`roleEditor()` 多渲染一个 `.ownmenu`，点 ＋特色 弹出常用项 + 「自定义…」；限额与手写共用 `roleRoomError()`，已加的项自动禁用，重复值不再重复加。无头实测：分类菜单 7 项含肉盾/其他、特色菜单 5 项、点「亡语拦截」加进 chip 并禁用、自定义仍能输入保存；`smoke_test` 100/100（“筛选有定位组”改成按数据实际出现的值断言，新加的肉盾暂时 0 只）、`doctor` 14 正常、`check_roster` exit 0。
29. **「＋特色」最后一项改叫「其他」，点开直接是文字输入**（22:18）  
   用户看着菜单里写「自定义…」觉得多余：最后一项就是「其他」，按下去就应该直接给输入框。改法只有标签和配色：`.ownopt.ownfree` 文案「自定义…」→「其他」，去掉灰字配色（仍保留上方分隔线），点击逻辑不变（关菜单 → 就地变 `.owninput` 输入框，回车提交、Esc 取消）。顺手补了个旧词表防线：老标签页内存里还留着「特殊」，保存时会把「特殊」写回 `state/view_edits.json`，导致 `check_roster` 报 3 只非法分类（4000/4618/4749）；现在前端 `projectPatch()` 用 `normClassList()`、重建脚本用 `normalize_classes()` 都做「特殊→其他 + 去重」，旧标签页再保存也不会把旧词带回来。`smoke_test` 100/100、`doctor` 14 正常、`check_roster` exit 0。**注意：已开着的旧标签页仍要刷新一次才能拿到新词表。**
30. **「＋特色」不再弹菜单：按下就地变输入框**（22:23）  
   用户看图二重申：点「＋特色」应该直接出现「输入定位，如 主力」的输入框，不要中间那层常用项菜单。于是把第 28 条加的菜单整段拆掉：`roleEditor()` 不再渲染 `.ownmenu`/`.ownopt`，`.addown` 点击直接 `addOwnChip()`（先关掉其它 chipmenu），`rolePresets()`、`addOwnValue()`、`.ownopt` 系列 CSS、`editor_schema.json#fields[roles].custom_presets` 一并删除，hint 改成「「特色」按下就在原位输入」。限额/去重仍由 `roleRoomError()`＋`commitOwnChip()` 管。无头实测：点 ＋特色 后 `.ownmenu` 0 个、`.owninput` 1 个、placeholder「输入定位，如 主力」，回车后新增 chip「测试特色」且输入框消失；`smoke_test` 100/100、`doctor` 14 正常、`check_roster` exit 0。
31. **「＋特色」输入框原地顶位，按钮留在后面**（22:25）  
   用户要的是：点「＋特色」时按钮自己变成输入框，后面再跟一个新的「＋特色」。原来输入框插在「＋分类」左边，位置不对；现在 `addOwnChip()` 以被点的 `.addown` 为锚点插在它前面，按钮不动，等于「输入框顶掉特色位 + 后面还有特色」。另外加了一条护栏：框里已有没提交的输入框时，再点只聚焦，不再叠第二个。无头实测顺序 `主力|辅助|干扰|[+分类]|[输入框]|[+特色]`，回车后变 `…|[+分类]|测试特色|[+特色]`，连点两次仍只有 1 个输入框。`smoke_test` 100/100、`doctor` 14 正常、`check_roster` exit 0。
32. **输入框下方把快捷词加回来**（22:34）  
   上一条把菜单拆掉后，用户又说“快捷输入没了”，确认要的是那几个常用词。做法不是恢复菜单，而是在输入框下面挂一排 `.ownquick`：控场／亡语辅助／亡语拦截／封属（词表回到 `editor_schema.json#fields[roles].custom_presets`，由 `rolePresets()` 读）。点一个词＝填进输入框并立即提交成标签，整排随输入框一起收起；已在用的词置灰。坑：鼠标按下快捷词会先 blur 输入框、空值把输入框连这排词一起收走，click 就落空——给 `.ownquick` 加了 `mousedown` 的 `preventDefault()` 才稳。`addOwnChip` 里 `inp.__quick` 记着这一排，Esc／提交／清空三条路都走 `dropQuick()` 一起删。无头实测：点 ＋特色 后顺序 `…|[+分类]|[输入框]|[quick:控场,亡语辅助,亡语拦截,封属]|[+特色]`，点「控场」后变 `…|[+分类]|控场|[+特色]`，快捷行 0 个；`smoke_test` 100/100、`doctor` 14 正常、`check_roster` exit 0。
33. **「＋特色」的快捷词改成跟「＋分类」同一个下拉面板**（22:36）  
   用户贴了「＋分类」菜单的截图说“和这个风格一样”。于是把上一条那排小 chip 撤掉，`roleEditor()` 重新渲染一个 `.chipmenu.ownmenu`（同一个 CSS 组件：搜索框＋`.chipopt` 列表），选项来自 `rolePresets()`。点 ＋特色 → 输入框原地出现、同时弹出这个面板；点面板里的词就填进输入框并提交、面板收起；已在用的词置灰；搜索框照样过滤。坑：点面板选项会先 blur 输入框，空值把输入框和面板一起收走、click 落空——在 `#fields` 上给 `.ownmenu .chipopt` 的 mousedown 加了 `preventDefault()`。`dropQuick()` 改为收起面板。无头实测：面板打开、搜索框在、选项 `控场/亡语辅助/亡语拦截/封属`，点「控场」后 chips 变 `主力/辅助/干扰/控场`、面板收起、输入框 0 个；截图存 `docs/images/own-menu-style.png`。`smoke_test` 100/100、`doctor` 14 正常、`check_roster` exit 0。
34. **快捷特色词能自己加、自己删**（22:43）  
   用户要“最后一行加编辑，点下变输入框；其他行后面加 ×，用 × 删快捷词”。`.ownmenu` 的选项改成 `.chipopt.ownp`（左词右 ×），末尾一行 `.chipeditrow`「编辑」。点 × → `delRolePreset()` 从列表里去掉并重画面板；点「编辑」→ 该行就地变输入框（`.chipq.ownadd`），回车或失焦加词、Esc 退出；新词按 `custom_len` 限制、去重。用过的词不再 `disabled`（disabled 按钮连 × 都点不到），改 `.used` 只置灰、点击不提交。列表落在 `state/view_edits.json` 的 `role_presets`：`projectPatch()` 带上它，桌面 `save_state` 与固定服务写盘都写这一键，`desktopLoadEdits()` 启动时读回，`rebuild_view.apply_view_files()` 也把它内联成 `DATA.editor.role_presets`（`rolePresets()` 优先读它，缺了才用 schema 的 `custom_presets`）。无头实测：初值 `控场/亡语辅助/亡语拦截/封属/[编辑]`，点第一个 × → 剩三项，点「编辑」出现输入框，输入「震撼」回车 → 列表多一项且 `projectPatch().role_presets` 同步；`smoke_test` 100/100、`doctor` 14 正常、`check_roster` exit 0。截图 `docs/images/own-menu-edit.png`。
35. **分类里删掉「其他」**（22:45）  
   用户看到「＋分类」菜单里的「其他」说“这个其他删掉”。词表 `core_roles.json#role_classes` 去掉「其他」（现在 6 项：主力／突破手／拦截／肉盾／辅助／干扰），`stats.role_classes` 6；`spirit_classes` 快照、`roster.json`（29 只）、`state/view_edits.json`（8 条补丁）里的「其他」一并剔掉（不是改名，是真删）；`SKILL.md` 的“7 大类”改回“6 大类”。连带把旧词守卫改成“只认当前词表”：前端 `normClassList()` 用 `ROLE_CLASS_SET` 过滤，`rebuild_view.normalize_classes()` 读 `role_classes` 过滤，老标签页再把「特殊／其他」写回也会被拦掉。副作用：4816／4358／3739 原本只标了「其他」，现在没有定位（`check_roster` 只提示“83 只精灵没有定位（不阻断）”，exit 0）。无头实测：分类菜单 6 项、无「其他」，筛选里也没有；`smoke_test` 100/100、`doctor` 14 正常。
36. **「编辑」真的展开成输入框（带 × 取消）**（22:49）  
   用户反馈点「编辑」没反应。两个原因叠加：① 点「编辑」时定位输入框失焦 → `commitOwnChip('')` 里 `dropQuick()` 把整个快捷词面板收起，点击落空；② 就算面板还在，「编辑」按钮被换成输入框后原节点脱离 DOM，`document` 的“点外面收菜单”用 `e.target.closest('.chipeditor')` 判不出来，又把面板收掉。修法：空值丢弃不再收面板（只有选中词／Esc 才收）；`#fields` 的 click 先给事件打 `e.__inEditor` 标记，`document` 见到就跳过。UI 上再用 `.ownaddrow` 包一层——左边输入框、右边 × 取消，Esc/失焦同样退出。无头实测：点「编辑」后输入框在、面板仍开、× 在，输入「震撼」回车 → 列表多一项且回到「编辑」行；`smoke_test` 100/100、`doctor` 14 正常、`check_roster` exit 0。截图 `docs/images/own-menu-editing.png`。
37. **关页面后改动还在；打开 html 不再整页刷新**（22:54）  
   两个体验问题。① “退出不保存”：其实改动是写进 `state/view_edits.json` 的，但网页版从来不读它，只显示构建那一刻内联进页面的 `DATA`，所以看起来“没存”。新增 `bridgeLoadEdits()`：`STATE_BRIDGE` 在时用原生 `fetch(STATE_BRIDGE + "/api/state/view_edits.json", {cache:"no-store"})`（注意这个 GET 返回 state 原对象、没有 `ok:true`，不能用 `bridgeJson()`），把 `doc.edits` 合并进 `DATA.editor.persisted` 并 `Object.assign(node, vals)`（`classes` 先过 `normClassList`），`role_presets` 覆盖 `ROLE_PRESETS`；再读 `view_deletions.json` 重建 `deletions` 并给节点打 `marked_deleted`。② “打开 html 莫名闪一下”：根因是 `bridgeBoot()` 里 `location.protocol === "file:"` 时先画完 226 只精灵、再 `location.replace()` 跳到 `http://127.0.0.1:8765/...` 重载一遍。把脚本末尾的启动流程整体包成 `async function bootPage()`：`file:` 先 `await bridgeBoot(true)`，能跳就 `return`（一帧都不画）；http 走 `bridgeBoot(false)`，随后 `if(STATE_BRIDGE) await bridgeLoadEdits();`，再执行原来的首绘；5 秒轮询里也补了 `await bridgeLoadEdits(); renderAll();`。端到端验证（真实服务 + headless）：把 3613 的 `note` 临时改成 `RUNTIME_LOAD_TEST`，`--dump-dom http://127.0.0.1:8765/references/spirit_synergy_view.html` 能抓到该文本 → 运行时读回成立；随后已从 `_tmp_view_edits.bak` 恢复 state 并重建。`smoke_test` 100/100、`check_roster` exit 0、`doctor` 14 正常。  
   验证坑：PowerShell 里 `& chrome ... > file` 抓不到 stdout（文件常常不落盘），要用 `Start-Process -RedirectStandardOutput` 再读。
38. **一轮图鉴审计：深链接、启动兜底、轮询、加词丢字**（23:11）  
   用 CDP（Node 22 内置 WebSocket，`scripts/cdp_shots.mjs` 里那套找浏览器逻辑）无头跑真页面，先确认「0 个 JS 异常 / 0 条 console error」，再逐项压交互。查出并修掉 4 件事：① `file://` 命中服务后 `location.replace()` 不带 `location.hash`，深链接（`…html#4000`）跳转后落回默认 3613——现已带上原 hash，实测跳转后 `location.hash="#4000"`、`state.sel="4000"`。② `bootPage()` 是 async 且裸调用，任何一步抛错就是白屏且无提示——现在 `.catch()` 兜底 `renderAll()` + `console.error` + 一条 toast。③ 启动后的 5 秒 `setInterval` 在接上服务后仍永久空转——改成接上即 `clearInterval`，且只在“服务后启动”时补一次读档与重绘。④ 快捷词末行「编辑」的输入框失焦时若加词失败（重名／超长），旧代码先 `back()` 收起，刚打的字直接没了——现在失败时保留输入框并重新聚焦全选，成功路径置 `done` 防 blur 重入。  
   顺带清掉早期调试残留 `scripts/_probe_note_save.py`（会复制 `references/_diag_probe.html` 的探针）。交互回归实测：开编辑器→＋特色→编辑→输入「审计临时词」回车→列表多一项→点 × 删除→回 4 项；备注改完点 × 关闭后 `state/view_edits.json` 里确实写入（审计后已恢复备份）；51 个 py 全部编译通过，`smoke_test` 100/100、`check_roster` exit 0、`doctor` 14 正常。
39. **技能表显示官方效果编号**（12-12 13:58）  
   用户要「增加技能显示效果」，确认口径是图鉴右侧技能表，并且「显示编号、不显示来源」。做法：新增 `scripts/fetch_skill_effects.py`，按页面与精灵库真正用到的技能 id 批量请求 `https://api.seerapi.com/v1/skill/<id>`，取 `skill_effect[].effect.id`，产出 `data/seerapi/skill_effects.json`（18,732 个技能，其中 18,127 个有编号，688 KB，只存编号不存来源；`--force` 全量重抓、`--limit N` 调试、默认断点续抓）。`rebuild_view.py` 新增 `sync_skill_effects()`，按页面引用过滤后内联成 `DATA.skill_effects`（技能 id → 编号数组）。模板加 `skillEffectIds()/skillEffectChips()`，在「技能效果」文字末尾追加灰色小 chip（`#760 #699 …`，`title="官方效果编号"`）；技能没有效果文字但有编号时，效果列显示「—」+ 编号，不再整格空白。样式 `.skilltable td.e .eid`。冒烟测试加两条断言：「技能效果编号显示」（编号与 DATA 对得上）、「技能效果编号不显示来源」（chip 文本/title 里不出现 SeerAPI/api 字样），现 102/102；`check_roster` exit 0、`doctor` 14 正常。截图 `docs/images/skill-effect-ids.png`。  
   说明：`data/seerapi/skills_full.json` 里原本只有一条技能带 `skill_effects`（诛魔杀阵 17908），`seerapi_skills_cache.json` 仅 84 条，直接读现成数据几乎全空，所以才补了抓取脚本；以后技能更新重跑该脚本再 `rebuild_view.py` 即可。
40. **全删「来源 / 验证资料」这一层**（12-12 14:08）  
   用户要求「所有来源验证资料相关文件代码全删」，经确认四组全删。删除文件：`references/catalog/` 下 `source_markers.json`、`full_audit.json`、`chain_audit.json`、`depth_audit.json`、`soul_text_gaps.json`、`tier_gaps.json`、`voided_drops.json`、`spirit_media_report.json`，以及两个 `*.bak-20261211-230024` 垃圾备份；删除脚本：`build_full_audit.py`、`build_chain_audit.py`、`build_depth_audit.py`、`compare_souls.py`。代码侧：`check_roster.py` 1589→1156 行（删三个审计校验函数、来源白名单与 tier/soul 缺口校验、同定位里的 evidence_grade/sources 校验）；`doctor.py` 去掉「全量复查」项；`rebuild_view.sync_systems` 不再读审计文件写 stats；`update_systems.py` 去掉 `--audit`；`sync_derived.py` 不再生成 tier/suspect 队列；`sync_catalog/editor_schema/build_strength/systems_index/build_spirit_index/build_spirit_media/query` 同步删引用与字段。数据侧：`editor_schema.json` 的 `system_fields` 去掉 evidence/sources/review_note；`systems.json` 剥掉 112 个证据字段与顶层 `evidence_grades`，`references/systems/*.json` 同样剥掉 112 个（防止 merge 再带回）；`roster.json` 的 133 个 `sources`、`strength.json` 的 1 个 `sources` 与不再生成的统计键一并清掉。模板去掉术语卡的 `.tsrc`「SeerAPI 术语表／异常状态／魂印原文」标签与 `TERM_SRC`，新建体系草稿不再写 `evidence/sources/review_note/evidence_grade`。文档（README / scripts/README / STRUCTURE / catalog/README / SKILL）删掉对应文件行、命令与「证据等级」口径。验证：46 个 py 全部编译通过，重建 14,956,654 字节，`check_roster` exit 0、`doctor` 13 正常／0 警告、`smoke_test` 102/102。
41. **技能效果改成一条一行、编号靠右**（12-12 14:26）  
   用户要求「效果1 代码id / 效果2 代码id」这样排，并且明确不要前端拿文本拆句凑编号。做法：`fetch_skill_effects.py` 改成存官方逐条效果——`skill_effect[].info` 与 `skill_effect[].effect.id` 成对写进 `data/seerapi/skill_effects.json`（`format: 3`，值形如 `[["命中后5%令对方中毒", 11], …]`；只存效果与编号、不存来源）。全量重抓 18,732 个技能，18,127 个有效果，2.99 MB。模板 `skillEffectRows()/skillEffectHtml()` 按行渲染 `.eline`（左效果、右 `#编号`），样式改 `.eid` 为右对齐等宽数字、去掉原来的灰底 chip；技能效果文字优先用官方逐条原文，取不到时才回退 `sk.e`，没有编号的技能仍只显示整段文字。`rebuild_view.sync_skill_effects()` 仍是构建时按页面用到的技能过滤后内联，不在运行时请求或拼装。页面对应行从 14.96 MB 涨到 17.61 MB。冒烟新增「技能效果一条一行」断言，现 103/103；`check_roster` exit 0、`doctor` 13 正常。截图 `docs/images/skill-effect-lines.png`。
42. **修「拉取更新出强化魂印后，强化版专属名词不显示」**（12-12 14:38）  
   根因在名词归属缓存：术语区的「精灵专属名词」是按当前魂印正文反查归属的（`termOwnerMap()`，全页扫描、整表缓存），缓存签名只看节点数量／删除数／首尾 id，不看魂印文本。拉取更新或点 UP/-- 切版本时 `soulCacheEpoch` 会加一、`soulOf()` 已返回新文本，但归属表仍是旧文本算出来的，新词归不到这只精灵，`termOwns()` 判 false，强化版的专属名词整段不显示。修法：`soulCacheInvalidate()` 里同时清 `termOwnerCache/termOwnerSig`；`setSoulVariant()` 切版本时也清一次。另外 `build_soul_terms.py` 以前只扫 `library.soul`，强化版只落在 `soulmarks` 时新词进不了词典，现在把 `soulmarks` 各版本一起扫。冒烟加 4 条：强化版专属名词显示（4186 新版的「金祖之龍／玄源之㡣」）、切旧版不显示、切回恢复、`soulCacheInvalidate()` 会重置归属缓存，现 **110/110**；`check_roster` exit 0、`doctor` 13 正常。重建 17,609,962 字节。
43. **强化魂印的新词在运行期直接补进词典 + 自带释义归本精灵**（12-12 14:43）  
   第 42 条只解决「词已在离线词典、归属表算旧了」。真机拉到的强化魂印只存在 `localStorage`（`RAW_SOUL_KEY`）和内存里，磁盘构建语料看不到，新出现的专属词根本不在内联 `DATA.terms`，`termHits()` 里 `!TERM_DATA[name]` 直接跳过，照样不显示。做法：把 `TERM_MODE_RE` 的构建抽成 `buildTermModes()`；新增 `ensureRuntimeTerms()`，签名 `soulCacheEpoch + 节点数`，变了就扫当前每只精灵的魂印正文，把形如 `名称：≥8字释义` 的段补进 `TERM_DATA`（过滤精灵名、状态/效果/技能…结尾、该/若/自身…开头的短语），有新增就重建正则；在 `termOwnerMap()`、`termHits()`、`soulHtml()` 三处入口调用。`soulCacheInvalidate()` 与 `setSoulVariant()` 同时重置 `termRuntimeSig`。另加一条归属规则：魂印里自带「名称：释义」的词直接归释义所在精灵（`inlineOwned`），避免同名词在别家魂印里撞车导致整词不显示。冒烟加「强化魂印新增名词即时显示」（给 4186 注入含 `猎龙之誓：…` 的假新版，断言术语区出现该词），另修一条更致命的问题：`refreshRawSoul()` 以前把「只回一条 soulmark」的版本表直接丢掉、只写 `soul_mark`，而 `soulVersionsOf()` 优先用资料层/库里的旧版本，`soulOf()` 于是返回旧文本——单条拉取时拉到的强化魂印根本不显示，新名词自然也没有。现在 `applyLibraryAdds()` 对单条也挂一条 `soul_r`（id 取 `sid`）。冒烟再补两条走完整链路（`refreshRawSoul` → `applyLibraryAdds` → 渲染）：单条拉取后魂印正文是新版、新名词即刻显示，现 **110/110**；`check_roster` exit 0、`doctor` 13 正常／0 警告。重建 17,612,328 字节，SHA-256 `12C9B616…C233CA`。
44. **强化魂印的专属名词不在词典：术语表增量 + 库内精灵链路**（12-12 17:04）  
   用户截图 3994 暴乱·格劳瑞：魂印已切到 UP 强化版、正文里明明有「狂怒之雷／鸣銮之罚」，术语区却写「本魂印无精灵专属名词」。查因：这两个词是这次更新才进 SeerAPI 术语表的（id 605／606，kind 1），页面内联的 `DATA.terms` 还是 564 条的构建期快照，`termHits()` 查不到就跳过；运行期「按魂印原文补词」也救不了，因为原文里没有 `名称：释义` 段。修法两条：① `fetch_glossary.py` 重抓术语表（607 条）→ `build_soul_terms.py` 重建（567 条，术语表 517／原文定义 49）→ 页面内联；② 模板加 `pullGlossaryTerms()`，每次拉精灵顺带分页抓 `glossary_entry`，只把内联词典没有的词按官方 kind 分档写进 `TERM_DATA`，并存在 `EDIT_KEY_glossary`，下次打开先并入再建正则；术语抓取失败只跳过术语，不影响精灵拉取。验证：用 3994 的真实强化魂印走 `mergePulled`→`applyLibraryAdds`→渲染，术语区出现「狂怒之雷／鸣銮之罚」；冒烟加两条（库内精灵强化魂印显示、专属名词显示），现 **112/112**；`check_roster` exit 0、`doctor` 13 正常／0 警告。页面重建 17,615,077 字节，SHA-256 `FAC92A9B…4E0531`。
45. **魂印强化默认开**（12-12 17:10）  
   用户口径：每次打开都从强化版开始，不要恢复上次点过的旧版。做法：`soulPicks` 启动时清空（不再读 `EDIT_KEY_soul_variant`），`setSoulVariant()` 也不再写 localStorage，手动切 UP/-- 只在本次会话有效；`chosenSoulVersion()` 仍取 id 最大（最新＝强化版）。冒烟加「魂印强化不记住旧版选择」，现 **113/113**；`check_roster` exit 0、`doctor` 13 正常。页面重建 17,615,122 字节，SHA-256 `C406F1F1…E85A51`。
46. **页头标题精简 + 去掉构建时间**（12-12 17:12）  
   用户口径「去掉这个字」，确认后按「全部」处理：标题「赛尔号巅峰 PvP · 精灵与体系」去掉中间点与「与」，改为「赛尔号巅峰 PvP 精灵体系」（`<title>` 与 `<h1>` 同步）；页头右侧「构建 YYYY-MM-DD HH:MM」整段移除——`#buildStamp` 元素、`.build` 样式、启动时写 `DATA.build` 的代码一并删掉，不留空壳。冒烟仍 **113/113**，`check_roster` exit 0、`doctor` 13 正常。页面重建 17,614,691 字节，SHA-256 `BC48D8FD…A9C01F`。
47. **页头标题整段删除**（12-12 17:22）  
   第 46 条只删了中间点和「与」，用户回「没删干净」「全部都删包括图片里的字」，即页头那几个字一个不留。做法：删掉 `<h1>` 整行；连带清掉三条 `header h1` 样式和移动端 `header .build` 选择器，避免留死代码。`<title>` 仍保留（浏览器标签用，不在页面上显示）。冒烟 **113/113**、`check_roster` exit 0、`doctor` 13 正常。页面重建 17,614,490 字节，SHA-256 `916932F3…A2B99B`。
48. **觉醒前后种族值跟随魂印强化开关**（12-12 17:24）  
   用户指出：觉醒前后六维不一样（3994 暴乱·格劳瑞 觉醒前 745、觉醒后 790），但页面上切 UP/-- 种族值不动。查 SeerAPI：`pet.base_stats` 只是觉醒前，觉醒数据在 `pet_advance`，且带 `soulmark.id`（3994＝2176，正是强化版魂印）。做法：新增 `fetch_pet_advance.py` 抓 29 只觉醒写 `data/seerapi/pet_advance.json`（精灵 id→{soul_id, stats}）；`rebuild_view.sync_race_adv()` 内联成 `DATA.race_adv`；模板 `raceStatsOf()` 按当前选中魂印版本判断——当前版本 id 等于觉醒绑定的 soul_id 就用觉醒六维，否则用 `DATA.race`。拉取时 `pullAwakenStats()` 顺带抓 `pet_advance` 增量存本机（`EDIT_KEY_race_adv`），新觉醒不用等重构建。冒烟加两条：强化开总和 790、关强化回 745，现 **115/115**；`check_roster` exit 0、`doctor` 13 正常。页面重建 17,617,650 字节，SHA-256 `0BA09E28…D7D177`。（此条行为已于 2026-12-14 第 61 条废止：觉醒是精灵形态，不再随 UP/-- 变化。）
49. **部分精灵魂印标签不显示：raw 被清后标签反查失效**（12-12 17:32）  
   用户截图 3994 暴乱·格劳瑞 魂印标题下没有「强攻／额外伤害」标签。查因：`soul_tags_by_library()` 靠 `data/seerapi_media/raw/soulmark_tag/*` 与 `raw/soulmark/*` 反查，这两份 raw 在 12-11 清理来源资料时被删，标签名表为空，只有内联主表 227 只保留旧标签，其余全库精灵一律没有——重建日志一直是 `soul_tags 227 -> 227`。做法：新增 `fetch_soulmark_tags.py`，抓 `soulmark_tag?expand=true` 的 20 类（自带成员魂印列表）反查成 `data/seerapi/soulmark_tags.json`（2092 条魂印）；`soul_tags_by_library()` 在 raw 缺失时读这份成品表。重建后 `soul_tags 227 -> 1596`。前端另加 `pullSoulTags()`：拉取时抓同一接口，给内联里没标签的精灵补上并存本机（`EDIT_KEY_soul_tags`），打开时先并入。冒烟加两条（库内精灵魂印标签显示、标签覆盖 1596 只），现 **117/117**；`check_roster` exit 0、`doctor` 13 正常。页面重建 17,664,408 字节，SHA-256 `F588D1E8…9E681A`。
50. **体系连线端点按卡片实测盒子算**（12-12 18:29）  
   用户截图「登场异常 → 登场不死」画布的连线穿过卡片、端点不在卡片边上。原实现精灵卡固定用 `--card-w/--card-h` 常量算中心，但 `.cnode` 高度会随名字换行（「上古魔尊·库贝萨」两行）和头像晚到而变化，常量与实际盒子不一致时线就插进卡片。做法：新增 `petBox()`——能取到 `#sysNodes .cnode[data-id]` 就量 `offsetLeft/Top/Width/Height`，取不到才回退常量；`edgeEnd()`、标签避让矩形、舞台 `needW/needH` 全部改用实测盒子；头像 `load/error` 后 `scheduleEdges()` 重量一次；窗口 resize 时若体系管理开着也重绘。截图 `docs/images/sys-lines.png` 复核涂蝶体系连线贴边。冒烟 **117/117**（连线几何/坐标 1:1/落库等既有断言全过），`check_roster` exit 0、`doctor` 13 正常。页面重建 17,680,238 字节，SHA-256 `63C09490…C82077`。
51. **工具栏上移到图鉴卡右上、页面整体上移**（12-13 00:52）  
   页头大标题删掉后 `header` 只剩一行按钮，仍占一整行，详情卡顶部右侧空着一大片。做法：`@media (min-width:1281px)` 下 `.wrap{position:relative}`，`header` 改为 `position:absolute;top:28px;right:36px;z-index:30;margin:0;min-height:0;flex-wrap:nowrap`，隐藏 `header .sp`，`.layout{margin-top:0}`；同时把 `.wrap` 的 `--picker-top` 设为 20px，让左侧列表的 sticky 位置跟详情卡顶边对齐（原来固定 68px 是按 header 占位算的，header 浮走后会空出一截）。header 脱离文档流后列表与详情整体上移约一行高度，按钮行落在详情卡右上空白（6 点徽标左侧、定位区上方）。≤1280 保持原来的整行 header，避免按钮压到左列表或 6 点徽标。浅色/深色 1750 与 1285 宽截图见 `docs/images/header-toolbar.png`、`header-toolbar-dark.png`、`header-toolbar-1285.png`。顺带把新体系「固化」并入聚合（`merge_systems.py`，29 套 / 48 条联动）。冒烟 **117/117**、`check_roster` exit 0、`doctor` 13 正常/0 失败。页面 17,681,692 字节，SHA-256 `B3933A4F…1324C86`。
52. **图鉴「所属体系」不再凭空补出备选精灵**（12-13 00:59）  
   用户截图 `嬴荡公式` 详情图里出现 3 只（极渊 DS-001、始皇帝·嬴政、圣光莫妮卡），但体系真实成员只有前两只。根因：该体系 `chain_edges` 里有 `[4797, 3711]`（正文里写的是「并列位二选一」），`members/core` 只有 4797、4468；`renderSystems()` 原来把每条边的两个端点都 `push` 进节点列表，再用画布缺坐标的默认格补一张卡，于是 3711 被凭空画出来。修法：画布节点只由 `core/support/counter` 决定，`chain_edges` 只在两端都是成员时才画，悬空边不再生成卡片；体系 JSON 未动，备选关系仍保留在 `alternatives` 和正文。截图 `docs/images/system-win-dang.png` 复核只剩 2 张卡。顺带按 `check_roster` 提示跑 `pick_groups.py --write` 同步 `view_role_adds.json`（35 组）。冒烟 **117/117**、`check_roster` exit 0、`doctor` 13 正常/0 警告/0 失败。页面 17,681,993 字节，SHA-256 `96441BEE…570DF`。
53. **全库死代码 / 硬编码审计**（12-13 13:36）  
   用 `pyflakes` + AST 引用扫描 + CSS/ID/常量引用扫描过全部 `scripts/*.py`（54 个）和 9,136 行模板。修掉的真实问题：① `query.py` 的参数分发整段被删过，`hit` 未定义，`python query.py 皮神` 直接 NameError；已恢复 `--id/--tag/--attr/--tier/--top/--dropped/--system/--role` 与无参汇总入口，并删掉文档里已不存在的 `--audit`、修正过期数据层说明。② `pyflakes` 清到 0：`check_roster.py` 未用的 `datetime/itertools/excluded_ids/content_type`、`rebuild_view.py#outside_added`、`build_synergy_view.py#system_labels/name_to_key`。③ 模板删除未用的 `.build[hidden]`、`LD_DIR`、`--z-edge`，以及 `.pkitem` 的不存在样式注释。④ `editor_schema.system_labels()` 随旧脚本一起删掉。⑤ `install_toolchain.ps1` 默认路径从个人目录 `<旧打包目录>` 改为仓库下 `.buildtools`。文档同步：smoke 99→117、体系 28→29、页面 13/14→17 MB、SKILL 当前口径 21/34→29/48、图鉴 1203→1204（2987–4971）。仍保留未动、需用户定夺的两块：`build_synergy_view.py`（782 行旧构建脚本，文档明确标「只作参考」）和 `editor_schema.validate_spirit_edit()` 及其 7 个私有校验器（160 行，当前无任何入口调用）。校验：冒烟 **117/117**、`check_roster` exit 0、`doctor` 13 正常/0 警告/0 失败、`editor_schema` invariants OK、`audit_mechanics` 0。页面 17,681,792 字节，SHA-256 `6455A35E…9FAA6`。
54. **隐藏库补录幻影蝶 #2724**（12-13 13:49）  
   用户要求隐藏库增加「幻影蝶」。SeerAPI 名称检索到 `2724`（暗影系，魂印 128，21 个技能），不在常规库范围（MIN_ID 2987）且 raw 抓取层已删，`build_spirit_library.py` 无法离线重建这一只。新增 `scripts/add_library_spirit.py`：按名称/`--id` 直接走 SeerAPI 抓 pet、魂印、技能、属性/分类，下载 H5 头像/立绘到 `assets/seerapi/pet_head|pet_body/2724.png`，按库内既有字段格式写入 `data/derived/spirit_library.json` 并重算 stats/scope；已存在时默认拒绝、`--force` 覆盖。本次写入后库 1979 只（魂印 1 版、技能 21 条、本地双图），`rebuild_view.py` 已同步进页面内联库。注意：这只是隐藏库补员来源，不会自动进主列表，用户仍需在「＋」里选中后添加。校验：冒烟 **117/117**、`check_roster` exit 0、`doctor` 13 正常/0 警告/0 失败。页面 17,686,652 字节，SHA-256 `52D05433…08042D`。
55. **评级拆成独立文件 `state/view_ratings.json`**（12-13 14:05）  
   用户要求「评级单独一个文件」。把 226 条页面评级从 `state/view_edits.json` 的 `edits[].rating` 迁到 `references/state/view_ratings.json`（`{schema_version, generated_at, ratings: {"2987": "六星半", …}}`），`view_edits.json` 只保留定位/备注/重点技能等其它字段，不再写 `rating`。迁移同时处理 `dist/desktop/SeerPeak/state/` 的 93 条桌面存档；旧 `.bak-*` 仍可回溯。前端：`projectPatch()` 拆出 `ratingPatch()`，保存时分别写两个 state 文件（桌面 `save_state` 与本地服务 `bridgeWriteState` 都写两份）；`desktopLoadEdits()` / `bridgeLoadEdits()` 启动读回评级，旧 `view_edits` 里残留的 rating 作兼容回退，5 秒轮询只在没有未保存改动时同步本地 `edits`，不会把正在编辑的评级盖回旧值。构建：`rebuild_view.apply_view_files()` 最后应用评级文件，`editor.persisted` 同时合并两份；`build_spirit_index.py`、`build_synergy_view.py` 同步改读新文件。校验：冒烟 **117/117**、`check_roster` exit 0、`doctor` 13 正常/0 警告/0 失败；页面内联 226 条评级、`projectPatch().edits` 172 条且 0 条带 rating。页面 17,691,956 字节，SHA-256 `CAACD5A2…72CADA1`。
56. **所有可编辑字段按「字段目录 + 每只精灵文件」拆分**（12-13 14:19）  
   用户要求除 SeerAPI 原始资料外，其余用户可编辑数据都拆成单独文件；确认粒度是「一类数据一个文件夹，里面放对应精灵的文件」，隐藏库不预生成编辑文件。新增 `scripts/edits_store.py`，真源改为 `references/state/edits/<字段>/<id>.json`（`rating`、`note`、`play`、`roles`、`classes`、`aliases`、`status`、`soul_mark`、`portrait`、`skills`、`key_skills`、`custom_fields`），快捷词独立为 `state/role_presets.json`；原 `view_edits.json` / `view_ratings.json` 已删除（旧文件读取回退已在第 57 条删除）。页面通过 `/api/state/edits` 读写聚合快照；桌面壳 `launcher.py` 直接读写同一目录。写入默认只增量写，只有页面提交完整快照并带 `replace:true` 才删除已撤掉的字段文件，防止局部写入清空其它存档。构建链路 `rebuild_view.py`、`build_spirit_index.py`、`build_synergy_view.py`、`editor_schema.py` 全部改走 `edits_store`。校验：冒烟 **117/117**、`check_roster` exit 0、`doctor` 13 正常/0 警告/0 失败；226 只主列表编辑与 226 条评级读回正常。页面 17,691,047 字节，SHA-256 `6EE649C8…F91ACCD`。
57. **迁移后的死代码清理 + 列表标签错位修复 + 全量编辑保留**（12-13 19:05）  
   用户全权交接后做的一轮检查与修复：① 列表行标签（`3ban`／`专家级`／`10点`）在单栏和宽行场景漂浮到行中间，根因是 `.picker .meta{justify-content:space-between}` 命中了 `#list .meta` 的 grid，已给 `#list .meta` 单独加 `justify-content:start;margin:0`，900/1440/1680 实测标签与名称左对齐。② 删掉模板里读取已删除 `view_edits.json`／`view_ratings.json`／`legacy.role_presets` 的启动回退（每次启动必然 404 两次）以及对应旧注释。③ `rebuild_view.apply_view_files()` 不再跳过「不在当前节点」的编辑行，全部写入 `editor.persisted`，避免隐藏库精灵的编辑在页面全量保存时被当成已撤掉删除。④ `editor_schema.py` 删掉整段无入口的校验器与 `empty_fields()`（697→207 行），`rebuild_view`／`build_spirit_index` 删除 `view_edits` 兼容回退。⑤ 修一处保存逻辑：`edits_store.write_all(..., replace=False)` 默认不删文件，只有页面带 `replace:true` 才隔离删除；桌面 `launcher.write_edits_doc` 同规则。⑥ 重启 8765 服务到新代码（旧进程 PID 8196 → 新 PID 11152）。校验：`pyflakes` 全量 0、`py_compile` 全过、冒烟 **117/117**、`check_roster` exit 0（33 条 classes 快照漂移 WARN）、`doctor` 13 正常/0 警告/0 失败/1 待定、`editor_schema` invariants OK、`audit_mechanics` issues 0。数据：`state/edits` 1727 文件（rating 228），页面 `editor.persisted` 229 条。页面 17,689,780 字节，SHA-256 `5ECC7333…D73469`。
58. **删除「战术说明」编辑功能**（12-13 22:37）  
   按用户要求整项删除，不做隐藏字段：`editor_schema.json` 移除 `play` 字段（label 战术说明），可编辑字段 12→11；模板 `EDIT_FIELDS`、节点默认对象、`tall` 兼容分支同步去掉 `play`；`edits_store.DEFAULT_FIELDS` 移除 `play`；`rebuild_view.apply_roster_fields()` 不再把 roster 的 play 写进节点，删除 `backfill_play()` 及其调用；`strip_deprecated_layers()` 顺便清掉旧页面里遗留的节点 `play`、`audit.play_chars`、`audit.review_priority` 和含「战术说明」的 `audit.conflicts` 文案。文件：删除 `references/state/edits/play/`（170 个文件，其中 22 个非空值与 roster 原文逐字相同，无独有用户数据）与 `dist/desktop/SeerPeak/state/edits/play/`（94 个），并清掉空的 `status` 目录。顺手修 `check_roster.py`：它仍从 schema 读已不存在的 `statuses` 键导致 KeyError，改为固定词表 `core/legacy/meta/niche`。文档：README 编辑项、SKILL 字段清单注释同步删掉战术说明。校验：冒烟 **117/117**、`check_roster` exit 0、`doctor` 13 正常/0 警告/0 失败/1 待定、`editor_schema` `11 fields` + invariants OK、`pyflakes` 0；页面内联字段无 `play`、节点无 `play`/`play_chars`/`review_priority`/「战术说明」，`editor.persisted` 229 条。页面 17,689,972 字节，SHA-256 `5437779C…538D6D05`。
59. **种族值改成大字排版 + 双攻低项缩小**（12-13 22:54）  
   按用户口径去掉六格小卡片列表：`.race` 去掉外框底色与每格背景/边框，只留一条顶部细分隔线；标签 10→12.5px、数值 12.5→21px、总和 16→24px。`raceHtml()` 增加物攻/特攻对比——`v[1] < v[3]` 时「特攻」格加 `.small`（16px、弱化色），反之「攻击」格缩小，相等则都不缩，一眼能看出物攻/特攻取向。实测 4604 萨芙凯特（攻击 155 / 特攻 70，特攻缩小）、4706 奥菲利娅（攻击 70 / 特攻 160，攻击缩小），1440/900 无溢出。校验：冒烟 **117/117**、`doctor` 13 正常/0 警告/0 失败/1 待定。页面 17,699,571 字节，SHA-256 `C628F081…C05AA`。
60. **解决「开启过慢」：编辑快照逐文件缓存 + 服务启动预热**（12-13 23:10）  
   CDP 实测修复前 `dcl≈1350ms`、列表/详情首次绘制 `≈2873ms`，中间约 1.5 秒空窗；逐个打点确认 `GET /api/state/edits` 单独就要 **1137ms**，是阻塞首屏的主因。根因是 `edits_store.read_all()` 每次请求都 `rglob` 1450 个 JSON 并全部 `json.loads`，Windows 上约 0.5–1.2 秒。① `edits_store.py` 增加线程安全缓存 `_FILE_CACHE[(field,key)]=(mtime_ns,size,value)`，扫描时只 `os.scandir`+`stat`，mtime/size 没变直接复用解析结果；新增/修改/删除文件均会被感知（已用临时文件实测三次）。② `read_doc()` 的 `generated_at` 改用扫描时记录的 `_LAST_MTIME`，不再为时间戳额外遍历 1450 个文件。③ `state_bridge.main()` 在 `serve_forever()` 前同步调用一次 `read_doc()` 预热缓存（冷读约 515ms，热读约 6ms）。④ 排查发现 8765 被多个残留 `state_bridge.py` 进程占用（旧进程导致测速仍走旧代码），全部清理后只留一个新 `pythonw.exe`；`curl` 实测接口 TTFB **≈18ms**、366,376 字节。修复后 `dcl≈1367ms`、列表/详情首次绘制 **≈1875ms**，比修复前快约 1 秒。顺手发现 `build/` 与 `dist/` 的页面还是 22:53 那版（17,699,571 字节），已重新 `rebuild_view.py` 并把三处硬链接对齐；当前页面 17,703,772 字节 / `6D69AD92…31CFA`。校验：冒烟 **117/117**、`doctor` 13 正常/0 警告/0 失败/1 待定、`check_roster` exit 0、`pyflakes` 0。
61. **收尾全量审计：拔掉补丁式兜底，修根因**（12-14 00:05）  
   逐脚本审查后改了这些根因，均有回归：
   ① **觉醒种族值不再跟魂印强化开关联动**：`raceStatsOf(id)` 只要该精灵有 `race_adv` 就显示觉醒后六维，`UP/--` 只切魂印正文；冒烟用例同步改为「关强化仍显示觉醒后」。② `edits_store.DEFAULT_FIELDS` 去掉已删除的 `status`，`read_all()` 只读 schema 当前字段目录，旧字段目录不会再被聚合进接口。③ `editor_schema.terms()` 的体系词表改为直接读 `references/systems/`（聚合表只做目录缺失时兜底），改单文件不再让编辑器/校验停在旧名单；顺手删掉没人用的 `system_kinds`、`statuses` 内联项。④ `systems_store.scan_dir()` 增加 `duplicate_keys` 检测，merge/rebuild/check_roster 都会报重复 key，不再后一个文件静默覆盖前一个。⑤ `media_payload._read()` 遇到「文件存在但读不出」直接抛错，不再返回空资料层把 226 只画像悄悄清空；`sync_library` 缺文件/空库也改为构建失败，不再拿旧内联顶替。⑥ `sync_race` 现在会更新已存在但值变了的六维（以前只增不改）；`sync_race_adv` 每次按 JSON 重建，删掉的觉醒不会留在页面；`sync_library_skills` 空技能也覆盖，避免旧技能表回流。⑦ 去掉 `strip_deprecated_layers` 对整只节点（含用户备注）的全局「深研」字符串替换，只清审计字段，避免默默改用户原文。⑧ 原子写补齐：`systems_store.write_json`、`pick_groups.write_json`、`build_spirit_media.write_if_changed`、`add_library_spirit`、`rebuild_view` 的写回/聚合表/被克制文件，以及桌面 `launcher` 的编辑缓存。⑨ 桌面 `read_edits_doc()` 加与网页同口径的 mtime/size 缓存：1450 个文件冷读 417ms → 热读 6ms；`打开页面.bat` 只接管 `version==2` 的服务，避免旧 8765 进程把页面顶回旧 API。⑩ `check_roster` 的 classes 快照警告只对「未在前端改过 classes」的精灵生效，33 条永久 WARN 归零，同时保留对真正漏同步的检查；删掉 `edge_consts` 无人引用的 `edges_fingerprint` 及死常量。⑪ 清掉纯死数据：节点/参照对象的 `status` 字段、内联 `editor.editable` 白名单副本（前端已按 FIELDS/EDIT_FIELDS 渲染），以及 `dist/desktop/SeerPeak/state/edits/status` 94 个残留文件。  
   校验：冒烟 **117/117**、`doctor` 13 正常/0 警告/0 失败/1 待定、`check_roster` exit 0 且无 WARN、`editor_schema` schema 3.2/invariants OK、`audit_mechanics` issues 0、`pyflakes` 0、`compileall` 0。页面 17,700,254 字节 / `B846B67C…A6FE8`，三处硬链接一致；8765 已换新服务，`/api/state/edits` TTFB≈8ms。最终 CDP 复测（热缓存）`dcl≈799ms`、列表/详情 `≈1147ms`、237 行无脚本报错；实测关掉「魂印强化」后觉醒六维仍为 790。
62. **手机端与体系计数收尾审计：清掉多余体系与死代码**（12-14 12:45）  
   桌面页面内联仍带已退役的「固化」体系（目录 28 个文件，页面 29 项）。已用 `merge_systems.py` 从目录重生成 `catalog/systems.json`（28 项），再跑默认全量 `rebuild_view.py`，页面 `DATA.systems` 回到 28，`check_roster` 的体系索引也变为 28；`apk/tools/build_data.py` 重生成手机端 `core.js`，体系数从 29 对齐到 28。顺手清手机端死代码：`page-detail.js` 删除无人引用的 `SOUL_CLAMP_CHARS`；`tools/serve.py`、`tools/build_apk.py` 删除未用 `os/socket/sys` 导入；`MainActivity.java` 删除只写不读的 `sheetOpen`、`SeerHost` 空桥和空的 `onPageStarted`，`core.js` 对应删除 `syncSheetHost()` 六处空调用；另删除 5 个页面只写不读的 `state.dirty` 标记。手机端 `node --check` 全过、`pyflakes` 0、`audit_systems.py` 28/0（并新增桌面页面 / 手机 core 与 `references/systems/` 的 key 集合比对，避免以后再次出现页面多一套的回归）、列表/体系/详情冒烟无 JS 异常；桌面 `smoke_test` 117/117、`doctor` 13 正常/0 警告/0 失败/1 待定、`check_roster` exit 0、`editor_schema` 10 fields/invariants OK、`audit_mechanics` 0、`pyflakes` 0。页面 17,697,410 字节 / `7C4CDCF3…11186E`，三处硬链接一致；8765/8776 已重启。文档同步：README 列表 241、体系 28；STRUCTURE/scripts README/SKILL/HANDOVER 的体系计数统一为 28。

63. **本地服务安全加固：Host 校验、静态白名单、清缓存入口**（12-14 13:36）  
   三个本地 HTTP 服务统一校验 `Host`，只接受 `127.0.0.1` / `localhost` / `::1`，伪造 `Host: evil.example` 一律 403；`SimpleHTTPRequestHandler` 的目录索引全部关掉，`/references/state/`、`/references/lineups/` 不再列文件名。`state_bridge.py` 静态层只放 `references/` 和 `assets/`，并额外封死 `references/state`、`references/lineups`、`references/systems`，页面读写仍走 `/api/state/*`、`/api/lineup/*`；`/api/ping` 去掉 `root` / `state` 绝对路径，`lineups`、`systems` 和所有 `file` 字段改回 `references/...` 相对路径。`apk/tools/serve.py` 不再把 `<工作区>` 整个根暴露，只放 `apk/index.html`、`apk/assets/**`、`seer-peak-pvp/assets/**`，`.git/config`、源码、state 全部 404；`/api/rebuild` 只接受本机 Origin。`desktop/exe/launcher.py` 开发模式同样只放 `references` / `assets`，不再挂整个项目根。桌面精灵库底部新增「清图片缓存」按钮，调用 `imgCacheClear()` 清 IndexedDB 的 `seer_peak_img_v1/img` 并回收 blob URL。`smoke_test.py` 启动时把 stdout/stderr 设为 `errors="replace"`，GBK 控制台不再因生僻字崩在结果输出。验证：`PYTHONIOENCODING=gbk` 下 117/117、exit 0；桌面 117/117；`py_compile` 全过；伪造 Host 403、state/lineups 目录 404、8776 `.git` 404、APK 签名校验通过。页面 17,698,633 字节 / `211D29DE…3D0C10`；APK 重新打包约 136 MB；8765/8776 已重启到新代码。

64. **冒烟测试不再写真实存档（收口）**（12-14 13:42）  
   第 63 条的冒烟在 `addToPick` 链路里把 `3437` 写进了 `references/state/view_library_adds.json`：只覆盖 `ldSave` / `scheduleProjectSave` 时，页面启动前已排队的 `projectSaveTimer` 仍会跑，测试里点「添加/移出」的临时状态会被 `projectSaveNow()` 落盘。现在 `scheduleProjectSave()` 第一行判断 `window.__SEER_SMOKE__` 直接返回，探针注入后再 `clearTimeout(projectSaveTimer)`、重置 `projectSaveChain`；已把误加的 `3437` 从状态文件移除（回到 16 个补员、页面可见 241），按 16 个补员重建桌面页、手机 `core.js` 和 APK。复跑桌面 117/117、GBK 117/117，均 exit 0，状态文件仍是 16 个；`doctor` 13 正常 / 0 警告 / 0 失败 / 1 待定，构建新鲜度 WARN 消失。

65. **阵容面板不再整块缩放，12 个主位恒定完整可见**（12-14 18:32）  
   用户反馈两点：① 同一缩放下操作时面板会莫名放大缩小；② 打包版里主位第 12 格变成要在棋盘里滚，还被「替换精灵」那行压住。根因是 `ldFitPanel()` 用 `transform: scale()` 缩整块面板，而且 `getBoundingClientRect()`（缩放后口径）和 `window.innerHeight`（未缩放口径）混用，页面缩放不为 100% 时算出的比例和实际可用高度对不上，于是每次重绘（加精灵、统计条换行、窗口变化）都会得到一个新的缩放值。现在面板完全不缩放，改成按可用高度算格子尺寸 `--ld-slot`：主位固定 12 格（3 行）+ 替补 1 行，格子里的头像、名字、角标本来就跟着这个变量走。口径统一：`offsetHeight` 取标题/统计条/底行高度，可用高度用 `(innerHeight − --ld-top × 缩放 − 16) ÷ 缩放`；格子范围 44–96，窗口矮到格子触底时先隐藏底部提示文案（`.ld-panel.ld-tight`），仍放不下才允许面板自身滚（滚动条不显示）。顺带把 `.ld-board` 从 `flex:none` 改回 `0 1 auto`，任何情况下替补位和提示行都不会被压住；`ldRenderGrid()` 结束也调一次 `ldFitPanel()`，统计条增减行时格子尺寸同步重算。实测（无头 Chrome）1920×1080/1680×940/1440×900/1366×768/1280×720/1100×700 × 100%/125%/135%/150% 共 24 组：`transform` 全为空、棋盘 `scrollHeight−clientHeight` 全为 0、最后一排格子不越界；只有 1280×720@150%（溢 4px）和 1100×700@150%（溢 17px）会走面板自身滚动。截图 `docs/images/ld-fit-1440.png`、`docs/images/ld-fit-1366z135.png`。校验：`smoke_test` 117/117、`doctor` 13 正常/0 警告/0 失败；8765 已返回新页（`build_id` 1797244354698）；`SeerPeak-桌面版.zip` 已用新页重打（242.0 MB，包内页面 hash 与源一致）。页面 17,700,416 字节 / `E462875A…0636B4`。

---

## 7. 当前验证基线

在仓库根执行：

```powershell
python scripts\smoke_test.py
python scripts\doctor.py
python scripts\check_roster.py
python scripts\editor_schema.py
python scripts\audit_mechanics.py
```

2026-12-14 12:45 的实测结果：

- `smoke_test.py`：**117/117 通过**
- `doctor.py`：**13 项正常，0 警告，0 失败，1 项待定**（待定项是「收录边界」：库内 775 只不在图鉴池，可查不可选）
- `check_roster.py`：**退出码 0，无 WARN**（classes 快照只对未在前端改过的精灵对账）
- `editor_schema.py`：`schema 3.2 | 10 fields | 242 editable spirits`，`invariants: OK`
- `audit_mechanics.py`：`issues: 0 / elves 133`
- `pick_groups.py --check`：退出码 0
- `pyflakes` / `compileall`：0 问题
- 手机端 `apk`：`audit_systems.py` 28 套 / 0 异常，`pyflakes` 0，`node --check` 全过

提交前至少跑：

```powershell
python scripts\rebuild_view.py
python scripts\smoke_test.py
python scripts\doctor.py
```

---

## 8. 已知问题 / 待办

### 8.1 桌面壳未重新打包

`dist\desktop\SeerPeak\SeerPeak.exe` 仍是 12-11 14:20 打的包，之后 `launcher.py`、`state_bridge.py` 和页面都改过（页面在 `dist\...\_internal\app\references` 里是硬链接，已随最近构建更新；`launcher.py` 是打包进 exe 的，必须重打）。如果这次要交付桌面版：

```powershell
pwsh desktop\exe\build_exe.ps1
```

脚本会把 `systems\`、`lineups\`、`state\` 三个用户数据目录先备份再放回，打包失败也会还原。

### 8.2 桌面版与本地服务共存（明确暂不处理）

桌面版页面也会连上 8765（硬链接 mtime 相同），此时“巅峰池 ↻”打到的是仓库服务。要支持桌面版独立刷新，需要在 `launcher.py` 里补 `/api/peak-refresh`；要彻底隔离，则桌面模式跳过 `bridgeBoot`。两者都还没做。

### 8.3 页面只把服务版本当提示

`/api/ping` 已经有 `version / features`，但页面没有据此禁用按钮，只在 404 时提示重启。想更严格可以在 `bridgeBoot` 里检查 `features.includes("peak-refresh")`。

### 8.4 工作区未提交

交接时 `git status` 有大量未提交修改和新增文件（页面模板、状态目录、体系、脚本等）。不要假设当前工作区等于最后一次 commit。

```powershell
git status --short
git diff --stat
```

### 8.5 旧魂印技能文本

旧版魂印下技能效果仍可能出现“灵茉之芯”。用户已明确不修，不要按单只精灵硬改。若以后要统一，应从魂印版本数据层处理。

### 8.6 `check_roster.py` 的历史统计

它仍会打印 `manual review: 22 historical removals`、`similar roles: 0 groups` 这类统计；`classes` 快照只对未在前端改过的精灵对账，正常应无 WARN，退出码 0。

---

## 9. 交接操作清单

1. 启动网页版：双击 `打开页面.bat`，确认 `http://127.0.0.1:8765/api/ping` 返回 `ok:true`、`version:2`。
2. 点一次“巅峰池 ↻”，确认不再报 `not found`；如果报“服务是旧版本”，按 4.2 重启服务。
3. 打开 `references\spirit_synergy_view.html`，检查：
   - 左侧列表滚动后是否固定；
   - 缩放 100% / 120% 时右下角控件是否不变形、不移动；
   - 首行是否完整，不露半张卡；
   - 弹窗打开时缩放控件是否在遮罩下面。
4. 修改页面/数据后重建：`python scripts\rebuild_view.py`。
5. 冒烟：`python scripts\smoke_test.py`，应为 117/117。
6. 体检：`python scripts\doctor.py`，应 0 警告 0 失败。
7. 需要桌面版再打包，不要直接改 `dist` 里的页面。

---

## 10. 不要做的事

- 不要直接编辑 `references/spirit_synergy_view.html`；改模板后重建。
- 不要把巅峰池刷新重新注册成 Windows 计划任务。
- 不要恢复“根节点 zoom + dock 反向 transform”的旧缩放方案。
- 不要为“灵茉之芯”或某一只精灵做硬编码补丁。
- 不要在页面里混用旧缓存、旧页面或旧 `DATA` 覆盖当前 `references/state`。
- 不要把 `file://` 页面当成可写环境；写操作走 `state_bridge.py`。
- 不要在服务没重启的情况下判断新接口“不可用”。
- 不要把被克制的成员只写进 `state/view_counter_adds.json` 就结束：真源是 `references/counters/`，跑一次 `rebuild_view.py` 才会合并回去。反过来，手改 `references/counters/` 之后也跑一次重建，页面才会显示新值。
- 不要退回 `directory=ROOT` 或 `Access-Control-Allow-Origin: *`。

---

## 11. 关键文件索引

| 文件 | 作用 |
|---|---|
| `scripts\synergy_view_template.html` | 页面模板，UI/JS/CSS 的真正源文件 |
| `scripts\rebuild_view.py` | 重建页面；同步体系、被克制、资料层、巅峰池；`--default` 改默认精灵 |
| `scripts\state_bridge.py` | 网页版本地服务、保存接口、巅峰池刷新接口 |
| `scripts\weekly_peak_update.py` | 巅峰池抓取 + 整形 + 重建入口 |
| `scripts\build_synergy_view.py` | 旧的全量重建脚本，已废弃，不要跑 |
| `scripts\build_spirit_index.py` | 精灵名单索引与空名单处理 |
| `scripts\pick_groups.py` | 相似定位 / 被克制：目录 → 聚合表 |
| `scripts\smoke_test.py` | 端到端冒烟，当前 117 项 |
| `scripts\fetch_skill_effects.py` | 抓技能逐条效果与官方编号 → `data/seerapi/skill_effects.json`（技能表分行显示用） |
| `data\seerapi\skill_effects.json` | 技能 id → [[效果原文, 编号]]，只存效果与编号、不存来源 |
| `scripts\check_roster.py` | 名册一致性校验 |
| `scripts\doctor.py` | 环境/数据体检（14 项，含构建新鲜度） |
| `scripts\editor_schema.py` | 编辑器 schema 与不变量 |
| `desktop\exe\launcher.py` | Windows 桌面壳；目前没有 peak-refresh 接口 |
| `desktop\exe\build_exe.ps1` | 桌面版打包（会备份并还原用户数据） |
| `desktop\tools\install_autostart.ps1` | 安装/卸载登录自启的本地服务 |
| `references\systems\` | 体系唯一真源，一个体系一个 JSON |
| `references\counters\` | 被克制唯一真源，一个 owner 一个 JSON |
| `references\lineups\` | 阵容唯一真源，一个阵容一个 JSON |
| `references\state\` | 页面编辑/删除/补员状态 |
| `references\catalog\peak_status.json` | 巅峰池快照 |
| `dist\logs\peak-weekly.log` | 巅峰池刷新日志 |
| `打开页面.bat` | 启动本地服务（已跑就先探测）并打开页面 |

---

## 12. 一句话总结

页面源文件在模板和 `scripts/`，可编辑数据在 `references/`；改完先 `rebuild_view.py`，再跑 `smoke_test.py` 和 `doctor.py`。  
缩放控件必须留在 `#pageScale` 外面；巅峰池刷新只走程序内 `/api/peak-refresh`，改服务后记得重启 8765；被克制的改动靠重建落回 `references/counters/`。
