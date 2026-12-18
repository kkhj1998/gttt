#!/bin/sh
# 运行状态自检
cd "$(dirname "$0")" || exit 1
PORT="${1:-${GT_PORT:-8787}}"

P=""
for p in $(pgrep -x python3 2>/dev/null); do
  if tr '\0' ' ' < "/proc/$p/cmdline" 2>/dev/null | grep -q 'app/main.py'; then P="$p"; fi
done

if [ -n "$P" ]; then
  echo "进程：运行中  PID $P"
else
  echo "进程：未运行"
fi

python3 -c "
import urllib.request, json
try:
    r = urllib.request.urlopen('http://127.0.0.1:$PORT/api/v1/status', timeout=3)
    d = json.loads(r.read().decode())
    s = d.get('summary') or {}
    st = '已绑定' if s.get('bound') else '未绑定'
    print('接口：HTTP', r.status, '|', st, '| 今日', s.get('today_total'), '/', s.get('cap_total'), '| 引擎', '运行' if s.get('engine_on') else '停止')
except Exception as e:
    print('接口：不可达（', e.__class__.__name__, '）')
" 2>/dev/null

echo "数据：$(ls -1 data/gt.db 2>/dev/null || echo '尚未生成')"
echo "日志：data/gt.log（最近 3 行）"
tail -n 3 data/gt.log 2>/dev/null