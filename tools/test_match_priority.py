# -*- coding: utf-8 -*-
"""匹配字段优先级（matchFields）回归测试。

背景：董监高类接口同时接收 searchKey 与 personName。searchKey 只用于定位企业，
personName 才用于定位自然人（人员没有证件号，必须靠所属企业 + 姓名锁定）。
原实现只认 api.match（searchKey），personName 完全不参与匹配。

规则（matchFields）：
  - 按配置顺序取「第一个有值的字段」作为本次匹配的唯一依据
  - personName 有值时只按它匹配；未命中返回 _default，不回退 searchKey 串数据
  - personName 缺省/空白时自动走 searchKey，旧用法不受影响
  - matchFields 为空时退化为 [match]，与旧配置完全一致
  - minMatchLength 校验作用在实际匹配字段上

覆盖：
  A 单元级：ApiDef 解析、_pick_match_field 优先级、_validate_match 校验对象
  B 端到端：764 同一 searchKey 换 personName 返回不同报文 / 未命中走 _default /
            personName 空走 searchKey / 参数长度校验；732 旧接口不回归

用法：先启动服务，再执行
    python3 tools/test_match_priority.py
    QCCMOCK_PORT=8088 python3 tools/test_match_priority.py
"""
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE_DIR, "src"))

from qccmock import engine as engine_mod          # noqa: E402
from qccmock import rules as rules_mod            # noqa: E402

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

for _k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(_k, None)
os.environ["no_proxy"] = "*"
os.environ["NO_PROXY"] = "*"
urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))

LIST_PATH = "/PersonSXCheck/GetList"     # 764 失信被执行核查【董监高】
ARRAY_PATH = "/ECIEmployee/GetList"      # 732 未配 matchFields，用于回归
CODE = "91500100MA5B21030X"

passed = failed = 0


def check(name, cond, extra=""):
    global passed, failed
    if cond:
        passed += 1
        print("OK   " + name, flush=True)
    else:
        failed += 1
        print("FAIL " + name + ("  <- " + str(extra) if extra else ""), flush=True)


def http(method, path, auth=True, raw=False):
    headers = {"Authorization": "Basic " + AUTH} if auth else {}
    r = urllib.request.Request(BASE + path, headers=headers, method=method)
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


def last_call():
    status, d = http("GET", "/admin/calls")
    if status != 200:
        return {}
    calls = ((d.get("Result") or {}).get("calls") or [])
    return calls[0] if calls else {}


def call_with_hit(params):
    """调用接口并取回该次调用的命中文案（按 matchedValue 对齐，避免读到上一条）。"""
    d = api_get(LIST_PATH, params)
    want = str(params.get("personName") or "").strip() or str(params.get("searchKey") or "").strip()
    for _ in range(20):
        time.sleep(0.03)
        call = last_call()
        if str(call.get("matchedValue") or "") == want:
            return d, str(call.get("ruleHit") or "")
    return d, ""


# --------------------------------------------------------------- A 单元级
def new_api(**over):
    raw = {"name": "失信被执行核查【董监高】", "path": "/PersonSXCheck/GetList",
           "match": "searchKey", "minMatchLength": 2,
           "matchFields": ["personName", "searchKey"]}
    raw.update(over)
    return rules_mod.ApiDef("764", raw)


def test_units():
    print("\n--- A 单元级 ---", flush=True)
    eng = engine_mod.MockEngine
    obj = object.__new__(engine_mod.MockEngine)   # 绕过 __init__，不加载配置
    obj.config = {}
    pick = eng._pick_match_field
    validate = obj._validate_match

    api = new_api()
    check("ApiDef 解析 matchFields", api.match_fields == ["personName", "searchKey"], api.match_fields)

    old = rules_mod.ApiDef("732", {"path": "/ECIEmployee/GetList", "match": "searchKey"})
    check("未配 matchFields 时为空列表", old.match_fields == [], old.match_fields)

    field, value = pick(None, api, {"personName": "赵六", "searchKey": "某企业"})
    check("两参都有 → personName 优先", (field, value) == ("personName", "赵六"), (field, value))

    field, value = pick(None, api, {"searchKey": "某企业"})
    check("只传 searchKey → 走 searchKey", (field, value) == ("searchKey", "某企业"), (field, value))

    field, value = pick(None, api, {"personName": "  ", "searchKey": "某企业"})
    check("personName 空白 → 走 searchKey", (field, value) == ("searchKey", "某企业"), (field, value))

    field, value = pick(None, api, {"personName": "赵六", "searchKey": ""})
    check("searchKey 为空不影响 personName", (field, value) == ("personName", "赵六"), (field, value))

    field, value = pick(None, api, {})
    check("两参都为空 → 回落主字段 searchKey", (field, value) == ("searchKey", ""), (field, value))

    field, value = pick(None, old, {"searchKey": "某企业"})
    check("旧接口行为不变（match=searchKey）", (field, value) == ("searchKey", "某企业"), (field, value))

    ok, err, detail = validate(api, {"personName": "赵", "searchKey": "很长的企业名"})
    check("长度校验作用于 personName（单字被拒）",
          ok is False and err == "paramTooShort" and "personName" in str(detail), (ok, err, detail))

    ok, err, detail = validate(api, {"personName": "赵六", "searchKey": "很长的企业名"})
    check("personName 长度达标 → 通过", ok is True, (ok, err, detail))

    ok, err, detail = validate(api, {"searchKey": "某"})
    check("personName 缺省时校验 searchKey（单字被拒）",
          ok is False and "searchKey" in str(detail), (ok, err, detail))

    old_short = rules_mod.ApiDef("X", {"path": "/x", "match": "searchKey", "minMatchLength": 2})
    ok, err, _detail = validate(old_short, {"searchKey": "某"})
    check("旧接口长度校验行为不变", ok is False, (ok, err))

    # matchJsonPath 仍只在命中主字段时生效
    japi = rules_mod.ApiDef("PEOPLE", {"path": "/people", "match": "query",
                                       "matchJsonPath": "name",
                                       "matchFields": ["personName", "query"]})
    val = obj._extract_match_value(japi, {"personName": "张三", "query": '{"name":"李四"}'})
    check("matchFields 命中副字段时不套用 matchJsonPath", val == "张三", val)
    val = obj._extract_match_value(japi, {"query": '{"name":"李四"}'})
    check("命中主字段 query 时仍解析 matchJsonPath", val == "李四", val)


# ------------------------------------------------------------- B 端到端
def data_of(d):
    return ((d.get("Result") or {}).get("Data") or []) if isinstance(d.get("Result"), dict) else []


def test_e2e():
    print("\n--- B 端到端 ---", flush=True)
    status, _ = http("GET", "/admin/health", auth=False)
    check("服务可达 /admin/health", status == 200, status)
    if status != 200:
        print("服务未启动，跳过端到端", flush=True)
        return

    # 同一 searchKey，换 personName 应返回不同人的报文
    d1, h1 = call_with_hit({"searchKey": CODE, "personName": "赵六"})
    d2, h2 = call_with_hit({"searchKey": CODE, "personName": "郑启明"})
    c1, c2 = data_of(d1), data_of(d2)
    check("赵六：命中本人报文", len(c1) == 1, c1)
    check("郑启明：命中本人报文", len(c2) == 1, c2)
    check("同一企业换人 → 返回不同报文",
          bool(c1) and bool(c2) and c1[0].get("Id") != c2[0].get("Id"),
          (c1[0].get("Id") if c1 else None, c2[0].get("Id") if c2 else None))
    check("命中文案标注 personName 字段", "personName=赵六" in h1, h1)
    check("换人后命中文案随之变化", "郑启明" in h2 and "赵六" not in h2, h2)

    # personName 未命中 → _default，不回退 searchKey
    d3, h3 = call_with_hit({"searchKey": CODE, "personName": "王五"})
    check("personName 无报文 → 走 _default（未命中）", "未命中场景(personName=王五)" in h3, h3)
    check("未命中时不回退 searchKey（未命中企业信用代码报文）",
          "91500100MA5B21030X" not in h3, h3)
    check("_default 有返回内容而非空", isinstance(d3.get("Result"), dict), type(d3.get("Result")))

    # personName 空 → 走 searchKey
    _d4, h4 = call_with_hit({"searchKey": CODE, "personName": ""})
    check("personName 空 → 命中 searchKey 对应报文",
          "searchKey=" + CODE in h4 and "91500100MA5B21030X" in h4, h4)

    # 只传 searchKey
    _d5, h5 = call_with_hit({"searchKey": CODE})
    check("只传 searchKey → 命中企业报文", "searchKey=" + CODE in h5, h5)

    # 长度校验作用在 personName
    d6 = api_get(LIST_PATH, {"searchKey": CODE, "personName": "赵"})
    check("personName 单字 → 参数长度错误 213", str(d6.get("Status")) == "213", d6.get("Status"))
    check("错误提示指向 personName", "personName" in str(d6.get("Message") or "") or
          "长度不能小于2" in str(d6.get("Message") or ""), d6.get("Message"))

    # 未配置 matchFields 的接口不回归
    d7 = api_get(ARRAY_PATH, {"searchKey": "企查查", "pageSize": 2})
    check("732 旧接口分页正常", (d7.get("Paging") or {}).get("TotalRecords") == 6, d7.get("Paging"))
    check("732 旧接口本页 2 条", len(d7.get("Result") or []) == 2, len(d7.get("Result") or []))

    # 调用记录回显实际命中的报文文件名（管理后台「命中文件」列的数据源）
    call_with_hit({"searchKey": CODE, "personName": "赵六"})
    lc1 = last_call()
    check("调用记录带命中文件名", lc1.get("matchedFile") == "赵六.json", lc1.get("matchedFile"))
    call_with_hit({"searchKey": CODE, "personName": "王五"})
    lc2 = last_call()
    check("兜底时命中文件为 _default.json", lc2.get("matchedFile") == "_default.json",
          lc2.get("matchedFile"))
    call_with_hit({"searchKey": CODE})
    lc3 = last_call()
    check("企业报文命中文件名正确", lc3.get("matchedFile") == CODE + ".json",
          lc3.get("matchedFile"))


def main():
    test_units()
    test_e2e()
    print("\n结果: %d 通过, %d 失败" % (passed, failed), flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
