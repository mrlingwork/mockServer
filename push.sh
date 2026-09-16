#!/usr/bin/env bash
# ============================================================
# 一键部署到 Hugging Face Spaces
# 前置（需你本人操作，AI 无法代做）：
#   1. 注册 HF 账号   https://huggingface.co/join  （邮箱 + 人机验证 + 邮箱点击验证）
#   2. 创建访问令牌   https://huggingface.co/settings/tokens  （勾选 write 权限）
#   3. 新建 Space      https://huggingface.co/spaces  → SDK 选 Docker，建议选 Private
# 运行方式（令牌走环境变量，不落盘）：
#   HF_USER=你的用户名 HF_SPACE=qcc-mock-server HF_TOKEN=你的令牌 bash push.sh
# ============================================================
set -e

HF_USER="${HF_USER:?请设置环境变量 HF_USER（你的 HF 用户名）}"
HF_SPACE="${HF_SPACE:-qcc-mock-server}"
HF_TOKEN="${HF_TOKEN:?请设置环境变量 HF_TOKEN（HF Settings→Tokens 创建，勾选 write）}"

REMOTE="https://${HF_USER}:${HF_TOKEN}@huggingface.co/spaces/${HF_USER}/${HF_SPACE}"

cd "$(dirname "$0")"

git init -q 2>/dev/null || true
git remote remove hf 2>/dev/null || true
git remote add hf "$REMOTE"

git add .
if git commit -m "deploy qcc-mock-server $(date +%F)"; then
  echo "已提交改动"
else
  echo "无新改动，直接推送"
fi

git push hf main 2>/dev/null || git push hf master

# 清理本地 remote 中的令牌残留（不写入仓库）
git remote remove hf 2>/dev/null || true

echo ""
echo "✅ 部署完成，公网地址："
echo "   https://${HF_USER}-${HF_SPACE}.hf.space"
echo "   管理后台：https://${HF_USER}-${HF_SPACE}.hf.space/admin/ui"
echo ""
echo "⚠️ 安全提示：若 Space 为 Public，config/sources/qcc.json 里的 secretKey 会公开。"
echo "   建议发布前把 secretKey 改成占位值，或建 Space 时直接选 Private。"
