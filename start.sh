#!/bin/sh
# 后台常驻启动：./start.sh [端口]
cd "$(dirname "$0")" || exit 1
PORT="${1:-${GT_PORT:-8787}}"
mkdir -p data
DF="data/gt.daemon.pid"

if [ -f "$DF" ] && kill -0 "$(cat "$DF")" 2>/dev/null; then
  echo "守护已在运行（PID $(cat "$DF")）"
  echo "本机访问 http://127.0.0.1:$PORT"
  exit 0
fi

GT_PORT="$PORT" nohup sh daemon.sh >> data/gt.log 2>&1 &
sleep 1.6

if [ -f "$DF" ] && kill -0 "$(cat "$DF")" 2>/dev/null; then
  echo "已启动守护（PID $(cat "$DF")），端口 $PORT"
  echo "本机访问 http://127.0.0.1:$PORT"
  echo "日志文件 data/gt.log"
else
  echo "启动失败，最近日志："
  tail -n 8 data/gt.log 2>/dev/null
  exit 1
fi