# 手机端交接文档（apk）

**端切换：** [电脑端交接文档](../HANDOVER-desktop.md) ｜ 手机端（当前）

> 更新：2026-12-31。完整功能清单、交互说明看 `README.md`（面向使用者的操作指南，配 `docs/images/annotated/` 实机标注图）；本文只写接手必需的架构、数据链、口径、流程与坑。仓库总览见根目录 [`HANDOVER.md`](../HANDOVER.md)。
> 手机端源码与电脑端同处工程根目录（布局 `index.html` + `assets/`，壳 `android/`，构建 `tools/`）；数据母库是同级 `seerdata/`（唯一真源）。
> 不写死任何测试账号/密码；不把个人 `warehouse.json`、账号信息写进包或文档。
> 仓库只收录代码、运行所需数据与文档：图片素材 `assets/seerapi/`，签名密钥 `android/seerpeak.jks`，原始截图 `docs/images/raw/`，以及 `dist/`、`build/`、`tools/.cache_*` 等产物与缓存不入库；本地预览/打包前按本文档准备素材与签名配置。

## 1. 三块资产与当前状态

- 壳：`android/`（Java 源码 `android/src/com/seerpeak/mobile/`、资源、`AndroidManifest.xml`）。
- 页面：`index.html` + `assets/css/app.css` + `assets/js/*.js` + `assets/data/*.js`。
- 工具：`tools/`（数据构建、抓取缓存、自检、打包、预览、说明配图生成 `annotate_docs.py`）。
- 文档：`README.md` 是使用指南（只讲长按/拖动/滑动/双指等“界面上没有按钮”的操作，图片在 `docs/images/annotated/`，原始截图与场景 JSON 在 `docs/images/raw/`）；本文件是开发交接；两者不要混。
- 版本：`android/AndroidManifest.xml` 当前 `versionName="1.0.5-alpha"`、`versionCode="12"`（Manifest 不擅自回退；是否发版待用户明确出包指令），包名 `com.seerpeak.mobile`，minSdk 24 / targetSdk 34，固定竖屏，`usesCleartextTraffic=true`。最近已出包版本以用户记录为准：`1.0.4-alpha` / versionCode 11。
- 数据规模：以 `assets/data/manifest.json` 的 `generated_at` 为准（当前 `2027-01-01 19:23:19`，build `2027-01-01 18:59`）：nodes **226**、systems **28**、library **4952**；重建后数字以该文件实际内容为准。
- 当前缓存版本串：以 `python tools\cache_ver.py --check` 输出为准（当前 `0101hi`，共 24 处引用；`tools/build_data.py` 每次重建资料都会自动推进它，避免旧 `core.js` 缓存导致刷新后仍弹「更新资料」；不要手动改 `index.html` 版本串）。
- **APK 产物**：当前 `dist/` 下只有 `cache/`（巅峰池 bundle 缓存等）与 `logs/`，没有 APK 产物（发布包已被清理，包名/大小以实际 `dist/` 为准，不要在文档里虚构已出包安装包）。只有用户明确说“打包”时才运行 `python tools\build_apk.py`，日常改代码不自动打包。
- **15:00 之后尚未打包的源码改动**：
  - 新精灵更新数据（只存在于更新 JSON、不在本地素材目录）头像/立绘改用 `remoteAsset` 直出远端地址，避免先请求必 404 的本地路径；所有头像/立绘/列表/阵容/体系渲染点补 `data-fb` 远端兜底链；
  - 详情页大图（`hero-zoom`）沿用当前真正显示出的图片地址与 `data-fb`，远端回退后不再打开裂图；`openZoom` 增加首字占位；
  - 图鉴/详情/阵容/体系/编辑器里所有精灵头像与详情立绘都会走 `M.remoteOf(n, kind)` 的统一兜底；
  - `assets/data/{core,library,effects}.js` 与 `manifest.json` 已于 21:44 从电脑端最新页面重建（规模数字未变，`nodes 226 / systems 28 / library 4952`）；
  - 本轮未改动版本号、未推进缓存版本串（仍 `1218db`），也未重新打包。
- **2026-12-27 回退记录（历史条目，仅留痕）**：2026-12-26 的“APK 不内置原始素材、仅带清单运行时下载缓存”试用方案已按用户要求完整回退。当前源码不含 `MediaCache.java`、`/api/media/status`、`/api/media/sync`、`media-cache` 特性或设置页“素材缓存”；该记录里的旧 `assets/apkmedia/` 素材布局、145,173,008 字节旧包与 SHA-256 均为历史信息，现行 staging 结构见 §1 末条与 §9。共享素材真源 `assets/seerapi` 未动；不要再按该试用方案理解当前代码。
- **2026-12-27 仓库同步修复（历史条目；其中“覆盖更新”旧口径已被后文 2027-01-01 B4 合并规则取代）**：GitHub 仓库分目录后，`ghsync.js` 原先写死的 `seerdata/...` 路径失效，现改为 `refPrefixOf()` 从文件树自动识别数据目录前缀；当时相似定位、对策卡曾改为覆盖更新，现行口径以 §7 与 §1 B4 条目为准（合并远端新增、保留本机独有分组/成员/备注）。
- **2026-12-31 更新精灵修复（统一运行时知识层）**：新更新精灵头像/立绘原为外网地址（`gcore.jsdelivr.net`），每次加载比包内素材慢约两秒；现由 `LocalServer` 新增 `/api/asset-cache` 下载并缓存，缓存目录分端：Python 预览桥落 `dist/cache/media`（`scripts/state_bridge.py` 的 `MEDIA_CACHE_DIR`），APK 壳落应用私有目录 `filesDir/media`（`LocalServer.java`）；仅允许精灵头像/立绘目录与 SeerAPI/官方 H5 素材地址，`/media/**` 本地只读提供，更新数据的 `avatar/portrait` 写成 `/media/pet/head|body/<rid>.png`，失败时仍保留远端兜底。专属名词不显示的原因为官方 CDN 路径把魂印 id 写成精灵 id、未带 `pve_effective`/标签，且新专属词（如「神代禁忌元素」）不在打包静态 `terms`/`soul_official.js` 中；现改为在 `core.js` 建立统一运行时知识层 `KNOWLEDGE`（`terms` / `term_owners` / `soul_official` / `pet_souls`），随 `spirit_updates.json` 的 `knowledge` 字段一起落盘、`loadSpiritUpdates` 时还原。更新流程统一收口到 `canonicalizeSpiritUpdate`：官方 CDN / SeerAPI 两个来源都先经 SeerAPI 校正魂印 id/desc/`pve_effective`/标签，把魂印事实与线上 `glossary_entry`（kind=1，按 `pet[].id` 归属）的专属词登记进知识层，缓存头像立绘并清理旧补丁字段 `soul_defs`/`defs_checked`；`soulOfficialOf`、`soulVersions`、`termOwnerList`、`termHits`、图鉴搜索统一从静态基线 + 运行时知识层叠加读取，不再把专属词解释写进每条魂印。旧版更新出的残缺数据（无 `knowledge_ver`、外网头像、魂印 id 错写、缺 `pve_effective`）会在下次点「更新」时按同一流程重跑修复（完成判定见下条最新口径，不再绑定全站 glossary）。源码已改、缓存版本串推进到 `1218de`（后续口径已继续演进至 `1218dj`），未重新打包。
- **2026-12-31 精灵数据更新根因重构（方案 A）与动态属性表（未打包，当前缓存串 `1218dj`）**：
  - **新精灵发现双路并集**：`updateNewSpirits` 并发执行「SeerAPI `/pet?limit=200` 不带 expand 轻量分页取全量 ID（读 `id`、`next`）」与「本地壳 `/api/official-spirits` 官方 Unity CDN 扫描」，候选取两路未知 ID 并集，互不短路；两路全挂时明确报失败，不谎报“没有新增”。
  - **档案构建与完成判定的单一不变量**：`SPIRIT_UPDATE_SCHEMA = 2`。`canonicalizeSpiritUpdate` 先取 SeerAPI `/pet`+`/skill`+`/soulmark` 到内存草稿 `draft` 构建，**源站未返回档案（网络失败/未收录）直接原样返回不改动目标记录**（不会因一次网络 503 清掉已有 `knowledge_ver` 或改写 `updated_at`）。`complete` 只看上游源数据本身完整：技能全齐（保留 `f/a/sp/lv/e`）、魂印引用全齐且带真实魂印 id 与布尔 `pve_effective`、属性名解析成功；不依赖派生缓存（`KNOWLEDGE.soul_official` 正文）、不依赖全站 `glossary` 接口、不依赖头像是否本地（避免 Python 桥无缓存能力时无限重抓）。仅 `complete` 才写 `knowledge_ver=2` 并删 `needs_api_sync`。上游 `base_stats` 全 0（如 `4661`）时不覆盖现有种族值。
  - **官方临时兜底只对齐不封存**：仅当 SeerAPI 未收录或未取全、且官方二进制有该候选时，`buildOfficialSpiritData` 临时建档并标 `needs_api_sync=true`、不写 `knowledge_ver`（官方缺魂印文本也不丢整只）；后续每次更新由唯一待修谓词 `updateNeedsCanonical(u)`（非 `manual_import` 且 `knowledge_ver !== SCHEMA || needs_api_sync`）自动尝试用 SeerAPI 对齐。
  - **单一权威合并与静态表只读**：`isAuthoritativeUpdate(u)` = `u.manual_import === true || u.knowledge_ver === SPIRIT_UPDATE_SCHEMA`；权威门禁只写死在 `mergeUpdateFields` 内部（并统一处理 `soul_manual===false` 不动魂印字段），`eff`/`libraryNode`/`skillsOf`/`soulTagsOf`/`raceOf` 共用。`applySpiritUpdatesToState`/`spiritRowFromUpdate`/`saveLibraryAdds` 与 `loadSpiritUpdates` 内一次性迁移写盘块**已彻底删除**：`libraryMap`/`lib.spirits`/`RACE`/`DATA.soul_tags` 永远只存静态基线不被更新污染；不在静态库里的新记录由 `isDisplayableUpdate(u)`（`is_new`/`manual_import`/权威）在 `libraryNode`/`allFullIds` 直接投影（官方 `is_new` 临时兜底可直接展示名字/技能/魂印/版本/标签）。`soulTagsOf(n, chosen)` 查看旧魂印版本时标签跟随该版本自身，不串最新版。`manual_import` 与用户 `edits` 一律不动；新精灵只进全量库、不进 PVP。
  - **筛选与持久化单一出口**：`page-list.js` `spiritBaseMatch` 为唯一筛选谓词（含 `roles/peak/expert/cost/soul`或`soulTags`/`soulText`/`owned`/`includeDeleted`），`filterSpiritList` 直接支持 `order` 排序与全部过滤条件；`page-detail`/`page-lineups` 挑精灵弹窗删掉了手动 `expert` 过滤与 `reverse` 外部补丁。`saveSpiritUpdates` 落盘失败不再吞错（本地服务已连接时抛「写入本地服务失败…」，同时保留 `localStorage` 备份），`importSpiritUpdate` 异常由详情页导入弹窗捕获并如实提示，不再谎报成功。
  - **图片缓存不降级、幂等零重抓**：`ensureSpiritMedia(upd, force)` 统一处理头像/立绘——已是当前 `rid` 的 `/media/pet/head|body/` 本地路径且非 `force` 时零请求保留；下载缓存失败绝不把已有本地路径降级为远端地址，仅在缺失或目录不对时写远端兜底。前端只认一个特性位 **`asset-cache`**（已删除重复的 `pettype-cache`），Python 桥无此特性位时自动跳过缓存请求。稳态二次更新实测 `added=0, repaired=0, cachePosts=0`。
  - **结果返回与设置页提示互斥清晰**：`updateNewSpirits` 末尾统一计算并返回 `{ added, failed, total, source, repaired, repairFailed, pending }`（无候选时不提前硬编码返回）：`repairFailed` 只含 `!is_new` 旧记录本次未修成功项，`pending` 只含 `is_new` 仍待源站收录完整的项，二者互不重叠。每批修复与新增完成后统一落盘一次（不再每只新精灵写一次整文件），设置页 toast 分别陈述补全、未取全、待对齐数量，无重复计数和自相矛盾文案。
  - **`LocalServer` 图片缓存安全白名单**：`allowedMediaUrl` 改为 URL 解析白名单（jsDelivr 两个域名严格匹配 `SeerAPI/seer-unity-assets` 对应目录，H5 仅放行头像/立绘路径），手动跟随重定向（≤4 跳每跳重校验），校验 PNG 魔数与 ≤6MB，`writeMediaAtomic` 原子写入，支持 `force:true`；`/api/ping` `features` 含单一 `asset-cache`；`/media/**` 响应头 `no-cache`。`build_apk.py` 的 `stage_media()` 已覆盖 `pettype`。
  - **属性增加动态适配与精确图标解析（含 134「远古超能」）**：补包内图标 `assets/seerapi/pettype/134.png`；`KNOWLEDGE` 存 `attr_types`/`attr_icons`/`element_types` 随 `spirit_updates.json.knowledge` 持久化，`registerRuntimeKnowledge` 合并时精确追踪 `term_owners`/`soul_official`/`pet_souls`/`attr_icons` 变化返回值。`ensureTypeTable()` 拉 `/element_type_combination?limit=200&expand=true`（一次 140 项）批量更新映射与新属性图标缓存。`attrIconIdOf` 只按精确 key 查 `attr_types`（可传名称数组自动试两种组合顺序），**删除最长前缀猜测回退**（未知组合不再误显示成单属性图标），`attrChipContent`/`attrIcon`/`attrIconFb` 共用同一解析且 `data-fb` 远端兜底正常。
- **2027-01-01 精灵专属名词完整显示（未打包，缓存串 `0101gm`）**：
  - **根因**：SeerAPI 术语表 `glossary_entry` 的 `kind=1` 条目自带精灵归属 `pet[].id`，但 `scripts/fetch_glossary.py` 精简缓存时把 `pet` 丢掉，`build_soul_terms.py` 也没有把归属写入 `soul_terms.json`；手机端只能靠魂印/技能正文正则 + 同名扩散反推专属词，导致官方归属该精灵、但正文未直接写出的词（如神流的「神迹·和谐/偏光/源质」「神代元素·火/草」、瑞亚的「黯穹之尘/群辉加护/群芳加护」、珀萝的「谋死 A-D」、苏利文的「圣辉之羽/圣雷华冠」）进不了专属名词列表。
  - **数据链修复**：`fetch_glossary.py` 保留并归一化 `pets` 精灵 id 列表；`build_soul_terms.py` 在 `data/derived/soul_terms.json` 写出 `owners`（官方 kind=1 → 精灵 id 列表），并把官方 kind=1 里混入的「该效果为回合类效果」这类通用句在分类阶段归为 `eff`；`rebuild_view.py` 把 `owners` 同步进 `DATA.terms`；本地 `glossary.json` 已用线上 620 条刷新。
  - **前端模型修复**：`tools/build_soul_official.mjs` 额外生成 `SEER_TERM_OWNERS_OFFICIAL`（来自 `soul_terms.json.owners`）；`core.js` 的 `termHits(..., "ex", {node})` 以官方归属表 + 当前魂印内联定义词作为专属名词全集，不再用正则/单字伞词/同名扩散决定词表；正文扫描只保留作官方漏收或归属错误时的兜底。运行时知识层新增词条/归属会同时失效归属缓存；`page-system-edit.js` 的体系名词选择器也走同一 `termHits` 口径。后续改术语表需要按 `fetch_glossary.py -> build_soul_terms.py -> rebuild_view.py -> build_data.py -> build_soul_official.mjs` 顺序重建。
  - **2027-01-01 复核清理**：电脑端模板 `termOfficialOwnerMap()` 同步改为以 `DATA.terms.owners` + `spKnowledge.term_owners` 为准，官方专属词即使未在正文出现也列出；文本/技能反推只作兜底。`GENERIC_TERM_NAME_RE` 统一放在共用 `domain.js`（识别官方 kind=1 混入的「该/此」通用句），运行时知识层不再把这类句子提升为专属词；`termHits` 支持字符串精灵 id，归属缓存统一合并静态/动态来源并预计算排序位置；删除 `build_soul_official.mjs` 的无效语句与全为 null 的 `pet` 反查循环；`check_soul_boss.js` 补加载 `domain.js` 修复独立运行报错。`smoke_test.py` 同步官方归属口径（切到旧版魂印仍保留该精灵的官方专属名词）。
  - **2027-01-01 从仓库更新去掉预览弹窗**：设置页「从仓库更新」改为点击后直接执行，`ghsync.js` 删除预览确认弹窗、`gh-run`/`gh-cancel`/`gh-reload` 弹层流程与 `pending` 状态；执行中按钮显示「更新中…」，完成后按新增项/失败项用 toast 汇报，仍保留自动重读本机数据与失败重试逻辑。
  - **2027-01-01 魂印虚线名词点击解释弹窗**：详情页魂印正文里的虚线词（`highlightTerms` 仅在详情页传入 `interactive`）带 `data-act="soul-term"`，点击后弹出与下方解释卡片同配色/同排版的名词卡片，右上角关闭按钮与名词同行；解释优先取当前魂印内联释义 `soulDefs`，再回退 `termInfo`。支持点击遮罩、×、Esc 与系统返回关闭。
  - **2027-01-01 更新链路与渲染修复**：`spirit-link.js` 去掉 `ensureTypeTable` 的永久缓存，每次更新重新拉全量属性表，`typeName` 单条兜底发现的新属性也会写回运行时知识层并缓存图标；专属词表拉取改为可失败重试（带 1 次重试，空表也报错），拉取失败直接中止本次更新，不再静默写成空词典或封存缺词新精灵；`app.css` 解释卡片 `.term .td` 改 `pre-wrap` 保留三层嵌套缩进；`core.js` 全局动作分发支持 `role=button` 的 Enter/Space 键盘触发；清理 `termOwns` 死参数分支、`dualKeys`、`from_library` 与魂印记录中无读取的元数据字段。电脑端共享预览页已重建同步，缓存串推进到 `0101go`，未重新打包。
- **2027-01-01 更新新精灵默认重点技能（官方图鉴推荐 4 技能，未打包，缓存串 `0101gi`）**：
  - **数据源与解析**：只取《赛尔号巅峰之战》官方 Unity CDN ConfigPackage 的 `monsters` 技能槽字段——每个 16 字节槽为 `技能 id / 学习等级 / 推荐标记(0/1) / 推荐顺序(1..4)`。`official_peak.py` 与 `OfficialPeak.java` 同步新增独立的 `recommendations` 扫描（按推荐顺序 1..4 收集，不依赖完整种族值/类型区解析，避免新结构档案失败时拿不到推荐）；Python/Java 解析结果经跨端契约测试对拍一致。**不从 4399 抓取，也不改动内置静态库精灵**。
  - **生效范围**：仅 `state.spiritUpdates` 中 `is_new && !manual_import` 的更新新精灵（本次新发现候选自动写入；已有更新新精灵下次更新通过官方推荐列表补齐）。`spirit-link.js` 把静态库/节点作为 `known`、刻意排除已有更新记录以拿到其推荐；写入新字段 `recommended_key_skills`（按最终 `upd.skills` 的技能 id 解析成技能名，避免名称漂移）。
  - **不覆盖手改**：`core.js` 的 `eff()` 仅在 `state.edits`/`state.persisted` 都没有 `key_skills` 字段时回退使用 `recommended_key_skills`；用户一旦手动设置或清空（`key_skills: []`）均以手改结果为准。`manual_import` 导入精灵不注入推荐；静态内置精灵不回溯。
- **2027-01-01 审计改造第二轮（未打包，缓存串 `0101gp`，后由 build_data 自动推进至 `0101gr`）**：按四路独立审计清单逐项挑选后实施，同时修电脑端与本地服务：
  - **A2 阵容列表搜索球**：`page-lineups.js` 列表页加与图鉴同款的悬浮搜索球（长按可拖动，位置单独存 `localStorage` 键 `seer_m_lineup_fab_pos`），点开底部弹层输入即筛，匹配阵容名 / 主位与替补成员精灵名 / 序号；无结果给出「清空搜索」。
  - **A3 清除仓库**：`state_bridge.py` 新增 `POST /api/warehouse-clear`（`FEATURES` 登记 `warehouse-clear`；导入锁占用时 409「正在导入仓库，请稍后再试」；删除 `state/warehouse.json`，返回 `{ok:true, cleared}`）；`LocalServer.java` 同步该路由（`warehouseBusy` 同口径，非 POST 405「请使用 POST」）与 ping feature。`core.js` 新增导出 `M.clearWarehouse()`：调接口后清内存 `warehouse/ownedSet/ownedOverrides` 与对应 `localStorage`，递增 `dataRev` 重绘；设置页「仓库数据」已导入时显示「清除仓库」按钮，走 `M.confirmBox` 二次确认（提示手动「拥有」开关一并清空、不可撤销）。未导入时引导文案统一为「设置 → 仓库数据 → 导入仓库」。
  - **A4 成员备注长按上方显示**：详情页相似定位 / 对策卡成员（`data-note`）长按 350ms（移动超 8px 取消）在头像上方弹出备注气泡，上方放不下时自动落到下方；2.8s 无操作自动收起，松开后抑制一次误触点击。
  - **A5 仓库更新并发 + 进度文字**：`ghsync.js` 把顺序下载改为并发（体系 6 / 阵容 4 / 小组 6 / 定位 12），体系与阵容之间、相似定位 / 对策卡 / 定位之间均 `Promise.all` 并行；按钮空闲文案改为「点击更新」，执行中显示「标签 x/y」的进度文字，设置页行标签为「仓库更新」。各阶段写不同 state 文件，服务端 `save_state` 自带写入锁。
  - **A12 图鉴排序扩展**：`shared.js` 的排序词表按 `key` 输出（序号 / 评级 / 种族值 / 速度），「排序」chip 改为打开排序弹层选排序键与正/倒序；`page-list.js` 的 `spiritSorter` 支持四种键（评级按九星→四星、半星 +0.5，非星级自定义值缺值沉底；种族值取前六项和、速度取速度值），缺值沉底且稳定排序；默认仍为序号倒序。
  - **A13 备注范围纠正**：阵容本身不设备注字段/入口（已删除 `note`、`line-note` 与 `.linenote`）；备注只属于精灵详情、体系画布，以及相似定位 / 对策卡成员行（整页编辑模式点成员后「编辑备注」，写入 `view_role_adds.json` / `view_counter_adds.json` 的成员 `note`，上限 300 字）。
  - **A14 选精灵弹窗 chips**：`page-lineups.js` 选精灵弹层加「仅拥有」（未导入仓库时禁用并弹引导提示）与「未添加」（排除当前阵容已有成员）两个 chip，关闭弹层复位。
  - **A15 体系列表信息 / B1~B3 文案**：体系列表与体系编辑页去除内部路径 / 文件名之类的实现细节，说明改为面向使用者的措辞；弹窗 / 空态提示去掉本机路径。
  - **B9 人工 boss 标记落盘**：`core.js` 把点击切换的魂印 boss 标记写到 `state/boss_flags.json`（`{flags:{...}}`），`Bridge.loadAll` 启动时读入并覆盖内存 / 本地缓存，切换时 `postState` 回写；空快照不覆盖首屏兜底值。
  - **回顶 / 重试 / 更新状态常驻 / 版本串**：图鉴滚动超过约 1.2 屏后左下角出现回顶按钮（`#backTop`，复用 `.searchfab` 定位、独立 `.backtop` 样式）；全量库加载失败时 `state.libraryError` + `M.retryLibrary()` 在图鉴顶部出错误条并可重试，不重复注入 `<script>`；设置页精灵资料卡常驻显示更新状态（上次检查时间 / 新精灵 / 待对齐 / 失败项），「关于」卡片新增「数据版本」行显示当前 build id。
  - **详情页收录阵容**：详情页底部根据 `/api/lineups` 反查并列出「收录阵容」（60 秒缓存，点条目跳到该阵容详情），无收录时显示空态。
  - **B4 电脑端合并规则**：`scripts/synergy_view_template.html` 的「更新体系阵容」与手机端统一——体系 / 阵容同名跳过、只补仓库新增；相似定位与对策卡由「整体覆盖 + 确认弹窗」改为按成员 id 对齐的合并更新（本机分组 / 行 / 备注优先，远端只补缺成员与字段，本机独有分组保留，远端仍可见的本机墓碑成员解除隐藏；单个文件失败只用已成功部分合并，不拿残缺集合清空本机），删除覆盖确认弹窗；`README-desktop.md` 同步口径。
  - **B6 删除残留控件**：电脑端模板删除已废弃的「打开本机体系文件夹」按钮 `#sysOpenDir` 及其绑定逻辑；`#sysDir`（导入整个文件夹）、`#dirCount` 打开本机目录为现行功能，保留。
  - **B10 脚本清理**：逐项 grep 后，旧整包交付口径且无任何调用方的 `scripts/pack_skill.py` 归档到 `scripts/legacy/pack_skill.py`（`scripts/README.md` 同步）；其余脚本均有调用方或是文档化独立 CLI 入口，保留不动。
  - 本轮未改版本号、未重新打包；电脑端共享预览页 `seerdata/spirit_synergy_view.html` 已用 `rebuild_view.py` 重建。
- **2027-01-01 删除详情页左右滑动换精灵**：按用户要求移除精灵详情页横向滑动切上一只 / 下一只的功能——`page-detail.js` 的手势状态机、相邻页预览层（`detailPeek` / `ADOPT` 接管）、`page-list.js` 暴露给详情页的 `M.listOrder`、`app.css` 的 `.detailPeek` 与 `body.detail-swiping` 规则一并删除；`#view.swipe-anim` 与阵容详情页左右滑动切换阵容（`page-lineups.js` 的 `lineupPeek`）保持不变。缓存版本串推进到 `0101ha`，未重新打包。
- **2027-01-01 阵容说明加确认按钮**：阵容详情页的「说明」卡片标题行右侧新增「确认」按钮（`data-act="line-guide-ok"`，`page-lineups.js` `lineupGuideHtml()`）；点击后把标记写入 `localStorage` 键 `seer_m_lineup_guide_ack`（`core.js` `LS.lineupGuideAck`，值 `"1"`）并立刻移除说明卡片；之后 `paintDetail` / 滑动预览 `detailHtml` 都不再渲染该卡片（全局一次性，跨阵容、跨刷新/重启生效，换过阵容或不显示的旧数据无需迁移）。未打包。
- **2027-01-01 阵容起名/改名时底部「+」变「✓」**：阵容详情页顶部内联输入阵容名（新增阵容 `line-new` 与「改名」`line-rename` 同一套 `startRename()`）期间，`M.state.lineupRename` 记下当前阵容 id，`core.js` `syncTabs()` 复用精灵详情编辑态那套绿色对勾（`ICONS.check` + `.tab.add.editing` 的绿底样式，`aria-label`「完成命名」）；点底部「✓」走 `M.actions["line-rename-ok"]` 等同按 Enter / 失焦提交（`finish(true)`，空名仍提示「名称不能为空」），不会误触发 `lineup-add` 选精灵弹层——触摸点击时输入框 blur 会先于 click 提交并还原「+」，`app.js` 的 `bindTabs()` 在 add 键 `pointerdown` 记为「✓」按下，随后的 click 只收口命名；Enter / Esc / 失焦 / 离开页面（`dropStaleEdits`）都会还原「+」。精灵详情编辑态、图鉴首页「+」、设置页「+」等其余行为未动。缓存串推进到 `0101hg`，未打包。
- **2027-01-01 进入程序自动检测精灵资料更新（弹窗要求更新）**：
  - **检测引擎（只读，不落盘、不抓完整档案）**：`assets/js/spirit-link.js` 新增并导出 `checkUpdates(onStep)`，与 `updateNewSpirits` 共用 `collectKnownSets()`（已知集合 = 静态全量库 ∪ 库索引 ∪ 主列表节点 ∪ 已有更新记录）与 `scanApiPetIds()`（SeerAPI `/pet` 轻量分页只取 id）；候选仍取「SeerAPI 名册 ∪ 本机桥 `/api/official-spirits` 官方 Unity CDN 名单」并集，口径与点「更新」时完全一致。存量待修复只统计非 `is_new` 的 `updateNeedsCanonical` 记录——`is_new` 但资料未全的属于「待源站收录」，每次更新已自动重试，不作为每次进入都弹窗的理由；两路远端都失败（离线/服务未起动）返回 `hasUpdate:false` 不打扰。
  - **轻量化（不把 15MB 全量库拖进首屏）**：`tools/build_data.py` 把静态全量库 id 写成紧凑表 `DATA.library_ids`（约 4952 个 id）；`core.js` 通过 `deps.getBaseIds()` 提供给引擎，检测不必加载 `library.js`（旧数据包缺该表时仍退回 `loadLibrary()`，不漏检）。SeerAPI 名册列表指纹 `hash` 存在 `spiritUpdateMeta.api_hash`（`updateNewSpirits` 末尾写入）与 `localStorage` 探针缓存（`LS.spiritProbe`/`seer_m_spirit_probe`，桌面端 `EDIT_KEY+"_spirit_probe"`）；指纹与上次完整扫描一致时只发一次 `/pet?limit=1` 探针即判无变化，不一致或首次无指纹才分页拉全量 id 比对。
  - **手机端启动弹窗**：`app.js` 在 `boot` 渲染完成后延迟 1.5s 后台检测；检测到新精灵或待补全旧资料时弹同款 `.updbox/.updcard` 弹窗「更新精灵数据」（显示新增只数与前 4 个名字/`#id`、补全旧资料只数；按钮「暂缓 / 立即更新」）。「立即更新」走唯一链路 `M.updateSpiritData`（设置页「更新」按钮与启动弹窗共用：`refreshPeak` 失败不阻断 → `updateNewSpirits`，完成后 `M.render()` + `M.toastSpiritUpdateResult`；失败保留弹窗并在 `.upderr` 提示，**不能 `M.render()`**——render 会 `clearOverlays()` 把出错弹窗一起关掉）。点「暂缓」/遮罩/返回键写 `LS.spiritUpdateLater`（`seer_m_spirit_update_later`），30 分钟（`REMIND_AFTER_MS`）内不再检测也不再弹；已开着更新资料弹窗 / 弹层 / 确认框时不叠加；热启动从后台回前台（`visibilitychange`）距上次检测 >10 分钟且路由为主页面（`/list|/systems|/lineups|/more`）时复查一次。检测失败只 `console.warn`。
  - **桌面端同步**：`scripts/synergy_view_template.html` 在 `bootPage()` 末尾延时 1.5s 调 `maybeAutoCheckSpiritUpdates()`（`window.__SEER_SMOKE__` 时跳过；无本地桥且非桌面壳的离线单文件不检测），检测到更新时 `confirm()` 询问，确定直接复用现有「精灵拉取」`onDesktopPullAllClick()`，取消写 `EDIT_KEY+"_spirit_update_later"`（30 分钟内不再弹）；桌面 `spiritEngine` 依赖新增 `probeKey`。
  - **设置页复用**：`page-more.js` 的「更新」按钮改调共用的 `M.updateSpiritData` / `M.toastSpiritUpdateResult`（行为与文案保持原样），`core.js` 导出 `checkSpiritUpdates` / `updateSpiritData` / `toastSpiritUpdateResult`，`page-more.js` 不再自己拼 toast。
  - **验证与产物**：独立端口假桥 + 无头 Chrome 端到端（手机端 14 项：自动弹窗、探针、暂缓后不检测、立即更新、失败保留、无更新、指纹变化全量检出、设置页按钮；桌面端 7 项：confirm 询问、探针、暂缓、确定后复用精灵拉取）与 `node tools\check_spirit_detect.js`（`checkUpdates` 的 Node VM 回归 13 项）、`scripts/smoke_test.py`（117/125，0 FAIL）均通过。`rebuild_view.py` 已重建共享页、`build_data.py` 已重建手机端数据（`core.js` 新增 `library_ids`），缓存串由 `0101hh` 推进到 `0101hi`，未重新打包 APK。
- `build/`、`dist/` 是打包产物/历史目录（如 `build/android/assets/app/` 可能是旧版页面，仍留着已删除的 `soul_pve.js`），**不要拿它当真源改**；真源永远是 `index.html` + `assets/` + `tools/`。
- **双端共享素材**：`assets/seerapi/` 是电脑端与手机端唯一的图片素材真源（真实目录，不是联接/符号链接）；图标唯一真源是 `android/icon-source.png`（1024×1024），`tools/make_launcher_icon.py` 从该源图生成 Android 各密度启动图标、`assets/img/app-icon.png`（192×192，页面 favicon/apple-touch/logo）与 `desktop/exe/seerpeak.ico`，旧 `assets/icon/` 已删除。页面素材前缀统一为 `../assets/`；打包时 `build_apk.py` 把页面 staging 到 `build/android/assets/app/`（`stage_www` 跳过 `seerapi`/`icon`），把 `assets/seerapi` 复制到 `build/android/assets/app/assets/seerapi`；APK 内 `LocalServer` 把 `/assets/**` 映射到包内 `app/assets/**`（`/` 映射 `app/index.html`）。仓库内没有 `serve.py`（预览走 `scripts/state_bridge.py` 单服务）；电脑端 `state_bridge.py` 把 `/assets/...` 映射到 `assets/...`，EXE 打包/启动器也以 `assets/seerapi` 为素材真源。改素材只需改这一份；不要在 `assets` 下重新放实体文件。
- 当前 JS 文件（12 个）：`app.js`、`core.js`、`domain.js`、`ghsync.js`、`page-detail.js`、`page-lineups.js`、`page-list.js`、`page-more.js`、`page-system-edit.js`、`page-systems.js`、`shared.js`、`spirit-link.js`。旧 `editor.js` 已删除（编辑全部内联在详情页）。
- 当前数据文件（`assets/data/`）：`core.js`（约 4.9 MB）、`library.js`（约 15.7 MB）、`effects.js`（约 3.2 MB）、`manifest.json`、`race_extra.js`、`skill_crit.js`、`skill_hit.js`、`soul_icons.js`、`soul_official.js`（约 690 KB）、`soul_wiki.js`、`terms_extra.js`（旧 `soul_pve.js` 只有 15 条且按精灵 id 错配版本，已删除并由全量 `soul_official.js` 替代）。
- 说明：`README.md` 现在的定位是使用者操作指南；历史口径与旧数字（隐藏库 1979、10 MB、28 体系、241 首屏等）不要再用；现状以本文件、`manifest.json` 和实际代码为准（取消隐藏库后全量库 4952 只，`library.js` 已约 15.7 MB）。

## 2. 最短启动路径

```powershell
# 单一服务：同时提供电脑端页面、手机端预览页与全部 /api/*（已有 8765 在跑就复用）
cd 工程根目录
python scripts\state_bridge.py          # 或双击根目录 启动预览.bat
# 手机端预览：http://127.0.0.1:8765/index.html
# 电脑端页面：http://127.0.0.1:8765/seerdata/spirit_synergy_view.html
```

- 单工程根目录下手机端页面（`index.html` + `assets/`）与数据母库（`seerdata/`，含 `state/`、`systems/`、`lineups/`）同级，手机端预览与电脑端读写同一份 `seerdata/`，不再有 8776 预览服务与 `serve.py`。
- 预览服务只绑 `127.0.0.1`；真机经局域网访问时读可以，写会被同源策略拒绝。APK 内置页面与 `LocalServer` 后无此问题。
- **测试隔离（重要）**：用户可能已有生产 `state_bridge.py` 占着 8765；Windows `SO_REUSEADDR` 允许第二个实例也绑定 8765，导致测试请求落到生产服务并改写生产 `seerdata/state/`。做浏览器自动化/夹具测试时用独立端口 + 独立数据目录，并在页面 `fetch` 层把 `http://127.0.0.1:8765` 重写到夹具端口；不要停用户进程，不要在测试后遗留测试账号/个人数据。

## 3. 数据链（禁止手改生成文件）

```
seerdata/{systems,counters,lineups,state,catalog}
seerdata/spirit_synergy_view.html   ← 电脑端构建产物 / 手机端数据母本
        ↓ python tools\build_data.py
assets/data/core.js + library.js + effects.js + manifest.json + race_extra.js

其他补充数据（各自独立构建）：
  assets/data/soul_wiki.js     ← data/seerapi/soul_full.json 经 build_soul_wiki.py
  assets/data/soul_icons.js    ← build_soul_icons.py（可配合 extend_soul_icons.py 扩展）
  assets/data/soul_official.js ← node tools\build_soul_official.mjs（加 --online 先从 SeerAPI 拉全量更新缓存）
  assets/data/skill_hit.js / skill_crit.js ← node tools\build_skill_hit.mjs
  assets/data/terms_extra.js   ← node tools\build_terms_extra.mjs
```

- `build_data.py` 默认读取工程根 `seerdata/spirit_synergy_view.html`，输出到 `assets/data/`（`asset_prefix` 为 `../assets/`）；重建前先确保电脑端 `rebuild_view.py` 已是最新（否则手机端拿到旧 DATA）。电脑端页面重建后手机端不会自动更新：「更新资料」弹窗仅在本机桥声明 `rebuild` 能力位时才出现（桌面预览 Python 桥支持），点击后 `POST /api/rebuild` 调 `tools/build_data.py`；APK 的 Java 桥无 `rebuild` 能力位、不返回 `page_mtime`，永不弹该弹窗、也不请求 `/api/rebuild`；命令行则手动重跑。
- `core.js`：首屏数据（节点、体系、巅峰池、名词、editor schema、当前库等）；另含构建期写入的 `library_ids`（静态全量库 id 紧凑表，供自动检测拼已知集合适用，不必加载 `library.js`）。
- `library.js`：全量库精灵详情，点全量库/阵容选人时才注入，避免首屏解析 15 MB；**不再有独立隐藏库**。
- `effects.js`：效果编号反查索引，点技能 `#编号` 时才注入。
- 魂印图：`assets/seerapi/soulmark/<魂印编号>.png`（双端共享素材，电脑端通过 `assets/seerapi` 目录联接访问同一份）由 `fetch_soulmark_icons.py` 抓取；每版魂印在 `spirit_media.json` 的 `soulmarks[].soul_icon` 单独记图，详情页 UP/-- 切换读当前版本自己的图；抓完要重跑 `build_data.py`。个别精灵（如 3994）不同版本图可能相同，不要擅自替换。
- 体系文件是独立真源：连上目录服务时手机端启动读 `seerdata/systems/*.json` 覆盖 `DATA.systems`，体系编辑保存后无需重建即可见；打包时 `seed.zip` 会带入当前 `seerdata/{systems,lineups,state}`（**打包时自动跳过 `state/warehouse.json`**，但会把当前本机的阵容/体系/编辑作为种子打进去，给别人打包前注意隐私与默认数据）。

## 4. 魂印 boss 判定（跨端一致）

- 魂印文本里的 `(boss有效)` / `(boss无效)` 仅用于拆段并剥离括注，手机端**不显示 boss 胶囊标签**；每条效果前显示三态菱形：`◆` 有效（`.sboss.yes`）、`◇` 无效（`.sboss.no`）、`◈` 部分有效/句内混合（`.sboss.mid`，颜色 `var(--gold)`），段末保留点名范围备注（纯「boss有效/其余无效」复述已由图标表达，不重复写）。
- **官方事实表 `assets/data/soul_official.js`**（由 `tools\build_soul_official.mjs` 生成，数据源缓存 `data/seerapi/soulmarks_official.json` 共 2177 个魂印）包含四张表：`SEER_SOUL_OFFICIAL`（魂印 id → `{ d: 官方 desc（保留官方 boss 括注）, p: pve_effective, x: {sprite=5 内联专属词释义} }`）、`SEER_PET_SOULS`（精灵 id → 魂印 id 列表，新→旧）、`SEER_TERM_OWNERS`（文本反推的专属名词 → 归属精灵 id 兜底）、`SEER_TERM_OWNERS_OFFICIAL`（来自 `soul_terms.json.owners` 的官方 kind=1 精灵归属，图鉴专属名词以此为准）。同一次构建还会把 `SEER_SOUL_OFFICIAL` 写到 `data/seerapi/soul_official_compact.json` 供电脑端 `rebuild_view.py` 内联为 `DATA.soul_official`。
  - 缓存刷新：`node tools\build_soul_official.mjs --online` 分页拉 `https://api.seerapi.com/v1/soulmark?limit=100&offset=N&expand=true`（共 22 页；**必须带 `expand=true` 且 `limit` 不超过 100**，否则 results 只有 `{id,url}` 或为空；列表项 `pet` 为 `null`，精灵归属靠 `media.spirits[*].soul` + `library.soulmarks` + wiki `__ids__` 反查）。不加 `--online` 时只用本地缓存离线重建，速度快且可重复。
  - 生成脚本会在带 DOM stub 的 Node VM 里直接加载手机端数据与 `core.js`/`shared.js`，调用**运行时**的 `M.parseInlineDefs` 与清洗后的 `M.TERMS`，所以改完 `parseInlineDefs` 或 `TERMS` 清洗规则后必须重跑 `node tools\build_soul_official.mjs`，再同步 PC 页面（`scripts/rebuild_view.py` 会读取新写出的 `soul_official_compact.json`）。
- 官方字段口径：SeerAPI 的 `desc` 保留官方 `（boss有效）/（boss无效）/（…其余无效）` 括注；`analyze_desc`（即 `text`）大量抹掉括注且会把 `(329)` 等术语锚点、 `{体力}` 花括号带进正文，所以**绝不能用 `text` 做 boss 判定或展示优先级第一位**。规则优先级：显式括注与独立成行尾标 > 未标注一律按有效 = 1。**`pve_effective` 不再参与显示判定**：该字段对通篇无 boss 括注的魂印（赫里斯/布姆/艾拉等纯 PVE 回血护盾）也大量为 false，且只要正文出现过任一括注，其余没标的子句也不能被它拉成无效（茉蕊儿/四九幻曦等）。（`soulWide` 仍只在 wiki 整段总结式尾标场景启用，`pve_effective=true` 禁用；官方 desc 场景 `noWide`。）
- 解析核心在 `assets/js/shared.js`：`soulClean`（去 `<sprite>`/HTML 标签、`[color]`、`(数字)` 锚点、`{}`、竖线转换行）、`parseInlineDefs`（认官方 `<sprite=5>` 起始的整个内联块直到下一个 `<sprite=5>` 或 `<sprite=0>`：块内 `<sprite=6>` 为一级说明行，连续 N 个 `<sprite=4>` 为第 N 层子项并输出带缩进的「· 」列表——蚩庸之锁「米斯蒂克不在场时：」下面的 `<sprite=4>` 子行必须收全；正文若紧跟 `<sprite=3>` 条件小标题如 987「触发效果：」则属栏目误标整块剔除；标题括号如「（上限3层）/（下场保留）」保留为释义首行；内联定义里的「（boss有效）」保留不删。纯文本只认同行 `词：释义` 且排除条件标题）、`parseSoulBoss`（注意：一行有正文时分号后单独剩下的 `（boss无效）` 括注分片会**并回前一句正文**，绝不当作独立尾标改整条 `def`——蒂朵 1601 教训；返回 `defExplicit` 区分独立尾标与 `pve_effective` 初值）、`resolveSoulSegs`（把展示段、剥定义块前原文段、官方 `desc` 段按文本对齐合并结论，再定统一 `effectiveDef`）。
- 详情页唯一魂印视图管线是 `page-detail.js` 的 `soulViewOf(n)`（不缓存字符串、只按 `soulPickId` 选版本；`soulHtml` 与编辑态点击 `soul-boss-seg` 共用同一 `soulViewOf` 的 `parsed.segs`，点第几段就改第几段）。`stripSoulDefs` 只剥与词典高度相似且正文另处提及的定义块。wiki 全文采用条件（`soulWikiForVersion`）：`soul_wiki.js` 的 `__ids__[pid]` 等于当前选中魂印 `chosen.id` 且清洗后正文相似度 `>=0.45`（**支持切到旧版魂印也用对应 wiki**，不再只限最新版）；无 `__ids__` 时要求 `>=0.6` 且不比其它版本更像。
- 专属名词解释卡只在 `mode === "ex"` 使用 `soulDefs[h.name] || h.desc`（内联 `sprite=5` 释义优先，如 4761 琉梦「希望」显示三行原文）；`eff`/`timing` 档只用全局词典 `h.desc`，绝不把条件小标题（「回合开始时：」）塞成时点名词释义。`core.js` 的 `TERMS` 在加载时清洗 `src==="i"` 的残词/整句污染（含「生命」「能量」）；`ex` 档由 `SEER_TERM_OWNERS_OFFICIAL`（+ 运行时知识层 `term_owners`）的官方归属表直接决定该精灵的专属名词全集，魂印正文/技能效果只用于排序和兜底补漏，不再靠单字伞词/同名扩散反推词表；`termHits` 用长词优先 + `(?![力值量数率度])` 负向边界（不重叠消费，「希望之花」与「希望」不重复拆），不做 40 条硬截断；`highlightTerms` 传 `hits` 的名字列表，使正文标色与下方卡片一一对应。三档圆环保留，默认档改为 `ex` 优先（无专属词命中时自动退 `eff`/`timing`）。
- 图鉴关键词筛选（`page-list.js` 的 `soulTextOf`）：静态部分（`SEER_PET_SOULS` 各魂印官方 `d` 或 `soulVersions` 的 `official_desc` + wiki）用 Map 按精灵缓存，动态 `M.soulOf(n)`（用户导入精灵数据写入的魂印）每次现拼，避免导入新精灵后搜不到新魂印；旧版 `SEER_SOUL_PVE` 按精灵 id 取 `desc` 的做法已随旧表删除。
- 回归与跨端同步：`node tools\check_soul_boss.js` 覆盖 wiki 已知样例组、官方 `desc` 样例组、全量魂印图标/备注零矛盾审计组、内联词条层级/完整性/与 `soul_official.js` 零漂移审计组（及脚本当前纳入的双端解析对拍）；具体组数随样例/数据增减，以脚本结尾输出为准，不要在文档里写死组数。电脑端页面解析段由 `scripts/rebuild_view.py` 构建期按标记从 `shared.js` 注入，`page-detail.js` 对应 PC 的 `soulViewOf`/`soulBlockHtml`/`termListHtml`；改 `shared.js` 魂印解析后必须重建 PC 页面并跑两端验证。
- 改 `shared.js` 魂印解析块的固定顺序：改 `shared.js` → `node --check` → `python scripts\rebuild_view.py` 重建桌面页面（解析段由构建期注入 `scripts/synergy_view_template.html` 的 `@@SOUL_PARSER_BEGIN/END@@`、`@@INLINE_SOUL_PARSER_FROM_SHARED@@` 占位符；模板内是占位符，不要手改 IIFE）→ `node tools\build_soul_official.mjs` → `node tools\check_soul_boss.js` → 确认桌面端两份副本已由 rebuild 同步 → `python tools\cache_ver.py --bump`。

## 5. 代码分层与职责

- `app.js`：启动、加载数据脚本、挂载路由、全局快捷键/主题等。
- `core.js`：数据合并、全量库加载与查询、目录服务探测/读写、路由、弹层/Toast/确认框、全局动作、仓库（仓库/背包）拥有状态与更新精灵数据、`DATA.library` 合并等。
  - 写请求统一经 `M.bridgeStamp(obj)` 附 `__build_id`/`__page_mtime`（未连桥原样返回）；`Bridge.post` 识别 409 旧构建后置 `state.bridgeStale`、toast 提示刷新并阻断后续写请求（不再发网），其它 409（如仓库忙）不受影响，刷新页面后复位。
  - 能力位判断单走 `M.hasBridgeFeature(name)`；效果索引懒加载失败有 `M.retryEffects()` 重试入口。
  - 页面陈旧判定用数据包 `built_at`（epoch 毫秒）；`build_id` 是不透明构建号、不可当时间，缺 `built_at` 时不弹陈旧窗；`SEER_API`/`H5_ASSET` 由 core.js 注入引擎依赖（模板内联兜底）；rebuild 与 boot ping 请求带超时。
- `shared.js`：属性口径（主属性/次属性/双属性伙伴高亮）、名词词条、魂印 boss 解析、画布几何与字号、筛选公共逻辑。
- `page-list.js`：图鉴一级页（PVP 库 / 全量库、中间切换按钮、拖拽头像到切换按钮加入/移出 PVP、搜索、属性/定位/ban/专家/点数/拥有筛选、重置、倒序、虚拟列数）。搜索框统一检索名称/序号/属性/定位/体系名与魂印文本、技能名、技能效果（`M.skillsOf` + `soulStaticText` 按精灵缓存），阵容选人、体系编辑等复用 `M.filterSpiritList` 的选人搜索同步生效；右下角搜索悬浮按钮已去掉主题底色 4px 外环，并支持长按约 0.38 秒后拖动到任意位置（位置存 `localStorage.seer_m_search_fab_pos`，受限在视口内、底部导航栏上方；普通点击仍打开搜索，拖动后不会误触）。
- `page-detail.js`：精灵详情（立绘、六维种族值标注、定位、魂印多版本/全文/图标、备注、技能表、第五/神谕/特训、效果反查、所属体系/联动、相似定位/对策卡、**整页内联编辑模式**）。
- `page-lineups.js`：阵容列表 + 12 主位 + 8 替补（2 行 × 4 列），选人（PVP/全量库）、长按拖动换位（含边缘自动滚动、双指主副指解耦，见 §6）、ban/竞技点汇总、未拥有头像黑白。
- `page-systems.js` / `page-system-edit.js`：体系列表/详情/竖屏画布编辑/连线/名词/技能卡/删除/新建。
- `page-more.js`：设置页（精灵资料更新（含巅峰池刷新）、导入仓库数据、深色模式、列数、备注开关、致谢、关于与 GitHub 同步）。
- `ghsync.js`：GitHub 仓库同步（`xinm43473-stack/seer-pvp`），合并规则与失败回退见 §7。
- 编辑没有独立弹窗：详情页底栏铅笔进入整页编辑态，底部「完成」退出；添加/编辑/删除类 UI 只在编辑模式出现。

## 6. 当前已确认的产品口径

- **只有两个库**：PVP 库 / 全量库。取消独立隐藏库概念；中间切换按钮是规整的循环双箭头图片符号。
  - 全量库精灵头像拖到中间按钮 → 加入 PVP 库；PVP 库头像拖到中间按钮 → 移出 PVP 库（即删除）。
  - 新增精灵（官方更新导入的全量库新精灵）默认**只在全量库，不加入 PVP 库**；`core.js` 过滤首屏 `DATA.library.adds` 中不属于 `library_add_details` 的 ID，`loadSpiritUpdates()` 用 `new_default_not_pvp` 迁移清理旧版自动加入 PVP 的新增精灵；`updateNewSpirits()` 不再自动写 `libraryAdds`。
- **图鉴筛选**：属性（全部 / 包含 / 只包含 / 双属性伙伴高亮）、定位（单选 / 自定义定位，末尾带 ＋ 添加自定义）、ban、专家（默认关闭不显示数字）、点数、拥有、重置、倒序；魂印标签筛选支持“任一命中 / 都包含 / 只包含标签”三种模式（默认任一命中），图鉴与详情/阵容选人共用 `spiritBaseMatch`；下拉顶部松手/点击重置筛选。
- **精灵详情**：
  - 种族值六项左对齐；可点击标注，对应空位显示 `◀`，存 `seerdata/state/edits/stat_marks/<id>.json`。
  - 技能点击设置重点：**只整行高亮，无左竖条、无“重点”胶囊标签**；第五/神谕/特训有标识。
  - 编辑态：种族值点重点、技能设重点、备注框直接输入文字、定位选择（含自定义＋）、评级从九档星级点选（再点一次已选星级清空；旧的非星级自定义值原样保留）、软删除；最底行有「在 PVP 库」「拥有」两个开关；非编辑态只读。
  - 定位卡：「定位」标签是卡内第一个 flex 子项，右侧留间距后紧跟定位标签，标签横向流式排列、放不下自动换行；换行后的标签从卡片左内边距开始（与「定位」左对齐，不在「定位」下方留空缩进）。`.hrrolecard .roles` 统一承担 flex-wrap，不要把「定位」单独放到 `.roles` 外面形成第二列。
  - 定位数量不设上限：标准定位、自定义定位、定位合计均不限条数；编辑卡不再显示 `x/5`，选择弹层只显示「已选 N」，自定义定位只保留每条字数上限（`role_custom_len`，默认 20 字）。
  - 效果编号可点开反查（支持多层入栈/返回/Esc 关闭，点拥有精灵跳转）。
- **阵容**：图鉴里没有/未拥有的精灵在阵容中头像显示黑白，拥有后恢复彩色；选人可从全量库选。
- **阵容格长按拖拽（`DRAG`，区别于列表卡片排序 `LIST_DRAG`）**：
  - 长按 260ms 起拖；起拖那一刻记录主拖拽 `pointerId`，之后只有该指针的 `pointermove` 会移动 ghost、判定垃圾桶、更新悬停格；其余指针不碰 ghost、不改 `trashOver`。
  - **边缘自动滚动**：主指针停在屏幕顶/底边缘约 80px（`DRAG_EDGE`）内时，`requestAnimationFrame` 按距边缘远近给 1.5~15.5px/帧 的速度 `window.scrollBy`，页面到顶/底自然停；无新 `pointermove` 时也按最后记录的指针坐标继续滚；每帧滚完用 `elementFromPoint` 按最后坐标重算目标格并 `hoverSlot`。拖拽结束/取消（`endDrag`/`cleanupDrag`/`pointercancel`）都会 `cancelAnimationFrame` 并清零状态，不泄漏帧。
  - **双指解耦**：第二根（非主）指针的 `pointermove` 按位移 `scrollBy(0, prevY - e.clientY)` 手动翻页（记录副指上一次 y），滚完再按主指针最后坐标重算悬停格；副指 `pointerup/pointercancel` 只清副指记录、不结束拖拽；只有主指针 `pointerup` 才 `endDrag`、主指针 `pointercancel` 才 `cleanupDrag`。
  - **垃圾桶删除**：删除判定/垃圾桶 over 判定仍按主指针与 ghost 位置（`overTrash` 用 ghost 矩形）；`trashOver` 为 true 时不触发自动滚动、也不悬停格子，避免悬停垃圾桶时误滚误删。
  - 不破坏既有：左右滑动切换阵容、长按 260ms 起拖、拖拽后 450ms 内抑制点击；`body.lineup-dragging .slot{touch-action:none}`。列表卡片排序 `LIST_DRAG` 自带的 `setInterval` 边缘滚动是另一套，不要混入本次改动。
- **设置页**：
  - 更新精灵数据：候选取「SeerAPI `/pet` 轻量分页全量 ID」与「本地壳官方 CDN 扫描」并集，两路互不短路；所有候选优先经 `canonicalizeSpiritUpdate` 从 SeerAPI `/pet`+`/skill`+`/soulmark` 构建完整档案（`f/a/sp/lv/e`、魂印 `pve_effective` 与标签、专属词写入 `KNOWLEDGE` 随 `spirit_updates.json.knowledge` 持久化、头像立绘尽力缓存到 `/media/` 并保留远端兜底），全部达标标 `knowledge_ver=2`；仅 SeerAPI 未收录时用官方二进制临时兜底并标 `needs_api_sync`，后续更新自动对齐。每次更新同时扫描所有非 `manual_import` 的存量更新记录自动修复残缺（66 条旧记录已覆盖）；新精灵只进全量库默认不进 PVP；更新前会经 `ensureTypeTable` 刷新组合属性映射与新属性图标。**进入程序时还会自动后台检测一次**（`M.checkSpiritUpdates`，只读）：发现新精灵或待补全旧资料就弹「更新精灵数据」弹窗，点「立即更新」走设置页同一个 `M.updateSpiritData`（见 §1 2027-01-01 自动检测条）。
  - 导入仓库数据：点击后弹出**登录弹窗**（不是内嵌常驻表单），输入要导入的米米号 + 密码；任何时候任何人可用自己的官方账号；**每次打开账号密码均为空**，不复用上账号，`autocomplete="off"`；不保存密码，不写死测试账号。
  - 仓库导入协议（与电脑端 `official_warehouse.py` 同口径）：CMD 登录 `1001`、区服 `105/106`、仓库分页 `45873`（每页 800，最多 20 页）、背包 `43706`（6 出战 + 6 待命）；合并写入 `state/warehouse.json`，`source="官方服务器仓库（含背包）"`；切换账号时清空旧账号手动 `ownedOverrides`；测试账号只在本地手工验证用，绝不写进代码/文档/包。
  - 拥有筛选：基于导入仓库 + 背包以及详情页「拥有」开关（手动覆盖）。**未导入过仓库时所有拥有相关功能禁用**：图鉴筛选条「拥有」按钮和详情页「拥有/未拥有」按钮保持置灰外观（`chip.off`/`btn.off` + `aria-disabled`）但仍可点击，点击不切换状态，而是弹出飘窗提示「请前往，设置→导入仓库数据→导入数据」（toast，弹出后立即在 3.2 秒内线性渐暗至透明并消失，全程不位移，只有一个淡出动画；开启减弱动态效果时仍保留渐暗）；`isOwned/setOwned/hasOwnedData` 在无 `state.warehouse` 时均返回 false，阵容未拥有置灰不生效；导入仓库后才启用。
  - 深色模式、图鉴每行列数、备注开关、致谢、关于（GitHub 同步）。
  - 精灵资料卡（2027-01-01 合并原「巅峰池」「精灵资料」两张卡）：只显示「上次更新时间」（取 `spiritUpdateMeta.checked_at` 与 `PEAK.source_fetched_at` 中较新者，仅月日）和一个「更新」按钮，不放周期、池子数量或其它说明文字；点「更新」先 `refreshPeak`（失败不阻断），再 `updateNewSpirits` 更新精灵资料（与进入程序自动检测弹窗的「立即更新」共用 `M.updateSpiritData`，提示共用 `M.toastSpiritUpdateResult`）；进入程序自动检测到更新且未被「暂缓」时弹「更新精灵数据」弹窗（暂缓 30 分钟内不再检/弹）。
- **致谢**：SeerAPI/seerapi、SeerAPI/seer-unity-assets、BWIKI 赛尔号、坚果、聿聿、B 站 UP「颤于不是鳝鱼」及相关吧友；数据/资源来源不要删。

## 7. 仓库同步（`ghsync.js`）

- 从 `xinm43473-stack/seer-pvp` 拉五类：体系、阵容、相似定位、对策卡、定位/分类标签。**仓库目录层级不写死**：`refPrefixOf()` 扫描文件树里 `{seerdata|references}/{systems,lineups,roles,counters,state}/` 的路径，自动取数据目录之前的前缀；远端数据目录示例为 `seer-peak-pvp/references/`，本地单根为 `seerdata/`，两种目录名都识别。文件树读取失败即中止报错（不静默回落）；前缀无命中时保底 `seer-peak-pvp/references/`；GitHub 返回 403/429 时提示访问受限、稍后再试。
- 更新口径分两类：
  - **体系 / 阵容**：下载后与本机内容合并（两边都保留、冲突以本机为准，只有确有变化才写盘，不删本机独有的文件与成员）；阵容顺序 `_index.json` 仍按并集合并。
  - **相似定位 / 对策卡**（`state/view_role_adds.json`、`state/view_counter_adds.json`）：2027-01-01 起改为**合并更新**——按 owner 分组合并，远端新增 owner 分组并入、已有分组内远端新增成员按 `id` 追加（缺的字段补齐），本机已有成员行及其 `note`/`hidden` 手改和本机独有分组全部保留，不弹覆盖确认、不删除本机内容；个别文件下载失败只记失败项，其余成功项照常合并。另新增**定位标签**（`state/edits/{roles,classes}/<id>.json`）按字符串并集合并（`replace:false` 写回，不动其它编辑字段）。
- 下载失败回退顺序：raw → jsDelivr → GitHub blob API；同步完成后调 `M.reloadAfterExternalSync()` 重读状态并刷新当前页。
- 写入经目录服务/APK 本地服务的 `/api/*`；离线或服务不可用要给出明确失败提示，不要静默丢失。

## 8. 写盘路径与本地服务

- 预览用电脑端 `state_bridge.py`（8765）；APK 内由 `LocalServer.java` 在同一 `127.0.0.1:8765` 提供同套 `/api/*` 与静态资源，页面感知不到 APK，都走 `Bridge` 探测。
- 数据目录（手机）：默认 `/storage/emulated/0/Android/data/com.seerpeak.mobile/files/seerdata/`；外部不可用退回内部 `/data/data/com.seerpeak.mobile/files/seerdata/`。
  - 首次启动解压 `assets/seed.zip` 并写 `.seeded`；升级安装**不会覆盖**已有 `seerdata/`；旧版内部目录升级会迁移到外部路径。
  - 卸载/清除应用数据会丢失本地阵容、体系、编辑；卸载前需自行备份（详情页底部可用“导出本精灵自定义信息（ZIP）”导出单只精灵的自定义资料；整包数据备份功能仍是后续待办，当前可依赖 GitHub 同步或手工备份）。
  - 详情页底部导出：前端在 `page-detail.js` 内用纯 JS 生成 store-only ZIP（无第三方依赖），**目录结构与 `seerdata/` 原文件一致**，只导出人工维护字段的覆盖文件：`state/edits/<字段>/<id>.json`（note/roles/classes/key_skills/stat_marks）、`roles/owner-<id>.json`、`counters/owner-<id>.json`（存在对应 owner 分组时）；`rating` 不导出；`soul_mark/portrait/skills` 属于数据源自动处理内容，不导出；旧 `custom_fields`、`aliases` 字段已从电脑端/手机端代码移除。解压后把顶层 `state/`、`roles/`、`counters/` 直接覆盖到 `seerdata/` 即可更新，不包含会覆盖全局数据的聚合文件。浏览器预览走 Blob 下载，APK 内走 `MainActivity` 注入的 `window.SeerExport.saveZip()`（`ExportBridge.java`，Android 10+ 经 MediaStore 保存到「下载/PVP图鉴」，Android 9 及以下落到应用外部私有 Downloads/PVP图鉴），不需要 `WRITE_EXTERNAL_STORAGE` 权限。
  - 精灵详情底部固定一行四个等宽按钮「导入 / 导出 / 拥有切换 / PVP切换」：原编辑面板里重复的「从 PVP 库删除」和「在PVP库」「拥有」开关已移除（编辑面板只保留评级）。PVP按钮在「PVP / 非PVP」间切换（非PVP写入 deletions，PVP恢复并加入libraryAdds），拥有按钮在「拥有 / 未拥有」间切换（ownedOverrides），两者无需进入编辑模式。导入走 `M.pickJsonFile()` 读取单只精灵 JSON（id/name/skills 或 `spirit`/`data` 包装，数组时按当前编号匹配），导入前强制检测编号、名字和技能：编号不一致、名字为空/编号占位/乱码/占位词、技能列表为空、技能名异常或重名时弹「导入异常」弹窗列出原因且不导入；检测通过后确认覆盖当前精灵资料，写入 `state.spiritUpdates` 并带 `manual_import` 标记覆盖显示。
  - 新建阵容/体系不再先弹名称输入框：底部「＋」在阵容列表会直接建立空名称阵容并进入详情，标题立刻变成聚焦的 `.barnameinput` 输入框并唤起输入法（输入提交后才写盘，空名仅在列表/标题显示「未命名阵容」占位）；体系列表会直接进入新建体系全屏编辑器，顶部「体系名称」输入框为空并自动聚焦，保存时才把名称定为 `key` 和文件名（新建允许 0 成员先落盘，已有体系仍要求至少一名成员；重名/特殊字符校验保留）。
  - 体系/阵容单文件导入导出：体系详情底部为「导入 / 导出 / 删除」，阵容详情底部为「导入 / 导出 / 改名 / 删除」，均为等宽按钮。导出分别通过 `M.systemPayload(s)` 与 `page-lineups.js` 的 `lineupPayload(w)` 生成与 `seerdata/systems/<文件>.json`、`seerdata/lineups/<文件>.json` 同结构的单个 JSON（2 空格缩进、保留原文件名），不走 ZIP，统一走 `core.js` 的 `M.exportJsonFile()`（APK 走 `window.SeerExport.saveFile`，浏览器走 Blob 下载）。导入走 `M.pickJsonFile()`：浏览器用隐藏 `<input type="file">`，APK 走 `MainActivity` 注入的 `window.SeerImport.pickJsonFile()`（`ImportBridge.java`，ACTION_OPEN_DOCUMENT 读取文本后回调 `window.__seerImportFile`，不放开 WebView 的 content:// 访问）；阵容按 id 是否已存在确认覆盖，否则新建；体系按 key 是否已存在确认覆盖，写入走 `M.saveSystem()`。`ExportBridge.java` 的 `saveZip()` 继续强制 `.zip/application/zip` 以兼容精灵导出。
  - Android 11+ 系统文件管理器/MTP 看不到 `Android/data`，这是系统限制，不是应用权限 bug。
- 写盘入口：编辑/阵容/体系/状态走目录服务 `/api/state/*`、`/api/system/*`、`/api/lineups*`；APK 壳的 `OfficialPeak.java` 管官方巅峰池/精灵更新，`OfficialWarehouse.java` 管仓库+背包导入，`LoopbackPolicy.java` 做本地回环来源校验（Host 头只认 127.0.0.1/localhost/::1；Origin 先 trim 再读写区分：POST/DELETE/OPTIONS 只接受本机 http loopback，GET/HEAD 放行无 Origin/空白/`null`/`file://` 与本机 loopback，外站 Origin 一律 403，文案统一「禁止跨站访问」；HEAD 与 GET 同口径；别放宽给外部网页）。POST-only 端点非 POST 返回 405「请使用 POST」，未知方法（PUT/PATCH/TRACE 等）返回 501「不支持的方法」；回显 ACAO 时附带 `Access-Control-Allow-Private-Network: true`。
- 重写文章/编辑并发保存要保留写队列/脏标记/重载保护（见 2026-12-19 审计修复），避免边保存边重载把新内容冲掉。

## 9. 数据重建、自检与打包

```powershell
cd 工程根目录

# 数据重建（电脑端页面更新后）
python tools\build_data.py
python tools\build_soul_icons.py
python tools\build_soul_wiki.py
node tools\build_soul_official.mjs
node tools\build_skill_hit.mjs
node tools\build_terms_extra.mjs

# 校验
python tools\cache_ver.py --check        # 缓存版本串与引用数以脚本输出为准（当前 0101gu，共 24 处）
node tools\check_soul_boss.js            # 魂印 boss/内联词条判定回归（wiki/官方样例/全量矛盾/内联审计，组数以脚本输出为准）
python tools\audit_systems.py            # 体系 JSON 自检
# JS 语法：node --check 逐个检查 assets\js\*.js
# 手机视口截图 + 控制台异常（需要本机 Chrome/Edge）：
# node tools/shot.mjs "http://127.0.0.1:8765/index.html#/list" out.png 390 844 2600
# 使用指南配图：docs/images/raw 原图 + 场景 JSON → docs/images/annotated（需 Python Pillow）
python tools\annotate_docs.py
```

- 改 `assets/js/*.js` 或样式后，必须 `python tools\cache_ver.py --bump` 推进版本串（`index.html` 引用数以 `--check` 为准）；否则 WebView/浏览器会吃旧缓存。当前版本串以 `--check` 输出为准，未 bump 时预览的「更新资料」弹窗会按页面/本地时间比较判断是否弹提示。
- **非 EXE 根因 Bug 修复（2026-12-31 晚，源码已改未打包）**：
  - **URL 只解码一次**：此前 `LocalServer.handle` 入口 `percentDecode` 一次后，`safeName`/`safeState` 又解一次；Python `state_bridge` 的 `safe_lineup_name` 也重复 `unquote`（`/api/system-file/` 同样双解），导致文件名含字面量 `%20`/`%25` 时落盘成空格或 `%`、读写删串名。现 `safeName`/`safeState` 与 Python `safe_*` 均只做纯文件名校验；Python `do_GET`/`do_POST`/`do_DELETE` 统一在路由入口先 `urlparse` 再 `unquote` 一次（先剥离 query 防 `%3F`/`%23` 干扰分隔）。
  - **`Bridge.ping` 来源优先**（`core.js`）：原来固定先探 8765，页面由 8766 的 Java 本地服务提供时也会去连 8765 上的 Python 桥读写另一套数据目录；现优先连 `location.origin`（http/https），失败再扫 8765–8774 兜底。
  - **路由与请求收敛**：两端 `/api/lineups-index` 由 `startsWith` 改为精确路径相等（`/api/lineups-index-xxx` 不再误写 `_index.json`）；`app.js` 更新弹窗 `/api/rebuild` 改走 `M.Bridge.post`（统一 `state.bridge`、免预检 Content-Type 与错误透传）。
- **跨端后端统一（2026-12-31，源码已改未打包）**：`LocalServer.java` 的 `edits` 读写契约已与电脑端 `edits_store.py`、`launcher.py` 完全一致（白名单读种子内 `catalog/editor_schema.json`、缺失用 9 字段兜底；读忽略 `null`/空 `skills`；写支持数组与字典、`null`/`[]` 作清空墓碑；非法字段静默跳过；`replace=true` 只清理白名单内数字 id 文件，不动陌生目录）。`/api/official-spirits` 与 `/api/peak-refresh` 已加非阻塞并发锁（忙时 409）。ping `features`：Python 桥 9 项、Java 桥 8 项，共有 8 项集合相等（`peak-refresh, peak-refresh-json, systems-scan, lineups, official-spirits, warehouse-import, warehouse-clear, asset-cache`），`rebuild` 仅 Python 桥声明（Java `/api/rebuild` 恒 400、ping 无 `page_mtime`），契约 `set(Python) == set(Java) | {"rebuild"}`；`version=3`。两端用户存档写端点都有旧页构建守卫：`POST /api/state/edits`、`/api/state/<name>`、`/api/system/<name>`、`/api/system-delete/<name>`、`/api/lineup/<name>`、`/api/lineup-delete/<name>`、`/api/lineups-index`（Python 另有 DELETE `/api/lineup/<name>`、`/api/system/<name>`）。stamp `__build_id`/`__page_mtime` 在 JSON body 顶层，空 body/DELETE 可回退 query；当前 build_id>0 时仅接受整数（非 bool/非浮点）或纯数字字符串，缺失/非法/与磁盘当前构建不符 → 409「页面是旧构建（磁盘页面已更新），请先刷新页面再改」，落盘剔除两个 stamp 字段；Python build_id=0 退回页面 mtime 比较，Java build_id=0 放行。`POST /api/state/spirit_updates.json` 两端都按 `scripts/state_merge.py` 的 `merge_spirit_updates` 规则与磁盘文件合并后原子写盘：`meta` 非 dict 不参与合并；`element_types`/`term_owners` 元素统一 `str()`（`None`/空串跳过，保留 `"0"`/`"False"`）去重保序；时间戳解析两端对齐；Java 合并锁覆盖读-改-写全程；其余 state 文件整对象覆盖。文件名安全校验 `safeName`/`safe_system_name` 两端一致：拒 `/`、`\`、控制字符 <32 与 Windows 非法字符 `: * ? " < > |`，补 `.json`，长度 ≤140，`Path(name).name == name`，拒 `.json`/`..json`、保留设备名（CON/PRN/AUX/NUL/COM1-9/LPT1-9，大小写不敏感）与结尾空格/点。`/api/warehouse-clear` 契约：POST 且锁空闲、文件删除成功 → `200 {ok:true, cleared:true}`；文件不存在 → `200 {ok:true, cleared:false}`；删除失败 → `500 {ok:false,error}`；锁忙 → `409 {ok:false,error}`；非 POST → `405 {ok:false,error}`。跨端对拍测试见 `../scripts/test_cross_end_contract.py`（临时目录/临时端口，不碰运行中服务）。
- 临时调试截图统一输出到工作区外的系统临时目录（不要落在工程根或 `dist/` 里；`dist/` 已有历史日志/缓存，清理前先问用户，不要擅自删除）；README 的使用指南配图属于正式交付物：原始截图与场景 JSON 放 `docs/images/raw/`（原始素材，不入库），标注成品放 `docs/images/annotated/`（入库，README 引用），由 `tools/annotate_docs.py` 生成。
- 打包（**仅用户明确要求时**）：

```powershell
python tools\build_apk.py
# 产物：dist\PVP图鉴-<versionName>.apk + .idsig
```

- 打包环境：JDK 17（如 `仓库根/.buildtools/jdk/jdk-17.0.21.1+2`，可用 `--jdk` 指定）、Android SDK（如 `仓库根/.buildtools/sdk`，build-tools 34.0.0，可用 `--sdk-root` 指定）、`json-20240303.jar`；签名证书 `android/seerpeak.jks`（alias `seerpeak`）不入库，需自备或本地首次打包时生成；签名密码从环境变量 `SEERPEAK_STORE_PASS` 读取（密钥密码不同时另设 `SEERPEAK_KEY_PASS`），不在文档/代码里写明文。升级安装必须保持同一签名。
- 打包流程：`build_apk.py` 把页面 staging 到 `build/android/assets/app/`（`stage_www` 跳过 `assets/seerapi` 与 `icon`），把共享真源 `assets/seerapi` 素材 staging 到 `build/android/assets/app/assets/seerapi/`（路径保留 `seerapi/`），再打 `assets/seed.zip`（`seerdata/{systems,lineups,state}`，跳过 `.bak/.tmp/README` 和 `state/warehouse.json`），然后编译壳并签名。仓库内已无旧 `assets/apkmedia/` 布局。
- 版本号加 0.0.1：改 `android/AndroidManifest.xml` 的 `versionName` 与递增 `versionCode`；`build_apk.py` 从 manifest 读版本。Manifest 当前已为 versionCode 12 / `1.0.5-alpha`，是否发版待用户明确指令，不擅自回退。
- 壳的回归测试：`tools/test_server` 用构建产物起同一 `LocalServer` 打全部接口，最后应输出 `ALL PASS`。

## 10. 已知问题 / 边界 / 坑

- **画布模型（统一内容紧外框）**：体系详情只读画布与图鉴「所属体系」缩略预览统一走 `shared.js` 的 `systemCanvasModel / systemCanvasFit / systemCanvasBoxes / systemCanvasLines / systemCanvasSvgInner`（已删除 `systemCanvasVerticalRange` 及所有裁切/二次平移补丁）。`systemCanvasModel` 直接输出内容紧外框：`canvas.board` 坐标按 `360×612` 设计板换算；旧版 `canvas.nodes/notes/skills/terms` 按其旧外框归一化并压缩纵向空带到 `ROW_GAP=32`；固定卡片尺寸与旧坐标冲突时按最小位移以 `GAP=8` 碰撞消解；最终 `W/H = 内容紧外框 + 四边 PAD=14`。实际画布 `page-systems.js` 设 `ty=0、box.height=round(H*fit)`；缩略预览 `page-detail.js` 用 `stageW=round(W*scale)、stageH=round(H*scale)、worldTy=0`，二者都不再截取固定范围或二次平移，因此上下无无效空白、预览右侧无空白。备注节点高度由 `canvasNoteHeight` 按实际宽度估算换行，改宽度或字号要同步回归。
- **连线走线与标签**：`systemCanvasLines` 统一解析 `chain_edges`、`canvas.skill_links/term_links/note_links`，兼容数组与对象两种格式；每条边经 `linkPath` 直接两点直连，不再针对中间卡片做直角折线绕行。技能/名词/备注虚线分别为 `stroke-dasharray="4 4"`、`6 4`、`2 5`；编辑器 `.sedboardlines` 仍为 `3 3`，且 `line` 基础样式显式 `display:inline;fill:none`，避免被 `.term{display:flex}` 串到。
- **连线备注标签**：取消 `hidelabels` 隐藏逻辑，所有视图始终显示标签；`labelAt` 沿路径候选点避让节点盒与画布边界，单行放不下先按短语/空格/`·＋，、`分隔做 `wrapLabelByPhrases` 均衡折行（最多 4 行，不拆 `PP` 等词），仍放不下才退回字符级 `wrapLabel`；SVG 每行一个 `text.canvaslabel`，带 `data-cy/data-line/data-count`，`paintLabels` 按缩放重算字号与基线；不要给 `.sysworld svg text` 写死字号或 `display:none`。
- **历史遗留与隐私**：`seerdata/state/warehouse.json` 是当前用户个人仓库数据，APK 种子包已跳过它，但电脑端本地数据及 `seerdata/state/` 其它编辑仍可能被压进 `seed.zip`；给别人打包前先确认种子数据是否适合公开或清空个人数据。
- **测试账号清理**：项目源码/文档/APK 内都不应有测试账号密码；清理或打包前全项目 grep 确认无残留。
- **首次/离线**：未跑 `state_bridge.py` 时手机端页面仍可只读预览，但编辑/保存/仓库同步会失败并提示；APK 内建服务无此问题。
- **数据目录可见性**：Android 11+ 外部文件管理器看不到 `Android/data` 属正常；详情页底部可导出单只精灵自定义信息 ZIP、体系/阵容详情底部可导出对应单个 JSON 文件（Android 10+ 均在「下载/PVP图鉴」），整包备份仍需 adb/系统备份或后续功能。
- **更新入口**：设置页更新精灵数据走官方 CDN 优先、SeerAPI 回退；失败要保留原数据不清空，新增精灵默认只进全量库。
- **详情立绘加载**：详情页立绘区用头像作模糊垫图 + 首字占位，高清立绘加载完加 `.art-loaded` 淡入并隐藏垫图；列表按下卡片即预取 `portraitOf`。`portraitOf` 本地失效时走 `data-fb` 兜底链（`|` 分隔：官方 H5 `seerh5.61.com` 优先，jsDelivr 最后），`core.js` 的 error 处理器逐级重试；本地 `pet_body` 必须同时有配套 WebP 缩略图（4971 已补，1574KB PNG → 62KB WebP），不要再把只有 PNG 的立绘路径写成 `.webp`。安卓 `LocalServer` 对图片/媒体静态资源允许 1 天缓存（其余仍 no-store）。
- **2026-12-25 晚间更新资源修复**：`loadSpiritUpdates` 生成的新精灵数据只存在于更新 JSON、本地素材目录没有对应文件，因此头像/立绘直接使用 `remoteAsset`（jsDelivr `SeerAPI/seer-unity-assets`）而不是本地路径，避免每次先 404；详情大图弹层、列表/选人/阵容/体系/编辑器里的头像都带上 `data-fb`（`M.remoteOf` 生成 H5 + jsDelivr 兜底链）并在加载失败时逐级重试；`hero-zoom` 按当前已显示的 `img.src` 打开，远端回退后不会再次裂图。以后新增图片渲染点统一走 `avatarOf/portraitOf` + `data-fb`，不要单独写死本地路径。
- **技能显示与覆盖层**：详情页技能只认结构化技能行（`isSkillRowList`）；旧版「技能（每行一条）」文本、空 `skills` 编辑覆盖、以及 `spirit_updates.json` 的残缺技能文本不得顶掉全量库标准技能。
- **2026-12-25 二轮功能审计**：魂印标签统一走 `core.js` 的 `soulTagsOf`（详情展示、筛选、搜索、标签选项同一口径，修复多版本魂印标签不一致）；详情点魂印/定位标签跳回图鉴时清掉 `/list` 记住的滚动位置；`loadLibrary()` 完成加载后递增 `dataRev` 让搜索缓存失效；`TestServer` 去掉写死的数据规模/build_id 断言，按当前种子数据回归 ALL PASS。
- **2026-12-25 死代码清理**：删除共享层未使用的 `skillCardInfo` 及页面未消费的 `M` 导出别名；去掉 `soulViewOf()` 返回对象中无人读取的 `latest` 字段及 `soulHtml` 对应解构；电脑端模板删除未使用的 `sid`、`SOUL_PVE`、`center()`、`presetDirty` 及若干无用局部变量，`check_roster.py` 去掉未用导入、`editor_schema.py` 删除无调用方的 `view_schema()`；重建桌面页面并同步分发副本，`apk` 缓存版本推进到 `1218db`。
- **2026-12-25 详情页标签跳转筛选**：精灵详情页的魂印标签与定位标签（非编辑态）改为可点击按钮，点击后回到图鉴页并重置其它筛选，只保留对应魂印标签或定位筛选；定位标签编辑态仍保留删除按钮，不触发跳转。
- **2026-12-25 搜索支持魂印标签**：图鉴搜索文本新增魂印标签（`DATA.soul_tags` / 精灵 `tags`），搜索框提示同步补充“魂印标签”，标签更新随 `dataRev` 自动失效缓存。
- **2026-12-25 魂印标签匹配模式**：魂印标签筛选新增“任一命中 / 都包含 / 只包含标签”三种口径（默认任一命中，保持旧行为）；图鉴、详情/阵容选人共用 `spiritBaseMatch` 同一套匹配逻辑，筛选条同步显示模式标记。
- **2026-12-25 删除体系入口简化**：体系编辑管理页的“删除体系”去掉外层 `sedsec` 卡片框和重复标题，仅保留独立红色删除按钮。
- **2026-12-25 设置页冗余文案清理**：仓库卡片标题改为“仓库数据”，无仓库时不再重复显示“导入后图鉴可筛选「拥有」”；登录弹窗去掉与输入框占位重复的初始提示，状态行仅在需要时显示。
- **2027-01-01 设置页更新入口合并**：原「巅峰池」卡与「精灵资料」卡合并为一张「精灵资料」卡——标题右侧只显示「上次更新时间 MM-DD」（取精灵资料 `checked_at` 与巅峰池 `source_fetched_at` 中较新的时间），下方只有「更新」按钮；删除周期、池子、当前状态、已更新新增精灵等文案。点「更新」先刷新巅峰池（失败不阻断），再走原有精灵资料更新流程；原 `more-peak` 动作与 `btnBusy` 已删除。
- **2026-12-24 珀萝专属名词修复**：术语表白名单补入单字机制词 起/承/转/合，APK core.js 与 PC 模板用同一上下文校验（避免把回合/转化/转移误判为阶段名）；谋死A/B/C/D 连写补齐归属；合 释义点名的 无人生还 归入同一精灵专属词。
- **2026-12-24 代码/功能审计修复**：阵容列表/详情读取失败时显示可重试的错误态（不再无限骨架屏）；`line-retry` 在当前路由重试（详情页重试后仍留在详情）；阵容列表未读取成功时阻止导入以免覆盖服务端阵容；`setBar({bare:true})` 同步清空顶栏标题与操作区；列表长按拖拽、左右滑动切换阵容、图鉴卡片/体系编辑器各类拖拽统一按主指针 `pointerId` 隔离，多指时副指不再移动 ghost 或提前结束拖拽；画布双指缩放的点击抑制改为累积并在全部手指抬起后才复位；搜索静态文本缓存不再缓存未加载时的空魂印文本，并随 `dataRev` 失效；`saveListOrder` 并发失败回滚加当前顺序校验；懒加载 `library.js` 补版本参数；删除未使用的 `.frow*`、`.edhint` 样式。
- **2026-12-19 审计修复**：已处理状态加载竞态与 dataRevision 校验、`bridgeWrite` 脏标记/写队列、外部同步后重载、筛选重置、效果弹窗返回栈、确认/弹窗竞态、体系/阵容校验、editor schema 纳入全量库 ID、致谢来源等；后续改这些模块不要回退。
- **不要重做全屏遮罩新手引导**：2026-12-25 曾实现“首次打开图鉴的头像 + 虚线箭头 + 点击任意处关闭”的全屏遮罩引导，多次调整仍被用户判定效果差，已从 `page-list.js` / `app.css` / `core.js` / `page-more.js` 整体删除（不留 `tutorialSeen` 存储键和设置入口）。`page-list.js` 当前已回到无引导状态（与 15:00 打包副本一致）；如未来确需引导，先重新征得用户同意并换方案，不要恢复这套遮罩。
- 文档口径：手机端只看 `README-mobile.md`（使用者操作指南 + `docs/images/` 演示图）+ 本文件（开发交接）；根目录旧 `手机端开发交接文档.md`、`手机端说明.md` 已删除。


