/* 仓库同步：从 GitHub 仓库拉取体系、阵容、相似定位、对策卡与精灵定位标签到本机。
   仓库目录结构会变（数据目录叫 seerdata/ 或 references/，可能在仓库根或 seer-peak-pvp/ 下），
   所以不写死路径：从仓库文件树里自动定位数据目录所在层级。
   读远端三级来源回退（raw.githubusercontent → jsDelivr → GitHub blob API），
   写本机仍走本地 /api/*，所以 APK 里照样能用，只有下载需要网络。
   更新口径：
   - 体系 / 阵容：同名文件跳过（不下载、不合并、不写回本机），只新增本机还没有的文件；
     本机列表读取失败直接报错中止，绝不按“本机为空”覆盖本机同名文件。
   - 相似定位 / 对策卡 / 精灵定位标签：合并数据（保留本机已有内容与手工修改，并入远端新增）。 */
(function () {
  "use strict";
  const M = window.M;

  const REPO = "xinm43473-stack/seer-pvp";
  const BRANCH = "main";
  const TREE_API = `https://api.github.com/repos/${REPO}/git/trees/${BRANCH}?recursive=1`;
  const RAW_BASE = `https://raw.githubusercontent.com/${REPO}/${BRANCH}/`;
  const CDN_BASE = `https://cdn.jsdelivr.net/gh/${REPO}@${BRANCH}/`;
  const blobApi = sha => `https://api.github.com/repos/${REPO}/git/blobs/${sha}`;
  const TIMEOUT_MS = 9000;
  /* 数据目录名不再写死：单工程是 seerdata/，远端旧仓库曾叫 references/，两种都认。
     refRootOf 返回数据目录相对仓库根的路径（如 "seer-peak-pvp/references/" 或 "seerdata/"）。 */
  const INDEX_NAME = "_index.json";
  const ROLE_STATE = "view_role_adds.json";
  const COUNTER_STATE = "view_counter_adds.json";
  const BTN_LABEL = "点击更新";

  function stamp() {
    try { return JSON.parse(localStorage.getItem(M.LS.ghSync) || "null"); } catch (e) { return null; }
  }
  function saveStamp(v) {
    try { localStorage.setItem(M.LS.ghSync, JSON.stringify(v)); } catch (e) { }
  }
  const sleep = ms => new Promise(r => setTimeout(r, ms));

  async function request(url, asJson) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), TIMEOUT_MS);
    try {
      const res = await fetch(url, { cache: "no-store", signal: ctrl.signal });
      // 403 也可能是限流或仓库不可访问；429 为限流，统一给友好文案，不再抛笼统 "HTTP n"。
      if (res.status === 403 || res.status === 429) {
        throw new Error("GitHub 访问受限（可能触发限流或仓库不可访问），请稍后再试");
      }
      if (!res.ok) throw new Error("HTTP " + res.status);
      return asJson ? res.json() : res.text();
    } catch (e) {
      if (e && e.name === "AbortError") throw new Error("超时");
      throw new Error((e && e.message) || String(e));
    } finally {
      clearTimeout(timer);
    }
  }

  function b64ToText(b64) {
    const bin = atob(String(b64).replace(/\s/g, ""));
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return new TextDecoder("utf-8").decode(bytes);
  }

  /* 单个文件按来源顺序取，任一成功即返回；全失败抛最后一条错误 */
  async function fetchText(f) {
    const tries = [
      { run: () => request(RAW_BASE + encodeURI(f.path), false) },
      { run: () => request(CDN_BASE + encodeURI(f.path), false) },
    ];
    if (f.sha) {
      tries.push({
        run: async () => {
          const doc = await request(blobApi(f.sha), true);
          if (!doc || doc.encoding !== "base64" || !doc.content) throw new Error("blob 格式不对");
          return b64ToText(doc.content);
        },
      });
    }
    let last = "下载失败";
    for (const t of tries) {
      try {
        const text = await t.run();
        if (!text || !text.trim()) throw new Error("空响应");
        return text;
      } catch (e) {
        last = (e && e.message) || String(e);
        await sleep(120);
      }
    }
    throw new Error(last);
  }

  async function fetchJson(f) {
    const text = await fetchText(f);
    try { return JSON.parse(text); } catch (e) { throw new Error("内容不是 JSON"); }
  }

  /* 仓库文件树里按目录挑 .json（只取该层，不递归子目录） */
  function pick(tree, dir) {
    const head = dir + "/";
    return (tree || [])
      .filter(f => f && f.type === "blob" && String(f.path).indexOf(head) === 0 && /\.json$/i.test(f.path))
      .map(f => ({ name: String(f.path).slice(head.length), path: f.path, size: f.size || 0, sha: f.sha || "" }))
      .filter(f => f.name.indexOf("/") < 0);
  }

  function ownerOf(name) {
    return String(name || "").replace(/^owner-/i, "").replace(/\.json$/i, "");
  }

  /* 仓库目录层级不写死：扫描文件树里所有 {seerdata|references}/{systems,lineups,roles,counters,state}/ 路径，
     返回数据目录的完整前缀（如 "seerdata/" 或 "seer-peak-pvp/references/"）。
     命中多个时优先同时有 systems 和 lineups 的。 */
  function refPrefixOf(tree) {
    const hits = {};
    (tree || []).forEach(f => {
      if (!f || f.type !== "blob") return;
      const m = /^(.*?)(?:^|\/)(references|seerdata)\/(systems|lineups|roles|counters|state)\/[^/]+\.json$/i.exec(String(f.path || ""));
      if (!m) return;
      const key = (m[1] ? m[1] + "/" : "") + m[2].toLowerCase() + "/";
      if (!hits[key]) hits[key] = {};
      hits[key][m[3].toLowerCase()] = true;
    });
    const names = Object.keys(hits);
    names.sort((a, b) => {
      const score = k => (hits[k].systems ? 2 : 0) + (hits[k].lineups ? 2 : 0) + Object.keys(hits[k]).length;
      return score(b) - score(a);
    });
    return names.length ? names[0] : null;
  }

  async function listRemote() {
    // tree 接口失败：request 直接抛错并中止整批（口径与桌面模板一致：tree 失败不静默回落，报错由上层 toast 提示）。
    const tree = await request(TREE_API, true);
    if (!tree || !Array.isArray(tree.tree)) throw new Error("仓库返回格式不对");
    // tree 可达但识别不到任何前缀（无命中）：保底 "seer-peak-pvp/references/"，与桌面模板 repoRootPrefix 保底一致。
    const ref = refPrefixOf(tree.tree) || "seer-peak-pvp/references/";
    const systems = pick(tree.tree, ref + "systems").filter(f => !/^_?index\.json$/i.test(f.name));
    const lineups = pick(tree.tree, ref + "lineups");
    const roles = pick(tree.tree, ref + "roles").filter(f => /^owner-/i.test(f.name));
    const counters = pick(tree.tree, ref + "counters").filter(f => /^owner-/i.test(f.name));
    const states = pick(tree.tree, ref + "state");
    const roleState = states.find(f => f.name === ROLE_STATE) || null;
    const ctrState = states.find(f => f.name === COUNTER_STATE) || null;
    const roleTagFiles = pick(tree.tree, ref + "state/edits/roles").filter(f => /^\d+\.json$/i.test(f.name));
    const classTagFiles = pick(tree.tree, ref + "state/edits/classes").filter(f => /^\d+\.json$/i.test(f.name));
    if (!systems.length && !lineups.length && !roles.length && !counters.length) {
      throw new Error("仓库里没有体系 / 阵容 / 相似定位 / 对策卡数据");
    }
    return {
      systems, lineups, roles, counters, roleState, ctrState,
      roleTagFiles, classTagFiles,
      commit: String(tree.sha || "").slice(0, 7),
    };
  }

  async function readLocal() {
    if (!M.state.bridge) throw new Error("未连接本地服务，读不到手机上的数据");
    // 体系 / 阵容同名跳过依赖本机文件清单：清单读失败必须抛错，不能当成空清单去写同名文件。
    const [sys, lin, roleDoc, ctrDoc, editDoc] = await Promise.all([
      M.Bridge.get("/api/systems"),
      M.Bridge.get("/api/lineups"),
      M.Bridge.get("/api/state/" + encodeURIComponent(ROLE_STATE)).catch(() => null),
      M.Bridge.get("/api/state/" + encodeURIComponent(COUNTER_STATE)).catch(() => null),
      M.Bridge.get("/api/state/edits").catch(() => null),
    ]);
    return {
      systems: ((sys && sys.items) || []).map(it => String(it.name)),
      lineups: ((lin && lin.teams) || []).map(t => String(t.file || (t.id + ".json"))),
      index: (lin && lin.index) || null,
      roleOwners: Object.keys((roleDoc && roleDoc.groups) || {}),
      ctrOwners: Object.keys((ctrDoc && ctrDoc.groups) || {}),
      edits: (editDoc && Array.isArray(editDoc.edits)) ? editDoc.edits : [],
    };
  }

  async function plan() {
    const remote = await listRemote();
    const local = await readLocal();
    const remoteLineups = remote.lineups.filter(f => f.name !== INDEX_NAME);
    // 摘要/统计口径现由 apply()/start() 基于 result 结果对象计算；这里只保留下游确实消费的字段。
    return {
      remote, local, remoteLineups,
      added: {
        systems: remote.systems.filter(f => local.systems.indexOf(f.name) < 0).map(f => f.name),
        lineups: remoteLineups.filter(f => local.lineups.indexOf(f.name) < 0).map(f => f.name),
      },
    };
  }

  /* 限并发；单个失败不打断整批 */
  async function pool(items, size, fn, onStep) {
    const fails = [];
    let next = 0;
    const worker = async () => {
      while (next < items.length) {
        const item = items[next++];
        let outcome = "";
        try {
          outcome = await fn(item);
        } catch (e) {
          outcome = "fail";
          fails.push({ name: item && item.name, message: (e && e.message) || String(e) });
        }
        if (onStep) {
          try { onStep(item, outcome); } catch (e) { }
        }
      }
    };
    await Promise.all(Array.from({ length: Math.min(size, items.length) }, worker));
    return fails;
  }

  /* ---------- 合并引擎 ----------
     规则：两边都保留，冲突以本机为准；只有本机没有的键 / 元素才从远端补进来。
     - 对象：按 key 递归合并，远端独有的 key 补入；
     - 数组：元素带身份键（id / key / pet+sid / a+b）时按身份对齐后逐项合并，远端独有的
       元素追加到末尾；其余（纯值、坐标对）按值去重后并集，本机顺序在前；
     - 标量 / 类型不同：保留本机。 */
  const clone = v => (v === undefined ? undefined : JSON.parse(JSON.stringify(v)));
  const isObj = v => !!v && typeof v === "object" && !Array.isArray(v);

  function canon(v) {
    if (v === null || typeof v !== "object") return JSON.stringify(v === undefined ? null : v);
    if (Array.isArray(v)) return "[" + v.map(canon).join(",") + "]";
    return "{" + Object.keys(v).sort().map(k => JSON.stringify(k) + ":" + canon(v[k])).join(",") + "}";
  }
  function sameJson(a, b) {
    try { return canon(a) === canon(b); } catch (e) { return false; }
  }

  function itemId(v) {
    if (!isObj(v)) return "";
    if (v.id !== undefined && v.id !== null && v.id !== "") return "id:" + v.id;
    if (v.key !== undefined && v.key !== null && v.key !== "") return "key:" + v.key;
    // 体系画布名词卡 {t,x,y} 没有 id/key：不按名词合并会在两端坐标不同时并出重复卡片。
    if (v.t !== undefined && v.t !== null && v.t !== "") return "t:" + v.t;
    if (v.pet !== undefined && v.sid !== undefined) return "s:" + v.pet + ":" + v.sid;
    if (v.a !== undefined && v.b !== undefined) return "ab:" + v.a + "|" + v.b;
    return "";
  }

  function mergeArr(local, remote) {
    const loc = Array.isArray(local) ? local : [];
    const rem = Array.isArray(remote) ? remote : [];
    const hasId = loc.some(v => itemId(v)) || rem.some(v => itemId(v));
    const out = [];
    if (hasId) {
      const at = {};
      const push = (v, merge) => {
        const id = itemId(v);
        const k = id || ("c:" + canon(v));
        if (at[k] === undefined) { at[k] = out.length; out.push(clone(v)); }
        else if (id && merge) out[at[k]] = mergeVal(out[at[k]], v);
      };
      loc.forEach(v => push(v, false));
      rem.forEach(v => push(v, true));
      return out;
    }
    const seen = {};
    loc.forEach(v => { const k = canon(v); if (!seen[k]) { seen[k] = true; out.push(clone(v)); } });
    rem.forEach(v => { const k = canon(v); if (!seen[k]) { seen[k] = true; out.push(clone(v)); } });
    return out;
  }

  function mergeVal(local, remote) {
    if (local === undefined) return clone(remote);
    if (remote === undefined) return clone(local);
    if (Array.isArray(local) && Array.isArray(remote)) return mergeArr(local, remote);
    if (isObj(local) && isObj(remote)) {
      const out = {};
      Object.keys(local).forEach(k => { out[k] = clone(local[k]); });
      Object.keys(remote).forEach(k => {
        if (!(k in local)) out[k] = clone(remote[k]);
        else out[k] = mergeVal(local[k], remote[k]);
      });
      return out;
    }
    return clone(local);
  }

  /* 相似定位 / 对策卡的一组成员行：按 id 对齐合并。
     - 本机行全部保留，note 等本机字段优先，远端只补缺字段；
     - 远端「可见」成员若在本地被移出过（留了 hidden:true 墓碑），合并时解除隐藏恢复显示；
     - 远端自身的 hidden:true 只是隐藏记录，不额外新增到本机。 */
  function rowKey(r) {
    if (isObj(r) && r.id !== undefined && r.id !== null) return "id:" + r.id;
    return "c:" + canon(r);
  }
  function mergeRows(localRows, remoteRows) {
    const out = [];
    const at = {};
    (Array.isArray(localRows) ? localRows : []).forEach(r => {
      const k = rowKey(r);
      if (at[k] === undefined) { at[k] = out.length; out.push(clone(r)); }
    });
    (Array.isArray(remoteRows) ? remoteRows : []).forEach(r => {
      const k = rowKey(r);
      if (at[k] !== undefined) {
        const m = mergeVal(out[at[k]], r);
        if (isObj(m) && !r.hidden && m.hidden) delete m.hidden;
        out[at[k]] = m;
      } else if (!(isObj(r) && r.hidden)) {
        at[k] = out.length;
        out.push(clone(r));
      }
    });
    return out;
  }

  /* ---------- 体系：同名跳过（不下载、不写回），只新增本机还没有的文件 ---------- */
  async function syncSystem(f, stats, localNames) {
    if (localNames.indexOf(f.name) >= 0) { stats.same++; return "same"; }
    const remote = await fetchJson(f);
    const stamped = await M.bridgeStamp(remote);
    await M.Bridge.post("/api/system/" + encodeURIComponent(f.name), stamped);
    stats.added++;
    return "added";
  }

  /* ---------- 阵容：同名跳过（不下载、不写回），只新增本机还没有的文件 ---------- */
  async function syncLineup(f, stats, localFiles) {
    if (localFiles.indexOf(f.name) >= 0) { stats.same++; return "same"; }
    const remote = await fetchJson(f);
    const stamped = await M.bridgeStamp(remote);
    await M.Bridge.post("/api/lineup/" + encodeURIComponent(f.name), stamped);
    stats.added++;
    return "added";
  }

  /* ---------- 相似定位 / 对策卡：合并更新 ----------
     本机独有的 owner 分组、本机成员行及 note 备注保留；远端新增分组、新增可见成员并入，
     远端在列但本地被「移出」（hidden:true）的成员解除隐藏恢复显示。
     个别远端文件下载失败只记失败项，绝不用残缺集合删掉本机内容。 */
  const GROUP_SPEC = {
    role: { label: "相似定位", state: ROLE_STATE, files: "roles", agg: "roleState", memKey: "roleAdds" },
    counter: { label: "对策卡", state: COUNTER_STATE, files: "counters", agg: "ctrState", memKey: "counterAdds" },
  };

  function mergeGroups(localGroups, remoteGroups) {
    const out = {};
    const loc = isObj(localGroups) ? localGroups : {};
    const rem = isObj(remoteGroups) ? remoteGroups : {};
    Object.keys(loc).forEach(o => {
      out[String(o)] = Array.isArray(loc[o]) ? loc[o].map(r => clone(r)) : [];
    });
    Object.keys(rem).forEach(o => {
      out[String(o)] = mergeRows(out[String(o)] || [], Array.isArray(rem[o]) ? rem[o] : []);
    });
    return out;
  }

  async function syncGroups(kind, p, step) {
    const spec = GROUP_SPEC[kind];
    const label = spec.label;
    const files = p.remote[spec.files] || [];
    const agg = p.remote[spec.agg] || null;
    const remoteGroups = {};
    const addOwner = (owner, rows) => {
      const k = String(owner);
      if (k === "undefined" || k === "null" || k === "") return;
      remoteGroups[k] = mergeRows(remoteGroups[k] || [], Array.isArray(rows) ? rows : []);
    };
    const handle = async f => {
      const doc = await fetchJson(f);
      if (!isObj(doc) || !Array.isArray(doc.rows)) throw new Error("格式不对");
      addOwner(doc.owner !== undefined && doc.owner !== null ? doc.owner : ownerOf(f.name), doc.rows);
      return "ok";
    };
    let done = 0;
    let poolFails = await pool(files, 6, handle, (f, out) => {
      step(label + " " + (++done) + "/" + files.length + " · " + (out === "fail" ? "失败" : "已下载") + " " + f.name);
    });
    if (poolFails.length) {
      const names = poolFails.map(x => x.name);
      const still = [];
      for (const f of files) {
        if (names.indexOf(f.name) < 0) continue;
        try { step("重试 " + label + " · " + f.name); await handle(f); }
        catch (e) { still.push({ name: f.name, message: (e && e.message) || String(e) }); }
      }
      poolFails = still;
    }
    const fails = poolFails.map(x => ({ name: x.name, message: x.message }));
    if (agg) {
      try {
        const doc = await fetchJson(agg);
        if (!isObj(doc) || !isObj(doc.groups)) throw new Error("格式不对");
        Object.keys(doc.groups).forEach(o => addOwner(o, doc.groups[o]));
      } catch (e) {
        fails.push({ name: agg.name, message: (e && e.message) || String(e) });
      }
    }

    let localDoc = null;
    try { localDoc = await M.Bridge.get("/api/state/" + encodeURIComponent(spec.state)); }
    catch (e) {
      if (!/HTTP 404/.test((e && e.message) || "")) {
        step(label + " · 读取本机数据失败，未写盘");
        return {
          addedGroups: 0, addedRows: 0, totalGroups: 0, wrote: false, failed: true,
          fails: [{ name: spec.state, message: "读取本机数据失败，未写盘：" + ((e && e.message) || e) }],
        };
      }
      localDoc = {};
    }
    const diskGroups = (isObj(localDoc) && isObj(localDoc.groups)) ? localDoc.groups : {};
    const memGroups = (M.state && isObj(M.state[spec.memKey])) ? M.state[spec.memKey] : {};
    const baseGroups = mergeGroups(diskGroups, memGroups);
    const merged = mergeGroups(baseGroups, remoteGroups);

    const baseOwners = Object.keys(baseGroups);
    const mergedOwners = Object.keys(merged);
    let addedGroups = 0, addedRows = 0, restoredRows = 0;
    const isVis = r => isObj(r) && !(r.hidden === true);
    mergedOwners.forEach(o => {
      const baseRows = Array.isArray(baseGroups[o]) ? baseGroups[o] : [];
      const mergedRowsArr = Array.isArray(merged[o]) ? merged[o] : [];
      if (baseOwners.indexOf(o) < 0) {
        addedGroups++;
        addedRows += mergedRowsArr.filter(isVis).length;
        return;
      }
      const baseVis = new Set(), baseAll = new Set();
      baseRows.forEach(r => {
        const k = rowKey(r);
        baseAll.add(k);
        if (isVis(r)) baseVis.add(k);
      });
      mergedRowsArr.filter(isVis).forEach(r => {
        const k = rowKey(r);
        if (baseVis.has(k)) return;
        if (baseAll.has(k)) restoredRows++; else addedRows++;
      });
    });
    let wrote = !sameJson(merged, diskGroups);
    if (wrote) {
      const out = Object.assign({}, isObj(localDoc) ? localDoc : {}, {
        generated_at: new Date().toISOString(),
        groups: merged,
      });
      try {
        await M.Bridge.postState(spec.state, out);
      } catch (e) {
        wrote = false;
        fails.push({ name: spec.state, message: "写入本机失败：" + ((e && e.message) || e) });
      }
    }
    if (wrote && M.state) M.state[spec.memKey] = mergeGroups(merged, {});
    const writeFailed = fails.some(x => x.name === spec.state);
    if (writeFailed) { addedGroups = 0; addedRows = 0; restoredRows = 0; }
    const summary = writeFailed ? "失败（未写入）"
      : wrote ? `合并完成（新增成员 ${addedRows} / 恢复显示 ${restoredRows}）` : "无新增";
    step(label + " · " + summary);
    return { addedGroups, addedRows, restoredRows, totalGroups: mergedOwners.length, wrote, failed: writeFailed, fails };
  }

  /* ---------- 定位（精灵定位标签）：roles / classes 按字符串数组并集合并 ---------- */
  function unionStrings() {
    const lists = Array.prototype.slice.call(arguments);
    const out = [];
    const seen = new Set();
    lists.forEach(list => {
      (Array.isArray(list) ? list : []).forEach(v => {
        const s = String(v == null ? "" : v).trim();
        if (s && !seen.has(s)) { seen.add(s); out.push(s); }
      });
    });
    return out;
  }

  async function syncTags(p, step) {
    const tagFiles = [];
    (p.remote.roleTagFiles || []).forEach(f => tagFiles.push({ field: "roles", f: f, name: "roles/" + f.name }));
    (p.remote.classTagFiles || []).forEach(f => tagFiles.push({ field: "classes", f: f, name: "classes/" + f.name }));
    const remoteTags = {};
    const collectDoc = (item, doc) => {
      if (!isObj(doc) || (doc[item.field] !== undefined && !Array.isArray(doc[item.field]))) {
        throw new Error("格式不对");
      }
      const id = item.f.name.replace(/\.json$/i, "");
      const cur = remoteTags[id] || {};
      cur[item.field] = unionStrings(cur[item.field], doc[item.field]);
      remoteTags[id] = cur;
    };
    let done = 0;
    let poolFails = await pool(tagFiles, 12, async item => {
      const doc = await fetchJson(item.f);
      collectDoc(item, doc);
      return "ok";
    }, item => {
      step("定位 " + (++done) + "/" + tagFiles.length + " · " + (item.field === "roles" ? "定位标签" : "分类标签") + " " + item.f.name);
    });
    if (poolFails.length) {
      const byName = {};
      tagFiles.forEach(it => { byName[it.name] = it; });
      const still = [];
      for (const x of poolFails) {
        const item = byName[x.name];
        if (!item) continue;
        try {
          const doc = await fetchJson(item.f);
          collectDoc(item, doc);
        } catch (e) {
          still.push({ name: x.name, message: (e && e.message) || String(e) });
        }
      }
      poolFails = still;
    }
    const fails = poolFails.map(x => ({ name: x.name, message: x.message }));

    const localRow = {};
    const mergeIntoLocal = row => {
      if (!isObj(row)) return;
      const k = String(row.key != null ? row.key : (row.id != null ? row.id : ""));
      if (!k || !/^\d+$/.test(k)) return;
      const cur = localRow[k] || {};
      cur.roles = unionStrings(cur.roles, row.roles);
      cur.classes = unionStrings(cur.classes, row.classes);
      localRow[k] = cur;
    };
    ((p.local && p.local.edits) || []).forEach(mergeIntoLocal);
    const persisted = (M.state && M.state.persisted) || {};
    const dirtyEdits = (M.state && M.state.edits) || {};
    Object.keys(persisted).forEach(k => mergeIntoLocal(Object.assign({ key: k }, persisted[k])));
    Object.keys(dirtyEdits).forEach(k => mergeIntoLocal(Object.assign({ key: k }, dirtyEdits[k])));

    const batch = [];
    let addedTags = 0;
    Object.keys(remoteTags).sort((a, b) => Number(a) - Number(b)).forEach(id => {
      if (!/^\d+$/.test(id)) return;
      const rem = remoteTags[id];
      const loc = localRow[id] || { roles: [], classes: [] };
      const baseRoles = loc.roles || [];
      const baseClasses = loc.classes || [];
      const nextRoles = unionStrings(baseRoles, rem.roles);
      const nextClasses = unionStrings(baseClasses, rem.classes);
      const row = { key: String(Number(id)), id: Number(id) };
      let changed = false;
      if (!sameJson(nextRoles, baseRoles)) {
        row.roles = nextRoles;
        addedTags += Math.max(0, nextRoles.length - baseRoles.length);
        changed = true;
      }
      if (!sameJson(nextClasses, baseClasses)) {
        row.classes = nextClasses;
        addedTags += Math.max(0, nextClasses.length - baseClasses.length);
        changed = true;
      }
      if (changed) batch.push(row);
    });
    let wrote = false;
    if (batch.length) {
      try {
        await M.Bridge.postState("edits", {
          generated_at: new Date().toISOString(),
          edits: batch,
          replace: false,
        });
        wrote = true;
      } catch (e) {
        fails.push({ name: "edits", message: "写入定位标签失败：" + ((e && e.message) || e) });
      }
    }
    step("定位 · " + (wrote ? ("已合并 " + batch.length + " 只精灵的定位标签") : fails.some(x => x.name === "edits") ? "写入失败" : "无新增标签"));
    return { owners: wrote ? batch.length : 0, addedTags: wrote ? addedTags : 0, wrote, failed: fails.some(x => x.name === "edits"), fails };
  }

  /* ---------- 阵容顺序 ---------- */
  async function syncIndex(idx, p) {
    const remote = await fetchJson(idx);
    let localIndex = p.local && p.local.index;
    if (!localIndex || !Object.keys(localIndex).length) {
      try { localIndex = (await M.Bridge.get("/api/lineups")).index; } catch (e) { localIndex = null; }
    }
    if (!localIndex || !Object.keys(localIndex).length) {
      await M.Bridge.post("/api/lineups-index", await M.bridgeStamp(remote));
      return "write";
    }
    const localDoc = {
      order: Array.isArray(localIndex.order) ? localIndex.order.slice() : [],
      selected: String(localIndex.selected || ""),
    };
    const merged = mergeVal(localDoc, isObj(remote) ? remote : {});
    if (!Array.isArray(merged.order)) merged.order = localDoc.order.slice();
    if (!merged.selected) merged.selected = String((remote && remote.selected) || "");
    if (sameJson({ order: merged.order, selected: merged.selected || "" }, localDoc)) return "same";
    await M.Bridge.post("/api/lineups-index", await M.bridgeStamp(merged));
    return "write";
  }

  /* ---------- 主流程 ---------- */
  async function apply(p, onStep) {
    const step = t => { if (onStep) onStep(t); };
    const mk = () => ({ added: 0, merged: 0, removed: 0, same: 0 });
    const stats = { system: mk(), lineup: mk() };
    const fails = [];
    const tagOf = out => out === "added" ? "新增" : out === "merged" ? "合并" : out === "same" ? "无变化" : "失败";

    const runList = async (label, files, concurrency, fn) => {
      let done = 0;
      const onOne = (f, out) => step(`${label} ${++done}/${files.length} · ${tagOf(out)} ${f && f.name}`);
      let left = await pool(files, concurrency, fn, onOne);
      if (left.length) {
        const names = left.map(x => x.name);
        const still = [];
        for (const f of files) {
          if (names.indexOf(f.name) < 0) continue;
          try {
            step(`重试 ${label} · ${f.name}`);
            await fn(f);
          } catch (e) {
            still.push({ name: f.name, message: (e && e.message) || String(e) });
          }
        }
        left = still;
      }
      left.forEach(x => fails.push({ kind: label, name: x.name, message: x.message }));
    };

    /* 体系 + 阵容两批并行：各自写各自的文件，互不冲突；失败隔离 / 重试 / 写盘口径不变。 */
    await Promise.all([
      runList("体系", p.remote.systems, 6, f => syncSystem(f, stats.system, p.local.systems || [])),
      runList("阵容", p.remoteLineups, 4, f => syncLineup(f, stats.lineup, p.local.lineups || [])),
    ]);

    /* 三类独立隔离：相似定位异常绝不连带阻断对策卡或定位；三段并行写不同 state 文件。 */
    const runIsolated = async (label, resKey, fn) => {
      try {
        const r = await fn();
        (r.fails || []).forEach(x => fails.push({ kind: label, name: x.name, message: x.message }));
        return r;
      } catch (e) {
        const msg = (e && e.message) || String(e);
        fails.push({ kind: label, name: "合并异常", message: msg });
        return { addedGroups: 0, addedRows: 0, totalGroups: 0, owners: 0, addedTags: 0, wrote: false, failed: true, fails: [{ name: "合并异常", message: msg }] };
      }
    };
    const [roleRes, ctrRes, tagRes] = await Promise.all([
      runIsolated("相似定位", "roleRes", () => syncGroups("role", p, step)),
      runIsolated("对策卡", "ctrRes", () => syncGroups("counter", p, step)),
      runIsolated("定位", "tagRes", () => syncTags(p, step)),
    ]);

    /* 阵容顺序：合并（order 并集、selected 本机优先），确有变化才写 */
    let indexState = "none";
    const idx = p.remote.lineups.find(f => f.name === INDEX_NAME);
    if (idx) {
      try {
        step("阵容顺序 · " + INDEX_NAME);
        indexState = await syncIndex(idx, p);
      } catch (e) {
        indexState = "fail";
        fails.push({ kind: "阵容顺序", name: INDEX_NAME, message: (e && e.message) || String(e) });
      }
    }
    return { fails, indexState, stats, roleRes, ctrRes, tagRes };
  }

  function fmtSkip(x) { return `新增 ${x.added} / 同名跳过 ${x.same}`; }
  function fmtGroup(g) {
    const parts = [];
    if (g.addedGroups) parts.push(`新增分组 ${g.addedGroups}`);
    if (g.addedRows) parts.push(`新增成员 ${g.addedRows}`);
    if (g.restoredRows) parts.push(`恢复显示 ${g.restoredRows}`);
    const base = parts.length ? parts.join(" / ") : "无新增";
    if (g.failed && !g.wrote) return "失败（未写盘）";
    if (g.fails && g.fails.length) return base + `（${g.fails.length} 项下载失败未并入）`;
    return base;
  }
  /* 进度短串：优先回传「体系 3/12」这类 x/y 前缀；不含 x/y 的阶段（重试、合并标签、阵容顺序等）
     回退消息首行截断，避免按钮文案停留在上一条进度上。 */
  function stepLabel(text) {
    const t = String(text || "");
    const m = /^(\S+) (\d+)\/(\d+)/.exec(t);
    if (m) return `${m[1]} ${m[2]}/${m[3]}`;
    const head = t.split(/\r?\n/)[0].trim();
    return head.length > 22 ? head.slice(0, 22) + "…" : head;
  }
  async function start(p, btn, onStep) {
    if (!p) return;
    if (btn) { btn.disabled = true; btn.textContent = "更新中…"; }
    const say = t => {
      if (typeof onStep === "function") { try { onStep(t); } catch (e) { } }
      const short = btn ? stepLabel(t) : "";
      if (btn && short) btn.textContent = short;
    };
    let result;
    try {
      result = await apply(p, say);
    } catch (e) {
      if (btn) { btn.disabled = false; btn.textContent = BTN_LABEL; }
      M.toast("更新失败：" + ((e && e.message) || e), 3600);
      return;
    }
    const doneOf = (kind, total) => Math.max(0, total - result.fails.filter(f => f.kind === kind).length);
    saveStamp({
      at: new Date().toISOString().slice(0, 19),
      systems: doneOf("体系", p.remote.systems.length),
      lineups: doneOf("阵容", p.remoteLineups.length),
      roles: result.roleRes.totalGroups,
      counters: result.ctrRes.totalGroups,
      commit: p.remote.commit,
    });
    const s = result.stats;
    const changedCount = s.system.added + s.system.merged + s.lineup.added + s.lineup.merged +
      (result.roleRes.wrote ? 1 : 0) + (result.ctrRes.wrote ? 1 : 0) + (result.tagRes.wrote ? 1 : 0) +
      (result.indexState === "write" ? 1 : 0);
    let reloaded = false;
    if (changedCount > 0 && typeof M.reloadAfterExternalSync === "function") {
      try { reloaded = await M.reloadAfterExternalSync(); } catch (e) { reloaded = false; }
    }
    // 同步结束后即时重绘设置页，刷新「上次同步」时间行；有无改动都触发，守卫避免接口缺失时报错。
    if (typeof M.render === "function") { try { M.render(); } catch (e) { } }
    if (btn) { btn.disabled = false; btn.textContent = BTN_LABEL; }
    if (!changedCount && !result.fails.length) {
      M.toast("已是最新，无需更新", 3000);
      return;
    }
    const parts = [];
    if (s.system.added || s.lineup.added || (result.indexState === "write")) {
      parts.push(`体系 ${fmtSkip(s.system)}`, `阵容 ${fmtSkip(s.lineup)}${result.indexState === "write" ? " · 顺序已更新" : ""}`);
    }
    if (result.roleRes.wrote) parts.push(`相似定位 ${fmtGroup(result.roleRes)}`);
    if (result.ctrRes.wrote) parts.push(`对策卡 ${fmtGroup(result.ctrRes)}`);
    if (result.tagRes.wrote) parts.push(`定位 补充标签 ${result.tagRes.addedTags} 个（涉及 ${result.tagRes.owners} 只精灵）`);
    const summary = parts.length ? "更新完成：" + parts.join("；") : "更新完成";
    if (result.fails.length) {
      const failText = result.fails.slice(0, 2).map(f => `${f.kind} ${f.name}（${f.message}）`).join("；");
      M.toast(`${summary}；失败 ${result.fails.length} 项：${failText}${result.fails.length > 2 ? " …" : ""}`, 5600);
    } else {
      M.toast(reloaded ? summary : summary + "（刷新页面后生效）", 4600);
    }
  }

  async function openFlow(btn) {
    if (!M.state.online) {
      M.toast("未连接本地服务，无法写入手机数据", 3200);
      return;
    }
    if (btn) { btn.disabled = true; btn.textContent = "读取中…"; }
    let p = null;
    try {
      p = await plan();
    } catch (e) {
      M.toast((e && e.message) || String(e), 3800);
    } finally {
      if (!p && btn) { btn.disabled = false; btn.textContent = BTN_LABEL; }
    }
    if (!p) return;
    await start(p, btn);
  }

  M.ghSync = { stamp };

  M.on("more-gh", btn => { openFlow(btn); });
})();