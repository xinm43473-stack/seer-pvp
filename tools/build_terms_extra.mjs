// 生成 assets/data/terms_extra.js：把 SeerAPI glossary 里 app 还没收录的「通用效果 / 规则」名词补进名词表。
// 只收 kind=4（规则/通用名词）里至少有 2 个字的词，跳过纯连接词（然后/之后/以/首次…）与待补占位。
// 用法：node tools/build_terms_extra.mjs [glossary.json 路径]
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..");
const dataDir = path.join(root, "assets", "data");
const glossFile = process.argv[2] || path.resolve(root, "data", "seerapi", "glossary.json");
const require = createRequire(import.meta.url);
global.window = {};
require(path.join(dataDir, "core.js"));
const T = ((global.window.SEER_CORE || {}).terms || {}).terms || {};
const g = JSON.parse(fs.readFileSync(glossFile, "utf8"));
const entries = Array.isArray(g) ? g : (g.entries || []);
// 连接词 / 通用代词 / 一句话就能说完的规则词：放进去只会让正文到处被标记，不收
const STOP = new Set(["待补", "然后", "之后", "以", "首次", "已损失体力", "当回合", "改变", "达到", "保留", "执行", "“秒杀”", "己方", "对方", "众数", "回合开始"]);
const out = {};
const used = new Set();
entries.forEach(e => {
  if (!e || e.kind !== 4) return;
  const name = String(e.name || "").trim();
  const desc = String(e.desc || "").trim();
  if (!name || !desc || STOP.has(name)) return;
  if ([...name].length < 2) return;          // 单字词会把正文标得乱七八糟
  if (T[name] || out[name]) {
    return;
  }
  out[name] = [desc, "g", "eff"];
  used.add(name);
});
// 同名词多条 desc 的：把后面的并进来而不是丢
entries.forEach(e => {
  if (!e || e.kind !== 4) return;
  const name = String(e.name || "").trim();
  const desc = String(e.desc || "").trim();
  if (!out[name] || !desc || out[name][0].includes(desc)) return;
  out[name][0] += "；" + desc;
});
const js = "/* 由 tools/build_terms_extra.mjs 生成：SeerAPI glossary 里补充的通用效果名词（app 主数据未收录的部分） */\n" +
  "window.SEER_TERMS_EXTRA = " + JSON.stringify(out, null, 0) + ";\n";
fs.writeFileSync(path.join(dataDir, "terms_extra.js"), js);
console.log("terms_extra entries:", Object.keys(out).length);
console.log(Object.keys(out).join("、"));