/* 更多（设置）：精灵资料 / 显示偏好 */
(function () {
  "use strict";
  const M = window.M;
  const { $, esc } = M;
  const QQ_GROUP = "709494668";

  function page() {
    const s = M.state;
    const peak = M.PEAK || {};
    const updMeta = s.spiritUpdateMeta || {};
    // 上次更新时间取「精灵资料」与「巅峰池」两者较新的成功时间，只显示到月日。
    const stamps = [updMeta.checked_at, peak.source_fetched_at]
      .map(v => Date.parse(v || "")).filter(v => Number.isFinite(v));
    const lastUpdateText = stamps.length ? M.shortDate(Math.max(...stamps)) : "—";
    const comboIconOn = M.prefs.getAttrComboIcon();
    const darkNow = s.theme === "dark" || (s.theme === "auto" && matchMedia("(prefers-color-scheme: dark)").matches);
    const gh = (M.ghSync && M.ghSync.stamp) ? M.ghSync.stamp() : null;
    const ghText = gh && gh.at ? M.fmtDate(gh.at) : "未同步";
    const wh = s.warehouse;
    M.setBar({ bare: true });
    $("#view").innerHTML = `
      <div class="morewrap">
        <div class="mcard">
          <h3>精灵资料 <span class="hint">上次更新时间 ${esc(lastUpdateText)}</span></h3>
          <div class="mrow" style="border:0;padding-bottom:0;justify-content:flex-end">
            <button class="btn sm" type="button" data-act="more-spirit-update">更新</button></div>
        </div>

        <div class="mcard">
          <h3>显示</h3>
          <div class="mrow"><span class="lab">详情显示备注</span>
            <button class="switch${s.showNote ? " on" : ""}" type="button" data-act="more-note" role="switch" aria-checked="${s.showNote}"></button></div>
          <div class="mrow"><span class="lab">属性组合图标</span>
            <button class="switch${comboIconOn ? " on" : ""}" type="button" data-act="more-attrcombo" role="switch" aria-checked="${comboIconOn}" aria-label="属性筛选显示双属性组合图标"></button></div>
          <div class="mrow"><span class="lab">图鉴每行</span>
            <span class="seg segmini">
              ${M.COLS_CHOICES.map(v => `<button class="${(s.cols || 0) === v ? " on" : ""}" type="button" data-act="more-cols" data-v="${v}" aria-label="${v ? `每行 ${v} 个` : "自动列数"}">${v || "自动"}</button>`).join("")}
            </span></div>
          <div class="mrow"><span class="lab">深色模式</span>
            <span class="themectl">
              <button class="themefit${s.theme === "auto" ? " on" : ""}" type="button" data-act="more-theme" data-v="auto">跟随系统</button>
              <button class="switch${darkNow ? " on" : ""}" type="button" data-act="more-dark" role="switch" aria-checked="${darkNow}" aria-label="深色模式"></button>
            </span></div>
        </div>

        <div class="mcard" id="warehouseCard">
          <h3>仓库数据${wh ? ` <span class="hint">已导入 ${esc(wh.account)} · ${M.num(wh.unique_count)} 种 / ${M.num(wh.total)} 只</span>` : ""}</h3>
          <div class="mrow" style="${wh ? "" : "border:0;padding-bottom:0"}"><span class="lab">${wh ? `上次导入 ${esc(M.fmtDate(wh.generated_at))}` : "尚未导入"}</span>
            <button class="btn primary sm" type="button" data-act="more-warehouse-import">导入仓库</button></div>
          ${wh ? `<div class="mrow" style="border:0;padding-bottom:0"><span class="lab">本机数据</span>
            <button class="btn ghost sm" type="button" data-act="more-warehouse-clear">清除仓库</button></div>` : ""}
          <div class="whhint">点击「导入仓库」后登录要导入的官方账号，仅在本机读取精灵仓库和背包（含出战/待命精灵），不会保存密码；导入后在精灵图鉴点「拥有」即可只看自己的精灵。</div>
        </div>

        <div class="mcard">
          <h3>致谢</h3>
          <div class="notebox" style="font-size:12px">感谢以下开源项目、资料源与朋友们在数据资料上的帮助：

<a class="rel-link" href="https://github.com/SeerAPI/seerapi" target="_blank" rel="noopener">SeerAPI/seerapi</a> · 精灵图鉴、技能、魂印数据
<a class="rel-link" href="https://github.com/SeerAPI/seer-unity-assets" target="_blank" rel="noopener">SeerAPI/seer-unity-assets</a> · 立绘、头像、图标资源
<a class="rel-link" href="https://wiki.biligame.com/seer/" target="_blank" rel="noopener">BWIKI 赛尔号</a> · 精灵资料与技能文本
<a class="rel-link" href="https://github.com/Nattsu39" target="_blank" rel="noopener">坚果</a> · 数据爬取
<a class="rel-link" href="https://github.com/WhY15w" target="_blank" rel="noopener">聿聿</a> · 数据爬取、友情链接
B站 UP 主「颤于不是鳝鱼」及相关吧友 · 强度评级</div>
        </div>

        <div class="mcard">
          <h3>关于</h3>
          <div class="mrow"><span class="lab">项目仓库</span>
            <a class="rel-link" href="https://github.com/xinm43473-stack/seer-pvp" target="_blank" rel="noopener">xinm43473-stack/seer-pvp</a></div>
          <div class="mrow"><span class="lab">仓库更新</span>
            <button class="btn sm" type="button" data-act="more-gh">点击更新</button></div>
          <div class="mrow" style="border:0;padding-bottom:0"><span class="lab">上次同步</span>
            <span class="val" style="font-size:12px;max-width:62%">${esc(ghText)}</span></div>
        </div>
        <div style="height:8px"></div>
      </div>
    `;
  }

  M.on("more-note", btn => {
    M.saveNoteSwitch(!M.state.showNote);
    btn.classList.toggle("on", M.state.showNote);
    btn.setAttribute("aria-checked", M.state.showNote ? "true" : "false");
    M.toast(M.state.showNote ? "详情将显示备注" : "详情已隐藏备注");
  });
  M.on("more-attrcombo", btn => {
    const next = !M.prefs.getAttrComboIcon();
    M.prefs.setAttrComboIcon(next);
    btn.classList.toggle("on", next);
    btn.setAttribute("aria-checked", next ? "true" : "false");
    M.toast(next ? "属性筛选：可组合属性将显示双属性图标" : "属性筛选：已关闭双属性组合图标");
  });
  M.on("more-theme", () => {
    M.setTheme("auto");
    M.toast("已跟随系统主题");
  });
  M.on("more-dark", () => {
    const s = M.state;
    const darkNow = s.theme === "dark" || (s.theme === "auto" && matchMedia("(prefers-color-scheme: dark)").matches);
    M.setTheme(darkNow ? "light" : "dark");
    M.toast(darkNow ? "已切换浅色模式" : "已切换深色模式");
  });
  M.on("more-cols", btn => {
    const v = Number(btn.dataset.v) || 0;
    M.setCols(v);
    M.toast(v ? `图鉴每行 ${v} 个` : "图鉴列数跟随屏幕");
  });
  /* 20. 设置页「精灵资料 → 更新」：与启动自动检测弹窗共用 M.updateSpiritData（先刷新巅峰池，
         失败不阻断；再更新精灵资料：两路并集发现新精灵 + 自动补全所有未达 schema 的旧更新记录），
         结果提示走 M.toastSpiritUpdateResult。 */
  M.on("more-spirit-update", async btn => {
    if (!btn || btn.disabled) return;
    const idle = "更新";
    btn.disabled = true;
    btn.textContent = "检查中…";
    const setStep = msg => { if (btn) btn.textContent = String(msg || "更新中…").slice(0, 14); };
    try {
      const out = await M.updateSpiritData(setStep);
      if (btn) { btn.disabled = false; btn.textContent = idle; }
      M.render();
      M.toastSpiritUpdateResult(out);
    } catch (e) {
      if (btn) { btn.disabled = false; btn.textContent = idle; }
      M.render();
      M.toast("更新失败：" + ((e && e.message) || e), 4200);
    }
  });
  M.on("more-warehouse-import", () => openWarehouseLogin());
  M.on("more-warehouse-clear", async btn => {
    if (!btn || btn.disabled) return;
    const ok = await M.confirmBox("清除仓库", "确定清除本机已导入的仓库数据？手动「拥有」开关也会一并清空，不能撤销。", "清除");
    if (!ok) return;
    btn.disabled = true;
    btn.textContent = "清除中…";
    try {
      await M.clearWarehouse();
      M.toast("仓库数据已清除");
    } catch (e) {
      btn.disabled = false;
      btn.textContent = "清除仓库";
      M.toast("清除失败：" + ((e && e.message) || e), 3600);
    }
  });
  function openWarehouseLogin() {
    // 面向所有使用者：登录窗口每次留空，由当前使用者输入自己的米米号和密码，不复用上一个账号。
    let busy = false;
    let accEl = null, pwdEl = null, statusEl = null, submitBtn = null, cancelBtn = null;
    const setStatus = (text, isErr) => {
      if (!statusEl) return;
      statusEl.textContent = text;
      statusEl.hidden = !text;
      statusEl.style.color = isErr ? "var(--red)" : "";
    };
    const submit = async () => {
      if (busy) return;
      const account = accEl ? accEl.value.trim() : "";
      const password = pwdEl ? pwdEl.value : "";
      if (!account) { setStatus("请输入米米号", true); M.toast("请输入米米号"); if (accEl) accEl.focus(); return; }
      if (!password) { setStatus("请输入密码", true); M.toast("请输入密码"); if (pwdEl) pwdEl.focus(); return; }
      busy = true;
      if (submitBtn) { submitBtn.disabled = true; submitBtn.textContent = "登录中…"; }
      if (cancelBtn) cancelBtn.disabled = true;
      if (accEl) accEl.disabled = true;
      if (pwdEl) pwdEl.disabled = true;
      setStatus("正在登录官方账号并读取仓库与背包…", false);
      try {
        const res = await M.importWarehouse(account, password);
        busy = false;
        M.closeSheet();
        M.render();
        M.toast(`仓库已导入：${M.num(res && res.unique_count)} 种精灵（${M.num(res && res.total)} 只）`, 3600);
      } catch (e) {
        busy = false;
        if (pwdEl) { pwdEl.disabled = false; pwdEl.value = ""; }
        if (accEl) accEl.disabled = false;
        if (submitBtn) { submitBtn.disabled = false; submitBtn.textContent = "登录并导入"; }
        if (cancelBtn) cancelBtn.disabled = false;
        setStatus("导入失败，请检查账号密码或稍后重试", true);
        M.toast("导入失败：" + ((e && e.message) || e), 4200);
        if (pwdEl) pwdEl.focus();
      }
    };
    M.openSheet({
      title: "登录官方账号",
      body: `
        <div class="whsheet">
          <div class="whhint" style="margin:0 0 8px;font-size:12px">仅在本机登录官方读取仓库与背包，不会保存密码。</div>
          <div class="whrow"><label for="whAccount">米米号</label>
            <input class="input" id="whAccount" type="text" inputmode="numeric" autocomplete="off" placeholder="请输入米米号" value=""></div>
          <div class="whrow"><label for="whPassword">密码</label>
            <input class="input" id="whPassword" type="password" autocomplete="current-password" placeholder="请输入密码"></div>
          <div class="whhint" id="whLoginStatus" style="font-size:12px" hidden></div>
        </div>`,
      foot: `<button class="btn block ghost" id="whCancel" type="button">取消</button>
             <button class="btn block primary" id="whSubmit" type="button">登录并导入</button>`,
      beforeClose() {
        if (busy) { M.toast("正在读取仓库与背包，请稍候"); return false; }
        return true;
      },
      onMount() {
        accEl = $("#whAccount");
        pwdEl = $("#whPassword");
        statusEl = $("#whLoginStatus");
        submitBtn = $("#whSubmit");
        cancelBtn = $("#whCancel");
        if (cancelBtn) cancelBtn.onclick = () => M.closeSheet();
        if (submitBtn) submitBtn.onclick = submit;
        if (accEl) accEl.addEventListener("keydown", e => {
          if (e.key !== "Enter") return;
          e.preventDefault();
          if (pwdEl) pwdEl.focus();
        });
        if (pwdEl) pwdEl.addEventListener("keydown", e => {
          if (e.key !== "Enter") return;
          e.preventDefault();
          submit();
        });
        setTimeout(() => {
          if (accEl) accEl.focus();
        }, 180);
      },
    });
  }

  M.on("more-qq-group", () => {
    M.openSheet({
      title: "加入QQ群",
      body: `<div style="padding:10px 0 18px;text-align:center">
        <div style="font-size:13px;color:var(--text-2);margin-bottom:8px">QQ群号</div>
        <div style="display:flex;align-items:center;justify-content:center;gap:8px;flex-wrap:wrap">
          <div style="font-size:26px;font-weight:700;letter-spacing:1px;color:var(--text);user-select:text">${QQ_GROUP}</div>
          <button type="button" data-act="copy-qq-group" aria-label="复制QQ群号" title="复制群号"
            style="width:26px;height:26px;padding:0;display:inline-flex;align-items:center;justify-content:center;border:1px solid rgba(127,127,127,.32);border-radius:6px;background:transparent;color:var(--text-2);cursor:pointer;vertical-align:middle">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/></svg>
          </button>
        </div>
        <div style="font-size:14px;color:var(--text-2);line-height:1.9;margin-top:14px">丰富图鉴数据与体验<br>欢迎加入</div>
      </div>`,
      foot: `<button class="btn block primary" type="button" data-act="sheet-close">关闭</button>`,
    });
  });
  async function copyQQGroup() {
    const text = QQ_GROUP;
    let ok = false;
    try {
      if (window.SeerExport && typeof window.SeerExport.copyText === "function") {
        ok = !!window.SeerExport.copyText(text);
      }
    } catch (e) { }
    try {
      if (!ok && navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        ok = true;
      }
    } catch (e) { }
    if (!ok) {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.cssText = "position:fixed;top:-1000px;left:-1000px;opacity:0;user-select:text";
      document.body.appendChild(ta);
      try {
        ta.focus();
        ta.select();
        ta.setSelectionRange(0, text.length);
        ok = document.execCommand("copy");
      } catch (e) { }
      ta.remove();
    }
    M.toast(ok ? "已复制QQ群号：" + text : "复制失败，请手动复制：" + text, ok ? 2200 : 3000);
  }
  M.on("copy-qq-group", copyQQGroup);

  M.route(/^\/more$/, page);
})();
