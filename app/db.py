# -*- coding: utf-8 -*-
"""SQLite 存储层：零依赖，线程安全（每线程一个连接）。"""
import os
import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

DB_PATH = os.environ.get("GT_DB", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "gt.db"))
_local = threading.local()
_init_lock = threading.Lock()
_initialized = False

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  phone TEXT UNIQUE,
  username TEXT,
  pass_hash TEXT,
  pass_salt TEXT,
  is_admin INTEGER DEFAULT 0,
  enabled INTEGER DEFAULT 1,
  created_at TEXT,
  expires_at TEXT,
  gt_token TEXT,
  gt_auth_prefix TEXT,
  gt_refresh_at TEXT,
  gt_mobile TEXT,
  gt_nick TEXT,
  gt_bound_at TEXT,
  push_key TEXT,
  theme TEXT DEFAULT 'light',
  settings TEXT DEFAULT '{}',
  engine_on INTEGER DEFAULT 0,
  last_seen TEXT,
  last_error TEXT
);
CREATE TABLE IF NOT EXISTS logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER,
  ts TEXT,
  level TEXT,
  task TEXT,
  message TEXT
);
CREATE TABLE IF NOT EXISTS daily (
  user_id INTEGER,
  day TEXT,
  total INTEGER DEFAULT 0,
  items TEXT DEFAULT '{}',
  updated_at TEXT,
  PRIMARY KEY (user_id, day)
);
CREATE TABLE IF NOT EXISTS done_items (
  user_id INTEGER,
  day TEXT,
  task TEXT,
  ref TEXT,
  ts TEXT,
  PRIMARY KEY (user_id, day, task, ref)
);
CREATE TABLE IF NOT EXISTS site (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  register_open INTEGER DEFAULT 1,
  trial_days INTEGER DEFAULT 4,
  admin_qq TEXT DEFAULT '',
  updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_logs_user ON logs(user_id, id DESC);
"""

DEFAULT_SETTINGS = {
    "sign": True,
    "read": True,
    "like": True,
    "share": True,
    "comment": True,
    "video": True,
    "step": True,
    "read_interval": 120,      # 阅读间隔秒（60-360）
    "comment_interval": 1200,  # 留言间隔秒（>=20 分钟）
    "comment_daily": 5,        # 每日留言上限 1-5
    "comment_board": "站段",   # 留言打在哪个板块
    "comment_pool": [
        "安全意识要时刻在线，班前多看一眼、多问一句，很多隐患就挡住了。",
        "预防为主、防消结合，制度记在心里，动作落在手上。",
        "人民铁路为人民，岗位虽小责任不小，把每件小事做扎实。",
        "内容很实用，已转给班组同事一起学，互相提醒比一个人记更牢。",
        "集团发展离不开每个人的努力，从自己岗位做起，共勉。",
        "读后有启发，希望多推送这类贴近一线的务实内容。",
        "学到的不只是知识，更是习惯，下班回家也把安全这根弦绷紧。",
    ],
}


def utcnow():
    return datetime.now(timezone.utc)


def iso(dt=None):
    return (dt or utcnow()).astimezone().isoformat(timespec="seconds")


def today():
    return datetime.now().astimezone().strftime("%Y-%m-%d")


def conn():
    if not _initialized:
        with _init_lock:
            _ensure_init()
    c = getattr(_local, "conn", None)
    if c is None:
        c = sqlite3.connect(DB_PATH, timeout=15, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=8000")
        _local.conn = c
    return c


def _ensure_init():
    global _initialized
    if _initialized:
        return
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=15)
    c.executescript(SCHEMA)
    # 老库平滑补列
    for col, ddl in (("gt_auth_prefix", "TEXT"), ("gt_refresh_at", "TEXT")):
        try:
            c.execute("ALTER TABLE users ADD COLUMN %s %s" % (col, ddl))
        except sqlite3.OperationalError:
            pass
    c.execute(
        "INSERT OR IGNORE INTO site(id, register_open, trial_days, admin_qq, updated_at) VALUES (1,0,0,'',?)",
        (iso(),),
    )
    c.commit()
    c.close()
    _initialized = True


# ---------- 用户 ----------
def get_user(uid):
    r = conn().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    return dict(r) if r else None


def local_user():
    """单用户模式：始终返回同一个本机用户，首次访问时自动创建。"""
    c = conn()
    r = c.execute("SELECT * FROM users ORDER BY id LIMIT 1").fetchone()
    if r:
        return dict(r)
    far = iso(utcnow() + timedelta(days=36500))
    cur = c.execute(
        """INSERT INTO users(username,phone,pass_hash,pass_salt,is_admin,enabled,created_at,expires_at,settings)
           VALUES('local',NULL,'','',1,1,?,?,?)""",
        (iso(), far, json.dumps(DEFAULT_SETTINGS)),
    )
    c.commit()
    return get_user(cur.lastrowid)


def update_user(uid, **fields):
    if not fields:
        return
    cols = ", ".join("%s=?" % k for k in fields)
    conn().execute("UPDATE users SET %s WHERE id=?" % cols, list(fields.values()) + [uid])
    conn().commit()


def user_settings(u):
    s = dict(DEFAULT_SETTINGS)
    try:
        s.update(json.loads(u.get("settings") or "{}"))
    except Exception:
        pass
    # 旧库/空池自动补上内置模板
    if not s.get("comment_pool"):
        s["comment_pool"] = list(DEFAULT_SETTINGS["comment_pool"])
    return s


def save_settings(uid, settings):
    conn().execute("UPDATE users SET settings=? WHERE id=?", (json.dumps(settings, ensure_ascii=False), uid))
    conn().commit()


def list_users():
    rows = conn().execute("SELECT * FROM users ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]


# ---------- 日志 ----------
def add_log(uid, level, task, message):
    c = conn()
    c.execute("INSERT INTO logs(user_id,ts,level,task,message) VALUES(?,?,?,?,?)", (uid, iso(), level, task, message))
    c.execute("DELETE FROM logs WHERE user_id=? AND id NOT IN (SELECT id FROM logs WHERE user_id=? ORDER BY id DESC LIMIT 500)", (uid, uid))
    c.commit()


def list_logs(uid, limit=80):
    rows = conn().execute("SELECT * FROM logs WHERE user_id=? ORDER BY id DESC LIMIT ?", (uid, int(limit))).fetchall()
    return [dict(r) for r in rows]


def clear_logs(uid):
    conn().execute("DELETE FROM logs WHERE user_id=?", (uid,))
    conn().commit()


# ---------- 当日快照 ----------
def save_daily(uid, day, total, items):
    c = conn()
    c.execute(
        """INSERT INTO daily(user_id,day,total,items,updated_at) VALUES(?,?,?,?,?)
           ON CONFLICT(user_id,day) DO UPDATE SET total=excluded.total, items=excluded.items, updated_at=excluded.updated_at""",
        (uid, day, int(total), json.dumps(items, ensure_ascii=False), iso()),
    )
    c.commit()


def get_daily(uid, day):
    r = conn().execute("SELECT * FROM daily WHERE user_id=? AND day=?", (uid, day)).fetchone()
    if not r:
        return None
    d = dict(r)
    try:
        d["items"] = json.loads(d.get("items") or "{}")
    except Exception:
        d["items"] = {}
    return d


def trend(uid, days=7):
    rows = conn().execute(
        "SELECT day,total FROM daily WHERE user_id=? ORDER BY day DESC LIMIT ?", (uid, int(days))
    ).fetchall()
    return [{"day": r["day"], "total": r["total"]} for r in reversed(rows)]


def mark_done(uid, day, task, ref):
    c = conn()
    c.execute("INSERT OR IGNORE INTO done_items(user_id,day,task,ref,ts) VALUES(?,?,?,?,?)", (uid, day, task, str(ref), iso()))
    c.commit()
    return c.total_changes > 0


def done_refs(uid, day, task):
    rows = conn().execute("SELECT ref FROM done_items WHERE user_id=? AND day=? AND task=?", (uid, day, task)).fetchall()
    return [r["ref"] for r in rows]


def count_done(uid, day, task):
    r = conn().execute("SELECT COUNT(*) n FROM done_items WHERE user_id=? AND day=? AND task=?", (uid, day, task)).fetchone()
    return int(r["n"]) if r else 0


# ---------- 站点 ----------
