# Render 免费层部署指南（当前推荐方案）

> 背景：Hugging Face Spaces 自 2026 年起创建 Docker/Gradio Space 需要 PRO 付费订阅，
> 免费仅剩 Static Spaces（只能托管静态页面，无法运行 Python 服务），故放弃 HF 方案。
> 改用 **Render.com 免费层**：免信用卡、支持 Docker、自动 HTTPS、送 `*.onrender.com` 固定域名。

## 一、Render 免费层关键事实（2026-09 核实）

| 项目 | 说明 |
|---|---|
| 信用卡 | **不需要**（GitHub/Google/邮箱注册即可） |
| 费用 | 免费 Web Service，750 实例小时/月（够 1 个服务全天运行） |
| 配置 | 0.1 CPU / 512 MB 内存（本 Mock 服务足够） |
| **休眠策略** | **15 分钟无请求自动休眠，下次请求冷启动约 50~60 秒** |
| 域名 | `https://<服务名>.onrender.com` 固定不变，自动 HTTPS |
| 持久化 | 文件系统**临时**（重启/重新部署后运行时改动丢失，以仓库内报文为准） |
| 部署方式 | ① 连 GitHub/GitLab/Bitbucket 账号（可读私有仓库、push 自动部署）；② **Public Git Repository** 填公开仓库 URL（无需绑定账号，**但不支持自动部署**）；③ 预构建 Docker 镜像 |

## 二、部署步骤（约 10 分钟）

### 1. 代码放到 Git 仓库
本项目代码已托管在 **Gitee**：`https://gitee.com/linglei/mock-server.git`（默认分支 `master`），无需重建仓库。若需在别处另建：

```bash
git remote add origin <你的仓库地址>
git push -u origin master
```

**Render 拉代码的三条路径**（对应上面「部署方式」①②③，按你的仓库平台选）：

| 路径 | 适用 | 自动部署 |
|---|---|---|
| Git Provider 账号连接 | GitHub / GitLab / Bitbucket（公开或私有） | ✅ push 即自动重新部署 |
| **Public Git Repository** | 任何**公开**仓库，填 URL 即可。Gitee 走这条 | ❌ 需在面板手动 **Manual Deploy** |
| Existing Image | 已构建好镜像 | — |

> Gitee 用户注意：Render 的 Git Provider 授权**只支持 GitHub/GitLab/Bitbucket**，所以
> ① Gitee 公开仓库 → 用 **Public Git Repository** 填 `https://gitee.com/linglei/mock-server.git`；
> ② Gitee 私有仓库目前无法直连（Render 不持有 Gitee 凭据，Public URL 方式也读不到私有库）——
> 这也是本仓库当前保持公开的原因之一。若希望「私有仓库 + 自动部署」，需把代码镜像一份到 GitHub。

> 分支名以仓库实际默认分支为准：本项目当前为 `master`（Gitee 仓库默认分支）。若你的仓库默认是 `main`，把上面最后一行换成 `git push -u origin main`，并在 Render 创建服务时把 **Branch** 选成对应分支。

`.gitignore` 已排除 `.workbuddy/`、`*.bak`、`logs/`、`certs/` 等敏感/缓存文件，可直接推。

### 2. Render 创建 Web Service
1. 注册/登录 [render.com](https://render.com)（可用 GitHub/Google/邮箱注册，**不需要信用卡**）。
2. Dashboard → **New +** → **Web Service**。
3. 选择代码来源：
   - 用 **Public Git Repository** → 填 `https://gitee.com/linglei/mock-server.git` → Connect；
   - 或先用 **Git Provider** 连接 GitHub 账号再选仓库（支持自动部署）。
   注意把 **Branch** 选为 `master`。
4. 配置：
   - **Name**：`qcc-mock-server`（决定公网域名）
   - **Region**：Singapore（离国内最近，延迟最低）
   - **Runtime**：会自动检测到 `Dockerfile`，保持即可
   - **Instance Type**：**Free**
   - **Environment Variables**（建议添加，见下方安全项）：
     | Key | Value | 说明 |
     |---|---|---|
     | `QCCMOCK_ADMIN_PASSWORD` | 你的强密码 | 覆盖默认 `123456`（管理后台登录密码） |
     | `QCCMOCK_ADMIN_USER` | 你的用户名 | 可选，默认 `admin` |
     | `QCCMOCK_SECRET_KEY` | 真实 secretKey | 可选，避免凭据写进仓库 |
5. 点 **Create Web Service**，等待构建（约 2~5 分钟）。

### 3. 验证
构建完成后访问：
- `https://<服务名>.onrender.com/` → 302 跳转 `/admin/ui`，浏览器弹出登录框（用上面设置的用户名/密码）
- `https://<服务名>.onrender.com/admin/health` → 返回 JSON（免登录，可直接用于探活）
- 命令行带凭据访问后台接口：
  `curl -u admin:<你的密码> https://<服务名>.onrender.com/admin/api/sources`
- 业务接口示例（若 auth 为 none）：
  `https://<服务名>.onrender.com/CustomerDueDiligence/KYC?searchKey=9150022574287927X3`

端口说明：Render 会注入 `PORT` 环境变量（默认 10000），Dockerfile 的启动命令已通过
`QCCMOCK_PORT=${PORT:-8087}` 自动跟随，**无需任何手工配置**。

## 三、⚠️ 发布前安全清单

公网服务任何人可访问，务必检查：

1. **管理后台**：后台与 `/admin/*` 接口**默认已开启 HTTP Basic 登录保护**（默认 `admin` / `123456`），公网部署**必须修改默认密码**——在 Render 面板设置环境变量：
   | Key | Value |
   |---|---|
   | `QCCMOCK_ADMIN_USER` | 你的用户名 |
   | `QCCMOCK_ADMIN_PASSWORD` | 你的强密码 |
   密码只存在 Render 环境变量里，不进仓库。若完全不需要 Web 后台，可改用 `QCCMOCK_ADMIN_ENABLED=false` 关闭全部 `/admin/*` 路由（更彻底）。
   注：`/admin/health` 默认豁免认证，便于探活/保活。
2. **认证**：`config/sources/qcc.json` 的 `auth.type` 若为 `none`，业务接口完全裸奔（联调方便但有滥用风险）。建议：
   - 恢复 `"type": "qcc"` 并更换默认 secretKey；或
   - 用环境变量 `QCCMOCK_SECRET_KEY` / `QCCMOCK_APP_KEY` 在 Render 面板注入真实凭据（配置文件保持占位值，**凭据不进仓库**）。
3. **仓库可见性**：用 **Public Git Repository** 方式部署的前提就是**仓库公开**（这正是 Render 无需凭据即可拉取的代价）——任何人都能看到仓库内容，包括 `responses/` 下全部报文。若报文含真实企业/个人信息，请改为「GitHub 私有仓库 + Git Provider」方式，或先脱敏再公开。Render 服务本身不公开代码。
4. **改动代码后的重新部署**：Public Git Repository 方式**没有自动部署**，push 完需回 Render 面板点 **Manual Deploy → Deploy latest commit**；只有 Git Provider 方式才能 push 即自动部署。
5. **HTTPS**：Render 自动提供 HTTPS，Basic 凭据以密文传输；请勿在纯 HTTP 环境使用 Basic 认证。

## 四、冷启动说明与应对

免费实例 15 分钟无请求会休眠，**下一个请求需等约 1 分钟**（浏览器会看到 Render 加载页）。
联调场景应对：

- **可接受**：联调前先打一次 `/admin/health` 预热，之后 15 分钟内都是热请求。
- **保活（可选）**：用免费监控服务（如 [UptimeRobot](https://uptimerobot.com)，5 分钟间隔）对
  `/admin/health` 发 HEAD 请求保持唤醒。注意：7×24 保活每月消耗约 720 实例小时，
  会占满 750 小时/月额度（单服务够用，但不能再部署第二个免费 Web Service）。
- **要彻底无冷启动**：升级 paid 实例（$7/月起），或改走 Cloudflare Tunnel 方案
  （保留内网 192.168.6.225 常驻机器，零信用卡、不休眠、配置不出内网）。

## 五、本地 Docker 验证（可选）

```bash
docker build -t qcc-mock-server .
docker run --rm -p 8087:8087 qcc-mock-server          # 本地默认端口
docker run --rm -p 10000:10000 -e PORT=10000 qcc-mock-server  # 模拟 Render 注入 PORT
```
