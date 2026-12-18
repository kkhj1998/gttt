#!/bin/sh
# 一键启动（默认模拟模式，便于先跑通界面）
cd "$(dirname "$0")" || exit 1
: "${GT_PORT:=8787}"
: "${GT_MOCK:=1}"
export GT_PORT GT_MOCK
exec python3 app/main.py