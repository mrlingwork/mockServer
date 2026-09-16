#!/bin/sh
# 企查查 Mock 服务 —— 停止脚本（Linux / macOS）
BASE_DIR=$(cd "$(dirname "$0")" && pwd)
PID_FILE="$BASE_DIR/logs/qcc-mock.pid"

if [ ! -f "$PID_FILE" ]; then
    echo "[提示] 未找到 PID 文件，服务可能未以后台方式启动。"
    echo "       可手动查找: ps -ef | grep '[r]un.py'"
    exit 0
fi

PID=$(cat "$PID_FILE" 2>/dev/null || echo "")
if [ -z "$PID" ] || ! kill -0 "$PID" 2>/dev/null; then
    echo "[提示] 进程 $PID 不存在，清理 PID 文件。"
    rm -f "$PID_FILE"
    exit 0
fi

kill "$PID" 2>/dev/null || true
i=0
while [ $i -lt 20 ]; do
    if ! kill -0 "$PID" 2>/dev/null; then
        break
    fi
    sleep 0.5
    i=$((i + 1))
done

if kill -0 "$PID" 2>/dev/null; then
    echo "[警告] 进程未在 10 秒内退出，执行强制终止。"
    kill -9 "$PID" 2>/dev/null || true
fi

rm -f "$PID_FILE"
echo "[成功] 服务已停止 (PID=$PID)"
