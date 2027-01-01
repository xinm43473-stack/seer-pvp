/* 图鉴 · 二级页：精灵详情（立绘 / 六维 / 定位 / 魂印 / 备注 / 技能 / 关系） */
(function () {
  "use strict";
  const M = window.M;
  const { $, esc, eff, avatarOf, portraitOf, raceOf } = M;

  const ui = { id: "", mode: "ex", modePicked: false, keyOnly: readKeyOnly(), editing: false };
  const soulPickId = {};
  const boostOff = {};
  const fifthPick = {};
  const pickUi = { kind: "role", flt: null, render: null, pool: null };
  const rolePick = { customOpen: false };
  let effectSeq = 0;

  function readKeyOnly() {
    try { return localStorage.getItem(M.LS.keyOnly) === "1"; } catch (e) { return false; }
  }

  // 字段限制只从 schema 读；这里只保留 schema 缺字段时的兜底值。
  const FIELD_SPEC = new Map(((M.SCHEMA && M.SCHEMA.fields) || []).map(f => [f.key, f]));
  function cap(key, name, fallback) {
    const spec = FIELD_SPEC.get(key) || {};
    const value = Number(spec[name]);
    return Number.isFinite(value) && value > 0 ? value : fallback;
  }
  const KEY_MAX = cap("key_skills", "max_items", 12);
  const NOTE_MAX = cap("note", "max", (M.LIMITS && M.LIMITS.note_max) || 4000);
  const PICK_NOTE_MAX = 300; // 相似定位 / 对策卡成员备注上限，与桌面端一致
  // 评级档位唯一口径来自 schema（terms.rating），手机端与桌面端共用，不在前端另藏词表。
  const RATING_OPTIONS = ((M.SCHEMA && M.SCHEMA.terms && M.SCHEMA.terms.rating) || []).slice();

  const RACE_LABELS = ["体力", "攻击", "防御", "特攻", "特防", "速度"];
  const STAT_CODES = ["hp", "atk", "def", "spa", "spd", "spe"];
  function statMarksOf(n) {
    const raw = n && n.stat_marks;
    if (!Array.isArray(raw)) return [];
    return STAT_CODES.filter(c => raw.indexOf(c) >= 0);
  }
  const TERM_ORDER = ["ex", "eff", "timing"];
  const TERM_META = {
    ex: { name: "精灵专属名词", color: "#d94a86", deep: "#8e2450" },
    eff: { name: "通用效果名词", color: "#2fa96b", deep: "#166b44" },
    timing: { name: "时点名词", color: "#3d84d6", deep: "#1f4f8a" },
  };

  function sectorPath(cx, cy, r1, r2, a0, a1) {
    const rad = Math.PI / 180, x = (r, a) => cx + r * Math.cos(a * rad), y = (r, a) => cy + r * Math.sin(a * rad);
    const large = (a1 - a0) > 180 ? 1 : 0;
    return `M${x(r2, a0).toFixed(2)} ${y(r2, a0).toFixed(2)}`
      + `A${r2} ${r2} 0 ${large} 1 ${x(r2, a1).toFixed(2)} ${y(r2, a1).toFixed(2)}`
      + `L${x(r1, a1).toFixed(2)} ${y(r1, a1).toFixed(2)}`
      + `A${r1} ${r1} 0 ${large} 0 ${x(r1, a0).toFixed(2)} ${y(r1, a0).toFixed(2)}Z`;
  }

  function dialSvg(mode) {
    const meta = TERM_META[mode] || TERM_META.eff;
    const segs = TERM_ORDER.map((m, i) => {
      const a0 = -90 + i * 120 + 2.4, a1 = -90 + (i + 1) * 120 - 2.4, on = m === mode;
      const c = TERM_META[m].color;
      return on
        ? `<path class="dsec" d="${sectorPath(20, 20, 8.4, 16.6, a0, a1)}" fill="${c}"/>`
        : `<path class="dsec" d="${sectorPath(20, 20, 8.4, 14.8, a0, a1)}" fill="${c}" opacity=".42"/>`;
    }).join("");
    return `<svg width="38" height="38" viewBox="0 0 40 40" aria-hidden="true">
      <circle cx="20" cy="20" r="16.2" fill="none" stroke="${meta.color}" stroke-opacity=".45" stroke-width="1"/>
      ${segs}
      <circle cx="20" cy="20" r="8.2" fill="none" stroke="#fff" stroke-opacity=".92" stroke-width="1.2"/>
      <circle class="dcore" cx="20" cy="20" r="7" fill="${meta.deep}"/>
      <circle cx="20" cy="20" r="2.6" fill="#fff" fill-opacity=".95"/></svg>`;
  }

  function dialHtml(mode) {
    const meta = TERM_META[mode] || TERM_META.eff;
    const next = TERM_META[TERM_ORDER[(TERM_ORDER.indexOf(mode) + 1) % 3]];
    return `<button class="dial" type="button" data-act="term-cycle"
      title="名词解释：${esc(meta.name)}（点击切到${esc(next.name)}）"
      aria-label="名词解释显示模式：${esc(meta.name)}">${dialSvg(mode)}<span class="dlbl" style="color:${meta.color}">${esc(meta.name)}解释</span></button>`;
  }

  function ratingOf(n) { return String(n.rating || "").trim() || "暂无评级"; }

  /* ---------- 技能左侧图标：属性图标 = 技能图标（与图鉴、编辑弹层同一套） ---------- */
  function raceAdvOf(n) {
    const adv = ((M.DATA && M.DATA.race_adv) || {})[String(n && n.id)];
    return adv && Array.isArray(adv.v) && adv.v.length >= 7 ? adv : null;
  }

  function raceViewOf(n) {
    const base = raceOf(n);
    const adv = raceAdvOf(n);
    if (!adv) return base;
    const versions = M.soulVersions(n);
    const latest = versions[0];
    if (versions.length < 2) return boostOff[String(n && n.id)] ? base : adv.v;
    const curId = soulPickId[String(n.id)] || (latest && latest.id);
    if (!curId || !latest) return base;
    return String(adv.s) === String(curId) ? adv.v : base;
  }

  function raceStatsHtml(n) {
    const r = raceViewOf(n);
    const total = r ? esc(r[6] == null ? r.slice(0, 6).reduce((a, b) => a + (+b || 0), 0) : r[6]) : "—";
    const order = [1, 3, 2, 4, 5, 0];
    const atk = r && r[1] != null ? Number(r[1]) : NaN;
    const spa = r && r[3] != null ? Number(r[3]) : NaN;
    const weakAt = Number.isFinite(atk) && Number.isFinite(spa) && atk !== spa
      ? (atk > spa ? 3 : 1) : -1;
    const marks = statMarksOf(n);
    const editing = ui.editing;
    return `<div class="hrstats">
          <div class="hrstats-h"><b>种族值</b><span>总和 <em>${total}</em></span></div>
          ${r ? `<div class="hrgrid">${order.map(i => {
            const code = STAT_CODES[i], on = marks.indexOf(code) >= 0;
            const cls = `cell${i === weakAt ? " weak" : ""}${on ? " marked" : ""}`;
            const inner = `<span class="k">${RACE_LABELS[i]}</span><span class="num"><span class="v">${esc(r[i] == null ? "—" : r[i])}</span><span class="mk" aria-hidden="true">◀</span></span>`;
            return editing
              ? `<button type="button" class="${cls}" data-act="race-mark" data-stat="${code}" aria-pressed="${on}" title="点击标记为重点：${RACE_LABELS[i]}">${inner}</button>`
              : `<div class="${cls}">${inner}</div>`;
          }).join("")}</div>` : `<div class="empty compact">暂无种族值</div>`}
        </div>`;
  }

  const editSave = { timer: 0, busy: false, again: false, offlineWarned: false };
  async function flushEditSave() {
    if (!M.state.online) return;
    if (editSave.busy) { editSave.again = true; return; }
    editSave.busy = true;
    clearTimeout(editSave.timer);
    editSave.timer = 0;
    try {
      await M.Bridge.save();
    } catch (e) {
      if (/正在保存/.test(String((e && e.message) || e))) editSave.again = true;
      else M.toast("保存失败：" + ((e && e.message) || e), 3600);
    } finally {
      editSave.busy = false;
      if (editSave.again && M.state.online) {
        editSave.again = false;
        clearTimeout(editSave.timer);
        editSave.timer = setTimeout(() => { editSave.timer = 0; flushEditSave(); }, 120);
      }
    }
  }
  function saveEditSoon(delay) {
    if (!M.state.online) {
      if (!editSave.offlineWarned) {
        editSave.offlineWarned = true;
        M.toast("离线预览：修改仅本次会话有效", 2200);
      }
      return;
    }
    if (editSave.busy) { editSave.again = true; return; }
    clearTimeout(editSave.timer);
    editSave.timer = setTimeout(() => { editSave.timer = 0; flushEditSave(); }, delay == null ? 120 : delay);
  }
  function flushEditNow() {
    clearTimeout(editSave.timer);
    editSave.timer = 0;
    if (M.state.online) flushEditSave();
  }
  function patchEdit(patch) {
    const key = String(ui.id);
    if (!key) return;
    M.state.edits[key] = Object.assign({}, M.state.edits[key], patch);
    M.state.dataRev = (M.state.dataRev || 0) + 1;
  }
  function toggleRaceMark(code) {
    if (!ui.editing || STAT_CODES.indexOf(code) < 0) return;
    const key = String(ui.id);
    const n = eff(key);
    if (!n) return;
    const cur = statMarksOf(n);
    const on = cur.indexOf(code) < 0;
    const next = STAT_CODES.filter(c => c === code ? on : cur.indexOf(c) >= 0);
    patchEdit({ stat_marks: next });
    const cell = document.querySelector(`.heroRace .hrgrid [data-act="race-mark"][data-stat="${code}"]`);
    if (cell) {
      cell.classList.toggle("marked", on);
      cell.setAttribute("aria-pressed", String(on));
    }
    saveEditSoon(100);
  }

  function roleSplitOf(n) {
    const cls = [];
    const own = [];
    ((n && n.classes) || []).forEach(v => {
      const s = String(v == null ? "" : v).trim();
      if (s && M.ROLE_CLASS_SET.has(s) && !cls.includes(s)) cls.push(s);
    });
    cls.sort((a, b) => M.ROLE_CLASSES.indexOf(a) - M.ROLE_CLASSES.indexOf(b));
    ((n && n.roles) || []).forEach(v => {
      const s = String(v == null ? "" : v).trim();
      if (s && !M.ROLE_CLASS_SET.has(s) && !own.includes(s) && !cls.includes(s)) own.push(s);
    });
    return { classes: cls, roles: own };
  }

  function roleCardHtml(n) {
    const tags = M.roleTagsOf(n);
    const editing = ui.editing;
    const chips = tags.map(t => editing
      ? `<span class="rolechip ${t.kind === "cls" ? "cls" : "own"}">${esc(t.v)}<button class="rolechip-x" type="button" data-act="role-remove" data-kind="${t.kind}" data-v="${esc(t.v)}" aria-label="移除定位 ${esc(t.v)}">×</button></span>`
      : `<button class="rolechip ${t.kind === "cls" ? "cls" : "own"}" type="button" data-act="role-tag-filter" data-v="${esc(t.v)}" title="查看定位含「${esc(t.v)}」的精灵" aria-label="筛选定位 ${esc(t.v)}">${esc(t.v)}</button>`).join("");
    const add = editing
      ? `<button class="rolechip rolechip-add" type="button" data-act="role-add-open" aria-label="添加定位">＋ 定位</button>`
      : "";
    const empty = !tags.length && !editing ? '<span class="roleempty">暂无定位</span>' : "";
    return `<div class="hrrolecard${editing ? " editing" : ""}">
      <div class="roles"><span class="hrrole-h"><span>定位</span></span>${chips}${add}${empty}</div>
    </div>`;
  }

  function refreshRoleCard() {
    const n = eff(ui.id);
    const box = document.querySelector(".heroRace .hrrolecard");
    if (n && box) box.outerHTML = roleCardHtml(n);
  }

  function heroHtml(n) {
    const art = portraitOf(n);
    const av = avatarOf(n);
    const fb = art ? M.remoteOf(n, "portrait") : "";
    const avFb = av ? M.remoteOf(n, "avatar") : "";
    const unowned = M.hasOwnedData && M.hasOwnedData() && !M.isOwned(n.id != null ? n.id : n.k);
    // 名字 / 序号 / 星级 / ban·点数 都已在顶栏，立绘区只留立绘 + 种族值 + 定位。
    // 头像先作模糊垫图，高清立绘加载完再淡入，避免进入详情时一块空白等图。
    return `<section class="heroRace" data-spirit-id="${esc(n.id)}">
      <div class="hrcard">
        <div class="hrart${art ? " zoomable" : ""}"${art ? ` data-act="hero-zoom" data-src="${esc(art)}"${fb ? ` data-fb="${esc(fb)}"` : ""} data-name="${esc(n.name)}" role="button" tabindex="0" aria-label="查看${esc(n.name)}大图"` : ""}>
          <span class="ph" aria-hidden="true">${esc(n.name.slice(0, 1))}</span>
          ${av && av !== art ? `<img class="artph" src="${esc(av)}"${avFb ? ` data-fb="${esc(avFb)}"` : ""} alt="" aria-hidden="true" decoding="async" data-err="remove">` : ""}
          ${art ? `<img class="art${unowned ? " unowned" : ""}" src="${esc(art)}"${fb ? ` data-fb="${esc(fb)}"` : ""} alt="${esc(n.name)}" data-alt="${esc(n.name)}" decoding="async" fetchpriority="high">` : ""}
        </div>
      </div>
      <div class="hrside">
        ${raceStatsHtml(n)}
        ${roleCardHtml(n)}
      </div>
    </section>`;
  }

  function openZoom(src, name, fb) {
    if (!src) return;
    const old = document.querySelector(".zoomlayer");
    if (old) old.remove();
    const layer = document.createElement("div");
    let offOverlay = null;
    layer.className = "zoomlayer";
    const altChar = String(name || "精灵大图").trim().slice(0, 1) || "?";
    layer.innerHTML = `<button class="zclose" type="button" aria-label="关闭大图">${M.ICONS.close}</button>
      <img src="${esc(src)}"${fb ? ` data-fb="${esc(fb)}"` : ""} alt="${esc(name || "精灵大图")}" data-alt="${esc(altChar)}">
      ${name ? `<div class="zcap">${esc(name)}</div>` : ""}`;
    const close = () => {
      if (!layer.parentNode) { if (offOverlay) { const off = offOverlay; offOverlay = null; off(); } return; }
      layer.remove();
      document.body.style.overflow = "";
      document.removeEventListener("keydown", onKey);
      if (offOverlay) { const off = offOverlay; offOverlay = null; off(); }
    };
    const onKey = e => { if (e.key === "Escape") close(); };
    layer.addEventListener("click", e => {
      if (e.target === layer || e.target.closest(".zclose")) close();
    });
    document.body.style.overflow = "hidden";
    document.body.appendChild(layer);
    document.addEventListener("keydown", onKey);
    // 硬件返回 / 顶栏返回先关大图，而不是退到上一页。
    offOverlay = M.pushOverlay(close);
  }

  /* 魂印正文里的虚线名词点击弹窗：沿用下方解释卡片的配色和排版，右上角关闭按钮与名词同行。 */
  let termView = null;
  function closeTermView() {
    const cur = termView;
    if (!cur) return;
    termView = null;
    if (cur.layer.parentNode) cur.layer.remove();
    document.removeEventListener("keydown", cur.onKey);
    document.body.style.overflow = cur.prevOverflow;
    if (cur.offOverlay) { const off = cur.offOverlay; cur.offOverlay = null; off(); }
  }
  function showTermView(name, mode) {
    const n = eff(ui.id);
    const nm = String(name || "").trim();
    if (!n || !nm) return;
    if (termView) closeTermView();
    const sv = soulViewOf(n);
    const desc = String(sv.soulDefs[nm] || M.termInfo(nm).desc || "暂无文字解释");
    const m = String(mode || "ex");
    const layer = document.createElement("div");
    layer.className = "termviewmask";
    layer.innerHTML = `<div class="term termdialog ${esc(m)}" role="dialog" aria-modal="true" aria-label="名词解释">
      <div class="termhd"><span class="tn">${esc(nm)}</span><button class="termx" type="button" aria-label="关闭">×</button></div>
      <div class="td">${esc(desc)}</div>
    </div>`;
    const prevOverflow = document.body.style.overflow;
    const onKey = e => { if (e.key === "Escape") closeTermView(); };
    layer.addEventListener("click", e => {
      if (e.target === layer || e.target.closest(".termx")) closeTermView();
    });
    document.body.style.overflow = "hidden";
    document.body.appendChild(layer);
    document.addEventListener("keydown", onKey);
    const cur = { layer, onKey, prevOverflow, offOverlay: null };
    termView = cur;
    cur.offOverlay = M.pushOverlay(closeTermView);
  }

  /* ---------- 魂印文本：按效果拆分 + boss 有效性（解析在 shared.js，详情页只负责呈现） ---------- */
  // 三态：0 无效（◇）/ 1 有效（◆）/ 2 部分有效或句内混合（◈）
  const BOSS_VIEW = st => st === 2
    ? { cls: "mid", sym: "◈", label: "部分 boss 有效" }
    : st === 1
      ? { cls: "yes", sym: "◆", label: "boss有效" }
      : { cls: "no", sym: "◇", label: "boss无效" };
  const bossBase = (sg, parsed) => (sg.boss === 0 ? 0 : sg.boss === 1 ? 1 : (parsed.def === 0 ? 0 : 1));

  function soulNormText(s) {
    return String(s || "")
      .replace(/<[^>]*>/g, " ")
      .replace(/[（(][^（）()]*(?:boss|Boss|BOSS)[^（）()]*[）)]/g, "")
      .replace(/[\s\u3000{}【】\[\]（）()；;，,。.：:、！!?？\-—_/\\|:|=<>#a-zA-Z0-9]/g, "");
  }
  function soulTextScore(a, b) {
    const x = soulNormText(a), y = soulNormText(b);
    if (!x || !y) return 0;
    if (x === y) return 1;
    const grams = s => { const m = new Map(); for (let i = 0; i < s.length - 1; i++) { const g = s.slice(i, i + 2); m.set(g, (m.get(g) || 0) + 1); } return m; };
    const A = grams(x), B = grams(y); let hit = 0, na = 0, nb = 0;
    for (const v of A.values()) na += v;
    for (const v of B.values()) nb += v;
    for (const [k, v] of A) if (B.has(k)) hit += Math.min(v, B.get(k));
    return 2 * hit / (na + nb);
  }
  // BWIKI 魂印全文：按当前选中的魂印 id 匹配（支持切到旧版魂印，只要 BWIKI 对应的就是该 id），
  // 不再限制「必须最新版」，也不再要求 0.98 死阈值把带名词附注的合理全文拒之门外。
  function soulWikiForVersion(n, chosen) {
    // 手动导入的魂印是用户数据，不能被官方/WIKI 的旧正文盖住。
    if (!n || !chosen || chosen.manual_import) return "";
    const key = String(n.id);
    const table = window.SEER_SOUL_WIKI || {};
    const wiki = table[key] || "";
    if (!wiki) return "";
    const ids = table.__ids__ || {};
    const official = M.soulOfficialOf ? M.soulOfficialOf(chosen.id) : null;
    const cand = [official && official.desc, chosen.official_desc, chosen.desc, chosen.formatted, chosen.text]
      .map(s => String(s || "").trim()).filter(Boolean);
    const score = cand.length ? Math.max.apply(null, cand.map(t => soulTextScore(wiki, t))) : 1;
    if (ids[key] != null && String(ids[key]) !== "") {
      return String(ids[key]) === String(chosen.id) && score >= 0.45 ? wiki : "";
    }
    if (score < 0.6) return "";
    for (const v of (M.soulVersions(n) || [])) {
      if (!v || String(v.id) === String(chosen.id)) continue;
      const vo = M.soulOfficialOf ? M.soulOfficialOf(v.id) : null;
      const oScore = soulTextScore(wiki, (vo && vo.desc) || v.official_desc || v.desc || v.formatted || v.text || "");
      if (oScore >= 0.6 && oScore - score > 0.12) return "";
    }
    return wiki;
  }

  /* 12. BWiki 常把专属名词的解释（「寂杀之魄（上限3道）：…」「肃霜之禁（上限200点）：…」）整段抄在魂印正文里，
     下方切换盘的专属名词卡才是看解释的地方。这里只剥掉同时满足三条的定义块，避免误伤正文：
     ① 行首是专属名词，后面跟「：」；② 这段解释和名词表里的描述基本一致（剥掉不丢信息）；
     ③ 这个名词在正文别处还被提到（说明它只是附注定义，不是正文本身）。剥完剩得太少就整段不剥。 */
  function soulDefMarkers(text) {
    const out = new Set();
    const re = /(?:^|[\n；;。！!？?）\)\s|｜])\s*([\u4e00-\u9fa5·]{2,10})\s*(?:buff\s*说明|场地效果说明)\s*[：:]/gi;
    let m;
    while ((m = re.exec(String(text || "")))) out.add(m[1]);
    return out;
  }
  function stripSoulDefs(text, markedNames) {
    const src = String(text || "");
    if (!src) return src;
    const terms = M.TERMS || {};
    const ex = Object.keys(terms).filter(k => terms[k] && terms[k][2] === "ex")
      .sort((a, b) => b.length - a.length);
    if (!ex.length) return src;
    const escRe = s => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const reCache = stripSoulDefs._re || (stripSoulDefs._re = {});
    const headRe = t => reCache[t] || (reCache[t] = new RegExp("^" + escRe(t) + "\\s*(（[^（）()]*）|\\([^()]*\\))?\\s*[：:]"));
    const norm = s => String(s || "").replace(/[\s（）()：:；;，,。.、·…\-—\u3000]/g, "");
    const sim = (body, desc) => {
      const a = norm(body), b = norm(desc);
      if (!a || !b) return 0;
      const pool = {};
      for (const ch of b) pool[ch] = (pool[ch] || 0) + 1;
      let hit = 0;
      for (const ch of a) if (pool[ch] > 0) { hit++; pool[ch]--; }
      return hit / a.length;
    };
    const lines = src.split(/\n/);
    const blocks = [];
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i].trim();
      const hit = line ? ex.find(t => headRe(t).test(line)) : "";
      if (!hit) continue;
      const rest = line.replace(headRe(hit), "").trim();
      const b = { start: i, end: i, name: hit, body: rest };
      if (!rest) {                                // 名词独占一行：把下面到空行为止的解释算作同一个定义块
        let j = i + 1;
        while (j < lines.length && lines[j].trim()) j++;
        b.end = j - 1; b.body = lines.slice(i + 1, j).join("");
        i = b.end;
      }
      blocks.push(b);
    }
    if (!blocks.length) return src;
    const outside = b => lines.filter((_, idx) => idx < b.start || idx > b.end).join("\n");
    const removable = blocks.filter(b => {
      const desc = terms[b.name] && terms[b.name][0];
      const marked = markedNames && markedNames.has(b.name);   // 源文明确标注 buff说明/场地效果说明 的附注定义，不强求正文再提一次
      return desc && sim(b.body, desc) >= 0.8 && (marked || outside(b).includes(b.name));
    });
    if (!removable.length) return src;
    const keep = lines.filter((_, idx) => !removable.some(b => idx >= b.start && idx <= b.end));
    const meaningful = s => norm(s.replace(/（[^（）]*）/g, ""));
    if (meaningful(keep.join("")).length < Math.max(12, meaningful(src).length * 0.3)) return src;
    return keep.join("\n");
  }

  /* 统一魂印视图管线：给定精灵当前选中的魂印版本，一次算出展示段、boss 三态结论、内联专属释义。
     soulHtml 与「编辑态点图标切 boss」共用同一函数与同一批 segs，段落序号严格一一对应；
     不缓存文本字符串，切换 UP/-- 只改 soulPickId，不污染任何正文。 */
  function soulViewOf(n) {
    const versions = M.soulVersions(n) || [];
    const latest = versions[0];
    const chosen = versions.find(v => String(v.id) === String(soulPickId[String(n.id)])) || latest;
    const soulIsNew = !latest || !chosen || String(chosen.id) === String(latest.id);
    const isManual = !!(chosen && chosen.manual_import);
    const OFF = (!isManual && chosen && M.soulOfficialOf) ? M.soulOfficialOf(chosen.id) : null;
    const officialDesc = isManual ? "" : String((OFF && OFF.desc) || (chosen && (chosen.official_desc || chosen.desc)) || "").trim();
    const pve = OFF ? OFF.pve_effective : (chosen && typeof chosen.pve_effective === "boolean" ? chosen.pve_effective : undefined);
    const wiki = soulWikiForVersion(n, chosen);
    const fallback = chosen ? String(chosen.formatted || chosen.text || chosen.desc || "").trim() : "";
    const rawSoul = isManual ? (fallback || M.soulOf(n) || "") : (wiki || officialDesc || fallback || M.soulOf(n) || "");
    const cleanRaw = M.soulClean(rawSoul);
    const stripped = stripSoulDefs(cleanRaw, soulDefMarkers(rawSoul));
    const shownText = (stripped && stripped.trim()) ? stripped : cleanRaw;

    const soulDefs = {};
    const mergeDefs = (obj, strictEx) => {
      if (!obj) return;
      Object.keys(obj).forEach(k => {
        const v = String(obj[k] || "").trim();
        if (!v) return;
        if (strictEx) {
          const row = M.TERMS[k];
          if (!row || (row[2] || "ex") !== "ex") return;
        }
        if (!soulDefs[k] || v.length > soulDefs[k].length) soulDefs[k] = v;
      });
    };
    mergeDefs(chosen && chosen.soul_defs, false);
    mergeDefs(OFF && OFF.defs, false);
    mergeDefs(M.parseInlineDefs((chosen && chosen.formatted) || ""), false);
    mergeDefs(M.parseInlineDefs(cleanRaw), true);

    const baseOpts = { pveEffective: pve, noWide: !officialDesc };
    const rawParsed = shownText === cleanRaw ? null : M.parseSoulBoss(cleanRaw, baseOpts);
    // 剥定义块不应改变保留段的 BOSS 结论：原文（含附注定义）没有触发整条尾标扩散时，展示文本也不启用扩散
    const shownNoWide = baseOpts.noWide || !!(rawParsed && (rawParsed.segs || []).some(sg => sg.boss == null && !sg.partial));
    const shownParsed = M.parseSoulBoss(shownText, { pveEffective: pve, noWide: shownNoWide });
    const descParsed = officialDesc ? M.parseSoulBoss(officialDesc, { pveEffective: pve, noWide: true }) : null;
    const parsed = M.resolveSoulSegs(shownParsed, descParsed, pve, rawParsed || shownParsed);
    const skillsText = soulIsNew ? (M.skillsOf(n) || []).map(s => String((s && s.e) || "")).filter(Boolean).join("\n") : "";
    // 名词命中用展示正文 + 完整原文：专属名词以官方归属表为准，正文只用于排序和旧归属兜底
    const termInput = shownText + (cleanRaw && cleanRaw !== shownText ? "\n" + cleanRaw : "");
    return { versions, chosen, soulIsNew, cleanRaw, shownText, parsed, soulDefs, skillsText, termInput };
  }

  function soulHtml(n) {
    const sv = soulViewOf(n);
    const { versions, chosen, soulIsNew, parsed, soulDefs, skillsText, termInput } = sv;
    const adv = raceAdvOf(n);
    const hasBoost = versions.length > 1 || !!adv;
    const boostOn = versions.length > 1 ? soulIsNew : (!!adv && !boostOff[String(n.id)]);
    const boost = hasBoost
      ? `<button class="soulboost" type="button" data-act="soul-boost" role="switch"
          aria-checked="${boostOn ? "true" : "false"}" aria-label="切换强化状态"
          title="强化：${boostOn ? "已开启，点击关闭" : "未开启，点击开启"}">${boostOn ? "UP" : "--"}</button>`
      : "";
    const im = M.imagesOf(n) || {};
    const soulMap = (window.SEER_SOUL_ICONS && window.SEER_SOUL_ICONS.icons) || {};
    const entry = chosen ? (soulMap[String(chosen.id)] || {}) : {};
    const localIcon = chosen && (chosen.soul_icon || entry.icon) || im.soul_icon || "";
    const remoteIcon = chosen && (chosen.soul_icon_url || entry.url) || im.soul_icon_url || "";
    const iconHtml = (localIcon || remoteIcon)
      ? `<img class="soulic" src="${esc(M.fixAsset(localIcon) || remoteIcon)}"${remoteIcon ? ` data-fb="${esc(remoteIcon)}"` : ""}
          alt="魂" data-alt="魂" title="魂印图像" loading="lazy">`
      : "";
    const tagList = M.soulTagsOf
      ? M.soulTagsOf(n, chosen)
      : ((chosen && Array.isArray(chosen.tags) && chosen.tags.length)
        ? chosen.tags
        : ((((M.DATA.soul_tags || {})[String(n.id)] || []).length ? (M.DATA.soul_tags || {})[String(n.id)] : (n.tags || []))));
    const tagsHtml = tagList.length
      ? `<div class="soultags">${tagList.map(t => `<button class="stag" type="button" data-act="soul-tag-filter" data-v="${esc(t)}" title="查看魂印标签含「${esc(t)}」的精灵" aria-label="筛选魂印标签 ${esc(t)}">${esc(t)}</button>`).join("")}</div>`
      : "";
    const head = `<div class="sec-h soulhead" style="justify-content:flex-start"><h3>魂印</h3>${iconHtml}${boost}${tagsHtml}</div>`;
    if (!sv.shownText) return `<section class="sec">${head}<div class="empty mid">暂无魂印文本</div></section>`;
    const termOpts = { node: n, defs: soulDefs, extraText: skillsText };
    let mode = ui.mode, hits = [];
    if (!ui.modePicked) {
      // 默认先看精灵专属词（圆环金色/专属档）：专属词最能说明这只精灵的机制；没有专属词再退通用效果、时点
      mode = "";
      for (const m of ["ex", "eff", "timing"]) {
        const h = M.termHits(termInput, m, termOpts);
        if (h.length) { mode = m; hits = h; break; }
      }
      if (!mode) { mode = "ex"; hits = []; }
      ui.mode = mode;
    } else {
      hits = M.termHits(termInput, mode, termOpts);
    }
    const hlNames = hits.map(h => h.name);
    const segHtml = parsed.segs.map((sg, i) => {
      const base = sg.partial ? 2 : bossBase(sg, parsed);
      const st = M.bossSegState(n, chosen || null, sg.text, base);
      const v = BOSS_VIEW(st);
      const segBodyText = sg.text ? M.highlightTerms(sg.text, mode, { names: hlNames, interactive: true }) : "";
      const noteHtml = sg.note ? `<span class="segnote">（${esc(sg.note)}）</span>` : "";
      const mark = ui.editing
        ? `<button class="sboss ${v.cls}" type="button" data-act="soul-boss-seg" data-i="${i}"
          aria-label="${v.label}，点击切换" title="${v.label} · 点击切换"><i>${v.sym}</i></button>`
        : `<span class="sboss ${v.cls}" title="${v.label}" aria-label="${v.label}"><i>${v.sym}</i></span>`;
      return `<div class="soulseg">${mark}<div class="segbody">${segBodyText}${noteHtml}</div></div>`;
    }).join("");
    return `<section class="sec">
      ${head}
      <div class="soultext" id="soulText">${segHtml}</div>
      <div class="dialrow">${dialHtml(mode)}</div>
      ${hits.length ? `<div class="termlist">${hits.map(h => `<div class="term ${mode}">
          <span class="bar"></span><span style="min-width:0"><span class="tn">${esc(h.name)}</span>
          <span class="td">${esc(mode === "ex" ? (soulDefs[h.name] || h.desc) : h.desc)}</span></span></div>`).join("")}</div>`
        : `<div class="empty compact">本魂印无${M.TERM_CATS[mode]}名词</div>`}
    </section>`;
  }

  function noteHtml(n) {
    const editing = ui.editing;
    if (!editing && !M.state.showNote) return "";
    const note = String(n.note || "");
    if (editing) {
      return `<section class="sec"><div class="sec-h"><h3>备注</h3><span class="hint">点击输入框直接编辑</span></div>
        <textarea class="notebox noteinput" id="editNote" maxlength="${NOTE_MAX}" rows="4"
          placeholder="暂无备注，点击这里直接输入…">${esc(note)}</textarea></section>`;
    }
    return `<section class="sec"><div class="sec-h"><h3>备注</h3></div>
      ${note ? `<div class="notebox">${esc(note)}</div>` : `<div class="notebox empty-note">暂无备注</div>`}</section>`;
  }

  function skillEffectsHtml(s) {
    const id = String(s && s.id != null ? s.id : "");
    if (!id) return "";
    const fixed = (M.DATA.skill_effect_rows || {})[id];
    let rows = [];
    if (Array.isArray(fixed) && fixed.length) {
      rows = fixed.map(x => ({ t: String(x[0] || "").trim(), id: x[1] }));
    } else {
      const ids = (M.DATA.skill_effects || {})[id];
      if (!Array.isArray(ids) || !ids.length) return "";
      const parts = String(s.e || "").split(/[；;\n]+/).map(x => x.trim()).filter(Boolean);
      if (!parts.length || parts.length !== ids.length) return "";
      rows = ids.map((eid, i) => ({ t: parts[i], id: eid }));
    }
    return rows.map(r => `<div class="erow"><span class="etxt">${esc(r.t)}</span>${r.id == null || r.id === "" ? "" :
      `<button class="eid" type="button" data-act="effect-code" data-code="${esc(r.id)}" title="查看所有含 #${esc(r.id)} 的技能">#${esc(r.id)}</button>`}</div>`).join("");
  }

  function effectSkillCard(code, sid, data) {
    const sk = (data.skills || {})[sid];
    if (!Array.isArray(sk)) return "";
    const [name, power, pp, cat, attr, effects] = sk;
    const owners = ((data.owners || {})[sid] || []);
    return `<article class="fxcard">
      <div class="fxhead">
        ${M.skillIcon({ cat, t: attr, n: name }, "fxicon")}
        <div class="fxmain">
          <div class="fxname">${esc(name || "—")}</div>
          <div class="fxmeta">
            ${power != null ? `<span>威力 ${esc(power)}</span>` : ""}
            ${pp != null ? `<span>PP ${esc(pp)}</span>` : ""}
            <span>#${esc(sid)}</span>
          </div>
        </div>
      </div>
      <div class="fxeffs">${(effects || []).map(([eid, ti]) =>
      `<div class="fxeff${String(eid) === String(code) ? " on" : ""}">
          <span class="fxdot"></span><span class="fxtext">${esc((data.texts || [])[ti] || "")}</span>
          <button class="eid" type="button" data-act="effect-code" data-code="${esc(eid)}" title="查看所有含 #${esc(eid)} 的技能">#${esc(eid)}</button>
        </div>`).join("")}</div>
      <div class="fxowners">
        <div class="fxowner-h">拥有此技能的精灵 <b>${owners.length}</b></div>
        <div class="fxowner-list">${owners.length ? owners.map(o => {
      const oid = String(o), oname = (data.owner_names || {})[oid] || oid, av = (data.owner_avatars || {})[oid] || "";
      return `<button class="fxowner" type="button" data-act="effect-owner" data-id="${esc(oid)}" title="查看 ${esc(oname)} 图鉴">
          <span class="fxav">${av ? `<img src="${esc(av)}" alt="${esc(oname)}" data-alt="${esc(oname)}" loading="lazy">` : `<span class="ph">${esc(oname.slice(0, 1))}</span>`}</span>
          <span class="fxoname">${esc(oname)}</span><span class="fxoid">${esc(oid)}</span>
        </button>`;
    }).join("") : `<span class="fxempty">暂无拥有记录</span>`}</div>
      </div>
    </article>`;
  }

  let effectStack = [];
  let effectOpen = false;

  function fillEffect(key, data) {
    const box = $("#fxBody");
    if (!box) return;
    const ids = ((data && data.codes) || {})[key] || [];
    const owners = new Set();
    ids.forEach(sid => ((data.owners || {})[sid] || []).forEach(o => owners.add(String(o))));
    const count = $("#fxCount");
    if (count) count.textContent = `${ids.length} 个技能 · ${owners.size} 只精灵`;
    box.innerHTML = ids.length
      ? ids.map(sid => effectSkillCard(key, String(sid), data)).join("")
      : `<div class="empty">没有找到含 #${esc(key)} 的技能</div>`;
  }

  function showEffect(key) {
    const seq = ++effectSeq;
    const h2 = document.querySelector("#sheetHead h2");
    if (h2) h2.textContent = "效果 #" + key;
    const count = $("#fxCount");
    if (count) count.textContent = "加载中…";
    const box = $("#fxBody");
    if (box) box.innerHTML = `<div class="fxloading">正在加载效果索引…</div>`;
    M.loadEffects().then(data => {
      if (seq !== effectSeq) return;
      fillEffect(key, data);
    }).catch(e => {
      if (seq !== effectSeq) return;
      const body = $("#fxBody");
      if (body) body.innerHTML = `<div class="empty">效果索引加载失败：${esc(e.message || e)}<br><button class="more linkbtn" type="button" data-act="effect-retry">重试</button></div>`;
    });
  }

  function openEffectSheet(code) {
    const key = String(code || "").trim();
    if (!key) return;
    if (effectOpen) {
      // 已经在效果弹层里：直接在当前弹层内切换并记入返回栈，不再叠第二层弹层。
      effectStack.push(key);
      showEffect(key);
      return;
    }
    effectOpen = true;
    effectStack.push(key);
    M.openSheet({
      titleHTML: `<div class="fxtitle"><h2>效果 #${esc(key)}</h2><span class="fxcount" id="fxCount">加载中…</span></div>`,
      body: `<div class="fxbody" id="fxBody"><div class="fxloading">正在加载效果索引…</div></div>`,
      // 硬件返回 / 顶栏返回：技能代码之间逐级退回，退到第一张再关弹层回精灵页。
      onBack: () => {
        if (effectStack.length <= 1) return false;
        effectStack.pop();
        showEffect(effectStack[effectStack.length - 1]);
        return true;
      },
      onClose: () => { effectOpen = false; effectStack = []; effectSeq++; },
    });
    showEffect(key);
  }

  async function openEffectOwner(id) {
    let n = eff(id);
    if (!n || n.pending) {
      M.toast("正在加载精灵资料…");
      try {
        await M.loadLibrary();
      } catch (e) {
        M.toast("精灵资料加载失败");
        return;
      }
      n = eff(id);
    }
    if (!n) { M.toast("资料里没有 #" + id); return; }
    M.closeSheet();
    M.navigate("/spirit/" + encodeURIComponent(id));
  }

  function soulSkillRows(n) {
    const rows = M.orderedSkills(n);
    const versions = M.soulVersions(n);
    if (versions.length < 2) return rows;
    const latest = versions[0];
    const curId = soulPickId[String(n.id)] || (latest && latest.id);
    const chosen = versions.find(v => String(v.id) === String(curId)) || latest;
    const ids = chosen && chosen.skill_ids;
    if (!Array.isArray(ids) || !ids.length) return rows;
    const allowed = new Set(ids.map(String));
    return rows.filter(s => allowed.has(String(s.id)));
  }

  function skillRowHtml(s, isKey) {
    const meta = M.skillMeta(s).map(r => `<span class="smv"><i>${esc(r.k)}</i>${esc(r.v)}</span>`).join("");
    const catLabel = M.skillCatLabel ? M.skillCatLabel(s) : "";
    const editing = ui.editing;
    const editAttrs = editing
      ? ` data-act="edit-key-skill" data-name="${esc(s.n || "")}" role="button" tabindex="0" aria-pressed="${isKey}" title="${isKey ? "点击取消重点技能" : "点击设为重点技能"}"`
      : "";
    return `<div class="skill${isKey ? " key" : ""}${editing ? " edit-toggle" : ""}"${editAttrs}>
      <div class="top">${M.skillIcon(s, "skic")}<span class="nm">${esc(s.n || "—")}</span>
        ${s.a ? '<span class="tag gold">神谕</span>' : ""}${s.sp ? '<span class="tag">特训</span>' : ""}
        ${catLabel ? `<span class="skright"><span class="skcat">${catLabel}</span></span>` : ""}</div>
      <div class="skmeta">${meta}</div>
      ${s.e ? `<div class="eff">${skillEffectsHtml(s) || esc(s.e)}</div>` : ""}
      ${s.d ? `<div class="desc">${esc(s.d)}</div>` : ""}
    </div>`;
  }

  /* 1. 第五技能单独成卡：有多版时右上角 < 1/2 > 切换；默认停在技能 id 最大的那版（通常是 2/2）。 */
  function fifthDefaultIndex(rows) {
    let best = 0, bestId = -Infinity;
    rows.forEach((s, i) => {
      const id = Number(s && s.id);
      if (Number.isFinite(id) && id > bestId) { bestId = id; best = i; }
    });
    return best;
  }
  function fifthIndex(n, rows) {
    const saved = fifthPick[String(n.id)];
    return saved == null ? fifthDefaultIndex(rows) : Math.min(saved, rows.length - 1);
  }
  function fifthHtml(n) {
    const rows = M.fifthsOf(n);
    if (!rows.length) return "";
    const idx = fifthIndex(n, rows);
    const cur = rows[idx];
    const key = new Set(M.keySkillsOf(n));
    return `<section class="sec fifths">
      <div class="sec-h"><h3>第五技能</h3>
        ${rows.length > 1 ? `<span class="fifthnav">
          <button type="button" class="fnav" data-act="fifth-step" data-step="-1" aria-label="上一个第五技能">‹</button>
          <span class="fidx">${idx + 1}/${rows.length}</span>
          <button type="button" class="fnav" data-act="fifth-step" data-step="1" aria-label="下一个第五技能">›</button>
        </span>` : ""}</div>
      <div class="skills singleskill">${skillRowHtml(cur, key.has(String(cur.n)))}</div>
    </section>`;
  }

  function skillsHtml(n) {
    const hasFifth = M.fifthsOf(n).length > 0;
    const rows = soulSkillRows(n).filter(s => !(hasFifth && +s.f));
    const key = new Set(M.keySkillsOf(n));
    if (!rows.length) return `<section class="sec"><div class="sec-h"><h3>技能</h3></div><div class="empty mid">暂无技能数据</div></section>`;
    const editing = ui.editing;
    const onlyKey = !editing && ui.keyOnly;
    const right = editing
      ? `<span class="hint">点击技能设为 / 取消重点</span>`
      : `<span class="hint" style="display:flex;align-items:center;gap:8px">
          <span class="swlabel">只显示重点</span>
          <button class="switch${ui.keyOnly ? " on" : ""}" type="button" data-act="key-toggle" role="switch" aria-checked="${ui.keyOnly}" aria-label="只看重点技能" title="只看重点技能"></button></span>`;
    return `<section class="sec">
      <div class="sec-h"><h3>技能</h3>${right}</div>
      <div class="skills${onlyKey ? " onlykey" : ""}" id="skillList">
        ${rows.map(s => skillRowHtml(s, key.has(String(s.n)))).join("")}
      </div></section>`;
  }

  // 相似定位 / 对策卡：非编辑模式只读；整页编辑模式下才出现「添加」和卡片上的「×」。
  function peopleHtml(kind, n) {
    const list = M.pickMembers(kind, n.id);
    const title = kind === "role" ? "相似定位" : "对策卡";
    const edit = ui.editing;
    const headRight = edit
      ? `<span class="hint" style="display:flex;gap:10px"><button class="more linkbtn" type="button" data-act="pick-add" data-kind="${kind}">添加</button></span>`
      : "";
    return `<section class="sec relpick${edit ? " editing" : ""}" data-kind="${kind}"><div class="sec-h"><h3>${title}</h3>${headRight}</div>
      ${list.length ? `<div class="people">${list.map(p => {
        const av = avatarOf(p.node);
        const avFb = av ? M.remoteOf(p.node, "avatar") : "";
        return `<button class="person" type="button" data-act="pick-open" data-kind="${kind}" data-id="${p.id}" data-note="${esc(p.note || "")}" title="${esc(p.node.name)}">
        <span class="pav" data-act="pick-view" data-id="${esc(p.id)}" title="查看 ${esc(p.node.name)} 详情">
          ${av ? `<img src="${esc(av)}"${avFb ? ` data-fb="${esc(avFb)}"` : ""} alt="${esc(p.node.name)}" data-alt="${esc(p.node.name)}" loading="lazy">` : `<span class="ph">${esc(p.node.name.slice(0, 1))}</span>`}
        </span>
        <span class="pmeta"><span class="pn">${esc(p.node.name)}</span>${M.attrSlotIcon(p.node.attr)}</span>
        ${edit ? `<span class="pdel" role="button" data-act="pick-del" data-kind="${kind}" data-id="${esc(p.id)}" title="移出本组" aria-label="移出本组">×</span>` : ""}</button>`;
      }).join("")}</div>`
        : `<div class="empty compact">暂无登记${kind === "role" ? "相似定位" : "对策卡"}</div>`}
    </section>`;
  }

  function refreshRel(kind) {
    const n = eff(ui.id);
    const sec = document.querySelector(`.relpick[data-kind="${kind}"]`);
    closeNoteBubble();
    if (n && sec) sec.outerHTML = peopleHtml(kind, n);
    return !!(n && sec);
  }

  /* ---------- A4：相似定位 / 对策卡成员备注，长按在头像上方浮出气泡 ---------- */
  const LONG_PRESS_MS = 350;
  const BUBBLE_MS = 2800;
  const NOTE_MOVE_CANCEL = 8;
  const noteBubble = { el: null, timer: 0, press: null };

  // 气泡锚点固定在视口坐标：页面滚动 / 尺寸变化 / 转屏时旧坐标会错位，直接关闭气泡（最稳妥，不再重定位）。
  function onBubbleViewport() { closeNoteBubble(); }

  function closeNoteBubble() {
    if (noteBubble.timer) { clearTimeout(noteBubble.timer); noteBubble.timer = 0; }
    window.removeEventListener("scroll", onBubbleViewport, true);
    window.removeEventListener("resize", onBubbleViewport, true);
    window.removeEventListener("orientationchange", onBubbleViewport, true);
    if (noteBubble.el && noteBubble.el.parentNode) noteBubble.el.parentNode.removeChild(noteBubble.el);
    noteBubble.el = null;
  }

  function positionNoteBubble(el, anchor) {
    const r = anchor.getBoundingClientRect();
    const maxW = Math.min(200, window.innerWidth - 16);
    el.style.maxWidth = maxW + "px";
    const ew = el.offsetWidth || maxW;
    let left = r.left + r.width / 2 - ew / 2;
    left = Math.max(8, Math.min(left, window.innerWidth - ew - 8));
    let top = r.top - el.offsetHeight - 8;
    if (top < 8) top = r.bottom + 8; // 上方放不下时贴到头像下方
    el.style.left = left + "px";
    el.style.top = top + "px";
  }

  function showNoteBubble(btn) {
    closeNoteBubble();
    const note = String(btn.dataset.note || "").trim();
    const el = document.createElement("div");
    el.setAttribute("data-role", "note-bubble");
    el.style.cssText = "position:fixed;z-index:1200;background:var(--surface-2);color:var(--text);border:1px solid var(--line);border-radius:10px;padding:8px 10px;font-size:12px;line-height:1.5;box-shadow:0 4px 14px rgba(0,0,0,.35);word-break:break-word;pointer-events:none;";
    el.textContent = note || "暂无备注";
    document.body.appendChild(el);
    positionNoteBubble(el, btn.querySelector(".pav") || btn);
    noteBubble.el = el;
    noteBubble.timer = setTimeout(closeNoteBubble, BUBBLE_MS);
    window.addEventListener("scroll", onBubbleViewport, true);
    window.addEventListener("resize", onBubbleViewport, true);
    window.addEventListener("orientationchange", onBubbleViewport, true);
  }

  // 长按已触发后，吞掉本次 pointerup 之后的 click（capture 一次性拦截），避免同时打开成员详情。
  // 兜底超时：若本次 click 未派发（被浏览器/手势拦截），监听也在 500ms 后自行注销，不残留误吞下一次点击。
  let suppressClickTimer = 0;
  function suppressNextClick() {
    const detach = () => {
      document.removeEventListener("click", once, true);
      if (suppressClickTimer) { clearTimeout(suppressClickTimer); suppressClickTimer = 0; }
    };
    const once = e => {
      e.stopPropagation();
      e.preventDefault();
      detach();
    };
    document.addEventListener("click", once, true);
    suppressClickTimer = setTimeout(detach, 500);
  }

  function bindNotePress() {
    document.addEventListener("pointerdown", e => {
      if (!/^\/spirit\//.test(M.parseHash())) return;
      if (ui.editing) return; // 编辑态不长按弹备注气泡（成员卡片已有删除按钮）
      if (e.pointerType === "mouse" && e.button !== 0) return;
      const btn = e.target.closest && e.target.closest('.person[data-act="pick-open"]');
      if (!btn) return;
      closeNoteBubble();
      const press = { btn, pointerId: e.pointerId, x: e.clientX, y: e.clientY, fired: false };
      noteBubble.press = press;
      noteBubble.timer = setTimeout(() => {
        if (noteBubble.press !== press) return;
        press.fired = true;
        showNoteBubble(btn);
        suppressNextClick();
      }, LONG_PRESS_MS);
    }, { passive: true });

    document.addEventListener("pointermove", e => {
      const p = noteBubble.press;
      if (!p || e.pointerId !== p.pointerId) return;
      if (Math.hypot(e.clientX - p.x, e.clientY - p.y) > NOTE_MOVE_CANCEL) {
        if (noteBubble.timer) { clearTimeout(noteBubble.timer); noteBubble.timer = 0; }
        noteBubble.press = null;
      }
    }, { passive: true });

    const endPress = e => {
      const p = noteBubble.press;
      if (p && e.pointerId === p.pointerId) {
        if (!p.fired && noteBubble.timer) { clearTimeout(noteBubble.timer); noteBubble.timer = 0; }
        noteBubble.press = null;
      }
    };
    document.addEventListener("pointerup", endPress);
    document.addEventListener("pointercancel", endPress);

    // 点气泡以外的地方立即关掉；长按另一个成员会先关旧气泡再开新的。
    document.addEventListener("pointerdown", e => {
      if (!noteBubble.el) return;
      if (!(e.target.closest && e.target.closest('.person[data-act="pick-open"]'))) closeNoteBubble();
    }, true);

    document.addEventListener("contextmenu", e => {
      if (e.target.closest && e.target.closest('.person[data-act="pick-open"]')) e.preventDefault();
    });
  }

  /* ---------- 收录阵容：内存反查当前精灵所在阵容（不落盘） ---------- */
  const lineupCache = { teams: [], loaded: false, loading: null, error: "", fetchedAt: 0 };

  async function loadLineups(force) {
    if (lineupCache.loading) return lineupCache.loading;
    if (lineupCache.loaded && !force) return lineupCache.teams;
    lineupCache.loading = (async () => {
      try {
        const doc = await M.Bridge.get("/api/lineups");
        lineupCache.teams = Array.isArray(doc.teams) ? doc.teams : [];
        lineupCache.error = "";
        lineupCache.fetchedAt = Date.now();
      } catch (e) {
        lineupCache.error = String((e && e.message) || e);
      } finally {
        lineupCache.loaded = true;
        lineupCache.loading = null;
      }
      return lineupCache.teams;
    })();
    return lineupCache.loading;
  }

  function lineupsOfSpirit(id) {
    const key = String(id);
    return lineupCache.teams.map(t => {
      const slots = Array.isArray(t.slots) ? t.slots : [];
      const bench = Array.isArray(t.bench) ? t.bench : [];
      const inMain = slots.some(x => String(x) === key);
      const inBench = !inMain && bench.some(x => String(x) === key);
      if (!inMain && !inBench) return null;
      return { id: String(t.id), name: t.name || String(t.id), role: inMain ? "主位" : "替补" };
    }).filter(Boolean);
  }

  function lineupSectionHtml(n) {
    const id = String(n.id != null ? n.id : n.k);
    let body;
    if (!M.state.online) body = `<div class="empty compact">未连接本地服务，无法读取阵容</div>`;
    else if (!lineupCache.loaded) body = `<div class="empty compact">正在读取阵容…</div>`;
    else if (lineupCache.error) body = `<div class="empty compact">阵容读取失败，稍后再试</div>`;
    else {
      const hits = lineupsOfSpirit(id);
      body = hits.length ? `<div class="rel">${hits.map(h => `
        <button class="syscard lupline" type="button" data-act="lineup-open" data-id="${esc(h.id)}" style="width:100%;text-align:left;font:inherit">
          <div class="sn"><b>${esc(h.name)}</b><span class="lubadge" style="font-size:11px;color:var(--text-3);border:1px solid var(--line);border-radius:8px;padding:1px 7px">${h.role}</span></div>
        </button>`).join("")}</div>`
        : `<div class="empty compact">暂无阵容收录</div>`;
    }
    return `<section class="sec" id="lineupListSec"><div class="sec-h"><h3>收录阵容</h3></div>${body}</section>`;
  }

  function refreshLineupSec() {
    const n = eff(ui.id);
    const sec = document.getElementById("lineupListSec");
    if (!n || !sec) return;
    sec.outerHTML = lineupSectionHtml(n);
  }

  function loadLineupsForDetail(force) {
    if (!M.state.online) return;
    const stale = !!force || (lineupCache.loaded && Date.now() - lineupCache.fetchedAt > 60000);
    if (!lineupCache.loaded || stale) {
      loadLineups(!!force).then(() => {
        if (M.parseHash().indexOf("/spirit/") === 0) refreshLineupSec();
      });
    }
  }

  // 离线进入详情后本地服务恢复：浏览器 online 事件触发时，若仍停留在详情页，先重新 ping 再强制拉取一次阵容区块。
  let onlineRetryBound = false;
  function bindOnlineRetry() {
    if (onlineRetryBound) return;
    onlineRetryBound = true;
    window.addEventListener("online", async () => {
      if (M.parseHash().indexOf("/spirit/") !== 0) return;
      try { await M.Bridge.ping(); } catch (e) { }
      if (M.state.online) loadLineupsForDetail(true);
    });
  }

  /* ---------- 所属体系：与体系页实际布局图共用同一份模型与视口缩放，缩略图就是实际画布的等比缩影 ---------- */
  function miniMapHtml(s) {
    const c = s.canvas || {};
    const vw = window.innerWidth || 390;
    const refW = M.systemCanvasViewportWidth(vw);
    const model = M.systemCanvasModel(c, refW);
    const nPet = model.pets.length, nSk = model.skills.length, nTm = model.terms.length, nNote = model.notes.length;
    if (!(nPet + nSk + nTm + nNote)) return `<div class="minimap-empty">这套体系暂无画布坐标</div>`;
    const W = model.W, H = model.H;
    // 预览按实际画布同一个 fit 缩放，舞台宽高与内容外框一致，不再出现右侧留空。
    const fit = M.systemCanvasFit(W, H, refW);
    const avail = Math.max(220, Math.min(vw - 78, 520));
    const outerK = avail / refW;
    const scale = fit * outerK;
    const stageW = Math.max(120, Math.round(W * scale));
    const stageH = Math.max(80, Math.round(H * scale));
    const boxes = M.systemCanvasBoxes(model);
    const lines = M.systemCanvasLines(s, boxes);
    const fs = M.canvasFontLevel();
    const lm = M.canvasLabelMetrics(fs);
    const fitSafe = Math.max(0.2, fit || 1);
    const svg = `<svg width="${W}" height="${H}">${M.systemCanvasSvgInner(lines, {
      boxes, W, H,
      labelSize: lm.size / fitSafe,
      labelStroke: lm.stroke / fitSafe,
    })}</svg>`;
    const petHtml = model.pets.map(p => `<div class="node pet mmnode" style="left:${p.x - p.w / 2}px;top:${p.y - p.h / 2}px;width:${p.w}px;height:${p.h}px">
        ${M.avatarImg(p.node, { alt: p.node.name }) || `<span class="ph">${esc(p.node.name.slice(0, 1))}</span>`}
        <span class="nm">${esc(p.node.name)}</span></div>`).join("");
    const skillHtml = model.skills.map(k => `<div class="node skill mmnode" style="left:${k.x}px;top:${k.y}px" title="${esc(k.name)}">
        <span class="skrow"><span class="nm">${esc(k.name)}</span>${k.owner ? `<span class="nownav">${M.avatarImg(k.owner, { alt: k.owner.name })}</span>` : ""}</span>
        <span class="skstat">${k.sk ? M.skillAttrIcons(k.sk) : ""}${k.stats.map(v => `<i>${esc(v)}</i>`).join("")}</span>
        ${k.sub ? `<span class="sksub">${esc(k.sub)}</span>` : ""}</div>`).join("");
    const termHtml = model.terms.map(t => {
      const owner = t.owner ? eff(t.owner) : null;
      return `<div class="node term mmnode" style="left:${t.x - t.w / 2}px;top:${t.y - t.h / 2}px;width:${t.w}px;height:${t.h}px">
        <span class="nm">${esc(t.name)}</span>
        ${owner ? `<span class="nownav">${M.avatarImg(owner, { alt: owner.name })}</span>` : ""}</div>`;
    }).join("");
    const noteHtml = model.notes.map(n => `<div class="node note mmnode" style="left:${n.x}px;top:${n.y}px;width:${n.w}px"><span class="nm">${esc(n.text)}</span></div>`).join("");
    const dot = Math.max(9, Math.round(18 * outerK));
    return `<button class="minimapbox mmopen" type="button" data-act="sys-open" data-key="${esc(s.key)}"
        aria-label="打开体系 ${esc(s.name || s.key)}" title="点击打开体系画布">
      <span class="mmstage" style="width:${stageW}px;height:${stageH}px;background:radial-gradient(circle at 1px 1px, var(--line) 1px, transparent 0) 0 0/${dot}px ${dot}px, var(--surface-2);border-radius:8px">
        <span class="mmworld sysworld" data-fs="${fs}" style="width:${W}px;height:${H}px;transform:translate(0px,0px) scale(${scale})">
          ${svg}${petHtml}${skillHtml}${termHtml}${noteHtml}
        </span>
      </span>
    </button>`;
  }


  function relationHtml(n) {
    const sys = M.systemsOf(n.id);
    const add = ui.editing
      ? `<button class="more linkbtn" type="button" data-act="sys-add">添加</button>`
      : "";
    const count = `<span>${sys.length} 套${add}</span>`;
    if (!sys.length) {
      return `<section class="sec"><div class="sec-h"><h3>所属体系 / 联动</h3>
        ${add ? `<span class="hint" style="display:flex;align-items:center;gap:10px">${add}</span>` : ""}</div>
        <div class="empty mid">暂无已核实关联</div></section>`;
    }
    return `<section class="sec"><div class="sec-h"><h3>所属体系</h3>
      <span class="hint" style="display:flex;align-items:center;gap:10px">${count}</span></div>
      <div class="rel">${sys.map(s => `<div class="syscard">
          <div class="sn"><b>${esc(s.name || s.key)}</b></div>
          ${miniMapHtml(s)}
        </div>`).join("")}</div></section>`;
  }

  function editPanelHtml(n) {
    if (!ui.editing) return "";
    const raw = String(n.rating || "").trim();
    const known = RATING_OPTIONS.includes(raw);
    // 历史遗留的非星级自定义值（如「特殊」「论外」）：不进档位列表，未改动时原样保留，仅作提示展示。
    const oldHint = raw && !known
      ? `<div class="hint">当前历史评级：${esc(raw)}（非星级自定义值，未改动将原样保留）</div>`
      : "";
    return `<section class="sec editpanel">
      <div class="sec-h"><h3>编辑设置</h3><span class="hint">改动自动保存</span></div>
      <div class="efrow"><div class="eflabel">评级</div>
        <div class="fgrid efchips">${RATING_OPTIONS.map(r => `<button class="fchip${raw === r ? " on" : ""}" type="button" data-act="edit-rating-preset" data-v="${esc(r)}">${esc(r)}</button>`).join("")}</div>
        ${oldHint}
      </div>
    </section>`;
  }

  /* ---------- 精灵自定义信息导出（ZIP，纯前端 store-only ZIP，无第三方依赖） ---------- */
  const ZIP_CRC = (() => {
    const t = new Uint32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++) c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
      t[n] = c >>> 0;
    }
    return t;
  })();
  function zipCrc32(bytes) {
    let c = 0xFFFFFFFF;
    for (let i = 0; i < bytes.length; i++) c = ZIP_CRC[(c ^ bytes[i]) & 0xFF] ^ (c >>> 8);
    return (c ^ 0xFFFFFFFF) >>> 0;
  }
  function utf8Bytes(str) {
    const s = String(str == null ? "" : str);
    if (typeof TextEncoder !== "undefined") return new TextEncoder().encode(s);
    const raw = unescape(encodeURIComponent(s));
    const out = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }
  function buildZipBytes(files) {
    const now = new Date();
    const dosTime = (now.getHours() << 11) | (now.getMinutes() << 5) | Math.floor(now.getSeconds() / 2);
    const dosDate = ((Math.max(1980, now.getFullYear()) - 1980) << 9) | ((now.getMonth() + 1) << 5) | now.getDate();
    const locals = [], centrals = [];
    let offset = 0;
    (files || []).forEach(f => {
      const name = String(f && f.name || "file.txt").replace(/\\/g, "/").replace(/^\/+/, "");
      const nameBytes = utf8Bytes(name);
      const data = (f && f.data instanceof Uint8Array) ? f.data : utf8Bytes(f && f.data);
      const crc = zipCrc32(data);
      const local = new Uint8Array(30 + nameBytes.length);
      const lv = new DataView(local.buffer);
      lv.setUint32(0, 0x04034b50, true);
      lv.setUint16(4, 20, true);
      lv.setUint16(6, 0x0800, true);
      lv.setUint16(8, 0, true);
      lv.setUint16(10, dosTime, true);
      lv.setUint16(12, dosDate, true);
      lv.setUint32(14, crc, true);
      lv.setUint32(18, data.length, true);
      lv.setUint32(22, data.length, true);
      lv.setUint16(26, nameBytes.length, true);
      lv.setUint16(28, 0, true);
      local.set(nameBytes, 30);
      locals.push(local, data);
      const cen = new Uint8Array(46 + nameBytes.length);
      const cv = new DataView(cen.buffer);
      cv.setUint32(0, 0x02014b50, true);
      cv.setUint16(4, 20, true);
      cv.setUint16(6, 20, true);
      cv.setUint16(8, 0x0800, true);
      cv.setUint16(10, 0, true);
      cv.setUint16(12, dosTime, true);
      cv.setUint16(14, dosDate, true);
      cv.setUint32(16, crc, true);
      cv.setUint32(20, data.length, true);
      cv.setUint32(24, data.length, true);
      cv.setUint16(28, nameBytes.length, true);
      cv.setUint16(30, 0, true);
      cv.setUint16(32, 0, true);
      cv.setUint16(34, 0, true);
      cv.setUint16(36, 0, true);
      cv.setUint32(38, 0, true);
      cv.setUint32(42, offset, true);
      cen.set(nameBytes, 46);
      centrals.push(cen);
      offset += local.length + data.length;
    });
    const centralSize = centrals.reduce((a, b) => a + b.length, 0);
    const eocd = new Uint8Array(22);
    const ev = new DataView(eocd.buffer);
    ev.setUint32(0, 0x06054b50, true);
    ev.setUint16(4, 0, true);
    ev.setUint16(6, 0, true);
    ev.setUint16(8, files.length, true);
    ev.setUint16(10, files.length, true);
    ev.setUint32(12, centralSize, true);
    ev.setUint32(16, offset, true);
    ev.setUint16(20, 0, true);
    const out = new Uint8Array(offset + centralSize + 22);
    let p = 0;
    locals.forEach(c => { out.set(c, p); p += c.length; });
    centrals.forEach(c => { out.set(c, p); p += c.length; });
    out.set(eocd, p);
    return out;
  }
  function bytesToBase64(bytes) {
    let s = "";
    const chunk = 0x8000;
    for (let i = 0; i < bytes.length; i += chunk) {
      s += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    }
    return btoa(s);
  }
  function exportSafeName(s) {
    return String(s == null ? "" : s).replace(/[\\/:*?"<>|\r\n\t]+/g, "_").replace(/\s+/g, " ").trim().slice(0, 48) || "未命名";
  }
  function exportJson(obj) { return JSON.stringify(obj, null, 2) + "\n"; }
  function exportOwnerRows(rows) {
    return (Array.isArray(rows) ? rows : []).map(r => {
      if (!r || r.id == null) return null;
      const out = { id: Number.isFinite(Number(r.id)) ? Number(r.id) : r.id };
      out.note = String(r.note == null ? "" : r.note);
      if (r.hidden) out.hidden = true;
      return out;
    }).filter(Boolean);
  }
  /* 导出文件与本机资料保持同一套目录结构：解压后按目录覆盖即可更新，不改变原文件格式。 */
  function spiritReferenceFiles(n) {
    const id = String(n.id != null ? n.id : n.k);
    const numId = Number(id);
    const persisted = (M.state.persisted && M.state.persisted[id]) || {};
    const pending = (M.state.edits && M.state.edits[id]) || {};
    const merged = Object.assign({}, persisted, pending);
    const fields = ["roles", "classes", "note", "key_skills", "stat_marks"];
    const files = [];
    fields.forEach(field => {
      if (!Object.prototype.hasOwnProperty.call(merged, field)) return;
      const row = { id: numId };
      row[field] = merged[field];
      files.push({ name: `state/edits/${field}/${id}.json`, data: exportJson(row) });
    });
    const roleStore = M.state.roleAdds || {};
    if (Object.prototype.hasOwnProperty.call(roleStore, id)) {
      files.push({
        name: `roles/owner-${id}.json`,
        data: exportJson({
          $schema: "seer-role-adds/1",
          owner: numId,
          rows: exportOwnerRows(roleStore[id])
        })
      });
    }
    const counterStore = M.state.counterAdds || {};
    if (Object.prototype.hasOwnProperty.call(counterStore, id)) {
      files.push({
        name: `counters/owner-${id}.json`,
        data: exportJson({
          $schema: "seer-counter-adds/1",
          owner: numId,
          rows: exportOwnerRows(counterStore[id])
        })
      });
    }
    return files;
  }
  async function exportSpiritZip(n) {
    if (!n) return;
    const id = String(n.id != null ? n.id : n.k);
    const files = spiritReferenceFiles(n);
    if (!files.length) {
      M.toast("这只精灵暂无自定义信息可导出");
      return;
    }
    const filename = `${exportSafeName(n.name)} ${id}.zip`;
    const bytes = buildZipBytes(files);
    if (window.SeerExport && typeof window.SeerExport.saveZip === "function") {
      const ret = window.SeerExport.saveZip(filename, bytesToBase64(bytes));
      let res = {};
      try { res = JSON.parse(String(ret || "{}")); } catch (e) { throw new Error("原生导出返回异常"); }
      if (!res.ok) throw new Error(res.error || "保存失败");
      M.toast(`已导出：${res.path || res.name || filename}`, 3600);
      return;
    }
    const blob = new Blob([bytes], { type: "application/zip" });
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
    M.toast(`已导出：${filename}`, 3600);
  }
  function actionsHtml(n) {
    if (!n) return "";
    const inPvp = M.isInPvp(n.k);
    const whReady = M.hasWarehouse ? M.hasWarehouse() : false;
    const owned = whReady && M.isOwned(n.id);
    return `<div class="bottomacts detailacts">
      <button class="btn block" type="button" data-act="spirit-import-json">导入</button>
      <button class="btn primary block" type="button" data-act="spirit-export-zip">导出</button>
      <button class="btn block statebtn${owned ? " on" : ""}${whReady ? "" : " off"}" type="button" data-act="spirit-toggle-owned" aria-pressed="${owned}"${whReady ? "" : ` aria-disabled="true" title="${M.HINT_WAREHOUSE}"`}>${owned ? "拥有" : "未拥有"}</button>
      <button class="btn block statebtn${inPvp ? " on" : ""}" type="button" data-act="spirit-toggle-pvp" aria-pressed="${inPvp}">${inPvp ? "PVP" : "非PVP"}</button>
    </div>`;
  }

  function detailBodyHtml(n) {
    const deleted = M.isDeleted(n.k);
    return `
      ${heroHtml(n)}
      ${deleted ? `<div class="delnote"><span>这只精灵已从 PVP 库移除（可在全量库拖到中间按钮恢复）</span></div>` : ""}
      ${soulHtml(n)}
      ${noteHtml(n)}
      ${fifthHtml(n)}
      ${skillsHtml(n)}
      ${relationHtml(n)}
      ${lineupSectionHtml(n)}
      ${peopleHtml("role", n)}
      ${peopleHtml("counter", n)}
      ${editPanelHtml(n)}
      ${actionsHtml(n)}
    `;
  }

  function page(path) {
    const parts = path.split("/");
    const id = decodeURIComponent(parts[2] || "");
    const n = eff(id);
    if (!n) {
      ui.editing = false;
      M.state.inlineEdit = "";
      closeNoteBubble();
      M.setBar({ back: true, title: "没有这只精灵", sub: "" });
      $("#view").innerHTML = `<div class="empty">数据里没有 ${esc(id)}</div>`;
      document.body.classList.remove("detail-editing");
      return;
    }
    if (ui.id !== String(n.id)) {
      if (ui.editing) {
        flushEditNow();
        ui.editing = false;
        M.state.inlineEdit = "";
      }
      ui.id = String(n.id); ui.mode = "ex"; ui.modePicked = false;
      // 26. 重点技能开关不再跟着精灵重置。
    }
    M.setBar({
      back: true,
      title: n.name,
      sub: `${n.id} · ${n.attr || "未知属性"}`,
      // 属性只出图标不出文字；全量库/ PVP 库标记不在详情页显示。
      subHtml: (() => {
        const src = M.attrIconSrc(n.attr || "");
        const fb = M.attrIconFb ? M.attrIconFb(n.attr || "") : "";
        return `${esc(n.id)}${src ? ` · <img class="barattr" src="${esc(src)}"${fb ? ` data-fb="${esc(fb)}"` : ""} alt="${esc(n.attr || "")}" data-err="remove">` : ` · ${esc(n.attr || "未知属性")}`}`;
      })(),
      // ban/专家/点数 跟在精灵名后面（与名字同行），星级贴右侧编辑按钮。
      titleBadges: M.peakBadges(n, { flat: true }),
      badges: `<span class="ratings"><span class="rating${ratingOf(n) === "暂无评级" ? " none" : ""}">${esc(ratingOf(n))}</span></span>`,
      // 9. 顶栏右上角的编辑按钮已去掉：编辑入口统一放到底部中间（原 + 位置，铅笔图标）
      actions: "",
    });
    const viewEl = $("#view");
    const html = detailBodyHtml(n);
    const prevHero = viewEl.querySelector('.heroRace[data-spirit-id="' + CSS.escape(String(n.id)) + '"]');
    // 同精灵重绘时让立绘区留在 DOM 树上原地不动（只刷新种族值与定位卡，其余区块用离屏新节点替换），
    // 避免 <img> 重插触发异步图片解码导致高度在 1~2 帧后才变化、补偿后又跳动。
    let reused = false;
    if (prevHero && viewEl.firstElementChild === prevHero) {
      const prevArt = prevHero.querySelector("img.art");
      const tmp = document.createElement("div");
      tmp.innerHTML = html;
      const nextHero = tmp.querySelector(".heroRace");
      const nextArt = nextHero && nextHero.querySelector("img.art");
      if (prevArt && nextArt && prevArt.getAttribute("src") === nextArt.getAttribute("src")) {
        nextHero.remove();
        const st = prevHero.querySelector(".hrstats");
        if (st) st.outerHTML = raceStatsHtml(n);
        const rc = prevHero.querySelector(".hrrolecard");
        if (rc) rc.outerHTML = roleCardHtml(n);
        while (prevHero.nextSibling) prevHero.nextSibling.remove();
        while (tmp.firstChild) viewEl.appendChild(tmp.firstChild);
        reused = true;
      }
    }
    if (!reused) viewEl.innerHTML = html;
    // 命中的缓存图可能不会补发 load 事件，直接按 complete 状态收尾。
    const heroArt = document.querySelector(".hrart .art");
    if (heroArt && heroArt.complete && heroArt.naturalWidth) {
      heroArt.classList.add("loaded");
      const wrap = heroArt.closest(".hrart");
      if (wrap) wrap.classList.add("art-loaded");
    }
    document.body.classList.toggle("detail-editing", !!ui.editing);
    closeNoteBubble();
    // 进入详情即失效收录阵容内存缓存：60s TTL 不再跨路由复用，返回详情立即取最新阵容。
    lineupCache.loaded = false;
    lineupCache.fetchedAt = 0;
    lineupCache.error = "";
    loadLineupsForDetail();
  }

  /* ---------- 魂印强化切换：与电脑版一致，UP ⇄ -- ---------- */
  function toggleSoulBoost() {
    const n = eff(ui.id);
    if (!n) return;
    const key = String(n.id);
    const list = M.soulVersions(n);
    const adv = raceAdvOf(n);
    if (list.length >= 2) {
      const latest = list[0], oldest = list[list.length - 1];
      const cur = list.find(v => String(v.id) === String(soulPickId[key])) || latest;
      const next = String(cur.id) === String(latest.id) ? oldest : latest;
      soulPickId[key] = String(next.id);
    } else if (adv) {
      // 没有多版魂印、只有双种族值时，UP/-- 只切换强化前后种族值；魂印正文保持不变。
      boostOff[key] = !boostOff[key];
    } else return;
    const sec = document.querySelector(".soulhead") && document.querySelector(".soulhead").closest(".sec");
    if (sec) sec.outerHTML = soulHtml(n);
    const sk = $("#skillList");
    if (sk) sk.closest(".sec").outerHTML = skillsHtml(n);
    const fi = document.querySelector(".sec.fifths");
    if (fi) fi.outerHTML = fifthHtml(n) || "";
    if (!M.fifthsOf(n).length && fi) fi.remove();
    // 切换魂印强化只刷新种族值面板，立绘等节点原地保留，避免图片重建闪一下
    const stats = document.querySelector(".heroRace .hrstats");
    if (stats) stats.outerHTML = raceStatsHtml(n);
  }

  /* ---------- 相似定位 / 对策卡：增删 ---------- */
  function openPickAdd(kind) {
    const owner = ui.id;
    const q = { v: "" };
    // 6/17. 添加相似定位 / 对策卡：筛选条与筛选页都用图鉴首页那套（shared.chipBarHtml）。
    const flt = { attrs: [], roles: [], soul: [], soulText: "", soulMode: "any", peak: "", expert: "", cost: "", order: "desc", strict: M.prefs.getAttrStrict() };
    const ns = { filter: "pick-filter", sort: "pick-sort", expert: "pick-expert", reset: "pick-reset" };
    const body = `<div class="linepicktop">
        <div class="sheetsrch"><div class="searchbox">${M.ICONS.search}<input id="pkq" placeholder="搜索精灵（主列表）"></div></div>
        <div class="chipbar pickbar" id="pkChips">${M.chipBarHtml(flt, ns)}</div>
        <div class="fltinfo" id="pkInfo"></div></div>
      <div id="pkBody" class="spgrid sedpickgrid" style="--spcols:${M.pickCols()}"></div>`;
    let bindSearch = () => { };
    M.openSheet({ title: kind === "role" ? "添加相似定位精灵" : "添加对策卡", body, onMount() { bindSearch(); } });
    const pool = () => M.allIds().map(k => eff(k)).filter(Boolean).filter(n => String(n.id) !== String(owner));
    const render = () => {
      const list = M.filterSpiritList(pool(), Object.assign({ q: q.v }, flt));
      const info = $("#pkInfo");
      if (info) info.textContent = `${list.length} 只`;
      const chips = $("#pkChips");
      if (chips) chips.innerHTML = M.chipBarHtml(flt, ns);
      $("#pkBody").innerHTML = list.map(n => M.spiritPickCard(n, {
        attrs: `data-act="pick-add-one" data-kind="${kind}" data-id="${n.id}"`,
      })).join("") || '<div class="empty" style="grid-column:1/-1">没有匹配的精灵</div>';
    };
    pickUi.kind = kind; pickUi.flt = flt; pickUi.render = render; pickUi.pool = pool;
    render();
    bindSearch = () => {
      const inp = $("#pkq");
      if (!inp) return;
      inp.addEventListener("input", e => { q.v = e.target.value; render(); });
    };
    bindSearch();
  }

  function refreshRelOrRender(kind) { if (!refreshRel(kind)) rerenderKeepScroll(M.parseHash()); }

  /* ---------- 相似定位 / 对策卡：成员备注编辑（整页编辑模式下可用） ---------- */
  function pickMemberNote(kind, id) {
    const hit = M.pickMembers(kind, ui.id).find(x => String(x.id) === String(id));
    return hit ? String(hit.note || "") : "";
  }

  function openPickNote(kind, id) {
    const n = eff(id);
    if (!n) return;
    const label = kind === "role" ? "相似定位" : "对策卡";
    const placeholder = kind === "role" ? "写点与该精灵相似的定位说明…" : "写点针对该精灵的对策备注…";
    const body = `<textarea class="notebox noteinput" id="pickNoteInput" maxlength="${PICK_NOTE_MAX}" rows="4"
      placeholder="${esc(placeholder)}" aria-label="${label}成员备注">${esc(pickMemberNote(kind, id))}</textarea>`;
    M.openSheet({
      title: `编辑${label}备注`,
      body,
      foot: `<button class="btn block ghost" type="button" data-act="sheet-close">取消</button>
             <button class="btn block primary" type="button" data-act="pick-note-save" data-kind="${kind}" data-id="${esc(id)}">保存</button>`,
      onMount() {
        const ta = $("#pickNoteInput");
        if (!ta) return;
        ta.focus();
        try { ta.setSelectionRange(ta.value.length, ta.value.length); } catch (e) { }
      },
    });
  }

  function savePickMemberNote(kind, id, note) {
    const owner = String(ui.id);
    const store = kind === "role" ? M.state.roleAdds : M.state.counterAdds;
    const rows = store[owner] = store[owner] || [];
    const text = String(note || "").trim().slice(0, PICK_NOTE_MAX);
    const hit = rows.find(r => String(r.id) === String(id));
    if (hit) hit.note = text;
    else rows.push({ id: Number(id), note: text });
    if (kind === "role") M.state.roleDirty = true; else M.state.counterDirty = true;
    M.closeSheet();
    M.closeSheet();
    refreshRelOrRender(kind);
    M.Bridge.save().then(() => M.toast("备注已保存")).catch(e => M.toast("备注已保存到本地；落盘失败：" + ((e && e.message) || e)));
  }

  function addOne(kind, id) {
    const owner = String(ui.id);
    const store = kind === "role" ? M.state.roleAdds : M.state.counterAdds;
    const rows = store[owner] = store[owner] || [];
    const hit = rows.find(r => String(r.id) === String(id));
    if (hit) hit.hidden = false;
    else rows.push({ id: Number(id), note: "" });
    if (kind === "role") M.state.roleDirty = true; else M.state.counterDirty = true;
    M.Bridge.save().then(() => M.toast("已保存")).catch(e => M.toast("已添加；保存失败：" + e.message));
    M.closeSheet();
    refreshRelOrRender(kind);
  }
  function removeOne(kind, id) {
    const owner = String(ui.id);
    const store = kind === "role" ? M.state.roleAdds : M.state.counterAdds;
    const rows = store[owner] = store[owner] || [];
    const hit = rows.find(r => String(r.id) === String(id));
    if (hit) hit.hidden = true; else rows.push({ id: Number(id), note: "", hidden: true });
    if (kind === "role") {
      const other = store[String(id)];
      if (other) {
        const back = other.find(r => String(r.id) === owner);
        if (back) back.hidden = true; else other.push({ id: Number(owner), note: "", hidden: true });
      }
      M.state.roleDirty = true;
    } else M.state.counterDirty = true;
    M.Bridge.save().then(() => M.toast("已移出并保存")).catch(e => M.toast("已移出；保存失败：" + e.message));
    M.closeSheet();
    refreshRelOrRender(kind);
  }

  function systemHasMember(s, id) {
    const key = String(id);
    return [].concat(s.core || [], s.support || [], s.counter || []).some(x => String(x) === key);
  }

  function openSystemAdd() {
    const owner = String(ui.id);
    const n = eff(owner);
    if (!n) return;
    const q = { v: "" };
    const body = `<div class="sheetsrch"><div class="searchbox">${M.ICONS.search}<input id="syq" placeholder="搜索体系 / 体系正文"></div></div><div id="syBody" class="picklist"></div>`;
    M.openSheet({ title: "加入体系", body });
    const render = () => {
      const term = q.v.toLowerCase();
      const list = M.SYSTEMS.slice().filter(s => {
        if (!term) return true;
        return [s.name, s.key, s.carrier].filter(Boolean).join(" ").toLowerCase().includes(term);
      }).sort((a, b) => String(a.name || a.key).localeCompare(String(b.name || b.key), "zh"));
      $("#syBody").innerHTML = list.map(s => {
        const has = systemHasMember(s, owner);
        return `<button class="pick" type="button" data-act="sys-add-one" data-key="${esc(s.key)}">
          <span style="flex:1;min-width:0"><span class="nm">${esc(s.name || s.key)}</span>
            <span class="sub">${(s.core || []).length + (s.support || []).length} 名成员${s.carrier ? " · " + esc(s.carrier) : ""}</span></span>
          <span class="go">${has ? "已加入" : "加入"}</span></button>`;
      }).join("") || '<div class="empty" style="padding:16px 0">没有匹配的体系</div>';
    };
    render();
    $("#syq").addEventListener("input", e => { q.v = e.target.value; render(); });
  }

  async function addToSystem(key) {
    const owner = String(ui.id);
    const s = M.systemByKey(key);
    if (!s) return;
    if (systemHasMember(s, owner)) {
      M.closeSheet();
      M.toast("已在该体系中");
      return;
    }
    const limits = (M.SCHEMA && M.SCHEMA.system_edit && M.SCHEMA.system_edit.limits) || {};
    const coreMax = Number(limits.core_max) || 6;
    const supportMax = Number(limits.support_max) || 8;
    const draft = JSON.parse(JSON.stringify(s));
    draft.core = Array.isArray(draft.core) ? draft.core.slice() : [];
    draft.support = Array.isArray(draft.support) ? draft.support.slice() : [];
    const num = Number(owner);
    const id = Number.isFinite(num) ? num : owner;
    if (draft.core.length < coreMax) draft.core.push(id);
    else if (draft.support.length < supportMax) draft.support.push(id);
    else { M.toast("这套体系成员已满"); return; }
    try {
      await M.saveSystem(draft);
      M.closeSheet();
      rerenderKeepScroll(M.parseHash());
      M.toast("已加入「" + (s.name || s.key) + "」");
    } catch (e) {
      M.toast("加入失败：" + (e.message || e));
    }
  }

  /* ---------- 内联编辑：整页切换，改动即写 state.edits ---------- */
  // 以视口内第一个足够可见的内容区块为锚点，重绘前后保持它在屏幕上的位置不变，
  // 避免上方卡片高度变化、备注框出现等把用户正在看的内容顶走。
  function pickViewportAnchor() {
    const view = $("#view");
    if (!view) return null;
    const bar = document.querySelector(".appbar") || document.getElementById("topbar");
    const barBottom = bar ? bar.getBoundingClientRect().bottom : 0;
    const kids = Array.from(view.children).filter(el => el.tagName === "SECTION");
    if (!kids.length) return null;
    // 已向下浏览正文时锚定第一张可见的正文卡（魂印/技能/对策卡等），其 top 与内部文本行都不受上方高度变化影响；
    // 顶部未滚动时锚定顶部立绘区本身。
    let target = null;
    if (window.scrollY > 20) {
      target = kids.find(el => !el.classList.contains("heroRace") && el.getBoundingClientRect().bottom > barBottom + 40) || null;
    }
    if (!target) target = kids[0];
    const top = target.getBoundingClientRect().top;
    let find;
    if (target.classList.contains("heroRace")) {
      find = () => view.querySelector(".heroRace");
    } else if (target.classList.contains("relpick")) {
      const kind = target.dataset.kind || "";
      find = () => view.querySelector(`.relpick[data-kind="${CSS.escape(kind)}"]`);
    } else if (target.classList.contains("editpanel")) {
      find = () => view.querySelector(".editpanel");
    } else if (target.querySelector(".soulhead")) {
      find = () => Array.from(view.querySelectorAll(":scope > section")).find(el => el.querySelector(".soulhead")) || null;
    } else if (target.querySelector("#skillList")) {
      find = () => Array.from(view.querySelectorAll(":scope > section")).find(el => el.querySelector("#skillList")) || null;
    } else {
      const h3 = target.querySelector("h3");
      const txt = h3 ? h3.textContent.trim() : "";
      if (txt) {
        find = () => Array.from(view.querySelectorAll(":scope > section")).find(el => {
          const h = el.querySelector("h3");
          return h && h.textContent.trim() === txt;
        }) || null;
      } else {
        const idx = kids.indexOf(target);
        find = () => Array.from(view.children).filter(el => el.tagName === "SECTION")[idx] || null;
      }
    }
    return { top, find };
  }

  function withStableViewport(mutate) {
    const y = window.scrollY;
    const anchor = pickViewportAnchor();
    mutate();
    const restore = () => {
      const el = anchor && anchor.find ? anchor.find() : null;
      if (el) {
        const curTop = el.getBoundingClientRect().top;
        if (Math.abs(curTop - anchor.top) > 0.5) window.scrollTo(0, window.scrollY + (curTop - anchor.top));
      } else if (Math.abs(window.scrollY - y) > 0.5) {
        window.scrollTo(0, y);
      }
    };
    restore();
    // 立绘图片解码、异步徽标等会在重绘后 1~3 帧内改变上方高度；用 ResizeObserver 在尺寸变化当帧（paint 前）
    // 立即按锚点校正，避免人眼看到先偏移再回跳。滚动本身不改变元素尺寸，不会触发循环；200ms 后自动断开。
    if (typeof ResizeObserver === "function") {
      const ro = new ResizeObserver(() => restore());
      ro.observe($("#view"));
      const hero = $("#view .heroRace");
      if (hero) ro.observe(hero);
      setTimeout(() => ro.disconnect(), 200);
    }
    requestAnimationFrame(restore);
    setTimeout(restore, 80);
  }

  function rerenderKeepScroll(path) {
    withStableViewport(() => {
      page(path || M.parseHash());
      M.syncTabs(path || M.parseHash());
    });
  }

  function setEditing(on) {
    const next = !!on;
    if (ui.editing === next) return;
    if (!next) flushEditNow();
    const n = eff(ui.id);
    if (!n) return;
    ui.editing = next;
    M.state.inlineEdit = next ? String(n.id) : "";
    rolePick.customOpen = false;
    rerenderKeepScroll(M.parseHash());
  }

  function toggleEdit(id) {
    let want = String(id == null ? "" : id);
    try { want = decodeURIComponent(want); } catch (e) { }
    if (want && want !== String(ui.id)) {
      M.navigate("/spirit/" + encodeURIComponent(want));
      return;
    }
    if (!ui.id) return;
    setEditing(!ui.editing);
  }

  function customRoleOptions(n) {
    const out = [];
    const add = v => {
      const s = String(v == null ? "" : v).trim();
      if (s && !M.ROLE_CLASS_SET.has(s) && !out.includes(s)) out.push(s);
    };
    (M.state.rolePresets || []).forEach(add);
    const used = new Map();
    M.allIds().forEach(k => {
      const x = eff(k);
      if (!x) return;
      (x.roles || []).forEach(v => {
        const s = String(v == null ? "" : v).trim();
        if (s && !M.ROLE_CLASS_SET.has(s)) used.set(s, (used.get(s) || 0) + 1);
      });
    });
    [...used.entries()].sort((a, b) => b[1] - a[1]).forEach(([v]) => add(v));
    roleSplitOf(n).roles.forEach(add);
    return out;
  }

  function rolePickerFoot(split) {
    const info = document.querySelector("#rolePickBody .fltinfo");
    if (info && split) info.textContent = `已选 ${split.classes.length + split.roles.length}`;
  }

  function paintRolePicker() {
    const box = $("#rolePickBody");
    if (!box) return;
    const n = eff(ui.id);
    if (!n) return;
    const split = roleSplitOf(n);
    const all = M.ROLE_CLASSES || [];
    const custom = customRoleOptions(n);
    const ownLen = (M.LIMITS && M.LIMITS.role_custom_len) || 20;
    box.innerHTML = `
      <section class="fgroup rolecard"><h4>定位</h4>
        <div class="fgrid">${all.map(c => `<button class="fchip${split.classes.includes(c) ? " on" : ""}" type="button" data-act="role-pick-toggle" data-kind="cls" data-v="${esc(c)}">${esc(c)}</button>`).join("")}</div>
      </section>
      <section class="fgroup rolecard"><h4>自定义定位</h4>
        <div class="rolehint">不在标准分类里的标签，每条最多 ${ownLen} 字</div>
        <div class="fgrid">${custom.map(r => `<button class="fchip${split.roles.includes(r) ? " on" : ""}" type="button" data-act="role-pick-toggle" data-kind="own" data-v="${esc(r)}">${esc(r)}</button>`).join("")}<button class="fchip roleplus" type="button" data-act="role-pick-custom-open" aria-label="添加自定义定位" title="添加自定义定位">＋</button></div>
        ${rolePick.customOpen ? `<div class="rolecustomrow"><input class="input" id="roleCustomInput" maxlength="${ownLen}" placeholder="输入自定义定位，如 控场"><button class="btn primary" type="button" data-act="role-pick-custom-save">添加</button><button class="btn ghost" type="button" data-act="role-pick-custom-cancel">取消</button></div>` : ""}
      </section>
      <div class="fltinfo">已选 ${split.classes.length + split.roles.length}</div>`;
    if (rolePick.customOpen) {
      const inp = $("#roleCustomInput");
      if (inp) {
        inp.addEventListener("keydown", e => {
          if (e.key === "Enter") { e.preventDefault(); saveCustomRole(inp.value); }
        });
        setTimeout(() => inp.focus(), 60);
      }
    }
  }

  function openRolePicker() {
    if (!ui.editing) return;
    rolePick.customOpen = false;
    M.openSheet({
      title: "定位",
      body: `<div id="rolePickBody" class="rolepickbody"></div>`,
      foot: `<button class="btn block primary" type="button" data-act="sheet-close">完成</button>`,
      onMount() { paintRolePicker(); },
    });
  }

  function toggleRoleValue(kind, v) {
    if (!ui.editing) return;
    const n = eff(ui.id);
    if (!n) return;
    const split = roleSplitOf(n);
    if (kind === "cls") {
      if (!M.ROLE_CLASS_SET.has(v)) return;
      const i = split.classes.indexOf(v);
      if (i >= 0) split.classes.splice(i, 1);
      else {
        split.classes.push(v);
        split.classes.sort((a, b) => M.ROLE_CLASSES.indexOf(a) - M.ROLE_CLASSES.indexOf(b));
      }
    } else {
      const i = split.roles.indexOf(v);
      if (i >= 0) split.roles.splice(i, 1);
      else split.roles.push(v);
    }
    patchEdit({ classes: split.classes, roles: split.roles });
    saveEditSoon(120);
    refreshRoleCard();
    const on = kind === "cls" ? split.classes.includes(v) : split.roles.includes(v);
    document.querySelectorAll('#rolePickBody [data-act="role-pick-toggle"]').forEach(b => {
      if (b.dataset.kind === kind && b.dataset.v === String(v)) b.classList.toggle("on", on);
    });
    rolePickerFoot(split);
  }

  function saveCustomRole(raw) {
    if (!ui.editing) return;
    const v = String(raw || "").trim();
    if (!v) { M.toast("请输入自定义定位"); return; }
    const ownLen = (M.LIMITS && M.LIMITS.role_custom_len) || 20;
    if (v.length > ownLen) { M.toast(`自定义定位最多 ${ownLen} 字`); return; }
    if (M.ROLE_CLASS_SET.has(v)) { M.toast("这是标准定位，请直接点选"); return; }
    const split = roleSplitOf(eff(ui.id));
    if (split.classes.includes(v) || split.roles.includes(v)) { M.toast("已经有这个定位了"); return; }
    split.roles.push(v);
    if (!M.state.rolePresets.includes(v)) M.state.rolePresets.push(v);
    patchEdit({ classes: split.classes, roles: split.roles });
    saveEditSoon(120);
    rolePick.customOpen = false;
    refreshRoleCard();
    paintRolePicker();
  }

  function toggleKeySkill(name) {
    if (!ui.editing) return;
    const sname = String(name || "");
    const n = eff(ui.id);
    if (!n || !sname) return;
    const cur = (n.key_skills || []).map(String);
    let next;
    if (cur.includes(sname)) next = cur.filter(x => x !== sname);
    else {
      if (cur.length >= KEY_MAX) { M.toast("重点技能最多 " + KEY_MAX + " 条"); return; }
      next = cur.concat(sname);
    }
    patchEdit({ key_skills: next });
    saveEditSoon(120);
    const on = next.includes(sname);
    document.querySelectorAll('.skill[data-act="edit-key-skill"]').forEach(el => {
      if (el.dataset.name !== sname) return;
      el.classList.toggle("key", on);
      el.setAttribute("aria-pressed", String(on));
      el.setAttribute("title", on ? "点击取消重点技能" : "点击设为重点技能");
    });
  }

  function paintRatingUI(val) {
    const raw = String(val == null ? "" : val).trim();
    const disp = raw || "暂无评级";
    const pill = document.querySelector("#appbar .ratings .rating");
    if (pill) {
      pill.textContent = disp;
      pill.classList.toggle("none", disp === "暂无评级");
    }
    document.querySelectorAll('.editpanel [data-act="edit-rating-preset"]').forEach(b => {
      b.classList.toggle("on", b.dataset.v === raw);
    });
  }

  function setRating(val) {
    if (!ui.editing) return;
    const raw = String(val == null ? "" : val).trim();
    patchEdit({ rating: raw });
    saveEditSoon(320);
    paintRatingUI(raw);
  }

  function togglePvpMembership() {
    const n = eff(ui.id);
    if (!n) return;
    const key = String(n.k || n.id);
    if (M.isInPvp(key)) {
      if (!M.removeFromPvp(key)) return;
      M.toast(`已从 PVP 库移除：${n.name}`);
    } else {
      if (!M.addToPvp(key)) return;
      M.toast(`已加入 PVP 库：${n.name}`);
    }
    saveEditSoon(50);
    rerenderKeepScroll(M.parseHash());
  }

  function toggleOwnedSpirit(btn) {
    const n = eff(ui.id);
    if (!n) return;
    if (!M.hasWarehouse || !M.hasWarehouse()) { if (M.showWarehouseGuide) M.showWarehouseGuide(); return; }
    const next = !M.isOwned(n.id);
    M.setOwned(n.id, next);
    if (btn) {
      btn.classList.toggle("on", next);
      btn.setAttribute("aria-pressed", String(next));
      btn.textContent = next ? "拥有" : "未拥有";
    }
    M.toast(next ? `已标记为拥有：${n.name}` : `已取消拥有：${n.name}`);
  }

  /* ---------- 单只精灵资料导入（JSON，导入前检测名字与技能） ---------- */
  let importingSpirit = false;

  function importAlert(title, summary, issues) {
    const list = (issues || []).map(x => `<li>${esc(x)}</li>`).join("");
    M.openSheet({
      title: title || "导入异常",
      body: `<div class="impalert"><div class="impalert-h">${esc(summary || "导入文件检测到异常，未执行导入。")}</div>${list ? `<ul>${list}</ul>` : ""}</div>`,
      foot: '<button class="btn block primary" type="button" data-act="sheet-close">知道了</button>',
    });
  }

  function importTextIssue(v, maxLen) {
    const s = String(v == null ? "" : v).replace(/[\u0000-\u001f\u007f]/g, " ").trim();
    if (!s) return "为空";
    if (/\uFFFD/.test(s)) return "包含乱码";
    if (/^#?\d+$/.test(s)) return "仍是编号占位";
    if (/^(undefined|null|nan|未知|未知精灵|暂无|—|-)$/i.test(s)) return "是无效占位内容";
    if (s.length > maxLen) return "内容过长";
    return "";
  }

  function importPlain(v) {
    return (typeof v === "string" || typeof v === "number") ? String(v).trim() : "";
  }

  function importSkillCat(o) {
    const c = importPlain(o.cat) || importPlain(o.category_name);
    if (c) return c;
    const raw = o.category && typeof o.category === "object" ? o.category.id : o.category;
    const n = Number(raw);
    return ({ 1: "物理攻击", 2: "特殊攻击", 3: "属性技能", 4: "属性技能" })[n] || "属性技能";
  }

  function normalizeImportedSkill(s) {
    const o = typeof s === "string" ? { n: s } : s;
    const name = (importPlain(o.n) || importPlain(o.name)).trim();
    const row = {
      id: Number(o.id) || 0,
      n: name,
      p: Number(o.p != null ? o.p : o.power) || 0,
      pp: Number(o.pp) || 0,
      pr: Number(o.pr != null ? o.pr : o.priority) || 0,
      cat: importSkillCat(o),
      t: importPlain(o.t) || importPlain(o.type_name) || (typeof o.type === "string" ? o.type.trim() : ""),
      e: importPlain(o.e) || importPlain(o.effect) || importPlain(o.effect_text),
      d: importPlain(o.d) || importPlain(o.desc) || importPlain(o.description),
      f: (o.f || o.is_fifth) ? 1 : 0,
      a: (o.a || o.is_oracle || o.oracle) ? 1 : 0,
      sp: (o.sp || o.is_special || o.special) ? 1 : 0,
      lv: Number(o.lv != null ? o.lv : o.learning_level) || 0,
    };
    if (o.mh || o.must_hit) row.mh = 1;
    const acc = Number(o.acc != null ? o.acc : o.accuracy);
    if (acc > 0) row.acc = acc;
    return row;
  }

  function pickImportedSpirit(raw, currentId) {
    let obj = raw;
    if (obj && !Array.isArray(obj) && typeof obj === "object") {
      if (obj.spirit && typeof obj.spirit === "object" && !Array.isArray(obj.spirit)) obj = obj.spirit;
      else if (obj.data && typeof obj.data === "object" && !Array.isArray(obj.data)) obj = obj.data;
    }
    if (Array.isArray(obj)) {
      const match = obj.find(x => x && typeof x === "object" && String(x.id != null ? x.id : x.k) === String(currentId));
      obj = match || (obj.length === 1 ? obj[0] : null);
    }
    return obj && typeof obj === "object" && !Array.isArray(obj) ? obj : null;
  }

  async function importSpiritData() {
    if (importingSpirit) return;
    const n = eff(ui.id);
    if (!n) return;
    const curId = String(n.id != null ? n.id : n.k);
    importingSpirit = true;
    try {
      let picked;
      try { picked = await M.pickJsonFile(); }
      catch (e) { importAlert("导入异常", "无法读取导入文件，未执行导入。", [String((e && e.message) || e)]); return; }
      if (!picked) return;
      const obj = pickImportedSpirit(picked.data, curId);
      if (!obj) { importAlert("导入异常", "导入文件格式异常，未执行导入。", ["文件中没有可识别的精灵数据"]); return; }

      const issues = [];
      const rid = importPlain(obj.id != null ? obj.id : obj.k);
      if (rid && rid !== curId) issues.push(`文件精灵编号 #${rid} 与当前精灵 #${curId} 不一致`);
      const name = importPlain(obj.name);
      const nameBad = importTextIssue(name, 24);
      if (nameBad) issues.push(`精灵名字异常：${nameBad}`);
      const rawSkills = Array.isArray(obj.skills) ? obj.skills : (Array.isArray(obj.skill_list) ? obj.skill_list : null);
      if (!rawSkills || !rawSkills.length) issues.push("技能列表为空或格式不正确");
      else if (rawSkills.length > 60) issues.push(`技能数量异常（${rawSkills.length} 个）`);
      else {
        const seen = new Set();
        rawSkills.forEach((s, i) => {
          const label = `第 ${i + 1} 个技能`;
          if (!s || typeof s !== "object" && typeof s !== "string") { issues.push(`${label}格式异常`); return; }
          const sn = typeof s === "string" ? s.trim() : (importPlain(s.n) || importPlain(s.name));
          const bad = importTextIssue(sn, 30);
          if (bad) { issues.push(`${label}名异常：${bad}`); return; }
          if (seen.has(sn)) issues.push(`${label}与前面的技能重名：${sn}`);
          seen.add(sn);
        });
      }
      if (issues.length) { importAlert("导入异常", `文件「${picked.name || "未命名"}」检测到异常，未执行导入：`, issues); return; }

      const skills = rawSkills.map(normalizeImportedSkill);
      const upd = { name: name.trim(), skills };
      ["attr", "soul_mark"].forEach(k => {
        const v = importPlain(obj[k]);
        if (v) upd[k] = v;
      });
      if (Array.isArray(obj.soulmarks) && obj.soulmarks.length) upd.soulmarks = obj.soulmarks;
      if (Array.isArray(obj.race) && obj.race.length) upd.race = obj.race;
      if (obj.base_stats && typeof obj.base_stats === "object" && !Array.isArray(obj.base_stats)) upd.base_stats = obj.base_stats;
      if (Array.isArray(obj.tags)) upd.tags = obj.tags.filter(x => typeof x === "string" && x.trim());

      const ok = await M.askConfirm("导入精灵资料",
        `用文件资料更新「${n.name}」（#${curId}）？名字：${name.trim()}，技能：${skills.length} 个。`, "导入");
      if (!ok) return;
      try {
        await M.importSpiritUpdate(curId, upd);
      } catch (e) {
        M.toast("资料已在本会话生效，但" + String((e && e.message) || e), 4200);
        return;
      }
      M.toast(`已导入精灵资料：${name.trim()}（${skills.length} 个技能）`, 3200);
      rerenderKeepScroll(M.parseHash());
    } finally {
      importingSpirit = false;
    }
  }

  /* ---------- 动作 ---------- */
  function openListByTag(kind, value) {
    const v = String(value == null ? "" : value).trim();
    if (!v) return;
    if (M.openListTagFilter) M.openListTagFilter(kind, v);
    M.navigate("/list");
  }
  M.on("role-tag-filter", btn => {
    if (ui.editing) return;
    openListByTag("role", btn && btn.dataset ? btn.dataset.v : "");
  });
  M.on("soul-tag-filter", btn => openListByTag("soul", btn && btn.dataset ? btn.dataset.v : ""));
  M.on("role-add-open", openRolePicker);
  M.on("role-remove", btn => {
    if (!ui.editing) return;
    const kind = btn.dataset.kind, v = btn.dataset.v;
    const split = roleSplitOf(eff(ui.id));
    if (kind === "cls") split.classes = split.classes.filter(x => x !== v);
    else split.roles = split.roles.filter(x => x !== v);
    patchEdit({ classes: split.classes, roles: split.roles });
    saveEditSoon(120);
    refreshRoleCard();
  });
  M.on("role-pick-toggle", btn => toggleRoleValue(btn.dataset.kind, btn.dataset.v));
  M.on("role-pick-custom-open", () => { rolePick.customOpen = true; paintRolePicker(); });
  M.on("role-pick-custom-cancel", () => { rolePick.customOpen = false; paintRolePicker(); });
  M.on("role-pick-custom-save", () => saveCustomRole(($("#roleCustomInput") || {}).value));
  M.on("edit-key-skill", btn => toggleKeySkill(btn && btn.dataset ? btn.dataset.name : ""));
  M.on("edit-rating-preset", btn => {
    if (!ui.editing) return;
    const v = btn.dataset.v;
    const cur = String((eff(ui.id) || {}).rating || "").trim();
    // 再点一次已选星级即清空评级；选另一档则覆盖。
    setRating(cur === v ? "" : v);
  });
  M.on("spirit-toggle-pvp", togglePvpMembership);
  M.on("spirit-toggle-owned", btn => toggleOwnedSpirit(btn));
  M.on("spirit-import-json", importSpiritData);
  M.on("spirit-export-zip", async () => {
    const n = eff(ui.id);
    if (!n) return;
    try {
      await exportSpiritZip(n);
    } catch (e) {
      M.toast("导出失败：" + ((e && e.message) || e), 3600);
    }
  });
  document.addEventListener("input", e => {
    if (!ui.editing) return;
    const t = e.target;
    if (!t) return;
    if (t.id === "editNote") {
      patchEdit({ note: String(t.value || "") });
      saveEditSoon(500);
    }
  });
  M.on("term-cycle", () => {
    const i = TERM_ORDER.indexOf(ui.mode);
    ui.mode = TERM_ORDER[(i >= 0 ? i + 1 : 0) % TERM_ORDER.length];
    ui.modePicked = true;
    const n = eff(ui.id);
    const box = document.querySelector("#soulText");
    if (box && n) {
      const y = window.scrollY;
      box.closest(".sec").outerHTML = soulHtml(n);
      const restore = () => { if (Math.abs(window.scrollY - y) > .5) window.scrollTo(0, y); };
      restore();
      requestAnimationFrame(restore);
    }
    // 重新绑定事件由内联 data-act 走全局委托
  });
  M.on("key-toggle", () => {
    if (ui.editing) return;
    ui.keyOnly = !ui.keyOnly;
    try { localStorage.setItem(M.LS.keyOnly, ui.keyOnly ? "1" : "0"); } catch (e) { }
    const box = $("#skillList");
    if (box) box.classList.toggle("onlykey", ui.keyOnly);
    const btn = document.querySelector('[data-act="key-toggle"]');
    if (btn) { btn.classList.toggle("on", ui.keyOnly); btn.setAttribute("aria-checked", String(ui.keyOnly)); }
  });
  function repaintSoul() {
    const n = eff(ui.id);
    if (!n) return;
    const box = $("#soulText") || document.querySelector(".soultext");
    if (box) box.closest(".sec").outerHTML = soulHtml(n);
  }
  M.on("soul-boss-seg", btn => {
    if (!ui.editing) return;
    const n = eff(ui.id);
    if (!n) return;
    const sv = soulViewOf(n);
    const i = Number(btn.dataset.i || 0);
    const sg = sv.parsed.segs[i];
    if (!sg) return;
    const base = sg.partial ? 2 : bossBase(sg, sv.parsed);
    M.toggleBossSeg(n, sv.chosen || null, sg.text, base);
    repaintSoul();
  });
  M.on("effect-code", btn => openEffectSheet(btn.dataset.code));
  M.on("effect-retry", () => {
    if (typeof M.retryEffects === "function") M.retryEffects();
    const key = effectStack[effectStack.length - 1];
    if (key) showEffect(key);
  });
  M.on("effect-owner", btn => openEffectOwner(btn.dataset.id));
  M.on("soul-term", btn => showTermView(btn.dataset.term, btn.dataset.mode));
  M.on("soul-boost", toggleSoulBoost);
  M.on("race-mark", btn => toggleRaceMark(btn && btn.dataset ? btn.dataset.stat : ""));
  M.on("sys-add", () => { if (ui.editing) openSystemAdd(); });
  M.on("sys-add-one", btn => { if (ui.editing) addToSystem(btn.dataset.key); });
  M.on("pick-add", btn => { if (ui.editing) openPickAdd(btn.dataset.kind); });
  M.on("pick-add-one", btn => { if (ui.editing) addOne(btn.dataset.kind, btn.dataset.id); });
  M.on("pick-filter", btn => {
    if (!pickUi.render || !pickUi.flt) return;
    M.openSectionFilter(btn && btn.dataset ? btn.dataset.section : "", pickUi.flt, {
      title: pickUi.kind === "role" ? "筛选相似定位精灵" : "筛选对策卡",
      nodes: (pickUi.pool && pickUi.pool()) || [],
      onApply: pickUi.render,
    });
  });
  M.on("pick-sort", () => {
    const f = pickUi.flt;
    if (!f) return;
    f.order = f.order === "asc" ? "desc" : "asc";
    if (pickUi.render) pickUi.render();
  });
  M.on("pick-expert", () => {
    const f = pickUi.flt;
    if (!f) return;
    f.expert = f.expert === "no" ? "" : "no";
    if (pickUi.render) pickUi.render();
  });
  M.on("pick-reset", () => {
    const f = pickUi.flt;
    if (!f) return;
    f.attrs = []; f.roles = []; f.soul = []; f.soulText = ""; f.soulMode = "any"; f.peak = ""; f.expert = ""; f.cost = ""; f.order = "desc";
    if (pickUi.render) pickUi.render();
  });
  M.on("fifth-step", btn => {
    const n = eff(ui.id);
    if (!n) return;
    const rows = M.fifthsOf(n);
    if (rows.length < 2) return;
    const cur = fifthIndex(n, rows);
    const step = Number(btn.dataset.step) || 1;
    fifthPick[String(n.id)] = (cur + step + rows.length) % rows.length;
    const box = document.querySelector(".sec.fifths");
    if (box) box.outerHTML = fifthHtml(n);
  });
  M.on("pick-open", btn => {
    const kind = btn.dataset.kind, id = btn.dataset.id;
    const n = eff(id);
    if (!n) return;
    if (!ui.editing) {
      M.navigate("/spirit/" + encodeURIComponent(id));
      return;
    }
    const pickerNote = pickMemberNote(kind, id).trim();
    M.openSheet({
      title: n.name,
      body: `<div class="picklist">
        <button class="pick" type="button" data-act="pick-note-edit" data-kind="${kind}" data-id="${esc(id)}"><span class="nm">编辑备注</span><span class="go">${pickerNote ? "修改" : "添加"}</span></button>
        <button class="pick" type="button" data-act="pick-view" data-id="${esc(id)}"><span class="nm">查看详情</span><span class="go">打开</span></button>
        <button class="pick" type="button" data-act="pick-remove" data-kind="${kind}" data-id="${esc(id)}"><span class="nm" style="color:var(--red)">移出本组</span></button>
      </div>`,
      foot: `<button class="btn block ghost" type="button" data-act="sheet-close">取消</button>`,
    });
  });
  M.on("pick-view", btn => { const id = btn.dataset.id; M.closeSheet(); M.navigate("/spirit/" + encodeURIComponent(id)); });
  M.on("pick-note-edit", btn => { if (ui.editing) openPickNote(btn.dataset.kind, btn.dataset.id); });
  M.on("pick-note-save", btn => {
    if (!ui.editing) return;
    const ta = $("#pickNoteInput");
    if (!ta) return;
    savePickMemberNote(btn.dataset.kind, btn.dataset.id, ta.value);
  });
  M.on("lineup-open", btn => { M.navigate("/lineup/" + encodeURIComponent(btn.dataset.id)); });
  // 详情立绘可能已回退到远端地址：大图沿用当前真正显示出来的地址，避免再打开一次裂图。
  M.on("hero-zoom", el => {
    const img = el.querySelector(".art");
    const shown = img && img.complete && img.naturalWidth ? (img.getAttribute("src") || "") : "";
    const base = el.dataset.src || "";
    const fb = el.dataset.fb || "";
    openZoom(shown || base, el.dataset.name, shown && shown !== base ? "" : fb);
  });
  M.on("sys-open", btn => { M.navigate("/system/" + encodeURIComponent(btn.dataset.key)); });
  M.on("pick-remove", btn => { if (ui.editing) removeOne(btn.dataset.kind, btn.dataset.id); });
  // 卡片角标 × ：编辑模式下直接移出本组（先确认，避免误触）
  M.on("pick-del", async btn => {
    if (!ui.editing) return;
    const kind = btn.dataset.kind, id = btn.dataset.id;
    const n = eff(id);
    const ok = await M.askConfirm(kind === "role" ? "移出相似定位" : "移出对策卡",
      `把「${(n && n.name) || id}」移出本组？`, "移出");
    if (ok) removeOne(kind, id);
  });

  M.onLeave((from, to) => {
    if (!/^\/spirit\//.test(from)) return;
    flushEditNow();
    closeNoteBubble();
    if (/^\/spirit\//.test(to)) return;
    ui.editing = false;
    M.state.inlineEdit = "";
    rolePick.customOpen = false;
    document.body.classList.remove("detail-editing");
  });

  M.openEditor = toggleEdit;
  bindNotePress();
  bindOnlineRetry();
  document.addEventListener("load", e => {
    const t = e.target;
    if (t && t.tagName === "IMG" && t.classList && t.classList.contains("art")) {
      t.classList.add("loaded");
      const wrap = t.closest(".hrart");
      if (wrap) wrap.classList.add("art-loaded");
    }
  }, true);
  M.route(/^\/spirit\/.+$/, page);
})();
