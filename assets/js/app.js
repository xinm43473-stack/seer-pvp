/* 启动：连接本地服务 → 合并 state → 渲染路由；底部 Tab 导航 */
(function () {
  "use strict";
  const M = window.M;
  const { $, $$, esc } = M;
  const STALE_AFTER_SECONDS = 180;
  const REMIND_AFTER_MS = 30 * 60 * 1000;
  // 精灵资料自动检测：进入程序后延迟一小段再查（不和首屏渲染抢资源）；回到前台距上次检测超过该间隔才复查。
  const SPIRIT_CHECK_DELAY_MS = 1500;
  const SPIRIT_RECHECK_MS = 10 * 60 * 1000;

  function bindTabs() {
    // 阵容详情页顶部正在输入阵容名时，底部「+」是「✓」：点它就视为输入完成。
    // 触摸点击时输入框的 blur 会先于 click 提交命名并还原「+」，所以在 pointerdown 先记下这次按下属于「✓」，
    // 随后的 click 只收口命名、不触发「往阵容里加精灵」。
    let addRenamePress = false;
    const addTab = document.querySelector('#tabbar .tab[data-tab="add"]');
    if (addTab) {
      addTab.addEventListener("pointerdown", () => { addRenamePress = !!M.state.lineupRename; });
      addTab.addEventListener("pointercancel", () => { addRenamePress = false; });
    }
    $$("#tabbar .tab").forEach(btn => {
      btn.addEventListener("click", () => {
        const t = btn.dataset.tab;
        if (t === "add") {
          const path = M.parseHash();
          // 设置页底部 + 改为加入 QQ 群弹窗，不再触发图鉴的全量库 / PVP 库切换
          if (path === "/more") {
            const fn = M.actions["more-qq-group"];
            if (typeof fn === "function") fn();
            return;
          }
          // 9. 精灵详情页底部按钮已换成铅笔「编辑」：整页进入/退出内联编辑模式
          if (/^\/spirit\//.test(path)) {
            const id = path.replace(/^\/spirit\//, "").split("?")[0];
            if (typeof M.openEditor === "function") M.openEditor(id);
            return;
          }
          // 阵容详情页起名 / 改名中：底部是「✓」，点击视为输入完成阵容名
          if (/^\/lineup\//.test(path) && (addRenamePress || M.state.lineupRename)) {
            addRenamePress = false;
            const done = M.actions["line-rename-ok"];
            if (typeof done === "function") done();
            return;
          }
          // 18. 具体阵容页底部按钮仍是「往阵容里加精灵」（自动填第一个空位）；阵容列表页仍是新建阵容
          const action = /^\/lineup\/.+/.test(path)
            ? "lineup-add"
            : path.startsWith("/lineup")
              ? "line-new"
              : path.startsWith("/system")
                ? "sys-new"
                : "list-toggle-lib";
          const fn = M.actions[action];
          if (typeof fn === "function") fn();
          else if (action === "lineup-add") M.navigate("/lineups");
          else if (action !== "list-toggle-lib") M.navigate("/list");
          return;
        }
        const path = t === "list" ? "/list" : t === "systems" ? "/systems" : t === "lineups" ? "/lineups" : "/more";
        if (M.parseHash() === path) window.scrollTo({ top: 0, behavior: "smooth" });
        else M.navigate(path);
      });
    });
  }

  // 桥是否具备 rebuild 能力位：仅桌面预览桥（Python state_bridge.py）声明；
  // APK 的 Java 桥 /api/rebuild 恒 400 且不返回该能力位，入口需按此位门控。
  function bridgeHasRebuild() {
    return M.hasBridgeFeature("rebuild");
  }

  // /api/rebuild 由 state_bridge.py 提供（内部调用 tools/build_data.py 重建手机数据），
  // 单服务下页面与接口同源，仍按当前页面来源 location.origin 发请求。
  async function rebuildMobileData() {
    if (!bridgeHasRebuild()) throw new Error("当前服务端不支持更新资料（仅桌面预览桥可用）");
    const origin = location.origin;
    if (!/^https?:\/\//.test(origin)) throw new Error("预览页未通过本地服务打开");
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 15000);
    let res;
    try {
      res = await fetch(origin + "/api/rebuild", {
        method: "POST", cache: "no-store", signal: ctrl.signal,
        headers: { "Content-Type": "text/plain;charset=UTF-8" },
        body: "{}"
      });
    } finally { clearTimeout(timer); }
    let doc = {};
    try { doc = await res.json(); } catch (e) { }
    if (!res.ok || !doc || doc.ok !== true) {
      throw new Error((doc && doc.error) || ("HTTP " + res.status));
    }
    return doc;
  }

  function showUpdateDialog(info) {
    if (document.getElementById("updBox")) return;
    const box = document.createElement("div");
    box.id = "updBox";
    box.className = "updbox";
    box.innerHTML = `<div class="updcard" role="dialog" aria-modal="true" aria-labelledby="updTitle">
      <h3 id="updTitle">更新资料</h3>
      <p>检测到主站页面有新资料，手机端数据还是旧版本。现在同步后页面会自动刷新。</p>
      <div class="updmeta">页面 ${M.fmtDate(info.pageMtime * 1000)}<br>本地 ${M.fmtDate(info.dataMtime * 1000)}</div>
      <div class="updbtns">
        <button class="btn ghost" type="button" data-upd="later">暂缓</button>
        <button class="btn primary" type="button" data-upd="now">确认</button>
      </div>
      <div class="upderr" hidden></div>
    </div>`;
    document.body.appendChild(box);
    document.body.style.overflow = "hidden";
    let offOverlay = null;
    const close = () => {
      if (!box.parentNode) { if (offOverlay) { const off = offOverlay; offOverlay = null; off(); } return; }
      box.remove();
      document.body.style.overflow = "";
      if (offOverlay) { const off = offOverlay; offOverlay = null; off(); }
    };
    offOverlay = M.pushOverlay(close);
    box.addEventListener("click", async e => {
      if (e.target === box) { close(); return; }
      const act = e.target.closest("[data-upd]");
      if (!act) return;
      if (act.dataset.upd === "later") {
        sessionStorage.setItem(M.LS.updateLater, String(Date.now()));
        close();
        return;
      }
      if (act.dataset.upd !== "now" || act.disabled) return;
      const buttons = box.querySelectorAll("[data-upd]");
      buttons.forEach(b => { b.disabled = true; });
      act.textContent = "正在更新…";
      const errBox = box.querySelector(".upderr");
      try {
        await rebuildMobileData();
        act.textContent = "更新完成，刷新中…";
        setTimeout(() => location.reload(), 300);
      } catch (err) {
        buttons.forEach(b => { b.disabled = false; });
        act.textContent = "确认";
        if (errBox) {
          errBox.hidden = false;
          errBox.textContent = "更新失败：" + (err.message || "请确认预览服务已重启");
        }
      }
    });
  }

  /* ---------- 精灵资料自动检测：进入程序时后台查一次，有新精灵 / 待补全旧资料就弹窗要求更新 ---------- */
  let spiritAutoBusy = false;
  let spiritAutoDone = false;   // 本次页面生命周期内首次检测已结束
  let spiritAutoLastAt = 0;     // 上次检测完成时间（回前台复查的冷却基准）
  function spiritAutoPostponed() {
    try {
      const later = Number(localStorage.getItem(M.LS.spiritUpdateLater) || 0);
      return !!(later && Date.now() - later < REMIND_AFTER_MS);
    } catch (e) { return false; }
  }
  // 只读弹窗类状态：正在编辑 / 已开着弹层或其它启动弹窗时，不叠加打断（下次进入再提示）。
  function spiritAutoBlocked() {
    if (M.isSheetOpen()) return true;
    if (document.getElementById("updBox") || document.getElementById("spiritUpdBox")) return true;
    if (document.querySelector(".askbox")) return true;
    return false;
  }
  function spiritUpdateDetail(info) {
    const parts = [];
    const list = (info && info.newSpirits) || [];
    if (list.length) {
      const names = list.map(it => (it && it.name) || ("#" + (it && it.id)));
      const preview = names.slice(0, 4).join("、") + (names.length > 4 ? " 等" : "");
      parts.push(`新增 ${list.length} 只精灵（${preview}）`);
    }
    const repairs = (info && info.repairIds) || [];
    if (repairs.length) parts.push(`补全 ${repairs.length} 只旧精灵资料`);
    return parts.join("，");
  }
  function showSpiritUpdateDialog(info) {
    if (document.getElementById("spiritUpdBox") || document.getElementById("updBox")) return;
    const box = document.createElement("div");
    box.id = "spiritUpdBox";
    box.className = "updbox";
    const newCount = ((info && info.newSpirits) || []).length;
    const tip = newCount ? "更新后新精灵会加入全量库，默认不进入PVP库。" : "更新会补全这些精灵缺失的资料。";
    box.innerHTML = `<div class="updcard" role="dialog" aria-modal="true" aria-labelledby="spiritUpdTitle">
      <h3 id="spiritUpdTitle">更新精灵数据</h3>
      <p>检测到精灵资料有更新：${esc(spiritUpdateDetail(info))}。${esc(tip)}</p>
      <div class="updbtns">
        <button class="btn ghost" type="button" data-supd="later">暂缓</button>
        <button class="btn primary" type="button" data-supd="now">立即更新</button>
      </div>
      <div class="upderr" hidden></div>
    </div>`;
    document.body.appendChild(box);
    document.body.style.overflow = "hidden";
    let offOverlay = null, busy = false;
    const markLater = () => { try { localStorage.setItem(M.LS.spiritUpdateLater, String(Date.now())); } catch (e) { } };
    const close = later => {
      if (later) markLater();
      if (box.parentNode) box.remove();
      document.body.style.overflow = "";
      if (offOverlay) { const off = offOverlay; offOverlay = null; off(); }
    };
    // 返回键 / 点遮罩 = 暂缓：记下时间，REMIND_AFTER_MS 内不再重复弹窗。
    offOverlay = M.pushOverlay(() => { if (!busy) close(true); });
    box.addEventListener("click", async e => {
      if (busy) return;
      if (e.target === box) { close(true); return; }
      const act = e.target.closest("[data-supd]");
      if (!act) return;
      if (act.dataset.supd === "later") { close(true); return; }
      if (act.dataset.supd !== "now" || act.disabled) return;
      busy = true;
      const buttons = box.querySelectorAll("[data-supd]");
      buttons.forEach(b => { b.disabled = true; });
      const setStep = msg => { act.textContent = String(msg || "更新中…").slice(0, 14); };
      act.textContent = "更新中…";
      const errBox = box.querySelector(".upderr");
      try {
        const out = await M.updateSpiritData(setStep);
        busy = false;
        try { localStorage.removeItem(M.LS.spiritUpdateLater); } catch (e2) { }
        close(false);
        M.render();
        M.toastSpiritUpdateResult(out);
      } catch (err) {
        busy = false;
        buttons.forEach(b => { b.disabled = false; });
        act.textContent = "立即更新";
        if (errBox) {
          errBox.hidden = false;
          errBox.textContent = "更新失败：" + ((err && err.message) || err);
        }
        // 注意：这里不能 M.render()——render 会 clearOverlays()，把出错提示弹窗一起关掉。
      }
    });
  }
  async function runSpiritAutoCheck() {
    if (spiritAutoBusy || spiritAutoPostponed()) return;
    if (typeof navigator !== "undefined" && navigator.onLine === false) return;
    if (spiritAutoBlocked()) return;
    if (!M || typeof M.checkSpiritUpdates !== "function") return;
    spiritAutoBusy = true;
    try {
      const info = await M.checkSpiritUpdates();
      spiritAutoLastAt = Date.now();
      if (!info || !info.hasUpdate) return;
      // 检测期间使用者可能自己点了更新或开了弹层：再判一次，不打扰。
      if (spiritAutoPostponed() || spiritAutoBlocked()) return;
      showSpiritUpdateDialog(info);
    } catch (e) {
      console.warn("精灵资料自动检测失败", e);
    } finally {
      spiritAutoBusy = false;
      spiritAutoDone = true;
    }
  }
  function scheduleSpiritAutoCheck() {
    setTimeout(() => { runSpiritAutoCheck(); }, SPIRIT_CHECK_DELAY_MS);
  }
  // 热启动（App 进程还在、从后台切回前台）同样算「进入程序」：距上次检测足够久且停在主页面时复查一次。
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "visible") return;
    if (!spiritAutoDone || spiritAutoBusy || spiritAutoPostponed()) return;
    if (Date.now() - spiritAutoLastAt < SPIRIT_RECHECK_MS) return;
    if (!/^\/(list|systems|lineups|more)$/.test(M.parseHash())) return;
    runSpiritAutoCheck();
  });

  /* 冷启动/从桌面图标重新打开时，地址栏或 WebView 可能还带着上次的 #/spirit/...。
     内部跳转、刷新、前进后退保留原路由；只有“新打开”才回到图鉴首页。 */
  function entryKind() {
    try {
      const nav = performance.getEntriesByType && performance.getEntriesByType("navigation")[0];
      if (nav && nav.type) return nav.type;
      const legacy = performance.navigation && performance.navigation.type;
      return legacy === 1 ? "reload" : legacy === 2 ? "back_forward" : "navigate";
    } catch (e) { return "navigate"; }
  }
  function initialRoute() {
    const hash = location.hash || "";
    const route = /^#\/[A-Za-z]/.test(hash) ? hash : "#/list";
    if (route === "#/list") return route;
    return entryKind() === "navigate" ? "#/list" : route;
  }

  function hideBoot() {
    const b = $("#boot");
    if (!b) return;
    b.classList.add("gone");
    setTimeout(() => { const x = $("#boot"); if (x) x.remove(); }, 480);
  }

  async function boot() {
    if (!window.SEER_CORE) {
      console.error("SEER_CORE 数据未加载：请确认打包/构建产物（tools/build_data.py）已生成数据文件");
      $("#bootText").textContent = "页面数据加载失败，请刷新重试";
      return;
    }
    M.initTheme()();
    if ("scrollRestoration" in history) history.scrollRestoration = "manual";
    try { history.replaceState({ app: 1 }, "", initialRoute()); } catch (e) { }
    bindTabs();

    const base = await M.Bridge.ping();
    if (base) {
      try {
        await M.Bridge.loadAll();
      } catch (e) { console.warn("读取 state 失败", e); }
      try {
        await M.loadSystemFiles();
      } catch (e) { console.warn("读取体系文件失败", e); }
      // 19/20：优先用手机上抓取/更新过的最新资料。
      try { await M.loadPeakOverride(); } catch (e) { }
      try { await M.loadSpiritUpdates(); } catch (e) { }
      // 28：有竞技点 / ban / 专家禁的精灵自动入库。
      try { M.autoLibFromPeak(); } catch (e) { }
      try {
        const pingCtrl = new AbortController();
        const pingTimer = setTimeout(() => pingCtrl.abort(), 2500);
        let ping;
        try {
          ping = await (await fetch(base + "/api/ping", { cache: "no-store", signal: pingCtrl.signal })).json();
        } finally { clearTimeout(pingTimer); }
        const pageMtime = Number(ping.page_mtime || 0);
        // DATA.built_at 是数据包构建时间（epoch 毫秒，由 tools/build_data.py 写入 data/core.js）；
        // build_id 是不透明构建号，不能当时间戳参与 mtime 比较。缺 built_at 时视为不陈旧（dataMtime=0，不弹窗）。
        const dataMtime = (M.DATA && typeof M.DATA.built_at === "number" && M.DATA.built_at > 0)
          ? M.DATA.built_at / 1000 : 0;
        // 仅桥具备 rebuild 能力位（桌面预览桥）才弹「更新资料」；APK Java 桥无 rebuild、无 page_mtime，永不触发。
        if (bridgeHasRebuild() && pageMtime && dataMtime && pageMtime - dataMtime > STALE_AFTER_SECONDS) {
          const later = Number(sessionStorage.getItem(M.LS.updateLater) || 0);
          if (!later || Date.now() - later > REMIND_AFTER_MS) {
            setTimeout(() => showUpdateDialog({ pageMtime, dataMtime }), 800);
          }
        }
      } catch (e) { }
    } else {
      try { await M.loadPeakOverride(); } catch (e) { }
      try { await M.loadSpiritUpdates(); } catch (e) { }
      try { M.autoLibFromPeak(); } catch (e) { }
      setTimeout(() => M.toast("离线预览：未连接本地服务，编辑与阵容不会写盘", 3600), 700);
    }

    // 全量库里的精灵/当前停留在全量库模式时，先加载全量库再渲染，避免先占位再闪一下。
    if (M.state.libMode === "full" || M.state.libraryAdds.some(id => !M.state.nodeMap.has(String(id)))) {
      try { await M.loadLibrary(); } catch (e) { console.warn("全量库加载失败", e); }
    }
    M.render();
    hideBoot();
    // 进入程序后自动检测精灵资料有没有更新；检测到就弹窗要求更新（暂缓后 REMIND_AFTER_MS 内不再弹）。
    scheduleSpiritAutoCheck();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
