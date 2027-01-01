/* 共享层：属性筛选、名词词条、画布几何与用户偏好。
   页面脚本只消费这里的结果，不在各自 IIFE 里重复维护同一套口径。 */
(function () {
  "use strict";
  const M = window.M;
  const { esc } = M;

  const BASE_ATTRS = window.SpiritDomain.BASE_ATTRS.slice();
  const ATTR_SORTED = BASE_ATTRS.slice().sort((a, b) => b.length - a.length);
  const ALL_ATTR = "__all";
  // 图鉴排序键 → chip 文案；键名与 page-list.js 的排序谓词一一对应。
  const SORT_KEY_LABEL = { id: "序号", rating: "评级", race: "种族值", speed: "速度" };
  // 素材前缀统一由 core 从数据注入，这里不再重复写死仓库目录。
  function assetPrefix() { return M.ASSET_PREFIX || ""; }
  // 选精灵网格的列数（隐藏库 / 相似定位 / 更新资料共用）。
  function pickCols() { return innerWidth <= 340 ? 4 : 5; }

  /* 单属性词表与排序表会随运行时知识层动态扩充（官方新增单属性/组合属性时无需重打包），
     这里始终原地修改数组，保证解构了 ATTR_SORTED / BASE_ATTRS 的页面同步生效。 */
  let attrListRev = -1;
  function syncAttrLists() {
    const rev = (M.knowledgeAttrRev && M.knowledgeAttrRev()) || 0;
    const extra = (M.knowledgeElementTypes && M.knowledgeElementTypes()) || [];
    if (attrListRev === rev && !extra.some(x => !BASE_ATTRS.includes(x))) return;
    extra.forEach(name => {
      const n = String(name || "").replace(/[\s·・/、,，+]+/g, "");
      if (n && !BASE_ATTRS.includes(n)) BASE_ATTRS.push(n);
    });
    ATTR_SORTED.splice(0, ATTR_SORTED.length, ...BASE_ATTRS.slice().sort((a, b) => b.length - a.length));
    attrListRev = rev;
  }

  function attrKeyOf(name) {
    return String(name || "").replace(/[\s·・/、,，+]+/g, "");
  }

  /* 属性图标编号：只按精确属性键查 attr_types（单属性键或完整组合键），
     查不到就返回 0 交给上层兜底，绝不靠字符串前缀猜测出一个错误的单属性图标。
     参数可传属性名字符串，或属性筛选用的名称数组（自动尝试两种先后顺序的组合键）。 */
  function attrIconIdOf(nameOrParts) {
    if (/属性/.test(attrKeyOf(Array.isArray(nameOrParts) ? nameOrParts.join("") : nameOrParts))) return 0;
    const map = (M.DATA && M.DATA.attr_types) || {};
    const candidates = [];
    if (Array.isArray(nameOrParts)) {
      const parts = nameOrParts.map(v => attrKeyOf(v)).filter(Boolean).slice(0, 2);
      if (parts.length === 1) candidates.push(parts[0]);
      if (parts.length === 2) candidates.push(parts[0] + parts[1], parts[1] + parts[0]);
    } else {
      const key = attrKeyOf(nameOrParts);
      if (key) candidates.push(key);
    }
    for (const k of candidates) {
      const id = Number(map[k]) || 0;
      if (id) return id;
    }
    return 0;
  }
  function attrIconLocalOrBundle(id) {
    const cached = (M.attrIconLocalPath && M.attrIconLocalPath(id)) || "";
    return cached || (assetPrefix() + "seerapi/pettype/" + id + ".png");
  }
  function attrIconFb(nameOrId) {
    const id = Number(nameOrId) || attrIconIdOf(nameOrId);
    return id && M.remoteAsset ? M.remoteAsset("pettype", id) : "";
  }

  function attrIcon(name) {
    const id = attrIconIdOf(name);
    if (!id) return "";
    const src = attrIconLocalOrBundle(id);
    const fb = M.remoteAsset ? M.remoteAsset("pettype", id) : "";
    return `<img class="fic" src="${esc(src)}"${fb ? ` data-fb="${esc(fb)}"` : ""} alt="${esc(String(name || "").trim().slice(0, 1))}" data-alt="${esc(String(name || "").trim().slice(0, 1))}">`;
  }

  /* 属性图标：先按整串找双属性组合图，找不到退最长的单属性，最后才放弃。 */
  function attrIconSrc(name) {
    const key = attrKeyOf(name);
    if (!key) return "";
    const prefix = assetPrefix();
    if (/属性/.test(key)) return prefix + "seerapi/pettype/prop.png";
    const id = attrIconIdOf(name);
    return id ? attrIconLocalOrBundle(id) : "";
  }

  function isAttrSkill(sk) { return /属性/.test(String((sk && sk.cat) || "")); }

  /* 技能图标与属性图标是同一套：属性技能用 prop 图，攻击技能用（双/单）属性图。 */

  /* 精灵头像/立绘统一出口：带远端兜底地址，图片 404 时先换远端再落首字占位。 */
  function avatarImg(n, opt) {
    const o = opt || {};
    const src = M.avatarOf(n);
    if (!src) return "";
    const fb = M.remoteOf(n, "avatar");
    const alt = o.alt || "";
    return `<img${o.cls ? ` class="${esc(o.cls)}"` : ""} src="${esc(src)}"${fb ? ` data-fb="${esc(fb)}"` : ""} alt="${esc(alt)}" data-alt="${esc(alt)}" loading="lazy">`;
  }

  function skillIconSrc(sk) {
    const prefix = assetPrefix();
    if (isAttrSkill(sk)) return prefix + "seerapi/pettype/prop.png";
    return attrIconSrc(sk && sk.t) || attrIconSrc(sk && sk.cat);
  }

  function skillIcon(sk, cls) {
    const src = skillIconSrc(sk);
    const fb = isAttrSkill(sk) ? "" : (attrIconFb(sk && sk.t) || attrIconFb(sk && sk.cat));
    const name = String((sk && sk.n) || "技能");
    const inner = src
      ? `<img src="${esc(src)}"${fb ? ` data-fb="${esc(fb)}"` : ""} alt="${esc(name)}" loading="lazy" data-err="remove">`
      : `<span class="ph">${esc((isAttrSkill(sk) ? "属" : String((sk && sk.cat) || "技")).slice(0, 1))}</span>`;
    return `<span class="${esc(cls || "skic")}">${inner}</span>`;
  }

  /* 查看技能时的属性位：属性技能出 prop 图；双属性直接出组合图，单属性出元素图。
     14：技能类型（物理/特殊/属性）不出文字，属性只用图标。 */
  function attrSlotIcon(name) {
    const src = attrIconSrc(name);
    const fb = attrIconFb(name);
    return src ? `<img class="attr-ic" src="${esc(src)}"${fb ? ` data-fb="${esc(fb)}"` : ""} alt="" loading="lazy" data-err="remove">` : "";
  }
  function skillAttrIcons(sk) {
    if (!sk) return "";
    return attrSlotIcon(isAttrSkill(sk) ? "属性" : String(sk.t || ""));
  }

  /* 图鉴 ban / 专家禁 / 竞技点：列表、详情、选择器共用同一套图标。 */
  /* 禁止标：圆环由徽章自身的红色圆边框绘制，SVG 里只画一条斜杠。
     顶栏、图鉴卡、阵容主位/替补徽章全部用这一套，外径和 ban2/ban3 完全一致。 */
  const BAN_SVG = '<svg class="banico" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20 20 4" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></svg>';
  const BAN_NUM = { ban: 1, ban2: 2, ban3: 3 };
  const PEAK_LABEL = { ban: "禁止", ban2: "2ban", ban3: "3ban", none: "无标记", expert: "专家禁" };
  function peakStatesOf(n) {
    const p = M.peakOf && n ? M.peakOf(n.id) : null;
    return (p && p.states) || [];
  }
  function peakBadges(n, opt) {
    const o = opt || {};
    const states = peakStatesOf(n);
    const p = M.peakOf && n ? M.peakOf(n.id) : null;
    const cost = M.num(p && p.cost);
    const banKey = ["ban3", "ban2", "ban"].find(k => states.includes(k));
    const num = BAN_NUM[banKey];
    const ban = num
      ? `<i class="pk ban b${num}" title="${esc(PEAK_LABEL[banKey] || "")}">${num === 1 ? BAN_SVG : num}</i>` : "";
    const expert = states.includes("expert") ? '<i class="pk ex" title="专家禁">专家</i>' : "";
    const costTag = cost ? `<i class="cost" title="竞技点 ${cost}"><b>${cost}</b></i>` : "";
    if (!ban && !expert && !costTag) return "";
    // 6. 三个徽章位始终保留：缺哪一项就空着，其余徽章不挪位（顶栏 / 图鉴卡 / 阵容位共用同一套三栏结构）
    if (o.flat) return `<span class="pkbadges"><span class="pkzone l">${ban}</span><span class="pkzone c">${expert}</span><span class="pkzone r">${costTag}</span></span>`;
    return `<span class="pktags${o.cls ? " " + esc(o.cls) : ""}"><span class="pkzone l">${ban}</span><span class="pkzone c">${expert}</span><span class="pkzone r">${costTag}</span></span>`;
  }

  function toggleAttr(selected, v) {
    if (v === ALL_ATTR) { selected.clear(); return; }
    if (selected.has(v)) selected.delete(v);
    else {
      selected.add(v);
      while (selected.size > 2) selected.delete(selected.values().next().value);
    }
  }

  function roleOptions(nodes) {
    const count = new Map();
    (nodes || []).forEach(n => [...(n.classes || []), ...(n.roles || [])].forEach(v => {
      const s = String(v || "").trim();
      if (s) count.set(s, (count.get(s) || 0) + 1);
    }));
    const classes = (M.ROLE_CLASSES || []).filter(v => count.has(v));
    const custom = [...count.keys()].filter(v => !M.ROLE_CLASS_SET.has(v))
      .sort((a, b) => count.get(b) - count.get(a));
    return { classes, custom };
  }
  function costOptions(nodes) {
    const set = new Set([0]);
    (nodes || []).forEach(n => {
      const c = M.num(((M.peakOf && M.peakOf(n.id)) || {}).cost);
      if (c) set.add(c);
    });
    return [...set].sort((a, b) => a - b);
  }
  function soulTagOptions(nodes) {
    const count = new Map();
    const seen = new Set();
    const add = (key, tags) => {
      const k = String(key == null ? "" : key);
      if (!k || seen.has(k)) return;
      seen.add(k);
      (tags || []).forEach(t => count.set(t, (count.get(t) || 0) + 1));
    };
    const table = (M.DATA && M.DATA.soul_tags) || {};
    const nodeMap = new Map();
    (nodes || []).forEach(n => {
      const k = String(n && (n.id != null ? n.id : n.k));
      if (k) nodeMap.set(k, n);
    });
    Object.keys(table).forEach(k => {
      const n = nodeMap.get(k) || (M.eff ? M.eff(k) : null) || { id: k, k };
      add(k, M.soulTagsOf ? M.soulTagsOf(n) : table[k]);
    });
    (nodes || []).forEach(n => {
      const k = String(n && (n.id != null ? n.id : n.k));
      if (k && !seen.has(k)) add(k, M.soulTagsOf ? M.soulTagsOf(n) : (n.tags || []));
    });
    return { count, tags: [...count.keys()].sort((a, b) => count.get(b) - count.get(a)) };
  }

  /* 统一筛选页：图鉴首页、隐藏库添加、阵容选人、相似定位、体系选人共用同一套。
     values: { attrs:Set, roles:Set, soul:Set, peak:"", cost:"", strict:bool } */
  function openFilterSheet(cfg) {
    const o = cfg || {};
    const sections = o.sections || ["attr"];
    const src = o.values || {};
    const tmp = {
      attrs: new Set(src.attrs || []), roles: new Set(src.roles || []), soul: new Set(src.soul || []),
      soulText: String(src.soulText || ""), soulMode: (src.soulMode === "all" || src.soulMode === "only") ? src.soulMode : "any",
      peak: src.peak || "", cost: src.cost || "", strict: !!src.strict,
    };
    const nodes = o.nodes || [];
    const roles = roleOptions(nodes);
    const costs = costOptions(nodes);
    const soul = soulTagOptions(nodes);
    const roleCard = (label, list, hint) => `<section class="fgroup rolecard">
      <h4>${label}</h4>${hint ? `<div class="rolehint">${hint}</div>` : ""}
      <div class="fgrid">${list.map(r => `<button class="fchip${tmp.roles.has(r) ? " on" : ""}" type="button" data-f="role" data-v="${esc(r)}">${esc(r)}</button>`).join("") || `<span class="roleempty">暂无</span>`}</div>
    </section>`;
    let body = "";
    if (sections.includes("attr")) body += attrFilterBody(tmp.attrs, tmp.strict);
    if (sections.includes("role")) body += roleCard("定位", roles.classes) + roleCard("自定义定位", roles.custom, "不在标准分类里的标签");
    if (sections.includes("peak")) body += `<div class="fgroup"><h4>ban 标记</h4><div class="fgrid">
      ${[["ban", "禁止"], ["ban2", "2ban"], ["ban3", "3ban"], ["none", "无标记"]]
        .map(([v, l]) => `<button class="fchip${tmp.peak === v ? " on" : ""}" type="button" data-f="peak" data-v="${v}">${l}</button>`).join("")}
      </div></div>`;
    if (sections.includes("cost")) body += `<div class="fgroup"><h4>点数（竞技点）</h4><div class="fgrid">
      ${costs.map(c => `<button class="fchip${tmp.cost === String(c) ? " on" : ""}" type="button" data-f="cost" data-v="${c}">${c}</button>`).join("")}
      </div><div class="rolehint">0 表示这只精灵没有竞技点数。</div></div>`;
    if (sections.includes("soul")) body += `<div class="fgroup"><h4>魂印文字</h4>
      <div class="searchbox fsoulsearch">${M.ICONS.search}<input id="fltSoulText" type="search" autocomplete="off" enterkeyhint="search"
        placeholder="输入文字，搜索魂印文本中含有相同文字的精灵" value="${esc(tmp.soulText)}"></div></div>
      <div class="fgroup"><h4>魂印标签</h4><div class="fgrid">
      ${soul.tags.map(t => `<button class="fchip${tmp.soul.has(t) ? " on" : ""}" type="button" data-f="soul" data-v="${esc(t)}">${esc(t)}</button>`).join("") || `<span class="roleempty">暂无</span>`}
      </div></div>
      <div class="fgroup"><h4>标签匹配方式</h4><div class="fgrid">
      ${[["any", "任一命中"], ["all", "都包含"], ["only", "只包含标签"]]
        .map(([v, l]) => `<button class="fchip${tmp.soulMode === v ? " on" : ""}" type="button" data-f="soulMode" data-v="${v}">${l}</button>`).join("")}
      </div><div class="rolehint">多选标签时生效：任一命中＝包含任意一个；都包含＝同时包含全部所选标签；只包含标签＝魂印标签与所选标签完全一致。</div></div>`;

    const paintChips = root => {
      // 4. 只选中一个属性时，所有能和它组成双属性的「另一个属性」边框变亮；
      //    开启设置开关后，这些属性图标直接换成「当前属性+它」的双属性组合图标。
      const one = tmp.attrs.size === 1 ? [...tmp.attrs][0] : "";
      const mates = one ? dualPartnersOf(one) : new Set();
      const comboOn = getAttrComboIcon();
      root.querySelectorAll('[data-f="attr"]').forEach(x => {
        const v = x.dataset.v;
        const on = v === ALL_ATTR ? !tmp.attrs.size : tmp.attrs.has(v);
        const mate = v !== ALL_ATTR && !on && mates.has(v);
        x.classList.toggle("on", on);
        x.classList.toggle("mate", mate);
        if (v === ALL_ATTR) return;
        const iconName = (comboOn && mate) ? (attrComboKey([one, v]) || v) : v;
        const img = x.querySelector(".fic");
        if (!img) return;
        const cur = img.dataset.ico || v;
        if (cur === iconName) return;
        img.outerHTML = attrIcon(iconName);
        const nextImg = x.querySelector(".fic");
        if (nextImg) nextImg.dataset.ico = iconName;
      });
    };

    M.openSheet({
      title: o.title || "筛选",
      body,
      foot: `<button class="btn block ghost" type="button" data-act="flt-reset">重置</button>
             <button class="btn block primary" type="button" data-act="flt-apply">查看结果</button>`,
      onMount(el) {
        if (sections.includes("attr")) paintChips(el);
        el.onclick = e => {
          const b = e.target.closest("[data-f]");
          if (!b) return;
          const f = b.dataset.f, v = b.dataset.v;
          if (f === "attrStrict") {
            tmp.strict = !tmp.strict;
            paintAttrSwitch(el, tmp.strict);
          } else if (f === "attr") {
            toggleAttr(tmp.attrs, v);
            paintChips(el);
          } else if (f === "role") {
            if (tmp.roles.has(v)) tmp.roles.delete(v); else tmp.roles.add(v);
            b.classList.toggle("on", tmp.roles.has(v));
          } else if (f === "soul") {
            if (tmp.soul.has(v)) tmp.soul.delete(v); else tmp.soul.add(v);
            b.classList.toggle("on", tmp.soul.has(v));
          } else if (f === "soulMode") {
            tmp.soulMode = v === "all" || v === "only" ? v : "any";
            el.querySelectorAll('[data-f="soulMode"]').forEach(x => x.classList.toggle("on", x.dataset.v === tmp.soulMode));
          } else if (f === "cost") {
            tmp.cost = tmp.cost === v ? "" : v;
            el.querySelectorAll('[data-f="cost"]').forEach(x => x.classList.toggle("on", x.dataset.v === tmp.cost));
          } else if (f === "peak") {
            tmp.peak = tmp.peak === v ? "" : v;
            el.querySelectorAll('[data-f="peak"]').forEach(x => x.classList.toggle("on", x.dataset.v === tmp.peak));
          }
        };
        const reset = document.querySelector('[data-act="flt-reset"]');
        const apply = document.querySelector('[data-act="flt-apply"]');
        const soulInput = el.querySelector("#fltSoulText");
        if (soulInput) soulInput.addEventListener("input", () => { tmp.soulText = soulInput.value; });
        if (reset) reset.onclick = () => {
          tmp.attrs.clear(); tmp.roles.clear(); tmp.soul.clear(); tmp.soulText = ""; tmp.soulMode = "any"; tmp.peak = ""; tmp.cost = "";
          if (soulInput) soulInput.value = "";
          paintChips(el);
          // 重置后属性「全部」由 paintChips 重新点亮，其他分组的选中态单独清掉，
          // 不能统一扫 .fchip.on，否则会把「全部」的高亮也一起抹掉。
          el.querySelectorAll('[data-f="role"].on,[data-f="soul"].on,[data-f="cost"].on,[data-f="peak"].on')
            .forEach(x => x.classList.remove("on"));
          el.querySelectorAll('[data-f="soulMode"]').forEach(x => x.classList.toggle("on", x.dataset.v === "any"));
        };
        if (apply) apply.onclick = () => {
          if (soulInput) tmp.soulText = soulInput.value;
          if (o.beforeApply) o.beforeApply(tmp);
          if (o.values) {
            o.values.attrs = [...tmp.attrs];
            o.values.roles = [...tmp.roles];
            o.values.soul = [...tmp.soul];
            o.values.soulText = tmp.soulText.trim();
            o.values.soulMode = tmp.soulMode;
            o.values.peak = tmp.peak;
            o.values.cost = tmp.cost;
            o.values.strict = tmp.strict;
          }
          if (sections.includes("attr")) M.prefs.setAttrStrict(tmp.strict);
          M.closeSheet();
          if (o.onApply) o.onApply(tmp);
        };
      },
    });
  }

  function attrComboKey(names) {
    const parts = (names || []).map(v => String(v || "").trim()).filter(Boolean).slice(0, 2);
    if (!parts.length) return "";
    const types = (M.DATA && M.DATA.attr_types) || {};
    if (parts.length === 1) return types[parts[0]] ? parts[0] : "";
    return [parts[0] + parts[1], parts[1] + parts[0]].find(k => types[k]) || "";
  }

  /* 属性筛选 chip：与 attrIcon / attrSlotIcon 共用同一个 attrIconIdOf 与图标地址解析。 */
  function attrChipContent(names) {
    const parts = Array.from(names || []).map(v => String(v || "").trim()).filter(Boolean).slice(0, 2);
    if (!parts.length) return "属性";
    const id = attrIconIdOf(parts);
    const fb = id ? attrIconFb(id) : "";
    return id
      ? `<img class="chipic" src="${esc(attrIconLocalOrBundle(id))}"${fb ? ` data-fb="${esc(fb)}"` : ""} alt="" loading="lazy" data-err="remove">`
      : `<span class="chipnone">暂无</span>`;
  }

  function attrSwitchHtml(on, act) {
    return `<div class="fswitch${on ? " on" : ""}" data-f="attrStrict"${act || ""}>
      <span class="lab">包含该属性</span>
      <button class="attrsw" type="button" role="switch" aria-checked="${!!on}" aria-label="切换属性筛选口径"><i></i></button>
      <span class="lab">只包含该属性</span>
    </div>`;
  }

  function paintAttrSwitch(root, on) {
    (root || document).querySelectorAll('.fswitch[data-f="attrStrict"]').forEach(sw => {
      sw.classList.toggle("on", !!on);
      const btn = sw.querySelector(".attrsw");
      if (btn) btn.setAttribute("aria-checked", String(!!on));
    });
  }

  /* 4. 与该属性组成过双属性的「另一个属性」集合（如 草 → 超能/战斗/暗影/机械/远古）。 */
  function dualPartnersOf(attr) {
    syncAttrLists();
    const out = new Set();
    const a = String(attr || "");
    if (!a) return out;
    Object.keys((M.DATA && M.DATA.attr_types) || {}).forEach(k => {
      if (k.length <= a.length) return;
      let rest = "";
      if (k.startsWith(a)) rest = k.slice(a.length);
      else if (k.endsWith(a)) rest = k.slice(0, k.length - a.length);
      else return;
      if (rest && rest !== a && BASE_ATTRS.includes(rest)) out.add(rest);
    });
    return out;
  }

  function attrFilterBody(selected, strict, action, actAttr) {
    syncAttrLists();
    const allOn = !selected.size;
    const attr = actAttr || "data-act";
    const act = action ? ` ${attr}="${action}-v"` : "";
    const strictAct = action ? ` ${attr}="${action}-strict"` : "";
    const one = selected.size === 1 ? [...selected][0] : "";
    const mates = one ? dualPartnersOf(one) : new Set();
    return `<div class="fgroup"><h4>属性（最多 2 个）</h4>
      ${attrSwitchHtml(strict, strictAct)}
            <div class="fgrid attrgrid">
        <button class="fchip hasic${allOn ? " on" : ""}" type="button" data-f="attr" data-v="${ALL_ATTR}" aria-label="全部属性，不筛选"${act}>
          <span class="allfic" aria-hidden="true">${["草", "水", "火", "电"].map(attrIcon).join("")}</span><span>全部</span>
        </button>
        ${BASE_ATTRS.map(a => `<button class="fchip hasic${selected.has(a) ? " on" : mates.has(a) ? " mate" : ""}" type="button" data-f="attr" data-v="${a}"${act}>${attrIcon(a)}<span>${a}</span></button>`).join("")}
      </div></div>`;
  }


  const ATTR_STRICT_KEY = () => M.LS.attrStrict;
  function getAttrStrict() {
    try { return localStorage.getItem(ATTR_STRICT_KEY()) === "1"; } catch (e) { return false; }
  }
  function setAttrStrict(on) {
    try { localStorage.setItem(ATTR_STRICT_KEY(), on ? "1" : "0"); } catch (e) { }
  }
  // 属性筛选：选中单个属性后，可与之组合成双属性的其它属性是否直接显示双属性组合图标（默认开启）
  function getAttrComboIcon() {
    try { return localStorage.getItem(M.LS.attrComboIcon) !== "0"; } catch (e) { return true; }
  }
  function setAttrComboIcon(on) {
    try { localStorage.setItem(M.LS.attrComboIcon, on ? "1" : "0"); } catch (e) { }
  }

  function termInfo(name) {
    const raw = (M.termList() || {})[String(name || "")];
    let desc = "", cat = "";
    if (Array.isArray(raw)) {
      desc = raw[0] || "";
      cat = raw[2] || raw[1] || "";
    } else if (typeof raw === "string") {
      desc = raw;
    } else if (raw && typeof raw === "object") {
      desc = raw.d || raw.desc || raw.description || "";
      cat = raw.c || raw.cat || "";
    }
    return { desc: String(desc || ""), cat: (M.TERM_CATS && M.TERM_CATS[cat]) || "" };
  }

  function stripLinkNotes(text) {
    const lines = String(text || "").replace(/\r\n?/g, "\n").split("\n");
    const out = [];
    let skipping = false;
    for (const line of lines) {
      const t = line.trim();
      if (/^【连线备注】/.test(t)) { skipping = true; continue; }
      if (skipping) {
        if (/^【[^】]+】\s*$/.test(t) || /^#{1,6}\s+/.test(t)) skipping = false;
        else continue;
      }
      out.push(line);
    }
    return out.join("\n").trim();
  }

  /* 桌面画布的数据外框与备注高度；编辑器、只读画布共用同一口径。 */
  const CANVAS_SIZE = { pet: [96, 110], term: [112, 48], skill: [140, 54], note: [144, 0] };
  function noteDataHeight(text) {
    return 40 + Math.min(4, String(text || "").split(/\r?\n/).length) * 13;
  }
  function canvasFrameOf(c) {
    const xs = [], ys = [], xe = [], ye = [];
    const add = (x, y, w, h) => {
      if (!Number.isFinite(Number(x)) || !Number.isFinite(Number(y))) return;
      xs.push(Number(x)); ys.push(Number(y));
      xe.push(Number(x) + w); ye.push(Number(y) + h);
    };
    ((c && c.nodes) || []).forEach(n => add(n.x, n.y, CANVAS_SIZE.pet[0], CANVAS_SIZE.pet[1]));
    ((c && c.notes) || []).forEach(n => add(n.x, n.y, CANVAS_SIZE.note[0], noteDataHeight(n.text || n.note)));
    ((c && c.terms) || []).forEach(t => add(t.x, t.y, CANVAS_SIZE.term[0], CANVAS_SIZE.term[1]));
    ((c && c.skills) || []).forEach(s => add(s.x, s.y, CANVAS_SIZE.skill[0], CANVAS_SIZE.skill[1]));
    if (!xs.length) return null;
    const minX = Math.min(...xs) - 10, minY = Math.min(...ys) - 10;
    return { minX, minY, w: Math.max(1, Math.max(...xe) - minX + 10), h: Math.max(1, Math.max(...ye) - minY + 10) };
  }

  /* 体系只读画布与图鉴「所属体系」缩略预览共用同一套布局口径：
     同一份节点外框、同一套 board 归一化坐标、同一套备注尺寸与连线路径，
     避免缩略图画布自己再算一遍导致预览和实际布局对不上。 */
  const CANVAS_LAYOUT = {
    PET_W: 64, PET_H: 94, SK_W: 136, SK_H: 56, SK_H_SUB: 72, TM_W: 146, TM_H: 78,
    NOTE_W: 134, BOARD_RATIO: 1.7, PAD: 14, REF_W: 360, ROW_GAP: 32, ROUTE_CLEAR: 7,
  };
  const CANVAS_FONT = '14.5px -apple-system,BlinkMacSystemFont,"PingFang SC","Noto Sans SC","Microsoft YaHei",system-ui,sans-serif';
  let _measureCtx = null;
  function canvasTextWidth(text, font) {
    try {
      if (typeof document !== "undefined") {
        if (!_measureCtx) _measureCtx = document.createElement("canvas").getContext("2d");
        if (_measureCtx) {
          _measureCtx.font = font || CANVAS_FONT;
          return _measureCtx.measureText(String(text || "")).width;
        }
      }
    } catch (e) { }
    return [...String(text || "")].reduce((a, ch) => a + (ch.charCodeAt(0) > 255 ? 14.5 : 7.5), 0);
  }
  function canvasFontLevel() {
    let raw = null;
    try { raw = localStorage.getItem(M.LS.canvasFont); } catch (e) { }
    if (raw === null || raw === "") return 1;
    const n = Number(raw);
    return Number.isFinite(n) ? Math.min(3, Math.max(0, Math.round(n))) : 1;
  }
  function canvasLabelMetrics(level) {
    const lv = Math.min(3, Math.max(0, Number.isFinite(Number(level)) ? Math.round(Number(level)) : 1));
    const size = [9, 9.5, 11, 11.5][lv] || 9;
    return { size, stroke: Math.round(size * 0.44 * 10) / 10 };
  }
  function canvasNoteWidth(text) {
    const lines = String(text || "").split(/\r?\n/);
    const px = Math.max(1, ...lines.map(s => [...s].reduce((a, ch) => a + (ch.charCodeAt(0) > 255 ? 13 : 7.5), 0)));
    return Math.min(CANVAS_LAYOUT.NOTE_W, Math.max(62, Math.ceil(px) + 20));
  }
  const NOTE_FONT = '13px -apple-system,BlinkMacSystemFont,"PingFang SC","Noto Sans SC","Microsoft YaHei",system-ui,sans-serif';
  function canvasNoteLines(text, width) {
    const inner = Math.max(20, Number(width || CANVAS_LAYOUT.NOTE_W) - 18); // 去掉左右 padding(8+8) 与边框(1+1)
    let total = 0;
    String(text || "").split(/\r?\n/).forEach(par => {
      if (!par) { total += 1; return; }
      let lineW = 0, lines = 1;
      for (const ch of [...par]) {
        const cw = canvasTextWidth(ch, NOTE_FONT);
        if (lineW > 0 && lineW + cw > inner + 0.01) { lines += 1; lineW = 0; }
        lineW += cw;
      }
      total += lines;
    });
    return Math.min(4, Math.max(1, total)); // 与 .node.note .nm 的 4 行截断保持一致
  }
  function canvasNoteHeight(text, width) {
    const w = width != null ? Number(width) : canvasNoteWidth(text);
    return 14 + canvasNoteLines(text, w) * 15.6; // 上下 padding(12)+边框(2) + 行数 × 13px×1.2
  }
  function canvasSkillEstWidth(name, hasOwner, stats) {
    const row1 = canvasTextWidth(name) + (hasOwner ? 30 : 0);
    let row2 = 0;
    if ((stats || []).length) {
      row2 = 20 + (stats || []).reduce((a, v) => a + canvasTextWidth(v, "9px system-ui,sans-serif"), 0)
        + Math.max(0, stats.length - 1) * 5 + 5;
    }
    return Math.max(CANVAS_LAYOUT.SK_W, Math.min(196, Math.ceil(Math.max(row1, row2) + 16)));
  }
  function systemCanvasViewportWidth(viewportW) {
    const vw = Number(viewportW) || (typeof window !== "undefined" ? window.innerWidth : 390) || 390;
    // 体系详情里的 .mapsec 左右各 12px 外边距 + 1px 边框；桌面端 #app 最宽 960。
    return Math.max(240, Math.round(Math.min(vw, 960) - 26));
  }
  function systemCanvasFit(W, H, viewportW) {
    const cw = viewportW || W;
    // 画布模型本身就是贴合内容的实际宽高，直接按可用宽度等比缩放即可铺满。
    return Math.min(1.3, Math.max(0.42, cw / W));
  }

  /* 统一画布模型：所有节点在模型坐标系里直接得到最终像素坐标，模型宽高就是内容外框 + 四周留白。
     坐标来源只有两种：
       1. canvas.board：编辑端保存的归一化坐标，按 360×612 的设计板换算；
       2. 旧版 canvas.* x/y：按旧画布外框归一化后换算，并把旧桌面版过大的行距压到手机端统一行距。
     模型不再保留整张虚拟大画布，渲染端也无需再做横向拉伸、纵向裁切或二次平移。 */
  function systemCanvasModel(c) {
    c = c || {};
    const L = CANVAS_LAYOUT;
    const REF_W = L.REF_W, REF_H = REF_W * L.BOARD_RATIO;
    const frame = canvasFrameOf(c);
    const board = c.board && typeof c.board === "object" ? c.board : {};
    const hasBoard = Object.keys(board).some(k => board[k] && Number.isFinite(Number(board[k].x)) && Number.isFinite(Number(board[k].y)));
    const toNum = v => (Number.isFinite(Number(v)) ? Number(v) : 0);
    const pets = (c.nodes || []).map(n => {
      const node = M.eff(n.id);
      return { key: String(n.id), id: n.id, dx: toNum(n.x), dy: toNum(n.y), w: L.PET_W, h: L.PET_H, node };
    }).filter(p => p.node);
    const skills = (c.skills || []).map(k => {
      const key = String(k.key);
      const sk = skillOfKey(key);
      const pet = k.pet != null ? String(k.pet) : (String(key).split(":")[1] || "");
      let name = k.name || "";
      if (!name && pet) {
        const pn = M.eff(pet);
        const hit = pn ? (M.skillsOf(pn) || []).find(x => String(x.id != null ? x.id : "n" + x.n) === String(k.sid)) : null;
        name = hit ? hit.n : "";
      }
      if (!name && sk) name = sk.n || "";
      if (!name) name = "技能";
      const owner = pet ? M.eff(pet) : null;
      const stats = skillStatParts(sk);
      const sub = sk ? (((M.skillTermNames && M.skillTermNames(sk.e, 2)) || []).join(" / ")) : "";
      return {
        key, dx: toNum(k.x), dy: toNum(k.y), w: canvasSkillEstWidth(name, !!owner, stats),
        h: sub ? L.SK_H_SUB : L.SK_H, name, stats, sub, pet, sk, owner,
      };
    });
    const memberIds = (c.nodes || []).map(n => String(n.id));
    const linkEndsOf = e => {
      if (Array.isArray(e) && e.length >= 2) return [String(e[0]), String(e[1])];
      if (e && typeof e === "object") {
        const a = e.a != null ? e.a : (e.from != null ? e.from : e.source);
        const b = e.b != null ? e.b : (e.to != null ? e.to : e.target);
        if (a != null && b != null) return [String(a), String(b)];
      }
      return null;
    };
    const termOwner = name => {
      const byText = M.termOwnerOfText ? M.termOwnerOfText(name, memberIds) : "";
      if (byText) return byText;
      const hit = (Array.isArray(c.term_links) ? c.term_links : []).map(linkEndsOf).filter(Boolean)
        .find(e => e[0] === "T:" + name || e[1] === "T:" + name);
      if (!hit) return "";
      const other = hit[0] === "T:" + name ? hit[1] : hit[0];
      return /^\d+$/.test(other) ? other : "";
    };
    const terms = (c.terms || []).map(t => {
      const name = String(t.t || t.name || "");
      return {
        key: "T:" + name, dx: toNum(t.x), dy: toNum(t.y), w: L.TM_W, h: L.TM_H,
        name, owner: name ? termOwner(name) : "",
      };
    }).filter(t => t.name && Number.isFinite(t.dx) && Number.isFinite(t.dy));
    const notes = (c.notes || []).map((n, i) => {
      const text = String(n.text || n.note || "");
      const w = canvasNoteWidth(text);
      return {
        key: n.id != null ? String(n.id) : (n.key != null ? String(n.key) : "note" + i),
        dx: toNum(n.x), dy: toNum(n.y),
        w, h: canvasNoteHeight(text, w), text,
      };
    });
    const DATA_SIZE = CANVAS_SIZE;
    const place = (item, boardKey, kind) => {
      const bp = board[boardKey];
      if (bp && Number.isFinite(Number(bp.x)) && Number.isFinite(Number(bp.y))) {
        item.x = Number(bp.x) * REF_W;
        item.y = Number(bp.y) * REF_H;
        return;
      }
      if (frame && Number.isFinite(item.dx) && Number.isFinite(item.dy)) {
        const data = kind === "note" ? [DATA_SIZE.note[0], noteDataHeight(item.text)] : (DATA_SIZE[kind] || DATA_SIZE.pet);
        const px = (item.dx + data[0] / 2 - frame.minX) / frame.w;
        const py = (item.dy + data[1] / 2 - frame.minY) / frame.h;
        item.x = px * REF_W;
        item.y = py * REF_H;
        return;
      }
      item.x = REF_W / 2;
      item.y = REF_H / 2;
    };
    pets.forEach(p => place(p, p.key, "pet"));
    skills.forEach(k => place(k, "skill:" + k.key, "skill"));
    terms.forEach(t => place(t, "term:" + t.name, "term"));
    notes.forEach(n => place(n, "note:" + n.key, "note"));

    const all = [...pets, ...skills, ...terms, ...notes];
    // 旧版桌面坐标没有手机端行距概念：按自上而下的内容带重排，行间只保留统一间距；
    // 有 board 的系统保留编辑端排布，仅裁掉内容外框以外的空白。
    if (!hasBoard && all.length > 1) {
      const sorted = all.slice().sort((a, b) => (a.y - a.h / 2) - (b.y - b.h / 2));
      let clusterBottom = null;
      sorted.forEach(it => {
        const top = it.y - it.h / 2;
        if (clusterBottom != null && top - clusterBottom > L.ROW_GAP) {
          it.y -= (top - clusterBottom - L.ROW_GAP);
        }
        const bottom = it.y + it.h / 2;
        clusterBottom = clusterBottom == null ? bottom : Math.max(clusterBottom, bottom);
      });
    }

    // 固定卡片尺寸比旧数据里的外框更大时会产生碰撞：按最小位移方向推开重叠卡片。
    const GAP = 8;
    for (let pass = 0; pass < 100 && all.length > 1; pass++) {
      let moved = false;
      for (let i = 0; i < all.length; i++) {
        for (let j = i + 1; j < all.length; j++) {
          const a = all[i], b = all[j];
          const ox = Math.min(a.x + a.w / 2, b.x + b.w / 2) - Math.max(a.x - a.w / 2, b.x - b.w / 2);
          const oy = Math.min(a.y + a.h / 2, b.y + b.h / 2) - Math.max(a.y - a.h / 2, b.y - b.h / 2);
          if (ox <= 0 || oy <= 0) continue;
          const sx = ox + GAP, sy = oy + GAP;
          if (sx <= sy) {
            const dir = (b.x - a.x) >= 0 ? 1 : -1;
            a.x -= dir * sx / 2; b.x += dir * sx / 2;
          } else {
            const dir = (b.y - a.y) >= 0 ? 1 : -1;
            a.y -= dir * sy / 2; b.y += dir * sy / 2;
          }
          moved = true;
        }
      }
      if (!moved) break;
    }

    // 最终模型坐标系 = 内容紧外框 + 统一留白；不再有虚拟画布空白。
    if (all.length) {
      const PAD = L.PAD;
      const minL = Math.min(...all.map(it => it.x - it.w / 2));
      const minT = Math.min(...all.map(it => it.y - it.h / 2));
      const maxR = Math.max(...all.map(it => it.x + it.w / 2));
      const maxB = Math.max(...all.map(it => it.y + it.h / 2));
      const dx = PAD - minL, dy = PAD - minT;
      all.forEach(it => { it.x += dx; it.y += dy; });
      const W = Math.ceil(maxR - minL + PAD * 2);
      const H = Math.ceil(maxB - minT + PAD * 2);
      return { W, H, frame, pets, skills, terms, notes };
    }
    return { W: L.REF_W, H: L.PAD * 2, frame, pets, skills, terms, notes };
  }
  function systemCanvasBoxes(model) {
    const boxes = new Map();
    (model.pets || []).forEach(p => boxes.set(p.key, { x: p.x - p.w / 2, y: p.y - p.h / 2, w: p.w, h: p.h }));
    (model.skills || []).forEach(k => boxes.set(k.key, { x: k.x - k.w / 2, y: k.y - k.h / 2, w: k.w, h: k.h }));
    (model.terms || []).forEach(t => boxes.set(t.key, { x: t.x - t.w / 2, y: t.y - t.h / 2, w: t.w, h: t.h }));
    (model.notes || []).forEach(n => boxes.set(n.key, { x: n.x - n.w / 2, y: n.y - n.h / 2, w: n.w, h: n.h }));
    return boxes;
  }
    function systemCanvasLines(s, boxes) {
    const lines = [];
    const addEdge = (a, b, cls, label) => {
      const ra = boxes.get(String(a)), rb = boxes.get(String(b));
      if (!ra || !rb) return;
      const p = linkPath(ra, rb);
      if (!p || p.len < 5) return;
      lines.push({ p, cls, label });
    };
    // 旧数据和新数据混用：[a,b] 数组或 {a,b,type,note} 对象；技能/名词/备注/成员边全部统一解析。
    const pairOf = e => {
      if (Array.isArray(e) && e.length >= 2) return [e[0], e[1]];
      if (e && typeof e === "object") {
        const a = e.a != null ? e.a : (e.from != null ? e.from : e.source);
        const b = e.b != null ? e.b : (e.to != null ? e.to : e.target);
        if (a != null && b != null) return [a, b];
      }
      return null;
    };
    const addList = (list, cls, labelOf) => {
      (Array.isArray(list) ? list : []).forEach(e => {
        const p = pairOf(e);
        if (!p) return;
        addEdge(p[0], p[1], cls, labelOf ? labelOf(e, p) : "");
      });
    };
    const c = (s && s.canvas) || {};
    addList(s && s.chain_edges, "pet", (e, p) => (M.edgeNote ? M.edgeNote(s, p[0], p[1]) : ""));
    addList(c.skill_links, "sk");
    addList(c.term_links, "tm");
    addList(c.note_links, "nt");
    return lines;
  }
  function systemCanvasSvgInner(lines, opts) {
    const COLORS = { pet: "rgba(91,140,255,.62)", sk: "rgba(91,140,255,.78)", tm: "rgba(232,196,106,.78)", nt: "rgba(232,196,106,.7)" };
    const num = v => Math.round(v * 10) / 10;
    const pathOf = pts => pts.map((pt, i) => (i ? "L" : "M") + num(pt[0]) + " " + num(pt[1])).join(" ");
    const o = opts || {};
    const labelSize = Number.isFinite(Number(o.labelSize)) && Number(o.labelSize) > 0 ? Number(o.labelSize) : 9;
    const labelStroke = Number.isFinite(Number(o.labelStroke)) && Number(o.labelStroke) > 0 ? Number(o.labelStroke) : 4;
    const CANVAS_LABEL_FONT = "-apple-system,BlinkMacSystemFont,'PingFang SC','Noto Sans SC','Microsoft YaHei',system-ui,sans-serif";
    const measureLabel = s => canvasTextWidth(s, labelSize + "px " + CANVAS_LABEL_FONT);
    const wrapLabelByPhrases = (text, n) => {
      const atoms = [];
      String(text).trim().split(/\s+/).forEach((ph, pi) => {
        const parts = ph.match(/[^·＋，,、；;：:/]+[·＋，,、；;：:/]?|[·＋，,、；;：:/]/g) || [ph];
        parts.forEach((part, i) => { if (part) atoms.push({ t: part, sp: pi > 0 && i === 0 }); });
      });
      if (atoms.length < n) return null;
      const join = (a, b) => {
        let s = atoms[a].t;
        for (let k = a + 1; k < b; k++) s += (atoms[k].sp ? " " : "") + atoms[k].t;
        return s;
      };
      let best = null;
      const walk = (start, left, acc, maxW, sumSq) => {
        if (left === 1) {
          const ln = join(start, atoms.length);
          const w = measureLabel(ln);
          const mw = Math.max(maxW, w);
          const score = mw * 100 + (sumSq + w * w) * 0.02;
          if (!best || score < best.score) best = { score, lines: [...acc, ln] };
          return;
        }
        for (let end = start + 1; end <= atoms.length - left + 1; end++) {
          const ln = join(start, end);
          const w = measureLabel(ln);
          if (best && Math.max(maxW, w) * 100 > best.score + 1) continue;
          walk(end, left - 1, [...acc, ln], Math.max(maxW, w), sumSq + w * w);
        }
      };
      walk(0, n, [], 0, 0);
      return best ? best.lines : null;
    };
    const wrapLabel = (text, n) => {
      const tokens = String(text).match(/[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*|\s+|[\s\S]/gu) || [];
      if (n <= 1 || tokens.length <= n) return [text];
      const lineText = (a, b) => tokens.slice(a, b).join("").trim();
      let best = null;
      const walk = (start, left, acc, maxW, sumSq) => {
        if (left === 1) {
          const ln = lineText(start, tokens.length);
          if (!ln) return;
          const w = measureLabel(ln);
          const mw = Math.max(maxW, w);
          const score = mw * 100 + (sumSq + w * w) * 0.02;
          if (!best || score < best.score) best = { score, lines: [...acc, ln] };
          return;
        }
        for (let end = start + 1; end <= tokens.length - left + 1; end++) {
          const ln = lineText(start, end);
          if (!ln) continue;
          const w = measureLabel(ln);
          if (best && Math.max(maxW, w) * 100 > best.score + 1) continue;
          walk(end, left - 1, [...acc, ln], Math.max(maxW, w), sumSq + w * w);
        }
      };
      walk(0, n, [], 0, 0);
      return best ? best.lines : [text];
    };
    const labelAt = (l, label) => {
      const pts = l.p.pts || [];
      const text = String(label).slice(0, 18);
      const raw = Array.isArray(o.boxes) ? o.boxes : (o.boxes ? [...o.boxes.values()] : []);
      const W = Number(o.W) || Infinity, H = Number(o.H) || Infinity;
      const fallback = () => ({
        x: (l.p.a[0] + l.p.b[0]) / 2,
        y: (l.p.a[1] + l.p.b[1]) / 2 - labelSize - 2,
        lines: [text], size: labelSize,
      });
      if (pts.length < 2) return fallback();
      const fits = (cx, cy, w, h) => {
        if (cx - w / 2 < 1 || cx + w / 2 > W - 1 || cy - h / 2 < 1 || cy + h / 2 > H - 1) return false;
        return !raw.some(r => r && r.w > 0
          && cx + w / 2 > r.x - 3 && cx - w / 2 < r.x + r.w + 3
          && cy + h / 2 > r.y - 3 && cy - h / 2 < r.y + r.h + 3);
      };
      const tryPlace = lines => {
        const lh = labelSize * 1.25;
        const w = Math.max(...lines.map(s => canvasTextWidth(s, labelSize + "px " + CANVAS_LABEL_FONT))) + 8;
        const h = lines.length * lh + 4;
        let best = null;
        for (let i = 0; i < pts.length - 1; i++) {
          const p0 = pts[i], p1 = pts[i + 1];
          const seg = Math.hypot(p1[0] - p0[0], p1[1] - p0[1]);
          if (seg < 8) continue;
          const horiz = Math.abs(p1[0] - p0[0]) >= Math.abs(p1[1] - p0[1]);
          [0.5, 0.35, 0.65, 0.2, 0.8].forEach(t => {
            const px = p0[0] + (p1[0] - p0[0]) * t;
            const py = p0[1] + (p1[1] - p0[1]) * t;
            const cand = horiz
              ? [[px, py - 4 - h / 2, 12], [px, py + 4 + h / 2, 0], [px, py, -6]]
              : [[px + 4 + w / 2, py, -4], [px - 4 - w / 2, py, -8], [px, py - 4 - h / 2, 0], [px, py + 4 + h / 2, -2]];
            cand.forEach(([cx, cy, bias]) => {
              const ok = fits(cx, cy, w, h);
              const score = (horiz ? 1000 : 0) + seg - Math.abs(t - 0.5) * 80 + bias
                - (lines.length - 1) * 260 - (ok ? 0 : 1e6);
              if (!best || score > best.score) best = { x: cx, y: cy, score, ok, lines };
            });
          });
        }
        return best;
      };
      let chosen = tryPlace([text]);
      const consider = cand => {
        if (cand && (!chosen || cand.score > chosen.score)) chosen = cand;
      };
      if (!chosen || !chosen.ok) {
        for (let n = 2; n <= 4; n++) {
          const lns = wrapLabelByPhrases(text, n);
          if (!lns) continue;
          const cand = tryPlace(lns);
          consider(cand);
          if (cand && cand.ok) { chosen = cand; break; }
        }
      }
      if (!chosen || !chosen.ok) {
        for (let n = 2; n <= 4; n++) {
          const cand = tryPlace(wrapLabel(text, n));
          consider(cand);
          if (cand && cand.ok) { chosen = cand; break; }
        }
      }
      if (!chosen) return fallback();
      return { x: chosen.x, y: chosen.y, lines: chosen.lines, size: labelSize };
    };
    return (lines || []).map(l => `<path d="${pathOf(l.p.pts)}" fill="none" stroke="${COLORS[l.cls] || COLORS.nt}"
      stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round" ${l.cls === "pet" ? "" : 'stroke-dasharray="4 4"'}/>`).join("") +
      (lines || []).map(l => {
        if (l.p.len < 16) return "";
        const col = COLORS[l.cls] || COLORS.nt;
        return `<circle cx="${num(l.p.a[0])}" cy="${num(l.p.a[1])}" r="2" fill="${col}"/>`
          + `<circle cx="${num(l.p.b[0])}" cy="${num(l.p.b[1])}" r="2" fill="${col}"/>`;
      }).join("") +
      (lines || []).filter(l => l.label).map(l => {
        const lp = labelAt(l, l.label);
        const n = lp.lines.length, lh = lp.size * 1.25;
        return lp.lines.map((lineText, k) => {
          const y = lp.y + (k - (n - 1) / 2) * lh + lp.size * 0.32;
          return `<text class="canvaslabel" x="${num(lp.x)}" y="${num(y)}" data-cy="${num(lp.y)}" data-line="${k}" data-count="${n}"
            fill="var(--text-3)" font-size="${num(lp.size)}" text-anchor="middle"
            style="font-family:${CANVAS_LABEL_FONT};paint-order:stroke;stroke:var(--surface);stroke-width:${num(labelStroke)}px;stroke-linejoin:round">${esc(lineText)}</text>`;
        }).join("");
      }).join("");
  }

  /* ---------- 统一筛选条：图鉴首页 / 隐藏库添加 / 相似定位 用同一份按钮与同一套口径 ----------
     f: { attrs, roles, soulTags, peak, expert, cost, order }
     ns: { filter, sort, expert, reset } 四个动作名，缺省走 list-* */
  function chipBarHtml(f, ns) {
    const o = ns || {};
    const filterAct = o.filter || "list-filter";
    const sortAct = o.sort || "list-sort";
    const expertAct = o.expert || "list-expert";
    const ownedAct = o.owned || "list-owned";
    const whReady = !M.hasWarehouse || M.hasWarehouse();
    const resetAct = o.reset || "list-reset";
    const attrs = (f.attrs || []).slice(0, 2);
    const roles = f.roles || [];
    const soulTags = f.soulTags || f.soul || [];
    const soulText = String(f.soulText || "").trim();
    const soulMode = (f.soulMode === "all" || f.soulMode === "only") ? f.soulMode : "any";
    const soulModeLabel = soulMode === "all" ? "都包含" : soulMode === "only" ? "只包含标签" : "任一命中";
    const soulModeShort = soulMode === "all" ? "都" : soulMode === "only" ? "只" : "";
    const soulModeBadge = soulTags.length && soulModeShort ? `<span class="n">${soulModeShort}</span>` : "";
    const attrLabel = attrs.length ? `属性筛选：${attrs.join("、")}` : "属性筛选";
    const roleLabel = roles.length === 1 ? `定位筛选：${roles[0]}` : "定位筛选";
    const soulLabel = [
      soulTags.length ? `魂印标签筛选（${soulModeLabel}）：${soulTags.join("、")}` : "魂印标签筛选",
      soulText ? `魂印文字筛选：${soulText}` : "",
    ].filter(Boolean).join("；");
    const sortKey = f.key || "id";
    const keyLabel = SORT_KEY_LABEL[sortKey] || SORT_KEY_LABEL.id;
    const asc = f.order === "asc";
    const orderLabel = asc ? "正序" : "倒序";
    return `
      <button class="chip${attrs.length ? " on ic" : ""}" type="button" data-act="${filterAct}" data-section="attr"
        aria-label="${esc(attrLabel)}" title="${esc(attrLabel)}">${attrChipContent(attrs)}</button>
      <button class="chip${roles.length ? " on" : ""}" type="button" data-act="${filterAct}" data-section="role"
        aria-label="${esc(roleLabel)}">${roles.length === 1 ? esc(roles[0]) : `定位${roles.length > 1 ? `<span class="n">${roles.length}</span>` : ""}`}</button>
      <button class="chip${f.peak ? " on" : ""}" type="button" data-act="${filterAct}" data-section="peak"
        aria-label="ban 筛选">${f.peak ? esc(PEAK_LABEL[f.peak] || f.peak) : "ban"}</button>
      <button class="chip${f.expert === "no" ? " on" : ""}" type="button" data-act="${expertAct}" data-section="expert"
        aria-pressed="${f.expert === "no" ? "true" : "false"}"
        aria-label="${f.expert === "no" ? "已排除专家禁精灵，点击显示全部" : "已显示全部精灵，点击排除专家禁"}"
        title="专家禁：开启后排除专家模式禁止池">${f.expert === "no" ? "专家禁" : "专家"}</button>
      ${o.owned ? `<button class="chip${f.owned ? " on" : ""}${whReady ? "" : " off"}" type="button" data-act="${ownedAct}" data-section="owned"${whReady ? "" : ' aria-disabled="true"'}
        aria-pressed="${f.owned ? "true" : "false"}"
        aria-label="${whReady ? (f.owned ? "仅显示拥有的精灵，点击显示全部" : "筛选拥有的精灵") : M.HINT_WAREHOUSE}"
        title="${whReady ? "只看拥有的精灵" : M.HINT_WAREHOUSE}">${f.owned ? "仅拥有" : "拥有"}</button>` : ""}
      <button class="chip${f.cost ? " on numonly" : ""}" type="button" data-act="${filterAct}" data-section="cost"
        aria-label="${f.cost ? `点数筛选：${f.cost}` : "点数筛选"}">${f.cost ? esc(f.cost) : "点数"}</button>
      <button class="chip${(soulTags.length || soulText) ? " on" : ""}" type="button" data-act="${filterAct}" data-section="soul"
        aria-label="${esc(soulLabel)}">${soulTags.length === 1 && !soulText ? esc(soulTags[0]) + soulModeBadge : soulText ? "魂印文" : `魂印${soulTags.length > 1 ? `<span class="n">${soulTags.length}</span>` : ""}${soulTags.length ? soulModeBadge : ""}`}</button>
      <button class="chip chipreset" type="button" data-act="${resetAct}">重置</button>
      <button class="chip sorttoggle" type="button" data-act="${sortAct}" data-order="${asc ? "asc" : "desc"}" data-key="${esc(sortKey)}"
        aria-label="当前按${keyLabel}${orderLabel}，点击切换排序" title="当前按${keyLabel}${orderLabel}，点击切换排序">
        <span>${keyLabel}</span><i aria-hidden="true">${asc ? "↑" : "↓"}</i></button>`;
  }

  const SECTION_TITLE = { attr: "属性筛选", role: "定位筛选", peak: "ban 筛选", cost: "点数筛选", soul: "魂印标签筛选" };

  /* 单个筛选分区：所有入口（首页、隐藏库、相似定位、阵容选人）都从这里弹同一个页面。 */
  function openSectionFilter(section, f, cfg) {
    const o = cfg || {};
    if (!SECTION_TITLE[section]) { if (M.toast) M.toast("未知筛选"); return; }
    openFilterSheet({
      title: o.title || SECTION_TITLE[section],
      sections: [section],
      values: f,
      nodes: o.nodes || [],
      onApply: o.onApply,
    });
  }

  /* 专有名词归属：谁的魂印/技能正文提到它，它就是谁的名词（如「天机」来自黄月英的魂印与「泄机」）。
     只在给定成员里找，且必须唯一命中才认，避免短名词误挂头像；找不到就交给调用方回退。 */
  const _termOwnerCache = new Map();
  function termOwnerOfText(name, ids) {
    const t = String(name || "").trim();
    const list = (ids || []).map(String).filter(Boolean);
    if (!t || !list.length) return "";
    const ck = t + "|" + list.join(",");
    if (_termOwnerCache.has(ck)) return _termOwnerCache.get(ck);
    const hits = [];
    for (const id of list) {
      if (hits.length > 1) break;
      const n = M.eff(id);
      if (!n) continue;
      const head = JSON.stringify([n.soul_mark || "", n.soulmarks || "", n.soul || ""]);
      const body = M.skillsOf(n).map(s => [s.n, s.e, s.d].filter(Boolean).join(" ")).join(" ");
      if ((head + " " + body).includes(t)) hits.push(id);
    }
    const owner = hits.length === 1 ? hits[0] : "";
    _termOwnerCache.set(ck, owner);
    return owner;
  }

  /* 体系画布连线内核：连线只能出现在两个节点矩形之间，绝不能压在图卡、头像或名词板上。
     rect = {x, y, w, h}（左上角 + 尺寸，调用方保证同一坐标系）。 */
  function rectEdgePoint(rect, toward) {
    const cx = rect.x + rect.w / 2, cy = rect.y + rect.h / 2;
    const dx = Number(toward[0]) - cx, dy = Number(toward[1]) - cy;
    if (!dx && !dy) return [cx, cy];
    const kx = dx ? rect.w / 2 / Math.abs(dx) : Infinity;
    const ky = dy ? rect.h / 2 / Math.abs(dy) : Infinity;
    const k = Math.min(kx, ky, 1);
    return [cx + dx * k, cy + dy * k];
  }
  function linkEnds(ra, rb) {
    if (!ra || !rb || !(ra.w > 0) || !(rb.w > 0)) return null;
    const overlap = Math.min(ra.x + ra.w, rb.x + rb.w) - Math.max(ra.x, rb.x) > 2
      && Math.min(ra.y + ra.h, rb.y + rb.h) - Math.max(ra.y, rb.y) > 2;
    if (overlap) return null;
    const ca = [ra.x + ra.w / 2, ra.y + ra.h / 2];
    const cb = [rb.x + rb.w / 2, rb.y + rb.h / 2];
    const a = rectEdgePoint(ra, cb), b = rectEdgePoint(rb, ca);
    return { a, b, len: Math.hypot(b[0] - a[0], b[1] - a[1]) };
  }

  /* 连线路径：始终用两点直连，不再因为中间有卡片而绕直角折线。 */
  function linkPath(ra, rb) {
    const g = linkEnds(ra, rb);
    if (!g) return null;
    return { pts: [g.a, g.b], a: g.a, b: g.b, len: g.len };
  }

  /* 技能卡的统一数据出口：体系画布与图鉴缩略图共用一套取数，避免两边呈现不一致。
     key 形如 "s:<petId>:<skillId>"。 */
  function skillOfKey(key) {
    const parts = String(key || "").split(":");
    const pet = parts[1] || "", sid = String(parts[2] || "");
    const n = pet ? M.eff(pet) : null;
    if (!n) return null;
    return (M.skillsOf(n) || []).find(x => String(x.id != null ? x.id : "n" + x.n) === sid) || null;
  }
  // 只留数值：威力 / PP / 先制（属性技能没有威力就只出 PP 与先制）。
  function skillStatParts(sk) {
    if (!sk) return [];
    const out = [];
    const p = Number(sk.p);
    if (p > 0) out.push("威力 " + p);
    if (sk.pp != null && Number.isFinite(Number(sk.pp))) out.push("PP " + Number(sk.pp));
    const pr = Number(sk.pr);
    if (Number.isFinite(pr) && sk.pr !== "") out.push("先制 " + (pr > 0 ? "+" + pr : pr));
    return out;
  }
  /* ---------------- 魂印 boss 有效性 ----------------
   口径（游戏内）：魂印描述里只有明确标了「(boss无效)」的那条效果在 boss 战不生效，
   没标的一律有效；括注写「其余效果boss无效」时，它的值就是本条魂印的兜底默认。
   单条效果状态：1 有效 / 0 无效 / 2 部分有效 / null 未标注（继承兜底默认）。 */
  /* @@SOUL_PARSER_BEGIN@@ */
  const SOUL_TAG = /[（(]([^（）()]{1,240})[）)]/g;
  const BOSS_STATE_WORD = /boss\s*[>＞:：]?\s*(?:效果|特效)?\s*(有效|无效|免疫)/i;
  const BOSS_REST_WORD = /(?:其余|其他|其它|剩余)[^，,；;。]{0,8}?(有效|无效)/;
  const trimEdges = s => String(s || "").replace(/^[；;、，,：:\s]+/, "").replace(/[；;、，,\s]+$/, "").trim();
  // 只认带 boss 字样的括注，以及「其余效果有效/无效」这种整条结论
  const isBossTag = s => /boss/i.test(s) || /(其余|其他|其它|剩余)[^，,]{0,8}(有效|无效)/.test(s);
  const REST_HEAD = /^(其余|其他|其它|剩余|其余所有|其他所有|其余效果|其他效果|其余特效|其他特效)$/;
  const MUTE_HEAD = /^(仅|只|均|都|对|仅对|只对|均对|都对|针对|对于|所有|全部|所有效果|所有特效|全部效果|全部特效|效果|特效|标注|标注部分|部分|部分效果)$/;
  // 全称限定：指整条魂印，不是某一句话
  const ALL_HEAD = /^(所有|全部)(效果|特效)?$/;

  /* 魂印原文清洗：只去掉排版标记，不碰 boss 括注。
     formatted / analyze / wiki 里可能带 <b>/<color>/<indent>/<sprite=…>、{吸取}、术语锚点 (329)、竖线分段。 */
  function soulClean(t) {
    let s = String(t || "")
      .replace(/<br\s*\/?>/gi, "\n")
      .replace(/<[^>]+>/g, "")
      .replace(/>/g, "")                           // 源数据词中夹入的孤立半角 >（全角 ＞ 保留）
      .replace(/\[sprite[^\]]*\]/gi, "")
      .replace(/\[color=[^\]]*\]|\[\/color\]/gi, "")
      .replace(/[（(]\s*\d{2,4}\s*[)）]/g, "")     // SeerAPI analyze 术语编号锚点，如 (329)
      .replace(/(^|[\n；;。！!？?）\)\s|｜])\s*([\u4e00-\u9fa5·]{2,10})\s*(?:buff\s*说明|场地效果说明)\s*[：:]/gi, (m, pre, name) => (/\n/.test(pre) ? pre : pre + "\n") + name + "：")
      .replace(/buff\s*说明|场地效果说明/gi, "")
      .replace(/[{}]/g, "")
      .replace(/\u3000/g, " ")
      .replace(/[｜]/g, "|")
      .replace(/\|/g, "\n")
      .replace(/\r\n?/g, "\n")
      .replace(/[ \t]+\n/g, "\n")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
    // 去掉源数据里多余的孤立右括号（如「（boss无效））」），避免泄漏进展示正文
    let depth = 0, out = "";
    for (const ch of s) {
      if (ch === "（" || ch === "(") { depth++; out += ch; }
      else if (ch === "）" || ch === ")") {
        if (depth > 0) { depth--; out += ch; }
      } else out += ch;
    }
    return out;
  }

  /* 从魂印文本里提取「专属名词内联释义」：
     1) 官方格式化文本 desc_formatting_adjustment 的层级（全量 2177 魂印验证）：
        - <sprite=0>：栏目标题（登场效果/触发效果/…），其下 <sprite=3> 条件行与 <sprite=4> 子项属于正文而非名词块；
        - <sprite=5>：内联名词块标题（形如「蚩庸之锁（上限3层）：」或无冒号的「苍茫树海」）。
          块范围一直延续到下一个 <sprite=5> 或 <sprite=0> 为止，不能只看紧邻的 <sprite=6> 行：
            · <sprite=6> 是一级说明行（也可能是子条件引导行，如「米斯蒂克不在场时：」，后面跟着子项）；
            · <sprite=4> 是子项，连续 N 个 <sprite=4> 表示第 N 层嵌套子项（输出带缩进的「· 」列表，如「· 每回合减少1层」）。
          正文行主图标只能是 6 或 4：若紧跟 <sprite=3> 条件小标题（如 987 的「触发效果：」），说明该 sprite=5 是栏目标题误标，整块跳过。
          标题括号里的「上限3层 / 下场保留」等限制条件保留为释义首行（如 `（上限3层）`），不丢弃。
        - 内联定义里的官方「（boss有效）」等括注属于机制口径，保留原文不删（星皇之怒等会标注哪一步 boss 有效）。
     2) 没有 <sprite> 标记的纯文本（wiki / 简单 desc），只认同一行写完「名称：释义」且名称像专属名词的行，
        绝不把独占一行的条件标题（回合开始时：等）当成名词定义。 */
  function parseInlineDefs(text) {
    const raw = String(text || "");
    const defs = {};
    const put = (name, body) => {
      const n = String(name || "").trim();
      const b = String(body || "").replace(/[ \t]+\n/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
      if (!n || n.length > 14 || !b) return;
      if (!defs[n] || b.length > defs[n].length) defs[n] = b;
    };
    if (/<sprite\s*=|<sprite=/i.test(raw)) {
      const lines = raw.split(/\r?\n/).map(l => l.trim()).filter(Boolean).map(l => {
        const lead = /^((?:\s*<[^>]+>)+)\s*([\s\S]*)$/.exec(l);
        const prefix = lead ? lead[1] : "";
        const spTags = (prefix.match(/<sprite=(\d+)>/gi) || []).map(s => Number(s.match(/\d+/)[0]));
        const sp = spTags.length ? spTags[0] : -1;
        const depth = sp === 4 ? Math.max(1, spTags.filter(t => t === 4).length) : 1;
        return { sp, depth, text: soulClean(l) };
      });
      for (let i = 0; i < lines.length; i++) {
        if (lines[i].sp !== 5) continue;
        let j = i + 1;
        const rawBody = [];
        while (j < lines.length && lines[j].sp !== 5 && lines[j].sp !== 0) {
          rawBody.push(lines[j]);
          j++;
        }
        if (rawBody.length && rawBody.every(bl => (bl.sp === 6 || bl.sp === 4) && bl.text)) {
          const head = lines[i].text.replace(/[：:]\s*$/, "").trim();
          const hm = /^([^\s（(：:；;。，,]{1,14}?)\s*(?:（([^（）]*)）|\(([^()]*)\))?$/.exec(head);
          if (hm) {
            const name = hm[1].trim();
            const meta = String(hm[2] || hm[3] || "").trim();
            const body = [];
            if (meta) body.push("（" + meta + "）");
            rawBody.forEach(bl => {
              if (bl.sp === 4) body.push("  ".repeat(Math.max(0, bl.depth - 1)) + "· " + bl.text);
              else body.push(bl.text);
            });
            put(name, body.join("\n"));
          }
        }
        i = j - 1;
      }
      return defs;
    }
    const STOP_PRE = /^(该|此|若|当|每|所有|无法|可以|己方|对方|对手|自身)/;
    const STOP_SUF = /(效果|状态|技能|能力|伤害|体力|精灵|属性|等级)$/;
    raw.split(/[\n|｜]+/).map(s => s.trim()).filter(Boolean).forEach(seg0 => {
      const seg = seg0.replace(/\s*(?:buff\s*说明|场地效果说明)\s*(?=[：:])/gi, "");
      const m = /^([\u4e00-\u9fa5·]{2,10})(?:（[^（）]*）)?[：:](.{8,})$/.exec(seg);
      if (!m) return;
      const name = m[1].trim();
      if (STOP_PRE.test(name) || STOP_SUF.test(name) || /^\d/.test(name)) return;
      put(name, soulClean(m[2]));
    });
    return defs;
  }

  /* 解析一段括注文字：得到该条效果的 boss 结论、整条魂印的兜底默认和剩下的说明文字。
     「X boss有效，其余效果boss无效」这类同段混写判「部分有效」，同时把「其余」的值当兜底。 */
  function bossVerdict(inner) {
    const s = String(inner || "");
    const states = [], rests = [], keep = [];
    let scoped = false;                                  // 括注点名了具体效果，不是整条结论
    let firstScoped = null;                              // 第一个被点名的效果拿到的结论，混合时以它为准
    let global = false;                                  // 括注用了「所有特效」这类全称，管整条魂印
    const named = [];                                    // 括注里点名的具体效果：[{label, value}]
    s.split(/[，,；;、]/).forEach(rawPart => {
      const part = rawPart.trim();
      if (!part) return;
      const m = part.match(BOSS_STATE_WORD);
      const startsRest = /^(其余|其他|其它|剩余)/.test(part);
      let val = null, head = "", tail = "";
      if (m) {
        val = m[1] === "有效" ? 1 : 0;
        head = part.slice(0, m.index).replace(/[：:\s]+$/, "").trim().replace(/[仅只均都]$/, "").replace(/[对于除被]$/, "").trim();
        tail = part.slice(m.index + m[0].length).replace(/^[>＞:：\s]+/, "").trim();
      } else {
        const r = part.match(BOSS_REST_WORD);
        if (!r) { keep.push(part); return; }
        val = r[1] === "有效" ? 1 : 0;
        head = part.replace(BOSS_REST_WORD, "").replace(/[，,、。\s]+/g, "").trim();
      }
      // 「其余/其他效果 boss 无效」是整条魂印的兜底默认；子句以「其余」开头时也按兜底算
      if (startsRest || REST_HEAD.test(head.replace(/\s/g, ""))) rests.push(val);
      else {
        // 「所有特效boss无效」用全称指代整条魂印，不管它挂在哪一句后面
        if (ALL_HEAD.test(head.replace(/\s/g, ""))) global = true;
        states.push(val);
        if (head && !MUTE_HEAD.test(head) && !/(所有|全部)(效果|特效)/.test(head)) { keep.push(head); scoped = true; named.push({ label: head, value: val }); if (firstScoped == null) firstScoped = val; }
      }
      if (tail) keep.push(tail);
    });
    const uniq = [...new Set(states)];
    const rUniq = [...new Set(rests)];
    // 只保留有效/无效两种结论。一句里既写了有效又写了无效时，按这句点名的主体算
    // （「XX效果boss有效，其余效果boss无效」里的 XX 才是这条效果说的东西），没有主体才退到无效。
    const mixed = uniq.length > 1 || (uniq.length === 1 && rUniq.length > 0 && rUniq[0] !== uniq[0]);
    const state = uniq.length === 0 ? null : (mixed ? (firstScoped != null ? firstScoped : 0) : uniq[0]);
    let note = keep.map(trimEdges).filter(Boolean).join("，");
    // 一句话里混着两种结论时，整段括注原样留作说明，谁有效谁无效一目了然
    if (mixed) note = trimEdges(s);
    return { state, def: rests.length ? rests[rests.length - 1] : null, note, scoped, global, named, partial: mixed };
  }

  /* 把一句拆成并列的效果：按「；」「;」「。」切，但不切括号里的。
     括号本身没闭合（原文常写成「…（BOSS无效」）时索性不按括号避让。 */
  function splitSoulClauses(line) {
    const opens = (line.match(/[（(]/g) || []).length;
    const closes = (line.match(/[）)]/g) || []).length;
    const track = opens === closes;
    const out = [];
    let depth = 0, buf = "";
    for (const ch of line) {
      if (track) {
        if (ch === "（" || ch === "(") depth++;
        else if (ch === "）" || ch === ")") depth = Math.max(0, depth - 1);
      }
      if (!depth && (ch === "；" || ch === ";" || ch === "。")) {
        if (buf.trim()) out.push(buf.trim());
        buf = "";
        continue;
      }
      buf += ch;
    }
    if (buf.trim()) out.push(buf.trim());
    return out;
  }

  /* 把一个分句拆成「正文 + 括注」。
     成对括号先摘；剩下还有没闭合的左括号（原文常写成「…（BOSS无效」），从最后一个左括号算到句尾。 */
  function splitSoulTags(clause) {
    const tags = [];
    let body = clause.replace(SOUL_TAG, (all, inner) => {
      if (!isBossTag(inner)) return all;
      tags.push(inner);
      return "";
    });
    const openAt = Math.max(body.lastIndexOf("（"), body.lastIndexOf("("));
    if (openAt >= 0) {
      const inner = body.slice(openAt + 1).replace(/[）)]+\s*$/, "");
      if (isBossTag(inner)) {
        tags.push(inner);
        body = body.slice(0, openAt);
      }
    }
    return { body, tags };
  }

  /* 魂印原文的两种标注位置，语义不同：
     ① 句内括注「…恢复1/3体力（boss无效）」—— 只决定这一句；
     ② 独立标注行「（boss无效）」/「（标注部分boss有效，其余无效）」—— 译文里对所有效果写完后的总括，
        它管的是它上方那一串还没有结论的效果，并作为后文的兜底默认。
     每条效果的状态：1 有效 / 0 无效 / 2 部分有效 / null 未标注（渲染时按 def，再不行按 1）。 */
  // 「[进攻效果]:」这类小标题，本身不是效果，最终并进紧跟的那条
  const isSoulHead = t => /^[\[【]?[^\]】:：]{1,10}[\]】]?[:：]$/.test(t);

  /* 括注点名的效果名（如「特殊攻击必定命中」「损失体力伤害提升」）和效果正文做匹配：
     直接包含优先；否则按去虚词后的二元组覆盖率（≥60%）匹配，容忍「免疫异常和残留体力」对应「免疫异常状态…残留1点体力」这种改写。 */
  const bossNorm = s => String(s || "").replace(/[\s，,。；;、：:（）()]/g, "");
  const bossSyn = s => bossNorm(s).toLowerCase().replace(/恢复|回复|回血/g, "回血").replace(/固定伤害|固伤/g, "固伤");
  const bossLabel = s => bossNorm(s).replace(/(效果|特效)$/, "").replace(/[和及与、]/g, "");
  function bossLabelHit(body, label) {
    const b = bossSyn(body), l = bossSyn(bossLabel(label));
    if (!l) return false;
    if (b.includes(l)) return true;
    const grams = [];
    for (let i = 0; i + 1 < l.length; i++) grams.push(l.slice(i, i + 2));
    if (!grams.length) return false;
    const hit = grams.filter(g => b.includes(g)).length;
    return hit / grams.length >= 0.6;
  }
  function bossApplyNamed(segs, v) {
    const hits = [];
    (v.named || []).forEach(n => {
      segs.forEach((sg, i) => {
        if (bossLabelHit(sg.text, n.label)) { sg.boss = n.value; hits.push({ i, value: n.value, label: n.label }); }
      });
    });
    return hits;
  }
  const OTHER_EFFECT_RE = /先制|伤害|恢复|回血|吸取|附加|免疫|提升|降低|减少|增加|强化|弱化|麻痹|害怕|睡眠|烧伤|冻伤|中毒|固定|百分比|护盾|复活|消除|无视|反弹|转移|命中|暴击|闪避|PP|能力/;
  // 只在括注点名某个效果时，判断同一段里是否还写了别的效果（是则应判 ◈部分有效）
  function scopedLeavesOther(body, v) {
    const parts = String(body || "").split(/[，,；;]/).map(s => s.trim()).filter(Boolean);
    if (parts.length < 2) return false;
    const named = v.named || [];
    const idx = parts.findIndex(p => named.some(n => bossLabelHit(p, n.label)));
    if (idx < 0) return false;
    return parts.some((p, i) => i !== idx && OTHER_EFFECT_RE.test(p) && !named.some(n => bossLabelHit(p, n.label)));
  }

  function parseSoulBoss(text, opts) {
    const noWide = !!(opts && opts.noWide);             // 行内尾标只管最后一句，不扩散到整条魂印
    const hasPve = !!(opts && (opts.pveEffective === true || opts.pveEffective === false));
    const pveEffective = hasPve ? opts.pveEffective : null;
    const cleanInput = soulClean(text);
    const segs = [];
    // 官方 pve_effective 只在「全篇没有任何 boss 括注结论」时作兜底默认；
    // 只要正文里出现过显式括注（含逐句 boss无效/其余无效），没标注的效果一律按「未标注 = 有效」处理，
    // 不能再让 pve_effective=false 把同一魂印里没标无效的另一条效果也拉成 ◇（茉蕊儿 3322 等 300+ 只）。
    let def = null;
    let defExplicit = false;
    let annotated = false;      // 是否解析到过任何 boss 括注结论
    const bare = s => String(s || "").replace(/[（(][^（）()]*[）)]/g, "").replace(/[\s（()）]/g, "");

    // 独立成行的总括标注（如末行单独一行「（boss无效）」）：
    // 只设整条魂印的兜底 def，不覆盖已有显式结论的分段；未标注的分段在渲染时统一按 def 取值。
    // 这样既不会漏掉第一个「已有标注段」上方的无标注段（旧 settle 的 break 缺陷），也不会覆盖局部有效段。
    function settle(val, note) {
      if (val === 0 || val === 1) { def = val; defExplicit = true; }
      if (note) {
        const last = segs[segs.length - 1];
        if (last && !last.note) last.note = note;
      }
    }

    const lines = cleanInput.split(/[\n|｜]+/).map(s => s.trim()).filter(Boolean);
    // 只在「未提供官方 pve_effective、且非 noWide」时启用句末单标扩散（wiki 整段总结式尾标）。
    // 官方 pve_effective === true 明确说明该魂印有 boss 有效部分，绝不能让最后一句的局部
    // 「（boss无效）」（如环·源「源式阵列（boss无效）」、先制+1（BOSS无效））把整条魂印拉成无效。
    let soulWide = null;
    if (!noWide && !(hasPve && pveEffective === true)) {
      let count = 0, tail = null;
      lines.forEach((line, li) => {
        const items = splitSoulClauses(line).map(cl => ({ cl, ...splitSoulTags(cl) }));
        items.forEach((it, ii) => {
          it.tags.forEach(tg => {
            count++;
            if (li === lines.length - 1 && ii === items.length - 1 && bare(it.body)) tail = tg;
          });
        });
      });
      if (count === 1 && tail) {
        const v = bossVerdict(tail);
        if (!v.scoped && v.def == null) soulWide = tail;
      }
    }

    lines.forEach(line => {
      const rawItems = splitSoulClauses(line).map(s => s.trim()).filter(Boolean).map(cl => ({ cl, ...splitSoulTags(cl) }));
      // 关键口径：只有「整行都是括注、去掉括注后没有任何正文」的行才是独立尾标（决定整条 def）。
      // 若一行本来有正文，句末「；（boss无效）」「。（boss有效）」只是这一句的括注（被分号切成了只剩括注的分片），
      // 必须并回它前面的正文分片，绝不能当成独立尾标去改整条魂印的 def（蒂朵 1601 第一行「；（boss有效）」曾被误判成独立尾标）。
      const hasBody = rawItems.some(x => bare(x.body));
      const items = [];
      rawItems.forEach(it => {
        if (!bare(it.body) && hasBody && items.length) {
          const prev = items[items.length - 1];
          prev.tags = (prev.tags || []).concat(it.tags || []);
          return;
        }
        items.push(it);
      });
      items.forEach(item => {
        let { body } = item;
        const ownTags = item.tags || [];
        const tags = soulWide ? [soulWide] : ownTags;
        const verdicts = tags.map(inner => ({ inner, v: bossVerdict(inner) }));
        if (verdicts.some(x => x.v.state != null || x.v.def != null)) annotated = true;
        // 句内括注里的「其余效果boss无效」只约束这一句，不扩散成整条魂印的兜底；
        // 只有单独成行的总括标注才给全文定调。
        const owned = verdicts.filter(x => !/标注/.test(x.inner));
        // 全称结论（「所有特效boss无效」）落到整条魂印上，未单独标注的效果都跟着它
        verdicts.forEach(x => { if (x.v.global && x.v.state != null) { def = x.v.state; defExplicit = true; } });
        const uniq = [...new Set(owned.map(x => x.v.state).filter(v => v != null))];
        let st = uniq.length === 0 ? null : (uniq.every(v => v === 1) ? 1 : 0);
        // soulWide 只扩散「状态」，段末备注仍只属于原句（避免把「每场战斗仅触发2次」复制到前段）
        let note = (soulWide && !ownTags.length) ? "" : owned.map(x => x.v.note).filter(Boolean).map(trimEdges).filter(Boolean).join("，");

        // 去掉括注后没有任何实义正文 —— 这是独立标注行，不是一条效果
        if (!bare(body)) {
          const foot = verdicts.find(x => x.v.def != null);          // 「标注部分boss有效，其余无效」
          const scoped = owned.some(x => x.v.scoped);                // 点名了「减伤效果」这类具体对象
          const loose = (body.match(/[（(][^（）()]*[）)]/g) || []).map(s => trimEdges(s.slice(1, -1))).filter(Boolean);
          if (loose.length) note = [note, ...loose].filter(Boolean).join("，");
          if (foot) {
            // 「特殊攻击必定命中boss有效，其他效果boss无效」：点名对象回填到对应段落，
            // 其余未显式标注的段落通过 def 继承兜底值（不覆写 sg.boss，保持单一数据源）。
            const hits = (foot.v.named && foot.v.named.length) ? bossApplyNamed(segs, foot.v) : [];
            if (foot.v.partial) hits.forEach(h => { const sg = segs[h.i]; if (sg) sg.partial = true; });
            def = foot.v.def;
            defExplicit = true;
            // 备注跟随命中的段落（如「特殊攻击必定命中」），没有命中时才挂到末段
            const target = hits.length ? segs[hits[0].i] : (segs.length ? segs[segs.length - 1] : null);
            if (note && target && !target.note) target.note = note;
          }
          else if (!scoped && st != null) settle(st, note);
          else if (st != null && !foot && def == null) settle(st, note);
          else if (note && segs.length) { const last = segs[segs.length - 1]; if (!last.note) last.note = note; }
          return;
        }

        // 「（标注部分boss有效，其余无效）」写在最后一句句末而不是独立成行：当作总括，落到上面还没结论的效果
        const summary = verdicts.find(x => /标注/.test(x.inner) && x.v.def != null);

        // 括注点名的是别的段落（如上一句的「损失体力伤害提升效果」）而不是当前句：
        // 按名字回到对应段落上标结论，当前句和其余未定段落按「其余效果…」的兜底值处理
        let crossV = null, partial = !summary && owned.some(x => x.v.partial);
        if (!summary) {
          for (const x of owned) {
            if (x.v.def == null || !x.v.named || !x.v.named.length) continue;
            if (x.v.named.some(n => bossLabelHit(body, n.label))) continue;
            const probe = segs.map(sg => ({ text: sg.text, boss: sg.boss }));
            if (bossApplyNamed(probe, x.v).length) { crossV = x; break; }
          }
        }
        if (crossV) {
          const hits = bossApplyNamed(segs, crossV.v);
          if (crossV.v.partial) hits.forEach(h => { const sg = segs[h.i]; if (sg) sg.partial = true; });
          st = crossV.v.def;
          if (crossV.v.def != null) { def = crossV.v.def; defExplicit = true; }
          partial = false;
          const cnote = trimEdges(crossV.v.note) || note;
          // 点名回填到前段时，说明文字也应挂到被点名的段落，而不是当前句
          const target = hits.length ? segs[hits[0].i] : null;
          if (target && cnote && !target.note) target.note = cnote;
          note = hits.length ? "" : cnote;
        }

        // 句内括注点名多个对象、结论还相反（「能力提升BOSS有效，固定伤害BOSS无效」）：
        // 按点名对象回填——先看本句正文命中哪个对象（这句讲的是固定伤害，就该判无效），
        // 前面能对上的段落也一并落定；都命中不上时保持未定，不回退到另一结论。
        const mixedNamed = owned.find(x => x.v.named && x.v.named.length && new Set(x.v.named.map(n => n.value)).size > 1);
        if (!summary && !crossV && mixedNamed) {
          bossApplyNamed(segs, mixedNamed.v);
          const draft = { text: trimEdges(body), boss: null };
          bossApplyNamed([draft], mixedNamed.v);
          if (draft.boss != null) { st = draft.boss; partial = false; note = ""; }
          else { st = null; partial = false; }
        }

        // 句内只点名一部分效果（如「害怕效果boss无效」），同段还写了别的效果 → ◈部分有效
        if (!summary && !crossV && !mixedNamed && st != null && !partial) {
          const sv = owned.find(x => x.v.scoped && x.v.state != null && !x.v.partial && x.v.named && x.v.named.length);
          if (sv && scopedLeavesOther(body, sv.v)) partial = true;
        }

        // 正文里裸写的「boss有效/无效」也算这句的结论
        if (!uniq.length) {
          const m = body.match(BOSS_STATE_WORD);
          if (m) { st = m[1] === "有效" ? 1 : 0; partial = false; body = body.replace(BOSS_STATE_WORD, ""); annotated = true; }
        }
        const seg = { text: trimEdges(body), note: summary ? "" : note, boss: st };
        if (partial && !soulWide) seg.partial = true;
        segs.push(seg);
        if (summary) settle(summary.v.def, trimEdges(summary.v.note) || note);
      });
    });
    // 小标题并进紧跟的效果，避免出现无内容的碎段。
    const merged = [];
    let head = "";
    segs.forEach(sg => {
      if (!sg.note && sg.boss == null && isSoulHead(sg.text)) { head += sg.text; return; }
      if (head) { sg.text = head + sg.text; head = ""; }
      merged.push(sg);
    });
    if (head) merged.push({ text: head, note: "", boss: null });
    // 官方 pve_effective 对「通篇没有 boss 括注」的魂印大量为 false（赫里斯/布姆/艾拉等纯 PVE 回血护盾也全是 false），
    // 不能当作无效结论；按游戏原文口径「没标 = 有效」，无括注时一律默认 1。
    if (!defExplicit && def == null) def = 1;
    return { segs: merged, def, defExplicit, annotated };
  }

  /* 把「展示文本解析结果」与「官方 desc 解析结果」合并为唯一渲染数据源。
     原则：
     1) 展示段自己有显式括注（sg.boss != null / sg.partial）时优先采用展示段结论；
     2) 展示段没标括注时，先去官方 desc 里找对应句继承它的逐条结论（而不是一律按默认有效）；
     3) 还没结论的段统一走 effectiveDef：展示文本的独立尾标 > 官方 desc 的独立尾标（「其余无效」）> 官方 pve_effective > 1。
     这样图标（◆/◇/◈）和段末备注来自同一条结论，不会再出现「◆ 配其余无效」或切版本后缓存卡死。 */
  function resolveSoulSegs(shownParsed, descParsed, pveEffective, rawParsed) {
    const shown = shownParsed || { segs: [], def: null, defExplicit: false };
    const desc = descParsed || null;
    const raw = rawParsed || null;
    const norm = s => String(s || "")
      .replace(/[（(][^（）()]*(?:boss|Boss|BOSS)[^（）()]*[）)]/g, "")
      .replace(/[\s\u3000{}【】\[\]（）()；;，,。.：:、！!?？\-—_/\\|<>:=a-zA-Z0-9#]/g, "");
    const sim = (a0, b0) => {
      const a = norm(a0), b = norm(b0);
      if (!a || !b) return { score: 0, common: 0 };
      if (a === b) return { score: 1, common: a.length };
      if (a.length >= 4 && b.includes(a)) return { score: 0.8 + 0.2 * (a.length / b.length), common: a.length };
      if (b.length >= 4 && a.includes(b)) return { score: 0.8 + 0.2 * (b.length / a.length), common: b.length };
      const grams = s => { const m = new Map(); for (let i = 0; i < s.length - 1; i++) { const g = s.slice(i, i + 2); m.set(g, (m.get(g) || 0) + 1); } return m; };
      const A = grams(a), B = grams(b);
      let hit = 0, na = 0, nb = 0, commonChars = 0;
      for (const v of A.values()) na += v;
      for (const v of B.values()) nb += v;
      for (const [k, v] of A) {
        if (B.has(k)) {
          const c = Math.min(v, B.get(k));
          hit += c;
          if (commonChars < c * 2) commonChars = c * 2;
        }
      }
      return { score: (na && nb) ? 2 * hit / (na + nb) : 0, common: commonChars };
    };
    const cleanNote = (s, bossState) => {
      const t = trimEdges(String(s || "")).replace(/[（）()]+$/, "").replace(/^[（(]+/, "").trim();
      if (!t) return "";
      // 纯状态复述（「boss有效」「其余无效」等）已由 ◆/◇/◈ 图标表达，不再重复写在段末；
      // 但「提升伤害效果」这类点名范围说明保留，方便看懂部分有效指的是哪一部分。
      if (/^(?:部分)?boss(?:有效|无效|免疫)$/i.test(t)) return "";
      if (/^(?:其余|其他|其它)(?:效果|特效)?(?:有效|无效)$/.test(t)) return "";
      return t;
    };
    const descSegs = (desc && desc.segs) || [];
    const rawSegs = (raw && raw.segs) || [];
    const usedRaw = new Set();
    // 显式独立尾标/其余无效 > 未标注一律按有效 = 1（pve_effective=false 噪声太大，不再参与显示判定）
    const effectiveDef = shown.defExplicit ? shown.def
      : (desc && desc.defExplicit ? desc.def : 1);
    const segs = (shown.segs || []).map(sg => {
      // 匹配剥定义块之前的原解析段（显示段被剥定义块后位置前移）
      let bestRaw = -1, bestRawScore = 0;
      for (let i = 0; i < rawSegs.length; i++) {
        if (usedRaw.has(i)) continue;
        const { score } = sim(sg.text, rawSegs[i].text);
        if (score > bestRawScore) { bestRawScore = score; bestRaw = i; }
      }
      const rs = bestRaw >= 0 && bestRawScore >= 0.78 ? rawSegs[bestRaw] : null;
      if (rs) usedRaw.add(bestRaw);
      // 匹配官方 desc 对应句
      let bestD = -1, bestDScore = 0, bestDCommon = 0;
      for (let i = 0; i < descSegs.length; i++) {
        const { score, common } = sim(sg.text, descSegs[i].text);
        if (score > bestDScore) { bestDScore = score; bestD = i; bestDCommon = common; }
      }
      const ds = bestD >= 0 && bestDScore >= 0.5 && bestDCommon >= 4 ? descSegs[bestD] : null;

      let boss = sg.boss != null ? sg.boss : null;
      let partial = !!sg.partial;
      let note = cleanNote(sg.note, boss);
      if (boss == null && !partial) {
        if (ds && (ds.boss != null || ds.partial)) {
          boss = ds.boss != null ? ds.boss : null;
          partial = !!ds.partial;
          if (!note) note = cleanNote(ds.note, boss);
        } else if (rs && rs.boss != null) {
          boss = rs.boss;
          partial = !!rs.partial;
          if (!note) note = cleanNote(rs.note, boss);
        }
      }
      // 有逐段结论时，部分有效/混合结论优先；普通有效/无效不带「其余无效」残留备注
      if (note && /^(?:其余|其他)(?:效果|特效)?(?:有效|无效)$/.test(note) && effectiveDef === (note.includes("无效") ? 0 : 1)) note = "";
      return { text: sg.text, note, boss, partial: partial && boss !== 1 ? true : partial };
    });
    return { segs, def: effectiveDef };
  }

  /* @@SOUL_PARSER_END@@ */
  /* 覆盖值的键用效果文本指纹，段落顺序变了也不会张冠李戴。 */
  function segFingerprint(text) {
    const s = String(text || "");
    let h = 5381;
    for (let i = 0; i < s.length; i++) h = ((h * 33) ^ s.charCodeAt(i)) >>> 0;
    return h.toString(36) + "-" + s.length;
  }

  /* ---------- 全局悬浮搜索球：图鉴 / 阵容 / 体系共用同一位置与拖动逻辑 ---------- */
  const SEARCH_FAB_LEGACY_KEYS = ["seer_m_lineup_fab_pos", "seer_m_sys_fab_pos"];
  const FAB_LONG_MS = 380;
  const FAB_SLOP = 8;
  let searchFabResizeBound = false;
  function searchFabPosRead() {
    const parse = raw => {
      try {
        const p = raw ? JSON.parse(raw) : null;
        return p && Number.isFinite(+p.x) && Number.isFinite(+p.y)
          ? { x: Math.round(+p.x), y: Math.round(+p.y) } : null;
      } catch (e) { return null; }
    };
    let raw = null;
    try { raw = localStorage.getItem(M.LS.searchFabPos); } catch (e) { }
    const pos = parse(raw);
    if (pos) return pos;
    // 兼容旧版各页面独立存放的位置：读到时迁移到共享键并清掉旧键。
    for (let i = 0; i < SEARCH_FAB_LEGACY_KEYS.length; i++) {
      let legacy = null;
      try { legacy = localStorage.getItem(SEARCH_FAB_LEGACY_KEYS[i]); } catch (e) { }
      const old = parse(legacy);
      if (!old) continue;
      searchFabPosSave(old);
      return old;
    }
    return null;
  }
  function searchFabPosSave(pos) {
    const p = pos ? { x: Math.round(pos.x), y: Math.round(pos.y) } : null;
    try {
      if (p) localStorage.setItem(M.LS.searchFabPos, JSON.stringify(p));
      else localStorage.removeItem(M.LS.searchFabPos);
      SEARCH_FAB_LEGACY_KEYS.forEach(k => localStorage.removeItem(k));
    } catch (e) { }
  }
  function searchFabClamp(fab, x, y) {
    const r = fab.getBoundingClientRect();
    const w = r.width || 54, h = r.height || 54;
    const tab = document.querySelector("#tabbar");
    const tabH = tab ? tab.getBoundingClientRect().height : 0;
    const pad = 8;
    const minX = pad, maxX = Math.max(minX, (window.innerWidth || 390) - w - pad);
    const minY = pad, maxY = Math.max(minY, (window.innerHeight || 800) - h - Math.max(pad, tabH + pad));
    return { x: Math.min(maxX, Math.max(minX, x)), y: Math.min(maxY, Math.max(minY, y)) };
  }
  function searchFabApply(fab) {
    if (!fab) return;
    const pos = searchFabPosRead();
    if (!pos) {
      fab.style.left = fab.style.top = fab.style.right = fab.style.bottom = "";
      return;
    }
    const c = searchFabClamp(fab, pos.x, pos.y);
    fab.style.left = c.x + "px";
    fab.style.top = c.y + "px";
    fab.style.right = "auto";
    fab.style.bottom = "auto";
  }
  function searchFabInit(fab) {
    if (!fab) return;
    fab.setAttribute("data-search-fab", "1");
    searchFabApply(fab);
    if (!searchFabResizeBound) {
      searchFabResizeBound = true;
      window.addEventListener("resize", () => {
        document.querySelectorAll("[data-search-fab]").forEach(searchFabApply);
      });
    }
    if (fab.dataset.fabDragBound === "1") return;
    fab.dataset.fabDragBound = "1";
    let st = null;
    let suppressClick = false;
    const clearTimer = s => { if (s && s.timer) { clearTimeout(s.timer); s.timer = 0; } };
    const releaseCapture = id => {
      try { if (fab.hasPointerCapture && fab.hasPointerCapture(id)) fab.releasePointerCapture(id); } catch (e) { }
    };
    const finish = (e, save) => {
      if (!st || (e && e.pointerId !== st.id)) return;
      const s = st; st = null;
      clearTimer(s);
      if (s.dragging) {
        fab.classList.remove("dragging");
        if (save && s.moved) {
          const r = fab.getBoundingClientRect();
          searchFabPosSave({ x: r.left, y: r.top });
        }
        suppressClick = true;
      }
      releaseCapture(s.id);
    };
    fab.addEventListener("pointerdown", e => {
      if (e.pointerType === "mouse" && e.button !== 0) return;
      if (st) return;
      suppressClick = false;
      const r = fab.getBoundingClientRect();
      st = { id: e.pointerId, x0: e.clientX, y0: e.clientY, left: r.left, top: r.top, dragging: false, moved: false, timer: 0 };
      try { fab.setPointerCapture(e.pointerId); } catch (err) { }
      st.timer = setTimeout(() => {
        if (!st) return;
        st.dragging = true;
        fab.classList.add("dragging");
      }, FAB_LONG_MS);
    });
    fab.addEventListener("pointermove", e => {
      if (!st || e.pointerId !== st.id) return;
      const dx = e.clientX - st.x0, dy = e.clientY - st.y0;
      if (!st.dragging) {
        if (Math.hypot(dx, dy) > FAB_SLOP) {
          const s = st; st = null; clearTimer(s); releaseCapture(s.id); suppressClick = true;
        }
        return;
      }
      e.preventDefault();
      if (dx || dy) st.moved = true;
      const c = searchFabClamp(fab, st.left + dx, st.top + dy);
      fab.style.left = c.x + "px";
      fab.style.top = c.y + "px";
      fab.style.right = "auto";
      fab.style.bottom = "auto";
    }, { passive: false });
    fab.addEventListener("pointerup", e => finish(e, true));
    fab.addEventListener("pointercancel", e => {
      if (!st || e.pointerId !== st.id) return;
      const wasDrag = st.dragging;
      finish(e, wasDrag);
    });
    fab.addEventListener("lostpointercapture", e => {
      if (!st || e.pointerId !== st.id) return;
      const wasDrag = st.dragging;
      finish(e, wasDrag);
    });
    fab.addEventListener("click", e => {
      if (!suppressClick) return;
      suppressClick = false;
      e.preventDefault();
      e.stopImmediatePropagation();
    }, true);
    fab.addEventListener("contextmenu", e => e.preventDefault());
    fab.addEventListener("dragstart", e => e.preventDefault());
  }

  Object.assign(M, {
    ATTR_SORTED, pickCols,
    attrChipContent, attrIconSrc, attrIconFb, syncAttrLists,
    skillIcon, attrSlotIcon, skillAttrIcons, avatarImg,
    peakBadges, BAN_SVG,
    openSectionFilter, chipBarHtml,
    termInfo, stripLinkNotes, termOwnerOfText,
    skillOfKey,
    parseSoulBoss, segFingerprint, soulClean, parseInlineDefs, resolveSoulSegs,
    linkEnds,
    CANVAS_SIZE, noteDataHeight, canvasFrameOf, canvasFontLevel,
    systemCanvasViewportWidth, systemCanvasFit, systemCanvasModel,
    canvasLabelMetrics,
    systemCanvasBoxes, systemCanvasLines, systemCanvasSvgInner,
    prefs: { getAttrStrict, setAttrStrict, getAttrComboIcon, setAttrComboIcon },
    searchFab: { read: searchFabPosRead, save: searchFabPosSave, clamp: searchFabClamp, apply: searchFabApply, init: searchFabInit },
  });
})();
