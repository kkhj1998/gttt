package icu.dshapi.gtintegral;

import android.content.Context;
import android.content.res.AssetManager;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.util.HashMap;
import java.util.Map;

/** 极简本地 HTTP：/api/v1/* 与 assets 静态资源 */
public class MiniHttpd {
    public static final int PORT = 8787;
    private final Context ctx;
    private final Store store;
    private volatile boolean running;

    public MiniHttpd(Context ctx, Store store) {
        this.ctx = ctx.getApplicationContext();
        this.store = store;
    }

    public void start() {
        running = true;
        Thread t = new Thread(() -> {
            ServerSocket ss;
            try {
                ss = new ServerSocket(PORT, 40, InetAddress.getByName("127.0.0.1"));
            } catch (Exception e) {
                return;
            }
            while (running) {
                try {
                    Socket s = ss.accept();
                    new Thread(() -> handle(s)).start();
                } catch (Exception ignored) { }
            }
        }, "gt-http");
        t.setDaemon(true);
        t.start();
    }

    private void handle(Socket s) {
        try (Socket sock = s) {
            InputStream in = sock.getInputStream();
            OutputStream out = sock.getOutputStream();
            String line = readLine(in);
            if (line == null) return;
            String[] parts = line.split(" ");
            if (parts.length < 2) return;
            String method = parts[0];
            String path = parts[1];
            int q = path.indexOf('?');
            if (q >= 0) path = path.substring(0, q);

            Map<String, String> headers = new HashMap<>();
            String h;
            int len = 0;
            while ((h = readLine(in)) != null && !h.isEmpty()) {
                int c = h.indexOf(':');
                if (c > 0) {
                    String k = h.substring(0, c).trim().toLowerCase();
                    String v = h.substring(c + 1).trim();
                    headers.put(k, v);
                    if (k.equals("content-length")) {
                        try { len = Integer.parseInt(v); } catch (Exception ignored) { }
                    }
                }
            }
            byte[] body = new byte[len];
            int off = 0;
            while (off < len) {
                int r = in.read(body, off, len - off);
                if (r < 0) break;
                off += r;
            }
            String json = new String(body, "UTF-8");

            if (path.startsWith("/api/")) {
                respond(out, 200, "application/json; charset=utf-8", route(method, path, json).getBytes("UTF-8"));
            } else {
                serveAsset(out, path);
            }
        } catch (Exception ignored) { }
    }

    private String route(String method, String path, String body) {
        try {
            if (path.equals("/api/v1/status")) {
                JSONObject o = new JSONObject();
                o.put("user", userJson());
                o.put("summary", Engine.summary(store));
                o.put("logs", store.logs());
                o.put("settings", store.settings());
                return o.toString();
            }
            if (path.equals("/api/v1/site")) {
                JSONObject o = new JSONObject();
                o.put("register_open", false).put("trial_days", 0).put("admin_qq", "");
                return o.toString();
            }
            if (path.equals("/api/v1/theme")) {
                return "{\"ok\":true}";
            }
            if (path.equals("/api/v1/task/start")) {
                store.setEngineOn(true);
                store.log("info", "挂机引擎已启动");
                tickAsync();
                return "{\"ok\":true,\"message\":\"已启动\"}";
            }
            if (path.equals("/api/v1/task/stop")) {
                store.setEngineOn(false);
                store.log("info", "挂机引擎已停止");
                return "{\"ok\":true}";
            }
            if (path.equals("/api/v1/task/run")) {
                if (!store.bound()) return "{\"error\":\"请先绑定广铁授权\"}";
                tickAsync();
                return "{\"ok\":true,\"message\":\"已执行一轮\"}";
            }
            if (path.equals("/api/v1/settings")) {
                JSONObject in = new JSONObject(body);
                JSONObject cfg = store.settings();
                String[] bools = {"sign", "read", "like", "share", "comment", "video", "step"};
                for (String k : bools) if (in.has(k)) cfg.put(k, in.optBoolean(k));
                if (in.has("read_interval")) cfg.put("read_interval", Math.max(60, Math.min(360, in.optInt("read_interval", 120))));
                if (in.has("comment_daily")) cfg.put("comment_daily", Math.max(1, Math.min(5, in.optInt("comment_daily", 5))));
                if (in.has("comment_interval")) cfg.put("comment_interval", Math.max(600, in.optInt("comment_interval", 1200)));
                if (in.has("comment_pool")) {
                    JSONArray arr = new JSONArray();
                    Object raw = in.opt("comment_pool");
                    if (raw instanceof JSONArray) {
                        JSONArray src = (JSONArray) raw;
                        for (int i = 0; i < Math.min(20, src.length()); i++) {
                            String s = src.optString(i, "").trim();
                            if (!s.isEmpty()) arr.put(s);
                        }
                    } else {
                        String[] lines = in.optString("comment_pool", "").split("\n");
                        for (String s : lines) {
                            s = s.trim();
                            if (!s.isEmpty() && arr.length() < 20) arr.put(s);
                        }
                    }
                    cfg.put("comment_pool", arr);
                }
                store.saveSettings(cfg);
                JSONObject res = new JSONObject().put("ok", true).put("settings", cfg);
                return res.toString();
            }
            if (path.equals("/api/v1/bind") || path.equals("/api/v1/bind/token")) {
                String raw = new JSONObject(body).optString("url",
                        new JSONObject(body).optString("token", ""));
                String code = extractCode(raw);
                if (code == null && raw.length() > 25 && !raw.contains(".")) code = raw;
                try {
                    if (code != null) {
                        JSONObject ex = GtApi.exchange(code, raw.startsWith("http") ? raw : null);
                        String token = ex.optString("token", "");
                        JSONObject user = ex.optJSONObject("user");
                        String mobile = user == null ? null : user.optString("mobile", null);
                        String nick = user == null ? "" : user.optString("name", "");
                        store.saveToken(token, mobile, nick);
                        store.setEngineOn(true);
                        store.log("success", "广铁授权绑定成功" + (mobile == null ? "" : "（" + mobile + "）"));
                        tickAsync();
                        JSONObject res = new JSONObject().put("ok", true);
                        if (mobile != null) res.put("mobile", mobile);
                        res.put("nick", nick);
                        return res.toString();
                    }
                } catch (Exception e) {
                    store.log("warn", "绑定失败：" + e.getMessage());
                    return new JSONObject().put("error", e.getMessage()).toString();
                }
                // 直接给令牌
                store.saveToken(raw.trim(), null, "");
                store.setEngineOn(true);
                store.log("success", "已保存令牌");
                return "{\"ok\":true}";
            }
            if (path.equals("/api/v1/bind/probe")) {
                String raw = new JSONObject(body).optString("url", "");
                String code = extractCode(raw);
                if (code == null) return new JSONObject().put("ok", false).put("message", "没识别到授权码").toString();
                try {
                    JSONObject ex = GtApi.exchange(code, raw.startsWith("http") ? raw : null);
                    return new JSONObject().put("ok", true)
                            .put("message", "换票成功，可直接绑定").toString();
                } catch (Exception e) {
                    return new JSONObject().put("ok", false)
                            .put("message", e.getMessage()).toString();
                }
            }
            if (path.equals("/api/v1/bind/clear")) {
                store.clearToken();
                store.log("warn", "已解绑广铁账号");
                return "{\"ok\":true}";
            }
            return "{\"error\":\"接口不存在\"}";
        } catch (Exception e) {
            return "{\"error\":\"" + (e.getMessage() == null ? "服务器内部错误" : e.getMessage().replace("\"", "'")) + "\"}";
        }
    }

    private static String extractCode(String raw) {
        if (raw == null) return null;
        java.util.regex.Matcher m = java.util.regex.Pattern
                .compile("(?:[?&]|^)(?:code|usercode)=([A-Za-z0-9_\\-]{20,})").matcher(raw);
        if (m.find()) return m.group(1);
        return null;
    }

    private JSONObject userJson() {
        JSONObject u = new JSONObject();
        try {
            u.put("username", "local");
            u.put("is_admin", false);
            u.put("gt_mobile", store.mobile());
            u.put("bound", store.bound());
            u.put("engine_on", store.engineOn());
            u.put("push_key_set", false);
        } catch (Exception ignored) { }
        return u;
    }

    private void tickAsync() {
        new Thread(() -> Engine.tick(store), "gt-tick").start();
    }

    private void serveAsset(OutputStream out, String path) {
        try {
            String name = path.equals("/") ? "web/index.html" : "web" + path;
            if (name.contains("..")) name = "web/index.html";
            AssetManager am = ctx.getAssets();
            InputStream in;
            try {
                in = am.open(name);
            } catch (Exception e) {
                in = am.open("web/index.html");
                name = "index.html";
            }
            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) bos.write(buf, 0, n);
            in.close();
            String type = contentType(name);
            respond(out, 200, type, bos.toByteArray());
        } catch (Exception e) {
            try {
                respond(out, 500, "text/plain; charset=utf-8", "load failed".getBytes("UTF-8"));
            } catch (Exception ignored) { }
        }
    }

    private static String contentType(String name) {
        if (name.endsWith(".html")) return "text/html; charset=utf-8";
        if (name.endsWith(".css")) return "text/css; charset=utf-8";
        if (name.endsWith(".js")) return "text/javascript; charset=utf-8";
        if (name.endsWith(".png")) return "image/png";
        if (name.endsWith(".webmanifest")) return "application/manifest+json";
        return "application/octet-stream";
    }

    private static void respond(OutputStream out, int code, String type, byte[] body) throws Exception {
        String head = "HTTP/1.1 " + code + " OK\r\n"
                + "Content-Type: " + type + "\r\n"
                + "Content-Length: " + body.length + "\r\n"
                + "Cache-Control: no-store\r\n"
                + "Connection: close\r\n\r\n";
        out.write(head.getBytes("UTF-8"));
        out.write(body);
        out.flush();
    }

    private static String readLine(InputStream in) throws Exception {
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        int c;
        while ((c = in.read()) != -1) {
            if (c == '\n') break;
            if (c != '\r') b.write(c);
        }
        if (c == -1 && b.size() == 0) return null;
        return new String(b.toByteArray(), "UTF-8");
    }
}