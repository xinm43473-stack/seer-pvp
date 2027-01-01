package com.seerpeak.mobile;

import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.Collections;
import java.util.Comparator;
import java.util.Date;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TimeZone;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 从官方 Unity CDN 直接读取当前巅峰池配置（不依赖 SeerAPI）。
 *
 * <p>链路：
 * PackageManifest_ConfigPackage.version -> PackageManifest_ConfigPackage_&lt;version&gt;.bytes
 * -> ConfigPackage 资源包（UnityFS + LZ4 + SerializedFile v22）-> TextAsset
 * pvp_ban / pvp_ban_expert / pvpCostMode_cost。
 *
 * <p>只返回原始池数据（ids / period / source），精灵名由页面按本地库补全。
 */
public final class OfficialPeak {

    // 与 scripts/site_config.py OFFICIAL_CDN_BASE 同步，值必须一致，改动请双端核对。
    private static final String CDN_BASE = "https://newseer.61.com/Assets/StandaloneWindows64/ConfigPackage/";
    private static final String TAG = "SeerOfficialPeak";
    private static final String USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            + "(KHTML, like Gecko) Chrome/120.0 Safari/537.36";
    private static final String[] TEXT_ASSETS = {"pvp_ban", "pvp_ban_expert", "pvpCostMode_cost"};
    private static final String[] COST_ORDER = {"6", "10", "20", "35"};
    private static final TimeZone TZ_CN = TimeZone.getTimeZone("GMT+08:00");
    private static final Pattern SUBKEY_DATE = Pattern.compile("20\\d{6}");

    private final File cacheDir;

    public OfficialPeak(File cacheDir) {
        this.cacheDir = cacheDir;
    }

    /* ---------------- 总入口 ---------------- */

    public JSONObject refresh() throws Exception {
        String version = fetchVersion();
        if (!version.matches("\\d{8,20}")) {
            throw new IOException("官方版本号格式异常：" + version);
        }
        long stamp = System.currentTimeMillis();
        String manifestUrl = CDN_BASE + "PackageManifest_ConfigPackage_" + version + ".bytes?t=" + stamp;
        byte[] manifest = httpGet(manifestUrl, 30000, 3);
        String hash = parseManifestHash(manifest, "pgame_configs_bytes");
        if (hash == null || !hash.matches("[0-9a-fA-F]{16,128}")) {
            throw new IOException("官方清单里的 FileHash 异常：" + hash);
        }
        hash = hash.toLowerCase(Locale.ROOT);
        String cacheKey = version + "\n" + hash + "\n";
        byte[] bundle = loadCached(cacheKey);
        boolean fromCache = bundle != null;
        if (bundle == null) {
            bundle = downloadBundle(hash);
        }
        try {
            return parseBundle(bundle, version, hash);
        } catch (Exception first) {
            if (!fromCache) throw first;
            // 缓存包损坏：删除后重新下载一次
            deleteCache();
            bundle = downloadBundle(hash);
            saveCache(cacheKey, bundle);
            return parseBundle(bundle, version, hash);
        }
    }

    private byte[] downloadBundle(String hash) throws Exception {
        long stamp = System.currentTimeMillis();
        byte[] bundle = httpGet(CDN_BASE + hash + "?t=" + stamp, 120000, 3);
        if (!startsWith(bundle, "UnityFS\u0000")) {
            throw new IOException("官方配置包不是有效的 UnityFS 文件");
        }
        return bundle;
    }

    private String fetchVersion() throws Exception {
        long stamp = System.currentTimeMillis();
        byte[] raw = httpGet(CDN_BASE + "PackageManifest_ConfigPackage.version?t=" + stamp, 15000, 3);
        String text = new String(raw, StandardCharsets.UTF_8).trim();
        if (text.startsWith("\uFEFF")) text = text.substring(1).trim();
        return text;
    }

    /* ---------------- 缓存 ---------------- */

    private File bundleFile() {
        return new File(cacheDir, "official_config.bundle");
    }

    private File metaFile() {
        return new File(cacheDir, "official_config.meta");
    }

    private byte[] loadCached(String key) {
        try {
            File meta = metaFile();
            File bf = bundleFile();
            if (!meta.isFile() || !bf.isFile()) return null;
            String saved = new String(readAll(new FileInputStream(meta)), StandardCharsets.UTF_8);
            if (!saved.equals(key)) return null;
            byte[] data = readAll(new FileInputStream(bf));
            if (data.length < 32 || !startsWith(data, "UnityFS\u0000")) return null;
            return data;
        } catch (Exception e) {
            return null;
        }
    }

    private void saveCache(String key, byte[] bundle) {
        File target = bundleFile();
        File metaTarget = metaFile();
        try {
            cacheDir.mkdirs();
            // bundle：tmp + 原子 move（ATOMIC_MOVE 失败回退 REPLACE_EXISTING，与 LocalServer.writeJson 同口径）
            File tmp = new File(cacheDir, "official_config.bundle." + System.nanoTime() + ".tmp");
            FileOutputStream out = new FileOutputStream(tmp);
            try {
                out.write(bundle);
                out.flush();
            } finally {
                out.close();
            }
            try {
                try {
                    Files.move(tmp.toPath(), target.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
                } catch (IOException atomicFail) {
                    Files.move(tmp.toPath(), target.toPath(), StandardCopyOption.REPLACE_EXISTING);
                }
            } catch (IOException e) {
                tmp.delete();
                Log.w(TAG, "bundle 缓存落盘失败", e);
                return;
            }
            // meta：同样 tmp + 原子 move；meta 写失败时回滚已落 bundle，避免 meta 缺失下读到旧包
            File metaTmp = new File(cacheDir, "official_config.meta." + System.nanoTime() + ".tmp");
            FileOutputStream mo = new FileOutputStream(metaTmp);
            try {
                mo.write(key.getBytes(StandardCharsets.UTF_8));
                mo.flush();
            } finally {
                mo.close();
            }
            try {
                try {
                    Files.move(metaTmp.toPath(), metaTarget.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
                } catch (IOException atomicFail) {
                    Files.move(metaTmp.toPath(), metaTarget.toPath(), StandardCopyOption.REPLACE_EXISTING);
                }
            } catch (IOException e) {
                metaTmp.delete();
                target.delete();
                Log.w(TAG, "meta 缓存落盘失败，已回滚 bundle", e);
            }
        } catch (Exception e) {
            // 宽 catch 不再静默吞异常：留一条警告日志，缓存未命中时下一次会重新下载
            Log.w(TAG, "保存官方缓存失败", e);
        }
    }

    private void deleteCache() {
        try {
            bundleFile().delete();
            metaFile().delete();
        } catch (Exception ignored) {
        }
    }

    /* ---------------- HTTP ---------------- */

    private static byte[] httpGet(String url, int readTimeoutMs, int retry) throws IOException {
        IOException last = null;
        for (int attempt = 0; attempt < retry; attempt++) {
            HttpURLConnection conn = null;
            try {
                URL u = new URL(url);
                conn = (HttpURLConnection) u.openConnection();
                conn.setInstanceFollowRedirects(true);
                conn.setConnectTimeout(15000);
                conn.setReadTimeout(readTimeoutMs);
                conn.setRequestMethod("GET");
                conn.setRequestProperty("User-Agent", USER_AGENT);
                conn.setRequestProperty("Accept-Encoding", "identity");
                conn.setRequestProperty("Cache-Control", "no-cache");
                int code = conn.getResponseCode();
                if (code != 200) {
                    throw new IOException("HTTP " + code);
                }
                InputStream in = conn.getInputStream();
                try {
                    return readAll(in);
                } finally {
                    in.close();
                }
            } catch (IOException e) {
                last = e;
                if (attempt < retry - 1) {
                    try {
                        Thread.sleep(1200L * (attempt + 1));
                    } catch (InterruptedException ignored) {
                        Thread.currentThread().interrupt();
                    }
                }
            } finally {
                if (conn != null) conn.disconnect();
            }
        }
        throw last != null ? last : new IOException("下载失败");
    }

    private static byte[] readAll(InputStream in) throws IOException {
        try {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[16384];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            return out.toByteArray();
        } finally {
            in.close();
        }
    }

    private static boolean startsWith(byte[] data, String text) {
        byte[] head = text.getBytes(StandardCharsets.UTF_8);
        if (data == null || data.length < head.length) return false;
        for (int i = 0; i < head.length; i++) {
            if (data[i] != head[i]) return false;
        }
        return true;
    }

    /* ---------------- 清单解析 ---------------- */

    private static final class Cur {
        final byte[] d;
        int p;
        final int end;

        Cur(byte[] d) {
            this.d = d;
            this.p = 0;
            this.end = d.length;
        }

        Cur(byte[] d, int p, int end) {
            this.d = d;
            this.p = p;
            this.end = end;
        }

        void need(int n) throws IOException {
            if (n < 0 || p + n > end || p + n < p) throw new IOException("数据被截断");
        }

        int u8() throws IOException {
            need(1);
            return d[p++] & 0xff;
        }

        void skip(int n) throws IOException {
            need(n);
            p += n;
        }

        int u16le() throws IOException {
            need(2);
            int v = (d[p] & 0xff) | ((d[p + 1] & 0xff) << 8);
            p += 2;
            return v;
        }

        int u16be() throws IOException {
            need(2);
            int v = ((d[p] & 0xff) << 8) | (d[p + 1] & 0xff);
            p += 2;
            return v;
        }

        int i32le() throws IOException {
            need(4);
            int v = (d[p] & 0xff) | ((d[p + 1] & 0xff) << 8)
                    | ((d[p + 2] & 0xff) << 16) | ((d[p + 3] & 0xff) << 24);
            p += 4;
            return v;
        }

        long u32le() throws IOException {
            return i32le() & 0xffffffffL;
        }

        long i64le() throws IOException {
            long lo = u32le();
            long hi = u32le();
            return lo | (hi << 32);
        }

        int i32be() throws IOException {
            need(4);
            int v = ((d[p] & 0xff) << 24) | ((d[p + 1] & 0xff) << 16)
                    | ((d[p + 2] & 0xff) << 8) | (d[p + 3] & 0xff);
            p += 4;
            return v;
        }

        long u32be() throws IOException {
            return i32be() & 0xffffffffL;
        }

        long i64be() throws IOException {
            long hi = u32be();
            long lo = u32be();
            return (hi << 32) | lo;
        }

        String cstr() throws IOException {
            int start = p;
            while (p < end && d[p] != 0) p++;
            if (p >= end) throw new IOException("字符串未结束");
            String s = new String(d, start, p - start, StandardCharsets.UTF_8);
            p++;
            return s;
        }

        String textU16() throws IOException {
            int n = u16le();
            need(n);
            String s = new String(d, p, n, StandardCharsets.UTF_8);
            p += n;
            return s;
        }
    }

    private static int compareVersion(int[] a, int[] b) {
        int n = Math.max(a.length, b.length);
        for (int i = 0; i < n; i++) {
            int x = i < a.length ? a[i] : 0;
            int y = i < b.length ? b[i] : 0;
            if (x != y) return x < y ? -1 : 1;
        }
        return 0;
    }

    private static int[] parseVer(String text) throws IOException {
        try {
            String[] parts = text.split("\\.");
            int[] v = new int[parts.length];
            for (int i = 0; i < parts.length; i++) v[i] = Integer.parseInt(parts[i].trim());
            return v;
        } catch (Exception e) {
            throw new IOException("官方清单版本号无法解析：" + text);
        }
    }

    private static String parseManifestHash(byte[] data, String target) throws IOException {
        if (data == null || data.length < 32 || data[0] != 'O' || data[1] != 'O'
                || data[2] != 'Y' || data[3] != 0) {
            throw new IOException("官方清单格式异常（缺少 OOY 头）");
        }
        Cur head = new Cur(data);
        head.p = 4;
        String verText = head.textU16();
        int[] ver = parseVer(verText);
        boolean newer = compareVersion(ver, new int[]{1, 4, 17}) >= 0;
        head.u8();   // EnableAddressable
        if (newer) {
            head.u8();   // LocationToLower
            head.u8();   // IncludeAssetGUID
        }
        head.i32le();   // OutputNameType
        head.textU16(); // PackageName
        head.textU16(); // PackageVersion
        int assetCount = head.i32le();
        if (assetCount < 0 || assetCount > 1000000) throw new IOException("清单资源数量异常：" + assetCount);

        IOException lastErr = null;
        for (int mode = 0; mode < 2; mode++) {
            try {
                Cur c = new Cur(data, head.p, data.length);
                for (int i = 0; i < assetCount; i++) {
                    if (mode == 0) {
                        // Newseer 线上清单：AssetPath + 6 字节附加字段
                        c.textU16();
                        c.skip(6);
                    } else {
                        // 标准 YooAsset：Address / AssetPath / GUID / Tags / BundleID / DependIDs
                        c.textU16();
                        c.textU16();
                        if (newer) c.textU16();
                        int tagCount = c.i32le();
                        if (tagCount < 0 || tagCount > 100000) throw new IOException("清单标签数量异常");
                        for (int j = 0; j < tagCount; j++) c.textU16();
                        c.i32le();
                        int depCount = c.i32le();
                        if (depCount < 0 || depCount > 100000) throw new IOException("清单依赖数量异常");
                        c.skip(depCount * 4);
                    }
                }
                int bundleCount = c.i32le();
                if (bundleCount < 0 || bundleCount > 100000) throw new IOException("清单包数量异常：" + bundleCount);
                boolean newerThan151 = compareVersion(ver, new int[]{1, 5, 1}) > 0;
                for (int i = 0; i < bundleCount; i++) {
                    String name = c.textU16();
                    if (newerThan151) c.u32le(); // UnityCRC
                    String hash = c.textU16();
                    if (target.equals(name)) return hash;
                    c.textU16(); // FileCRC
                    c.skip(8);   // FileSize
                    c.u8();      // IsRawFile
                    c.u8();      // LoadMethod
                    int refCount = c.i32le();
                    if (refCount < 0 || refCount > 100000) throw new IOException("清单引用数量异常");
                    c.skip(refCount * 4);
                }
                throw new IOException("官方清单里找不到 " + target);
            } catch (IOException e) {
                lastErr = e;
            }
        }
        throw lastErr != null ? lastErr : new IOException("无法解析官方清单的资产列表");
    }

    /* ---------------- UnityFS 解包 ---------------- */

    private static final class Block {
        final int usize;
        final int csize;
        final int flags;

        Block(int usize, int csize, int flags) {
            this.usize = usize;
            this.csize = csize;
            this.flags = flags;
        }
    }

    private static final class Node {
        final long offset;
        final long size;

        Node(long offset, long size) {
            this.offset = offset;
            this.size = size;
        }
    }

    private static final class BundleStream {
        final byte[] data;
        final List<Node> nodes;

        BundleStream(byte[] data, List<Node> nodes) {
            this.data = data;
            this.nodes = nodes;
        }
    }

    private static BundleStream unpackUnityFs(byte[] data) throws IOException {
        if (data.length < 32 || !startsWith(data, "UnityFS\u0000")) {
            throw new IOException("不是 UnityFS 资源包");
        }
        Cur c = new Cur(data);
        c.p = 8;
        long version = c.u32be();
        c.cstr(); // player version
        c.cstr(); // engine version
        if (version >= 7) {
            c.i64be();
        } else {
            c.u32be();
        }
        long compressedSizeL = c.u32be();
        long uncompressedSizeL = c.u32be();
        long flagsL = c.u32be();
        if (compressedSizeL > Integer.MAX_VALUE || uncompressedSizeL > Integer.MAX_VALUE) {
            throw new IOException("UnityFS 块信息过大");
        }
        int compressedSize = (int) compressedSizeL;
        int uncompressedSize = (int) uncompressedSizeL;
        int flags = (int) flagsL;
        if ((flags & 0x1400) != 0) {
            throw new IOException("官方配置包启用了加密标记，暂不支持");
        }
        if (version >= 7) {
            c.p = (c.p + 15) & ~15;
        }
        int start = c.p;
        boolean infoAtEnd = (flags & 0x80) != 0;
        byte[] infoRaw;
        if (infoAtEnd) {
            int infoPos = data.length - compressedSize;
            if (infoPos < 0) throw new IOException("UnityFS 块信息偏移非法");
            infoRaw = new byte[compressedSize];
            System.arraycopy(data, infoPos, infoRaw, 0, compressedSize);
        } else {
            if (c.p + compressedSize > data.length) throw new IOException("UnityFS 块信息被截断");
            infoRaw = new byte[compressedSize];
            System.arraycopy(data, c.p, infoRaw, 0, compressedSize);
            c.p += compressedSize;
        }
        byte[] info = decompressChunk(infoRaw, uncompressedSize, flags & 0x3f);
        if ((flags & 0x200) != 0) {
            if (infoAtEnd) c.p = start;
            c.p = (c.p + 15) & ~15;
        } else if (infoAtEnd) {
            c.p = start;
        }
        if (info.length < 20) throw new IOException("UnityFS 块信息过短");
        Cur ic = new Cur(info);
        ic.p = 16; // 16 字节数据哈希
        int blockCount = ic.i32be();
        if (blockCount < 0 || blockCount > 100000) throw new IOException("UnityFS 块数量异常");
        List<Block> blocks = new ArrayList<Block>(blockCount);
        long total = 0;
        for (int i = 0; i < blockCount; i++) {
            long usL = ic.u32be();
            long csL = ic.u32be();
            int fl = ic.u16be();
            if (usL > Integer.MAX_VALUE || csL > Integer.MAX_VALUE) throw new IOException("UnityFS 块过大");
            total += usL;
            if (total > 256L * 1024 * 1024) throw new IOException("UnityFS 解压数据过大");
            blocks.add(new Block((int) usL, (int) csL, fl));
        }
        int nodeCount = ic.i32be();
        if (nodeCount < 0 || nodeCount > 10000) throw new IOException("UnityFS 节点数量异常");
        List<Node> nodes = new ArrayList<Node>(nodeCount);
        for (int i = 0; i < nodeCount; i++) {
            long off = ic.i64be();
            long size = ic.i64be();
            ic.u32be(); // flags
            ic.cstr();  // path
            nodes.add(new Node(off, size));
        }
        byte[] stream = new byte[(int) total];
        int w = 0;
        for (Block b : blocks) {
            if (c.p + b.csize > data.length) throw new IOException("UnityFS 块数据被截断");
            byte[] raw = new byte[b.csize];
            System.arraycopy(data, c.p, raw, 0, b.csize);
            c.p += b.csize;
            byte[] chunk = decompressChunk(raw, b.usize, b.flags & 0x3f);
            if (chunk.length != b.usize) throw new IOException("块解压长度不符");
            System.arraycopy(chunk, 0, stream, w, b.usize);
            w += b.usize;
        }
        return new BundleStream(stream, nodes);
    }

    private static byte[] decompressChunk(byte[] raw, int expected, int compType) throws IOException {
        if (compType == 0) {
            if (raw.length == expected) return raw;
            if (raw.length > expected) {
                byte[] cut = new byte[expected];
                System.arraycopy(raw, 0, cut, 0, expected);
                return cut;
            }
            throw new IOException("块解压长度不符");
        }
        if (compType == 2 || compType == 3) {
            return lz4BlockDecompress(raw, expected);
        }
        if (compType == 1) {
            throw new IOException("暂不支持 LZMA 压缩的配置包");
        }
        throw new IOException("未知的压缩方式：" + compType);
    }

    private static byte[] lz4BlockDecompress(byte[] src, int expected) throws IOException {
        byte[] dst = new byte[expected];
        int i = 0;
        int o = 0;
        int n = src.length;
        while (i < n) {
            int token = src[i++] & 0xff;
            int lit = token >>> 4;
            if (lit == 15) {
                int b;
                do {
                    if (i >= n) throw new IOException("LZ4 字面量长度被截断");
                    b = src[i++] & 0xff;
                    lit += b;
                } while (b == 255);
            }
            if (i + lit > n || o + lit > expected) throw new IOException("LZ4 字面量越界");
            System.arraycopy(src, i, dst, o, lit);
            i += lit;
            o += lit;
            if (i >= n) break;
            if (i + 2 > n) throw new IOException("LZ4 偏移字段被截断");
            int off = (src[i] & 0xff) | ((src[i + 1] & 0xff) << 8);
            i += 2;
            if (off == 0 || off > o) throw new IOException("LZ4 回溯偏移非法：" + off);
            int mlen = (token & 15) + 4;
            if ((token & 15) == 15) {
                int b;
                do {
                    if (i >= n) throw new IOException("LZ4 匹配长度被截断");
                    b = src[i++] & 0xff;
                    mlen += b;
                } while (b == 255);
            }
            if (o + mlen > expected) throw new IOException("LZ4 匹配长度越界");
            int st = o - off;
            if (off >= mlen) {
                System.arraycopy(dst, st, dst, o, mlen);
            } else {
                for (int j = 0; j < mlen; j++) dst[o + j] = dst[st + j];
            }
            o += mlen;
        }
        if (o != expected) throw new IOException("LZ4 解压长度不符：" + o + " != " + expected);
        return dst;
    }

    /* ---------------- SerializedFile v22 ---------------- */

    private static void extractTextAssets(byte[] stream, Node node, Set<String> wanted,
                                          Map<String, byte[]> found) throws IOException {
        if (node.offset < 0 || node.size <= 0 || node.offset + node.size > stream.length) return;
        int base = (int) node.offset;
        int end = base + (int) node.size;
        if (node.size < 64) return;
        Cur c = new Cur(stream, base, end);
        c.p = base + 8;
        long legacyVersion = c.u32be();
        if (legacyVersion != 22) {
            throw new IOException("只支持 SerializedFile v22，实际 v" + legacyVersion);
        }
        c.p = base + 20;
        long metadataSize = c.u32be(); // noqa
        long fileSize = c.i64be();     // noqa
        long dataOffset = c.i64be();
        c.i64be();                     // unknown
        c.cstr();                      // unity version
        c.skip(4);                     // target platform
        int enableTypeTree = c.u8();
        int typeCount = c.i32le();
        if (typeCount < 0 || typeCount > 10000) throw new IOException("类型表数量异常：" + typeCount);
        int[] types = new int[typeCount];
        for (int i = 0; i < typeCount; i++) {
            int cid = c.i32le();
            c.skip(1 + 2); // is_stripped + script_type_index
            if (cid == 114) c.skip(16);
            c.skip(16);    // old_type_hash
            if (enableTypeTree != 0) {
                int nodeCount = c.i32le();
                int sbSize = c.i32le();
                if (nodeCount < 0 || sbSize < 0) throw new IOException("类型树长度异常");
                c.skip(nodeCount * 32 + sbSize);
                int depCount = c.i32le();
                if (depCount < 0 || depCount > 100000) throw new IOException("类型依赖数量异常");
                c.skip(depCount * 4);
            }
            types[i] = cid;
        }
        int objectCount = c.i32le();
        if (objectCount < 0 || objectCount > 100000) throw new IOException("对象数量异常：" + objectCount);
        int p = c.p;
        for (int i = 0; i < objectCount; i++) {
            p = (p + 3) & ~3;
            if (p + 24 > end) throw new IOException("对象表被截断");
            Cur oc = new Cur(stream, p, end);
            oc.i64le();              // path_id
            long byteStart = oc.i64le();
            long byteSize = oc.u32le();
            int typeId = oc.i32le();
            p = oc.p;
            if (typeId < 0 || typeId >= types.length || types[typeId] != 49) continue;
            if (byteStart < 0 || byteSize < 0 || dataOffset + byteStart + byteSize > node.size) continue;
            long absBaseL = base + dataOffset + byteStart;
            if (absBaseL < base || absBaseL + 4 > end) continue;
            int absBase = (int) absBaseL;
            int nameLen = (int) (readU32LE(stream, absBase));
            if (nameLen < 0 || nameLen > 1000 || absBase + 4L + nameLen > end) continue;
            String name = new String(stream, absBase + 4, nameLen, StandardCharsets.UTF_8);
            if (!wanted.contains(name)) continue;
            int q = (4 + nameLen + 3) & ~3;
            int hdr = absBase + q;
            if (hdr + 4 > end) continue;
            long scriptLenL = readU32LE(stream, hdr);
            if (scriptLenL < 0 || scriptLenL > end - hdr - 4L) continue;
            int scriptLen = (int) scriptLenL;
            int start = hdr + 4;
            byte[] script = new byte[scriptLen];
            System.arraycopy(stream, start, script, 0, scriptLen);
            found.put(name, script);
        }
    }

    private static long readU32LE(byte[] d, int p) throws IOException {
        if (p < 0 || p + 4 > d.length) throw new IOException("数据被截断");
        return ((long) (d[p] & 0xff)) | ((long) (d[p + 1] & 0xff) << 8)
                | ((long) (d[p + 2] & 0xff) << 16) | ((long) (d[p + 3] & 0xff) << 24);
    }

    /* ---------------- PVP 配置解码 ---------------- */

    private static final class PvpReader {
        final byte[] d;
        int p;

        PvpReader(byte[] d) {
            this.d = d;
        }

        void need(int n) throws IOException {
            if (n < 0 || p + n > d.length) throw new IOException("PVP 配置数据被截断");
        }

        boolean bool() throws IOException {
            need(1);
            boolean v = d[p] != 0;
            p++;
            return v;
        }

        int i32() throws IOException {
            need(4);
            int v = (d[p] & 0xff) | ((d[p + 1] & 0xff) << 8)
                    | ((d[p + 2] & 0xff) << 16) | ((d[p + 3] & 0xff) << 24);
            p += 4;
            return v;
        }

        String utf() throws IOException {
            need(2);
            int n = (d[p] & 0xff) | ((d[p + 1] & 0xff) << 8);
            p += 2;
            need(n);
            String s = new String(d, p, n, StandardCharsets.UTF_8);
            p += n;
            return s;
        }
    }

    private static List<Integer> dedupe(List<Integer> ids) {
        LinkedHashSet<Integer> set = new LinkedHashSet<Integer>();
        for (Integer id : ids) {
            if (id != null && id > 0) set.add(id);
        }
        return new ArrayList<Integer>(set);
    }

    private static void addSemicolonIds(String text, List<Integer> out) {
        if (text == null) return;
        for (String part : text.split(";")) {
            String s = part.trim();
            if (s.isEmpty()) continue;
            try {
                int id = Integer.parseInt(s);
                if (id > 0) out.add(id);
            } catch (NumberFormatException ignored) {
            }
        }
    }

    private static JSONArray toJsonIds(List<Integer> ids) {
        JSONArray arr = new JSONArray();
        for (Integer id : ids) arr.put(id.intValue());
        return arr;
    }

    private static JSONObject parseBundle(byte[] bundle, String version, String hash) throws Exception {
        BundleStream bs = unpackUnityFs(bundle);
        Set<String> wanted = new LinkedHashSet<String>();
        for (String n : TEXT_ASSETS) wanted.add(n);
        Map<String, byte[]> texts = new HashMap<String, byte[]>();
        for (Node node : bs.nodes) {
            try {
                extractTextAssets(bs.data, node, wanted, texts);
            } catch (IOException ignored) {
            }
        }
        for (String n : TEXT_ASSETS) {
            if (!texts.containsKey(n)) throw new IOException("配置包里缺少 TextAsset：" + n);
        }
        return buildDoc(texts, version, hash);
    }

    private static JSONObject buildDoc(Map<String, byte[]> texts, String version, String hash) throws Exception {
        LinkedHashMap<String, List<Integer>> buckets = new LinkedHashMap<String, List<Integer>>();
        buckets.put("ban", new ArrayList<Integer>());
        buckets.put("limit", new ArrayList<Integer>());
        buckets.put("semi_limit", new ArrayList<Integer>());

        PvpReader rb = new PvpReader(texts.get("pvp_ban"));
        rb.bool();
        int banCount = rb.i32();
        if (banCount < 0 || banCount > 1000) throw new IOException("pvp_ban 数量异常：" + banCount);
        int subkey = 0;
        boolean haveSubkey = false;
        for (int i = 0; i < banCount; i++) {
            rb.i32(); // row id
            List<Integer> ids = new ArrayList<Integer>();
            if (rb.bool()) {
                int n = rb.i32();
                if (n < 0 || n > 10000) throw new IOException("pvp_ban 名单数量异常");
                for (int j = 0; j < n; j++) ids.add(rb.i32());
            }
            int qty = rb.i32();
            int sk = rb.i32();
            rb.i32(); // type
            String key = qty == 0 ? "ban" : (qty == 2 ? "limit" : (qty == 3 ? "semi_limit" : null));
            if (key != null) {
                buckets.put(key, dedupe(ids));
                if (!haveSubkey) {
                    subkey = sk;
                    haveSubkey = true;
                }
            }
        }
        for (String key : new String[]{"ban", "limit", "semi_limit"}) {
            if (buckets.get(key).isEmpty()) throw new IOException("官方 pvp_ban 缺少池子：" + key);
        }

        List<Integer> expertIds = new ArrayList<Integer>();
        PvpReader re = new PvpReader(texts.get("pvp_ban_expert"));
        re.bool();
        int expertCount = re.i32();
        if (expertCount < 0 || expertCount > 1000) throw new IOException("pvp_ban_expert 数量异常：" + expertCount);
        for (int i = 0; i < expertCount; i++) {
            re.i32(); // id
            String names = re.utf();
            re.i32(); // quantity
            re.utf(); // reward
            re.i32(); // seasonopen
            int sm = re.i32();
            re.i32(); // subkey_total
            re.i32(); // type
            addSemicolonIds(names, expertIds);
            if (!haveSubkey) {
                subkey = sm;
                haveSubkey = true;
            }
        }
        expertIds = dedupe(expertIds);
        if (expertIds.isEmpty()) throw new IOException("官方专家池为空");

        Map<String, List<Integer>> costIds = new LinkedHashMap<String, List<Integer>>();
        for (String k : COST_ORDER) costIds.put(k, new ArrayList<Integer>());
        PvpReader rc = new PvpReader(texts.get("pvpCostMode_cost"));
        rc.bool();
        int costCount = rc.i32();
        if (costCount < 0 || costCount > 1000) throw new IOException("pvpCostMode_cost 数量异常：" + costCount);
        for (int i = 0; i < costCount; i++) {
            int cost = rc.i32();
            rc.i32(); // id
            rc.utf(); // name
            String pet = rc.utf();
            rc.i32(); // subkeyMonth
            rc.i32(); // subkeyTotal
            rc.utf(); // time
            String key = String.valueOf(cost);
            if (costIds.containsKey(key)) addSemicolonIds(pet, costIds.get(key));
        }
        for (String k : COST_ORDER) costIds.put(k, dedupe(costIds.get(k)));

        JSONObject doc = new JSONObject();
        doc.put("ok", true);
        doc.put("generated_at", new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date()));
        doc.put("fetched_at", isoNow());
        String source = "官方 Unity CDN ConfigPackage " + version;
        if (hash != null && hash.length() >= 12) source += "（" + hash.substring(0, 12) + "）";
        doc.put("source", source);
        doc.put("source_version", version);
        doc.put("source_hash", hash == null ? "" : hash);
        doc.put("period", periodFromSubkey(subkey));

        JSONObject pools = new JSONObject();
        String[] keys = {"ban", "limit", "semi_limit"};
        int[] counts = {0, 2, 3};
        String[] labels = {"禁止池（一只都不能带）", "限制池（最多带 2 只）", "准限制池（最多带 3 只）"};
        for (int i = 0; i < keys.length; i++) {
            List<Integer> ids = buckets.get(keys[i]);
            JSONObject pool = new JSONObject();
            pool.put("count", counts[i]);
            pool.put("label", labels[i]);
            pool.put("ids", toJsonIds(ids));
            pools.put(keys[i], pool);
        }
        JSONObject expert = new JSONObject();
        expert.put("count", 0);
        expert.put("label", "专家池");
        expert.put("ids", toJsonIds(expertIds));
        pools.put("expert", expert);
        doc.put("pools", pools);

        JSONObject costs = new JSONObject();
        for (String k : COST_ORDER) {
            List<Integer> ids = costIds.get(k);
            JSONObject row = new JSONObject();
            row.put("count", ids.size());
            row.put("ids", toJsonIds(ids));
            costs.put(k, row);
        }
        doc.put("cost_pools", costs);
        return doc;
    }

    private static String isoNow() {
        SimpleDateFormat f = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ssZ", Locale.US);
        String ts = f.format(new Date());
        return ts.replaceAll("([+-]\\d{2})(\\d{2})$", "$1:$2");
    }

    private static JSONObject periodFromSubkey(int subkey) throws Exception {
        Matcher m = SUBKEY_DATE.matcher(String.valueOf(subkey));
        if (!m.find()) throw new IOException("无法从 subkey 解析期次：" + subkey);
        String day = m.group();
        int year = Integer.parseInt(day.substring(0, 4));
        int month = Integer.parseInt(day.substring(4, 6));
        int dom = Integer.parseInt(day.substring(6, 8));
        Calendar cal = Calendar.getInstance(TZ_CN, Locale.US);
        cal.clear();
        cal.set(year, month - 1, dom, 10, 0, 0);
        SimpleDateFormat out = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US);
        out.setTimeZone(TZ_CN);
        JSONObject period = new JSONObject();
        period.put("start", out.format(cal.getTime()) + "+08:00");
        cal.add(Calendar.DAY_OF_MONTH, 28);
        period.put("end", out.format(cal.getTime()) + "+08:00");
        return period;
    }

    /* ---------------- 官方新增精灵（monsters / moves / effectIcon / skill_effect） ---------------- */

    private static final class SkillSlot {
        final int id;
        final int level;
        final boolean recommend;
        final int recommendOrder;

        SkillSlot(int id, int level, boolean recommend, int recommendOrder) {
            this.id = id;
            this.level = level;
            this.recommend = recommend;
            this.recommendOrder = recommendOrder;
        }
    }

    private static final class MonsterInfo {
        int id;
        String name;
        int hp;
        int atk;
        int def;
        int spAtk;
        int spDef;
        int spd;
        int typeId;
        int fifthId;
        int fifthLevel;
        List<SkillSlot> slots = new ArrayList<SkillSlot>();
    }

    /**
     * 只解析官方 monsters 中缺失的新增精灵（默认 1..999999999，不再限制低序号），
     * 返回可直接入库的精灵资料（技能效果文本由页面按官方模板 + 参数渲染）。
     */
    public JSONObject refreshSpirits(JSONArray knownIds, int minId, int maxId) throws Exception {
        Set<Integer> known = new LinkedHashSet<Integer>();
        if (knownIds != null) {
            for (int i = 0; i < knownIds.length(); i++) {
                Object o = knownIds.opt(i);
                if (o == null || o == JSONObject.NULL) continue;
                try {
                    int id = Integer.parseInt(String.valueOf(o).trim());
                    if (id > 0) known.add(id);
                } catch (NumberFormatException ignored) {
                }
            }
        }
        String version = fetchVersion();
        if (!version.matches("\\d{8,20}")) {
            throw new IOException("官方版本号格式异常：" + version);
        }
        long stamp = System.currentTimeMillis();
        String manifestUrl = CDN_BASE + "PackageManifest_ConfigPackage_" + version + ".bytes?t=" + stamp;
        byte[] manifest = httpGet(manifestUrl, 30000, 3);
        String hash = parseManifestHash(manifest, "pgame_configs_bytes");
        if (hash == null || !hash.matches("[0-9a-fA-F]{16,128}")) {
            throw new IOException("官方清单里的 FileHash 异常：" + hash);
        }
        hash = hash.toLowerCase(Locale.ROOT);
        String cacheKey = version + "\n" + hash + "\n";
        byte[] bundle = loadCached(cacheKey);
        boolean fromCache = bundle != null;
        if (bundle == null) bundle = downloadBundle(hash);
        try {
            return parseSpiritBundle(bundle, version, hash, known, minId, maxId);
        } catch (Exception first) {
            if (!fromCache) throw first;
            deleteCache();
            bundle = downloadBundle(hash);
            saveCache(cacheKey, bundle);
            return parseSpiritBundle(bundle, version, hash, known, minId, maxId);
        }
    }

    private static JSONObject parseSpiritBundle(byte[] bundle, String version, String hash,
                                                Set<Integer> known, int minId, int maxId) throws Exception {
        BundleStream bs = unpackUnityFs(bundle);
        Set<String> wanted = new LinkedHashSet<String>();
        wanted.add("monsters");
        wanted.add("moves");
        wanted.add("effectIcon");
        wanted.add("skill_effect");
        Map<String, byte[]> texts = new HashMap<String, byte[]>();
        for (Node node : bs.nodes) {
            try {
                extractTextAssets(bs.data, node, wanted, texts);
            } catch (IOException ignored) {
            }
        }
        for (String n : wanted) {
            if (!texts.containsKey(n)) throw new IOException("配置包里缺少 TextAsset：" + n);
        }
        byte[] monsters = texts.get("monsters");
        byte[] moves = texts.get("moves");
        byte[] effectIcon = texts.get("effectIcon");
        byte[] skillEffect = texts.get("skill_effect");
        int[] checkedOut = new int[] { 0 };
        List<MonsterInfo> candidates = scanMonsters(monsters, known, minId, maxId, checkedOut);
        JSONArray spirits = new JSONArray();
        for (MonsterInfo m : candidates) {
            try {
                spirits.put(buildSpirit(m, moves, effectIcon, skillEffect));
            } catch (Exception ignored) {
            }
        }
        JSONArray recommendations = new JSONArray();
        Map<Integer, List<Integer>> recMap = scanRecommendations(monsters, known, minId, maxId);
        for (Map.Entry<Integer, List<Integer>> ent : recMap.entrySet()) {
            JSONObject row = new JSONObject();
            row.put("id", ent.getKey().intValue());
            row.put("skill_ids", new JSONArray(ent.getValue()));
            recommendations.put(row);
        }
        JSONObject doc = new JSONObject();
        doc.put("ok", true);
        doc.put("generated_at", new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date()));
        doc.put("fetched_at", isoNow());
        String source = "官方 Unity CDN ConfigPackage " + version;
        if (hash != null && hash.length() >= 12) source += "（" + hash.substring(0, 12) + "）";
        doc.put("source", source);
        doc.put("source_version", version);
        doc.put("source_hash", hash == null ? "" : hash);
        doc.put("total", checkedOut[0]);
        doc.put("candidates", candidates.size());
        doc.put("spirits", spirits);
        doc.put("recommendations", recommendations);
        return doc;
    }

    /**
     * 独立于完整精灵档案，直接读取 monsters 技能槽里的图鉴推荐 4 技能（按推荐顺序）。
     * 新精灵的推荐标记就在每个技能槽后 8 字节（0/1 + 1..4），不依赖后续种族值/类型区布局；
     * 即使完整档案解析因新结构失败，也能稳定拿到官方图鉴携带的 4 个推荐技能。
     */
    private static Map<Integer, List<Integer>> scanRecommendations(byte[] d, Set<Integer> known,
                                                                   int minId, int maxId) {
        Map<Integer, List<Integer>> out = new LinkedHashMap<Integer, List<Integer>>();
        if (d == null) return out;
        for (int q = 12; q + 4 <= d.length; q++) {
            if (!(d[q] == 1 && d[q + 1] == 0 && d[q + 2] == 1 && d[q + 3] == 1)) continue;
            boolean zeros = true;
            for (int k = q - 12; k < q; k++) {
                if (d[k] != 0) {
                    zeros = false;
                    break;
                }
            }
            if (!zeros) continue;
            int ne = q - 12;
            int nameStart = -1;
            for (int len = 2; len <= 80; len++) {
                int s = ne - len;
                if (s - 2 < 0) continue;
                if (readU16LE(d, s - 2) != len) continue;
                String t = utf8Strict(d, s, len);
                if (t == null || !validMonsterName(t)) continue;
                nameStart = s;
                break;
            }
            if (nameStart < 0 || ne + 52 > d.length) continue;
            int id = (int) readU32LEOrNeg(d, ne + 48);
            if (id < minId || id > maxId || known.contains(id) || out.containsKey(id)) continue;
            List<int[]> recs = new ArrayList<int[]>();
            int p = ne + 59;
            for (int i = 0; i < 64; i++) {
                if (p + 16 > d.length) break;
                int sid = (int) readU32LEOrNeg(d, p);
                int lv = (int) readU32LEOrNeg(d, p + 4);
                if (!(sid >= 1000 && sid < 50000 && lv >= 1 && lv <= 100)) break;
                if ((readU32LEOrNeg(d, p + 8) & 0xffffffffL) == 1L) {
                    int order = (int) readU32LEOrNeg(d, p + 12);
                    if (order > 0) recs.add(new int[] {order, lv, sid});
                }
                p += 16;
            }
            if (recs.isEmpty()) continue;
            Collections.sort(recs, new Comparator<int[]>() {
                @Override
                public int compare(int[] a, int[] b) {
                    if (a[0] != b[0]) return a[0] - b[0];
                    if (a[1] != b[1]) return b[1] - a[1];
                    return b[2] - a[2];
                }
            });
            List<Integer> ids = new ArrayList<Integer>();
            for (int[] r : recs) {
                if (!ids.contains(r[2])) ids.add(r[2]);
            }
            if (!ids.isEmpty()) out.put(id, ids);
        }
        return out;
    }

    private static List<MonsterInfo> scanMonsters(byte[] d, Set<Integer> known, int minId, int maxId,
                                                  int[] checkedOut) {
        List<MonsterInfo> out = new ArrayList<MonsterInfo>();
        Set<Integer> seen = new LinkedHashSet<Integer>();
        if (d == null) return out;
        for (int q = 0; q + 4 <= d.length; q++) {
            if (!(d[q] == 1 && d[q + 1] == 0 && d[q + 2] == 1 && d[q + 3] == 1)) continue;
            if (q < 12) continue;
            boolean zeros = true;
            for (int k = q - 12; k < q; k++) {
                if (d[k] != 0) {
                    zeros = false;
                    break;
                }
            }
            if (!zeros) continue;
            int ne = q - 12;
            int nameStart = -1;
            String name = null;
            for (int len = 2; len <= 80; len++) {
                int s = ne - len;
                if (s - 2 < 0) continue;
                if (readU16LE(d, s - 2) != len) continue;
                String t = utf8Strict(d, s, len);
                if (t == null || !validMonsterName(t)) continue;
                nameStart = s;
                name = t;
                break;
            }
            if (nameStart < 0 || name == null || ne + 59 > d.length) continue;
            int id = (int) readU32LEOrNeg(d, ne + 48);
            if (id < minId || id > maxId) continue;
            checkedOut[0]++;
            if (known.contains(id) || seen.contains(id)) continue;
            List<SkillSlot> slots = new ArrayList<SkillSlot>();
            int p = ne + 59;
            for (int i = 0; i < 64; i++) {
                if (p + 16 > d.length) break;
                int sid = (int) readU32LEOrNeg(d, p);
                int lv = (int) readU32LEOrNeg(d, p + 4);
                if (!(sid >= 1000 && sid < 50000 && lv >= 1 && lv <= 100)) break;
                boolean rec = (readU32LEOrNeg(d, p + 8) & 0xffffffffL) == 1L;
                int order = (int) readU32LEOrNeg(d, p + 12);
                slots.add(new SkillSlot(sid, lv, rec, order));
                p += 16;
            }
            int e = -1;
            for (int j = p; j < p + 80 && j + 33 <= d.length; j++) {
                if ((d[j] & 0xff) != 0x0e) continue;
                boolean ok = true;
                for (int k = j + 1; k <= j + 6; k++) {
                    if (d[k] != 0) {
                        ok = false;
                        break;
                    }
                }
                if (ok) {
                    e = j;
                    break;
                }
            }
            if (e < 0) continue;
            try {
                MonsterInfo m = new MonsterInfo();
                m.id = id;
                m.name = name;
                m.hp = (int) readU32LEOrNeg(d, ne + 44);
                m.atk = d[nameStart - 18] & 0xff;
                m.def = d[nameStart - 6] & 0xff;
                m.spAtk = (int) readU32LEOrNeg(d, e + 8);
                m.spDef = (int) readU32LEOrNeg(d, e + 12);
                m.spd = (int) readU32LEOrNeg(d, e + 17);
                m.typeId = (int) readU32LEOrNeg(d, e + 29);
                m.fifthId = (int) readU32LEOrNeg(d, ne + 19);
                m.fifthLevel = (int) readU32LEOrNeg(d, ne + 23);
                m.slots = slots;
                if (m.hp < 1 || m.hp > 999 || m.atk < 1 || m.atk > 999 || m.def < 1 || m.def > 999
                        || m.spAtk > 999 || m.spDef > 999 || m.spd > 999
                        || m.typeId < 1 || m.typeId > 500) continue;
                seen.add(id);
                out.add(m);
            } catch (Exception ignored) {
            }
        }
        return out;
    }

    private static boolean validMonsterName(String s) {
        if (s == null || s.isEmpty() || s.length() > 40) return false;
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < 32 || c == '{' || c == '}' || c == '[' || c == ']') return false;
        }
        return true;
    }

    private static String utf8Strict(byte[] d, int off, int len) {
        if (d == null || off < 0 || len < 0 || off + len > d.length) return null;
        try {
            java.nio.charset.CharsetDecoder dec = StandardCharsets.UTF_8.newDecoder()
                    .onMalformedInput(java.nio.charset.CodingErrorAction.REPORT)
                    .onUnmappableCharacter(java.nio.charset.CodingErrorAction.REPORT);
            return dec.decode(java.nio.ByteBuffer.wrap(d, off, len)).toString();
        } catch (Exception e) {
            return null;
        }
    }

    private static boolean printableText(String s, boolean allowNewline) {
        if (s == null) return false;
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c >= 32) continue;
            if (allowNewline && (c == '\r' || c == '\n' || c == '\t')) continue;
            return false;
        }
        return true;
    }

    private static int readU16LE(byte[] d, int p) {
        return (d[p] & 0xff) | ((d[p + 1] & 0xff) << 8);
    }

    private static long readU32LEOrNeg(byte[] d, int p) {
        if (p < 0 || p + 4 > d.length) return -1;
        return ((long) (d[p] & 0xff)) | ((long) (d[p + 1] & 0xff) << 8)
                | ((long) (d[p + 2] & 0xff) << 16) | ((long) (d[p + 3] & 0xff) << 24);
    }

    private static long readU32LEAt(byte[] d, int p) throws IOException {
        if (p < 0 || p + 4 > d.length) throw new IOException("数据被截断");
        return readU32LEOrNeg(d, p);
    }

    private static int findU32(byte[] d, int value, int from) {
        if (d == null || from < 0) return -1;
        byte b0 = (byte) (value & 0xff);
        byte b1 = (byte) ((value >>> 8) & 0xff);
        byte b2 = (byte) ((value >>> 16) & 0xff);
        byte b3 = (byte) ((value >>> 24) & 0xff);
        for (int i = from; i + 4 <= d.length; i++) {
            if (d[i] == b0 && d[i + 1] == b1 && d[i + 2] == b2 && d[i + 3] == b3) return i;
        }
        return -1;
    }

    private static String findSoulText(byte[] d, int petId) {
        if (d == null) return "";
        int p = findU32(d, petId, 0);
        while (p >= 0) {
            if (p + 10 <= d.length) {
                boolean sixZeros = true;
                for (int k = p + 4; k < p + 10; k++) {
                    if (d[k] != 0) {
                        sixZeros = false;
                        break;
                    }
                }
                if (sixZeros && p + 12 <= d.length) {
                    int len = readU16LE(d, p + 10);
                    if (len >= 2 && len <= 2000 && p + 12 + len <= d.length) {
                        String s = utf8Strict(d, p + 12, len);
                        if (s != null && printableText(s, true) && containsCjk(s)) return s;
                    }
                }
            }
            p = findU32(d, petId, p + 1);
        }
        return "";
    }

    private static boolean containsCjk(String s) {
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c >= 0x4e00 && c <= 0x9fff) return true;
        }
        return false;
    }

    private static JSONObject buildSpirit(MonsterInfo m, byte[] moves, byte[] effectIcon,
                                          byte[] skillEffect) throws Exception {
        JSONObject spirit = new JSONObject();
        spirit.put("id", m.id);
        spirit.put("name", m.name);
        spirit.put("type", m.typeId);
        JSONObject stats = new JSONObject();
        stats.put("hp", m.hp);
        stats.put("atk", m.atk);
        stats.put("def", m.def);
        stats.put("sp_atk", m.spAtk);
        stats.put("sp_def", m.spDef);
        stats.put("spd", m.spd);
        stats.put("total", m.hp + m.atk + m.def + m.spAtk + m.spDef + m.spd);
        spirit.put("stats", stats);
        spirit.put("soul_mark", findSoulText(effectIcon, m.id));

        List<SkillSlot> rawSlots = new ArrayList<SkillSlot>(m.slots);
        boolean hasFifth = false;
        for (SkillSlot sl : rawSlots) {
            if (sl.id == m.fifthId) hasFifth = true;
        }
        if (m.fifthId > 0 && !hasFifth) {
            rawSlots.add(new SkillSlot(m.fifthId, m.fifthLevel > 0 ? m.fifthLevel : 76, false, 0));
        }
        List<SkillSlot> slots = new ArrayList<SkillSlot>(rawSlots);
        Collections.sort(slots, new Comparator<SkillSlot>() {
            @Override
            public int compare(SkillSlot a, SkillSlot b) {
                if (a.level != b.level) return b.level - a.level;
                return b.id - a.id;
            }
        });
        JSONArray skills = new JSONArray();
        JSONArray missing = new JSONArray();
        Set<Integer> used = new LinkedHashSet<Integer>();
        Map<Integer, String> skillNames = new HashMap<Integer, String>();
        for (SkillSlot sl : slots) {
            if (used.contains(sl.id)) continue;
            used.add(sl.id);
            JSONObject sk = parseSkill(moves, skillEffect, sl.id, sl.level, sl.id == m.fifthId);
            if (sk == null) {
                missing.put(sl.id);
                continue;
            }
            skills.put(sk);
            skillNames.put(sl.id, String.valueOf(sk.opt("name")));
        }
        List<SkillSlot> recSlots = new ArrayList<SkillSlot>();
        for (SkillSlot sl : rawSlots) {
            if (sl.recommend && sl.recommendOrder > 0 && skillNames.containsKey(sl.id)) recSlots.add(sl);
        }
        Collections.sort(recSlots, new Comparator<SkillSlot>() {
            @Override
            public int compare(SkillSlot a, SkillSlot b) {
                if (a.recommendOrder != b.recommendOrder) return a.recommendOrder - b.recommendOrder;
                if (a.level != b.level) return b.level - a.level;
                return b.id - a.id;
            }
        });
        JSONArray recIds = new JSONArray();
        JSONArray recNames = new JSONArray();
        Set<Integer> recSeen = new LinkedHashSet<Integer>();
        for (SkillSlot sl : recSlots) {
            if (!recSeen.add(sl.id)) continue;
            recIds.put(sl.id);
            recNames.put(skillNames.get(sl.id));
        }
        if (recIds.length() > 0) {
            spirit.put("recommended_skill_ids", recIds);
            spirit.put("recommended_skills", recNames);
        }
        if (missing.length() > 0) spirit.put("missing_skills", missing);
        spirit.put("skills", skills);
        return spirit;
    }

    private static JSONObject parseSkill(byte[] moves, byte[] effectBytes, int sid,
                                         int level, boolean isFifth) throws Exception {
        int p = findU32(moves, sid, 0);
        while (p >= 0) {
            int parsedPos = p;
            JSONObject sk = tryParseSkillAt(moves, effectBytes, sid, level, isFifth, parsedPos);
            if (sk != null) return sk;
            p = findU32(moves, sid, p + 1);
        }
        return null;
    }

    private static JSONObject tryParseSkillAt(byte[] moves, byte[] effectBytes, int sid,
                                              int level, boolean isFifth, int p) {
        try {
            if (p < 26 || p + 18 > moves.length) return null;
            int pp = (int) readU32LEAt(moves, p + 4);
            int mustHit = (int) readU32LEAt(moves, p + 12);
            int nameLen = readU16LE(moves, p + 16);
            if (pp < 0 || pp > 99 || mustHit < 0 || mustHit > 1 || nameLen < 2 || nameLen > 80) return null;
            String name = utf8Strict(moves, p + 18, nameLen);
            if (name == null || name.isEmpty() || !printableText(name, false)) return null;
            int q = 18 + nameLen;
            int base = p + q;
            if (base + 13 > moves.length) return null;
            long powerL = readU32LEAt(moves, base);
            if (powerL > 600) return null;
            int priority = (int) readU32LEOrNeg(moves, base + 4);
            if (priority < -10 || priority > 20) return null;
            int hasEffects = moves[base + 8] & 0xff;
            long effectCountL = readU32LEAt(moves, base + 9);
            if ((hasEffects != 0 && hasEffects != 1) || effectCountL > 10) return null;
            int cur = base + 13;
            JSONArray effectIds = new JSONArray();
            JSONArray args = new JSONArray();
            if (hasEffects == 1) {
                int ec = (int) effectCountL;
                if (cur + ec * 4 > moves.length) return null;
                for (int i = 0; i < ec; i++) {
                    effectIds.put((int) readU32LEAt(moves, cur + i * 4));
                }
                cur += ec * 4;
                if (cur >= moves.length) return null;
                cur++; // 标记字节
                if (cur + 4 > moves.length) return null;
                long acL = readU32LEAt(moves, cur);
                if (acL > 40) return null;
                cur += 4;
                int ac = (int) acL;
                if (cur + ac * 4 > moves.length) return null;
                for (int i = 0; i < ac; i++) {
                    args.put(readU32LEAt(moves, cur + i * 4));
                }
                cur += ac * 4;
            } else {
                if (effectCountL != 0) return null;
                cur++; // 标记字节
            }
            if (cur + 9 > moves.length) return null;
            if (readU32LEAt(moves, cur) == 0) {
                long cand = readU32LEAt(moves, cur + 4);
                if (cand >= 1 && cand <= 300) cur += 4;
            }
            if (cur + 6 > moves.length) return null;
            int typeId = (int) readU32LEAt(moves, cur);
            cur += 4;
            if (typeId < 1 || typeId > 300) return null;
            int descLen = readU16LE(moves, cur);
            cur += 2;
            if (descLen > 1000 || cur + descLen > moves.length) return null;
            String desc = descLen > 0 ? utf8Strict(moves, cur, descLen) : "";
            if (desc == null) desc = "";
            int accuracy = (int) readU32LEAt(moves, p - 22);
            int category = (int) readU32LEAt(moves, p - 10);
            if (accuracy < 0 || accuracy > 100 || category < 1 || category > 4) return null;

            JSONObject sk = new JSONObject();
            sk.put("id", sid);
            sk.put("name", name);
            sk.put("power", powerL);
            sk.put("pp", pp);
            sk.put("priority", priority);
            sk.put("accuracy", accuracy);
            sk.put("must_hit", mustHit != 0);
            sk.put("category", category);
            sk.put("type", typeId);
            sk.put("desc", desc);
            sk.put("learning_level", level);
            sk.put("is_fifth", isFifth);
            sk.put("effect_ids", effectIds);
            sk.put("args", args);
            JSONArray templates = new JSONArray();
            for (int i = 0; i < effectIds.length(); i++) {
                int eid = effectIds.optInt(i);
                String tpl = findEffectTemplate(effectBytes, eid);
                templates.put(tpl == null ? "" : tpl);
            }
            sk.put("effect_templates", templates);
            return sk;
        } catch (Exception e) {
            return null;
        }
    }

    private static String findEffectTemplate(byte[] d, int eid) {
        if (d == null) return null;
        String best = null;
        int bestScore = -1;
        int p = findU32(d, eid, 0);
        while (p >= 0) {
            try {
                if (p + 8 <= d.length) {
                    int l1 = readU16LE(d, p + 4);
                    if (l1 >= 0 && l1 <= 1000 && p + 6 + l1 + 2 <= d.length) {
                        String t1 = l1 > 0 ? utf8Strict(d, p + 6, l1) : "";
                        int q = p + 6 + l1;
                        int l2 = readU16LE(d, q);
                        if (l2 >= 0 && l2 <= 1000 && q + 2 + l2 <= d.length) {
                            String t2 = l2 > 0 ? utf8Strict(d, q + 2, l2) : "";
                            if (t1 != null && t2 != null
                                    && printableText(t1, true) && printableText(t2, true)) {
                                String tpl = t2.length() > 0 ? t2 : t1;
                                tpl = tpl.replace("\uFEFF", "").trim();
                                if (tpl.length() > 0) {
                                    int score = (tpl.indexOf('{') >= 0 ? 100000 : 0) + tpl.length();
                                    if (score > bestScore) {
                                        bestScore = score;
                                        best = tpl;
                                    }
                                }
                            }
                        }
                    }
                }
            } catch (Exception ignored) {
            }
            p = findU32(d, eid, p + 1);
        }
        return best;
    }
}