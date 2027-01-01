package com.seerpeak.mobile;

import android.app.Activity;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.provider.OpenableColumns;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;

/** JS 导入桥：打开系统文件选择器读取单个 JSON 文件，把文本回传给页面。
    不走 WebView 的 <input type="file">，因此无需放开 content:// 访问权限。 */
public final class ImportBridge {

    static final int REQ_PICK_JSON = 4201;
    private static final int MAX_BYTES = 8 * 1024 * 1024;

    private final Activity act;
    private final WebView web;

    ImportBridge(Activity activity, WebView webView) {
        this.act = activity;
        this.web = webView;
    }

    @JavascriptInterface
    public void pickJsonFile() {
        act.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                try {
                    Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                    i.addCategory(Intent.CATEGORY_OPENABLE);
                    i.setType("*/*");
                    i.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{
                            "application/json", "text/plain", "application/octet-stream"});
                    act.startActivityForResult(Intent.createChooser(i, "选择 JSON 文件"), REQ_PICK_JSON);
                } catch (Exception e) {
                    deliver("", "", "无法打开文件选择器");
                }
            }
        });
    }

    boolean onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode != REQ_PICK_JSON) return false;
        if (resultCode != Activity.RESULT_OK || data == null || data.getData() == null) {
            deliver("", "", "");
            return true;
        }
        Uri uri = data.getData();
        String name = "";
        String text = "";
        String err = "";
        try {
            name = displayName(uri);
            byte[] raw = readAll(uri);
            if (raw.length > MAX_BYTES) err = "文件过大（上限 8 MB）";
            else text = new String(raw, StandardCharsets.UTF_8);
        } catch (Exception e) {
            err = String.valueOf(e.getMessage());
            if (e.getMessage() == null || e.getMessage().isEmpty()) err = "读取文件失败";
        }
        deliver(name, text, err);
        return true;
    }

    private String displayName(Uri uri) {
        Cursor c = null;
        try {
            c = act.getContentResolver().query(uri, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null);
            if (c != null && c.moveToFirst()) {
                int idx = c.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                if (idx >= 0) {
                    String v = c.getString(idx);
                    if (v != null && !v.isEmpty()) return v;
                }
            }
        } catch (Exception ignored) {
        } finally {
            if (c != null) {
                try { c.close(); } catch (Exception ignored) { }
            }
        }
        String last = uri.getLastPathSegment();
        return last == null ? "" : last;
    }

    private byte[] readAll(Uri uri) throws Exception {
        InputStream in = act.getContentResolver().openInputStream(uri);
        if (in == null) throw new Exception("无法读取文件");
        try {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) {
                out.write(buf, 0, n);
                if (out.size() > MAX_BYTES) break;
            }
            return out.toByteArray();
        } finally {
            try { in.close(); } catch (Exception ignored) { }
        }
    }

    private void deliver(final String name, final String text, final String err) {
        final String js = "window.__seerImportFile&&window.__seerImportFile("
                + JSONObject.quote(name) + "," + JSONObject.quote(text) + "," + JSONObject.quote(err) + ");";
        act.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (web != null) web.evaluateJavascript(js, null);
            }
        });
    }
}