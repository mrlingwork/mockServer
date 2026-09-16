# 部署到 Hugging Face Spaces（免费公网）

> ⚠️ **本方案已作废（2026-09-16）**：HF 已改为「创建 Docker/Gradio Space 需要 PRO 付费订阅」，
> 免费账户只剩 Static Spaces（无法运行 Python 服务）。请改用 `DEPLOY_RENDER.md`（Render 免费层）。
> 以下内容仅作历史参考。

本服务**应用代码零改动**即可发布到 HF Spaces：
- `config/server.json` 已是 `host:0.0.0.0` / `port:8087` / `https:false`，与 Dockerfile 的 `EXPOSE 8087`、
  README.md frontmatter 的 `app_port: 8087` 完全对应。
- HF 平台负责外层 HTTPS，容器内只需明文 HTTP 监听 8087。

## 一、发布前安全清单（务必先看）

HF Spaces 默认是**公开仓库**，以下信息会随代码暴露给任何人：

1. **secretKey 泄露**：`config/sources/qcc.json` 含测试 `secretKey`。
   - 方案 A（推荐）：把 Space 设为 **Private**（HF 免费账号可建 private Space）。
   - 方案 B：发布前把 `qcc.json` 的 `secretKey` 改成占位值（如 `CHANGE_ME`），或把该源 `auth.type` 设为 `none`（联调用免鉴权）。
2. **管理后台公网暴露**：`/admin/ui` 默认无鉴权，任何人可改报文。
   - 建议：Space 设 Private；或在 `config/server.json` 把 `adminEnabled` 设为 `false` 再发布。
3. **持久化**：HF Space 重启/重建后磁盘写入会丢失。通过 Web UI 运行时改的报文，在 Space 重建后回到仓库版本。
   - 以**仓库中的报文文件为准**，需要变更就改文件后 `git push`。

## 二、推送步骤

```bash
# 1. 在 https://huggingface.co/spaces 点 New Space
#    - SDK 选 Docker
#    - 设 Private（如需隐藏配置）
#    - Hardware 选 CPU basic（免费）
#    创建后复制仓库地址：https://huggingface.co/spaces/<你的用户名>/<space名>

cd /Users/lingl/AIDir/企查查mock服务/qcc-mock-server

# 2. 初始化并关联（仅首次）
git init
git remote add hf https://huggingface.co/spaces/<你的用户名>/<space名>

# 3. 提交并推送
git add .
git commit -m "deploy qcc-mock-server to hf spaces"
git push hf main
```

推送后 HF 会自动按 Dockerfile 构建并启动，构建/运行日志在 Space 页面的 **Logs** 标签。
启动成功后，公网地址为 `https://<你的用户名>-<space名>.hf.space`，
管理后台 `https://<你的用户名>-<space名>.hf.space/admin/ui`。

## 三、冷启动提示

HF 免费实例在**长时间无请求后会休眠**，下一次访问需要几秒~十几秒冷启动。
如果是持续联调（请求频繁）则基本无感；若要求「时刻在线」，可考虑付费升级硬件或走其他方案。

## 四、本地验证（可选，需本机有 docker）

```bash
docker build -t qcc-mock-server .
docker run -p 8087:8087 qcc-mock-server
# 浏览器打开 http://localhost:8087/admin/ui
```
