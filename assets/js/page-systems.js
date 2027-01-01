/* 体系 · 列表与只读画布（精灵卡 / 技能卡 / 名词卡 / 连线 / 边备注） */
(function () {
  "use strict";
  const M = window.M;
  const { $, $$, esc, eff, avatarOf } = M;

  const FONT_LABELS = ["小", "标准", "大", "特大"];
  let canvasFont = M.canvasFontLevel();

  function page(path) {
    if (/^\/system\//.test(path)) return detail(path);
    list();
  }

  function canvasNodeCount(c) {
    return ((c && c.nodes) || []).length + ((c && c.skills) || []).length +
      ((c && c.terms) || []).length + ((c && c.notes) || []).length;
  }

  function list() {
    M.setBar({ bare: true });
    $("#view").innerHTML = `
      <div class="syslist" id="sysList"></div>
      <button class="searchfab${list.q ? " on" : ""}" id="sysSearchFab" type="button" data-act="sys-search" aria-label="搜索体系（长按可拖动）">${M.ICONS.search}<i class="dot"></i></button>
    `;
    paintRows();
    initSysSearchFab();
  }
  list.q = "";

  /* ---------- 列表搜索球：位置与拖动统一走 M.searchFab（与图鉴/阵容共享） ---------- */
  function initSysSearchFab() {
    M.searchFab.init($("#sysSearchFab"));
    syncSysSearchFab();
  }
  function syncSysSearchFab() {
    const fab = $("#sysSearchFab");
    if (fab) fab.classList.toggle("on", !!(list.q || ""));
  }
  function openSysSearch() {
    let input = null, clear = null, composing = false, timer = 0;
    const apply = () => {
      if (!input) return;
      list.q = input.value;
      paintRows();
      syncSysSearchFab();
      const count = $("#sysSearchCount");
      if (count) count.innerHTML = `命中 <b>${matchSystems().length}</b> 套`;
    };
    const body = `
      <div class="searchsheet">
        <div class="searchbox">
          ${M.ICONS.search}
          <input id="sysSearchInput" type="search" inputmode="search" autocomplete="off" enterkeyhint="search"
            placeholder="搜索体系名 / 体系正文 / 成员" value="${esc(list.q || "")}">
          <button class="clear" id="sysSearchClear" type="button" ${list.q ? "" : "hidden"} aria-label="清空">×</button>
        </div>
        <div class="searchhint">按体系名称、体系正文或组成 / 补位成员的精灵名搜索，输入时列表即时更新。</div>
        <div class="searchcount" id="sysSearchCount">命中 <b>${matchSystems().length}</b> 套</div>
      </div>`;
    M.openSheet({
      title: "搜索体系",
      body,
      foot: `<button class="btn block ghost" type="button" data-act="sys-search-reset">清空</button>
             <button class="btn block primary" type="button" data-act="sys-search-done">完成</button>`,
      beforeClose() { clearTimeout(timer); apply(); return true; },
      onMount() {
        input = $("#sysSearchInput");
        clear = $("#sysSearchClear");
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
        const reset = document.querySelector('#sheetFoot [data-act="sys-search-reset"]');
        const done = document.querySelector('#sheetFoot [data-act="sys-search-done"]');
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

  async function deleteSystem(s) {
    if (!s || !s.key) throw new Error("体系缺少 key");
    if (!M.state.online) throw new Error("未连接本地服务");
    const key = String(s.key);
    const file = M.state.systemFiles[key] || (M.sysFileName(key) + ".json");
    const payload = typeof M.bridgeStamp === "function" ? await M.bridgeStamp({}) : {};
    await M.Bridge.post("/api/system-delete/" + encodeURIComponent(file), payload);
    const at = M.SYSTEMS.findIndex(x => String(x.key) === key);
    if (at >= 0) M.SYSTEMS.splice(at, 1);
    delete M.state.systemFiles[key];
    return file;
  }
  M.deleteSystem = deleteSystem;

  M.on("sys-new", () => {
    if (!M.state.online) {
      M.toast("未连接本地服务，无法新建体系");
      return;
    }
    // 不再弹名称输入框：直接进入空白体系编辑器，名称为空并立即聚焦唤起输入法。
    if (typeof M.openNewSystemEditor === "function") {
      M.openNewSystemEditor();
      return;
    }
    M.toast("新建失败：编辑器尚未就绪");
  });

  function matchSystems() {
    const q = (list.q || "").trim().toLowerCase();
    if (!q) return M.SYSTEMS.slice();
    return M.SYSTEMS.filter(s => {
      const names = [s.name, s.key, ...(s.aliases || []), s.carrier,
        ...(s.core || []).map(id => (eff(id) || {}).name || ""),
        ...(s.support || []).map(id => (eff(id) || {}).name || "")]
        .join(" ").toLowerCase();
      return names.includes(q);
    });
  }

  function paintRows() {
    const q = (list.q || "").trim().toLowerCase();
    const rows = matchSystems();
    const box = $("#sysList");
    if (!box) return;
    const html = rows.map(s => {
      const ids = [...(s.core || []), ...(s.support || [])];
      const members = ids.map(id => eff(id)).filter(Boolean);
      return `<a class="sysrow" href="#/system/${encodeURIComponent(s.key)}" data-go="/system/${encodeURIComponent(s.key)}">
          <h3>${esc(s.name || s.key)}</h3>
          <div class="avs">${members.map(n => {
        const av = avatarOf(n);
        const avFb = av ? M.remoteOf(n, "avatar") : "";
        return av
          ? `<img src="${esc(av)}"${avFb ? ` data-fb="${esc(avFb)}"` : ""} alt="${esc(n.name)}" data-alt="${esc(n.name)}" loading="lazy">`
          : `<span class="ph">${esc(n.name.slice(0, 1))}</span>`;
      }).join("")}</div>
        </a>`;
    }).join("");
    const addCard = rows.length && rows.length % 2 ? `<button class="sysaddcard" type="button" data-act="sys-new">
      <span>＋</span><b>新建体系</b></button>` : "";
    const emptyHtml = q
      ? `<div class="empty">没有匹配的体系<br><span style="font-size:11.5px">试试换个关键词，或清空搜索</span></div>
         <button class="btn block ghost" type="button" data-act="sys-search-clear" style="margin:10px 12px 0">清空搜索</button>`
      : `<div class="empty">还没有体系</div>`;
    box.innerHTML = html + addCard || emptyHtml;
  }

  function canvasBoxHtml() {
    return `<div class="canvasbox">
      <div class="canvastools"><span>双指缩放</span>
        <div class="zbtns">
          <button class="zbtn" type="button" data-act="sys-font" data-d="-1" aria-label="字号减小">A−</button>
          <button class="zbtn" type="button" data-act="sys-font" data-d="1" aria-label="字号增大">A＋</button>
          <button class="zbtn" type="button" data-act="sys-zoom" data-d="-1" aria-label="缩小">−</button>
          <button class="zbtn" type="button" data-act="sys-reset" aria-label="复位">⤢</button>
          <button class="zbtn" type="button" data-act="sys-zoom" data-d="1" aria-label="放大">＋</button>
        </div></div>
      <div class="syscanvas" id="sysCanvas"><div class="sysworld" id="sysWorld"></div></div>
    </div>`;
  }

  function detail(path) {
    const rest = path.replace(/^\/system\//, "");
    const cut = rest.indexOf("?");
    const key = cut >= 0 ? rest.slice(0, cut) : rest;
    const query = cut >= 0 ? rest.slice(cut + 1) : "";
    const canvasOnly = /(?:^|&)canvas=1(?:&|$)/.test(query);
    const s = M.systemByKey(key);
    view.item = s || null;
    if (!s) {
      M.setBar({ back: true, title: "没有这套体系", sub: "" });
      $("#view").innerHTML = `<div class="empty">数据里没有「${esc(key)}」</div>`;
      return;
    }
    const c = s.canvas || {};
    const nodeCount = canvasNodeCount(c);
    const hasCanvas = nodeCount > 0;
    if (canvasOnly) {
      M.setBar({
        back: true, title: s.name || s.key,
        sub: `体系画布 · ${nodeCount} 个节点`,
      });
      view.box = null; view.fitFn = null;
      $("#view").innerHTML = hasCanvas
        ? `<section class="sec"><div class="sec-h"><h3>体系画布</h3><span class="hint">${nodeCount} 个节点 · 可缩放</span></div>${canvasBoxHtml()}</section>`
        : `<section class="sec"><div class="sec-h"><h3>体系画布</h3></div><div class="empty" style="padding:16px 0">这套体系还没有画布坐标</div></section>`;
      if (hasCanvas) requestAnimationFrame(() => mountCanvas(s));
      return;
    }
    M.setBar({
      back: true, title: s.name || s.key,
      sub: `${(s.core || []).length + (s.support || []).length} 名成员`,
      actions: `<button class="baract" type="button" data-act="sys-edit" aria-label="编辑体系">${M.ICONS.edit}<span>编辑</span></button>`,
    });
    view.box = null; view.fitFn = null;
    const metaText = M.stripLinkNotes(s.section_note);
    const groups = [["core", "组成"], ["support", "补位"], ["counter", "被克制"]];
    $("#view").innerHTML = `
      ${groups.map(([g, label]) => {
      const ids = s[g] || [];
      if (!ids.length) return "";
      return `<section class="sec"><div class="sec-h"><h3>${label}</h3><span class="hint">${ids.length} 只</span></div>
          <div class="people">${ids.map(id => {
        const n = eff(id);
        if (!n) return "";
        const av = avatarOf(n);
        const avFb = av ? M.remoteOf(n, "avatar") : "";
        return `<button class="person" type="button" data-go="/spirit/${encodeURIComponent(id)}">
            ${av ? `<img src="${esc(av)}"${avFb ? ` data-fb="${esc(avFb)}"` : ""} alt="${esc(n.name)}" data-alt="${esc(n.name)}" loading="lazy">` : `<span class="ph">${esc(n.name.slice(0, 1))}</span>`}
            <span style="min-width:0"><span class="pn">${esc(n.name)}</span><span class="pi">${esc(id)}${n.attr ? " · " + esc(n.attr) : ""}</span></span></button>`;
      }).join("")}</div></section>`;
    }).join("")}
      ${hasCanvas ? `<details class="mapsec" id="sysMap" open>
        <summary><span>布局图</span><span class="hint">${nodeCount} 个节点 · 可缩放 ${M.ICONS.chevron}</span></summary>
        ${canvasBoxHtml()}
      </details>` : ""}
      ${!s.body && metaText ? `<div class="sysmeta">${md(metaText)}</div>` : ""}
      ${(s.warning_edges || []).length ? `<section class="sec"><div class="sec-h"><h3>警示关系</h3></div>
        <div class="rel">${s.warning_edges.map(w => `<div class="edge"><span class="arw">!</span><span class="note">${esc(typeof w === "string" ? w : (w.note || JSON.stringify(w)))}</span></div>`).join("")}</div></section>` : ""}
      ${(s.alternatives || []).length ? `<section class="sec"><div class="sec-h"><h3>备选 / 替代</h3></div>
        <div class="roles">${s.alternatives.map(a => `<span class="rolechip">${esc(typeof a === "string" ? a : (a.name || a.label || ""))}</span>`).join("")}</div></section>` : ""}
      ${s.body ? `<section class="sec"><div class="sec-h"><h3>体系正文</h3></div><div class="notebox" id="sysBody">${md(s.body)}</div></section>` : ""}
      <div class="bottomacts">
        <button class="btn block" type="button" data-act="sys-import">导入</button>
        <button class="btn primary block" type="button" data-act="sys-export">导出</button>
        <button class="btn block danger" type="button" data-act="sys-delete" data-key="${esc(s.key)}">删除</button>
      </div>
    `;
    if (hasCanvas) {
      const d = $("#sysMap");
      let mounted = false;
      const openNow = () => {
        if (!mounted) { mounted = true; mountCanvas(s); }
        else requestAnimationFrame(() => { if (view.fitFn) view.fitFn(); });
      };
      d.addEventListener("toggle", () => {
        if (d.open) openNow();
      });
      requestAnimationFrame(openNow);
    }
  }

  function md(text) {
    const lines = String(text || "").split(/\r?\n/);
    let out = "", inList = false;
    const close = () => { if (inList) { out += "</ul>"; inList = false; } };
    lines.forEach(line => {
      const t = line.trim();
      if (!t) { close(); return; }
      const h = t.match(/^(#{1,3})\s+(.*)$/);
      if (h) {
        close();
        out += `<div style="font-weight:700;font-size:${h[1].length === 1 ? 15 : 13.5}px;margin:10px 0 6px">${bold(h[2])}</div>`;
        return;
      }
      if (/^[-*]\s+/.test(t)) {
        if (!inList) { out += '<ul style="margin:4px 0 8px;padding-left:17px">'; inList = true; }
        out += `<li style="font-size:12.5px;line-height:1.75;color:var(--text-2)">${bold(t.replace(/^[-*]\s+/, ""))}</li>`;
        return;
      }
      close();
      out += `<p style="margin:6px 0;font-size:12.5px;line-height:1.8;color:var(--text-2)">${bold(t)}</p>`;
    });
    close();
    return out;
  }
  function bold(s) {
    return esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
  }

  /* ---------- 画布 ---------- */
  const view = { s: null, item: null, sc: 1, tx: 8, ty: 8, fit: 1, bound: null };

  function showTerm(name) {
    const info = M.termInfo(name);
    const desc = info.desc
      ? esc(info.desc).replace(/\r?\n/g, "<br>")
      : "该名词已保留在布局图中；当前词条库暂无文字解释。";
    M.openSheet({
      title: "名词解释",
      body: `<div class="termexplain">
        <div class="texname">${esc(name)}${info.cat ? `<span class="texcat">${esc(info.cat)}</span>` : ""}</div>
        <div class="texdesc">${desc}</div>
      </div>`,
    });
  }

  function mountCanvas(s) {
    const box = $("#sysCanvas"), world = $("#sysWorld");
    if (!box || !world) return;
    world.dataset.fs = String(canvasFont);
    const c = s.canvas || {};
    const model = M.systemCanvasModel(c, box.clientWidth || 360);
    const { pets, skills, terms, notes, W, H } = model;
    if (!pets.length && !skills.length && !terms.length && !notes.length) {
      world.innerHTML = '<div class="empty">这套体系还没有画布坐标</div>';
      return;
    }
    world.style.width = W + "px";
    world.style.height = H + "px";
    world.innerHTML = `<svg width="${W}" height="${H}"></svg>` +
      pets.map(p => `<div class="node pet" style="left:${p.x - p.w / 2}px;top:${p.y - p.h / 2}px;width:${p.w}px;height:${p.h}px" data-go="/spirit/${encodeURIComponent(p.id)}">
        ${M.avatarImg(p.node, { alt: p.node.name }) || `<span class="ph">${esc(p.node.name.slice(0, 1))}</span>`}
        <span class="nm">${esc(p.node.name)}</span></div>`).join("") +
      skills.map(k => {
        const owner = k.pet ? eff(k.pet) : null;
        return `<button class="node skill" type="button" data-act="sys-skill" data-key="${esc(k.key)}" title="${esc(k.name)}"
          aria-label="技能 ${esc(k.name)}，点击查看解释"
          style="left:${k.x}px;top:${k.y}px">
          <span class="skrow"><span class="nm">${esc(k.name)}</span>${owner ? `<span class="nownav">${M.avatarImg(owner, { alt: owner.name })}</span>` : ""}</span>
          <span class="skstat">${k.sk ? M.skillAttrIcons(k.sk) : ""}${k.stats.map(v => `<i>${esc(v)}</i>`).join("")}</span>
          ${k.sub ? `<span class="sksub">${esc(k.sub)}</span>` : ""}</button>`;
      }).join("") +
      terms.map(t => {
        const owner = t.owner ? eff(t.owner) : null;
        return `<button class="node term" type="button" data-term="${esc(t.name)}" title="点击查看名词解释"
        aria-label="专有名词 ${esc(t.name)}，点击查看解释"
        style="left:${t.x - t.w / 2}px;top:${t.y - t.h / 2}px;width:${t.w}px;height:${t.h}px">
        <span class="nm">${esc(t.name)}</span>
        ${owner ? `<span class="nownav">${M.avatarImg(owner, { alt: owner.name })}</span>` : ""}</button>`;
      }).join("") +
      notes.map(n => `<div class="node note" style="left:${n.x}px;top:${n.y}px;width:${n.w}px"><span class="nm">${esc(n.text)}</span></div>`).join("");

    // 节点矩形、连线路径和端点/备注标注统一由共享层生成，图鉴缩略预览复用同一份结果。
    const boxes = M.systemCanvasBoxes(model);
    const lines = M.systemCanvasLines(s, boxes);
    const svg = world.querySelector("svg");
    const labelMetrics = () => M.canvasLabelMetrics(canvasFont);
    const paintLabels = () => {
      const sc = Math.max(0.2, view.sc || 1);
      const lm = labelMetrics();
      const n1 = v => Math.round(v * 10) / 10;
      svg.querySelectorAll("text.canvaslabel").forEach(t => {
        const size = lm.size / sc;
        t.setAttribute("font-size", String(n1(size)));
        const cy = Number(t.getAttribute("data-cy"));
        const line = Number(t.getAttribute("data-line") || 0);
        const count = Number(t.getAttribute("data-count") || 1);
        if (Number.isFinite(cy)) t.setAttribute("y", String(n1(cy + (line - (count - 1) / 2) * size * 1.25 + size * 0.32)));
        t.style.strokeWidth = n1(lm.stroke / sc) + "px";
      });
    };
    svg.innerHTML = M.systemCanvasSvgInner(lines, {
      boxes, W, H,
      labelSize: labelMetrics().size / Math.max(0.2, view.sc || 1),
      labelStroke: labelMetrics().stroke / Math.max(0.2, view.sc || 1),
    });

    const apply = () => {
      world.style.transform = `translate(${view.tx}px,${view.ty}px) scale(${view.sc})`;
      paintLabels();
    };
    const zoomAt = (next, cx, cy) => {
      const ns = Math.min(2.2, Math.max(0.28, next));
      const k = ns / view.sc;
      view.tx = cx - (cx - view.tx) * k;
      view.ty = cy - (cy - view.ty) * k;
      view.sc = ns;
      apply();
    };
    const fit = () => {
      // 模型宽高已是内容紧外框 + 留白，默认按可用宽度等比铺满。
      view.fit = M.systemCanvasFit(W, H, box.clientWidth || W);
      view.sc = view.fit;
      view.tx = 0;
      view.ty = 0;
      box.style.height = Math.round(H * view.fit) + "px";
      apply();
    };
    view.box = box; view.apply = apply; view.fitFn = fit; view.zoomAt = zoomAt;
    fit();

    // 拖动 / 双指缩放（以手指中点为锚点）
    const pts = new Map();
    let last = null, pinchStart = null, tapStart = null, movedSinceDown = false, suppressTermClick = false;
    box.addEventListener("pointerdown", e => {
      const termHit = e.target.closest && e.target.closest(".node.term[data-term]");
      // 名词 / 技能 / 头像节点自己处理点击：这里不能抢指针，否则 pointer capture 会把 click 的 target
      // 换成画布本身，data-act / data-go 找不到，表现就是「点技能没反应」。
      const nodeHit = e.target.closest && e.target.closest(".node.term[data-term],.node.skill[data-act],.node.pet[data-go]");
      if (!nodeHit) box.setPointerCapture(e.pointerId);
      pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (pts.size === 1) {
        last = { x: e.clientX, y: e.clientY };
        tapStart = { x: e.clientX, y: e.clientY, term: termHit };
        movedSinceDown = false;
      }
      if (pts.size === 2) {
        movedSinceDown = true;
        const [a, b] = [...pts.values()];
        pinchStart = { d: Math.hypot(a.x - b.x, a.y - b.y), sc: view.sc };
      }
    });
    box.addEventListener("pointermove", e => {
      if (!pts.has(e.pointerId)) return;
      pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (tapStart && pts.size === 1 && Math.hypot(e.clientX - tapStart.x, e.clientY - tapStart.y) > 10) {
        movedSinceDown = true;
      }
      if (pts.size === 2 && pinchStart) {
        const [a, b] = [...pts.values()];
        const d = Math.hypot(a.x - b.x, a.y - b.y);
        const r = box.getBoundingClientRect();
        zoomAt(pinchStart.sc * d / (pinchStart.d || 1), (a.x + b.x) / 2 - r.left, (a.y + b.y) / 2 - r.top);
        e.preventDefault();
        return;
      }
      if (last) {
        view.tx += e.clientX - last.x;
        view.ty += e.clientY - last.y;
        last = { x: e.clientX, y: e.clientY };
        apply();
      }
    });
    const up = e => {
      pts.delete(e.pointerId);
      if (pts.size < 2) pinchStart = null;
      if (pts.size === 1) { const p = [...pts.values()][0]; last = { x: p.x, y: p.y }; }
      if (!pts.size) last = null;
    };
    box.addEventListener("pointerup", up);
    box.addEventListener("pointerup", () => {
      if (movedSinceDown) suppressTermClick = true;
      if (!pts.size) { tapStart = null; movedSinceDown = false; }
    });
    box.addEventListener("pointercancel", up);
    box.addEventListener("click", e => {
      // 拖动/双指缩放之后松手，落点若压在头像上不能当成点击跳详情
      if (suppressTermClick) {
        suppressTermClick = false;
        e.preventDefault();
        e.stopPropagation();
        return;
      }
      const term = e.target.closest && e.target.closest(".node.term[data-term]");
      if (!term) return;
      e.preventDefault();
      e.stopPropagation();
      showTerm(term.dataset.term);
    });
    box.addEventListener("wheel", e => {
      e.preventDefault();
      const r = box.getBoundingClientRect();
      zoomAt(view.sc * (e.deltaY > 0 ? 0.92 : 1.08), e.clientX - r.left, e.clientY - r.top);
    }, { passive: false });
  }
  function skillObjOf(key) { return M.skillOfKey(key); }

  M.on("sys-search", openSysSearch);
  M.on("sys-search-clear", () => {
    list.q = "";
    paintRows();
    syncSysSearchFab();
  });
  M.on("sys-skill", btn => {
    const sk = skillObjOf(btn.dataset.key);
    if (sk) M.openSkillSheet(sk);
    else M.toast("这只技能没有详细数据");
  });

  M.on("sys-zoom", btn => {
    if (!view.box || !view.zoomAt) return;
    const d = Number(btn.dataset.d || 1);
    const r = view.box.getBoundingClientRect();
    view.zoomAt(view.sc * (d > 0 ? 1.18 : 0.85), r.width / 2, Math.min(r.height / 2, 190));
  });
  M.on("sys-reset", () => { view.fitFn && view.fitFn(); });
  M.on("sys-font", btn => {
    const d = Number(btn.dataset.d || 1);
    canvasFont = Math.min(3, Math.max(0, canvasFont + (d > 0 ? 1 : -1)));
    try { localStorage.setItem(M.LS.canvasFont, String(canvasFont)); } catch (e) { }
    $$("#sysWorld").forEach(w => { w.dataset.fs = String(canvasFont); });
    if (view.apply) view.apply();
    M.toast("画布字号：" + FONT_LABELS[canvasFont]);
  });
  M.on("sys-import", async () => {
    let picked = null;
    try { picked = await M.pickJsonFile(); } catch (e) { M.toast("导入失败：" + ((e && e.message) || e), 3600); return; }
    if (!picked) return;
    const s = M.normalizeSystemFile(picked.data);
    if (!s || !s.key) { M.toast("导入失败：不是有效的体系文件", 3600); return; }
    if (!M.state.online) { M.toast("未连接本地服务，无法导入", 3200); return; }
    const key = String(s.key);
    const exist = M.SYSTEMS.find(x => String(x.key) === key);
    if (exist) {
      const ok = await M.confirmBox("导入体系", `已有同名体系「${exist.name || key}」，用导入的文件覆盖它？`, "覆盖");
      if (!ok) return;
    }
    try {
      if (!Array.isArray(s.core)) s.core = [];
      if (!Array.isArray(s.support)) s.support = [];
      if (!Array.isArray(s.counter)) s.counter = [];
      if (!s.name) s.name = key;
      await M.saveSystem(s);
      M.toast("已导入体系：" + (s.name || key), 3200);
      M.navigate("/system/" + encodeURIComponent(key));
    } catch (e) { M.toast("导入失败：" + ((e && e.message) || e), 3600); }
  });
  M.on("sys-export", () => {
    const s = view.item;
    if (!s) return;
    try {
      const file = M.state.systemFiles[String(s.key)] || (M.sysFileName(s.key) + ".json");
      const res = M.exportJsonFile(file, M.systemPayload(s));
      M.toast(res.native ? `已导出：${res.path}` : `已开始下载：${res.filename}`, 3600);
    } catch (e) {
      M.toast("导出失败：" + ((e && e.message) || e), 3600);
    }
  });
  M.on("sys-delete", async btn => {
    const s = M.systemByKey(btn.dataset.key);
    if (!s) return;
    const ok = await M.confirmBox("删除体系", `确定删除「${s.name || s.key}」？删除后不能撤销。`, "删除");
    if (!ok) return;
    try {
      await M.deleteSystem(s);
      M.toast("体系已删除");
      M.navigate("/systems", { replace: true });
    } catch (e) {
      M.toast("删除失败：" + (e.message || e));
    }
  });
  window.addEventListener("resize", () => {
    if (view.box && document.body.contains(view.box) && view.fitFn) view.fitFn();
  });

  M.route(/^\/system/, page);
})();
