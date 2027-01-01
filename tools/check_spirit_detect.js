#!/usr/bin/env node
/* 回归：spirit-link.js 的 checkUpdates（进入程序自动检测精灵资料更新）口径与降级路径。
   node tools\check_spirit_detect.js —— 只跑 Node VM，不联网、不写任何项目文件。 */
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const ROOT = path.resolve(__dirname, "..");
let pass = 0, fail = 0;
function ok(name, cond, extra) {
  if (cond) { pass++; console.log("✓ " + name); }
  else { fail++; console.log("✗ " + name + (extra != null ? "  -> " + extra : "")); }
}
function makeEnv(opts) {
  const store = new Map();
  const calls = { fetch: [], post: [] };
  const localStorage = {
    getItem: k => store.has(k) ? store.get(k) : null,
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: k => store.delete(k),
  };
  const sandbox = {
    window: {}, document: { createElement: () => ({ style: {} }), querySelector: () => null },
    console, Math, JSON, Object, Array, String, Number, RegExp, Date, Set, Map, Symbol, Error,
    parseInt, parseFloat, isNaN, isFinite, Promise, setTimeout, clearTimeout,
    localStorage, URL, encodeURIComponent, decodeURIComponent,
  };
  sandbox.globalThis = sandbox;
  sandbox.window.window = sandbox.window;
  vm.createContext(sandbox);
  vm.runInContext(fs.readFileSync(path.join(ROOT, "assets/js/domain.js"), "utf8"), sandbox);
  vm.runInContext(fs.readFileSync(path.join(ROOT, "assets/js/spirit-link.js"), "utf8"), sandbox);
  const SD = sandbox.window.SpiritDomain;
  const known = new Set(opts.baseIds || []);
  const libMap = new Map();
  const nodeMap = new Map();
  (opts.extraKnown || []).forEach(id => known.add(String(id)));
  const state = {
    spirits: opts.spirits || {},
    meta: opts.meta || { checked_at: "", added: [] },
    rev: 0,
    library: opts.libraryLoaded ? { spirits: (opts.baseIds || []).map(id => ({ id })) } : null,
  };
  let loadedLib = 0;
  const bridge = {
    ping: async () => ({ ok: true }),
    get: async () => { throw new Error("HTTP 404"); },
    post: async (p, body) => {
      calls.post.push(p);
      if (opts.bridgePost) return opts.bridgePost(p, body, calls);
      throw new Error("本地服务未连接");
    },
    postState: async () => ({ ok: true }),
  };
  sandbox.fetch = async (url) => {
    calls.fetch.push(String(url));
    if (opts.fetch) return opts.fetch(String(url), calls);
    throw new Error("offline");
  };
  const engine = sandbox.window.SpiritLink.create({
    domain: SD,
    seerApiBase: "https://api.seerapi.example/v1",
    h5AssetBase: "https://h5.example/",
    getBridge: () => bridge,
    getBridgeUrl: () => opts.bridgeUrl == null ? "http://127.0.0.1:8765" : opts.bridgeUrl,
    getBridgeFeatures: () => ["official-spirits"],
    getSpirits: () => state.spirits,
    setSpirits: v => { state.spirits = v || {}; },
    getMeta: () => state.meta,
    setMeta: v => { state.meta = v; },
    getRev: () => state.rev,
    setRev: v => { state.rev = v; },
    bumpRev: () => { state.rev++; },
    registerKnowledge: () => ({}),
    knowledgeDoc: () => ({}),
    knowledgeObj: {},
    attrTypesMap: () => ({}),
    attrTableRev: () => 0,
    typeNameCache: new Map(),
    bundleIconIds: new Set(),
    remoteAsset: (d, id) => "https://cdn.example/" + d + "/" + id + ".png",
    assetPrefix: "../assets/",
    lsKey: "seer_m_spirit_updates",
    probeKey: "seer_m_spirit_probe",
    loadLibrary: async () => {
      loadedLib++;
      if (!opts.libraryLoaded) {
        state.library = { spirits: (opts.baseIds || []).map(id => ({ id })) };
      }
      return state.library;
    },
    getLibraryState: () => state.library,
    getLibraryMap: () => opts.libraryLoaded || true ? libMap : libMap,
    getNodeMap: () => nodeMap,
    getBaseIds: opts.noBaseGetter ? undefined : () => opts.baseIds || [],
    parseInlineDefs: () => ({}),
  });
  return { engine, state, calls, sandbox, store, loadedLibRef: () => loadedLib };
}
function pageResp(ids, hash, total) {
  const count = total == null ? ids.length : total;
  return {
    ok: true, status: 200,
    json: async () => ({
      count, hash: hash || "a8f05432",
      next: "", results: ids.map(id => ({ id })),
    }),
  };
}
(async () => {
  // 1. 指纹一致：只发一次轻探针，不拉全量分页；官方无候选 -> 无更新
  {
    const env = makeEnv({
      baseIds: [1, 2, 3], meta: { checked_at: "", added: [], api_hash: "H1" },
      fetch: async (url) => {
        if (/\/pet\?limit=1$/.test(url)) return pageResp([1], "H1", 3);
        throw new Error("不应分页请求: " + url);
      },
      bridgePost: async () => ({ ok: true, spirits: [], total: 10 }),
    });
    const r = await env.engine.checkUpdates();
    ok("指纹一致只探针一次", env.calls.fetch.length === 1 && env.calls.fetch[0].endsWith("/pet?limit=1"), JSON.stringify(env.calls.fetch));
    ok("指纹一致无新精灵", r.hasUpdate === false && r.newSpirits.length === 0 && r.source === "SeerAPI + 官方 Unity CDN", JSON.stringify(r));
  }
  // 2. 指纹变化：全量分页找新 ID + 官方候选合并（名字取官方），并刷新本地探针指纹
  {
    const pages = {
      "https://api.seerapi.example/v1/pet?limit=200": { ids: [1, 2, 3, 100], hash: "H2", total: 4 },
    };
    const env = makeEnv({
      baseIds: [1, 2, 3], meta: { checked_at: "", added: [], api_hash: "H1" },
      fetch: async (url) => {
        if (/limit=1$/.test(url)) return pageResp([1], "H2", 4);
        if (url === "https://api.seerapi.example/v1/pet?limit=200") return pageResp(pages[url].ids, "H2", 4);
        throw new Error("unexpected " + url);
      },
      bridgePost: async (p, body) => {
        if (body.known.includes(100)) throw new Error("known 不应包含候选 100");
        return { ok: true, spirits: [{ id: 200, name: "官方新精灵" }], total: 20 };
      },
    });
    const r = await env.engine.checkUpdates();
    ok("指纹变化发现两路候选", r.hasUpdate === true && r.newSpirits.map(s => s.id).join(",") === "100,200", JSON.stringify(r));
    ok("官方候选带出名字", r.newSpirits[1].name === "官方新精灵");
    ok("检测成功后回写探针指纹", JSON.parse(env.store.get("seer_m_spirit_probe") || "{}").api_hash === "H2", env.store.get("seer_m_spirit_probe"));
  }
  // 3. 探针指纹一致但官方名单有官方先行新精灵：仍判有更新
  {
    const env = makeEnv({
      baseIds: [1, 2, 3], meta: { checked_at: "", added: [], api_hash: "H1" },
      fetch: async (url) => pageResp([1], "H1", 3),
      bridgePost: async () => ({ ok: true, spirits: [{ id: 300, name: "新神" }], total: 20 }),
    });
    const r = await env.engine.checkUpdates();
    ok("官方先行新精灵可检出", r.hasUpdate === true && r.newSpirits.length === 1 && r.newSpirits[0].id === 300 && r.source === "SeerAPI + 官方 Unity CDN", JSON.stringify(r));
  }
  // 4. 存量待修复计入；is_new 待补齐不计入（避免源站长期不全时反复弹窗）
  {
    const env = makeEnv({
      baseIds: [1, 2, 3], meta: { api_hash: "H1" },
      spirits: {
        "9": { id: 9, knowledge_ver: 1 },                 // 旧版非 is_new 记录 -> 待修复
        "10": { id: 10, is_new: true, needs_api_sync: true }, // 新精灵待源站对齐 -> 不计
        "11": { id: 11, is_new: true, knowledge_ver: 2 },
      },
      fetch: async (url) => pageResp([1], "H1", 3),
      bridgePost: async () => ({ ok: true, spirits: [], total: 10 }),
    });
    const r = await env.engine.checkUpdates();
    ok("待修复只计非 is_new 记录", r.hasUpdate === true && JSON.stringify(r.repairIds) === "[9]", JSON.stringify(r));
  }
  // 5. 两路都失败（离线）：不提示更新，errors 如实记录
  {
    const env = makeEnv({
      baseIds: [1, 2, 3], meta: { api_hash: "H1" },
      fetch: async () => { throw new Error("Failed to fetch"); },
      bridgePost: async () => { throw new Error("HTTP 500"); },
    });
    const r = await env.engine.checkUpdates();
    ok("离线两路失败不弹更新", r.hasUpdate === false && r.newSpirits.length === 0 && r.errors.length === 2, JSON.stringify(r));
  }
  // 6. SeerAPI 失败但官方源有候选：仍可检测
  {
    const env = makeEnv({
      baseIds: [1, 2, 3], meta: { api_hash: "H1" },
      fetch: async () => { throw new Error("Failed to fetch"); },
      bridgePost: async () => ({ ok: true, spirits: [{ id: 400, name: "官方源新精灵" }], total: 20 }),
    });
    const r = await env.engine.checkUpdates();
    ok("单路失败另一路仍检出", r.hasUpdate === true && r.newSpirits[0].id === 400 && r.source === "官方 Unity CDN" && r.errors.length === 1, JSON.stringify(r));
  }
  // 7. 旧数据包没有紧凑 id 表：退回加载全量库（不静默漏检）
  {
    const env = makeEnv({
      baseIds: [1, 2, 3], noBaseGetter: true, meta: { api_hash: "H1" },
      fetch: async (url) => pageResp([1], "H1", 3),
      bridgePost: async () => ({ ok: true, spirits: [], total: 10 }),
    });
    const r = await env.engine.checkUpdates();
    ok("无紧凑表退回加载全量库", env.loadedLibRef() === 1 && r.hasUpdate === false, "loaded=" + env.loadedLibRef() + " " + JSON.stringify(r));
  }
  // 8. 紧凑 id 表存在时不加载 15MB 全量库
  {
    const env = makeEnv({
      baseIds: [1, 2, 3], meta: { api_hash: "H1" },
      fetch: async (url) => pageResp([1], "H1", 3),
      bridgePost: async () => ({ ok: true, spirits: [], total: 10 }),
    });
    const r = await env.engine.checkUpdates();
    ok("有紧凑表不加载全量库", env.loadedLibRef() === 0 && r.hasUpdate === false, "loaded=" + env.loadedLibRef());
  }
  // 9. 无指纹（旧状态首次）：直接全量分页，并回写探针指纹，后续走轻探针
  {
    const env = makeEnv({
      baseIds: [1, 2, 3], meta: { checked_at: "", added: [] },
      fetch: async (url) => {
        if (/limit=1$/.test(url)) throw new Error("首次不应走探针");
        return pageResp([1, 2, 3, 500], "H9", 4);
      },
      bridgePost: async () => ({ ok: true, spirits: [], total: 10 }),
    });
    const r = await env.engine.checkUpdates();
    ok("无指纹首次直接全量扫描", r.hasUpdate === true && r.newSpirits[0].id === 500 && JSON.parse(env.store.get("seer_m_spirit_probe")).api_hash === "H9", JSON.stringify(r));
  }
  // 10. 更新主链仍可用：updateNewSpirits 记录 api_hash 并走同一已知集合口径
  {
    // 仅验证 update 的名单扫描 hash 记录：给最小可用环境（无候选，避免完整档案抓取）
    const env = makeEnv({
      baseIds: [1, 2, 3], music: true,
      fetch: async (url) => {
        if (/element_type_combination/.test(url)) return { ok: true, json: async () => ({ results: [], next: "" }) };
        if (/\/pet\?limit=200/.test(url)) return pageResp([1, 2, 3], "H7", 3);
        throw new Error("unexpected " + url);
      },
      bridgePost: async () => ({ ok: true, spirits: [], recommendations: [], total: 10 }),
    });
    // update 需要 library 状态（有 baseIds 表也无妨，loadLibrary 用 libraryLoaded 模拟）
    env.state.library = { spirits: [{ id: 1 }, { id: 2 }, { id: 3 }] };
    const res = await env.engine.update(() => {});
    ok("更新主链写入 meta.api_hash", env.state.meta.api_hash === "H7" && res.added.length === 0, JSON.stringify(env.state.meta));
  }
  console.log(`\n${fail ? "FAIL" : "PASS"}: ${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
