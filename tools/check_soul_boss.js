#!/usr/bin/env node
/* 魂印 boss 判定回归：跑几组已用外部资料核对过的精灵，检查解析结果是否符合预期。
   用法：node tools/check_soul_boss.js        （全部通过时退出码 0）
   说明：样例来自 4399 / 抖音百科 / Fandom 的逐条标注，改动 shared.js 的解析逻辑后必须重跑。 */
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.resolve(__dirname, "..");

// 隔离沙箱：手机端 / 桌面端各跑一份，互不污染。
function makeSandbox() {
  const s = {
    window: {},
    document: { createElement: () => ({ style: {} }), querySelector: () => null },
    console, Math, JSON, Object, Array, String, Number, RegExp, Date,
    Set, Map, Symbol, Error, parseInt, parseFloat, isNaN, isFinite,
  };
  s.globalThis = s;
  s.window.window = s.window;
  vm.createContext(s);
  return s;
}

const ctx = makeSandbox();
ctx.window.M = { esc: s => String(s == null ? "" : s) };
vm.runInContext(fs.readFileSync(path.join(ROOT, "assets/js/domain.js"), "utf8"), ctx);
vm.runInContext(fs.readFileSync(path.join(ROOT, "assets/js/shared.js"), "utf8"), ctx);
const M = ctx.window.M;

const wiki = fs.readFileSync(path.join(ROOT, "assets/data/soul_wiki.js"), "utf8");
const W = JSON.parse(wiki.slice(wiki.indexOf("{")).replace(/;\s*$/, ""));

// id: 期望的逐条结论（1 有效 / 0 无效）
const CASES = {
  4376: { name: "圣谕之风·岚", want: "00" },
  4113: { name: "风之子·岚", want: "000" },
  4059: { name: "岚", want: "000" },
  4468: { name: "始皇帝·嬴政", want: "00000000000" },
  3550: { name: "天启帝君", want: "0110110" },
  5000: { name: "圣灵谱尼", want: "0011001" },
  3986: { name: "启灵元神", want: "00000011" },
  3142: { name: "王·雷伊", want: "000" },
  3214: { name: "万古邪皇·威斯克", want: "00" },
  3456: { name: "圣光斯嘉丽", want: "000" },
  3665: { name: "厉魇魔王·咤克斯", want: "00" },
  2987: { name: "重生之翼", want: "111111111" },
  3512: { name: "跨段点名（内联标注指向前文段）", want: "10" },
  3594: { name: "跨段点名", want: "10" },
  3686: { name: "总括点名（特殊攻击命中有效，其余无效）", want: "1000" },
  3763: { name: "句末标注（部分boss有效，其余无效）", want: "100" },
  3505: { name: "句内点名混写（能力提升有效，固定伤害无效）", want: "110" },
  3788: { name: "混元天尊（详解符号逐条补回后）", want: "011100110" },
};

let fail = 0;
Object.keys(CASES).forEach(id => {
  const { name, want } = CASES[id];
  const text = W[id];
  if (!text) { console.log(`✗ ${id} ${name}：数据缺失`); fail++; return; }
  const p = M.parseSoulBoss(text);
  const got = p.segs.map(sg => (sg.boss != null ? sg.boss : (p.def === 0 ? 0 : 1))).join("");
  const ok = got === want;
  if (!ok) fail++;
  console.log(`${ok ? "✓" : "✗"} ${id} ${name}  期望 ${want}  实得 ${got}`);
});
// 官方 SeerAPI desc 回归（带 pve_effective 与句末尾标口径 + resolveSoulSegs 合并校验）
const officialPath = path.resolve(ROOT, "data/seerapi/soulmarks_official.json");
let extraTotal = 0;
if (fs.existsSync(officialPath)) {
  const entries = JSON.parse(fs.readFileSync(officialPath, "utf8")).entries || [];
  const byId = new Map(entries.map(e => [String(e.id), e]));
  // 每组期望展示段按 (sg.partial ? 2 : (sg.boss != null ? sg.boss : parsed.def)) 解析后的状态串
  const OFFICIAL_CASES = [
    { id: "2139", name: "环·源新版（尾标不能扩散成整只无效）", want: "110" },
    { id: "1601", name: "蒂朵（句中分号后的 boss有效 不能当成独立尾标改整条 def）", prefix: "10" },
    { id: "728", name: "混沌魔君索伦森官方 desc（回合开始/战阶结束双 boss有效）", want: "0011" },
    { id: "849", name: "天启帝君官方 desc（帝君之赐/之援 boss有效、帝君之阵部分有效）", want: "0110210" },
    { id: "1972", name: "琉梦官方 desc（boss无效）", want: "000" },
    { id: "2159", name: "独立尾标 boss有效 优先于 pve_effective=false", prefix: "1" },
    { id: "138", name: "括号写 boss免疫 → 无效且备注不残留", want: "0", noNote: true },
    { id: "142", name: "括号写 boss免疫 → 无效且备注不残留", want: "0", noNote: true },
    { id: "321", name: "括号写 boss免疫 → 无效且备注不残留", want: "0", noNote: true },
    { id: "418", name: "括号写 boss免疫（缺右括号）→ 无效且备注不残留", want: "0", noNote: true },
    { id: "99", name: "对BOSS无效 → 无效且备注不残留", want: "0", noNote: true },
    { id: "102", name: "对BOSS无效 → 无效且备注不残留", want: "0", noNote: true },
    { id: "350", name: "固定伤害无效 / 回血有效 句内混写 → 备注已清", want: "101", noNote: true },
    { id: "344", name: "清理孤立 > 后保持原判定", want: "10", cleanText: true },
    { id: "428", name: "清理孤立 > 后保持原判定", want: "00", cleanText: true },
    { id: "464", name: "清理孤立 > 后保持原判定", want: "110", cleanText: true },
    { id: "564", name: "清理孤立 > 后保持原判定", want: "10", cleanText: true },
    { id: "848", name: "清理孤立 > 后保持原判定", want: "10", cleanText: true },
    { id: "919", name: "清理孤立 > 后保持原判定", want: "10", cleanText: true },
    { id: "964", name: "清理多余右括号后保持原判定", want: "10", cleanText: true },
    { id: "590", name: "缺右括号的 BOSS无效 兜底为无效", want: "10" },
    { id: "969", name: "总括点名：首段部分有效并保留完整备注", want: "2000" },
  ];
  for (const c of OFFICIAL_CASES) {
    extraTotal++;
    const e = byId.get(c.id);
    if (!e) { console.log(`✗ ${c.id} ${c.name}：官方缓存缺此魂印`); fail++; continue; }
    const shown = M.parseSoulBoss(e.desc, { pveEffective: !!e.pve_effective, noWide: true });
    const merged = M.resolveSoulSegs(shown, shown, !!e.pve_effective, shown);
    const got = merged.segs.map(sg => (sg.partial ? 2 : (sg.boss != null ? sg.boss : merged.def))).join("");
    const ok = c.want ? got === c.want : got.startsWith(c.prefix) && got.includes("1");
    let extraOk = true, extraMsg = "";
    if (c.noNote) {
      const notes = merged.segs.map(sg => String(sg.note || "")).join("|");
      if (/boss免疫|对boss无效|对BOSS无效|^对$|>/i.test(notes)) { extraOk = false; extraMsg += ` 备注残留=${notes}`; }
    }
    if (c.cleanText) {
      const clean = M.soulClean(e.desc || "");
      if (clean.includes(">") || clean.includes("））")) { extraOk = false; extraMsg += ` 清洗残留`; }
    }
    if (!ok || !extraOk) fail++;
    console.log(`${ok && extraOk ? "✓" : "✗"} [官方] ${c.id} ${c.name}  期望 ${c.want || (c.prefix + "…含1")}  实得 ${got}${extraMsg}`);
  }
  // 混合备注一致性：不再出现「boss=1 但备注纯写其余无效」或「boss=0 但备注纯写 boss有效」
  extraTotal++;
  let bad = 0;
  for (const e of entries) {
    const p = M.parseSoulBoss(e.desc || "", { pveEffective: !!e.pve_effective, noWide: true });
    for (const sg of p.segs || []) {
      const st = sg.boss != null ? sg.boss : (p.def != null ? p.def : 1);
      const note = String(sg.note || "");
      if (!sg.partial && ((st === 1 && /^(?:其余|其他)(?:效果)?无效$/.test(note)) || (st === 0 && /^boss有效$/i.test(note)))) bad++;
    }
  }
  if (bad) fail++;
  console.log(`${bad ? "✗" : "✓"} [官方] 全量 ${entries.length} 个魂印图标与备注零矛盾（异常 ${bad} 处）`);

  // 内联专属名词释义块（<sprite=5> 块含 <sprite=6> 说明行与多层 <sprite=4> 子项，不能被拦腰截断）
  extraTotal++;
  const d1878 = M.parseInlineDefs(byId.get("1878")?.formatted || "")["蚩庸之锁"] || "";
  const d1745 = M.parseInlineDefs(byId.get("1745")?.formatted || "");
  const d987 = M.parseInlineDefs(byId.get("987")?.formatted || "");
  const inlineSamplesOk =
    d1878.includes("米斯蒂克在场时，每有1层自身视为命中等级-1") &&
    d1878.includes("米斯蒂克不在场时：\n· 每回合减少1层") &&
    d1878.includes("直到消失为止自身属性技能无效且攻击技能无法附加异常状态") &&
    (d1745["刻"] || "").startsWith("（下场保留）") && (d1745["刻"] || "").includes("\n· ") &&
    (d1745["痕"] || "").startsWith("（下场保留）") &&
    !!d987["自然祝福"] && !d987["触发效果"];
  if (!inlineSamplesOk) fail++;
  console.log(`${inlineSamplesOk ? "✓" : "✗"} [内联] 蚩庸之锁/刻/痕完整层级块与 987 误标栏目标题剔除`);

  extraTotal++;
  let inlineTotal = 0, inlineSouls = 0, inlineBad = 0;
  for (const e of entries) {
    const d = M.parseInlineDefs(e.formatted || "");
    const keys = Object.keys(d);
    if (keys.length) inlineSouls++;
    inlineTotal += keys.length;
    for (const k of keys) {
      const lines = d[k].split("\n"), last = lines[lines.length - 1] || "";
      if (/[：:]$/.test(last) || /<[^>]+>/.test(d[k])) inlineBad++;
    }
  }
  const offJsPath = path.join(ROOT, "assets/data/soul_official.js");
  let offDrift = -1;
  if (fs.existsSync(offJsPath)) {
    vm.runInContext(fs.readFileSync(offJsPath, "utf8"), ctx);
    const OFF = ctx.window.SEER_SOUL_OFFICIAL || {};
    offDrift = 0;
    for (const e of entries) {
      const d = M.parseInlineDefs(e.formatted || "");
      if (JSON.stringify(d) !== JSON.stringify((OFF[String(e.id)] || {}).x || {})) offDrift++;
    }
  }
  // 词条总数随官方资料更新变化，不再写死 188；校验「无残句/标签残留 + 与 soul_official.js 全量零漂移」即可
  const inlineAllOk = inlineSouls > 0 && inlineBad === 0 && offDrift === 0;
  if (!inlineAllOk) fail++;
  console.log(`${inlineAllOk ? "✓" : "✗"} [内联] 全量内联词条 ${inlineTotal} 条 / ${inlineSouls} 个魂印：零残句、零标签残留、与 soul_official.js 零漂移（漂移 ${offDrift}）`);
}
// ===== L9-13：桌面产物内联 SoulBoss 段 ↔ shared.js 解析结果对拍 =====
// 产物 seerdata/spirit_synergy_view.html 由 rebuild_view.py 把 shared.js 的
// @@SOUL_PARSER_BEGIN/END@@ 段注入为 const SoulBoss = (() => { ... })();。
// 这里在隔离 vm 里加载产物内联段，与手机端 M 对跑同一批用例，逐组比对核心结构。
let DM = null;
let desktopSkip = null;
let desktopFail = 0;
const desktopPath = path.join(ROOT, "seerdata", "spirit_synergy_view.html");
try {
  if (!fs.existsSync(desktopPath)) throw new Error("产物不存在：" + desktopPath);
  const html = fs.readFileSync(desktopPath, "utf8");
  const start = html.indexOf("const SoulBoss = (() => {");
  if (start < 0) throw new Error("未找到 SoulBoss IIFE（模板占位符 @@INLINE_SOUL_PARSER_FROM_SHARED@@ 是否未被替换？）");
  const endMark = html.indexOf("})();", start);
  if (endMark < 0) throw new Error("SoulBoss IIFE 缺少结束标记 })();");
  const code = html.slice(start, endMark + "})();".length);
  const dctx = makeSandbox();
  vm.runInContext(code, dctx);
  const SB = vm.runInContext("SoulBoss", dctx);
  if (!SB) throw new Error("注入段未暴露 SoulBoss 对象");
  for (const fn of ["parseSoulBoss", "bossVerdict", "soulClean", "parseInlineDefs", "resolveSoulSegs"]) {
    if (typeof SB[fn] !== "function") throw new Error("SoulBoss 缺少函数 " + fn);
  }
  DM = SB;
} catch (e) {
  desktopSkip = e && e.message ? e.message : String(e);
}

function parityStatus(p) {
  return p.segs.map(sg => (sg.boss != null ? sg.boss : (p.def === 0 ? 0 : 1))).join("");
}
function parityMerged(Mfn, text, opts) {
  const shown = Mfn.parseSoulBoss(text, opts || {});
  return Mfn.resolveSoulSegs(shown, shown, opts && opts.pveEffective, shown);
}

if (DM) {
  let checked = 0, bad = 0;
  for (const [id, c] of Object.entries(CASES)) {
    const text = W[id];
    if (!text) continue;
    checked++;
    const a = M.parseSoulBoss(text);
    const b = DM.parseSoulBoss(text);
    if (parityStatus(a) !== parityStatus(b) || a.def !== b.def || a.segs.length !== b.segs.length) {
      bad++;
      console.log(`✗ [对拍] ${id} ${c.name} 手机=${parityStatus(a)}/def${a.def}/${a.segs.length} 桌面=${parityStatus(b)}/def${b.def}/${b.segs.length}`);
    }
  }
  if (fs.existsSync(officialPath)) {
    const offEntries = JSON.parse(fs.readFileSync(officialPath, "utf8")).entries || [];
    for (const e of offEntries) {
      checked++;
      const opts = { pveEffective: !!e.pve_effective, noWide: true };
      const ma = parityMerged(M, e.desc || "", opts);
      const mb = parityMerged(DM, e.desc || "", opts);
      const sa = ma.segs.map(sg => (sg.partial ? 2 : (sg.boss != null ? sg.boss : ma.def))).join("");
      const sb = mb.segs.map(sg => (sg.partial ? 2 : (sg.boss != null ? sg.boss : mb.def))).join("");
      const ia = JSON.stringify(M.parseInlineDefs(e.formatted || ""));
      const ib = JSON.stringify(DM.parseInlineDefs(e.formatted || ""));
      const ca = M.soulClean(e.desc || "");
      const cb = DM.soulClean(e.desc || "");
      if (sa !== sb || ia !== ib || ca !== cb) {
        bad++;
        console.log(`✗ [对拍] 官方 ${e.id} 状态=${sa}/${sb} 词条=${ia === ib ? "同" : "异"} 清洗=${ca === cb ? "同" : "异"}`);
      }
    }
  }
  desktopFail = bad;
  console.log(bad
    ? `✗ [对拍] 桌面产物 SoulBoss 与 shared.js 不一致：${bad}/${checked} 组漂移`
    : `✓ [对拍] 桌面产物 SoulBoss 与 shared.js 解析一致（${checked} 组）`);
} else {
  console.log(`[SKIP] 桌面 SoulBoss 对拍：${desktopSkip}`);
  desktopFail = 1; // 跳过不算通过：产物缺失/抽取失败时退出码非 0，不假绿
}
fail += desktopFail;

// A47：单字守卫规则三处来源漂移断言（assets/js/core.js、tools/build_soul_official.mjs、
// scripts/synergy_view_template.html）。GUARD/PREV 是规则数据（正则字面量），逐字归一化比对；
// slashSeriesNames 比对函数体；singleTermOk 仅核对引用完整性（函数式/箭头式写法允许差异）。
const RULE_FILES = [
  ["assets/js/core.js", "手机端"],
  ["tools/build_soul_official.mjs", "官方词条生成器"],
  ["scripts/synergy_view_template.html", "桌面端模板"],
];
function extractBalanced(src, startMarkers) {
  const markers = Array.isArray(startMarkers) ? startMarkers : [startMarkers];
  let i = -1;
  for (const mk of markers) {
    const at = src.indexOf(mk);
    if (at >= 0 && (i < 0 || at < i)) i = at;
  }
  if (i < 0) return null;
  const open = src.indexOf("{", i);
  if (open < 0) return null;
  let depth = 0, inStr = null, esc = false, j = open;
  for (; j < src.length; j++) {
    const ch = src[j];
    if (inStr) {
      if (esc) esc = false;
      else if (ch === "\\") esc = true;
      else if (ch === inStr) inStr = null;
    } else if (ch === '"' || ch === "'" || ch === "`") {
      inStr = ch;
    } else if (ch === "{") {
      depth++;
    } else if (ch === "}") {
      depth--;
      if (depth === 0) break;
    }
  }
  return src.slice(open + 1, j);
}
function extractRuleBlocks(src) {
  const blocks = {};
  for (const sym of ["SINGLE_TERM_GUARD", "SINGLE_TERM_PREV"]) {
    blocks[sym] = extractBalanced(src, "const " + sym + " =");
  }
  blocks.slashSeriesNames = extractBalanced(src,
    ["const slashSeriesNames =", "function slashSeriesNames("]);
  return blocks;
}
function normRule(s) { return s.replace(/\s+/g, ""); }
let ruleFail = 0;
const ruleSrc = RULE_FILES.map(([rel, label]) => {
  const p = path.join(ROOT, rel);
  if (!fs.existsSync(p)) {
    console.log(`✗ [规则漂移] 缺少文件 ${rel}（${label}）`);
    ruleFail++;
    return null;
  }
  const src = fs.readFileSync(p, "utf8");
  return { rel, label, src, blocks: extractRuleBlocks(src) };
});
const baseRule = ruleSrc[0];
if (baseRule && baseRule.blocks) {
  for (const other of ruleSrc.slice(1)) {
    if (!other) continue;
    for (const sym of Object.keys(baseRule.blocks)) {
      const a = baseRule.blocks[sym], b = other.blocks[sym];
      if (!a || !b) {
        console.log(`✗ [规则漂移] ${sym} 在 ${other.rel} 未能稳健提取`);
        ruleFail++;
        continue;
      }
      if (normRule(a) !== normRule(b)) {
        console.log(`✗ [规则漂移] ${sym} 不一致：${baseRule.rel} ↔ ${other.rel}`);
        ruleFail++;
      }
    }
  }
  for (const item of ruleSrc) {
    if (!item) continue;
    if (!item.src.includes("SINGLE_TERM_GUARD") || !item.src.includes("SINGLE_TERM_PREV")) {
      console.log(`✗ [规则漂移] ${item.rel} singleTermOk 未同时引用 GUARD/PREV`);
      ruleFail++;
    }
  }
}
if (!ruleFail) console.log("✓ [规则漂移] GUARD/PREV/slashSeriesNames 三处来源一致");
fail += ruleFail;

console.log(fail ? `\n${fail} 组不符` : `\n全部 ${Object.keys(CASES).length + extraTotal} 组通过`);
process.exit(fail ? 1 : 0);