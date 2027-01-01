# -*- coding: utf-8 -*-
"""前端冒烟测试：无头 Chrome 跑一组 DOM 断言，防止几何/渲染/交互回归。

覆盖：数据规模、技能表属性图标、魂印逐条 boss 符号与全文直出、属性口径开关（宽松／严格／chip）、
编辑器卡片尺寸与层级、添加技能卡后的连线端点与线型、便签作为连线端点、
连线颜色（设置／落库／恢复默认／图鉴回放）、技能连线备注落库、定位与备注（图鉴显示／编辑字段合并／筛选定位组／顶部备注开关）、技能表与重点技能候选倒序、双第五只标一条重点、重点只认编辑设置、神谕特训不自动算重点、图鉴线型与卡片尺寸、
删除后回库面板可重加（软删除与 `inListOf` 一致）、单体系导出载荷。
全部通过时退出码 0。

用法::

    python scripts/smoke_test.py            # 自动找 Chrome / Edge
    python scripts/smoke_test.py --browser "C:\\path\\to\\chrome.exe" --keep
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
HTML = ROOT / "seerdata" / "spirit_synergy_view.html"
PROBE = r"""
<script>
(function(){
  var R = [];
  // 冒烟只验证页面逻辑，绝不写真实存档：阵容/状态都可能连到本机服务。
  try{ ldSave = function(){}; scheduleProjectSave = function(){}; }catch(e){}
  try{ clearTimeout(projectSaveTimer); projectSaveChain = Promise.resolve(); }catch(e){}
  function ok(name, cond, extra){ R.push({name:name, pass:!!cond, extra:extra==null?"":String(extra)}); }
  // 数据样本不满足时显式记 SKIP（不计入通过/失败），原因带进汇总，不再静默跳过。
  function skip(name, reason){ R.push({name:name, pass:null, skip:true, extra:reason==null?"":String(reason)}); }
  // 任一步抛错时把错误当成一条失败断言交回去，否则整条链断掉、只报「未拿到结果」
  var step = function(fn, ms){ setTimeout(function(){
    try{ fn(); }
    catch(err){
      R.push({name:"脚本异常", pass:false, extra:String(err && err.stack || err).slice(0,160)});
      document.title = "SMOKE:" + JSON.stringify(R);
    }
  }, ms); };

  step(function(){
    // 规模由 roster 与 library.adds 决定，不在测试里写死下限
    ok("数据规模", DATA.nodes.length>0 && DATA.systems.length>0,
       DATA.nodes.length+" 只 / "+DATA.systems.length+" 体系");
    // 库添加的精灵同 id 曾经被 DATA.outside 里的参照节点盖住，魂印/技能/所属体系都读错节点。
    var addId = (DATA.library.adds || []).filter(function(id){
      return inListOf(String(id)) && nodeOf(String(id));
    })[0];
    if(addId != null){
      ok("库添加不被 outside 覆盖", nodeOf(String(addId)).outside !== true,
         "#" + addId + " outside=" + !!nodeOf(String(addId)).outside);
    } else {
      skip("库添加不被 outside 覆盖", "库内无已添加且在名单的样本");
    }
    // 列表逻辑同手机端（2026-12-21）：巅峰池里有 ban / 专家禁 或 竞技点的精灵自动进列表
    var peakPets = (DATA.peak && DATA.peak.pets) || {};
    var peakNeed = Object.keys(peakPets).filter(function(id){
      var r = peakPets[id] || {};
      var st = r.states || [];
      return st.indexOf("ban") >= 0 || st.indexOf("ban2") >= 0 || st.indexOf("ban3") >= 0 ||
        st.indexOf("expert") >= 0 || Number(r.cost) > 0;
    });
    var peakMissing = peakNeed.filter(function(id){ return !inListOf(String(id)); });
    ok("巅峰池 ban/竞技点精灵自动入列", peakNeed.length > 50 && peakMissing.length === 0,
       "需 " + peakNeed.length + " 只 / 缺 " + peakMissing.length +
       (peakMissing.length ? "：" + peakMissing.slice(0, 6).join(",") : ""));
    // 运行时补列函数：用两只不在名单的全量库精灵做临时池条目，验证 ban 与竞技点两条路径都能补进来并还原
    var fakePick = [];
    (DATA.library.spirits || []).some(function(s){
      if(fakePick.length >= 2) return true;
      var k = String(s.id);
      if(inListOf(k) || !soulOf(libraryNode(s.id)).trim()) return false;
      fakePick.push(k); return false;
    });
    if(fakePick.length === 2){
      DATA.peak = DATA.peak || {}; DATA.peak.pets = DATA.peak.pets || {};
      DATA.peak.pets[fakePick[0]] = {id: Number(fakePick[0]), name: "", states: ["ban"], cost: null};
      DATA.peak.pets[fakePick[1]] = {id: Number(fakePick[1]), name: "", states: [], cost: 35};
      var autoBack = autoLibFromPeak();
      var autoOk = fakePick.every(function(k){ return autoBack.indexOf(k) >= 0 && inListOf(k); });
      delete DATA.peak.pets[fakePick[0]]; delete DATA.peak.pets[fakePick[1]];
      libraryAdds = libraryAdds.filter(function(x){ return fakePick.indexOf(String(x)) < 0; });
      saveLibraryAdds(); applyLibraryAdds();
      ok("巅峰池自动入列函数可补列", autoOk && fakePick.every(function(k){ return !inListOf(k); }),
         "补=" + autoBack.join(",") + " 清理后仍在=" + fakePick.filter(function(k){ return inListOf(k); }).length);
    } else {
      skip("巅峰池自动入列函数可补列", "库内无两只带魂印的可加样本");
    }
    // 阵容切换（2026-12-10）：ldSave 曾漏定义，点击只改内存选中、高亮与棋盘都不动。
    // 这里点另一套阵容，必须同时满足「选中变了」「.on 跟着变」，否则就是又断了。
    if(ldTeams.length > 1 && document.querySelectorAll("#ldRows .ld-titem").length > 1){
      var target = ldTeams.filter(function(t){ return t.id !== ldSelected; })[0];
      var row = document.querySelector('#ldRows .ld-titem[data-team="' + target.id + '"]');
      if(row) row.dispatchEvent(new MouseEvent("click", {bubbles:true, cancelable:true, view:window}));
      var onRow = document.querySelector("#ldRows .ld-titem.on");
      ok("阵容点击可切换",
         ldSelected === target.id && !!onRow && onRow.getAttribute("data-team") === target.id,
         "选中=" + ldSelected + " / 高亮=" + (onRow ? onRow.getAttribute("data-team") : "无"));
      var back = document.querySelector('#ldRows .ld-titem[data-team="' + ldTeams[0].id + '"]');
      if(back) back.dispatchEvent(new MouseEvent("click", {bubbles:true, cancelable:true, view:window}));
    } else {
      skip("阵容点击可切换", "当前只有一套阵容，无第二套可切换");
    }
    select("4586", false);
    step(function(){
      var hero = document.querySelector(".povl h2");
      var prop = document.querySelectorAll('.skilltable td.st img[src*="prop"]').length;
      ok("图鉴详情", hero && /空元行者/.test(hero.textContent), hero ? hero.textContent : "no-hero");
      ok("属性技能专属图标", prop > 0, "prop 图标 "+prop+" 个");

      // 定位与备注（2026-11-18）：定位分类与特色定位合并成「定位」，
      // 实战备注与核心机制合并成「备注」，两者都要在图鉴可见。
      select("2987", false);
      var dtags = document.querySelectorAll(".hero .dtag");
      var ownTags = document.querySelectorAll(".hero .dtag.own");
      ok("图鉴显示定位", dtags.length >= 2 && ownTags.length >= 1,
         dtags.length + " 个（自定义 " + ownTags.length + "）");
      // 备注按「存过就以 note 为准，否则退回 mechanics」显示（2026-12-11），
      // 所以这里挑一只**真有备注文本**的精灵来断言，别写死某只（它的 note 可能被清空过）。
      var notePick = "", noteBest = "";
      (DATA.nodes || []).forEach(function(n){
        if(!inListOf(n.k)) return;
        var t = displayNoteOf(n);
        if(t.length > noteBest.length){ noteBest = t; notePick = String(n.k); }
      });
      select(notePick || "2987", false);
      var dnote = document.querySelector("#hero .dnote");
      ok("图鉴显示备注", !!dnote && dnote.textContent.trim().split("\n").length >= 2,
         notePick + "：" + (dnote ? dnote.textContent.trim().split("\n").length + " 行" : "无备注"));
      // 备注开关开着时，没有备注的精灵也要留一块空行（2026-12-11 用户口径）
      var blankId = "";
      (DATA.nodes || []).some(function(n){
        if(!inListOf(n.k)) return false;
        if(displayNoteOf(n)) return false;
        blankId = String(n.k); return true;
      });
      if(blankId){
        select(blankId, false);
        var dblank = document.querySelector("#hero .dnote");
        ok("空备注保留一行", !!dblank && dblank.textContent.trim() === "" &&
           dblank.getBoundingClientRect().height > 30,
           dblank ? Math.round(dblank.getBoundingClientRect().height) + "px" : "整块缺失");
      } else {
        skip("空备注保留一行", "库内无空备注样本");
      }

      // 相似定位 / 被克制（2026-12-06）：两块空态都要是「＋」空框（与所属体系同款），
      // 点＋打开各自的库面板，右键卡片移出本组。
      // 2026-12-08：库里已有用户录入的相似定位／被克制组，不能再写死 4186（它有被克制行）；
      // 动态挑一只两块都为空、且在左侧列表里的精灵，空态断言才对数据成立。
      var emptyId = null;
      (DATA.nodes || []).some(function(n){
        if(!inListOf(n.k)) return false;
        if(pickActiveIds("role", n.k).length || pickActiveIds("counter", n.k).length) return false;
        emptyId = String(n.k); return true;
      });
      select(emptyId || "4186", false);
      var rPlus = document.querySelector("#roles .addempty");
      var cPlus = document.querySelector("#counters .addempty");
      ok("相似定位空态是＋", !!rPlus && /＋/.test(rPlus.textContent), rPlus ? rPlus.textContent : "无");
      cPlus = document.querySelector("#counters .addempty");
      if(cPlus) cPlus.click();
      var libTitle = (document.getElementById("libTitle") || {}).textContent || "";
      ok("对策卡块空态是＋且可打开库面板",
         !!cPlus && /＋/.test(cPlus.textContent) &&
         document.getElementById("libModal").classList.contains("on") && /对策卡/.test(libTitle), libTitle);
      closeLibrary();
      // 编辑同定位／被克制时默认「只看左侧列表」（2026-12-06 用户要求）：
      // 开关默认勾上，且列出来的每一行都在左侧列表里（或已在本组里，方便直接删）；
      // 「从精灵库添加」仍是默认不勾。
      var onlyBox = document.getElementById("libOnly");
      var rowsAllInList = function(kind){
        var members = pickActiveIds(kind, state.sel).map(String);
        return [].every.call(document.querySelectorAll("#libResults .lrow"), function(r){
          var id = String(r.getAttribute("data-id"));
          return inListOf(id) || members.indexOf(id) >= 0;
        });
      };
      openRoleLibrary();
      ok("编辑同定位默认只看左侧列表",
         libOnly === true && onlyBox.checked && rowsAllInList("role"),
         "勾选=" + onlyBox.checked + " / 行数=" + document.querySelectorAll("#libResults .lrow").length);
      closeLibrary();
      openCounterLibrary();
      ok("编辑被克制默认只看左侧列表",
         libOnly === true && onlyBox.checked && rowsAllInList("counter"),
         "勾选=" + onlyBox.checked + " / 行数=" + document.querySelectorAll("#libResults .lrow").length);
      closeLibrary();
      libContext = "list"; openLibrary();
      ok("从精灵库添加默认不勾", libOnly === false && !onlyBox.checked,
         "勾选=" + onlyBox.checked);
      closeLibrary();
      // 属性筛选按官方属性序号排（2026-12-08 用户口径：草1 水2 火3 … 虚空226）
      // 「全部」是清空属性的开关（参考手机端），不参与序号排序，统计时排除。
      renderFilterPanel();
      var attrNames = [].map.call(document.querySelectorAll('#filterPanel .fgroup:first-child .fopt:not([data-v="__all__"])'),
        function(el){ return el.textContent.trim(); });
      var attrRanks = attrNames.map(attrRank);
      ok("属性按序号排列",
         attrNames.length > 10 && attrNames[0] === "草" &&
         attrRanks.every(function(r, i){ return i === 0 || attrRanks[i - 1] <= r; }),
         attrNames.slice(0, 5).join(" ") + " … " + attrNames[attrNames.length - 1] +
         " / 序号 " + attrRanks.slice(0, 5).join(","));
      // 属性网格（2026-12-21）：等宽 grid，「全部」与其它属性同款方块（2×2 小图标：地面 水 / 飞行 火）
      var allBtn = document.querySelector('#filterPanel .fopt[data-v="__all__"]');
      var allImgs = allBtn ? allBtn.querySelectorAll(".allfic img") : [];
      ok("全部按钮同款方块并排齐属性网格", !!allBtn && allBtn.classList.contains("hasic") &&
         allImgs.length === 4 && getComputedStyle(allBtn.parentNode).display === "grid",
         allBtn ? ("图标=" + allImgs.length + " / 网格=" + getComputedStyle(allBtn.parentNode).display) : "missing");
      // 有卡片时空白处也要有「＋」格（2026-12-06），且备注默认不占位
      var rg = (DATA.roles || [])[0] || {};
      var owner = String((rg.members || [])[0] || "");
      var hasRoleGroup = !!(DATA.roles || []).length;
      if(hasRoleGroup){
        if(owner) select(owner, false);
        // 自己不出现在自己的相似定位里（内置分组的分组成员表本来就含自己，
        // 以前原样渲染会出现「自己和自己相似」，2026-12-08 用户截图）
        ok("相似定位不含自己",
           pickActiveIds("role", owner).indexOf(owner) < 0 &&
           !document.querySelector('#roles .rolecard[data-id="' + owner + '"]') &&
           addToPick("role", owner) === false,
           "成员 " + pickActiveIds("role", owner).join(",") + " / 加自己=" + addToPick("role", owner));
        var rTile = document.querySelector("#roles .addtile");
        var rNote = document.querySelector("#roles .rc-note");
        ok("有卡片时空白处有＋格", !!rTile && /＋/.test(rTile.textContent), rTile ? "有" : "无");
        ok("卡片备注默认不显示",
           !!rNote && getComputedStyle(rNote).display === "none",
           rNote ? getComputedStyle(rNote).display : "无备注框");
        // 右键只弹菜单，不直接删；点菜单项才移出
        var rBefore = document.querySelectorAll("#roles .rolecard").length;
        var rCard = document.querySelector("#roles .rolecard");
        if(rCard) rCard.dispatchEvent(new MouseEvent("contextmenu",
          {bubbles: true, cancelable: true, clientX: 8, clientY: 8}));
        var pMenu = document.getElementById("pickMenu");
        var rKept = document.querySelectorAll("#roles .rolecard").length;
        ok("右键只弹菜单不删除", !!pMenu && !pMenu.hidden && rKept === rBefore,
           "菜单" + (pMenu && !pMenu.hidden ? "显示" : "隐藏") + " / 卡 " + rKept);
        var rmBtn = pMenu ? pMenu.querySelector("button[data-act=remove]") : null;
        if(rmBtn) rmBtn.click();
        var rAfter = document.querySelectorAll("#roles .rolecard").length;
        if(rCard) addToPick("role", rCard.getAttribute("data-id"));
        renderAll();
        ok("菜单移出生效", rBefore > 0 && rAfter === rBefore - 1, rBefore + "→" + rAfter);
        // 右键菜单还要有「编辑备注」：点了直接把备注框打开并聚焦（2026-12-08 用户要求）
        var pmCard = document.querySelector("#roles .rolecard");
        var pmActs = [];
        var pmNote = null, pmFocused = false;
        if(pmCard){
          pmCard.dispatchEvent(new MouseEvent("contextmenu",
            {bubbles: true, cancelable: true, clientX: 10, clientY: 10}));
          var pm = document.getElementById("pickMenu");
          pmActs = [].map.call(pm.querySelectorAll("button[data-act]"), function(b){
            return b.getAttribute("data-act") + ":" + b.textContent.trim(); });
          var pmBtn = pm.querySelector('button[data-act="note"]');
          pmNote = pmCard.querySelector(".rc-note");
          if(pmBtn) pmBtn.click();
          pmFocused = document.activeElement === pmNote;
        }
        ok("右键可编辑备注",
           pmActs.join("|") === "note:编辑备注|remove:移出本组" && !!pmNote &&
           getComputedStyle(pmNote).display === "block" && pmFocused,
           (pmActs.join("|") || "无菜单") + " / 备注框=" +
           (pmNote ? getComputedStyle(pmNote).display : "-") + " / 聚焦=" + pmFocused);
        if(pmNote) pmNote.blur();
      } else {
        skip("相似定位不含自己", "库内无相似定位分组");
        skip("有卡片时空白处有＋格", "库内无相似定位分组");
        skip("卡片备注默认不显示", "库内无相似定位分组");
        skip("右键只弹菜单不删除", "库内无相似定位分组");
        skip("菜单移出生效", "库内无相似定位分组");
        skip("右键可编辑备注", "库内无相似定位分组");
      }
      // 相似定位双向（2026-12-06）：A 把 B 加进相似定位，B 页面也要出现 A；
      // B 删掉 A 后两边同时消失（关系只存单向，显示与删除都对称处理）
      var dA = "4186", dB = "3550";
      select(dA, false); addToPick("role", dB); renderAll();
      var dualA = pickActiveIds("role", dA).indexOf(dB) >= 0;
      select(dB, false); renderAll();
      var dualB = pickActiveIds("role", dB).indexOf(dA) >= 0 &&
        document.querySelectorAll("#roles .rolecard").length >= 1;
      ok("相似定位双向显示", dualA && dualB, "A含B=" + dualA + " / B含A=" + dualB);
      removeFromPick("role", dA);
      select(dA, false); renderAll();
      ok("双向删除同步",
         pickActiveIds("role", dA).indexOf(dB) < 0 && pickActiveIds("role", dB).indexOf(dA) < 0, "");
      // 单行布局 + 去掉「编辑」按钮 + 数量不设上限（2026-12-22 取消 pick_max=6）：
      //   标题右侧只留文字，加成员只走行尾「＋」；卡片永不换行，超过 6 只列数跟着涨、行尾仍有「＋」。
      var roleSnap = JSON.stringify(roleAdds[dA] || null);
      roleAdds[dA] = []; saveRoleAdds();
      select(dA, false);
      ["3550", "4500", "4444", "2987", "4861", "4147"].forEach(function(id){ addToPick("role", id); });
      renderAll();
      var rowBox = document.querySelector("#roles .rolecards");
      var rowKids = rowBox ? [].slice.call(rowBox.children) : [];
      var tops = rowKids.map(function(el){ return Math.round(el.getBoundingClientRect().top); });
      var oneRow = tops.length > 1 && tops.every(function(t){ return Math.abs(t - tops[0]) < 1; });
      var picked = pickActiveIds("role", dA).length;
      ok("相似定位单行且六只仍有＋",
         !!rowBox && oneRow && picked === 6 && rowKids.length === 7 &&
         !!rowBox.querySelector(".addtile") && !document.querySelector("#roles .roleadd"),
         "卡 " + (rowKids.length - 1) + " + ＋ / 计数 " + picked + " / 单行=" + oneRow +
         " / ＋=" + (rowBox && !!rowBox.querySelector(".addtile")) +
         " / 编辑按钮=" + !!document.querySelector("#roles .roleadd"));
      // 5 只时行尾仍要有「＋」，整行按基准 6 格等分
      removeFromPick("role", "4147"); renderAll();
      var fiveBox = document.querySelector("#roles .rolecards");
      var fiveKids = fiveBox ? [].slice.call(fiveBox.children) : [];
      var fiveW = fiveKids.map(function(el){ return Math.round(el.getBoundingClientRect().width); });
      var fiveRight = fiveKids.length ? Math.round(fiveKids[fiveKids.length - 1].getBoundingClientRect().right) : 0;
      var fiveRowRight = fiveBox ? Math.round(fiveBox.getBoundingClientRect().right) : -1;
      var equalSix = fiveW.length === 6 && fiveW.every(function(w){ return Math.abs(w - fiveW[0]) < 2; });
      ok("五只时＋仍在且整行六等分",
         !!fiveBox && !!fiveBox.querySelector(".addtile") &&
         pickActiveIds("role", dA).length === 5 && equalSix && Math.abs(fiveRowRight - fiveRight) < 2,
         "计数 " + pickActiveIds("role", dA).length + " / 列宽 " + fiveW.join(",") +
         " / 行尾差 " + (fiveRowRight - fiveRight));
      addToPick("role", "4147"); renderAll();
      // 取消上限：7 只也能加、仍单行且每格等宽，＋ 留在行尾
      var overAdd = addToPick("role", "4800"); renderAll();
      var sevenBox = document.querySelector("#roles .rolecards");
      var sevenKids = sevenBox ? [].slice.call(sevenBox.children) : [];
      var sevenW = sevenKids.map(function(el){ return Math.round(el.getBoundingClientRect().width); });
      var sevenTops = sevenKids.map(function(el){ return Math.round(el.getBoundingClientRect().top); });
      ok("相似定位超过六只仍可添加",
         overAdd === true && pickActiveIds("role", dA).length === 7 && sevenKids.length === 8 &&
         sevenTops.every(function(t){ return Math.abs(t - sevenTops[0]) < 1; }) &&
         sevenW.every(function(w){ return Math.abs(w - sevenW[0]) < 2; }) &&
         sevenKids[sevenKids.length - 1].classList.contains("addtile"),
         "addToPick=" + overAdd + " / 计数 " + pickActiveIds("role", dA).length +
         " / 子项 " + sevenKids.length + " / 列宽 " + sevenW.join(","));
      // 移出一只，「＋」回到行尾且仍在同一行
      removeFromPick("role", "2987");
      renderAll();
      var rowBox2 = document.querySelector("#roles .rolecards");
      var kids2 = rowBox2 ? [].slice.call(rowBox2.children) : [];
      var tops2 = kids2.map(function(el){ return Math.round(el.getBoundingClientRect().top); });
      ok("移出后＋回到行尾",
         !!rowBox2 && !!rowBox2.querySelector(".addtile") && kids2.length === 7 &&
         tops2.every(function(t){ return Math.abs(t - tops2[0]) < 1; }) &&
         kids2[kids2.length - 1].classList.contains("addtile"),
         "卡片数 " + (kids2.length - 1) + " / 末位＝＋ " +
         (kids2.length ? kids2[kids2.length - 1].classList.contains("addtile") : "-"));
      // 头像框必须是正方形且图片铺满（否则官方 200×200 头像会在左右留黑边），
      // 属性徽标叠在头像里（省一行高度），2026-12-08 用户口径。
      var avCard = [].filter.call(document.querySelectorAll("#roles .rolecard"), function(c){
        return c.querySelector(".rc-av img"); })[0];
      var avBox = avCard ? avCard.querySelector(".rc-av") : null;
      var avImg = avBox ? avBox.querySelector("img") : null;
      var avR = avBox ? avBox.getBoundingClientRect() : null, imR = avImg ? avImg.getBoundingClientRect() : null;
      ok("头像方框无黑边",
         !!avR && !!imR && Math.abs(avR.width - avR.height) < 1.5 &&
         Math.abs(imR.width - avR.width) < 2 && Math.abs(imR.height - avR.height) < 2,
         avR ? "框 " + Math.round(avR.width) + "×" + Math.round(avR.height) +
               " / 图 " + Math.round(imR.width) + "×" + Math.round(imR.height) : "无头像卡");
      // 属性只留图标、贴名字行最右（2026-12-08 用户口径：头像上的胶囊不好看）
      var atCard = document.querySelector("#roles .rolecard");
      var atIcon = atCard ? atCard.querySelector(".rc-line .rc-at img") : null;
      var atLine = atCard ? atCard.querySelector(".rc-line") : null;
      var lR = atLine ? atLine.getBoundingClientRect() : null;
      var iR = atIcon ? atIcon.getBoundingClientRect() : null;
      ok("属性只留图标在名字行右端",
         !!atIcon && !(atCard && atCard.querySelector(".rc-av .attrchip")) &&
         !!lR && !!iR && Math.abs(lR.right - iR.right) < 3 &&
         Math.abs((iR.top + iR.height / 2) - (lR.top + lR.height / 2)) < 4,
         atIcon ? "图标 " + Math.round(iR.width) + "px / 右差 " + Math.round(lR.right - iR.right) +
                  " / 头像上还有徽标=" + !!(atCard && atCard.querySelector(".rc-av .attrchip"))
                : "无属性图标");
      // 还原现场
      if(roleSnap === "null") delete roleAdds[dA]; else roleAdds[dA] = JSON.parse(roleSnap);
      saveRoleAdds(); renderAll();
      select("2987", false);     // 复原选中：下面「技能表倒序」断言看的是页面当前这只

      // 技能表倒序（2026-11-18）：重点仍前置，其余同档按源顺序倒序，末行应是源数据的第一条（最低学习等级）
      var ordNode = effective("2987") || nodeOf("2987") || {};
      var ordSrc = skillsOf(ordNode), ordRows = orderedSkills(ordNode);
      var lastCell = document.querySelector("#hero .skilltable.main tbody tr:last-child td.nm");
      ok("技能表倒序", ordRows.length > 2 && ordRows[ordRows.length - 1].n === ordSrc[0].n &&
         !!lastCell && lastCell.textContent.indexOf(ordSrc[0].n) === 0,
         "末行 " + (lastCell ? lastCell.textContent.trim().slice(0, 12) : "-") +
         " / 源首 " + ordSrc[0].n);

      // 技能效果编号（2026-12-12）：效果一条一行，右侧靠官方 effect id，不显示来源
      // 第五技能单独成块，主表只放其余技能（main），这里按主表首行核对效果编号
      var eidCell = document.querySelector("#hero .skilltable.main td.e .eid");
      var eidMap = DATA.skill_effects || {};
      var eidExpect = null;
      ordRows.filter(function(r){ return !+r.f; }).some(function(r){
        var v = eidMap[String(r.id)];
        if(v && v.length){ eidExpect = v; return true; }
        return false;
      });
      var firstId = null;
      if(eidExpect && eidExpect.length){
        var f = eidExpect[0];
        firstId = Array.isArray(f) ? f[1] : ((f && typeof f === "object") ? f.id : f);
      }
      ok("技能效果编号显示", !!eidCell && /#\d+/.test(eidCell.textContent) &&
         (firstId == null || eidCell.textContent.indexOf("#" + firstId) >= 0),
         (eidCell ? eidCell.textContent.trim().slice(0, 24) : "无编号") +
         " / 期望 " + (firstId != null ? "#" + firstId : "-"));
      var elines = [].slice.call(document.querySelectorAll(".skilltable td.e .eline"));
      ok("技能效果一条一行", elines.length > 0 && elines.every(function(x){
        return x.querySelector(".etxt") && x.querySelector(".eid");
      }), elines.length + " 行");
      ok("技能效果编号不显示来源", !/SeerAPI|api\.seerapi/i.test((eidCell && eidCell.title) || "") &&
         !/SeerAPI|api\.seerapi/i.test((eidCell && eidCell.textContent) || ""),
         eidCell ? eidCell.textContent.trim() : "-");

      // 双第五精灵（2026-11-18）：第五即使带特训/神谕标记也不算重点，
      // 否则会出现两条「重点第五」。#3488 有 3 条第五、其中两条带 sp。
      select("3488", false);
      var fifKey = [].map.call(document.querySelectorAll(".skilltable tbody tr.key td.nm"),
        function(x){ return x.textContent.trim(); }).filter(function(t){ return /第五/.test(t); });
      ok("双第五只标一条重点", fifKey.length <= 1,
         fifKey.length + " 条" + (fifKey.length ? "：" + fifKey.join(" / ") : ""));
      // 重点只认编辑设置（key_skills）：神谕/特训/第五都不再自动算重点。
      // 第五技能只显示当前切到的那一版，key_skills 里若勾了另一版第五不算在可见行里，按可见技能求交集。
      function visibleKeyExpect(set){
        var shown = [].map.call(document.querySelectorAll("#hero .skilltable tbody tr td.nm"),
          function(td){ return String((td.firstChild && td.firstChild.textContent) || "").trim(); });
        return set.filter(function(nm){ return shown.indexOf(String(nm)) >= 0; }).length;
      }
      var keyCount3488 = document.querySelectorAll(".skilltable tbody tr.key").length;
      var set3488 = keySkillsOf(effective("3488") || nodeOf("3488") || {});
      ok("重点只认编辑设置", keyCount3488 === visibleKeyExpect(set3488),
         keyCount3488 + " 条 / 可见 " + visibleKeyExpect(set3488) + "（设置 " + set3488.length + "）");
      select("4186", false);
      var keyCount4186 = document.querySelectorAll(".skilltable tbody tr.key").length;
      var set4186 = keySkillsOf(effective("4186") || nodeOf("4186") || {});
      ok("神谕特训不自动算重点", keyCount4186 === visibleKeyExpect(set4186),
         keyCount4186 + " 条 / 可见 " + visibleKeyExpect(set4186) + "（设置 " + set4186.length + "）");
      select("2987", false);   // 恢复后续断言依赖的选中精灵

      // 顶部工具栏（2026-11-18）：管理体系改名、精选拉取换成备注开关（开＝蓝、关＝常规按钮）
      var nbtn = document.getElementById("btnNote");
      ok("顶部按钮已改名", document.getElementById("btnSys").textContent.trim() === "管理体系" &&
         !document.getElementById("btnPullPick"), "");
      ok("备注开关默认开", !!nbtn && nbtn.classList.contains("primary") &&
         nbtn.getAttribute("aria-pressed") === "true", nbtn ? nbtn.className : "missing");
      if(nbtn){
        nbtn.click();
        var noteOff = !document.querySelector("#hero .dnote") && !nbtn.classList.contains("primary");
        nbtn.click();
        ok("备注开关可关可开", noteOff && !!document.querySelector("#hero .dnote") &&
           nbtn.classList.contains("primary"), "关后无备注=" + noteOff);
      } else {
        skip("备注开关可关可开", "顶部备注开关按钮缺失");
      }

      openEditor();
      var elabels = [].map.call(document.querySelectorAll("#fields .fl"), function(x){ return x.textContent.trim(); });
      var staleLabel = elabels.filter(function(t){ return /定位分类|特色定位|实战备注|核心机制/.test(t); });
      ok("编辑字段已合并", elabels.indexOf("定位") >= 0 && elabels.indexOf("备注") >= 0 && !staleLabel.length,
         elabels.join(" / "));
      ok("定位有特色入口", !!document.querySelector("#fields .addown"), "");
      // 定位数量限制全部取消（2026-12-22）：定位分类/特色/合计、相似定位/对策卡成员都不再设上限
      var roleBox = document.querySelector('#fields .chipeditor[data-key="roles"]');
      var roleSpec = FIELDS.find(function(f){ return f.key === "roles"; }) || {};
      var limDoc = SCHEMA.limits || {};
      ok("定位数量不设上限", !!roleBox && roleRoomError(roleBox) === "" &&
         roleSpec.max == null && roleSpec.custom_max == null &&
         limDoc.role_max == null && limDoc.role_custom_max == null && limDoc.pick_max == null,
         "room=" + (roleRoomError(roleBox) || "空") + " / max=" + roleSpec.max + " / custom_max=" + roleSpec.custom_max +
         " / pick_max=" + limDoc.pick_max);
      // 重点技能的候选菜单也要跟随倒序（此前仍用源顺序）
      // 2026-12-01：重点技能改成内联勾选清单（全量平铺），不再有「＋号菜单」
      var ksRows = document.querySelectorAll('#fields .skpick[data-key="key_skills"] .skrow');
      var ksOpts = [].map.call(ksRows, function(r){ return r.getAttribute("data-name"); });
      ok("重点技能候选也倒序", ksOpts.length > 2 && ksOpts[ksOpts.length - 1] === ordSrc[0].n,
         (ksOpts.length ? ksOpts[0] + " … " + ksOpts[ksOpts.length - 1] : "无选项"));
      ok("重点技能全量平铺", ksOpts.length === ordSrc.length &&
         !!document.querySelector("#fields .skpick .skpick-count") &&
         !document.querySelector("#fields .skpick-q"),
         ksOpts.length + " / " + ordSrc.length + " 条（无搜索框）");
      closeEditor();

      openFilterPanel();
      var roleGroup = [].filter.call(document.querySelectorAll("#fBody .fgroup"), function(g){
        return /定位/.test(g.querySelector("h5").textContent); })[0];
      var roleOpts = roleGroup ? [].map.call(roleGroup.querySelectorAll(".fopt"), function(b){ return b.dataset.v; }) : [];
      var classKeys = Object.keys(TERMS.classes || {});
      // 筛选面板只列「数据里真的有用到」的定位值（0 只的分类没必要出现，比如刚加的「肉盾」），
      // 所以按数据里实际出现的分类来断言，别要求词表全量。
      var usedClasses = {};
      (DATA.nodes || []).forEach(function(n){
        roleTagsOf(effNode(n)).forEach(function(v){ usedClasses[v] = 1; });
      });
      var missing = Object.keys(usedClasses).filter(function(k){ return roleOpts.indexOf(k) < 0; });
      ok("筛选有定位组", !!roleGroup && !missing.length,
         roleOpts.length + " 个选项" + (missing.length ? "，缺 " + missing.join("/") : ""));
      closeFilterPanel();

      // 魂印全文直接展开、不封顶（2026-12-20，与手机端同口径）：无内滚动、无展开/收起按钮。
      var byLen = (DATA.nodes || []).slice().sort(function(a, b){
        return String(b.soul || "").length - String(a.soul || "").length; });
      select(String(byLen[0].id), false);
      var sbox = document.querySelector(".hero .soul");
      var scs = sbox ? getComputedStyle(sbox) : null;
      ok("魂印全文直接展开", !!sbox && scs.maxHeight === "none" && scs.overflowY === "visible" &&
         sbox.scrollHeight <= sbox.clientHeight + 2,
         sbox ? ("max=" + scs.maxHeight + " overflowY=" + scs.overflowY + " 可视=" + sbox.clientHeight + " 全文=" + sbox.scrollHeight) : "no .soul");
      ok("魂印无展开按钮", !document.getElementById("soulToggle"),
         document.getElementById("soulToggle") ? "仍存在" : "无");
      // 魂印逐条前带 boss 有效性符号（◆ 有效 / ◇ 无效），不再显示括注原文与胶囊
      var bossMarks = sbox ? sbox.querySelectorAll(".soulseg .sboss") : [];
      var bossLabels = [].map.call(bossMarks, function(el){ return el.getAttribute("aria-label"); });
      ok("魂印逐条带 boss 符号", bossMarks.length > 0 &&
         bossLabels.every(function(x){ return x === "boss有效" || x === "boss无效"; }),
         bossMarks.length + " 段：" + bossLabels.slice(0, 4).join("/"));
      ok("魂印正文不再漏 boss 括注", !!sbox && !/[(（]\s*boss/i.test(sbox.textContent), sbox ? sbox.textContent.slice(0, 20) : "no .soul");

      // 属性口径开关（2026-11-17）：宽松＝含该属性的双属性也收；严格＝只要纯属性
      var pureAttr = attrParts(DATA.nodes[0].attr)[0];
      var oneWant = new Set([pureAttr]);
      var dualAttr = (DATA.nodes || []).map(function(n){ return n.attr; }).find(function(a){
        var ps = attrParts(a); return ps.length === 2 && ps.indexOf(pureAttr) >= 0;
      });
      attrStrict = false;
      var lenPure = attrFilterHit(pureAttr, oneWant);
      var lenDual = dualAttr ? attrFilterHit(dualAttr, oneWant) : false;
      attrStrict = true;
      var strPure = attrFilterHit(pureAttr, oneWant);
      var strDual = dualAttr ? attrFilterHit(dualAttr, oneWant) : true;
      if(dualAttr){
        ok("属性口径-宽松", lenPure && lenDual, "纯=" + lenPure + " 双=" + lenDual);
        ok("属性口径-严格", strPure && !strDual, "纯=" + strPure + " 双=" + strDual);
      } else {
        skip("属性口径-宽松", "无双属性样本，双属性口径未测");
        skip("属性口径-严格", "无双属性样本，双属性口径未测");
      }

      openFilterPanel();
      var swRow = document.querySelector('#fBody [data-sw="attrStrict"]');
      var swBtn = swRow && swRow.querySelector(".attrsw");
      ok("属性开关渲染", !!swBtn && swBtn.getAttribute("aria-checked") === "true",
         swBtn ? "aria-checked=" + swBtn.getAttribute("aria-checked") : "missing");
      if(swBtn) swBtn.click();
      ok("属性开关可关闭", attrStrict === false, "attrStrict=" + attrStrict);
      FILTER.attr.add(pureAttr); applyFilter();
      ok("宽松模式无口径 chip", !document.querySelector('#fChips .fchip[data-g="attrStrict"]'), "");
      attrStrict = true; applyFilter();
      ok("严格模式带口径 chip", !!document.querySelector('#fChips .fchip[data-g="attrStrict"]'),
         document.querySelector("#fChips").textContent.trim());
      // 双属性显示开关（2026-12-20，与手机端同源）：放在「包含该属性」旁边；只选 1 个属性时，
      // 可搭配成双属性的伙伴直接显示组合图标（默认开），关掉恢复元素图标。
      var attrBtns = [].slice.call(document.querySelectorAll('#fBody .fopt[data-g="attr"]:not([data-v="__all__"])'));
      var comboAttr = (attrBtns.map(function(b){ return b.dataset.v; }).find(function(v){ return dualPartnersOf(v).size > 0; })) || pureAttr;
      FILTER.attr.clear(); FILTER.attr.add(comboAttr); renderFilterPanel();
      var comboSw = document.querySelector('#fBody [data-sw="attrCombo"]');
      ok("双属性显示开关在包含属性旁", !!comboSw && attrComboIcon === true &&
         !!comboSw.parentNode.querySelector('[data-sw="attrStrict"]') &&
         comboSw.querySelector(".attrsw").getAttribute("aria-checked") === "true",
         comboSw ? comboSw.textContent.trim() : "missing");
      var mateBtn = document.querySelector('#fBody .fopt[data-g="attr"].mate');
      var comboKey = mateBtn ? attrComboKey([comboAttr, mateBtn.dataset.v]) : "";
      var comboId = comboKey ? attrTypeId(comboKey) : 0;
      var mateSrc = (mateBtn && mateBtn.querySelector(".fic")) ? mateBtn.querySelector(".fic").getAttribute("src") : "";
      ok("双属性伙伴显示组合图标", !!mateBtn && !!comboId && mateSrc.indexOf("/" + comboId + ".png") >= 0,
         comboAttr + "→" + (mateBtn ? mateBtn.dataset.v : "无伙伴") + " key=" + comboKey + " id=" + comboId + " src=" + mateSrc);
      if(comboSw) comboSw.click();
      var mateBtn2 = document.querySelector('#fBody .fopt[data-g="attr"].mate');
      var mateId = mateBtn2 ? attrTypeId(mateBtn2.dataset.v) : 0;
      var mateSrc2 = (mateBtn2 && mateBtn2.querySelector(".fic")) ? mateBtn2.querySelector(".fic").getAttribute("src") : "";
      ok("关闭双属性显示恢复元素图标", attrComboIcon === false && !!mateBtn2 && mateId > 0 &&
         mateSrc2.indexOf("/" + mateId + ".png") >= 0,
         (mateBtn2 ? mateBtn2.dataset.v : "无伙伴") + " id=" + mateId + " src=" + mateSrc2);
      setAttrComboIcon(true);
      FILTER.attr.clear(); attrStrict = false; applyFilter(); closeFilterPanel();

      openSystemManager("edit", "涂蝶体系");
      step(function(){
        var cn = document.querySelectorAll("#sysNodes .cnode");
        ok("编辑器成员", cn.length===4, cn.length+" 张卡");
        var zNode = cn[0] ? getComputedStyle(cn[0]).zIndex : "-";
        ok("精灵卡层级", zNode==="5", "z="+zNode);

        // 画布「专属名词」候选必须和图鉴名词块同口径（2026-12-05 用户反馈）：
        // 涂蝶的红幕／黄幕／蓝幕／虚之彩只写在第五技能效果里，旧口径只扫魂印正文，
        // 右键精灵→「专属名词」一条都列不出来，等于只能在图鉴里看、不能在体系里放卡。
        var pickNames = termsOfSpirit("4861");
        ok("名词候选与图鉴同口径",
           ["幕","白幕","红幕","黄幕","蓝幕","黑幕","虚之彩"].every(function(t){
             return pickNames.indexOf(t) >= 0; }), pickNames.join(","));
        openTermPicker("4861");
        var listed = [].map.call(document.querySelectorAll("#termPickList .tp-item"),
          function(b){ return b.dataset.term; });
        var n0 = (graph.terms||[]).length, hadCard = (graph.terms||[]).some(function(r){
          return String(r.t) === "虚之彩"; });
        addTermCard("虚之彩");
        var hasCard = (graph.terms||[]).some(function(r){ return String(r.t) === "虚之彩"; });
        var shown = !!document.querySelector('#sysTerms .cterm[data-t="虚之彩"]');
        removeTermCard("虚之彩");
        var restored = (graph.terms||[]).length === n0 && !hadCard;
        closeTermPicker();
        ok("涂蝶名词可在体系加卡",
           listed.indexOf("虚之彩") >= 0 && hasCard && shown && restored,
           "列表 "+listed.length + " 条 / 加卡 " + (hasCard?"成":"败") + " / 渲染 " +
           (shown?"成":"败") + " / 复原 " + (restored?"成":"败"));

        var pet = document.querySelector("#sysNodes .cnode");
        openSkillPicker(pet.getAttribute("data-id"));
        step(function(){
          var rows = document.querySelectorAll("#skillList .spick");
          if(rows[0]) rows[0].click();
          step(function(){
            var sk = document.querySelector("#sysSkills .skcard");
            var w = sk ? Math.round(sk.offsetWidth) : 0, h = sk ? Math.round(sk.offsetHeight) : 0;
            ok("技能卡尺寸", w===GEO.skW && h===GEO.skH, w+"x"+h+" vs "+GEO.skW+"x"+GEO.skH);
            var lines = document.querySelectorAll("#sysLinks line.clink.own");
            // 体系文件可能自带技能卡（如涂蝶体系的「蓝染」），第一条黄线未必是刚加的那条。
            // 只按新技能卡的归属精灵找线，且端点方向允许正反两种，避免依赖 nodes/skills 顺序。
            var s = graph.skills[graph.skills.length-1];
            var p = s && graph.nodes.find(function(n){ return String(n.id)===String(s.pet); });
            var w = s ? (s.w||GEO.skW) : 0, h = s ? (s.h||GEO.skH) : 0;
            var ep = p ? [p.x+GEO.editCx, p.y+GEO.editCy] : [];
            var es = s ? [(Number(s.x)||0)+w/2, (Number(s.y)||0)+h/2] : [];
            var near = function(a,b){ return Math.abs(a[0]-b[0])<0.6 && Math.abs(a[1]-b[1])<0.6; };
            // 端点不再落在卡心，而是按 edgeSegment() 内缩（与图鉴同一份实现）
            var seg = (p && s) ? edgeSegment({x:ep[0],y:ep[1],w:GEO.editW,h:GEO.editH},
                                             {x:es[0],y:es[1],w:w,h:h}) : null;
            var e1 = seg ? [seg.sx, seg.sy] : [], e2 = seg ? [seg.ex, seg.ey] : [];
            var same = !!seg && Array.prototype.some.call(lines, function(L){
              var g=[[Number(L.getAttribute("x1")),Number(L.getAttribute("y1"))],
                     [Number(L.getAttribute("x2")),Number(L.getAttribute("y2"))]];
              return (near(g[0],e1)&&near(g[1],e2)) || (near(g[0],e2)&&near(g[1],e1));
            });
            var got = lines.length ? [lines[0].getAttribute("x1"),lines[0].getAttribute("y1"),
                                      lines[0].getAttribute("x2"),lines[0].getAttribute("y2")].join(",") : "no-line";
            ok("连线端点内缩一致", same, got+" / 期望 "+e1.map(function(v){return Math.round(v);}).join(",")+
               "→"+e2.map(function(v){return Math.round(v);}).join(","));
            // viewBox 与 SVG 尺寸必须 1:1（2026-11-17）：线端屏幕位置 = 自身坐标 × 画布缩放。
            // 一旦 viewBox 与元素尺寸不等，浏览器会整层缩放，线就跟卡片错位。
            var svgEl = document.getElementById("sysLinks");
            var svgR = svgEl.getBoundingClientRect();
            var kScale = svgR.width / Number(svgEl.getAttribute("width"));
            var l1 = document.querySelector("#sysLinks line.clink");
            var l1r = l1.getBoundingClientRect();
            var dx = Math.abs((l1r.left - svgR.left) - Number(l1.getAttribute("x1")) * kScale);
            var dy = Math.abs((l1r.top - svgR.top) - Number(l1.getAttribute("y1")) * kScale);
            ok("连线与画布坐标 1:1", dx < 2 && dy < 2,
               "dx=" + dx.toFixed(1) + " dy=" + dy.toFixed(1) + " scale=" + kScale.toFixed(3));

            // 线型与图鉴一致（2026-11-17）：技能卡线是短虚线，不再画成实线
            var skLine = document.querySelector("#sysLinks line.clink.sk");
            var skDash = skLine ? getComputedStyle(skLine).strokeDasharray : "none";
            ok("技能线在编辑器里是虚线", !!skLine && skDash !== "none", skLine ? skDash : "无 sk 线");

            // 便签也能当连线端点（2026-11-17）：精灵 → 便签，线端须落在便签实测中心
            var p0 = graph.nodes[0];
            graph.notes = graph.notes || [];
            graph.notes.push({id:"nsmoke", x:320, y:60, text:"冒烟便签"});
            drawGraph();
            addEdge(p0.id, "nsmoke");
            var nt = graph.notes[graph.notes.length-1];
            var nc = [(Number(nt.x)||0)+((nt.w||GEO.noteW)/2), (Number(nt.y)||0)+((nt.h||GEO.noteH)/2)];
            var nearN = function(a,b){ return Math.abs(a[0]-b[0])<0.6 && Math.abs(a[1]-b[1])<0.6; };
            var pc = [p0.x+GEO.editCx, p0.y+GEO.editCy];
            var nseg = edgeSegment({x:pc[0],y:pc[1],w:GEO.editW,h:GEO.editH},
                                   {x:nc[0],y:nc[1],w:(nt.w||GEO.noteW),h:(nt.h||GEO.noteH)});
            var nExpected = [[nseg.sx,nseg.sy],[nseg.ex,nseg.ey]];
            var noteHit = Array.prototype.some.call(document.querySelectorAll("#sysLinks line.clink"), function(L){
              var g=[[Number(L.getAttribute("x1")),Number(L.getAttribute("y1"))],
                     [Number(L.getAttribute("x2")),Number(L.getAttribute("y2"))]];
              return Array.prototype.some.call(nExpected, function(pt){
                return nearN(g[0],pt) || nearN(g[1],pt); });
            });
            ok("便签可连线", noteHit && graph.edges.some(function(e){
              return String(e.a)==="nsmoke" || String(e.b)==="nsmoke"; }),
              "便签中心 "+nc.map(Math.round).join(","));
            // 短便签不被最小宽度撑开（旧 min-width:110px 会让「二选一」这种短文本右边空一大截）
            var ntBox = document.querySelector('.cnote[data-id="nsmoke"]');
            var ntW = ntBox ? Math.round(ntBox.offsetWidth) : -1;
            ok("短便签贴合文本", ntW > 0 && ntW < 90, ntW + "px / 文本 4 字");

            var ntLine = document.querySelector("#sysLinks line.clink.nt");
            ok("便签线在编辑器里是点线", !!ntLine &&
               getComputedStyle(ntLine).strokeDasharray !== "none",
               ntLine ? getComputedStyle(ntLine).strokeDasharray : "无 nt 线");

            // 连线颜色（2026-11-17）：右键线→「设置线条颜色」，选中即生效并写入 canvas.edge_colors
            openEdgeColor(0, 40, 40);
            ok("取色面板打开", !document.getElementById("edgeColor").hidden &&
               document.querySelectorAll("#edgeColorGrid button").length === EDGE_PALETTE.length,
               document.querySelectorAll("#edgeColorGrid button").length + " 个色块");
            setEdgeColor("#ef4444");
            var l0 = document.querySelector('#sysLinks line.clink[data-i="0"]');
            var ec0 = l0 ? getComputedStyle(l0).getPropertyValue("--ec").trim() : "";
            ok("连线颜色生效", !!l0 && ec0 === "#ef4444", l0 ? ("--ec=" + ec0) : "no line");

            var payload = sysExportPayload();
            var nl = (payload && payload.canvas && payload.canvas.note_links ? payload.canvas.note_links : [])
              .filter(function(l){ return String(l.a)==="nsmoke" || String(l.b)==="nsmoke"; });
            ok("便签连线落库", nl.length===1, JSON.stringify(nl[0]||null));

            var e0 = graph.edges[0], ekey = edgeKeyOf(e0.a, e0.b);
            var savedColors = (payload && payload.canvas && payload.canvas.edge_colors) || {};
            ok("连线颜色落库", savedColors[ekey] === "#ef4444", JSON.stringify(savedColors));

            openEdgeColor(0, 40, 40); setEdgeColor("");
            var l0b = document.querySelector('#sysLinks line.clink[data-i="0"]');
            var ecb = l0b ? getComputedStyle(l0b).getPropertyValue("--ec").trim() : "?";
            ok("恢复默认线色", !!l0b && ecb === "",
               l0b ? (ecb === "" ? "(无 --ec，跟随主题)" : "--ec=" + ecb) : "no line");

            // 技能卡/备注文本连线的备注要能落库：以前只存两端 key，备注保存后丢失
            var skE = graph.edges.find(function(e){ return isSkillKey(e.a) || isSkillKey(e.b); });
            if(skE) skE.note = "冒烟技能备注";
            var pNotes = (sysExportPayload().canvas || {}).link_notes || {};
            var hitNotes = Object.keys(pNotes).filter(function(k){ return pNotes[k] === "冒烟技能备注"; });
            ok("技能连线备注落库", hitNotes.length === 1, JSON.stringify(pNotes));

            var na = graph.nodes[0].id, nb2 = graph.nodes[1].id;
            var gv = graphView([na, nb2], [{a:na, b:nb2, note:""}],
              {nodes:[], notes:[], edge_colors:(function(){ var m={}; m[edgeKeyOf(na, nb2)] = "#3b82f6"; return m; })()}, "t");
            ok("图鉴回放线色", gv.indexOf("--ec:#3b82f6") >= 0,
               gv.indexOf("--ec") >= 0 ? "命中 --ec" : "无 --ec");
            ok("体系文件导出", payload && payload.$schema==="seer-system/1" && payload.key==="涂蝶体系",
               payload ? (payload.$schema+" "+payload.key) : "null");

            closeSystemManager();
            step(function(){
              // 体系改名（2026-12-06 用户反馈「名称无法简单正常更改」）：
              // 编辑态名称可输入；重名要拦住；改名后 key／连线归属／精灵所属体系一起搬，
              // 库内体系走「旧 key 标记删除 + 新 key 整条新建」，改完还能改回去。
              var base = (DATA.systems || []).filter(function(s){
                return (s.chain_edges || []).length > 0 && (s.core || []).length > 0;
              })[0] || (DATA.systems || [])[0];
              var oldKey = String(base.key), newKey = "冒烟改名体系";
              var other = (DATA.systems || []).filter(function(s){ return String(s.key) !== oldKey; })[0];
              openSystemManager("edit", oldKey);
              var nameBox = document.getElementById("sysName");
              ok("编辑态名称可改", !!nameBox && !nameBox.disabled && nameBox.value === base.name,
                 nameBox ? (nameBox.disabled ? "被禁用" : nameBox.value) : "无输入框");
              if(other){
                nameBox.value = String(other.name || other.key);
                saveSystem();
                var errText = (document.getElementById("sysErr") || {}).textContent || "";
                ok("重名被拦住", /同名/.test(errText) &&
                   !(systemState.delete || []).map(String).includes(oldKey),
                   errText || "（无提示）");
              } else {
                skip("重名被拦住", "库内无第二个体系可作重名样本");
              }
              nameBox.value = newKey;
              saveSystem();
              var has = function(k){
                return (DATA.systems || []).some(function(s){ return String(s.key) === k; });
              };
              var edges = curEdges();
              var edgeOk = edges.every(function(e){ return String(e.system_key) !== oldKey; }) &&
                edges.some(function(e){ return String(e.system_key) === newKey; });
              var nodeSys = systemsOfSpirit((base.core || [])[0]).map(function(s){ return s.name; });
              ok("体系改名生效",
                 has(newKey) && !has(oldKey) && edgeOk && nodeSys.indexOf(newKey) >= 0 &&
                 (systemState.delete || []).map(String).includes(oldKey),
                 "新名在页=" + has(newKey) + " / 旧名在页=" + has(oldKey) +
                 " / 连线已搬=" + edgeOk + " / 精灵所属=" + nodeSys.join(","));
              // 改回去：验证「新建的体系改名」与「库内体系恢复」两条路都通
              openSystemManager("edit", newKey);
              document.getElementById("sysName").value = oldKey;
              saveSystem();
              ok("改名可改回", has(oldKey) && !has(newKey) &&
                 !(systemState.delete || []).map(String).includes(oldKey),
                 "旧名在页=" + has(oldKey) + " / 新名在页=" + has(newKey));
              closeSystemManager();
              // 体系文件兼容层（2026-12-06）：老格式读进来曾出现「备注卡空白、
              // 连线少几条」——canvas 被二次编码成字符串、notes 只有文字、note_links 写成数组对。
              // 这里造一个全中招的文件，断言三样都还在。
              var legacy = {
                key: "冒烟老格式", name: "冒烟老格式", core: [4500, 4444],
                canvas: {
                  nodes: [{id: 4500, x: 400, y: 90}, {id: 4444, x: 40, y: 110}],
                  notes: ["冒烟备注正文"],
                  skills: [{key: "s:4444:38384", pet: 4444, sid: 38384, name: "蔑天行·戾杀", x: 190, y: 270}],
                  skill_links: [["4444", "s:4444:38384"]],
                  note_links: [["n0", "4500"], ["n0", "s:4444:38384"]]
                }
              };
              var legacyItem = normalizeSystemFile(JSON.parse(JSON.stringify(legacy)));
              var repaired = !!takeRepair();
              var strCanvas = normalizeSystemFile({key: "x", name: "x",
                canvas: JSON.stringify({nodes: [{id: 4500, x: 1, y: 2}], notes: [], skills: []})});
              ok("老格式 canvas 字符串可解", !!strCanvas && (strCanvas.canvas.nodes || []).length === 1,
                 strCanvas ? (strCanvas.canvas.nodes || []).length + " 个节点" : "null");
              upsertSystem(legacyItem); saveSystems(); applySystemState(); renderAll();
              openSystemManager("edit", "冒烟老格式");
              var lgEdges = graph.edges.length, lgLines = document.querySelectorAll("#sysLinks line.clink").length;
              var lgNote = (graph.notes || [])[0] || {};
              ok("老格式体系备注与连线都在",
                 repaired && (graph.notes || []).length === 1 &&
                 String(lgNote.text || "").indexOf("冒烟备注正文") >= 0 &&
                 lgEdges === 3 && lgLines === 3,
                 "修复标记=" + repaired + " / 备注 " + (graph.notes || []).length +
                 " 条「" + String(lgNote.text || "") + "」/ 连线 " + lgEdges + " 条，画了 " + lgLines + " 条");
              closeSystemManager();
              // 页面旧副本自愈（2026-12-06）：早先「更新体系」拉进来的体系留在 create 里，
              // 构建后来也带了同名体系——空画布的旧副本不许盖掉构建里的备注卡/连线。
              // 体系内容会变，不写死「鬼婵」：取构建里备注最多的那个体系做样本。
              var healSrc = (DATA.systems || []).filter(function(s){
                return s.canvas && ((s.canvas.notes || []).length > 0); })
                .sort(function(a, b){
                  return ((b.canvas.note_links || []).length) - ((a.canvas.note_links || []).length); })[0];
              var healKey = healSrc ? String(healSrc.key) : "";
              var wantNotes = healSrc ? (healSrc.canvas.notes || []).length : 0;
              var wantLinks = healSrc ? (healSrc.canvas.note_links || []).length : 0;
              var fixBefore = staleCanvasFixed;
              var blank = {nodes: [], notes: [], skills: [], skill_links: [], terms: [], term_links: [], note_links: []};
              if(healSrc){
                systemState.create = (systemState.create || []).concat([{
                  key: healKey, name: healKey, core: [4500, 4444], canvas: blank,
                  chain_edges: [], edge_meta: {}, section: "旧副本"
                }]);
                applySystemState();
                var healed = (DATA.systems || []).filter(function(s){ return String(s.key) === healKey; })[0] || {};
                ok("空画布旧副本不覆盖构建",
                   staleCanvasFixed === fixBefore + 1 &&
                   ((healed.canvas || {}).notes || []).length === wantNotes &&
                   ((healed.canvas || {}).note_links || []).length === wantLinks,
                   "样本 " + healKey +
                   " / 修正计数 +" + (staleCanvasFixed - fixBefore) + " / 备注 " +
                   ((healed.canvas || {}).notes || []).length + "/" + wantNotes + " 条 / 连线 " +
                   ((healed.canvas || {}).note_links || []).length + "/" + wantLinks + " 条");
                // 反向：页面副本自己带备注（用户本机编辑过）→ 必须保留页面那份
                systemState.create = (systemState.create || []).filter(function(x){
                  return String(x.key) !== healKey; }).concat([{
                  key: healKey, name: healKey, core: [4500, 4444],
                  canvas: {nodes: [{id: 4500, x: 1, y: 1}], notes: [{id: "nA", x: 2, y: 2, text: "页面备注"}],
                           skills: [], skill_links: [], terms: [], term_links: [], note_links: []},
                  chain_edges: [], edge_meta: {}, section: "页面版"
                }]);
                applySystemState();
                var kept = (DATA.systems || []).filter(function(s){ return String(s.key) === healKey; })[0] || {};
                ok("页面编辑过的体系不被覆盖",
                   ((kept.canvas || {}).notes || []).length === 1 &&
                   String((((kept.canvas || {}).notes || [])[0] || {}).text) === "页面备注",
                   "样本 " + healKey + " 备注「" + String((((kept.canvas || {}).notes || [])[0] || {}).text) + "」");
                systemState.create = (systemState.create || []).filter(function(x){
                  return String(x.key) !== healKey; });
                applySystemState();
              } else {
                skip("空画布旧副本不覆盖构建", "构建里没有带备注的体系样本");
                skip("页面编辑过的体系不被覆盖", "构建里没有带备注的体系样本");
              }
              systemState.create = (systemState.create || []).filter(function(x){
                return String(x.key) !== "冒烟老格式"; });
              saveSystems(); applySystemState(); renderAll();
              step(function(){
              select("4800", false);
              step(function(){
                var g = document.querySelector("#systemsView .gnode");
                var z = g ? getComputedStyle(document.querySelector("#systemsView .ginner")).zoom : 1;
                var gw = g ? Math.round(g.getBoundingClientRect().width / z) : 0;
                var gh = g ? Math.round(g.getBoundingClientRect().height / z) : 0;
                ok("图鉴卡片尺寸", gw===GEO.nodeW && gh===GEO.nodeH, gw+"x"+gh);
                ok("图鉴渲染", document.querySelectorAll("#systemsView .gseg").length>0,
                   document.querySelectorAll("#systemsView .gseg").length+" 个体系画布");
                var gsk = document.querySelectorAll("#systemsView line.gskill");
                ok("图鉴技能线虚线", gsk.length>0 &&
                   getComputedStyle(gsk[0]).strokeDasharray !== "none",
                   gsk.length+" 条，dash="+(gsk[0]?getComputedStyle(gsk[0]).strokeDasharray:"-"));
                // 图鉴右键体系 → 菜单要有「编辑」和「添加体系」；点「添加体系」得到
                // 一张已经放着当前这只精灵的新画布（2026-12-06 用户要求）。
                var seg = document.querySelector("#systemsView .gseg[data-sys-key]");
                if(seg) seg.dispatchEvent(new MouseEvent("contextmenu",
                  {bubbles: true, cancelable: true, clientX: 20, clientY: 20}));
                var sysMenu = document.getElementById("sysCtxMenu");
                var acts = [].map.call(sysMenu.querySelectorAll("button[data-act]"),
                  function(b){ return b.getAttribute("data-act") + ":" + b.textContent.trim(); });
                ok("图鉴右键体系有编辑与添加",
                   !!seg && !sysMenu.hidden && acts.join("|") === "edit:编辑|add:添加体系",
                   acts.join("|") || "（菜单没开）");
                var addBtn = sysMenu.querySelector('button[data-act="add"]');
                if(addBtn) addBtn.click();
                var ids = graph.nodes.map(function(n){ return String(n.id); });
                ok("添加体系画布已含当前精灵",
                   document.getElementById("sysModal").classList.contains("on") &&
                   !sysEditing && ids.length === 1 && ids[0] === "4800",
                   "画布 " + ids.join(",") + " / 编辑态=" + (sysEditing || "无"));
                closeSystemManager();
                select("4800", false);
                // 库内技能补齐（2026-11-18）：「无限自由」等 4 只在 media 层之外，
                // 原来 skills 为空、点进去技能表显示「未取回技能数据」。
                var libX = LIB_MAP.get(3383) || {};
                ok("库内技能已补", (libX.skills || []).length >= 17,
                   (libX.skills || []).length + " 条 / " + (libX.name || "-"));
                addFromLibrary(3383); select("3383", false);
                step(function(){
                  // 第五技能单独成块 + 技能主表，合起来才是全部技能
                  var rows = document.querySelectorAll("#hero .skilltable tbody tr").length;
                  ok("补入后技能表可渲染", rows > 0 && rows === (libX.skills || []).length,
                     rows + " 行");

                  // 删除后回库重加（2026-11-19）：删除是软删除，节点仍在 DATA.nodes，
                  // 库面板以前用 nodeOf() 判「已添加」，导致删掉的精灵永远显示「已添加」且加不回来。
                  var DK = "3383";
                  markDeleted(DK, true);
                  renderAll();
                  var gone = !filtered().some(function(n){ return String(n.id) === DK; });
                  openLibrary();
                  $("libQ").value = "无限自由";
                  renderLibraryResults(true);
                  var rb = document.querySelector('#libResults .lrow[data-id="3383"] button[data-add]');
                  ok("删除后库面板可重加",
                     gone && !!rb && rb.textContent.trim() === "添加" && !rb.disabled,
                     (gone ? "已离开列表" : "仍在列表") + "；按钮=" +
                     (rb ? rb.textContent.trim() + (rb.disabled ? "(禁用)" : "") : "无"));
                  if(rb && !rb.disabled) addFromLibrary(DK);
                  step(function(){
                    var back = filtered().some(function(n){ return String(n.id) === DK; });
                    ok("重加后回到列表", back && !isDeleted(DK), back ? "已恢复" : "未恢复");

                    // 魂印只显示最新一版（2026-11-20 用户口径：删掉「强化前／强化后」开关）
                    // 4186 资料层有 [旧, 新] 两版：图鉴必须只渲染新版、且没有任何切换控件
                    select("4186", false);
                    var soulBox = document.querySelector("#hero .soul");
                    var soulTxt = soulBox ? soulBox.textContent : "";
                    var verCtrl = document.querySelectorAll(
                      "#hero .soulver, #hero [data-soulver], #hero .soulver-chip, #hero .soultext").length;
                    ok("魂印只显示最新版",
                       /金祖之龍/.test(soulTxt) && !/250点护盾/.test(soulTxt),
                       soulTxt.slice(0, 14));
                    ok("魂印无版本切换控件", verCtrl === 0, verCtrl + " 个控件");
                    // 强化版新增的专属名词必须能落到术语区（2026-12-12）：
                    // 4186 新版 2028 才有「金祖之龍」，旧版 1409 没有。
                    var __tm = termMode, __tp = termPicked;
                    termMode = "ex"; termPicked = true; renderHero();
                    var term2028 = [].map.call(document.querySelectorAll("#termSlot .trow"),
                      function(el){ return el.dataset.term; });
                    ok("强化魂印专属名词显示", term2028.indexOf("金祖之龍") >= 0,
                       term2028.join(",") || "无");
                    // 官方归属表按精灵（而非单个魂印版本）登记专属名词：切到旧版魂印仍保留该精灵的官方专属词。
                    if(typeof setSoulVariant === "function"){
                      setSoulVariant("4186", "1409");
                      var term1409 = [].map.call(document.querySelectorAll("#termSlot .trow"),
                        function(el){ return el.dataset.term; });
                      ok("旧版魂印保留精灵官方专属名词",
                         term1409.indexOf("金祖之龍") >= 0, term1409.join(",") || "无");
                      setSoulVariant("4186", "2028");
                      var termBack = [].map.call(document.querySelectorAll("#termSlot .trow"),
                        function(el){ return el.dataset.term; });
                      ok("切回强化版专属名词恢复",
                         termBack.indexOf("金祖之龍") >= 0, termBack.join(",") || "无");
                      // 魂印强化默认开（2026-12-12 用户口径）：旧版选择不写盘
                      ok("魂印强化不记住旧版选择",
                         localStorage.getItem(EDIT_KEY + "_soul_variant") === null,
                         String(localStorage.getItem(EDIT_KEY + "_soul_variant")).slice(0, 20));
                    } else {
                      skip("旧版魂印保留精灵官方专属名词", "页面无 setSoulVariant 能力");
                      skip("切回强化版专属名词恢复", "页面无 setSoulVariant 能力");
                      skip("魂印强化不记住旧版选择", "页面无 setSoulVariant 能力");
                    }
                    // 拉取到强化魂印后，名词归属缓存必须跟着魂印缓存一起失效
                    termOwnerMap();
                    soulCacheInvalidate();
                    ok("魂印更新会重置名词归属缓存", termOwnerCache === null,
                       termOwnerCache === null ? "已重置" : "仍是旧表");
                    // 运行期才拿到的新名词（离线词典还没收录）要按魂印原文即时补进词典
                    // 运行期才拿到的新魂印（带离线词典未收录的新名词）统一走 spUpdates 更新源，实时驱动魂印版本与词条归属
                    var uPrev4186A = spUpdates["4186"];
                    spUpdates["4186"] = Object.assign({}, uPrev4186A || {}, {id: 4186, knowledge_ver: 2,
                      soulmarks: [{id: 9999999, text: "战斗开始时，自身获得100点护盾\n猎龙之誓：己方龙系精灵每回合恢复50点体力"}]});
                    delete soulPicks["4186"];
                    afterSpiritUpdatesChange(); renderHero();
                    var termRT = [].map.call(document.querySelectorAll("#termSlot .trow"),
                      function(el){ return el.dataset.term; });
                    ok("强化魂印新增名词即时显示", termRT.indexOf("猎龙之誓") >= 0,
                       termRT.join(",") || "无");
                    if(uPrev4186A) spUpdates["4186"] = uPrev4186A; else delete spUpdates["4186"];
                    delete soulPicks["4186"];
                    soulCacheInvalidate(); renderHero();
                    // 真实更新源链路：SeerAPI 单条魂印写入 spUpdates.soulmarks 后，魂印正文与新专属词都按更新源优先展示
                    var NEWTXT = "战斗开始时，金祖之龍、玄源之㡣加入己方，自身获得100点护盾\n"
                               + "猎龙之誓：己方龙系精灵每回合恢复50点体力";
                    var uSave4186B = spUpdates["4186"];
                    spUpdates["4186"] = Object.assign({}, uSave4186B || {}, {id: 4186, knowledge_ver: 2,
                      soulmarks: [{id: 9999998, text: NEWTXT}]});
                    delete soulPicks["4186"];
                    afterSpiritUpdatesChange();
                    select("4186", false);
                    termMode = "ex"; termPicked = true; renderHero();
                    var pullSoul = (document.querySelector("#hero .soul") || {}).textContent || "";
                    ok("单条拉取后魂印正文是新版", pullSoul.indexOf("猎龙之誓") >= 0,
                       pullSoul.slice(0, 16));
                    var pullTerms = [].map.call(document.querySelectorAll("#termSlot .trow"),
                      function(el){ return el.dataset.term; });
                    ok("单条拉取后新名词即刻显示",
                       pullTerms.indexOf("猎龙之誓") >= 0 && pullTerms.indexOf("金祖之龍") >= 0,
                       pullTerms.join(",") || "无");
                    if(uSave4186B) spUpdates["4186"] = uSave4186B; else delete spUpdates["4186"];
                    delete soulPicks["4186"];
                    afterSpiritUpdatesChange();
                    soulCacheInvalidate(); renderHero();
                    termMode = __tm; termPicked = __tp; renderHero();

                    // 拉取/同步必须把「游戏后来追加的魂印」带上来（2026-11-20）：
                    // 3396 灾厄女神潘多拉的内联快照只有 709，SeerAPI 后来追加 2170（加强版），
                    // 图鉴要显示最新那条，不能还停在「天生免疫能力下降状态……」的老文本。
                    select("3396", false);
                    var pTxt = (document.querySelector("#hero .soul") || {}).textContent || "";
                    ok("加强魂印已同步到图鉴",
                       /最优系别/.test(pTxt) && !/天生免疫/.test(pTxt), pTxt.slice(0, 16));

                    // 名词释义照旧按这唯一一版渲染（3711 当前版命中 3 个通用效果名词）
                    select("3711", false);
                    var tn = [].map.call(document.querySelectorAll("#termSlot .trow"),
                      function(el){ return el.dataset.term; }).join(",");
                    ok("魂印名词释义正常", !!tn, tn || "无");

                    // 术语锚点（2026-12-03）：涂蝶 4861 的 analyze 文本带 `(329)`，
                    // 括号里是术语表 id（「回合结束后」），只作客户端划线锚点，
                    // 正文已含该词——页面上必须只显示文字，不能漏出一段不明数字。
                    select("4861", false);
                    var uTxt = (document.querySelector("#hero .soul") || {}).textContent || "";
                    ok("魂印不含术语锚点",
                       /当回合结束后位于场内/.test(uTxt) && !/[(（]\s*\d+\s*[)）]/.test(uTxt),
                       uTxt.slice(0, 20));
                    // 单字专属名词（同日）：以前词典只收 2 字以上，涂蝶的「幕」查不到释义，
                    // 「精灵专属名词」档只剩「白幕」。切到该档后两个词都要在列表里。
                    var uHits = (function(){
                      var pm = renderMode, pp = termPicked;
                      termMode = "ex"; termPicked = true; renderMode = "ex"; renderHero();
                      var names = [].map.call(document.querySelectorAll("#termSlot .trow"),
                        function(el){ return el.dataset.term; });
                      termMode = pm; termPicked = pp; renderMode = pm; renderHero();
                      return names;
                    })();
                    ok("专属名词含单字「幕」",
                       uHits.indexOf("幕") >= 0 && uHits.indexOf("白幕") >= 0, uHits.join(","));
                    // 同族补齐不许跨精灵：「幕」的释义点名白幕/红幕/蓝幕/黄幕/黑幕，
                    // 但倪克斯的「谧夜之幕」只是后缀相同，不能算涂蝶的（2026-12-03 二修）。
                    ok("专属同族不跨精灵",
                       uHits.indexOf("谧夜之幕") < 0 && uHits.indexOf("黑幕") >= 0, uHits.join(","));
                    // 技能文本里的别家专属词也不能算：圣甲·盖亚的普通强化技能叫「战意」，
                    // 但「战意」是希拓的魂印机制（2026-12-09 用户反馈）。
                    select("3056", false);
                    var gHits = (function(){
                      var pm = renderMode, pp = termPicked;
                      termMode = "ex"; termPicked = true; renderMode = "ex"; renderHero();
                      var names = [].map.call(document.querySelectorAll("#termSlot .trow"),
                        function(el){ return el.dataset.term; });
                      termMode = pm; termPicked = pp; renderMode = pm; renderHero();
                      return names;
                    })();
                    ok("专属名词不借别家",
                       gHits.indexOf("战意") < 0, gHits.join(",") || "(无)");
                    // 通用效果／时点名词只能来自魂印正文（2026-12-03 二修）：
                    // 12-02 起连技能表一起扫，萨芙凯特（4604）曾一次列出 16 条
                    // 烧伤／冻伤／中毒／睡眠…，全是从别的技能带进来的，和它的魂印无关。
                    select("4604", false);
                    var effLeak = (function(){
                      var pm = renderMode, pp = termPicked;
                      termMode = "eff"; termPicked = true; renderMode = "eff"; renderHero();
                      var names = [].map.call(document.querySelectorAll("#termSlot .trow"),
                        function(el){ return el.dataset.term; });
                      termMode = pm; termPicked = pp; renderMode = pm; renderHero();
                      var plain = soulClean(soulOf(effective("4604") || nodeOf("4604") || {}));
                      return {n: names.length,
                              bad: names.filter(function(x){ return plain.indexOf(x) < 0; })};
                    })();
                    ok("通用名词只取魂印", effLeak.bad.length === 0 && effLeak.n <= 4,
                       effLeak.n + " 条" + (effLeak.bad.length ? "，混入 " + effLeak.bad.join("/") : ""));
                    // 魂印版本只认「id 最大」（2026-12-05）：资料层可能比库旧
                    // （灾厄女神 3396 资料层停在 709，库里已有 2170），前端必须取新的那份。
                    var fresh = soulOf({id: "3396", k: "3396"});
                    ok("魂印取 id 最新", /最优系别/.test(fresh) && !/天生免疫/.test(fresh),
                       fresh.slice(0, 16));
                    // 技能表顺序不能靠「源顺序倒序」：库里有些行被构建脚本排成降序
                    // （月冕 4147 存的是 77,76,61…），前端再倒一次就成了 1 级小技能在前。
                    // 现在按 lv 显式降序；样本动态找，不在测试里写死某只精灵的 id。
                    var sample = (DATA.nodes || []).map(function(n){ return nodeOf(n.k); })
                      .filter(Boolean).find(function(n){ return skillsOf(n).length > 6; });
                    var lvOrd = sample ? orderedSkills(sample).filter(function(s){
                      return !(s.f || s.a || s.sp || isKeySkill(keyStateOf(sample), s));
                    }).map(function(s){ return Number(s.lv) || 0; }) : [];
                    var mono = lvOrd.every(function(v, i){ return i === 0 || lvOrd[i-1] >= v; });
                    ok("技能表按等级倒序（库来源）", lvOrd.length > 6 && mono, lvOrd.slice(0, 8).join(","));

                    // 库内精灵拉到强化魂印（2026-12-12，用户截图 3994 暴乱·格劳瑞）：
                    // 版本走 mergePulled 合并进库行，术语表也要能给出「狂怒之雷／鸣銮之罚」。
                    var LTXT = "自身登场时，获得1道狂怒之雷并使自身下1次攻击技能必定打出致命一击，"
                             + "然后自身每有3道狂怒之雷，上述致命一击次数+1；对手下场时，自身每有1次上述致命一击次数，"
                             + "为对手附加1层鸣銮之罚|回合开始时，若自身体力高于最大体力的1/2则当回合造成的攻击伤害提升60%"
                             + "|（boss无效）";
                    // 通过权威更新源 spUpdates 写入单只精灵的新魂印，正文、标签与新专属名词均实时由更新源驱动
                    var uSave3994 = spUpdates["3994"];
                    var baseU3994 = uSave3994 ? Object.assign({}, uSave3994) : {};
                    baseU3994.id = 3994; baseU3994.knowledge_ver = 2;
                    baseU3994.soulmarks = [{id: 1253, text: "登场后召唤狂怒雷电"}, {id: 2176, text: LTXT}];
                    baseU3994.soul_mark = LTXT;
                    baseU3994.tags = ["强攻", "额外伤害"];
                    spUpdates["3994"] = baseU3994;
                    delete soulPicks["3994"];
                    afterSpiritUpdatesChange(); applyLibraryAdds(); select("3994", false);
                    var lSoul = (document.querySelector("#hero .soul") || {}).textContent || "";
                    ok("库内精灵强化魂印显示", lSoul.indexOf("鸣銮之罚") >= 0, lSoul.slice(0, 16));
                    // 魂印标签（2026-12-12）：raw 清理后只有主表 227 只有标签，
                    // 其余库内精灵要靠 soulmark_tags.json 反查补上。
                    var stag = [].map.call(document.querySelectorAll("#hero .stag"),
                      function(el){ return el.textContent.trim(); });
                    ok("库内精灵魂印标签显示",
                       stag.indexOf("强攻") >= 0 && stag.indexOf("额外伤害") >= 0, stag.join(",") || "无");
                    var tagged = (typeof LIBRARY !== "undefined" ? LIBRARY : []).filter(function(row){
                      return ((SOUL_TAGS[String(row.id)]) || []).length;
                    }).length;
                    ok("魂印标签覆盖全库", tagged > 1000, tagged + " 只");
                    var lTerms = (function(){
                      var pm = termMode, pp = termPicked;
                      termMode = "ex"; termPicked = true; renderHero();
                      var names = [].map.call(document.querySelectorAll("#termSlot .trow"),
                        function(el){ return el.dataset.term; });
                      termMode = pm; termPicked = pp; renderHero();
                      return names;
                    })();
                    ok("强化魂印专属名词显示（库内精灵）",
                       lTerms.indexOf("狂怒之雷") >= 0 && lTerms.indexOf("鸣銮之罚") >= 0,
                       lTerms.join(",") || "无");
                    // 觉醒前后种族值不同（2026-12）：觉醒是精灵形态，不随魂印强化开关变化
                    var rt = function(){
                      var b = document.querySelector(".hero .rtot b");
                      return b ? b.textContent.trim() : "";
                    };
                    ok("强化开显示觉醒后种族值", rt() === "790", "总和 " + rt());
                    setSoulVariant("3994", 1253);
                    ok("关强化仍显示觉醒后种族值", rt() === "790", "总和 " + rt());
                    setSoulVariant("3994", 2176);
                    if(uSave3994) spUpdates["3994"] = uSave3994; else delete spUpdates["3994"];
                    delete soulPicks["3994"];
                    afterSpiritUpdatesChange();

                    // 桌面桥（2026-12-06）：pywebview 的 js_api 用桩件顶替，验证三件事——
                    // ① 页面里已删的体系不会因为磁盘上还有文件而被复活；
                    // ② 标题旁计数走 count_systems，不再为了一个数字读全部文件全文；
                    // ③ 无魂印的精灵不会写进「被克制」关系（以前会留下半截状态）。
                    step(function(){
                      var calls = {list: 0, count: 0, save: 0};
                      var goneKey = "冒烟已删体系", diskKey = "冒烟磁盘体系";
                      var fake = {
                        info: function(){ return Promise.resolve({ok: true, systems_dir: "C:/fake/systems"}); },
                        list_systems: function(){
                          calls.list++;
                          return Promise.resolve({ok: true, dir: "C:/fake/systems", files: [
                            {name: "gone.json", text: JSON.stringify({key: goneKey, name: goneKey, core: []})},
                            {name: "disk.json", text: JSON.stringify({key: diskKey, name: diskKey, core: []})}
                          ]});
                        },
                        count_systems: function(){
                          calls.count++;
                          return Promise.resolve({ok: true, dir: "C:/fake/systems", count: 2});
                        },
                        save_system: function(n){ calls.save++; return Promise.resolve({ok: true, name: n, path: "C:/fake/systems/" + n, count: 2}); },
                        delete_system: function(){ return Promise.resolve({ok: true, deleted: true, count: 1}); },
                        open_systems_dir: function(){ return Promise.resolve({ok: true}); }
                      };
                      var prevApi = window.pywebview;
                      window.pywebview = {api: fake};
                      DESKTOP.api = null; DESKTOP.migrated = false;
                      // 页面侧先删掉一个体系（磁盘上仍有它的文件），再启动桌面桥
                      systemState.delete = (systemState.delete || []).concat([goneKey]);
                      applySystemState();
                      select("2987", false);
                      Promise.resolve()
                        .then(function(){ return desktopBoot(); })
                        .then(function(){
                          var has = function(k){
                            return (DATA.systems || []).some(function(s){ return String(s.key) === k; });
                          };
                          ok("桌面桥不复活已删体系", !has(goneKey) && has(diskKey),
                             "已删在页=" + has(goneKey) + " / 磁盘新体系在页=" + has(diskKey));
                          ok("桌面桥计数不读全文", calls.count >= 1 && calls.list <= 2,
                             "count_systems " + calls.count + " 次 / list_systems " + calls.list + " 次");
                          // 无魂印精灵：以前 addToPick 先写关系、ensureInList 才返回 none
                          var noSoul = LIBRARY.filter(function(x){
                            var c = libraryNode(x.id);
                            return c && !soulOf(c).trim();
                          })[0];
                          if(!noSoul){
                            skip("无魂印精灵不写进被克制", "库内没有无魂印精灵");
                            return;
                          }
                          var owner = String(state.sel);
                          libContext = "counter";
                          addFromLibrary(noSoul.id);
                          libContext = "list";
                          ok("无魂印精灵不写进被克制",
                             pickActiveIds("counter", owner).indexOf(String(noSoul.id)) < 0,
                             "候选 " + noSoul.id + " " + (noSoul.name || ""));
                        })
                        .catch(function(err){
                          R.push({name: "桌面桥脚本异常", pass: false,
                                  extra: String(err && err.stack || err).slice(0, 160)});
                        })
                        .then(function(){
                          window.pywebview = prevApi;
                          DESKTOP.api = null; DESKTOP.migrated = false;
                          systemState.delete = (systemState.delete || []).filter(function(k){
                            return String(k) !== goneKey;
                          });
                          saveSystems(); applySystemState();
                          // 手机端近期修改：立绘大图兜底链
                          var zimg = document.createElement("img");
                          zimg.src = "https://example.invalid/a.png";
                          zimg.setAttribute("data-fb", "https://example.invalid/b.png|https://example.invalid/c.png");
                          zimg.dataset.fi = "1";
                          var zt = zoomTargetOf(zimg);
                          ok("立绘大图沿用剩余兜底链", zt.fb === "https://example.invalid/c.png", zt.fb);
                          document.title = "SMOKE:" + JSON.stringify(R);
                        });
                    }, 200);

                    document.title = "SMOKE:" + JSON.stringify(R);
                  }, 320);
                }, 420);
              }, 320);
            }, 200);
            }, 120);          // 体系改名那一层 step
          }, 220);
        }, 200);
      }, 260);
    }, 260);
  }, 120);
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
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
    ):
        if Path(cand).exists():
            return Path(cand)
    raise SystemExit("没有可用的 Chrome/Edge，可用 --browser 指定路径")


def main() -> int:
    # 中文 Windows 的 GBK 控制台遇到生僻字会直接 UnicodeEncodeError；
    # 只替换不可编码字符，别因为一行测试名把 117 项结果全吞掉。
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="前端冒烟测试（无头浏览器 + DOM 断言）")
    ap.add_argument("--browser", default=None, help="浏览器可执行文件路径")
    ap.add_argument("--keep", action="store_true", help="保留临时探针页面")
    args = ap.parse_args()

    if not HTML.exists():
        raise SystemExit(f"找不到前端产物：{HTML}（先跑 rebuild_view.py）")
    browser = find_browser(args.browser)

    html = HTML.read_text(encoding="utf-8")
    # 固定浅色主题，避免跟随系统导致截图/断言抖动；
    # __SEER_SMOKE__ 让页面跳过「file:// → 本地服务 http 页面」的跳转，
    # 否则服务在跑、而页面刚构建（mtime 差 ≤3 秒）时探针会被跳走，测试偶发拿不到结果。
    seed = ("<script>try{localStorage.setItem('seer_peak_view_theme','light');}catch(e){}"
            "window.__SEER_SMOKE__=1;</script>")
    html = html.replace('<meta charset="utf-8">', '<meta charset="utf-8">\r\n' + seed, 1)
    # 探针必须放在 seerdata/ 下，页面相对资源（assets/…）才解析得到；
    # 文件名带 pid/随机后缀避免并发或上次残留冲突；write_text 一并包进 try/finally，
    # 写盘后、浏览器启动前任何异常都由 finally 兜底删除，不留探针文件。
    probe = HTML.parent / f"_smoke_probe_{os.getpid()}_{os.urandom(4).hex()}.html"
    try:
        probe.write_text(html.replace("</body>", PROBE + "\r\n</body>", 1), encoding="utf-8")

        def run_browser():
            profile = Path(tempfile.mkdtemp(prefix="smoke-"))
            try:
                cmd = [str(browser), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                       "--window-size=1500,1400", "--virtual-time-budget=30000",
                       f"--user-data-dir={profile}", "--dump-dom", probe.as_uri()]
                return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                                      errors="replace", timeout=120).stdout
            finally:
                shutil.rmtree(profile, ignore_errors=True)

        out, m = "", None
        # 无头 Chrome 偶尔启动即退出（页面脚本没跑、标题为空）；重试一次，
        # 真正的页面报错两次都会失败，不会被重试掩盖。
        for attempt in range(2):
            out = run_browser()
            m = re.search(r"<title>SMOKE:(\[.*?\])</title>", out, re.S)
            if m:
                break
            if attempt == 0:
                print("SMOKE 未拿到结果，重试一次…")
    finally:
        if not args.keep:
            probe.unlink(missing_ok=True)

    if not m:
        print("SMOKE 未拿到结果（页面可能报错）")
        if args.keep:
            print("探针页面保留在", probe)
        return 2
    try:
        results = json.loads(m.group(1).replace("&quot;", '"'))
    except json.JSONDecodeError:
        print("结果解析失败：", m.group(1)[:200])
        return 2

    passed = [r for r in results if r.get("pass") is True]
    skipped = [r for r in results if r.get("skip")]
    failed = [r for r in results if r.get("pass") is False and not r.get("skip")]
    for r in results:
        tag = "SKIP " if r.get("skip") else ("PASS " if r["pass"] else "FAIL ")
        print(tag + r["name"] + (("  ← " + r["extra"]) if r["extra"] else ""))
    print(f"\n{len(passed)}/{len(results)} 通过，SKIP {len(skipped)}，FAIL {len(failed)}")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
