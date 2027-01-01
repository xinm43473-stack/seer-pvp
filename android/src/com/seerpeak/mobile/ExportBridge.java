package com.seerpeak.mobile;

import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;
import android.util.Base64;
import android.webkit.JavascriptInterface;

import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;

/** JS 导出桥：把页面生成的单文件 / ZIP（Base64）保存到手机「下载/PVP图鉴」目录。 */
public final class ExportBridge {

    private final Context ctx;

    ExportBridge(Context context) {
        this.ctx = context.getApplicationContext();
    }

    @JavascriptInterface
    public boolean copyText(String text) {
        try {
            if (text == null) return false;
            ClipboardManager cm = (ClipboardManager) ctx.getSystemService(Context.CLIPBOARD_SERVICE);
            if (cm == null) return false;
            cm.setPrimaryClip(ClipData.newPlainText("seer-peak", text));
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    /** 保存任意扩展名单文件（如 .json），mime 为空时按扩展名推断。 */
    @JavascriptInterface
    public String saveFile(String filename, String base64, String mime) {
        String safe = sanitizeName(filename, "seer-export.json", null);
        String type = (mime == null || mime.trim().isEmpty()) ? guessMime(safe) : mime.trim();
        return saveInternal(safe, base64, type);
    }

    /** 保留旧接口：强制 .zip 和 application/zip。 */
    @JavascriptInterface
    public String saveZip(String filename, String base64) {
        String safe = sanitizeName(filename, "seer-export.zip", ".zip");
        return saveInternal(safe, base64, "application/zip");
    }

    private String saveInternal(String safe, String base64, String mime) {
        try {
            if (base64 == null || base64.isEmpty()) throw new Exception("导出内容为空");
            byte[] data = Base64.decode(base64, Base64.DEFAULT);
            if (data == null || data.length == 0) throw new Exception("导出内容为空");
            if (data.length > 64 * 1024 * 1024) throw new Exception("导出文件过大");
            if (Build.VERSION.SDK_INT >= 29) {
                ContentResolver cr = ctx.getContentResolver();
                ContentValues cv = new ContentValues();
                cv.put(MediaStore.MediaColumns.DISPLAY_NAME, safe);
                cv.put(MediaStore.MediaColumns.MIME_TYPE, mime);
                cv.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/PVP图鉴");
                cv.put(MediaStore.MediaColumns.IS_PENDING, 1);
                Uri uri = cr.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, cv);
                if (uri == null) throw new Exception("无法创建下载文件");
                try (OutputStream out = cr.openOutputStream(uri)) {
                    if (out == null) throw new Exception("无法写入下载文件");
                    out.write(data);
                    out.flush();
                }
                cv.clear();
                cv.put(MediaStore.MediaColumns.IS_PENDING, 0);
                cr.update(uri, cv, null, null);
                return new JSONObject()
                        .put("ok", true)
                        .put("name", safe)
                        .put("path", "下载/PVP图鉴/" + safe)
                        .toString();
            }
            File dir = new File(ctx.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), "PVP图鉴");
            if (!dir.exists() && !dir.mkdirs()) throw new Exception("无法创建导出目录");
            File file = new File(dir, safe);
            try (FileOutputStream out = new FileOutputStream(file)) {
                out.write(data);
                out.flush();
            }
            return new JSONObject()
                    .put("ok", true)
                    .put("name", safe)
                    .put("path", file.getAbsolutePath())
                    .toString();
        } catch (Exception e) {
            try {
                return new JSONObject()
                        .put("ok", false)
                        .put("error", String.valueOf(e.getMessage()))
                        .toString();
            } catch (Exception ignored) {
                return "{\"ok\":false,\"error\":\"保存失败\"}";
            }
        }
    }

    private static String sanitizeName(String name, String fallback, String forceExt) {
        String s = name == null ? "" : name.replaceAll("[\\\\/:*?\"<>|\\r\\n\\t]+", "_").trim();
        if (s.isEmpty()) s = fallback;
        if (forceExt != null && !s.toLowerCase().endsWith(forceExt)) s = s + forceExt;
        return s;
    }

    private static String guessMime(String name) {
        String lower = name == null ? "" : name.toLowerCase();
        if (lower.endsWith(".json")) return "application/json";
        if (lower.endsWith(".zip")) return "application/zip";
        if (lower.endsWith(".txt")) return "text/plain";
        return "application/octet-stream";
    }
}