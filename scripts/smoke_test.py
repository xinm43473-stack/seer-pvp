# -*- coding: utf-8 -*-
"""前端冒烟测试：无头 Chrome 跑一组 DOM 断言，防止几何/渲染/交互回归。

覆盖：数据规模、技能表属性图标、魂印长文本封顶、属性口径开关（宽松／严格／chip）、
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
HTML = ROOT / "references" / "spirit_synergy_view.html"
PROBE = r"""
<script>
(function(){
  var R = [];
  function ok(name, cond, extra){ R.push({name:name, pass:!!cond, extra:extra==null?"":String(extra)}); }
  // 任一步抛错时把错误当成一条失败断言交回去，否则整条链断掉、只报「未拿到结果」
  var step = function(fn, ms){ setTimeout(function(){
    try{ fn(); }
    catch(err){
      R.push({name:"脚本异常", pass:false, extra:String(err && err.stack || err).slice(0,160)});
      document.title = "SMOKE:" + JSON.stringify(R);
    }
  }, ms); };

  step(function(){
    // 218 是收录基准；库添加（DATA.library.adds）会在运行时补节点，所以用下限断言
    ok("数据规模", DATA.nodes.length>=218 && DATA.systems.length>=21,
       DATA.nodes.length+" 只 / "+DATA.systems.length+" 体系");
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
      var dnote = document.querySelector("#hero .dnote");
      ok("图鉴显示备注", !!dnote && dnote.textContent.trim().split("\n").length >= 2,
         dnote ? dnote.textContent.trim().split("\n").length + " 行" : "无备注");

      // 相似定位 / 被克制（2026-12-06）：两块空态都要是「＋」空框（与所属体系同款），
      // 点＋打开各自的库面板，右键卡片移出本组。
      select("4186", false);
      var rPlus = document.querySelector("#roles .addempty");
      var cPlus = document.querySelector("#counters .addempty");
      ok("相似定位空态是＋", !!rPlus && /＋/.test(rPlus.textContent), rPlus ? rPlus.textContent : "无");
      cPlus = document.querySelector("#counters .addempty");
      if(cPlus) cPlus.click();
      var libTitle = (document.getElementById("libTitle") || {}).textContent || "";
      ok("被克制块空态是＋且可打开库面板",
         !!cPlus && /＋/.test(cPlus.textContent) &&
         document.getElementById("libModal").classList.contains("on") && /被克制/.test(libTitle), libTitle);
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
      // 有卡片时空白处也要有「＋」格（2026-12-06），且备注默认不占位
      var rg = (DATA.roles || [])[0] || {};
      var owner = String((rg.members || [])[0] || "");
      select(owner, false);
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
      select("2987", false);     // 复原选中：下面「技能表倒序」断言看的是页面当前这只

      // 技能表倒序（2026-11-18）：重点仍前置，其余同档按源顺序倒序，末行应是源数据的第一条（最低学习等级）
      var ordNode = effective("2987") || nodeOf("2987") || {};
      var ordSrc = skillsOf(ordNode), ordRows = orderedSkills(ordNode);
      var lastCell = document.querySelector(".skilltable tbody tr:last-child td.nm");
      ok("技能表倒序", ordRows.length > 2 && ordRows[ordRows.length - 1].n === ordSrc[0].n &&
         !!lastCell && lastCell.textContent.indexOf(ordSrc[0].n) === 0,
         "末行 " + (lastCell ? lastCell.textContent.trim().slice(0, 12) : "-") +
         " / 源首 " + ordSrc[0].n);

      // 双第五精灵（2026-11-18）：第五即使带特训/神谕标记也不算重点，
      // 否则会出现两条「重点第五」。#3488 有 3 条第五、其中两条带 sp。
      select("3488", false);
      var fifKey = [].map.call(document.querySelectorAll(".skilltable tbody tr.key td.nm"),
        function(x){ return x.textContent.trim(); }).filter(function(t){ return /第五/.test(t); });
      ok("双第五只标一条重点", fifKey.length <= 1,
         fifKey.length + " 条" + (fifKey.length ? "：" + fifKey.join(" / ") : ""));
      // 重点只认编辑设置（key_skills）：神谕/特训/第五都不再自动算重点
      var keyCount3488 = document.querySelectorAll(".skilltable tbody tr.key").length;
      var set3488 = keySkillsOf(effective("3488") || nodeOf("3488") || {}).length;
      ok("重点只认编辑设置", keyCount3488 === set3488,
         keyCount3488 + " 条 / 设置 " + set3488);
      select("4186", false);
      var keyCount4186 = document.querySelectorAll(".skilltable tbody tr.key").length;
      var set4186 = keySkillsOf(effective("4186") || nodeOf("4186") || {}).length;
      ok("神谕特训不自动算重点", keyCount4186 === set4186,
         keyCount4186 + " 条 / 设置 " + set4186);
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
      }

      openEditor();
      var elabels = [].map.call(document.querySelectorAll("#fields .fl"), function(x){ return x.textContent.trim(); });
      var staleLabel = elabels.filter(function(t){ return /定位分类|特色定位|实战备注|核心机制/.test(t); });
      ok("编辑字段已合并", elabels.indexOf("定位") >= 0 && elabels.indexOf("备注") >= 0 && !staleLabel.length,
         elabels.join(" / "));
      ok("定位有特色入口", !!document.querySelector("#fields .addown"), "");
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
      ok("筛选有定位组", !!roleGroup && classKeys.every(function(k){ return roleOpts.indexOf(k) >= 0; }),
         roleOpts.length + " 个选项");
      closeFilterPanel();

      // 魂印长文本封顶（2026-11-17）：右列不再被撑高，超出改框内滚动
      select("4604", false);
      var sbox = document.querySelector(".hero .soul");
      ok("魂印长文本封顶", !!sbox && getComputedStyle(sbox).maxHeight !== "none" &&
         sbox.scrollHeight > sbox.clientHeight,
         sbox ? ("max=" + getComputedStyle(sbox).maxHeight + " 可视=" + sbox.clientHeight +
                 " 全文=" + sbox.scrollHeight) : "no .soul");
      var soulBtn = document.getElementById("soulToggle");
      ok("长魂印有展开入口", !!soulBtn && !soulBtn.hidden, soulBtn ? soulBtn.textContent : "missing");
      if(soulBtn && !soulBtn.hidden){
        soulBtn.click();
        var full = document.querySelector(".hero .soul");
        ok("展开后不再封顶", !!full && full.scrollHeight <= full.clientHeight + 4 &&
           document.getElementById("soulToggle").textContent === "收起",
           full ? ("可视=" + full.clientHeight + " 全文=" + full.scrollHeight) : "no .soul");
        document.getElementById("soulToggle").click();
      }
      select("4586", false);
      var shortBtn = document.getElementById("soulToggle");
      ok("短魂印不出现展开入口", !!shortBtn && shortBtn.hidden,
         shortBtn ? (shortBtn.hidden ? "hidden" : "visible") : "missing");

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
      ok("属性口径-宽松", lenPure && lenDual,
         "纯=" + lenPure + " 双=" + lenDual + "（" + (dualAttr || "无双属性样本") + "）");
      ok("属性口径-严格", strPure && !strDual, "纯=" + strPure + " 双=" + strDual);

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
              }
              nameBox.value = newKey;
              saveSystem();
              var has = function(k){
                return (DATA.systems || []).some(function(s){ return String(s.key) === k; });
              };
              var edges = curEdges();
              var edgeOk = edges.every(function(e){ return String(e.system_key) !== oldKey; }) &&
                edges.some(function(e){ return String(e.system_key) === newKey; });
              var nodeSys = (nodeOf(String((base.core || [])[0])) || {}).systems || [];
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
                  var tbl = document.querySelector(".skilltable");
                  var rows = tbl ? tbl.querySelectorAll("tbody tr").length : 0;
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
                    // 现在按 lv 显式降序，库来源与 media 来源必须一致（2026-12-05）。
                    var lvOrd = orderedSkills(nodeOf("4147")).filter(function(s){
                      return !(s.f || s.a || s.sp || isKeySkill(keyStateOf(nodeOf("4147")), s));
                    }).map(function(s){ return Number(s.lv) || 0; });
                    var mono = lvOrd.every(function(v, i){ return i === 0 || lvOrd[i-1] >= v; });
                    ok("技能表按等级倒序（库来源）", lvOrd.length > 6 && mono, lvOrd.slice(0, 8).join(","));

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
                            ok("无魂印精灵不写进被克制", true, "库内没有无魂印精灵，本条不适用");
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
    ap = argparse.ArgumentParser(description="前端冒烟测试（无头浏览器 + DOM 断言）")
    ap.add_argument("--browser", default=None, help="浏览器可执行文件路径")
    ap.add_argument("--keep", action="store_true", help="保留临时探针页面")
    args = ap.parse_args()

    if not HTML.exists():
        raise SystemExit(f"找不到前端产物：{HTML}（先跑 rebuild_view.py）")
    browser = find_browser(args.browser)

    html = HTML.read_text(encoding="utf-8")
    # 固定浅色主题，避免跟随系统导致截图/断言抖动
    seed = "<script>try{localStorage.setItem('seer_peak_view_theme','light');}catch(e){}</script>"
    html = html.replace('<meta charset="utf-8">', '<meta charset="utf-8">\r\n' + seed, 1)
    probe = HTML.parent / "_smoke_probe.html"      # 必须放在 references/ 下，相对资源才解析得到
    probe.write_text(html.replace("</body>", PROBE + "\r\n</body>", 1), encoding="utf-8")

    profile = Path(tempfile.mkdtemp(prefix="smoke-"))
    try:
        cmd = [str(browser), "--headless=new", "--disable-gpu", "--hide-scrollbars",
               "--window-size=1500,1400", "--virtual-time-budget=15000",
               f"--user-data-dir={profile}", "--dump-dom", probe.as_uri()]
        out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=120).stdout
    finally:
        if not args.keep:
            probe.unlink(missing_ok=True)
        shutil.rmtree(profile, ignore_errors=True)

    m = re.search(r"<title>SMOKE:(\[.*?\])</title>", out, re.S)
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

    failed = [r for r in results if not r["pass"]]
    for r in results:
        print(("PASS " if r["pass"] else "FAIL ") + r["name"] + (("  ← " + r["extra"]) if r["extra"] else ""))
    print(f"\n{len(results) - len(failed)}/{len(results)} 通过")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
