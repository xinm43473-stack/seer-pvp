package com.seerpeak.mobile;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.view.Gravity;
import android.view.ViewGroup;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.TextView;

/** 壳：起一个只监听 127.0.0.1 的本地服务（静态页面 + 读写接口），WebView 直接加载它。 */
public class MainActivity extends Activity {

    private static final int BG = 0xFF0B1220;

    private WebView web;
    private LocalServer server;
    private TextView tip;
    private ImportBridge importBridge;
    private boolean backPending;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().getDecorView().setBackgroundColor(BG);
        // 状态栏保留，内容从状态栏下方开始，不进入全屏。
        getWindow().setStatusBarColor(BG);
        if (android.os.Build.VERSION.SDK_INT >= 26) {
            getWindow().setNavigationBarColor(BG);
        }

        FrameLayout wrap = new FrameLayout(this);
        wrap.setBackgroundColor(BG);

        web = new WebView(this);
        web.setBackgroundColor(BG);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setTextZoom(100);
        s.setSupportZoom(false);
        s.setBuiltInZoomControls(false);
        web.addJavascriptInterface(new ExportBridge(this), "SeerExport");
        importBridge = new ImportBridge(this, web);
        web.addJavascriptInterface(importBridge, "SeerImport");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, String url) {
                if (LoopbackPolicy.appUrlAllowed(url)) return false;
                try {
                    Uri uri = Uri.parse(url);
                    String scheme = uri.getScheme();
                    // 站外链接只交给浏览器打开 http/https，禁止 intent: / file: 等任意跳转
                    if ("http".equalsIgnoreCase(scheme) || "https".equalsIgnoreCase(scheme)) {
                        startActivity(new Intent(Intent.ACTION_VIEW, uri));
                    }
                } catch (Exception ignored) {
                }
                return true;
            }
        });
        wrap.addView(web, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        tip = new TextView(this);
        tip.setText("正在准备本地资料…");
        tip.setTextColor(0xFFB9C6DA);
        tip.setTextSize(14);
        tip.setGravity(Gravity.CENTER);
        wrap.addView(tip, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        setContentView(wrap);

        web.setWebChromeClient(new android.webkit.WebChromeClient() {
            @Override
            public void onProgressChanged(WebView view, int progress) {
                if (progress > 55 && tip != null) tip.setVisibility(android.view.View.GONE);
            }
        });

        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    LocalServer sv = new LocalServer(new AndroidAssets(getAssets()), dataRoot());
                    final int port = sv.start();
                    server = sv;
                    runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            web.loadUrl("http://" + LocalServer.HOST + ":" + port + "/");
                        }
                    });
                } catch (Exception e) {
                    final String msg = e.getMessage();
                    runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            tip.setText("本地服务启动失败：" + msg);
                            tip.setTextColor(Color.parseColor("#FF8A8A"));
                        }
                    });
                }
            }
        }, "seer-local-server").start();
    }

    /* 数据目录：默认放外部私有目录 Android/data/com.seerpeak.mobile/files/seerdata
       （插数据线 / 支持的应用能直接翻到 JSON）；外部存储不可用时退回内部私有目录。
       旧版本的数据在内部目录，升级后要把整份搬过来，否则原来的阵容、备注、ban 标记会“消失”。 */
    private java.io.File dataRoot() {
        java.io.File base = null;
        try { base = getExternalFilesDir(null); } catch (Exception ignored) { }
        if (base == null) base = getFilesDir();
        java.io.File target = new java.io.File(base, "seerdata");
        java.io.File legacy = new java.io.File(getFilesDir(), "seerdata");
        if (!target.getAbsolutePath().equals(legacy.getAbsolutePath())) migrate(legacy, target);
        return target;
    }

    /* 只有「新目录还没种过 且 旧目录已经用过」才搬，避免覆盖已有数据。 */
    private void migrate(java.io.File from, java.io.File to) {
        try {
            if (new java.io.File(to, ".seeded").isFile()) return;
            if (!new java.io.File(from, ".seeded").isFile()) return;
            copyTree(from, to);
        } catch (Exception ignored) {
            // 搬迁失败就让 seed() 按新目录重新解压，至少页面能起来
        }
    }

    private void copyTree(java.io.File from, java.io.File to) throws java.io.IOException {
        if (from.isDirectory()) {
            if (!to.exists() && !to.mkdirs()) throw new java.io.IOException("mkdirs " + to);
            java.io.File[] list = from.listFiles();
            if (list != null) for (java.io.File f : list) copyTree(f, new java.io.File(to, f.getName()));
            return;
        }
        java.io.File parent = to.getParentFile();
        if (parent != null && !parent.exists()) parent.mkdirs();
        java.io.InputStream in = new java.io.FileInputStream(from);
        try {
            java.io.OutputStream out = new java.io.FileOutputStream(to);
            try {
                byte[] buf = new byte[8192];
                int n;
                while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            } finally { out.close(); }
        } finally { in.close(); }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (importBridge != null && importBridge.onActivityResult(requestCode, resultCode, data)) return;
        super.onActivityResult(requestCode, resultCode, data);
    }

    @Override
    public void onBackPressed() {
        if (web == null) {
            super.onBackPressed();
            return;
        }
        if (backPending) return;
        backPending = true;
        // 8. 返回键交给页面判断：先关弹层 / 子视图，再回上一级菜单（图鉴 / 体系 / 阵容），
        // 页面说“没得退”才交给系统退出。不再走 WebView 历史，避免退回上一只精灵。
        web.evaluateJavascript(
            "(function(){try{return !!(window.__seerBack && window.__seerBack());}catch(e){return false;}})()",
            new android.webkit.ValueCallback<String>() {
                @Override
                public void onReceiveValue(String value) {
                    backPending = false;
                    if (value != null && value.contains("true")) return;
                    systemBack();
                }
            });
    }

    @SuppressWarnings("deprecation")
    private void systemBack() {
        super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        if (server != null) server.stop();
        if (web != null) {
            web.stopLoading();
            web.destroy();
            web = null;
        }
        super.onDestroy();
    }
}
