/* 跨端共用的精灵更新引擎（手机端与桌面 HTML 同源复用）。
   从手机端原更新链路单源抽离：双源候选扫描（SeerAPI + 官方 Unity CDN）、全量技能/魂印原子校验、
   官方离线兜底、属性表动态扩充、本机图片缓存与 spirit_updates.json 读写。
   所有宿主状态、知识层与桥接对象均通过 deps 注入，不在引擎内写死。 */
(function () {
  "use strict";
  /* @@SPIRIT_LINK_BEGIN@@ */
  const SpiritLink = (() => {
    function create(deps) {
      const D = deps.domain;
      const cleanRemoteText = D.cleanText;
      const num = D.num;
      const raceFromStats = D.raceFromStats;
      const GENERIC_TERM_NAME_RE = D.GENERIC_TERM_NAME_RE || /^(该|此)/;
      // 远端 base / H5 域名由宿主（core.js）注入单一来源；缺省保留兜底值，兼容桌面模板内联未传 deps 的旧路径。
      const SEER_API = deps.seerApiBase || "https://api.seerapi.com/v1";
      const SEER_API_TIMEOUT_MS = 25000;
      const SEER_API_RETRY_DELAY_MS = 260;
      const sleep = ms => new Promise(r => setTimeout(r, ms));
      const H5_ASSET = deps.h5AssetBase || "https://seerh5.61.com/resource/assets/";
      const BASE_STAT_KEYS = ["hp", "atk", "def", "sp_atk", "sp_def", "spd"];
      const SPIRIT_UPDATE_SCHEMA = D.SPIRIT_UPDATE_SCHEMA;
      const TYPE_NAME_CACHE = deps.typeNameCache || new Map();
      const BUNDLE_ATTR_ICON_IDS = deps.bundleIconIds || new Set();
      const remoteAsset = deps.remoteAsset;
      const ASSET_PREFIX = deps.assetPrefix || "../assets/";
      const KNOWLEDGE = deps.knowledgeObj;
      const LS = { spiritUpdates: deps.lsKey || "seer_m_spirit_updates" };

      // 宿主状态视图：抽取代码里的 state.xxx 读写全部经 getter/setter 转发到 deps。
      const state = {
        get spiritUpdates() { return deps.getSpirits(); },
        set spiritUpdates(v) { deps.setSpirits(v); },
        get spiritUpdateMeta() { return deps.getMeta(); },
        set spiritUpdateMeta(v) { deps.setMeta(v); },
        get dataRev() { return deps.getRev(); },
        set dataRev(v) { deps.setRev(v); },
        get bridge() { return deps.getBridgeUrl(); },
        get bridgeFeatures() { return deps.getBridgeFeatures(); },
        get library() { return deps.getLibraryState(); },
        get libraryMap() { return deps.getLibraryMap(); },
      };
      const Bridge = {
        ping: () => bridgeCall().ping(),
        get: p => bridgeCall().get(p),
        post: (p, b) => bridgeCall().post(p, b),
        postState: (n, o) => bridgeCall().postState(n, o),
      };
      function bridgeCall() {
        const b = deps.getBridge();
        if (!b) throw new Error("本地服务未连接");
        return b;
      }
      const nodeMap = {
        forEach: cb => (deps.getNodeMap() || { forEach: () => {} }).forEach(cb),
      };
      async function loadLibrary() { return deps.loadLibrary(); }
      function registerRuntimeKnowledge(patch) { return deps.registerKnowledge(patch); }
      function knowledgeDoc() { return deps.knowledgeDoc(); }

  const SPIRIT_SYNC = { pageSize: 200, idMin: 1, idMax: 999999999, skillWorkers: 5, skillDelayMs: 24, retries: 2 };
  const SKILL_CATS = { 1: "物理攻击", 2: "特殊攻击", 3: "属性技能", 4: "属性技能" };
  /* 官方 skill_effect 模板参数：异常状态 / 六维属性 / 双方称谓。
     与 SeerAPI skill_effect_param 的 infos 顺序一致。 */
  const EFFECT_STATUS_NAMES = [
    "麻痹", "中毒", "烧伤", "", "寄生", "冻伤", "害怕", "疲惫", "睡眠", "石化", "混乱", "衰弱",
    "山神守护", "易燃", "狂暴", "冰封", "流血", "", "", "瘫痪", "失明", "", "焚烬", "诅咒",
    "烈焰诅咒", "致命诅咒", "虚弱诅咒", "感染", "束缚", "失神", "沉默", "臣服", "凝滞", "星赐",
    "星哲", "超频", "沸涌", "砥砺", "星赎", "神游", "空定", "狂信", "雷解", "渐冻", "魇昧",
  ];
  const EFFECT_STAT_NAMES = ["攻击", "防御", "特攻", "特防", "速度", "命中"];
  const EFFECT_SIDE_NAMES = ["自身", "对手"];
  /* 官方模板里只占位 1 个 {n}、实际却按整组参数下发的复合效果 */
  const EFFECT_COMPOSITE_ARGS = { 538: 6, 433: 7 };


  function formatOfficialNumber(raw) {
    let v = Number(raw);
    if (!Number.isFinite(v)) return "0";
    if (v > 2147483647) v -= 4294967296;
    return String(v);
  }
  function formatOfficialStatBuffs(args, start) {
    const parts = [];
    for (let i = 0; i < EFFECT_STAT_NAMES.length; i++) {
      const v = Number(args[start + i]) || 0;
      if (!v) continue;
      parts.push(EFFECT_STAT_NAMES[i] + (v > 0 ? "+" : "") + v);
    }
    return parts.join("，");
  }
  function officialEffectArgsCount(eid, tpl) {
    if (EFFECT_COMPOSITE_ARGS[eid] != null) return EFFECT_COMPOSITE_ARGS[eid];
    let max = -1;
    String(tpl || "").replace(/\{(\d+)\}/g, (m, i) => { max = Math.max(max, Number(i)); return m; });
    return max + 1;
  }
  function formatOfficialEffectText(eid, tpl, args) {
    tpl = String(tpl || "").trim();
    if (!tpl) return "";
    const a = Array.isArray(args) ? args : [];
    if (eid === 538) {
      const buffs = formatOfficialStatBuffs(a, 0);
      return tpl.replace(/\{0\}/g, buffs || "强化");
    }
    if (eid === 433) {
      const buffs = formatOfficialStatBuffs(a, 1);
      return tpl.replace(/\{0\}/g, formatOfficialNumber(a[0])).replace(/\{1\}/g, buffs || "强化");
    }
    if (eid === 2592) {
      return tpl
        .replace(/\{0\}/g, EFFECT_SIDE_NAMES[Number(a[0])] || "")
        .replace(/\{1\}/g, EFFECT_STAT_NAMES[Number(a[1])] || "");
    }
    if (eid === 1655) {
      const ppText = ["", "降低对手所有技能1点PP值并", "降低对手所有技能2点PP值并"][Number(a[1])] || "";
      return tpl
        .replace(/\{0\}/g, formatOfficialNumber(a[0]))
        .replace(/\{1\}/g, ppText)
        .replace(/\{2\}/g, formatOfficialNumber(a[2]));
    }
    return tpl.replace(/\{(\d+)\}/g, (m, idxStr, offset, whole) => {
      const idx = Number(idxStr);
      if (idx >= a.length) return m;
      const raw = Number(a[idx]);
      const before = whole.slice(Math.max(0, offset - 3), offset);
      const after = whole.slice(offset + m.length, offset + m.length + 2);
      const statusContext = /(令对手|使对手|使对方|令自身|处于)$/.test(before) || /^状态/.test(after);
      if (statusContext && Number.isInteger(raw) && raw >= 0 && raw < EFFECT_STATUS_NAMES.length && EFFECT_STATUS_NAMES[raw]) {
        return EFFECT_STATUS_NAMES[raw];
      }
      return formatOfficialNumber(raw);
    });
  }
  async function formatOfficialSkillEffects(eids, templates, args) {
    const ids = Array.isArray(eids) ? eids : [];
    if (!ids.length) return "";
    const tpls = Array.isArray(templates) ? templates : [];
    const vals = Array.isArray(args) ? args : [];
    const counts = ids.map((eid, i) => officialEffectArgsCount(Number(eid), String(tpls[i] || "")));
    const sum = counts.reduce((a, b) => a + b, 0);
    if (sum !== vals.length) {
      /* 新效果可能也是复合参数：用 SeerAPI 的效果元数据校正 args_num（拿不到就维持原样） */
      for (let i = 0; i < ids.length; i++) {
        const eid = Number(ids[i]);
        if (EFFECT_COMPOSITE_ARGS[eid] != null) continue;
        try {
          const d = await apiJsonRetry("/skill_effect_type/" + eid, 0);
          const n = Number(d && d.args_num);
          if (Number.isFinite(n) && n >= 0) counts[i] = n;
        } catch (e) { }
      }
    }
    let cursor = 0;
    const out = [];
    for (let i = 0; i < ids.length; i++) {
      const n = counts[i] || 0;
      const a = vals.slice(cursor, cursor + n);
      cursor += n;
      const text = formatOfficialEffectText(Number(ids[i]), String(tpls[i] || ""), a).trim();
      if (text) out.push(text);
    }
    return out.join("；");
  }
  function effectListOf(raw) {
    if (Array.isArray(raw)) return raw;
    return raw && typeof raw === "object" ? [raw] : [];
  }
  function skillEffectTexts(sk) {
    const out = [];
    const add = raw => effectListOf(raw).forEach(x => {
      if (!x) return;
      const t = cleanRemoteText(x.info || x.analyze_info || x.text || "");
      if (t) out.push(t);
    });
    add(sk && sk.skill_effect);
    add(sk && sk.hide_effect);
    return out;
  }
  async function fetchSoulTagNames() {
    const map = new Map();
    try {
      const d = await apiJsonRetry("/soulmark_tag?expand=true&limit=100", 1);
      (d && (d.results || d.data || d.items) || []).forEach(row => {
        const id = Number(row && row.id);
        const name = String(row && row.name || "").trim();
        if (id && name) map.set(id, name);
      });
    } catch (e) { }
    return map;
  }
  async function fetchSkillForLibrary(ref) {
    const sid = Number(ref && ref.skill != null
      ? (typeof ref.skill === "object" ? ref.skill.id : ref.skill)
      : (ref && ref.id));
    if (!sid) return null;
    try {
      const sk = await apiJsonRetry("/skill/" + sid, SPIRIT_SYNC.retries);
      const comboId = sk.type && (typeof sk.type === "object" ? sk.type.id : sk.type);
      const tname = comboId ? await typeName(comboId) : "";
      const row = {
        id: Number(sk.id || sid),
        n: String(sk.name || ""),
        p: num(sk.power),
        pp: num(sk.max_pp),
        pr: num(sk.priority),
        cat: SKILL_CATS[(sk.category && (typeof sk.category === "object" ? sk.category.id : sk.category)) || 4] || "属性技能",
        t: tname || "普通",
        e: skillEffectTexts(sk).join("；"),
        d: cleanRemoteText(sk.info || ""),
        f: ref.is_fifth ? 1 : 0,
        a: ref.is_advanced ? 1 : 0,
        sp: ref.is_special ? 1 : 0,
        lv: ref.learning_level == null ? 0 : num(ref.learning_level),
        icon: comboId ? ASSET_PREFIX + "seerapi/pettype/" + comboId + ".png" : "",
        api: SEER_API + "/skill/" + Number(sk.id || sid),
      };
      if (sk.must_hit) row.mh = 1;
      if (Number(sk.accuracy) > 0) row.acc = Number(sk.accuracy);
      if (sk.crit_rate != null && Number.isFinite(Number(sk.crit_rate))) row.crit = Number(sk.crit_rate);
      return row;
    } catch (e) { return null; }
  }
  async function fetchSoulmarkForLibrary(ref, tagNames) {
    const sid = Number(ref && ref.id);
    if (!sid) return null;
    try {
      const d = await apiJsonRetry("/soulmark/" + sid, SPIRIT_SYNC.retries);
      if (!d || typeof d !== "object") return null;
      const raw = d.desc || d.desc_formatting_adjustment || d.analyze_desc || "";
      // 魂印正文允许上游暂时为空：只要接口返回了这条魂印记录，id / pve_effective / 标签就是合法事实，
      // 不能因正文为空丢弃记录导致永远无法达到完整 schema 而每周重复抓取。
      const text = cleanRemoteText(raw);
      const tags = [];
      effectListOf(d.tag).forEach(x => {
        const name = tagNames.get(Number(x && x.id));
        if (name && tags.indexOf(name) < 0) tags.push(name);
      });
      const rawFmt = d.desc_formatting_adjustment || d.analyze_desc || "";
      const out = {
        id: sid,
        text,
        desc: text,
        official_desc: text,
        formatted: cleanRemoteText(rawFmt) || text,
        tags,
      };
      if (typeof d.pve_effective === "boolean") out.pve_effective = d.pve_effective;
      return out;
    } catch (e) { return null; }
  }
  function soulmarkRefsOf(pet) {
    return Array.isArray(pet && pet.soulmark) ? pet.soulmark : (pet && pet.soulmark ? [pet.soulmark] : []);
  }
  async function fetchSoulmarksForRefs(refs, tagNames) {
    const out = [];
    for (let i = 0; i < refs.length; i++) {
      const sm = await fetchSoulmarkForLibrary(refs[i], tagNames || new Map());
      if (sm) out.push(sm);
    }
    out.sort((a, b) => num(b.id) - num(a.id));
    return out;
  }
  async function fetchSpiritCanonical(petId, tagNames) {
    try {
      const pet = await apiJsonRetry("/pet/" + encodeURIComponent(String(petId)), SPIRIT_SYNC.retries);
      if (!pet || !pet.id) return null;
      const soulmarks = await fetchSoulmarksForRefs(soulmarkRefsOf(pet), tagNames);
      return { pet, soulmarks };
    } catch (e) { return null; }
  }
  /* 官方术语表：按 kind 区分，kind=1 是精灵专属词（带 pet[].id 归属），其余是通用/时点词。
     更新精灵时只把新精灵拥有的专属词登记进运行时知识层，不把整份线上词表塞进包。 */
  async function fetchGlossaryTerms() {
    const out = new Map();
    let offset = 0;
    for (let page = 0; page < 20; page++) {
      const d = await apiJsonRetry("/glossary_entry?expand=true&limit=200&offset=" + offset, 1);
      const rows = Array.isArray(d && d.results) ? d.results : [];
      if (!rows.length) break;
      rows.forEach(row => {
        const name = String(row && row.name || "").trim();
        const desc = String(row && row.desc || "").trim();
        if (!name || !desc) return;
        const kind = Number(row && row.kind);
        const pets = new Set((Array.isArray(row && row.pet) ? row.pet : []).map(x => String(x && x.id)).filter(Boolean));
        const prev = out.get(name);
        if (prev && prev.desc.length >= desc.length) {
          pets.forEach(p => prev.pets.add(p));
          return;
        }
        if (prev && prev.pets) prev.pets.forEach(p => pets.add(p));
        out.set(name, { kind: Number.isFinite(kind) ? kind : 0, desc, pets });
      });
      if (!d || !d.next) break;
      offset += rows.length;
    }
    if (!out.size) throw new Error("专属名词表返回为空");
    return out;
  }
  /* 新精灵/存量修复都依赖权威专属词表：拉取失败必须让本次更新失败重试，不能静默写成空词典。 */
  async function fetchGlossaryRequired() {
    try { return await fetchGlossaryTerms(); }
    catch (e) { throw new Error("专属名词表获取失败，请检查网络后重试：" + String((e && e.message) || e)); }
  }
  const LOCAL_MEDIA_PREFIX = "/media/";
  function isLocalMediaPath(v) {
    return typeof v === "string" && v.indexOf(LOCAL_MEDIA_PREFIX) === 0;
  }
  function bridgeHasFeature(name) {
    // 能力位走 deps.getBridgeFeatures（core.js / 模板注入同一 getter），引擎内不再维护第二份 features 判空；
    // 桥存在性判断与原实现等价：state.bridge（即 deps.getBridgeUrl）为空视为未连桥。
    const feats = typeof deps.getBridgeFeatures === "function" ? deps.getBridgeFeatures() : state.bridgeFeatures;
    return !!state.bridge && Array.isArray(feats) && feats.indexOf(name) >= 0;
  }
  async function cacheRemoteMedia(dir, id, urls, force) {
    if (!bridgeHasFeature("asset-cache")) return "";
    const sid = String(id == null ? "" : id).replace(/[^\d]/g, "");
    if (!sid) return "";
    const list = (urls || []).map(u => String(u || "").trim()).filter(Boolean);
    if (!list.length) return "";
    try {
      const r = await Bridge.post("/api/asset-cache", { dir, id: sid, urls: list, force: !!force });
      if (r && r.ok && isLocalMediaPath(r.path)) return String(r.path);
    } catch (e) { }
    return "";
  }
  /* 包内没有对应图标的新增属性组合：在本机壳（具备统一 asset-cache 能力）上缓存到 /media/pettype，
     其余环境（预览/旧壳）自动使用包内路径或 data-fb 远端 jsDelivr 图标。 */
  async function cacheMissingTypeIcons(attrTypes) {
    if (!bridgeHasFeature("asset-cache")) return;
    const ids = Array.from(new Set(Object.values(attrTypes || {}).map(Number)))
      .filter(id => Number.isFinite(id) && id > 0 && !BUNDLE_ATTR_ICON_IDS.has(id) && !KNOWLEDGE.attr_icons[String(id)]);
    if (!ids.length) return;
    let idx = 0;
    const workers = [];
    const n = Math.min(4, ids.length);
    for (let w = 0; w < n; w++) {
      workers.push((async () => {
        while (idx < ids.length) {
          const id = ids[idx++];
          const p = await cacheRemoteMedia("pettype", id, [remoteAsset("pettype", id)], false);
          if (p) KNOWLEDGE.attr_icons[String(id)] = p;
        }
      })());
    }
    await Promise.all(workers);
  }
  /* 头像/立绘唯一出口：目标路径始终对应最新 rid 的 pet/head 与 pet/body。
     - 本机壳支持 asset-cache 时：已是指向当前 rid 的 /media 本地路径且非 force 直接跳过，不发请求；
     - 缓存成功写 /media 路径；缓存失败或当前环境不支持缓存时写 jsDelivr 远端 URL（页面自带 data-fb 兜底）；
     - 已有指向当前 rid 的正确本地路径绝不因一次网络失败被降级覆盖成远端地址。 */
  async function ensureSpiritMedia(upd, force) {
    if (!upd || upd.manual_import) return false;
    const rid = upd.rid != null && upd.rid !== "" ? upd.rid : upd.id;
    if (rid == null || rid === "") return false;
    const canCache = bridgeHasFeature("asset-cache");
    let changed = false;
    const jobs = [
      { field: "avatar", dir: "pet/head", urls: [remoteAsset("pet/head", rid), H5_ASSET + "pet/head/" + rid + ".png"] },
      { field: "portrait", dir: "pet/body", urls: [remoteAsset("pet/body", rid), H5_ASSET + "fightResource/pet/" + rid + ".png"] },
    ];
    await Promise.all(jobs.map(async j => {
      const cur = upd[j.field];
      const suffix = "/" + j.dir + "/" + rid + ".png";
      const curOkLocal = isLocalMediaPath(cur) && String(cur).endsWith(suffix);
      if (canCache && (force || !curOkLocal)) {
        const p = await cacheRemoteMedia(j.dir, rid, j.urls, force);
        if (p) { if (upd[j.field] !== p) { upd[j.field] = p; changed = true; } return; }
      }
      const remote = j.urls[0];
      if (!curOkLocal && upd[j.field] !== remote) { upd[j.field] = remote; changed = true; }
    }));
    return changed;
  }
  function parseInlineDefsSafe(text) {
    try { return (typeof deps.parseInlineDefs === "function") ? (deps.parseInlineDefs(String(text || "")) || {}) : {}; } catch (e) { return {}; }
  }
  /* 把一只更新精灵的魂印事实/专属词归属整理成运行时知识层补丁（与 assets/data/soul_official.js 同结构）。 */
  function knowledgePatchForSpirit(upd, glossary) {
    const patch = { terms: {}, term_owners: {}, soul_official: {}, pet_souls: {} };
    const sid = String(upd.id);
    const soulIds = [];
    (upd.soulmarks || []).forEach(m => {
      if (!m || typeof m !== "object") return;
      if (String(m.id).indexOf("official-") === 0) return;
      const mid = Number(m.id);
      if (!Number.isFinite(mid) || mid <= 0 || typeof m.pve_effective !== "boolean") return;
      const d = String(m.official_desc || m.desc || m.text || "").trim();
      if (!d) return;
      const row = { d, p: m.pve_effective ? 1 : 0 };
      const defs = parseInlineDefsSafe(m.formatted || "");
      if (defs && Object.keys(defs).length) row.x = defs;
      patch.soul_official[String(mid)] = row;
      soulIds.push(mid);
    });
    if (soulIds.length) patch.pet_souls[sid] = Array.from(new Set(soulIds)).sort((a, b) => b - a);
    if (glossary && glossary.size) {
      const skillsText = (upd.skills || []).map(s => String(s && s.e || "")).join("\n");
      const soulText = [upd.soul_mark || ""].concat((upd.soulmarks || []).map(m => String(m && (m.text || m.desc) || ""))).join("\n");
      const hay = soulText + "\n" + skillsText;
      glossary.forEach((row, name) => {
        if (!row || row.kind !== 1 || !row.desc) return;
        if (GENERIC_TERM_NAME_RE.test(name)) return; // 官方表里混入的通用句，不是精灵专属名词
        const hasOwners = row.pets && row.pets.size > 0;
        if (hasOwners ? !row.pets.has(sid) : hay.indexOf(name) < 0) return;
        patch.terms[name] = row.desc;
        patch.term_owners[name] = hasOwners ? Array.from(row.pets) : [sid];
      });
    }
    return patch;
  }
  /* 技能列表统一走 SeerAPI /skill，完整保留第五 f、神谕 a、特训 sp、学习等级 lv、效果 e。
     只有全部技能都拉取成功才算 complete，避免把漏技能的列表当成完成品封存。 */
  async function fetchSkillListForPet(pet) {
    const refs = Array.isArray(pet && pet.skill) ? pet.skill : [];
    const slots = new Array(refs.length).fill(null);
    let cursor = 0;
    const workers = [];
    const workerCount = Math.min(SPIRIT_SYNC.skillWorkers, refs.length);
    for (let w = 0; w < workerCount; w++) {
      workers.push((async () => {
        while (true) {
          const i = cursor++;
          if (i >= refs.length) break;
          const row = await fetchSkillForLibrary(refs[i]);
          if (row) slots[i] = row;
          if (SPIRIT_SYNC.skillDelayMs) await sleep(SPIRIT_SYNC.skillDelayMs);
        }
      })());
    }
    if (workers.length) await Promise.all(workers);
    const skills = slots.filter(Boolean);
    skills.sort((a, b) => num(a.lv) - num(b.lv) || num(a.id) - num(b.id));
    return { skills, totalRefs: refs.length, complete: skills.length === refs.length };
  }
  /* 统一收口所有自动更新记录（新精灵 / 存量残缺更新修复 / 官方兜底待对齐记录）：
     1) 以 SeerAPI /pet 最新详情 + 全量技能 + 魂印引用为唯一权威来源；
     2) 原子写入原则：只有全量技能都拉齐才写 skills，全部魂印引用都解析到合法记录才写 soulmarks/tags，
        绝不把抓了一半的残缺列表覆盖掉原有完整数据；
     3) 完成判定只依赖上游源数据本身是否完整（pet 详情 + 技能全齐 + 魂印引用全齐且带布尔 pve_effective + 属性名已解析），
        不依赖派生缓存（KNOWLEDGE.soul_official 是否有正文）或全站词典接口是否可用，避免循环依赖导致永久重抓；
     4) 源站未返回档案（网络失败/未收录）时不改动原记录任何字段；仅在 SeerAPI 返回档案时把草稿提交到目标记录。
        达标写 knowledge_ver = SPIRIT_UPDATE_SCHEMA 并清 needs_api_sync；未达标清版本号并标 needs_api_sync，
        下次点「更新」由唯一谓词 updateNeedsCanonical 自动重试。
     manual_import（用户手动导入资料）一律跳过，绝不被自动更新覆盖。 */
  async function canonicalizeSpiritUpdate(upd, opts) {
    if (!upd || typeof upd !== "object" || upd.manual_import) return { changed: false, apiOk: false, complete: false };
    opts = opts || {};
    // 存量 spirit_updates.json 的旧记录只在字典 key 存 id、对象内没有 id 字段，支持从 opts.id 回填统一存 id。
    const rawId = (upd.id != null && upd.id !== "") ? upd.id : opts.id;
    const id = Number(rawId);
    if (!Number.isFinite(id) || id <= 0) return { changed: false, apiOk: false, complete: false };
    const snap = obj => { const c = Object.assign({}, obj); delete c.updated_at; return JSON.stringify(c); };
    const before = snap(upd);
    // 先在草稿上构建，只有 SeerAPI 确实返回档案才提交；绝不因一次网络失败把达标旧记录降级成残缺态。
    const draft = Object.assign({}, upd, { id });
    const tagNames = opts.tagNames || new Map();
    const api = await fetchSpiritCanonical(id, tagNames);
    if (!api || !api.pet) return { changed: false, apiOk: false, complete: false };

    const pet = api.pet;
    const marks = Array.isArray(api.soulmarks) ? api.soulmarks : [];
    const smRefs = soulmarkRefsOf(pet);
    const skillRes = await fetchSkillListForPet(pet);
    const rid = pet.resource_id != null && pet.resource_id !== "" ? pet.resource_id : id;
    draft.rid = rid;
    if (pet.name && !/^#\d+$/.test(String(pet.name))) draft.name = String(pet.name);
    const typeId = pet.type && (typeof pet.type === "object" ? pet.type.id : pet.type);
    const attr = typeId ? await typeName(typeId) : "";
    const typeOk = !typeId || !!attr;
    if (attr) draft.attr = attr;
    else if (!draft.attr) draft.attr = "—";

    const marksComplete = marks.length === smRefs.length && marks.every(m => m && Number(m.id) > 0 &&
      String(m.id).indexOf("official-") !== 0 && typeof m.pve_effective === "boolean");
    if (marksComplete) {
      draft.soulmarks = marks;
      draft.soul_mark = marks.length ? String(marks[0].text || marks[0].desc || "") : "";
      draft.tags = marks.length && Array.isArray(marks[0].tags) ? marks[0].tags.slice() : [];
      draft.soulmarks.forEach(m => { if (m && typeof m === "object") delete m.soul_defs; });
    }
    if (skillRes.complete) draft.skills = skillRes.skills;
    delete draft.defs_checked;
    delete draft.soul_defs;
    registerRuntimeKnowledge(knowledgePatchForSpirit(draft, opts.glossary));
    const st = Object.assign({}, pet.base_stats || {});
    const statsSum = BASE_STAT_KEYS.reduce((s, k) => s + num(st[k]), 0);
    // SeerAPI 个别精灵 base_stats 为全 0（上游数据缺口）时保留本地/已有种族值，绝不把种族值清成 0。
    if (statsSum > 0) {
      st.total = num(st.total) || statsSum;
      draft.base_stats = st;
      draft.race = raceFromStats(st).race;
    }
    const complete = marksComplete && skillRes.complete && typeOk;
    await ensureSpiritMedia(draft, !!opts.forceMedia);
    if (complete) {
      draft.knowledge_ver = SPIRIT_UPDATE_SCHEMA;
      delete draft.needs_api_sync;
    } else {
      delete draft.knowledge_ver;
      draft.needs_api_sync = true;
    }
    // 提交草稿（排除时间戳；需要删除的标志位显式删除，避免残留旧标志）
    Object.keys(draft).forEach(k => { if (k !== "updated_at" && k !== "needs_api_sync" && k !== "knowledge_ver") upd[k] = draft[k]; });
    ["needs_api_sync", "knowledge_ver"].forEach(k => { if (k in draft) upd[k] = draft[k]; else delete upd[k]; });
    const changed = before !== snap(upd);
    if (changed) upd.updated_at = new Date().toISOString();
    return { changed, apiOk: true, complete };
  }
  /* 唯一修复判定：非手改且（schema 版本未到当前版本 或 仍标记待同步）。
     不用散落的字段启发式规则二次猜测数据好坏——schema 版本号本身就是唯一写入口写下的完成凭据，
     未来数据格式再升级只需递增 SPIRIT_UPDATE_SCHEMA。 */
  function updateNeedsCanonical(u) {
    return !!u && typeof u === "object" && !u.manual_import &&
      (u.knowledge_ver !== SPIRIT_UPDATE_SCHEMA || !!u.needs_api_sync);
  }
  /* 官方二进制临时兜底：仅用于 SeerAPI 尚未收录的极早期新精灵。
     不因为官方 effectIcon 暂时缺魂印文本就丢弃整只精灵；记录统一走 ensureSpiritMedia 处理头像立绘，
     并标 needs_api_sync、不写 knowledge_ver，后续每次更新由 updateNeedsCanonical 自动尝试用 SeerAPI 对齐。 */
  async function buildOfficialSpiritData(sp, glossary) {
    const id = Number(sp && sp.id);
    if (!Number.isFinite(id) || id < SPIRIT_SYNC.idMin) return null;
    const rawSkills = Array.isArray(sp.skills) ? sp.skills : [];
    if (!rawSkills.length) throw new Error("技能资料获取失败");
    const comboIds = Array.from(new Set(rawSkills.map(s => Number(s && s.type)).filter(Boolean)));
    await Promise.all(comboIds.map(x => typeName(x)));
    let attr = "";
    const typeId = Number(sp.type || 0);
    if (typeId) attr = await typeName(typeId);
    if (!attr) attr = "—";
    const soulText = cleanRemoteText(sp.soul_mark || "");
    const soulmarks = soulText ? [{
      id: "official-" + id, text: soulText, desc: soulText, formatted: soulText,
      tags: [],
    }] : [];
    const skills = [];
    for (const s of rawSkills) {
      const sid = Number(s && s.id);
      if (!sid) continue;
      const eids = Array.isArray(s.effect_ids) ? s.effect_ids : [];
      const tpls = Array.isArray(s.effect_templates) ? s.effect_templates : [];
      const args = Array.isArray(s.args) ? s.args : [];
      let effText = await formatOfficialSkillEffects(eids, tpls, args);
      let desc = cleanRemoteText(s.desc || "");
      let tname = await typeName(Number(s.type || 0));
      const row = {
        id: sid,
        n: String(s.name || ""),
        p: num(s.power),
        pp: num(s.pp),
        pr: num(s.priority),
        cat: SKILL_CATS[Number(s.category) || 4] || "属性技能",
        t: tname || "普通",
        e: effText,
        d: desc,
        f: s.is_fifth ? 1 : 0,
        a: 0,
        sp: 0,
        lv: s.learning_level == null ? 0 : num(s.learning_level),
      };
      if (s.must_hit) row.mh = 1;
      if (Number(s.accuracy) > 0) row.acc = Number(s.accuracy);
      const templateMissing = eids.length > 0 && tpls.some(t => !String(t || "").trim());
      if (templateMissing || !row.e) {
        const fb = await fetchSkillForLibrary({ skill: { id: sid }, is_fifth: !!s.is_fifth, learning_level: s.learning_level });
        if (fb) {
          if (fb.e) row.e = fb.e;
          if (!row.d && fb.d) row.d = fb.d;
          if ((!tname || tname === "普通") && fb.t) row.t = fb.t;
        }
        if (!row.e && row.d) row.e = row.d;
      }
      skills.push(row);
    }
    if (!skills.length) throw new Error("技能资料获取失败");
    skills.sort((a, b) => num(a.lv) - num(b.lv) || num(a.id) - num(b.id));
    const st = Object.assign({}, sp.stats || {});
    const stat = raceFromStats(st);
    st.total = stat.total;
    const rid = sp.rid || sp.resource_id || id;
    const upd = {
      id, is_new: true,
      name: String(sp.name || ("#" + id)),
      attr,
      soul_mark: soulText,
      soulmarks,
      skills,
      rid,
      race: stat.race.some(Boolean) ? stat.race : null,
      tags: [],
      base_stats: st,
      needs_api_sync: true,
    };
    if (upd.race) upd.base_stats = st;
    else delete upd.race;
    registerRuntimeKnowledge(knowledgePatchForSpirit(upd, glossary));
    await ensureSpiritMedia(upd, false);
    upd.updated_at = new Date().toISOString();
    return { key: String(id), upd };
  }
  /* 精灵数据更新（方案 A 根因重构）：
     - 新精灵候选名单 = SeerAPI /pet 全量 ID 分页（轻量不带 expand） ∪ 官方 CDN 二进制扫描未知 ID，
       任一来源失败都不短路另一来源，绝不因官方扫描漏扫/返回空名单而漏掉新精灵；
     - 所有候选统一由 SeerAPI 结构化接口构建完整档案（技能 f/a/sp/lv/e、魂印、种族值、属性、专属词、图片缓存）；
     - 仅当 SeerAPI 尚未收录而官方 CDN 已有该精灵时，才用官方二进制临时兜底入库并标 needs_api_sync，后续每次更新自动对齐；
     - 顺带扫描全部非手改的存量更新记录，凡未达当前 schema 的一并按同一 SeerAPI 流程修复。 */
  /* 官方图鉴推荐技能 → 更新新精灵的默认重点技能。
     只写入独立字段 recommended_key_skills，不作为人工编辑覆盖；渲染时仅当用户未手改过
     key_skills 才回退采用，因此不会覆盖用户手动设置的重点技能。 */
  function applyOfficialRecommendedKeySkills(upd, recIds) {
    if (!upd || !Array.isArray(upd.skills) || !Array.isArray(recIds) || !recIds.length) return false;
    const names = [];
    for (const raw of recIds) {
      const rid = Number(raw);
      if (!Number.isFinite(rid)) continue;
      const row = upd.skills.find(s => s && Number(s.id) === rid);
      const name = row ? String(row.n || "").trim() : "";
      if (name && !names.includes(name)) names.push(name);
    }
    if (!names.length) return false;
    const prev = Array.isArray(upd.recommended_key_skills) ? upd.recommended_key_skills : null;
    if (prev && prev.length === names.length && prev.every((v, i) => v === names[i])) return false;
    upd.recommended_key_skills = names;
    return true;
  }

  /* 静态全量库的精灵 id：宿主优先提供紧凑 id 表（手机端由构建期写入 DATA.library_ids，
     避免自动检测为了拼已知集合把 15MB 的 library.js 也加载进来）；紧凑表缺失时退回加载全量库。 */
  async function baseSpiritIds() {
    if (state.library && Array.isArray(state.library.spirits)) {
      return state.library.spirits.map(it => it && it.id);
    }
    const compact = typeof deps.getBaseIds === "function" ? (deps.getBaseIds() || []) : null;
    if (compact && compact.length) return compact;
    await loadLibrary();
    if (!state.library) throw new Error("全量库加载失败");
    return (state.library.spirits || []).map(it => it && it.id);
  }
  /* 更新与自动检测共用的已知集合口径：
     officialKnown = 静态全量库 ∪ 已加载库索引 ∪ 主列表节点 − 已有更新记录（让官方名单顺带返回其推荐技能）；
     known = 静态全量库 ∪ 库索引 ∪ 节点 ∪ 已有更新记录（新精灵候选 = 远端名单里不在 known 的 id）。 */
  async function collectKnownSets() {
    const officialKnown = new Set();
    (await baseSpiritIds()).forEach(id => { if (id != null && id !== "") officialKnown.add(String(id)); });
    state.libraryMap.forEach((v, k) => officialKnown.add(String(k)));
    nodeMap.forEach((v, k) => officialKnown.add(String(k)));
    Object.keys(state.spiritUpdates || {}).forEach(k => officialKnown.delete(String(k)));
    const known = new Set(officialKnown);
    Object.keys(state.spiritUpdates || {}).forEach(k => known.add(String(k)));
    return { officialKnown, known };
  }
  /* SeerAPI /pet 轻量名册分页：只取 id（用于候选发现），并带回列表指纹 hash 与总数。 */
  async function scanApiPetIds(say) {
    const ids = [];
    let total = 0, hash = "", url = "/pet?limit=" + SPIRIT_SYNC.pageSize, page = 0, err = null;
    try {
      while (url && page < 100) {
        page++;
        say("检查名单 " + page);
        const d = await apiJsonRetry(url, SPIRIT_SYNC.retries);
        if (page === 1) hash = String((d && d.hash) || "");
        const rows = Array.isArray(d.results) ? d.results : (Array.isArray(d.data) ? d.data : (Array.isArray(d.items) ? d.items : []));
        if (!rows.length) break;
        rows.forEach(p => {
          const id = Number(p && p.id);
          if (Number.isFinite(id) && id >= SPIRIT_SYNC.idMin && id <= SPIRIT_SYNC.idMax) ids.push(id);
        });
        total = num(d.count, ids.length) || ids.length;
        const next = d.next || "";
        if (!next || next === url) break;
        url = next;
      }
    } catch (e) { err = e; }
    return { ids, total, hash, err };
  }
  function readProbeHash() {
    try {
      const doc = JSON.parse(localStorage.getItem(deps.probeKey || "seer_spirit_probe") || "null");
      return doc && typeof doc.api_hash === "string" ? doc.api_hash : "";
    } catch (e) { return ""; }
  }
  function writeProbeHash(hash) {
    if (!hash) return;
    try {
      localStorage.setItem(deps.probeKey || "seer_spirit_probe", JSON.stringify({ api_hash: hash, at: Date.now() }));
    } catch (e) { }
  }

  async function updateNewSpirits(onStep) {
    const say = typeof onStep === "function" ? onStep : function () { };
    say("检查名单");
    await loadLibrary();
    if (!state.library) throw new Error("全量库加载失败");
    if (typeof Bridge !== "undefined") { try { await Bridge.ping(); } catch (e) { } }
    /* 更新必须确保全量库已加载（展示与索引要用）；已知集合与自动检测共用 collectKnownSets，避免两处口径漂移。 */
    const sets = await collectKnownSets();
    const officialKnown = sets.officialKnown;
    const known = sets.known;

    const meta = state.spiritUpdateMeta || (state.spiritUpdateMeta = { checked_at: "", added: [] });
    try { await ensureTypeTable(); } catch (e) { }
    let tagNames = null;
    let glossary = null;
    async function ensureEnrichContext(msg) {
      if (!tagNames) tagNames = await fetchSoulTagNames();
      if (!glossary) {
        say(msg || "更新专属名词");
        glossary = await fetchGlossaryRequired();
      }
      return { tagNames, glossary };
    }

    /* 1. 先修复存量非手动更新记录（凡未达当前 schema 或仍标 needs_api_sync 的一律修复）。
          未修复成功的记录如实计入 repairFailed 返回给设置页提示，绝不静默吞掉。 */
    let repaired = 0;
    const repairFailed = [];
    const repairIds = Object.keys(state.spiritUpdates || {}).filter(k => updateNeedsCanonical(state.spiritUpdates[k]));
    if (repairIds.length) {
      await ensureEnrichContext("补全专属词表");
      let repairChanged = false;
      for (let i = 0; i < repairIds.length; i++) {
        const key = repairIds[i];
        const u = state.spiritUpdates[key];
        if (!updateNeedsCanonical(u)) continue;
        say("修复 " + (i + 1) + "/" + repairIds.length);
        try {
          const r = await canonicalizeSpiritUpdate(u, {
            id: Number(key) || undefined,
            tagNames, glossary,
            forceMedia: u.knowledge_ver !== SPIRIT_UPDATE_SCHEMA,
          });
          if (r && r.changed) repairChanged = true;
          if (!updateNeedsCanonical(u)) repaired++;
          else if (!u.is_new) { repairFailed.push(Number(key)); console.warn("[spirit-update] 修复后仍未达标", key); }
        } catch (e) {
          if (!u.is_new) repairFailed.push(Number(key));
          console.warn("[spirit-update] 修复异常", key, e && (e.stack || e.message) || e);
        }
      }
      if (repairChanged) {
        state.dataRev = (state.dataRev || 0) + 1;
        await saveSpiritUpdates();
      }
    }

    /* 2. 两路候选发现并发执行、互不影响：SeerAPI 轻量分页取 ID + 本地服务官方 CDN 扫描。 */
    const apiScanPromise = scanApiPetIds(say);
    const officialScanPromise = (async () => {
      if (typeof Bridge === "undefined" || !state.bridge) return { doc: null, err: null };
      try {
        say("检查官方名单");
        const knownIds = Array.from(officialKnown).map(x => Number(x)).filter(x => Number.isFinite(x));
        const raw = await Bridge.post("/api/official-spirits", {
          known: knownIds, min_id: SPIRIT_SYNC.idMin, max_id: SPIRIT_SYNC.idMax,
        });
        if (raw && raw.ok && Array.isArray(raw.spirits)) return { doc: raw, err: null };
        return { doc: null, err: new Error((raw && raw.error) || "官方名单接口返回异常") };
      } catch (e) { return { doc: null, err: e }; }
    })();
    const [apiScan, officialScan] = await Promise.all([apiScanPromise, officialScanPromise]);
    const officialMap = new Map();
    const officialRecMap = new Map();
    if (officialScan.doc) {
      (officialScan.doc.spirits || []).forEach(sp => {
        const id = Number(sp && sp.id);
        if (Number.isFinite(id) && id >= SPIRIT_SYNC.idMin && id <= SPIRIT_SYNC.idMax && !known.has(String(id))) officialMap.set(id, sp);
      });
      (officialScan.doc.recommendations || []).forEach(row => {
        const id = Number(row && row.id);
        const ids = Array.isArray(row && row.skill_ids) ? row.skill_ids.map(Number).filter(x => Number.isFinite(x) && x > 0) : [];
        if (Number.isFinite(id) && ids.length) officialRecMap.set(id, ids);
      });
    }
    // 给已有更新新精灵补齐官方图鉴推荐技能（仅 is_new 且非人工导入；用户手改重点技能由渲染覆盖优先级保护）。
    let recChanged = false;
    for (const key of Object.keys(state.spiritUpdates || {})) {
      const u = state.spiritUpdates[key];
      if (!u || !u.is_new || u.manual_import) continue;
      const recIds = officialRecMap.get(Number(key));
      if (recIds && applyOfficialRecommendedKeySkills(u, recIds)) recChanged = true;
    }
    if (apiScan.err && !apiScan.ids.length && !officialMap.size) {
      throw new Error("精灵名单获取失败：" + String((apiScan.err && apiScan.err.message) || apiScan.err));
    }

    const candidateIdSet = new Set();
    apiScan.ids.forEach(id => { if (!known.has(String(id))) candidateIdSet.add(id); });
    officialMap.forEach((v, id) => { if (!known.has(String(id))) candidateIdSet.add(id); });
    const candidateIds = Array.from(candidateIdSet).sort((a, b) => a - b);
    const total = Math.max(apiScan.total || 0, officialScan.doc ? num(officialScan.doc.total) : 0);
    const source = (!apiScan.err && officialScan.doc) ? "SeerAPI + 官方 Unity CDN" : (!apiScan.err ? "SeerAPI" : "官方 Unity CDN");

    meta.checked_at = new Date().toISOString();
    meta.total = total;
    meta.source = source;
    // 记录本次完整扫描到的 SeerAPI 名册指纹：自动检测先用一次轻探针比对指纹，未变就不必分页拉全量名单。
    if (apiScan.hash) { meta.api_hash = apiScan.hash; writeProbeHash(apiScan.hash); }

    if (candidateIds.length) await ensureEnrichContext("更新专属名词");
    const added = [];
    const failed = [];
    for (let i = 0; i < candidateIds.length; i++) {
      const id = candidateIds[i];
      const sp = officialMap.get(id);
      say("更新 " + (i + 1) + "/" + candidateIds.length);
      try {
        let upd = { id, is_new: true };
        const r = await canonicalizeSpiritUpdate(upd, { tagNames, glossary });
        if (!r.complete) {
          // SeerAPI 未收录或档案未取全：优先用官方二进制兜底建档；兜底不可用时，仅当 SeerAPI 草稿本身
          // 有名字且技能列表完整时才保留半成品并标 needs_api_sync，否则如实进 failed 下次重试。
          let fallbackOk = false;
          if (sp) {
            try {
              const off = await buildOfficialSpiritData(sp, glossary);
              if (off && off.upd) { upd = Object.assign({ id, is_new: true }, off.upd); fallbackOk = true; }
            } catch (fe) { console.warn("[spirit-update] 官方兜底失败", id, fe && fe.message || fe); }
          }
          if (!fallbackOk && (!upd.name || !isSkillRowList(upd.skills))) {
            throw new Error(r && r.apiOk ? "源站档案未取全" : "SeerAPI 与官方源均未取到该精灵资料");
          }
        }
        const recIds = officialRecMap.get(id) || (sp && Array.isArray(sp.recommended_skill_ids) ? sp.recommended_skill_ids : null);
        if (recIds) applyOfficialRecommendedKeySkills(upd, recIds);
        state.spiritUpdates[String(id)] = upd;
        added.push(id);
      } catch (e) {
        failed.push({ id, name: String((sp && sp.name) || ""), error: String((e && e.message) || e) });
      }
    }
    if (added.length || recChanged) {
      state.dataRev = (state.dataRev || 0) + 1;
    }
    meta.added = added.slice();
    meta.failed = failed.slice();
    await saveSpiritUpdates();
    // 互斥分类返回：repairFailed 为存量非 is_new 记录本次未修复成功项；pending 为新入库 is_new 待源站完整收录项。
    const pending = Object.keys(state.spiritUpdates || {})
      .filter(k => state.spiritUpdates[k] && state.spiritUpdates[k].is_new && updateNeedsCanonical(state.spiritUpdates[k]))
      .map(k => Number(k));
    return { added, failed, total, source, repaired, repairFailed, pending };
  }

  /* 自动检测（只读）：判断远端是否有可更新的精灵资料，不落盘、不下载完整档案。
     1) 新精灵候选与 updateNewSpirits 共用同一已知集合与同一份「SeerAPI /pet 名册 ∪ 本机桥官方名单」口径；
     2) 存量待修复只统计非 is_new 的未达标记录——is_new 但资料未全的属于「待源站收录」，每次更新已自动重试，
        不计入弹窗理由，避免源站长期不全时每次进入都提示更新；
     3) 远端两路都失败（离线/服务未起动）时 hasUpdate 恒为 false，不打扰使用者。
     返回 { hasUpdate, newSpirits:[{id,name}], repairIds:[id], total, source, errors }。 */
  async function checkUpdates(onStep) {
    const say = typeof onStep === "function" ? onStep : function () { };
    const sets = await collectKnownSets();
    const known = sets.known;
    const store = state.spiritUpdates || {};
    const repairIds = Object.keys(store)
      .filter(k => { const u = store[k]; return updateNeedsCanonical(u) && !(u && u.is_new); })
      .map(k => Number(k)).filter(Number.isFinite).sort((a, b) => a - b);

    // 1) SeerAPI 名册：名册指纹（hash）与上次完整扫描一致时只发一次轻探针即可判定无变化；
    //    指纹不一致或尚未记录过指纹（升级后首次）时，按与更新完全相同的分页口径拉全量 ID 比对已知集合。
    let apiIds = [], apiTotal = 0, apiHash = "", apiErr = null, apiOk = false;
    try {
      const metaHash = String((state.spiritUpdateMeta && state.spiritUpdateMeta.api_hash) || "");
      const probeHash = readProbeHash();
      let probe = null;
      if (metaHash || probeHash) {
        say("检查名单");
        probe = await apiJsonRetry("/pet?limit=1", 1);
      }
      const remoteHash = String((probe && probe.hash) || "");
      if (remoteHash && (remoteHash === metaHash || remoteHash === probeHash)) {
        apiOk = true; apiHash = remoteHash; apiTotal = num(probe && probe.count, 0) || 0;
      } else {
        const scan = await scanApiPetIds(say);
        apiIds = scan.ids; apiTotal = scan.total; apiHash = scan.hash || remoteHash;
        if (scan.err) apiErr = scan.err;
        else { apiOk = true; if (apiHash) writeProbeHash(apiHash); }
      }
    } catch (e) { apiErr = e; }

    // 2) 官方 Unity CDN 名单（本机桥提供）：只取不在已知集合里的候选，与更新同一接口。
    let officialDoc = null, officialErr = null;
    try {
      if (state.bridge) {
        say("检查官方名单");
        const knownIds = Array.from(known).map(x => Number(x)).filter(x => Number.isFinite(x));
        const raw = await Bridge.post("/api/official-spirits", {
          known: knownIds, min_id: SPIRIT_SYNC.idMin, max_id: SPIRIT_SYNC.idMax,
        });
        if (raw && raw.ok && Array.isArray(raw.spirits)) officialDoc = raw;
        else officialErr = new Error((raw && raw.error) || "官方名单接口返回异常");
      }
    } catch (e) { officialErr = e; }

    const newMap = new Map();
    if (officialDoc) {
      (officialDoc.spirits || []).forEach(sp => {
        const id = Number(sp && sp.id);
        if (!Number.isFinite(id) || id < SPIRIT_SYNC.idMin || id > SPIRIT_SYNC.idMax || known.has(String(id))) return;
        newMap.set(String(id), { id, name: String((sp && sp.name) || "") });
      });
    }
    apiIds.forEach(id => {
      if (known.has(String(id)) || newMap.has(String(id))) return;
      newMap.set(String(id), { id, name: "" });
    });
    const newSpirits = Array.from(newMap.values()).sort((a, b) => a.id - b.id);
    const errors = [];
    if (apiErr) errors.push("精灵名册：" + String((apiErr && apiErr.message) || apiErr));
    if (officialErr) errors.push("官方名单：" + String((officialErr && officialErr.message) || officialErr));
    const hasRemote = apiOk || !!officialDoc || newSpirits.length > 0;
    return {
      hasUpdate: hasRemote && (newSpirits.length > 0 || repairIds.length > 0),
      newSpirits, repairIds,
      total: Math.max(apiTotal, officialDoc ? num(officialDoc.total, 0) || 0 : 0),
      source: (apiOk && officialDoc) ? "SeerAPI + 官方 Unity CDN" : (apiOk ? "SeerAPI" : (officialDoc ? "官方 Unity CDN" : "")),
      errors,
    };
  }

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
  async function apiJsonRetry(path, retries) {
    const tries = retries == null ? 2 : retries;
    let last = null;
    for (let i = 0; i <= tries; i++) {
      try { return await apiJson(path); }
      catch (e) { last = e; if (i < tries) await sleep(SEER_API_RETRY_DELAY_MS * (i + 1)); }
    }
    throw last || new Error("请求失败");
  }

  let typeTablePromise = null;
  let typeReverseRev = -1;
  const TYPE_ID_TO_NAME = new Map();
  function reverseTypeName(id) {
    const curRev = deps.attrTableRev();
    if (typeReverseRev !== curRev) {
      TYPE_ID_TO_NAME.clear();
      const map = deps.attrTypesMap() || {};
      Object.keys(map).forEach(k => { const v = Number(map[k]); if (v > 0 && !TYPE_ID_TO_NAME.has(v)) TYPE_ID_TO_NAME.set(v, k); });
      typeReverseRev = curRev;
    }
    return TYPE_ID_TO_NAME.get(Number(id)) || "";
  }
  /* 每次更新重新拉取全量组合属性表（expand=true 且 limit=200 合法），同时补齐运行时 attr_types、
     单属性词表、typeName 缓存以及包外新属性图标缓存，避免一次启动后新增属性在后续更新中失效。 */
  async function ensureTypeTable() {
    if (typeTablePromise) return typeTablePromise;
    typeTablePromise = (async () => {
      try {
        let next = "/element_type_combination?limit=200&expand=true";
        const all = [];
        let page = 0;
        while (next && page < 20) {
          page++;
          const d = await apiJsonRetry(next, 1);
          (d && d.results || []).forEach(r => all.push(r));
          next = d && d.next || "";
        }
        if (!all.length) return false;
        const attrTypes = {}, singles = [], seenSingle = new Set();
        all.forEach(c => {
          const id = Number(c && c.id);
          const name = String(c && c.name || "").replace(/\s+/g, "");
          if (!id || !name) return;
          attrTypes[name] = id;
          TYPE_NAME_CACHE.set(id, name);
          if (c.is_double === false && !seenSingle.has(name)) { seenSingle.add(name); singles.push(name); }
        });
        registerRuntimeKnowledge({ attr_types: attrTypes, element_types: singles });
        await cacheMissingTypeIcons(attrTypes);
        return true;
      } catch (e) { return false; }
      finally { typeTablePromise = null; }
    })();
    return typeTablePromise;
  }
  async function typeName(id) {
    id = Number(id);
    if (!id) return "";
    const cached = TYPE_NAME_CACHE.get(id);
    if (cached) return cached;
    const rev = reverseTypeName(id);
    if (rev) { TYPE_NAME_CACHE.set(id, rev); return rev; }
    let d = null;
    try { d = await apiJsonRetry("/element_type_combination/" + id, 1); } catch (e) { }
    const name = String(d && d.name || "").replace(/\s+/g, "");
    // 失败得到的空串绝不写缓存，避免一次网络抖动把属性永久记成空白。
    if (name) {
      TYPE_NAME_CACHE.set(id, name);
      // 兜底单条请求发现的新属性同样写回运行时知识层并缓存图标，下一次更新无需重启即可复用。
      try {
        const attrTypes = {};
        attrTypes[name] = id;
        registerRuntimeKnowledge({
          attr_types: attrTypes,
          element_types: d && d.is_double === false ? [name] : [],
        });
        await cacheMissingTypeIcons(attrTypes);
      } catch (e) { }
    }
    return name;
  }

  function isSkillRowList(list) {
    return Array.isArray(list) && list.length > 0 &&
      list.every(s => s && typeof s === "object" && !Array.isArray(s) && (s.n != null || s.name != null));
  }

  async function loadSpiritUpdates() {
    let doc = null;
    let fromBridge = false;
    try {
      doc = await Bridge.get("/api/state/" + encodeURIComponent("spirit_updates.json"));
      fromBridge = !!(doc && doc.spirits);
    } catch (e) { }
    if (!doc || !doc.spirits) {
      try { doc = JSON.parse(localStorage.getItem(LS.spiritUpdates) || "null"); } catch (e) { doc = null; }
    }
    if (doc && doc.spirits) {
      // 已从本地文件读到：清掉早期留在浏览器缓存里的旧副本（文件是唯一真源）。
      if (fromBridge) { try { localStorage.removeItem(LS.spiritUpdates); } catch (e) { } }
      state.spiritUpdates = doc.spirits;
      state.spiritUpdateMeta = Object.assign({ checked_at: "", added: [] }, doc.meta || {});
      registerRuntimeKnowledge(doc.knowledge);
      // 只更新内存源数据并递增版本；展示层全部实时从 state.spiritUpdates 读取，无派生缓存需要重算
      state.dataRev = (state.dataRev || 0) + 1;
    }
  }
  async function importSpiritUpdate(id, upd) {
    const key = String(id || "");
    if (!key || !upd || typeof upd !== "object" || Array.isArray(upd)) return false;
    const prev = (state.spiritUpdates || {})[key] || {};
    const rawMarks = Array.isArray(upd.soulmarks) ? upd.soulmarks.filter(v => v && typeof v === "object") : null;
    const marks = rawMarks || [];
    const markText = typeof upd.soul_mark === "string" && upd.soul_mark.trim() ? upd.soul_mark : "";
    const next = Object.assign({}, prev, upd, {
      id: Number(key), manual_import: true, updated_at: new Date().toISOString(),
    });
    if (rawMarks) next.soulmarks = marks;
    if (marks.length || markText) {
      next.soul_manual = true;
      if (marks.length && !markText) {
        // 只导入了 soulmarks：把最新一版同步到 soul_mark，避免详情与搜索继续读到旧的官方魂印。
        const best = marks.slice().sort((a, b) => num(b.id) - num(a.id))[0];
        const t = best && String(best.formatted || best.text || best.desc || "").trim();
        if (t) next.soul_mark = t; else delete next.soul_mark;
      } else if (markText && !marks.length) {
        // 只导入了最新一版魂印资料：清掉旧的 soulmarks，避免旧版本在详情里盖住新魂印。
        delete next.soulmarks;
      }
    } else {
      // 本次导入没带魂印数据：已手动导入过的魂印继续保留；若之前只是自动更新，别把官方魂印当手动数据。
      if (rawMarks && !marks.length && !prev.manual_import) delete next.soulmarks;
      if (!prev.manual_import) next.soul_manual = false;
      else if (prev.soul_manual === undefined && !prev.soul_mark && !(Array.isArray(prev.soulmarks) && prev.soulmarks.length)) next.soul_manual = false;
    }
    state.spiritUpdates[key] = next;
    state.dataRev = (state.dataRev || 0) + 1;
    await saveSpiritUpdates();
    return true;
  }
  /* 已连接本地服务（本地固定服务 / 桌面壳）时只写 state/spirit_updates.json，文件是唯一真源，
     不再往 localStorage 存一份 1MB+ 的副本；写盘失败如实抛给调用方提示，绝不吞掉异常让页面误报成功。
     纯离线（未连本地服务）时才用 localStorage 作临时持久化。 */
  async function saveSpiritUpdates() {
    const doc = { generated_at: new Date().toISOString(), meta: state.spiritUpdateMeta || {}, knowledge: knowledgeDoc(), spirits: state.spiritUpdates };
    if (state.bridge) {
      try { await Bridge.postState("spirit_updates.json", doc); }
      catch (e) { throw new Error("写入本地服务失败：" + ((e && e.message) || e)); }
      try { localStorage.removeItem(LS.spiritUpdates); } catch (e) { }
    } else {
      try { localStorage.setItem(LS.spiritUpdates, JSON.stringify(doc)); } catch (e) { }
    }
    return true;
  }

      // 加载：本地文件优先（离线时退回浏览器缓存），再合并构建期可选内联基线（同 id 按 updated_at 取新，互不覆盖丢失）。
      async function loadMerged(inlineDoc) {
        await loadSpiritUpdates();
        if (inlineDoc && typeof inlineDoc === "object") {
          const merged = D.mergeUpdateDocs({ spirits: deps.getSpirits() || {}, meta: deps.getMeta() || {} }, inlineDoc);
          deps.setSpirits(merged.spirits || {});
          if (inlineDoc.knowledge) deps.registerKnowledge(inlineDoc.knowledge);
          deps.bumpRev();
        }
        return deps.getSpirits();
      }

      // 单只精灵更新：与批量同一 canonicalize 原子校验链路，写入同一个 spirit_updates.json。
      async function updateOne(id) {
        const key = String(id == null ? "" : id).trim();
        if (!/^\d+$/.test(key) || Number(key) <= 0) throw new Error("精灵序号不合法");
        const store = deps.getSpirits() || {};
        if (store[key] && store[key].manual_import) throw new Error("该精灵已手动导入资料，自动更新不会覆盖手动数据");
        if (!state.spiritUpdateMeta) state.spiritUpdateMeta = { checked_at: "", added: [] };
        try { await loadLibrary(); } catch (e) { }
        try { await ensureTypeTable(); } catch (e) { }
        const tagNames = await fetchSoulTagNames();
        const glossary = await fetchGlossaryRequired();
        const isNewTarget = !store[key];
        const target = isNewTarget ? { id: Number(key), is_new: true } : store[key];
        const r = await canonicalizeSpiritUpdate(target, { id: Number(key), tagNames, glossary, forceMedia: true });
        if (!r || !r.apiOk) throw new Error("SeerAPI 暂未收录该精灵资料，请稍后再试");
        if (isNewTarget) store[key] = target;
        target.updated_at = new Date().toISOString();
        deps.bumpRev();
        await saveSpiritUpdates();
        return target;
      }

      return {
        load: loadMerged,
        save: saveSpiritUpdates,
        importManual: importSpiritUpdate,
        update: updateNewSpirits,
        checkUpdates,
        updateOne,
        canonicalizeSpiritUpdate,
      };
    }
    return { create };
  })();
  /* @@SPIRIT_LINK_END@@ */
  if (typeof window !== "undefined") window.SpiritLink = SpiritLink;
  if (typeof module !== "undefined" && module.exports) module.exports = SpiritLink;
})();
