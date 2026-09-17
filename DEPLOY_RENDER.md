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
| `render_test.py` | 线上端到端验证（8 项断言）。**口令失配时自愈** |
| `batch_upload.py` | 批量同步本地报文到线上（HTTP 管理 API，支持 `--dry-run`）。**注意文件系统临时** |
| `push_deploy.sh` | 一键「push → 触发部署 → 自动验证」，等效自动部署 |
| `check_service.py` | 只读打印服务当前配置（repo / branch / autoDeploy / plan 等） |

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

## 九、常见问题（FAQ）

### Q1 免费版支持自动部署吗？

**免费层本身支持，但本项目这种「公开仓库 URL」方式的服务不支持。**

官方原文：*Auto-deploys require a connected Git provider. Services that use a prebuilt Docker image or
a public Git repository URL must be deployed manually.*

免费层的限制清单里**没有**把 auto-deploy 列为不支持项，所以它不是付费才能用的功能；
但 Render 要收到「代码变了」的通知，必须握着 Git Provider 的 webhook 通道，而公开仓库 URL 方式没有这个通道。

三条可选路径：

| 路径 | 需要什么 | 代价 |
|---|---|---|
| **① 本地 push 后调 API 触发**（已封装 `push_deploy.sh`） | 无 | 无，最省事 |
| ② Deploy Hook + GitHub 仓库 Webhook | 面板生成 hook URL + 仓库 admin 权限 | 需两步配置 |
| ③ 重建服务为 Git Provider 方式 | 在 Dashboard 做 GitHub OAuth 授权 | 会换 serviceId |

注意两点：**Git Provider 授权 API 做不了**（Render API 没有任何 provider 相关端点），
**deploy hook 也只能在 Dashboard 生成**（API 的 `/v1/webhooks` 是「Render 事件出站通知」，不是 deploy hook）。

### Q2 免费版能登录命令行管理报文吗？有批量方式吗？

**不能进 Shell，但能批量——走服务自带的 HTTP 管理 API。**

免费层官方明确不支持 *"Shell access via SSH or the Render Dashboard"*，也不支持一次性任务与持久磁盘。

批量正道是 HTTP 管理 API（`src/qccmock/server.py` 的 `_handle_admin`）：

```
GET    /admin/api/files?source=&api=          列目录
GET    /admin/api/file?source=&api=&name=     读单个
POST   /admin/api/file?source=&api=&name=     写单个（body = 文件内容）
DELETE /admin/api/file?source=&api=&name=     删单个
POST   /admin/api/file/rename                 改名
POST   /admin/api/file/clone                  复制（模板 → 新场景）
GET    /admin/api/stat?source=&api=&name=     报文属性（大小/时间/结构/分页）
GET    /admin/api/download?scope=file|api|source|all   下载；后三档打包 zip
POST   /admin/api/batch/plan                  批量导入预演（落盘前先看动作）
POST   /admin/api/batch/apply                 批量导入执行（自动备份）
POST   /admin/api/batch/rollback              回滚指定一次导入
GET    /admin/api/batch/backups               备份列表（保留最近 10 次）
GET|POST|PUT /admin/api/config                读/写配置
POST   /admin/reload                          触发热重载
```

> 2026-09-17 新增的 6 个端点（`stat` / `download` / `batch/*`）在管理后台均有界面入口：
> 顶栏「⬇ 打包下载 ▾」（三档粒度）、「⬆ 批量导入」、文件工具栏「ℹ️ 属性」。
> 注意 `save_file` 强制 `json.loads` 校验，**经 API 只能传 `.json`**，`.yaml` 报文必须走 git。

封装好的脚本：**`python3 ~/.qccmock_render/batch_upload.py <source> <apiCode> <本地目录>`**

- 会先拉远端清单做**增量比对**（JSON 规范化后比较，不是比字节）
- `--dry-run` 只列差异不写入；`--delete-missing` 删除远端多余文件；`--only 子串` 只处理匹配项
- 实测：对 `responses/qcc/2003` 目录 dry-run，精准识别出 38 个「本地有、线上无」的报文

两个必须知道的限制：

1. **只能传 `.json`** —— `save_file` 强制 `json.loads` 校验，`.yaml`/`.yml` 报文必须走 git。
2. ⚠️ **文件系统是临时的**（ephemeral）：服务休眠、重启或重新部署后，经 API 上传的报文**全部丢失**。
   所以它只适合**联调期间的临时改动**；长期生效必须走「本地改文件 → push → 重新部署」。

### Q3 业务鉴权的环境变量怎么生效？

相关变量 5 个：`QCCMOCK_APP_KEY`、`QCCMOCK_SECRET_KEY`、`QCCMOCK_AUTH_ENABLED`、
`QCCMOCK_VERIFY_TIMESPAN`、`QCCMOCK_TIMESPAN_TOLERANCE`。

**优先级：环境变量 > `config/sources/<code>.json` 的 `auth` 段 > 内置默认。**
`QCCMOCK_APP_KEY/SECRET_KEY` 合并后作为 `credentials[0]`，配置文件里原有凭据顺位后移（保留作备用账号）。

四个关键结论（读码 + 实测）：

| 结论 | 证据 |
|---|---|
| ⚠️ **只对 `auth.type="qcc"` 的数据源生效** | `rules.py` 的覆盖循环开头即 `if src.signer.auth_type != "qcc": continue`。本仓库 qcc 源当前是 **`type=none`**，所以设了 APP_KEY/SECRET_KEY **也完全不生效**——这是头号坑 |
| ⚠️ **`QCCMOCK_AUTH_ENABLED=false` 是无效开关** | `engine.py` 无条件调 `signer.verify()`，请求链路**从不读 `auth_conf["enabled"]`**。实测传 `enabled=False` 后，无签名请求仍被判 `keyInvalid` |
| 生效时机 | 启动读一次；**每次热重载都会重新套用** → 改环境变量必须**重启进程**（Render 上即重新部署） |
| 与后台口令的区别 | `server.adminAuth`（`QCCMOCK_ADMIN_*`）是另一套机制，**不参与热重载** |

要真正关掉业务签名，只有两条路：把源配置改成 `auth.type = none`，或启动时加 CLI `--no-auth`。

### Q4 GitHub 提交时用户名密码报错怎么办？

**不是你输错了，是 GitHub 的规则变了。**

GitHub 自 **2021-08-13** 起**彻底禁用账号密码做 Git 操作认证**，push/pull/clone 必须用 PAT 或 SSH 密钥。

| 该填什么 | 值 |
|---|---|
| **用户名** | GitHub **登录名** `mrlingwork` |
| **密码** | Personal Access Token（`ghp_...`，classic 勾 `repo`），**不是登录密码** |

⚠️ **最容易踩的坑**：本机 `git config --global user.name` 是 **`lei.ling`**，那是**提交署名**，不是登录名；
邮箱 `lei.ling@tongdun.net` 也不能当用户名。填这两个必然失败。

生成 PAT：`https://github.com/settings/tokens` → `Generate new token (classic)` → 勾 `repo`。
让 git 记住凭据：`git config --global credential.helper osxkeychain`。
更省心的替代是 SSH：`git remote set-url github git@github.com:mrlingwork/mockServer.git`（先在 GitHub 加公钥）。

排查提示：`git ls-remote github` 对公开仓库**匿名可读**——**能读不代表能推**，判断权限用 `git push --dry-run`。

---

## 十、已废弃方案（历史留存，勿再使用）

2026-09-16 为「不注册 GitHub 也要拿到公网地址」尝试过的两条路，**均已放弃并清理**：

| 方案 | 废弃原因 |
|---|---|
| **Cloudflare 快速隧道**（cloudflared） | 公司 DNS（`10.251.1.1`，aTrust 推送）**不解析 `_v2-origintunneld._tcp.argotunnel.com` SRV 记录**，隧道无法建立 |
| **localhost.run SSH 隧道 + 自建鉴权网关** | ① **地址每次重连都漂移**（过夜实测：15 小时内分配 74 个地址、断线 30 次），上游配好的 base URL 平均十几分钟就失效；② 依赖本机常开 + aTrust 常连；③ 进程绑在会话上 |

随之清理的产物：`~/.qccmock_tunnel/`（`gate.py` 鉴权网关、`tunnel_daemon.py` 隧道守护、
`start_tunnel.sh` / `stop_tunnel.sh`、日志与地址记录）、`~/.qccmock_gate_pass`。
清理前已整目录打包至 `/tmp/qccmock_tunnel_backup_20260917_094229.tar.gz`，废纸篓内亦有副本。

> `~/.local/bin/cloudflared`（38 MB，通用工具）**保留未删**，如需彻底清理可自行移除。
