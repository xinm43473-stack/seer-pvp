// 区域截图：用 CDP Page.captureScreenshot(clip) 只截指定 DOM 元素，不截整页。
// 公共启动/连接/截图逻辑在 cdp_shots.mjs；这里只放场景表。
// 用法：node scripts/doc_shots.mjs [场景名 ...] [--browser 路径]
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { launchChrome, buildProbe, navigateReady, capture, fileUrl } from './cdp_shots.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..');
const HTML = path.join(ROOT, 'references', 'spirit_synergy_view.html');
const OUT = path.join(ROOT, 'docs', 'images');

// name -> { out, theme, js, sel, note }
const SCENES = {
  // ---- 主界面功能区 ----
  toolbar:   { out: 'r-toolbar.png',   theme: 'dark', js: "select('4186',false);",
               sel: 'header', note: '顶部工具栏' },
  picker:    { out: 'r-picker.png',    theme: 'dark', js: "select('4186',false);",
               sel: '.picker', note: '左侧搜索与列表' },
  filter:    { out: 'r-filter.png',    theme: 'dark', js: "select('4186',false); openFilterPanel();",
               sel: '#filterPanel', note: '筛选面板' },
  detail:    { out: 'r-detail.png',    theme: 'dark', js: "select('4186',false);",
               sel: '#hero .hero', note: '详情头部：立绘/六维/魂印' },
  soul:      { out: 'r-soul.png',      theme: 'dark', js: "select('4186',false);",
               sel: '#hero .hero > div:nth-child(2)', note: '定位与魂印' },
  note:      { out: 'r-note.png',      theme: 'dark', js: "select('4186',false);",
               sel: '#hero .noteblock', note: '实战备注' },
  skills:    { out: 'r-skills.png',    theme: 'dark', js: "select('4186',false);",
               sel: '#hero .skillhead + .skillscroll, #hero > div:last-child', note: '技能表（含表头与条数）' },
  graph:     { out: 'r-graph.png',     theme: 'dark', js: "select('3741',false);",
               sel: '#systemsView', note: '所属体系 / 联动（涂蝶体系，含标题）' },
  roles:     { out: 'r-roles.png',     theme: 'dark', js: "select('3896',false); removeFromPick('role',3134);",
               // 与用户本机一致：英灵剑圣已移出，显示 2 张卡（removeFromPick 依赖 state.sel，须在 select 之后）
               sel: '#roles', note: '相似定位卡片' },
  counters:  { out: 'r-counters.png',  theme: 'dark', js: "select('3896',false);",
               sel: '#counters', note: '被克制空态' },
  theme:     { out: 'r-theme.png',     theme: 'light', js: "select('4186',false);",
               sel: 'header', note: '浅色主题工具栏' },

  // ---- 体系管理 ----
  sysModal:  { out: 'r-sys-modal.png', theme: 'dark', js: "select('4620',false); openSystemManager('edit','灯使pp流'); setSysZoom(0.8);",
               sel: '#sysModal .sysbox', note: '体系管理弹窗（整体，灯使pp流）' },
  sysSide:   { out: 'r-sys-side.png',  theme: 'dark', js: "select('4620',false); openSystemManager('edit','灯使pp流'); setSysZoom(0.8);",
               sel: '#sysModal .sysside', note: '体系管理：搜索与体系列表' },
  sysCanvas: { out: 'r-sys-canvas.png',theme: 'dark', js: "select('4620',false); openSystemManager('edit','灯使pp流'); setSysZoom(0.8);",
               sel: '#sysModal .cvwrap', note: '体系管理：画布（灯使pp流，5 节点）' },
  sysBottom: { out: 'r-sys-bottom.png',theme: 'dark', js: "select('3741',false); openSystemManager('edit','涂蝶体系');",
               sel: '#sysModal .sysbox > .foot', note: '体系管理：导入导出' },
  sysCtx:    { out: 'r-sys-ctx.png',   theme: 'dark', js: `select('3741',false);
               var g=document.querySelector('#systemsView .gseg[data-sys-key]');
               var key=g ? g.getAttribute('data-sys-key') : '涂蝶体系';
               openSysCtxMenu(key, 260, 240);
               // openSysCtxMenu 里 b.focus() 触发 scroll 捕获监听，异步把菜单收起；
               // 等一帧后再强制打开，之后没有滚动/点击就不会再被关。
               setTimeout(function(){ document.getElementById('sysCtxMenu').hidden=false; }, 120);`,
               sel: '#sysCtxMenu', note: '体系右键菜单' },

  // ---- 编辑精灵 ----
  editModal: { out: 'r-edit-modal.png',theme: 'dark', js: "select('4186',false); openEditor();",
               sel: '#editModal .editbox', note: '编辑精灵弹窗（整体）' },
  editRoles: { out: 'r-edit-roles.png',theme: 'dark', js: "select('4186',false); openEditor();",
               sel: '#fields .chipeditor.roles', note: '编辑：定位选择' },
  editSkills:{ out: 'r-edit-skills.png',theme:'dark', js: "select('4186',false); openEditor();",
               sel: '#fields .skpick', note: '编辑：重点技能勾选' },

  // ---- 精灵库 ----
  libModal:  { out: 'r-lib-modal.png', theme: 'dark', js: "select('3896',false); openRoleLibrary();",
               sel: '#libModal .libbox', note: '精灵库弹窗（整体）' },
  libBar:    { out: 'r-lib-bar.png',   theme: 'dark', js: "select('3896',false); openRoleLibrary();",
               sel: '#libModal .libsearch', note: '精灵库：搜索与筛选' },
  libList:   { out: 'r-lib-list.png',  theme: 'dark', js: "select('3896',false); openRoleLibrary();",
               sel: '#libResults', note: '精灵库：候选列表' },
};

async function main() {
  const args = process.argv.slice(2);
  const browser = args[0] === '--browser' ? args[1] : undefined;
  const names = args.filter((a) => a !== '--browser' && a !== browser);
  const bad = names.filter((n) => !SCENES[n]);
  if (bad.length) { console.error('未知场景：' + bad.join(', ') + '\n可选：' + Object.keys(SCENES).join(', ')); process.exit(2); }
  if (!(await fs.stat(HTML).catch(() => null))) throw new Error('找不到前端产物：' + HTML);
  await fs.mkdir(OUT, {recursive: true});
  const html = await fs.readFile(HTML, 'utf8');
  const probe = path.join(ROOT, 'references', '_docshot_region.html');
  const s = await launchChrome({browser});
  try {
    for (const name of (names.length ? names : Object.keys(SCENES))) {
      const scene = SCENES[name];
      try {
        // setup 在场景 js 之前执行，用于把界面调到与用户本机编辑一致的状态
        const driverJs = (scene.setup ? scene.setup + '\n' : '') + scene.js;
        await fs.writeFile(probe, buildProbe(html, {...scene, js: driverJs}), 'utf8');
        await navigateReady(s.cdp, fileUrl(probe));
        const size = await capture(s.cdp, path.join(OUT, scene.out), scene.sel);
        console.log(`${name.padEnd(12)} ${scene.out.padEnd(24)} ${size.width}x${size.height}  ← ${scene.note}`);
      } catch (e) { console.error(`[${name}] 失败：${e.message}`); process.exitCode = 1; }
    }
  } finally {
    await s.close();
    await fs.rm(probe, {force: true}).catch(() => {});
  }
}
main().catch((e) => { console.error(e); process.exitCode = 1; });
