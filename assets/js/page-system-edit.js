/* 体系 · 手机竖屏编辑器
   只改现有 seer-system/1 对象：成员、联动、备注、体系正文/说明。
   保存仍写 seerdata/systems/<safeFileName(key)>.json，不新增手机端字段。 */
(function () {
  "use strict";
  const M = window.M;
  const { $, esc, eff, avatarOf, toast, openSheet, closeSheet } = M;

  const GROUPS = [["core", "组成"], ["support", "补位"], ["counter", "被克制"]];
  const LABEL = Object.fromEntries(GROUPS);
  const SYS_EDIT = (M.SCHEMA && M.SCHEMA.system_edit) || {};
  const LIM = SYS_EDIT.limits || {};
  const MAX = {
    core: Number(LIM.core_max) || 6,
    support: Number(LIM.support_max) || 8,
    counter: Number(LIM.counter_max) || 8,
  };
  const EDGE_NOTE_MAX = Number(M.SCHEMA && M.SCHEMA.limits && M.SCHEMA.limits.edge_note_max) || 800;
  const NOTE_MAX = Number(SYS_EDIT.canvas && SYS_EDIT.canvas.note_text_max) || 300;
  const NOTES_MAX = Number(SYS_EDIT.canvas && SYS_EDIT.canvas.notes_max) || 24;
  const NODES_MAX = Number(SYS_EDIT.canvas && SYS_EDIT.canvas.nodes_max) || 24;
  const SECTION_NOTE_MAX = 4000;

  let ed = null;

  const clone = v => JSON.parse(JSON.stringify(v));
  const nid = v => {
    const n = Number(v);
    return Number.isFinite(n) ? n : v;
  };

  const arr = v => (Array.isArray(v) ? v.slice() : []);
  const edgeKey = (a, b) => String(a) + "-" + String(b);

  function openFromHash() {
    const key = M.parseHash().replace(/^\/system\//, "");
    const s = M.systemByKey(key);
    if (!s) return;
    openEditor(s);
  }

  function bindSheetOnce() {
    const body = $("#sheetBody"), foot = $("#sheetFoot"), head = $("#sheetHead");
    if (body && !body.dataset.sedBound) {
      body.dataset.sedBound = "1";
      body.addEventListener("click", onClick);
      body.addEventListener("input", onInput);
    }
    if (foot && !foot.dataset.sedBound) {
      foot.dataset.sedBound = "1";
      foot.addEventListener("click", onFootClick);
    }
    if (head && !head.dataset.sedBound) {
      head.dataset.sedBound = "1";
      head.addEventListener("click", onClick);
    }
  }

  function blankSystem() {
    return {
      key: "", name: "", aliases: [],
      core: [], support: [], counter: [],
      kind: "机制推演", evidence_grade: "机制推演／待核",
      carrier: "", section: "", section_note: "", status: "",
      chain_edges: [], edge_meta: {}, alternatives: {}, warning_edges: [],
      canvas: { nodes: [], notes: [], skills: [], skill_links: [], terms: [], term_links: [], note_links: [] },
    };
  }

  function openNewSystemEditor() {
    if (!M.state.online) {
      toast("未连接本地服务，无法新建体系");
      return;
    }
    openEditor(blankSystem(), { isNew: true });
  }

  function openEditor(s, opt) {
    if (!M.state.online) {
      toast("未连接本地服务，体系暂时只能查看");
      return;
    }
    const isNew = !!(opt && opt.isNew);
    const d = clone(s);
    d.core = arr(d.core).map(nid);
    d.support = arr(d.support).map(nid);
    d.counter = arr(d.counter).map(nid);
    d.chain_edges = arr(d.chain_edges).filter(e => Array.isArray(e) && e.length === 2).map(e => [nid(e[0]), nid(e[1])]);
    d.edge_meta = Object.assign({}, d.edge_meta || {});
    d.section_note = M.stripLinkNotes(d.section_note);
    ed = {
      draft: d, dirty: false, picker: null, q: "", manage: false, isNew,
      membersChanged: false, edgesChanged: false,
      tool: "", sel: null, pickerAttrs: new Set(),
      pickerStrict: M.prefs.getAttrStrict(),
      noteEdit: null,
      termPick: null, skillPick: null, termView: null,
    };
    ensureBoardPositions();
    syncCanvasNodes();
    openSheet({
      full: true,
      title: isNew ? "新建体系" : "编辑体系",
      titleHTML: `<button class="sheet-titlebtn" type="button" data-ed-act="manage" aria-label="打开体系信息与删除"><span>${isNew ? "新建体系" : "编辑体系"}</span><i>›</i></button>`,
      body: bodyHTML(),
      foot: `<button class="btn block ghost" type="button" data-ed-act="cancel">取消</button>
             <button class="btn block primary" type="button" data-ed-act="save" id="edSave">保存到体系文件</button>`,
      beforeClose: () => {
        if (!ed || !ed.dirty) return true;
        M.askConfirm("放弃这次修改？", "成员、联动或备注还没有写进体系文件。", "放弃").then(ok => {
          if (ok) { ed.dirty = false; M.closeSheet(true); }
        });
        return false;
      },
      // 编辑器里的子视图（选精灵、选名词、选技能、体系信息、备注/名词浮层）逐级返回画布，
      // 最后才关整个编辑器；避免返回键直接退掉一层页面。
      onBack: () => editorBack(),
      onClose: () => {
        cleanupAvatarDrag();
        cleanupNoteDrag();
        cleanupExtraDrag();
        ed = null;
        const foot = $("#sheetFoot");
        if (foot) foot.hidden = false;
      },
      onMount() {
        bindSheetOnce();
        scheduleBoardLines({ el: $("#sheetBody") });
        if (isNew) {
          // 点击「＋」的同一手势里立刻聚焦空白名称框，手机端才会直接弹出输入法。
          const inp = $("#sedSysName");
          if (inp) {
            inp.focus();
            try { inp.setSelectionRange(0, 0); } catch (e) { }
          }
        }
      },
    });
  }

  function allMembers() {
    const d = ed.draft;
    return [...d.core, ...d.support, ...d.counter];
  }

  /* 技能 / 专有名词沿用桌面端画布的 key 规则，手机上只换一套归一化坐标。 */
  function skillKeyOf(pet, row) {
    if (!row) return "";
    const sid = row.id != null && String(row.id).trim() ? String(row.id) : ("n" + String(row.n || ""));
    return "s:" + String(pet) + ":" + sid;
  }
  function termKeyOf(name) { return "T:" + String(name); }
  function termBoardKey(name) { return "term:" + String(name); }
  function skillBoardKey(skill) {
    if (!skill) return "";
    return "skill:" + String(skill.key || skillKeyOf(skill.pet, skill));
  }
  function linkEnds(link) {
    if (Array.isArray(link) && link.length >= 2) return [String(link[0]), String(link[1])];
    if (link && typeof link === "object") return [String(link.a), String(link.b)];
    return null;
  }

  function skillNameByKey(key) {
    const c = ed && ed.draft && ed.draft.canvas;
    const row = ((c && c.skills) || []).find(s => String(s.key) === String(key));
    return row ? String(row.name || "") : "";
  }

  function boardStore() {
    const d = ed.draft;
    if (!d.canvas || typeof d.canvas !== "object") d.canvas = {};
    if (!d.canvas.board || typeof d.canvas.board !== "object" || Array.isArray(d.canvas.board)) d.canvas.board = {};
    return d.canvas.board;
  }

  /* 与只读画布共用同一套“数据坐标 → 百分比”换算，避免编辑器把头像重新排成一行。
     数据坐标仍按桌面画布的原始尺寸计算，只读端用同样的外框归一化。 */
  const NODE_SIZE = M.CANVAS_SIZE;
  const noteDataHeight = M.noteDataHeight;
  const canvasFrameOf = M.canvasFrameOf;
  function rawPctFromData(x, y, w, h) {
    const f = canvasFrameOf(ed.draft.canvas || {});
    if (!f || !Number.isFinite(Number(x)) || !Number.isFinite(Number(y))) return null;
    return {
      x: Math.max(0.02, Math.min(0.98, (Number(x) + w / 2 - f.minX) / f.w)),
      y: Math.max(0.02, Math.min(0.98, (Number(y) + h / 2 - f.minY) / f.h)),
    };
  }
  function dataXYFromPct(p, w, h) {
    const f = canvasFrameOf(ed.draft.canvas || {});
    if (!f) return { x: Math.round(p.x * 740), y: Math.round(p.y * 560) };
    return { x: Math.round(f.minX + p.x * f.w - w / 2), y: Math.round(f.minY + p.y * f.h - h / 2) };
  }
  function noteDisplayHeight(text) {
    const lines = Math.min(4, Math.max(1, String(text || "").replace(/\n$/, "").split("\n").length));
    return 14 + lines * 13.2;
  }
  function clampBoardPct(pos, kind, displayH) {
    const m = boardMetrics();
    const size = m[kind] || m.term;
    const halfH = kind === "note" && displayH ? displayH / 2 / m.h : size.h / 2;
    return {
      x: Math.min(1 - size.w / 2 - 0.005, Math.max(size.w / 2 + 0.005, Number(pos.x) || 0.5)),
      y: Math.min(1 - halfH - 0.005, Math.max(halfH + 0.005, Number(pos.y) || 0.5)),
    };
  }

  function defaultBoardPos(i) {
    const total = allMembers().length || 1;
    const cols = total <= 4 ? total : (window.innerWidth <= 340 ? 4 : 5);
    const rows = Math.max(1, Math.ceil(total / cols));
    const col = i % cols, row = Math.floor(i / cols);
    // 行距按实际行数均分并封顶 0.2，满 22 个成员时最后两行也不会叠在一起。
    const x = cols === 1 ? 0.5 : Math.min(0.9, 0.1 + col * (0.8 / (cols - 1)));
    const step = rows > 1 ? Math.min(0.2, 0.8 / (rows - 1)) : 0;
    const y = rows === 1 ? 0.12 : Math.min(0.9, 0.1 + row * step);
    return { x, y };
  }

  /* 桌面画布是按 740×560 排的，直接压到手机竖版上，名词/技能卡会压住头像。
     首次从桌面坐标换算时，给卡片找一个不和已有对象重叠的位置；手机端已经存过的坐标保持原样。 */
  function boardMetrics() {
    const w = Math.max(220, Math.min(960, window.innerWidth || 390) - 52);
    const h = w * 1.7;
    return {
      w, h,
      pet: { w: 64 / w, h: 82 / h },
      term: { w: 138 / w, h: 54 / h },
      skill: { w: 108 / w, h: 46 / h },
      note: { w: 134 / w, h: 92 / h },
    };
  }
  function rectFree(rect, list) {
    return !list.some(o => Math.abs(rect.x - o.x) < (rect.w + o.w) / 2 + 0.02
      && Math.abs(rect.y - o.y) < (rect.h + o.h) / 2 + 0.02);
  }
  function placeClear(pos, kind, occupied) {
    const m = boardMetrics();
    const size = m[kind] || m.term;
    const x = Math.round(Math.min(0.98 - size.w / 2, Math.max(0.02 + size.w / 2, pos.x)) * 1000) / 1000;
    const step = size.h + 0.02;
    const shifts = [0, 1, -1, 2, -2, 3, -3, 4, 5];
    for (const n of shifts) {
      const y = Math.round((pos.y + n * step) * 1000) / 1000;
      if (y < size.h / 2 + 0.02 || y > 0.98 - size.h / 2) continue;
      const rect = { x, y, w: size.w, h: size.h };
      if (rectFree(rect, occupied)) return { x, y };
    }
    return { x, y: Math.round(Math.min(0.98 - size.h / 2, Math.max(0.02 + size.h / 2, pos.y)) * 1000) / 1000 };
  }

  function ensureBoardPositions() {
    if (!ed) return;
    const map = boardStore();
    const members = allMembers();
    const nodeById = new Map((((ed.draft.canvas || {}).nodes) || []).map(n => [String(n.id), n]));
    members.forEach((id, i) => {
      const p = map[String(id)];
      if (!p || !Number.isFinite(Number(p.x)) || !Number.isFinite(Number(p.y))) {
        const node = nodeById.get(String(id));
        const derived = node ? rawPctFromData(node.x, node.y, NODE_SIZE.pet[0], NODE_SIZE.pet[1]) : null;
        map[String(id)] = clampBoardPct(derived || defaultBoardPos(i), "pet");
      }
    });
    const m = boardMetrics();
    const occupied = members.map(id => {
      const p = map[String(id)];
      return { x: Number(p.x), y: Number(p.y), w: m.pet.w, h: m.pet.h };
    });
    const notes = Array.isArray(ed.draft.canvas && ed.draft.canvas.notes) ? ed.draft.canvas.notes : [];
    const seen = new Set();
    notes.forEach((note, i) => {
      if (!note.id || seen.has(String(note.id))) {
        let id = "";
        do { id = "n" + Math.random().toString(36).slice(2, 8); } while (seen.has(id));
        note.id = id;
      }
      seen.add(String(note.id));
      const key = noteBoardKey(note);
      if (!map[key]) {
        const derived = rawPctFromData(note.x, note.y, NODE_SIZE.note[0], noteDataHeight(note.text || note.note));
        map[key] = clampBoardPct(derived || placeClear(noteBoardPos(note, i), "note", occupied), "note", noteDisplayHeight(note.text || note.note));
      }
      occupied.push({ x: Number(map[key].x), y: Number(map[key].y), w: m.note.w, h: m.note.h });
    });
    const terms = Array.isArray(ed.draft.canvas && ed.draft.canvas.terms) ? ed.draft.canvas.terms : [];
    terms.forEach((term, i) => {
      if (!term || !term.t) return;
      const key = termBoardKey(term.t);
      if (!map[key]) {
        const derived = rawPctFromData(term.x, term.y, NODE_SIZE.term[0], NODE_SIZE.term[1]);
        map[key] = clampBoardPct(derived || placeClear({ x: 0.7, y: Math.min(0.78, 0.2 + i * 0.14) }, "term", occupied), "term");
      }
      occupied.push({ x: Number(map[key].x), y: Number(map[key].y), w: m.term.w, h: m.term.h });
    });
    const skills = Array.isArray(ed.draft.canvas && ed.draft.canvas.skills) ? ed.draft.canvas.skills : [];
    skills.forEach((skill, i) => {
      if (!skill) return;
      const key = skillBoardKey(skill);
      if (!map[key]) {
        const derived = rawPctFromData(skill.x, skill.y, NODE_SIZE.skill[0], NODE_SIZE.skill[1]);
        map[key] = clampBoardPct(derived || placeClear({ x: 0.7, y: Math.min(0.8, 0.16 + i * 0.16) }, "skill", occupied), "skill");
      }
      occupied.push({ x: Number(map[key].x), y: Number(map[key].y), w: m.skill.w, h: m.skill.h });
    });
  }

  function boardPos(id, index) {
    const map = boardStore();
    let p = map[String(id)];
    if (!p) {
      const c = ed.draft.canvas || {};
      const node = ((c.nodes) || []).find(n => String(n.id) === String(id));
      p = node ? rawPctFromData(node.x, node.y, NODE_SIZE.pet[0], NODE_SIZE.pet[1]) : null;
      p = p || defaultBoardPos(index);
      map[String(id)] = p;
    }
    return clampBoardPct(p, "pet");
  }

  function boardBoundsFor(w, h, r) {
    const hx = Math.min(0.45, w / 2 / Math.max(1, r.width));
    const hy = Math.min(0.45, h / 2 / Math.max(1, r.height));
    return {
      minX: Math.max(0.02, hx + 0.01), maxX: Math.min(0.98, 1 - hx - 0.01),
      minY: Math.max(0.02, hy + 0.01), maxY: Math.min(0.98, 1 - hy - 0.01),
    };
  }

  function boardDragBounds(el, r) {
    return boardBoundsFor((el && el.offsetWidth) || 0, (el && el.offsetHeight) || 0, r);
  }

  function bodyHTML() {
    if (ed.manage) return manageHTML();
    if (ed.picker) return pickerHTML();
    if (ed.termPick) return termPickerHTML();
    if (ed.skillPick) return skillPickerHTML();
    const d = ed.draft;
    const c = d.canvas || {};
    const notes = Array.isArray(c.notes) ? c.notes : [];
    const terms = Array.isArray(c.terms) ? c.terms : [];
    const skills = Array.isArray(c.skills) ? c.skills : [];
    const members = allMembers();
    const full = GROUPS.every(([g]) => (d[g] || []).length >= MAX[g]);
    const hint = ed.tool === "edge" ? (ed.linkFrom ? "已选起点，点第二个节点" : "点两个节点连线")
      : ed.tool === "note" ? "点画布空白处加备注"
      : ed.tool === "term" ? "点头像选名词"
      : ed.tool === "skill" ? "点头像选技能"
      : "拖动头像 / 卡片";
    return `<div class="sed">
      ${ed.isNew ? `<section class="sedsec sednamesec">
        <div class="sedfield"><label>体系名称（最多 24 字）</label>
          <input class="input" id="sedSysName" data-ed-field="name" maxlength="24" value="${esc(d.name || "")}"
            placeholder="例如：双辅助混伤" autocomplete="off" enterkeyhint="done" aria-label="体系名称"></div>
      </section>` : ""}
      <section class="sedsec sedboardsec">
        <div class="sedh sedboardhead">
          <h3>体系成员 <span class="sedcount">${members.length}/${MAX.core + MAX.support + MAX.counter}</span></h3>
          <span class="hint">${hint}</span>
        </div>
        <div class="sedtoolbar">
          ${toolButton("edge", "连线")}
          <button class="sedtool sedadd" type="button" data-ed-act="pick" aria-label="添加精灵" ${full || members.length >= NODES_MAX ? "disabled" : ""}>加精灵</button>
          ${toolButton("note", "备注")}
          ${toolButton("term", "名词")}
          ${toolButton("skill", "技能")}
          <button class="sedtool sedtrash" type="button" data-ed-act="trash" aria-label="删除：拖动头像、备注、名词或技能到这里">
            <span>🗑</span><small>删除</small></button>
        </div>
        ${noteEditorHtml()}
        <div class="sedboard">
          <svg class="sedboardlines" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            ${boardLines(members)}
          </svg>
          <div class="sedlabels">${boardLabels(members)}</div>
          <div class="sednotegrid">${notes.map((n, i) => noteCardHtml(n, i)).join("")}</div>
          <div class="sedextragrid">
            ${terms.map((t, i) => termCardHtml(t, i)).join("")}
            ${skills.map((s, i) => skillCardHtml(s, i)).join("")}
          </div>
          ${members.length
            ? `<div class="sedavgrid">${members.map(avatarTile).join("")}</div>`
            : `<div class="sedboardempty">点上方「加精灵」<br>添加第一只精灵</div>`}
        </div>
          ${termViewHtml()}
      </section>

    </div>`;
  }

  function toolButton(key, label) {
    return `<button class="sedtool${ed.tool === key ? " on" : ""}" type="button" data-ed-act="tool" data-tool="${key}">${label}</button>`;
  }

  // 连线几何：直接读节点卡片的实际矩形，再交给 M.linkEnds 裁到边界，
  // 所以线永远从卡片边缘出发，不会压在头像/文字上，也不受缩放变形影响。
  function boardGeo() {
    const svg = document.querySelector("#sheetBody .sedboardlines");
    const area = document.querySelector("#sheetBody .sedavgrid")
      || document.querySelector("#sheetBody .sedextragrid")
      || document.querySelector("#sheetBody .sedboard");
    if (!svg || !area) return null;
    const ar = area.getBoundingClientRect(), sr = svg.getBoundingClientRect();
    if (ar.width < 20 || ar.height < 20 || !sr.width) return null;
    svg.setAttribute("viewBox", `0 0 ${Math.round(sr.width)} ${Math.round(sr.height)}`);
    svg.setAttribute("preserveAspectRatio", "none");
    const c = ed.draft.canvas || {};
    const el = new Map();
    document.querySelectorAll("#sheetBody .sedav").forEach(e => el.set(String(e.dataset.id), e));
    document.querySelectorAll("#sheetBody .sedskskill").forEach(e => el.set(String(e.dataset.key), e));
    document.querySelectorAll("#sheetBody .sedtermcard").forEach(e => el.set(termKeyOf(e.dataset.t), e));
    document.querySelectorAll("#sheetBody .sednote").forEach(e => {
      const note = (c.notes || [])[Number(e.dataset.i)];
      if (note) el.set(String(note.id != null ? note.id : "note" + e.dataset.i), e);
    });
    const rectOf = node => {
      const r = node.getBoundingClientRect();
      if (r.width < 2 || r.height < 2) return null;
      return { x: r.left - sr.left, y: r.top - sr.top, w: r.width, h: r.height };
    };
    return {
      rectOf,
      box(id) {
        const node = el.get(String(id));
        return node ? rectOf(node) : null;
      },
    };
  }

  function boardLines() {
    const c = ed.draft.canvas || {};
    const edges = (ed.draft.chain_edges || []);
    const noteLinks = (Array.isArray(c.note_links) ? c.note_links : []).map(noteLinkEnds).filter(Boolean);
    const skillLinks = (Array.isArray(c.skill_links) ? c.skill_links : []).map(linkEnds).filter(Boolean);
    const termLinks = (Array.isArray(c.term_links) ? c.term_links : []).map(linkEnds).filter(Boolean);
    if (!edges.length && !noteLinks.length && !skillLinks.length && !termLinks.length) return "";
    const geo = boardGeo();
    if (!geo) return "";
    const line = (a, b, cls) => {
      const g = M.linkEnds(geo.box(a), geo.box(b));
      if (!g || g.len < 5) return "";
      return `<line${cls ? ` class="${cls}"` : ""} x1="${g.a[0].toFixed(1)}" y1="${g.a[1].toFixed(1)}"
        x2="${g.b[0].toFixed(1)}" y2="${g.b[1].toFixed(1)}" vector-effect="non-scaling-stroke"/>`;
    };
    return edges.map(([a, b]) => line(a, b, "")).join("")
      + noteLinks.map(([a, b]) => line(a, b, "note")).join("")
      + skillLinks.map(([a, b]) => line(a, b, "skill")).join("")
      + termLinks.map(([a, b]) => line(a, b, "term")).join("");
  }

  function boardLabels(members) {
    const c = ed.draft.canvas || {};
    const edges = ed.draft.chain_edges || [];
    if (!edges.length) return "";
    const pos = new Map(members.map((id, i) => [String(id), boardPos(id, i)]));
    const notes = new Map((c.notes || []).map((note, i) => [String(note.id), noteBoardPos(note, i)]));
    const terms = new Map((c.terms || []).filter(t => t && t.t).map((term, i) => [termKeyOf(term.t), termBoardPos(term, i)]));
    const skills = new Map((c.skills || []).map((skill, i) => [String(skill.key), skillBoardPos(skill, i)]));
    const at = id => pos.get(String(id)) || notes.get(String(id)) || terms.get(String(id)) || skills.get(String(id));
    return edges.map(([a, b]) => {
      const pa = at(a), pb = at(b);
      const label = M.edgeNote(ed.draft, a, b);
      if (!pa || !pb || !label) return "";
      return `<span class="sedelabel" style="left:${((pa.x + pb.x) * 50).toFixed(2)}%;top:calc(${((pa.y + pb.y) * 50).toFixed(2)}% - 8px)">${esc(String(label).slice(0, 18))}</span>`;
    }).join("");
  }

  function refreshBoardLines(members) {
    const svg = document.querySelector("#sheetBody .sedboardlines");
    if (svg) svg.innerHTML = boardLines(members || allMembers());
    const labels = document.querySelector("#sheetBody .sedlabels");
    if (labels) labels.innerHTML = boardLabels(members || allMembers());
  }

  // 拖动过程中每帧重画一次连线，让线跟着卡片走。
  let paintRaf = 0;
  function paintBoardLinesSoon() {
    if (paintRaf) return;
    paintRaf = requestAnimationFrame(() => { paintRaf = 0; refreshBoardLines(); });
  }

  function scheduleBoardLines(a) {
    if (!a || a.raf) return;
    a.raf = requestAnimationFrame(() => {
      a.raf = 0;
      if (!a.el || !document.body.contains(a.el)) return;
      refreshBoardLines(a.members);
      // 首帧排版可能还没稳定（图片、字体撑高卡片），下一帧再校一次。
      requestAnimationFrame(() => refreshBoardLines(a.members));
    });
  }

  function noteBoardKey(note) { return "note:" + String(note.id); }

  function noteBoardPos(note, i) {
    const map = boardStore();
    const p = map[noteBoardKey(note)];
    const dh = noteDisplayHeight(note.text || note.note);
    if (p && Number.isFinite(Number(p.x)) && Number.isFinite(Number(p.y))) {
      return clampBoardPct(p, "note", dh);
    }
    const raw = rawPctFromData(note.x, note.y, NODE_SIZE.note[0], noteDataHeight(note.text || note.note));
    if (raw) return clampBoardPct(raw, "note", dh);
    return clampBoardPct({ x: i % 2 ? 0.72 : 0.28, y: Math.min(0.82, 0.58 + Math.floor(i / 2) * 0.16) }, "note", dh);
  }

  function noteCardHtml(note, i) {
    const p = noteBoardPos(note, i);
    const text = String(note.text || "").trim();
    const linkOn = ed.tool === "edge" && ed.linkFrom && ed.linkFrom.kind === "note" && ed.linkFrom.id === String(note.id);
    return `<button class="sednote${text ? "" : " empty"}${linkOn ? " linking" : ""}" type="button" data-ed-act="note-open" data-i="${i}"
      style="left:${(p.x * 100).toFixed(2)}%;top:${(p.y * 100).toFixed(2)}%"
      aria-label="编辑画布备注"><span class="nm">${esc(text || "空备注")}</span></button>`;
  }

  function termBoardPos(term, i) {
    const map = boardStore();
    const p = map[termBoardKey(term && term.t)];
    if (p && Number.isFinite(Number(p.x)) && Number.isFinite(Number(p.y))) {
      return clampBoardPct(p, "term");
    }
    const x = Number(term && term.x), y = Number(term && term.y);
    if (Number.isFinite(x) && Number.isFinite(y)) {
      const raw = rawPctFromData(x, y, NODE_SIZE.term[0], NODE_SIZE.term[1]);
      if (raw) return clampBoardPct(raw, "term");
    }
    return clampBoardPct({ x: 0.7, y: Math.min(0.78, 0.18 + i * 0.14) }, "term");
  }

  function skillBoardPos(skill, i) {
    const map = boardStore();
    const p = map[skillBoardKey(skill)];
    if (p && Number.isFinite(Number(p.x)) && Number.isFinite(Number(p.y))) {
      return clampBoardPct(p, "skill");
    }
    const x = Number(skill && skill.x), y = Number(skill && skill.y);
    if (Number.isFinite(x) && Number.isFinite(y)) {
      const raw = rawPctFromData(x, y, NODE_SIZE.skill[0], NODE_SIZE.skill[1]);
      if (raw) return clampBoardPct(raw, "skill");
    }
    return clampBoardPct({ x: 0.7, y: Math.min(0.8, 0.16 + i * 0.16) }, "skill");
  }

  function termOwnerOf(name) {
    // 与查看态同一口径：先认名词出处，再退回连线端。
    const byText = M.termOwnerOfText(name, allMembers().map(x => String(x)));
    if (byText) return byText;
    const c = (ed && ed.draft && ed.draft.canvas) || {};
    const hit = (c.term_links || []).map(e => e.map(String)).find(e => e[0] === "T:" + name || e[1] === "T:" + name);
    if (!hit) return "";
    const other = hit[0] === "T:" + name ? hit[1] : hit[0];
    return /^\d+$/.test(other) ? other : "";
  }

  function termCardHtml(term, i) {
    const t = String((term && term.t) || "").trim();
    if (!t) return "";
    const p = termBoardPos(term, i);
    const info = M.termInfo(t);
    const desc = info.desc;
    const linkOn = ed.tool === "edge" && ed.linkFrom && ed.linkFrom.kind === "term" && ed.linkFrom.id === termKeyOf(t);
    const ownerId = termOwnerOf(t);
    const owner = ownerId ? eff(ownerId) : null;
    return `<button class="sedtermcard${linkOn ? " linking" : ""}" type="button" data-ed-act="term-open" data-t="${esc(t)}"
      style="left:${(p.x * 100).toFixed(2)}%;top:${(p.y * 100).toFixed(2)}%" title="${esc(t + (desc ? "：" + desc : ""))}">
      <span class="sedtermnm">${esc(t)}</span>
      ${owner ? `<span class="nownav">${M.avatarImg(owner, { alt: owner.name })}</span>` : ""}
    </button>`;
  }

  function termViewHtml() {
    const name = ed && ed.termView;
    if (!name) return "";
    const info = M.termInfo(name);
    const desc = info.desc || "词条库暂无文字解释";
    const catLabel = info.cat || "专有名词";
    return `<section class="sedtermview" id="sedTermView">
      <div class="sedh"><h3>名词解释</h3><button class="sednoteclose" type="button" data-ed-act="term-view-close" aria-label="关闭">×</button></div>
      <div class="sedtermviewname">${esc(name)}<span>${esc(catLabel)}</span></div>
      <p>${esc(desc)}</p>
    </section>`;
  }

  function skillOfKey(key) {
    const parts = String(key || "").split(":");
    const pet = parts[1] || "", sid = String(parts[2] || "");
    const n = pet ? eff(pet) : null;
    if (!n) return null;
    const rows = M.skillsOf(n) || [];
    return rows.find(s => String(s.id != null ? s.id : "n" + s.n) === sid) || null;
  }

  function skillCardHtml(skill, i) {
    if (!skill) return "";
    const p = skillBoardPos(skill, i);
    const key = String(skill.key || "");
    const name = String(skill.name || skillNameByKey(key) || "技能");
    const sk = skillOfKey(key);
    const terms = sk ? M.skillTermNames(sk.e, 2) : [];
    const sub = terms.length ? `<span class="sksub">${esc(terms.join(" / "))}</span>` : "";
    const owner = eff(String(key).split(":")[1] || "");
    const linkOn = ed.tool === "edge" && ed.linkFrom && ed.linkFrom.kind === "skill" && ed.linkFrom.id === key;
    return `<button class="sedskskill${linkOn ? " linking" : ""}" type="button" data-ed-act="skill-card" data-key="${esc(key)}"
      style="left:${(p.x * 100).toFixed(2)}%;top:${(p.y * 100).toFixed(2)}%" title="${esc(name)}">
      <span class="skshead">${sk ? M.skillAttrIcons(sk) : ""}${owner ? `<span class="nownav">${M.avatarImg(owner, { alt: owner.name })}</span>` : ""}</span>
      <b>${esc(name)}</b>${sub}
    </button>`;
  }

  function syncNoteXY() {
    const c = ed && ed.draft && ed.draft.canvas;
    if (!c || !Array.isArray(c.notes)) return;
    c.notes.forEach((note, i) => {
      const p = noteBoardPos(note, i);
      const xy = dataXYFromPct(p, NODE_SIZE.note[0], noteDataHeight(note.text || note.note));
      note.x = xy.x;
      note.y = xy.y;
    });
  }

  function noteEditorHtml() {
    const i = ed.noteEdit;
    const c = ed.draft.canvas || {};
    const note = i != null && Array.isArray(c.notes) ? c.notes[i] : null;
    return `<section class="sednoteedit" id="sedNoteEdit" ${note ? "" : "hidden"}>
      <div class="sedh"><h3>编辑备注</h3><button class="sednoteclose" type="button" data-ed-act="note-close" aria-label="关闭">×</button></div>
      <textarea class="input" id="sedNoteText" rows="3" maxlength="${NOTE_MAX}"
        placeholder="写画布备注，保存后作为黄色备注卡留在画布上">${note ? esc(note.text || "") : ""}</textarea>
      <div class="sednoteeditfoot">
        <button class="btn ghost" type="button" data-ed-act="note-remove">删除备注</button>
        <button class="btn primary" type="button" data-ed-act="note-save">保存备注</button>
      </div>
    </section>`;
  }

  function groupOf(id) {
    const d = ed.draft;
    for (const [g] of GROUPS) {
      if ((d[g] || []).some(x => String(x) === String(id))) return g;
    }
    return "core";
  }

  function avatarTile(id, i) {
    const n = eff(id);
    const name = n ? n.name : String(id);
    const av = avatarOf(n);
    const g = groupOf(id);
    const p = boardPos(id, i);
    const linkOn = ed.tool === "edge" && ed.linkFrom && ed.linkFrom.kind === "pet" && ed.linkFrom.id === String(id);
    return `<button class="sedav g-${g}${linkOn ? " linking" : ""}" type="button"
      data-ed-act="sel" data-id="${esc(id)}" data-bx="${p.x}" data-by="${p.y}"
      style="left:${(p.x * 100).toFixed(2)}%;top:${(p.y * 100).toFixed(2)}%"
      aria-label="${esc(name)}">
      <span class="sedavpic">${av ? `<img src="${esc(av)}"${M.remoteOf(n, "avatar") ? ` data-fb="${esc(M.remoteOf(n, "avatar"))}"` : ""} alt="${esc(name)}" data-alt="${esc(name)}" loading="lazy">` : `<span class="ph">${esc(String(name).slice(0, 1))}</span>`}<i class="sedavbar"></i></span>
      <span class="sedavnm">${esc(name)}</span>
    </button>`;
  }

  function manageHTML() {
    return `<div class="sed sedmanage">
      ${infoSection()}
      ${ed.isNew ? "" : `<div class="sedmanage-del">
        <button class="btn block danger" type="button" data-ed-act="delete-system">删除体系</button>
      </div>`}
    </div>`;
  }

  function infoSection() {
    const d = ed.draft;
    const nameField = ed.isNew
      ? `<div class="sedfield"><label>体系名称</label><input class="input" id="sedSysName" data-ed-field="name" maxlength="24"
          value="${esc(d.name || "")}" placeholder="例如：双辅助混伤" autocomplete="off" enterkeyhint="done" aria-label="体系名称"></div>`
      : `<div class="sedfield"><label>体系名称</label><input class="input" value="${esc(d.name || d.key)}" disabled></div>`;
    return `<div class="sedinfobare">
      ${nameField}
      <div class="sedfield"><label>体系正文</label><input class="input" data-ed-field="carrier" maxlength="200"
        value="${esc(d.carrier || "")}" placeholder="例如：双辅助 → 混伤"></div>
      <div class="sedfield"><label>体系说明</label><textarea class="input" data-ed-field="section_note" rows="7"
        maxlength="${SECTION_NOTE_MAX}" placeholder="写机制、成员分工、注意点…">${esc(d.section_note || "")}</textarea></div>
    </div>`;
  }

  function pickerHTML() {
    const g = ed.picker || "core";
    return `<div class="sed sedpickpage">
      <div class="sedpicksearch">
        <button class="sedback" type="button" data-ed-act="pick-close" aria-label="返回画布">←</button>
        <div class="searchbox">${M.ICONS.search}<input id="edPickQ" type="search" data-ed-pickq="1"
          placeholder="${innerWidth <= 360 ? "搜索精灵 / 技能" : "搜索精灵 / 魂印 / 技能 / 效果 / 定位"}" value="${esc(ed.q)}" autocomplete="off"></div>
        <button class="chip${ed.pickerAttrs.size ? " on ic" : ""}" type="button" data-ed-act="pick-attr" id="edPickAttrBtn"
          aria-label="${ed.pickerAttrs.size ? `属性筛选：${[...ed.pickerAttrs].join("、")}` : "属性筛选"}">${M.attrChipContent(ed.pickerAttrs)}</button>
      </div>
      <div class="spgrid sedpickgrid" id="edPickGrid" style="--spcols:${M.pickCols()}">${pickCardRows(g)}</div>
    </div>`;
  }

  function termsForPet(petId) {
    const n = eff(petId);
    const text = n ? [
      M.soulOf(n),
      ...(M.skillsOf(n) || []).map(s => [s.e, s.d, s.desc].filter(Boolean).join(" ")),
    ].join("\n") : "";
    const hits = M.termHits ? (M.termHits(text, "ex", n ? { node: n } : null) || []) : [];
    const rows = [], seen = new Set();
    hits.forEach(h => {
      const name = String((h && h.name) || "").trim();
      if (!name || seen.has(name)) return;
      seen.add(name);
      const info = (M.termList() || {})[name] || [];
      rows.push({ name, desc: String((Array.isArray(info) ? info[0] : h.desc) || h.desc || "") });
    });
    if (rows.length) return { rows, fallback: false };
    // 10. 没有专用名词的精灵就是“无专有名词”，不再把词条库全部倒出来当候选。
    return { rows: [], fallback: true };
  }

  function termPickerHTML() {
    const pick = ed.termPick;
    if (!pick) return "";
    const rows = pick.rows || [];
    return `<div class="sed sedpickpage">
      <div class="sedpickhead">
        <button class="sedback" type="button" data-ed-act="term-pick-close">← 返回画布</button>
        <div><h3>${esc(pick.name || "专有名词")}</h3><small>${pick.fallback ? "无专有名词" : "选择专有名词"}</small></div>
      </div>
      <div class="sedpicklist" id="edTermPickList">${rows.length ? rows.map(row =>
        `<button class="sedpickitem" type="button" data-ed-act="term-pick-add" data-t="${esc(row.name)}">
          <b>${esc(row.name)}</b><span>${esc(row.desc || "词条库暂无文字解释")}</span>
        </button>`).join("") : `<div class="empty">${pick.fallback ? "这只精灵没有识别到专有名词" : "词条库里还没有专属名词"}</div>`}</div>
    </div>`;
  }

  function skillPickerHTML() {
    const pick = ed.skillPick;
    if (!pick) return "";
    const rows = pick.rows || [];
    const used = new Set(((ed.draft.canvas && ed.draft.canvas.skills) || []).map(s => String(s.key)));
    return `<div class="sed sedpickpage">
      <div class="sedpickhead">
        <button class="sedback" type="button" data-ed-act="skill-pick-close">← 返回画布</button>
        <div><h3>${esc(pick.name || "技能")}</h3><small>选择技能</small></div>
      </div>
      <div class="sedpicklist" id="edSkillPickList">${rows.length ? rows.map((row, i) => {
        const key = skillKeyOf(pick.pet, row);
        const has = used.has(key);
        const meta = [row.p ? "威力 " + row.p : "威力 —", "PP " + (row.pp == null ? "—" : row.pp),
          "先制 " + (row.pr == null ? "—" : row.pr)].join(" · ");
        return `<button class="sedpickitem skill${has ? " used" : ""}" type="button" data-ed-act="skill-pick-add" data-i="${i}" ${has ? "disabled" : ""}>
          <b>${esc(row.n || "技能")}</b><em>${esc(meta)}</em>
          <span>${esc(String(row.e || "").trim() || "（无效果描述）")}</span>
          <i>${has ? "已添加" : "添加"}</i>
        </button>`;
      }).join("") : `<div class="empty">这只精灵还没有取回技能数据</div>`}</div>
    </div>`;
  }

  function openTermPicker(petId) {
    if (!ed) return;
    const n = eff(petId);
    const got = termsForPet(petId);
    ed.termPick = { pet: String(petId), name: n ? n.name : String(petId), rows: got.rows, fallback: got.fallback };
    renderEditor(true);
  }

  function openSkillPicker(petId) {
    if (!ed) return;
    const n = eff(petId);
    ed.skillPick = { pet: String(petId), name: n ? n.name : String(petId), rows: n ? M.orderedSkills(n) : [] };
    renderEditor(true);
  }

  function addTermCard(petId, name) {
    const t = String(name || "").trim();
    if (!t || !ed) return;
    const c = ed.draft.canvas || (ed.draft.canvas = {});
    if (!Array.isArray(c.terms)) c.terms = [];
    if (c.terms.some(row => String(row.t) === t)) {
      toast("这张名词卡已经在画布上了");
      return;
    }
    const pm = boardPos(petId, allMembers().findIndex(id => String(id) === String(petId)));
    const pos = { x: Math.max(0.28, Math.min(0.46, pm.x + 0.08)), y: Math.min(0.82, 0.46 + (c.terms.length % 3) * 0.14) };
    const xy = dataXYFromPct(pos, NODE_SIZE.term[0], NODE_SIZE.term[1]);
    c.terms.push({ t, x: xy.x, y: xy.y });
    boardStore()[termBoardKey(t)] = pos;
    ed.termPick = null;
    markDirty();
    renderEditor(true);
    toast("已添加名词卡：" + t);
  }

  function addSkillCard(petId, row) {
    if (!row || !ed) return;
    const c = ed.draft.canvas || (ed.draft.canvas = {});
    if (!Array.isArray(c.skills)) c.skills = [];
    const key = skillKeyOf(petId, row);
    if (c.skills.some(s => String(s.key) === key)) {
      toast("这张技能卡已经在画布上了");
      return;
    }
    const pm = boardPos(petId, allMembers().findIndex(id => String(id) === String(petId)));
    const pos = { x: Math.max(0.56, Math.min(0.68, pm.x + 0.12)), y: Math.min(0.82, 0.44 + (c.skills.length % 3) * 0.14) };
    const xy = dataXYFromPct(pos, NODE_SIZE.skill[0], NODE_SIZE.skill[1]);
    c.skills.push({ key, pet: Number(petId) || petId, sid: Number(row.id) || 0, name: String(row.n || ""),
      x: xy.x, y: xy.y });
    if (!Array.isArray(c.skill_links)) c.skill_links = [];
    if (!c.skill_links.some(link => {
      const ends = linkEnds(link);
      return ends && ((ends[0] === String(petId) && ends[1] === key) || (ends[0] === key && ends[1] === String(petId)));
    })) c.skill_links.push([String(petId), key]);
    boardStore()[skillBoardKey({ key })] = pos;
    ed.skillPick = null;
    markDirty();
    renderEditor(true);
    toast("已添加技能卡：" + String(row.n || "技能"));
  }

  function removeTermCard(name) {
    const c = ed && ed.draft && ed.draft.canvas;
    if (!c) return;
    const key = termKeyOf(name);
    c.terms = (c.terms || []).filter(row => String(row.t) !== String(name));
    c.term_links = (c.term_links || []).filter(link => {
      const ends = linkEnds(link);
      return ends && ends[0] !== key && ends[1] !== key;
    });
    delete boardStore()[termBoardKey(name)];
    markDirty();
    renderEditor(true);
  }

  function removeSkillCard(key) {
    const c = ed && ed.draft && ed.draft.canvas;
    if (!c) return;
    c.skills = (c.skills || []).filter(row => String(row.key) !== String(key));
    c.skill_links = (c.skill_links || []).filter(link => {
      const ends = linkEnds(link);
      return ends && ends[0] !== String(key) && ends[1] !== String(key);
    });
    delete boardStore()[skillBoardKey({ key })];
    markDirty();
    renderEditor(true);
  }


  function pickCardRows(g) {
    const used = new Set(allMembers().map(String));
    const rows = M.filterSpiritList(
      M.allIds().map(id => eff(id)).filter(n => n && !used.has(String(n.k)) && !M.isDeleted(n.k)),
      { q: ed.q, attrs: [...ed.pickerAttrs], strict: ed.pickerStrict }
    );
    const shown = rows;
    if (!shown.length) return '<div class="empty" style="grid-column:1/-1">没有匹配的精灵</div>';
    return shown.map(n => M.spiritPickCard(n, {
      attrs: `data-ed-act="add" data-g="${g}" data-id="${esc(n.k)}"`,
    })).join("");
  }

  function noteLinkEnds(link) {
    if (Array.isArray(link) && link.length >= 2) return [String(link[0]), String(link[1])];
    if (link && link.a != null && link.b != null) return [String(link.a), String(link.b)];
    return null;
  }

  function toggleLinkNode(kind, id) {
    if (!ed || ed.tool !== "edge") return false;
    const node = { kind: ["note", "term", "skill"].includes(kind) ? kind : "pet", id: String(id) };
    if (!ed.linkFrom) {
      ed.linkFrom = node;
      renderEditor(true);
      return true;
    }
    if (ed.linkFrom.kind === node.kind && ed.linkFrom.id === node.id) {
      ed.linkFrom = null;
      renderEditor(true);
      return true;
    }
    const first = ed.linkFrom;
    ed.linkFrom = null;
    const d = ed.draft;
    let connected = false;
    if (first.kind === "pet" && node.kind === "pet") {
      d.chain_edges = d.chain_edges || [];
      const idx = d.chain_edges.findIndex(e => Array.isArray(e) && e.length === 2
        && ((String(e[0]) === first.id && String(e[1]) === node.id)
          || (String(e[0]) === node.id && String(e[1]) === first.id)));
      if (idx >= 0) {
        const [a, b] = d.chain_edges[idx];
        d.chain_edges.splice(idx, 1);
        if (d.edge_meta) {
          delete d.edge_meta[edgeKey(a, b)];
          delete d.edge_meta[edgeKey(b, a)];
        }
      } else {
        const a = nid(first.id), b = nid(node.id);
        d.chain_edges.push([a, b]);
        d.edge_meta = d.edge_meta || {};
        d.edge_meta[edgeKey(a, b)] = { type: "resource", note: "" };
      }
      ed.edgesChanged = true;
      connected = idx < 0;
    } else {
      if (!d.canvas) syncCanvasNodes();
      const c = d.canvas;
      const linkKind = (first.kind === "term" || node.kind === "term") ? "term"
        : (first.kind === "note" || node.kind === "note") ? "note" : "skill";
      const listName = linkKind + "_links";
      if (!Array.isArray(c[listName])) c[listName] = [];
      const idx = c[listName].findIndex(link => {
        const ends = linkEnds(link);
        return ends && ((ends[0] === first.id && ends[1] === node.id)
          || (ends[0] === node.id && ends[1] === first.id));
      });
      if (idx >= 0) c[listName].splice(idx, 1);
      else if (linkKind === "note") c[listName].push({ a: first.id, b: node.id, type: "", note: "" });
      else c[listName].push([first.id, node.id]);
      connected = idx < 0;
    }
    markDirty();
    renderEditor(true);
    toast(connected ? "已建立连线" : "已断开连线");
    return true;
  }

  function paintPicker() {
    const box = $("#edPickGrid");
    if (box && ed && ed.picker) box.innerHTML = pickCardRows(ed.picker);
    const btn = $("#edPickAttrBtn");
    if (btn && ed) {
      const names = [...ed.pickerAttrs].slice(0, 2);
      btn.classList.toggle("on", names.length > 0);
      btn.classList.toggle("ic", names.length > 0);
      btn.innerHTML = M.attrChipContent(names);
      btn.setAttribute("aria-label", names.length ? `属性筛选：${names.join("、")}` : "属性筛选");
    }
  }

  function renderEditor(keepScroll) {
    const body = $("#sheetBody");
    if (!body || !ed) return;
    const top = body.scrollTop;
    body.innerHTML = bodyHTML();
    if (keepScroll) body.scrollTop = top;
    // 连线要在节点卡片真正排版后才能读到矩形，所以渲染完再补画一次。
    scheduleBoardLines({ el: body });
    const foot = $("#sheetFoot");
    if (foot) foot.hidden = !!(ed.picker || ed.termPick || ed.skillPick);
    syncEditorTitle();
  }

  function editorBack() {
    if (!ed) return false;
    if (ed.noteEdit != null) { ed.noteEdit = null; renderEditor(true); return true; }
    if (ed.termView) { ed.termView = null; renderEditor(true); return true; }
    if (ed.termPick) { ed.termPick = null; renderEditor(); return true; }
    if (ed.skillPick) { ed.skillPick = null; renderEditor(); return true; }
    if (ed.picker) { ed.picker = null; renderEditor(); return true; }
    if (ed.manage) { ed.manage = false; renderEditor(); return true; }
    if (ed.tool) { ed.tool = ""; ed.linkFrom = null; renderEditor(true); return true; }
    return false;
  }

  function syncEditorTitle() {
    const btn = $("#sheetHead .sheet-titlebtn");
    if (!btn) return;
    if (ed && ed.termPick) {
      btn.innerHTML = "<i>‹</i><span>选择专有名词</span>";
      btn.setAttribute("aria-label", "返回画布");
      return;
    }
    if (ed && ed.skillPick) {
      btn.innerHTML = "<i>‹</i><span>选择技能</span>";
      btn.setAttribute("aria-label", "返回画布");
      return;
    }
    const rootTitle = ed && ed.isNew ? "新建体系" : "编辑体系";
    btn.innerHTML = ed && ed.manage ? "<i>‹</i><span>返回画布</span>" : `<span>${rootTitle}</span><i>›</i>`;
    btn.setAttribute("aria-label", ed && ed.manage ? "返回画布" : "打开体系信息与删除");
  }

  function markDirty() {
    if (!ed) return;
    ed.dirty = true;
  }

  const AV_DRAG = { press: null, timer: 0, active: null, suppressUntil: 0 };
  const NOTE_DRAG = { press: null, timer: 0, active: null, suppressUntil: 0 };
  const EXTRA_DRAG = { press: null, timer: 0, active: null, suppressUntil: 0 };
  const DRAG_GHOST = { el: null };

  function moveDragGhost(x, y) {
    const g = DRAG_GHOST.el;
    if (!g) return;
    g.style.left = x + "px";
    g.style.top = y + "px";
  }
  function hideDragGhost() {
    if (DRAG_GHOST.el && DRAG_GHOST.el.parentNode) DRAG_GHOST.el.parentNode.removeChild(DRAG_GHOST.el);
    DRAG_GHOST.el = null;
  }
  function showDragGhost(el, x, y) {
    hideDragGhost();
    if (!el) return;
    const g = el.cloneNode(true);
    g.classList.add("seddragghost");
    g.removeAttribute("id");
    g.removeAttribute("data-ed-act");
    document.body.appendChild(g);
    DRAG_GHOST.el = g;
    moveDragGhost(x, y);
  }

  function clearAvatarPress() {
    if (AV_DRAG.timer) clearTimeout(AV_DRAG.timer);
    AV_DRAG.timer = 0;
    AV_DRAG.press = null;
  }

  function beginAvatarDrag(press) {
    if (!ed || !press || AV_DRAG.active || !document.body.contains(press.el)) return;
    const el = press.el;
    const id = String(el.dataset.id);
    const map = boardStore();
    const old = map[id] ? { x: Number(map[id].x), y: Number(map[id].y) } : null;
    const startPos = { x: Number(el.dataset.bx) || 0.12, y: Number(el.dataset.by) || 0.09 };
    el.classList.add("dragging");
    showDragGhost(el, press.x, press.y);
    AV_DRAG.press = null;
    AV_DRAG.timer = 0;
    AV_DRAG.active = {
      el, id, old, startPos, members: allMembers(),
      pointerId: press.pointerId,
      startX: press.x, startY: press.y, moved: false,
      pos: { x: startPos.x, y: startPos.y }, raf: 0,
    };
    document.body.classList.add("sedav-dragging");
  }

  function cleanupAvatarDrag() {
    const a = AV_DRAG.active;
    if (a) {
      if (a.raf) cancelAnimationFrame(a.raf);
      if (a.el) a.el.classList.remove("dragging");
    }
    AV_DRAG.active = null;
    document.body.classList.remove("sedav-dragging");
    hideDragGhost();
    setTrashOver(false);
    clearAvatarPress();
  }

  function trashZone() { return document.querySelector("#sheetBody .sedtrash"); }
  function overTrash(x, y) {
    const el = trashZone();
    if (!el) return false;
    const r = el.getBoundingClientRect();
    return x >= r.left && x <= r.right && y >= r.top && y <= r.bottom;
  }
  function setTrashOver(on) {
    const el = trashZone();
    if (el) el.classList.toggle("over", !!on);
  }
  function dropAvatarToTrash(id) {
    const g = groupOf(id);
    const i = (ed.draft[g] || []).findIndex(x => String(x) === String(id));
    if (i >= 0) removeMember(g, i);
  }

  function finishAvatarDrag(drop) {
    const a = AV_DRAG.active;
    if (!a) { clearAvatarPress(); return; }
    const moved = a.moved, pos = a.pos, id = a.id;
    if (drop && moved && ed) {
      boardStore()[id] = { x: pos.x, y: pos.y };
      ed.dirty = true;
    } else {
      const map = boardStore();
      if (a.old) map[id] = a.old;
      else delete map[id];
      if (a.el) {
        a.el.style.left = (a.startPos.x * 100).toFixed(2) + "%";
        a.el.style.top = (a.startPos.y * 100).toFixed(2) + "%";
      }
      refreshBoardLines(a.members);
    }
    cleanupAvatarDrag();
    if (moved) AV_DRAG.suppressUntil = performance.now() + 500;
    if (drop && moved && ed) renderEditor(true);
  }

  function bindAvatarDrag() {
    document.addEventListener("pointerdown", e => {
      if (!ed || ed.picker || AV_DRAG.active) return;
      if (e.pointerType === "mouse" && e.button !== 0) return;
      const el = e.target.closest && e.target.closest("#sheetBody .sedavgrid .sedav");
      if (!el) return;
      clearAvatarPress();
      const press = { el, x: e.clientX, y: e.clientY, pointerId: e.pointerId };
      AV_DRAG.press = press;
      if (!ed.tool) return;
      AV_DRAG.timer = setTimeout(() => {
        if (AV_DRAG.press === press) beginAvatarDrag(press);
      }, 260);
    }, { passive: true });

    document.addEventListener("pointermove", e => {
      if (AV_DRAG.active) {
        const a = AV_DRAG.active;
        if (e.pointerId !== a.pointerId) return;
        e.preventDefault();
        const board = document.querySelector("#sheetBody .sedboard");
        const area = document.querySelector("#sheetBody .sedavgrid");
        if (board) {
          const r = (area || board).getBoundingClientRect();
          const b = boardDragBounds(a.el, r);
          a.pos = {
            x: Math.max(b.minX, Math.min(b.maxX, (e.clientX - r.left) / Math.max(1, r.width))),
            y: Math.max(b.minY, Math.min(b.maxY, (e.clientY - r.top) / Math.max(1, r.height))),
          };
          if (Math.hypot(e.clientX - a.startX, e.clientY - a.startY) > 3) a.moved = true;
        }
        a.el.style.left = (a.pos.x * 100).toFixed(2) + "%";
        a.el.style.top = (a.pos.y * 100).toFixed(2) + "%";
        moveDragGhost(e.clientX, e.clientY);
        boardStore()[a.id] = { x: a.pos.x, y: a.pos.y };
        paintBoardLinesSoon();
        a.overTrash = overTrash(e.clientX, e.clientY);
        setTrashOver(a.overTrash);
        scheduleBoardLines(a);
        return;
      }
      const p = AV_DRAG.press;
      if (!p || p.pointerId !== e.pointerId) return;
      const dist = Math.hypot(e.clientX - p.x, e.clientY - p.y);
      if (!ed.tool && dist > 4) { beginAvatarDrag(p); return; }
      if (dist > 9) clearAvatarPress();
    }, { passive: false });

    document.addEventListener("pointerup", e => {
      if (AV_DRAG.active) {
        const a = AV_DRAG.active;
        if (e.pointerId !== a.pointerId) return;
        e.preventDefault();
        const trash = !!a.overTrash && a.moved && overTrash(e.clientX, e.clientY);
        const id = a.id;
        if (trash) {
          finishAvatarDrag(false);
          dropAvatarToTrash(id);
        } else {
          finishAvatarDrag(true);
        }
        return;
      }
      const p = AV_DRAG.press;
      if (p && p.pointerId === e.pointerId) clearAvatarPress();
    });

    document.addEventListener("pointercancel", e => {
      if (AV_DRAG.active) {
        if (e.pointerId === AV_DRAG.active.pointerId) finishAvatarDrag(false);
        return;
      }
      const p = AV_DRAG.press;
      if (!p || p.pointerId === e.pointerId) clearAvatarPress();
    });
    document.addEventListener("touchmove", e => {
      if (AV_DRAG.active) e.preventDefault();
    }, { passive: false });
    document.addEventListener("contextmenu", e => {
      if (e.target.closest && e.target.closest("#sheetBody .sedavgrid .sedav")) e.preventDefault();
    });
  }

  function clearNotePress() {
    if (NOTE_DRAG.timer) clearTimeout(NOTE_DRAG.timer);
    NOTE_DRAG.timer = 0;
    NOTE_DRAG.press = null;
  }

  function beginNoteDrag(press) {
    if (!ed || !press || NOTE_DRAG.active || !document.body.contains(press.el)) return;
    const el = press.el;
    const i = Number(el.dataset.i);
    const note = ed.draft.canvas && ed.draft.canvas.notes && ed.draft.canvas.notes[i];
    if (!note) return;
    const key = noteBoardKey(note);
    const map = boardStore();
    const old = map[key] ? { x: Number(map[key].x), y: Number(map[key].y) } : null;
    const startPos = { x: (parseFloat(el.style.left) || 0) / 100, y: (parseFloat(el.style.top) || 0) / 100 };
    NOTE_DRAG.press = null;
    NOTE_DRAG.timer = 0;
    NOTE_DRAG.active = {
      el, note, key, old, startPos, members: allMembers(),
      pointerId: press.pointerId,
      startX: press.x, startY: press.y, moved: false,
      pos: { x: startPos.x, y: startPos.y }, raf: 0,
    };
    el.classList.add("dragging");
    showDragGhost(el, press.x, press.y);
    document.body.classList.add("sednote-dragging");
  }

  function cleanupNoteDrag() {
    const a = NOTE_DRAG.active;
    if (a) {
      if (a.raf) cancelAnimationFrame(a.raf);
      if (a.el) a.el.classList.remove("dragging");
    }
    NOTE_DRAG.active = null;
    document.body.classList.remove("sednote-dragging");
    hideDragGhost();
    setTrashOver(false);
    clearNotePress();
  }

  function finishNoteDrag(drop) {
    const a = NOTE_DRAG.active;
    if (!a) return;
    const moved = a.moved, pos = a.pos;
    if (drop && moved && ed) {
      boardStore()[a.key] = { x: pos.x, y: pos.y };
      const xy = dataXYFromPct(pos, NODE_SIZE.note[0], noteDataHeight(a.note.text || a.note.note));
      a.note.x = xy.x;
      a.note.y = xy.y;
      ed.dirty = true;
      NOTE_DRAG.suppressUntil = performance.now() + 450;
    } else {
      const map = boardStore();
      if (a.old) map[a.key] = a.old;
      else delete map[a.key];
      if (a.el) {
        a.el.style.left = (a.startPos.x * 100).toFixed(2) + "%";
        a.el.style.top = (a.startPos.y * 100).toFixed(2) + "%";
      }
      refreshBoardLines(a.members);
    }
    cleanupNoteDrag();
  }

  function bindNoteDrag() {
    document.addEventListener("pointerdown", e => {
      if (!ed || ed.picker || NOTE_DRAG.active) return;
      if (e.pointerType === "mouse" && e.button !== 0) return;
      const el = e.target.closest && e.target.closest("#sheetBody .sednote");
      if (!el) return;
      clearNotePress();
      const press = { el, x: e.clientX, y: e.clientY, pointerId: e.pointerId };
      NOTE_DRAG.press = press;
      if (!ed.tool) return;
      NOTE_DRAG.timer = setTimeout(() => {
        if (NOTE_DRAG.press === press) beginNoteDrag(press);
      }, 180);
    }, { passive: true });

    document.addEventListener("pointermove", e => {
      if (!NOTE_DRAG.active) {
        const p = NOTE_DRAG.press;
        if (!p || p.pointerId !== e.pointerId) return;
        const dist = Math.hypot(e.clientX - p.x, e.clientY - p.y);
        if (!ed.tool && dist > 4) { beginNoteDrag(p); return; }
        if (dist > 8) clearNotePress();
        return;
      }
      const a = NOTE_DRAG.active;
      if (e.pointerId !== a.pointerId) return;
      e.preventDefault();
      const board = document.querySelector("#sheetBody .sedboard");
      const area = document.querySelector("#sheetBody .sedavgrid");
      if (!board) return;
      const r = (area || board).getBoundingClientRect();
      const b = boardDragBounds(a.el, r);
      a.pos = {
        x: Math.max(b.minX, Math.min(b.maxX, (e.clientX - r.left) / Math.max(1, r.width))),
        y: Math.max(b.minY, Math.min(b.maxY, (e.clientY - r.top) / Math.max(1, r.height))),
      };
      if (Math.hypot(e.clientX - a.startX, e.clientY - a.startY) > 3) {
        a.moved = true;
        NOTE_DRAG.suppressUntil = performance.now() + 700;
      }
      a.el.style.left = (a.pos.x * 100).toFixed(2) + "%";
      a.el.style.top = (a.pos.y * 100).toFixed(2) + "%";
      moveDragGhost(e.clientX, e.clientY);
      boardStore()[a.key] = { x: a.pos.x, y: a.pos.y };
      a.overTrash = overTrash(e.clientX, e.clientY);
      setTrashOver(a.overTrash);
      scheduleBoardLines(a);
    }, { passive: false });

    document.addEventListener("pointerup", e => {
      if (NOTE_DRAG.active) {
        const a = NOTE_DRAG.active;
        if (e.pointerId !== a.pointerId) return;
        e.preventDefault();
        const trash = !!a.overTrash && a.moved && overTrash(e.clientX, e.clientY);
        const index = a.note ? ed.draft.canvas.notes.indexOf(a.note) : -1;
        if (trash) {
          finishNoteDrag(false);
          if (index >= 0) deleteNote(index);
        } else {
          finishNoteDrag(true);
        }
        return;
      }
      const p = NOTE_DRAG.press;
      if (p && p.pointerId === e.pointerId) clearNotePress();
    });

    document.addEventListener("pointercancel", e => {
      if (NOTE_DRAG.active) {
        if (e.pointerId === NOTE_DRAG.active.pointerId) finishNoteDrag(false);
        return;
      }
      const p = NOTE_DRAG.press;
      if (!p || p.pointerId === e.pointerId) clearNotePress();
    });
    document.addEventListener("touchmove", e => {
      if (NOTE_DRAG.active) e.preventDefault();
    }, { passive: false });
  }

  function clearExtraPress() {
    if (EXTRA_DRAG.timer) clearTimeout(EXTRA_DRAG.timer);
    EXTRA_DRAG.timer = 0;
    EXTRA_DRAG.press = null;
  }

  function beginExtraDrag(press, kind) {
    if (!ed || !press || EXTRA_DRAG.active || !document.body.contains(press.el)) return;
    const el = press.el;
    const c = ed.draft.canvas || {};
    let key = "", item = null;
    if (kind === "term") {
      const t = String(el.dataset.t || "");
      item = (c.terms || []).find(row => String(row.t) === t);
      key = termBoardKey(t);
    } else {
      const k = String(el.dataset.key || "");
      item = (c.skills || []).find(row => String(row.key) === k);
      key = skillBoardKey({ key: k });
    }
    if (!item) return;
    const map = boardStore();
    const old = map[key] ? { x: Number(map[key].x), y: Number(map[key].y) } : null;
    const startPos = { x: (parseFloat(el.style.left) || 0) / 100, y: (parseFloat(el.style.top) || 0) / 100 };
    EXTRA_DRAG.press = null;
    EXTRA_DRAG.timer = 0;
    EXTRA_DRAG.active = {
      el, kind, key, item, old, startPos, members: allMembers(),
      pointerId: press.pointerId,
      startX: press.x, startY: press.y, moved: false,
      pos: { x: startPos.x, y: startPos.y }, raf: 0, overTrash: false,
    };
    el.classList.add("dragging");
    showDragGhost(el, press.x, press.y);
    document.body.classList.add("sedcard-dragging");
  }

  function cleanupExtraDrag() {
    const a = EXTRA_DRAG.active;
    if (a) {
      if (a.raf) cancelAnimationFrame(a.raf);
      if (a.el) a.el.classList.remove("dragging");
    }
    EXTRA_DRAG.active = null;
    document.body.classList.remove("sedcard-dragging");
    hideDragGhost();
    setTrashOver(false);
    clearExtraPress();
  }

  function finishExtraDrag(drop) {
    const a = EXTRA_DRAG.active;
    if (!a) return;
    const moved = a.moved, pos = a.pos;
    if (drop && moved && ed) {
      boardStore()[a.key] = { x: pos.x, y: pos.y };
      const size = a.kind === "term" ? NODE_SIZE.term : NODE_SIZE.skill;
      const xy = dataXYFromPct(pos, size[0], size[1]);
      a.item.x = xy.x;
      a.item.y = xy.y;
      ed.dirty = true;
      EXTRA_DRAG.suppressUntil = performance.now() + 500;
    } else {
      const map = boardStore();
      if (a.old) map[a.key] = a.old;
      else delete map[a.key];
      if (a.el) {
        a.el.style.left = (a.startPos.x * 100).toFixed(2) + "%";
        a.el.style.top = (a.startPos.y * 100).toFixed(2) + "%";
      }
      refreshBoardLines(a.members);
    }
    cleanupExtraDrag();
    if (drop && moved && ed) renderEditor(true);
  }

  function bindExtraDrag() {
    document.addEventListener("pointerdown", e => {
      if (!ed || ed.picker || ed.termPick || ed.skillPick || EXTRA_DRAG.active) return;
      if (e.pointerType === "mouse" && e.button !== 0) return;
      const el = e.target.closest && e.target.closest("#sheetBody .sedtermcard, #sheetBody .sedskskill");
      if (!el) return;
      const kind = el.classList.contains("sedtermcard") ? "term" : "skill";
      clearExtraPress();
      const press = { el, kind, x: e.clientX, y: e.clientY, pointerId: e.pointerId };
      EXTRA_DRAG.press = press;
      if (!ed.tool) return;
      EXTRA_DRAG.timer = setTimeout(() => {
        if (EXTRA_DRAG.press === press) beginExtraDrag(press, kind);
      }, 220);
    }, { passive: true });

    document.addEventListener("pointermove", e => {
      if (!EXTRA_DRAG.active) {
        const p = EXTRA_DRAG.press;
        if (!p || p.pointerId !== e.pointerId) return;
        const dist = Math.hypot(e.clientX - p.x, e.clientY - p.y);
        if (!ed.tool && dist > 10) { beginExtraDrag(p, p.kind); return; }
        if (dist > 8) clearExtraPress();
        return;
      }
      const a = EXTRA_DRAG.active;
      if (e.pointerId !== a.pointerId) return;
      e.preventDefault();
      const board = document.querySelector("#sheetBody .sedboard");
      const area = document.querySelector("#sheetBody .sedavgrid");
      if (!board) return;
      const r = (area || board).getBoundingClientRect();
      const b = boardDragBounds(a.el, r);
      a.pos = {
        x: Math.max(b.minX, Math.min(b.maxX, (e.clientX - r.left) / Math.max(1, r.width))),
        y: Math.max(b.minY, Math.min(b.maxY, (e.clientY - r.top) / Math.max(1, r.height))),
      };
      if (Math.hypot(e.clientX - a.startX, e.clientY - a.startY) > 8) {
        a.moved = true;
        EXTRA_DRAG.suppressUntil = performance.now() + 700;
      }
      a.el.style.left = (a.pos.x * 100).toFixed(2) + "%";
      a.el.style.top = (a.pos.y * 100).toFixed(2) + "%";
      moveDragGhost(e.clientX, e.clientY);
      boardStore()[a.key] = { x: a.pos.x, y: a.pos.y };
      a.overTrash = overTrash(e.clientX, e.clientY);
      setTrashOver(a.overTrash);
      scheduleBoardLines(a);
    }, { passive: false });

    document.addEventListener("pointerup", e => {
      if (EXTRA_DRAG.active) {
        const a = EXTRA_DRAG.active;
        if (e.pointerId !== a.pointerId) return;
        e.preventDefault();
        const trash = !!a.overTrash && a.moved && overTrash(e.clientX, e.clientY);
        const kind = a.kind, key = a.key, item = a.item;
        if (trash) {
          finishExtraDrag(false);
          if (kind === "term") removeTermCard(item.t);
          else removeSkillCard(item.key || key);
        } else {
          finishExtraDrag(true);
        }
        return;
      }
      const p = EXTRA_DRAG.press;
      if (p && p.pointerId === e.pointerId) {
        const dist = Math.hypot(e.clientX - p.x, e.clientY - p.y);
        if (p.kind === "term" && dist < 10 && ed && !ed.picker && ed.tool !== "edge") {
          const t = String(p.el && p.el.dataset ? p.el.dataset.t : "").trim();
          if (t) {
            e.preventDefault();
            ed.termView = t;
            renderEditor(true);
          }
        }
        clearExtraPress();
      }
    });

    document.addEventListener("pointercancel", e => {
      if (EXTRA_DRAG.active) {
        if (e.pointerId === EXTRA_DRAG.active.pointerId) finishExtraDrag(false);
        return;
      }
      const p = EXTRA_DRAG.press;
      if (!p || p.pointerId === e.pointerId) clearExtraPress();
    });
    document.addEventListener("touchmove", e => {
      if (EXTRA_DRAG.active) e.preventDefault();
    }, { passive: false });
  }

  function addMember(g, id) {
    const d = ed.draft;
    if (!d[g]) d[g] = [];
    if (allMembers().some(x => String(x) === String(id))) {
      toast("这只精灵已经在体系里");
      return;
    }
    if (d[g].length >= MAX[g]) {
      toast(`${LABEL[g]}最多 ${MAX[g]} 只`);
      return;
    }
    d[g].push(nid(id));
    ensureBoardPositions();
    ed.membersChanged = true;
    ed.picker = null;
    markDirty();
    syncCanvasNodes();
    renderEditor(true);
  }

  function removeMember(g, i) {
    const d = ed.draft;
    const id = d[g][i];
    if (id == null) return;
    d[g].splice(i, 1);
    if (d.canvas && d.canvas.board) delete d.canvas.board[String(id)];
    d.chain_edges = (d.chain_edges || []).filter(e => String(e[0]) !== String(id) && String(e[1]) !== String(id));
    ed.membersChanged = true;
    ed.edgesChanged = true;
    markDirty();
    syncCanvasNodes();
    renderEditor(true);
  }

  function syncCanvasNodes() {
    const d = ed.draft;
    const members = allMembers();
    if (!d.canvas) {
      d.canvas = { nodes: [], notes: [], skills: [], skill_links: [], terms: [], term_links: [], note_links: [] };
    }
    const c = d.canvas;
    if (!Array.isArray(c.nodes)) c.nodes = [];
    const old = new Map(c.nodes.map(n => [String(n.id), n]));
    const frame = canvasFrameOf(c);
    const map = boardStore();
    // 新成员排在已有节点下方，不要用固定的 3 列起点盖住老节点。
    const bottom = c.nodes.length ? Math.max(...c.nodes.map(n => M.num(n.y, 0))) + 140 : 20;
    let missing = 0;
    c.nodes = members.slice(0, NODES_MAX).map((id, i) => {
      const found = old.get(String(id));
      const p = found ? { x: M.num(found.x, 0), y: M.num(found.y, 0) } : {
        x: 20 + (missing % 3) * 132,
        y: bottom + Math.floor(missing++ / 3) * 128,
      };
      const bp = map[String(id)];
      if (bp && frame && Number.isFinite(Number(bp.x)) && Number.isFinite(Number(bp.y))) {
        p.x = Math.round(frame.minX + Number(bp.x) * frame.w - NODE_SIZE.pet[0] / 2);
        p.y = Math.round(frame.minY + Number(bp.y) * frame.h - NODE_SIZE.pet[1] / 2);
      }
      return Object.assign({}, found || {}, { id: nid(id), x: p.x, y: p.y });
    });
    pruneCanvasLinks();
  }

  function pruneCanvasLinks() {
    const d = ed.draft;
    const c = d.canvas;
    if (!c) return;
    const members = new Set(allMembers().map(String));
    const keep = id => {
      const s = String(id);
      return s.startsWith("T:") || s.startsWith("n") || s.startsWith("s:")
        || members.has(s) || !!eff(s);
    };
    if (Array.isArray(c.skills)) {
      const deadSkills = new Set(c.skills
        .filter(s => s && s.pet != null && !members.has(String(s.pet)))
        .map(s => String(s.key)));
      c.skills = c.skills.filter(s => !s || s.pet == null || members.has(String(s.pet)));
      if (Array.isArray(c.skill_links)) {
        c.skill_links = c.skill_links.filter(pair => Array.isArray(pair) && pair.length === 2
          && !deadSkills.has(String(pair[0])) && !deadSkills.has(String(pair[1])));
      }
    }
    if (Array.isArray(c.term_links)) {
      c.term_links = c.term_links.filter(pair => Array.isArray(pair) && pair.length === 2
        && keep(pair[0]) && keep(pair[1]));
    }
    if (Array.isArray(c.note_links)) {
      c.note_links = c.note_links.filter(pair => {
        const ends = noteLinkEnds(pair);
        return ends && keep(ends[0]) && keep(ends[1]);
      });
    }
  }

  function pruneEdgeMeta() {
    const d = ed.draft;
    const next = {};
    (d.chain_edges || []).forEach(e => {
      const k = edgeKey(e[0], e[1]);
      const old = (d.edge_meta || {})[k] || {};
      next[k] = Object.assign({ type: "resource" }, old);
      if (!next[k].type) next[k].type = "resource";
      if (next[k].note == null) next[k].note = "";
    });
    d.edge_meta = next;
  }

  function addNoteAt(clientX, clientY) {
    const d = ed.draft;
    if (!d.canvas) syncCanvasNodes();
    const c = d.canvas;
    if (!Array.isArray(c.notes)) c.notes = [];
    if (c.notes.length >= NOTES_MAX) {
      toast(`备注最多 ${NOTES_MAX} 条`);
      return;
    }
    let id = "";
    do { id = "n" + Math.random().toString(36).slice(2, 8); } while (c.notes.some(n => String(n.id) === id));
    const i = c.notes.length;
    const board = document.querySelector("#sheetBody .sedboard");
    const area = document.querySelector("#sheetBody .sedavgrid");
    let p;
    if (board && Number.isFinite(clientX) && Number.isFinite(clientY)) {
      const r = (area || board).getBoundingClientRect();
      const b = boardBoundsFor(Math.min(150, r.width * 0.42), 60, r);
      p = {
        x: Math.max(b.minX, Math.min(b.maxX, (clientX - r.left) / Math.max(1, r.width))),
        y: Math.max(b.minY, Math.min(b.maxY, (clientY - r.top) / Math.max(1, r.height))),
      };
    } else {
      p = noteBoardPos({ id }, i);
    }
    boardStore()[noteBoardKey({ id })] = { x: p.x, y: p.y };
    const xy = dataXYFromPct(p, NODE_SIZE.note[0], 40);
    c.notes.push({ id, x: xy.x, y: xy.y, text: "" });
    ed.noteEdit = i;
    markDirty();
    renderEditor(true);
    setTimeout(() => { const t = $("#sedNoteText"); if (t) t.focus(); }, 30);
  }

  function deleteNote(i) {
    const d = ed.draft;
    const c = d.canvas;
    if (!c || !Array.isArray(c.notes) || !c.notes[i]) return;
    const id = String(c.notes[i].id);
    c.notes.splice(i, 1);
    const map = boardStore();
    delete map[noteBoardKey({ id })];
    if (Array.isArray(c.note_links)) {
      c.note_links = c.note_links.filter(link => {
        const ends = noteLinkEnds(link);
        return !ends || (ends[0] !== id && ends[1] !== id);
      });
    }
    markDirty();
    renderEditor(true);
  }

  function firstOpenGroup() {
    for (const [g] of GROUPS) {
      if ((ed.draft[g] || []).length < MAX[g]) return g;
    }
    return null;
  }

  function onClick(e) {
    if (!ed) return;
    const btn = e.target.closest("[data-ed-act]");
    if (!btn) {
      const board = e.target.closest("#sheetBody .sedboard");
      if (board && ed.tool === "note" && ed.noteEdit == null
          && !e.target.closest(".sednote, .sedav, .sedtermcard, .sedskskill, .sedtermview, .sednoteedit")) {
        addNoteAt(e.clientX, e.clientY);
      }
      return;
    }
    e.preventDefault();
    e.stopPropagation();
    const act = btn.dataset.edAct;
    if (act === "pick") {
      const g = firstOpenGroup();
      if (!g) { toast("体系成员已满"); return; }
      ed.picker = g;
      ed.q = "";
      ed.pickerAttrs.clear();
      renderEditor();
      setTimeout(() => { const q = $("#edPickQ"); if (q) q.focus(); }, 30);
      return;
    }
    if (act === "pick-close") {
      ed.picker = null;
      ed.q = "";
      ed.pickerAttrs.clear();
      renderEditor(true);
      return;
    }
    if (act === "pick-attr") {
      // 17. 体系编辑选人也用和图鉴同一套属性筛选页，不再内嵌面板。
      M.openSectionFilter("attr", {
        attrs: [...ed.pickerAttrs], strict: ed.pickerStrict,
      }, {
        nodes: M.allIds().map(id => eff(id)).filter(Boolean),
        onApply(tmp) {
          ed.pickerAttrs = new Set(tmp.attrs);
          ed.pickerStrict = !!tmp.strict;
          M.prefs.setAttrStrict(ed.pickerStrict);
          renderEditor(true);
        },
      });
      return;
    }
    if (act === "tool") {
      ed.tool = ed.tool === btn.dataset.tool ? "" : btn.dataset.tool;
      ed.noteEdit = null;
      if (ed.tool !== "edge") ed.linkFrom = null;
      renderEditor(true);
      return;
    }
    if (act === "term-pick-close") { ed.termPick = null; renderEditor(true); return; }
    if (act === "skill-pick-close") { ed.skillPick = null; renderEditor(true); return; }
    if (act === "term-pick-add") {
      if (ed.termPick) addTermCard(ed.termPick.pet, btn.dataset.t);
      return;
    }
    if (act === "skill-pick-add") {
      if (ed.skillPick) addSkillCard(ed.skillPick.pet, (ed.skillPick.rows || [])[Number(btn.dataset.i)]);
      return;
    }
    if (act === "term-open") {
      if (performance.now() < NOTE_DRAG.suppressUntil || performance.now() < EXTRA_DRAG.suppressUntil) return;
      if (ed.tool === "edge") { toggleLinkNode("term", termKeyOf(btn.dataset.t)); return; }
      ed.termView = btn.dataset.t;
      renderEditor(true);
      return;
    }
    if (act === "term-view-close") { ed.termView = null; renderEditor(true); return; }
    if (act === "skill-card") {
      if (performance.now() < NOTE_DRAG.suppressUntil || performance.now() < EXTRA_DRAG.suppressUntil) return;
      if (ed.tool === "edge") { toggleLinkNode("skill", btn.dataset.key); return; }
      const sk = skillOfKey(btn.dataset.key);
      if (sk) { M.openSkillSheet(sk); return; }
      toast(skillNameByKey(btn.dataset.key) || "技能");
      return;
    }
    if (act === "trash") { toast("把头像、备注、名词或技能拖到这里删除"); return; }
    if (act === "manage") {
      if (ed.picker) return;
      if (ed.termPick || ed.skillPick) { ed.termPick = null; ed.skillPick = null; renderEditor(true); return; }
      ed.manage = !ed.manage;
      ed.tool = "";
      ed.noteEdit = null;
      ed.linkFrom = null;
      renderEditor(true);
      syncEditorTitle();
      return;
    }
    if (act === "sel") {
      if (performance.now() < AV_DRAG.suppressUntil) return;
      if (ed.tool === "term") { openTermPicker(btn.dataset.id); return; }
      if (ed.tool === "skill") { openSkillPicker(btn.dataset.id); return; }
      if (ed.tool === "edge") { toggleLinkNode("pet", btn.dataset.id); return; }
      // 普通模式下点头像不再弹「组成/补位/被克制 + 移出体系」面板；删除走工具条的删除（拖进垃圾桶）。
      return;
    }
    if (act === "delete-system") { deleteCurrentSystem(); return; }
    if (act === "add") { addMember(btn.dataset.g, btn.dataset.id); return; }
    if (act === "note-open") {
      if (performance.now() < NOTE_DRAG.suppressUntil) return;
      if (ed.tool === "edge") {
        const note = ed.draft.canvas && ed.draft.canvas.notes && ed.draft.canvas.notes[Number(btn.dataset.i)];
        if (note) toggleLinkNode("note", note.id);
        return;
      }
      ed.noteEdit = Number(btn.dataset.i);
      renderEditor(true);
      setTimeout(() => { const t = $("#sedNoteText"); if (t) t.focus(); }, 30);
      return;
    }
    if (act === "note-close") { ed.noteEdit = null; renderEditor(true); return; }
    if (act === "note-save") {
      const i = ed.noteEdit;
      const c = ed.draft.canvas;
      const t = $("#sedNoteText");
      if (c && Array.isArray(c.notes) && c.notes[i] && t) {
        c.notes[i].text = t.value.slice(0, NOTE_MAX);
        markDirty();
      }
      ed.noteEdit = null;
      renderEditor(true);
      return;
    }
    if (act === "note-remove") {
      const i = ed.noteEdit;
      ed.noteEdit = null;
      deleteNote(i);
      return;
    }
    if (act === "note-del") { deleteNote(Number(btn.dataset.i)); return; }
  }

  function onInput(e) {
    if (!ed) return;
    const t = e.target;
    if (t.dataset.edPickq) {
      ed.q = t.value;
      paintPicker();
      return;
    }
    if (t.dataset.edField === "name") {
      ed.draft.name = t.value.slice(0, 24);
      markDirty();
      return;
    }
    if (t.dataset.edField === "carrier") {
      ed.draft.carrier = t.value;
      markDirty();
      return;
    }
    if (t.dataset.edField === "section_note") {
      ed.draft.section_note = t.value.slice(0, SECTION_NOTE_MAX);
      markDirty();
      return;
    }
    if (t.id === "sedNoteText") {
      const i = ed.noteEdit;
      const c = ed.draft.canvas;
      if (c && Array.isArray(c.notes) && c.notes[i]) {
        c.notes[i].text = t.value.slice(0, NOTE_MAX);
        markDirty();
      }
    }
  }

  function validate() {
    const d = ed.draft;
    const name = String(d.name || "").trim();
    if (!name) return "体系名称不能为空";
    if (name.length > 24) return "体系名称最多 24 字";
    if (/[\\/:*?"<>|]/.test(name)) return "名称不能包含斜杠或特殊符号";
    if (ed.isNew && M.systemByKey(name)) return "这个体系已经存在";
    const ids = allMembers();
    // 新建体系允许先只填名称落盘，再进去补成员；已有体系仍要求至少一名成员。
    if (!ids.length && !ed.isNew) return "至少保留一名成员";
    const seen = new Set();
    for (const g of ["core", "support", "counter"]) {
      if (d[g].length > MAX[g]) return `${LABEL[g]}最多 ${MAX[g]} 只`;
      for (const id of d[g]) {
        if (seen.has(String(id))) return "同一只精灵不能同时出现在两个分组";
        seen.add(String(id));
      }
    }
    if (ids.length > NODES_MAX) return `画布节点最多 ${NODES_MAX} 个`;
    const known = new Set([...M.allIds(), ...M.allFullIds(), ...ids].map(String));
    const pair = new Set();
    for (const e of d.chain_edges || []) {
      if (!Array.isArray(e) || e.length !== 2) return "有联动缺少端点";
      if (String(e[0]) === String(e[1])) return "联动起点和终点不能相同";
      if (!known.has(String(e[0])) || !known.has(String(e[1]))) return "联动端点不在可用精灵里";
      const a = String(e[0]), b = String(e[1]);
      const k = a < b ? a + "|" + b : b + "|" + a;
      if (pair.has(k)) return "存在重复联动";
      pair.add(k);
      const meta = (d.edge_meta || {})[edgeKey(e[0], e[1])] || {};
      if (String(meta.note || "").length > EDGE_NOTE_MAX) return "联动备注太长";
    }
    if (String(d.section_note || "").length > SECTION_NOTE_MAX) return "体系说明太长";
    const notes = (d.canvas && d.canvas.notes) || [];
    if (notes.length > NOTES_MAX) return `画布备注最多 ${NOTES_MAX} 条`;
    for (const n of notes) {
      if (String(n.text || "").length > NOTE_MAX) return "单条画布备注太长";
    }
    return "";
  }

  async function save() {
    if (!ed) return;
    const err = validate();
    if (err) { toast(err); return; }
    const isNew = !!ed.isNew;
    if (ed.membersChanged) syncCanvasNodes();
    if (ed.edgesChanged) pruneEdgeMeta();
    syncNoteXY();
    const item = clone(ed.draft);
    // 体系以名称同时作为 key 与文件名；新建时在保存这一刻才把空 key 定为名称。
    if (isNew) {
      const name = String(item.name || "").trim();
      item.key = name;
      item.name = name;
    }
    // 只保留主站字段；$schema/exported_at/members 由 core 保存时统一补。
    delete item.$schema;
    delete item.exported_at;
    delete item.members;
    const btn = $("#edSave");
    if (btn) { btn.disabled = true; btn.textContent = "保存中…"; }
    try {
      await M.saveSystem(item);
      ed.dirty = false;
      ed.isNew = false;
      ed.draft.key = item.key;
      ed.draft.name = item.name;
      closeSheet(true);
      if (isNew) {
        toast("已新建 " + item.name);
        M.navigate("/system/" + encodeURIComponent(item.name));
      } else {
        toast("已保存 " + (item.name || item.key));
        M.render();
      }
    } catch (e) {
      toast("保存失败：" + ((e && e.message) || e));
      if (btn) { btn.disabled = false; btn.textContent = "保存到体系文件"; }
    }
  }

  async function cancel() {
    if (!ed) { closeSheet(); return; }
    if (ed.dirty) {
      const ok = await M.askConfirm("放弃这次修改？", "成员、联动或备注还没有写进体系文件。", "放弃");
      if (!ok) return;
    }
    ed.dirty = false;
    closeSheet();
  }

  async function deleteCurrentSystem() {
    if (!ed) return;
    const draft = ed.draft;
    const name = draft.name || draft.key;
    const ok = await M.askConfirm("删除体系", `确定删除「${name}」？删除后不能撤销。`, "删除");
    if (!ok) return;
    try {
      await M.deleteSystem(draft);
      M.closeSheet(true);
      M.toast("体系已删除");
      M.navigate("/systems", { replace: true });
    } catch (e) {
      toast("删除失败：" + (e.message || e));
    }
  }

  function onFootClick(e) {
    const btn = e.target.closest("[data-ed-act]");
    if (!btn) return;
    e.preventDefault();
    e.stopPropagation();
    if (btn.dataset.edAct === "save") save();
    else if (btn.dataset.edAct === "cancel") cancel();
  }

  M.on("sys-edit", openFromHash);
  M.openNewSystemEditor = openNewSystemEditor;
  bindAvatarDrag();
  bindNoteDrag();
  bindExtraDrag();
})();



