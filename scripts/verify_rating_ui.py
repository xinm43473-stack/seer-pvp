# -*- coding: utf-8 -*-
"""评级星级改造的前端真实验证（无头浏览器，隔离：不写真实存档、不调 8765 写接口）。

覆盖：
- 手机端详情编辑态：9 档星级 chip（顺序 九星→四星），无自由文本输入框，
  无「暂无评级 / 三星 / 论外」选项；点选落盘到内存 state，再点一次清空；
  旧值「特殊」原样保留并有提示。
- 桌面端编辑器：rating 控件为 select，档位来自 schema terms.rating；
  标准值预选正确；旧值「特殊 / 草王真可爱」作为「旧值」选项保留，未改动保存不被冲掉。

用法::

    python scripts/verify_rating_ui.py
    python scripts/verify_rating_ui.py --browser "C:\\path\\to\\chrome.exe" --keep
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESKTOP_HTML = ROOT / "seerdata" / "spirit_synergy_view.html"
MOBILE_HTML = ROOT / "index.html"

CANON = ["九星", "八星", "七星半", "七星", "六星半", "六星", "五星半", "五星", "四星"]

DESKTOP_PROBE = r"""
<script>
(function(){
  var R = [];
  function ok(name, cond, extra){ R.push({name:name, pass:!!cond, extra:extra==null?"":String(extra)}); }
  function finish(){ document.title = "VRATING:" + JSON.stringify(R); }
  try{ ldSave = function(){}; scheduleProjectSave = function(){}; }catch(e){}
  setTimeout(function(){
    try{
      var schema = (DATA.editor && DATA.editor.schema) || {};
      var terms = (schema.terms && schema.terms.rating) || [];
      ok("桌面 schema 档位顺序", JSON.stringify(terms) === JSON.stringify(__CANON__), terms.join(","));
      var rf = (schema.fields||[]).find(function(f){return f.key==="rating";});
      ok("桌面 rating 字段为 enum", rf && rf.type==="enum" && rf.terms==="rating", JSON.stringify(rf&&{type:rf.type,terms:rf.terms}));

      // 标准值精灵 2987 = 六星半
      select("2987"); openEditor();
      var sel = document.querySelector('#fields select[data-f="rating"]');
      ok("桌面评级控件为 select", !!sel, sel ? sel.tagName : "无控件");
      var opts = sel ? Array.prototype.map.call(sel.options, function(o){return o.textContent;}) : [];
      ok("桌面选项=未设置+9档", opts.length === 1 + __CANON__.length, opts.join("|"));
      var canonOpts = opts.slice(1);
      ok("桌面档位顺序", JSON.stringify(canonOpts) === JSON.stringify(__CANON__), canonOpts.join(","));
      ok("标准值预选六星半", sel && sel.value === "六星半", sel && sel.value);

      // 选 九星 并提交，校验落盘内存值
      if(sel){ sel.value = "九星"; }
      commitEditor();
      ok("桌面选九星后写内存值", (edits["2987"]||{}).rating === "九星", JSON.stringify((edits["2987"]||{}).rating));

      // 旧值「特殊」3022：打开编辑器不改，提交后保留
      select("3022"); openEditor();
      var sel2 = document.querySelector('#fields select[data-f="rating"]');
      var oldOpt = sel2 && Array.prototype.find.call(sel2.options, function(o){return o.textContent.indexOf("旧值")>=0;});
      ok("旧值「特殊」以旧值选项呈现", !!oldOpt && oldOpt.textContent.indexOf("特殊")>=0,
         sel2 ? sel2.options[sel2.selectedIndex].textContent : "无");
      commitEditor();
      ok("旧值「特殊」未改动保存被保留", (edits["3022"]||{}).rating === "特殊", JSON.stringify((edits["3022"]||{}).rating));

      // 旧值「草王真可爱」3322
      select("3322"); openEditor();
      var sel3 = document.querySelector('#fields select[data-f="rating"]');
      var oldOpt3 = sel3 && Array.prototype.find.call(sel3.options, function(o){return o.textContent.indexOf("旧值")>=0;});
      ok("旧值「草王真可爱」以旧值选项呈现", !!oldOpt3 && oldOpt3.textContent.indexOf("草王真可爱")>=0,
         sel3 ? sel3.options[sel3.selectedIndex].textContent : "无");
      commitEditor();
      ok("旧值「草王真可爱」未改动保存被保留", (edits["3322"]||{}).rating === "草王真可爱",
         JSON.stringify((edits["3322"]||{}).rating));
    }catch(err){
      R.push({name:"桌面探针异常", pass:false, extra:String(err && err.stack || err).slice(0,160)});
    }
    finish();
  }, 600);
})();
</script>
"""

MOBILE_PROBE = r"""
<script>
(function(){
  var R = [];
  function ok(name, cond, extra){ R.push({name:name, pass:!!cond, extra:extra==null?"":String(extra)}); }
  function finish(){ document.title = "VRATING:" + JSON.stringify(R); }
  function chips(){
    return Array.prototype.map.call(document.querySelectorAll('.editpanel [data-act="edit-rating-preset"]'),
      function(b){return b.dataset.v;});
  }
  setTimeout(function(){
    try{
      var schema = (M.SCHEMA && M.SCHEMA) || {};
      var terms = (schema.terms && schema.terms.rating) || [];
      ok("手机 schema 档位顺序", JSON.stringify(terms) === JSON.stringify(__CANON__), terms.join(","));

      M.navigate("/spirit/2987");
      setTimeout(function(){
        try{
          M.openEditor("2987");
          var labels = chips();
          ok("手机端 9 档 chip", labels.length === __CANON__.length, labels.join(","));
          ok("手机 chip 顺序", JSON.stringify(labels) === JSON.stringify(__CANON__), labels.join(","));
          ok("手机无自由文本输入框", !document.querySelector("#editRating"), "");
          var banned = ["暂无评级","三星","论外","二星","一星"];
          ok("手机无旧预设/论外选项", labels.every(function(x){return banned.indexOf(x)<0;}), labels.join(","));

          // 点选第一档 九星
          var first = document.querySelector('.editpanel [data-v="九星"]');
          if(first) first.click();
          var after = M.eff("2987");
          ok("点选九星后内存值=九星", after && after.rating === "九星", JSON.stringify(after && after.rating));
          // 再点一次清空
          var again = document.querySelector('.editpanel [data-v="九星"]');
          if(again) again.click();
          after = M.eff("2987");
          ok("再点一次九星清空评级", after && after.rating === "", JSON.stringify(after && after.rating));

          // 旧值「特殊」3022
          M.navigate("/spirit/3022");
          setTimeout(function(){
            try{
              M.openEditor("3022");
              var lab = chips();
              var active = document.querySelectorAll('.editpanel .fchip.on');
              var hints = Array.prototype.map.call(document.querySelectorAll('.editpanel .hint'),
                function(h){return h.textContent;});
              var node = M.eff("3022");
              ok("旧值「特殊」无 chip 高亮", active.length === 0, "active=" + active.length);
              ok("旧值「特殊」有保留提示", hints.some(function(t){return t.indexOf("特殊")>=0;}), hints.join(" / "));
              ok("旧值「特殊」内存值未被清空", node && node.rating === "特殊", JSON.stringify(node && node.rating));
            }catch(e){ R.push({name:"手机旧值探针异常", pass:false, extra:String(e&&e.stack||e).slice(0,160)}); }
            finish();
          }, 250);
        }catch(e){ R.push({name:"手机探针异常", pass:false, extra:String(e&&e.stack||e).slice(0,160)}); finish(); }
      }, 250);
    }catch(e){ R.push({name:"手机启动探针异常", pass:false, extra:String(e&&e.stack||e).slice(0,160)}); finish(); }
  }, 800);
})();
</script>
"""


def find_browser(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit)
        if p.exists():
            return p
        raise SystemExit(f"找不到浏览器：{explicit}")
    env = os.environ.get("SMOKE_BROWSER")
    if env and Path(env).exists():
        return Path(env)
    for cand in (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    ):
        if Path(cand).exists():
            return Path(cand)
    raise SystemExit("没有可用的 Chrome/Edge，可用 --browser 指定路径")


def run_browser(browser: Path, probe: Path, budget: int) -> str:
    profile = Path(tempfile.mkdtemp(prefix="vrating-"))
    try:
        cmd = [str(browser), "--headless=new", "--disable-gpu", "--hide-scrollbars",
               "--window-size=1500,1400", f"--virtual-time-budget={budget}",
               f"--user-data-dir={profile}", "--dump-dom", probe.as_uri()]
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=120).stdout
    finally:
        shutil.rmtree(profile, ignore_errors=True)


def extract(dom: str) -> list[dict]:
    m = re.search(r"<title>VRATING:(\[.*?\])</title>", dom, re.S)
    if not m:
        raise SystemExit("未拿到探针结果（页面可能报错或未完成）")
    return json.loads(m.group(1).replace("&quot;", '"'))


def main() -> int:
    ap = argparse.ArgumentParser(description="评级星级改造前端验证")
    ap.add_argument("--browser", default=None)
    ap.add_argument("--keep", action="store_true", help="保留临时探针页面")
    args = ap.parse_args()
    browser = find_browser(args.browser)

    canon_js = json.dumps(CANON, ensure_ascii=False)
    desktop_probe = DESKTOP_PROBE.replace("__CANON__", canon_js)
    mobile_probe = MOBILE_PROBE.replace("__CANON__", canon_js)

    probes = []
    try:
        # 桌面探针必须放在 seerdata/ 下，相对资源才解析得到。
        d_html = DESKTOP_HTML.read_text(encoding="utf-8")
        d_probe = DESKTOP_HTML.parent / f"_vrating_desktop_{os.getpid()}.html"
        d_probe.write_text(d_html.replace("</body>", desktop_probe + "\r\n</body>", 1), encoding="utf-8")
        probes.append(d_probe)

        m_html = MOBILE_HTML.read_text(encoding="utf-8")
        m_probe = ROOT / f"_vrating_mobile_{os.getpid()}.html"
        m_probe.write_text(m_html.replace("</body>", mobile_probe + "\r\n</body>", 1), encoding="utf-8")
        probes.append(m_probe)

        d_dom = run_browser(browser, d_probe, 15000)
        d_results = extract(d_dom)
        m_dom = run_browser(browser, m_probe, 20000)
        m_results = extract(m_dom)
    finally:
        if not args.keep:
            for p in probes:
                p.unlink(missing_ok=True)

    failed = 0
    for label, results in (("桌面端", d_results), ("手机端", m_results)):
        print(f"--- {label} ---")
        for r in results:
            tag = "PASS " if r["pass"] else "FAIL "
            if not r["pass"]:
                failed += 1
            print(tag + r["name"] + (("  ← " + r["extra"]) if r["extra"] else ""))

    print(f"\n失败 {failed} 项；探针文件：{[str(p) for p in probes]}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
