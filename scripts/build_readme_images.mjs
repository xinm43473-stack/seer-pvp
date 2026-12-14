// 重建 README 用图（文件名不变，直接覆盖）。公共 CDP 逻辑在 cdp_shots.mjs。
// 优先连本机固定目录服务（http://127.0.0.1:8765），这样体系/阵容都是真实磁盘内容；
// 服务没起时退回 file://（体系仍在 DATA 里，阵容抽屉会是空态）。
// 用法：node scripts/build_readme_images.mjs [场景名 ...] [--browser 路径]
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { launchChrome, navigateReady, capture, fileUrl, sleep } from './cdp_shots.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..');
const HTML = path.join(ROOT, 'references', 'spirit_synergy_view.html');
const OUT = path.join(ROOT, 'docs', 'images');
const BRIDGE = 'http://127.0.0.1:8765/references/spirit_synergy_view.html';

const SCENES = {
  'ui-main': {
    size: [1600, 1000], js: "select('4186',false); var L=document.querySelector('#list'); if(L) L.scrollTop=0;",
    note: '主界面：精灵图鉴',
  },
  'ui-systems': {
    size: [1680, 1080], js: "select('4620',false); openSystemManager('edit','灯使pp流'); setSysZoom(0.8);",
    sel: '#sysModal .sysbox', note: '体系画布',
  },
  'ui-lineup': {
    size: [1440, 900], js: "select('4186',false); ldToggle(true);",
    sel: '#lineupDrawer', note: '阵容抽屉',
  },
  'ui-filter': {
    size: [1600, 1000], js: "select('4186',false); var L=document.querySelector('#list'); if(L) L.scrollTop=0; openFilterPanel();",
    note: '筛选面板（整屏）',
  },
  'ui-editor': {
    size: [1440, 900], js: "select('4186',false); openEditor();",
    sel: '#editModal .editbox', note: '编辑精灵',
  },
  'ui-library': {
    size: [1440, 900], js: "select('4186',false); libContext='list'; openLibrary();",
    sel: '#libModal .libbox', note: '从精灵库添加',
  },

};

const ARCH_CSS = `
*{box-sizing:border-box;margin:0;padding:0}
body{background:#0b1220;color:#dbe6f5;font-family:"Microsoft YaHei",system-ui,sans-serif;padding:28px 34px}
h1{font-size:30px;letter-spacing:.5px}h1 span{color:#4ea1ff}
.sub{color:#93a7c4;font-size:13px;margin:8px 0 22px}
.cols{display:flex;gap:10px;align-items:stretch;margin-top:4px}
.col{background:#121d31;border:1px solid #24334d;border-radius:12px;padding:14px;flex:1 1 0;min-width:0}
.col h2{font-size:13px;color:#7fb3ff;margin-bottom:12px;padding-bottom:8px;border-bottom:1px solid #24334d}
.card{background:#0f1929;border:1px solid #22304a;border-radius:8px;padding:10px 12px;margin-bottom:9px}
.card b{display:block;font-size:12.5px;color:#e8f0fc;margin-bottom:4px}
.card small{display:block;font-size:11px;line-height:1.55;color:#8fa3c0}
.arrow{flex:0 0 26px;align-self:center;color:#4ea1ff;font-size:22px;text-align:center}
.gate{margin-top:18px;background:#101b2d;border:1px solid #24334d;border-radius:10px;padding:12px 16px;font-size:12px;color:#8fa3c0;display:flex;justify-content:space-between}
.gate em{font-style:normal;color:#6fd39b}
.foot{margin-top:12px;display:flex;justify-content:space-between;font-size:11px;color:#607694}
`;

const archCard = (title, desc) => `<div class="card"><b>${title}</b><small>${desc}</small></div>`;

function buildArchHtml() {
  const cols = [
    ['数据来源', [
      ['SeerAPI 项目', '魂印、六维、技能、术语、立绘资源'],
      ['BWIKI 精灵页', '魂印全文、种族值、属性与克制面板'],
      ['贴吧月度图鉴', '竞技图鉴与强度排行（人工参考）'],
      ['官方限制池 / 赛季榜单', '当季 ban 位与竞技点校准'],
    ]],
    ['结构化数据层', [
      ['data/bwiki', '全量图鉴 1204 只（2987–4971）'],
      ['data/seerapi', '六维、技能、魂印、术语、资料'],
      ['data/derived', '隐藏精灵库 1978 只、魂印名词 564 条'],
      ['references/catalog', '精灵 231 只、体系 28 套、显式边 47 条'],
    ]],
    ['生成与校验', [
      ['rebuild_view.py', '单文件前端，内联全部数据'],
      ['check_roster.py', '名册与硬编码计数一致性，0 ERROR'],
      ['doctor.py', '口径体检'],
      ['smoke_test.py', '端到端冒烟（无头浏览器）'],
    ]],
    ['交付产物', [
      ['spirit_synergy_view.html', '单文件前端，约 13.6 MB，双击即用'],
      ['SKILL.md', 'Agent Skill 入口与命令速查'],
      ['SeerPeak.exe', 'Windows 桌面版，WebView2 + 本机静态服务'],
      ['Release 发行包', 'SeerPeak-win64.zip'],
    ]],
  ];
  return `<!DOCTYPE html><html><head><meta charset="utf-8"><style>${ARCH_CSS}</style></head><body>
<h1>赛尔号：巅峰之战 PvP 资料库 · <span>架构</span></h1>
<div class="sub">数据抓取 → 结构化校验 → 单文件前端 / Agent Skill / Windows 桌面版</div>
<div class="cols">${cols.map(([title, cards], i) => `
  ${i ? '<div class="arrow">→</div>' : ''}
  <div class="col"><h2>${title}</h2>${cards.map(([a, b]) => archCard(a, b)).join('')}</div>`).join('')}</div>
<div class="gate"><span>校验门槛：<em>check_roster 0 错误 · editor_schema 通过 · audit_mechanics 0 条 · smoke_test 全通过</em></span><span>体系 28 套 / 显式边 47 条 / 已核联动 24 条</span></div>
<div class="foot"><span>仓库 xinm43473-stack/seer-pvp</span><span>数据来源：SeerAPI 项目 与 BWIKI 精灵页</span><span>快照：2026-12-11</span></div>
</body></html>`;
}

async function bridgeAlive() {
  try {
    const r = await fetch('http://127.0.0.1:8765/api/ping');
    return r.ok;
  } catch { return false; }
}

async function main() {
  const args = process.argv.slice(2);
  const browser = args[0] === '--browser' ? args[1] : undefined;
  const names = args.filter((a) => !a.startsWith('--') && a !== browser);
  const bad = names.filter((n) => !SCENES[n] && n !== 'architecture');
  if (bad.length) { console.error('未知场景：' + bad.join(', ')); process.exit(2); }

  const live = await bridgeAlive();
  console.log(live ? '使用本机服务：' + BRIDGE : '本机服务未启动，退回 file://（阵容抽屉为空）');
  const html = await fs.readFile(HTML, 'utf8');
  await fs.mkdir(OUT, {recursive: true});

  const jobs = names.length ? names : ['ui-main', 'ui-systems', 'ui-lineup', 'ui-filter', 'ui-editor', 'architecture'];
  for (const name of jobs) {
    const probe = path.join(ROOT, 'references', '_readme_shot.html');
    if (name === 'architecture') {
      const s = await launchChrome({browser, size: [1680, 1000]});
      try {
        await fs.writeFile(probe, buildArchHtml(), 'utf8');
        await navigateReady(s.cdp, fileUrl(probe), {marker: null});
        const size = await capture(s.cdp, path.join(OUT, 'architecture.png'), 'body');
        console.log(`architecture   ${size.width}x${size.height}`);
      } finally { await s.close(); await fs.rm(probe, {force: true}).catch(() => {}); }
      continue;
    }
    const scene = SCENES[name];
    const s = await launchChrome({browser, size: scene.size});
    try {
      // headless 的 window-size 含窗口边框，视口会比传入值小；直接钉住视口尺寸
      await s.cdp.send('Emulation.setDeviceMetricsOverride', {
        width: scene.size[0], height: scene.size[1], deviceScaleFactor: 1, mobile: false,
      });
      const wait = scene.settleMs || 800;
      let size;
      if (live) {
        // 真页面：navigate 后直接在执行上下文里跑场景脚本，等价于用户点击
        await navigateReady(s.cdp, BRIDGE, {marker: null, timeout: 25000});
        for (let i = 0; i < 50; i++) {
          if (await s.cdp.eval("typeof select==='function' && document.querySelectorAll('#list li').length>0")) break;
          await sleep(200);
        }
        await sleep(400);
        await s.cdp.eval(scene.js);
        await sleep(wait);
        size = await capture(s.cdp, path.join(OUT, name + '.png'), scene.sel);
      } else {
        const driver = `<script>window.addEventListener('load',function(){
          setTimeout(function(){(async function(){try{ ${scene.js}
            await new Promise(function(r){setTimeout(r,${wait});});
            document.documentElement.setAttribute('data-shot-ready','1');
          }catch(e){document.title='SHOTERR:'+String(e&&e.stack||e);}})();},900);});
        </script>`;
        await fs.writeFile(probe, html.replace('</body>', driver + '\n</body>'), 'utf8');
        await navigateReady(s.cdp, fileUrl(probe), {marker: 'data-shot-ready', timeout: 20000});
        await sleep(400);
        size = await capture(s.cdp, path.join(OUT, name + '.png'), scene.sel);
      }
      console.log(`${name.padEnd(14)} ${size.width}x${size.height}  ← ${scene.note}`);
    } finally { await s.close(); await fs.rm(probe, {force: true}).catch(() => {}); }
  }
}
main().catch((e) => { console.error(e); process.exitCode = 1; });
