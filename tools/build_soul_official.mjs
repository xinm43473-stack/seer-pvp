#!/usr/bin/env node
/* 构建 assets/data/soul_official.js（官方魂印事实表 + 专属词归属表 + 精灵魂印索引）。

为什么替代旧 soul_pve.js：
旧脚本只给「没有 wiki」的 15 只精灵抓了 15 条 desc，按精灵 id 做键，切魂印版本就错配；
而魂印 boss 判定真正需要的是「每一个魂印版本 id 自己的官方 desc（带 boss 括注）」和 pve_effective。
本脚本以 SeerAPI /v1/soulmark?expand=true 全量官方数据（本地缓存于 data/seerapi/soulmarks_official.json）
为唯一来源，并直接用运行时 shared.js 的 parseInlineDefs 抽取官方 <sprite=5>/<sprite=6> 内联名词释义，
用运行时 core.js 清洗后的 TERMs 计算全库范围内的专属词归属（防止把 A 精灵专属词挂到 B 精灵身上）。

用法：
  node tools/build_soul_official.mjs            # 用本地缓存的 soulmarks_official.json 生成
  node tools/build_soul_official.mjs --online   # 先从 SeerAPI 拉全量官方魂印更新本地缓存，再生成
*/
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..");
const peakRoot = root;
const cachePath = path.join(peakRoot, "data", "seerapi", "soulmarks_official.json");
const outPath = path.join(root, "assets", "data", "soul_official.js");

async function fetchAllOnline() {
  let url = "https://api.seerapi.com/v1/soulmark?limit=100&offset=0&expand=true", pages = 0;
  const all = [];
  while (url && pages < 40) {
    const r = await fetch(url, { headers: { accept: "application/json" } });
    if (!r.ok) throw new Error(`SeerAPI soulmark HTTP ${r.status} (${url})`);
    const j = await r.json();
    all.push(...(j.results || []));
    url = j.next || "";
    pages++;
  }
  if (!all.length) throw new Error("SeerAPI 返回空魂印列表，不覆盖本地缓存");
  const doc = {
    generated_at: new Date().toISOString().slice(0, 10),
    source: "https://api.seerapi.com/v1/soulmark?expand=true",
    entries: all.map(s => ({
      id: s.id,
      desc: String(s.desc || ""),
      formatted: String(s.desc_formatting_adjustment || ""),
      pve_effective: !!s.pve_effective,
      intensified: !!s.intensified,
      is_adv: !!s.is_adv,
    })),
  };
  fs.mkdirSync(path.dirname(cachePath), { recursive: true });
  fs.writeFileSync(cachePath, JSON.stringify(doc));
  return doc;
}

let doc;
if (process.argv.includes("--online")) {
  doc = await fetchAllOnline();
  console.log("online soulmarks fetched:", doc.entries.length);
} else {
  if (!fs.existsSync(cachePath)) throw new Error(`缺少本地缓存 ${cachePath}，请先加 --online 拉取`);
  doc = JSON.parse(fs.readFileSync(cachePath, "utf8"));
}

// 在与手机端一致的运行时环境里执行 cleanTerms / parseInlineDefs / soulVersions / skillsOf，避免双份口径漂移
const stubEl = () => ({
  style: {}, classList: { add() {}, remove() {}, toggle() {} },
  addEventListener() {}, appendChild() {}, removeChild() {}, remove() {}, setAttribute() {},
  querySelector: () => stubEl(), querySelectorAll: () => [], innerHTML: "", textContent: "",
});
const ctx = {
  console, setTimeout, clearTimeout, setInterval, clearInterval, fetch, Promise, Map, Set, JSON, Math, Date,
  Object, Array, String, Number, Boolean, RegExp, Error, Intl,
  navigator: { userAgent: "node-build" },
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  location: { hash: "", href: "http://localhost/index.html" },
  innerWidth: 390,
  performance: { now: () => Date.now() },
  requestAnimationFrame: fn => setTimeout(fn, 0),
  document: {
    documentElement: { style: {}, classList: { add() {}, remove() {}, toggle() {} } },
    body: { style: {}, classList: { add() {}, remove() {}, toggle() {} } },
    createElement: stubEl,
    querySelector: () => stubEl(),
    querySelectorAll: () => [],
    addEventListener() {},
  },
  addEventListener() {},
};
ctx.window = ctx;
ctx.self = ctx;
vm.createContext(ctx);
const run = (file) => vm.runInContext(fs.readFileSync(file, "utf8"), ctx, { filename: file });
["core.js", "race_extra.js", "soul_icons.js", "soul_wiki.js", "soul_official.js", "terms_extra.js", "library.js"].forEach(f =>
  run(path.join(root, "assets", "data", f)));
run(path.join(root, "assets", "js", "domain.js"));
run(path.join(root, "assets", "js", "spirit-link.js"));
run(path.join(root, "assets", "js", "core.js"));
run(path.join(root, "assets", "js", "shared.js"));
const M = ctx.window.M;
M.DATA.library = ctx.window.SEER_LIBRARY;   // 让 libraryIndex() 能索引全量库

const T = M.TERMS;
const OFFICIAL = {};
const petSoulSets = new Map();
const addPetSoul = (pid, sid) => {
  if (pid == null || sid == null || !Number.isFinite(Number(pid)) || !Number.isFinite(Number(sid))) return;
  const k = String(pid);
  if (!petSoulSets.has(k)) petSoulSets.set(k, new Set());
  petSoulSets.get(k).add(Number(sid));
};

for (const e of doc.entries || []) {
  if (!e || e.id == null || !String(e.desc || "").trim()) continue;
  const x = M.parseInlineDefs(e.formatted || "");
  const row = { d: String(e.desc).trim(), p: e.pve_effective ? 1 : 0 };
  if (Object.keys(x).length) row.x = x;
  OFFICIAL[String(e.id)] = row;
}

// 精灵 -> 魂印 id 列表（资料层 media + 全量库 soulmarks + wiki 对应 id + 魂印表自身）
const spirits = new Map(); // idStr -> { idStr, name, base }
const touchSpirit = (id, name) => {
  if (id == null || id === "") return null;
  const k = String(id);
  const nm = String(name || (spirits.get(k) && spirits.get(k).name) || "");
  const cur = spirits.get(k) || { idStr: k, name: nm, base: nm.split("·").pop().trim() };
  if (!cur.name && nm) { cur.name = nm; cur.base = nm.split("·").pop().trim(); }
  spirits.set(k, cur);
  return cur;
};
for (const [pid, row] of Object.entries((M.DATA.media && M.DATA.media.spirits) || {})) {
  touchSpirit(pid, row && row.name);
  (row && row.soul || []).forEach(s => addPetSoul(pid, s && s.id));
}
const libList = (ctx.window.SEER_LIBRARY && ctx.window.SEER_LIBRARY.spirits) || [];
const libById = new Map();
libList.forEach(it => {
  if (!it || it.id == null) return;
  touchSpirit(it.id, it.name);
  libById.set(String(it.id), it);
  (it.soulmarks || []).forEach(s => addPetSoul(it.id, s && s.id));
});
const W = ctx.window.SEER_SOUL_WIKI || {};
Object.entries(W.__ids__ || {}).forEach(([pid, sid]) => addPetSoul(pid, sid));

const PET_SOULS = {};
for (const [pid, set] of petSoulSets) {
  PET_SOULS[pid] = [...set].filter(id => OFFICIAL[String(id)]).sort((a, b) => b - a);
}

// 专属词归属表（只针对清洗后 ex 档词表）
const exNames = Object.keys(T).filter(k => (T[k] || [])[2] === "ex" && k.length).sort((a, b) => b.length - a.length);
const exRe = exNames.length ? new RegExp("(" + exNames.map(s => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")(?![力值量数率度])", "g") : null;
const TERM_PHRASE_RE = /^(该|此|若|当|每|所有|无法|可以)|^\d+[层枚]|(效果|状态|技能|能力|伤害|体力|精灵|属性)$/;

const inlineOwners = Object.create(null);
const soulMention = Object.create(null);
const skillMention = Object.create(null);
const pushTo = (map, name, id) => { (map[name] || (map[name] = [])).push(id); };
/* 守卫规则三处必须逐字一致：assets/js/core.js、本文件、scripts/synergy_view_template.html。
   改动 SINGLE_TERM_GUARD / SINGLE_TERM_PREV / singleTermOk / slashSeriesNames 时三处同步，
   tools/check_soul_boss.js 内置漂移断言会在不一致时 fail。
   珀萝的单字阶段名 起/承/转/合 只在阶段名上下文命中，避免把「回合」「转化」「转移」算进来；
   「谋死A/B/C/D」连写补齐省略前缀的 B/C/D。 */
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
const singleTermOk = (name, text, idx) => {
  const next = SINGLE_TERM_GUARD[name];
  if (!next) return true;
  const src = String(text || "");
  if (!next.test(src.slice(idx + name.length))) return false;
  const prev = SINGLE_TERM_PREV[name];
  return !(prev && (idx === 0 || !prev.test(src[idx - 1])));
};
const slashSeriesNames = (text, end, name, table) => {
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
};
const scanAdd = (re, text, map, id) => {
  if (!re || !text) return;
  re.lastIndex = 0;
  const seen = new Set();
  let m;
  while ((m = re.exec(text)) !== null) {
    const name = m[1] || m[0];
    if (!singleTermOk(name, text, m.index)) continue;
    const names = [name].concat(slashSeriesNames(text, re.lastIndex, name, T));
    names.forEach(n => {
      if (seen.has(n)) return;
      seen.add(n);
      pushTo(map, n, id);
    });
  }
};

for (const [pid, info] of spirits) {
  const soulIds = PET_SOULS[pid] || [];
  const inlineSeen = new Set();
  const soulParts = [];
  for (const sid of soulIds) {
    const of = OFFICIAL[String(sid)];
    if (!of) continue;
    soulParts.push(of.d);
    const x = of.x || {};
    for (const name of Object.keys(x)) {
      if (inlineSeen.has(name)) continue;
      inlineSeen.add(name);
      pushTo(inlineOwners, name, pid);
    }
  }
  if (W[pid]) soulParts.push(String(W[pid]));
  const libRow = libById.get(pid);
  if (libRow && libRow.soul) soulParts.push(String(libRow.soul));
  scanAdd(exRe, soulParts.join("\n"), soulMention, pid);

  const n = M.eff(pid) || libRow || { id: Number(pid), name: info.name };
  const skText = (M.skillsOf(n) || []).map(s => String((s && s.e) || "")).filter(Boolean).join("\n");
  scanAdd(exRe, skText, skillMention, pid);
}

const TERM_OWNERS = {};
// 官方术语表 kind=1 的精灵归属（由 Python build_soul_terms.py 从 glossary_entry 的 pet 字段落盘）
const soulTermsPath = path.join(peakRoot, "data", "derived", "soul_terms.json");
let officialOwners = {};
try {
  officialOwners = JSON.parse(fs.readFileSync(soulTermsPath, "utf8")).owners || {};
} catch (e) { officialOwners = {}; }
for (const t of exNames) {
  let owners = [];
  if (inlineOwners[t] && inlineOwners[t].length) owners = inlineOwners[t].slice();
  else if (soulMention[t] && soulMention[t].length && soulMention[t].length <= 30) owners = soulMention[t].slice();
  else if (!soulMention[t] && skillMention[t] && skillMention[t].length && skillMention[t].length <= 4 && !TERM_PHRASE_RE.test(t)) {
    owners = skillMention[t].slice();
  }
  // 同名跨形态（如怒雷神裁·雷伊 / 万霆神律·雷伊）共享专属词归属（仅作文本匹配兜底）
  if (owners.length) {
    const baseSet = new Set();
    for (const id of owners) {
      const b = (spirits.get(String(id)) || {}).base || "";
      if (b.length >= 2) baseSet.add(b);
    }
    if (baseSet.size) {
      const expanded = new Set(owners);
      for (const [pid, info] of spirits) if (info.base && baseSet.has(info.base)) expanded.add(pid);
      owners = [...expanded];
    }
  }
  TERM_OWNERS[t] = owners;
}
// 官方术语表归属单独一张表：图鉴“专属名词”以它为准，不再受文本反推/同名扩散影响。
const OFFICIAL_TERM_OWNERS = {};
for (const t of exNames) {
  const off = officialOwners[t];
  if (!Array.isArray(off) || !off.length) continue;
  OFFICIAL_TERM_OWNERS[t] = Array.from(new Set(off.map(String))).sort();
}

const header = "/* 由 tools/build_soul_official.mjs 自动生成，请勿手改。\n" +
  "   SEER_SOUL_OFFICIAL: 魂印id -> { d: 官方 desc（含 boss 括注）, p: pve_effective, x: {专属词: 内联释义} }（生成日期 " + (doc.generated_at || "") + "）\n" +
  "   SEER_PET_SOULS: 精灵id -> 魂印id 列表（新→旧）\n" +
  "   SEER_TERM_OWNERS: 专属名词 -> 文本反推归属的精灵 id 列表（仅作兜底匹配）\n" +
  "   SEER_TERM_OWNERS_OFFICIAL: 官方术语表 kind=1 的精灵归属（图鉴专属名词权威来源） */\n";
const js = header +
  "window.SEER_SOUL_OFFICIAL=" + JSON.stringify(OFFICIAL) + ";\n" +
  "window.SEER_PET_SOULS=" + JSON.stringify(PET_SOULS) + ";\n" +
  "window.SEER_TERM_OWNERS=" + JSON.stringify(TERM_OWNERS) + ";\n" +
  "window.SEER_TERM_OWNERS_OFFICIAL=" + JSON.stringify(OFFICIAL_TERM_OWNERS) + ";\n";
fs.writeFileSync(outPath, js);
// 同步给电脑端单文件页面内联使用（rebuild_view.py 会把它读进 DATA.soul_official；结构同 SEER_SOUL_OFFICIAL）
const compactPath = path.join(peakRoot, "data", "seerapi", "soul_official_compact.json");
fs.mkdirSync(path.dirname(compactPath), { recursive: true });
fs.writeFileSync(compactPath, JSON.stringify(OFFICIAL));
const withDefs = Object.values(OFFICIAL).filter(r => r.x).length;
console.log(`soul_official.js 生成完成：魂印 ${Object.keys(OFFICIAL).length} 个（含内联释义 ${withDefs} 个），精灵索引 ${Object.keys(PET_SOULS).length} 只，文本兜底归属 ${Object.keys(TERM_OWNERS).length} 个，官方归属 ${Object.keys(OFFICIAL_TERM_OWNERS).length} 个，大小 ${(fs.statSync(outPath).size / 1024).toFixed(0)} KB`);
