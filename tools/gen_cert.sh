#!/bin/sh
# =============================================================================
# 生成自签名 HTTPS 证书（Linux / macOS）
#
# 用法:
#   ./tools/gen_cert.sh                                  使用默认参数
#   ./tools/gen_cert.sh mock.qcc.local 3650              指定域名与有效期
#   SAN_EXTRA="DNS:api.test.com,IP:10.0.0.8" ./tools/gen_cert.sh
#
# 生成结果: certs/server.crt  与  certs/server.key
# 替换为企业自有证书时，只需覆盖这两个文件，或修改 config/server.json 中
# server.certFile / server.keyFile 指向新路径。
# =============================================================================
set -e

BASE_DIR=$(cd "$(dirname "$0")/.." && pwd)
CERT_DIR="${CERT_DIR:-$BASE_DIR/certs}"
CN="${1:-localhost}"
DAYS="${2:-3650}"
SAN="DNS:localhost,DNS:$CN,DNS:api.qichacha.com,DNS:openapi.qcc.com,IP:127.0.0.1"
[ -n "$SAN_EXTRA" ] && SAN="$SAN,$SAN_EXTRA"

if ! command -v openssl >/dev/null 2>&1; then
    echo "[错误] 未找到 openssl 命令。"
    echo "       CentOS/麒麟: sudo yum install -y openssl"
    echo "       Ubuntu/UOS : sudo apt install -y openssl"
    exit 1
fi

mkdir -p "$CERT_DIR"

echo "[信息] 证书目录 : $CERT_DIR"
echo "[信息] CN       : $CN"
echo "[信息] 有效期   : $DAYS 天"
echo "[信息] SAN      : $SAN"

if openssl req -x509 -newkey rsa:2048 -nodes \
    -keyout "$CERT_DIR/server.key" -out "$CERT_DIR/server.crt" \
    -days "$DAYS" \
    -subj "/C=CN/ST=Jiangsu/L=Suzhou/O=QCC Mock Server/OU=Dev/CN=$CN" \
    -addext "subjectAltName=$SAN" 2>/dev/null; then
    echo "[成功] 已生成带 SAN 扩展的证书"
else
    echo "[提示] 当前 openssl 不支持 -addext，改用兼容模式生成"
    openssl req -x509 -newkey rsa:2048 -nodes \
        -keyout "$CERT_DIR/server.key" -out "$CERT_DIR/server.crt" \
        -days "$DAYS" \
        -subj "/C=CN/ST=Jiangsu/L=Suzhou/O=QCC Mock Server/OU=Dev/CN=$CN"
fi

chmod 600 "$CERT_DIR/server.key" 2>/dev/null || true
echo "[完成] $CERT_DIR/server.crt"
echo "[完成] $CERT_DIR/server.key"
echo ""
echo "查看证书信息: openssl x509 -in $CERT_DIR/server.crt -noout -text | head -20"
