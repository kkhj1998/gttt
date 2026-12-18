package icu.dshapi.gtintegral;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/** 平台接口：换票走微信网关，业务全走 mgt.gtrmt.cn */
public class GtApi {
    public static final String GW = "https://ali.gtrmt.cn:8895";
    public static final String BIZ = "https://mgt.gtrmt.cn";
    private static final String UA =
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
                    + "(KHTML, like Gecko) Mobile/15E148 MicroMessenger/8.0.49";

    private final String token;

    public GtApi(String token) {
        this.token = token;
    }

    public static JSONObject call(String base, String path, JSONObject body, String token) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(base + path).openConnection();
        c.setRequestMethod(body == null ? "GET" : "POST");
        c.setConnectTimeout(15000);
        c.setReadTimeout(20000);
        c.setRequestProperty("Content-Type", "application/json;charset=utf-8");
        c.setRequestProperty("Accept", "application/json, text/plain, */*");
        c.setRequestProperty("User-Agent", UA);
        c.setRequestProperty("Origin", "https://gt-wx.gtrmt.cn");
        c.setRequestProperty("Referer", "https://gt-wx.gtrmt.cn/");
        c.setRequestProperty("agentid", "1000031");
        if (token != null) c.setRequestProperty("Authorization", "Bearer " + token);
        if (body != null) {
            c.setDoOutput(true);
            OutputStream os = c.getOutputStream();
            os.write(body.toString().getBytes("UTF-8"));
            os.close();
        }
        int code = c.getResponseCode();
        InputStream in = code >= 400 ? c.getErrorStream() : c.getInputStream();
        String raw = read(in);
        if (code == 401 || raw.toLowerCase().contains("invalid token")) {
            throw new Exception("授权令牌无效或已过期");
        }
        JSONObject o;
        try {
            o = new JSONObject(raw);
        } catch (Exception e) {
            throw new Exception("返回非 JSON（HTTP " + code + "）：" + cut(raw));
        }
        Object rc = o.opt("retCode");
        if (rc instanceof String) {
            String s = ((String) rc).toLowerCase();
            if (!s.contains("success") && !s.equals("ok") && !s.contains("成功")) {
                throw new Exception("接口返回：" + rc);
            }
        } else if (rc instanceof Number) {
            int n = ((Number) rc).intValue();
            if (n != 0 && n != 1001) {
                throw new Exception("接口返回：" + o.optString("retMsg", String.valueOf(n)));
            }
        }
        return o;
    }

    private static String read(InputStream in) throws Exception {
        if (in == null) return "";
        BufferedReader r = new BufferedReader(new InputStreamReader(in, "UTF-8"));
        StringBuilder sb = new StringBuilder();
        String line;
        while ((line = r.readLine()) != null) sb.append(line);
        r.close();
        return sb.toString();
    }

    private static String cut(String s) {
        return s.length() > 100 ? s.substring(0, 100) : s;
    }

    /* ---------- 换票 ---------- */
    public static JSONObject exchange(String code, String url) throws Exception {
        JSONObject body = new JSONObject();
        body.put("url", url == null || url.isEmpty() ? "https://gt-wx.gtrmt.cn/?path=zd&code=" + code : url);
        body.put("usercode", code);
        body.put("agentid", "1000031");
        JSONObject o = call(GW, "/wx/check", body, null);
        if (o.has("err")) {
            throw new Exception("授权码无效或已过期，请重新获取授权链接并在 5 分钟内绑定");
        }
        if (o.optString("token", "").isEmpty()) {
            throw new Exception("换票返回里没有 token");
        }
        return o;
    }

    /* ---------- 积分 ---------- */
    public JSONObject integral() throws Exception {
        return call(BIZ, "/services/gttt-integral-mgt/wxIntegral/userIntegral", new JSONObject(), token);
    }

    public JSONArray contents() throws Exception {
        JSONObject o = call(BIZ, "/services/gttt-content-mgt-get/wxContent/contentList",
                new JSONObject().put("page", 1).put("pageSize", 20), token);
        JSONArray v = o.optJSONArray("value");
        return v == null ? new JSONArray() : v;
    }

    public void sign() throws Exception {
        call(BIZ, "/services/gttt-integral-mgt/integral/sign", new JSONObject(), token);
    }

    public void read(String cid, String title) throws Exception {
        JSONObject b = new JSONObject();
        b.put("_cid", cid).put("title", title).put("status", "1").put("contentType", "wxContent");
        call(BIZ, "/services/gttt-integral-mgt/integral/countIntegral", b, token);
    }

    public void readTime(String cid, String title, int secs) throws Exception {
        JSONObject open = new JSONObject();
        open.put("_cid", cid).put("title", title).put("startTime", 0)
                .put("readingTime", secs).put("contentType", "zhijiaoContent");
        JSONObject o = call(BIZ, "/services/gttt-integral-mgt/integral/readingTimeIntegral", open, token);
        String id = o.optString("id", "");
        if (id.isEmpty()) return;
        JSONObject add = new JSONObject().put("id", id).put("readingTime", Math.min(secs, 150));
        call(BIZ, "/services/gttt-integral-mgt/integral/addReadingTimeIntegral", add, token);
    }

    public void like(String cid, String title) throws Exception {
        call(BIZ, "/services/gttt-content-mgt-get/like/like",
                new JSONObject().put("_cid", cid), token);
        call(BIZ, "/services/gttt-integral-mgt/integral/likeIntegral",
                new JSONObject().put("_cid", cid).put("title", title), token);
    }

    public void share(String cid, String title) throws Exception {
        String type = "onMenuShareTimeline";
        call(BIZ, "/services/gttt-content-mgt-get/share/share",
                new JSONObject().put("_cid", cid).put("shareType", type), token);
        call(BIZ, "/services/gttt-integral-mgt/integral/shareIntegral",
                new JSONObject().put("_cid", cid).put("title", title).put("shareType", type), token);
    }

    public void comment(String cid, String text) throws Exception {
        call(BIZ, "/services/gttt-content-mgt-get/comment/comment",
                new JSONObject().put("_cid", cid).put("comment", text), token);
    }

    public void video(int secs) throws Exception {
        JSONObject list = call(BIZ, "/services/gttt-zhijiao-mgt/gtrmtVideo/getResourceList",
                new JSONObject().put("page", 1).put("pageSize", 5), token);
        JSONArray arr = list.optJSONArray("value");
        if (arr == null || arr.length() == 0) throw new Exception("没有可观看的视频");
        JSONObject v = arr.optJSONObject(0);
        String assetId = v == null ? "" : v.optString("assetId", "");
        String title = v == null ? "企业号视频" : v.optString("resName", "企业号视频");
        if (assetId.isEmpty()) throw new Exception("视频 id 为空");
        JSONObject b = new JSONObject();
        b.put("_cid", assetId).put("assetId", assetId).put("title", title)
                .put("readingTime", secs).put("startTime", 0).put("endTime", secs)
                .put("state", "playing").put("long", secs).put("videoType", "zhijiaoVideo");
        call(BIZ, "/services/gttt-zhijiao-mgt/gtrmtVideo/updateVideoLog", b, token);
        call(BIZ, "/services/gttt-integral-mgt/integral/headvideoIntegral", b, token);
    }

    public int step() throws Exception {
        String day = new java.text.SimpleDateFormat("yyyy-MM-dd", java.util.Locale.US)
                .format(new java.util.Date());
        int got = 0;
        String[] suffixes = {"-5000", "-10000"};
        for (String s : suffixes) {
            JSONObject b = new JSONObject();
            b.put("_cid", day + s).put("title", day + s).put("type", "stepIntegral");
            try {
                call(BIZ, "/services/gttt-integral-mgt/integral/stepIntegral", b, token);
                got++;
            } catch (Exception ignored) { }
        }
        return got;
    }
}