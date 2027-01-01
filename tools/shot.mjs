// 手机视口截图 + JS 异常收集（Chrome DevTools Protocol，零依赖）
// 用法: node tools/shot.mjs "http://127.0.0.1:8765/#/list" list.png [width] [height] [waitMs]
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const [, , url, out, w = "390", h = "844", wait = "2600", scrollY = "0"] = process.argv;
if (!url || !out) {
  console.error("usage: node tools/shot.mjs <url> <out.png> [w] [h] [waitMs]");
  process.exit(2);
}
const CHROME = [
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
].find((p) => fs.existsSync(p));
if (!CHROME) { console.error("no chrome"); process.exit(2); }

const port = 9300 + Math.floor(Math.random() * 400);
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "seer-shot-"));
const chrome = spawn(CHROME, [
  "--headless=new", "--disable-gpu", "--hide-scrollbars", "--mute-audio",
  "--no-first-run", "--no-default-browser-check", "--disable-extensions",
  `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, "about:blank",
], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
setTimeout(() => { console.error("SHOT TIMEOUT"); try { chrome.kill("SIGKILL"); } catch { } process.exit(3); }, 30000).unref();

let ws, seq = 0;
const pending = new Map();
const errors = [];
const logs = [];
let sessionId = null;

function send(method, params = {}, sid = null) {
  return new Promise((resolve, reject) => {
    const mid = ++seq;
    pending.set(mid, { resolve, reject });
    ws.send(JSON.stringify({ id: mid, method, params, ...(sid ? { sessionId: sid } : {}) }));
  });
}

function onEvent(msg) {
  if (msg.id && pending.has(msg.id)) {
    const p = pending.get(msg.id); pending.delete(msg.id);
    if (msg.error) p.reject(new Error(msg.error.message)); else p.resolve(msg.result);
    return;
  }
  const m = msg.method;
  if (m === "Runtime.exceptionThrown") {
    const d = msg.params.exceptionDetails;
    errors.push(`${d.text || "exception"} ${d.exception?.description || ""}`.trim().slice(0, 600));
  } else if (m === "Log.entryAdded") {
    const e = msg.params.entry;
    if (e.level === "error") errors.push(`${e.source}: ${e.text} ${e.url || ""}`.slice(0, 600));
  } else if (m === "Runtime.consoleAPICalled") {
    const text = (msg.params.args || []).map((a) => a.value ?? a.description ?? "").join(" ");
    if (msg.params.type === "error") errors.push(("console: " + text).slice(0, 600));
    else logs.push("console " + text);
  }
}

async function main() {
  for (let i = 0; i < 50; i++) {
    try {
      const r = await fetch(`http://127.0.0.1:${port}/json/version`);
      if (r.ok) { ws = new WebSocket((await r.json()).webSocketDebuggerUrl); break; }
    } catch { }
    await sleep(120);
  }
  if (!ws) throw new Error("cdp not ready");
  await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
  ws.onmessage = (ev) => onEvent(JSON.parse(ev.data));

  const { targetId } = await send("Target.createTarget", { url: "about:blank" });
  sessionId = (await send("Target.attachToTarget", { targetId, flatten: true })).sessionId;

  await send("Page.enable", {}, sessionId);
  await send("Runtime.enable", {}, sessionId);
  await send("Log.enable", {}, sessionId);
  await send("Emulation.setDeviceMetricsOverride", {
    width: +w, height: +h, deviceScaleFactor: 2, mobile: true, screenWidth: +w, screenHeight: +h,
  }, sessionId);
  await send("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 }, sessionId);
  await send("Page.navigate", { url }, sessionId);
  await sleep(+wait);
  const preExpr = process.env.PREEXPR;
  if (preExpr) {
    await send("Runtime.evaluate", { expression: preExpr, returnByValue: true, awaitPromise: true }, sessionId);
    await sleep(1800);
  }
  if (+scrollY) { await send("Runtime.evaluate", { expression: `window.scrollTo(0,${+scrollY})` }, sessionId); await sleep(500); }
  if (process.env.DRAGTEST) {
    const evalv = async (expression) => (await send("Runtime.evaluate", { expression, returnByValue: true }, sessionId)).result.value;
    const card = await evalv(`(()=>{const c=document.querySelector('#spgrid .spcard');if(!c)return null;const r=c.getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2}})()`);
    const tab = await evalv(`(()=>{const t=document.querySelector("#tabbar .tab[data-tab='lineups']");if(!t)return null;const r=t.getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2}})()`);
    const trace = [];
    const snap = async (tag) => {
      const v = await evalv(`(()=>{const g=document.querySelector('.spdragghost');const x=g?parseFloat(g.style.left):0,y=g?parseFloat(g.style.top):0;const u=g?document.elementFromPoint(x,y):null;return {hash:location.hash,ghost:g?[Math.round(g.getBoundingClientRect().left),Math.round(g.getBoundingClientRect().top)]:null,active:!!window.__seerDragActive,under:u?{cls:String(u.className).slice(0,60),card:!!(u.closest&&u.closest('.linecard[data-team]'))}:null};})()`);
      trace.push({ tag, ...v });
    };
    if (card && tab) {
      await send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: card.x, y: card.y, id: 1 }] }, sessionId);
      await sleep(420);
      await snap("hold");
      await send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x: card.x, y: card.y - 10, id: 1 }] }, sessionId);
      await sleep(180);
      await snap("begin");
      await send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x: tab.x, y: tab.y, id: 1 }] }, sessionId);
      await sleep(700);
      await snap("tab");
      for (let y = tab.y - 80; y >= 260; y -= 90) {
        await send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x: 195, y, id: 1 }] }, sessionId);
        await sleep(130);
        await snap("y" + y);
      }
      await send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] }, sessionId);
      await sleep(300);
      await snap("up");
      trace.push({ tag: "events", value: await evalv("JSON.stringify((window.__ev||[]).slice(-20))") });
    }
    console.log("DRAGTRACE", JSON.stringify(trace));
  }
  if (process.env.HSWIPE) {
    const [x1, y, x2, steps = "6"] = String(process.env.HSWIPE).split(",").map(Number);
    await send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: x1, y, id: 1 }] }, sessionId);
    await sleep(120);
    for (let i = 1; i <= steps; i++) {
      const x = x1 + ((x2 - x1) * i) / steps;
      await send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x, y, id: 1 }] }, sessionId);
      await sleep(80);
    }
    const mid = await send("Runtime.evaluate", {
      expression: `JSON.stringify({tf:getComputedStyle(document.querySelector('#view')).transform,cls:String(document.querySelector('#view').className),y:(document.querySelector('#view').scrollTop||0),vTop:Math.round(document.querySelector('#view').getBoundingClientRect().top),pTop:document.querySelector('.lineupPeek')?Math.round(document.querySelector('.lineupPeek').getBoundingClientRect().top):null,scrollY:window.scrollY,vSum:(()=>{const s=document.querySelector('#view .summary');return s?Math.round(s.getBoundingClientRect().top):null})(),pSum:(()=>{const p=document.querySelector('.lineupPeek');const s=p&&p.querySelector('.summary');return s?Math.round(s.getBoundingClientRect().top):null})(),pPad:document.querySelector('.lineupPeek')?getComputedStyle(document.querySelector('.lineupPeek')).padding:null,vPad:getComputedStyle(document.querySelector('#view')).padding,vSize:(()=>{const s=document.querySelector('#view .slot');const b=s?s.getBoundingClientRect():null;return b?[Math.round(b.width),Math.round(b.height)]:null})(),pSize:(()=>{const p=document.querySelector('.lineupPeek');const s=p&&p.querySelector('.slot');const b=s?s.getBoundingClientRect():null;return b?[Math.round(b.width),Math.round(b.height)]:null})(),vW:Math.round(document.querySelector('#view').getBoundingClientRect().width),pW:(()=>{const p=document.querySelector('.lineupPeek');return p?Math.round(p.getBoundingClientRect().width):null})(),pL:(()=>{const p=document.querySelector('.lineupPeek');return p?Math.round(p.getBoundingClientRect().left):null})(),vL:Math.round(document.querySelector('#view').getBoundingClientRect().left)})`,
      returnByValue: true,
    }, sessionId);
    console.log("HSWIPE_MID", mid.result.value);
    if (process.env.HSHOT) {
      const sh = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: false }, sessionId);
      fs.writeFileSync(process.env.HSHOT, Buffer.from(sh.data, "base64"));
    }
    await send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] }, sessionId);
    await sleep(1200);
    const after = await send("Runtime.evaluate", {
      expression: `JSON.stringify({tf:getComputedStyle(document.querySelector('#view')).transform,cls:String(document.querySelector('#view').className),hash:location.hash})`,
      returnByValue: true,
    }, sessionId);
    console.log("HSWIPE_AFTER", after.result.value);
  }
  if (process.env.DRAG2) {
    const [x1, y1, x2, y2, steps = "8"] = String(process.env.DRAG2).split(",").map(Number);
    await send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: x1, y: y1, id: 1 }] }, sessionId);
    await sleep(420);
    for (let i = 1; i <= steps; i++) {
      const x = x1 + ((x2 - x1) * i) / steps, y = y1 + ((y2 - y1) * i) / steps;
      await send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x, y, id: 1 }] }, sessionId);
      await sleep(90);
    }
    await send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] }, sessionId);
    await sleep(900);
  }
  const probeExpr = process.env.PROBE;
  if (probeExpr) {
    const pr = await send("Runtime.evaluate", { expression: probeExpr, returnByValue: true, awaitPromise: true }, sessionId);
    if (pr.exceptionDetails) {
      const d = pr.exceptionDetails;
      console.log("PROBE_ERR", (d.exception && d.exception.description) || d.text || "evaluate failed");
    } else {
      console.log("PROBE", JSON.stringify(pr.result && pr.result.value, null, 1));
    }
    await sleep(500);
  }
  for (const tk of ["TAP", "TAP2", "TAP3", "TAP4"]) {
    const v = process.env[tk];
    if (!v) continue;
    const [tx, ty] = String(v).split(",").map(Number);
    await send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: tx, y: ty }] }, sessionId);
    await sleep(70);
    await send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] }, sessionId);
    await sleep(900);
  }
  const shot = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: false }, sessionId);
  fs.writeFileSync(out, Buffer.from(shot.data, "base64"));
  const metrics = await send("Runtime.evaluate", {
    expression: `JSON.stringify({title:document.title,hash:location.hash,bodyH:document.body.scrollHeight,viewH:innerHeight,view:(document.querySelector('#view')||{}).innerText?.slice(0,80),heroImg:(document.querySelector('.hrart img')||{}).src,tabs:[...document.querySelectorAll('#tabbar .tab')].map(b=>({t:b.innerText.trim(),r:(()=>{const x=b.getBoundingClientRect();return [x.x|0,x.y|0,x.width|0,x.height|0]})()}))})`,
    returnByValue: true,
  }, sessionId);
  console.log(JSON.stringify({ out, errors, metrics: JSON.parse(metrics.result.value || "{}") }, null, 1));
}

main().catch((e) => { console.error("FAIL", e.message); process.exitCode = 1; process.exit(1); })
  .finally(() => {
    try { ws && ws.close(); } catch { }
    chrome.kill("SIGKILL");
    setTimeout(() => { try { fs.rmSync(profile, { recursive: true, force: true }); } catch { } }, 300);
  });
