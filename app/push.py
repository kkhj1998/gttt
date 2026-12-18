# -*- coding: utf-8 -*-
"""微信提醒：SCT 开头走 Server酱 Turbo，其余走 PushPlus。"""
import json
import urllib.parse
import urllib.request

TIMEOUT = 12


def _post_json(url, payload):
    data = json.dumps(payload, ensure_ascii=False).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read().decode("utf-8", "replace")


def _post_form(url, form):
    data = urllib.parse.urlencode(form).encode()
    req = urllib.request.Request(url, data=data, method="POST")
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read().decode("utf-8", "replace")


def send(key, title, content):
    if not key:
        return False, "未填推送密钥"
    key = key.strip()
    try:
        if key.upper().startswith("SCT"):
            raw = _post_form(
                "https://sctapi.ftqq.com/%s.send" % key,
                {"title": title[:32], "desp": content},
            )
        else:
            raw = _post_json(
                "https://www.pushplus.plus/send",
                {"token": key, "title": title[:32], "content": content, "template": "html"},
            )
        try:
            ok = json.loads(raw).get("code") in (0, 200, "0")
        except Exception:
            ok = True
        return ok, raw[:200]
    except Exception as e:
        return False, "推送失败：%s" % e


def test(key):
    return send(key, "广铁积分助手 · 推送测试", "收到这条消息说明推送配置成功。")