package icu.dshapi.gtintegral;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/** 本地存储：令牌、设置、日志、每日快照（单用户） */
public class Store {
    private static final String PREF = "gt";
    private final SharedPreferences sp;

    public Store(Context c) {
        sp = c.getApplicationContext().getSharedPreferences(PREF, Context.MODE_PRIVATE);
    }

    public static String today() {
        return new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date());
    }

    public static String nowIso() {
        return new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US).format(new Date());
    }

    /* ---------- 令牌 ---------- */
    public String token() { return sp.getString("token", null); }
    public String mobile() { return sp.getString("mobile", null); }
    public String nick() { return sp.getString("nick", ""); }
    public String boundAt() { return sp.getString("boundAt", null); }

    public void saveToken(String token, String mobile, String nick) {
        sp.edit().putString("token", token)
                .putString("mobile", mobile)
                .putString("nick", nick == null ? "" : nick)
                .putString("boundAt", nowIso())
                .putString("lastError", "")
                .apply();
    }

    public void clearToken() {
        sp.edit().remove("token").remove("mobile").remove("nick").remove("boundAt")
                .putBoolean("engineOn", false).apply();
    }

    public boolean bound() { return token() != null && token().length() > 20; }

    /* ---------- 引擎 ---------- */
    public boolean engineOn() { return sp.getBoolean("engineOn", true); }
    public void setEngineOn(boolean on) { sp.edit().putBoolean("engineOn", on).apply(); }

    public String lastError() { return sp.getString("lastError", ""); }
    public void setLastError(String e) { sp.edit().putString("lastError", e == null ? "" : e).apply(); }

    public String lastSeen() { return sp.getString("lastSeen", ""); }
    public void setLastSeen(String t) { sp.edit().putString("lastSeen", t).apply(); }

    /* ---------- 设置 ---------- */
    public JSONObject settings() {
        JSONObject o;
        try {
            o = new JSONObject(sp.getString("settings", "{}"));
        } catch (Exception e) {
            o = new JSONObject();
        }
        def(o, "sign", true);
        def(o, "read", true);
        def(o, "like", true);
        def(o, "share", true);
        def(o, "comment", true);
        def(o, "video", true);
        def(o, "step", true);
        def(o, "read_interval", 120);
        def(o, "comment_interval", 1200);
        def(o, "comment_daily", 5);
        if (!o.has("comment_pool")) {
            JSONArray arr = new JSONArray();
            try {
                arr.put("安全意识要时刻在线，班前多看一眼、多问一句，很多隐患就挡住了。");
                arr.put("预防为主、防消结合，制度记在心里，动作落在手上。");
                arr.put("人民铁路为人民，岗位虽小责任不小，把每件小事做扎实。");
                arr.put("内容很实用，已转给班组同事一起学，互相提醒比一个人记更牢。");
                arr.put("集团发展离不开每个人的努力，从自己岗位做起，共勉。");
                arr.put("读后有启发，希望多推送这类贴近一线的务实内容。");
                arr.put("学到的不只是知识，更是习惯，下班回家也把安全这根弦绷紧。");
            } catch (Exception ignored) { }
            try { o.put("comment_pool", arr); } catch (Exception ignored) { }
        }
        return o;
    }

    private static void def(JSONObject o, String k, Object v) {
        if (!o.has(k)) {
            try { o.put(k, v); } catch (Exception ignored) { }
        }
    }

    public void saveSettings(JSONObject o) {
        sp.edit().putString("settings", o.toString()).apply();
    }

    /* ---------- 日志 ---------- */
    public void log(String level, String msg) {
        JSONArray arr;
        try {
            arr = new JSONArray(sp.getString("logs", "[]"));
        } catch (Exception e) {
            arr = new JSONArray();
        }
        JSONObject row = new JSONObject();
        try {
            row.put("ts", nowIso());
            row.put("level", level);
            row.put("message", msg);
        } catch (Exception ignored) { }
        JSONArray out = new JSONArray();
        out.put(row);
        int keep = Math.min(arr.length(), 79);
        for (int i = 0; i < keep; i++) {
            try { out.put(arr.get(i)); } catch (Exception ignored) { }
        }
        sp.edit().putString("logs", out.toString()).apply();
    }

    public JSONArray logs() {
        try {
            return new JSONArray(sp.getString("logs", "[]"));
        } catch (Exception e) {
            return new JSONArray();
        }
    }

    public void clearLogs() { sp.edit().putString("logs", "[]").apply(); }

    /* ---------- 每日快照 ---------- */
    public JSONObject daily() {
        String day = sp.getString("dailyDay", "");
        if (!today().equals(day)) {
            sp.edit().putString("dailyDay", today()).putInt("dailyTotal", 0)
                    .putString("dailyItems", "{}").apply();
        }
        JSONObject o = new JSONObject();
        try {
            o.put("total", sp.getInt("dailyTotal", 0));
            o.put("items", new JSONObject(sp.getString("dailyItems", "{}")));
        } catch (Exception ignored) { }
        return o;
    }

    public void saveDaily(int total, JSONObject items) {
        sp.edit().putString("dailyDay", today()).putInt("dailyTotal", total)
                .putString("dailyItems", items.toString())
                .putString("history_" + today(), String.valueOf(total))
                .apply();
    }

    public int history(String day) {
        return sp.getInt("history_" + day, 0);
    }

    public void setItemDone(String key) {
        sp.edit().putLong("done_" + today() + "_" + key, System.currentTimeMillis()).apply();
    }

    public boolean itemDone(String key) {
        return sp.getLong("done_" + today() + "_" + key, 0L) > 0;
    }

    public int itemCount(String key) { return sp.getInt("cnt_" + today() + "_" + key, 0); }

    public void setItemCount(String key, int n) {
        sp.edit().putInt("cnt_" + today() + "_" + key, n).apply();
    }

    public String lastRun(String key) { return sp.getString("last_" + today() + "_" + key, ""); }

    public void setLastRun(String key) {
        sp.edit().putString("last_" + today() + "_" + key, nowIso()).apply();
    }
}