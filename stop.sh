#!/bin/sh
# 停止守护与服务
cd "$(dirname "$0")" || exit 1
DF="data/gt.daemon.pid"
stopped=0

if [ -f "$DF" ]; then
  P=$(cat "$DF" 2>/dev/null)
  if [ -n "$P" ] && kill "$P" 2>/dev/null; then stopped=1; fi
  rm -f "$DF"
fi

for p in $(pgrep -x python3 2>/dev/null); do
  if tr '\0' ' ' < "/proc/$p/cmdline" 2>/dev/null | grep -q 'app/main.py'; then
    kill "$p" 2>/dev/null && stopped=1
  fi
done

if [ "$stopped" = "1" ]; then
  echo "已停止（守护与服务都关了）"
else
  echo "没有在运行的实例"
fi