// CDP 无头 Chrome 公共层：给截图/文案导出脚本用，Node 22+ 内置 WebSocket/fetch，无第三方依赖。
// 统一处理：找浏览器、启动隔离实例、连接 CDP、注入探针、等待就绪、区域/视口截图、清理。
import { spawn } from 'node:child_process';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const BROWSERS = [
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  '/usr/bin/google-chrome', '/usr/bin/chromium',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
];

export async function findBrowser(explicit) {
  if (explicit) {
    try { await fs.stat(explicit); return explicit; }
    catch { throw new Error(`找不到浏览器：${explicit}`); }
  }
  for (const p of BROWSERS) {
    try { await fs.stat(p); return p; } catch {}
  }
  throw new Error('没有可用的 Chrome / Edge，请设置 SEER_BROWSER 或改用 --browser 指定');
}

// CDP 消息层：id 对齐请求/响应，事件仅计数不处理（够用）
export class CDP {
  constructor(ws) {
    this.ws = ws; this.id = 0; this.pending = new Map(); this.events = [];
    ws.addEventListener('message', (ev) => {
      const m = JSON.parse(ev.data);
      if (m.id && this.pending.has(m.id)) {
        const {resolve, reject} = this.pending.get(m.id);
        this.pending.delete(m.id);
        m.error ? reject(new Error(JSON.stringify(m.error))) : resolve(m.result);
      } else if (m.method) this.events.push(m.method);
    });
  }
  send(method, params = {}) {
    return new Promise((resolve, reject) => {
      const id = ++this.id;
      this.pending.set(id, {resolve, reject});
      this.ws.send(JSON.stringify({id, method, params}));
    });
  }
  async eval(expression) {
    const r = await this.send('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true});
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
    return r.result.value;
  }
}

// 启动一个隔离的 headless Chrome 并连上 CDP；close() 负责关连接、杀进程、删临时 profile。
export async function launchChrome({browser, size = [1680, 1020]} = {}) {
  const exe = await findBrowser(browser || process.env.SEER_BROWSER);
  const profile = await fs.mkdtemp(path.join(os.tmpdir(), 'seer-cdp-'));
  const port = 9400 + Math.floor(Math.random() * 500);
  const proc = spawn(exe, ['--headless=new', '--disable-gpu', '--hide-scrollbars',
    `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
    `--window-size=${size[0]},${size[1]}`, 'about:blank'], {stdio: 'ignore'});
  let ws;
  try {
    const base = `http://127.0.0.1:${port}`;
    let ready = false;
    for (let i = 0; i < 80 && !ready; i++) {
      try { ready = (await fetch(`${base}/json/version`)).ok; } catch {} if (!ready) await sleep(200);
    }
    if (!ready) throw new Error(`Chrome CDP 未就绪：${base}`);
    const target = await (await fetch(`${base}/json/new?about:blank`, {method: 'PUT'})).json();
    ws = new WebSocket(target.webSocketDebuggerUrl);
    await new Promise((res, rej) => {
      ws.addEventListener('open', res, {once: true});
      ws.addEventListener('error', rej, {once: true});
    });
    const cdp = new CDP(ws);
    await cdp.send('Page.enable'); await cdp.send('Runtime.enable');
    return {
      cdp,
      close: async () => {
        if (ws.readyState === WebSocket.OPEN) ws.close();
        proc.kill();
        await fs.rm(profile, {recursive: true, force: true}).catch(() => {});
      },
    };
  } catch (e) {
    if (ws && ws.readyState === WebSocket.OPEN) ws.close();
    proc.kill();
    await fs.rm(profile, {recursive: true, force: true}).catch(() => {});
    throw e;
  }
}

// 探针 HTML：注入主题 seed + 驱动脚本；驱动跑完后设 data-shot-ready=1。
// driver 包成 async IIFE，等 settleMs 再标 ready，避开 focus/scroll 的异步收起动作。
export function buildProbe(html, {theme = 'dark', js = '', settleMs = 260} = {}) {
  const seed = `<script>try{localStorage.setItem('seer_peak_view_theme','${theme}');}catch(e){}</script>`;
  const driver = `<script>window.addEventListener('load',function(){setTimeout(function(){
    (async function(){
      try{ ${js}
        await new Promise(function(r){setTimeout(r,${settleMs});});
        document.documentElement.setAttribute('data-shot-ready','1'); }
      catch(e){ document.title='SHOTERR:'+String(e&&e.stack||e); }
    })();
  },1000);});</script>`;
  return html.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n' + seed, 1)
             .replace('</body>', driver + '\n</body>', 1);
}

export async function navigateReady(cdp, url, {marker = 'data-shot-ready', timeout = 18000} = {}) {
  await cdp.send('Page.navigate', {url});
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    if (await cdp.eval('document.readyState') === 'complete') break;
    await sleep(120);
  }
  if (marker) {
    while (Date.now() < deadline) {
      if (await cdp.eval(`document.documentElement.getAttribute('${marker}')==='1' || document.title.indexOf('SHOTERR:')===0`)) break;
      await sleep(120);
    }
  }
  const err = await cdp.eval('document.title');
  if (String(err).startsWith('SHOTERR:')) throw new Error(err);
}

// 截图：sel 为空则截视口；否则按元素 rect 精确 clip。返回 {width,height}。
export async function capture(cdp, outFile, sel) {
  let clip;
  if (sel) {
    const r = await cdp.eval(`(function(){var e=document.querySelector(${JSON.stringify(sel)});
      if(!e) return null; var r=e.getBoundingClientRect();
      return {x:r.left+window.scrollX,y:r.top+window.scrollY,w:r.width,h:r.height};})()`);
    if (!r || r.w < 2 || r.h < 2) throw new Error(`元素不可见或太小：${sel} → ${JSON.stringify(r)}`);
    clip = {x: Math.max(0, Math.floor(r.x)), y: Math.max(0, Math.floor(r.y)),
      width: Math.ceil(r.w), height: Math.ceil(r.h), scale: 1};
  } else {
    const r = await cdp.eval('({w:innerWidth,h:innerHeight})');
    clip = {x: 0, y: 0, width: r.w, height: r.h, scale: 1};
  }
  const shot = await cdp.send('Page.captureScreenshot', {format: 'png', captureBeyondViewport: true, clip});
  await fs.writeFile(outFile, Buffer.from(shot.data, 'base64'));
  return {width: clip.width, height: clip.height};
}

export function fileUrl(p) { return 'file:///' + p.replace(/\\/g, '/'); }
