# -*- coding: utf-8 -*-
"""鉴权：PBKDF2 口令哈希 + HMAC-SHA256 自签令牌（零依赖）。"""
import base64
import hashlib
import hmac
import json
import os
import time

SECRET = os.environ.get("GT_SECRET", "").encode() or hashlib.sha256(
    ("gt-integral:" + (os.environ.get("GT_DB", "local") or "local")).encode()
).digest()
TOKEN_TTL = 60 * 60 * 24 * 14


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def verify_token(token):
    if not token or "." not in token:
        return None
    body, sig = token.rsplit(".", 1)
    want = _b64(hmac.new(SECRET, body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, want):
        return None
    try:
        payload = json.loads(_unb64(body))
    except Exception:
        return None
    if int(payload.get("exp", 0)) < time.time():
        return None
    return payload