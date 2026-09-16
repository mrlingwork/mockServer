# 企查查开放平台 Mock 接口服务（QCC Mock Server）

模拟[企查查开放平台](https://openapi.qcc.com/dataApi)的 HTTPS 接口服务，用于**上游系统联调测试**。
接口规范、入参字段、分页参数、签名认证机制均与真实接口保持一致；返回报文结构与官网示例字段对齐，
未命中定制报文时返回默认示例报文。

> 接口注册表覆盖**全量 169 个接口（含企查查开放平台 167 个 + 司法研究院 2 个）**，分布在 **2 个可插拔数据源**中；覆盖 `tools/selftest.py`（38 项回归）与 `tools/smoke_all.py`（169 全量冒烟）两类自动化自测，全部通过。
>
> 每个接口的 `_default.json` 已按对应数据源官方示例报文字段维护（分页接口 `Result` 为**直接数组**，与官网原样一致），可直接作为联调基准。
>
> **多数据源可插拔**：新增数据源 = 在 `config/sources/` 下丢一个 `<code>.json`（自带 `basePath` / `auth` / `envelope` / `responsesDir`）+ 在 `responses/<code>/` 下放报文，**零代码改动**即可接入司法研究院、大智慧等任意数据源。

---

## 一、特性

- **零第三方依赖**：仅用 Python 3 标准库实现，兼容 Python 3.6+，可在 macOS / Windows / CentOS / 麒麟（含 ARM）一键启动。
- **多数据源可插拔**：每个数据源是一套独立的 `basePath`（路由前缀）/ `auth`（可插拔鉴权：企查查 MD5 签名、静态请求头、无签名）/ `envelope`（标准信封或原始 JSON 直出）/ `responsesDir`（报文目录）。新增数据源仅需在 `config/sources/` 加一个 JSON + 在 `responses/<code>/` 放报文，无需改代码。
- **接口规范对齐**：请求路径、HTTP 方法、入参字段名与类型、`pageIndex/pageSize` 分页与真实接口一致。
- **签名认证对齐**：企查查源 `Token = MD5(key + Timespan + SecretKey)`（32 位大写），校验失败返回对应错误码报文；其他源可按 `auth.type` 选择静态请求头（`header`）或无签名（`none`）。
- **报文即文件（极简 Mock 定义）**：每个响应报文就是一个文件，**文件名即匹配关键词**，无需任何 match/priority 规则配置；命中返回该文件，未命中返回默认文件；支持热加载。
- **Web 管理后台**：浏览器访问 `http://<host>:<port>/admin/ui`；或直接输入 `http://<host>:<port>/`（默认 HTTP 端口 8087），服务会自动 302 跳转到管理后台。可视化按数据源切换、增删改查/预览所有 Mock 报文，含调用记录筛选面板，部署到服务器后无需登录服务器即可维护。后台默认开启**登录保护**（HTTP Basic，默认 `admin` / `123456`，见 `server.adminAuth`），公网部署请改掉默认密码。
- **HTTPS 支持**：自带自签名证书，允许自定义替换（默认配置为 HTTP 调试模式，便于本机联调）；端口、证书路径、凭据可通过配置文件或环境变量设置。
- **结构化请求日志 + 调用记录**：每次请求输出入参、签名校验结果、命中报文、响应报文、耗时；同时内存留存最近 500 条调用记录，支持按 `source` / 业务状态 `status` / 关键字 `q` 过滤（`GET /admin/calls`）。
- **管理接口**：健康检查、手动重载、接口与场景概览、多数据源列表、联调签名/请求头生成、调用记录查询、文件管理 REST API。

---

## 二、目录说明

```
qcc-mock-server/
├── run.py                  # 启动入口（自动定位 src 与配置目录）
├── start.sh                # Linux/macOS 启动脚本（支持 -d 后台 / --http / --check / --gen-cert）
├── stop.sh                 # 停止脚本（读取 pid 文件）
├── status.sh               # 状态脚本
├── start.bat               # Windows 启动脚本
├── src/qccmock/            # 服务源码（零依赖）
│   ├── app.py              # 应用装配与启动横幅、自签名证书生成
│   ├── server.py           # HTTPS 服务器与请求处理器、管理接口
│   ├── admin_ui.py         # Web 管理后台页面与文件管理 REST API
│   ├── engine.py           # Mock 引擎：路由/签名/参数/报文匹配/报文编排
│   ├── auth.py             # 签名认证（Token 生成与校验）
│   ├── rules.py            # 精简接口注册表（仅路径/匹配参数/分页）+ 热加载线程
│   ├── responses.py        # 文件化响应存储（按目录扫描报文文件、匹配、分页）
│   ├── response.py         # 统一报文构造与分页切片
│   ├── confloader.py       # 配置加载（默认值/文件/环境变量三层合并）
│   ├── logger.py           # 结构化请求日志
│   └── yamlmini.py         # 零依赖 YAML 子集解析器（PyYAML 不可用时回退）
├── config/
│   ├── server.json         # 主配置：端口/证书/错误码表/多数据源目录
│   └── sources/            # ★ 多数据源注册表（每个 <code>.json 一个数据源）
│       ├── qcc.json        #   企查查开放平台（167 接口，MD5 签名，标准信封）
│       └── sfyjy.json      #   司法研究院（2 接口，静态头鉴权，raw 信封）
├── responses/              # ★ 响应报文（每个数据源一个子目录，文件名即匹配关键词）
│   ├── qcc/                #   企查查源报文
│   │   ├── 410/            #     企查查.json / 北京小桔科技有限公司.json / 不存在.json / _default.json ...
│   │   ├── 886/            #     字节.json / 企查查.json / _default.json ...
│   │   ├── 731/            #     北京小桔科技有限公司.json / 企查查.json / _default.json ...
│   │   ├── 732/            #     企查查.json / 公示测试.json / _default.json ...
│   │   ├── 735/            #     企查查.json / _default.json ...
│   │   ├── 642/            #     企查查.json / _default.json ...
│   │   └── 880/            #     企查查.json / 小桔.json / 无集团.json / _default.json ...
│   └── sfyjy/              #   司法研究院源报文（raw 信封，原样 JSON 直出）
│       ├── ORG/            #     测试公司A.json / _default.json
│       └── PEOPLE/         #     测试自然人A.json / _default.json
├── certs/                  # 自签名证书（server.crt / server.key）
├── tools/
│   ├── selftest.py         # 联调自测脚本
│   ├── migrate_mock_to_responses.py  # 旧规则配置 -> 文件化报文 迁移脚本（一次性）
│   ├── gen_cert.sh         # 带 SAN 扩展的证书生成（Linux/macOS）
│   └── gen_cert.bat        # 证书生成（Windows）
├── logs/                   # 按天滚动的请求日志（qcc-mock.log）
└── docs/                   # 本文档
```

---

## 三、接口清单

> 注册表共覆盖 **169 个接口（2 个数据源）**：企查查开放平台 167 个 + 司法研究院 2 个。下方为常用接口示例，完整清单见 `config/sources/*.json` 与 `GET /admin/api/apis`（可按 `?source=<code>` 过滤）。
> 其中 **115 个为分页接口**；分页接口的 `Result` 在官网为**直接数组**（或个别嵌套在 `Result.Data.CompanyList`），引擎按 `pageIndex/pageSize` 切片并补 `Paging`。

| ApiCode | 名称 | 路径 | 方法 | 分页 | 匹配参数 | 说明 |
|--------:|------|------|------|------|---------|------|
| 410 | 企业工商信息 | `/ECIV4/GetBasicDetailsByName` | GET/POST | 否 | `keyword` | 按名称/信用代码查照面信息 |
| 886 | 企业模糊搜索 | `/FuzzySearch/GetList` | GET/POST | 是（固定 5 条/页，仅 `pageIndex`） | `keyWord` | 模糊搜索，`Result` 直接为数组 |
| 731 | 股东信息（工商登记） | `/ECIPartner/GetList` | GET/POST | 是（`pageIndex`+`pageSize`，最大 20） | `searchKey` | `Result` 为直接数组（股东列表） |
| 732 | 主要人员 | `/ECIEmployee/GetList` | GET/POST | 是 | `searchKey` | `Result` 为直接数组（人员列表） |
| 733 | 分支机构 | `/ECIBranch/GetList` | GET/POST | 是 | `searchKey` | `Result` 为直接数组（分支列表） |
| 735 | 企业工商详情 | `/ECIInfoVerify/GetInfo` | GET/POST | 否 | `searchKey` | 照面信息+股东+人员+分支+变更等 |
| 642 | 股权穿透四层 | `/EquityThrough/GetEquityThrough` | GET/POST | 否 | `keyWord` | `Result.Children` 递归结构 |
| 880 | 所属集团 | `/BelongGroup/GetInfo` | GET/POST | 否 | `searchKey` | `Result.{VerifyResult, Data}` |
| 942 | 疑似关系（工商） | `/Relation/GetList` | GET/POST | 是 | `searchKey` | `Result.Data.CompanyList` 嵌套数组 |
| 943 | 疑似关系（对外投资） | `/InvestRelation/GetList` | GET/POST | 是 | `searchKey` | `Result.Data.CompanyList` 嵌套数组 |

> 匹配参数即「请求里用哪个字段的值去比文件名」。例如 410 用 `keyword`，查 `?keyword=企查查科技` 时，服务会在 `responses/qcc/410/` 下按**双向包含**匹配（入参与文件名互为子串即命中，详见 [5.4 匹配要点](#54-响应报文文件-responsessourceapicode场景名json-核心)）。

统一响应报文（与官网一致）：

```json
{
  "Status": "200",
  "Message": "查询成功",
  "OrderNumber": "ECIV42026080616112701498219",
  "Result": { },
  "Paging": { "PageSize": 10, "PageIndex": 1, "TotalRecords": 4 }
}
```

---

## 四、加密验签机制（可插拔鉴权）

每个数据源在 `config/sources/<code>.json` 的 `auth.type` 选择一种鉴权策略。引擎在「报文匹配」之前，先调用对应 `Signer.verify()` 完成鉴权；**鉴权失败直接按错误码返回，不会走到报文匹配**。当前内置三种策略，无需改代码即可切换。

### 4.1 三种鉴权策略一览

| `auth.type` | 策略类 | 校验方式 | 适用场景 | 失败返回 |
|-------------|--------|---------|---------|---------|
| `qcc` | `QccSigner` | 动态签名 `Token=MD5(key+Timespan+SecretKey)` 大写，与请求头比对 | 企查查开放平台等动态签名源 | 101 / 107 / 115 |
| `header` | `HeaderSigner` | 静态鉴权头（JSON）内的 `uid/pwd` 命中凭据列表 | 司法研究院等固定鉴权头源 | 401 + raw 报文 |
| `none` | `NoneSigner` | 不校验，任何请求放行 | 无需鉴权（内网联调/调试） | 永不失败 |

> `auth.type` 缺失、为空或未知时，一律按 `none` 处理（日志会告警 `未知 auth.type=...`）。

### 4.2 qcc 动态签名（企查查式）

**算法（与企查查开放平台完全一致）：**

```
Token    = MD5( key + Timespan + SecretKey ).toUpperCase()   // 32 位大写十六进制串
Timespan = 精确到秒的 Unix 时间戳（10 位数字，如 1786073152）
key      = 应用 AppKey（放在 Query 参数里，字段名由 auth.keyParam 指定，默认 key）
```

`Token` 与 `Timespan` 默认从**请求头**读取（`Token` / `Timespan`）；若把 `auth.tokenLocation` 设为 `"query"`，则改从 Query 参数读取。

**校验步骤（按顺序，任一步失败即返回对应错误码）：**

1. 取 `key`（Query 参数）。**缺失** → `keyInvalid (101)`；**不在凭据列表** → `keyInvalid (101)`。
2. 取 `Token` / `Timespan`（按 `tokenLocation`）。**任一缺失** → `signInvalid (107)`。
3. `Timespan` **非纯数字** → `signInvalid (107)`；**长度 ≥13 位（误传毫秒级）** → `timespanExpired (115)`。
4. 若 `verifyTimespan=true` 且 `timespanToleranceSeconds>0`：计算 `|服务器now − ts|`，**超过容差** → `timespanExpired (115)`（容差对称，允许过去/未来 N 秒）。
5. 计算期望 `Token = make_token(key, Timespan, secret)`，与请求 `Token` 比较（**忽略大小写**）。**不匹配** → `signInvalid (107)`。
6. 全部通过 → 放行，并记录 `appKey` 进调用日志。

**把有效期调长（常见需求）：** 默认 `timespanToleranceSeconds = 18000`（5 小时）。想更长只需改 `config/sources/qcc.json` 的该字段（如 `86400` = 24 小时），或用环境变量 `QCCMOCK_TIMESPAN_TOLERANCE` 覆盖；改后 `GET /admin/reload` 即热生效，无需重启。

**自己生成 Token（联调用）：**

```python
import hashlib, time
app_key, secret = "3f1a9c7e5b2d4a8f9e0c1b6d7a3e5f20", "8D5C4B3A2E1F09876543210FEDCBA987"
ts = str(int(time.time()))
token = hashlib.md5((app_key + ts + secret).encode("utf-8")).hexdigest().upper()
print(ts, token)
```

或直接调用本服务：`GET /admin/token?source=qcc&key=<APPKEY>` 返回现成 `Timespan` 与 `Token`；Web 后台「🔑 Token」按钮也支持一键复制全部账号。

### 4.3 header 静态头鉴权（司法研究院式）

请求头 `auth.headerName`（如 `shesu-auth`）的值为一段 JSON，取其 `uidKey`（默认 `uid`）/ `pwdKey`（默认 `pwd`）与 `auth.credentials` 列表中的某条 `uid/pwd` **完全相等**即放行；否则：

- 缺头 → `authHeaderMissing` → 返回 401
- 头值非合法 JSON → `authHeaderInvalid` → 返回 401
- 凭据不匹配 → `authFailed` → 返回 401

返回体为 raw 信封：`{"success": false, "code": "<错误码>", "message": "<说明>"}`。

### 4.4 none 无签名

`auth.type: "none"` 时 `verify()` 直接返回通过，相关凭据/header 字段**留空即可**。此模式不校验任何身份，仅用于内网联调或调试，**请勿暴露在公网**。

### 4.5 调试技巧

- 临时关闭全部签名校验：启动加 `--no-auth` 参数（或环境变量 `QCCMOCK_AUTH_ENABLED=false`，会覆盖到 qcc 数据源）；更推荐对目标数据源直接设 `auth.type:"none"`。
- 频繁 115（时间戳过期）：调大 `timespanToleranceSeconds`，或确认上游传的是**秒级**时间戳（10 位）。
- 错误码中文文案集中在 `config/server.json` 的 `errorCode` 段，可按联调需要改提示语。

### 4.6 校验顺序与错误码汇总

| 校验项 | 失败错误码 | 含义 |
|--------|-----------|------|
| `key` 缺失 / 未登记 | 101 | KEY 无效或未生效 |
| `Token` 缺失 / 不匹配 | 107 | 签名校验失败 |
| `Timespan` 缺失 / 非数字 | 107 | 时间戳异常 |
| `Timespan` 毫秒级（≥13 位） | 115 | 时间戳格式错误 |
| `Timespan` 偏差超容差（默认 18000s / 5h） | 115 | 时间戳过期 |
| 必填入参缺失 | 202 | 参数缺失 |
| 入参类型/取值非法 | 125 / 208 / 213 等 | 参数异常 |
| 接口路径不存在 | 113 | 接口未注册 |
| HTTP 方法不支持（GET/POST 之外） | 118 | 请求方式错误 |
| 查询无结果 | 201 | 有效请求但无数据 |
| header 源缺头 / 头非法 / 凭据不符 | 401 | 鉴权失败（raw 信封） |

> 错误码映射（status/message）集中维护在 `config/server.json` 的 `errorCode` 段，可整体替换。

---

## 五、配置说明

### 5.1 主配置 `config/server.json`（逐项说明）

主配置只管**服务级**开关（端口 / 证书 / 错误码表 / 数据源目录 / 日志）。各数据源的**凭据、鉴权策略、接口清单**全部下沉到 `config/sources/<code>.json`（详见 5.3），主配置不再保留任何顶层 `auth` 段——企查查源的签名/容差直接写在 `config/sources/qcc.json` 的 `auth` 里。

```json
{
  "server": {
    "host": "0.0.0.0",
    "port": 8087,
    "https": false,
    "certFile": "certs/server.crt",
    "keyFile": "certs/server.key",
    "contextPath": "",
    "responseDelayMs": 0,
    "adminEnabled": true,
    "adminPrefix": "/admin",
    "rootRedirect": true,
    "adminAuth": {
      "enabled": true,
      "username": "admin",
      "password": "123456",
      "realm": "QCC Mock Admin",
      "exemptHealth": true
    }
  },
  "mock":   { "sourcesDir": "config/sources", "hotReload": true, "hotReloadIntervalSeconds": 5 },
  "log":    { "level": "INFO", "console": true, "file": true, "dir": "logs",
              "maxBodyChars": 2000, "logRequestHeaders": true },
  "errorCode": { "signInvalid": {...}, "keyInvalid": {...}, "timespanExpired": {...}, ... }
}
```

> 管理后台与所有管理接口统一挂在 `adminPrefix`（默认 `/admin`）下，**旧版 `/__mock` 前缀已彻底移除**，不再提供兼容路由。

#### `server` 段（服务与网络）

| 字段 | 类型 | 默认 | 说明 |
|------|------|------|------|
| `host` | string | `0.0.0.0` | 监听地址。`0.0.0.0` 监听所有网卡（局域网可访问）；调试可设 `127.0.0.1` 仅本机 |
| `port` | int | `8087` | HTTP/HTTPS 监听端口 |
| `https` | bool | `false` | `true` 启用 HTTPS（需 `certFile`/`keyFile`）；`false` 仅 HTTP（本机联调推荐） |
| `certFile` | string | `certs/server.crt` | 证书文件路径（`https=true` 时必填，相对路径基于项目根） |
| `keyFile` | string | `certs/server.key` | 私钥文件路径（`https=true` 时必填） |
| `contextPath` | string | `""` | 全局路径前缀，如设 `/api` 则所有路由与后台均挂在其下 |
| `responseDelayMs` | int | `0` | 模拟网络延迟（毫秒），联调压测/超时场景可用 |
| `adminEnabled` | bool | `true` | 是否启用管理后台与 `/admin/*` 管理接口 |
| `adminPrefix` | string | `/admin` | 管理接口前缀（管理后台、健康检查、调用记录等均挂在此路径下） |
| `rootRedirect` | bool | `true` | 访问根路径 `/`（浏览器只输入 IP:端口）时，是否 302 自动跳转到 `adminPrefix + /ui`。设为 `false` 时根路径按普通 404 处理 |

#### `server.adminAuth` 段（管理后台登录保护）

管理后台与全部 `/admin/*` 接口默认开启 **HTTP Basic 认证**，浏览器访问 `/admin/ui` 会弹出原生登录框，curl 用 `-u 用户名:密码` 传凭据。

| 字段 | 类型 | 默认 | 说明 |
|------|------|------|------|
| `enabled` | bool | `true` | 是否开启登录保护。`false` = 管理后台免密访问（**公网部署切勿关闭**） |
| `username` | string | `admin` | 登录用户名（留空等价于不启用保护） |
| `password` | string | `123456` | 登录密码。**公网部署务必修改**，或改用环境变量注入 |
| `realm` | string | `QCC Mock Admin` | 浏览器登录框显示的域提示（HTTP 头只支持 ASCII，中文会自动降级为 ASCII） |
| `exemptHealth` | bool | `true` | `/admin/health` 是否豁免认证，便于容器平台探活与保活工具；该接口仅返回端口/运行时长/接口数等无敏感信息 |

```bash
# 浏览器：直接访问（会弹登录框）
http://<host>:8087/admin/ui           # 用户名 admin / 密码 123456（默认）

# curl：用 -u 传凭据
curl -u admin:123456 "http://<host>:8087/admin/api/sources"
curl -u admin:123456 "http://<host>:8087/admin/rules"

# 健康检查默认免登录（探活/保活可直接打）
curl "http://<host>:8087/admin/health"
```

> 说明：登录保护只作用于 `adminPrefix` 下的管理路由；**业务 Mock 接口的鉴权仍由各数据源的 `auth.type` 控制**（如 qcc 源的签名校验），两者互不影响。
> 需要整体关闭管理后台时仍可设 `adminEnabled=false`（此时 `/admin/*` 全部 404，根路径也不再跳转）。

#### `auth` 段说明（已下沉到各数据源）

主配置**不再保留顶层 `auth` 段**。企查查源的签名算法、Token 头名、时间戳容差、凭据列表等配置，全部写在 `config/sources/qcc.json` 的 `auth` 对象里（见 5.3 与各数据源的 `auth.type`）。其它数据源（如司法研究院）采用各自的 `auth.type`（静态头 / 无签名），互不干扰。如需全局关闭签名校验，用启动参数 `--no-auth`（或环境变量 `QCCMOCK_AUTH_ENABLED=false` 配到 qcc 源）。

#### `mock` 段（多数据源与热加载）

| 字段 | 类型 | 默认 | 说明 |
|------|------|------|------|
| `sourcesDir` | string | `config/sources` | 数据源目录，服务启动扫描其下每个 `<code>.json` 构建一个数据源 |
| `hotReload` | bool | `true` | 开启后，修改报文文件/数据源配置约 `hotReloadIntervalSeconds` 秒后自动生效 |
| `hotReloadIntervalSeconds` | int | `2` | 热加载轮询间隔（秒） |

#### `log` 段（请求日志）

| 字段 | 类型 | 默认 | 说明 |
|------|------|------|------|
| `level` | string | `INFO` | 日志级别（`DEBUG`/`INFO`/`WARNING`/`ERROR`） |
| `console` | bool | `true` | 是否输出到控制台 |
| `file` | bool | `true` | 是否写文件（`logs/qcc-mock.log`，按天滚动） |
| `dir` | string | `logs` | 日志目录 |
| `maxBodyChars` | int | `2000` | 单条日志中响应报文截断长度，避免日志过大 |
| `logRequestHeaders` | bool | `true` | 是否在日志中记录请求头（含鉴权信息，注意脱敏） |

#### `errorCode` 段（错误码映射）

对象，键为内部错误码名、值为 `{ "status": "<对外状态码>", "message": "<中文提示>" }`。出厂含：`signInvalid(107)`、`keyInvalid(101)`、`timespanExpired(115)`、`paramMissing(202)`、`paramInvalid(125)`、`paramTooShort(213)`、`notFound(201)`、`apiNotFound(113)`、`methodNotAllowed(118)`、`serverError(199)`。可按联调需要整体替换文案。

### 5.2 环境变量覆盖

所有配置项支持 `QCCMOCK_` 前缀的环境变量，**优先级高于配置文件**（容器中常用）。完整映射如下：

| 环境变量 | 对应配置项 | 类型 | 说明 |
|----------|-----------|------|------|
| `QCCMOCK_CONFIG` | 配置文件路径 | string | 指定主配置文件位置（默认 `config/server.json`） |
| `QCCMOCK_HOST` | `server.host` | str | 监听地址 |
| `QCCMOCK_PORT` | `server.port` | int | 端口 |
| `QCCMOCK_HTTPS` | `server.https` | bool | 是否 HTTPS |
| `QCCMOCK_CERT_FILE` | `server.certFile` | str | 证书文件 |
| `QCCMOCK_KEY_FILE` | `server.keyFile` | str | 私钥文件 |
| `QCCMOCK_CONTEXT_PATH` | `server.contextPath` | str | 上下文路径前缀 |
| `QCCMOCK_RESPONSE_DELAY_MS` | `server.responseDelayMs` | int | 模拟延迟（ms） |
| `QCCMOCK_ADMIN_ENABLED` | `server.adminEnabled` | bool | 是否启用管理后台 |
| `QCCMOCK_ROOT_REDIRECT` | `server.rootRedirect` | bool | 访问根路径是否自动跳转到 `/admin/ui` |
| `QCCMOCK_ADMIN_AUTH` | `server.adminAuth.enabled` | bool | 是否开启管理后台登录保护（默认开启） |
| `QCCMOCK_ADMIN_USER` | `server.adminAuth.username` | string | 管理后台登录用户名（默认 `admin`） |
| `QCCMOCK_ADMIN_PASSWORD` | `server.adminAuth.password` | string | 管理后台登录密码（默认 `123456`；公网部署务必用环境变量注入真实密码） |
| `QCCMOCK_AUTH_ENABLED` | `auth.enabled` | bool | 关闭/开启 qcc 签名校验 |
| `QCCMOCK_VERIFY_TIMESPAN` | `auth.verifyTimespan` | bool | 是否校验时间戳 |
| `QCCMOCK_TIMESPAN_TOLERANCE` | `auth.timespanToleranceSeconds` | int | token 有效期（秒），**常用**：设 `86400` = 24h |
| `QCCMOCK_RESPONSES_DIR` | `mock.responsesDir` | str | 报文根目录（多源模式下一般无需改） |
| `QCCMOCK_HOT_RELOAD` | `mock.hotReload` | bool | 热加载开关 |
| `QCCMOCK_LOG_LEVEL` | `log.level` | str | 日志级别 |
| `QCCMOCK_LOG_DIR` | `log.dir` | str | 日志目录 |
| `QCCMOCK_LOG_FILE` | `log.file` | bool | 是否写日志文件 |
| `QCCMOCK_LOG_CONSOLE` | `log.console` | bool | 是否输出控制台 |
| `QCCMOCK_APP_KEY` / `QCCMOCK_SECRET_KEY` | qcc 源首套凭据 | str | **直接覆盖 qcc 源第一套 `appKey/secretKey`**（其余凭据保留） |

示例：

```bash
export QCCMOCK_PORT=9443
export QCCMOCK_HOST=127.0.0.1
export QCCMOCK_HTTPS=false
export QCCMOCK_APP_KEY=your_app_key
export QCCMOCK_SECRET_KEY=your_secret_key
export QCCMOCK_TIMESPAN_TOLERANCE=86400   # token 有效期设为 24 小时
export QCCMOCK_AUTH_ENABLED=false         # 关闭签名校验（调试用）
python3 run.py
```

### 5.3 多数据源与接口注册表 `config/sources/*.json`

每个数据源是一个文件，文件名即 `code`（如 `qcc.json` / `sfyjy.json`），服务启动时会扫描 `config/sources/` 下全部 JSON 自动加载。一个数据源自带四要素：

- `basePath`：路由前缀（企查查设为 `""` 以**保留官方无前缀路径**，零迁移成本）
- `auth`：`{ "type": "qcc" | "header" | "none", ...credentials }` —— 可插拔鉴权
- `envelope`：`"qcc"`（标准 `{Status,Message,OrderNumber,Result,Paging}` 信封，由引擎组装）/ `"raw"`（原始 JSON 模型原样直出，如司法研究院）
- `responsesDir`：该数据源的报文目录（如 `responses/qcc`）

**数据源级字段**决定全局行为，**接口级字段**仅描述「文件名猜不出来」的三件事：

- `path`：接口路径（会与 `basePath` 自动拼接）
- `match`：用请求里的哪个参数比文件名（`keyword` / `searchKey` / `keyWord` 等）
- `matchJsonPath`：当 `match` 指向一个 JSON 字符串参数时，用点路径取内部字段（如司法研究院 `query.name`）
- `paging`：是否分页、最大条数；数组定位支持 `listKey` 点路径（如 `Data.CompanyList`），**多数分页接口 `Result` 为直接数组，无需 `listKey`**

```json
{
  "code": "qcc",
  "name": "企查查开放平台",
  "basePath": "",
  "responsesDir": "responses/qcc",
  "auth": {
    "type": "qcc",
    "keyParam": "key", "timespanHeader": "Timespan", "tokenHeader": "Token",
    "verifyTimespan": true, "timespanToleranceSeconds": 18000,
    "credentials": [
      { "appKey": "3f1a9c7e5b2d4a8f9e0c1b6d7a3e5f20", "secretKey": "8D5C4B3A2E1F09876543210FEDCBA987" }
    ]
  },
  "envelope": "qcc",
  "apis": {
    "410":   { "name": "企业工商信息", "path": "/ECIV4/GetBasicDetailsByName", "match": "keyword" },
    "886":   { "name": "企业模糊搜索", "path": "/FuzzySearch/GetList", "match": "keyWord", "paging": { "fixedSize": 5 } },
    "731":   { "name": "股东信息（工商登记）", "path": "/ECIPartner/GetList", "match": "searchKey",
               "paging": { "defaultPageSize": 10, "maxPageSize": 20 } },
    "942":   { "name": "疑似关系（工商）", "path": "/Relation/GetList", "match": "searchKey",
               "paging": { "defaultPageSize": 10, "maxPageSize": 20, "listKey": "Data.CompanyList" } }
  }
}
```

**示例 2 — 司法研究院（静态头鉴权 + raw 信封）**：

```json
{
  "code": "sfyjy",
  "name": "司法研究院-涉诉信息服务",
  "basePath": "",
  "responsesDir": "responses/sfyjy",
  "auth": {
    "type": "header",
    "headerName": "shesu-auth",
    "uidKey": "uid", "pwdKey": "pwd",
    "credentials": [ { "uid": "test", "pwd": "12qw90op", "remark": "互联网测试账号(文档样例)" } ]
  },
  "envelope": "raw",
  "apis": {
    "ORG":    { "name": "查询涉诉信息-组织机构(ENTOUT)", "path": "/shesu/test/api/entout/portrait/org",
                "methods": ["GET","POST"], "match": "query", "matchJsonPath": "name" },
    "PEOPLE": { "name": "查询涉诉信息-自然人(ENTOUT)", "path": "/shesu/test/api/entout/portrait/people",
                "methods": ["GET","POST"], "match": "query", "matchJsonPath": "name" }
  }
}
```

> **如何新增一个数据源（零代码）**：在 `config/sources/` 新建 `<code>.json`（照上面结构填 `basePath`/`auth`/`envelope`/`responsesDir`/`apis`），并在 `responses/<code>/` 下按接口建 `<apiCode>/` 目录放报文即可。若某数据源**不需要签名**，把 `auth.type` 设为 `"none"`，相关字段（凭据、header 等）留空即可。
>
> 多数据源全局按 `basePath + path` 合并路由；若两个数据源 `basePath` 冲突请调整前缀避免覆盖。

### 5.4 响应报文文件 `responses/<source>/<apiCode>/<场景名>.json` ★核心

**一个报文 = 一个文件，文件名即匹配关键词。** 服务对每次请求：

1. 按路径锁定接口（如 qcc 源 410），取出该接口的匹配参数值（下称**入参**，如 `keyword=企查查科技`）；
2. 在 `responses/qcc/410/` 下把入参与各文件名（不含扩展名、不含 `_default`）做**双向包含**比较（不区分大小写）；
3. 命中 → 返回优先级最高的那个文件；全不命中 → 返回 `_default.json`。

> `qcc` 信封（`envelope: "qcc"`）的报文文件只写业务数据，引擎自动在外面包成标准报文（`Status/Message/OrderNumber/Result` + 分页 `Paging`）；`raw` 信封（如司法研究院 `envelope: "raw"`）的报文文件写**完整原始 JSON 模型**，引擎原样直出、不套信封，鉴权失败返回 `401 + {success:false,...}`。

#### 业务报文（直接写返回的数据即可）

`responses/qcc/410/企查查.json` —— 引擎自动在外面包成标准报文（`Status/Message/OrderNumber/Result`）：

```json
{
  "KeyNo": "f625a5b661058ba5082ca508f99ffe1b",
  "Name": "企查查科技股份有限公司",
  "Status": "存续（在营、开业、在册）",
  "CreditCode": "91320594088140947F"
}
```

分页接口把**全部数据**放进文件（与官网原样：`Result` 为直接数组），引擎按 `pageIndex/pageSize` 自动切片并补 `Paging`（`PageSize`/`PageIndex`/`TotalRecords`）：

`responses/qcc/731/北京小桔科技有限公司.json`（股东全集，查询时分页返回）：

```json
[
  { "StockName": "程维", "StockType": "自然人股东", "StockPercent": "49.19%" },
  { "StockName": "王刚", "StockType": "自然人股东", "StockPercent": "48.22%" }
]
```
> 文件顶层即为数组（与官网 `Result` 直接数组一致）。引擎读取后据此切片并补 `Paging`。模糊搜索（886）、主要人员（732）、分支机构（733）等同理。
> 个别接口数组嵌套在 `Result.Data.CompanyList`（如 942/943），由 `paging.listKey: "Data.CompanyList"` 定位。

#### 错误码 / 无结果报文

`responses/qcc/410/不存在.json` —— 文件名含「不存在」时命中，返回 201：

```json
{ "Status": "201", "Message": "【有效请求】查询无结果" }
```

#### 默认报文（兜底）

`responses/qcc/410/_default.json` —— 匹配不上任何场景时返回（建议放一份完整示例）。

#### 匹配要点 ★

**双向包含匹配**：入参与文件名互为子串即命中，**不区分大小写**。命中优先级由高到低：

| 优先级 | 规则 | 关系 | 例子（入参 → 命中文件） |
| --- | --- | --- | --- |
| 1 | **精确相等** | 文件名 == 入参 | `企查查` → `企查查.json` |
| 2 | **反向包含** | 入参 ⊂ 文件名 | `9150022574287927X3` → `9150022574287927X3重庆腾达牧业股份有限公司.json` |
| 3 | **正向包含** | 文件名 ⊂ 入参 | `企查查科技股份有限公司` → `企查查.json` |

**同一优先级内「最长匹配优先」**：文件名越长越具体，优先命中；长度相同再按字典序。

- 入参 `重庆腾达牧业股份有限公司`，同时存在 `重庆.json` 与 `重庆腾达牧业.json` → 命中 **`重庆腾达牧业.json`**（更具体的那个）。

**跨优先级时高优先级恒胜**（不比长度）：

- 入参 `重庆腾达牧业股份有限公司`，同时存在 `重庆腾达牧业.json`（正向）与 `9150022574287927X3重庆腾达牧业股份有限公司.json`（反向）
  → 命中 **反向包含**的那个（优先级 2 > 3）。

> **反向包含的价值**：文件名可以直接写「统一社会信用代码 + 企业全称」这种完整命名，
> 上游无论只传信用代码 `9150022574287927X3`、只传企业全名 `重庆腾达牧业股份有限公司`，还是传名称片段 `重庆腾达`，都能命中同一份报文，无需为一家企业建多个同内容文件。

命名建议：

- 想让**一个文件覆盖多种查法** → 文件名写全（`信用代码+企业全称`），靠反向包含兜住各种子串查询。
- 想让**一批相似查询都落到同一份通用报文** → 文件名取公共短子串（如 `企查查`），靠正向包含兜住 `企查查科技`、`企查查科技股份有限公司` 等。
- 支持 `.json` / `.yaml` / `.yml`；`.yaml/.yml` 在无 PyYAML 时回退内置 `yamlmini` 解析。
- 热加载默认开启：新增/修改/删除报文文件后约 2 秒自动生效，也可 `GET /admin/reload` 立即生效。

#### 新增一个接口（两步，限定在某数据源内）

1. 在 `config/sources/<code>.json` 的 `apis` 下追加一项（字段见下表）；
2. 建 `responses/<code>/<apiCode>/` 目录，丢入 `<场景名>.json` 与 `_default.json`。

**接口级字段参考表**（`config/sources/<code>.json` 的 `apis.<apiCode>`）：

| 字段 | 类型 | 默认 | 必填 | 说明 |
|------|------|------|------|------|
| `name` | string | `""` | 否 | 接口显示名（后台/接口清单展示） |
| `path` | string | — | **是** | 接口路径，会与数据源 `basePath` 自动拼接。如 `/ECIV4/GetBasicDetailsByName` |
| `methods` | list | `["GET","POST"]` | 否 | 允许的 HTTP 方法；非列表内方法返回 118 |
| `match` | string | `keyword` | 否 | 用请求里的哪个参数值去比文件名（`keyword`/`searchKey`/`keyWord`/`query` 等） |
| `matchJsonPath` | string | `""` | 否 | 当 `match` 指向一个 JSON 字符串参数时，用点路径取内部字段。如司法研究院 `match:"query"`, `matchJsonPath:"name"` → 取 `query.name` 去比文件名 |
| `minMatchLength` | int | `0` | 否 | 匹配参数最小长度，`0` 表示不限制 |
| `paging` | bool/object | `false` | 否 | 分页配置（见下） |
| `envelope` | string | 继承数据源 | 否 | 覆盖该接口的信封：`qcc`/`raw` |
| `orderPrefix` | string | `QCCMOCK` | 否 | `OrderNumber` 前缀 |
| `aliases` | list | `[]` | 否 | 路径别名（额外可匹配的路径） |
| `doc` | string | `""` | 否 | 备注文案（仅后台展示） |

`paging` 子字段：

| 子字段 | 类型 | 默认 | 说明 |
|--------|------|------|------|
| `fixedSize` | int | — | 固定每页条数（忽略 `pageSize`），如模糊搜索 886 设为 `5` |
| `defaultPageSize` | int | `10` | 未传 `pageSize` 时的默认值 |
| `maxPageSize` | int | `20` | `pageSize` 上限，超出的裁剪 |
| `listKey` | string | `""` | 数组在 `Result` 内的点路径；多数接口 `Result` 为直接数组，**留空即可**；嵌套情况如 `Data.CompanyList` |

---

### 5.5 新增一个数据源（零代码）★

以「大智慧」为例，假设其接口用动态签名、返回标准信封：

1. **建数据源配置**：在 `config/sources/` 新建 `dzh.json`：

   ```json
   {
     "code": "dzh",
     "name": "大智慧行情数据",
     "basePath": "",
     "responsesDir": "responses/dzh",
     "auth": {
       "type": "qcc",
       "keyParam": "key", "timespanHeader": "Timespan", "tokenHeader": "Token",
       "verifyTimespan": true, "timespanToleranceSeconds": 18000,
       "credentials": [ { "appKey": "dzh_app_key", "secretKey": "dzh_secret", "remark": "大智慧测试账号" } ]
     },
     "envelope": "qcc",
     "apis": {
       "1001": { "name": "实时行情", "path": "/quote/realtime", "match": "code",
                 "paging": { "defaultPageSize": 10, "maxPageSize": 50 } }
     }
   }
   ```

2. **建报文目录**：`mkdir -p responses/dzh/1001`，放入 `responses/dzh/1001/_default.json`（必填兜底）与若干场景文件（如 `responses/dzh/1001/600519.json`，查 `?code=600519` 时命中）。

3. **生效**：`GET /admin/reload`，或等热加载自动生效（约 `hotReloadIntervalSeconds` 秒）。`GET /admin/api/sources` 应能看到 `dzh`。

> **不需要签名的源**：把 `auth.type` 设为 `"none"`，`credentials` 留空数组即可。
> **静态头鉴权的源**：`auth.type:"header"` + `headerName`/`uidKey`/`pwdKey`/`credentials`，参考 `config/sources/sfyjy.json`。
> **多源路由**：全局按 `basePath + path` 合并；若两个源 `basePath` 相同且 `path` 重叠，后加载的会覆盖先加载的，请调整 `basePath` 前缀避免冲突。

### 5.6 在某个数据源内新增接口（零代码）

仍以上面的 `dzh` 源为例，新增一个「历史 K 线」接口：

1. 在 `config/sources/dzh.json` 的 `apis` 追加一项：

   ```json
   "1002": { "name": "历史K线", "path": "/quote/kline", "match": "code",
             "paging": { "defaultPageSize": 20, "maxPageSize": 100 } }
   ```

2. 建目录与报文：`mkdir -p responses/dzh/1002`，放入 `responses/dzh/1002/_default.json` 与场景文件（如 `responses/dzh/1002/600519.json`）。

3. `GET /admin/reload` 或等热加载。`GET /admin/api/apis?source=dzh` 可确认新接口已注册。

> 报文体写法取决于该数据源/接口的 `envelope`：`qcc` 信封只写业务数据（引擎自动包标准信封）；`raw` 信封写完整原始 JSON（原样直出）。详见 5.4。

---

## 六、启动方式

### 6.1 macOS / Linux

```bash
./start.sh            # 前台启动（默认 HTTP，端口 8087）
./start.sh -d         # 后台启动（守护进程，写 pid 文件）
./start.sh --http     # 仅 HTTP（调试，跳过证书）
./start.sh --check    # 启动前校验配置
./start.sh --gen-cert # 启动时生成自签名证书（若 certs/ 缺失）
./stop.sh             # 停止
./status.sh           # 状态
```

### 6.2 Windows

```bat
start.bat            # 默认 HTTPS 启动
start.bat --http    # 仅 HTTP 调试
start.bat --check   # 配置校验
```

### 6.3 证书

默认证书为自签名（`certs/server.crt` + `certs/server.key`），已含 `localhost`、回环地址等 SAN。
替换为正式证书：将证书放到 `certs/`，并在 `server.json` 修改 `certFile`/`keyFile`（或用环境变量）。
如需重新生成自签名证书：

```bash
tools/gen_cert.sh          # Linux/macOS
tools/gen_cert.bat         # Windows
```

### 6.4 Python 直启（通用）

```bash
python3 run.py             # 等价于 start.sh
python3 run.py --help      # 查看全部参数（-c 指定配置 / -p 端口 / -H 主机 / --no-auth 等）
```

### 6.5 管理接口

| 接口 | 说明 |
|------|------|
| `GET /admin/health` | 健康检查（返回版本、端口、pid、注册接口数） |
| `GET /admin/reload` | 手动重新加载全部配置 |
| `GET /admin/rules`  | 查看已加载接口与场景概览（含各数据源场景文件数） |
| `GET /admin/token?source=<code>&key=<APPKEY>` | 生成联调凭据：qcc 源返回 `Token`/`Timespan`；header 源返回请求头值；none 源提示无签名 |
| `GET /admin/ui` | Web 管理后台页面 |
| `GET /admin/api/sources` | 已加载的数据源列表（code/name/basePath/envelope/authType/apiCount） |
| `GET /admin/api/apis?source=<code>` | 接口列表（可按 `source` 过滤；供管理后台） |
| `GET /admin/api/files?source=<code>&api=<code>` | 某数据源下某接口的文件列表 |
| `GET /admin/api/file?source=<code>&api=<code>&name=<file>` | 读取报文文件内容 |
| `POST /admin/api/file?source=<code>&api=<code>&name=<file>` | 保存/创建报文文件 |
| `DELETE /admin/api/file?source=<code>&api=<code>&name=<file>` | 删除报文文件（不允许删 `_default.json`） |
| `POST /admin/api/preview?source=<code>&api=<code>&name=<file>` | 预览该文件经引擎组装后的最终响应 |
| `GET /admin/api/config?source=<code>` | 读取 `config/sources/<code>.json` 全文 |
| `PUT /admin/api/config?source=<code>` | 写入并**热重载** `config/sources/<code>.json` |
| `GET /admin/api/curl?source=<code>&api=<code>&name=<file>` | 生成带动态签名/请求头的可执行 curl 联调命令 |
| `GET /admin/calls?source=<code>&status=<业务状态>&q=<关键字>&limit=<n>` | 调用记录查询（内存，按数据源/业务状态/关键字过滤） |
| `GET /admin/calls/clear` | 清空调用记录 |

> 说明：管理后台的文件/配置类接口均带 `source` 参数以隔离多数据源；不传 `source` 时 `api/apis` 返回全部、文件类接口默认取第一个数据源。
>
> **登录保护**：以上 `/admin/*` 接口（除 `health`）默认需要 HTTP Basic 认证，凭据见 `server.adminAuth`（默认 `admin` / `123456`）。浏览器打开后台会弹登录框，命令行用 `curl -u admin:123456 ...`。仅当 `server.adminAuth.enabled=false` 时才免密。

---

## 七、Web 管理后台

服务启动后，用浏览器打开：

```
http://127.0.0.1:8087/admin/ui
```

默认会弹出**登录框**（HTTP Basic，用户名 `admin`，密码 `123456`），输入后即可进入后台。密码在 `config/server.json` 的 `server.adminAuth` 修改，或启动时用环境变量注入：

```bash
QCCMOCK_ADMIN_PASSWORD='你的强密码' python3 run.py
```

> 生产/公网部署时**必须改掉默认密码**；若不想暴露后台，可直接 `adminEnabled=false` 彻底关闭 `/admin/*` 路由。

### 功能说明

- **左侧·数据源下拉 + 接口搜索**：顶部「数据源」下拉可在多数据源间切换；下方列出该数据源下已注册的接口（ApiCode + 名称 + 路径），顶部搜索框可按编号 / 名称 / 路径实时过滤；分页接口带「分页」标签；每个接口路径旁有「复制」按钮，一键复制请求资源路径（如 `/AR/GetAnnualReport`），方便在联调文档或 Postman 中粘贴。
- **中间·文件搜索**：选中接口后列出其下所有报文文件（`_default.json` 标「默认」），顶部搜索框可按文件名实时过滤，文件多时很好用。
- **右侧·编辑器**：JSON 编辑器，可直接修改报文内容；支持格式化、保存、删除、新增、预览。
  - **路径显示与复制**：选中文件后，编辑器上方显示完整相对路径（如 `responses/731/企查查.json`），附「📋 复制路径」按钮，方便复制引用。
  - **一键复制 curl**：每个报文文件带「📋 复制 curl」按钮，点击即生成**带动态 Token/Timespan** 的可执行 curl 命令并复制到剪贴板，可直接粘贴到终端联调（AppKey 作为 `key` 请求参数，Timespan/Token 作为请求头，符合企查查签名规范）。
- **工具栏按钮**：
  - **⚙ 数据源配置**：弹出编辑器直接修改当前数据源的 `config/sources/<code>.json`（仅路由/匹配/分页/鉴权配置），保存后**立即热重载**注册表，无需重启服务。
  - **🔑 Token**：弹框展示 `GET /admin/token?source=<code>` 的信息。qcc 源列出全部已配置账号（每个账号含 AppKey、SecretKey、备注、Timespan、Token，均支持一键复制；SecretKey 可点「🙈 隐藏」避免截图泄露）；header 源展示请求头值；none 源提示无签名。便于联调时直接拿现成凭据用。
  - **📊 调用记录**：弹板按「数据源 / 业务状态 / 关键字」筛选查看内存调用记录（时间、源、方法、路径、HTTP 状态、业务状态、鉴权、命中值、耗时、客户端），便于联调问题排查。
  - **🔄 重载**：手动触发 `GET /admin/reload`，立即重载配置。
- **保存**：自动校验 JSON 格式，保存前会生成 `.bak` 备份，保存后热加载约 2 秒生效。
- **预览**：无需手动计算签名，直接看到该文件经 Mock 引擎组装后的企查查标准响应报文（含 `Status/Message/OrderNumber/Result/Paging`）。
- **新增文件**：点击「新增文件」，输入如 `腾讯.json`，系统会创建一个空对象 `{}`，编辑保存后即可被 `?searchKey=腾讯...` 命中。

### 权限与安全

- 管理后台**不走业务签名**，而是使用独立的 **HTTP Basic 登录保护**（`server.adminAuth`，默认 `admin` / `123456`）。公网或多人环境部署时请务必修改默认密码（配置文件或 `QCCMOCK_ADMIN_PASSWORD` 环境变量）。
- 如需更强的访问控制，仍可在前置 Nginx/防火墙做 IP 白名单；完全不需要后台时可 `adminEnabled=false` 关闭全部 `/admin/*` 路由。
- 只能操作 `responses/<apiCode>/` 下的 `.json` 文件，禁止跨目录或删除 `_default.json`。
- `apis.json` 编辑接口会校验每个接口必须含 `path`，且写入后仅重载注册表（报文内容仍需在接口文件里改）。
- 文件名支持中文、英文、数字、空格及常见特殊字符（`()[]{}，。！？@#%&+=~` 等），仅禁用路径分隔符 `/ \`、Windows 保留字符 `: * ? " < > |`、以 `.` 开头的隐藏文件，且必须以 `.json` 结尾。

---

## 八、联调示例

> 默认配置为 HTTP（端口 8087），无需 `-k`；如需 HTTPS 请在 `server.json` 将 `https` 设为 `true` 并配置证书。`Timespan` 默认容差 5 小时（18000s），过期请用 `/admin/token` 重新获取。

### 8.1 企查查源（MD5 签名 + 标准信封）

```bash
# 1) 获取联调签名
RESP=$(curl -s "http://127.0.0.1:8087/admin/token?source=qcc&key=3f1a9c7e5b2d4a8f9e0c1b6d7a3e5f20")
TOKEN=$(echo "$RESP" | python3 -c "import sys,json;print(json.load(sys.stdin)['Result']['Token'])")
TS=$(echo "$RESP"    | python3 -c "import sys,json;print(json.load(sys.stdin)['Result']['Timespan'])")

# 2) 企业工商信息（命中 responses/qcc/410/企查查.json）
curl "http://127.0.0.1:8087/ECIV4/GetBasicDetailsByName?key=3f1a9c7e5b2d4a8f9e0c1b6d7a3e5f20&keyword=企查查科技有限公司" \
     -H "Token: $TOKEN" -H "Timespan: $TS"

# 3) 模糊搜索（886 用 keyWord，固定 5 条/页）
curl "http://127.0.0.1:8087/FuzzySearch/GetList?key=3f1a9c7e5b2d4a8f9e0c1b6d7a3e5f20&keyWord=字节&pageIndex=1" \
     -H "Token: $TOKEN" -H "Timespan: $TS"

# 4) 股东信息（分页 pageIndex=1, pageSize=2，命中 responses/qcc/731/北京小桔科技有限公司.json）
curl "http://127.0.0.1:8087/ECIPartner/GetList?key=3f1a9c7e5b2d4a8f9e0c1b6d7a3e5f20&searchKey=北京小桔科技有限公司&pageIndex=1&pageSize=2" \
     -H "Token: $TOKEN" -H "Timespan: $TS"

# 5) 错误码演示：错误 Token -> 107
curl "http://127.0.0.1:8087/ECIV4/GetBasicDetailsByName?key=3f1a9c7e5b2d4a8f9e0c1b6d7a3e5f20&keyword=企查查科技有限公司" \
     -H "Token: DEADBEEF" -H "Timespan: $TS"
```

### 8.2 司法研究院源（静态头鉴权 + raw 信封）

```bash
# 组织机构涉诉信息：请求头 shesu-auth:{"uid":"test","pwd":"12qw90op"}，表单参数 query 为 JSON，命中 responses/sfyjy/ORG/测试公司A.json
curl -X POST "http://127.0.0.1:8087/shesu/test/api/entout/portrait/org" \
     -H 'shesu-auth: {"uid":"test","pwd":"12qw90op"}' \
     --data-urlencode 'query={"name":"测试公司A","id":"","inquired_auth":""}'

# 自然人涉诉信息
curl -X POST "http://127.0.0.1:8087/shesu/test/api/entout/portrait/people" \
     -H 'shesu-auth: {"uid":"test","pwd":"12qw90op"}' \
     --data-urlencode 'query={"name":"测试自然人A","id":"","inquired_auth":""}'

# 缺鉴权头 -> 401 { "success": false, "code": "authHeaderMissing", ... }
curl -X POST "http://127.0.0.1:8087/shesu/test/api/entout/portrait/org" \
     --data-urlencode 'query={"name":"x"}'
```

---

## 九、自测

```bash
# 服务已启动后执行（默认连 http://127.0.0.1:8087）
python3 tools/selftest.py         # 回归自测（38 项：签名/命中/分页/管理后台 CRUD/热加载/多数据源/调用记录等）
python3 tools/smoke_all.py        # 全量冒烟（169 个接口[含 2 数据源]各发一次请求，校验 200+Status+分页切片）
python3 tools/test_admin_auth.py  # 管理后台登录保护回归（14 项：401 质询/正确凭据/错误凭据/健康豁免/根跳转/业务隔离）
```

覆盖：
- `selftest.py`：签名成功/失败（107/101/115）、文件名命中、未命中默认报文、无结果（201）、模糊搜索固定分页、股东分页切片、详情/穿透/集团返回、接口不存在（113）、方法不允许（118）、Web 管理后台 CRUD/预览、热加载生效、司法研究院 raw 信封+静态头鉴权命中/鉴权失败、多数据源隔离与调用记录筛选。
- `test_admin_auth.py`：管理后台 HTTP Basic 登录保护——未带凭据/错误密码/错误用户名 → 401 且响应含 `WWW-Authenticate: Basic`；正确凭据 → 200；`/admin/health` 免登录；根路径 302 跳转；业务 Mock 接口不受管理认证影响。凭据取自 `config/server.json`，可用 `QCCMOCK_ADMIN_USER` / `QCCMOCK_ADMIN_PASSWORD` 覆盖。
- `smoke_all.py`：遍历 `config/sources/*.json` 全部接口，按各数据源 `auth.type` 自适应构造鉴权（qcc 签名 / header 头 / none）与匹配参数（含 `matchJsonPath` 的 JSON 参数），校验 HTTP 200、qcc 信封含 `Status/Message/OrderNumber` 且 `Status=="200"`、raw 信封为原始 JSON、`OrderNumber` 前缀匹配、分页接口 `Paging` 三字段 + 切片不超 `pageSize`。

---

## 十、常见问题

- **联调返回空 / 连接被拒 / 奇怪的 502**：确认服务已启动（`status.sh` 或 `GET /admin/health`）；本机常存在透明代理（如 `HTTP_PROXY=http://127.0.0.1:xxxx`）会拦截 `127.0.0.1` 请求，用 `curl --noproxy '*'` 或在 `NO_PROXY` 中加入 `127.0.0.1`，或在 Python 联调脚本里用 `urllib.request.build_opener(ProxyHandler({}))` 绕过。
- **签名一直 107**：检查 `Timespan` 是否为**秒级**时间戳（13 位毫秒级会返回 115），`Token` 计算是否为 `MD5(key+Timespan+SecretKey)` 的**大写**结果。
- **报文没按预期命中**：匹配规则是**双向包含**（入参 ⊂ 文件名 或 文件名 ⊂ 入参，不区分大小写），优先级为 `精确 > 反向包含 > 正向包含`，同级取文件名最长者。排查顺序：① 确认入参与文件名确有子串关系；② 若同目录下多个文件都能命中，按上述优先级看是不是被更高优先级/更长的文件抢走了（可在后台「调用记录」看实际命中文件名）；③ raw 信封源（如司法研究院）需确保 `matchJsonPath` 指向的 JSON 内部字段（如 `query.name`）取到了预期的值。
- **改了报文文件不生效**：配置热加载默认开启（5s 轮询），也可 `GET /admin/reload` 立即生效；改了 `server.json` / `config/sources/*.json` 中结构性字段建议 `stop.sh` 后重新 `start.sh`。
- **后台打不开 / 弹登录框 / 返回 401**：管理后台默认开启 HTTP Basic 登录保护，用 `server.adminAuth` 里的用户名密码登录（默认 `admin` / `123456`，可用 `QCCMOCK_ADMIN_USER`/`QCCMOCK_ADMIN_PASSWORD` 覆盖）。命令行访问管理接口需带凭据：`curl -u admin:123456 ...`；`/admin/health` 免登录。忘记密码时改 `config/server.json` 或临时用环境变量启动；若不需要后台可直接 `adminEnabled=false`。
- **新增数据源后接口 404**：检查 `basePath` 是否与已有数据源冲突；确认 `config/sources/<code>.json` 的 `apis` 各项都含 `path`，并通过 `GET /admin/api/sources` 确认已加载。
- **想加新场景**：在对应 `responses/<apiCode>/` 丢一个 `<场景名>.json` 即可，热加载自动生效，无需改代码。
