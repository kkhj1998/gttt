#!/bin/sh
# 自愈守护：服务异常退出后自动拉起，进程被系统回收也能恢复
cd "$(dirname "$0")" || exit 1
mkdir -p data
echo $$ > data/gt.daemon.pid
LOG="data/gt.log"
PORT="${GT_PORT:-8787}"

while :; do
  GT_PORT="$PORT" python3 app/main.py >> "$LOG" 2>&1
  echo "[daemon] $(date '+%F %T') 服务退出，3 秒后重启" >> "$LOG"
  sleep 3
done