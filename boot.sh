#!/bin/sh
# 幂等拉起：供终端启动、快捷指令或手动调用
cd "$(dirname "$0")" || exit 1
DF="data/gt.daemon.pid"

if [ -f "$DF" ] && kill -0 "$(cat "$DF")" 2>/dev/null; then
  # 守护在，服务若是被单独杀掉，等它自己拉起即可
  exit 0
fi

./start.sh >/dev/null 2>&1 &
exit 0
