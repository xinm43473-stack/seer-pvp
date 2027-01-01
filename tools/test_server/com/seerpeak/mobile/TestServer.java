package com.seerpeak.mobile;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.InputStream;
import java.io.OutputStream;
import java.lang.reflect.Field;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.atomic.AtomicBoolean;

/** 用构建产物里的 assets 起一遍真实服务，逐条打接口，验证 APK 内的读写链路。
 *
 * 自测隔离：数据根目录默认落在系统临时目录（可用 argv[1] 覆盖），不碰真实 seerdata；
 * 素材缺图时打印 SKIP 而不误报红。阈值与种子实际数量对齐，不写死体系/阵容/编辑条数。
 * HTTP 客户端用原始 socket：显式携带 Origin 头（HttpURLConnection 简单用法不发 Origin），
 * 并预占 8765-8774 端口，让 LocalServer 落到 ephemeral 端口，不碰正在运行的真实 8765 服务。
 *
 * argv: [assetsDir] [dataDir]
 *   assetsDir  构建产物目录（对应 APK 内 app/assets 的上一级）；缺省时回退 staging
 *              build/android/assets，若 staging manifest 与源 assets/data/manifest.json 构建号
 *              不一致会打印 [warn] 使用旧 staging；目录不存在直接 fail-closed。
 *   dataDir     默认 java.io.tmpdir/seerpeak-test-data（每次启动清空）
 */
public final class TestServer {

    private static final List<String> fails = new ArrayList<String>();
    private static String base;
    private static String loopback;
    private static long buildId;

    public static void main(String[] args) throws Exception {
        File assets = args.length > 0 ? new File(args[0]) : resolveDefaultAssets();
        File data = args.length > 1 ? new File(args[1])
                : new File(System.getProperty("java.io.tmpdir"), "seerpeak-test-data");
        deleteTree(data);

        // 预占 8765-8774：LocalServer 扫描该端口段时全部失败，落到 ephemeral 端口。
        List<ServerSocket> occupied = new ArrayList<ServerSocket>();
        for (int p = 8765; p <= 8774; p++) {
            try {
                occupied.add(new ServerSocket(p, 48, InetAddress.getByName("127.0.0.1")));
            } catch (Exception e) {
                // 已被真实桥接占用则跳过
            }
        }

        LocalServer server = new LocalServer(new FileAssets(assets), data);
        int port = server.start();
        base = "http://127.0.0.1:" + port;
        loopback = "http://127.0.0.1:" + port;
        System.out.println("port " + port + " data " + data.getAbsolutePath());

        checkSeed(data);

        // ---- ping：ok / version / features 集合与契约两端一致（Java 8 项，不含 rebuild，无 page_mtime） ----
        Resp ping = req("/api/ping", "GET", null, null);
        JSONObject pingDoc = ping.doc;
        expect("ping.ok", ping.code == 200 && pingDoc.optBoolean("ok"), ping.body);
        buildId = pingDoc.optLong("build_id");
        expect("ping.build", buildId > 0, ping.body);
        expect("ping.version", pingDoc.optInt("version") == 3, "version=" + pingDoc.optInt("version"));
        expect("ping.no-page-mtime", !pingDoc.has("page_mtime"), ping.body);
        Set<String> wantFeatures = new LinkedHashSet<String>();
        wantFeatures.add("peak-refresh");
        wantFeatures.add("peak-refresh-json");
        wantFeatures.add("systems-scan");
        wantFeatures.add("lineups");
        wantFeatures.add("official-spirits");
        wantFeatures.add("warehouse-import");
        wantFeatures.add("warehouse-clear");
        wantFeatures.add("asset-cache");
        Set<String> gotFeatures = new LinkedHashSet<String>();
        JSONArray feat = pingDoc.optJSONArray("features");
        if (feat != null) for (int i = 0; i < feat.length(); i++) gotFeatures.add(feat.optString(i));
        expect("ping.features.count=8", gotFeatures.size() == 8, "got=" + gotFeatures);
        expect("ping.features", wantFeatures.equals(gotFeatures), "want=" + wantFeatures + " got=" + gotFeatures);
        expect("ping.features.no-rebuild", !gotFeatures.contains("rebuild"), "got=" + gotFeatures);
        String stale = "页面是旧构建（磁盘页面已更新），请先刷新页面再改";

        String index = get("/");
        expect("index.html", index.contains("PVP图鉴"), index.substring(0, Math.min(80, index.length())));
        expect("index.css", get("/assets/css/app.css").length() > 20000, "css");
        expect("index.core", get("/assets/data/core.js").contains("window.SEER_CORE"), "core");

        // 固定精灵素材只作存在性探针：缺图时 SKIP，不计失败；在位则要求非空。
        expectMedia("media.head", "/assets/seerapi/pet_head/2987.webp");
        expectMedia("media.body", "/assets/seerapi/pet_body/2987.webp");
        expectMedia("media.type", "/assets/seerapi/pettype/1.png");

        // ---- 体系：种子条数不写死，只要求非空；写入/删除按当前条数动态比对 ----
        // 夹具说明：4364 为种子内既有精灵（自测备注探针）；「伞邪体系.json」为种子内既有体系只读探针。
        String systems = get("/api/systems");
        JSONObject sysDoc = json(systems);
        int baseSystems = sysDoc.optInt("count");
        expect("systems.count", baseSystems > 0, "count=" + baseSystems);

        String file = get("/api/system-file/" + enc("伞邪体系.json"));
        JSONObject fileDoc = json(file);
        expect("system-file.text", fileDoc.optString("text").contains("seer-system/1"), "no schema");

        // 体系旧页守卫：错号 / 缺号 → 409；正确 build_id 放行；删除同样带 stamp。
        Resp sysWrong = req("/api/system/" + enc("测试体系.json"), "POST",
                "{\"$schema\":\"seer-system/1\",\"core\":[4364],\"__build_id\":1}", loopback);
        expect("system.guard.wrong=409", sysWrong.code == 409 && stale.equals(sysWrong.doc.optString("error")), sysWrong.body);
        Resp sysMissing = req("/api/system/" + enc("测试体系.json"), "POST",
                "{\"$schema\":\"seer-system/1\",\"core\":[4364]}", loopback);
        expect("system.guard.missing=409", sysMissing.code == 409 && stale.equals(sysMissing.doc.optString("error")), sysMissing.body);
        String add = postStamped("/api/system/" + enc("测试体系.json"),
                "{\"$schema\":\"seer-system/1\",\"key\":\"测试体系\",\"name\":\"测试体系\",\"core\":[4364]}");
        expect("system.write", add.contains("\"ok\":true"), add);
        JSONObject sys2 = json(get("/api/systems"));
        expect("system.write.list", sys2.optInt("count") == baseSystems + 1, "count=" + sys2.optInt("count"));
        String del = postStamped("/api/system-delete/" + enc("测试体系.json"), "{}");
        expect("system.delete", del.contains("\"deleted\":true"), del);
        sys2 = json(get("/api/systems"));
        expect("system.delete.list", sys2.optInt("count") == baseSystems, "count=" + sys2.optInt("count"));

        JSONObject lineups = json(get("/api/lineups"));
        expect("lineups.teams", lineups.optJSONArray("teams").length() > 0,
                "teams=" + lineups.optJSONArray("teams").length());
        JSONObject index0 = lineups.optJSONObject("index");
        expect("lineups.index", index0 != null && index0.optJSONArray("order").length() > 0, "no order");

        // 阵容旧页守卫：错号 / 缺号 → 409；正确 stamp 写入后删除。
        Resp luWrong = req("/api/lineup/" + enc("测试阵容.json"), "POST",
                "{\"name\":\"测试阵容\",\"__build_id\":1}", loopback);
        expect("lineup.guard.wrong=409", luWrong.code == 409 && stale.equals(luWrong.doc.optString("error")), luWrong.body);
        Resp luMissing = req("/api/lineup/" + enc("测试阵容.json"), "POST",
                "{\"name\":\"测试阵容\"}", loopback);
        expect("lineup.guard.missing=409", luMissing.code == 409 && stale.equals(luMissing.doc.optString("error")), luMissing.body);
        String luAdd = postStamped("/api/lineup/" + enc("测试阵容.json"),
                "{\"name\":\"测试阵容\",\"members\":[4364]}");
        expect("lineup.write", luAdd.contains("\"ok\":true"), luAdd);
        String luDel = postStamped("/api/lineup-delete/" + enc("测试阵容.json"), "{}");
        expect("lineup.delete", luDel.contains("\"deleted\":true"), luDel);

        // 体系索引旧页守卫：错号 / 缺号 → 409；正确 stamp 写入。
        Resp idxWrong = req("/api/lineups-index", "POST",
                "{\"order\":[\"a\"],\"__build_id\":1}", loopback);
        expect("index.guard.wrong=409", idxWrong.code == 409 && stale.equals(idxWrong.doc.optString("error")), idxWrong.body);
        Resp idxMissing = req("/api/lineups-index", "POST",
                "{\"order\":[\"a\"]}", loopback);
        expect("index.guard.missing=409", idxMissing.code == 409 && stale.equals(idxMissing.doc.optString("error")), idxMissing.body);
        String idx = postStamped("/api/lineups-index",
                "{\"schema\":\"seer-lineups-index/1\",\"order\":[\"a\",\"b\"],\"selected\":\"a\",\"updated_at\":\"x\"}");
        expect("lineups-index.write", idx.contains("\"ok\":true"), idx);
        JSONObject i2 = json(get("/api/lineups")).optJSONObject("index");
        expect("lineups-index.read", i2.optString("selected").equals("a"), i2.toString());

        String preset = get("/api/state/role_presets.json");
        expect("state.read", preset.contains("role_presets"), preset.substring(0, Math.min(60, preset.length())));
        String missing = get("/api/state/nope.json");
        expect("state.404", missing.startsWith("404"), missing);

        // ---- edits：种子条数不写死，只要求非空；写请求带与 ping 一致的 build_id 过旧页守卫 ----
        JSONObject edits0 = json(get("/api/state/edits"));
        expect("edits.seeded", edits0.optJSONArray("edits").length() > 0,
                "rows=" + edits0.optJSONArray("edits").length());

        // 旧页守卫：错 build_id / 缺 build_id → 409；正确 build_id → 200，落盘无 stamp。
        Resp guardWrong = req("/api/state/edits", "POST",
                "{\"__build_id\":1,\"edits\":[{\"key\":\"4364\",\"note\":\"守卫错号\"}]}", loopback);
        expect("edits.guard.wrong=409", guardWrong.code == 409 && stale.equals(guardWrong.doc.optString("error")),
                guardWrong.body);
        Resp guardMissing = req("/api/state/edits", "POST",
                "{\"edits\":[{\"key\":\"4364\",\"note\":\"守卫缺号\"}]}", loopback);
        expect("edits.guard.missing=409", guardMissing.code == 409 && stale.equals(guardMissing.doc.optString("error")),
                guardMissing.body);

        String wr = postStamped("/api/state/edits",
                "{\"edits\":[{\"key\":\"4364\",\"note\":\"自测备注\",\"rating\":\"六星\"}],\"replace\":false}");
        expect("edits.write", wr.contains("\"ok\":true") && wr.contains("\"written\":2"), wr);
        JSONObject edits1 = json(get("/api/state/edits"));
        String note = "";
        JSONArray rows = edits1.optJSONArray("edits");
        for (int i = 0; i < rows.length(); i++) {
            JSONObject row = rows.optJSONObject(i);
            if (row.optInt("id") == 4364) note = row.optString("note");
        }
        expect("edits.roundtrip", note.equals("自测备注"), "note=" + note);

        // ---- 契约 B：/api/state/<name> 旧页守卫：错号/缺号 409，正确 200，落盘无 stamp ----
        Resp swWrong = req("/api/state/view_deletions.json", "POST",
                "{\"__build_id\":1,\"generated_at\":\"x\"}", loopback);
        expect("state.guard.wrong=409", swWrong.code == 409 && stale.equals(swWrong.doc.optString("error")),
                swWrong.body);
        Resp swMissing = req("/api/state/view_deletions.json", "POST",
                "{\"generated_at\":\"x\"}", loopback);
        expect("state.guard.missing=409", swMissing.code == 409 && stale.equals(swMissing.doc.optString("error")),
                swMissing.body);
        String state = postStamped("/api/state/view_deletions.json",
                "{\"generated_at\":\"x\",\"deleted\":{\"1\":true}}");
        expect("state.write", state.contains("\"ok\":true"), state);
        String back = get("/api/state/view_deletions.json");
        expect("state.strip", !back.contains("__build_id") && !back.contains("__page_mtime"), back);

        // ---- 契约 C：spirit_updates.json 服务端合并（base + incoming，对齐 state_merge.py） ----
        File su = new File(data, "state/spirit_updates.json");
        Files.createDirectories(su.getParentFile().toPath());
        String suBase = "{"
                + "\"spirits\":{\"1\":{\"name\":\"一\",\"updated_at\":\"2024-01-01T00:00:00Z\"},"
                + "\"2\":{\"name\":\"二\",\"updated_at\":\"2024-01-03T00:00:00Z\"},"
                + "\"3\":{\"name\":\"三\"},"
                + "\"5\":{\"name\":\"五\",\"updated_at\":\"2024-01-01T00:00:00Z\"},"
                + "\"9\":{\"name\":\"九\",\"updated_at\":\"2024-01-01T00:00:00Z\"}},"
                + "\"knowledge\":{\"element_types\":[\"水\",\"火\"],"
                + "\"term_owners\":{\"术语A\":[1,2]},\"extra_map\":{\"x\":1},\"keep_null\":{\"z\":1}},"
                + "\"meta\":{\"a\":1,\"shared\":\"base\"},\"top_base\":\"keep\",\"top_override\":\"base\"}";
        Files.write(su.toPath(), suBase.getBytes(StandardCharsets.UTF_8));
        String suIncoming = "{"
                + "\"spirits\":{\"1\":{\"name\":\"一新\",\"updated_at\":\"2024-01-02T00:00:00Z\"},"
                + "\"2\":{\"name\":\"二等\",\"updated_at\":\"2024-01-03T00:00:00Z\"},"
                + "\"3\":{\"name\":\"三入\"},"
                + "\"4\":{\"name\":\"四入\",\"updated_at\":\"2024-01-04T00:00:00Z\"},"
                + "\"5\":null},"
                + "\"knowledge\":{\"element_types\":[\"火\",\"草\"],"
                + "\"term_owners\":{\"术语A\":[2,3]},\"extra_map\":{\"y\":2},\"keep_null\":null},"
                + "\"meta\":{\"shared\":\"in\"},\"top_override\":\"in\"}";
        String updWr = postStamped("/api/state/spirit_updates.json", suIncoming);
        expect("state.updates.write", updWr.contains("\"ok\":true"), updWr);
        JSONObject updBack = json(get("/api/state/spirit_updates.json"));
        JSONObject updSpirits = updBack.optJSONObject("spirits");
        expect("state.updates.spirit1.new", "一新".equals(updSpirits.optJSONObject("1").optString("name")), updBack.toString());
        expect("state.updates.spirit2.equal", "二等".equals(updSpirits.optJSONObject("2").optString("name")), updBack.toString());
        expect("state.updates.spirit3", "三入".equals(updSpirits.optJSONObject("3").optString("name")), updBack.toString());
        expect("state.updates.spirit5.retained", "五".equals(updSpirits.optJSONObject("5").optString("name")), updBack.toString());
        expect("state.updates.spirit9.retained", "九".equals(updSpirits.optJSONObject("9").optString("name")), updBack.toString());
        expect("state.updates.spirit4.added", "四入".equals(updSpirits.optJSONObject("4").optString("name")), updBack.toString());
        JSONObject updKn = updBack.optJSONObject("knowledge");
        JSONArray et = updKn.optJSONArray("element_types");
        StringBuilder etJoin = new StringBuilder();
        if (et != null) for (int i = 0; i < et.length(); i++) etJoin.append(et.optString(i)).append(",");
        expect("state.updates.element_types.union", "水,火,草,".equals(etJoin.toString()), updBack.toString());
        JSONArray owners = updKn.optJSONObject("term_owners").optJSONArray("术语A");
        StringBuilder ownJoin = new StringBuilder();
        if (owners != null) for (int i = 0; i < owners.length(); i++) ownJoin.append(owners.optString(i)).append(",");
        expect("state.updates.term_owners.union", "1,2,3,".equals(ownJoin.toString()), updBack.toString());
        expect("state.updates.extra_map.merge", updKn.optJSONObject("extra_map").optInt("y") == 2
                && updKn.optJSONObject("extra_map").optInt("x") == 1, updBack.toString());
        expect("state.updates.keep_null.retained", updKn.optJSONObject("keep_null").optInt("z") == 1, updBack.toString());
        expect("state.updates.meta.merge", "in".equals(updBack.optJSONObject("meta").optString("shared"))
                && updBack.optJSONObject("meta").optInt("a") == 1, updBack.toString());
        expect("state.updates.top.override", "in".equals(updBack.optString("top_override"))
                && "keep".equals(updBack.optString("top_base")), updBack.toString());

        // ---- 契约 D：Origin 读 / 写 / OPTIONS 矩阵 ----
        // GET /api/ping：无 Origin / loopback / null / file:// → 200；外站 → 403。
        expect("origin.get.none", req("/api/ping", "GET", null, null).code == 200, "none");
        expect("origin.get.loopback", req("/api/ping", "GET", null, loopback).code == 200, "loopback");
        expect("origin.get.null", req("/api/ping", "GET", null, "null").code == 200, "null");
        expect("origin.get.file", req("/api/ping", "GET", null, "file:///x").code == 200, "file");
        expect("origin.get.evil=403", req("/api/ping", "GET", null, "http://evil.example").code == 403, "evil");
        // POST：仅 loopback 放行；无 Origin / null / file:// / 外站 → 403。
        String probeBody = "{\"__build_id\":" + buildId + ",\"v\":1}";
        expect("origin.post.none=403", req("/api/state/origin_probe.json", "POST", probeBody, null).code == 403, "none");
        expect("origin.post.loopback=200", req("/api/state/origin_probe.json", "POST", probeBody, loopback).code == 200, "loopback");
        expect("origin.post.null=403", req("/api/state/origin_probe.json", "POST", probeBody, "null").code == 403, "null");
        expect("origin.post.file=403", req("/api/state/origin_probe.json", "POST", probeBody, "file:///x").code == 403, "file");
        expect("origin.post.evil=403", req("/api/state/origin_probe.json", "POST", probeBody, "http://evil.example").code == 403, "evil");
        // OPTIONS：loopback → 204；null → 403。
        expect("origin.options.loopback=204", req("/api/ping", "OPTIONS", null, loopback).code == 204, "loopback");
        expect("origin.options.null=403", req("/api/ping", "OPTIONS", null, "null").code == 403, "null");

        // ---- 状态文件 GET：非对象文件（数组）应被 {"ok":true,"data":...} 包装（L2-12 契约） ----
        File arrayProbe = new File(data, "state/array_probe.json");
        Files.write(arrayProbe.toPath(), "[1,2,3,\"x\"]".getBytes(StandardCharsets.UTF_8));
        String arrayResp = get("/api/state/array_probe.json");
        JSONObject arrayDoc = json(arrayResp);
        JSONArray arrayData = arrayDoc.optJSONArray("data");
        expect("state.array.wrap", arrayDoc.optBoolean("ok") && arrayData != null && arrayData.length() == 4,
                arrayResp);

        // ---- warehouse-clear：非 POST → 405；无文件 cleared:false；有文件 cleared:true；忙 → 409 ----
        String clearGet = get("/api/warehouse-clear");
        expect("warehouse-clear.method", clearGet.startsWith("405"), clearGet);
        JSONObject clearGetDoc = json(clearGet);
        expect("warehouse-clear.method.json", !clearGetDoc.optBoolean("ok"), clearGetDoc.toString());

        String clearNone = post("/api/warehouse-clear", "{}");
        JSONObject clearNoneDoc = json(clearNone);
        expect("warehouse-clear.missing", clearNoneDoc.optBoolean("ok")
                && !clearNoneDoc.optBoolean("cleared"), clearNone);

        File warehouse = new File(data, "state/warehouse.json");
        Files.write(warehouse.toPath(), "{\"pets\":[]}".getBytes(StandardCharsets.UTF_8));
        String clearHit = post("/api/warehouse-clear", "{}");
        JSONObject clearHitDoc = json(clearHit);
        expect("warehouse-clear.present", clearHitDoc.optBoolean("ok")
                && clearHitDoc.optBoolean("cleared"), clearHit);

        setWarehouseBusy(server, true);
        String busy = post("/api/warehouse-clear", "{}");
        expect("warehouse-clear.busy", busy.startsWith("409"), busy);
        setWarehouseBusy(server, false);

        // ---- POST-only 端点：非 POST → 405「请使用 POST」（不真 POST 触发副作用） ----
        String off = get("/api/official-spirits");
        JSONObject offDoc = json(off);
        expect("official-spirits.method", off.startsWith("405") && "请使用 POST".equals(offDoc.optString("error")), off);

        String rebuild = get("/api/rebuild");
        JSONObject rbDoc = json(rebuild);
        expect("rebuild.method", rebuild.startsWith("405") && "请使用 POST".equals(rbDoc.optString("error")), rebuild);

        String peak = get("/api/peak-refresh");
        JSONObject pkDoc = json(peak);
        expect("peak.method", peak.startsWith("405") && "请使用 POST".equals(pkDoc.optString("error")), peak);

        String ac = get("/api/asset-cache");
        expect("asset-cache.method", ac.startsWith("405"), ac);

        // ---- 未知方法 PUT → 501「不支持的方法」 ----
        Resp put = req("/api/state/view_deletions.json", "PUT", "{\"x\":1}", loopback);
        expect("put.501", put.code == 501 && "不支持的方法".equals(put.doc.optString("error")), put.body);

        // ---- 静态/媒体路由：越权与白名单外扩展名 → 404 ----
        String nf = get("/assets/none.js");
        expect("static.404", nf.startsWith("404"), nf);
        String traversal = get("/assets/../seed.zip");
        expect("path.guard", traversal.startsWith("404"), traversal);
        String mediaUp = get("/media/../x");
        expect("media.traversal", mediaUp.startsWith("404"), mediaUp);
        String mediaExt = get("/media/pet/head/x.txt");
        expect("media.extension", mediaExt.startsWith("404"), mediaExt);

        server.stop();
        for (ServerSocket s : occupied) {
            try { s.close(); } catch (Exception ignored) { }
        }
        System.out.println(fails.isEmpty() ? "ALL PASS" : "FAIL " + fails.size());
        for (String f : fails) System.out.println(" - " + f);
        if (!fails.isEmpty()) System.exit(1);
    }

    /** 缺省 assetsDir：回退 staging；目录不存在 fail-closed；manifest 构建号不一致打印 warn。 */
    private static File resolveDefaultAssets() {
        File staging = new File("build/android/assets");
        if (!staging.isDirectory()) {
            throw new IllegalStateException("未显式传 assetsDir，且 staging 目录不存在：" + staging.getAbsolutePath());
        }
        warnIfStaleStaging(staging);
        return staging;
    }

    private static void warnIfStaleStaging(File staging) {
        try {
            File stManifest = new File(staging, "app/assets/data/manifest.json");
            File srcManifest = new File("assets/data/manifest.json");
            if (!stManifest.isFile() || !srcManifest.isFile()) return;
            long st = new JSONObject(new String(Files.readAllBytes(stManifest.toPath()), StandardCharsets.UTF_8))
                    .optLong("build_id", 0L);
            long src = new JSONObject(new String(Files.readAllBytes(srcManifest.toPath()), StandardCharsets.UTF_8))
                    .optLong("build_id", 0L);
            if (st != 0 && st != src) {
                System.out.println("[warn] 使用旧 staging：staging build_id=" + st + " 源 build_id=" + src);
            }
        } catch (Exception e) {
            System.out.println("[warn] staging manifest 比对失败：" + e.getMessage());
        }
    }

    private static void checkSeed(File data) {
        File systems = new File(data, "systems");
        File lineups = new File(data, "lineups");
        File edits = new File(data, "state/edits");
        expect("seed.systems", systems.listFiles() != null && systems.listFiles().length > 0,
                "files=" + (systems.listFiles() == null ? 0 : systems.listFiles().length));
        expect("seed.lineups", lineups.listFiles() != null && lineups.listFiles().length > 0,
                "files=" + (lineups.listFiles() == null ? 0 : lineups.listFiles().length));
        expect("seed.edits", edits.listFiles() != null && edits.listFiles().length > 0,
                "dirs=" + (edits.listFiles() == null ? 0 : edits.listFiles().length));
    }

    /** 存在性探针：非 200 视为素材缺失，打印 SKIP 不计失败；200 要求非空。 */
    private static void expectMedia(String name, String path) throws Exception {
        Resp r = req(path, "GET", null, null);
        if (r.code != 200) {
            System.out.println("SKIP " + name + " :: 素材缺失 HTTP " + r.code + " " + path);
            return;
        }
        expect(name, r.body.length() > 0, "bytes=" + r.body.length() + " " + path);
    }

    /** 白盒反射：拨动 LocalServer 的 warehouseBusy 标志，验证 409 忙分支。 */
    private static void setWarehouseBusy(LocalServer server, boolean v) throws Exception {
        Field f = LocalServer.class.getDeclaredField("warehouseBusy");
        f.setAccessible(true);
        ((AtomicBoolean) f.get(server)).set(v);
    }

    private static JSONObject json(String resp) throws Exception {
        int bar = resp.indexOf('|');
        return new JSONObject(resp.substring(bar + 1));
    }

    private static String enc(String s) throws Exception {
        return URLEncoder.encode(s, "UTF-8");
    }

    private static String get(String path) throws Exception {
        Resp r = req(path, "GET", null, loopback);
        return r.code + "|" + r.body;
    }

    private static String post(String path, String body) throws Exception {
        Resp r = req(path, "POST", body, loopback);
        return r.code + "|" + r.body;
    }

    /** 写请求注入与 ping 一致的 __build_id，过旧页守卫；Origin 走同源 loopback。 */
    private static String postStamped(String path, String body) throws Exception {
        JSONObject doc = new JSONObject(body);
        doc.put("__build_id", buildId);
        Resp r = req(path, "POST", doc.toString(), loopback);
        return r.code + "|" + r.body;
    }

    /** 原始 socket 请求：显式携带 Origin，返回状态码 / 响应体 / CORS 头 / 解析后 JSON。 */
    private static Resp req(String path, String method, String body, String origin) throws Exception {
        URL u = new URL(base + path);
        Socket s = new Socket(u.getHost(), u.getPort());
        s.setSoTimeout(20000);
        OutputStream os = s.getOutputStream();
        StringBuilder head = new StringBuilder();
        head.append(method).append(" ").append(u.getPath()).append(" HTTP/1.1\r\n");
        head.append("Host: ").append(u.getHost()).append(":").append(u.getPort()).append("\r\n");
        if (origin != null) head.append("Origin: ").append(origin).append("\r\n");
        byte[] bb = body == null ? new byte[0] : body.getBytes(StandardCharsets.UTF_8);
        head.append("Content-Type: application/json; charset=utf-8\r\n");
        head.append("Content-Length: ").append(bb.length).append("\r\n");
        head.append("Connection: close\r\n\r\n");
        os.write(head.toString().getBytes(StandardCharsets.ISO_8859_1));
        if (bb.length > 0) os.write(bb);
        os.flush();

        ByteArrayOutputStream raw = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        InputStream in = s.getInputStream();
        while ((n = in.read(buf)) > 0) raw.write(buf, 0, n);
        s.close();
        String all = new String(raw.toByteArray(), StandardCharsets.UTF_8);
        int sep = all.indexOf("\r\n\r\n");
        String headers = sep >= 0 ? all.substring(0, sep) : all;
        String bodyPart = sep >= 0 ? all.substring(sep + 4) : "";
        Resp r = new Resp();
        String first = headers.split("\r\n")[0];
        String[] st = first.split(" ");
        r.code = st.length >= 2 ? Integer.parseInt(st[1]) : 0;
        r.body = bodyPart;
        for (String line : headers.split("\r\n")) {
            if (line.toLowerCase(Locale.ROOT).startsWith("access-control-allow-origin:")) {
                r.acao = line.substring(line.indexOf(':') + 1).trim();
            }
        }
        try {
            r.doc = bodyPart.isEmpty() ? new JSONObject() : new JSONObject(bodyPart);
        } catch (Exception e) {
            r.doc = new JSONObject();
        }
        return r;
    }

    private static final class Resp {
        int code;
        String body;
        String acao;
        JSONObject doc;
    }

    private static void expect(String name, boolean ok, String detail) {
        if (ok) {
            System.out.println("ok   " + name);
        } else {
            fails.add(name + " :: " + detail);
            System.out.println("FAIL " + name + " :: " + detail);
        }
    }

    private static void deleteTree(File f) {
        if (f == null || !f.exists()) return;
        if (f.isDirectory()) {
            File[] kids = f.listFiles();
            if (kids != null) for (File k : kids) deleteTree(k);
        }
        f.delete();
    }
}
