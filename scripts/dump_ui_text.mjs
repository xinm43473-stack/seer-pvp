// 抓取当前界面各视图的真实可见文案，供文档用词核对（不产出图片，只打印文字）。
// 用法：node scripts/dump_ui_text.mjs [--browser 路径]
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { launchChrome, buildProbe, navigateReady, fileUrl } from './cdp_shots.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..');
const HTML = path.join(ROOT, 'references', 'spirit_synergy_view.html');

const VIEWS = {
  main: `select('4186',false);`,
  system: `select('3741',false); openSystemManager('edit','涂蝶体系');`,
  editor: `select('4186',false); openEditor();`,
  library: `select('3896',false); openRoleLibrary();`,
  filter: `select('4186',false); openFilterPanel();`,
};

async function main() {
  const browserArg = process.argv[2] === '--browser' ? process.argv[3] : undefined;
  const html = await fs.readFile(HTML, 'utf8');
  const probe = path.join(ROOT, 'references', '_ui_text.html');
  const s = await launchChrome({browser: browserArg});
  try {
    for (const [name, js] of Object.entries(VIEWS)) {
      await fs.writeFile(probe, buildProbe(html, {js, settleMs: 0}), 'utf8');
      await navigateReady(s.cdp, fileUrl(probe), {marker: 'data-shot-ready', timeout: 12000});
      const txt = await s.cdp.eval(`(function(){
        var sels=['header','#hero','#systemsView','#roles','#counters','#filterPanel','#sysModal .sysbox','#editModal .editbox','#libModal .libbox'];
        var out=[];
        sels.forEach(function(s){
          var e=document.querySelector(s); if(!e) return;
          var st=getComputedStyle(e); if(e.hidden||st.display==='none') return;
          var t=(e.innerText||'').replace(/\\n{2,}/g,'\\n').trim();
          if(t) out.push('【'+s+'】\\n'+t.slice(0,2600));
        });
        return out.join('\\n\\n');
      })()`);
      console.log(`\n========== ${name} ==========\n${txt}`);
    }
  } finally {
    await s.close();
    await fs.rm(probe, {force: true}).catch(() => {});
  }
}
main().catch((e) => { console.error(e); process.exitCode = 1; });
