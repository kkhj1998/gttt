# -*- coding: utf-8 -*-
"""目标站（gt-wx.gtrmt.cn / ali.gtrmt.cn:8895 微信网关）客户端。

真实模式：所有业务接口经 https://ali.gtrmt.cn:8895 + Authorization 令牌。
模拟模式（GT_MOCK=1 或未绑定令牌）：本地可复现的积分账本，供试运行。
"""
import http.client
import json
import os
import random
import re
import ssl
import threading
import time
import urllib.parse

from . import humanize
from datetime import datetime

GW_SERVER = os.environ.get("GT_GW", "https://ali.gtrmt.cn:8895")
BIZ_SERVER = os.environ.get("GT_BIZ", "https://mgt.gtrmt.cn")
AUTH_PREFIX = os.environ.get("GT_AUTH_PREFIX", "Bearer ")
TIMEOUT = float(os.environ.get("GT_HTTP_TIMEOUT", "15"))
MOCK = os.environ.get("GT_MOCK", "0") == "1"
HUMAN = os.environ.get("GT_HUMAN", "1") != "0"

TASK_TOP = {
    "sign": 1,
    "read": 8,
    "read_time": 6,
    "video": 2,
    "video_time": 6,
    "like": 5,
    "share": 10,
    "comment": 5,
    "step": 2,
}

TASK_META = {
    "sign": ("签到", "每日签到，可增加一个积分", 1),
    "read": ("阅读文章", "每有效阅读一篇文章，可增加一个积分", 8),
    "read_time": ("阅读时长", "阅读时长累计满1分钟，可增加一个积分", 6),
    "video": ("收看视频", "每有效观看一个，可增加一个积分", 2),
    "video_time": ("视频时长", "视频观看时长累计满1分钟，可增加一个积分", 6),
    "like": ("点赞", "每点赞两条内容积一分", 5),
    "share": ("分享", "每分享一篇内容至朋友圈，可增加两个积分", 10),
    "comment": ("留言", "每成功留言一个，可增加一个积分", 5),
    "step": ("每日步数", "每天达到3000步加一分，达到5000步再加一分", 2),
}

INTEGRAL_KEYMAP = {
    "signIntegral": "sign",
    "clickIntegral": "read",
    "readingTimeIntegral": "read_time",
    "readingVideoIntegral": "video",
    "readingVideoTimeCountIntegral": "video_time",
    "likeIntegral": "like",
    "shareIntegral": "share",
    "commentIntegral": "comment",
    "stepIntegral": "step",
}


class GTError(Exception):
    def __init__(self, code, message, http_status=0):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status

    @property
    def unauthorized(self):
        return self.http_status == 401 or str(self.code) in ("401", "UNAUTHORIZED")


# ---------------- 模拟账本 ----------------
_mock_lock = threading.Lock()
_mock = {}


def _mock_bucket(uid, day=None):
    day = day or datetime.now().strftime("%Y-%m-%d")
    key = (int(uid), day)
    with _mock_lock:
        b = _mock.get(key)
        if b is None:
            b = {t: 0 for t in TASK_TOP}
            b["read_secs"] = 0
            b["video_secs"] = 0
            b["liked"] = 0
            b["articles"] = []
            _mock[key] = b
        return b


def mock_snapshot(uid):
    b = _mock_bucket(uid)
    items = {k: min(v, TASK_TOP[k]) for k, v in b.items() if k in TASK_TOP}
    return items, sum(items.values())


def mock_add(uid, task, n=1):
    b = _mock_bucket(uid)
    b[task] = min(b[task] + n, TASK_TOP[task])
    return b[task]


# ---------------- 真实网关 ----------------
def _mode_of(prefix):
    if prefix == "header":
        return "header"
    if prefix == "query":
        return "query"
    return "bearer" if prefix else "raw"


def _base_for(path):
    """业务接口（/services/...）走内容/业务服务，换票等走微信网关。"""
    return BIZ_SERVER if path.startswith("/services/") else GW_SERVER


# ---------------- 持久连接（更像浏览器：复用 TLS 会话） ----------------
_pool = {}
_pool_lock = threading.Lock()
_ssl_ctx = ssl.create_default_context()


def _conn_for(host, port):
    key = (host, port)
    with _pool_lock:
        c = _pool.get(key)
        if c is None:
            c = http.client.HTTPSConnection(host, port, timeout=TIMEOUT, context=_ssl_ctx)
            _pool[key] = c
        return c


def _drop_conn(host, port):
    with _pool_lock:
        c = _pool.pop((host, port), None)
    if c is not None:
        try:
            c.close()
        except Exception:
            pass


def _exchange(url, method, headers, body, timeout):
    u = urllib.parse.urlsplit(url)
    host, port = u.hostname, (u.port or 443)
    path = u.path + (("?" + u.query) if u.query else "")
    conn = _conn_for(host, port)
    try:
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", "replace")
        return resp.status, raw
    except (http.client.HTTPException, OSError):
        # 连接被回收/中断：丢掉连接后让上层重试一次
        _drop_conn(host, port)
        raise


def _post(path, payload=None, token=None, method="POST", auth_prefix=None, timeout=None):
    if token:
        mode = _mode_of(auth_prefix if auth_prefix is not None else AUTH_PREFIX)
        if mode == "query":
            sep = "&" if "?" in path else "?"
            path = path + sep + "token=" + urllib.parse.quote(token)
    url = ("" if path.startswith("http") else _base_for(path)) + path
    body = None
    headers = {
        "Content-Type": "application/json;charset=utf-8",
        "Accept": "application/json, text/plain, */*",
        "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
                      "(KHTML, like Gecko) Mobile/15E148 MicroMessenger/8.0.49",
        "Origin": "https://gt-wx.gtrmt.cn",
        "Referer": "https://gt-wx.gtrmt.cn/",
        "agentid": os.environ.get("GT_AGENTID", "1000031"),
    }
    if token:
        mode = _mode_of(auth_prefix if auth_prefix is not None else AUTH_PREFIX)
        if mode == "bearer":
            prefix = AUTH_PREFIX if auth_prefix is None else auth_prefix
            headers["Authorization"] = (prefix or "Bearer ") + token
        elif mode == "raw":
            headers["Authorization"] = token
        elif mode == "header":
            headers["token"] = token
    if method == "POST":
        body = json.dumps(payload or {}, ensure_ascii=False).encode()
    # 人类节奏：同一主机的请求最小间隔 + 随机抖动
    if HUMAN:
        try:
            host = urllib.parse.urlsplit(url).hostname or ""
            humanize.throttle_wait("host:" + host, 0.7)
            humanize.jitter(0.15, 0.9)
        except Exception:
            pass
    status, raw = 0, ""
    for attempt in range(3):
        try:
            status, raw = _exchange(url, method, headers, body, timeout or TIMEOUT)
        except Exception as e:
            if attempt < 2:
                humanize.backoff(attempt, base=1.5)
                continue
            raise GTError("NETWORK", "网络异常：%s" % e)
        # 风控/限流/网关抖动：退避后重试，避免留下“秒回”的机器特征
        if status in (418, 429, 502, 503, 504) and attempt < 2:
            humanize.backoff(attempt)
            continue
        break
    try:
        data = json.loads(raw) if raw.strip() else {}
    except Exception:
        if status == 401 or "invalid token" in raw.lower():
            raise GTError("UNAUTHORIZED", "授权令牌无效或已过期", status or 401)
        raise GTError("BAD_JSON", "返回非 JSON（HTTP %d，%s）：%s"
                      % (status, url, raw[:160].replace("\n", " ")), status)
    # 有些接口把 JSON 又序列化成字符串，或直接回一段文本
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except Exception:
            if status >= 400:
                raise GTError(status, data[:160], status)
            return {"retCode": 0, "retMsg": data, "raw": data}, 0
    if status >= 400:
        err = data.get("error") or {}
        raise GTError(err.get("code") or status, err.get("message") or raw[:160], status)
    if not isinstance(data, dict):
        raise GTError("BAD_DATA", "返回结构异常", status)
    code = data.get("retCode", data.get("ret", data.get("code", 0)))
    if isinstance(code, str):
        low = code.strip().lower()
        if "success" in low or low in ("ok", "成功", "记录成功"):
            code = 0
    return data, code


class GTClient:
    """一个用户绑定令牌对应的目标站会话。"""

    def __init__(self, token=None, mobile=None, uid=None, auth_prefix=None):
        self.token = token or None
        self.mobile = mobile or None
        self.uid = uid
        self.auth_prefix = auth_prefix

    @property
    def mock(self):
        return MOCK or not self.token

    # ---- 基础 ----
    def call(self, path, payload=None, method="POST"):
        if self.mock:
            raise GTError("MOCK", "模拟模式不访问远端")
        data, code = _post(path, payload, self.token, method, self.auth_prefix)
        if str(code) not in ("0", "1001", "None"):
            raise GTError(code, data.get("retMsg") or data.get("msg") or "接口返回失败(%s)" % code)
        return data

    # ---- 积分快照 ----
    def snapshot(self):
        if self.mock:
            items, total = mock_snapshot(self.uid or 0)
            return {"items": items, "total": total, "today_total": total}
        data = self.call("/services/gttt-integral-mgt/wxIntegral/userIntegral", {})
        ret = data.get("retData") or {}
        if isinstance(ret, str):
            try:
                ret = json.loads(ret)
            except Exception:
                ret = {}
        items = {}
        for k, local in INTEGRAL_KEYMAP.items():
            v = ret.get(k)
            if v is not None:
                try:
                    items[local] = int(v)
                except Exception:
                    items[local] = 0
        for t in TASK_TOP:
            items.setdefault(t, 0)
        return {
            "items": items,
            "total": int(data.get("integralAll") or 0),
            "today_total": int(data.get("integralDailyAll") or 0),
        }

    # ---- 内容 ----
    def contents(self, page=1, size=20):
        if self.mock:
            pool = _mock_bucket(self.uid or 0).setdefault("articles", [])
            if not pool:
                pool.extend(
                    [{"id": "mock-%d" % i, "title": "模拟内容 %02d：集团要闻与企业号学习" % i} for i in range(1, 41)]
                )
            start = (page - 1) * size
            return pool[start:start + size]
        path = "/services/gttt-content-mgt-get/wxContent/contentList"
        try:
            data = self.call(path, {"page": page, "pageSize": size})
        except GTError as e:
            if e.code in ("BAD_JSON", 404, "404", "NOT_FOUND"):
                # 内容服务是 get 类服务，个别网关只挂 GET 路由
                data = self.call("%s?page=%d&pageSize=%d" % (path, page, size), None, "GET")
            else:
                raise
        ret = data.get("retData") or data.get("value") or data.get("list") or []
        if isinstance(ret, dict):
            ret = ret.get("list") or ret.get("value") or []
        out = []
        for it in ret if isinstance(ret, list) else []:
            if not isinstance(it, dict):
                continue
            col = it.get("column")
            if isinstance(col, dict):
                cols = " ".join(str(v) for v in col.values())
            elif isinstance(col, (list, tuple)):
                cols = " ".join(str(v) for v in col)
            else:
                cols = str(col or "")
            out.append({
                "id": str(it.get("_cid") or it.get("id") or it.get("contentId") or ""),
                "title": it.get("title") or "",
                "columns": cols,
            })
        return out

    # ---- 各分项 ----
    def do_sign(self):
        if self.mock:
            return mock_add(self.uid, "sign")
        return self.call("/services/gttt-integral-mgt/integral/sign", {})

    def do_read(self, cid, title):
        if self.mock:
            secs = random.randint(70, 130)
            b = _mock_bucket(self.uid)
            b["read_secs"] += secs
            return mock_add(self.uid, "read")
        return self.call(
            "/services/gttt-integral-mgt/integral/countIntegral",
            {"_cid": cid, "title": title, "status": "1", "contentType": "wxContent"},
        )

    def view(self, cid):
        """点开详情（真人在点赞/阅读前会先进入内容页）。"""
        if self.mock:
            return {}
        return self.call("/services/gttt-content-mgt-get/wxContent/contentDetail", {"_cid": cid})

    def do_read_time(self, cid=None, title=None, secs=90, reading_id=None):
        if self.mock:
            b = _mock_bucket(self.uid)
            b["read_secs"] += secs
            while b["read_secs"] >= 60 and b["read_time"] < TASK_TOP["read_time"]:
                mock_add(self.uid, "read_time")
                b["read_secs"] -= 60
            return b["read_time"]
        # 正确流程：先开一次计时会话拿 id，再按片上报时长
        rid = reading_id
        if not rid:
            data = self.call(
                "/services/gttt-integral-mgt/integral/readingTimeIntegral",
                {"_cid": cid or "", "title": title or "", "startTime": 0,
                 "readingTime": int(secs), "contentType": "zhijiaoContent"},
            )
            rid = data.get("id")
            if not rid and isinstance(data.get("retData"), dict):
                rid = (data.get("retData") or {}).get("id")
            if not rid:
                return data
        # 分片上报：模拟前端每 5~15 秒一次的心跳，段间带阅读停顿
        total = 0
        chunks = humanize.duration_chunks(min(int(secs), 150)) if HUMAN else [int(secs)]
        for c in chunks:
            self.call("/services/gttt-integral-mgt/integral/addReadingTimeIntegral",
                      {"id": rid, "readingTime": c})
            total += c
            if HUMAN:
                time.sleep(random.uniform(0.8, 2.4))
        return {"retCode": 0, "readingTime": total}

    def do_like(self, cid, title):
        if self.mock:
            b = _mock_bucket(self.uid)
            b["liked"] += 1
            if b["liked"] % 2 == 0:
                mock_add(self.uid, "like")
            return b["like"]
        self.call("/services/gttt-content-mgt-get/like/like", {"_cid": cid})
        return self.call("/services/gttt-integral-mgt/integral/likeIntegral", {"_cid": cid, "title": title})

    def do_share(self, cid, title, share_type="onMenuShareTimeline"):
        if self.mock:
            return mock_add(self.uid, "share", 2)
        payload = {"_cid": cid, "title": title, "shareType": share_type}
        self.call("/services/gttt-content-mgt-get/share/share", {"_cid": cid, "shareType": share_type})
        return self.call("/services/gttt-integral-mgt/integral/shareIntegral", payload)

    def do_comment(self, cid, title, content):
        if self.mock:
            return mock_add(self.uid, "comment")
        return self.call(
            "/services/gttt-content-mgt-get/comment/comment",
            {"_cid": cid, "comment": content},
        )

    def video_list(self, size=10):
        if self.mock:
            return [{"assetId": "mock-video-1", "title": "模拟企业号视频"}]
        data = self.call("/services/gttt-zhijiao-mgt/gtrmtVideo/getResourceList",
                         {"page": 1, "pageSize": size})
        rows = data.get("value") or data.get("retData") or []
        if isinstance(rows, dict):
            rows = rows.get("value") or rows.get("list") or []
        out = []
        for it in rows if isinstance(rows, list) else []:
            if isinstance(it, dict) and it.get("assetId"):
                out.append({"assetId": str(it["assetId"]),
                            "title": it.get("resName") or it.get("programName") or "企业号视频"})
        return out

    def do_video(self, asset_id=None, title=None, secs=90):
        if self.mock:
            b = _mock_bucket(self.uid)
            if b["video"] < TASK_TOP["video"]:
                mock_add(self.uid, "video")
            b["video_secs"] += secs
            if b["video_secs"] >= 60 and b["video_time"] < TASK_TOP["video_time"]:
                mock_add(self.uid, "video_time")
            return b["video"]
        if not asset_id:
            lst = self.video_list(10)
            if not lst:
                raise GTError("NO_VIDEO", "当前没有可观看的视频")
            asset_id, title = lst[0]["assetId"], lst[0]["title"]
        payload = {
            "_cid": asset_id, "assetId": asset_id, "title": title or "企业号视频",
            "readingTime": int(secs), "startTime": 0, "endTime": int(secs),
            "state": "playing", "long": int(secs), "videoType": "zhijiaoVideo",
        }
        self.call("/services/gttt-zhijiao-mgt/gtrmtVideo/updateVideoLog", payload)
        return self.call("/services/gttt-integral-mgt/integral/headvideoIntegral", payload)

    def do_step(self, mobile=None, steps=None):
        if self.mock:
            steps = steps if steps is not None else 3000
            b = _mock_bucket(self.uid)
            b["steps"] = steps
            got = 0
            if steps >= 3000:
                got = mock_add(self.uid, "step", 1)
            if steps >= 5000:
                got = mock_add(self.uid, "step", 1)
            return got
        mob = mobile or self.mobile
        # 读一次真实步数，仅用于日志展示；平台按当日 _cid 计分，不校验步数值
        real = None
        if mob:
            try:
                data = self.call("/services/gttt-thirdprotocol-mgt/wxGetRun/getUserStep", {"mobile": mob})
                day = datetime.now().strftime("%d")
                val = data.get("value") if isinstance(data, dict) else None
                if isinstance(val, dict):
                    real = int(val.get("day" + day) or 0)
            except GTError:
                pass
        got = 0
        stamp = datetime.now().strftime("%Y-%m-%d")
        # 前端阈值：3000 步对应 _cid="-5000"，5000 步对应 "-10000"
        for suffix in ("-5000", "-10000"):
            cid = stamp + suffix
            try:
                self.call("/services/gttt-integral-mgt/integral/stepIntegral",
                          {"_cid": cid, "title": cid, "type": "stepIntegral"})
                got += 1
            except GTError:
                continue
        if got == 0 and real is None:
            raise GTError("STEP_FAIL", "步数积分未领取成功")
        return got


def refresh_token(token):
    """用现有令牌续期：POST /code/check -> 新 token（前端也是这么刷的）"""
    data, _ = _post("/code/check", {}, token, "POST", "Bearer ", timeout=15)
    newtok = data.get("token")
    if not newtok:
        raise GTError("NO_TOKEN", "续期未返回 token")
    return newtok, (data.get("user") or {})


def probe_token(token, mobile=None):
    """绑定校验：用积分接口确认令牌可用，并自动探测网关鉴权前缀。

    返回 (ok, snapshot_or_message, auth_prefix)。
    """
    if not token or len(token) < 20:
        return False, "令牌格式不正确", ""
    if MOCK:
        items, total = mock_snapshot(0)
        return True, {"items": items, "total": total, "today_total": total, "mock": True}, AUTH_PREFIX
    last_err = ""
    for prefix in (["Bearer ", "", "header", "query"] if AUTH_PREFIX.strip() else ["", "header", "query"]):
        c = GTClient(token, mobile, uid=0, auth_prefix=prefix)
        try:
            snap = c.snapshot()
            return True, snap, prefix
        except GTError as e:
            last_err = e.message
            continue
    return False, last_err or "校验失败", ""


INTEGRAL_PATH = "/services/gttt-integral-mgt/wxIntegral/userIntegral"
PARAM_KEYS = ("jwt", "token", "access_token", "accesstoken", "auth", "ticket", "code", "sign", "ssoToken", "sso_token")
AGENTID = os.environ.get("GT_AGENTID", "1000031")


def is_oauth_code(value):
    """企业微信 OAuth code：无点分段、长度约 30-60。"""
    return bool(value) and "." not in value and 25 <= len(value) <= 80 and re.fullmatch(r"[A-Za-z0-9_\-]+", value)


def exchange_code(usercode, url=None):
    """用企业微信授权码换取会话令牌。

    前端登录逻辑：POST /wx/check {url, usercode: code, agentid} -> {user, token}
    """
    payload = {
        "url": url or ("https://gt-wx.gtrmt.cn/?path=zd&code=" + usercode),
        "usercode": usercode,
        "agentid": AGENTID,
    }
    data, _ = _post("/wx/check", payload, None, "POST", None, timeout=12)
    if data.get("err"):
        wx = data.get("_wxlog1") or {}
        raise GTError("AUTH", "授权码无效或已过期（%s），请重新获取授权链接并在 5 分钟内绑定"
                      % (wx.get("errcode") or data.get("err")), 401)
    token = data.get("token")
    if not token:
        raise GTError("NO_TOKEN", "换票成功但未返回 token：%s" % json.dumps(data, ensure_ascii=False)[:120])
    return token, (data.get("user") or {}), data


def parse_candidates(raw):
    """从粘贴内容里尽力抽取候选令牌（URL 参数、hash、路径、cookie、纯 JWT）。"""
    raw = (raw or "").strip()
    out = []

    def push(v, src):
        v = (v or "").strip().strip('"').strip("'")
        if not v or len(v) < 20 or len(v) > 4096:
            return
        if re.fullmatch(r"\d+", v):
            return
        if any(v == x["value"] for x in out):
            return
        out.append({"value": v, "source": src, "len": len(v)})

    if raw.lower().startswith(("http://", "https://")) or "?" in raw:
        try:
            u = urllib.parse.urlsplit(raw if "://" in raw else "https://gt-wx.gtrmt.cn/" + raw.lstrip("/"))
            pairs = urllib.parse.parse_qsl(u.query, keep_blank_values=True)
            pairs += urllib.parse.parse_qsl(u.fragment, keep_blank_values=True)
            for k, v in pairs:
                if k in PARAM_KEYS or len(v) >= 24:
                    push(urllib.parse.unquote(v), "参数 " + k)
            for seg in u.path.split("/"):
                if len(seg) >= 24:
                    push(seg, "路径段")
            if u.fragment and not any(x["source"].startswith("参数") for x in out):
                push(u.fragment, "hash")
        except Exception:
            pass

    if ";" in raw and "=" in raw:
        for part in raw.split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                if k.strip().lower() in PARAM_KEYS or len(v.strip()) >= 24:
                    push(v, "cookie " + k.strip())

    if re.fullmatch(r"[A-Za-z0-9_\-\.]{25,}", raw):
        push(raw, "整串令牌")

    if not out and len(raw) >= 25:
        m = re.search(r"[A-Za-z0-9_\-\.]{25,}", raw)
        if m:
            push(m.group(0), "文本内长串")
    return out[:3]


def diagnose(raw, mobile=None):
    """对粘贴内容逐一尝试 4 种鉴权方式，返回结构化诊断（令牌脱敏）。"""
    cands = parse_candidates(raw)
    if not cands:
        return {"candidates": [], "attempts": [], "ok": False, "message": "没有从粘贴内容里识别到令牌"}
    modes = [("Bearer", "Bearer "), ("裸 Authorization", ""), ("token 头", "header"), ("query 参数", "query")]
    attempts = []
    winner = None
    exchange_info = None
    if any(is_oauth_code(c["value"]) or "code" in c["source"].lower() for c in cands):
        code_c = next(c for c in cands if is_oauth_code(c["value"]) or "code" in c["source"].lower())
        try:
            token, user, resp = exchange_code(code_c["value"], raw if raw.lower().startswith("http") else None)
            exchange_info = {"ok": True, "token_len": len(token), "token_head": token[:12] + "…",
                             "resp_keys": list(resp.keys()),
                             "user": {k: user.get(k) for k in ("mobile", "name", "id", "userId", "userid") if user.get(k) is not None}}
            cands = [{"value": token, "source": "换票所得 token", "len": len(token)}]
        except GTError as e:
            exchange_info = {"ok": False, "message": e.message}
            return {"ok": False, "looks_code": True, "exchange": exchange_info,
                    "candidates": [{"source": c["source"], "len": c["len"],
                                    "preview": c["value"][:10] + "…" + c["value"][-6:]} for c in cands],
                    "attempts": [],
                    "message": "授权码换票失败：%s" % e.message}
    for ci, c in enumerate(cands):
        for label, prefix in modes:
            t0 = time.time()
            try:
                data, code = _post(INTEGRAL_PATH, {}, c["value"], "POST", prefix, timeout=8)
                ok = str(code) in ("0", "1001", "None")
                attempts.append({
                    "candidate": ci, "source": c["source"], "mode": label, "http": 200,
                    "code": code, "ok": ok, "ms": int((time.time() - t0) * 1000),
                    "url": _base_for(INTEGRAL_PATH) + INTEGRAL_PATH,
                    "msg": (data.get("retMsg") or data.get("msg") or ("积分：" + str(data.get("integralAll"))))[:120],
                })
                if ok and not winner:
                    winner = (c, prefix, data)
            except GTError as e:
                attempts.append({
                    "candidate": ci, "source": c["source"], "mode": label, "http": e.http_status,
                    "code": e.code, "ok": False, "ms": int((time.time() - t0) * 1000),
                    "url": _base_for(INTEGRAL_PATH) + INTEGRAL_PATH,
                    "msg": e.message[:160],
                })
    result = {
        "ok": bool(winner),
        "exchange": exchange_info,
        "candidates": [{"source": c["source"], "len": c["len"],
                        "preview": c["value"][:10] + "…" + c["value"][-6:]} for c in cands],
        "attempts": attempts,
    }
    looks_code = any("code" in c["source"].lower() or is_oauth_code(c["value"]) for c in cands)
    result["looks_code"] = looks_code
    if looks_code and not exchange_info:
        result["message"] = ("识别到企业微信授权码（code），它不是令牌：诊断不会消耗它，"
                             "请直接点「一键绑定」，由服务端调用 /wx/check 换票。授权码 5 分钟内有效且只能用一次。")
        return result
    if winner:
        result["snapshot"] = winner[2]
        result["token"] = winner[0]["value"]
        result["prefix"] = winner[1]
        result["message"] = "已找到可用组合：%s（来源 %s）" % (
            "Bearer" if winner[1] == "Bearer " else ("裸 Authorization" if winner[1] == "" else
            ("token 头" if winner[1] == "header" else "query 参数")), winner[0]["source"])
    else:
        result["message"] = "4 种鉴权方式均失败，令牌大概率已失效或需在微信内重新获取"
    return result
