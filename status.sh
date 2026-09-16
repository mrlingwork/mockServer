#!/bin/sh
# 企查查 Mock 服务 —— 状态查看（Linux / macOS）
BASE_DIR=$(cd "$(dirname "$0")" && pwd)
PID_FILE="$BASE_DIR/logs/qcc-mock.pid"

if [ -f "$PID_FILE" ]; then
    PID=$(cat "$PID_FILE" 2>/dev/null || echo "")
    if [ -n "$PID" ] && kill -0 "$PID" 2>/dev/null; then
        echo "[运行中] PID=$PID"
        ps -o pid,ppid,etime,rss,command -p "$PID" 2>/dev/null || true
        exit 0
    fi
fi
echo "[未运行]"
exit 1
