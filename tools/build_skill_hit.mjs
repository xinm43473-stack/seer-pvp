// 生成 assets/data/skill_hit.js：技能 id → 命中率（-1 表示必中）。
// 数据来自桌面缓存 data/seerapi/seerapi_skills_cache.json（准确率/必中字段）+ SeerAPI /v1/skill/<id> 补齐缺口。
// 用法：node tools/build_skill_hit.mjs [--offline]
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..");
const dataDir = path.join(root, "assets", "data");
const cacheFile = path.join(here, ".cache_skill_hit.json");
const desktopCache = path.resolve(root, "data", "seerapi", "seerapi_skills_cache.json");
const SEERAPI_BASE = "https://api.seerapi.com/v1";
const require = createRequire(import.meta.url);
global.window = {};
require(path.join(dataDir, "core.js"));
require(path.join(dataDir, "library.js"));
const D = global.window.SEER_CORE || {};
const L = global.window.SEER_LIBRARY || {};

const ids = new Set();
const add = arr => (arr || []).forEach(s => { if (s && s.id != null) ids.add(String(s.id)); });
Object.values(D.nodes || {}).forEach(n => add(n.skills));
Object.values((D.media && D.media.spirits) || {}).forEach(m => add(m.skills));
(L.spirits || []).forEach(n => add(n.skills));

let base = {};
try { base = JSON.parse(fs.readFileSync(desktopCache, "utf8")) || {}; } catch (e) { console.warn("desktop cache missing:", e.message); }
let extra = {};
try { extra = JSON.parse(fs.readFileSync(cacheFile, "utf8")) || {}; } catch (e) { extra = {}; }

const offline = process.argv.includes("--offline");
const valOf = doc => {
  if (!doc || typeof doc !== "object") return undefined;
  if (doc.must_hit === true) return -1;
  const acc = Number(doc.accuracy);
  if (Number.isFinite(acc) && acc > 0) return acc;
  return undefined;
};
const todo = [...ids].filter(id => valOf(base[id]) === undefined && valOf(extra[id]) === undefined);
console.log("skill ids:", ids.size, "need fetch:", todo.length);
if (!offline && todo.length) {
  let done = 0, failed = 0, idx = 0;
  const worker = async () => {
    while (idx < todo.length) {
      const id = todo[idx++];
      try {
        const r = await fetch(SEERAPI_BASE + "/skill/" + encodeURIComponent(id), { headers: { accept: "application/json" } });
        if (r.ok) { extra[id] = await r.json(); } else failed++;
      } catch (e) { failed++; }
      done++;
      if (done % 100 === 0) { console.log("fetched", done, "/", todo.length, "failed", failed); fs.writeFileSync(cacheFile, JSON.stringify(extra)); }
    }
  };
  await Promise.all(Array.from({ length: 8 }, worker));
  fs.writeFileSync(cacheFile, JSON.stringify(extra));
  console.log("fetch done. failed:", failed);
}
const out = {};
[...ids].sort((a, b) => Number(a) - Number(b)).forEach(id => {
  const v = valOf(base[id]);
  const v2 = v !== undefined ? v : valOf(extra[id]);
  if (v2 !== undefined) out[id] = v2;
});
const js = "/* 由 tools/build_skill_hit.mjs 生成：技能命中率表（-1 = 必中，其余为百分比数值） */\n" +
  "window.SEER_SKILL_HIT=" + JSON.stringify(out) + ";\n";
fs.writeFileSync(path.join(dataDir, "skill_hit.js"), js);
console.log("skill_hit entries:", Object.keys(out).length, "missing:", ids.size - Object.keys(out).length);