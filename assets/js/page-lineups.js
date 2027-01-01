/* 阵容 · 列表 / 12 主位 + 8 替补编辑；读写走 seerdata/lineups/ */
(function () {
  "use strict";
  const M = window.M;
  const { $, $$, esc, eff, avatarOf } = M;

  const MAIN_COUNT = 12;   // 主位格数
  const BENCH_COUNT = 8;   // 替补格数（2 行 × 4 列）

  const L = { teams: [], index: { order: [], selected: "" }, loaded: false, error: "", work: null, file: "", searchQ: "" };
  const DRAG = { press: null, timer: 0, active: null, suppressUntil: 0, raf: 0, lastX: 0, lastY: 0 };
  const LIST_DRAG = { press: null, timer: 0, active: null, suppressUntil: 0 };

  async function load(force) {
    if (L.loading) return;
    if (!M.state.online && !force) { L.error = "未连接本地服务"; return; }
    L.loading = true;
    L.error = "";
    try {
      const doc = await M.Bridge.get("/api/lineups");
      L.teams = doc.teams || [];
      L.index = doc.index || { order: [], selected: "" };
      L.loaded = true;
    } catch (e) {
      L.error = e.message || String(e);
    } finally {
      L.loading = false;
    }
  }

  function page(path) {
    if (/^\/lineup\//.test(path)) return detail(path);
    listPage();
  }

  function slotNode(id) { return id == null ? null : eff(id); }
  function orderedTeams() {
    const order = L.index.order || [];
    return L.teams.slice().sort((a, b) => {
      const ia = order.indexOf(a.id), ib = order.indexOf(b.id);
      return (ia < 0 ? 999 : ia) - (ib < 0 ? 999 : ib);
    });
  }

  function listPage() {
    M.setBar({ bare: true });
    $("#view").innerHTML = `
      ${!M.state.online ? `<div class="offline">${M.ICONS.filter}<span>未连接本地数据服务，请稍后重试。
        <button class="more linkbtn left" type="button" data-act="line-retry">重新检测</button></span></div>` : ""}
      ${L.error && M.state.online ? `<div class="offline">读取失败：${esc(L.error)} <button class="more linkbtn" type="button" data-act="line-retry">重试</button></div>` : ""}
      <div class="linelist" id="lineList"></div>
      <button class="searchfab${L.searchQ ? " on" : ""}" id="lineSearchFab" type="button" data-act="line-search" aria-label="搜索阵容（长按可拖动）">${M.ICONS.search}<i class="dot"></i></button>
    `;
    paintList();
    initLineSearchFab();
    if (!L.loaded && M.state.online && !L.loading && !L.error) {
      load().then(() => { if (M.parseHash() === "/lineups" && !L.loading) listPage(); });
    }
  }

  function lineupMatch(t, q) {
    if (String(t.name || "").toLowerCase().includes(q)) return true;
    const ids = [...(t.slots || []), ...(t.bench || [])];
    return ids.some(id => {
      if (id == null) return false;
      if (String(id).toLowerCase().includes(q)) return true;
      const n = eff(id);
      return n && String(n.name || "").toLowerCase().includes(q);
    });
  }
  function matchTeams() {
    const sorted = orderedTeams();
    const q = (L.searchQ || "").trim().toLowerCase();
    if (!q) return sorted;
    return sorted.filter(t => lineupMatch(t, q));
  }

  function paintList() {
    const box = $("#lineList");
    if (!box) return;
    if (!L.loaded) {
      if (L.error) box.innerHTML = `<div class="empty">读取失败<br><span style="font-size:11.5px">${esc(L.error)}，点击上方重试</span></div>`;
      else if (!M.state.online) box.innerHTML = '<div class="empty">未连接本地服务<br><span style="font-size:11.5px">点击上方重新检测</span></div>';
      else box.innerHTML = '<div class="skeleton"><i></i><i></i></div>';
      return;
    }
    if (!L.teams.length) {
      box.innerHTML = '<div class="empty">还没有阵容<br><span style="font-size:11.5px">点下方 ＋ 新建一套</span></div>';
      return;
    }
    const sorted = matchTeams();
    if (!sorted.length) {
      box.innerHTML = `<div class="empty">没有匹配的阵容<br><span style="font-size:11.5px">试试换个关键词，或清空搜索</span></div>
        <button class="btn block ghost" type="button" data-act="line-search-clear" style="margin:10px 12px 0">清空搜索</button>`;
      return;
    }
    const html = sorted.map(t => {
      const ids = (t.slots || []).slice(0, 12);
      // 11. 列表不再高亮「当前」阵容：卡片统一底色，也不打「当前」标。
      const showOwned = M.hasOwnedData && M.hasOwnedData();
      const title = String(t.name || "").trim() || "未命名阵容";
      return `<div class="linecard" data-act="line-open" data-id="${esc(t.id)}" data-team="${esc(t.id)}">
        <div class="top"><div style="min-width:0"><h3>${esc(title)}</h3></div></div>
        <div class="lineavs">${ids.map(id => {
        const n = slotNode(id);
        if (!n) return '<span class="empty-slot"></span>';
        const unowned = showOwned && !M.isOwned(n.id != null ? n.id : n.k);
        const av = avatarOf(n);
        const avFb = av ? M.remoteOf(n, "avatar") : "";
        return av ? `<img${unowned ? ' class="unowned"' : ''} src="${esc(av)}"${avFb ? ` data-fb="${esc(avFb)}"` : ""} alt="${esc(n.name)}" data-alt="${esc(n.name)}" draggable="false" loading="lazy">` : `<span class="ph${unowned ? " unowned" : ""}">${esc(n.name.slice(0, 1))}</span>`;
      }).join("")}</div>
      </div>`;
    }).join("");
    box.innerHTML = html + (sorted.length % 2 ? `<button class="lineaddcard" type="button" data-act="line-new">
      <span>＋</span><b>新建阵容</b></button>` : "");
  }

  /* ---------- 列表搜索球：位置与拖动统一走 M.searchFab（与图鉴/体系共享） ---------- */
  function initLineSearchFab() {
    M.searchFab.init($("#lineSearchFab"));
    syncLineFab();
  }
  function syncLineFab() {
    const fab = $("#lineSearchFab");
    if (fab) fab.classList.toggle("on", !!(L.searchQ || ""));
  }
  function openLineSearch() {
    let input = null, clear = null, composing = false, timer = 0;
    const apply = () => {
      if (!input) return;
      L.searchQ = input.value;
      paintList();
      syncLineFab();
      const count = $("#lineSearchCount");
      if (count) count.innerHTML = `命中 <b>${matchTeams().length}</b> 套`;
    };
    const body = `
      <div class="searchsheet">
        <div class="searchbox">
          ${M.ICONS.search}
          <input id="lineSearchInput" type="search" inputmode="search" autocomplete="off" enterkeyhint="search"
            placeholder="搜索阵容名 / 成员精灵名 / 序号" value="${esc(L.searchQ || "")}">
          <button class="clear" id="lineSearchClear" type="button" ${L.searchQ ? "" : "hidden"} aria-label="清空">×</button>
        </div>
        <div class="searchhint">按阵容名称、主位 / 替补成员的精灵名或序号搜索，输入时列表即时更新。</div>
        <div class="searchcount" id="lineSearchCount">命中 <b>${matchTeams().length}</b> 套</div>
      </div>`;
    M.openSheet({
      title: "搜索阵容",
      body,
      foot: `<button class="btn block ghost" type="button" data-act="line-search-reset">清空</button>
             <button class="btn block primary" type="button" data-act="line-search-done">完成</button>`,
      beforeClose() { clearTimeout(timer); apply(); return true; },
      onMount() {
        input = $("#lineSearchInput");
        clear = $("#lineSearchClear");
        input.addEventListener("compositionstart", () => { composing = true; });
        input.addEventListener("compositionend", () => {
          composing = false; clearTimeout(timer); apply();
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
        const reset = document.querySelector('#sheetFoot [data-act="line-search-reset"]');
        const done = document.querySelector('#sheetFoot [data-act="line-search-done"]');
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

  /* ---------- 详情 ---------- */
  function detail(path) {
    const id = decodeURIComponent(path.split("/")[2] || "");
    const team = L.teams.find(t => String(t.id) === id);
    if (!team) {
      if (!L.loaded) {
        if (!L.loading && !L.error && M.state.online) {
          load().then(() => { if (M.parseHash() === path && !L.loaded && !L.loading) detail(path); });
        }
        const waiting = !L.error && M.state.online;
        M.setBar({ back: true, title: L.error ? "读取失败" : "阵容", sub: L.error || (M.state.online ? "读取中…" : "未连接本地服务") });
        $("#view").innerHTML = waiting
          ? '<div class="skeleton"><i></i><i></i></div>'
          : `<div class="empty">${esc(L.error || "未连接本地服务")}<br><button class="more linkbtn" type="button" data-act="line-retry">重试</button></div>`;
        return;
      }
      M.setBar({ back: true, title: "没有这套阵容", sub: "" });
      $("#view").innerHTML = `<div class="empty">阵容不存在或已被删除</div>`;
      return;
    }
    const switched = !L.work || String(L.work.id) !== String(team.id);
    if (switched) {
      L.work = {
        id: String(team.id), name: team.name,
        slots: Array.from({ length: MAIN_COUNT }, (_, i) => (team.slots || [])[i] || null),
        bench: Array.from({ length: BENCH_COUNT }, (_, i) => (team.bench || [])[i] || null),
      };
      L.file = team.file;
    }
    // 滑动切换时直接接管已经渲染并解码好的相邻页 DOM，避免重建 <img> 造成头像闪动
    const ad = ADOPT.pending;
    if (ad && ad.holder && String(ad.id) === String(team.id)) {
      ADOPT.pending = null;
      paintDetail(ad.holder);
      return;
    }
    if (ad) {
      try { ad.holder.remove(); } catch (e) { }
      ADOPT.pending = null;
    }
    paintDetail();
  }

  function counts(work) {
    // 1. ban / 专家禁 / 竞技点 只统计 12 个主战席位（替补席不计入点数与禁用统计）；
    //    重复仍然对主位 + 替补一起查重。
    const main = (work.slots || []).filter(Boolean);
    const all = [...(work.slots || []), ...(work.bench || [])].filter(Boolean);
    const c = { ban: 0, ban2: 0, ban3: 0, expert: 0, cost: 0, dup: 0 };
    const seen = new Set();
    all.forEach(id => {
      if (seen.has(String(id))) c.dup++;
      seen.add(String(id));
    });
    main.forEach(id => {
      const p = M.peakOf(id);
      if (p) {
        (p.states || []).forEach(s => { if (c[s] != null) c[s]++; });
        c.cost += M.num(p.cost);
      }
    });
    return c;
  }

  const BAN_TAGS = {
    ban: { num: 1, name: "禁止" },
    ban2: { num: 2, name: "2ban" },
    ban3: { num: 3, name: "3ban" },
  };

  const BAN_SVG = M.BAN_SVG;

  function badgeRail(states, cost) {
    const banKey = ["ban3", "ban2", "ban"].find(k => states.includes(k));
    const ban = BAN_TAGS[banKey];
    const banTag = ban
      ? `<span class="pk ban b${ban.num}" title="${ban.name}" aria-label="${ban.name}">${ban.num === 1 ? BAN_SVG : ban.num}</span>` : "";
    const expertTag = states.includes("expert")
      ? '<span class="pk ex" title="专家禁" aria-label="专家禁">专家</span>' : "";
    const costTag = cost
      ? `<span class="pk cost" title="竞技点 ${cost}" aria-label="竞技点 ${cost}"><b>${cost}</b></span>` : "";
    if (!banTag && !expertTag && !costTag) return "";
    return `<span class="pkbar">
      <span class="pkzone l">${banTag}</span>
      <span class="pkzone c">${expertTag}</span>
      <span class="pkzone r">${costTag}</span>
    </span>`;
  }

  function slotHtml(id, idx, bench) {
    const n = slotNode(id);
    const p = id ? M.peakOf(id) : null;
    const states = [...new Set((p && Array.isArray(p.states) ? p.states : []))];
    const cost = M.num((p && p.cost) || (n && n.cost));
    const tag = badgeRail(states, cost);
    const label = (bench ? "替补" : "主位") + (idx + 1);
    if (!n) {
      return `<button class="slot empty" type="button" data-act="line-slot" data-i="${idx}" data-bench="${bench ? 1 : 0}" aria-label="${label}空位">
        <span class="pic"><span class="plus">＋</span></span><span class="nm">${bench ? "替补" : "主位"}</span></button>`;
    }
    const av = avatarOf(n);
    const avFb = av ? M.remoteOf(n, "avatar") : "";
    const unowned = M.hasOwnedData && M.hasOwnedData() && !M.isOwned(n.id != null ? n.id : n.k);
    return `<button class="slot${unowned ? " unowned" : ""}" type="button" data-act="line-slot" data-i="${idx}" data-bench="${bench ? 1 : 0}" aria-label="${label}：${esc(n.name)}">
      ${tag}
      <span class="pic">${av ? `<img src="${esc(av)}"${avFb ? ` data-fb="${esc(avFb)}"` : ""} alt="${esc(n.name)}" data-alt="${esc(n.name)}" loading="lazy">` : `<span class="ph">${esc(n.name.slice(0, 1))}</span>`}</span>
      <span class="nm">${esc(n.name)}</span></button>`;
  }

  function clearDragPress() {
    if (DRAG.timer) clearTimeout(DRAG.timer);
    DRAG.timer = 0;
    DRAG.press = null;
  }
  function hoverSlot(target) {
    const a = DRAG.active;
    if (!a) return;
    if (a.target === target) return;
    if (a.target) a.target.classList.remove("drop");
    a.target = target && target !== a.el ? target : null;
    if (a.target) a.target.classList.add("drop");
  }
  /* 边缘自动滚动：长按拖起后，手指停在屏幕顶/底边缘约 80px 内就持续滚动，
     越靠边缘越快；rAF 驱动，无新 pointermove 时也按最后记录的坐标继续滚。
     悬停在垃圾桶上时不滚动、不悬停格子（走删除判定）。 */
  const DRAG_EDGE = 80;
  function dragAutoScrollStep() {
    const a = DRAG.active;
    DRAG.raf = 0;
    if (!a) return;
    if (!a.trashOver) {
      const h = innerHeight, y = DRAG.lastY;
      let dy = 0;
      if (y <= DRAG_EDGE) dy = -(1.5 + (DRAG_EDGE - y) / DRAG_EDGE * 14);
      else if (y >= h - DRAG_EDGE) dy = 1.5 + (y - (h - DRAG_EDGE)) / DRAG_EDGE * 14;
      if (dy) window.scrollBy(0, dy);
      // 滚动后布局上移/下移，用最后坐标重新取指针下的格子并高亮
      const under = document.elementFromPoint(DRAG.lastX, DRAG.lastY);
      const target = under && under.closest ? under.closest(".slots .slot, .bench .slot") : null;
      hoverSlot(target);
    }
    DRAG.raf = requestAnimationFrame(dragAutoScrollStep);
  }
  function startDragAutoScroll() {
    if (!DRAG.raf) DRAG.raf = requestAnimationFrame(dragAutoScrollStep);
  }
  function stopDragAutoScroll() {
    if (DRAG.raf) { cancelAnimationFrame(DRAG.raf); DRAG.raf = 0; }
  }
  /* 17. 拖起精灵后，底部中间的 + 收起，换成贴底居中的扁平垃圾桶（红色描边图标，不是圆形按钮）。
     只有被拖头像的下边缘碰到程序下边界、且水平落在中间垃圾桶范围内松手，才会把这只精灵从阵容里删掉。 */
  const TRASH_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M9.5 7V4.6h5V7M6.4 7l.9 12.3a1.4 1.4 0 0 0 1.4 1.2h6.6a1.4 1.4 0 0 0 1.4-1.2L17.6 7M10 10.6v5.8M14 10.6v5.8"/></svg>';
  function showTrash() {
    let el = $("#lineTrash");
    if (!el) {
      el = document.createElement("div");
      el.id = "lineTrash";
      el.className = "linetrash";
      el.setAttribute("aria-hidden", "true");
      el.innerHTML = TRASH_SVG;
      document.body.appendChild(el);
    }
    return el;
  }
  function hideTrash() {
    const el = $("#lineTrash");
    if (el) el.remove();
  }
  /* 3. 判定范围和显示范围分开：显示只占用底部中间一小块（不盖住左右 Tab），
     实际可删除范围仍是屏幕底部中间一条较宽的带状区域，只要拖着的头像底边碰到屏幕下边界、水平在中间区域即可。 */
  function overTrash(ghost, x, y) {
    const g = ghost.getBoundingClientRect();
    const halfW = Math.min(innerWidth * 0.21, 85);
    const nearBottom = g.bottom >= innerHeight - 2;        // 头像底边碰到程序下边界
    const cx = g.left + g.width / 2;
    return nearBottom && Math.abs(cx - innerWidth / 2) <= halfW;
  }

  function beginDrag(press) {
    if (!press || DRAG.active || !document.body.contains(press.el)) return;
    const el = press.el, r = el.getBoundingClientRect();
    const ghost = el.cloneNode(true);
    ghost.classList.add("dragghost");
    ghost.classList.remove("dragging", "drop");
    ghost.removeAttribute("data-act");
    ghost.style.width = r.width + "px";
    ghost.style.height = r.height + "px";
    ghost.style.left = press.x + "px";
    ghost.style.top = press.y + "px";
    document.body.appendChild(ghost);
    el.classList.add("dragging");
    DRAG.press = null;
    DRAG.timer = 0;
    DRAG.active = {
      el, ghost, target: null, trashOver: false,
      pointerId: press.pointerId, secId: null, secY: 0,
      from: { bench: el.dataset.bench === "1", idx: Number(el.dataset.i) },
    };
    DRAG.lastX = press.x; DRAG.lastY = press.y;
    document.body.classList.add("lineup-dragging");
    SWIPE.tracking = false; SWIPE.active = false;
    showTrash();
    startDragAutoScroll();
  }
  function cleanupDrag() {
    stopDragAutoScroll();
    const a = DRAG.active;
    if (a) {
      if (a.ghost && a.ghost.parentNode) a.ghost.parentNode.removeChild(a.ghost);
      if (a.el) a.el.classList.remove("dragging");
      if (a.target) a.target.classList.remove("drop");
    }
    DRAG.active = null;
    document.body.classList.remove("lineup-dragging");
    hideTrash();
    clearDragPress();
  }
  function endDrag(drop) {
    const a = DRAG.active;
    if (!a) { clearDragPress(); return; }
    const from = a.from;
    const to = a.target ? {
      bench: a.target.dataset.bench === "1",
      idx: Number(a.target.dataset.i),
    } : null;
    const del = !!(drop && a.trashOver);
    cleanupDrag();
    DRAG.suppressUntil = performance.now() + 450;
    const w = L.work;
    if (!w) return;
    if (del) {
      // 拖到中间垃圾桶松手：删除该格精灵
      const A = from.bench ? w.bench : w.slots;
      if (!A[from.idx]) return;
      A[from.idx] = null;
      paintDetail();
      queueSave(false);
      M.toast("已从阵容移除");
      return;
    }
    if (!drop || !to || (to.bench === from.bench && to.idx === from.idx)) return;
    const A = from.bench ? w.bench : w.slots;
    const B = to.bench ? w.bench : w.slots;
    const tmp = A[from.idx];
    A[from.idx] = B[to.idx];
    B[to.idx] = tmp;
    // 16. 只换这两个格子，不整页重绘，避免松手闪一下。
    if (!swapInPlace(from, to, A, B)) paintDetail();
    queueSave(false);
  }

  function refreshSummary() {
    const c = counts(L.work);
    const el = $(".summary");
    if (el) el.outerHTML = summaryHtml(c);
  }

  function swapInPlace(from, to, A, B) {
    const holderA = document.querySelector(from.bench ? ".bench" : ".slots");
    const holderB = document.querySelector(to.bench ? ".bench" : ".slots");
    if (!holderA || !holderB) return false;
    const elA = holderA.querySelector(`.slot[data-i="${from.idx}"]`);
    const elB = holderB.querySelector(`.slot[data-i="${to.idx}"]`);
    if (!elA || !elB) return false;
    const make = (html) => { const t = document.createElement("div"); t.innerHTML = html; return t.firstElementChild; };
    const newA = make(slotHtml(A[from.idx], from.idx, from.bench));
    elA.replaceWith(newA);
    const newB = make(slotHtml(B[to.idx], to.idx, to.bench));
    elB.replaceWith(newB);
    refreshSummary();
    return true;
  }
  /* ---------- 17. 左右滑动切换阵容：滑多少画面移动多少 ---------- */
  const SWIPE = { tracking: false, active: false, x: 0, y: 0, dx: 0, t: 0, id: null, suppressUntil: 0 };
  const PEEK = { el: null, dir: 0, base: 0 };

  /* 拖动时把相邻阵容整页渲染到一侧，跟着手指一起移动，避免右侧留白。 */
  function neighborWork(dir) {
    const ordered = orderedTeams();
    if (ordered.length < 2) return null;
    const cur = ordered.findIndex(t => String(t.id) === String(L.work && L.work.id));
    const base = cur < 0 ? 0 : cur;
    return workOf(ordered[(base + dir + ordered.length) % ordered.length]);
  }

  // 滑动切换时把预览层已经渲染好的节点原样交给 #view，避免头像重新加载/解码闪一下
  const ADOPT = { pending: null };
  const PRELOADED = new Set();
  function preloadWork(w) {
    if (!w) return;
    [...(w.slots || []), ...(w.bench || [])].forEach(id => {
      const n = slotNode(id);
      const av = n && avatarOf(n);
      if (!av || PRELOADED.has(av)) return;
      PRELOADED.add(av);
      const im = new Image();
      im.decoding = "async";
      im.src = av;
      if (im.decode) im.decode().catch(() => { });
    });
  }
  function nextTeam(dir) {
    const ordered = orderedTeams();
    if (ordered.length < 2) return null;
    const cur = ordered.findIndex(t => String(t.id) === String(L.work && L.work.id));
    const base = cur < 0 ? 0 : cur;
    return ordered[(base + dir + ordered.length) % ordered.length] || null;
  }
  function takePeek() {
    const el = PEEK.el;
    PEEK.el = null; PEEK.dir = 0; PEEK.base = 0;
    return el;
  }
  function clearPeek() {
    if (PEEK.el) { try { PEEK.el.remove(); } catch (e) { } }
    PEEK.el = null; PEEK.dir = 0; PEEK.base = 0;
  }

  function ensurePeek(dir) {
    if (PEEK.el && PEEK.dir === dir) return PEEK.el;
    clearPeek();
    const w2 = neighborWork(dir);
    const view = $("#view");
    if (!w2 || !view) return null;
    const r = view.getBoundingClientRect();
    const app = $("#app") || document.body;
    const ar = app.getBoundingClientRect();
    const cs = getComputedStyle(view);
    const el = document.createElement("div");
    el.className = "lineupPeek";
    el.style.cssText = [
      "left:" + (r.left - ar.left) + "px",
      "top:" + (r.top - ar.top) + "px",
      "width:" + r.width + "px",
      "height:" + r.height + "px",
      "padding:" + cs.padding,
      "font-size:" + cs.fontSize,
    ].join(";");
    // 预览层图片不用 lazy（否则滑入瞬间才开始加载/解码），配合预加载直接显示
    el.innerHTML = detailHtml(w2).replace(/ loading="lazy"/g, "");
    el.querySelectorAll("img").forEach(im => { im.loading = "eager"; });
    PEEK.base = dir > 0 ? Math.round(r.width) : -Math.round(r.width);
    el.style.transform = "translateX(" + PEEK.base + "px)";
    app.appendChild(el);
    PEEK.el = el;
    PEEK.dir = dir;
    return el;
  }

  function movePeek(dx) {
    if (PEEK.el) PEEK.el.style.transform = "translateX(" + (PEEK.base + dx) + "px)";
  }

  function bindSwipe() {
    document.addEventListener("pointerdown", e => {
      if (!location.hash.startsWith("#/lineup/")) return;
      if (SWIPE.tracking || SWIPE.active || DRAG.active || LIST_DRAG.active) return;
      if (e.pointerType === "mouse" && e.button !== 0) return;
      const t = e.target;
      // 1. 阵容页整页左右滑动覆盖所有 UI（包括精灵格、摘要、按钮）：只在文本输入控件上禁用，
      //    精灵格长按拖拽由 DRAG 接管（拖拽开始后滑动自动让位），轻扫则正常切换阵容。
      if (t.closest && t.closest("input,textarea,select")) return;
      SWIPE.tracking = true; SWIPE.active = false;
      SWIPE.x = e.clientX; SWIPE.y = e.clientY; SWIPE.dx = 0;
      SWIPE.t = performance.now(); SWIPE.id = e.pointerId;
    }, { passive: true });

    document.addEventListener("pointermove", e => {
      if (!SWIPE.tracking || e.pointerId !== SWIPE.id) return;
      if (DRAG.active) { SWIPE.tracking = false; SWIPE.active = false; return; }   // 长按拖拽已接管，滑动让位
      const dx = e.clientX - SWIPE.x, dy = e.clientY - SWIPE.y;
      if (!SWIPE.active) {
        if (Math.abs(dx) < 14 || Math.abs(dx) < Math.abs(dy) * 1.25) {
          if (Math.abs(dy) > 20) SWIPE.tracking = false;
          return;
        }
        if (L.teams.length < 2) { SWIPE.tracking = false; return; }
        clearDragPress();                       // 横向滑动成立后取消还没到点的长按拖拽计时器
        SWIPE.active = true;
        const view = $("#view");
        if (view) { view.classList.remove("swipe-anim"); view.style.transition = "none"; }
        document.body.classList.add("lineup-swiping");
        ensurePeek(dx < 0 ? 1 : -1);
      }
      SWIPE.dx = dx;
      const view = $("#view");
      if (view) view.style.transform = `translateX(${dx}px)`;
      movePeek(dx);
      if (e.cancelable) e.preventDefault();
    }, { passive: false });

    document.addEventListener("pointerup", e => {
      if (e.pointerId !== SWIPE.id) return;
      const wasActive = SWIPE.active;
      const dx = SWIPE.dx;
      const dur = Math.max(1, performance.now() - SWIPE.t);
      const fast = Math.abs(dx) / dur > 0.42;
      SWIPE.tracking = false; SWIPE.active = false;
      document.body.classList.remove("lineup-swiping");
      const view = $("#view");
      if (!wasActive) { clearPeek(); return; }
      if (!view) { clearPeek(); return; }
      SWIPE.suppressUntil = performance.now() + 400;
      const goNext = Math.abs(dx) > Math.max(90, innerWidth * 0.26) || (fast && Math.abs(dx) > 36);
      if (!goNext) {
        view.classList.add("swipe-anim");
        view.style.transition = "";
        view.style.transform = "translateX(0)";
        if (PEEK.el) {
          PEEK.el.style.transition = "transform .22s cubic-bezier(.2,.7,.3,1)";
          PEEK.el.style.transform = `translateX(${PEEK.base}px)`;
        }
        setTimeout(() => {
          if (view.isConnected) view.style.transform = "";
          view.classList.remove("swipe-anim");
          clearPeek();
        }, 250);
        return;
      }
      const dir = dx < 0 ? 1 : -1;
      ensurePeek(dir);
      view.classList.add("swipe-anim");
      view.style.transition = "";
      view.style.transform = `translateX(${dx < 0 ? -innerWidth : innerWidth}px)`;
      if (PEEK.el) {
        PEEK.el.style.transition = "transform .22s cubic-bezier(.2,.7,.3,1)";
        PEEK.el.style.transform = "translateX(0px)";
      }
      setTimeout(() => {
        const v = $("#view");
        if (v) { v.classList.remove("swipe-anim"); v.style.transition = "none"; v.style.transform = ""; }
        // 5. 同一帧内换上下一套阵容的内容，再撤掉预览层，避免中途闪一下旧阵容的站位；
        //    直接把预览层已解码好的 DOM 交给 #view 接管，头像不会重新加载/解码闪动。
        const next = nextTeam(dir);
        if (PEEK.el && next && PEEK.dir === dir) {
          ADOPT.pending = { id: String(next.id), holder: takePeek() };
        } else {
          clearPeek();
        }
        goTeam(dir);
        if (ADOPT.pending) {
          try { ADOPT.pending.holder.remove(); } catch (e) { }
          ADOPT.pending = null;
        }
        const nv = $("#view");
        if (nv) { nv.style.transition = "none"; nv.style.transform = ""; }
        clearPeek();
        window.scrollTo(0, 0);
        requestAnimationFrame(() => { const cur = $("#view"); if (cur) cur.style.transition = ""; });
      }, 220);
    });

    document.addEventListener("pointercancel", e => {
      if (e.pointerId !== SWIPE.id) return;
      if (!SWIPE.active) { SWIPE.tracking = false; clearPeek(); return; }
      SWIPE.tracking = false; SWIPE.active = false;
      document.body.classList.remove("lineup-swiping");
      const view = $("#view");
      if (view) {
        view.classList.add("swipe-anim");
        view.style.transition = "";
        view.style.transform = "translateX(0)";
        if (PEEK.el) {
          PEEK.el.style.transition = "transform .22s cubic-bezier(.2,.7,.3,1)";
          PEEK.el.style.transform = `translateX(${PEEK.base}px)`;
        }
        setTimeout(() => {
          if (view.isConnected) view.style.transform = "";
          view.classList.remove("swipe-anim");
          clearPeek();
        }, 250);
      }
    });
    // 从按钮/精灵格上起手滑动成功后，抬手产生的 click 不应再触发按钮/格子
    document.addEventListener("click", e => {
      if (performance.now() >= SWIPE.suppressUntil) return;
      if (!location.hash.startsWith("#/lineup/")) return;
      e.stopPropagation();
      e.preventDefault();
    }, true);
  }

  function bindDrag() {
    document.addEventListener("pointerdown", e => {
      if (e.button && e.button !== 0) return;
      if (DRAG.active || DRAG.press || !L.work || !location.hash.startsWith("#/lineup/")) return;
      const el = e.target.closest && e.target.closest(".slots .slot, .bench .slot");
      if (!el || el.classList.contains("empty")) return;
      const press = { el, x: e.clientX, y: e.clientY, pointerId: e.pointerId };
      DRAG.press = press;
      DRAG.timer = setTimeout(() => { if (DRAG.press === press) beginDrag(press); }, 260);
    }, { passive: true });

    document.addEventListener("pointermove", e => {
      const a = DRAG.active;
      if (a) {
        if (e.pointerId === a.pointerId) {
          // 主拖拽指针：移动 ghost、判定垃圾桶、更新目标格
          e.preventDefault();
          DRAG.lastX = e.clientX; DRAG.lastY = e.clientY;
          a.ghost.style.left = e.clientX + "px";
          a.ghost.style.top = e.clientY + "px";
          a.trashOver = overTrash(a.ghost, e.clientX, e.clientY);
          const tr = $("#lineTrash");
          if (tr) tr.classList.toggle("over", a.trashOver);
          if (a.trashOver) { hoverSlot(null); return; }
          const under = document.elementFromPoint(e.clientX, e.clientY);
          const target = under && under.closest ? under.closest(".slots .slot, .bench .slot") : null;
          hoverSlot(target);
        } else {
          // 副指针：只上下滑动页面，不移动 ghost、不改垃圾桶状态
          if (a.secId == null) { a.secId = e.pointerId; a.secY = e.clientY; }
          if (e.pointerId === a.secId) {
            const dy = a.secY - e.clientY;   // 内容上滑（手指上移）dy>0 向上翻
            a.secY = e.clientY;
            if (dy) window.scrollBy(0, dy);
            if (!a.trashOver) {
              const under = document.elementFromPoint(DRAG.lastX, DRAG.lastY);
              const target = under && under.closest ? under.closest(".slots .slot, .bench .slot") : null;
              hoverSlot(target);
            }
          }
        }
        return;
      }
      const p = DRAG.press;
      if (!p) return;
      if (p.pointerId !== e.pointerId) return;
      if (Math.hypot(e.clientX - p.x, e.clientY - p.y) > 9) clearDragPress();
    }, { passive: false });

    document.addEventListener("pointerup", e => {
      const a = DRAG.active;
      if (a) {
        if (e.pointerId === a.pointerId) { e.preventDefault(); endDrag(true); return; }
        if (e.pointerId === a.secId) { a.secId = null; a.secY = 0; }
        return;
      }
      const p = DRAG.press;
      if (p && p.pointerId === e.pointerId) clearDragPress();
    });

    document.addEventListener("pointercancel", e => {
      const a = DRAG.active;
      if (a) {
        if (e.pointerId === a.pointerId) { cleanupDrag(); return; }
        if (e.pointerId === a.secId) { a.secId = null; a.secY = 0; }
        return;
      }
      clearDragPress();
    });
    document.addEventListener("touchmove", e => { if (DRAG.active) e.preventDefault(); }, { passive: false });
    document.addEventListener("contextmenu", e => {
      if (e.target.closest && e.target.closest(".slot")) e.preventDefault();
    });
  }

  /* ---------- 列表长按排序 ---------- */
  function listOrder() {
    return $$("#lineList .linecard").map(el => String(el.dataset.team || "")).filter(Boolean);
  }
  function clearListPress() {
    if (LIST_DRAG.timer) clearTimeout(LIST_DRAG.timer);
    LIST_DRAG.timer = 0;
    LIST_DRAG.press = null;
  }
  function beginListDrag(press) {
    if (!press || LIST_DRAG.active || !document.body.contains(press.el)) return;
    const el = press.el, r = el.getBoundingClientRect();
    const ghost = el.cloneNode(true);
    ghost.classList.add("dragghost", "listdragghost");
    ghost.classList.remove("dragging", "drop");
    ghost.removeAttribute("data-act");
    ghost.removeAttribute("data-id");
    ghost.removeAttribute("data-team");
    ghost.setAttribute("aria-hidden", "true");
    ghost.style.width = r.width + "px";
    ghost.style.height = r.height + "px";
    ghost.style.left = press.x + "px";
    ghost.style.top = press.y + "px";
    document.body.appendChild(ghost);
    el.classList.add("dragging");
    LIST_DRAG.press = null;
    LIST_DRAG.timer = 0;
    LIST_DRAG.active = {
      el, ghost, pointerId: press.pointerId, startOrder: listOrder(), x: press.x, y: press.y, scrollTimer: 0,
    };
    document.body.classList.add("lineup-list-dragging");
    LIST_DRAG.active.scrollTimer = setInterval(() => {
      const a = LIST_DRAG.active;
      if (!a) return;
      const edge = 76;
      let dy = 0;
      if (a.y < edge) dy = -5;
      else if (a.y > innerHeight - edge) dy = 5;
      if (!dy) return;
      window.scrollBy(0, dy);
      moveListCardAt(a.x, a.y, a);
    }, 40);
  }
  function moveListCardAt(x, y, a) {
    const box = $("#lineList");
    if (!box || !a) return;
    const own = a.el.getBoundingClientRect();
    if (x >= own.left && x <= own.right && y >= own.top && y <= own.bottom) return;
    const cards = $$("#lineList .linecard").filter(el => el !== a.el);
    let target = null, before = true, best = Infinity;
    cards.forEach(el => {
      const r = el.getBoundingClientRect();
      const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
      const d = Math.hypot(x - cx, y - cy);
      if (d >= best) return;
      best = d;
      target = el;
      const sameRow = Math.abs(y - cy) < r.height * 0.42;
      before = sameRow ? x < cx : y < cy;
    });
    if (!target) return;
    const ref = before ? target : target.nextSibling;
    if (ref === a.el) return;
    if (before && a.el.nextElementSibling === target) return;
    if (!before && target.nextElementSibling === a.el) return;
    box.insertBefore(a.el, ref);
  }
  function cleanupListDrag() {
    const a = LIST_DRAG.active;
    if (a) {
      if (a.scrollTimer) clearInterval(a.scrollTimer);
      if (a.ghost && a.ghost.parentNode) a.ghost.parentNode.removeChild(a.ghost);
      if (a.el) a.el.classList.remove("dragging");
    }
    LIST_DRAG.active = null;
    document.body.classList.remove("lineup-list-dragging");
    clearListPress();
  }
  async function saveListOrder(order, prev) {
    L.index.order = order;
    if (!M.state.online) {
      L.index.order = prev;
      paintList();
      M.toast("未连接本地服务，无法保存排序");
      return;
    }
    const body = {
      schema: "seer-lineups-index/1", order, selected: L.index.selected || "",
      updated_at: new Date().toISOString(),
    };
    const payload = typeof M.bridgeStamp === "function" ? await M.bridgeStamp(body) : body;
    M.Bridge.post("/api/lineups-index", payload).then(() => {
      M.toast("阵容顺序已保存");
    }).catch(e => {
      if ((L.index.order || []).join("|") === order.join("|")) {
        L.index.order = prev;
        paintList();
      }
      M.toast("排序保存失败：" + (e.message || e));
    });
  }
  function endListDrag(drop) {
    const a = LIST_DRAG.active;
    if (!a) { clearListPress(); return; }
    const prev = a.startOrder;
    const order = listOrder();
    const changed = order.join("|") !== prev.join("|");
    cleanupListDrag();
    LIST_DRAG.suppressUntil = performance.now() + 450;
    if (!drop) { paintList(); return; }
    if (changed) saveListOrder(order, prev);
  }
  function bindListDrag() {
    document.addEventListener("pointerdown", e => {
      if (e.pointerType === "mouse" && e.button !== 0) return;
      if (LIST_DRAG.active || !location.hash.startsWith("#/lineups")) return;
      const el = e.target.closest && e.target.closest("#lineList .linecard");
      if (!el) return;
      clearListPress();
      const press = { el, x: e.clientX, y: e.clientY, pointerId: e.pointerId };
      LIST_DRAG.press = press;
      LIST_DRAG.timer = setTimeout(() => {
        if (LIST_DRAG.press === press) beginListDrag(press);
      }, 260);
    }, { passive: true });

    document.addEventListener("pointermove", e => {
      if (LIST_DRAG.active) {
        const a = LIST_DRAG.active;
        if (e.pointerId !== a.pointerId) return;
        e.preventDefault();
        a.x = e.clientX;
        a.y = e.clientY;
        a.ghost.style.left = e.clientX + "px";
        a.ghost.style.top = e.clientY + "px";
        moveListCardAt(e.clientX, e.clientY, a);
        return;
      }
      const p = LIST_DRAG.press;
      if (!p || p.pointerId !== e.pointerId) return;
      if (Math.hypot(e.clientX - p.x, e.clientY - p.y) > 9) clearListPress();
    }, { passive: false });

    document.addEventListener("pointerup", e => {
      if (LIST_DRAG.active) {
        if (e.pointerId !== LIST_DRAG.active.pointerId) return;
        e.preventDefault();
        endListDrag(true);
        return;
      }
      const p = LIST_DRAG.press;
      if (p && p.pointerId === e.pointerId) clearListPress();
    });

    document.addEventListener("pointercancel", e => {
      if (LIST_DRAG.active) {
        if (e.pointerId === LIST_DRAG.active.pointerId) endListDrag(false);
        return;
      }
      const p = LIST_DRAG.press;
      if (!p || p.pointerId === e.pointerId) clearListPress();
    });
    document.addEventListener("touchmove", e => { if (LIST_DRAG.active) e.preventDefault(); }, { passive: false });
    document.addEventListener("contextmenu", e => {
      if (e.target.closest && e.target.closest("#lineList .linecard")) e.preventDefault();
    });
  }

  function summaryHtml(c) {
    const items = [
      { label: "禁止", value: c.ban, bad: c.ban > 0 },
      { label: "2ban", value: `${c.ban2}/2`, bad: c.ban2 > 2 },
      { label: "3ban", value: `${c.ban3}/3`, bad: c.ban3 > 3 },
      { label: "竞技点", value: `${c.cost}/90`, tone: "cost", bad: c.cost > 90 },
      { label: "专家禁", value: c.expert, bad: c.expert > 0 },
    ];
    if (c.dup) items.push({ label: "重复", value: c.dup, bad: true });
    return `<div class="summary">${items.map(s => {
      const cls = ["it", s.tone, s.bad ? "bad" : ""].filter(Boolean).join(" ");
      return `<span class="${cls}">${s.label} <b>${s.value}</b></span>`;
    }).join("")}</div>`;
  }

  function workOf(team) {
    if (!team) return null;
    return {
      id: String(team.id), name: team.name, file: team.file,
      slots: Array.from({ length: MAIN_COUNT }, (_, i) => (team.slots || [])[i] || null),
      bench: Array.from({ length: BENCH_COUNT }, (_, i) => (team.bench || [])[i] || null),
    };
  }

  function lineupPayload(w) {
    return {
      schema: "seer-lineup/1",
      id: String(w.id), name: w.name,
      slots: Array.from({ length: MAIN_COUNT }, (_, i) => (w.slots || [])[i] || null),
      bench: Array.from({ length: BENCH_COUNT }, (_, i) => (w.bench || [])[i] || null),
      updated_at: new Date().toISOString(),
    };
  }

  function detailHtml(w) {
    const c = counts(w);
    return `
      ${summaryHtml(c)}
      <div class="slotlabel"><span>主位阵容</span></div>
      <div class="slots">${w.slots.map((id, i) => slotHtml(id, i, false)).join("")}</div>
      <div class="benchlabel"><span>替补席</span></div>
      <div class="bench">${w.bench.map((id, i) => slotHtml(id, i, true)).join("")}</div>
      ${lineupGuideHtml()}
      <div class="bottomacts">
        <button class="btn block" type="button" data-act="line-import">导入</button>
        <button class="btn primary block" type="button" data-act="line-export">导出</button>
        <button class="btn block" type="button" data-act="line-rename">改名</button>
        <button class="btn block danger" type="button" data-act="line-delete">删除</button>
      </div>
    `;
  }

  /* 阵容说明：点「确认」后落盘不再显示（全局一次性，跨阵容、跨重启生效）。 */
  function lineupGuideAcked() {
    try { return localStorage.getItem(M.LS.lineupGuideAck) === "1"; } catch (e) { return false; }
  }
  function lineupGuideHtml() {
    if (lineupGuideAcked()) return "";
    return `<section class="sec" id="lineupGuide" style="margin-top:14px">
        <div class="sec-h"><h3>说明</h3><button class="btn sm" type="button" data-act="line-guide-ok" aria-label="确认说明，不再显示">确认</button></div>
        <div class="notebox" style="font-size:12px">点空位选精灵，点已有精灵可查看详情 / 更换位置 / 删除；长按卡片可拖动换位或放入空位，拖到屏幕底部中间的垃圾桶可移除。改动会即时保存。</div>
      </section>`;
  }

  function parseImportedLineup(data, filename) {
    const raw = (data && typeof data === "object") ? (data.team && typeof data.team === "object" ? data.team : data) : null;
    if (!raw) throw new Error("不是有效的阵容文件");
    const slots = Array.isArray(raw.slots) ? raw.slots : [];
    const bench = Array.isArray(raw.bench) ? raw.bench : [];
    if (!raw.name && !slots.some(Boolean) && !bench.some(Boolean)) throw new Error("文件里没有阵容数据");
    const name = String(raw.name || String(filename || "").replace(/\.json$/i, "") || "导入阵容").trim().slice(0, 24) || "导入阵容";
    const id = String(raw.id || "").replace(/[\\/:*?"<>|\r\n\t]+/g, "_").trim().slice(0, 40);
    return {
      id, name,
      slots: Array.from({ length: MAIN_COUNT }, (_, i) => (slots[i] == null || slots[i] === "" ? null : String(slots[i]))),
      bench: Array.from({ length: BENCH_COUNT }, (_, i) => (bench[i] == null || bench[i] === "" ? null : String(bench[i]))),
    };
  }

  function paintDetail(fromNode) {
    dropStaleEdits();
    const w = L.work;
    if (!w) return;
    const twoTeams = L.teams.length > 1;
    w.file = L.file || (w.id + ".json");
    // 预加载当前及相邻阵容头像，滑动预览出现时直接可用
    preloadWork(w);
    preloadWork(neighborWork(1));
    preloadWork(neighborWork(-1));
    M.setBar({
      title: w.name || "未命名阵容",
      nav: { prev: "line-prev", next: "line-next", prevDisabled: !twoTeams, nextDisabled: !twoTeams },
    });
    const view = $("#view");
    if (fromNode && fromNode.isConnected) {
      view.replaceChildren(...fromNode.childNodes);
      fromNode.remove();
    } else {
      view.innerHTML = detailHtml(w);
    }
  }

  function setSlot(bench, idx, id) {
    const w = L.work;
    if (!w) return;
    if (bench) w.bench[idx] = id; else w.slots[idx] = id;
    paintDetail();
    queueSave(false);
  }

  let saveChain = Promise.resolve();
  function queueSave(showToast) {
    const w = L.work;
    if (!w) return saveChain;
    const file = L.file || (w.id + ".json");
    const snap = { id: w.id, name: w.name, slots: w.slots.slice(), bench: w.bench.slice() };
    saveChain = saveChain.then(() => save(snap, file, showToast)).catch(() => { });
    return saveChain;
  }

  async function save(w, file, showToast) {
    if (!w) return false;
    file = file || (w.id + ".json");
    if (!M.state.online) {
      M.toast("未连接本地服务，无法保存");
      return false;
    }
    const body = lineupPayload(w);
    const stamped = typeof M.bridgeStamp === "function" ? await M.bridgeStamp(body) : body;
    try {
      await M.Bridge.post("/api/lineup/" + encodeURIComponent(file), stamped);
      const order = (L.index.order || []).slice();
      // 已有阵容保持用户在列表里拖出来的位置；只有新阵容才插到最前。
      if (!order.includes(w.id)) order.unshift(w.id);
      L.index.order = order;
      L.index.selected = w.id;
      const indexBody = { schema: "seer-lineups-index/1", order, selected: w.id, updated_at: new Date().toISOString() };
      const indexPayload = typeof M.bridgeStamp === "function" ? await M.bridgeStamp(indexBody) : indexBody;
      await M.Bridge.post("/api/lineups-index", indexPayload);
      const t = L.teams.find(x => x.id === w.id);
      if (t) { t.name = w.name; t.slots = w.slots; t.bench = w.bench; t.updated_at = body.updated_at; t.file = file; }
      if (showToast) M.toast("阵容已保存");
      return true;
    } catch (e) {
      M.toast("保存失败：" + (e.message || e));
      return false;
    }
  }

  /* ---------- 选精灵 ---------- */
  const PICK = { flt: null, render: null, pool: null, useLib: false, onlyOwned: false, notAdded: false };
  const PICK_NS = { filter: "line-filter", sort: "line-sort", expert: "line-expert", reset: "line-reset" };

  function openPicker(bench, idx) {
    let q = "";
    // 7/8/17. 阵容选人与图鉴共用同一套筛选条和筛选页，不再在弹层里内嵌属性面板。
    const flt = { attrs: [], roles: [], soul: [], soulText: "", soulMode: "any", peak: "", expert: "", cost: "", order: "desc", strict: M.prefs.getAttrStrict() };
    const whReady = !!(M.hasWarehouse && M.hasWarehouse());
    const chipHtml = () => {
      const whHint = M.HINT_WAREHOUSE;
      const owned = `<button class="chip${PICK.onlyOwned ? " on" : ""}${whReady ? "" : " off"}" type="button" data-act="line-owned-only" id="lineOwnedChip"
        aria-pressed="${PICK.onlyOwned ? "true" : "false"}"${whReady ? "" : ` aria-disabled="true" title="${whHint}"`}>仅拥有</button>`;
      const added = `<button class="chip${PICK.notAdded ? " on" : ""}" type="button" data-act="line-not-added" id="lineNotAddedChip" aria-pressed="${PICK.notAdded ? "true" : "false"}">未添加</button>`;
      return `${owned}${added}<button class="chip${PICK.useLib ? " on" : ""}" type="button" data-act="line-lib" id="lineLibChip">含全量库</button>${M.chipBarHtml(flt, PICK_NS)}`;
    };
    const body = `
      <div class="linepicktop">
        <div class="sheetsrch"><div class="searchbox">${M.ICONS.search}<input id="lq" placeholder="搜索精灵 / 魂印 / 技能 / 效果 / 定位"></div></div>
        <div class="chipbar pickbar" id="lineChips">${chipHtml()}</div>
        <div class="fltinfo" id="lattrInfo"></div>
      </div>
      <div id="lpBody" class="spgrid sedpickgrid" style="--spcols:${M.pickCols()}"></div>`;
    let bindSearch = () => { };
    M.openSheet({
      title: bench ? "选择替补" : "选择主位精灵", body,
      beforeClose() { PICK.onlyOwned = false; PICK.notAdded = false; },
      onMount() { bindSearch(); },
    });

    const pool = () => {
      if (PICK.useLib) return M.allFullIds().map(k => eff(k)).filter(Boolean);
      return M.allIds().map(k => eff(k)).filter(Boolean);
    };
    const paint = () => {
      const box = $("#lpBody");
      if (!box || !M.isSheetOpen()) return;
      const rows = M.filterSpiritList(pool(), Object.assign({ q, owned: PICK.onlyOwned }, flt));
      const addedSet = new Set([...(L.work ? L.work.slots : []), ...(L.work ? L.work.bench : [])].filter(Boolean).map(String));
      const visible = PICK.notAdded ? rows.filter(n => !addedSet.has(String(n.id != null ? n.id : n.k))) : rows;
      const info = $("#lattrInfo");
      if (info) info.textContent = `${visible.length} 只`;
      const chips = $("#lineChips");
      if (chips) chips.innerHTML = chipHtml();
      box.innerHTML = (visible.map(n => {
        const id = n.id != null ? n.id : n.k;
        return M.spiritPickCard(n, { attrs: `data-act="lp-pick" data-id="${esc(id)}"` });
      }).join("") || '<div class="empty" style="grid-column:1/-1">没有匹配的精灵</div>');
    };
    PICK.flt = flt; PICK.render = paint; PICK.pool = pool;
    PICK.bench = bench; PICK.idx = idx;
    paint();
    let timer = 0;
    bindSearch = () => {
      const inp = $("#lq");
      if (!inp) return;
      inp.addEventListener("input", () => {
        q = inp.value;
        clearTimeout(timer);
        timer = setTimeout(paint, 100);
      });
    };
    bindSearch();
  }

  M.on("line-filter", btn => {
    if (!PICK.flt) return;
    M.openSectionFilter(btn && btn.dataset ? btn.dataset.section : "", PICK.flt, {
      title: "筛选精灵",
      nodes: PICK.pool ? PICK.pool() : [],
      onApply: PICK.render,
    });
  });
  M.on("line-sort", () => {
    if (!PICK.flt) return;
    PICK.flt.order = PICK.flt.order === "asc" ? "desc" : "asc";
    if (PICK.render) PICK.render();
  });
  M.on("line-expert", () => {
    if (!PICK.flt) return;
    PICK.flt.expert = PICK.flt.expert === "no" ? "" : "no";
    if (PICK.render) PICK.render();
  });
  M.on("line-reset", () => {
    if (!PICK.flt) return;
    Object.assign(PICK.flt, { attrs: [], roles: [], soul: [], soulText: "", soulMode: "any", peak: "", expert: "", cost: "", order: "desc" });
    if (PICK.render) PICK.render();
  });
  M.on("line-lib", () => {
    if (!PICK.flt) return;
    if (M.state.library) {
      PICK.useLib = !PICK.useLib;
      if (PICK.render) PICK.render();
      return;
    }
    M.toast("正在加载全量库…");
    M.loadLibrary().then(() => {
      PICK.useLib = true;
      if (M.isSheetOpen() && PICK.render) PICK.render();
    }).catch(e => M.toast("加载失败：" + (e.message || e)));
  });
  M.on("line-owned-only", () => {
    if (!PICK.flt) return;
    if (!(M.hasWarehouse && M.hasWarehouse())) {
      if (M.showWarehouseGuide) M.showWarehouseGuide();
      return;
    }
    PICK.onlyOwned = !PICK.onlyOwned;
    if (PICK.render) PICK.render();
  });
  M.on("line-not-added", () => {
    if (!PICK.flt) return;
    PICK.notAdded = !PICK.notAdded;
    if (PICK.render) PICK.render();
  });
  M.on("lp-pick", btn => {
    const id = String(btn.dataset.id);
    // 全量库条目加入阵容前同步进 PVP 库，保证阵容里的 id 有详情可看、也能从图鉴管理
    if (PICK.useLib && M.addToPvp(id)) M.Bridge.save().catch(() => { });
    const bench = PICK.bench, idx = PICK.idx;
    M.closeSheet();
    setSlot(bench, idx, id);
  });

  function openSlotActions(bench, idx, id) {
    const n = eff(id);
    M.openSheet({
      title: n ? n.name : "空位",
      body: `<div class="picklist">
        <button class="pick" type="button" data-act="la-view" data-id="${esc(id)}"><span class="nm">查看详情</span></button>
        <button class="pick" type="button" data-act="la-swap" data-bench="${bench ? 1 : 0}" data-i="${idx}"><span class="nm">更换位置</span></button>
        <button class="pick" type="button" data-act="la-clear" data-bench="${bench ? 1 : 0}" data-i="${idx}"><span class="nm" style="color:var(--red)">删除</span></button>
      </div>`,
      foot: `<button class="btn block ghost" type="button" data-act="sheet-close">取消</button>`,
    });
  }

  /* ---------- 新建 / 改名 / 删除 ---------- */

  function goTeam(dir) {
    const ordered = orderedTeams();
    if (ordered.length < 2) return;
    const cur = ordered.findIndex(t => String(t.id) === String(L.work && L.work.id));
    const base = cur < 0 ? 0 : cur;
    const next = ordered[(base + dir + ordered.length) % ordered.length];
    if (next) M.navigate("/lineup/" + encodeURIComponent(next.id));
  }

  M.on("line-open", btn => {
    if (performance.now() < LIST_DRAG.suppressUntil) return;
    const id = btn && btn.dataset.id;
    if (id) M.navigate("/lineup/" + encodeURIComponent(id));
  });
  M.on("line-prev", () => goTeam(-1));
  M.on("line-next", () => goTeam(1));
  M.on("line-retry", async () => {
    const base = await M.Bridge.ping(true);
    if (!base) {
      M.toast("仍未发现本地服务");
    } else {
      L.error = "";
      await load(true);
    }
    M.render();
  });
  M.on("line-new", () => {
    if (!M.state.online) { M.toast("未连接本地服务，无法保存"); return; }
    const id = "m" + Date.now().toString(36);
    L.teams.push({ id, name: "", slots: Array(MAIN_COUNT).fill(null), bench: Array(BENCH_COUNT).fill(null), file: id + ".json", updated_at: new Date().toISOString() });
    L.work = { id, name: "", slots: Array(MAIN_COUNT).fill(null), bench: Array(BENCH_COUNT).fill(null) };
    L.file = id + ".json";
    M.navigate("/lineup/" + encodeURIComponent(id));
    // 进入详情后标题直接变成空输入框，马上聚焦唤起输入法；输入完成后才写盘。
    startRename();
  });
  M.on("line-slot", btn => {
    if (performance.now() < DRAG.suppressUntil) return;
    if (performance.now() < SWIPE.suppressUntil) return;
    const bench = btn.dataset.bench === "1", idx = Number(btn.dataset.i);
    const id = bench ? L.work.bench[idx] : L.work.slots[idx];
    if (id) openSlotActions(bench, idx, id);
    else openPicker(bench, idx);
  });
  // 18. 阵容详情页底部 + ：直接打开选精灵弹层，填进第一个空位（12 主位优先，其次替补）。
  M.on("lineup-add", () => {
    const w = L.work;
    if (!w) { M.navigate("/lineups"); return; }
    let idx = (w.slots || []).findIndex(x => !x);
    let bench = false;
    if (idx < 0) { idx = (w.bench || []).findIndex(x => !x); bench = true; }
    if (idx < 0) { M.toast(`主位 ${MAIN_COUNT} 格和替补 ${BENCH_COUNT} 格都满了，先腾一个位置`); return; }
    openPicker(bench, idx);
  });
  M.on("la-view", btn => { M.closeSheet(); M.navigate("/spirit/" + encodeURIComponent(btn.dataset.id)); });
  M.on("la-swap", btn => { M.closeSheet(); openPicker(btn.dataset.bench === "1", Number(btn.dataset.i)); });
  M.on("la-clear", btn => { M.closeSheet(); setSlot(btn.dataset.bench === "1", Number(btn.dataset.i), null); });
  M.on("line-import", async () => {
    if (!L.loaded && M.state.online) await load();
    if (!L.loaded) { M.toast("阵容列表尚未读取成功，请先重试", 3200); return; }
    let picked = null;
    try { picked = await M.pickJsonFile(); } catch (e) { M.toast("导入失败：" + ((e && e.message) || e), 3600); return; }
    if (!picked) return;
    let item;
    try { item = parseImportedLineup(picked.data, picked.name); }
    catch (e) { M.toast("导入失败：" + ((e && e.message) || e), 3600); return; }
    if (!M.state.online) { M.toast("未连接本地服务，无法导入", 3200); return; }
    const id = item.id || ("m" + Date.now().toString(36));
    const exist = L.teams.find(t => String(t.id) === id);
    if (exist) {
      const ok = await M.confirmBox("导入阵容", `已有同 ID 阵容「${exist.name}」，用导入的文件覆盖它？`, "覆盖");
      if (!ok) return;
    }
    const file = (exist && exist.file) || (id + ".json");
    const w = { id, name: item.name, slots: item.slots, bench: item.bench };
    try {
      const body = lineupPayload(w);
      const stamped = typeof M.bridgeStamp === "function" ? await M.bridgeStamp(body) : body;
      await M.Bridge.post("/api/lineup/" + encodeURIComponent(file), stamped);
      const entry = { id, name: w.name, slots: w.slots, bench: w.bench, file, updated_at: body.updated_at };
      const at = L.teams.findIndex(t => String(t.id) === id);
      if (at >= 0) Object.assign(L.teams[at], entry); else L.teams.push(entry);
      const order = (L.index.order || []).slice();
      if (!order.includes(id)) order.unshift(id);
      L.index.order = order;
      L.index.selected = id;
      const indexBody = { schema: "seer-lineups-index/1", order, selected: id, updated_at: new Date().toISOString() };
      const indexPayload = typeof M.bridgeStamp === "function" ? await M.bridgeStamp(indexBody) : indexBody;
      await M.Bridge.post("/api/lineups-index", indexPayload).catch(() => { });
      L.work = null;
      M.toast("已导入阵容：" + w.name, 3200);
      M.navigate("/lineup/" + encodeURIComponent(id));
    } catch (e) { M.toast("导入失败：" + ((e && e.message) || e), 3600); }
  });
  M.on("line-export", () => {
    const w = L.work;
    if (!w) return;
    try {
      const file = M.jsonExportName(L.file || w.file || w.id, "阵容");
      const res = M.exportJsonFile(file, lineupPayload(w));
      M.toast(res.native ? `已导出：${res.path}` : `已开始下载：${res.filename}`, 3600);
    } catch (e) { M.toast("导出失败：" + ((e && e.message) || e), 3600); }
  });
  let RENAME = null;
  // 编辑句柄若指向已被重绘分离出文档的节点（WebView blur 未必派发），先判失效并重置，避免下次点击卡在分离节点的 focus 分支。
  function dropStaleEdits() {
    if (RENAME && (!RENAME.input || !RENAME.input.isConnected)) {
      RENAME = null;
      M.state.lineupRename = "";
      M.syncTabs();
    }
  }
  function startRename() {
    const w = L.work;
    if (!w) return;
    if (RENAME && RENAME.input && RENAME.input.isConnected) { RENAME.input.focus(); RENAME.input.select(); return; }
    RENAME = null;
    const h2 = $("#appbar .barnav h2");
    if (!h2) return;
    const input = document.createElement("input");
    input.className = "barnameinput";
    input.type = "text";
    input.value = w.name;
    input.maxLength = 24;
    input.placeholder = "阵容名称";
    input.autocomplete = "off";
    input.setAttribute("enterkeyhint", "done");
    input.setAttribute("aria-label", "阵容名称");
    h2.replaceWith(input);
    const finish = commit => {
      if (!RENAME || RENAME.input !== input || !RENAME.input.isConnected) return;
      RENAME = null;
      M.state.lineupRename = "";
      M.syncTabs();
      const v = input.value.trim();
      if (commit && !v) M.toast("名称不能为空");
      if (commit && v && v !== w.name) {
        w.name = v;
        paintDetail();
        queueSave(true);
        return;
      }
      paintDetail();
    };
    RENAME = { input, finish };
    // 顶部内联起名/改名期间，底部「+」变成绿色「✓」（与精灵详情编辑态同一套图标/样式），点击即输入完成。
    M.state.lineupRename = String(w.id);
    M.syncTabs();
    input.addEventListener("keydown", e => {
      if (e.isComposing) return;
      if (e.key === "Enter") { e.preventDefault(); finish(true); }
      else if (e.key === "Escape") { e.preventDefault(); finish(false); }
    });
    input.addEventListener("blur", () => finish(true));
    input.focus();
    input.select();
  }
  M.on("line-rename", startRename);
  M.on("line-rename-ok", () => { if (RENAME && RENAME.finish) RENAME.finish(true); });
  M.on("line-guide-ok", () => {
    try { localStorage.setItem(M.LS.lineupGuideAck, "1"); } catch (e) { }
    const sec = $("#lineupGuide");
    if (sec) sec.remove();
  });
  M.on("line-search", openLineSearch);
  M.on("line-search-clear", () => {
    L.searchQ = "";
    paintList();
    syncLineFab();
  });
  M.on("line-delete", async () => {
    const ok = await M.confirmBox("删除阵容", `确定删除「${L.work.name}」？删除后不能撤销。`, "删除");
    if (!ok) return;
    try {
      const delPayload = typeof M.bridgeStamp === "function" ? await M.bridgeStamp({}) : {};
      await M.Bridge.post("/api/lineup-delete/" + encodeURIComponent(L.file || (L.work.id + ".json")), delPayload);
      const order = (L.index.order || []).filter(x => x !== L.work.id);
      L.index.order = order;
      // 11. 删掉当前阵容后，本地也要把「当前」挪到剩下的第一套，列表的框和文字高亮才跟着走。
      const wasCurrent = L.index.selected === L.work.id;
      if (wasCurrent) L.index.selected = order[0] || "";
      const indexBody = {
        schema: "seer-lineups-index/1", order,
        selected: L.index.selected || "",
        updated_at: new Date().toISOString(),
      };
      const indexPayload = typeof M.bridgeStamp === "function" ? await M.bridgeStamp(indexBody) : indexBody;
      await M.Bridge.post("/api/lineups-index", indexPayload).catch(() => { });
      L.teams = L.teams.filter(t => t.id !== L.work.id);
      L.work = null;
      M.toast("阵容已删除");
      M.navigate("/lineups", { replace: true });
    } catch (e) { M.toast("删除失败：" + (e.message || e)); }
  });

  async function addDraggedSpirit(teamId, spiritId) {
    if (!M.state.online) { M.toast("未连接本地服务，无法加入阵容"); return false; }
    if (!L.loaded) await load();
    const team = L.teams.find(t => String(t.id) === String(teamId));
    if (!team) { M.toast("阵容不存在或已被删除"); return false; }
    const slots = Array.from({ length: MAIN_COUNT }, (_, i) => (team.slots || [])[i] || null);
    const bench = Array.from({ length: BENCH_COUNT }, (_, i) => (team.bench || [])[i] || null);
    let benchTarget = false;
    let idx = slots.findIndex(x => !x);
    if (idx < 0) {
      idx = bench.findIndex(x => !x);
      benchTarget = true;
    }
    if (idx < 0) { M.toast(`「${team.name}」没有空位`); return false; }
    if (benchTarget) bench[idx] = spiritId; else slots[idx] = spiritId;
    const ok = await save({ id: team.id, name: team.name, slots, bench }, team.file || (team.id + ".json"), false);
    if (!ok) return false;
    if (L.work && String(L.work.id) === String(team.id)) {
      L.work.slots = slots;
      L.work.bench = bench;
      if (location.hash.startsWith("#/lineup/")) paintDetail();
    }
    if (location.hash.startsWith("#/lineups")) paintList();
    M.toast(`已加入「${team.name}」${benchTarget ? "替补" : "主位"} ${idx + 1}`);
    return true;
  }
  M.lineupAddDraggedSpirit = addDraggedSpirit;
  // 仓库同步 / 外部改写 seerdata/lineups 后让内存缓存重新读盘，避免旧缓存覆盖新数据。
  M.reloadLineups = async function () {
    if (!M.state.bridge) return false;
    if (L.loading) {
      for (let i = 0; i < 40 && L.loading; i++) await new Promise(r => setTimeout(r, 50));
    }
    L.loaded = false;
    L.error = "";
    L.work = null;
    L.file = "";
    await load(true);
    return L.loaded;
  };

  bindDrag();
  bindListDrag();
  bindSwipe();
  M.route(/^\/lineups?(\/.*)?$/, page);
  // 离开阵容页时丢弃已分离的编辑句柄，避免下次进入复用残留引用。
  M.onLeave((from) => { if (/^\/lineups?(\/.*)?$/.test(from || "")) dropStaleEdits(); });
})();
