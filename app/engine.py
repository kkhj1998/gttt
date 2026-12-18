# -*- coding: utf-8 -*-
"""挂机引擎：按分项上限、节奏与开关调度目标站任务，带日志与掉线检测。"""
import random
import threading
import time
from datetime import datetime, timedelta

from . import db, humanize
from .gt_client import GTClient, GTError, TASK_TOP, TASK_META, refresh_token

TICK_SECONDS = int(__import__("os").environ.get("GT_TICK", "120"))
HEARTBEAT_SECONDS = int(__import__("os").environ.get("GT_HEARTBEAT", "180"))
HUMAN = __import__("os").environ.get("GT_HUMAN", "1") != "0"

BUILTIN_COMMENTS = [
    "学习了，感谢集团分享，内容很有收获。",
    "这条内容很及时，对我们一线班组很有帮助。",
    "已认真学习，安全第一，从细节做起。",
    "内容详实，值得反复阅读，继续加油。",
    "立足岗位，把学习成果落到实际工作中。",
    "读后有启发，希望多推送这类务实的内容。",
    "集团的发展离不开每个人的努力，共勉。",
    "已转发给班组同事一起学习。",
]

_state_lock = threading.Lock()
_last_tick = {}       # uid -> ts
_snap_cache = {}      # uid -> (ts, snapshot)
_next_at = {}         # (uid, kind) -> 下次可执行时间戳
_goal_cache = {}      # (uid, day) -> 当日目标分
_idle_logged = set()  # (uid, day) 已记录静默
_stop = threading.Event()
_thread = None


def _now():
    return time.time()


def _due(uid, kind, gap):
    """该动作是否已到下一次可执行时间（人类间隔，非固定周期）。"""
    return _now() >= _next_at.get((uid, kind), 0)


def _plan_next(uid, kind, value):
    _next_at[(uid, kind)] = _now() + max(30, int(value))


def _gap(kind, base):
    """为不同动作生成各自的人类间隔分布。"""
    cfg = {
        "read": (base, 0.55, max(60, base // 2), base * 6),
        "like": (200, 0.5, 90, 720),
        "share": (420, 0.5, 180, 1500),
        "video": (600, 0.5, 240, 2400),
        "comment": (1500, 0.5, 1200, 5400),
        "step": (600, 0.2, 540, 900),
    }
    mu, sigma, lo, hi = cfg.get(kind, (base, 0.5, 60, base * 4))
    return humanize.lognormal(mu, sigma, lo, hi)


def _daily_goal(uid, cap):
    key = (uid, db.today())
    g = _goal_cache.get(key)
    if g is None:
        g = humanize.daily_goal(cap, uid, db.today())
        _goal_cache[key] = g
    return g


def _auth_flag(need=True):
    """授权失效标记，Android 壳据此发通知"""
    try:
        import os
        p = os.path.join(os.path.dirname(db.DB_PATH), "need_auth.flag")
        if need:
            with open(p, "w", encoding="utf-8") as f:
                f.write("1")
        elif os.path.exists(p):
            os.remove(p)
    except Exception:
        pass


def _log(uid, level, task, message):
    db.add_log(uid, level, task, message)


def _save_snapshot(uid, snap):
    db.save_daily(uid, db.today(), snap.get("today_total", 0), snap.get("items", {}))


def _submit_comment(uid, client, st):
    """留言：不计入每日目标，按设定的板块挑一条内容提交"""
    daily_cap = max(1, min(5, int(st.get("comment_daily") or 1)))
    used = db.count_done(uid, db.today(), "comment")
    if not st.get("comment") or used >= daily_cap:
        return False
    if not _due(uid, "comment", 0) or (HUMAN and humanize.maybe(0.2)):
        return False
    pool = [c for c in (st.get("comment_pool") or []) if c.strip()] or BUILTIN_COMMENTS
    board = (st.get("comment_board") or "").strip()
    try:
        items = client.contents(1, 30)
        it = None
        if board:
            it = next((x for x in items if board in (x.get("column") or "")), None)
        if it is None:
            it = items[0] if items else None
        if it:
            client.do_comment(it["id"], it["title"], random.choice(pool))
            db.mark_done(uid, db.today(), "comment", "c%d" % (_now()))
            _log(uid, "success", "comment", "在「%s」提交留言（%d/%d）"
                 % (it.get("column") or "内容", used + 1, daily_cap))
    except GTError as e:
        _log(uid, "warn", "comment", "留言失败：%s" % e.message)
    _plan_next(uid, "comment", max(1200, int(st.get("comment_interval") or 1500)))
    return True


def _read_round(uid, client, st, tasks, changed):
    """一轮阅读：先点开详情，按标题长度决定停留，再分片上报时长。"""
    try:
        done_today = set(db.done_refs(uid, db.today(), "read"))
        picked = None
        for item in client.contents(1, 30):
            if item["id"] and item["id"] not in done_today:
                picked = item
                break
        if picked is None:
            _log(uid, "info", "read", "当天内容已读完，等待新内容")
            return
        try:
            client.view(picked["id"])
            if HUMAN:
                humanize.jitter(0.7, 2.8)
        except GTError:
            pass
        if st.get("read") and tasks["read"] < TASK_TOP["read"]:
            client.do_read(picked["id"], picked["title"])
            tasks["read"] = min(tasks["read"] + 1, TASK_TOP["read"])
            db.mark_done(uid, db.today(), "read", picked["id"])
            _log(uid, "success", "read", "阅读《%s》 +1 分（%d/%d）"
                 % (picked["title"][:24], tasks["read"], TASK_TOP["read"]))
            changed.append(("read", 1))
        if st.get("read") and tasks["read_time"] < TASK_TOP["read_time"]:
            secs = humanize.read_seconds(picked["title"]) if HUMAN else random.randint(60, 110)
            try:
                client.do_read_time(picked["id"], picked["title"], secs)
                gained = max(0, min(TASK_TOP["read_time"], tasks["read_time"] + secs // 60) - tasks["read_time"])
                if gained:
                    tasks["read_time"] += gained
                    _log(uid, "success", "read_time", "阅读时长 +%d 分（%d/%d，停留 %d 秒）"
                         % (gained, tasks["read_time"], TASK_TOP["read_time"], secs))
                    changed.append(("read_time", gained))
                else:
                    _log(uid, "info", "read_time", "本次停留 %d 秒，未到一分钟" % secs)
            except GTError as e:
                _log(uid, "warn", "read_time", "时长上报失败：%s" % e.message)
    except GTError as e:
        _log(uid, "warn", "read", "阅读任务失败：%s" % e.message)


def tick_user(u, client, reason="scheduled"):
    """对单个用户执行一轮任务，返回本轮获得的分项变化摘要。"""
    uid = u["id"]
    st = db.user_settings(u)
    # 作息窗口：不在活跃时段就不动，像真人一样有休息
    if HUMAN and not humanize.in_active_window(uid=uid):
        key = (uid, db.today(), "idle")
        if key not in _idle_logged:
            _idle_logged.add(key)
            _log(uid, "info", "engine", "休息时段，按作息暂停（活跃 06:40-23:05）")
        return []
    snap = client.snapshot()
    before = dict(snap.get("items") or {})
    _save_snapshot(uid, snap)
    db.update_user(uid, last_seen=db.iso(), last_error=None)
    changed = []

    tasks = dict(before)
    for t in TASK_TOP:
        tasks.setdefault(t, 0)

    # 每日目标浮动：不是每天都机械刷满
    cap_all = sum(TASK_TOP.values())
    goal = _daily_goal(uid, cap_all - TASK_TOP["comment"])   # 留言不计入目标
    def _score(t):
        return sum(v for k, v in t.items() if k != "comment")

    if HUMAN and _score(tasks) >= goal:
        key = (uid, db.today(), "goal")
        if key not in _idle_logged:
            _idle_logged.add(key)
            _log(uid, "success", "engine", "今日 %d 分已达成，明天 8:00 继续；留言未满会继续发" % goal)
        _submit_comment(uid, client, st)
        return changed

    # 1) 签到
    if st.get("sign") and tasks["sign"] < TASK_TOP["sign"]:
        try:
            client.do_sign()
            tasks["sign"] = min(tasks["sign"] + 1, TASK_TOP["sign"])
            _log(uid, "success", "sign", "签到完成 +1 分")
            changed.append(("sign", 1))
        except GTError as e:
            _log(uid, "warn", "sign", "签到失败：%s" % e.message)

    # 2) 阅读 + 阅读时长（人类间隔 + 停留时长分布 + 随机“这轮不看”）
    base_gap = max(120, min(360, int(st.get("read_interval") or 120)))
    if st.get("read") and _due(uid, "read", 0):
        if HUMAN and humanize.maybe(0.15):
            _plan_next(uid, "read", humanize.read_gap(base_gap))
            _log(uid, "info", "read", "这轮先不读，稍后再看")
        else:
            _read_round(uid, client, st, tasks, changed)
            _plan_next(uid, "read", humanize.read_gap(base_gap))

    # 3) 视频（上限 2 + 6）
    if st.get("video") and (tasks["video"] < TASK_TOP["video"] or tasks["video_time"] < TASK_TOP["video_time"]):
        if _due(uid, "video", 0) and not (HUMAN and humanize.maybe(0.2)):
            secs = int(humanize.lognormal(85, 0.35, 45, 180)) if HUMAN else 90
            try:
                client.do_video(None, "企业号视频", secs)
                if tasks["video"] < TASK_TOP["video"]:
                    tasks["video"] += 1
                    _log(uid, "success", "video", "视频观看 +1 分（%d/%d）" % (tasks["video"], TASK_TOP["video"]))
                elif tasks["video_time"] < TASK_TOP["video_time"]:
                    tasks["video_time"] += 1
                    _log(uid, "success", "video_time", "视频时长 +1 分（%d/%d）" % (tasks["video_time"], TASK_TOP["video_time"]))
            except GTError as e:
                _log(uid, "warn", "video", "视频任务失败：%s" % e.message)
            _plan_next(uid, "video", _gap("video", 600))

    # 4) 点赞（每 2 条 1 分，上限 5；先看再赞）
    if st.get("like") and tasks["like"] < TASK_TOP["like"] and _due(uid, "like", 0):
        if not (HUMAN and humanize.maybe(0.25)):
            try:
                items = client.contents(1, 10)
                if items:
                    done = set(db.done_refs(uid, db.today(), "like"))
                    cand = [x for x in items if x["id"] not in done] or items
                    it = random.choice(cand)
                    client.view(it["id"])
                    if HUMAN:
                        humanize.jitter(0.6, 2.4)
                    client.do_like(it["id"], it["title"])
                    db.mark_done(uid, db.today(), "like", it["id"])
                    _log(uid, "success", "like", "点赞《%s》（%d/%d）" % (it["title"][:20], tasks["like"], TASK_TOP["like"]))
            except GTError as e:
                _log(uid, "warn", "like", "点赞失败：%s" % e.message)
            _plan_next(uid, "like", _gap("like", 200))

    # 5) 分享（每次 2 分，上限 10；不是每篇都分享）
    if st.get("share") and tasks["share"] < TASK_TOP["share"] and _due(uid, "share", 0):
        if not (HUMAN and humanize.maybe(0.3)):
            try:
                items = client.contents(1, 10)
                if items:
                    done = set(db.done_refs(uid, db.today(), "share"))
                    cand = [x for x in items if x["id"] not in done] or items
                    it = random.choice(cand)
                    client.do_share(it["id"], it["title"])
                    db.mark_done(uid, db.today(), "share", it["id"])
                    tasks["share"] = min(TASK_TOP["share"], tasks["share"] + 2)
                    _log(uid, "success", "share", "分享《%s》 +2 分（%d/%d）" % (it["title"][:20], tasks["share"], TASK_TOP["share"]))
                    changed.append(("share", 2))
            except GTError as e:
                _log(uid, "warn", "share", "分享失败：%s" % e.message)
            _plan_next(uid, "share", _gap("share", 420))

    # 6) 留言（不计入目标，按板块提交）
    _submit_comment(uid, client, st)

    # 7) 步数（每 10 分钟检查一次）
    if st.get("step") and tasks["step"] < TASK_TOP["step"] and _due(uid, "step", 0):
        try:
            got = client.do_step(u.get("gt_mobile"))
            if got:
                _log(uid, "success", "step", "步数积分已领取（%d/2）" % min(TASK_TOP["step"], tasks["step"] + got))
            else:
                _log(uid, "info", "step", "步数条件未满足，等待微信运动同步")
        except GTError as e:
            _log(uid, "info", "step", "步数未就绪：%s" % e.message)
        _plan_next(uid, "step", _gap("step", 600))

    db.update_user(uid, engine_on=1)
    if changed:
        _log(uid, "info", "engine", "本轮得分：%s" % "、".join("%s+%d" % c for c in changed))
    return changed


def _maybe_refresh(u):
    """令牌每 6 小时续一次；平台端有效期内即可换新，避免反复授权"""
    if not u.get("gt_token"):
        return
    last = u.get("gt_refresh_at")
    if last:
        try:
            from datetime import datetime as _dt
            if (_dt.now().astimezone() - _dt.fromisoformat(last)).total_seconds() < 6 * 3600:
                return
        except Exception:
            pass
    try:
        newtok, gu = refresh_token(u["gt_token"])
        db.update_user(u["id"], gt_token=newtok, gt_refresh_at=db.iso(),
                       gt_mobile=gu.get("mobile") or u.get("gt_mobile"),
                       gt_nick=gu.get("name") or u.get("gt_nick"), last_error=None)
        db.add_log(u["id"], "info", "bind", "授权已自动续期")
        _snap_cache.pop(u["id"], None)
        u["gt_token"] = newtok
    except GTError as e:
        if e.unauthorized:
            db.add_log(u["id"], "error", "bind", "续期失败：令牌已失效，需要重新授权")
        else:
            db.add_log(u["id"], "warn", "bind", "续期异常：%s" % e.message)


def tick_all(reason="scheduled"):
    users = db.list_users()
    for u in users:
        if not u.get("engine_on") or not u.get("enabled"):
            continue
        uid = u["id"]
        with _state_lock:
            if (_now() - _last_tick.get(uid, 0)) < HEARTBEAT_SECONDS and reason == "scheduled":
                continue
            _last_tick[uid] = _now()
        exp = u.get("expires_at")
        if exp:
            try:
                if datetime.fromisoformat(exp).astimezone() < datetime.now().astimezone():
                    db.update_user(uid, engine_on=0, last_error="使用期限已到")
                    _log(uid, "error", "account", "使用期限已到，引擎停止")
                    continue
            except Exception:
                pass
        _maybe_refresh(u)
        client = GTClient(u.get("gt_token"), u.get("gt_mobile"), uid, u.get("gt_auth_prefix"))
        try:
            tick_user(u, client, reason)
        except GTError as e:
            if e.unauthorized:
                _auth_flag(True)
                db.update_user(uid, engine_on=0, last_error="授权失效，请重新绑定")
                _log(uid, "error", "bind", "授权已失效（%s），引擎自动停止，请重新绑定" % e.message)
            else:
                db.update_user(uid, last_error=e.message)
                _log(uid, "error", "engine", "本轮异常：%s" % e.message)
        except Exception as e:  # 兜底，绝不让线程死掉
            import traceback
            traceback.print_exc()
            db.update_user(uid, last_error=str(e)[:180])
            _log(uid, "error", "engine", "执行异常：%s" % str(e)[:180])


def _loop():
    while not _stop.is_set():
        try:
            tick_all("scheduled")
        except Exception:
            pass
        # 休息时段低频，减少唤醒与耗电
        aw = humanize.in_active_window()
        _stop.wait(TICK_SECONDS if aw else max(TICK_SECONDS, 300))


def start_thread():
    global _thread
    if _thread and _thread.is_alive():
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="gt-engine", daemon=True)
    _thread.start()


def stop_thread():
    _stop.set()


def start_user(uid):
    u = db.get_user(uid)
    if not u:
        return False, "用户不存在"
    if not u.get("gt_token"):
        return False, "请先绑定广铁授权令牌"
    db.update_user(uid, engine_on=1, last_error=None)
    _last_tick.pop(uid, None)
    _log(uid, "info", "engine", "挂机引擎已启动")
    threading.Thread(target=lambda: _safe_tick(uid), daemon=True).start()
    return True, "已启动"


def _safe_tick(uid):
    u = db.get_user(uid)
    if not u:
        return
    client = GTClient(u.get("gt_token"), u.get("gt_mobile"), uid, u.get("gt_auth_prefix"))
    try:
        tick_user(u, client, "manual")
    except GTError as e:
        if e.unauthorized:
            db.update_user(uid, engine_on=0, last_error="授权失效")
            _log(uid, "error", "bind", "授权失效：%s" % e.message)
        else:
            _log(uid, "error", "engine", str(e.message))
    except Exception as e:
        _log(uid, "error", "engine", "执行异常：%s" % str(e)[:160])


def stop_user(uid):
    db.update_user(uid, engine_on=0)
    _log(uid, "info", "engine", "挂机引擎已停止")
    return True, "已停止"


def summary(uid):
    """总览数据：分项进度、当日总分、趋势、引擎状态。"""
    u = db.get_user(uid)
    if not u:
        return None
    d = db.get_daily(uid, db.today()) or {"total": 0, "items": {}}
    items = {t: int((d.get("items") or {}).get(t, 0)) for t in TASK_TOP}
    today_total = int(d.get("total") or 0)
    if u.get("gt_token"):
        cache = _snap_cache.get(uid)
        if cache and (_now() - cache[0]) < 45:
            snap = cache[1]
        else:
            try:
                client = GTClient(u["gt_token"], u.get("gt_mobile"), uid, u.get("gt_auth_prefix"))
                snap = client.snapshot()
                _snap_cache[uid] = (_now(), snap)
                db.save_daily(uid, db.today(), int(snap.get("today_total", today_total)), snap["items"])
            except GTError as e:
                snap = None
                if e.unauthorized:
                    db.update_user(uid, last_error="授权已失效，请重新绑定")
                else:
                    db.update_user(uid, last_error=e.message)
        if snap:
            items = {t: int(snap["items"].get(t, items.get(t, 0))) for t in TASK_TOP}
            today_total = int(snap.get("today_total", today_total))
    # 平台每日上限 45 分（含步数 2 分）
    cap_total = sum(TASK_TOP.values())
    # 趋势补齐最近 7 天（无记录的当天记 0）
    today_d = datetime.now().astimezone().date()
    raw = {r["day"]: int(r["total"]) for r in db.trend(uid, 7)}
    trend = []
    for i in range(6, -1, -1):
        day = (today_d - timedelta(days=i)).strftime("%Y-%m-%d")
        trend.append({"day": day, "total": raw.get(day, 0)})
    return {
        "today_total": today_total,
        "cap_total": cap_total,
        "items": [{"key": k, "name": TASK_META[k][0], "desc": TASK_META[k][1], "got": items.get(k, 0), "top": TASK_TOP[k]} for k in TASK_TOP],
        "trend": trend,
        "engine_on": bool(u.get("engine_on")),
        "bound": bool(u.get("gt_token")),
        "mock": GTClient(u.get("gt_token"), uid=uid, auth_prefix=u.get("gt_auth_prefix")).mock,
        "human": HUMAN,
        "daily_goal": _daily_goal(uid, sum(v for k, v in TASK_TOP.items() if k != "comment")),
        "comment_used": db.count_done(uid, db.today(), "comment"),
        "comment_done": db.count_done(uid, db.today(), "comment") >= int(db.user_settings(u).get("comment_daily") or 1),
        "comment_cap": int(db.user_settings(u).get("comment_daily") or 1),
        "last_seen": u.get("last_seen"),
        "last_error": u.get("last_error"),
    }
