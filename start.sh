#!/bin/sh
# =============================================================================
# 企查查开放平台 Mock 服务 —— Linux / macOS 启动脚本
# 适用：macOS、CentOS 7/8、银河麒麟 V10（x86_64 / aarch64）、统信 UOS、Ubuntu
# 依赖：仅需 Python 3.6+（系统自带即可），无任何第三方库
#
# 用法：
#   ./start.sh                      前台启动（HTTPS，Ctrl+C 停止）
#   ./start.sh -d                   后台启动（日志写入 logs/）
#   ./start.sh --http -p 8080       明文 HTTP 调试模式
#   ./start.sh --check              仅校验配置
#   ./start.sh --gen-cert           重新生成自签名证书
# =============================================================================
set -e

BASE_DIR=$(cd "$(dirname "$0")" && pwd)
cd "$BASE_DIR"

PID_FILE="$BASE_DIR/logs/qcc-mock.pid"
OUT_FILE="$BASE_DIR/logs/qcc-mock.out"
DAEMON=0
ARGS=""

for arg in "$@"; do
    case "$arg" in
        -d|--daemon) DAEMON=1 ;;
        *) ARGS="$ARGS $arg" ;;
    esac
done

# ---------------------------------------------------------------- 探测 Python
PY=""
for candidate in "$QCCMOCK_PYTHON" python3 python /usr/bin/python3 /usr/local/bin/python3; do
    [ -z "$candidate" ] && continue
    if command -v "$candidate" >/dev/null 2>&1; then
        if "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3,6) else 1)' >/dev/null 2>&1; then
            PY="$candidate"
            break
        fi
    fi
done

if [ -z "$PY" ]; then
    echo "[错误] 未找到 Python 3.6+ 运行环境。"
    echo "       CentOS/麒麟: sudo yum install -y python3   或   sudo dnf install -y python3"
    echo "       Ubuntu/UOS : sudo apt install -y python3"
    echo "       也可通过环境变量指定: QCCMOCK_PYTHON=/path/to/python3 ./start.sh"
    exit 1
fi

mkdir -p "$BASE_DIR/logs" "$BASE_DIR/certs"

# ------------------------------------------------------------ 重复启动检查
if [ -f "$PID_FILE" ]; then
    OLD_PID=$(cat "$PID_FILE" 2>/dev/null || echo "")
    if [ -n "$OLD_PID" ] && kill -0 "$OLD_PID" 2>/dev/null; then
        echo "[提示] 服务已在运行 (PID=$OLD_PID)。如需重启请先执行 ./stop.sh"
        exit 0
    fi
    rm -f "$PID_FILE"
fi

echo "[信息] Python 解释器: $($PY -c 'import sys;print(sys.executable, sys.version.split()[0])')"
echo "[信息] 工作目录    : $BASE_DIR"

if [ "$DAEMON" = "1" ]; then
    # shellcheck disable=SC2086
    nohup "$PY" "$BASE_DIR/run.py" $ARGS >"$OUT_FILE" 2>&1 &
    echo $! > "$PID_FILE"
    sleep 1
    NEW_PID=$(cat "$PID_FILE")
    if kill -0 "$NEW_PID" 2>/dev/null; then
        echo "[成功] 服务已后台启动 (PID=$NEW_PID)"
        echo "       控制台输出: $OUT_FILE"
        echo "       运行日志  : $BASE_DIR/logs/qcc-mock.log"
        echo "       停止服务  : ./stop.sh"
    else
        echo "[失败] 服务启动失败，请查看 $OUT_FILE"
        tail -n 30 "$OUT_FILE" 2>/dev/null || true
        rm -f "$PID_FILE"
        exit 1
    fi
else
    # shellcheck disable=SC2086
    exec "$PY" "$BASE_DIR/run.py" $ARGS
fi
