# -*- coding: utf-8 -*-
"""拟人化节律：作息窗口、时长/间隔的概率分布、请求抖动与节流。

目的不是“更快”，而是让行为轨迹的统计特征接近真实阅读者：
- 阅读时长呈右偏分布，长文章更久，少量早退；
- 阅读间隔对数正态，白天密集、夜间稀疏；
- 有概率只看不互动（只读不点赞/不分享）；
- 请求之间带人类量级的随机间隔与重试退避。
"""
import math
import random
import threading
import time
from datetime import datetime, timedelta

_lock = threading.Lock()
_last_hit = {}

# 活跃时段（真实用户大致在线时间）；边界再叠加随机分钟
ACTIVE_START = (6, 40)
ACTIVE_END = (23, 5)
EDGE_SOFT = 35  # 边界外仍可能出现的分钟数


def _hm(now, hm):
    return now.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)


def in_active_window(now=None, uid=None):
    """是否处于活跃窗口；活跃边界外按概率放行，模拟偶发的深夜/清晨使用。"""
    now = now or datetime.now()
    start = _hm(now, ACTIVE_START)
    end = _hm(now, ACTIVE_END)
    rnd = random.Random(int(uid or 0) * 86400 + int(now.strftime("%Y%m%d")))
    if start <= now <= end:
        return True
    # 边界模糊：窗口前后 EDGE_SOFT 分钟内，按低概率活动
    soft_start = start - timedelta(minutes=EDGE_SOFT)
    soft_end = end + timedelta(minutes=EDGE_SOFT)
    if soft_start <= now < start or end < now <= soft_end:
        return rnd.random() < 0.18
    return False


def lognormal(mu, sigma, lo, hi):
    """对数正态取样，截断到 [lo, hi]。"""
    mu = max(1.0, float(mu))
    x = math.exp(random.gauss(math.log(mu), sigma))
    return max(lo, min(hi, x))


def read_seconds(title="", idle_bias=1.0):
    """一篇文章的停留时长（秒）：标题越长越久，右偏，偶有早退。"""
    weight = 55 + min(140, len(title or "") * 2.2)
    x = lognormal(weight * idle_bias, 0.42, 35, 520)
    if random.random() < 0.12:          # 12% 早退
        x *= random.uniform(0.25, 0.5)
    return int(x)


def read_gap(base=120, spread=0.5):
    """两次阅读之间的间隔（秒）：中位数 base，右偏，偶尔长时间离开。"""
    x = lognormal(base, spread, max(45, base * 0.4), base * 6)
    if random.random() < 0.08:          # 8% 中途离开很久
        x *= random.uniform(2.5, 5)
    return int(x)


def maybe(p):
    return random.random() < p


def jitter(lo=0.25, hi=1.6):
    time.sleep(random.uniform(lo, hi))


def backoff(attempt, base=2.5, cap=40):
    """指数退避 + 抖动，用于 418/429/5xx。"""
    d = min(cap, base * (2 ** max(0, attempt)) * random.uniform(0.7, 1.35))
    time.sleep(d)
    return d


def throttle_wait(key, min_interval):
    """未到时长的等待，最多等 min_interval。"""
    now = time.time()
    with _lock:
        last = _last_hit.get(key, 0)
        wait = min_interval - (now - last)
    if wait > 0:
        time.sleep(min(wait, min_interval) + random.uniform(0.1, 0.7))
    with _lock:
        _last_hit[key] = time.time()


def duration_chunks(total, lo=6, hi=15):
    """把总停留时长切成人类式的小段（配合前端每 5 秒上报）。"""
    out = []
    left = max(1, int(total))
    while left > 0:
        c = min(left, random.randint(lo, hi))
        out.append(c)
        left -= c
    return out


def daily_goal(cap_total, uid, day):
    """当天目标：按用户要求补满（满分口径 = 每日 45 分）。"""
    return int(cap_total)
