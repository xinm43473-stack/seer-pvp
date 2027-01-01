package com.seerpeak.mobile;

import java.net.URI;
import java.net.URISyntaxException;
import java.util.Locale;

/**
 * 本地服务的 Host / Origin / 跳转边界，统一收口在这里，避免各处分头写前缀判断。
 * 只允许 127.0.0.1 / localhost / ::1，挡住 DNS rebinding 与跨站 POST。
 */
final class LoopbackPolicy {

    static final String APP_HOST = "127.0.0.1";

    private LoopbackPolicy() {
    }

    /** Host 头：只接受回环主机名和合法的可选端口。 */
    static boolean hostAllowed(String rawHost) {
        if (rawHost == null) return false;
        String value = rawHost.trim();
        if (value.isEmpty()) return false;
        String host;
        String port = null;
        if (value.startsWith("[")) {
            int end = value.indexOf(']');
            if (end < 0) return false;
            host = value.substring(1, end);
            if (end + 1 < value.length()) {
                if (value.charAt(end + 1) != ':') return false;
                port = value.substring(end + 2);
            }
        } else {
            int colon = value.lastIndexOf(':');
            if (colon >= 0) {
                if (value.indexOf(':') != colon) return false;
                host = value.substring(0, colon);
                port = value.substring(colon + 1);
            } else {
                host = value;
            }
        }
        if (port != null && !validPort(port)) return false;
        host = host.toLowerCase(Locale.ROOT);
        return "127.0.0.1".equals(host) || "localhost".equals(host) || "::1".equals(host);
    }

    private static boolean validPort(String raw) {
        if (raw == null || raw.isEmpty() || raw.length() > 5) return false;
        for (int i = 0; i < raw.length(); i++) {
            char c = raw.charAt(i);
            if (c < '0' || c > '9') return false;
        }
        int port;
        try {
            port = Integer.parseInt(raw);
        } catch (NumberFormatException e) {
            return false;
        }
        return port >= 1 && port <= 65535;
    }

    /** 浏览器 Origin 必须是带端口的本机 http 页面，不能带 userinfo / path / query。 */
    static boolean isLoopbackHttpOrigin(String origin) {
        if (origin == null) return false;
        String raw = origin.trim();
        if (raw.isEmpty()) return false;
        try {
            URI uri = new URI(raw);
            if (!"http".equalsIgnoreCase(uri.getScheme())) return false;
            if (uri.getRawUserInfo() != null) return false;
            if (uri.getRawPath() != null && !uri.getRawPath().isEmpty()) return false;
            if (uri.getRawQuery() != null || uri.getRawFragment() != null) return false;
            String host = uri.getHost();
            if (host == null) return false;
            host = host.toLowerCase(Locale.ROOT);
            if (!"127.0.0.1".equals(host) && !"localhost".equals(host)) return false;
            int port = uri.getPort();
            return port >= 1 && port <= 65535;
        } catch (URISyntaxException e) {
            return false;
        }
    }

    /**
     * 本机页面来源一律放行；file://（Origin: null）只允许读。
     * 与 state_bridge.py origin_allowed(origin, write) 同口径（入口先 trim）：
     * write=true（POST/DELETE/OPTIONS）必须来自 http://127.0.0.1 / http://localhost；
     * 读请求（GET/HEAD）额外放行 trim 后为空、字面量 "null" 与 file:// 来源。
     */
    static boolean originAllowed(String origin, boolean write) {
        if (isLoopbackHttpOrigin(origin)) return true;
        if (write) return false;
        if (origin == null) return true;
        String raw = origin.trim();
        return raw.isEmpty() || "null".equals(raw) || raw.startsWith("file://");
    }

    /** CORS 回显只给通过校验的本机来源，绝不回显任意 Origin。 */
    static String corsOrigin(String origin) {
        return isLoopbackHttpOrigin(origin) ? origin.trim() : null;
    }

    /** WebView 内允许直接加载的地址：只认 127.0.0.1 的 http 地址。 */
    static boolean appUrlAllowed(String url) {
        if (url == null) return false;
        try {
            URI uri = new URI(url.trim());
            if (!"http".equalsIgnoreCase(uri.getScheme())) return false;
            if (uri.getRawUserInfo() != null) return false;
            return APP_HOST.equals(uri.getHost()) && uri.getPort() >= 1 && uri.getPort() <= 65535;
        } catch (URISyntaxException e) {
            return false;
        }
    }
}