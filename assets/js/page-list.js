/* 图鉴 · 一级页：搜索 / 筛选 / 四列网格；点一张卡进二级详情页 */
(function () {
  "use strict";
  const M = window.M;
  const { $, esc, eff, avatarOf, peakOf } = M;
  const { ATTR_SORTED } = M;

  let attrStrict = M.prefs.getAttrStrict();
  const F = { q: "", attrs: [], roles: [], soulTags: [], soulMode: "any", soulText: "", peak: "", expert: "", cost: "", owned: false, order: "desc", key: "id" };
  const DRAG = { press: null, timer: 0, active: null, suppressUntil: 0 };
  const PULL = { startY: 0, startX: 0, tracking: false, dist: 0, ready: false, el: null };
  const CARD_CHUNK = 300;
  let RENDER_LIST = [];
  let RENDER_SHOWN = 0;
  let TOGGLE_BUSY = false;
  // 回顶浮动按钮显隐状态（元素随 #view 一起销毁，这里只记开关，避免回页后残留旧状态）。
  let topBtnShown = false;
  // 返回图鉴首页时复用的列表 DOM（保留头像节点，避免重新创建/解码导致闪一下）
  let VIEW_CACHE = null;
  let VIEW_KEY = "";
  function listStateKey() {
    return JSON.stringify({
      q: F.q, attrs: F.attrs, roles: F.roles, soulTags: F.soulTags, soulMode: F.soulMode, soulText: F.soulText,
      peak: F.peak, expert: F.expert, cost: F.cost, owned: F.owned, order: F.order, key: F.key, strict: attrStrict,
      cols: (M.state && M.state.cols) || "",
      libMode: (M.state && M.state.libMode) || "pvp",
      library_adds: ((M.state && M.state.libraryAdds) || []).join(","),
      rev: (M.state && M.state.dataRev) || 0,
      warehouse: (M.state && M.state.warehouse) ? `${M.state.warehouse.generated_at}|${M.state.ownedSet.size}` : "",
      libraryError: (M.state && M.state.libraryError) || "",
    });
  }
  M.onLeave((from, to, view) => {
    topBtnShown = false;
    if (from === "/list" && /^\/spirit\//.test(to)) {
      const nodes = [...view.childNodes];
      nodes.forEach(n => n.remove());
      VIEW_CACHE = { key: VIEW_KEY || listStateKey(), nodes };
    } else if (from === "/list" || to !== "/list") {
      VIEW_CACHE = null;
    }
  });
  const soulStaticCache = new Map();
  let soulStaticRev = -1;
  function soulStaticText(n) {
    const id = String(n && n.id != null ? n.id : "");
    const rev = (M.state && M.state.dataRev) || 0;
    if (soulStaticRev !== rev) { soulStaticCache.clear(); soulStaticRev = rev; }
    if (soulStaticCache.has(id)) return soulStaticCache.get(id);
    const parts = [];
    if (M.soulVersions) {
      M.soulVersions(n).forEach(v => {
        const txt = v.official_desc || v.desc || v.text;
        if (txt) parts.push(txt);
      });
    }
    parts.push((window.SEER_SOUL_WIKI || {})[id] || "");
    const txt = parts.filter(Boolean).join("\n");
    // 空结果不落缓存：全量库尚未加载时可能暂时读不到魂印，加载后再查要能补上。
    if (txt && id) soulStaticCache.set(id, txt);
    return txt;
  }
  function soulTextOf(n) {
    return soulStaticText(n) + "\n" + (M.soulOf(n) || "");
  }
  // 搜索框统一检索：名称/序号/属性/定位/体系名，以及魂印文本、技能名与技能效果。
  // 技能列表+静态魂印文本按精灵缓存，避免每次输入都重新拼接全部技能；数据版本变化时自动失效。
  const searchStaticCache = new Map();
  function searchStaticText(n) {
    const id = String(n && (n.id != null ? n.id : n.k));
    const rev = (M.state && M.state.dataRev) || 0;
    const skills = (M.skillsOf ? M.skillsOf(n) : n.skills) || [];
    const keys = Array.isArray(n.key_skills) ? n.key_skills : [];
    const mechanics = Array.isArray(n.mechanics) ? n.mechanics : [];
    const soulTags = M.soulTagsOf(n);
    const tagKey = Array.isArray(soulTags) ? soulTags.join("|") : "";
    const hit = searchStaticCache.get(id);
    if (hit && hit.rev === rev && hit.skills === skills && hit.keys === keys && hit.mechanics === mechanics && hit.tags === tagKey) return hit.text;
    const parts = [soulStaticText(n)];
    if (Array.isArray(soulTags)) soulTags.forEach(t => { if (t) parts.push(String(t)); });
    skills.forEach(s => {
      if (!s) return;
      [s.n, s.name, s.e, s.d, s.desc].forEach(v => { if (v) parts.push(String(v)); });
    });
    keys.forEach(v => { if (v) parts.push(String(v)); });
    mechanics.forEach(v => { if (v) parts.push(String(v)); });
    const text = parts.join("\n").toLowerCase();
    searchStaticCache.set(id, { rev, skills, keys, mechanics, tags: tagKey, text });
    return text;
  }
  function spiritSearchText(n) {
    if (!n) return "";
    const dyn = [
      n.name, n.id, n.k, n.attr,
      (n.classes || []).join(" "), (n.roles || []).join(" "),
      n.note, n.editor_note, n.rating, n.tier,
      M.soulOf ? (M.soulOf(n) || "") : "",
      M.systemsOf && n.id != null ? (M.systemsOf(n.id) || []).map(s => s.name).join(" ") : "",
    ].filter(Boolean).join("\n").toLowerCase();
    return dyn + "\n" + searchStaticText(n);
  }

  function attrParts(v) {
    if (M.syncAttrLists) M.syncAttrLists();
    return window.SpiritDomain.attrParts(v, M.ATTR_SORTED);
  }
  function soulTagMatch(tags, want, mode) {
    return window.SpiritDomain.matchTags(tags, want, mode);
  }

  function spiritIdOf(n) {
    const v = n && (n.id != null ? n.id : n.k);
    const num = Number(v);
    return Number.isFinite(num) ? num : -1;
  }
  function spiritIdDesc(a, b) {
    const d = spiritIdOf(b) - spiritIdOf(a);
    if (d) return d;
    return String((b && (b.id != null ? b.id : b.k)) || "").localeCompare(String((a && (a.id != null ? a.id : a.k)) || ""), "zh");
  }
  function spiritIdAsc(a, b) {
    const d = spiritIdOf(a) - spiritIdOf(b);
    if (d) return d;
    return String((a && (a.id != null ? a.id : a.k)) || "").localeCompare(String((b && (b.id != null ? b.id : b.k)) || ""), "zh");
  }
  function spiritSorter() {
    return F.key === "id"
      ? (F.order === "asc" ? spiritIdAsc : spiritIdDesc)
      : spiritSortComparator(F.key, F.order);
  }

  /* ---------- 排序键取值：评级 / 种族值总和 / 速度；取不到值返回 null（缺值统一沉底） ---------- */
  const SORT_KEYS = [
    { key: "id", label: "序号" },
    { key: "rating", label: "评级" },
    { key: "race", label: "种族值" },
    { key: "speed", label: "速度" },
  ];
  const RATING_ORDINAL = { "九星": 9, "八星": 8, "七星半": 7.5, "七星": 7, "六星半": 6.5, "六星": 6, "五星半": 5.5, "五星": 5, "四星": 4, "三星": 3, "二星": 2, "一星": 1 };
  const CN_NUM = "一二三四五六七八九十";
  function ratingOrdinal(n) {
    const raw = String((n && n.rating) || "").trim();
    if (!raw || raw === "暂无评级") return null;
    if (RATING_ORDINAL[raw] != null) return RATING_ORDINAL[raw];
    const half = /半/.test(raw);
    const num = raw.match(/\d+/);
    const cn = raw.match(/[一二三四五六七八九十]/);
    let v = null;
    if (num) v = Number(num[0]);
    else if (cn) v = CN_NUM.indexOf(cn[0]) + 1;
    if (v == null || !Number.isFinite(v)) return null;
    return half ? v + 0.5 : v;
  }
  function raceArray(n) {
    const r = typeof M.raceOf === "function" ? M.raceOf(n) : n && n.race;
    return Array.isArray(r) ? r : null;
  }
  function raceTotalValue(n) {
    const r = raceArray(n);
    if (!r || r.length < 6) return null;
    const t = +r[6];
    if (Number.isFinite(t)) return t;
    const sum = r.slice(0, 6).reduce((a, b) => a + (+b || 0), 0);
    return sum;
  }
  function speedValue(n) {
    const r = raceArray(n);
    if (!r || r[5] == null) return null;
    const v = +r[5];
    return Number.isFinite(v) ? v : null;
  }
  function sortKeyValue(n, key) {
    switch (key) {
      case "rating": return ratingOrdinal(n);
      case "race": return raceTotalValue(n);
      case "speed": return speedValue(n);
      default: return spiritIdOf(n);
    }
  }
  function isMissingVal(v) {
    return v == null || (typeof v === "number" && !Number.isFinite(v));
  }
  // 缺值在正/反序下都沉底；同值保持原序（依赖 Array.sort 的稳定性，相等时返回 0）。
  function spiritSortComparator(key, order) {
    const desc = order !== "asc";
    return (a, b) => {
      const va = sortKeyValue(a, key), vb = sortKeyValue(b, key);
      const ma = isMissingVal(va), mb = isMissingVal(vb);
      if (ma && mb) return 0;
      if (ma) return 1;
      if (mb) return -1;
      const d = desc ? vb - va : va - vb;
      return d;
    };
  }
  // 唯一精灵筛选谓词：主列表、挑精灵弹窗、体系选人、其他页面全部走这一个实现与同一排序。
  // 选项兼容 soul / soulTags 两个外部既有入参键名，但内部只按一份逻辑判断。
  function spiritBaseMatch(n, opts) {
    if (!n) return false;
    const o = opts || {};
    if (!o.includeDeleted && M.isDeleted && n.k && M.isDeleted(n.k)) return false;
    if (o.owned && (!M.isOwned || !M.isOwned(n.id != null ? n.id : n.k))) return false;
    const q = String(o.q == null ? "" : o.q).trim().toLowerCase();
    if (q && !spiritSearchText(n).includes(q)) return false;
    const attrs = [...(o.attrs || [])];
    if (attrs.length) {
      const parts = attrParts(n.attr);
      if (o.strict) {
        if (parts.length !== attrs.length || !attrs.every(a => parts.includes(a))) return false;
      } else if (!attrs.every(a => parts.includes(a))) return false;
    }
    const roles = [...(o.roles || [])];
    if (roles.length) {
      const own = new Set([...(n.classes || []), ...(n.roles || [])].map(String));
      if (!roles.some(r => own.has(String(r)))) return false;
    }
    if (o.peak) {
      const st = peakStates(n);
      if (o.peak === "none") { if (st.length) return false; }
      else if (!st.includes(o.peak)) return false;
    }
    if (o.expert) {
      const ex = peakStates(n).includes("expert") ? "yes" : "no";
      if (ex !== o.expert) return false;
    }
    if (o.cost) {
      const c = M.num(((M.peakOf && M.peakOf(n.id)) || {}).cost);
      if (String(c || 0) !== String(o.cost)) return false;
    }
    const wantTags = [...(o.soulTags || o.soul || [])];
    if (wantTags.length) {
      if (!soulTagMatch(M.soulTagsOf(n), wantTags, o.soulMode || "any")) return false;
    }
    const soulText = String(o.soulText || "").trim().toLowerCase();
    if (soulText && !soulTextOf(n).toLowerCase().includes(soulText)) return false;
    return true;
  }
  function filterSpiritList(list, opts) {
    const o = opts || {};
    const cmp = o.key === "id" || !o.key
      ? (o.order === "asc" ? spiritIdAsc : spiritIdDesc)
      : spiritSortComparator(o.key, o.order);
    return (list || []).filter(n => spiritBaseMatch(n, o)).sort(cmp);
  }
  function spiritPickCard(n, opts) {
    const o = opts || {};
    const av = avatarOf(n);
    const id = n.id != null ? n.id : n.k;
    const meta = o.meta != null ? o.meta : `${id}${n.attr ? " · " + n.attr : ""}`;
    const tag = o.tag ? `<i class="picktag">${esc(o.tag)}</i>` : "";
    const fb = M.remoteOf(n, "avatar");
    return `<button class="spcard sedpickcard${o.cls ? " " + o.cls : ""}" type="button" ${o.attrs || ""}${o.disabled ? " disabled" : ""}>
      <span class="pic">${av ? `<img src="${esc(av)}"${fb ? ` data-fb="${esc(fb)}"` : ""} alt="${esc(n.name)}" data-alt="${esc(n.name)}" loading="lazy">` : `<span class="ph">${esc((n.name || "?").slice(0, 1))}</span>`}${tag}</span>
      <span class="cn">${esc(n.name)}</span>
      <span class="cm">${esc(meta)}</span>
    </button>`;
  }
  function syncAttrStrict() {
    attrStrict = M.prefs.getAttrStrict();
    return attrStrict;
  }

  function ratingOf(n) {
    const r = String(n.rating || "").trim();
    return r || "暂无评级";
  }
  function peakStates(n) {
    const p = peakOf(n.id);
    return (p && p.states) || [];
  }
  function matches(n) {
    const full = M.state.libMode === "full";
    return spiritBaseMatch(n, {
      q: F.q, attrs: F.attrs, roles: F.roles, strict: attrStrict,
      peak: F.peak, expert: F.expert, cost: F.cost,
      soulTags: F.soulTags, soulMode: F.soulMode, soulText: F.soulText,
      owned: F.owned, includeDeleted: full,
    });
  }
  // 未导入仓库时「仅拥有」兜底静默关闭；返回是否发生兜底，供统一渲染收口处同步 chip 高亮，避免 chip 仍亮着但实际不过滤。
  function syncOwnedFallback() {
    if (F.owned && !(M.hasWarehouse && M.hasWarehouse())) { F.owned = false; return true; }
    return false;
  }
  function filtered() {
    syncOwnedFallback();
    const ids = M.state.libMode === "full" ? M.allFullIds() : M.allIds();
    return ids.map(k => eff(k)).filter(Boolean).filter(matches).sort(spiritSorter());
  }

  function clearFilters() {
    F.attrs = []; F.roles = []; F.soulTags = []; F.soulMode = "any"; F.soulText = ""; F.peak = ""; F.expert = ""; F.cost = ""; F.owned = false; F.q = "";
  }

  function resetFilters() {
    clearFilters();
    page();
    window.scrollTo(0, 0);
  }

  // 详情页点标签跳回图鉴：只保留被点的那一个筛选条件，避免上一轮筛选把结果清空。
  function openListTagFilter(kind, value) {
    const v = String(value == null ? "" : value).trim();
    if (!v) return false;
    clearFilters();
    if (kind === "soul") F.soulTags = [v];
    else F.roles = [v];
    if (M.state && M.state.scroll) M.state.scroll["/list"] = 0;
    VIEW_CACHE = null;
    return true;
  }

  function syncLibModeUi() {
    const full = M.state.libMode === "full";
    const tag = $("#listLibMode");
    if (tag) {
      tag.textContent = full ? "全量库" : "PVP库";
      tag.classList.toggle("full", full);
    }
    const hint = $("#libHint");
    if (hint) hint.textContent = full ? "拖动头像到中间按钮加入 PVP 库" : "";
    if (M.syncTabs) M.syncTabs();
  }

  function cardHtml(n) {
    const av = avatarOf(n);
    // ban / 专家 / 竞技点成标逻辑收敛到 shared.peakBadges，详情页与列表用同一套。
    const badgeRow = M.peakBadges(n);
    const rating = ratingOf(n);
    const meta = [rating === "暂无评级" ? "未评级" : rating, n.attr || ""].filter(Boolean).join(" · ");
    const full = M.state.libMode === "full";
    const inPvp = full && M.isInPvp(n.k);
    const cls = `spcard${!full && M.isDeleted(n.k) ? " del" : ""}${inPvp ? " inpvp" : ""}`;
    const unowned = M.hasOwnedData && M.hasOwnedData() && !M.isOwned(n.id != null ? n.id : n.k);
    return `<a class="${cls}" href="#/spirit/${encodeURIComponent(n.k)}" data-go="/spirit/${encodeURIComponent(n.k)}"
      data-spirit="${esc(n.id != null ? n.id : n.k)}" draggable="false" title="${esc(n.name)} ${esc(n.id)}" aria-label="${esc(n.name)}">
      <span class="pic">
        ${av ? `<img${unowned ? ' class="unowned"' : ''} src="${esc(av)}"${M.remoteOf(n, "avatar") ? ` data-fb="${esc(M.remoteOf(n, "avatar"))}"` : ""} alt="${esc(n.name)}" data-alt="${esc(n.name)}" loading="lazy" draggable="false">`
        : `<span class="ph${unowned ? " unowned" : ""}">${esc((n.name || "?").slice(0, 1))}</span>`}
        ${badgeRow}
        ${inPvp ? `<i class="picktag pvptag">PVP库</i>` : ""}
      </span>
      <span class="cn">${esc(n.name)}</span>
      <span class="cm">${esc(meta)}</span>
    </a>`;
  }

  function moreHtml() {
    return RENDER_LIST.length > RENDER_SHOWN ? `<div class="spmore" id="spMore">继续上滑加载更多</div>` : "";
  }

  function loadMoreCards() {
    if (RENDER_SHOWN >= RENDER_LIST.length) return;
    const box = $("#spgrid");
    if (!box) return;
    const oldMore = $("#spMore");
    if (oldMore) oldMore.remove();
    const next = Math.min(RENDER_SHOWN + CARD_CHUNK, RENDER_LIST.length);
    box.insertAdjacentHTML("beforeend", RENDER_LIST.slice(RENDER_SHOWN, next).map(cardHtml).join(""));
    RENDER_SHOWN = next;
    if (RENDER_SHOWN < RENDER_LIST.length) box.insertAdjacentHTML("beforeend", moreHtml());
  }

  function paintList() {
    const ownedReset = syncOwnedFallback();
    RENDER_LIST = filtered();
    RENDER_SHOWN = Math.min(RENDER_LIST.length, CARD_CHUNK);
    paintLibraryError();
    if (ownedReset) refreshChips();
    const box = $("#spgrid");
    if (!box) return;
    box.innerHTML = RENDER_LIST.length ? RENDER_LIST.slice(0, RENDER_SHOWN).map(cardHtml).join("") + moreHtml()
      : `<div class="empty" style="grid-column:1/-1">没有符合条件的精灵<br><span style="font-size:11.5px">试试清空搜索或筛选</span></div>`;
    const hc = $("#hitCount");
    if (hc) hc.innerHTML = `命中 <b>${RENDER_LIST.length}</b> 只`;
    syncLibModeUi();
    VIEW_KEY = listStateKey();
  }

  /* 全量库加载失败条：契约由 core.js 提供 M.state.libraryError 与 M.retryLibrary()，这里做防御性消费。 */
  function libraryErrorText() {
    const err = M.state && M.state.libraryError;
    return err ? (typeof err === "string" ? err : "全量库加载失败") : "";
  }
  function paintLibraryError() {
    const host = $("#view");
    if (!host) return;
    const existing = $("#libraryErrorBar");
    const err = libraryErrorText();
    if (!err) { if (existing) existing.remove(); return; }
    if (existing) {
      const span = existing.querySelector("span");
      if (span) span.textContent = err;
      return;
    }
    const bar = document.createElement("div");
    bar.className = "offline";
    bar.id = "libraryErrorBar";
    bar.innerHTML = `<span>${esc(err)}</span><button class="more linkbtn" type="button" data-act="list-retry-library">重试</button>`;
    const grid = $("#spgrid");
    host.insertBefore(bar, grid || null);
  }
  async function retryLibrary() {
    const bar = $("#libraryErrorBar");
    const btn = bar && bar.querySelector("button");
    if (btn) { btn.disabled = true; btn.textContent = "重试中…"; }
    try {
      if (typeof M.retryLibrary === "function") await M.retryLibrary();
      else await M.loadLibrary();
      if (M.state) M.state.libraryError = "";
      VIEW_CACHE = null;
      page();
      window.scrollTo(0, 0);
    } catch (e) {
      const msg = (e && e.message) || "全量库加载失败";
      if (M.state) M.state.libraryError = msg;
      paintLibraryError();
      M.toast("全量库加载失败，请稍后再试");
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = "重试"; }
    }
  }

  const CHIP_NS = { filter: "list-filter", sort: "list-sort", expert: "list-expert", owned: "list-owned", reset: "list-reset" };
  function refreshChips() {
    const bar = $("#listChips");
    if (bar) bar.innerHTML = M.chipBarHtml(F, CHIP_NS);
  }

  function openSortSheet() {
    const markActive = () => {
      document.querySelectorAll('[data-act="sort-key"]').forEach(b =>
        b.classList.toggle("on", b.dataset.v === F.key));
      document.querySelectorAll('[data-act="sort-dir"]').forEach(b =>
        b.classList.toggle("on", b.dataset.v === F.order));
    };
    const body = `
      <div class="fgrid" style="margin-bottom:12px">
        ${SORT_KEYS.map(k => `<button class="fchip${F.key === k.key ? " on" : ""}" type="button" data-act="sort-key" data-v="${k.key}">${k.label}</button>`).join("")}
      </div>
      <div class="fgrid">
        <button class="fchip${F.order === "asc" ? " on" : ""}" type="button" data-act="sort-dir" data-v="asc">正序 ↑</button>
        <button class="fchip${F.order === "desc" ? " on" : ""}" type="button" data-act="sort-dir" data-v="desc">倒序 ↓</button>
      </div>`;
    M.openSheet({
      title: "排序方式",
      body,
      foot: `<button class="btn block primary" type="button" data-act="sort-done">完成</button>`,
      onMount() {
        document.querySelectorAll('[data-act="sort-key"]').forEach(b => {
          b.onclick = () => { F.key = b.dataset.v || "id"; markActive(); refreshChips(); paintList(); };
        });
        document.querySelectorAll('[data-act="sort-dir"]').forEach(b => {
          b.onclick = () => { F.order = b.dataset.v === "asc" ? "asc" : "desc"; markActive(); refreshChips(); paintList(); };
        });
        const done = document.querySelector('#sheetFoot [data-act="sort-done"]');
        if (done) done.onclick = () => { M.closeSheet(); };
      },
    });
  }

  function syncSearchUi() {
    const fab = $("#searchFab");
    if (fab) fab.classList.toggle("on", !!F.q);
    const clear = $("#searchInputClear");
    if (clear) clear.hidden = !F.q;
    const count = $("#searchCount");
    if (count) count.innerHTML = `命中 <b>${filtered().length}</b> 只`;
  }

  // 搜索悬浮球位置与拖动统一由 shared.js 的 M.searchFab 管理（图鉴/阵容/体系共用）。
  function initSearchFab() {
    M.searchFab.init($("#searchFab"));
  }

  // 回顶浮动按钮：滚动超过约 1.2 屏后在左下角出现，平滑回顶；离页后元素随 #view 一起销毁。
  function syncBackTop() {
    const btn = $("#backTop");
    if (!btn) return;
    const y = window.scrollY || document.documentElement.scrollTop || 0;
    const threshold = Math.round((window.innerHeight || 800) * 1.2);
    const show = location.hash.startsWith("#/list") && y > threshold;
    topBtnShown = show;
    btn.style.display = show ? "flex" : "none";
  }
  function initBackTop() {
    const btn = $("#backTop");
    if (!btn) return;
    if (btn.dataset.backBound === "1") { syncBackTop(); return; }
    btn.dataset.backBound = "1";
    btn.addEventListener("click", () => {
      try {
        // 特性检测：支持 scrollBehavior 才走 options 平滑回顶；旧 WebView 不支持时回退瞬时回顶，避免抛错。
        const smoothOk = !!(document.documentElement && document.documentElement.style && "scrollBehavior" in document.documentElement.style);
        if (smoothOk) {
          window.scrollTo({ top: 0, behavior: "smooth" });
        } else {
          window.scrollTo(0, 0);
        }
      } catch (e) { window.scrollTo(0, 0); }
    });
    syncBackTop();
  }
  let backTopRaf = 0;
  window.addEventListener("scroll", () => {
    if (backTopRaf) return;
    backTopRaf = requestAnimationFrame(() => { backTopRaf = 0; syncBackTop(); });
  }, { passive: true });

  function page() {
    if (VIEW_CACHE) {
      const c = VIEW_CACHE; VIEW_CACHE = null;
      if (c.key === listStateKey()) {
        VIEW_KEY = c.key;
        M.setBar({ bare: true });
        const frag = document.createDocumentFragment();
        c.nodes.forEach(n => frag.appendChild(n));
        const v = $("#view");
        v.innerHTML = "";
        v.appendChild(frag);
        initSearchFab();
        initBackTop();
        // 缓存命中直接恢复旧 DOM，绕过了 paintList 收口；这里按当前 libraryError 再同步一次错误条，避免旧错误条残留。
        paintLibraryError();
        return;
      }
    }
    syncAttrStrict();
    const vw = window.innerWidth || 390;
    const autoCols = vw <= 340 ? 3 : (vw < 380 ? 4 : 5);
    const storedCols = Number(M.state.cols);
    const cols = storedCols >= 3 ? storedCols : autoCols;
    M.setBar({ bare: true });
    const full = M.state.libMode === "full";
    const body = `
      <div class="filterwrap">
        <div class="chipbar filterbar" id="listChips">
          ${M.chipBarHtml(F, CHIP_NS)}
        </div>
      </div>
      <div class="listmeta">
        <span class="libstatus"><span class="libmode${full ? " full" : ""}" id="listLibMode">${full ? "全量库" : "PVP库"}</span><span id="hitCount">命中 <b>${filtered().length}</b> 只</span></span>
        <span class="libhint" id="libHint">${full ? "拖动头像到中间按钮加入 PVP 库" : ""}</span>
      </div>
      <div class="spgrid" id="spgrid" style="--spcols:${cols}"></div>
      <button class="searchfab${F.q ? " on" : ""}" id="searchFab" type="button" data-act="list-search" aria-label="搜索精灵（长按可拖动）">
        ${M.ICONS.search}<i class="dot"></i>
      </button>
      <button class="searchfab backtop" id="backTop" type="button" aria-label="回到顶部" style="display:none;left:16px;right:auto">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V5M5 12l7-7 7 7"/></svg>
      </button>
    `;
    $("#view").innerHTML = body;
    paintList();
    initSearchFab();
    initBackTop();
  }

  async function toggleLibraryMode() {
    if (TOGGLE_BUSY) return;
    const next = M.state.libMode === "full" ? "pvp" : "full";
    if (next === "full" && !M.state.library) {
      TOGGLE_BUSY = true;
      M.toast("正在加载全量库…");
      try {
        await M.loadLibrary();
      } catch (e) {
        TOGGLE_BUSY = false;
        M.toast("全量库加载失败，请稍后再试");
        return;
      }
      TOGGLE_BUSY = false;
    }
    M.setLibMode(next);
    VIEW_CACHE = null;
    page();
    window.scrollTo(0, 0);
  }

  function addDraggedToPvp(id) {
    const key = String(id || "");
    if (!key) return;
    const changed = M.addToPvp(key);
    const n = eff(key);
    const name = (n && n.name) || key;
    M.setLibMode("pvp");
    clearFilters();
    VIEW_CACHE = null;
    page();
    window.scrollTo(0, 0);
    if (changed) {
      Promise.resolve(M.Bridge.save())
        .then(() => M.toast(`已加入 PVP 库：${name}`))
        .catch(e => M.toast(`已加入 PVP 库：${name}（保存失败：${e.message || e}）`));
    } else {
      M.toast(`已在 PVP 库：${name}`);
    }
    setTimeout(() => {
      const grid = $("#spgrid");
      const card = grid && grid.querySelector(`.spcard[data-spirit="${key.replace(/"/g, "")}"]`);
      if (!card) return;
      card.classList.add("just-added");
      card.scrollIntoView({ block: "center" });
      setTimeout(() => card.classList.remove("just-added"), 2400);
    }, 60);
  }

  function removeDraggedFromPvp(id) {
    const key = String(id || "");
    if (!key) return;
    const changed = M.removeFromPvp(key);
    const n = eff(key);
    const name = (n && n.name) || key;
    VIEW_CACHE = null;
    page();
    if (changed) {
      Promise.resolve(M.Bridge.save())
        .then(() => M.toast(`已从 PVP 库删除：${name}`))
        .catch(e => M.toast(`已从 PVP 库删除：${name}（保存失败：${e.message || e}）`));
    } else {
      M.toast(`不在 PVP 库：${name}`);
    }
  }

  function openSearch() {
    let input = null, clear = null, composing = false, timer = 0;
    const apply = () => {
      if (!input) return;
      F.q = input.value;
      paintList();
      syncSearchUi();
    };
    const body = `
      <div class="searchsheet">
        <div class="searchbox">
          ${M.ICONS.search}
          <input id="searchInput" type="search" inputmode="search" autocomplete="off" enterkeyhint="search"
            placeholder="搜索精灵 / 魂印 / 标签 / 技能 / 定位" value="${esc(F.q)}">
          <button class="clear" id="searchInputClear" type="button" ${F.q ? "" : "hidden"} aria-label="清空">×</button>
        </div>
        <div class="searchhint">名称、序号、属性、定位、魂印标签、体系名，以及魂印文本、技能名、技能效果都可以搜，输入时列表会即时更新。</div>
        <div class="searchcount" id="searchCount">命中 <b>${filtered().length}</b> 只</div>
      </div>`;
    M.openSheet({
      title: "搜索精灵",
      body,
      foot: `<button class="btn block ghost" type="button" data-act="search-reset">清空</button>
             <button class="btn block primary" type="button" data-act="search-done">完成</button>`,
      beforeClose() {
        clearTimeout(timer);
        apply();
        return true;
      },
      onMount() {
        input = $("#searchInput");
        clear = $("#searchInputClear");
        input.addEventListener("compositionstart", () => { composing = true; });
        input.addEventListener("compositionend", () => {
          composing = false;
          clearTimeout(timer);
          apply();
        });
        input.addEventListener("input", () => {
          clear.hidden = !input.value;
          if (composing) return;
          clearTimeout(timer);
          timer = setTimeout(apply, 100);
        });
        input.addEventListener("keydown", e => {
          if (e.key !== "Enter") return;
          e.preventDefault();
          clearTimeout(timer);
          apply();
          M.closeSheet();
          window.scrollTo(0, 0);
        });
        clear.onclick = () => {
          input.value = "";
          clear.hidden = true;
          apply();
          input.focus();
        };
        const reset = document.querySelector('#sheetFoot [data-act="search-reset"]');
        const done = document.querySelector('#sheetFoot [data-act="search-done"]');
        if (reset) reset.onclick = () => {
          input.value = "";
          clear.hidden = true;
          apply();
          input.focus();
        };
        if (done) done.onclick = () => {
          clearTimeout(timer);
          apply();
          M.closeSheet();
          window.scrollTo(0, 0);
        };
        setTimeout(() => input.focus(), 180);
      },
    });
  }
  /* ---------- 筛选：所有分区统一走 shared.openSectionFilter，页面只负责回填结果 ---------- */
  function openListFilter(section) {
    const full = M.state.libMode === "full";
    const nodes = (full ? M.allFullIds() : M.allIds()).map(k => eff(k)).filter(Boolean)
      .filter(n => full || !M.isDeleted(n.k));
    M.openSectionFilter(section, {
      attrs: F.attrs, roles: F.roles, soul: F.soulTags, soulText: F.soulText, soulMode: F.soulMode, peak: F.peak, cost: F.cost, strict: attrStrict,
    }, {
      nodes,
      onApply(tmp) {
        F.attrs = [...tmp.attrs]; F.roles = [...tmp.roles]; F.soulTags = [...tmp.soul]; F.soulText = (tmp.soulText || "").trim();
        F.soulMode = (tmp.soulMode === "all" || tmp.soulMode === "only") ? tmp.soulMode : "any";
        F.peak = tmp.peak; F.cost = tmp.cost; attrStrict = !!tmp.strict;
        page();
        window.scrollTo(0, 0);
      },
    });
  }

  function bindListPull() {
    const ARROW = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 4v14M6 12l6 6 6-6"/></svg>`;

    function el() {
      if (PULL.el) return PULL.el;
      PULL.el = document.createElement("div");
      PULL.el.className = "pullreset";
      PULL.el.setAttribute("aria-hidden", "true");
      PULL.el.innerHTML = `<i>${ARROW}</i><span>下拉重置筛选</span>`;
      document.body.appendChild(PULL.el);
      return PULL.el;
    }

    function paint() {
      const node = el();
      node.classList.toggle("on", PULL.dist > 0);
      node.classList.toggle("ready", PULL.ready);
      node.style.setProperty("--pull", PULL.dist + "px");
      node.querySelector("span").textContent = PULL.ready ? "松开重置筛选" : "下拉重置筛选";
      node.setAttribute("aria-hidden", PULL.dist > 0 ? "false" : "true");
    }

    function end(apply) {
      const hit = apply && PULL.ready;
      PULL.tracking = false;
      PULL.startY = 0;
      PULL.startX = 0;
      PULL.dist = 0;
      PULL.ready = false;
      paint();
      if (hit) {
        resetFilters();
        M.toast("筛选已重置");
      }
    }

    document.addEventListener("touchstart", e => {
      if (!location.hash.startsWith("#/list")) return;
      if (e.touches.length !== 1 || M.isSheetOpen()) return;
      if (Math.max(window.scrollY || 0, document.documentElement.scrollTop || 0, document.body.scrollTop || 0) > 0) return;
      const t = e.touches[0];
      PULL.startX = t.clientX;
      PULL.startY = t.clientY;
      PULL.tracking = true;
      PULL.dist = 0;
      PULL.ready = false;
    }, { passive: true });

    document.addEventListener("touchmove", e => {
      if (!PULL.tracking || DRAG.active) return;
      if (e.touches.length !== 1) { end(false); return; }
      const t = e.touches[0];
      const dx = t.clientX - PULL.startX;
      const dy = t.clientY - PULL.startY;
      if (dy < -4) { PULL.tracking = false; PULL.dist = 0; PULL.ready = false; paint(); return; }
      if (dy <= 8 || Math.abs(dx) > dy * 1.2) return;
      if (e.cancelable) e.preventDefault();
      PULL.dist = Math.min(88, Math.round((dy - 8) * 0.62));
      PULL.ready = PULL.dist >= 44;
      paint();
    }, { passive: false });

    document.addEventListener("touchend", () => {
      if (PULL.tracking || PULL.dist > 0) end(true);
    }, { passive: true });

    document.addEventListener("touchcancel", () => {
      if (PULL.tracking || PULL.dist > 0) end(false);
    }, { passive: true });
  }

  function bindSpiritDrag() {
    function clearPress() {
      if (DRAG.timer) clearTimeout(DRAG.timer);
      DRAG.timer = 0;
      DRAG.press = null;
    }

    function hoverCard(card) {
      if (DRAG.target === card) return;
      if (DRAG.target) DRAG.target.classList.remove("drop");
      DRAG.target = card || null;
      if (DRAG.target) DRAG.target.classList.add("drop");
    }

    function hoverTab(tab) {
      if (DRAG.tabEl === tab) return;
      if (DRAG.tabEl) DRAG.tabEl.classList.remove("drag-over");
      DRAG.tabEl = tab || null;
      if (DRAG.tabEl) DRAG.tabEl.classList.add("drag-over");
    }

    function cleanup() {
      const a = DRAG.active;
      if (a) {
        if (a.ghost && a.ghost.parentNode) a.ghost.parentNode.removeChild(a.ghost);
        if (a.el) a.el.classList.remove("dragging");
        if (a.holder && a.holder.parentNode) a.holder.parentNode.removeChild(a.holder);
      }
      hoverCard(null);
      hoverTab(null);
      DRAG.active = null;
      document.body.classList.remove("sp-dragging");
      document.body.classList.remove("sp-drop-ready");
      document.body.classList.remove("sp-drop-delete");
      clearPress();
    }

    function moveGhost(x, y) {
      const a = DRAG.active;
      if (!a) return;
      a.ghost.style.left = x + "px";
      a.ghost.style.top = y + "px";
      const under = document.elementFromPoint(x, y);
      // 图鉴首页拖到中间「全量库/PVP库」切换按钮：
      // 全量库 → 松开切回 PVP 库并加入；PVP 库 → 松开直接从 PVP 库删除。
      const centerTab = under && under.closest
        ? under.closest("#tabbar .tab.add.swap")
        : null;
      if (centerTab) {
        document.body.classList.add("sp-drop-ready");
        document.body.classList.toggle("sp-drop-delete", !a.fromFull);
        hoverTab(centerTab);
        hoverCard(null);
        a.centerTarget = true;
        return;
      }
      document.body.classList.remove("sp-drop-ready");
      document.body.classList.remove("sp-drop-delete");
      a.centerTarget = false;
      const tab = under && under.closest ? under.closest("#tabbar .tab[data-tab='lineups']") : null;
      hoverTab(tab);
      if (tab && !a.switched) {
        a.switched = true;
        if (location.hash !== "#/lineups") {
          // 换页会清空 #view；先把手指按住的卡片挪到屏幕外的保活容器里，
          // 否则 WebView 丢了触摸目标后不再派 move 事件，拖动就卡死在底部。
          try {
            const holder = document.createElement("div");
            holder.className = "spdrag-hold";
            document.body.appendChild(holder);
            holder.appendChild(a.el);
            a.holder = holder;
          } catch (e) { }
          M.navigate("/lineups");
        }
      }
      const card = location.hash.startsWith("#/lineups") && under && under.closest
        ? under.closest(".linecard[data-team]")
        : null;
      hoverCard(card);
    }

    function begin(press) {
      if (!press || DRAG.active || !document.body.contains(press.el)) return;
      const el = press.el, r = el.getBoundingClientRect();
      const ghost = el.cloneNode(true);
      ghost.classList.remove("dragging", "del", "drop");
      ghost.classList.add("spdragghost");
      ghost.removeAttribute("href");
      ghost.removeAttribute("data-go");
      ghost.removeAttribute("data-spirit");
      ghost.setAttribute("aria-hidden", "true");
      ghost.style.width = r.width + "px";
      ghost.style.height = r.height + "px";
      ghost.style.left = (r.left + r.width / 2) + "px";
      ghost.style.top = (r.top + r.height / 2) + "px";
      document.body.appendChild(ghost);
      el.classList.add("dragging");
      DRAG.press = null;
      DRAG.timer = 0;
      DRAG.active = {
        el, ghost, id: String(el.dataset.spirit || ""),
        pointerId: press.pointerId, switched: false, centerTarget: false, fromFull: M.state.libMode === "full",
      };
      document.body.classList.add("sp-dragging");
    }

    function finish() {
      const a = DRAG.active;
      if (!a) { clearPress(); return; }
      const centerDrop = !!(a.centerTarget && DRAG.tabEl &&
        DRAG.tabEl.classList.contains("add") && DRAG.tabEl.classList.contains("swap"));
      const target = DRAG.target;
      const id = a.id;
      const fromFull = a.fromFull;
      cleanup();
      DRAG.suppressUntil = performance.now() + 700;
      if (!id) return;
      if (centerDrop) {
        if (fromFull) addDraggedToPvp(id);
        else removeDraggedFromPvp(id);
        return;
      }
      if (!target) return;
      const teamId = target.dataset.team;
      if (!teamId || typeof M.lineupAddDraggedSpirit !== "function") return;
      Promise.resolve(M.lineupAddDraggedSpirit(teamId, id)).catch(e => M.toast("加入失败：" + (e.message || e)));
    }

    let preloadSrc = "";
    document.addEventListener("pointerdown", e => {
      if (DRAG.active) return;
      if (e.pointerType === "mouse" && e.button !== 0) return;
      if (!location.hash.startsWith("#/list")) return;
      const el = e.target.closest && e.target.closest("#spgrid .spcard");
      if (!el || el.classList.contains("del")) return;
      // 按下就预取立绘，点进详情时图片请求已经在路上。
      const sp = M.eff(el.dataset.spirit);
      const art = sp ? M.portraitOf(sp) : "";
      if (art && art !== preloadSrc) {
        preloadSrc = art;
        const im = new Image();
        im.decoding = "async";
        im.src = art;
      }
      clearPress();
      const press = { el, x: e.clientX, y: e.clientY, pointerId: e.pointerId };
      DRAG.press = press;
      DRAG.timer = setTimeout(() => {
        if (DRAG.press === press) begin(press);
      }, 260);
    }, { passive: true });

    document.addEventListener("pointermove", e => {
      if (DRAG.active) {
        if (e.pointerId !== DRAG.active.pointerId) return;
        e.preventDefault();
        moveGhost(e.clientX, e.clientY);
        return;
      }
      const p = DRAG.press;
      if (!p || p.pointerId !== e.pointerId) return;
      if (Math.hypot(e.clientX - p.x, e.clientY - p.y) > 9) clearPress();
    }, { passive: false });

    document.addEventListener("pointerup", e => {
      if (DRAG.active) {
        if (e.pointerId === DRAG.active.pointerId) { e.preventDefault(); finish(); }
        return;
      }
      const p = DRAG.press;
      if (p && p.pointerId === e.pointerId) clearPress();
    });
    document.addEventListener("pointercancel", e => {
      /* 跨页后 WebView 常以 pointercancel 结束手势；此时按当前落点收尾，
         不能直接 cleanup，否则目标卡已经高亮却不会写入阵容。 */
      if (DRAG.active) {
        if (e.pointerId === DRAG.active.pointerId) finish();
        return;
      }
      const p = DRAG.press;
      if (!p || p.pointerId === e.pointerId) clearPress();
    });
    document.addEventListener("touchmove", e => {
      if (!DRAG.active) return;
      e.preventDefault();
      const t = e.touches && e.touches[0];
      if (t) moveGhost(t.clientX, t.clientY);
    }, { passive: false });
    /* 换页后 WebView 可能不再派 pointerup，只靠 pointer 事件会留下幽灵卡片；
       touchend / touchcancel 兜底收尾。 */
    document.addEventListener("touchend", e => {
      if (!DRAG.active) return;
      if (e.touches && e.touches.length) return;
      e.preventDefault();
      finish();
    }, { passive: false });
    document.addEventListener("touchcancel", e => {
      if (!DRAG.active) return;
      if (e.touches && e.touches.length) return;
      finish();
    });
    document.addEventListener("click", e => {
      if (!(DRAG.active || performance.now() < DRAG.suppressUntil)) return;
      e.preventDefault();
      e.stopPropagation();
    }, true);
    document.addEventListener("contextmenu", e => {
      if (e.target.closest && e.target.closest("#spgrid .spcard")) e.preventDefault();
    });
    document.addEventListener("dragstart", e => {
      if (e.target.closest && e.target.closest("#spgrid .spcard")) e.preventDefault();
    });
  }

  bindListPull();
  bindSpiritDrag();

  // 全量库分块渲染：滚动到哨兵时继续追加下一批，避免一次塞 5000 张卡片卡顿。
  let moreTimer = 0;
  window.addEventListener("scroll", () => {
    if (M.state.libMode !== "full" || RENDER_SHOWN >= RENDER_LIST.length) return;
    const more = $("#spMore");
    if (!more) return;
    const r = more.getBoundingClientRect();
    if (r.top < (window.innerHeight || 800) + 320) {
      clearTimeout(moreTimer);
      moreTimer = setTimeout(loadMoreCards, 30);
    }
  }, { passive: true });
  document.addEventListener("click", e => {
    if (e.target.closest && e.target.closest("#spMore")) loadMoreCards();
  });

  function toggleExpertFilter() {
    F.expert = F.expert === "no" ? "" : "no";
    refreshChips();
    paintList();
  }
  function toggleOwnedFilter() {
    if (!(M.hasWarehouse && M.hasWarehouse())) {
      if (M.showWarehouseGuide) M.showWarehouseGuide();
      return;
    }
    F.owned = !F.owned;
    refreshChips();
    paintList();
  }

  M.route(/^\/list(\/.*)?$/, page);
  M.on("list-filter", (btn) => openListFilter(btn && btn.dataset ? btn.dataset.section : ""));
  M.on("list-sort", openSortSheet);
  M.on("list-search", openSearch);
  M.on("list-expert", toggleExpertFilter);
  M.on("list-owned", toggleOwnedFilter);
  M.on("list-reset", resetFilters);
  M.on("list-toggle-lib", toggleLibraryMode);
  M.on("list-retry-library", retryLibrary);
  M.spiritBaseMatch = spiritBaseMatch;
  M.filterSpiritList = filterSpiritList;
  M.openListTagFilter = openListTagFilter;
  M.spiritPickCard = spiritPickCard;
})();
