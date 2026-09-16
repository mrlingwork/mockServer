# -*- coding: utf-8 -*-
"""
企查查 Mock 服务联调自测（文件化报文版）。

覆盖：
  - 签名校验成功 / 失败（107/101/115）
  - 文件名匹配命中 / 未命中(默认报文) / 错误码报文(201)
  - 分页切片（731 股东 / 886 模糊搜索固定 5 条）
  - 详情 / 穿透 / 集团返回
  - 接口不存在(113) / 方法不允许(118)
  - 热加载：新增场景文件后自动生效
  - 多数据源：司法研究院(SFYJ) raw 信封 + 静态头鉴权、按 source 隔离的管理后台与调用记录

用法：先启动服务，再执行  python3 tools/selftest.py
"""
import hashlib
import json
import os
import ssl
import time
import urllib.request

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 端口 / 协议从 server.json 读取，避免硬编码与运行配置不一致
_SRV_CONF = json.load(open(os.path.join(BASE, "config", "server.json")))
_SRV = (_SRV_CONF.get("server") or {})
HOST = "127.0.0.1"
PORT = int(_SRV.get("port", 8087))

# 管理后台登录保护（server.adminAuth）：开启时自测请求需带 Basic 凭据；
# 端口/凭据均可用环境变量覆盖，与 confloader.py 的映射保持一致。
_ADMIN_AUTH = _SRV.get("adminAuth") or {}
_ADMIN_AUTH_HEADER = ""
if _ADMIN_AUTH.get("enabled", False) and _ADMIN_AUTH.get("username"):
    _u = os.environ.get("QCCMOCK_ADMIN_USER") or _ADMIN_AUTH.get("username")
    _p = os.environ.get("QCCMOCK_ADMIN_PASSWORD")
    if _p is None:
        _p = _ADMIN_AUTH.get("password") or ""
    import base64 as _base64
    _ADMIN_AUTH_HEADER = "Basic " + _base64.b64encode(
        ("%s:%s" % (_u, _p)).encode("utf-8")).decode("ascii")
SCHEME = "https" if _SRV.get("https", True) else "http"
_USE_SSL = (SCHEME == "https")
APPKEY = "3f1a9c7e5b2d4a8f9e0c1b6d7a3e5f20"
SECRET = "8D5C4B3A2E1F09876543210FEDCBA987"
URL = "%s://%s:%s" % (SCHEME, HOST, PORT)

# 绕过本机透明代理（环境可能注入 HTTP_PROXY），直连 Mock 服务
if _USE_SSL:
    _ssl_ctx = ssl.create_default_context(cafile=os.path.join(BASE, "certs", "server.crt"))
    _opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=_ssl_ctx))
else:
    _opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

passed = 0
failed = 0


def token_for(ts):
    return hashlib.md5(("%s%s%s" % (APPKEY, ts, SECRET)).encode()).hexdigest().upper()


def call(path, params=None, headers=None, method="GET"):
    params = params or {}
    headers = headers or {}
    qs = "&".join("%s=%s" % (k, urllib.parse.quote(str(v))) for k, v in params.items())
    url = "%s%s%s" % (URL, path, ("?" + qs) if qs else "")
    req = urllib.request.Request(url, method=method)
    for k, v in headers.items():
        req.add_header(k, v)
    try:
        with _opener.open(req, timeout=15) as resp:
            body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
    try:
        return json.loads(body)
    except Exception:
        return {"_raw": body}


def admin_call(path, params=None, method="GET", data=None):
    """管理后台 API，不需要签名，但若开启了管理后台登录保护则自动带上 Basic 凭据。"""
    params = params or {}
    qs = "&".join("%s=%s" % (k, urllib.parse.quote(str(v))) for k, v in params.items())
    url = "%s%s%s" % (URL, path, ("?" + qs) if qs else "")
    body = data.encode("utf-8") if data else None
    req = urllib.request.Request(url, method=method, data=body)
    if body:
        req.add_header("Content-Type", "application/json")
    if _ADMIN_AUTH_HEADER:
        req.add_header("Authorization", _ADMIN_AUTH_HEADER)
    try:
        with _opener.open(req, timeout=15) as resp:
            body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
    try:
        return json.loads(body)
    except Exception:
        return {"_raw": body}


def _ctx():
    if not _USE_SSL:
        return None
    import ssl
    return ssl.create_default_context(cafile=os.path.join(BASE, "certs", "server.crt"))


import urllib.parse
import urllib.error


def auth_headers(ts=None):
    ts = ts if ts is not None else str(int(time.time()))
    return {"Token": token_for(ts), "Timespan": ts}


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("  [PASS] %s" % name)
    else:
        failed += 1
        print("  [FAIL] %s  %s" % (name, detail))


def jget(d, *keys, default=None):
    cur = d
    for k in keys:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(k, default)
    return cur


# ---------------------------------------------------------------- 签名校验
print("== 签名校验 ==")
h = auth_headers()
r = call("/ECIV4/GetBasicDetailsByName", {"key": APPKEY, "keyword": "企查查科技"}, h)
check("签名正确 -> Status 200", jget(r, "Status") == "200", "Status=%s" % jget(r, "Status"))

hbad = {"Token": "DEADBEEF", "Timespan": str(int(time.time()))}
r = call("/ECIV4/GetBasicDetailsByName", {"key": APPKEY, "keyword": "企查查科技"}, hbad)
check("签名错误 -> 107", jget(r, "Status") == "107", "Status=%s" % jget(r, "Status"))

r = call("/ECIV4/GetBasicDetailsByName", {"keyword": "企查查科技"}, {"Token": "x", "Timespan": "1"})
check("缺 key -> 101", jget(r, "Status") == "101", "Status=%s" % jget(r, "Status"))

old_ts = str(int(time.time()) - 20000)  # 超过当前 18000s 容差
r = call("/ECIV4/GetBasicDetailsByName", {"key": APPKEY, "keyword": "企查查科技"},
         {"Token": token_for(old_ts), "Timespan": old_ts})
check("时间戳过期(>容差18000s) -> 115", jget(r, "Status") == "115", "Status=%s" % jget(r, "Status"))

# ---------------------------------------------------------------- 匹配 / 默认 / 错误码
print("== 文件名匹配 ==")
r = call("/ECIV4/GetBasicDetailsByName", {"key": APPKEY, "keyword": "企查查科技"}, h)
check("命中 企查查.json -> 名称含企查查", "企查查" in (jget(r, "Result", "Name") or ""),
      "Name=%s" % jget(r, "Result", "Name"))

r = call("/ECIV4/GetBasicDetailsByName", {"key": APPKEY, "keyword": "随便一坨测试abc"}, h)
# _default.json 现为企查查官网原样示例，公司名脱敏为 xxxxxxx公司
check("未命中 -> 默认报文(_default)", "xxxxxxx" in (jget(r, "Result", "Name") or ""),
      "Name=%s" % jget(r, "Result", "Name"))

r = call("/ECIV4/GetBasicDetailsByName", {"key": APPKEY, "keyword": "查不存在的xxx"}, h)
check("命中 不存在.json -> 201", jget(r, "Status") == "201", "Status=%s" % jget(r, "Status"))

# ---------------------------------------------------------------- 分页
print("== 分页切片 ==")
# 731 官方结构：Result 直接为数组，Paging 用 PageSize/PageIndex/TotalRecords
r = call("/ECIPartner/GetList", {"key": APPKEY, "searchKey": "企查查科技",
                                 "pageIndex": "1", "pageSize": "2"}, h)
pl = r.get("Result") if isinstance(r.get("Result"), list) else []
check("731 股东分页 pageSize=2 -> Result 数组返回 2 条", len(pl) == 2, "len=%s" % len(pl))
check("731 Paging.TotalRecords=3", jget(r, "Paging", "TotalRecords") == 3, "Paging=%s" % jget(r, "Paging"))
check("731 Paging.PageSize=2", jget(r, "Paging", "PageSize") == 2, "Paging=%s" % jget(r, "Paging"))

r = call("/ECIPartner/GetList", {"key": APPKEY, "searchKey": "企查查科技",
                                 "pageIndex": "2", "pageSize": "2"}, h)
check("731 第2页 -> 剩余 1 条",
      isinstance(r.get("Result"), list) and len(r.get("Result")) == 1,
      "len=%s" % (len(r.get("Result")) if isinstance(r.get("Result"), list) else "n/a"))

# 886 官方参数为 searchKey，固定每页 5 条（无 pageSize 参数）
r = call("/FuzzySearch/GetList", {"key": APPKEY, "searchKey": "企查查", "pageIndex": "1"}, h)
check("886 模糊搜索 固定 5 条/页 -> 返回 3 条",
      isinstance(r.get("Result"), list) and len(r.get("Result")) == 3,
      "len=%s" % (len(r.get("Result")) if isinstance(r.get("Result"), list) else "n/a"))
check("886 Paging.PageSize=5", jget(r, "Paging", "PageSize") == 5, "Paging=%s" % jget(r, "Paging"))

# 嵌套 listKey：942 控制企业核查，数组在 Result.Data.CompanyList
r = call("/HoldingCompanyCheck/GetList", {"key": APPKEY, "searchKey": "企查查科技",
                                          "pageIndex": "1", "pageSize": "1"}, h)
cl = jget(r, "Result", "Data", "CompanyList")
check("942 嵌套 listKey(Data.CompanyList) 分页 -> 1 条",
      isinstance(cl, list) and len(cl) == 1 and isinstance(jget(r, "Paging", "TotalRecords"), int),
      "len=%s Paging=%s" % (len(cl) if isinstance(cl, list) else "n/a", jget(r, "Paging")))

# ---------------------------------------------------------------- 各接口返回
print("== 各接口返回 ==")
r = call("/ECIEmployee/GetList", {"key": APPKEY, "searchKey": "企查查科技", "pageSize": "20"}, h)
emp = r.get("Result") if isinstance(r.get("Result"), list) else []
check("732 人员 -> Result 数组 6 人", len(emp) == 6, "len=%s" % len(emp))

r = call("/ECIInfoVerify/GetInfo", {"key": APPKEY, "searchKey": "企查查科技"}, h)
check("735 详情 -> 名称含企查查", "企查查" in (jget(r, "Result", "Name") or ""), "Name=%s" % jget(r, "Result", "Name"))

r = call("/EquityThrough/GetEquityThrough", {"key": APPKEY, "keyWord": "企查查科技"}, h)
check("642 穿透 -> Children 2 个", len(jget(r, "Result", "Children") or []) == 2,
      "len=%s" % len(jget(r, "Result", "Children") or []))

r = call("/BelongGroup/GetInfo", {"key": APPKEY, "searchKey": "小桔"}, h)
check("880 集团(小桔) -> VerifyResult=1, Data.Name=滴滴出行",
      jget(r, "Result", "VerifyResult") == 1 and "滴滴" in (jget(r, "Result", "Data", "Name") or ""),
      "Data=%s" % jget(r, "Result", "Data"))

r = call("/BelongGroup/GetInfo", {"key": APPKEY, "searchKey": "无集团测试"}, h)
check("880 无集团 -> VerifyResult=0", jget(r, "Result", "VerifyResult") == 0,
      "VerifyResult=%s" % jget(r, "Result", "VerifyResult"))

# ---------------------------------------------------------------- 错误路径
print("== 错误路径 ==")
r = call("/ECIV4/NotExistsApi", {"key": APPKEY, "keyword": "x"}, h)
check("接口不存在 -> 113", jget(r, "Status") == "113", "Status=%s" % jget(r, "Status"))

r = call("/ECIV4/GetBasicDetailsByName", {"key": APPKEY, "keyword": "企查查科技"}, h, method="DELETE")
check("DELETE 不支持 -> 118", jget(r, "Status") == "118", "Status=%s" % jget(r, "Status"))

# ---------------------------------------------------------------- 管理接口 / 热加载
print("== 管理接口 / 热加载 ==")
r = admin_call("/admin/rules")
check("rules 含场景总数", (jget(r, "Result", "scenarioCount") or 0) > 0,
      "scenarioCount=%s" % jget(r, "Result", "scenarioCount"))

# Web 管理后台
r = admin_call("/admin/ui")
check("管理后台页面返回 HTML", "<!DOCTYPE html>" in (r.get("_raw") or ""),
      "前 30 字符=%s" % (r.get("_raw") or "")[:30])

r = admin_call("/admin/api/apis")
check("api/apis 返回全量接口(>150)", len(jget(r, "Result") or []) > 150,
      "apiCount=%s" % len(jget(r, "Result") or []))

r = admin_call("/admin/api/files", {"api": "410", "source": "qcc"})
check("api/files 返回 410 文件列表", len(jget(r, "Result") or []) > 0,
      "fileCount=%s" % len(jget(r, "Result") or []))

# 管理 API 文件 CRUD（使用英文文件名避免 curl 编码差异，管理页面由浏览器自动处理中文）
test_file = "SelfTestAdmin.json"
r = admin_call("/admin/api/file", {"api": "410", "source": "qcc", "name": test_file}, method="POST",
               data=json.dumps({"KeyNo": "admin0001", "Name": "管理后台测试公司"}, ensure_ascii=False))
check("api/file POST 创建文件", jget(r, "Status") == "200", "Status=%s Message=%s" % (jget(r, "Status"), jget(r, "Message")))

r = admin_call("/admin/api/file", {"api": "410", "source": "qcc", "name": test_file})
check("api/file GET 读取文件", "管理后台测试公司" in (jget(r, "Result") or ""),
      "Result=%s" % jget(r, "Result"))

r = admin_call("/admin/api/preview", {"api": "410", "source": "qcc", "name": test_file}, method="POST", data="{}")
check("api/preview 预览最终响应", jget(r, "Result", "Status") == "200" and
      "管理后台测试公司" in (jget(r, "Result", "Result", "Name") or ""),
      "preview=%s" % jget(r, "Result"))

r = admin_call("/admin/api/file", {"api": "410", "source": "qcc", "name": test_file}, method="DELETE")
check("api/file DELETE 删除文件", jget(r, "Status") == "200", "Status=%s" % jget(r, "Status"))

# 热加载：新增一个临时场景文件（文件名必须是查询串的子串才能命中）
tmp = os.path.join(BASE, "responses", "qcc", "410", "热加载.json")
with open(tmp, "w", encoding="utf-8") as fp:
    json.dump({"KeyNo": "hot0001", "Name": "热加载命中科技有限公司"}, fp, ensure_ascii=False)
time.sleep(3)
r = call("/ECIV4/GetBasicDetailsByName", {"key": APPKEY, "keyword": "热加载测试公司"}, h)
check("热加载新增文件 3s 内生效", "热加载命中" in (jget(r, "Result", "Name") or ""),
      "Name=%s" % jget(r, "Result", "Name"))
try:
    os.remove(tmp)
except OSError:
    pass

# ---------------------------------------------------------------- 司法研究院(SFYJ) 数据源
print("== 司法研究院(SFYJ) 数据源 ==")
SFYJ_AUTH = {"shesu-auth": json.dumps({"uid": "test", "pwd": "12qw90op"}, ensure_ascii=False)}
SFYJ_Q_ORG = json.dumps({"name": "测试公司A", "id": "", "inquired_auth": ""}, ensure_ascii=False)
SFYJ_Q_PEOPLE = json.dumps({"name": "测试自然人A", "id": "", "inquired_auth": ""}, ensure_ascii=False)

# 组织机构：命中 测试公司A.json（raw 信封原样直出）
r = call("/shesu/test/api/entout/portrait/org", {"query": SFYJ_Q_ORG}, SFYJ_AUTH, method="POST")
check("SFYJ 组织机构 命中测试公司A -> success=true",
      r.get("success") is True, "r=%s" % json.dumps(r, ensure_ascii=False)[:200])
check("SFYJ 组织机构 data.name=测试公司A", jget(r, "data", "name") == "测试公司A",
      "name=%s" % jget(r, "data", "name"))

# 自然人：命中 测试自然人A.json
r = call("/shesu/test/api/entout/portrait/people", {"query": SFYJ_Q_PEOPLE}, SFYJ_AUTH, method="POST")
check("SFYJ 自然人 命中测试自然人A -> success=true",
      r.get("success") is True, "r=%s" % json.dumps(r, ensure_ascii=False)[:200])
check("SFYJ 自然人 data.name=测试自然人A", jget(r, "data", "name") == "测试自然人A",
      "name=%s" % jget(r, "data", "name"))

# 缺鉴权头 -> 401 原样 JSON（raw 信封不套企查查信封）
r = call("/shesu/test/api/entout/portrait/org", {"query": SFYJ_Q_ORG}, method="POST")
check("SFYJ 缺 shesu-auth 头 -> success=false",
      r.get("success") is False, "r=%s" % json.dumps(r, ensure_ascii=False)[:200])

# ---------------------------------------------------------------- 多源 / 调用记录
print("== 多源 / 调用记录 ==")
r = admin_call("/admin/api/sources")
srcs = jget(r, "Result") or []
check("api/sources 返回 2 个数据源", len(srcs) == 2, "sources=%s" % len(srcs))

r = admin_call("/admin/api/apis", {"source": "sfyjy"})
check("api/apis?source=sfyjy 返回 2 个接口", len(jget(r, "Result") or []) == 2,
      "count=%s" % len(jget(r, "Result") or []))

r = admin_call("/admin/calls", {"source": "sfyjy"})
recs = jget(r, "Result", "calls") or []
check("调用记录可按 source=sfyjy 筛选", len(recs) > 0, "calls=%s" % len(recs))

# ---------------------------------------------------------------- 汇总
print("\n=========================================")
print("自测结果：PASS=%d  FAIL=%d" % (passed, failed))
print("=========================================")
if failed:
    raise SystemExit(1)
