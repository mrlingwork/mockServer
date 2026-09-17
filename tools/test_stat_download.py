# -*- coding: utf-8 -*-
"""报文「文件属性」与「批量下载」回归测试。

覆盖：
  - 属性：/admin/api/stat 的字段完整性、大小一致性、JSON 合法性、相对路径
  - 下载：单文件（原样 JSON）/ 接口目录 zip / 数据源 zip / 全量 zip
  - zip 结构：归档内路径层级、文件数与列表一致、可正常解压
  - 安全边界：路径穿越、接口编号越权、非法 scope、未知接口、未登录 401

隔离性：全部为只读请求，不写任何文件。

用法：先启动服务，再执行
    python3 tools/test_stat_download.py
    QCCMOCK_PORT=8088 python3 tools/test_stat_download.py    # 指定非默认端口
"""
import base64
import io
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_SRV_CONF = json.load(open(os.path.join(BASE_DIR, "config", "server.json")))
_SRV = _SRV_CONF.get("server") or {}
_ADMIN = _SRV.get("adminAuth") or {}
HOST = "127.0.0.1"
PORT = int(os.environ.get("QCCMOCK_PORT") or _SRV.get("port", 8087))
BASE = "http://%s:%d" % (HOST, PORT)
USER = os.environ.get("QCCMOCK_ADMIN_USER") or _ADMIN.get("username") or "admin"
PWD = os.environ.get("QCCMOCK_ADMIN_PASSWORD") or _ADMIN.get("password") or "123456"
AUTH = base64.b64encode(("%s:%s" % (USER, PWD)).encode("utf-8")).decode("ascii")

SOURCE = "qcc"          # 用于测试的数据源
API_CODE = "2003"       # 用于测试的接口（报文较多，便于验证打包）
# 打包是逐文件读取，某些环境（沙箱 / 安全软件实时扫描）下单个 open 可达数十毫秒，
# 500 个报文就可能数十秒，因此超时给得宽松，避免误报为失败。
TIMEOUT = int(os.environ.get("QCCMOCK_TEST_TIMEOUT") or 300)

# 本机可能设置了 HTTP_PROXY 指向沙箱代理，访问 127.0.0.1 必须绕开，否则请求会挂起
for _k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(_k, None)
os.environ["no_proxy"] = "*"
os.environ["NO_PROXY"] = "*"
urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))

passed = failed = 0


def check(name, cond, extra=""):
    global passed, failed
    if cond:
        passed += 1
        print("OK   " + name, flush=True)
    else:
        failed += 1
        print("FAIL " + name + ("  <- " + str(extra) if extra else ""), flush=True)


def req(path, raw=False, auth=True):
    headers = {"Authorization": "Basic " + AUTH} if auth else {}
    r = urllib.request.Request(BASE + path, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=TIMEOUT) as resp:
            data = resp.read()
            if raw:
                return resp.status, data, dict(resp.headers)
            return resp.status, json.loads(data.decode("utf-8")), dict(resp.headers)
    except urllib.error.HTTPError as exc:
        data = exc.read()
        try:
            return exc.code, json.loads(data.decode("utf-8")), dict(exc.headers)
        except Exception:
            return exc.code, data, dict(exc.headers)


def q(**kw):
    return "?" + urllib.parse.urlencode(kw)


print("目标服务: %s（数据源 %s，接口 %s）\n" % (BASE, SOURCE, API_CODE), flush=True)

# ---------------------------------------------------------------- 0 准备
st, files, _ = req("/admin/api/files" + q(source=SOURCE, api=API_CODE))
check("0-1 读取接口文件列表", st == 200 and files.get("Status") == "200", st)
fl = files.get("Result") or []
if not fl:
    print("接口 %s/%s 下没有报文，无法继续测试" % (SOURCE, API_CODE))
    sys.exit(2)
check("0-2 列表项已含 size/mtime/btime",
      all(k in fl[0] for k in ("size", "mtime", "btime")), fl[:1])
picked = next((f["name"] for f in fl if not f["isDefault"]), fl[0]["name"])
print("     测试文件: %s（共 %d 个报文）\n" % (picked, len(fl)), flush=True)

# ---------------------------------------------------------------- 1 属性
st, d, _ = req("/admin/api/stat" + q(source=SOURCE, api=API_CODE, name=picked))
check("1-1 属性接口返回成功", st == 200 and d.get("Status") == "200", d)
info = d.get("Result") or {}
for k in ("name", "relPath", "size", "sizeText", "mtime", "btime",
          "shape", "keyword", "matchParam", "pagingLabel", "validJson"):
    check("1-2 属性含字段 " + k, k in info, sorted(info.keys()))
exp_size = next((f["size"] for f in fl if f["name"] == picked), None)
check("1-3 属性大小与列表一致", info.get("size") == exp_size, (info.get("size"), exp_size))
check("1-4 属性标记 JSON 合法", info.get("validJson") is True, info.get("jsonError"))
check("1-5 属性相对路径正确",
      str(info.get("relPath", "")).startswith("responses/%s/%s/" % (SOURCE, API_CODE)),
      info.get("relPath"))
check("1-6 属性接口名非空", bool(info.get("apiName")), info.get("apiName"))

# ---------------------------------------------------------------- 2 单文件下载
st, data, hdr = req("/admin/api/download" +
                    q(scope="file", source=SOURCE, api=API_CODE, name=picked), raw=True)
check("2-1 单文件下载成功", st == 200, st)
check("2-2 Content-Type 为 JSON", "json" in (hdr.get("Content-Type") or ""), hdr.get("Content-Type"))
check("2-3 Content-Disposition 为附件", "attachment" in (hdr.get("Content-Disposition") or ""),
      hdr.get("Content-Disposition"))
try:
    json.loads(data.decode("utf-8"))
    okjson = True
except Exception:
    okjson = False
check("2-4 下载内容可解析为 JSON", okjson)
check("2-5 下载字节数与属性一致", len(data) == info.get("size"), (len(data), info.get("size")))

# ---------------------------------------------------------------- 3 接口打包
st, data, hdr = req("/admin/api/download" + q(scope="api", source=SOURCE, api=API_CODE), raw=True)
check("3-1 接口打包成功", st == 200, st)
names, okzip = [], False
try:
    zf = zipfile.ZipFile(io.BytesIO(data))
    names = zf.namelist()
    okzip = zf.testzip() is None
except Exception as exc:
    print("     zip 解析失败:", exc)
check("3-2 产物是合法 zip", okzip)
check("3-3 zip 内文件数与列表一致", len(names) == len(fl), (len(names), len(fl)))
check("3-4 zip 内路径为 <接口>/<文件>",
      bool(names) and all(n.count("/") == 1 for n in names), names[:3])
check("3-5 zip 文件名含数据源与接口",
      ("%s_%s.zip" % (SOURCE, API_CODE)) in (hdr.get("Content-Disposition") or ""),
      hdr.get("Content-Disposition"))

# ---------------------------------------------------------------- 4 数据源打包
st, data, hdr = req("/admin/api/download" + q(scope="source", source=SOURCE), raw=True)
check("4-1 数据源打包成功", st == 200, st)
n2, ok4 = [], False
try:
    zf = zipfile.ZipFile(io.BytesIO(data))
    n2 = zf.namelist()
    ok4 = zf.testzip() is None
except Exception as exc:
    print("     zip 解析失败:", exc)
check("4-2 数据源 zip 合法", ok4)
check("4-3 数据源覆盖文件数 >= 单接口", len(n2) >= len(fl), (len(n2), len(fl)))
check("4-4 zip 内为 <源>/<接口>/<文件> 三层",
      bool(n2) and all(n.count("/") == 2 for n in n2), n2[:3])
print("     数据源 zip: %d 个文件 / %.1f KB" % (len(n2), len(data) / 1024.0), flush=True)

# ---------------------------------------------------------------- 5 全量打包
st, data, hdr = req("/admin/api/download" + q(scope="all"), raw=True)
check("5-1 全量打包成功", st == 200, st)
n3, ok5 = [], False
try:
    zf = zipfile.ZipFile(io.BytesIO(data))
    n3 = zf.namelist()
    ok5 = zf.testzip() is None
except Exception as exc:
    print("     zip 解析失败:", exc)
check("5-2 全量 zip 合法", ok5)
srcs = set(n.split("/")[0] for n in n3)
check("5-3 全量 zip 含多个数据源", len(srcs) >= 2, srcs)
print("     全量 zip: %d 个文件 / %.1f KB / 数据源 %s" % (len(n3), len(data) / 1024.0, sorted(srcs)),
      flush=True)

# ---------------------------------------------------------------- 6 边界与安全
st, d, _ = req("/admin/api/stat" + q(source=SOURCE, api=API_CODE, name="../../etc/passwd"))
check("6-1 属性接口拒绝路径穿越", st >= 400 or d.get("Status") != "200", (st, d))
st, d, _ = req("/admin/api/stat" + q(source=SOURCE, api="../../..", name="x.json"))
check("6-2 属性接口拒绝接口编号越权", st >= 400 or d.get("Status") != "200", (st, d))
st, d, _ = req("/admin/api/download" +
               q(scope="file", source=SOURCE, api=API_CODE, name="不存在的文件.json"), raw=True)
check("6-3 下载不存在的文件被拒", st >= 400, st)
st, d, _ = req("/admin/api/download" + q(scope="bogus", source=SOURCE), raw=True)
check("6-4 非法 scope 被拒", st >= 400, st)
st, d, _ = req("/admin/api/download" + q(scope="api", source="../../etc", api="passwd"), raw=True)
check("6-5 打包时数据源越权被拒", st >= 400, st)
st, d, _ = req("/admin/api/download" + q(scope="api", source=SOURCE, api="../../.."), raw=True)
check("6-6 打包时接口编号越权被拒", st >= 400, st)
st, d, _ = req("/admin/api/stat" + q(source=SOURCE, api="999999", name="x.json"))
check("6-7 未知接口被拒", st >= 400 or d.get("Status") != "200", (st, d))
st, d, _ = req("/admin/api/download" + q(scope="all"), raw=True, auth=False)
check("6-8 下载接口受登录保护（无凭据 401）", st == 401, st)

print()
print("结果: %d 通过 / %d 失败" % (passed, failed))
sys.exit(1 if failed else 0)
