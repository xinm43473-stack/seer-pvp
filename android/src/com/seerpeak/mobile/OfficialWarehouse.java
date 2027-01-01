package com.seerpeak.mobile;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.EOFException;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.SocketTimeoutException;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TimeZone;
import java.util.TreeMap;

/**
 * 官方账号精灵仓库读取（仅用 JDK/Android 标准库，按 Unity 服协议查询 45873 仓库列表与 43706 背包精灵）。
 * 与 seer-peak-pvp/scripts/official_warehouse.py 保持同一套协议与错误口径。
 */
public final class OfficialWarehouse {

    // 与 scripts/site_config.py LOGIN_PAGE_URL / LOGIN_SERVER_URL 同步，值必须一致，改动请双端核对。
    private static final String LOGIN_PAGE_URL = "https://account-co.61.com/index.php";
    private static final String LOGIN_SERVER_URL = "https://seer-login-ip.61.com/unity-ip.txt";
    private static final int CMD_COMMEND_ONLINE = 105;
    private static final int CMD_RANGE_ONLINE = 106;
    private static final int CMD_LOGIN_IN = 1001;
    private static final int CMD_PET_LIST = 45873;
    private static final int CMD_PET_BAG = 43706;
    private static final int PAGE_SIZE = 800;
    private static final int MAX_PAGES = 20;
    private static final String USER_AGENT = "Mozilla/5.0 (Linux; Android 12) SeerMobile";

    // 登录包尾部固定的 Android/Unity 设备信息（与服务端握手需要的协议常量）。
    private static final byte[] DEVICE_BLOB = hexToBytes(
            "74616f6d6565000000000000000000000000000000000000000000000000000000000000000000000000000000000000"
            + "0000000000000000000000000000000000000b3800000001504300000000000000000000000000000000271000000001"
            + "0000000100000002756e6974795f6170705f74616f6d656500000000000000000000000000000000636f6d2e74616f6d"
            + "65652e736565722e6d6f62696c6500000000000000000000000000000000000000000000000000000000000000000000"
            + "000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000"
            + "000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000"
            + "000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000"
            + "0000000000000000000000000000000000000000000000004e6974726f414e3531352d35352841636572290000000000"
            + "000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000"
            + "000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000"
            + "000000000000000000000000");

    private OfficialWarehouse() {
    }

    public static JSONObject fetchWarehouse(String account, String password) throws Exception {
        Session session = fetchSession(account, password);
        Connection game = connectGameServer(session.uid, session.session);
        try {
            List<Pet> all = new ArrayList<Pet>();
            int start = 0;
            boolean ended = false;
            for (int page = 0; page < MAX_PAGES; page++) {
                int end = start + PAGE_SIZE - 1;
                byte[] body = concat(u32(start), u32(end));
                Packet resp;
                try {
                    resp = game.request(CMD_PET_LIST, session.uid, body, true, 20000);
                } catch (IOException e) {
                    throw new RuntimeException("读取精灵仓库时官方服务器断开连接，请稍后重试");
                }
                if (resp.result >= 1000) {
                    throw new RuntimeException("读取精灵仓库失败（错误码 " + resp.result + "）");
                }
                List<Pet> pagePets = parsePetsPage(resp.body);
                all.addAll(pagePets);
                if (pagePets.size() < PAGE_SIZE) {
                    ended = true;
                    break;
                }
                start += PAGE_SIZE;
            }
            if (!ended) {
                throw new RuntimeException("精灵仓库数据过多，未能完整读取");
            }
            Packet bagResp;
            try {
                bagResp = game.request(CMD_PET_BAG, session.uid, new byte[0], true, 20000);
            } catch (IOException e) {
                throw new RuntimeException("读取精灵背包时官方服务器断开连接，请稍后重试");
            }
            if (bagResp.result >= 1000) {
                throw new RuntimeException("读取精灵背包失败（错误码 " + bagResp.result + "）");
            }
            all.addAll(parseBagPets(bagResp.body));
            TreeMap<Integer, Integer> counts = new TreeMap<Integer, Integer>();
            for (Pet pet : all) {
                Integer old = counts.get(pet.id);
                counts.put(pet.id, old == null ? 1 : old + 1);
            }
            JSONArray ids = new JSONArray();
            JSONObject countsObj = new JSONObject();
            for (Map.Entry<Integer, Integer> entry : counts.entrySet()) {
                ids.put(entry.getKey().intValue());
                countsObj.put(String.valueOf(entry.getKey()), entry.getValue().intValue());
            }
            JSONArray pets = new JSONArray();
            for (Pet pet : all) {
                JSONObject row = new JSONObject();
                row.put("id", pet.id);
                row.put("uid", pet.uid);
                row.put("level", pet.level);
                pets.put(row);
            }
            JSONObject doc = new JSONObject();
            doc.put("generated_at", isoNow());
            doc.put("account", String.valueOf(session.uid));
            doc.put("source", "官方服务器仓库（含背包）");
            doc.put("total", all.size());
            doc.put("unique_count", counts.size());
            doc.put("ids", ids);
            doc.put("counts", countsObj);
            doc.put("pets", pets);
            return doc;
        } finally {
            game.close();
        }
    }

    private static Session fetchSession(String account, String password) throws Exception {
        String acc = account == null ? "" : account.trim();
        String pwd = password == null ? "" : password;
        if (acc.isEmpty()) throw new IllegalArgumentException("请输入米米号");
        if (pwd.isEmpty()) throw new IllegalArgumentException("请输入密码");
        long ts = System.currentTimeMillis();
        String callback = "jQuery19008830978978300397_" + ts;
        String url = LOGIN_PAGE_URL
                + "?r=" + urlEncode("userIdentity/authenticate")
                + "&callback=" + urlEncode(callback)
                + "&account=" + urlEncode(acc)
                + "&rememberAcc=false"
                + "&passwd=" + md5Hex(pwd)
                + "&rememberPwd=true"
                + "&vericode="
                + "&game=02"
                + "&tad=none"
                + "&_=" + ts;
        String raw = new String(httpGet(url, 15000), StandardCharsets.UTF_8).trim();
        JSONObject payload;
        try {
            int left = raw.indexOf('(');
            int right = raw.lastIndexOf(')');
            if (left < 0 || right <= left) throw new IllegalArgumentException("登录服务返回格式异常");
            payload = new JSONObject(raw.substring(left + 1, right));
        } catch (IllegalArgumentException e) {
            throw e;
        } catch (Exception e) {
            throw new IllegalArgumentException("登录服务返回格式异常");
        }
        Object resultObj = payload.opt("result");
        boolean success = false;
        if (resultObj instanceof Number) {
            success = ((Number) resultObj).intValue() == 0;
        } else if (resultObj instanceof String) {
            success = "0".equals(((String) resultObj).trim());
        }
        if (!success) {
            String msg = firstNonEmpty(
                    payload.optString("err_desc", ""),
                    payload.optString("err_msg", ""),
                    payload.optString("msg", ""),
                    resultObj == null ? "" : String.valueOf(resultObj));
            throw new IllegalArgumentException("账号登录失败：" + msg);
        }
        JSONObject data = payload.optJSONObject("data");
        if (data == null) data = new JSONObject();
        String sessionHex = data.optString("session", "").trim();
        byte[] session;
        try {
            session = hexToBytes(sessionHex);
        } catch (IllegalArgumentException e) {
            throw new IllegalArgumentException("登录返回的会话凭据无效");
        }
        if (session.length != 16) {
            throw new IllegalArgumentException("登录返回的会话凭据长度无效");
        }
        Object uidObj = data.opt("uid");
        String uidRaw = (uidObj == null || JSONObject.NULL.equals(uidObj)
                || String.valueOf(uidObj).trim().isEmpty()) ? acc : String.valueOf(uidObj).trim();
        long uid;
        try {
            uid = Long.parseLong(uidRaw);
        } catch (NumberFormatException e) {
            throw new IllegalArgumentException("米米号格式无效");
        }
        return new Session(uid, session);
    }

    private static List<GameServer> fetchLoginServers() throws IOException {
        String raw = new String(httpGet(LOGIN_SERVER_URL, 10000), StandardCharsets.UTF_8);
        List<GameServer> out = new ArrayList<GameServer>();
        for (String partRaw : raw.trim().split("\\|")) {
            String part = partRaw.trim();
            int idx = part.lastIndexOf(':');
            if (idx <= 0 || idx == part.length() - 1) continue;
            String host = part.substring(0, idx).trim();
            String portRaw = part.substring(idx + 1).trim();
            int port;
            try {
                port = Integer.parseInt(portRaw);
            } catch (NumberFormatException e) {
                continue;
            }
            if (!host.isEmpty() && port > 0 && port <= 65535) {
                out.add(new GameServer(0, host, port));
            }
        }
        if (out.isEmpty()) throw new RuntimeException("获取官方登录服务器地址失败");
        return out;
    }

    private static Connection connectGameServer(long uid, byte[] session) {
        List<GameServer> loginAddrs;
        try {
            loginAddrs = fetchLoginServers();
        } catch (Exception e) {
            throw wrapConnectError(e);
        }
        Exception lastErr = null;
        int tries = Math.min(4, loginAddrs.size());
        for (int i = 0; i < tries; i++) {
            Connection loginConn = null;
            try {
                GameServer addr = loginAddrs.get(i);
                loginConn = new Connection(addr.ip, addr.port, 20000);
                byte[] body = concat(session, u32(0));
                Packet auth = loginConn.request(CMD_COMMEND_ONLINE, uid, body, false, 15000);
                if (auth.result >= 1000) {
                    throw new RuntimeException("官方登录服务器认证失败（错误码 " + auth.result + "）");
                }
                List<GameServer> servers = parseServerList(auth.body);
                if (servers.isEmpty()) {
                    throw new RuntimeException("官方登录服务器未返回可用区服");
                }
                GameServer server = servers.get(0);
                byte[] rangeBody = concat(u32(server.onlineId), u32(server.onlineId), u32(0));
                loginConn.sendPacket(CMD_RANGE_ONLINE, uid, rangeBody, false);
                try {
                    loginConn.socket.setSoTimeout(2000);
                    loginConn.recvPacket();
                } catch (Exception ignored) {
                }
                loginConn.close();
                loginConn = null;

                Connection game = new Connection(server.ip, server.port, 20000);
                try {
                    Thread.sleep(200);
                } catch (InterruptedException ie) {
                    game.close();
                    Thread.currentThread().interrupt();
                    throw new RuntimeException("连接官方服务器被中断");
                }
                Packet loginResp;
                try {
                    loginResp = game.request(CMD_LOGIN_IN, uid, concat(session, DEVICE_BLOB), true, 20000);
                } catch (Exception e) {
                    game.close();
                    throw e;
                }
                if (loginResp.result >= 1000 || loginResp.body.length == 0) {
                    game.close();
                    throw new RuntimeException("进入官方游戏服务器失败（错误码 " + loginResp.result + "）");
                }
                return game;
            } catch (RuntimeException e) {
                lastErr = e;
                if (loginConn != null) loginConn.close();
            } catch (Exception e) {
                lastErr = e;
                if (loginConn != null) loginConn.close();
            }
        }
        throw wrapConnectError(lastErr);
    }

    private static RuntimeException wrapConnectError(Exception e) {
        if (e instanceof RuntimeException) {
            String msg = e.getMessage();
            if (msg != null && !msg.isEmpty()) return (RuntimeException) e;
        }
        String msg = null;
        if (e != null) {
            msg = e.getMessage();
            if (msg == null || msg.isEmpty()) msg = e.getClass().getSimpleName();
        }
        return new RuntimeException("连接官方服务器失败：" + (msg == null ? "未知错误" : msg));
    }

    private static List<GameServer> parseServerList(byte[] body) {
        if (body.length < 20) {
            throw new RuntimeException("官方登录服务器返回的区服列表为空");
        }
        long cnt = readUIntBE(body, 16);
        List<GameServer> servers = new ArrayList<GameServer>();
        int off = 20;
        for (long i = 0; i < cnt; i++) {
            if (off + 30 > body.length) break;
            long onlineId = readUIntBE(body, off);
            long userCnt = readUIntBE(body, off + 4);
            int ipLen = 0;
            while (ipLen < 16 && body[off + 8 + ipLen] != 0) ipLen++;
            String ip = new String(body, off + 8, ipLen, StandardCharsets.UTF_8).trim();
            int port = readUShortBE(body, off + 24);
            off += 30;
            if (onlineId > 0 && !ip.isEmpty() && port > 0) {
                servers.add(new GameServer(onlineId, ip, port));
            }
        }
        return servers;
    }

    private static List<Pet> parsePetsPage(byte[] body) {
        if (body.length < 4) {
            throw new RuntimeException("官方宠物列表封包为空");
        }
        long countRaw = readUIntBE(body, 0);
        int totalLen = body.length;
        if (countRaw > 2000 || totalLen > 4 + countRaw * 52) {
            throw new RuntimeException("官方宠物列表封包结构异常");
        }
        int count = (int) countRaw;

        // 正向动态规划：第 i 层记录前 i 条宠物后可能落在的字节位置；每条记录 28 或 52 字节。
        List<Map<Integer, int[]>> layers = new ArrayList<Map<Integer, int[]>>(count + 1);
        Map<Integer, int[]> cur = new LinkedHashMap<Integer, int[]>();
        cur.put(4, new int[]{-1, 0});
        layers.add(cur);
        int[] recLens = new int[]{52, 28};
        for (int i = 0; i < count; i++) {
            Map<Integer, int[]> next = new LinkedHashMap<Integer, int[]>();
            for (Map.Entry<Integer, int[]> entry : cur.entrySet()) {
                int pos = entry.getKey().intValue();
                if (pos + 28 > totalLen || !plausiblePet(body, totalLen, pos)) continue;
                for (int recLen : recLens) {
                    int np = pos + recLen;
                    if (np <= totalLen && !next.containsKey(np)) {
                        next.put(np, new int[]{pos, recLen});
                    }
                }
            }
            layers.add(next);
            cur = next;
            if (cur.isEmpty()) break;
        }
        if (layers.size() != count + 1 || !cur.containsKey(totalLen)) {
            throw new RuntimeException("官方宠物列表记录解析失败");
        }
        int[] starts = new int[count];
        int pos = totalLen;
        for (int i = count; i >= 1; i--) {
            int[] meta = layers.get(i).get(pos);
            if (meta == null) throw new RuntimeException("官方宠物列表记录解析失败");
            starts[i - 1] = meta[0];
            pos = meta[0];
        }
        if (pos != 4) throw new RuntimeException("官方宠物列表记录解析失败");

        List<Pet> pets = new ArrayList<Pet>(count);
        for (int i = 0; i < count; i++) {
            int start = starts[i];
            int id = (int) readUIntBE(body, start);
            long uid = readUIntBE(body, start + 4);
            int level = (int) readUIntBE(body, start + 12);
            pets.add(new Pet(id, uid, level));
        }
        return pets;
    }

    private static boolean plausiblePet(byte[] body, int totalLen, int pos) {
        if (pos + 8 > totalLen) return false;
        long sp = readUIntBE(body, pos);
        long uid = readUIntBE(body, pos + 4);
        return sp >= 1 && sp <= 10000 && uid >= 1000000L;
    }

    private static List<Pet> parseBagPets(byte[] body) {
        if (body.length == 0) {
            throw new RuntimeException("官方精灵背包封包为空");
        }
        boolean allZero = true;
        for (byte b : body) {
            if (b != 0) { allZero = false; break; }
        }
        if (body.length <= 8 && allZero) return new ArrayList<Pet>();
        List<Pet> pets = new ArrayList<Pet>();
        for (int i = 0; i + 48 <= body.length; i++) {
            long sp = readUIntBE(body, i);
            if (sp < 1 || sp > 10000) continue;
            // 记录头固定为：物种ID + 5 个空字段 + 性格 + 天赋 + 0 + 等级 + 体力/攻击。
            if (readUIntBE(body, i + 4) != 0 || readUIntBE(body, i + 8) != 0
                    || readUIntBE(body, i + 12) != 0 || readUIntBE(body, i + 16) != 0
                    || readUIntBE(body, i + 20) != 0) continue;
            long nature = readUIntBE(body, i + 24);
            long talent = readUIntBE(body, i + 28);
            long zero = readUIntBE(body, i + 32);
            long level = readUIntBE(body, i + 36);
            long stat0 = readUIntBE(body, i + 40);
            long stat1 = readUIntBE(body, i + 44);
            if (nature > 255 || talent > 31 || zero != 0 || level < 1 || level > 100) continue;
            if (stat0 < 1 || stat0 > 10000000L || stat1 < 1 || stat1 > 10000000L) continue;
            pets.add(new Pet((int) sp, 0L, (int) level));
        }
        if (pets.isEmpty()) {
            throw new RuntimeException("官方精灵背包记录解析失败");
        }
        return pets;
    }

    private static long nextResult(long last, int cmd, byte[] body) {
        int crc = 0;
        for (byte b : body) crc ^= (b & 0xff);
        return last - last / 3 + 113 + (body.length % 17) + (cmd % 23) + crc + 7;
    }

    private static byte[] concat(byte[]... parts) {
        int total = 0;
        for (byte[] p : parts) total += p.length;
        byte[] out = new byte[total];
        int off = 0;
        for (byte[] p : parts) {
            System.arraycopy(p, 0, out, off, p.length);
            off += p.length;
        }
        return out;
    }

    private static byte[] u32(long value) {
        return new byte[]{
                (byte) ((value >>> 24) & 0xff),
                (byte) ((value >>> 16) & 0xff),
                (byte) ((value >>> 8) & 0xff),
                (byte) (value & 0xff)
        };
    }

    private static long readUIntBE(byte[] data, int off) {
        if (off < 0 || off + 4 > data.length) throw new IllegalArgumentException("封包读取越界");
        return ((long) (data[off] & 0xff) << 24)
                | ((long) (data[off + 1] & 0xff) << 16)
                | ((long) (data[off + 2] & 0xff) << 8)
                | (long) (data[off + 3] & 0xff);
    }

    private static int readIntBE(byte[] data, int off) {
        if (off < 0 || off + 4 > data.length) throw new IllegalArgumentException("封包读取越界");
        return ((data[off] & 0xff) << 24)
                | ((data[off + 1] & 0xff) << 16)
                | ((data[off + 2] & 0xff) << 8)
                | (data[off + 3] & 0xff);
    }

    private static int readUShortBE(byte[] data, int off) {
        if (off < 0 || off + 2 > data.length) throw new IllegalArgumentException("封包读取越界");
        return ((data[off] & 0xff) << 8) | (data[off + 1] & 0xff);
    }

    private static byte[] hexToBytes(String hex) {
        String s = hex == null ? "" : hex.replaceAll("\\s+", "");
        if ((s.length() & 1) != 0) throw new IllegalArgumentException("十六进制长度无效");
        byte[] out = new byte[s.length() / 2];
        for (int i = 0; i < out.length; i++) {
            int hi = Character.digit(s.charAt(i * 2), 16);
            int lo = Character.digit(s.charAt(i * 2 + 1), 16);
            if (hi < 0 || lo < 0) throw new IllegalArgumentException("十六进制内容无效");
            out[i] = (byte) ((hi << 4) | lo);
        }
        return out;
    }

    private static String md5Hex(String text) throws Exception {
        MessageDigest md = MessageDigest.getInstance("MD5");
        byte[] digest = md.digest(text.getBytes(StandardCharsets.UTF_8));
        StringBuilder sb = new StringBuilder(digest.length * 2);
        for (byte b : digest) sb.append(String.format(Locale.ROOT, "%02x", b & 0xff));
        return sb.toString();
    }

    private static String urlEncode(String text) throws IOException {
        try {
            return URLEncoder.encode(text, "UTF-8");
        } catch (java.io.UnsupportedEncodingException e) {
            throw new IOException("UTF-8 不可用");
        }
    }

    private static byte[] httpGet(String url, int timeoutMs) throws IOException {
        HttpURLConnection conn = null;
        try {
            URL u = new URL(url);
            conn = (HttpURLConnection) u.openConnection();
            conn.setRequestMethod("GET");
            conn.setConnectTimeout(timeoutMs);
            conn.setReadTimeout(timeoutMs);
            conn.setInstanceFollowRedirects(true);
            conn.setRequestProperty("User-Agent", USER_AGENT);
            int code = conn.getResponseCode();
            InputStream in = code >= 200 && code < 400 ? conn.getInputStream() : conn.getErrorStream();
            if (code != 200) {
                if (in != null) {
                    try { readAll(in); } catch (IOException ignored) { }
                }
                throw new IOException("请求失败（HTTP " + code + "）");
            }
            return in == null ? new byte[0] : readAll(in);
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private static byte[] readAll(InputStream in) throws IOException {
        try {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            return out.toByteArray();
        } finally {
            try { in.close(); } catch (IOException ignored) { }
        }
    }

    private static String isoNow() {
        SimpleDateFormat fmt = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US);
        fmt.setTimeZone(TimeZone.getTimeZone("UTC"));
        return fmt.format(new Date());
    }

    private static String firstNonEmpty(String... values) {
        for (String s : values) {
            if (s != null && !s.trim().isEmpty() && !"null".equals(s.trim())) return s.trim();
        }
        return "未知错误";
    }

    private static final class Session {
        final long uid;
        final byte[] session;

        Session(long uid, byte[] session) {
            this.uid = uid;
            this.session = session;
        }
    }

    private static final class GameServer {
        final long onlineId;
        final String ip;
        final int port;

        GameServer(long onlineId, String ip, int port) {
            this.onlineId = onlineId;
            this.ip = ip;
            this.port = port;
        }
    }

    private static final class Pet {
        final int id;
        final long uid;
        final int level;

        Pet(int id, long uid, int level) {
            this.id = id;
            this.uid = uid;
            this.level = level;
        }
    }

    private static final class Packet {
        final int cmd;
        final long uid;
        final int result;
        final byte[] body;

        Packet(int cmd, long uid, int result, byte[] body) {
            this.cmd = cmd;
            this.uid = uid;
            this.result = result;
            this.body = body;
        }
    }

    private static final class Connection {
        final Socket socket;
        final DataInputStream in;
        final DataOutputStream out;
        final int timeoutMs;
        long result = 0;

        Connection(String host, int port, int timeoutMs) throws IOException {
            this.timeoutMs = timeoutMs;
            socket = new Socket();
            try {
                socket.connect(new InetSocketAddress(host, port), timeoutMs);
                socket.setSoTimeout(timeoutMs);
                in = new DataInputStream(socket.getInputStream());
                out = new DataOutputStream(socket.getOutputStream());
            } catch (IOException e) {
                try { socket.close(); } catch (IOException ignored) { }
                throw e;
            }
        }

        void close() {
            try { socket.close(); } catch (IOException ignored) { }
        }

        Packet recvPacket() throws IOException {
            byte[] lenRaw = new byte[4];
            try {
                in.readFully(lenRaw);
            } catch (EOFException e) {
                throw new IOException("官方服务器断开连接");
            }
            long length = readUIntBE(lenRaw, 0);
            if (length < 17 || length > 16L * 1024 * 1024) {
                throw new IOException("官方服务器返回的封包长度异常");
            }
            byte[] rest = new byte[(int) (length - 4)];
            try {
                in.readFully(rest);
            } catch (EOFException e) {
                throw new IOException("官方服务器断开连接");
            }
            int cmd = readIntBE(rest, 1);
            long uid = readUIntBE(rest, 5);
            int res = readIntBE(rest, 9);
            byte[] body = new byte[rest.length - 13];
            System.arraycopy(rest, 13, body, 0, body.length);
            return new Packet(cmd, uid, res, body);
        }

        void sendPacket(int cmd, long uid, byte[] body, boolean useResult) throws IOException {
            long res = 0;
            if (useResult && cmd > 1000) {
                result = nextResult(result, cmd, body);
                res = result;
            }
            int packetLen = 13 + body.length;
            ByteArrayOutputStream buf = new ByteArrayOutputStream(packetLen + 4);
            DataOutputStream d = new DataOutputStream(buf);
            d.writeInt(packetLen + 4);
            d.writeByte('1');
            d.writeInt(cmd);
            d.writeInt((int) (uid & 0xffffffffL));
            d.writeInt((int) (res & 0xffffffffL));
            d.write(body);
            d.flush();
            out.write(buf.toByteArray());
            out.flush();
        }

        Packet request(int cmd, long uid, byte[] body, boolean useResult, int timeoutMs) throws IOException {
            sendPacket(cmd, uid, body, useResult);
            long deadline = System.currentTimeMillis() + timeoutMs;
            while (System.currentTimeMillis() < deadline) {
                long remain = deadline - System.currentTimeMillis();
                int waitMs = (int) Math.max(1, Math.min(this.timeoutMs, remain));
                socket.setSoTimeout(waitMs);
                Packet p;
                try {
                    p = recvPacket();
                } catch (SocketTimeoutException e) {
                    break;
                }
                if (p.cmd == cmd) {
                    if (useResult && p.cmd == CMD_LOGIN_IN) {
                        result = p.result;
                    }
                    return p;
                }
            }
            throw new IOException("等待官方服务器响应超时");
        }
    }
}