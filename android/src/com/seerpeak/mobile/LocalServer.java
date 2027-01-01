package com.seerpeak.mobile;

import android.util.Log;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.lang.reflect.Method;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.URL;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.text.SimpleDateFormat;
import java.util.Collections;
import java.util.Comparator;
import java.util.Date;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.LinkedHashSet;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TimeZone;
import java.util.TreeMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.regex.Pattern;

/**
 * 只监听 127.0.0.1 的本地服务：
 * - 静态：/、/assets/**（页面本体 + 精灵图，统一映射到包内 app/assets/**）
 * - 接口：与 state_bridge.py 对齐的 /api/ping、systems、system-file、system、system-delete、
 *   lineups、lineups-index、lineup、lineup-delete、state、state/edits、peak-refresh（官方配置源）
 *
 * 数据落在 filesDir/seerdata，首次启动从 assets/seed 拷一份，之后只在这里读写。
 */
public final class LocalServer {

    static final String HOST = "127.0.0.1";
    // 与 scripts/site_config.py BRIDGE_PORT_FIRST 同步（8765 起宽度 10 → 8774），值必须一致，改动请双端核对。
    private static final int PORT_FIRST = 8765;
    private static final int PORT_LAST = 8774;
    // 与 scripts/site_config.py SPIRIT_ID_MIN / SPIRIT_ID_MAX 同步，值必须一致。
    private static final int SPIRIT_ID_MIN = 1;
    private static final int SPIRIT_ID_MAX = 999999999;
    private static final int MAX_BODY = 8 * 1024 * 1024;
    private static final int MAX_MEDIA_BYTES = 6 * 1024 * 1024;
    private static final String[] MEDIA_DIRS = {"pet/head", "pet/body", "pettype"};
    // 与 state_bridge.py SPIRIT_UPDATES_NAME 同名：该文件走服务端按键合并，不整份覆盖。
    private static final String SPIRIT_UPDATES_NAME = "spirit_updates.json";
    // 与 scripts/media_cache.py 素材 CDN host 白名单同步，值必须一致。
    private static final String[] MEDIA_JSD_HOSTS = {"gcore.jsdelivr.net", "cdn.jsdelivr.net"};
    private static final Pattern EDIT_FIELD = Pattern.compile("^[a-z][a-z0-9_]{0,40}$");
    // 与 media_cache.py MEDIA_REL_PATH_RE 同一口径：子目录白名单 + 纯数字 id + .png，区分大小写、只用 /
    private static final Pattern MEDIA_REL = Pattern.compile("^(?:pet/head|pet/body|pettype)/\\d{1,12}\\.png$");
    private static final Pattern WINDOWS_ILLEGAL = Pattern.compile("[:*?\"<>|]");
    private static final Set<String> RESERVED_DEVICES;
    static {
        Set<String> s = new HashSet<String>();
        s.add("CON");
        s.add("PRN");
        s.add("AUX");
        s.add("NUL");
        for (int i = 1; i <= 9; i++) {
            s.add("COM" + i);
            s.add("LPT" + i);
        }
        RESERVED_DEVICES = Collections.unmodifiableSet(s);
    }
    // 与 edits_store.py / launcher.py 一致：editor_schema.json 缺失时的兜底白名单（排除只读 system_keys）
    private static final String[] DEFAULT_EDIT_FIELDS = {
            "rating", "note", "roles", "classes", "soul_mark",
            "portrait", "skills", "key_skills", "stat_marks",
    };
    private static final String[] CT = {
            ".html", "text/html; charset=utf-8",
            ".js", "application/javascript; charset=utf-8",
            ".css", "text/css; charset=utf-8",
            ".json", "application/json; charset=utf-8",
            ".webp", "image/webp",
            ".png", "image/png",
            ".jpg", "image/jpeg",
            ".jpeg", "image/jpeg",
            ".svg", "image/svg+xml",
            ".ico", "image/x-icon",
            ".woff2", "font/woff2",
            ".ttf", "font/ttf",
    };

    private final AssetSource assets;
    private final File root;
    private final File systems;
    private final File lineups;
    private final File state;
    private final File edits;
    private final File media;
    private final OfficialPeak officialPeak;
    private final ExecutorService pool = Executors.newFixedThreadPool(6);
    private final AtomicBoolean warehouseBusy = new AtomicBoolean(false);
    private final AtomicBoolean spiritUpdating = new AtomicBoolean(false);
    private final AtomicBoolean peakRefreshing = new AtomicBoolean(false);
    // spirit_updates.json 读-改-写合并的进程内锁，对齐 Python SPIRIT_UPDATES_MERGE_LOCK；
    // Java 为 6 线程池，并发提交同一更新文件时防止后写整份覆盖先写合并结果。
    private final Object spiritUpdatesLock = new Object();

    private static final String STALE_PAGE_ERROR = "页面是旧构建（磁盘页面已更新），请先刷新页面再改";
    private static final String TAG = "SeerLocalServer";

    private ServerSocket socket;
    private volatile boolean running = true;
    private long buildId = 0L;

    public LocalServer(AssetSource assets, File root) {
        this.assets = assets;
        this.root = root;
        systems = new File(root, "systems");
        lineups = new File(root, "lineups");
        state = new File(root, "state");
        edits = new File(state, "edits");
        media = new File(root, "media");
        officialPeak = new OfficialPeak(new File(root, "cache"));
    }

    public int start() throws IOException {
        seed();
        buildId = readBuildId();
        InetAddress loop = InetAddress.getByName(HOST);
        for (int p = PORT_FIRST; p <= PORT_LAST && socket == null; p++) {
            try {
                socket = new ServerSocket(p, 48, loop);
            } catch (IOException ignored) {
                socket = null;
            }
        }
        if (socket == null) socket = new ServerSocket(0, 48, loop);
        Thread t = new Thread(new Runnable() {
            @Override
            public void run() {
                loop();
            }
        }, "seer-local-api");
        t.setDaemon(true);
        t.start();
        return socket.getLocalPort();
    }

    public void stop() {
        running = false;
        try {
            if (socket != null) socket.close();
        } catch (IOException ignored) {
        }
        pool.shutdownNow();
    }

    /* ---------------- 首次启动拷贝种子数据 ---------------- */

    private void seed() {
        File marker = new File(root, ".seeded");
        if (marker.isFile()) return;
        root.mkdirs();
        try {
            File canonicalRoot = root.getCanonicalFile();
            String rootPath = canonicalRoot.getPath();
            try (InputStream raw = assets.open("seed.zip");
                 java.util.zip.ZipInputStream zin = new java.util.zip.ZipInputStream(
                         raw, java.nio.charset.Charset.forName("UTF-8"))) {
                java.util.zip.ZipEntry entry;
                while ((entry = zin.getNextEntry()) != null) {
                    File target = new File(root, entry.getName()).getCanonicalFile();
                    String targetPath = target.getPath();
                    // 只允许落在种子目录内，挡住 zip 条目里夹带 ../ 穿越
                    if (!targetPath.equals(rootPath) && !targetPath.startsWith(rootPath + File.separator)) {
                        throw new IOException("非法种子条目：" + entry.getName());
                    }
                    if (entry.isDirectory()) {
                        target.mkdirs();
                        continue;
                    }
                    File parent = target.getParentFile();
                    if (parent != null) parent.mkdirs();
                    FileOutputStream out = new FileOutputStream(target);
                    try {
                        byte[] buf = new byte[8192];
                        int n;
                        while ((n = zin.read(buf)) > 0) out.write(buf, 0, n);
                    } finally {
                        close(out);
                    }
                    zin.closeEntry();
                }
            }
            marker.createNewFile();
        } catch (IOException e) {
            // 种子缺失/损坏/半截解压时记日志而不是静默吞掉；marker 未写入，下次冷启动会重试，
            // 成功重解压会覆盖半截残留。继续启动，避免种子问题把整壳卡死。
            Log.w(TAG, "种子数据解压失败，留待下次冷启动重试", e);
        }
    }

    private long readBuildId() {
        try {
            JSONObject doc = new JSONObject(readAssetText("app/assets/data/manifest.json"));
            return doc.optLong("build_id", 0L);
        } catch (Exception e) {
            return 0;
        }
    }

    private String readAssetText(String path) throws IOException {
        InputStream in = assets.open(path);
        try {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        } finally {
            close(in);
        }
    }

    /* ---------------- 连接循环 ---------------- */

    private void loop() {
        while (running) {
            Socket s = null;
            try {
                s = socket.accept();
            } catch (IOException e) {
                if (!running) return;
                continue;
            }
            final Socket client = s;
            pool.execute(new Runnable() {
                @Override
                public void run() {
                    handle(client);
                }
            });
        }
    }

    private void handle(Socket client) {
        OutputStream out = null;
        try {
            client.setSoTimeout(15000);
            InputStream in = client.getInputStream();
            out = client.getOutputStream();

            String requestLine = readLine(in);
            if (requestLine == null) return;
            String[] parts = requestLine.split(" ");
            if (parts.length < 3) return;
            String method = parts[0].toUpperCase(Locale.ROOT);
            String target = parts[1];

            Map<String, String> headers = new HashMap<String, String>();
            String line;
            while ((line = readLine(in)) != null && !line.isEmpty()) {
                int idx = line.indexOf(':');
                if (idx > 0) headers.put(line.substring(0, idx).trim().toLowerCase(Locale.ROOT),
                        line.substring(idx + 1).trim());
            }
            boolean head = "HEAD".equals(method);
            if (!LoopbackPolicy.hostAllowed(headers.get("host"))) {
                send(out, 403, "text/plain; charset=utf-8", bytes("Forbidden Host"), head, null);
                return;
            }
            int len = 0;
            try {
                len = Integer.parseInt(headers.containsKey("content-length") ? headers.get("content-length") : "0");
            } catch (NumberFormatException ignored) {
            }
            byte[] body = new byte[0];
            if (len > 0) {
                if (len > MAX_BODY) {
                    send(out, 413, "application/json; charset=utf-8",
                            bytes("{\"ok\":false,\"error\":\"请求体超过 8 MB\"}"), head, null);
                    return;
                }
                body = readFully(in, len);
            }

            String origin = headers.get("origin");
            String[] targetParts = target.split("\\?", 2);
            String path = percentDecode(targetParts[0]);
            String query = targetParts.length > 1 ? targetParts[1] : "";
            if (path.startsWith("/api/")) {
                // 写接口（POST/DELETE）只认本机 http 页面；读接口额外放行 null / file:// 来源，
                // 与 state_bridge.py do_POST/do_DELETE(write=True)、do_GET(write=False) 一致。
                // 写接口（POST/DELETE/OPTIONS，对齐 Python do_OPTIONS 的 _origin_ok(write=True)）只认本机 http 页面；
                // 读请求（GET/HEAD）额外放行 null / file:// 来源。
                boolean write = "POST".equals(method) || "DELETE".equals(method) || "OPTIONS".equals(method);
                if (!LoopbackPolicy.originAllowed(origin, write)) {
                    sendJson(out, 403, err("禁止跨站访问"), head, null);
                    return;
                }
                routeApi(method, path, query, body, out, head, origin);
            } else if (path.equals("/") || path.equals("/index.html")) {
                sendAsset(out, "app/index.html", head, origin);
            } else if (path.startsWith("/media/")) {
                sendCachedMedia(out, path.substring("/media/".length()), head, origin);
            } else if (path.startsWith("/assets/")) {
                sendAsset(out, "app" + path, head, origin);
            } else {
                send(out, 404, "text/plain; charset=utf-8", bytes("not found"), head, origin);
            }
        } catch (Exception e) {
            // 尽力而为回 500 JSON；out 已写过/已关闭时二次异常直接忽略，避免静默断连。
            try {
                String detail = e.getClass().getSimpleName();
                String msg = e.getMessage();
                if (msg != null && !msg.isEmpty()) detail = detail + ": " + msg;
                sendJson(out, 500, err("服务器内部错误：" + detail), false, null);
            } catch (Exception ignored) {
            }
        } finally {
            try {
                client.close();
            } catch (IOException ignored) {
            }
        }
    }

    /* ---------------- 静态资源 ---------------- */

    private void sendAsset(OutputStream out, String assetPath, boolean head, String origin) throws IOException {
        if (assetPath.contains("..") || assetPath.indexOf('\\') >= 0 || assetPath.indexOf('\0') >= 0) {
            send(out, 404, "text/plain; charset=utf-8", bytes("not found"), head, origin);
            return;
        }
        // uncompressed 资源可经 openFd 拿到长度；压缩资源拿不到长度时省略 Content-Length，
        // 靠 Connection: close 让客户端读到 EOF，整文件不再整包驻留堆内。
        Long length = assetLength(assetPath);
        InputStream in;
        try {
            in = assets.open(assetPath);
        } catch (IOException e) {
            send(out, 404, "text/plain; charset=utf-8", bytes("not found"), head, origin);
            return;
        }
        String mime = mimeOf(assetPath);
        String cache = (assetPath.startsWith("app/assets/seerapi/") || mime.startsWith("image/"))
            ? "public, max-age=86400" : "no-store";
        try {
            sendStream(out, 200, mime, in, length, head, origin, cache);
        } finally {
            close(in);
        }
    }

    /** 反射尝试 openFd 取未压缩资源长度；接口未暴露或资源被压缩时返回 null。 */
    private Long assetLength(String path) {
        try {
            Method m = assets.getClass().getMethod("openFd", String.class);
            Object fd = m.invoke(assets, path);
            if (fd == null) return null;
            try {
                Method g = fd.getClass().getMethod("getLength");
                Object v = g.invoke(fd);
                return v == null ? null : ((Number) v).longValue();
            } finally {
                if (fd instanceof java.io.Closeable) close((java.io.Closeable) fd);
            }
        } catch (Exception e) {
            return null;
        }
    }

    private String mimeOf(String path) {
        String lower = path.toLowerCase(Locale.ROOT);
        for (int i = 0; i < CT.length; i += 2) {
            if (lower.endsWith(CT[i])) return CT[i + 1];
        }
        return "application/octet-stream";
    }

    /* 更新精灵时把头像/立绘下载到本机私有目录，之后和包内素材一样走 127.0.0.1 本地读取，
       不再每次进页面都等外网 RTT（jsDelivr / 官方 H5 在新精灵上经常要慢上一两秒）。 */
    private void sendCachedMedia(OutputStream out, String rel, boolean head, String origin) throws IOException {
        // 与 media_cache.resolve_media_file 同口径：目录白名单 + 纯数字 id + .png，拒绝 ../、\、NUL 等变形
        if (rel == null || rel.isEmpty() || !MEDIA_REL.matcher(rel).matches()) {
            send(out, 404, "text/plain; charset=utf-8", bytes("not found"), head, origin);
            return;
        }
        File base = media.getCanonicalFile();
        File file = new File(base, rel).getCanonicalFile();
        if (!file.getPath().startsWith(base.getPath() + File.separator) || !file.isFile()) {
            send(out, 404, "text/plain; charset=utf-8", bytes("not found"), head, origin);
            return;
        }
        try (InputStream in = new FileInputStream(file)) {
            sendStream(out, 200, mimeOf(file.getName()), in, file.length(), head, origin, "no-cache");
        }
    }

    /* 白名单只放行本壳缓存目录对应的固定素材地址，大小写按 host/路径分段校验，
       文件名必须与请求 id 一致，且手动跟随重定向时每一跳都重新校验，杜绝外跳或串目录。 */
    private boolean allowedMediaUrl(String raw, String dir, String id) {
        if (raw == null || raw.isEmpty() || raw.length() > 600) return false;
        if (id == null || !id.matches("^\\d{1,12}$")) return false;
        try {
            URL u = new URL(raw);
            if (!"https".equalsIgnoreCase(u.getProtocol())) return false;
            if (u.getUserInfo() != null || (u.getPort() != -1 && u.getPort() != 443)) return false;
            String host = u.getHost() == null ? "" : u.getHost().toLowerCase(Locale.ROOT);
            String path = u.getPath() == null ? "" : u.getPath();
            for (String h : MEDIA_JSD_HOSTS) {
                if (h.equals(host)) {
                    String prefix = "/gh/SeerAPI/seer-unity-assets@";
                    String suffix = "/newseer/assets/art/ui/assets/" + dir + "/" + id + ".png";
                    if (!path.startsWith(prefix) || !path.endsWith(suffix)) return false;
                    if (path.length() <= prefix.length() + suffix.length()) return false;
                    String ref = path.substring(prefix.length(), path.length() - suffix.length());
                    return ref.matches("^[A-Za-z0-9._-]{1,80}$");
                }
            }
            if ("seerh5.61.com".equals(host)) {
                if ("pet/head".equals(dir)) return path.equals("/resource/assets/pet/head/" + id + ".png");
                if ("pet/body".equals(dir)) return path.equals("/resource/assets/fightResource/pet/" + id + ".png");
            }
        } catch (Exception ignored) {
        }
        return false;
    }

    private byte[] fetchMediaBytes(String raw, String dir, String id) {
        String current = raw;
        for (int hop = 0; hop < 4 && current != null; hop++) {
            if (!allowedMediaUrl(current, dir, id)) return null;
            HttpURLConnection conn = null;
            try {
                URL u = new URL(current);
                conn = (HttpURLConnection) u.openConnection();
                conn.setInstanceFollowRedirects(false);
                conn.setConnectTimeout(8000);
                conn.setReadTimeout(20000);
                conn.setRequestMethod("GET");
                conn.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android) SeerPeakMobile");
                conn.setRequestProperty("Accept", "image/png,image/webp,image/*;q=0.8");
                conn.setRequestProperty("Accept-Encoding", "identity");
                int code = conn.getResponseCode();
                if (code == 301 || code == 302 || code == 303 || code == 307 || code == 308) {
                    String loc = conn.getHeaderField("Location");
                    current = loc == null ? null : new URL(u, loc).toString();
                    continue;
                }
                if (code != 200) return null;
                String ct = conn.getContentType();
                if (ct != null && !ct.toLowerCase(Locale.ROOT).startsWith("image/")) return null;
                if (conn.getContentLength() > MAX_MEDIA_BYTES) return null;
                try (InputStream in = conn.getInputStream()) {
                    ByteArrayOutputStream buf = new ByteArrayOutputStream();
                    byte[] tmp = new byte[8192];
                    int n, total = 0;
                    while ((n = in.read(tmp)) > 0) {
                        total += n;
                        if (total > MAX_MEDIA_BYTES) return null;
                        buf.write(tmp, 0, n);
                    }
                    byte[] data = buf.toByteArray();
                    if (data.length < 16) return null;
                    // 完整 8 字节 PNG 魔数：89 50 4E 47 0D 0A 1A 0A，与 media_cache.py 对齐
                    boolean png = (data[0] & 0xFF) == 0x89
                            && (data[1] & 0xFF) == 'P' && (data[2] & 0xFF) == 'N' && (data[3] & 0xFF) == 'G'
                            && (data[4] & 0xFF) == 0x0D && (data[5] & 0xFF) == 0x0A
                            && (data[6] & 0xFF) == 0x1A && (data[7] & 0xFF) == 0x0A;
                    return png ? data : null;
                }
            } catch (Exception e) {
                return null;
            } finally {
                if (conn != null) conn.disconnect();
            }
        }
        return null;
    }

    private static boolean writeMediaAtomic(File target, byte[] data) {
        File parent = target.getParentFile();
        if (parent != null) parent.mkdirs();
        File tmp = new File(parent, target.getName() + "." + System.nanoTime() + ".tmp");
        try {
            try (FileOutputStream fo = new FileOutputStream(tmp)) {
                fo.write(data);
            }
            try {
                Files.move(tmp.toPath(), target.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
            } catch (IOException atomicFail) {
                Files.move(tmp.toPath(), target.toPath(), StandardCopyOption.REPLACE_EXISTING);
            }
            return target.isFile() && target.length() == data.length;
        } catch (IOException e) {
            tmp.delete();
            return false;
        }
    }

    /* ---------------- 接口 ---------------- */

    private void routeApi(String method, String path, String query, byte[] body, OutputStream out,
                          boolean head, String origin) throws IOException {
        try {
            // 未知方法（PUT/PATCH/TRACE 等）对齐 Python BaseHTTPRequestHandler 未实现方法的 501；
            // DELETE 在 Java 端没有独立分支（删除只走 POST -delete/ 路由），保持现状落到 404。
            if (!"GET".equals(method) && !"HEAD".equals(method) && !"POST".equals(method)
                    && !"OPTIONS".equals(method) && !"DELETE".equals(method)) {
                sendJson(out, 501, err("不支持的方法"), head, origin);
                return;
            }
            if ("OPTIONS".equals(method)) {
                send(out, 204, "text/plain", new byte[0], head, origin);
                return;
            }
            if (path.equals("/api/ping")) {
                JSONObject doc = new JSONObject();
                doc.put("ok", true);
                doc.put("build_id", buildId);
                doc.put("version", 3);
                doc.put("features", new JSONArray().put("peak-refresh").put("peak-refresh-json").put("systems-scan").put("lineups").put("official-spirits").put("warehouse-import").put("warehouse-clear").put("asset-cache"));
                sendJson(out, doc, head, origin);
                return;
            }
            if (path.equals("/api/asset-cache")) {
                if (!"POST".equals(method)) {
                    sendJson(out, 405, err("请使用 POST"), head, origin);
                    return;
                }
                JSONObject req;
                try {
                    req = parse(body);
                } catch (Exception e) {
                    sendJson(out, 400, err("请求格式错误"), head, origin);
                    return;
                }
                String dir = req.optString("dir", "").trim();
                String id = req.optString("id", "").trim();
                JSONArray urls = req.optJSONArray("urls");
                boolean dirOk = false;
                for (String d : MEDIA_DIRS) {
                    if (d.equals(dir)) {
                        dirOk = true;
                        break;
                    }
                }
                boolean force = req.optBoolean("force", false);
                if (!dirOk || !id.matches("^\\d{1,12}$")) {
                    sendJson(out, 400, err("参数无效"), head, origin);
                    return;
                }
                String webPath = "/media/" + dir + "/" + id + ".png";
                File target = new File(media, dir + File.separator + id + ".png");
                if (target.isFile() && target.length() > 0 && !force) {
                    JSONObject doc = new JSONObject();
                    doc.put("ok", true);
                    doc.put("path", webPath);
                    doc.put("cached", true);
                    sendJson(out, doc, head, origin);
                    return;
                }
                byte[] data = null;
                if (urls != null) {
                    for (int i = 0; i < urls.length() && data == null; i++) {
                        String u = urls.optString(i, "");
                        if (!allowedMediaUrl(u, dir, id)) continue;
                        data = fetchMediaBytes(u, dir, id);
                    }
                }
                if (data == null) {
                    sendJson(out, 502, err("图片下载失败"), head, origin);
                    return;
                }
                if (!writeMediaAtomic(target, data)) {
                    sendJson(out, 500, err("写入缓存失败"), head, origin);
                    return;
                }
                JSONObject doc = new JSONObject();
                doc.put("ok", true);
                doc.put("path", webPath);
                doc.put("bytes", data.length);
                sendJson(out, doc, head, origin);
                return;
            }
            if (path.equals("/api/warehouse/import")) {
                if (!"POST".equals(method)) {
                    sendJson(out, 405, err("请使用 POST"), head, origin);
                    return;
                }
                JSONObject req;
                try {
                    req = parse(body);
                } catch (Exception e) {
                    req = new JSONObject();
                }
                String account = req.optString("account", "").trim();
                String password = req.optString("password", "");
                if (account.isEmpty() || password.isEmpty()) {
                    sendJson(out, 400, err("请输入米米号和密码"), head, origin);
                    return;
                }
                if (account.length() > 32 || password.length() > 128) {
                    sendJson(out, 400, err("米米号或密码长度无效"), head, origin);
                    return;
                }
                if (!warehouseBusy.compareAndSet(false, true)) {
                    sendJson(out, 409, err("正在导入仓库，请稍候"), head, origin);
                    return;
                }
                try {
                    JSONObject doc;
                    try {
                        doc = OfficialWarehouse.fetchWarehouse(account, password);
                    } catch (IllegalArgumentException e) {
                        sendJson(out, 400, err(e.getMessage()), head, origin);
                        return;
                    } catch (Exception e) {
                        String reason = e.getMessage();
                        if (reason == null || reason.isEmpty()) reason = e.getClass().getSimpleName();
                        sendJson(out, 502, err("导入仓库失败：" + reason), head, origin);
                        return;
                    }
                    try {
                        writeJson(new File(state, "warehouse.json"), doc);
                    } catch (IOException e) {
                        String reason = e.getMessage();
                        if (reason == null || reason.isEmpty()) reason = e.getClass().getSimpleName();
                        sendJson(out, 500, err("保存仓库数据失败：" + reason), head, origin);
                        return;
                    }
                    doc.remove("pets");
                    doc.put("ok", true);
                    sendJson(out, doc, head, origin);
                } finally {
                    warehouseBusy.set(false);
                }
                return;
            }
            if (path.equals("/api/warehouse-clear")) {
                if (!"POST".equals(method)) {
                    sendJson(out, 405, err("请使用 POST"), head, origin);
                    return;
                }
                if (!warehouseBusy.compareAndSet(false, true)) {
                    sendJson(out, 409, err("正在导入仓库，请稍后再试"), head, origin);
                    return;
                }
                try {
                    File f = new File(state, "warehouse.json");
                    boolean exists = f.isFile();
                    boolean cleared = false;
                    if (exists) {
                        cleared = f.delete();
                        if (!cleared) {
                            sendJson(out, 500, err("清除仓库数据失败：" + f.getName()), head, origin);
                            return;
                        }
                    }
                    JSONObject res = new JSONObject();
                    res.put("ok", true);
                    res.put("cleared", cleared);
                    sendJson(out, res, head, origin);
                } finally {
                    warehouseBusy.set(false);
                }
                return;
            }
            if (path.equals("/api/official-spirits")) {
                if (!"POST".equals(method)) {
                    sendJson(out, 405, err("请使用 POST"), head, origin);
                    return;
                }
                if (!spiritUpdating.compareAndSet(false, true)) {
                    sendJson(out, 409, err("精灵数据正在更新，请稍候"), head, origin);
                    return;
                }
                try {
                    JSONObject req;
                    try {
                        req = parse(body);
                    } catch (Exception badBody) {
                        // 空 body / 坏 JSON 按 {} 处理，与 state_bridge.py 的 except ValueError 回退一致
                        req = new JSONObject();
                    }
                    JSONArray known = req.optJSONArray("known");
                    int minId = parseId(req.opt("min_id"), SPIRIT_ID_MIN);
                    int maxId = parseId(req.opt("max_id"), SPIRIT_ID_MAX);
                    if (minId < SPIRIT_ID_MIN) minId = SPIRIT_ID_MIN;
                    if (maxId < minId) maxId = SPIRIT_ID_MAX;
                    sendJson(out, officialPeak.refreshSpirits(known, minId, maxId), head, origin);
                } catch (Exception e) {
                    String reason = e.getMessage();
                    if (reason == null || reason.isEmpty()) reason = e.getClass().getSimpleName();
                    sendJson(out, 500, err("官方精灵数据更新失败：" + reason), head, origin);
                } finally {
                    spiritUpdating.set(false);
                }
                return;
            }
            if (path.equals("/api/peak-refresh")) {
                if (!"POST".equals(method)) {
                    sendJson(out, 405, err("请使用 POST"), head, origin);
                    return;
                }
                if (!peakRefreshing.compareAndSet(false, true)) {
                    sendJson(out, 409, err("巅峰池正在刷新，请稍候"), head, origin);
                    return;
                }
                try {
                    sendJson(out, officialPeak.refresh(), head, origin);
                } catch (Exception e) {
                    String reason = e.getMessage();
                    if (reason == null || reason.isEmpty()) reason = e.getClass().getSimpleName();
                    sendJson(out, 500, err("官方配置源获取失败：" + reason), head, origin);
                } finally {
                    peakRefreshing.set(false);
                }
                return;
            }
            if (path.equals("/api/rebuild")) {
                // 手机端没有重建链路：非 POST 按契约回 405；POST 仍保留原 400 文案。
                if (!"POST".equals(method)) {
                    sendJson(out, 405, err("请使用 POST"), head, origin);
                    return;
                }
                sendJson(out, 400, err("手机端没有重建链路，请在电脑上同步后再传数据"), head, origin);
                return;
            }
            if (path.equals("/api/systems")) {
                sendJson(out, 200, systemsPayload(), head, origin);
                return;
            }
            if (path.startsWith("/api/system-file/")) {
                String name = safeName(path.substring("/api/system-file/".length()));
                File f = new File(systems, name);
                if (!f.isFile()) {
                    sendJson(out, 404, err("没有这个体系文件"), head, origin);
                    return;
                }
                JSONObject doc = new JSONObject();
                doc.put("ok", true);
                doc.put("name", name);
                doc.put("text", readText(f));
                sendJson(out, doc, head, origin);
                return;
            }
            if (path.equals("/api/lineups")) {
                sendJson(out, lineupsPayload(), head, origin);
                return;
            }
            if (path.equals("/api/state/edits")) {
                if ("POST".equals(method)) {
                    JSONObject doc = parse(body);
                    if (isStalePage(doc, query)) {
                        sendJson(out, 409, err(STALE_PAGE_ERROR), head, origin);
                        return;
                    }
                    sendJson(out, writeEdits(doc), head, origin);
                } else {
                    sendJson(out, readEdits(), head, origin);
                }
                return;
            }
            if (path.startsWith("/api/state/")) {
                String name = safeState(path.substring("/api/state/".length()));
                File f = new File(state, name);
                if ("POST".equals(method)) {
                    JSONObject doc = parse(body);
                    if (isStalePage(doc, query)) {
                        sendJson(out, 409, err(STALE_PAGE_ERROR), head, origin);
                        return;
                    }
                    if (SPIRIT_UPDATES_NAME.equals(name)) {
                        // A1：锁必须覆盖「重读磁盘→合并→writeJson 落盘」全程，对齐 Python
                        // SPIRIT_UPDATES_MERGE_LOCK；synchronized 块在正常返回或异常抛出时由
                        // JVM 自动释放 monitor（等价 finally），写盘失败上抛外层 catch 不会死锁。
                        synchronized (spiritUpdatesLock) {
                            JSONObject base = null;
                            if (f.isFile()) {
                                try {
                                    Object parsed = new JSONObject(readText(f));
                                    if (parsed instanceof JSONObject) base = (JSONObject) parsed;
                                } catch (Exception ignored) {
                                    base = null;
                                }
                            }
                            JSONObject merged = base == null ? doc : mergeSpiritUpdates(base, doc);
                            writeJson(f, merged);
                        }
                    } else {
                        writeJson(f, doc);
                    }
                    JSONObject res = new JSONObject();
                    res.put("ok", true);
                    res.put("file", "state/" + name);
                    sendJson(out, res, head, origin);
                } else {
                    if (!f.isFile()) {
                        sendJson(out, 404, err("没有这个状态文件"), head, origin);
                        return;
                    }
                    String text = readText(f).trim();
                    Object parsed;
                    boolean isDict = false;
                    try {
                        parsed = new JSONObject(text);
                        isDict = true;
                    } catch (Exception e1) {
                        try {
                            parsed = new JSONArray(text);
                        } catch (Exception e2) {
                            parsed = parseScalar(text);
                        }
                    }
                    if (isDict) {
                        // JSON 对象原样返回，保持现状
                        send(out, 200, "application/json; charset=utf-8", bytes(readText(f)), head, origin);
                    } else {
                        // 数组/标量与 state_bridge.py:497 一致，包成 {"ok":true,"data":...}
                        JSONObject wrap = new JSONObject();
                        wrap.put("ok", true);
                        wrap.put("data", parsed);
                        sendJson(out, wrap, head, origin);
                    }
                }
                return;
            }
            if ("/api/lineups-index".equals(path) && "POST".equals(method)) {
                JSONObject doc = parse(body);
                if (isStalePage(doc, query)) {
                    sendJson(out, 409, err(STALE_PAGE_ERROR), head, origin);
                    return;
                }
                writeJson(new File(lineups, "_index.json"), doc);
                JSONObject res = new JSONObject();
                res.put("ok", true);
                res.put("file", "lineups/_index.json");
                sendJson(out, res, head, origin);
                return;
            }
            if (path.startsWith("/api/lineup-delete/") && "POST".equals(method)) {
                JSONObject doc = parseBodyOrEmpty(body);
                if (isStalePage(doc, query)) {
                    sendJson(out, 409, err(STALE_PAGE_ERROR), head, origin);
                    return;
                }
                File f = new File(lineups, safeName(path.substring("/api/lineup-delete/".length())));
                boolean deleted = f.isFile() && f.delete();
                JSONObject res = new JSONObject();
                res.put("ok", true);
                res.put("deleted", deleted);
                res.put("file", "lineups/" + f.getName());
                sendJson(out, res, head, origin);
                return;
            }
            if (path.startsWith("/api/lineup/")) {
                String name = safeName(path.substring("/api/lineup/".length()));
                File f = new File(lineups, name);
                if ("POST".equals(method)) {
                    JSONObject doc = parse(body);
                    if (isStalePage(doc, query)) {
                        sendJson(out, 409, err(STALE_PAGE_ERROR), head, origin);
                        return;
                    }
                    writeJson(f, doc);
                    JSONObject res = new JSONObject();
                    res.put("ok", true);
                    res.put("file", "lineups/" + name);
                    sendJson(out, res, head, origin);
                } else {
                    if (!f.isFile()) {
                        sendJson(out, 404, err("没有这个阵容文件"), head, origin);
                        return;
                    }
                    JSONObject res = new JSONObject();
                    res.put("ok", true);
                    res.put("name", name);
                    res.put("text", readText(f));
                    sendJson(out, res, head, origin);
                }
                return;
            }
            if (path.startsWith("/api/system-delete/") && "POST".equals(method)) {
                JSONObject doc = parseBodyOrEmpty(body);
                if (isStalePage(doc, query)) {
                    sendJson(out, 409, err(STALE_PAGE_ERROR), head, origin);
                    return;
                }
                File f = new File(systems, safeName(path.substring("/api/system-delete/".length())));
                boolean deleted = f.isFile() && f.delete();
                JSONObject res = new JSONObject();
                res.put("ok", true);
                res.put("deleted", deleted);
                res.put("file", "systems/" + f.getName());
                sendJson(out, res, head, origin);
                return;
            }
            if (path.startsWith("/api/system/") && "POST".equals(method)) {
                String name = safeName(path.substring("/api/system/".length()));
                JSONObject doc = parse(body);
                if (isStalePage(doc, query)) {
                    sendJson(out, 409, err(STALE_PAGE_ERROR), head, origin);
                    return;
                }
                writeJson(new File(systems, name), doc);
                JSONObject res = new JSONObject();
                res.put("ok", true);
                res.put("name", name);
                res.put("file", "systems/" + name);
                sendJson(out, res, head, origin);
                return;
            }
            sendJson(out, 404, err("not found"), head, origin);
        } catch (IllegalArgumentException e) {
            sendJson(out, 400, err(e.getMessage()), head, origin);
        } catch (Exception e) {
            sendJson(out, 500, err("写入失败：" + e.getMessage()), head, origin);
        }
    }

    private JSONObject systemsPayload() throws Exception {
        JSONArray items = new JSONArray();
        File[] files = systems.listFiles();
        if (files != null) {
            java.util.Arrays.sort(files, new Comparator<File>() {
                @Override
                public int compare(File a, File b) {
                    return a.getName().compareTo(b.getName());
                }
            });
            for (File f : files) {
                if (!f.getName().toLowerCase(Locale.ROOT).endsWith(".json")) continue;
                if (f.getName().equalsIgnoreCase("index.json")) continue;
                String key = "";
                String title = "";
                try {
                    JSONObject doc = new JSONObject(readText(f));
                    JSONObject sys = doc.optJSONObject("system");
                    if (sys == null) sys = doc;
                    key = sys.optString("key", "");
                    title = sys.optString("name", key);
                } catch (Exception ignored) {
                }
                JSONObject row = new JSONObject();
                row.put("name", f.getName());
                row.put("key", key);
                row.put("title", title);
                items.put(row);
            }
        }
        JSONObject doc = new JSONObject();
        doc.put("ok", true);
        doc.put("dir", "systems");
        doc.put("count", items.length());
        doc.put("items", items);
        return doc;
    }

    private JSONObject lineupsPayload() throws Exception {
        JSONArray teams = new JSONArray();
        JSONArray duplicates = new JSONArray();
        java.util.HashSet<String> seenIds = new java.util.HashSet<String>();
        File[] files = lineups.listFiles();
        if (files != null) {
            java.util.Arrays.sort(files, new Comparator<File>() {
                @Override
                public int compare(File a, File b) {
                    return a.getName().compareTo(b.getName());
                }
            });
            for (File f : files) {
                if (!f.getName().toLowerCase(Locale.ROOT).endsWith(".json")) continue;
                if (f.getName().equalsIgnoreCase("_index.json")) continue;
                try {
                    JSONObject doc = new JSONObject(readText(f));
                    String id = doc.optString("id", "");
                    if (id.isEmpty()) continue;
                    if (!seenIds.add(id)) duplicates.put(f.getName());
                    JSONObject row = new JSONObject();
                    row.put("id", id);
                    row.put("file", f.getName());
                    row.put("name", doc.optString("name", f.getName().replace(".json", "")));
                    row.put("slots", doc.optJSONArray("slots") == null ? new JSONArray() : doc.optJSONArray("slots"));
                    row.put("bench", doc.optJSONArray("bench") == null ? new JSONArray() : doc.optJSONArray("bench"));
                    row.put("updated_at", doc.optString("updated_at", ""));
                    teams.put(row);
                } catch (Exception ignored) {
                }
            }
        }
        JSONObject index = new JSONObject();
        File ip = new File(lineups, "_index.json");
        if (ip.isFile()) {
            try {
                JSONObject raw = new JSONObject(readText(ip));
                JSONArray order = new JSONArray();
                JSONArray rawOrder = raw.optJSONArray("order");
                if (rawOrder != null) {
                    for (int i = 0; i < rawOrder.length(); i++) order.put(String.valueOf(rawOrder.opt(i)));
                }
                index.put("order", order);
                index.put("selected", raw.optString("selected", ""));
            } catch (Exception ignored) {
                index = new JSONObject();
            }
        }
        JSONObject doc = new JSONObject();
        doc.put("ok", true);
        doc.put("dir", "lineups");
        doc.put("teams", teams);
        doc.put("index", index);
        doc.put("duplicates", duplicates);
        return doc;
    }

    /* ---------------- 编辑覆盖层 ---------------- */

    private Set<String> allowedEditFields() {
        Set<String> out = new LinkedHashSet<String>();
        File schema = new File(root, "catalog/editor_schema.json");
        if (schema.isFile()) {
            try {
                JSONArray fields = new JSONObject(readText(schema)).optJSONArray("fields");
                if (fields != null) {
                    for (int i = 0; i < fields.length(); i++) {
                        JSONObject item = fields.optJSONObject(i);
                        if (item == null) continue;
                        String key = item.optString("key", "");
                        if (validEditField(key)) out.add(key);
                    }
                }
            } catch (Exception ignored) {
            }
        }
        if (!out.isEmpty()) return out;
        for (String f : DEFAULT_EDIT_FIELDS) out.add(f);
        return out;
    }

    private JSONObject readEdits() throws Exception {
        Set<String> allowed = allowedEditFields();
        TreeMap<Long, JSONObject> merged = new TreeMap<Long, JSONObject>();
        long latest = 0L;
        File[] fields = edits.listFiles();
        if (fields != null) {
            for (File dir : fields) {
                if (!dir.isDirectory() || !allowed.contains(dir.getName())) continue;
                String field = dir.getName();
                File[] files = dir.listFiles();
                if (files == null) continue;
                for (File f : files) {
                    latest = Math.max(latest, f.lastModified());
                    if (!f.getName().endsWith(".json")) continue;
                    String stem = f.getName().substring(0, f.getName().length() - 5);
                    if (!isDigits(stem)) continue;
                    long id;
                    try {
                        id = Long.parseLong(stem);
                    } catch (NumberFormatException e) {
                        continue;
                    }
                    try {
                        JSONObject item = new JSONObject(readText(f));
                        Object val;
                        if (item.has(field)) val = item.get(field);
                        else if (item.has("value")) val = item.get("value");
                        else continue;
                        if (val == null || val == JSONObject.NULL) continue;
                        if ("skills".equals(field) && val instanceof JSONArray && ((JSONArray) val).length() == 0) continue;
                        String key = String.valueOf(id);
                        JSONObject row = merged.get(id);
                        if (row == null) {
                            row = new JSONObject();
                            row.put("key", key);
                            row.put("id", id);
                            merged.put(id, row);
                        }
                        row.put(field, val);
                    } catch (Exception ignored) {
                    }
                }
            }
        }
        JSONArray rows = new JSONArray();
        for (JSONObject row : merged.values()) rows.put(row);
        // 与 scripts/edits_store.py read_doc 同口径：取编辑目录最新文件 mtime，本机时区 ISO(秒)；
        // 无编辑文件时为空串。
        String generatedAt = "";
        if (latest > 0) {
            SimpleDateFormat fmt = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US);
            fmt.setTimeZone(TimeZone.getDefault());
            generatedAt = fmt.format(new Date(latest));
        }
        JSONObject doc = new JSONObject();
        doc.put("schema_version", "1.0");
        doc.put("generated_at", generatedAt);
        doc.put("edits", rows);
        return doc;
    }

    private JSONObject writeEdits(JSONObject body) throws Exception {
        Set<String> allowed = allowedEditFields();
        boolean replace = body.optBoolean("replace", false);
        Map<String, Object> desired = new HashMap<String, Object>();
        JSONArray rows = body.optJSONArray("edits");
        if (rows != null) {
            for (int i = 0; i < rows.length(); i++) {
                JSONObject row = rows.optJSONObject(i);
                if (row == null) continue;
                String key = editKeyOf(row.has("key") && !row.isNull("key") ? row.opt("key") : row.opt("id"));
                if (key == null) continue;
                collectDesiredRow(row, key, allowed, desired);
            }
        } else {
            JSONObject map = body.optJSONObject("edits");
            if (map != null) {
                Iterator<String> kit = map.keys();
                while (kit.hasNext()) {
                    String k = kit.next();
                    String key = editKeyOf(k);
                    JSONObject vals = map.optJSONObject(k);
                    if (key == null || vals == null) continue;
                    JSONObject row = new JSONObject(vals.toString());
                    row.put("id", Long.parseLong(key));
                    collectDesiredRow(row, key, allowed, desired);
                }
            }
        }
        int written = 0;
        for (Map.Entry<String, Object> e : desired.entrySet()) {
            String[] parts = e.getKey().split("\u0000", 2);
            File f = new File(new File(edits, parts[0]), parts[1] + ".json");
            Object oldVal = null;
            boolean haveOld = false;
            if (f.isFile()) {
                try {
                    JSONObject doc = new JSONObject(readText(f));
                    if (doc.has(parts[0])) { oldVal = doc.get(parts[0]); haveOld = true; }
                    else if (doc.has("value")) { oldVal = doc.get("value"); haveOld = true; }
                } catch (Exception ignored) {
                }
            }
            if (haveOld && sameJson(oldVal, e.getValue())) continue;
            writeJson(f, valuesOf(parts[0], parts[1], e.getValue()));
            written++;
        }
        int removed = 0;
        if (replace) {
            // 只清理白名单字段目录内的数字 id 文件，陌生字段目录与非标准文件一律不动。
            for (String field : allowed) {
                File dir = new File(edits, field);
                File[] files = dir.listFiles();
                if (files == null) continue;
                for (File f : files) {
                    if (!f.getName().endsWith(".json")) continue;
                    String stem = f.getName().substring(0, f.getName().length() - 5);
                    String key = editKeyOf(stem);
                    if (key == null) continue;
                    if (!desired.containsKey(field + "\u0000" + key)) {
                        if (f.delete()) removed++;
                    }
                }
            }
        }
        JSONObject res = new JSONObject();
        res.put("ok", true);
        res.put("written", written);
        res.put("removed", removed);
        res.put("files", desired.size());
        return res;
    }

    private void collectDesiredRow(JSONObject row, String key, Set<String> allowed,
                                   Map<String, Object> desired) {
        Iterator<String> it = row.keys();
        while (it.hasNext()) {
            String field = it.next();
            if ("key".equals(field) || "id".equals(field)) continue;
            if (!allowed.contains(field)) continue;
            Object v = row.opt(field);
            if (v == null) continue;
            desired.put(field + "\u0000" + key, v);
        }
    }

    private static String editKeyOf(Object raw) {
        if (raw == null || raw == JSONObject.NULL || raw instanceof Boolean) return null;
        String s = String.valueOf(raw).trim();
        if (!isDigits(s)) return null;
        try {
            return String.valueOf(Long.parseLong(s));
        } catch (NumberFormatException e) {
            return null;
        }
    }

    private static boolean sameJson(Object a, Object b) {
        if (a == b) return true;
        if (a == null || b == null) return false;
        if (a == JSONObject.NULL || b == JSONObject.NULL) return false;
        if (a instanceof Number && b instanceof Number) {
            return Double.compare(((Number) a).doubleValue(), ((Number) b).doubleValue()) == 0;
        }
        if (a instanceof JSONArray && b instanceof JSONArray) {
            JSONArray x = (JSONArray) a, y = (JSONArray) b;
            if (x.length() != y.length()) return false;
            for (int i = 0; i < x.length(); i++) {
                if (!sameJson(x.opt(i), y.opt(i))) return false;
            }
            return true;
        }
        if (a instanceof JSONObject && b instanceof JSONObject) {
            JSONObject x = (JSONObject) a, y = (JSONObject) b;
            if (x.length() != y.length()) return false;
            Iterator<String> it = x.keys();
            while (it.hasNext()) {
                String k = it.next();
                if (!y.has(k) || !sameJson(x.opt(k), y.opt(k))) return false;
            }
            return true;
        }
        return a.equals(b);
    }

    private JSONObject valuesOf(String field, String key, Object value) throws Exception {
        JSONObject item = new JSONObject();
        item.put("id", Long.parseLong(key));
        item.put(field, value == null ? JSONObject.NULL : value);
        return item;
    }

    /* ---------------- 工具 ---------------- */

    private static boolean validEditField(String field) {
        return field != null && !"system_keys".equals(field) && EDIT_FIELD.matcher(field).matches();
    }

    private static boolean isDigits(String s) {
        if (s.isEmpty()) return false;
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') return false;
        }
        return true;
    }

    // handle() 已对 URL path 做过一次 percentDecode，这里只做纯文件名校验，不再二次解码。
    private String safeName(String raw) {
        String name = raw == null ? "" : raw;
        if (name.contains("/") || name.contains("\\")) {
            throw new IllegalArgumentException("文件名不合法");
        }
        for (int i = 0; i < name.length(); i++) {
            if (name.charAt(i) < 32) throw new IllegalArgumentException("文件名不合法");
        }
        if (WINDOWS_ILLEGAL.matcher(name).find()) {
            throw new IllegalArgumentException("文件名不合法");
        }
        if (!name.equals(rstripSpacesDots(name))) {
            throw new IllegalArgumentException("文件名不合法");
        }
        if (!name.toLowerCase(Locale.ROOT).endsWith(".json")) name += ".json";
        if (name.length() > 140 || name.equals(".json") || name.equals("..json")) {
            throw new IllegalArgumentException("文件名不合法");
        }
        String stem = name.substring(0, name.length() - 5);
        // 与 Python safe_system_name 同口径：补 .json 之前的词干也按 Windows 规则去掉尾部空格/点后再比
        if (!stem.equals(rstripSpacesDots(stem))
            || RESERVED_DEVICES.contains(stem.toUpperCase(Locale.ROOT))) {
            throw new IllegalArgumentException("文件名不合法");
        }
        return name;
    }

    private static String rstripSpacesDots(String s) {
        int i = s.length();
        while (i > 0 && (s.charAt(i - 1) == ' ' || s.charAt(i - 1) == '.')) i--;
        return s.substring(0, i);
    }

    private String safeState(String raw) {
        String name = raw == null ? "" : raw;
        if (!name.matches("[A-Za-z0-9._-]{1,80}\\.json")) {
            throw new IllegalArgumentException("状态文件名不合法");
        }
        return name;
    }

    private JSONObject parse(byte[] body) throws Exception {
        if (body.length == 0) throw new IllegalArgumentException("请求体为空");
        Object parsed = new org.json.JSONTokener(new String(body, StandardCharsets.UTF_8)).nextValue();
        // 顶层必须是 JSON 对象；数组/标量/null 对齐 Python _body 的 dict 校验，抛 IAE 走 400 分支。
        if (!(parsed instanceof JSONObject)) throw new IllegalArgumentException("顶层必须是 JSON 对象");
        return (JSONObject) parsed;
    }

    /** 删除类 POST 允许空体或 `{}`：坏 JSON 按空对象处理，stamp 再从 query 回退取。 */
    private JSONObject parseBodyOrEmpty(byte[] body) {
        if (body == null || body.length == 0) return new JSONObject();
        try {
            Object parsed = new org.json.JSONTokener(new String(body, StandardCharsets.UTF_8)).nextValue();
            return parsed instanceof JSONObject ? (JSONObject) parsed : new JSONObject();
        } catch (Exception e) {
            return new JSONObject();
        }
    }

    /** 从请求 query 取单个参数（未出现返回 null），供空体删除请求回退带 stamp。 */
    private static String queryParam(String query, String key) {
        if (query == null || query.isEmpty()) return null;
        for (String pair : query.split("&")) {
            int eq = pair.indexOf('=');
            String k = eq > 0 ? pair.substring(0, eq) : pair;
            if (!key.equals(k)) continue;
            String v = eq > 0 ? pair.substring(eq + 1) : "";
            try {
                return URLDecoder.decode(v, "UTF-8");
            } catch (Exception e) {
                return v;
            }
        }
        return null;
    }

    /** 解析顶层 JSON 标量（字符串/数字/布尔/null）；解析失败按原始字符串处理。 */
    private static Object parseScalar(String text) {
        if (text == null || text.isEmpty()) return "";
        try {
            return new org.json.JSONTokener(text).nextValue();
        } catch (Exception e) {
            return text;
        }
    }

    /** 容错解析整数：数字与字符串数字都接受，空/坏值回退默认值，对齐 Python int() 的兼容口径。 */
    private static int parseId(Object raw, int fallback) {
        if (raw == null || raw == JSONObject.NULL) return fallback;
        try {
            if (raw instanceof Number) return ((Number) raw).intValue();
            String s = String.valueOf(raw).trim();
            if (s.isEmpty()) return fallback;
            return Integer.parseInt(s);
        } catch (NumberFormatException e) {
            return fallback;
        }
    }

    private void writeJson(File f, JSONObject doc) throws IOException {
        File parent = f.getParentFile();
        if (parent != null) parent.mkdirs();
        File tmp = new File(parent, f.getName() + "." + System.nanoTime() + ".tmp");
        FileOutputStream out = new FileOutputStream(tmp);
        try {
            String text;
            try {
                text = doc.toString(2);
            } catch (Exception e) {
                text = doc.toString();
            }
            out.write((text + "\n").getBytes(StandardCharsets.UTF_8));
            out.flush();
        } finally {
            close(out);
        }
        try {
            try {
                Files.move(tmp.toPath(), f.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
            } catch (IOException atomicFail) {
                Files.move(tmp.toPath(), f.toPath(), StandardCopyOption.REPLACE_EXISTING);
            }
        } catch (IOException e) {
            tmp.delete();
            throw new IOException("写入失败：" + f.getName(), e);
        }
    }

    private String readText(File f) throws IOException {
        FileInputStream in = new FileInputStream(f);
        try {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        } finally {
            close(in);
        }
    }

    /* ---------------- 旧标签页守卫（对齐 state_bridge.py _pop_page_stamp / _page_is_stale） ---------------- */

    /**
     * 从提交对象取走页面带来的 __build_id / __page_mtime（落盘对象不得残留这两个字段），再判定是否旧构建。
     * stamp 优先取 JSON body；body 为空（删除类 POST）时从 query `?__build_id=` 回退，query 永不落盘。
     * 当前 buildId > 0 时：仅接受 JSON 整数（非 Boolean、非浮点）或纯数字字符串 `^[0-9]+$`（溢出判无效），
     * 缺失/bool/float/其他字符串/不等于当前 buildId → 判旧；相等放行。
     * buildId == 0（manifest 缺 build_id 的极端情况）：Java 侧没有页面文件 mtime 可比，避免把全部保存拒死，
     * 直接放行（与 Python fallback 到 ENTRY_PATH mtime 比对的差异在此注明）。
     */
    private boolean isStalePage(JSONObject doc, String query) {
        Object stamp = doc == null ? null : doc.remove("__build_id");
        if (doc != null) doc.remove("__page_mtime");
        if (stamp == null || stamp == JSONObject.NULL) stamp = queryParam(query, "__build_id");
        if (buildId <= 0) return false;
        if (stamp == null || stamp == JSONObject.NULL) return true;
        if (stamp instanceof Boolean) return true;
        long submitted;
        if (stamp instanceof Number) {
            Number n = (Number) stamp;
            if (n instanceof Float || n instanceof Double) return true;
            submitted = n.longValue();
        } else {
            String s = String.valueOf(stamp).trim();
            if (!s.matches("[0-9]+")) return true;
            try {
                submitted = Long.parseLong(s);
            } catch (NumberFormatException overflow) {
                return true;
            }
        }
        return submitted != buildId;
    }

    /* ---------------- spirit_updates.json 服务端合并（对齐 scripts/state_merge.py） ---------------- */

    private static JSONObject mergeSpiritUpdates(JSONObject a, JSONObject b) throws JSONException {
        JSONObject out = new JSONObject();
        copyAll(a, out);
        copyAll(b, out);
        out.put("spirits", mergeSpiritMap(a.optJSONObject("spirits"), b.optJSONObject("spirits")));

        JSONObject ka = a.optJSONObject("knowledge");
        JSONObject kb = b.optJSONObject("knowledge");
        if (pythonTruthy(ka) || pythonTruthy(kb)) {
            out.put("knowledge", mergeKnowledge(ka == null ? new JSONObject() : ka,
                    kb == null ? new JSONObject() : kb));
        }
        JSONObject ma = a.optJSONObject("meta");
        JSONObject mb = b.optJSONObject("meta");
        if (pythonTruthy(ma) || pythonTruthy(mb)) {
            JSONObject m = new JSONObject();
            copyAll(ma == null ? new JSONObject() : ma, m);
            copyAll(mb == null ? new JSONObject() : mb, m);
            out.put("meta", m);
        }
        return out;
    }

    /** spirits：按 key 合并；同 key 记录取 updated_at 较新者，相等/缺失偏 incoming；incoming 假值不覆盖。 */
    private static JSONObject mergeSpiritMap(JSONObject ka, JSONObject kb) throws JSONException {
        JSONObject out = ka == null ? new JSONObject() : new JSONObject(ka.toString());
        if (kb == null) return out;
        for (String k : keySet(kb)) {
            Object inc = kb.opt(k);
            if (!pythonTruthy(inc)) continue;
            Object cur = out.opt(k);
            if (cur == null || recordTime(inc) >= recordTime(cur)) out.put(k, inc);
        }
        return out;
    }

    /** knowledge：element_types 保序去重并集；term_owners 每词 id 列表去重并集 str 化；其余对象浅合并。 */
    private static JSONObject mergeKnowledge(JSONObject ka, JSONObject kb) throws JSONException {
        JSONObject kn = new JSONObject();
        LinkedHashSet<String> keys = new LinkedHashSet<String>();
        keys.addAll(keySet(ka));
        for (String k : keySet(kb)) if (!keys.contains(k)) keys.add(k);
        for (String key : keys) {
            Object va = ka.opt(key);
            Object vb = kb.opt(key);
            if ("element_types".equals(key)) {
                JSONArray arr = new JSONArray();
                addUnionIds(arr, va);
                addUnionIds(arr, vb);
                kn.put(key, arr);
            } else if ("term_owners".equals(key)) {
                kn.put(key, mergeOwners(va, vb));
            } else if (va instanceof JSONObject && vb instanceof JSONObject) {
                JSONObject d = new JSONObject(va.toString());
                copyAll((JSONObject) vb, d);
                kn.put(key, d);
            } else {
                kn.put(key, vb != null && vb != JSONObject.NULL ? vb : va);
            }
        }
        return kn;
    }

    private static JSONObject mergeOwners(Object va, Object vb) throws JSONException {
        JSONObject ka = va instanceof JSONObject ? (JSONObject) va : new JSONObject();
        JSONObject kb = vb instanceof JSONObject ? (JSONObject) vb : new JSONObject();
        JSONObject out = new JSONObject();
        LinkedHashSet<String> keys = new LinkedHashSet<String>();
        keys.addAll(keySet(ka));
        for (String k : keySet(kb)) if (!keys.contains(k)) keys.add(k);
        for (String name : keys) {
            JSONArray arr = new JSONArray();
            addUnionIds(arr, ka.opt(name));
            addUnionIds(arr, kb.opt(name));
            out.put(name, arr);
        }
        return out;
    }

    /**
     * 并集元素口径对齐 Python state_merge：跳过 null/None；其余 str(v) 后空串才跳过，
     * 保留 "0"、"False" 等非空形态；Boolean 按 Python str() 首字母大写（True/False），
     * 数字 1→"1"、0→"0"、1.0→"1.0"；base 先、incoming 后，去重保序。element_types 与 term_owners 共用。
     */
    private static void addUnionIds(JSONArray arr, Object src) {
        if (!(src instanceof JSONArray)) return;
        JSONArray list = (JSONArray) src;
        for (int i = 0; i < list.length(); i++) {
            Object v = list.opt(i);
            if (v == null || v == JSONObject.NULL) continue;
            String sv;
            if (v instanceof Boolean) {
                sv = (Boolean) v ? "True" : "False";
            } else {
                sv = String.valueOf(v);
            }
            if (sv.isEmpty() || arrayContains(arr, sv)) continue;
            arr.put(sv);
        }
    }

    private static boolean arrayContains(JSONArray arr, String v) {
        for (int i = 0; i < arr.length(); i++) if (v.equals(arr.optString(i))) return true;
        return false;
    }

    private static void copyAll(JSONObject src, JSONObject dst) throws JSONException {
        if (src == null) return;
        for (String k : keySet(src)) dst.put(k, src.opt(k));
    }

    private static Set<String> keySet(JSONObject o) {
        Set<String> s = new LinkedHashSet<String>();
        if (o != null) {
            Iterator<String> it = o.keys();
            while (it.hasNext()) s.add(it.next());
        }
        return s;
    }

    private static double recordTime(Object obj) {
        return obj instanceof JSONObject ? timeOf(((JSONObject) obj).opt("updated_at")) : 0.0;
    }

    private static double timeOf(Object value) {
        if (value == null || value == JSONObject.NULL) return 0.0;
        String s = String.valueOf(value).trim();
        if (s.isEmpty()) return 0.0;
        return parseIsoEpoch(s);
    }

    /**
     * 解析 ISO8601 时间戳为 epoch 秒；非法/空/非字符串返回 0.0，对齐 Python
     * scripts/state_merge.py::_time_of（datetime.fromisoformat 失败口径）。
     * minSdk 24 无 java.time，沿用 SimpleDateFormat，每次解析新建实例（线程安全）。
     * 带偏移的模式按 UTC 解析；naive（无时区）模式按本机时区；date-only 取本机零点。
     * 精度差异：Java 只保留毫秒，Python 含微秒；合并比较 `recordTime(inc) >= recordTime(cur)`，
     * 亚毫秒差 Java 不可见，相等时偏 incoming，两端 tie-break 一致。
     */
    private static double parseIsoEpoch(String s) {
        if (s == null) return 0.0;
        String t = s.trim();
        if (t.isEmpty()) return 0.0;
        // 小写 z 拒绝（Python fromisoformat 不接受小写 z）
        if (t.charAt(t.length() - 1) == 'z') return 0.0;
        // 尾 Z → +00:00；偏移 +0800 / +08:00 归一为 +08:00
        if (t.charAt(t.length() - 1) == 'Z') {
            t = t.substring(0, t.length() - 1) + "+00:00";
        } else {
            t = t.replaceAll("([+-])(\\d{2}):?(\\d{2})$", "$1$2:$3");
        }
        // 小数秒任意位截到 3 位毫秒，不足补 0
        t = normalizeFraction(t);
        String[] offsetPatterns = {
                "yyyy-MM-dd'T'HH:mm:ss.SSSXXX",
                "yyyy-MM-dd'T'HH:mm:ssXXX",
                "yyyy-MM-dd HH:mm:ss.SSSXXX",
                "yyyy-MM-dd HH:mm:ssXXX",
        };
        String[] localPatterns = {
                "yyyy-MM-dd'T'HH:mm:ss.SSS",
                "yyyy-MM-dd'T'HH:mm:ss",
                "yyyy-MM-dd HH:mm:ss.SSS",
                "yyyy-MM-dd HH:mm:ss",
                "yyyy-MM-dd",
        };
        for (String p : offsetPatterns) {
            SimpleDateFormat f = new SimpleDateFormat(p, Locale.US);
            f.setLenient(false);
            f.setTimeZone(TimeZone.getTimeZone("UTC"));
            try {
                return f.parse(t).getTime() / 1000.0;
            } catch (Exception ignored) {
            }
        }
        for (String p : localPatterns) {
            SimpleDateFormat f = new SimpleDateFormat(p, Locale.US);
            f.setLenient(false);
            f.setTimeZone(TimeZone.getDefault());
            try {
                return f.parse(t).getTime() / 1000.0;
            } catch (Exception ignored) {
            }
        }
        return 0.0;
    }

    /** 把 `.` 后的小数秒段截/补到 3 位毫秒；无小数秒原样返回。 */
    private static String normalizeFraction(String t) {
        int dot = t.indexOf('.');
        if (dot < 0) return t;
        int i = dot + 1;
        int start = i;
        while (i < t.length() && t.charAt(i) >= '0' && t.charAt(i) <= '9') i++;
        String frac = t.substring(start, i);
        if (frac.isEmpty()) return t;
        String ms = (frac + "000").substring(0, 3);
        return t.substring(0, dot + 1) + ms + t.substring(i);
    }

    /** Python 真值口径：None / null / False / 0 / 空串 / 空 dict·list 为假，其余为真。 */
    private static boolean pythonTruthy(Object v) {
        if (v == null || v == JSONObject.NULL) return false;
        if (v instanceof Boolean) return (Boolean) v;
        if (v instanceof Number) return ((Number) v).doubleValue() != 0.0;
        if (v instanceof String) return !((String) v).isEmpty();
        if (v instanceof JSONObject) return ((JSONObject) v).length() > 0;
        if (v instanceof JSONArray) return ((JSONArray) v).length() > 0;
        return true;
    }

    private static byte[] bytes(String s) {
        return s.getBytes(StandardCharsets.UTF_8);
    }

    private JSONObject err(String message) {
        JSONObject doc = new JSONObject();
        try {
            doc.put("ok", false);
            doc.put("error", message);
        } catch (Exception ignored) {
        }
        return doc;
    }

    private void sendJson(OutputStream out, JSONObject doc, boolean head, String origin) throws IOException {
        sendJson(out, 200, doc, head, origin);
    }

    private void sendJson(OutputStream out, int code, JSONObject doc, boolean head, String origin) throws IOException {
        send(out, code, "application/json; charset=utf-8", bytes(doc.toString()), head, origin);
    }

    private void send(OutputStream out, int code, String type, byte[] body, boolean head, String origin) throws IOException {
        send(out, code, type, body, head, origin, "no-store");
    }

    /**
     * 流式发送：长度已知时给 Content-Length 分块 copy；长度未知时省略 Content-Length，
     * 靠 Connection: close 让客户端读到 EOF。HEAD 只发响应头不发体，大文件不整包驻留堆内。
     */
    private void sendStream(OutputStream out, int code, String type, InputStream in, Long length,
                            boolean head, String origin, String cacheControl) throws IOException {
        StringBuilder sb = new StringBuilder();
        sb.append("HTTP/1.1 ").append(code).append(' ').append(reason(code)).append("\r\n");
        sb.append("Content-Type: ").append(type).append("\r\n");
        if (length != null && length >= 0) sb.append("Content-Length: ").append(length).append("\r\n");
        sb.append("Cache-Control: ").append(cacheControl).append("\r\n");
        sb.append("X-Content-Type-Options: nosniff\r\n");
        sb.append("Connection: close\r\n");
        String cors = LoopbackPolicy.corsOrigin(origin);
        if (cors != null) {
            sb.append("Access-Control-Allow-Origin: ").append(cors).append("\r\n");
            sb.append("Vary: Origin\r\n");
            sb.append("Access-Control-Allow-Methods: GET, POST, DELETE, OPTIONS\r\n");
            sb.append("Access-Control-Allow-Headers: Content-Type\r\n");
            // 与 Python end_headers 对齐：回显 CORS 时附带 PNA 头（私有网络访问探测）。
            sb.append("Access-Control-Allow-Private-Network: true\r\n");
        }
        sb.append("\r\n");
        out.write(bytes(sb.toString()));
        if (!head) {
            byte[] tmp = new byte[8192];
            int n;
            while ((n = in.read(tmp)) > 0) out.write(tmp, 0, n);
        }
        out.flush();
    }

    private void send(OutputStream out, int code, String type, byte[] body, boolean head, String origin, String cacheControl) throws IOException {
        StringBuilder sb = new StringBuilder();
        sb.append("HTTP/1.1 ").append(code).append(' ').append(reason(code)).append("\r\n");
        sb.append("Content-Type: ").append(type).append("\r\n");
        sb.append("Content-Length: ").append(body.length).append("\r\n");
        sb.append("Cache-Control: ").append(cacheControl).append("\r\n");
        sb.append("X-Content-Type-Options: nosniff\r\n");
        sb.append("Connection: close\r\n");
        String cors = LoopbackPolicy.corsOrigin(origin);
        if (cors != null) {
            sb.append("Access-Control-Allow-Origin: ").append(cors).append("\r\n");
            sb.append("Vary: Origin\r\n");
            sb.append("Access-Control-Allow-Methods: GET, POST, DELETE, OPTIONS\r\n");
            sb.append("Access-Control-Allow-Headers: Content-Type\r\n");
            // 与 Python end_headers 对齐：回显 CORS 时附带 PNA 头（私有网络访问探测）。
            sb.append("Access-Control-Allow-Private-Network: true\r\n");
        }
        sb.append("\r\n");
        out.write(bytes(sb.toString()));
        if (!head && body.length > 0) out.write(body);
        out.flush();
    }

    private static String reason(int code) {
        switch (code) {
            case 200: return "OK";
            case 204: return "No Content";
            case 400: return "Bad Request";
            case 403: return "Forbidden";
            case 404: return "Not Found";
            case 409: return "Conflict";
            case 413: return "Payload Too Large";
            case 500: return "Internal Server Error";
            case 501: return "Not Implemented";
            case 502: return "Bad Gateway";
            default: return "OK";
        }
    }

    private static String readLine(InputStream in) throws IOException {
        ByteArrayOutputStream buf = new ByteArrayOutputStream();
        int c;
        while ((c = in.read()) != -1) {
            if (c == '\n') break;
            if (c != '\r') buf.write(c);
            if (buf.size() > 8192) break;
        }
        if (c == -1 && buf.size() == 0) return null;
        return new String(buf.toByteArray(), StandardCharsets.ISO_8859_1);
    }

    private static byte[] readFully(InputStream in, int len) throws IOException {
        byte[] buf = new byte[len];
        int off = 0;
        while (off < len) {
            int n = in.read(buf, off, len - off);
            if (n < 0) break;
            off += n;
        }
        if (off == len) return buf;
        byte[] cut = new byte[off];
        System.arraycopy(buf, 0, cut, 0, off);
        return cut;
    }

    private static String percentDecode(String raw) {
        try {
            // URLDecoder 会把 + 当空格；路径里没有 +，但文件名可能有，先转义
            return URLDecoder.decode(raw.replace("+", "%2B"), "UTF-8");
        } catch (Exception e) {
            return raw;
        }
    }

    private static void close(java.io.Closeable c) {
        if (c != null) {
            try {
                c.close();
            } catch (IOException ignored) {
            }
        }
    }
}
