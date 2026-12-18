package icu.dshapi.gtintegral;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.Random;

/** 任务引擎：分项调度、拟人节律、日志 */
public class Engine {
    public static final int CAP = 45;
    public static final String[] KEYS = {"sign", "read", "read_time", "video", "video_time", "like", "share", "comment", "step"};
    public static final String[] NAMES = {"签到", "阅读文章", "阅读时长", "收看视频", "视频时长", "点赞", "分享", "留言", "每日步数"};
    public static final String[] DESCS = {
            "每日签到，可增加一个积分", "每有效阅读一篇文章", "阅读时长累计满 1 分钟",
            "每有效观看一个", "视频时长累计满 1 分钟", "每点赞两条内容积一分",
            "每分享一篇内容", "留言被采用后计分", "每天达到 3000 步加一，5000 步再加一"
    };
    public static final int[] TOPS = {1, 8, 6, 2, 6, 5, 10, 5, 2};

    private static final Random RND = new Random();
    private static long lastTick = 0;

    private static int idx(String key) {
        for (int i = 0; i < KEYS.length; i++) if (KEYS[i].equals(key)) return i;
        return -1;
    }

    private static final String[] MAP_KEYS = {
            "signIntegral", "clickIntegral", "readingTimeIntegral", "readingVideoIntegral",
            "readingVideoTimeCountIntegral", "likeIntegral", "shareIntegral", "commentIntegral", "stepIntegral"
    };

    /** 读取当日分项（平台优先，失败回落本地） */
    public static JSONObject items(Store st, JSONObject integral) {
        JSONObject local = st.daily().optJSONObject("items");
        JSONObject out = new JSONObject();
        for (int i = 0; i < KEYS.length; i++) {
            int v = local == null ? 0 : local.optInt(KEYS[i], 0);
            if (integral != null) {
                JSONObject rd = integral.optJSONObject("retData");
                if (rd != null) v = rd.optInt(MAP_KEYS[i], v);
            }
            try { out.put(KEYS[i], v); } catch (Exception ignored) { }
        }
        return out;
    }

    public static int total(JSONObject items) {
        int t = 0;
        for (String k : KEYS) t += items.optInt(k, 0);
        return t;
    }

    public static JSONObject summary(Store st) {
        JSONObject integral = null;
        boolean mock = false;
        if (st.bound()) {
            try {
                integral = new GtApi(st.token()).integral();
            } catch (Exception e) {
                st.setLastError(e.getMessage());
            }
        } else {
            mock = true;
        }
        JSONObject dayItems = items(st, integral);
        st.saveDaily(total(dayItems), dayItems);

        JSONObject s = new JSONObject();
        try {
            s.put("today_total", total(dayItems));
            s.put("cap_total", CAP);
            s.put("engine_on", st.engineOn());
            s.put("bound", st.bound());
            s.put("mock", mock);
            s.put("human", true);
            s.put("daily_goal", CAP);
            s.put("last_seen", st.lastSeen());
            s.put("last_error", st.lastError());
            s.put("comment_used", st.itemCount("comment"));
            s.put("comment_cap", st.settings().optInt("comment_daily", 5));

            JSONArray list = new JSONArray();
            for (int i = 0; i < KEYS.length; i++) {
                JSONObject it = new JSONObject();
                it.put("key", KEYS[i]).put("name", NAMES[i]).put("desc", DESCS[i])
                        .put("got", dayItems.optInt(KEYS[i], 0)).put("top", TOPS[i]);
                list.put(it);
            }
            s.put("items", list);

            JSONArray trend = new JSONArray();
            SimpleDateFormat f = new SimpleDateFormat("yyyy-MM-dd", Locale.US);
            long now = System.currentTimeMillis();
            for (int d = 6; d >= 0; d--) {
                String day = f.format(new Date(now - d * 86400000L));
                JSONObject t = new JSONObject();
                t.put("day", day).put("total", st.history(day));
                trend.put(t);
            }
            s.put("trend", trend);

            if (st.bound() && st.boundAt() != null) {
                try {
                    Date bt = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US).parse(st.boundAt());
                    double days = (bt.getTime() + 4L * 86400000L - now) / 86400000.0;
                    s.put("bind_days_left", Math.round(days * 10) / 10.0);
                } catch (Exception ignored) { }
            }
        } catch (Exception ignored) { }
        return s;
    }

    private static long minutesSince(String iso) {
        if (iso == null || iso.isEmpty()) return 99999;
        try {
            Date d = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US).parse(iso);
            return (System.currentTimeMillis() - d.getTime()) / 60000L;
        } catch (Exception e) {
            return 99999;
        }
    }

    private static void sleepJitter() {
        try {
            Thread.sleep(300 + RND.nextInt(900));
        } catch (InterruptedException ignored) { }
    }

    /** 一轮调度；返回是否有动作 */
    public static synchronized void tick(Store st) {
        if (!st.bound() || !st.engineOn()) return;
        if (System.currentTimeMillis() - lastTick < 90_000L) return;
        lastTick = System.currentTimeMillis();
        st.setLastSeen(Store.nowIso());

        JSONObject integral = null;
        try {
            integral = new GtApi(st.token()).integral();
            st.setLastError("");
        } catch (Exception e) {
            st.setLastError(e.getMessage());
            st.log("error", "积分同步失败：" + e.getMessage());
            if (e.getMessage() != null && e.getMessage().contains("授权")) {
                st.setEngineOn(false);
            }
            return;
        }

        JSONObject cur = items(st, integral);
        int today = total(cur);
        st.saveDaily(today, cur);
        if (today >= CAP) return;

        JSONObject cfg = st.settings();
        GtApi api = new GtApi(st.token());

        // 1) 签到
        if (cfg.optBoolean("sign", true) && cur.optInt("sign") < 1 && !st.itemDone("sign")) {
            try {
                api.sign();
                st.setItemDone("sign");
                st.log("success", "签到完成 +1 分");
                sleepJitter();
            } catch (Exception e) {
                st.log("warn", "签到失败：" + e.getMessage());
            }
        }

        // 2) 阅读 + 时长
        int gapMin = Math.max(2, cfg.optInt("read_interval", 120) / 40);
        if (cfg.optBoolean("read", true) && cur.optInt("read") < 8 && minutesSince(st.lastRun("read")) >= gapMin) {
            if (RND.nextInt(100) < 15) {
                st.setLastRun("read");
                st.log("info", "这轮先不读，稍后再看");
            } else {
                try {
                    JSONArray arr = api.contents();
                    if (arr.length() > 0) {
                        JSONObject it = arr.optJSONObject(RND.nextInt(arr.length()));
                        String cid = it == null ? "" : it.optString("_cid", it.optString("id", ""));
                        String title = it == null ? "" : it.optString("title", "");
                        if (!cid.isEmpty()) {
                            api.read(cid, title);
                            int n = st.itemCount("read") + 1;
                            st.setItemCount("read", n);
                            st.log("success", "阅读《" + shorten(title) + "》 +1 分（" + n + "/8）");
                            sleepJitter();
                            if (cur.optInt("read_time") < 6) {
                                int secs = 45 + RND.nextInt(70);
                                api.readTime(cid, title, secs);
                                st.log("success", "阅读时长累计 " + secs + " 秒");
                            }
                        }
                    }
                } catch (Exception e) {
                    st.log("warn", "阅读失败：" + e.getMessage());
                }
                st.setLastRun("read");
            }
        }

        // 3) 视频
        if (cfg.optBoolean("video", true) && (cur.optInt("video") < 2 || cur.optInt("video_time") < 6)
                && minutesSince(st.lastRun("video")) >= 8 && RND.nextInt(100) >= 20) {
            try {
                api.video(60 + RND.nextInt(45));
                st.log("success", "视频观看已上报");
                sleepJitter();
            } catch (Exception e) {
                st.log("warn", "视频失败：" + e.getMessage());
            }
            st.setLastRun("video");
        }

        // 4) 点赞（每 2 条 1 分）
        if (cfg.optBoolean("like", true) && cur.optInt("like") < 5
                && minutesSince(st.lastRun("like")) >= 3 && RND.nextInt(100) >= 25) {
            try {
                JSONArray arr = api.contents();
                if (arr.length() > 0) {
                    JSONObject it = arr.optJSONObject(RND.nextInt(arr.length()));
                    String cid = it == null ? "" : it.optString("_cid", "");
                    String title = it == null ? "" : it.optString("title", "");
                    if (!cid.isEmpty()) {
                        api.like(cid, title);
                        st.setItemCount("like", st.itemCount("like") + 1);
                        st.log("success", "点赞《" + shorten(title) + "》");
                        sleepJitter();
                    }
                }
            } catch (Exception e) {
                st.log("warn", "点赞失败：" + e.getMessage());
            }
            st.setLastRun("like");
        }

        // 5) 分享（+2/次）
        if (cfg.optBoolean("share", true) && cur.optInt("share") < 10
                && minutesSince(st.lastRun("share")) >= 5 && RND.nextInt(100) >= 30) {
            try {
                JSONArray arr = api.contents();
                if (arr.length() > 0) {
                    JSONObject it = arr.optJSONObject(RND.nextInt(arr.length()));
                    String cid = it == null ? "" : it.optString("_cid", "");
                    String title = it == null ? "" : it.optString("title", "");
                    if (!cid.isEmpty()) {
                        api.share(cid, title);
                        st.log("success", "分享《" + shorten(title) + "》 +2 分");
                        sleepJitter();
                    }
                }
            } catch (Exception e) {
                st.log("warn", "分享失败：" + e.getMessage());
            }
            st.setLastRun("share");
        }

        // 6) 留言
        int cap = Math.max(1, Math.min(5, cfg.optInt("comment_daily", 5)));
        if (cfg.optBoolean("comment", true) && st.itemCount("comment") < cap
                && minutesSince(st.lastRun("comment")) >= 20 && RND.nextInt(100) >= 20) {
            try {
                JSONArray arr = api.contents();
                if (arr.length() > 0) {
                    JSONObject it = arr.optJSONObject(0);
                    String cid = it == null ? "" : it.optString("_cid", "");
                    JSONArray pool = cfg.optJSONArray("comment_pool");
                    String text = "学习了，感谢集团分享。";
                    if (pool != null && pool.length() > 0) {
                        text = pool.optString(RND.nextInt(pool.length()), text);
                    }
                    if (!cid.isEmpty()) {
                        api.comment(cid, text);
                        st.setItemCount("comment", st.itemCount("comment") + 1);
                        st.log("info", "已提交留言（待采用后计分）");
                    }
                }
            } catch (Exception e) {
                st.log("warn", "留言失败：" + e.getMessage());
            }
            st.setLastRun("comment");
        }

        // 7) 步数（按当日额度领取）
        if (cfg.optBoolean("step", true) && cur.optInt("step") < 2 && minutesSince(st.lastRun("step")) >= 10) {
            try {
                int got = api.step();
                st.log(got > 0 ? "success" : "info", got > 0 ? "步数积分已领取（+" + got + "）" : "步数条件未满足");
            } catch (Exception e) {
                st.log("info", "步数未就绪：" + e.getMessage());
            }
            st.setLastRun("step");
        }
    }

    private static String shorten(String s) {
        if (s == null) return "";
        return s.length() > 20 ? s.substring(0, 20) : s;
    }
}