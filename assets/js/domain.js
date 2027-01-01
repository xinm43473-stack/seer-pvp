/* 跨端共用纯逻辑层（无 DOM / 无网络 / 不依赖宿主全局）。
   手机端 index.html 通过 <script src="assets/js/domain.js"> 加载；
   桌面模板由 scripts/rebuild_view.py 抽取 @@DOMAIN_BEGIN@@..@@DOMAIN_END@@ 内联。
   更新与筛选规则只在 本文件 维护一份。 */
(function () {
  "use strict";
  /* @@DOMAIN_BEGIN@@ */
  const SpiritDomain = (() => {
    const SCHEMA = 2;
    const STAT_KEYS = ["hp", "atk", "def", "sp_atk", "sp_def", "spd"];
    const BASE_ATTRS = ["草", "水", "火", "飞行", "电", "机械", "地面", "普通", "冰", "超能", "战斗", "光", "暗影",
      "神秘", "龙", "圣灵", "次元", "远古", "邪灵", "自然", "王", "混沌", "神灵", "轮回", "虫", "虚空"];
    // 官方 glossary_entry 的 kind=1 里混入过以「该/此」开头的通用效果句；跨端统一按非专属词处理。
    const GENERIC_TERM_NAME_RE = /^(该|此)/;
    const AUTO_FIELDS = ["name", "attr", "soul_mark", "soulmarks", "base_stats", "tags", "rid", "skills", "race", "avatar", "portrait"];

    function num(v, d) {
      const n = Number(v);
      return Number.isFinite(n) ? n : (d === undefined ? 0 : d);
    }

    function cleanText(text) {
      return String(text || "")
        .replace(/\[sprite[^\]]*\]/g, "")
        .replace(/\[color=[^\]]*\]|\[\/color\]/g, "")
        .replace(/\[[a-z][a-z0-9_=# /-]*\]/gi, "")
        .replace(/<br\s*\/?>/gi, "\n")
        .replace(/[{}]/g, "")
        .replace(/\|/g, "\n")
        .replace(/　/g, " ")
        .trim();
    }

    function isSkillList(arr) {
      return Array.isArray(arr) && arr.length > 0 && typeof arr[0] === "object" && arr[0] !== null && ("n" in arr[0]);
    }

    function raceFromStats(st) {
      const src = st || {};
      let total = num(src.total, 0);
      if (!total) total = STAT_KEYS.reduce((s, k) => s + num(src[k], 0), 0);
      return { race: STAT_KEYS.map(k => num(src[k], 0)).concat(total), total: total };
    }

    // 与手机端原实现一致：manual_import=true 或 knowledge_ver===SCHEMA 为权威。
    function isAuth(u) {
      return !!(u && typeof u === "object" && (u.manual_import === true || u.knowledge_ver === SCHEMA));
    }

    function validField(field, v) {
      if (v === undefined || v === null || v === "") return false;
      if (field === "skills") return isSkillList(v);
      if (field === "name") return !/^#\d+$/.test(String(v));
      if (field === "race") return Array.isArray(v) && v.some(Boolean);
      if (field === "soulmarks") return Array.isArray(v) && v.length > 0;
      if (field === "tags") return Array.isArray(v);
      return true;
    }

    // 自动资料合并门禁：只覆盖白名单字段；manual_import 且 soul_manual===false 时不碰魂印相关字段；
    // 备注/定位/评级/重点技能/种族标记等用户人工字段不在表中，绝不被覆盖。
    function mergeFields(target, u) {
      if (!isAuth(u)) return target;
      const skipSoul = u.manual_import === true && u.soul_manual === false;
      for (let i = 0; i < AUTO_FIELDS.length; i++) {
        const f = AUTO_FIELDS[i];
        if (skipSoul && (f === "soul_mark" || f === "soulmarks" || f === "tags")) continue;
        if (validField(f, u[f])) target[f] = u[f];
      }
      return target;
    }

    function isDisplayable(u) {
      return !!(u && typeof u === "object" && (u.is_new || u.manual_import || isAuth(u)));
    }

    // 魂印标签三模式：any=任一命中（默认），all=都包含，only=只包含所选标签（与手机端原 soulTagMatch 完全一致）。
    function matchTags(tags, want, mode) {
      const have = new Set((tags || []).map(String));
      const selected = new Set((want instanceof Set ? Array.from(want) : (Array.isArray(want) ? want : [])).map(String));
      if (!selected.size) return true;
      if (mode === "all") return Array.from(selected).every(t => have.has(t));
      if (mode === "only") return have.size === selected.size && Array.from(selected).every(t => have.has(t));
      return Array.from(selected).some(t => have.has(t));
    }

    function bestSoulText(marks) {
      const sm = Array.isArray(marks) ? marks.slice() : [];
      if (!sm.length) return "";
      sm.sort((a, b) => num(b && b.id) - num(a && a.id));
      const best = sm[0];
      return String(best.formatted || best.text || best.desc || "");
    }

    // 不在静态全量库里的更新记录节点投影：与手机端原 libraryNode 的 !it 分支字段完全一致。
    function updateOnlyLibNode(u, key) {
      const soulUsable = !(u.manual_import && u.soul_manual === false);
      return {
        k: key, id: Number(key),
        name: validField("name", u.name) ? String(u.name) : ("#" + key),
        attr: u.attr || "",
        soul_mark: soulUsable ? (u.soul_mark || "") : "",
        soulmarks: soulUsable && Array.isArray(u.soulmarks) ? u.soulmarks : [],
        skills: isSkillList(u.skills) ? u.skills : [],
        portrait: u.portrait || "", avatar: u.avatar || "", rid: u.rid,
        race: Array.isArray(u.race) ? u.race : null,
        tags: soulUsable && Array.isArray(u.tags) ? u.tags : [],
        roles: [], classes: [], note: "", rating: ""
      };
    }

    // 动态属性词表：基础 26 词 + 新单属性（element_types），长词在前。
    function attrWords(extraTypes) {
      const out = [];
      const push = v => {
        const s = String(v == null ? "" : v).trim();
        if (s && s.length <= 6 && !/[·・/、,，+\s]/.test(s) && out.indexOf(s) < 0) out.push(s);
      };
      if (Array.isArray(extraTypes)) extraTypes.forEach(push);
      BASE_ATTRS.forEach(push);
      return out.sort((a, b) => (b.length - a.length) || a.localeCompare(b, "zh"));
    }

    // 贪心切分：依次跳过前导分隔符并匹配当前最长属性词（与手机端原 attrParts 行为一致）。
    function attrParts(text, words) {
      let rest = String(text == null ? "" : text).trim();
      if (!rest || rest === "—" || rest === "-") return [];
      const dict = (Array.isArray(words) && words.length ? words : attrWords([])).slice();
      const out = [];
      let guard = 0;
      while (rest && guard++ < 8) {
        rest = rest.replace(/^[\s·・/、,，+]+/, "");
        let hit = "";
        for (let i = 0; i < dict.length; i++) {
          if (rest.indexOf(dict[i]) === 0) { hit = dict[i]; break; }
        }
        if (!hit) break;
        out.push(hit);
        rest = rest.slice(hit.length);
      }
      return out;
    }

    function matchAttr(text, want, strict, words) {
      const w = want instanceof Set ? Array.from(want) : (Array.isArray(want) ? want : []);
      if (!w.length) return true;
      const parts = attrParts(text, words);
      if (!w.every(a => parts.indexOf(a) !== -1)) return false;
      return !strict || parts.length === w.length;
    }

    function skillsTextOf(rows) {
      if (!Array.isArray(rows)) return "";
      return rows.map(s => {
        if (s && typeof s === "object") return [s.n, s.name, s.e, s.effect, s.d, s.desc].filter(Boolean).join(" ");
        return String(s || "");
      }).join("\n");
    }

    function searchStatic(o) {
      o = o || {};
      const list = [
        o.staticSoul || "",
        o.skillsText != null ? o.skillsText : skillsTextOf(o.skills),
        Array.isArray(o.tags) ? o.tags.join(" ") : "",
        Array.isArray(o.keys) ? o.keys.join(" ") : "",
        Array.isArray(o.mechanics) ? o.mechanics.join(" ") : ""
      ];
      return list.map(x => (x == null ? "" : String(x))).filter(Boolean).join("\n").toLowerCase();
    }

    function searchText(o, staticPart) {
      o = o || {};
      const base = [
        o.name, o.id, o.k, o.attr,
        Array.isArray(o.classes) ? o.classes.join(" ") : o.classes,
        Array.isArray(o.roles) ? o.roles.join(" ") : o.roles,
        o.note, o.editor_note, o.rating, o.tier,
        Array.isArray(o.systems) ? o.systems.join(" ") : o.systems,
        o.soul || ""
      ];
      const head = base.map(x => (x == null ? "" : String(x))).filter(Boolean).join("\n").toLowerCase();
      const tail = staticPart !== undefined ? String(staticPart || "") : searchStatic(o);
      if (!head) return tail;
      if (!tail) return head;
      return head + "\n" + tail;
    }
    function timeOf(v) {
      const t = Date.parse(String(v || ""));
      return Number.isFinite(t) ? t : 0;
    }

    function mergeOwners(a, b) {
      const out = {};
      const names = new Set(Object.keys(a || {}).concat(Object.keys(b || {})));
      names.forEach(n => {
        const arr = [];
        const addAll = list => {
          if (!Array.isArray(list)) return;
          list.forEach(v => { const s = String(v); if (s && arr.indexOf(s) < 0) arr.push(s); });
        };
        addAll(a && a[n]);
        addAll(b && b[n]);
        out[n] = arr;
      });
      return out;
    }

    // 合并两份 spirit_updates.json：spirits 按键按 updated_at 取新（相等或缺失偏向 b），knowledge 取并集。
    function mergeUpdateDocs(a, b) {
      const da = (a && typeof a === "object" && !Array.isArray(a)) ? a : {};
      const db = (b && typeof b === "object" && !Array.isArray(b)) ? b : {};
      const out = Object.assign({}, da, db);
      out.spirits = Object.assign({}, da.spirits || {});
      const sb = db.spirits || {};
      Object.keys(sb).forEach(k => {
        const inc = sb[k];
        const cur = out.spirits[k];
        if (inc && (!cur || timeOf(inc.updated_at) >= timeOf(cur.updated_at))) out.spirits[k] = inc;
      });
      const ka = (da.knowledge && typeof da.knowledge === "object") ? da.knowledge : {};
      const kb = (db.knowledge && typeof db.knowledge === "object") ? db.knowledge : {};
      if (Object.keys(ka).length || Object.keys(kb).length) {
        const kn = {};
        const keys = new Set(Object.keys(ka).concat(Object.keys(kb)));
        keys.forEach(key => {
          const va = ka[key], vb = kb[key];
          if (key === "element_types") {
            const arr = [];
            (Array.isArray(va) ? va : []).concat(Array.isArray(vb) ? vb : []).forEach(x => {
              if (x && arr.indexOf(x) < 0) arr.push(x);
            });
            kn[key] = arr;
          } else if (key === "term_owners") {
            kn[key] = mergeOwners(va, vb);
          } else if (va && typeof va === "object" && !Array.isArray(va) && vb && typeof vb === "object" && !Array.isArray(vb)) {
            kn[key] = Object.assign({}, va, vb);
          } else {
            kn[key] = vb !== undefined ? vb : va;
          }
        });
        out.knowledge = kn;
      }
      if (da.meta || db.meta) out.meta = Object.assign({}, da.meta || {}, db.meta || {});
      return out;
    }

    const K = JSON.parse('["terms","term_owners","soul_official","pet_souls","attr_types","attr_icons","element_types"]');
    function knowledgeInit() {
      const o = {};
      K.forEach(k => { o[k] = (k === 'element_types') ? [] : {}; });
      return o;
    }
    function knowledgeEnsure(kn) {
      const keys = K;
      for (const k of keys) {
        const wantArr = (k === 'element_types');
        if (!kn[k] || typeof kn[k] !== 'object' || Array.isArray(kn[k]) !== wantArr) kn[k] = wantArr ? [] : {};
      }
      return kn;
    }
    function normOfficialSoul(row) {
      if (!row || typeof row !== 'object') return null;
      const d = String(row.d != null ? row.d : (row.desc != null ? row.desc : '')).trim();
      if (!d) return null;
      const out = { d: d, p: (row.p != null ? !!Number(row.p) : !!row.pve_effective) ? 1 : 0 };
      const x = row.x && typeof row.x === 'object' ? row.x : (row.defs && typeof row.defs === 'object' ? row.defs : null);
      if (x && Object.keys(x).length) out.x = x;
      return out;
    }
    function knowledgeApply(kn, patch, hostAttrTypes) {
      const res = { termChanged: false, attrChanged: false, factsChanged: false };
      if (!kn || !patch || typeof patch !== 'object') return res;
      knowledgeEnsure(kn);
      const T = patch[K[0]], TO = patch[K[1]], SO = patch[K[2]], PS = patch[K[3]], AT = patch[K[4]], AI = patch[K[5]], ET = patch[K[6]];
      if (T && typeof T === 'object') {
        Object.keys(T).forEach(name => {
          const desc = String(T[name] == null ? '' : T[name]).trim();
          if (!name || !desc) return;
          if (kn[K[0]][name] !== desc) res.termChanged = true;
          kn[K[0]][name] = desc;
        });
      }
      if (TO && typeof TO === 'object') {
        Object.keys(TO).forEach(name => {
          const add = (Array.isArray(TO[name]) ? TO[name] : []).map(String).filter(Boolean);
          if (!name || !add.length) return;
          const cur = Array.isArray(kn[K[1]][name]) ? kn[K[1]][name].slice() : [];
          let added = false;
          add.forEach(id => { if (!cur.includes(id)) { cur.push(id); added = true; } });
          if (added) { kn[K[1]][name] = cur; res.factsChanged = true; }
        });
      }
      if (SO && typeof SO === 'object') {
        Object.keys(SO).forEach(sid => {
          const row = normOfficialSoul(SO[sid]);
          if (!row) return;
          const key = String(sid);
          if (JSON.stringify(kn[K[2]][key] || null) !== JSON.stringify(row)) res.factsChanged = true;
          kn[K[2]][key] = row;
        });
      }
      if (PS && typeof PS === 'object') {
        Object.keys(PS).forEach(pid => {
          const list = (Array.isArray(PS[pid]) ? PS[pid] : []).map(Number).filter(Number.isFinite);
          if (!list.length) return;
          const next = Array.from(new Set(list)).sort((a, b) => b - a);
          if ((kn[K[3]][String(pid)] || []).join(',') !== next.join(',')) res.factsChanged = true;
          kn[K[3]][String(pid)] = next;
        });
      }
      if (AT && typeof AT === 'object') {
        Object.keys(AT).forEach(rawName => {
          const name = String(rawName || '').replace(/\s+/g, '');
          const id = Number(AT[rawName]);
          if (!name || !Number.isFinite(id) || id <= 0) return;
          if (kn[K[4]][name] !== id || (hostAttrTypes && hostAttrTypes[name] !== id)) res.attrChanged = true;
          kn[K[4]][name] = id;
          if (hostAttrTypes && typeof hostAttrTypes === 'object') hostAttrTypes[name] = id;
        });
      }
      if (AI && typeof AI === 'object') {
        Object.keys(AI).forEach(id => {
          const v = String(AI[id] || '');
          if (/^\/media\/pettype\/\d+\.png$/.test(v) && kn[K[5]][String(id)] !== v) {
            kn[K[5]][String(id)] = v;
            res.attrChanged = true;
          }
        });
      }
      if (Array.isArray(ET)) {
        ET.forEach(name => {
          const n = String(name || '').replace(/[\s·・\/、,，+]+/g, '');
          if (n && !kn[K[6]].includes(n)) { kn[K[6]].push(n); res.attrChanged = true; }
        });
      }
      return res;
    }
    function knowledgeToDoc(kn) {
      knowledgeEnsure(kn);
      const out = knowledgeInit();
      K.forEach(k => {
        if (k === 'element_types') out[k] = kn[k].slice();
        else Object.keys(kn[k]).forEach(key => { out[k][key] = (k === 'pet_souls' || k === 'term_owners') ? kn[k][key].slice() : (k === 'soul_official' ? Object.assign({}, kn[k][key]) : kn[k][key]); });
      });
      return out;
    }

    return {
      SPIRIT_UPDATE_SCHEMA: SCHEMA,
      BASE_ATTRS: BASE_ATTRS,
      GENERIC_TERM_NAME_RE: GENERIC_TERM_NAME_RE,
      num: num,
      cleanText: cleanText,
      isSkillList: isSkillList,
      raceFromStats: raceFromStats,
      isAuth: isAuth,
      validField: validField,
      mergeFields: mergeFields,
      isDisplayable: isDisplayable,
      matchTags: matchTags,
      attrWords: attrWords,
      attrParts: attrParts,
      matchAttr: matchAttr,
      bestSoulText: bestSoulText,
      updateOnlyLib: updateOnlyLibNode,
      skillsTextOf: skillsTextOf,
      searchStatic: searchStatic,
      searchText: searchText,
      mergeUpdateDocs: mergeUpdateDocs,
      knowledgeInit: knowledgeInit,
      knowledgeApply: knowledgeApply,
      knowledgeToDoc: knowledgeToDoc
    };
  })();
  /* @@DOMAIN_END@@ */
  if (typeof window !== "undefined") window.SpiritDomain = SpiritDomain;
})();
