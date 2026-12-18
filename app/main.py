# -*- coding: utf-8 -*-
"""HTTP 服务（纯标准库）：SPA + /api/v1 REST。"""
import json
import mimetypes
import os
import re
import sys
import traceback
import urllib.parse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from app import db, engine, push  # noqa: E402
from app.gt_client import (GTError, diagnose,  # noqa: E402
                           exchange_code, is_oauth_code, probe_token)
from app.security import verify_token  # noqa: E402

WEB_DIR = os.path.join(BASE, "web")
COOKIE = "gt_session"
MAX_BODY = 512 * 1024

routes = []


def route(method, pattern, auth=True, admin=False):
    rx = re.compile("^" + pattern + "$")

    def deco(fn):
        routes.append((method, rx, auth, admin, fn))
        return fn
    return deco


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def public_user(u):
    if not u:
        return None
    return {
        "id": u["id"],
        "phone": u.get("phone"),
        "username": u.get("username"),
        "is_admin": bool(u.get("is_admin")),
        "enabled": bool(u.get("enabled")),
        "expires_at": u.get("expires_at"),
        "created_at": u.get("created_at"),
        "theme": u.get("theme"),
        "bound": bool(u.get("gt_token")),
        "gt_mobile": u.get("gt_mobile"),
        "gt_nick": u.get("gt_nick"),
        "gt_bound_at": u.get("gt_bound_at"),
        "engine_on": bool(u.get("engine_on")),
        "last_seen": u.get("last_seen"),
        "last_error": u.get("last_error"),
        "push_key_set": bool(u.get("push_key")),
    }


@route("GET", r"/api/v1/site", auth=False)
def api_site(ctx):
    return {"register_open": False, "trial_days": 0, "admin_qq": ""}


# ---------------- 核心 ----------------
@route("GET", r"/api/v1/status")
def api_status(ctx):
    u = ctx.user
    s = engine.summary(u["id"]) or {}
    logs = db.list_logs(u["id"], 60)
    return {"site": api_site(ctx), "user": public_user(u), "summary": s, "logs": logs, "settings": db.user_settings(u)}


@route("POST", r"/api/v1/task/start")
def api_task_start(ctx):
    ok, msg = engine.start_user(ctx.uid)
    if not ok:
        raise ApiError(msg)
    return {"ok": True, "message": msg}


@route("POST", r"/api/v1/task/stop")
def api_task_stop(ctx):
    engine.stop_user(ctx.uid)
    return {"ok": True}


@route("POST", r"/api/v1/task/run")
def api_task_run(ctx):
    u = db.get_user(ctx.uid)
    if not u.get("gt_token"):
        raise ApiError("请先绑定广铁授权令牌")
    engine._safe_tick(ctx.uid)
    return {"ok": True, "message": "已执行一轮"}


@route("POST", r"/api/v1/settings")
def api_settings(ctx):
    body = ctx.body or {}
    st = db.user_settings(ctx.user)
    for k in ("sign", "read", "like", "share", "comment", "video", "step"):
        if k in body:
            st[k] = bool(body[k])
    if "read_interval" in body:
        try:
            st["read_interval"] = max(60, min(360, int(body["read_interval"])))
        except Exception:
            pass
    if "comment_interval" in body:
        try:
            st["comment_interval"] = max(600, int(body["comment_interval"]))
        except Exception:
            pass
    if "comment_daily" in body:
        try:
            st["comment_daily"] = max(1, min(5, int(body["comment_daily"])))
        except Exception:
            pass
    if "comment_board" in body:
        st["comment_board"] = str(body["comment_board"])[:24].strip() or "站段"
    if "comment_pool" in body:
        pool = body["comment_pool"]
        if isinstance(pool, str):
            pool = [x.strip() for x in pool.splitlines() if x.strip()]
        st["comment_pool"] = [str(x)[:120] for x in (pool or [])][:20]
    db.save_settings(ctx.uid, st)
    if body.get("theme"):
        db.update_user(ctx.uid, theme=str(body["theme"])[:12])
    db.add_log(ctx.uid, "info", "settings", "任务设置已保存")
    return {"ok": True, "settings": st}


@route("GET", r"/api/v1/comments/builtin")
def api_comments(ctx):
    return {"comments": engine.BUILTIN_COMMENTS}


@route("GET", r"/api/v1/logs")
def api_logs(ctx):
    limit = ctx.query.get("limit", ["80"])[0]
    return {"logs": db.list_logs(ctx.uid, int(limit) if str(limit).isdigit() else 80)}


@route("POST", r"/api/v1/logs/clear")
def api_logs_clear(ctx):
    db.clear_logs(ctx.uid)
    return {"ok": True}


@route("POST", r"/api/v1/bind/token")
def api_bind_token(ctx):
    token = str(ctx.body.get("token") or "").strip()
    mobile = str(ctx.body.get("mobile") or "").strip() or None
    if is_oauth_code(token):
        return _bind_via_code(ctx, token, None)
    ok, res, prefix = probe_token(token, mobile)
    if not ok:
        raise ApiError("校验失败：%s" % res, 400)
    db.update_user(ctx.uid, gt_token=token, gt_mobile=mobile, gt_auth_prefix=prefix,
                   gt_bound_at=db.iso(), last_error=None)
    try:
        engine._auth_flag(False)
    except Exception:
        pass
    db.add_log(ctx.uid, "success", "bind", "广铁授权绑定成功（鉴权前缀：%s）" % (prefix or "无"))
    engine.start_user(ctx.uid)
    return {"ok": True, "snapshot": res}


@route("POST", r"/api/v1/bind")
def api_bind(ctx):
    raw = str(ctx.body.get("url") or ctx.body.get("text") or "").strip()
    if not raw:
        raise ApiError("请粘贴授权链接或令牌")
    url = raw if raw.lower().startswith("http") else None
    code = None
    try:
        parts = urllib.parse.urlsplit(raw)
        q = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
        f = dict(urllib.parse.parse_qsl(parts.fragment, keep_blank_values=True))
        code = q.get("code") or f.get("code") or q.get("usercode")
    except Exception:
        pass
    if not code:
        m = re.search(r"(?:[?&]|^)(?:code|usercode)=([A-Za-z0-9_\-]{20,})", raw)
        code = m.group(1) if m else None
    if not code and is_oauth_code(raw):
        code = raw
    if code:
        return _bind_via_code(ctx, code, url or raw)
    m = re.search(r"[?&](?:jwt|token|access_token)=([A-Za-z0-9_\-\.]{20,})", raw)
    if not m:
        raise ApiError("未识别到授权码或令牌：请复制微信里「获取授权链接」跳转页的完整地址（应含 code=...）")
    ctx.body = dict(ctx.body or {})
    ctx.body["token"] = m.group(1)
    return api_bind_token(ctx)


def _bind_via_code(ctx, code, url):
    """企业微信授权码换票并绑定。"""
    try:
        token, gu, raw = exchange_code(code, url)
    except GTError as e:
        db.add_log(ctx.uid, "warn", "bind", "授权码换票失败：%s" % e.message)
        raise ApiError(e.message, 400)
    mobile = str(gu.get("mobile") or "").strip() or None
    nick = str(gu.get("name") or gu.get("userName") or "").strip() or None
    try:
        print("[exchange] token_len=%d keys=%s user=%s" % (
            len(token), list(raw.keys()), json.dumps({k: gu.get(k) for k in ("mobile", "name")}, ensure_ascii=False)), flush=True)
    except Exception:
        pass
    diag = diagnose(token, mobile)
    try:
        print("[bind-diag] " + json.dumps(diag, ensure_ascii=False)[:2400], flush=True)
    except Exception:
        pass
    ok = bool(diag.get("ok"))
    prefix = diag.get("prefix") or "Bearer "
    snap = diag.get("snapshot")
    if not ok:
        brief = " ｜ ".join("%s=%s/%s" % (a["mode"], a["http"], a["code"]) for a in diag.get("attempts", []))
        db.add_log(ctx.uid, "warn", "bind", "换票成功但积分接口校验失败：%s" % brief[:300])
    db.update_user(ctx.uid, gt_token=token, gt_mobile=mobile, gt_nick=nick,
                   gt_auth_prefix=prefix, gt_bound_at=db.iso(), last_error=None)
    db.add_log(ctx.uid, "success", "bind",
               "广铁授权绑定成功（%s%s）" % (mobile or "未知手机号", (" / " + nick) if nick else ""))
    engine.start_user(ctx.uid)
    return {"ok": True, "snapshot": snap, "mobile": mobile, "nick": nick,
            "warning": None if ok else ("令牌已保存，但积分接口校验未通过（%s）" %
                                        " ｜ ".join("%s=%s" % (a["mode"], a["http"]) for a in diag.get("attempts", [])))}


@route("POST", r"/api/v1/bind/probe")
def api_bind_probe(ctx):
    raw = str(ctx.body.get("url") or "").strip()
    if not raw:
        raise ApiError("请先粘贴授权链接或令牌")
    mobile = str(ctx.body.get("mobile") or "").strip() or None
    res = diagnose(raw, mobile)
    try:
        print("[diag] " + json.dumps(res, ensure_ascii=False)[:2400], flush=True)
    except Exception:
        pass
    brief = " ｜ ".join("%s=%s/%s" % (a["mode"], a["http"], a["code"]) for a in res.get("attempts", []))
    db.add_log(ctx.uid, "info" if res.get("ok") else "warn", "bind",
               "令牌诊断：%s（%s）" % (res.get("message", ""), brief[:300]))
    return res


@route("POST", r"/api/v1/bind/clear")
def api_bind_clear(ctx):
    db.update_user(ctx.uid, gt_token=None, gt_mobile=None, gt_nick=None, gt_bound_at=None, engine_on=0)
    db.add_log(ctx.uid, "warn", "bind", "已解绑广铁账号")
    return {"ok": True}


@route("POST", r"/api/v1/notify/test")
def api_notify_test(ctx):
    key = str(ctx.body.get("key") or ctx.user.get("push_key") or "")
    if not key:
        raise ApiError("请填写推送密钥")
    ok, raw = push.test(key)
    db.update_user(ctx.uid, push_key=key)
    if not ok:
        raise ApiError(raw)
    db.add_log(ctx.uid, "success", "push", "推送测试成功")
    return {"ok": True, "raw": raw}


@route("POST", r"/api/v1/theme")
def api_theme(ctx):
    db.update_user(ctx.uid, theme=str(ctx.body.get("theme") or "light")[:12])
    return {"ok": True}


# ---------------- 请求基础设施 ----------------
class Ctx:
    def __init__(self):
        self.body = {}
        self.query = {}
        self.user = None
        self.uid = 0
        self.headers = {}


class Handler(BaseHTTPRequestHandler):
    server_version = "GTIntegral/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        sys.stderr.write("[http] %s - %s\n" % (self.address_string(), fmt % args))

    # -- 响应
    def parse_request(self):
        ok = super().parse_request()
        if not ok:
            try:
                _mark("BAD_REQUEST line=%r" % (self.raw_requestline[:160],))
            except Exception:
                pass
        return ok

    def do_OPTIONS(self):
        self._send(204, b"", extra={
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type,Authorization",
            "Access-Control-Max-Age": "600",
        })

    def _send(self, status, payload, ctype="application/json; charset=utf-8", extra=None):
        raw = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Access-Control-Allow-Origin", "*")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def _cookie_token(self):
        raw = self.headers.get("Cookie") or ""
        c = SimpleCookie()
        try:
            c.load(raw)
        except Exception:
            return None
        m = c.get(COOKIE)
        return m.value if m else None

    def _read_body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except Exception:
            n = 0
        if n <= 0:
            return {}
        if n > MAX_BODY:
            raise ApiError("请求体过大", 413)
        raw = self.rfile.read(n)
        try:
            return json.loads(raw.decode("utf-8", "replace") or "{}")
        except Exception:
            return {}

    def _dispatch(self, method):
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        ctx = Ctx()
        ctx.query = urllib.parse.parse_qs(parsed.query)
        token = None
        auth = self.headers.get("Authorization") or ""
        if auth.startswith("Bearer "):
            token = auth[7:].strip()
        token = token or self._cookie_token()
        payload = verify_token(token) if token else None
        if payload:
            u = db.get_user(int(payload["uid"]))
            if u and u.get("enabled"):
                ctx.user = u
                ctx.uid = u["id"]
        if not ctx.user:
            # 单用户模式：无登录环节，始终使用本机用户
            u = db.local_user()
            ctx.user = u
            ctx.uid = u["id"]
        try:
            if method in ("POST", "PUT", "PATCH"):
                ctx.body = self._read_body()
            for m, rx, need_auth, need_admin, fn in routes:
                if m != method:
                    continue
                mt = rx.match(path)
                if not mt:
                    continue
                if need_auth and not ctx.user:
                    raise ApiError("未登录", 401)
                if need_admin and not ctx.user.get("is_admin"):
                    raise ApiError("无管理权限", 403)
                ctx.params = mt.groups()
                result = fn(ctx)
                extra = {}
                if path.endswith("/auth/login") or path.endswith("/auth/register"):
                    extra["Set-Cookie"] = "%s=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=%d" % (
                        COOKIE, result.get("token", ""), 14 * 86400)
                if path.endswith("/auth/logout"):
                    extra["Set-Cookie"] = COOKIE + "=; Path=/; HttpOnly; Max-Age=0"
                if isinstance(result, dict) and "token" in result:
                    pass
                self._send(200, result, extra=extra)
                return
            if path.startswith("/api/"):
                self._send(404, {"error": "接口不存在"})
                return
            self._serve_static(path)
        except ApiError as e:
            self._send(e.status, {"error": e.message})
        except GTError as e:
            self._send(502, {"error": e.message})
        except Exception:
            traceback.print_exc()
            self._send(500, {"error": "服务器内部错误"})

    def _serve_static(self, path):
        if path in ("/", "/index.html"):
            fname = "index.html"
        else:
            fname = path.lstrip("/")
        full = os.path.normpath(os.path.join(WEB_DIR, fname))
        if not full.startswith(WEB_DIR) or not os.path.isfile(full):
            full = os.path.join(WEB_DIR, "index.html")
        ctype = mimetypes.guess_type(full)[0] or "text/plain; charset=utf-8"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        with open(full, "rb") as f:
            raw = f.read()
        self._send(200, raw, ctype=ctype)

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_HEAD(self):
        self._dispatch("GET")


def _mark(msg):
    """把启动阶段写进应用私有 boot.log，Android 壳会读它显示"""
    try:
        d = os.path.dirname(db.DB_PATH) or "."
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "boot.log"), "a", encoding="utf-8") as f:
            f.write("[py] " + msg + "\n")
    except Exception:
        pass


def main():
    db.conn()
    engine.start_thread()
    host = os.environ.get("GT_HOST", "0.0.0.0")
    port = int(os.environ.get("GT_PORT", "8787"))
    _mark("db ready at %s" % db.DB_PATH)
    try:
        srv = ThreadingHTTPServer((host, port), Handler)
        _mark("listening on %s:%d" % (host, port))
    except Exception as e:
        _mark("BIND FAILED %s:%d -> %s" % (host, port, e))
        raise
    print("广铁积分助手已启动（单用户免登录）： http://%s:%d" % (host, port), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        engine.stop_thread()
        srv.shutdown()


def set_engine(on):
    """供 Android 壳调用：开/关引擎（不销毁 HTTP 服务）"""
    u = db.local_user()
    db.update_user(u["id"], engine_on=1 if on else 0)
    if on:
        engine.start_user(u["id"])
    else:
        engine.stop_user(u["id"])
    return bool(on)


def configure(db_path=None, port=None, host=None):
    """供 Android 壳调用：指定可写数据库路径与监听地址。"""
    if db_path:
        db.DB_PATH = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
    if port:
        os.environ["GT_PORT"] = str(port)
    if host:
        os.environ["GT_HOST"] = host
    return {"db": db.DB_PATH, "web": WEB_DIR}


if __name__ == "__main__":
    main()
