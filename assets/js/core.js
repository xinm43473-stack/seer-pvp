/* 手机端核心：数据口径、状态合并、固定目录服务、弹层、路由。
   数据来自 assets/data/core.js（由 tools/build_data.py 从主站页面 DATA 生成）。 */
(function () {
  "use strict";

  const DATA = window.SEER_CORE || {};
  const NODES = Array.isArray(DATA.nodes) ? DATA.nodes : [];
  // 主数据只带活跃精灵的种族值；隐藏库新增精灵的种族值放在 race_extra.js（构建外部补充，重生成 core.js 也不会丢）。
  const RACE = Object.assign({}, DATA.race || {}, (typeof window !== "undefined" && window.SEER_RACE_EXTRA) || {});
  const MEDIA = (DATA.media && DATA.media.spirits) || {};
  // 包内自带图标的属性编号快照：运行期新增的未知图标编号会按需缓存到本机 /media/pettype。
  const BUNDLE_ATTR_ICON_IDS = new Set(Object.values(DATA.attr_types || {}).map(Number));
  // 名词表：主数据里的词条 + 外部补充词条（terms_extra.js，来自 SeerAPI glossary 的遗漏通用名词）。
  const TERMS = Object.assign({}, (DATA.terms && DATA.terms.terms) || {},
    (typeof window !== "undefined" && window.SEER_TERMS_EXTRA) || {});
  // 清洗早期内联抓取产生的误收词（残词、整句、把「生命/能量」这类普通名词当成专属机制名的条目）。
  // 只动来源标记为 "i"（内联抓取）的可疑词条，官方词典（"g"）和补充通用词条原样保留。
  (function cleanTerms(table) {
    const STOP_SUF = /(效果|状态|技能|能力|伤害|体力|精灵|属性|等级)$/;
    const STOP_PRE = /^(该|此|若|当|每|所有|无法|可以|己方|对方|对手|自身)/;
    const GENERIC_TIME_DESC = /^(战斗阶段结束时|回合开始时|回合结束时|每回合|每次|使用技能后|受到攻击后|登场时)/;
    Object.keys(table).forEach(k => {
      const row = table[k];
      if (!row || row[1] !== "i") return;
      const desc = String(row[0] || "");
      if (k.length > 8 || k.length < 2 || /[、，,；;。！？（）()：:]/.test(k) || STOP_PRE.test(k) || /^\d/.test(k)) {
        delete table[k]; return;
      }
      if (STOP_SUF.test(k) || (GENERIC_TIME_DESC.test(desc) && k.length <= 2)) delete table[k];
    });
  })(TERMS);
  /* 运行时知识层：打包时的静态表是基线，在线更新拿到的新魂印/新专属词全部写进这里，
     并随 spirit_updates.json 落盘。词典、归属、官方魂印事实都从这一层叠加读取，渲染层不再接收补丁字段。 */
  const KNOWLEDGE = {
    terms: {},          // 专属词名 -> 官方释义（写入后同步进 TERMS）
    term_owners: {},    // 专属词名 -> 拥有该词的精灵 id 列表
    soul_official: {},  // 魂印 id -> { d: 官方正文, p: boss有效 0/1, x?: 内联定义 }
    pet_souls: {},      // 精灵 id -> 魂印 id 列表
    attr_types: {},     // 属性/组合属性名（去空格）-> 组合图标编号
    attr_icons: {},     // 包外新增属性图标编号 -> 本机 /media/pettype/<id>.png 缓存路径
    element_types: [],  // 当前官方全部单属性名（含未来新增单属性）
  };
  let attrTableRev = 0;
  const TYPE_NAME_CACHE = new Map();
  const PEAK = DATA.peak || {};
  const SYSTEMS = Array.isArray(DATA.systems) ? DATA.systems : [];
  const EDITOR = DATA.editor || {};
  const SCHEMA = EDITOR.schema || {};
  const LIMITS = Object.assign({}, SCHEMA.limits || EDITOR.limits || {});

  const ROLE_CLASSES = Object.keys((SCHEMA.terms && SCHEMA.terms.classes) ||
    (DATA.editor && DATA.editor.classes) || {});
  const ROLE_CLASS_SET = new Set(ROLE_CLASSES);
  const TERM_CATS = { ex: "精灵专属", eff: "通用效果", timing: "时点名词" };

  const SEER_API = "https://api.seerapi.com/v1";
  const SEER_API_TIMEOUT_MS = 25000;
  const BRIDGE_HOST = "127.0.0.1";
  const BRIDGE_PORT_FIRST = 8765;
  const BRIDGE_PORT_LAST = 8774;
  const BRIDGE_PING_TIMEOUT_MS = 1100;
  const PEAK_POOL_KEYS = ["ban", "ban2", "ban3", "expert"];
  const PEAK_COST_KEYS = ["6", "10", "20", "35"];
  const THEME_COLORS = { dark: "#0A111E", light: "#F4F6FB" };
  // 仓库未导入时的引导文案：单一来源，详情/列表/阵容等各处引用同一串。
  const HINT_WAREHOUSE = "请前往 设置 → 仓库数据 → 导入仓库";

  const nodeMap = new Map();
  NODES.forEach(n => nodeMap.set(String(n.k), n));

  // 编辑覆盖层来自 seerdata/state/edits（按字段分目录）；素材统一走 ../assets/（单工程电脑端与手机端共用同一份）
  const ASSET_PREFIX = DATA.asset_prefix || "../assets/";
  function fixAsset(p) {
    if (typeof p === "string" && p.startsWith("../assets/")) return ASSET_PREFIX + p.slice("../assets/".length);
    return p;
  }
  /* 图片统一出口：本地优先、远端兜底、最后落首字占位。
     远端口径与桌面素材仓库一致（pet/head、pet/body、effecticon…）。 */
  const REMOTE_ASSET = "https://gcore.jsdelivr.net/gh/SeerAPI/seer-unity-assets@main/newseer/assets/art/ui/assets/";
  const H5_ASSET = "https://seerh5.61.com/resource/assets/";
  function localAsset(dir, id) {
    return (id == null || id === "") ? "" : ASSET_PREFIX + "seerapi/" + dir + "/" + id + ".webp";
  }
  function remoteAsset(dir, id) {
    return (id == null || id === "") ? "" : REMOTE_ASSET + dir + "/" + id + ".png";
  }
  /* 本地存储键：改名只改这一处；键值沿用旧名，升级后老数据不丢。 */
  const LS = {
    theme: "seer_m_theme",
    cols: "seer_m_cols",
    showNote: "seer_m_shownote",
    attrStrict: "seer_m_attr_strict",
    attrComboIcon: "seer_m_attr_combo_icon",
    keyOnly: "seer_m_keyonly",
    bossFlags: "seer_m_boss_flags",
    bossFlagsDirty: "seer_m_boss_flags_dirty",
    peakStatus: "seer_m_peak_status",
    spiritUpdates: "seer_m_spirit_updates",
    canvasFont: "seer.apk.canvasFont",
    updateLater: "seer_m_update_later",
    spiritUpdateLater: "seer_m_spirit_update_later",
    spiritProbe: "seer_m_spirit_probe",
    libraryMode: "seer_m_library_mode",
    warehouse: "seer_m_warehouse",
    ownedOverrides: "seer_m_owned_overrides",
    ghSync: "seer_m_gh_sync",
    searchFabPos: "seer_m_search_fab_pos",
    lineupGuideAck: "seer_m_lineup_guide_ack",
  };
  /* 体积大的数据文件走懒加载，不写进 index.html。 */
  const DATA_FILES = { library: "assets/data/library.js", effects: "assets/data/effects.js" };
  /* 图鉴每行精灵数：0 = 跟随屏幕宽度。 */
  const COLS_CHOICES = [0, 3, 4, 5];
  const BASE_LIB_ADD_DETAIL_IDS = Array.isArray(DATA.library_add_details)
    ? new Set(DATA.library_add_details.map(it => String(it && it.id)))
    : null;

  const state = {
    nodeMap,
    edits: {},                 // 本次会话未落盘的编辑
    persisted: Object.assign({}, EDITOR.persisted || {}),
    deletions: Object.assign({}, DATA.deletions || {}),
    // 默认进 PVP 库的隐藏库精灵；不在首屏附带的库明细里的新更新精灵不自动进 PVP 库。
    libraryAdds: ((DATA.library && DATA.library.adds) || []).map(String)
      .filter(id => !BASE_LIB_ADD_DETAIL_IDS || BASE_LIB_ADD_DETAIL_IDS.has(id)),
    roleAdds: (DATA.role_adds && DATA.role_adds.groups) || {},
    counterAdds: (DATA.counter_adds && DATA.counter_adds.groups) || {},
    rolePresets: (EDITOR.role_presets || []).slice(),
    library: null,             // 懒加载后的全量库
    libraryMap: new Map(),     // id -> 库条目
    libMode: localStorage.getItem(LS.libraryMode) === "full" ? "full" : "pvp", // 图鉴当前库：pvp / full
    spiritUpdates: {},         // SeerAPI 拉取过的最新精灵资料（按 id）
    spiritUpdateMeta: { checked_at: "", added: [] }, // 新增精灵检查记录
    warehouse: null,           // 官方账号精灵仓库（按米米号导入）
    ownedSet: new Set(),       // 仓库拥有的精灵图鉴 ID（字符串）
    ownedOverrides: (() => {
      try {
        const v = JSON.parse(localStorage.getItem(LS.ownedOverrides) || "{}");
        return v && typeof v === "object" && !Array.isArray(v) ? v : {};
      } catch (e) { return {}; }
    })(),                      // 手动「拥有」开关：相对仓库结果的覆盖（id -> true/false）
    bossFlags: {},             // 魂印 boss 有效/无效的人工切换（按 精灵#魂印）
    libraryError: null,         // 全量库懒加载失败时的错误信息（字符串）；成功后清空
    effects: null,             // 懒加载后的效果代码反查索引
    roleDirty: false,
    counterDirty: false,
    dataRev: 0,                // 图鉴列表缓存版本：编辑/删除/加入 PVP 时递增
    bridge: "",
    bridgeFeatures: [],
    online: false,
    systemFiles: {},          // key -> seerdata/systems 下的真实文件名
    systemFilesLoaded: false,
    buildId: DATA.build_id,
    pageMtime: 0,
    // 服务端判定「页面是旧构建」后置 true：后续所有写请求在前端直接拒绝，不再发网络；
    // 页面刷新后随模块重新初始化自然复位（无需手动清除）。
    bridgeStale: false,
    theme: localStorage.getItem(LS.theme) || "auto",
    cols: (() => {
      const v = Number(localStorage.getItem(LS.cols));
      return COLS_CHOICES.includes(v) ? v : 0;
    })(),
    showNote: localStorage.getItem(LS.showNote) !== "0",
    inlineEdit: "",            // 当前处于整页编辑模式的精灵 id（仅运行时）
    lineupRename: "",          // 当前正在顶部内联输入阵容名的阵容 id（仅运行时）
    scroll: {},
    busySaving: false,
    saving: null,
    savingQueue: null,
  };

  /* ---------------- 基础工具 ---------------- */
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pad = n => String(n).padStart(2, "0");
  const num = (v, d = 0) => (Number.isFinite(Number(v)) ? Number(v) : d);
  function fmtDate(raw) {
    if (!raw) return "—";
    const d = new Date(raw);
    if (isNaN(d.getTime())) return String(raw);
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }
  function shortDate(raw) {
    const d = new Date(raw || "");
    if (isNaN(d.getTime())) return "—";
    return `${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  }

  const ICONS = {
    search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="M16.5 16.5 21 21"/></svg>',
    filter: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 6h16M7 12h10M10 18h4"/></svg>',
    back: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 5l-7 7 7 7"/></svg>',
    close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
    edit: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20h4l10-10a2.5 2.5 0 0 0-3.5-3.5L4.5 16.5z"/><path d="M13.5 6.5 17.5 10.5"/></svg>',
    plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
    swap: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 0 0-14.6-3.8L4 8.7"/><path d="M4 4.5v4.2h4.2"/><path d="M4 13a8 8 0 0 0 14.6 3.8L20 15.3"/><path d="M20 19.5v-4.2h-4.2"/></svg>',
    check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12.5 9.5 18 20 6.5"/></svg>',
    chevron: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 5l7 7-7 7"/></svg>',
  };

  /* ---------------- 数据读取 ---------------- */
  // 自动更新字段白名单、权威判定与展示资格由跨端共用 domain.js 单源提供（桌面模板内联同一文件）。
  const SD = window.SpiritDomain;
  const isAuthoritativeUpdate = SD.isAuth;
  const validUpdateField = SD.validField;
  const mergeUpdateFields = SD.mergeFields;
  const isDisplayableUpdate = SD.isDisplayable;
  const isSkillRowList = SD.isSkillList;
  const latestSoulOf = SD.bestSoulText;
  const libNodeFromUpdate = SD.updateOnlyLib;

  function baseNode(k) {
    const key = String(k);
    return nodeMap.get(key) || libraryNode(key);
  }
  // state.libraryMap 只存静态全量库行（lib.spirits + library_add_details），绝不被 spiritUpdates 改写。
  function libraryIndex() {
    if (state.libraryMap.size) return state.libraryMap;
    const arr = (state.library && state.library.spirits) || (DATA.library && DATA.library.spirits) || [];
    arr.forEach(it => state.libraryMap.set(String(it.id), it));
    (DATA.library_add_details || []).forEach(it => state.libraryMap.set(String(it.id), it));
    return state.libraryMap;
  }
  function libraryNode(k) {
    const key = String(k);
    const it = libraryIndex().get(key);
    const u = (state.spiritUpdates || {})[key];
    if (!it) {
      // 不在静态全量库里的编号：新更新精灵 / 官方临时兜底 is_new / 手动导入档案 / 权威更新可直接构成全量库条目；
      // 普通库行（已在库则走上面的 it 分支），静态 libraryAdds 兜底给 pending 行。
      if (isDisplayableUpdate(u)) {
        return libNodeFromUpdate(u, key);
      }
      if (state.libraryAdds.includes(key)) {
        return { k: key, id: Number(key), name: String(key), attr: "", soul_mark: "", skills: [], portrait: "", avatar: "", pending: true };
      }
      return null;
    }
    const node = {
      k: String(it.id), id: it.id, name: it.name, attr: it.attr,
      soul_mark: it.soul || latestSoulOf(it),
      soulmarks: Array.isArray(it.soulmarks) ? it.soulmarks : [],
      skills: it.skills || [], portrait: it.portrait || "",
      avatar: it.avatar || "", rid: it.rid,
      race: Array.isArray(it.race) ? it.race : null,
      tags: Array.isArray(it.tags) ? it.tags : [],
      roles: [], classes: [], note: "", rating: "",
    };
    return mergeUpdateFields(node, u);
  }
  /* 结构化技能行（详情页渲染用）；旧的「每行一条」技能文本、空数组都不算，
     避免被编辑覆盖层或旧更新快照里的残缺 skills 顶掉全量库里的标准技能。 */
  function eff(k) {
    const base = baseNode(k);
    if (!base) return null;
    const key = String(k);
    const p = state.persisted[key] || {};
    const e = state.edits[key] || {};
    const out = Object.assign({}, base, p, e);
    // 唯一权威自动资料合并（mergeUpdateFields 内部校验 isAuthoritativeUpdate）；
    // note/roles/classes/key_skills/rating/stat_marks 等用户人工字段绝不被覆盖。
    const u = (state.spiritUpdates || {})[key];
    mergeUpdateFields(out, u);
    if (!isSkillRowList(out.skills)) out.skills = isSkillRowList(base.skills) ? base.skills : [];
    // 更新新精灵默认沿用官方图鉴推荐 4 技能作为重点技能；仅当用户完全没有手改过
    // key_skills（state.edits / state.persisted 均无该字段）时才回退采用，手改优先且清空也保留。
    if (!Array.isArray(out.key_skills) && u && u.is_new && !u.manual_import &&
        Array.isArray(u.recommended_key_skills) && u.recommended_key_skills.length) {
      const avail = new Set((isSkillRowList(out.skills) ? out.skills : []).map(s => String(s && s.n)));
      const rec = u.recommended_key_skills.map(String).filter(n => !avail.size || avail.has(n));
      if (rec.length) out.key_skills = rec;
    }
    out.portrait = fixAsset(out.portrait);
    out.avatar = fixAsset(out.avatar);
    if (out.race && !Array.isArray(out.race)) out.race = null;
    if (Array.isArray(out.classes)) out.classes = normClasses(out.classes);
    if (!Array.isArray(out.roles)) out.roles = [];
    return out;
  }
  function isDeleted(k) { return !!state.deletions[String(k)]; }
  function allIds() {
    const ids = NODES.map(n => String(n.k));
    state.libraryAdds.forEach(id => { if (!nodeMap.has(String(id))) ids.push(String(id)); });
    return ids;
  }
  // 全量库：全量库数据源 + PVP 库全部精灵（含网络更新过的新精灵），不设低序号限制。
  function allFullIds() {
    const ids = new Set();
    const lib = state.library;
    if (lib && Array.isArray(lib.spirits)) {
      lib.spirits.forEach(it => { if (it && it.id != null && it.id !== "") ids.add(String(it.id)); });
    }
    allIds().forEach(id => ids.add(String(id)));
    Object.keys(state.spiritUpdates || {}).forEach(id => {
      if (isDisplayableUpdate(state.spiritUpdates[id])) ids.add(String(id));
    });
    return Array.from(ids);
  }
  function isInPvp(k) {
    const key = String(k);
    if (!key || isDeleted(key)) return false;
    return nodeMap.has(key) || state.libraryAdds.includes(key);
  }
  // 加入 PVP 库：新精灵/全量库精灵写入 libraryAdds；已删除的精灵清除删除标记。
  function addToPvp(k) {
    const key = String(k);
    if (!key) return false;
    let changed = false;
    if (state.deletions && state.deletions[key]) {
      delete state.deletions[key];
      changed = true;
    }
    if (!nodeMap.has(key) && !state.libraryAdds.includes(key)) {
      state.libraryAdds.push(key);
      changed = true;
    }
    if (changed) state.dataRev = (state.dataRev || 0) + 1;
    return changed;
  }
  // 从 PVP 库删除：写入删除标记，保留 libraryAdds 以便全量库拖回时直接恢复。
  function removeFromPvp(k) {
    const key = String(k);
    if (!key || !isInPvp(key)) return false;
    state.deletions[key] = true;
    state.dataRev = (state.dataRev || 0) + 1;
    return true;
  }
  function mediaOf(n) { return (n && MEDIA[String(n.k)]) || {}; }
  function imagesOf(n) {
    const m = mediaOf(n);
    return m.images || {};
  }
  /* 隐藏库/新更新的精灵常常只有 id，没有 portrait/avatar 字段；
     本地 pet_head / pet_body 按 id 存了绝大多数立绘，先用它，再退远端。
     9. 更新过的精灵会把远端地址写进 avatar/portrait，离线 APK 里必然裂图，
        所以远端地址只当兜底：同 id 的包内图优先。 */
  function localFirst(list, dir, id) {
    const cands = (list || []).map(v => (typeof v === "string" ? v.trim() : "")).filter(Boolean);
    const local = cands.find(v => !/^https?:/i.test(v));
    if (local) return fixAsset(local);
    // 有明确地址就按地址走（全是远端时不要先按 id 猜一次本地图，白 404 一次）
    if (cands.length) return cands[0];
    return localAsset(dir, id);
  }
  function avatarOf(n) {
    if (!n) return "";
    const im = imagesOf(n);
    const it = libraryIndex().get(String(n.id)) || {};
    const cands = [n.avatar, im.avatar, it.avatar].filter(Boolean);
    // 完全没有头像字段：先用立绘，再按 id 猜包内头像
    if (!cands.length) {
      const body0 = portraitOf(n);
      if (body0) return body0;
    }
    const pick = localFirst(cands, "pet_head", n.id);
    // 只有远端头像（且多半已失效）而本地有立绘时，退立绘当头像，避免只剩首字占位
    if (/^https?:/i.test(pick)) {
      const body = portraitOf(n);
      if (body && !/^https?:/i.test(body)) return body;
    }
    return pick;
  }
  function portraitOf(n) {
    if (!n) return "";
    const im = imagesOf(n);
    const it = libraryIndex().get(String(n.id)) || {};
    return localFirst([n.portrait, im.portrait, it.portrait], "pet_body", n.id);
  }
  function remoteOf(n, kind) {
    const im = imagesOf(n);
    const it = libraryIndex().get(String(n && n.id)) || {};
    const rid = im.rid || n && n.rid || it.rid || (n && n.id);
    if (rid == null || rid === "") return "";
    // 兜底链用 | 分隔：官方 H5 优先，jsDelivr 最后；error 处理器会依次尝试。
    const h5 = H5_ASSET + (kind === "avatar" ? "pet/head/" : "fightResource/pet/") + rid + ".png";
    const gh = kind === "avatar"
      ? (im.avatar_url || remoteAsset("pet/head", rid))
      : (im.portrait_url || remoteAsset("pet/body", rid));
    return Array.from(new Set([h5, gh].filter(Boolean))).join("|");
  }
  function replaceImg(img) {
    const wrap = img.parentElement;
    if (!wrap || wrap.dataset.fbDone) return;
    wrap.dataset.fbDone = "1";
    const alt = img.getAttribute("data-alt") || "?";
    img.remove();
    // 详情页立绘区自带垫图/首字占位，不再追加第二个占位。
    if (wrap.querySelector(".ph")) return;
    const span = document.createElement("span");
    span.className = "ph";
    span.textContent = alt.slice(0, 1);
    wrap.appendChild(span);
  }
  // 先按 data-fb 的兜底链依次重试（多个地址用 | 分隔），都挂了再落首字占位。
  document.addEventListener("error", e => {
    const t = e.target;
    if (!t || t.tagName !== "IMG") return;
    const fb = t.getAttribute("data-fb");
    if (fb) {
      const list = fb.split("|").filter(Boolean);
      const cur = t.getAttribute("src") || "";
      let idx = Number(t.dataset.fbIdx || 0);
      while (idx < list.length && list[idx] === cur) idx++;
      if (idx < list.length) {
        t.dataset.fbIdx = String(idx + 1);
        t.setAttribute("src", list[idx]);
        return;
      }
    }
    if (t.dataset.err === "remove") { t.remove(); return; }
    replaceImg(t);
  }, true);

  function soulOf(n) {
    if (!n) return "";
    if (n.soul_mark) return n.soul_mark;
    const versions = soulVersions(n);
    if (versions.length) {
      const best = versions[0];
      return best.formatted || best.text || best.desc || "";
    }
    const it = libraryIndex().get(String(n.id != null ? n.id : n.k));
    return (it && (it.soul || latestSoulOf(it))) || "";
  }
  /* 魂印标签唯一口径：详情展示、图鉴筛选、搜索、标签选项全部从这里取。
     查看指定魂印版本 chosen 时标签跟随该版本自身 tags（不串最新版）；通用列表口径优先级：
     权威更新 tags > 静态主魂印标签表 DATA.soul_tags > 节点自身 tags > 最新魂印 tags。 */
  function soulTagsOf(n, chosen) {
    if (!n && !chosen) return [];
    const clean = arr => {
      const out = [];
      (Array.isArray(arr) ? arr : []).forEach(t => {
        const s = String(t == null ? "" : t).trim();
        if (s && out.indexOf(s) < 0) out.push(s);
      });
      return out;
    };
    const key = String(n && n.id != null ? n.id : (n && n.k != null ? n.k : ""));
    const versions = n ? soulVersions(n) : [];
    const latest = versions[0];
    if (chosen && Array.isArray(chosen.tags)) {
      const ct = clean(chosen.tags);
      if (ct.length) return ct;
      if (!latest || String(chosen.id) !== String(latest.id)) return [];
    }
    const u = key ? (state.spiritUpdates || {})[key] : null;
    if (isAuthoritativeUpdate(u) && !(u.manual_import && u.soul_manual === false)) {
      const ut = clean(u.tags);
      if (ut.length) return ut;
    }
    const base = key && DATA.soul_tags ? DATA.soul_tags[key] : null;
    if (Array.isArray(base) && base.length) return clean(base);
    if (n) { const nt = clean(n.tags); if (nt.length) return nt; }
    if (latest && Array.isArray(latest.tags)) return clean(latest.tags);
    return [];
  }
  /* 官方魂印事实表（tools/build_soul_official.mjs 生成，按魂印 id 索引，覆盖全部版本）：
     每个魂印 id 对应 { d: 官方 desc（含原始 boss 括注）, p: pve_effective(0/1), x: { 专属词: 内联释义 } }。 */
  function soulOfficialOf(id) {
    if (id == null) return null;
    const key = String(id);
    const stat = ((typeof window !== "undefined" && window.SEER_SOUL_OFFICIAL) || {})[key] || null;
    const dyn = KNOWLEDGE.soul_official[key] || null;
    if (!stat && !dyn) return null;
    const row = Object.assign({}, stat || {}, dyn || {});
    if (!row.x && stat && stat.x) row.x = stat.x;
    return {
      id: Number(id),
      desc: String(row.d || row.desc || ""),
      pve_effective: row.p != null ? !!Number(row.p) : !!row.pve_effective,
      defs: (row.x && typeof row.x === "object") ? row.x : ((row.defs && typeof row.defs === "object") ? row.defs : {}),
    };
  }
  function petSoulIdsOf(id) {
    const key = String(id == null ? "" : id);
    if (!key) return [];
    const out = [];
    const add = arr => {
      if (!Array.isArray(arr)) return;
      arr.forEach(v => { const n = Number(v); if (Number.isFinite(n) && !out.includes(n)) out.push(n); });
    };
    add(KNOWLEDGE.pet_souls[key]);
    add(((typeof window !== "undefined" && window.SEER_PET_SOULS) || {})[key]);
    return out.sort((a, b) => b - a);
  }
  function manualSoulVersions(n) {
    const key = String(n.id != null ? n.id : n.k);
    const u = (state.spiritUpdates || {})[key];
    // 手动导入的精灵资料优先：导入自带 soulmarks / soul_mark 时，不再让官方旧魂印或 wiki 覆盖；
    // soul_manual === false 表示这次导入只改了其他资料、魂印仍是官方数据。
    if (!u || !u.manual_import || u.soul_manual === false) return null;
    const marks = Array.isArray(u.soulmarks) ? u.soulmarks : [];
    const markText = String(u.soul_mark || "").trim();
    if (!marks.length && !markText) return null;
    const list = [];
    marks.forEach(v => { if (v && typeof v === "object") list.push(Object.assign({}, v, { manual_import: true })); });
    if (!list.length && markText) {
      const text = String(u.soul_mark);
      list.push({ id: "manual", text, desc: text, formatted: text, manual_import: true });
    }
    if (!list.length) return null;
    list.forEach(v => {
      const icon = (((typeof window !== "undefined" && window.SEER_SOUL_ICONS) || {}).icons || {})[String(v.id)];
      if (!icon) return;
      if (!v.soul_icon) v.soul_icon = icon.icon || "";
      if (!v.soul_icon_url) v.soul_icon_url = icon.url || "";
    });
    return list.sort((a, b) => num(b.id) - num(a.id));
  }
  /* 统一魂印版本合并优先级：用户手改魂印（manualSoulVersions，上面已处理） >
     权威更新记录自带魂印 > 静态 MEDIA.soul > 全量库 soulmarks > 官方魂印事实表 pet_souls。
     所有来源按 id 去重取先出现的版本，不再按 is_new/schema 分两套拼接逻辑。 */
  function soulVersions(n) {
    if (!n) return [];
    const manual = manualSoulVersions(n);
    if (manual) return manual;
    const m = mediaOf(n);
    const pid = n.id != null ? n.id : n.k;
    const it = libraryIndex().get(String(pid));
    const u = (state.spiritUpdates || {})[String(pid)];
    const byId = new Map();
    const put = v => {
      if (v && typeof v === "object" && v.id != null && v.id !== "") {
        const k = String(v.id);
        if (!byId.has(k)) byId.set(k, Object.assign({}, v));
      }
    };
    if (isAuthoritativeUpdate(u) && u.soul_manual !== false && Array.isArray(u.soulmarks)) u.soulmarks.forEach(put);
    else if (!it && isDisplayableUpdate(u) && !(u.manual_import && u.soul_manual === false) && Array.isArray(u.soulmarks)) u.soulmarks.forEach(put);
    (m.soul || []).forEach(put);
    if (it && Array.isArray(it.soulmarks)) it.soulmarks.forEach(put);
    petSoulIdsOf(pid).forEach(id => {
      if (byId.has(String(id))) return;
      const of = soulOfficialOf(id);
      if (of) byId.set(String(id), { id: of.id, text: of.desc, desc: of.desc });
    });
    const list = Array.from(byId.values());
    list.forEach(v => {
      const of = soulOfficialOf(v.id);
      if (of) {
        if (!v.desc) v.desc = of.desc;
        v.official_desc = of.desc;
        if (typeof v.pve_effective !== "boolean") v.pve_effective = of.pve_effective;
        if (of.defs && Object.keys(of.defs).length) v.soul_defs = of.defs;
        else delete v.soul_defs;
      }
      const icon = (((typeof window !== "undefined" && window.SEER_SOUL_ICONS) || {}).icons || {})[String(v.id)];
      if (!icon) return;
      if (!v.soul_icon) v.soul_icon = icon.icon || "";
      if (!v.soul_icon_url) v.soul_icon_url = icon.url || "";
    });
    return list.sort((a, b) => num(b.id) - num(a.id));
  }
  function raceOf(n) {
    if (!n) return null;
    const key = String(n.id != null ? n.id : n.k);
    const u = (state.spiritUpdates || {})[key];
    if (isAuthoritativeUpdate(u) && validUpdateField("race", u.race)) return u.race;
    if (validUpdateField("race", n.race)) return n.race;
    const r = RACE[key];
    return Array.isArray(r) ? r : null;
  }
  function skillsOf(n) {
    if (!n) return [];
    const key = String(n.id != null ? n.id : n.k);
    const u = (state.spiritUpdates || {})[key];
    if (isAuthoritativeUpdate(u) && isSkillRowList(u.skills)) return u.skills;
    const m = mediaOf(n);
    if (isSkillRowList(n.skills)) return n.skills;
    if (isSkillRowList(m.skills)) return m.skills;
    const it = libraryIndex().get(key);
    return isSkillRowList(it && it.skills) ? it.skills : [];
  }
  function keySkillsOf(n) {
    const kv = (eff(n.k) || n).key_skills;
    return Array.isArray(kv) ? kv.map(String) : [];
  }
  function orderedSkills(n) {
    const key = new Set(keySkillsOf(n));
    const rank = s => (key.has(String(s.n)) ? 0 : (num(s.f) ? 1 : num(s.a) ? 2 : num(s.sp) ? 3 : 4));
    return skillsOf(n).slice().sort((a, b) => {
      const r = rank(a) - rank(b);
      if (r) return r;
      return num(b.lv) - num(a.lv);
    });
  }
  /* 第五技能可能有多版本（魂印强化/神谕会多给一版），单独出「第五技能」卡并带 < 1/2 > 切换。 */
  function fifthsOf(n) {
    return skillsOf(n).filter(s => num(s.f));
  }
  /* 技能的命中率 / 暴击率：数据里有就照实显示；没有就按游戏规则标注。
     属性技能（威力 0）不参与暴击，直接不显示该项；攻击技能默认 1/16，
     效果里写明「必定暴击」「暴击率提升 N%」的照文本标，不再一律写 1/16。 */
  /* 20. 命中率：优先查 skill_hit.js（SeerAPI 的每技能准确率 / 必中），查不到再退回技能对象自带字段与效果文本。 */
  function skillHit(sk) {
    if (!sk) return "";
    const tbl = (typeof window !== "undefined" && window.SEER_SKILL_HIT) || {};
    const id = sk.id != null ? String(sk.id) : "";
    if (id && tbl[id] != null) return Number(tbl[id]) < 0 ? "必中" : tbl[id] + "%";
    if (sk.mh || /必中|必定命中/.test(String(sk.e || ""))) return "必中";
    const acc = Number(sk.acc);
    if (Number.isFinite(acc) && acc > 0) return acc + "%";
    return "—";
  }
  function isAttrSkillOf(sk) {
    if (!sk) return false;
    if (/属性/.test(String(sk.cat || ""))) return true;
    const p = Number(sk.p);
    return Number.isFinite(p) && p === 0;
  }
  /* 暴击率按 16 分之 n 的分数写法显示：6.25→1/16、12.5→1/8、37.5→3/8。 */
  function critFrac(v) {
    const n = Math.round(Number(v) / 6.25);
    if (!Number.isFinite(n) || n <= 0) return "";
    if (n >= 16) return "必定";
    const gcd = (a, b) => (b ? gcd(b, a % b) : a);
    const d = gcd(n, 16) || 1;
    return (n / d) + "/" + (16 / d);
  }
  /* seerapi 的真实基础暴击率（assets/data/skill_crit.js），没有就返回 null。 */
  function skillCritRate(sk) {
    const tbl = window.SEER_SKILL_CRIT || {};
    const id = sk && sk.id != null ? String(sk.id) : "";
    if (!id || tbl[id] == null) return null;
    return Number(tbl[id]);
  }
  function skillCrit(sk) {
    if (!sk) return "";
    if (isAttrSkillOf(sk)) return "";
    const e = String(sk.e || "");
    if (/必定暴击/.test(e)) return "必定";
    const real = skillCritRate(sk);
    if (real != null) return critFrac(real);
    const c = Number(sk.crit);
    if (Number.isFinite(c) && c > 0) return critFrac(c);
    const up = e.match(/暴击率(?:提升|增加)(\d+)%/);
    if (up) return "1/16+" + up[1] + "%";
    return "1/16";
  }
  function skillCatLabel(sk) {
    const cat = String((sk && sk.cat) || "");
    if (/物理/.test(cat)) return "物理攻击";
    if (/特殊/.test(cat)) return "特殊攻击";
    if (/属性/.test(cat)) return "属性技能";
    return "";
  }
  function skillMeta(sk) {
    if (!sk) return [];
    const rows = [];
    if (sk.p != null) rows.push({ k: "威力", v: String(sk.p) });
    if (sk.pp != null) rows.push({ k: "PP", v: String(sk.pp) });
    if (sk.pr) rows.push({ k: "先制", v: (Number(sk.pr) > 0 ? "+" : "") + sk.pr });
    rows.push({ k: "命中率", v: skillHit(sk) });
    const crit = skillCrit(sk);
    if (crit) rows.push({ k: "暴击率", v: crit });
    return rows;
  }
  function normClasses(list) {
    if (!Array.isArray(list)) return [];
    const out = [];
    list.forEach(v => {
      const s = String(v == null ? "" : v).trim();
      if (!s || !ROLE_CLASS_SET.has(s) || out.includes(s)) return;
      out.push(s);
    });
    return out;
  }
  function roleTagsOf(n) {
    const out = [];
    const idx = new Map(ROLE_CLASSES.map((v, i) => [v, i]));
    const cls = (n.classes || []).slice().sort((a, b) => {
      const ia = idx.has(a) ? idx.get(a) : 99, ib = idx.has(b) ? idx.get(b) : 99;
      return ia - ib;
    });
    cls.forEach(v => out.push({ v, kind: "cls" }));
    (n.roles || []).forEach(v => { if (!cls.includes(v)) out.push({ v, kind: "own" }); });
    return out;
  }
  function peakOf(id) { return (PEAK.pets || {})[String(id)] || null; }
  function systemsOf(id) {
    const key = String(id);
    return SYSTEMS.filter(s => ["core", "support", "counter"].some(g =>
      Array.isArray(s[g]) && s[g].map(String).includes(key)));
  }
  function systemByKey(key) {
    return SYSTEMS.find(s => String(s.key) === String(key)) || null;
  }
  function edgeNote(s, a, b) {
    const meta = (s.edge_meta || {})[`${a}-${b}`] || (s.edge_meta || {})[`${b}-${a}`];
    return meta && meta.note ? meta.note : "";
  }
  function pickMembers(kind, owner) {
    const store = kind === "role" ? state.roleAdds : state.counterAdds;
    const rows = (store[String(owner)] || []).filter(r => r && !r.hidden && r.id != null);
    const ids = rows.map(r => String(r.id));
    // 相似定位是双向显示：别人把我加进去，我这边也出现他
    if (kind === "role") {
      Object.keys(store).forEach(other => {
        if (String(other) === String(owner)) return;
        (store[other] || []).forEach(r => {
          if (String(r.id) === String(owner) && !r.hidden &&
            !(store[String(owner)] || []).some(x => String(x.id) === String(other) && x.hidden)) {
            if (!ids.includes(String(other))) ids.push(String(other));
          }
        });
      });
    }
    return ids.filter(id => id !== String(owner)).map(id => {
      const row = rows.find(r => String(r.id) === id) || {};
      return { id, note: row.note || "", node: eff(id) };
    }).filter(x => x.node);
  }

  /* ---------------- 名词 ---------------- */
  const escRe = s => String(s).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const TERM_PHRASE_RE = /^(该|此|若|当|每|所有|无法|可以)|^\d+[层枚]|(效果|状态|技能|能力|伤害|体力|精灵|属性)$/;
  const TERM_BAD_DIRECT_RE = (SD && SD.GENERIC_TERM_NAME_RE) || /^(该|此)/;
  function termList() { return TERMS; }
  const termModeCache = {};
  const termRegexCache = {};
  const ownedTermCache = {};
  const termOwnerCache = {};
  const officialOwnerCache = {};
  function invalidateTermCaches() {
    Object.keys(termModeCache).forEach(k => { delete termModeCache[k]; });
    Object.keys(termRegexCache).forEach(k => { delete termRegexCache[k]; });
    Object.keys(ownedTermCache).forEach(k => { delete ownedTermCache[k]; });
    Object.keys(termOwnerCache).forEach(k => { delete termOwnerCache[k]; });
    Object.keys(officialOwnerCache).forEach(k => { delete officialOwnerCache[k]; });
  }
  function spiritIdOf(node) {
    if (node == null) return "";
    const raw = (typeof node === "object") ? (node.id != null ? node.id : node.k) : node;
    const id = String(raw == null ? "" : raw).trim();
    return id && id !== "undefined" && id !== "null" ? id : "";
  }
  /* 静态归属表与运行时知识层的 term_owners 合并成同一份列表，两个归属源共用一套缓存策略。 */
  function mergedOwnerList(globalKey, cache, name) {
    if (Object.prototype.hasOwnProperty.call(cache, name)) return cache[name];
    const stat = ((typeof window !== "undefined" && window[globalKey]) || {})[name];
    const dyn = KNOWLEDGE.term_owners[name];
    let list = Array.isArray(stat) ? stat.map(String) : null;
    if (Array.isArray(dyn)) {
      if (!list) list = [];
      dyn.forEach(id => { const s = String(id); if (!list.includes(s)) list.push(s); });
    }
    cache[name] = list;
    return list;
  }
  function termOwnerList(name) {
    return mergedOwnerList("SEER_TERM_OWNERS", termOwnerCache, name);
  }
  /* 官方术语表 kind=1 的精灵归属（静态基线 + 更新精灵写入运行时知识层的归属）。 */
  function officialTermOwnerList(name) {
    return mergedOwnerList("SEER_TERM_OWNERS_OFFICIAL", officialOwnerCache, name);
  }
  /* 精灵专属名词（ex）列表 = 官方术语表归属给该精灵的全部词条 + 当前魂印内联定义词；
     官方归属词无论是否在魂印原文出现都会列出。文本反推只用来补齐官方术语表缺失/
     归属有误但确实出现在当前正文里的词，不再决定“有哪些专属名词”。 */
  function ownedExTermsOf(node) {
    const id = spiritIdOf(node);
    if (!id) return [];
    if (ownedTermCache[id]) return ownedTermCache[id];
    const out = [];
    termsOfMode("ex").forEach(name => {
      const owners = officialTermOwnerList(name);
      if (Array.isArray(owners) && owners.includes(id)) out.push(name);
    });
    ownedTermCache[id] = out;
    return out;
  }
  /* 运行时知识层写入：只增补/更新官方拉到的词条与魂印事实，写进 KNOWLEDGE 后由 saveSpiritUpdates 一起落盘。 */
  function registerRuntimeKnowledge(patch) {
    const r = SD.knowledgeApply(KNOWLEDGE, patch, DATA.attr_types);
    if (r.termChanged) {
      Object.keys(KNOWLEDGE.terms).forEach(name => {
        // 官方 kind=1 混入的通用句不是专属词，运行时知识层也不再把它提升进 ex 词典
        if (TERM_BAD_DIRECT_RE.test(name)) return;
        const desc = KNOWLEDGE.terms[name];
        const row = TERMS[name];
        if (!row || row[0] !== desc || (row[2] || "ex") !== "ex" || row[1] !== "g") TERMS[name] = [desc, "g", "ex"];
      });
    }
    if (r.termChanged || r.factsChanged) invalidateTermCaches();
    if (r.attrChanged) {
      const at = (patch && patch.attr_types && typeof patch.attr_types === 'object') ? patch.attr_types : {};
      Object.keys(at).forEach(rawName => {
        const name = String(rawName || '').replace(/\s+/g, '');
        const id = Number(KNOWLEDGE.attr_types[name]);
        if (name && Number.isFinite(id) && id > 0) TYPE_NAME_CACHE.set(id, name);
      });
      attrTableRev++;
      if (window.M && typeof window.M.syncAttrLists === 'function') window.M.syncAttrLists();
    }
    return r.termChanged || r.attrChanged || r.factsChanged;
  }
  function knowledgeDoc() {
    return SD.knowledgeToDoc(KNOWLEDGE);
  }

  function knowledgeElementTypes() { return KNOWLEDGE.element_types.slice(); }
  function knowledgeAttrRev() { return attrTableRev; }
  function attrIconLocalPath(id) { return KNOWLEDGE.attr_icons[String(id)] || ""; }
  function termsOfMode(mode) {
    if (termModeCache[mode]) return termModeCache[mode];
    const out = Object.keys(TERMS).filter(k => ((TERMS[k] || [])[2] || "ex") === mode)
      .sort((a, b) => b.length - a.length);
    termModeCache[mode] = out;
    return out;
  }
  /* 单字专属名词（珀萝「谋死链」的 起/承/转/合）会撞上「回合」「转化」「转移」等常用词，
     只在这些字真正作阶段名出现的上下文里才算命中；与 build_soul_official.mjs、PC 模板同规则。 */
  const SINGLE_TERM_GUARD = {
    "起": /^(?:$|[/、，,；;。.|\s]|推)/,
    "承": /^(?:$|[/、，,；;。.|\s]|推)/,
    "转": /^(?:$|[/、，,；;。.|\s]|推|中)/,
    "合": /^(?:$|[/、，,；;。.|\s]|推|每)/,
    "刻": /^(?!印|度|字)/,
    "辛": /^(?!之|克斯|苦|辣)/,
  };
  const SINGLE_TERM_PREV = {
    "起": /[得的有/、，,；;。.\s|至]/,
    "承": /[/、，,；;。.\s|至得的]/,
    "转": /[/、，,；;。.\s|至]/,
    "合": /[/、，,；;。.\s|至]/,
    "刻": /[加予\n\r（(]/,
    "辛": /[唤若，“]/,
  };
  function singleTermOk(name, text, idx) {
    const next = SINGLE_TERM_GUARD[name];
    if (!next) return true;
    const src = String(text || "");
    if (!next.test(src.slice(idx + name.length))) return false;
    const prev = SINGLE_TERM_PREV[name];
    if (prev && (idx === 0 || !prev.test(src[idx - 1]))) return false;
    return true;
  }
  /* 「谋死A/B/C/D」这类省略前缀的连写：补齐同词族里确实存在的专属词。 */
  function slashSeriesNames(text, end, name, table) {
    if (!/[A-Za-z]$/.test(name)) return [];
    const src = String(text || ""), prefix = name.slice(0, -1), out = [];
    let i = end;
    while (src[i] === "/" && /[A-Za-z]/.test(src[i + 1] || "")) {
      const cand = prefix + src[i + 1];
      const row = table && table[cand];
      if (row && (row[2] || "ex") === "ex") out.push(cand);
      i += 2;
    }
    return out;
  }
  function termModeRegex(mode) {
    if (termRegexCache[mode]) return termRegexCache[mode];
    const names = termsOfMode(mode);
    if (!names.length) return null;
    // 长词优先交替 + 负向断言：「希望之花」命中后不再重复命中其中的「希望」，「生命」不命中「生命力/生命值」。
    try {
      termRegexCache[mode] = new RegExp("(" + names.map(escRe).join("|") + ")(?![力值量数率度])", "g");
      return termRegexCache[mode];
    } catch (e) { return null; }
  }
  function termOwns(name, node) {
    if (!node) return !TERM_BAD_DIRECT_RE.test(name);
    const id = spiritIdOf(node);
    if (!id) return !TERM_BAD_DIRECT_RE.test(name);
    const list = termOwnerList(name);
    if (Array.isArray(list)) return list.includes(id);
    return !TERM_BAD_DIRECT_RE.test(name);
  }
  /* 名词命中：
     text 为当前魂印正文；opts 可选 { node: 精灵节点/ID, defs: 当前魂印内联释义表, extraText: 额外扫描文本（如技能效果） }。
     精灵专属（ex）且给定精灵时：直接取官方归属表里属于该精灵的词条 + 当前魂印内联定义词，
     这些词无论是否在魂印正文中原文出现都应列出，只按正文/技能中的出现位置排序；
     无精灵上下文（技能详情等）时按文本扫描。通用效果/时点档仍按文本扫描。 */
  function termHits(text, mode, opts) {
    const o = opts && typeof opts === "object" && ("node" in opts || "defs" in opts || "extraText" in opts || "names" in opts) ? opts : { node: opts };
    const m = mode || "ex";
    const rawText = String(text || "");
    const out = [], seen = new Set();
    const defs = o.defs || null;
    const node = o.node || null;
    const push = name => {
      if (!name || seen.has(name)) return;
      const row = TERMS[name];
      if (!row && !(defs && defs[name])) return;
      seen.add(name);
      out.push({ name, desc: (defs && defs[name]) || (row && row[0]) || "", src: (row && row[1]) || "s", cat: (row && row[2]) || "ex" });
    };
    const re = termModeRegex(m);
    const scan = src => {
      if (!src || !re) return;
      re.lastIndex = 0;
      let hit;
      while ((hit = re.exec(src)) !== null) {
        const name = hit[1] || hit[0];
        if (seen.has(name)) continue;
        if (!singleTermOk(name, src, hit.index)) continue;
        if (m === "ex") {
          if (TERM_BAD_DIRECT_RE.test(name)) continue;
          const isInline = !!(defs && defs[name]);
          if (!isInline && node && !termOwns(name, node)) continue;
          if (!isInline && !node && !termOwns(name)) continue;
        }
        push(name);
        if (m === "ex") {
          slashSeriesNames(src, re.lastIndex, name, TERMS).forEach(extra => {
            if (seen.has(extra) || TERM_BAD_DIRECT_RE.test(extra)) return;
            if (node && !termOwns(extra, node)) return;
            if (!node && !termOwns(extra)) return;
            push(extra);
          });
        }
      }
    };
    if (m === "ex" && node) {
      if (defs) Object.keys(defs).forEach(push);
      ownedExTermsOf(node).forEach(name => {
        if (TERM_BAD_DIRECT_RE.test(name)) return;
        push(name);
      });
      // 兜底：正文/技能里确实出现、且旧归属表认定属于该精灵的词（补官方术语表漏收或归属错误）
      scan(rawText);
      if (o.extraText) scan(String(o.extraText));
      const extra = o.extraText ? String(o.extraText) : "";
      const tail = rawText.length + extra.length + 1000;
      const posCache = new Map();
      const pos = name => {
        if (posCache.has(name)) return posCache.get(name);
        let i = rawText.indexOf(name);
        if (i >= 0) { posCache.set(name, i); return i; }
        if (extra) {
          i = extra.indexOf(name);
          if (i >= 0) { const p = rawText.length + 1 + i; posCache.set(name, p); return p; }
        }
        posCache.set(name, tail);
        return tail;
      };
      out.sort((a, b) => pos(a.name) - pos(b.name) || a.name.localeCompare(b.name));
      return out;
    }
    if (m === "ex") {
      // 无精灵上下文的专属词扫描（技能说明等）：内联定义优先，再按正文命中。
      if (defs) Object.keys(defs).forEach(push);
      scan(rawText);
      if (o.extraText) scan(String(o.extraText));
      // 重新按在魂印正文中的出现位置排序（内联定义但正文未单独成词提及的排在最后）
      const pos = n => { const i = rawText.indexOf(n); return i >= 0 ? i : rawText.length + 1000; };
      out.sort((a, b) => pos(a.name) - pos(b.name));
      // 单字伞词家族补齐：命中「幕」时补释义里点名的同族词（白幕/红幕/蓝幕/黄幕）
      const exNames = termsOfMode("ex");
      const snapshot = out.map(x => x.name);
      const tryFamily = root => {
        const row = TERMS[root];
        if (!row || row[2] !== "ex") return;
        const desc = String(row[0] || "");
        exNames.forEach(t2 => {
          if (seen.has(t2) || t2.length <= root.length || !t2.endsWith(root)) return;
          if (!desc.includes(t2) || TERM_PHRASE_RE.test(t2)) return;
          push(t2);
        });
      };
      snapshot.forEach(name => {
        if (name.length === 1) tryFamily(name);
        else {
          const root = name.slice(-1);
          const rootRow = TERMS[root];
          if (rootRow && rootRow[2] === "ex" && String(rootRow[0] || "").includes(name)) tryFamily(root);
        }
      });
      // 单字机制词的释义里点名的专属词（珀萝「合」→「无人生还」）补进技能名词列表
      snapshot.forEach(name => {
        if (name.length !== 1) return;
        const desc = String((TERMS[name] || [])[0] || (defs && defs[name]) || "");
        if (!desc) return;
        termsOfMode("ex").forEach(t2 => {
          if (seen.has(t2) || t2.length <= 1 || !desc.includes(t2) || TERM_BAD_DIRECT_RE.test(t2)) return;
          push(t2);
        });
      });
    } else {
      scan(rawText);
    }
    return out;
  }
  function highlightTerms(text, mode, opts) {
    const m = mode || "ex";
    const t = String(text || "");
    const interactive = !Array.isArray(opts) && !!(opts && opts.interactive);
    let names = null;
    if (Array.isArray(opts)) names = opts.slice();
    else if (opts && Array.isArray(opts.names)) names = opts.names.slice();
    if (!names) {
      const re0 = termModeRegex(m);
      if (!re0) return esc(t);
      names = [];
      const seen = new Set();
      re0.lastIndex = 0;
      let h;
      while ((h = re0.exec(t)) !== null) {
        const nm = h[1] || h[0];
        if (!seen.has(nm)) { seen.add(nm); names.push(nm); }
      }
    }
    names = names.filter(Boolean).sort((a, b) => b.length - a.length);
    if (!names.length) return esc(t);
    const re = new RegExp("(" + names.map(escRe).join("|") + ")(?![力值量数率度])", "g");
    let out = "", last = 0, match;
    while ((match = re.exec(t))) {
      const nm = match[1] || match[0];
      if (!singleTermOk(nm, t, match.index)) continue;
      const mark = interactive
        ? `<mark class="${esc(m)}" role="button" tabindex="0" data-act="soul-term" data-term="${esc(nm)}" data-mode="${esc(m)}" aria-label="查看「${esc(nm)}」解释">${esc(match[0])}</mark>`
        : `<mark class="${esc(m)}">${esc(match[0])}</mark>`;
      out += esc(t.slice(last, match.index)) + mark;
      last = match.index + match[0].length;
      if (!match[0].length) re.lastIndex++;
    }
    return out + esc(t.slice(last));
  }

  /* ---------------- 固定目录服务 ---------------- */
  const Bridge = {
    host: BRIDGE_HOST,
    portFirst: BRIDGE_PORT_FIRST,
    portLast: BRIDGE_PORT_LAST,
    timer: null,
    async ping(force) {
      if (state.bridge && !force) return state.bridge;
      // 优先连接给当前页面供文件的本地服务（location.origin），避免 8765 上跑着另一个后端时
      // 页面静态资源来自 A 服务、状态数据却读写 B 服务目录；来源服务不可用时再扫回环端口兜底。
      const candidates = [];
      try {
        if (/^https?:$/.test(location.protocol) && location.origin && location.origin !== "null") {
          candidates.push(location.origin.replace(/\/+$/, ""));
        }
      } catch (e) { }
      for (let p = BRIDGE_PORT_FIRST; p <= BRIDGE_PORT_LAST; p++) {
        const base = "http://" + BRIDGE_HOST + ":" + p;
        if (candidates.indexOf(base) < 0) candidates.push(base);
      }
      const check = async (base) => {
        const ctrl = new AbortController();
        const t = setTimeout(() => ctrl.abort(), BRIDGE_PING_TIMEOUT_MS);
        try {
          const res = await fetch(base + "/api/ping", { cache: "no-store", signal: ctrl.signal });
          if (!res.ok) return null;
          const doc = await res.json();
          if (!doc || doc.ok !== true) return null;
          // 版本契约：返回了 version 字段且低于 3 视为旧桥，不采纳；字段缺省保持兼容，不误伤旧服务。
          if (doc.version != null && Number(doc.version) < 3) return null;
          return { base, doc };
        } catch (e) { return null; }
        finally { clearTimeout(t); }
      };
      let hit = await check(candidates[0]);
      if (!hit) {
        const rs = await Promise.all(candidates.slice(1).map(check));
        hit = rs.find(Boolean) || null;
      }
      const wasOffline = !state.bridge;
      if (hit) {
        state.bridge = hit.base;
        state.bridgeFeatures = Array.isArray(hit.doc.features) ? hit.doc.features.slice() : [];
        if (hit.doc.build_id) state.buildId = hit.doc.build_id;
        if (hit.doc.page_mtime) state.pageMtime = Number(hit.doc.page_mtime) || 0;
        state.online = true;
        // 从离线回到在线：补传之前离线/失败留下的 boss_flags 待发快照。
        if (wasOffline) bossFlagsFlush();
        return hit.base;
      }
      state.bridge = "";
      state.bridgeFeatures = [];
      state.online = false;
      return "";
    },
    async get(path) {
      if (!state.bridge) throw new Error("未连接本地服务");
      const res = await fetch(state.bridge + path, { cache: "no-store" });
      if (!res.ok) throw new Error("HTTP " + res.status);
      return res.json();
    },
    async post(path, body) {
      if (!state.bridge) throw new Error("未连接本地服务");
      // 已被服务端判为旧构建：后续写盘在前端直接拦截，不再发网络请求。
      if (state.bridgeStale) {
        const staleErr = new Error("页面是旧构建，请先刷新页面后再保存");
        staleErr.stale = true;
        throw staleErr;
      }
      const res = await fetch(state.bridge + path, {
        method: "POST", cache: "no-store",
        headers: { "Content-Type": "text/plain;charset=UTF-8" },
        body: JSON.stringify(body || {}),
      });
      let doc = {};
      try { doc = await res.json(); } catch (e) { }
      // 仅「旧构建」409 特判收口：置 stale 阻断后续写盘并提示刷新；其它 409（如仓库忙碌）保持原样。
      if (res.status === 409 && doc && /旧构建/.test(String(doc.error || ""))) {
        state.bridgeStale = true;
        toast("页面是旧构建，请先刷新页面后再保存", 3600);
        const staleErr = new Error(doc.error || "页面是旧构建，请先刷新页面后再保存");
        staleErr.stale = true;
        throw staleErr;
      }
      if (!res.ok || !doc || doc.ok !== true) throw new Error((doc && doc.error) || ("HTTP " + res.status));
      return doc;
    },
    // 写盘前现查一次 /api/ping：主站页面重建后 build_id 会变，
    // 手机端长时间挂着启动时那个旧号，保存就会被服务端判成「页面是旧构建」。
    async restamp() {
      if (!state.bridge) return;
      try {
        const doc = await (await fetch(state.bridge + "/api/ping", { cache: "no-store" })).json();
        if (doc && doc.ok !== false) {
          if (doc.build_id) state.buildId = doc.build_id;
          if (doc.page_mtime) state.pageMtime = Number(doc.page_mtime) || 0;
          if (Array.isArray(doc.features)) state.bridgeFeatures = doc.features.slice();
        }
      } catch (e) { }
    },
    async postState(name, obj) {
      const body = await bridgeStamp(obj);
      return this.post("/api/state/" + encodeURIComponent(name), body);
    },
    async loadAll() {
      if (!state.bridge) return;
      const applyEditRows = d => {
        state.persisted = {};
        (d.edits || []).forEach(item => {
          const k = String(item.key || item.id || "");
          if (!k) return;
          const vals = Object.assign({}, item);
          delete vals.key; delete vals.id;
          if (vals.classes) vals.classes = normClasses(vals.classes);
          state.persisted[k] = vals;
        });
      };
      // 新存储：/api/state/edits 聚合 edits/<字段>/<id>.json。
      // 只有接口不可用（旧服务）时才回退 view_edits.json，空快照是合法状态，不能当成失败。
      let loaded = false;
      try {
        applyEditRows(await this.get("/api/state/edits") || {});
        loaded = true;
      } catch (e) { /* 旧服务回退 */ }
      if (!loaded) {
        try {
          const d = await this.get("/api/state/" + encodeURIComponent("view_edits.json")) || {};
          applyEditRows(d);
          if (Array.isArray(d.role_presets)) state.rolePresets = d.role_presets.map(String).filter(Boolean);
        } catch (e) { /* 单文件缺失不阻断 */ }
      }
      const files = [
        ["view_deletions.json", d => {
          state.deletions = {};
          (d.deleted || d.ids || []).forEach(id => state.deletions[String(id)] = true);
        }],
        ["view_library_adds.json", d => {
          state.libraryAdds = (d.ids || []).map(String);
        }],
        ["view_role_adds.json", d => {
          if (d && d.groups) { state.roleAdds = d.groups; state.roleDirty = false; }
        }],
        ["view_counter_adds.json", d => {
          if (d && d.groups) { state.counterAdds = d.groups; state.counterDirty = false; }
        }],
        ["warehouse.json", d => {
          applyWarehouseDoc(d);
        }],
        ["boss_flags.json", d => {
          // 文件存在且 flags 为对象（含空对象）：用服务端快照整体替换内存与 localStorage；
          // 空快照就是另一台设备/人工清空了全部标记，本机兜底也要随之清空。仅文件缺失/读取失败
          // （外层 catch 分支）才保留本机兜底值。
          if (d && d.flags && typeof d.flags === "object" && !Array.isArray(d.flags)) {
            state.bossFlags = d.flags;
            try { localStorage.setItem(BOSS_STORE_KEY, JSON.stringify(state.bossFlags)); } catch (e) { }
            if (window.M && typeof window.M.render === "function") window.M.render();
          }
        }],
      ];
      for (const [name, apply] of files) {
        try {
          const doc = await this.get("/api/state/" + encodeURIComponent(name));
          apply(doc || {});
        } catch (e) {
          // 仓库导入属于本机个人数据：服务端已无 warehouse.json 时，清掉浏览器里旧的缓存账号与仓库列表
          if (name === "warehouse.json" && /HTTP 404/.test(String((e && e.message) || e))) {
            applyWarehouseDoc(null);
            try { localStorage.removeItem(LS.warehouse); } catch (e2) { }
          }
        }
      }
      try {
        const rp = await this.get("/api/state/" + encodeURIComponent("role_presets.json"));
        if (rp && Array.isArray(rp.role_presets)) {
          state.rolePresets = rp.role_presets.map(String).filter(Boolean);
        }
      } catch (e) { /* 快捷词缺失时保留内置默认 */ }
    },
    buildPatch() {
      const keys = new Set([...Object.keys(state.persisted), ...Object.keys(state.edits)]);
      const edits = [...keys].map(k => {
        const base = state.persisted[k] || {};
        const local = state.edits[k] || {};
        const item = Object.assign({ key: k, id: Number(k) }, base, local);
        if (item.classes) item.classes = normClasses(item.classes);
        return item;
      });
      return {
        generated_at: new Date().toISOString(),
        edits,
        deletions: Object.keys(state.deletions).filter(k => state.deletions[k]).map(Number).filter(Number.isFinite),
        library_adds: [...new Set(state.libraryAdds.map(Number))].filter(Number.isFinite),
        role_adds: { groups: state.roleAdds },
        counter_adds: { groups: state.counterAdds },
        role_presets: state.rolePresets.slice(),
      };
    },
    async save() {
      if (!state.online) throw new Error("未连接本地服务");
      if (state.busySaving) {
        // 正在保存时不丢后续改动：等当前保存结束，再按最新状态补存一次。
        if (!state.savingQueue) {
          const prev = state.saving || Promise.resolve();
          state.savingQueue = prev.catch(() => { }).then(() => {
            state.savingQueue = null;
            return this.save();
          });
        }
        return state.savingQueue;
      }
      state.busySaving = true;
      state.saving = (async () => {
        // 先记下本次要提交的脏标记并清零；保存途中用户再改会重新置 true，由排队保存补救，
        // 避免旧的保存结束时把新改动误标成已保存而丢数据。
        const sentRoleDirty = state.roleDirty === true;
        const sentCounterDirty = state.counterDirty === true;
        if (sentRoleDirty) state.roleDirty = false;
        if (sentCounterDirty) state.counterDirty = false;
        try {
          const patch = this.buildPatch();
          // 记录本次提交时各精灵的本机未保存层，落盘成功后只清理未被再次改动的项，
          // 避免保存途中用户继续点选/编辑时把较新的改动一起删掉。
          const sentLocal = {};
          Object.keys(state.edits).forEach(k => {
            try { sentLocal[k] = JSON.stringify(state.edits[k]); } catch (e) { }
          });
          // 新存储：edits 按字段分目录落盘；不声明 replace，局部保存不会删掉别的字段文件。
          await this.postState("edits",
            { generated_at: patch.generated_at, edits: patch.edits, replace: false });
          await this.postState("role_presets.json",
            { generated_at: patch.generated_at, role_presets: patch.role_presets });
          await this.postState("view_deletions.json",
            { generated_at: patch.generated_at, deleted: patch.deletions });
          await this.postState("view_library_adds.json",
            { generated_at: patch.generated_at, ids: patch.library_adds });
          if (sentRoleDirty) {
            await this.postState("view_role_adds.json",
              { generated_at: patch.generated_at, groups: patch.role_adds.groups });
          }
          if (sentCounterDirty) {
            await this.postState("view_counter_adds.json",
              { generated_at: patch.generated_at, groups: patch.counter_adds.groups });
          }
          // 落盘成功后并入 persisted，避免同一份改动反复叠加；保存期间又被改过的项保留在 edits 等下一轮。
          patch.edits.forEach(item => {
            const k = String(item.key);
            const vals = Object.assign({}, item);
            delete vals.key; delete vals.id;
            state.persisted[k] = vals;
            if (!state.edits[k]) return;
            let cur = "";
            try { cur = JSON.stringify(state.edits[k]); } catch (e) { }
            if (cur === sentLocal[k]) delete state.edits[k];
          });
          return true;
        } catch (e) {
          if (sentRoleDirty) state.roleDirty = true;
          if (sentCounterDirty) state.counterDirty = true;
          throw e;
        } finally {
          state.busySaving = false;
        }
      })();
      return state.saving;
    },
  };

  /* 写盘前统一附加旧构建守卫 stamp（契约 1 单一来源）：
     - 未连接桥（非服务模式 / 离线）：原样返回入参（不附 stamp，也不克隆），保持原有行为；
     - 已连桥：先现查一次 /api/ping 刷新 buildId/pageMtime（restamp 失败保留缓存值，不抛），
       返回浅拷贝并附 `__build_id`、`__page_mtime` 两个顶层字段。
     所有写入口（postState / saveSystem / ghsync 的 system/lineup/index）都复用本 helper。 */
  async function bridgeStamp(obj) {
    if (!state.bridge) return obj;
    try { await Bridge.restamp(); } catch (e) { }
    return Object.assign({}, obj || {}, {
      __build_id: state.buildId,
      __page_mtime: state.pageMtime,
    });
  }
  Bridge.bridgeStamp = bridgeStamp;

  /* 能力位判断单一来源：桥声明的 features 数组是否含指定名称。 */
  function hasBridgeFeature(name) {
    return Array.isArray(state.bridgeFeatures) && state.bridgeFeatures.indexOf(name) >= 0;
  }

  /* ---------------- 体系文件：读取 / 覆盖 / 保存 ----------------
     体系是「一个体系一个文件」，文件名由 key 转义而来；保存内容必须保持主站
     seer-system/1 结构（$schema / exported_at / members + 现有字段），不能塞
     任何手机端专用字段，也不能把体系改动混进 edits/ 下的精灵字段文件。 */
  const SYS_SCHEMA = "seer-system/1";
  const sysFileName = key => String(key || "体系").replace(/[\\/:*?"<>|\r\n]+/g, "_").trim() || "体系";

  function systemPayload(item) {
    const oldMembers = Array.isArray(item.members) ? item.members : [];
    const members = [].concat(item.core || [], item.support || [], item.counter || [])
      .map(id => {
        const n = eff(id) || libraryNode(id);
        const old = oldMembers.find(m => m && String(m.id) === String(id)) || {};
        const numId = Number(id);
        return {
          id: Number.isFinite(numId) ? numId : id,
          name: (n && n.name) || old.name || "",
        };
      });
    return Object.assign({
      $schema: SYS_SCHEMA,
      exported_at: new Date().toISOString().slice(0, 19),
      members,
    }, item);
  }

  function normalizeSystemFile(obj) {
    if (!obj || typeof obj !== "object") return null;
    const raw = (obj.system && typeof obj.system === "object") ? obj.system : obj;
    if (!raw || typeof raw !== "object" || !raw.key) return null;
    const out = Object.assign({}, raw);
    // 这三个只是导出信封，页面内部按主站 DATA.systems 的形状使用。
    delete out.$schema;
    delete out.exported_at;
    delete out.members;
    return out;
  }

  async function loadSystemFiles(force) {
    if (!state.bridge) return [];
    if (state.systemFilesLoaded && !force) return Object.keys(state.systemFiles);
    if (force) {
      state.systemFiles = {};
      state.systemFilesLoaded = false;
    }
    let list;
    try {
      list = await Bridge.get("/api/systems");
    } catch (e) {
      return [];
    }
    const items = (list && Array.isArray(list.items) ? list.items : [])
      .filter(it => it && it.name);
    const rows = await Promise.all(items.map(async it => {
      try {
        const doc = await Bridge.get("/api/system-file/" + encodeURIComponent(it.name));
        const sys = normalizeSystemFile(JSON.parse(doc.text));
        return sys ? { file: it.name, sys } : null;
      } catch (e) {
        return null;
      }
    }));
    let loaded = 0;
    rows.forEach(row => {
      if (!row) return;
      const key = String(row.sys.key);
      const at = SYSTEMS.findIndex(s => String(s.key) === key);
      if (at >= 0) SYSTEMS[at] = row.sys;
      else SYSTEMS.push(row.sys);
      state.systemFiles[key] = row.file;
      loaded++;
    });
    state.systemFilesLoaded = true;
    return loaded;
  }

  async function saveSystem(item) {
    if (!item || !item.key) throw new Error("体系缺少 key");
    if (!state.bridge) throw new Error("未连接本地服务");
    const payload = systemPayload(item);
    const file = sysFileName(item.key) + ".json";
    const stamped = await bridgeStamp(payload);
    await Bridge.post("/api/system/" + encodeURIComponent(file), stamped);
    const clean = Object.assign({}, item);
    delete clean.$schema;
    delete clean.exported_at;
    delete clean.members;
    const key = String(clean.key);
    const at = SYSTEMS.findIndex(s => String(s.key) === key);
    if (at >= 0) Object.assign(SYSTEMS[at], clean);
    else SYSTEMS.push(clean);
    state.systemFiles[key] = file;
    return { file, payload };
  }

  // 仓库同步把文件写进本机后，重新读回内存状态，防止后续保存用旧数据把刚同步的内容覆盖掉。
  async function reloadAfterExternalSync() {
    if (!state.bridge) return false;
    await Bridge.loadAll();
    await loadSystemFiles(true);
    if (window.M && typeof window.M.reloadLineups === "function") {
      await window.M.reloadLineups();
    }
    return true;
  }

  /* ---------------- 单文件导出（阵容 / 体系） ----------------
     导出内容就是 seerdata 下的原文件格式，浏览器走 Blob 下载，APK 走 SeerExport.saveFile。 */
  function jsonExportName(name, fallback) {
    let s = String(name == null ? "" : name).replace(/[\\/:*?"<>|\r\n\t]+/g, "_").replace(/\s+/g, " ").trim();
    s = s.replace(/\.json$/i, "") || fallback || "export";
    return s.slice(0, 60) + ".json";
  }
  function textBase64(text) {
    const s = String(text == null ? "" : text);
    let bytes;
    if (typeof TextEncoder !== "undefined") bytes = new TextEncoder().encode(s);
    else {
      const raw = unescape(encodeURIComponent(s));
      bytes = new Uint8Array(raw.length);
      for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
    }
    let bin = "";
    const chunk = 0x8000;
    for (let i = 0; i < bytes.length; i += chunk) {
      bin += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    }
    return btoa(bin);
  }
  function saveExportText(filename, text, mime) {
    const type = mime || "application/json";
    if (window.SeerExport && typeof window.SeerExport.saveFile === "function") {
      const ret = window.SeerExport.saveFile(filename, textBase64(text), type);
      let res = {};
      try { res = JSON.parse(String(ret || "{}")); } catch (e) { throw new Error("原生导出返回异常"); }
      if (!res.ok) throw new Error(res.error || "保存失败");
      return { native: true, filename, path: res.path || res.name || filename };
    }
    const blob = new Blob([text], { type: type + (type.indexOf("charset") >= 0 ? "" : ";charset=utf-8") });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.rel = "noopener";
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
    return { native: false, filename, path: "" };
  }
  function exportJsonFile(filename, obj) {
    return saveExportText(filename, JSON.stringify(obj, null, 2) + "\n", "application/json");
  }

  /* ---------------- 单文件导入（阵容 / 体系） ----------------
     浏览器走隐藏的 <input type="file">；APK 走 SeerImport.pickJsonFile()，
     原生选完文件后回调 window.__seerImportFile(name, text, err)。 */
  let importWaiter = null;
  window.__seerImportFile = function (name, text, err) {
    const w = importWaiter;
    importWaiter = null;
    if (!w) return;
    const em = String(err || "");
    if (em) { w.reject(new Error(em)); return; }
    if (!text) { w.resolve(null); return; }
    try {
      w.resolve({ name: String(name || ""), data: JSON.parse(String(text).replace(/^\uFEFF/, "")) });
    } catch (e) { w.reject(new Error("不是有效的 JSON 文件")); }
  };
  function pickJsonFile() {
    return new Promise((resolve, reject) => {
      if (window.SeerImport && typeof window.SeerImport.pickJsonFile === "function") {
        importWaiter = { resolve, reject };
        try { window.SeerImport.pickJsonFile(); }
        catch (e) { importWaiter = null; reject(new Error("无法打开文件选择器")); }
        return;
      }
      const input = document.createElement("input");
      input.type = "file";
      input.accept = ".json,application/json";
      input.style.display = "none";
      document.body.appendChild(input);
      let done = false;
      const finish = (fn, val) => {
        if (done) return;
        done = true;
        try { input.remove(); } catch (e) { }
        fn(val);
      };
      input.addEventListener("change", () => {
        const f = input.files && input.files[0];
        if (!f) { finish(resolve, null); return; }
        const reader = new FileReader();
        reader.onload = () => {
          try {
            const text = String(reader.result || "").replace(/^\uFEFF/, "");
            finish(resolve, { name: f.name || "", data: JSON.parse(text) });
          } catch (e) { finish(reject, new Error("不是有效的 JSON 文件")); }
        };
        reader.onerror = () => finish(reject, new Error("读取文件失败"));
        reader.readAsText(f, "utf-8");
      });
      input.addEventListener("cancel", () => finish(resolve, null));
      input.click();
    });
  }

  /* ---------------- UI：弹层 / toast ---------------- */
  let toastTimer = null;
  function toast(msg, ms) {
    const el = $("#toast");
    if (!el) return;
    const dur = ms || 2400;
    el.textContent = msg;
    el.style.setProperty("--toast-ms", dur + "ms");
    el.classList.remove("show");
    void el.offsetWidth;
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("show"), dur);
  }

  const sheet = { open: false, onClose: null, full: false, beforeClose: null, onBack: null, opt: null };
  /* 弹层可以叠一层：筛选页从「隐藏库添加 / 选精灵 / 添加相似定位」里打开时，
     关掉筛选页会回到原来的弹层，而不是把整层一起关掉。 */
  const sheetStack = [];
  function snapSheet() {
    const box = $("#sheet"), head = $("#sheetHead"), body = $("#sheetBody"), foot = $("#sheetFoot");
    return {
      head: head.innerHTML, body: body.innerHTML, foot: foot.innerHTML, footHidden: foot.hidden,
      full: box.classList.contains("full"), opt: sheet.opt || {},
    };
  }
  function applySnap(s) {
    const box = $("#sheet"), head = $("#sheetHead"), body = $("#sheetBody"), foot = $("#sheetFoot");
    head.innerHTML = s.head;
    body.innerHTML = s.body;
    body.scrollTop = 0;
    foot.innerHTML = s.foot;
    foot.hidden = s.footHidden;
    box.classList.toggle("full", !!s.full);
    const o = s.opt || {};
    sheet.open = true;
    sheet.opt = o;
    sheet.onClose = o.onClose || null;
    sheet.onBack = typeof o.onBack === "function" ? o.onBack : null;
    sheet.beforeClose = typeof o.beforeClose === "function" ? o.beforeClose : null;
    sheet.full = !!o.full;
    document.body.style.overflow = "hidden";
    if (o.onMount) o.onMount(body);
  }
  function openSheet(opt) {
    const mask = $("#mask"), box = $("#sheet"), head = $("#sheetHead"),
      body = $("#sheetBody"), foot = $("#sheetFoot");
    if (sheet.open) sheetStack.push(snapSheet());
    box.classList.toggle("full", !!opt.full);
    head.innerHTML = (opt.full ? "" : '<div class="grab" style="display:none"></div>') +
      (opt.titleHTML || `<h2>${esc(opt.title || "")}</h2>`) +
      (opt.head || "") +
      `<button class="x" type="button" data-act="sheet-close" aria-label="关闭">${ICONS.close}</button>`;
    body.innerHTML = opt.body || "";
    body.scrollTop = 0;
    if (opt.foot) { foot.innerHTML = opt.foot; foot.hidden = false; }
    else { foot.innerHTML = ""; foot.hidden = true; }
    mask.classList.add("open");
    box.classList.add("open");
    sheet.open = true;
    sheet.opt = opt;
    sheet.onClose = opt.onClose || null;
    sheet.onBack = typeof opt.onBack === "function" ? opt.onBack : null;
    sheet.beforeClose = typeof opt.beforeClose === "function" ? opt.beforeClose : null;
    sheet.full = !!opt.full;
    document.body.style.overflow = "hidden";
    if (opt.onMount) opt.onMount(body);
    return body;
  }
  function closeSheet(force) {
    const mask = $("#mask"), box = $("#sheet");
    if (!sheet.open) return;
    if (!force && sheet.beforeClose && sheet.beforeClose() === false) return;
    const cb = sheet.onClose;
    sheet.onClose = null;
    sheet.beforeClose = null;
    sheet.onBack = null;
    sheet.opt = null;
    if (cb) { try { cb(); } catch (e) { } }
    const prev = sheetStack.pop();
    if (prev) { applySnap(prev); return; }
    mask.classList.remove("open");
    box.classList.remove("open");
    box.classList.remove("full");
    sheet.open = false;
    // 关掉弹层时输入框往往还是焦点，主动失焦让软键盘收起。
    const focused = document.activeElement;
    if (focused && box.contains(focused) && typeof focused.blur === "function") focused.blur();
    document.body.style.overflow = "";
  }
  function isSheetOpen() { return sheet.open; }

  /* 页面内的全屏覆盖层（大图、更新提示等）也走返回栈：
     硬件返回先关覆盖层，避免它盖着页面却把底下的上一页退掉。 */
  const overlays = [];
  function pushOverlay(fn) {
    const entry = { fn };
    overlays.push(entry);
    return () => removeOverlay(entry);
  }
  function removeOverlay(entry) {
    const i = overlays.indexOf(entry);
    if (i >= 0) overlays.splice(i, 1);
  }
  function closeTopOverlay() {
    const entry = overlays.pop();
    if (!entry) return false;
    try { entry.fn(); } catch (e) { }
    return true;
  }
  /* 页面切换时清掉残留覆盖层，避免它们把返回键状态留在上一页。 */
  function clearOverlays() {
    while (overlays.length) {
      const entry = overlays.pop();
      try { entry.fn(); } catch (e) { }
    }
  }
  /* 14. 不用原生 confirm：WebView 会在弹窗上打“网址为 127.0.0.1:… 的页面”。
     这里用一个页面内的确认卡片，层级高于弹层，不打断当前编辑。 */
  function askConfirm(title, text, okText) {
    return new Promise(resolve => {
      const box = document.createElement("div");
      box.className = "askbox";
      box.innerHTML = `<div class="askcard" role="dialog" aria-modal="true">
        <h3>${esc(title || "确认")}</h3><p>${esc(text || "")}</p>
        <div class="askbtns">
          <button class="btn ghost" type="button" data-ask="no">取消</button>
          <button class="btn primary" type="button" data-ask="yes">${esc(okText || "确定")}</button>
        </div></div>`;
      let settled = false, off = null;
      const done = v => {
        if (settled) return;
        settled = true;
        if (off) { const fn = off; off = null; fn(); }
        try { box.remove(); } catch (e) { }
        resolve(v);
      };
      // 确认卡片也进硬件返回栈：按返回等于取消，不会卡在编辑弹层上。
      off = pushOverlay(() => done(false));
      box.addEventListener("click", e => {
        if (e.target === box) return done(false);
        const b = e.target.closest("[data-ask]");
        if (b) done(b.dataset.ask === "yes");
      });
      document.body.appendChild(box);
    });
  }
  function confirmBox(title, text, okText) {
    return new Promise(resolve => {
      openSheet({
        title: title || "确认",
        body: `<div style="font-size:13.5px;line-height:1.8;color:var(--text-2);padding:4px 0 12px">${esc(text || "")}</div>`,
        foot: `<button class="btn block ghost" type="button" data-act="confirm-no">取消</button>
               <button class="btn block danger" type="button" data-act="confirm-yes">${esc(okText || "确定")}</button>`,
        onClose: () => resolve(false),
        onMount() {
          $("#sheetFoot [data-act=confirm-yes]").onclick = () => { resolve(true); closeSheet(); };
          $("#sheetFoot [data-act=confirm-no]").onclick = () => { resolve(false); closeSheet(); };
        },
      });
    });
  }

  /* ---------------- 路由 ---------------- */
  const routes = [];
  const leaveHooks = [];
  let currentPath = "/list";
  function route(re, fn) { routes.push({ re, fn }); }
  function onLeave(fn) { if (typeof fn === "function") leaveHooks.push(fn); }
  function parseHash() {
    const raw = (location.hash || "").replace(/^#/, "");
    try { return decodeURIComponent(raw) || "/list"; } catch (e) { return raw || "/list"; }
  }
  function navigate(path, opt) {
    const target = "#" + path;
    if (location.hash === target) { render(); return; }
    try {
      if (opt && opt.replace) history.replaceState({ app: 1 }, "", target);
      else history.pushState({ app: 1 }, "", target);
      render();
    } catch (e) {
      location.hash = path;
    }
  }
  /* 8. 返回 = 回到上一级菜单，而不是历史栈里的上一张卡片。
     /spirit/x → 图鉴；/system/x → 体系列表（从精灵详情进来的，回那只精灵详情）；/lineup/x → 阵容列表。 */
  const sysFromSpirit = {};
  function parentPath(path) {
    const p = String(path || "");
    if (p.startsWith("/spirit/")) return "/list";
    if (p.startsWith("/system/")) return sysFromSpirit[p] || "/systems";
    if (p.startsWith("/lineup/")) return "/lineups";
    return "";
  }
  function closeLayer() {
    if (closeTopOverlay()) return true;
    if (sheet.open) {
      if (sheet.onBack) { try { if (sheet.onBack()) return true; } catch (e) { } }
      closeSheet();
      return true;
    }
    return false;
  }
  function back(fallback) {
    if (closeLayer()) return true;
    const cur = parseHash();
    const parent = parentPath(cur);
    if (parent && parent !== cur) { navigate(parent, { replace: true }); return true; }
    if (fallback) { navigate(fallback, { replace: true }); return true; }
    return false;
  }
  function setBar(opt) {
    const bar = $("#appbar"), ttl = $("#barTitle"), acts = $("#barActions"), app = $("#app");
    const bare = !!opt.bare;
    app.classList.toggle("nobar", bare);
    bar.classList.toggle("hidden", bare);
    bar.classList.toggle("scrolled", !!opt.scrolled);
    if (bare) { ttl.innerHTML = ""; acts.innerHTML = ""; return; }
    if (opt.nav) {
      const nav = opt.nav || {};
      ttl.innerHTML = `<div class="barnav">
        <button class="backbtn navbtn" type="button" data-act="${esc(nav.prev || "")}" aria-label="上一个阵容"${nav.prevDisabled ? " disabled" : ""}>${ICONS.back}</button>
        <h2>${esc(opt.title || "")}</h2>
        <button class="backbtn navbtn next" type="button" data-act="${esc(nav.next || "")}" aria-label="下一个阵容"${nav.nextDisabled ? " disabled" : ""}>${ICONS.back}</button></div>`;
    } else if (opt.back) {
      // 副标题行 = 「序号 · 属性(图标)」+ 评级；ban/专家/点数 整块垂直居中，紧贴右侧编辑按钮。
      const subPart = opt.subHtml || (opt.sub ? esc(opt.sub) : "");
      const subLine = (subPart || opt.badges)
        ? `<div class="barsub">${subPart ? `<span class="sub" id="barSub">${subPart}</span>` : ""}${opt.badges || ""}</div>`
        : "";
      ttl.innerHTML = `<div class="barmain">
        <button class="backbtn" type="button" data-act="back" aria-label="返回">${ICONS.back}</button>
        <div class="bartext">
          <div class="bartitlerow"><h2>${esc(opt.title || "")}</h2></div>
          ${subLine}
        </div>
        ${opt.titleBadges ? `<div class="barpeaks">${opt.titleBadges}</div>` : ""}
      </div>`;
    } else {
      ttl.innerHTML = `<h1>${esc(opt.title || "")}</h1>${opt.sub ? `<div class="sub" id="barSub">${esc(opt.sub)}</div>` : ""}`;
    }
    acts.innerHTML = opt.actions || "";
  }
  function render() {
    const path = parseHash();
    const prev = currentPath;
    // 记录「这个体系页是从哪进来的」：从精灵详情点体系卡进来，返回时回那只精灵。
    if (prev && prev !== path && /^\/system\//.test(path)) {
      sysFromSpirit[path] = /^\/spirit\//.test(prev) ? prev : "";
    }
    if (prev !== path) state.scroll[prev] = window.scrollY;
    currentPath = path;
    const changed = prev !== path;
    const found = routes.find(r => r.re.test(path));
    const view = $("#view");
    if (!found) { navigate("/list", { replace: true }); return; }
    // 页面离开前可缓存当前 DOM（如图鉴列表），返回时直接复用已解码的头像节点避免闪动
    leaveHooks.forEach(fn => { try { fn(prev, path, view); } catch (e) { } });
    clearOverlays();
    view.innerHTML = "";
    try {
      found.fn(path);
    } catch (e) {
      console.error("render failed", e);
      view.innerHTML = `<div class="empty">页面渲染出错：${esc(e && e.message || e)}</div>`;
    }
    syncTabs(path);
    if (changed) {
      // 10. 阵容页不记忆滚动位置：切到别的阵容再切回来，一律回到初始位置。
      const forget = /^\/lineup\//.test(path);
      if (forget) state.scroll[path] = 0;
      const y = forget ? 0 : (state.scroll[path] || 0);
      // 15/5. 同一个任务里立刻回位，避免先渲染在顶部再跳回来（闪一下）；回到顶部也同步执行。
      if (y > 0) window.scrollTo(0, y); else window.scrollTo(0, 0);
      requestAnimationFrame(() => { if (currentPath === path && Math.abs(window.scrollY - y) > 4) window.scrollTo(0, y); });
      // 折叠区/画布等异步撑高后，再校正一次
      setTimeout(() => {
        if (currentPath === path && Math.abs(window.scrollY - y) > 4) window.scrollTo(0, y);
      }, 160);
    }
  }
  function syncTabs(path) {
    path = path || parseHash();
    const tab = path.startsWith("/system") ? "systems"
      : path.startsWith("/lineup") ? "lineups"
        : path === "/more" ? "more" : "list";
    $$("#tabbar .tab").forEach(b => b.classList.toggle("on", b.dataset.tab === tab));
    // 精灵详情页底部按钮：非编辑模式是铅笔，整页编辑模式中是绿色对勾（点一下完成并退出）；
    // 阵容详情页正在输入阵容名时同样是绿色对勾（点一下完成输入）；
    // 图鉴首页是全量库 / PVP 库切换；其他页保持「新增」。
    const add = $("#tabbar .tab.add");
    if (add) {
      const isSpirit = /^\/spirit\//.test(path);
      const isList = /^\/list(\/.*)?$/.test(path);
      const isLineup = /^\/lineup\//.test(path);
      const spiritId = isSpirit ? ((path.match(/^\/spirit\/([^/?#]+)/) || [])[1] || "") : "";
      const editing = isSpirit && !!state.inlineEdit && String(state.inlineEdit) === spiritId;
      const lineupId = isLineup ? ((path.match(/^\/lineup\/([^/?#]+)/) || [])[1] || "") : "";
      const renaming = isLineup && !!state.lineupRename && String(state.lineupRename) === lineupId;
      const span = add.querySelector(".addbtn");
      const mode = isSpirit ? (editing ? "check" : "edit") : isList ? "swap" : renaming ? "check" : "add";
      if (span && span.dataset.mode !== mode) {
        span.dataset.mode = mode;
        span.innerHTML = mode === "edit" ? ICONS.edit : mode === "check" ? ICONS.check : mode === "swap" ? ICONS.swap : ICONS.plus;
      }
      add.classList.toggle("swap", isList);
      add.classList.toggle("editing", editing || renaming);
      add.classList.toggle("full", isList && state.libMode === "full");
      const label = editing ? "完成编辑"
        : renaming ? "完成命名"
          : isSpirit ? "编辑这只精灵"
            : isList ? (state.libMode === "full" ? "切换到 PVP 库" : "切换到全量库")
              : path === "/more" ? "加入QQ群"
                : "新增";
      add.setAttribute("aria-label", label);
      add.setAttribute("title", label);
    }
  }
  function setLibMode(mode) {
    const next = mode === "full" ? "full" : "pvp";
    if (state.libMode !== next) {
      state.libMode = next;
      try { localStorage.setItem(LS.libraryMode, next); } catch (e) { }
    }
    syncTabs(parseHash());
    return state.libMode;
  }

  /* ---------------- 全局事件 ---------------- */
  function runAction(act, e) {
    if (!act || !act.dataset) return false;
    const name = act.dataset.act;
    if (!name) return false;
    if (name === "back") { back(); return true; }
    if (name === "sheet-close") { closeSheet(); return true; }
    const fn = actions[name];
    if (!fn) return false;
    if (e) e.preventDefault();
    fn(act, e);
    return true;
  }
  document.addEventListener("click", e => {
    const t = e.target && e.target.closest ? e.target : (e.target && e.target.parentElement);
    if (!t) return;
    const go = t.closest("[data-go]");
    if (go) { e.preventDefault(); navigate(go.dataset.go); return; }
    const act = t.closest("[data-act]");
    if (act) runAction(act, e);
  });
  document.addEventListener("keydown", e => {
    if (e.key !== "Enter" && e.key !== " ") return;
    const t = e.target;
    if (!t || t.nodeType !== 1 || !t.matches) return;
    if (/^(INPUT|TEXTAREA|SELECT|BUTTON)$/.test(t.tagName) || t.isContentEditable) return;
    if (!t.matches('[role="button"][data-act]')) return;
    if (runAction(t, e)) e.preventDefault();
  });
  $("#mask").addEventListener("click", closeSheet);
  window.addEventListener("hashchange", render);
  window.addEventListener("popstate", render);
  window.addEventListener("scroll", () => {
    const bar = $("#appbar");
    if (bar) bar.classList.toggle("scrolled", window.scrollY > 2);
    const bars = $$(".filterwrap");
    bars.forEach(sw => sw.classList.toggle("stuck", window.scrollY > 8));
  }, { passive: true });

  const actions = {};
  function on(name, fn) { actions[name] = fn; }

  /* ---------------- 懒加载全量库 ---------------- */
  let libPromise = null;
  let libScript = null;
  const libErr = new Error("全量库加载失败");
  function libraryLooksEmpty(lib) {
    return !lib || typeof lib !== "object" || !Array.isArray(lib.spirits);
  }
  function loadLibrary() {
    if (state.library) return Promise.resolve(state.library);
    if (libPromise) return libPromise;
    libPromise = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      libScript = s;
      const v = DATA.built_at || DATA.build_id || DATA.build || "";
      s.src = DATA_FILES.library + (v ? "?v=" + encodeURIComponent(v) : "");
      // 脚本请求失败、或 200 但空壳/旧缓存导致全局变量缺失，走同一条失败收尾：
      // 复位 Promise、移除残留标签、置错误态并 reject，保证 retryLibrary 能重新注入 <script>。
      const fail = () => {
        libPromise = null;
        if (s.parentNode) s.parentNode.removeChild(s);
        libScript = null;
        state.libraryError = String((libErr && libErr.message) || "全量库加载失败");
        reject(libErr);
      };
      s.onload = () => {
        const lib = window.SEER_LIBRARY;
        if (libraryLooksEmpty(lib)) { fail(); return; }
        state.library = lib;
        state.libraryMap = new Map();
        // 静态库索引只由 lib.spirits / library_add_details 构成，展示合并全部在读取时按权威规则实时投影
        libraryIndex();
        // 全量库补齐了技能/魂印/标签查询数据，递增版本让搜索缓存与列表视图缓存一起失效。
        state.dataRev = (state.dataRev || 0) + 1;
        state.libraryError = null;
        libScript = null;
        resolve(state.library);
      };
      s.onerror = fail;
      document.head.appendChild(s);
    });
    return libPromise;
  }
  /* 失败重试：进行中的 Promise 直接复用，不重复注入 <script>；重置后重新加载，成功即清空错误态。 */
  function retryLibrary() {
    if (libPromise) return libPromise;
    if (libScript && libScript.parentNode) libScript.parentNode.removeChild(libScript);
    libScript = null;
    state.libraryError = null;
    return loadLibrary();
  }

  /* ---------------- 懒加载效果代码索引 ---------------- */
  let effectsPromise = null;
  let effectsScript = null;
  function loadEffects() {
    if (state.effects) return Promise.resolve(state.effects);
    if (effectsPromise) return effectsPromise;
    effectsPromise = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      effectsScript = s;
      const v = DATA.built_at || DATA.build_id || DATA.build || "";
      s.src = DATA_FILES.effects + (v ? "?v=" + encodeURIComponent(v) : "");
      const fail = () => {
        effectsPromise = null;
        if (s.parentNode) s.parentNode.removeChild(s);
        effectsScript = null;
        state.effects = null;
        reject(new Error("效果索引加载失败"));
      };
      s.onload = () => {
        const fx = window.SEER_EFFECTS;
        if (!fx || typeof fx !== "object" || !Object.keys(fx).length) { fail(); return; }
        state.effects = fx;
        effectsScript = null;
        resolve(state.effects);
      };
      s.onerror = fail;
      document.head.appendChild(s);
    });
    return effectsPromise;
  }

  /* 失败重试：进行中的 Promise 直接复用（不重复注入 <script>）；否则复位 Promise/脚本标签、
     清掉已加载的 effects 后重新注入，成功即清空错误态。与 retryLibrary 同形。 */
  function retryEffects() {
    if (effectsPromise) return effectsPromise;
    if (effectsScript && effectsScript.parentNode) effectsScript.parentNode.removeChild(effectsScript);
    effectsScript = null;
    state.effects = null;
    return loadEffects();
  }

  let themeBound = false;
  function initTheme() {
    const apply = () => {
      let t = state.theme;
      if (t === "auto") t = matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", t);
      const meta = document.querySelector('meta[name=theme-color]');
      if (meta) meta.setAttribute("content", t === "light" ? THEME_COLORS.light : THEME_COLORS.dark);
    };
    apply();
    if (!themeBound) {
      themeBound = true;
      const mq = matchMedia("(prefers-color-scheme: light)");
      const onThemeChange = () => {
        if (state.theme === "auto") apply();
      };
      if (mq.addEventListener) mq.addEventListener("change", onThemeChange);
      else if (mq.addListener) mq.addListener(onThemeChange);
    }
    return apply;
  }
  function setTheme(t) {
    state.theme = t;
    localStorage.setItem(LS.theme, t);
    initTheme()();
    render();
  }
  function setCols(n) {
    const v = Number(n);
    state.cols = COLS_CHOICES.includes(v) ? v : 0;
    localStorage.setItem(LS.cols, String(state.cols));
    render();
  }

  function saveNoteSwitch(on) {
    state.showNote = !!on;
    localStorage.setItem(LS.showNote, on ? "1" : "0");
  }

  /* ---------------- 12. 技能卡：专属名词 + 单卡解释 ---------------- */
  function skillTermNames(text, limit) {
    const hits = termHits(String(text || ""), "ex") || [];
    const names = [];
    hits.forEach(h => {
      const nm = String((h && h.name) || "").trim();
      if (nm && names.indexOf(nm) < 0) names.push(nm);
    });
    return typeof limit === "number" ? names.slice(0, limit) : names;
  }
  function skillTermDesc(name) {
    const row = (termList() || {})[String(name)];
    return String((Array.isArray(row) ? row[0] : "") || "");
  }
  function openSkillSheet(sk) {
    if (!sk) return;
    const e = String(sk.e || "");
    const names = skillTermNames(e);
    const icon = (window.M && M.skillIcon) ? M.skillIcon(sk, "skic") : `<span class="skic"><span class="ph">${esc((sk.cat || "技").slice(0, 1))}</span></span>`;
    const attrIcons = (window.M && M.skillAttrIcons) ? M.skillAttrIcons(sk) : "";
    // 2/14. 命中率、暴击率补进 meta；技能类型不再出文字，属性只用图标。
    const meta = skillMeta(sk).map(r => `<span class="smv"><i>${esc(r.k)}</i>${esc(r.v)}</span>`).join("");
    const termHtml = names.length
      ? `<div class="termlist" style="margin-top:6px">${names.map(n => `<div class="term ex">
          <span class="bar"></span><span style="min-width:0"><span class="tn">${esc(n)}</span>
          <span class="td">${esc(skillTermDesc(n) || "词条库暂无文字解释")}</span></span></div>`).join("")}</div>`
      : "";
    const catLabel = skillCatLabel(sk);
    const body = `<div class="skill skilldetail" style="border:0;padding:0">
      <div class="top">${icon}
        <span class="nm">${esc(sk.n || "技能")}</span>
        ${sk.a ? '<span class="tag gold">神谕</span>' : ""}${sk.sp ? '<span class="tag">特训</span>' : ""}${catLabel ? `<span class="skcat">${catLabel}</span>` : ""}</div>
      <div class="skmeta">${meta}${attrIcons ? `<span class="skattr">${attrIcons}</span>` : ""}</div>
      ${e ? `<div class="eff">${highlightTerms(e, "ex")}</div>` : `<div class="eff" style="color:var(--text-3)">（无效果描述）</div>`}
      ${termHtml}
    </div>`;
    openSheet({
      title: "技能 · " + String(sk.n || ""),
      body,
      foot: `<button class="btn block ghost" type="button" data-act="sheet-close">关闭</button>`,
    });
  }

  /* ---------------- 4. 魂印 boss 有效标记（可点击切换） ---------------- */
  const BOSS_STORE_KEY = LS.bossFlags;
  function bossKey(n, v) { return String((n && n.id) || "") + ":" + String((v && v.id) || "0"); }
  function bossFlags() {
    if (!Object.keys(state.bossFlags || {}).length) {
      try { state.bossFlags = JSON.parse(localStorage.getItem(BOSS_STORE_KEY) || "{}") || {}; } catch (e) { state.bossFlags = {}; }
    }
    return state.bossFlags;
  }
  // 逐条效果的 boss 标记：默认值来自原文解析，用户点击后按「效果文本指纹」存覆盖值
  function bossSegKey(n, v, text) { return bossKey(n, v) + "#" + M.segFingerprint(text); }
  function bossSegState(n, v, text, def) {
    const flags = bossFlags();
    const key = bossSegKey(n, v, text);
    if (Object.prototype.hasOwnProperty.call(flags, key)) return flags[key] ? 1 : 0;
    return typeof def === "number" ? def : -1;
  }
  /* boss_flags 回写单通道队列：
     同一时刻只发一个 POST；发送期间多次切换合并为「最新全量 flags」待发；
     发送成功才清待发；失败保留待发并落 dirty 标记，回连/启动时补传。 */
  let bossFlagsSending = false;
  let bossFlagsPending = null;

  function bossFlagsMarkDirty(flags) {
    bossFlagsPending = Object.assign({}, flags || {});
    try { localStorage.setItem(LS.bossFlagsDirty, "1"); } catch (e) { }
  }

  function bossFlagsFlush() {
    if (bossFlagsSending || !state.bridge) return;
    if (!bossFlagsPending) {
      // 内存无快照但留有 dirty 标记：从本地兜底取回一份待发。
      try {
        const cached = JSON.parse(localStorage.getItem(BOSS_STORE_KEY) || "{}");
        if (cached && typeof cached === "object" && !Array.isArray(cached)) bossFlagsPending = cached;
      } catch (e) { bossFlagsPending = null; }
      if (!bossFlagsPending) { try { localStorage.removeItem(LS.bossFlagsDirty); } catch (e) { } return; }
    }
    bossFlagsSending = true;
    const sent = bossFlagsPending;
    let ok = false;
    Bridge.postState("boss_flags.json", { flags: Object.assign({}, sent) })
      .then(() => { ok = true; })
      .catch(() => { ok = false; })
      .then(() => {
        bossFlagsSending = false;
        if (ok && bossFlagsPending === sent) {
          bossFlagsPending = null;
          try { localStorage.removeItem(LS.bossFlagsDirty); } catch (e) { }
        }
        // 发送期间又产生了更新的待发快照：再排一轮；失败则保留待发，等下一次在线/启动补传。
        if (bossFlagsPending && bossFlagsPending !== sent) bossFlagsFlush();
      });
  }

  // 网络从离线回到在线时补传待发快照；模块级只绑一次。ping 从离线变在线的补发见 Bridge.ping。
  window.addEventListener("online", bossFlagsFlush);

  function toggleBossSeg(n, v, text, def) {
    const flags = bossFlags();
    const key = bossSegKey(n, v, text);
    const next = bossSegState(n, v, text, def) === 1 ? 0 : 1;
    flags[key] = next;
    try { localStorage.setItem(BOSS_STORE_KEY, JSON.stringify(flags)); } catch (e) { }
    // 入队最新全量快照：在线由队列单发落盘；离线/失败落 dirty 标记，回连后补传。
    bossFlagsMarkDirty(flags);
    if (state.bridge) bossFlagsFlush();
    return next;
  }

  /* ---------------- 19/20. SeerAPI：巅峰池与精灵资料（手机端直连） ---------------- */
  async function apiJson(path) {
    const url = /^https?:\/\//i.test(String(path)) ? String(path) : SEER_API + path;
    const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
    const timer = ctrl ? setTimeout(() => ctrl.abort(), SEER_API_TIMEOUT_MS) : null;
    try {
      const res = await fetch(url, { cache: "no-store", signal: ctrl ? ctrl.signal : undefined });
      if (!res.ok) throw new Error("HTTP " + res.status);
      return await res.json();
    } finally { if (timer) clearTimeout(timer); }
  }
  function petIdsOf(resp) { return (resp && resp.pet || []).map(x => Number(x.id)).filter(Boolean); }
  function buildPeakStatus(p0, p2, p3, ex, costDocs) {
    const pools = {
      ban: { label: "普通模式禁止池", ids: petIdsOf(p0) },
      ban2: { label: "普通模式竞技池（最多带 2 只）", ids: petIdsOf(p2) },
      ban3: { label: "普通模式准竞技池（最多带 3 只）", ids: petIdsOf(p3) },
      expert: { label: "专家模式禁止池", ids: petIdsOf(ex) },
    };
    const costs = {};
    PEAK_COST_KEYS.forEach(k => { costs[k] = { label: k, ids: petIdsOf(costDocs[k]) }; });
    const pets = {};
    const row = (id) => {
      const key = String(id);
      if (!pets[key]) pets[key] = { id: Number(id), name: petNameOf(id), states: [], cost: null };
      return pets[key];
    };
    PEAK_POOL_KEYS.forEach(k => pools[k].ids.forEach(id => {
      const p = row(id);
      if (!p.states.includes(k)) p.states.push(k);
    }));
    PEAK_COST_KEYS.forEach(k => costs[k].ids.forEach(id => { const p = row(id); p.cost = Number(k); }));
    Object.keys(pets).forEach(k => {
      const n = eff(k);
      if (n && n.name && !/^#?\d+$/.test(String(n.name))) pets[k].name = n.name;
    });
    return {
      schema_version: 1,
      generated_at: new Date().toISOString(),
      source_fetched_at: (p0 && p0.start_time) || "",
      source: "SeerAPI peak_pool / peak_expert_pool / peak_cost_pool",
      period: { start: (p0 && p0.start_time) || "", end: (p0 && p0.end_time) || "" },
      labels: {
        ban: "普通模式禁止池", ban2: "普通模式竞技池（最多带 2 只）",
        ban3: "普通模式准竞技池（最多带 3 只）", expert: "专家模式禁止池",
      },
      pools, costs, pets,
      stats: {
        pets: Object.keys(pets).length,
        banned: Object.values(pets).filter(p => p.states.length).length,
        with_cost: Object.values(pets).filter(p => p.cost !== null).length,
      },
    };
  }
  function officialIdsOf(v) {
    const arr = Array.isArray(v) ? v : ((v && v.ids) || []);
    const out = [];
    arr.forEach(x => { const id = Number(x); if (id && out.indexOf(id) < 0) out.push(id); });
    return out;
  }
  function buildPeakStatusFromOfficial(raw) {
    const src = (raw && raw.pools) || {};
    const pools = {
      ban: { label: "普通模式禁止池", ids: officialIdsOf(src.ban) },
      ban2: { label: "普通模式竞技池（最多带 2 只）", ids: officialIdsOf(src.limit) },
      ban3: { label: "普通模式准竞技池（最多带 3 只）", ids: officialIdsOf(src.semi_limit) },
      expert: { label: "专家模式禁止池", ids: officialIdsOf(src.expert) },
    };
    const costs = {};
    const costSrc = (raw && raw.cost_pools) || {};
    ["6", "10", "20", "35"].forEach(k => { costs[k] = { label: k, ids: officialIdsOf(costSrc[k]) }; });
    const pets = {};
    const row = (id) => {
      const key = String(id);
      if (!pets[key]) pets[key] = { id: Number(id), name: petNameOf(id), states: [], cost: null };
      return pets[key];
    };
    PEAK_POOL_KEYS.forEach(k => pools[k].ids.forEach(id => {
      const p = row(id);
      if (!p.states.includes(k)) p.states.push(k);
    }));
    ["6", "10", "20", "35"].forEach(k => costs[k].ids.forEach(id => { row(id).cost = Number(k); }));
    Object.keys(pets).forEach(k => {
      const n = eff(k);
      if (n && n.name && !/^#?\d+$/.test(String(n.name))) pets[k].name = n.name;
    });
    const period = (raw && raw.period) || {};
    return {
      schema_version: 1,
      generated_at: new Date().toISOString(),
      source_fetched_at: (raw && raw.fetched_at) || period.start || "",
      source: (raw && raw.source) || "官方 Unity CDN ConfigPackage",
      period: { start: period.start || "", end: period.end || "" },
      labels: {
        ban: "普通模式禁止池", ban2: "普通模式竞技池（最多带 2 只）",
        ban3: "普通模式准竞技池（最多带 3 只）", expert: "专家模式禁止池",
      },
      pools, costs, pets,
      stats: {
        pets: Object.keys(pets).length,
        banned: Object.values(pets).filter(p => p.states.length).length,
        with_cost: Object.values(pets).filter(p => p.cost !== null).length,
      },
    };
  }
  function petNameOf(id) {
    const n = eff(id) || {};
    return n.name && !/^#?\d+$/.test(String(n.name)) ? n.name : String(id);
  }
  function applyPeakStatus(status) {
    if (!status || !status.pools) return false;
    PEAK_POOL_KEYS.forEach(k => {
      const src = status.pools[k] || {};
      PEAK.pools = PEAK.pools || {};
      PEAK.pools[k] = Object.assign({ label: src.label || "" }, PEAK.pools[k] || {}, { ids: src.ids || [] });
    });
    if (status.costs) PEAK.costs = status.costs;
    if (status.pets) PEAK.pets = status.pets;
    if (status.period) PEAK.period = status.period;
    PEAK.generated_at = status.generated_at || PEAK.generated_at;
    PEAK.source_fetched_at = status.source_fetched_at || PEAK.source_fetched_at;
    PEAK.labels = status.labels || PEAK.labels;
    return true;
  }
  async function refreshPeak(onStep) {
    const say = typeof onStep === "function" ? onStep : function () { };
    let status = null;
    let officialErr = null;
    if (typeof Bridge !== "undefined" && state.bridge) {
      try {
        say("下载官方配置");
        // json_only：连电脑 Python 桥时只取官方池 JSON，避免触发桌面 HTML 重建后拿不到 pools 再走二次回退
        const raw = await Bridge.post("/api/peak-refresh", { force: true, json_only: true });
        if (!raw || !raw.pools) throw new Error("官方配置源返回异常");
        status = buildPeakStatusFromOfficial(raw);
      } catch (e) {
        officialErr = e;
      }
    }
    if (!status) {
      // 官方源不可用时保留旧 SeerAPI 回退链
      if (officialErr) say("官方源失败，回退 SeerAPI");
      say("抓取禁止池");
      const p0 = await apiJson("/peak_pool/0");
      say("抓取限制池");
      const p2 = await apiJson("/peak_pool/2");
      say("抓取准限制池");
      const p3 = await apiJson("/peak_pool/3");
      say("抓取专家池");
      const ex = await apiJson("/peak_expert_pool/0");
      const costDocs = {};
      for (const k of ["6", "10", "20", "35"]) { say("抓取 " + k + " 点池"); costDocs[k] = await apiJson("/peak_cost_pool/" + k); }
      status = buildPeakStatus(p0, p2, p3, ex, costDocs);
    }
    applyPeakStatus(status);
    try { await Bridge.postState("peak_status.json", status); } catch (e) {
      // 后台非交互写盘：不弹打扰 toast；记 warn。当前链路无 peak_status 专用脏/待同步标记，
      // 本机 PEAK 已在内存更新，下次保存/回连后再补传（详见 M3 报告 A28）。
      console.warn("peak_status.json 写盘失败", e);
    }
    try { localStorage.setItem(LS.peakStatus, JSON.stringify(status)); } catch (e) { }
    autoLibFromPeak();
    return status;
  }
  async function loadPeakOverride() {
    let doc = null;
    try { doc = await Bridge.get("/api/state/" + encodeURIComponent("peak_status.json")); } catch (e) { }
    if (!doc || !doc.pools) {
      try { doc = JSON.parse(localStorage.getItem(LS.peakStatus) || "null"); } catch (e) { doc = null; }
    }
    if (doc && doc.pools && doc.pets) applyPeakStatus(doc);
  }
  function autoLibFromPeak() {
    const pets = (PEAK && PEAK.pets) || {};
    const added = [];
    Object.keys(pets).forEach(id => {
      const row = pets[id] || {};
      const hasState = (row.states || []).some(s => PEAK_POOL_KEYS.indexOf(String(s)) >= 0);
      const hasCost = num(row.cost) > 0;
      if (!hasState && !hasCost) return;
      if (nodeMap.has(String(id))) return;
      if (state.libraryAdds.indexOf(String(id)) >= 0) return;
      state.libraryAdds.push(String(id));
      added.push(String(id));
    });
    if (added.length) {
      // 后台自动入库：不弹 toast；记 warn。libraryAdds 已在内存，下次成功保存时随 library_adds 一并落盘；
      // 无独立的 libraryAdds 脏标记，不另造 dirty 链路（详见 M3 报告 A28）。
      try { Bridge.save().catch(e => { console.warn("autoLibFromPeak 落盘失败，本机自动入库项待下次保存补传", e); }); }
      catch (e) { console.warn("autoLibFromPeak 落盘失败", e); }
    }
    return added;
  }

  
  /* ---------------- 官方账号精灵仓库：导入后用于图鉴「拥有」筛选 ---------------- */
  // 跨端共用更新引擎（spirit-link.js）：双源扫描、官方兜底、字段合并、图片缓存与落盘。
  const spiritEngine = window.SpiritLink.create({
    domain: SD,
    seerApiBase: SEER_API,
    h5AssetBase: H5_ASSET,
    getBridge: () => Bridge,
    getBridgeUrl: () => state.bridge,
    getBridgeFeatures: () => state.bridgeFeatures,
    getSpirits: () => state.spiritUpdates,
    setSpirits: v => { state.spiritUpdates = v; },
    getMeta: () => state.spiritUpdateMeta,
    setMeta: v => { state.spiritUpdateMeta = v; },
    getRev: () => state.dataRev,
    setRev: v => { state.dataRev = v; },
    bumpRev: () => { state.dataRev = (state.dataRev || 0) + 1; },
    registerKnowledge: patch => registerRuntimeKnowledge(patch),
    knowledgeDoc: () => knowledgeDoc(),
    knowledgeObj: KNOWLEDGE,
    attrTypesMap: () => DATA.attr_types || {},
    attrTableRev: () => attrTableRev,
    typeNameCache: TYPE_NAME_CACHE,
    bundleIconIds: BUNDLE_ATTR_ICON_IDS,
    remoteAsset: (d, id) => remoteAsset(d, id),
    assetPrefix: ASSET_PREFIX,
    lsKey: LS.spiritUpdates,
    loadLibrary: () => loadLibrary(),
    getLibraryState: () => state.library,
    getLibraryMap: () => state.libraryMap,
    getNodeMap: () => nodeMap,
    // 自动检测时拼接已知集合用的紧凑静态库 id 表（构建期写入 DATA），避免为检测加载 15MB 的 library.js
    getBaseIds: () => DATA.library_ids || [],
    probeKey: LS.spiritProbe,
    parseInlineDefs: t => (window.M && typeof window.M.parseInlineDefs === 'function') ? window.M.parseInlineDefs(t) : {}
  });
  async function loadSpiritUpdates() { return spiritEngine.load(); }
  async function updateNewSpirits(onStep) { return spiritEngine.update(onStep); }
  async function importSpiritUpdate(id, upd) { return spiritEngine.importManual(id, upd); }
  async function checkSpiritUpdates(onStep) { return spiritEngine.checkUpdates(onStep); }
  /* 精灵资料更新统一链路：先刷新巅峰池（失败不阻断），再更新精灵资料。
     设置页「精灵资料 → 更新」按钮与启动自动检测弹窗共用这一处，避免两处流程漂移。 */
  async function updateSpiritData(onStep) {
    const say = typeof onStep === "function" ? onStep : function () { };
    let peakErr = null;
    try { await refreshPeak(say); } catch (e) { peakErr = e; }
    const res = await updateNewSpirits(say);
    return Object.assign({}, res || {}, { peakErr });
  }
  /* 更新结束的统一提示：新增 / 补全 / 失败 / 待对齐 / 巅峰池失败 逐类如实汇报。 */
  function toastSpiritUpdateResult(out) {
    const res = out || {};
    const added = res.added || [];
    const failedNew = res.failed || [];
    const failRepair = res.repairFailed || [];
    const repaired = res.repaired || 0;
    const pending = res.pending || [];
    const peakErr = res.peakErr || null;
    const notes = [];
    if (failRepair.length) notes.push(`${failRepair.length} 只旧资料未取全（下次自动重试）`);
    if (failedNew.length) notes.push(`${failedNew.length} 只新精灵暂未取到资料`);
    if (pending.length) notes.push(`${pending.length} 只新精灵待源站收录完整后自动对齐`);
    if (peakErr) notes.push(`巅峰池更新失败：${(peakErr && peakErr.message) || peakErr}`);
    const suffix = notes.length ? `；${notes.join("，")}` : "";
    if (added.length) {
      const names = added.map(id => {
        const n = eff(id);
        return (n && n.name) || id;
      });
      const preview = names.slice(0, 3).join("、") + (names.length > 3 ? " 等" : "");
      toast(`新增精灵已更新到全量库（默认不进入PVP库）：${names.length} 只（${preview}）${repaired ? `；另补全 ${repaired} 只旧资料` : ""}${suffix}`, 4800);
    } else if (repaired) {
      toast(`已补全 ${repaired} 只旧精灵资料，本次无新增精灵${suffix}`, 4400);
    } else if (notes.length) {
      toast(`本次无新增精灵${suffix}`, 4400);
    } else {
      toast(`没有新增精灵（已检查 ${res.total || 0} 只）`, 3000);
    }
  }

  function applyWarehouseDoc(doc) {
    const src = doc && typeof doc === "object" ? doc : null;
    if (!src || !Array.isArray(src.ids)) {
      state.warehouse = null;
      state.ownedSet = new Set();
      return;
    }
    const ids = [...new Set(src.ids.map(Number).filter(Number.isFinite).map(String))];
    state.ownedSet = new Set(ids);
    state.warehouse = {
      generated_at: String(src.generated_at || ""),
      account: String(src.account || ""),
      total: num(src.total, 0),
      unique_count: num(src.unique_count, ids.length),
      ids: ids.map(Number).sort((a, b) => a - b),
      counts: (src.counts && typeof src.counts === "object") ? src.counts : {},
      source: String(src.source || "官方服务器仓库"),
    };
  }
  function ownedFromWarehouse(id) {
    return !!(state.ownedSet && state.ownedSet.has(String(id)));
  }
  function hasWarehouse() {
    return !!state.warehouse;
  }
  function showWarehouseGuide() {
    toast(HINT_WAREHOUSE, 3200);
  }
  function isOwned(id) {
    if (!hasWarehouse()) return false;
    const key = String(id);
    const ov = state.ownedOverrides ? state.ownedOverrides[key] : undefined;
    if (ov === true || ov === false) return ov;
    return ownedFromWarehouse(key);
  }
  function hasOwnedData() {
    return hasWarehouse();
  }
  function setOwned(id, on) {
    if (!hasWarehouse()) return false;
    const key = String(id);
    if (!key) return false;
    const next = !!on;
    if (!state.ownedOverrides || typeof state.ownedOverrides !== "object") state.ownedOverrides = {};
    if (next === ownedFromWarehouse(key)) delete state.ownedOverrides[key];
    else state.ownedOverrides[key] = next;
    try { localStorage.setItem(LS.ownedOverrides, JSON.stringify(state.ownedOverrides)); } catch (e) { }
    state.dataRev = (state.dataRev || 0) + 1;
    return true;
  }
  async function importWarehouse(account, password) {
    const acc = String(account || "").trim();
    const pwd = String(password || "");
    if (!acc) throw new Error("请输入米米号");
    if (!pwd) throw new Error("请输入密码");
    if (!state.bridge) await Bridge.ping();
    if (!state.bridge) throw new Error("未连接本地服务");
    const prevAccount = state.warehouse && state.warehouse.account ? String(state.warehouse.account) : "";
    const doc = await Bridge.post("/api/warehouse/import", { account: acc, password: pwd });
    applyWarehouseDoc(doc);
    const nextAccount = state.warehouse && state.warehouse.account ? String(state.warehouse.account) : "";
    // 换账号导入时清掉上一个账号的手动拥有开关，避免两个账号的持有状态混在一起
    if (prevAccount && prevAccount !== nextAccount) {
      state.ownedOverrides = {};
      try { localStorage.removeItem(LS.ownedOverrides); } catch (e) { }
    }
    state.dataRev = (state.dataRev || 0) + 1;
    try { localStorage.setItem(LS.warehouse, JSON.stringify(state.warehouse)); } catch (e) { }
    return state.warehouse;
  }
  /* 清除本机已导入的仓库：服务端删除 state/warehouse.json，本机同时清掉内存、拥有集合与手动覆盖。 */
  async function clearWarehouse() {
    if (!state.bridge) await Bridge.ping();
    if (!state.bridge) throw new Error("未连接本地服务");
    let doc;
    try {
      doc = await Bridge.post("/api/warehouse-clear", {});
    } catch (e) {
      const msg = String((e && e.message) || e);
      if (/HTTP 404/.test(msg)) throw new Error("当前本地服务不支持清除仓库，请更新服务端");
      throw new Error(/HTTP 409/.test(msg) ? "本地服务忙碌，请稍后再试" : msg);
    }
    if (!doc || doc.ok !== true) throw new Error("清除仓库失败");
    state.warehouse = null;
    state.ownedSet = new Set();
    state.ownedOverrides = {};
    try { localStorage.removeItem(LS.warehouse); } catch (e) { }
    try { localStorage.removeItem(LS.ownedOverrides); } catch (e) { }
    state.dataRev = (state.dataRev || 0) + 1;
    if (window.M && typeof window.M.render === "function") window.M.render();
    return doc;
  }
  try {
    const cached = JSON.parse(localStorage.getItem(LS.warehouse) || "null");
    if (cached) applyWarehouseDoc(cached);
  } catch (e) { }

  /* ---------------- 新增精灵：优先官方 Unity CDN，失败回退 SeerAPI 全量名单 ---------------- */

  /* 壳的返回键优先关弹层（技能代码 / 确认框等），没有再回上一级菜单。 */
  window.__seerSheetOpen = function () { return sheet.open || overlays.length > 0; };
  window.__seerBack = function () {
    if (closeTopOverlay()) return true;
    if (sheet.open) return window.__seerCloseSheet();
    const cur = parseHash();
    const parent = parentPath(cur);
    if (parent && parent !== cur) { navigate(parent, { replace: true }); return true; }
    return false;
  };
  window.__seerCloseSheet = function () {
    if (closeTopOverlay()) return true;
    if (!sheet.open) return false;
    if (sheet.onBack) { try { if (sheet.onBack()) return true; } catch (e) { } }
    closeSheet();
    // 只要原本有弹层就算已处理：即使 beforeClose 里用户点了「取消」，
    // 原生返回键也不能继续退到上一页。
    return true;
  };

  window.M = {
    DATA, state, TERMS, PEAK, SYSTEMS, SCHEMA, LIMITS,
    ROLE_CLASSES, ROLE_CLASS_SET, TERM_CATS, LS, HINT_WAREHOUSE, COLS_CHOICES, ASSET_PREFIX,
    $, $$, esc, num, fmtDate, shortDate, ICONS,
    eff, isDeleted, allIds, allFullIds, isInPvp, addToPvp, removeFromPvp,
    imagesOf, avatarOf, portraitOf, remoteOf, fixAsset, soulOf, soulTagsOf, soulVersions, raceOf,
    remoteAsset,
    skillsOf, orderedSkills, keySkillsOf, roleTagsOf, fifthsOf, skillMeta, skillCatLabel,
    peakOf, systemsOf, systemByKey, edgeNote, pickMembers,
    termHits, highlightTerms, termList, soulOfficialOf,
    knowledgeElementTypes, knowledgeAttrRev, attrIconLocalPath,
    bossSegState, toggleBossSeg,
    skillTermNames, openSkillSheet,
    refreshPeak, loadPeakOverride, autoLibFromPeak,
    loadSpiritUpdates, updateNewSpirits, checkSpiritUpdates, updateSpiritData, toastSpiritUpdateResult, importSpiritUpdate,
    isOwned, setOwned, hasOwnedData, hasWarehouse, showWarehouseGuide, importWarehouse, clearWarehouse,
    sysFileName, loadSystemFiles, saveSystem, systemPayload, normalizeSystemFile, reloadAfterExternalSync,
    jsonExportName, exportJsonFile, pickJsonFile,
    Bridge, toast, openSheet, closeSheet, isSheetOpen, confirmBox, askConfirm,
    pushOverlay,
    route, onLeave, navigate, setBar, render, parseHash, syncTabs, setLibMode,
    on, actions,
    loadLibrary, retryLibrary, loadEffects, retryEffects, initTheme, setTheme, saveNoteSwitch, setCols,
    bridgeStamp, hasBridgeFeature,
  };
})();
