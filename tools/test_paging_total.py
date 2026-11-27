# -*- coding: utf-8 -*-
"""分页总数（TotalRecords）识别与 Paging 透传回归测试。

背景：引擎原本无条件用「数组实际长度」重算 TotalRecords，报文里写多少都会被覆盖，
无法表达「本页只放几条、总数 N」这类联调场景。

规则（零配置自动识别）：
  - 报文显式写了 Paging.TotalRecords 且大于数组长度 → 以报文为准
  - 报文写 0 / 写小了 / 非数字 / 没写 → 回退为数组实际长度
  - Result 内部的总数字段（默认 TotalCount）同步刷新为生效值
  - 报文自带 Paging 不再被透传字段里的小写 paging=None 覆盖成 null

覆盖：
  A 单元级：slice_page 的 total 计算、_declared_total 解析、_file_to_outcome 透传
  B 端到端：临时报文写入 → 接口调用 → 清理；裸数组与 fixedSize 分页不回归

隔离性：临时报文写在 responses/qcc/740/__pagingtest_*.json，测试结束（含异常）必清理。

用法：先启动服务，再执行
    python3 tools/test_paging_total.py
    QCCMOCK_PORT=8088 python3 tools/test_paging_total.py
"""
import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE_DIR, "src"))

from qccmock import engine as engine_mod          # noqa: E402
from qccmock import response as resp             # noqa: E402

_SRV_CONF = json.load(open(os.path.join(BASE_DIR, "config", "server.json")))
_SRV = _SRV_CONF.get("server") or {}
_ADMIN = _SRV.get("adminAuth") or {}
HOST = "127.0.0.1"
PORT = int(os.environ.get("QCCMOCK_PORT") or _SRV.get("port", 8087))
BASE = "http://%s:%d" % (HOST, PORT)
USER = os.environ.get("QCCMOCK_ADMIN_USER") or _ADMIN.get("username") or "admin"
PWD = os.environ.get("QCCMOCK_ADMIN_PASSWORD") or _ADMIN.get("password") or "123456"
AUTH = base64.b64encode(("%s:%s" % (USER, PWD)).encode("utf-8")).decode("ascii")
TIMEOUT = int(os.environ.get("QCCMOCK_TEST_TIMEOUT") or 120)

# 本机可能配置了指向沙箱代理的 HTTP_PROXY，访问 127.0.0.1 必须绕开
for _k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(_k, None)
os.environ["no_proxy"] = "*"
os.environ["NO_PROXY"] = "*"
urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))

SOURCE = "qcc"
LIST_API = "740"            # 失信核查：paging.listKey = "Data"
LIST_PATH = "/ShixinCheck/GetList"
ARRAY_API = "732"           # 员工列表：报文为裸数组
ARRAY_PATH = "/ECIEmployee/GetList"
FIXED_API = "886"           # 模糊搜索：fixedSize = 5
FIXED_PATH = "/FuzzySearch/GetList"
TMP_PREFIX = "__pagingtest_"
TMP_NAMES = []              # 需要清理的临时报文

passed = failed = 0


def check(name, cond, extra=""):
    global passed, failed
    if cond:
        passed += 1
        print("OK   " + name, flush=True)
    else:
        failed += 1
        print("FAIL " + name + ("  <- " + str(extra) if extra else ""), flush=True)


# ------------------------------------------------------------------ HTTP 辅助
def http(method, path, body=None, auth=True, raw=False):
    headers = {"Authorization": "Basic " + AUTH} if auth else {}
    data = None
    if body is not None:
        data = body.encode("utf-8") if isinstance(body, str) else body
        headers["Content-Type"] = "application/json; charset=utf-8"
    r = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=TIMEOUT) as resp_:
            payload = resp_.read()
            if raw:
                return resp_.status, payload
            return resp_.status, json.loads(payload.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        payload = exc.read()
        try:
            return exc.code, json.loads(payload.decode("utf-8"))
        except Exception:
            return exc.code, payload.decode("utf-8", "replace")


def api_get(path, params):
    return http("GET", path + "?" + urllib.parse.urlencode(params))[1]


def admin_save(name, content):
    q = urllib.parse.urlencode({"source": SOURCE, "api": LIST_API, "name": name})
    return http("POST", "/admin/api/file?" + q, body=json.dumps(content, ensure_ascii=False))


def admin_delete(name):
    q = urllib.parse.urlencode({"source": SOURCE, "api": LIST_API, "name": name})
    return http("DELETE", "/admin/api/file?" + q)


def reload_config():
    return http("POST", "/admin/reload")


def cleanup():
    for name in list(TMP_NAMES):
        try:
            admin_delete(name)
        except Exception:
            pass
        TMP_NAMES.remove(name)


# --------------------------------------------------------------- A 单元级断言
def test_units():
    print("\n--- A 单元级 ---", flush=True)
    items = ["a"]

    _, pg = resp.slice_page(items, 1, 10)
    check("slice_page 无声明 → 总数 = 数组长度", pg["TotalRecords"] == 1, pg)

    sliced, pg = resp.slice_page(items, 1, 10, 41)
    check("slice_page 声明 41 > 数组 1 → 总数 41", pg["TotalRecords"] == 41, pg)
    check("slice_page 声明 41 → 本页仍只有 1 条", len(sliced) == 1, sliced)

    _, pg = resp.slice_page(["a", "b", "c"], 1, 10, 3)
    check("slice_page 声明等于数组长度 → 总数 3", pg["TotalRecords"] == 3, pg)

    _, pg = resp.slice_page(["a", "b", "c"], 1, 10, 0)
    check("slice_page 声明 0（写小了）→ 回退 3", pg["TotalRecords"] == 3, pg)

    _, pg = resp.slice_page(["a", "b", "c"], 1, 10, 2)
    check("slice_page 声明 2 < 数组 3 → 回退 3", pg["TotalRecords"] == 3, pg)

    _, pg = resp.slice_page(items, 2, 0, 41)
    check("slice_page page_size=0 → 总数仍取声明 41", pg["TotalRecords"] == 41, pg)

    sliced, pg = resp.slice_page(items, 3, 2, 41)
    check("slice_page 超页 → 空页但总数 41", len(sliced) == 0 and pg["TotalRecords"] == 41, pg)

    eng = engine_mod.MockEngine  # 仅取未绑定方法，不构造实例
    cases = [
        ({"TotalRecords": 41}, 41, "整数 41"),
        ({"TotalRecords": "41"}, 41, "字符串 \"41\""),
        ({"TotalRecords": 0}, 0, "0 属合法值"),
        ({"TotalRecords": -1}, None, "负数视为未声明"),
        ({"TotalRecords": "abc"}, None, "非数字视为未声明"),
        ({"TotalRecords": None}, None, "null 视为未声明"),
        ({"TotalRecords": True}, None, "布尔值视为未声明"),
        ({}, None, "缺字段视为未声明"),
        (None, None, "非 dict 视为未声明"),
        (False, None, "paging=false 视为未声明"),
    ]
    for paging, want, label in cases:
        got = eng._declared_total(None, paging)
        check("_declared_total " + label, got == want, "got=%r" % (got,))

    full = {
        "Status": "200", "Message": "查询成功",
        "Paging": {"PageSize": 10, "PageIndex": 1, "TotalRecords": 41},
        "Result": {"VerifyResult": 1, "Data": [{"Id": "C74001"}]},
    }
    outcome = eng._file_to_outcome(None, full)
    check("_file_to_outcome 完整报文保留 Paging（bug 回归）",
          isinstance(outcome.get("paging"), dict) and outcome["paging"]["TotalRecords"] == 41,
          outcome.get("paging"))
    check("_file_to_outcome 完整报文 Result 正确", outcome.get("result") is full["Result"])

    plain = {"KeyNo": "k1", "Name": "某公司"}
    outcome = eng._file_to_outcome(None, plain)
    check("_file_to_outcome 普通负载不注入 paging 键", "paging" not in outcome, outcome)

    err = {"Status": "201", "Message": "【有效请求】查询无结果"}
    outcome = eng._file_to_outcome(None, err)
    check("_file_to_outcome 错误报文 Status/Message 正确",
          outcome.get("status") == "201" and "查询无结果" in (outcome.get("message") or ""), outcome)
    check("_file_to_outcome 错误报文不含 paging 键", "paging" not in outcome, outcome)

    off = {"Status": "200", "Message": "ok",
           "Paging": {"TotalRecords": 9}, "paging": False, "Result": []}
    outcome = eng._file_to_outcome(None, off)
    check("_file_to_outcome 小写 paging=false 优先（可显式关闭）",
          outcome.get("paging") is False, outcome.get("paging"))

    # 完整报文 + 声明总数 → 走 _build_from_outcome 后总数应为 41
    obj = object.__new__(engine_mod.MockEngine)   # 绕过 __init__，不加载配置
    obj.config = {}
    outcome = eng._file_to_outcome(None, full)
    api = _FakeApi()
    _http, payload, _delay = obj._build_from_outcome(api, outcome, {"pageIndex": "1", "pageSize": "10"})
    check("_build_from_outcome 完整报文 → 总数取声明 41",
          payload["Paging"]["TotalRecords"] == 41, payload.get("Paging"))
    check("_build_from_outcome 完整报文 → Data 未被重复切分",
          len(payload["Result"]["Data"]) == 1, payload.get("Result"))


class _FakeApi(object):
    """模拟 rules.ApiDef 中 _build_from_outcome 用到的字段。"""
    order_prefix = "TEST"
    paging_enabled = True
    list_key = "Data"
    total_count_key = "TotalCount"
    accept_page_size = True
    default_page_size = 10
    max_page_size = 20
    page_index_param = "pageIndex"
    page_size_param = "pageSize"


# ------------------------------------------------------------- B 端到端断言
def _list_call(name, page_index=1, page_size=10):
    return api_get(LIST_PATH, {"searchKey": name, "pageIndex": page_index, "pageSize": page_size})


def test_e2e():
    print("\n--- B 端到端 ---", flush=True)
    status, payload = http("GET", "/admin/health", auth=False)
    check("服务可达 /admin/health", status == 200, status)
    if status != 200:
        print("服务未启动，跳过端到端", flush=True)
        return

    def write(name, total):
        TMP_NAMES.append(name)
        content = {
            "Status": "200", "Message": "查询成功",
            "Paging": {"PageSize": 10, "PageIndex": 1, "TotalRecords": total},
            "Result": {"VerifyResult": 1,
                       "Data": [{"Id": "C74001", "Liandate": "2026-08-10 00:00:00",
                                 "Anno": "(2026)川08执2468号",
                                 "Executegov": "四川省广元市中级人民法院",
                                 "Executestatus": "全部未履行",
                                 "Publicdate": "2026-08-12", "Amount": "980000"}]},
        }
        return admin_save(name, content)

    name = TMP_PREFIX + "declared41.json"
    status, body = write(name, 41)
    check("写入临时报文（TotalRecords=41）", status == 200 and (body or {}).get("Status") in ("200", 200),
          (status, body))
    reload_config()

    d = _list_call(name)
    pg = d.get("Paging") or {}
    check("报文写 41 → 接口返回 TotalRecords=41", pg.get("TotalRecords") == 41, pg)
    check("报文写 41 → 本页仍只返回 1 条", len((d.get("Result") or {}).get("Data") or []) == 1,
          (d.get("Result") or {}).get("Data"))

    d = _list_call(name, page_size=3)
    pg = d.get("Paging") or {}
    check("pageSize=3 → PageSize 跟随请求", pg.get("PageSize") == 3, pg)
    check("pageSize=3 → 总数仍为 41", pg.get("TotalRecords") == 41, pg)

    d = _list_call(name, page_index=5)
    pg = d.get("Paging") or {}
    check("pageIndex=5 → 返回空页", len((d.get("Result") or {}).get("Data") or []) == 0,
          (d.get("Result") or {}).get("Data"))
    check("pageIndex=5 → 总数仍为 41", pg.get("TotalRecords") == 41, pg)

    # 写小了 → 回退数组长度
    name_small = TMP_PREFIX + "declared0.json"
    status, _body = write(name_small, 0)
    check("写入临时报文（TotalRecords=0）", status == 200, status)
    reload_config()
    d = _list_call(name_small)
    check("报文写 0 → 回退为实际 1 条", (d.get("Paging") or {}).get("TotalRecords") == 1, d.get("Paging"))

    # 字符串数字 → 仍识别
    name_str = TMP_PREFIX + "declaredstr.json"
    status, _body = write(name_str, "41")
    check("写入临时报文（TotalRecords=\"41\"）", status == 200, status)
    reload_config()
    d = _list_call(name_str)
    check("字符串 \"41\" → 识别为 41", (d.get("Paging") or {}).get("TotalRecords") == 41, d.get("Paging"))

    # 清理后再调，不应再命中 41
    cleanup()
    d = _list_call(name)
    check("临时报文清理后不再命中声明值",
          (d.get("Paging") or {}).get("TotalRecords") != 41, d.get("Paging"))

    # 既有形态不回归
    d = api_get(ARRAY_PATH, {"searchKey": "企查查", "pageIndex": 1, "pageSize": 2})
    pg = d.get("Paging") or {}
    check("732 裸数组 → 总数按数组长度 6", pg.get("TotalRecords") == 6, pg)
    check("732 裸数组 → 本页 2 条", len(d.get("Result") or []) == 2, len(d.get("Result") or []))

    d = api_get(FIXED_PATH, {"searchKey": "企查查", "pageSize": 999})
    pg = d.get("Paging") or {}
    check("886 fixedSize → PageSize 钳到 5", pg.get("PageSize") == 5, pg)

    d = api_get("/ECIV4/GetBasicDetailsByName", {"keyword": "北京小桔科技"})
    check("410 对象形态 → 不产生 Paging", d.get("Paging") is None, d.get("Paging"))
    check("410 对象形态 → Result 为对象", isinstance(d.get("Result"), dict), type(d.get("Result")))


def main():
    try:
        test_units()
        test_e2e()
    finally:
        cleanup()
    print("\n结果: %d 通过, %d 失败" % (passed, failed), flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
