# Render 部署与运维手册（本项目唯一部署方式）

> 更新：2026-09-17 · 状态：**已上线运行**
> 早期尝试过的「Cloudflare Tunnel / localhost.run 内网穿透 + 鉴权网关」路线已**整体作废并清理**，
> 见文末「已废弃方案」。当前统一走 Render。

---

## 一、线上实例现状

| 项目 | 值 |
|---|---|
| **访问地址** | `https://qcc-mock-server.onrender.com` |
| serviceId | `srv-daljtr6k1f9s738gota0` |
| 控制台 | https://dashboard.render.com/web/srv-daljtr6k1f9s738gota0 |
| 代码源 | `https://github.com/mrlingwork/mockServer`（**公开仓库**）@ 分支 `master` |
| 运行时 | `docker`（自动识别根目录 `Dockerfile`） |
| 区域 / 套餐 | `singapore` / `free` |
| 健康检查路径 | `/admin/health` |
| 自动部署 | ❌ **关闭**（`autoDeploy = no`），改代码后需手动触发，见第四节 |
| 环境变量 | `QCCMOCK_ADMIN_USER` = `admin`、`QCCMOCK_ADMIN_PASSWORD` = 强口令 |

> 后台口令**不进仓库**，只存在 Render 环境变量与本机 `~/.qccmock_render_admin`（权限 600）。
> 它覆盖了仓库 `config/server.json` 里的默认弱口令 `123456`。

## 二、为什么是 Render（平台事实，2026-09 实测）

| 项目 | 说明 |
|---|---|
| 信用卡 | **不需要**（免费层实测未触发绑卡） |
| 费用 | 免费 Web Service，750 实例小时/月 |
| 配置 | 0.1 CPU / 512 MB（本 Mock 服务足够） |
| **休眠** | **15 分钟无请求休眠，下次请求冷启动约 50~60 秒** |
| 域名 | `https://<服务名>.onrender.com` **固定不变**，自动 HTTPS |
| 持久化 | 文件系统**临时**。运行时改动的报文/配置在重启或重新部署后丢失，**以仓库内文件为准** |

### 两条实测硬约束（很重要）

1. **Render 拉不到 Gitee。** 经 API 实测，`repo` 字段只接受 `github.com` / `gitlab.com` /
   `bitbucket.org` / `cursor.com` 四种地址，传 Gitee 返回
   `HTTP 400 passed in repository URL is invalid or unfetchable`。
   用格式合法但**不存在**的 GitHub 地址会被**同样**拒绝 → 说明 Render 是**真的去 clone**，
   不是纯域名白名单。**结论：Gitee 不能作为部署源，必须用 GitHub。**
   本仓库的 Gitee 地址 `https://gitee.com/linglei/mock-server.git` 现仅作国内备份保留。
2. **公开仓库无需任何 Git 授权即可部署。** 实测通过 API 用公开 GitHub 仓库建服务成功，
   不必连接 Git Provider，反之**私有仓库必须连接 Git Provider 授权**。

## 三、日常改代码后的发布流程

> 因服务是「公开仓库 URL」方式创建，**没有 push 自动部署**。

```bash
# 1) 改完代码，提交并推送到 GitHub
cd /Users/lingl/AIDir/企查查mock服务/qcc-mock-server
git add -A && git commit -m "feat: 新增 XX 接口报文"
git push github master        # 见下方「远端配置」说明

# 2) 触发 Render 重新部署（脚本在 ~/.qccmock_render/）
python3 ~/.qccmock_render/redeploy.py                 # 部署 master 最新提交
python3 ~/.qccmock_render/redeploy.py --clear-cache   # 构建异常时清缓存重来

# 3) 端到端验证（7 项断言）
python3 ~/.qccmock_render/render_test.py
```

**远端配置说明**：本地仓库 `origin` 当前指向 Gitee。要让 `git push github` 可用，需新增
GitHub 远端（首次 push 会用 GitHub 用户名 + Personal Access Token 认证）：

```bash
git remote add github https://github.com/mrlingwork/mockServer.git
git remote -v          # 确认 origin=gitee, github=GitHub（两个都保留，互为备份）
```

> 也可在面板 Settings → **Deploy Hook** 生成一个 URL，之后 `curl -X POST <hook>` 即可触发部署；
> 效果与 `redeploy.py` 相同，二者按需选用。

## 四、运维脚本（`~/.qccmock_render/`，权限 600）

| 脚本 | 用途 |
|---|---|
| `deploy_render.py` | **首次创建**服务（已执行过，勿重复运行，否则会多建一个服务） |
| `redeploy.py` | 触发一次部署并轮询到终态（失败返回码 2） |
| `watch_deploy.py` | 只轮询当前部署状态，不触发 |
| `render_test.py` | 线上端到端验证（8 项断言）：健康检查 / 鉴权正反例 / 业务接口 / 信封字段 / 分页切片。**口令失配时自愈** |

前置凭据（**均已在位，勿提交进任何仓库**）：

- `~/.render_key` — Render API Key（`rnd_` 开头 32 字符）。面板：Account Settings → API Keys
- `~/.qccmock_render_admin` — 管理后台口令
- `~/.qccmock_render_service.json` — 服务信息（含 serviceId，脚本依赖）

## 五、验证基线（2026-09-17 全绿）

| 检查项 | 预期 |
|---|---|
| `/admin/health` | 200 免鉴权。报文 `Result` 含 `port` / `pid` / `uptimeSeconds` / `startedAt`，其中 `Result.registry.apiCount` = 169 |
| `/admin/ui`、`/admin/api/apis`、`/admin/calls` 无凭据 | **401** |
| 错口令 | **401** |
| 正确凭据 | **200** |
| 业务接口 `/ECIV4/GetBasicDetailsByName?keyword=北京小桔科技` | 200，返回信封 `{Status, Message, OrderNumber, Result}` |
| 分页 `/ECIEmployee/GetList?searchKey=企查查&pageIndex=1&pageSize=2` | `Result` 切为 2 条，`Paging={"PageSize":2,"PageIndex":1,"TotalRecords":6}`（**`Paging` 在顶层**） |
| 未命中场景 | 走 `_default.json`，返回 `Status=201` |

> 一条命令跑完全部断言：`python3 ~/.qccmock_render/render_test.py`（2026-09-17 实测 **8/8 通过**）

健康检查实测 `"port": 10000` → 证明 Render 注入的 `PORT` 已被正确接管
（`Dockerfile` 的 `CMD` 用 `QCCMOCK_PORT=${PORT:-8087}` 映射，**不要**手动设 `QCCMOCK_PORT`，
会和平台注入的 `PORT` 打架）。

## 六、安全要点

1. **管理后台鉴权已真正生效**（Render 侧）。注意：内网 `192.168.6.225:8087` 那台实例
   跑的是服务器本地旧配置，`adminAuth.enabled=false` **未启用鉴权**，且该配置不参与热重载，
   需重启才生效 —— 它只在公司内网可达，不影响公网。
2. **仓库公开 = 报文公开**。`responses/` 下全部报文任何人可见。已确认仓库内
   **无** `certs/` 私钥、`logs/`、`.cache/`、`*.bak`（GitHub 递归核对 232 个文件，命中 0）。
   若后续放入真实企业/个人信息，需先脱敏，或改「私有仓库 + Git Provider」方式。
3. **业务接口鉴权**：`config/sources/qcc.json` 的 `auth.type = none`，业务接口不校验签名，
   联调方便但公网裸奔。如需收紧，用 `QCCMOCK_SECRET_KEY` / `QCCMOCK_APP_KEY` 注入真实凭据
   并把配置改成 `"type": "qcc"`。
4. `config/sources/sfyjy.json` 的 `test` / `12qw90op` **不可脱敏**：`HeaderSigner.verify()`
   会真校验该请求头，改了会破坏签名；且它是司法研究院官方文档的公开样例账号，本身不私密。

## 七、冷启动与保活

免费实例 15 分钟无请求休眠，下一个请求需等约 1 分钟。

- **联调前预热**：先打一次 `/admin/health`，之后 15 分钟内均为热请求。
- **保活（可选）**：用 [UptimeRobot](https://uptimerobot.com) 以 5 分钟间隔探 `/admin/health`。
  注意 7×24 保活约消耗 720 实例小时/月，占满 750 小时额度（单服务够用，不能再开第二个免费服务）。
- **要彻底无冷启动**：升级付费实例（$7/月起）。

## 八、本地 Docker 验证（可选）

```bash
docker build -t qcc-mock-server .
docker run --rm -p 8087:8087 qcc-mock-server                      # 本地默认端口
docker run --rm -p 10000:10000 -e PORT=10000 qcc-mock-server      # 模拟 Render 注入 PORT
```

本机当前**未安装 Docker**；无 Docker 时可直接用 Python 模拟 Render 运行时：

```bash
PORT=10000 QCCMOCK_PORT=10000 python3 run.py --check              # 配置预检
PORT=10000 sh -c 'QCCMOCK_PORT=${PORT:-8087} exec python3 run.py'  # 按 Dockerfile 的 CMD 启动
```

---

## 已废弃方案（历史留存，勿再使用）

2026-09-16 为「不注册 GitHub 也要拿到公网地址」尝试过的两条路，**均已放弃并清理**：

| 方案 | 废弃原因 |
|---|---|
| **Cloudflare 快速隧道**（cloudflared） | 公司 DNS（`10.251.1.1`，aTrust 推送）**不解析 `_v2-origintunneld._tcp.argotunnel.com` SRV 记录**，隧道无法建立 |
| **localhost.run SSH 隧道 + 自建鉴权网关** | ① **地址每次重连都漂移**（过夜实测：15 小时内分配 74 个地址、断线 30 次），上游配好的 base URL 平均十几分钟就失效；② 依赖本机常开 + aTrust 常连；③ 进程绑在会话上 |

随之清理的产物：`~/.qccmock_tunnel/`（`gate.py` 鉴权网关、`tunnel_daemon.py` 隧道守护、
`start_tunnel.sh` / `stop_tunnel.sh`、日志与地址记录）、`~/.qccmock_gate_pass`。
清理前已整目录打包至 `/tmp/qccmock_tunnel_backup_20260917_094229.tar.gz`，废纸篓内亦有副本。

> `~/.local/bin/cloudflared`（38 MB，通用工具）**保留未删**，如需彻底清理可自行移除。
