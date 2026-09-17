# -*- coding: utf-8 -*-
"""报文批量导入（本地文件夹 → responses 目录）回归测试。

覆盖：
  - 预演（只读）：新增 / 覆盖 / 无变化 / 跳过统计与原因
  - 覆盖策略：overwrite / addonly / mirror（镜像删除需确认标识）
  - 三种范围解析：全部数据源 / 指定数据源 / 指定接口，以及 responses/ 前缀剥离
  - 执行导入、备份清单、一键回滚（新增移除 / 覆盖还原 / 删除还原）
  - 安全边界：路径穿越、隐藏文件、非 .json、坏 JSON、单文件与单次数量上限、
              接口编号越权（../..）、非 POST、未授权、超大请求体 413
  - 未注册接口目录自动创建并给出警告

隔离性：写入的测试报文全部落在 responses/<源>/__batchtest/ 这个专用接口目录里，
结束时清理；同时校验真实报文文件（2003 的腾达牧业报文）哈希前后一致，确保零污染。

用法：先启动服务，再执行  python3 tools/test_batch_import.py
"""
import base64
import hashlib
import json
import os
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_SRV_CONF = json.load(open(os.path.join(BASE, "config", "server.json")))
_SRV = _SRV_CONF.get("server") or {}
_ADMIN = _SRV.get("adminAuth") or {}
HOST = "127.0.0.1"
# 端口优先取环境变量 QCCMOCK_PORT（与服务端同一规则），便于对着非默认端口的实例跑
PORT = int(os.environ.get("QCCMOCK_PORT") or _SRV.get("port", 8087))
URL = "http://%s:%d" % (HOST, PORT)
USER = os.environ.get("QCCMOCK_ADMIN_USER") or _ADMIN.get("username") or "admin"
PWD = os.environ.get("QCCMOCK_ADMIN_PASSWORD") or _ADMIN.get("password") or "123456"
AUTH = base64.b64encode(("%s:%s" % (USER, PWD)).encode("utf-8")).decode("ascii")

SOURCE = "qcc"
TEST_API = "__batchtest"                 # 专用接口目录，避免碰真实报文
TEST_A = "__batchtest_A.json"
TEST_B = "__batchtest_B.json"
API_DIR = os.path.join(BASE, "responses", SOURCE, TEST_API)
REAL_API_DIR = os.path.join(BASE, "responses", SOURCE, "2003")
REAL_NAME = "重庆腾达牧业股份有限公司9150022574287927X3.json"

passed = failed = 0


def check(name, cond, extra=""):
    global passed, failed
    if cond:
        passed += 1
        print("OK   " + name, flush=True)
    else:
        failed += 1
        print("FAIL " + name + ("  <- " + str(extra) if extra else ""), flush=True)


def call(path, method="GET", body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(URL + path, method=method, data=data)
    req.add_header("Authorization", "Basic " + AUTH)
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            return exc.code, json.loads(raw)
        except ValueError:
            return exc.code, {"raw": raw}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fp:
        h.update(fp.read())
    return h.hexdigest()


def cleanup():
    """删除专用测试目录（只删自己创建的内容）。"""
    if os.path.isdir(API_DIR):
        for fn in sorted(os.listdir(API_DIR)):
            try:
                os.remove(os.path.join(API_DIR, fn))
            except OSError:
                pass
        try:
            os.rmdir(API_DIR)
        except OSError:
            pass


def f(path, content):
    return {"path": path, "size": len(content.encode("utf-8")), "content": content}


def plan(scope, policy, files, source=SOURCE, api=TEST_API):
    return call("/admin/api/batch/plan", "POST",
                {"scope": scope, "source": source, "api": api, "policy": policy, "files": files})


def apply_(scope, policy, files, source=SOURCE, api=TEST_API, mirror_confirm=None, confirm=True):
    body = {"scope": scope, "source": source, "api": api, "policy": policy,
            "confirm": confirm, "files": files}
    if mirror_confirm is not None:
        body["mirrorConfirm"] = mirror_confirm
    return call("/admin/api/batch/apply", "POST", body)


content_a = json.dumps({"Status": "200", "Message": "批量导入测试-A", "Result": {"KeyNo": "A"}},
                       ensure_ascii=False, indent=2)
content_a2 = json.dumps({"Status": "200", "Message": "批量导入测试-A-改", "Result": {"KeyNo": "A2"}},
                        ensure_ascii=False, indent=2)
content_b = json.dumps({"Status": "200", "Message": "批量导入测试-B", "Result": {"KeyNo": "B"}},
                       ensure_ascii=False, indent=2)

print("目标服务: %s（数据源 %s，测试目录 responses/%s/%s/）" % (URL, SOURCE, SOURCE, TEST_API))
cleanup()
real_hash_before = sha256(os.path.join(REAL_API_DIR, REAL_NAME)) if os.path.isfile(
    os.path.join(REAL_API_DIR, REAL_NAME)) else ""

try:
    # ------------------------------------------------------------ 1) 预演（只读）
    st, resp = plan("api", "overwrite", [f(TEST_API + "/" + TEST_A, content_a)])
    summ = (resp.get("Result") or {}).get("summary") or {}
    check("1-1 新文件预演为「新增」", resp.get("Status") == "200" and summ.get("new") == 1, summ)
    check("1-2 预演不落盘", not os.path.isfile(os.path.join(API_DIR, TEST_A)))

    st, resp = plan("api", "overwrite", [
        f(TEST_API + "/" + TEST_A, content_a),
        f(TEST_API + "/._hidden.json", "{}"),
        f(TEST_API + "/readme.txt", "hi"),
        f(TEST_API + "/bad.json", "{oops}"),
        f(TEST_API + "/../evil.json", "{}"),
        f(TEST_API + "/" + TEST_B, content_b),
    ])
    plan_res = resp.get("Result") or {}
    summ = plan_res.get("summary") or {}
    reasons = " | ".join(s.get("reason", "") for s in plan_res.get("skipped") or [])
    check("1-3 统计新增 2、拒绝 4", summ.get("new") == 2 and summ.get("rejected") == 4, summ)
    check("1-4 跳过隐藏文件", "隐藏文件" in reasons, reasons)
    check("1-5 跳过非 .json", "非 .json" in reasons, reasons)
    check("1-6 跳过非法 JSON", "合法 JSON" in reasons, reasons)
    check("1-7 拒绝路径穿越", ".." in reasons, reasons)

    # 真实报文只做只读预演（内容一致 → 无变化）
    if real_hash_before:
        with open(os.path.join(REAL_API_DIR, REAL_NAME), "r", encoding="utf-8") as fp:
            real_text = fp.read()
        st, resp = plan("api", "overwrite", [f("2003/" + REAL_NAME, real_text)], api="2003")
        summ = (resp.get("Result") or {}).get("summary") or {}
        check("1-8 真实报文内容一致 → 无变化（只读）", summ.get("same") == 1, summ)

    # ------------------------------------------------------------ 2) 覆盖策略
    st, resp = plan("api", "addonly", [f(TEST_API + "/" + TEST_A, content_a)])
    check("2-1 仅新增策略：目标不存在时仍为新增",
          ((resp.get("Result") or {}).get("summary") or {}).get("new") == 1)

    # ------------------------------------------------------------ 3) 范围解析（只读）
    st, resp = plan("all", "overwrite", [f("%s/%s/%s" % (SOURCE, TEST_API, TEST_A), content_a)])
    check("3-1 全部数据源：按 <源>/<接口>/<文件> 解析",
          ((resp.get("Result") or {}).get("summary") or {}).get("new") == 1)
    st, resp = plan("all", "overwrite", [f("responses/%s/%s/%s" % (SOURCE, TEST_API, TEST_A), content_a)])
    check("3-2 自动剥离 responses/ 前缀",
          ((resp.get("Result") or {}).get("summary") or {}).get("new") == 1)
    st, resp = plan("all", "overwrite", [f("flat.json", content_a)])
    check("3-3 层级不足被拒",
          ((resp.get("Result") or {}).get("summary") or {}).get("rejected") == 1)
    st, resp = plan("source", "overwrite", [f(TEST_API + "/" + TEST_A, content_a)])
    check("3-4 指定数据源：按 <接口>/<文件> 解析",
          ((resp.get("Result") or {}).get("summary") or {}).get("new") == 1)
    st, resp = plan("api", "overwrite", [f(TEST_A, content_a)])
    check("3-5 指定接口：平铺文件名即可",
          ((resp.get("Result") or {}).get("summary") or {}).get("new") == 1)
    st, resp = plan("api", "overwrite", [f(TEST_A, content_a)], source="not_exist")
    check("3-6 未知数据源被拒",
          ((resp.get("Result") or {}).get("summary") or {}).get("rejected") == 1)

    # ------------------------------------------------------------ 4) 执行导入
    st, resp = apply_("api", "overwrite", [f(TEST_API + "/" + TEST_A, content_a)], confirm=False)
    check("4-1 缺少 confirm 时拒绝执行", resp.get("Status") == "400", resp.get("Message"))

    st, resp = apply_("api", "overwrite",
                      [f(TEST_API + "/" + TEST_A, content_a), f(TEST_API + "/" + TEST_B, content_b)])
    res = resp.get("Result") or {}
    check("4-2 执行导入写入 2 个文件", res.get("written") == 2, res)
    check("4-3 文件已落盘", os.path.isfile(os.path.join(API_DIR, TEST_A))
          and os.path.isfile(os.path.join(API_DIR, TEST_B)))
    backup_id = res.get("backupId") or ""
    check("4-4 返回 backupId 且备份清单存在",
          bool(backup_id) and os.path.isfile(os.path.join(BASE, "logs", "backup", backup_id, "manifest.json")),
          backup_id)
    st, resp = plan("api", "overwrite",
                    [f(TEST_API + "/" + TEST_A, content_a), f(TEST_API + "/" + TEST_B, content_b)])
    summ = (resp.get("Result") or {}).get("summary") or {}
    check("4-5 重复导入全部无变化（不重复写盘）",
          summ.get("new") == 0 and summ.get("overwrite") == 0 and summ.get("same") == 2, summ)

    # ------------------------------------------------------------ 5) 仅新增 / 覆盖
    st, resp = plan("api", "addonly", [f(TEST_API + "/" + TEST_A, content_a2)])
    summ = (resp.get("Result") or {}).get("summary") or {}
    check("5-1 仅新增策略：已存在文件被跳过", summ.get("skip") == 1 and summ.get("overwrite") == 0, summ)

    st, resp = apply_("api", "overwrite", [f(TEST_API + "/" + TEST_A, content_a2)])
    res = resp.get("Result") or {}
    bid_over = res.get("backupId") or ""
    check("5-2 覆盖已存在文件", res.get("written") == 1, res)
    with open(os.path.join(API_DIR, TEST_A), "r", encoding="utf-8") as fp:
        check("5-3 磁盘内容已更新", "批量导入测试-A-改" in fp.read())
    st, resp = call("/admin/api/batch/rollback?backupId=" + bid_over, "POST")
    res = resp.get("Result") or {}
    with open(os.path.join(API_DIR, TEST_A), "r", encoding="utf-8") as fp:
        restored = fp.read()
    check("5-4 回滚还原覆盖前内容", res.get("restored") == 1 and "A-改" not in restored, res)
    check("5-5 重复回滚被拒",
          call("/admin/api/batch/rollback?backupId=" + bid_over, "POST")[1].get("Status") == "400")

    # ------------------------------------------------------------ 6) 镜像同步
    st, resp = plan("api", "mirror", [f(TEST_API + "/" + TEST_A, content_a)])
    plan_res = resp.get("Result") or {}
    to_del = plan_res.get("toDelete") or []
    check("6-1 镜像预演列出待删除文件", len(to_del) == 1 and TEST_B in (to_del[0].get("rel") or ""), to_del)
    st, resp = apply_("api", "mirror", [f(TEST_API + "/" + TEST_A, content_a)])
    check("6-2 镜像未提供确认标识时拒绝", resp.get("Status") == "400", resp.get("Message"))
    st, resp = apply_("api", "mirror", [f(TEST_API + "/" + TEST_A, content_a)],
                      mirror_confirm="%s/%s" % (SOURCE, TEST_API))
    res = resp.get("Result") or {}
    bid_mirror = res.get("backupId") or ""
    check("6-3 确认标识正确时执行删除", res.get("deleted") == 1, res)
    check("6-4 目标文件已删除", not os.path.isfile(os.path.join(API_DIR, TEST_B)))
    st, resp = call("/admin/api/batch/rollback?backupId=" + bid_mirror, "POST")
    check("6-5 删除可回滚还原",
          (resp.get("Result") or {}).get("restored") == 1 and os.path.isfile(os.path.join(API_DIR, TEST_B)))

    # ------------------------------------------------------------ 7) 安全边界
    check("7-1 接口编号越权被拒（../..）",
          apply_("api", "overwrite", [f("x.json", content_a)], api="../../evil")[1].get("Status") == "400")
    check("7-2 接口编号越权（预演同样被拒）",
          plan("api", "overwrite", [f("x.json", content_a)], api="../../evil")[1].get("Status") == "400")
    check("7-3 非法 scope 被拒", plan("xx", "overwrite", [f("a.json", content_a)])[1].get("Status") == "400")
    check("7-4 非法 policy 被拒", plan("api", "xx", [f("a.json", content_a)])[1].get("Status") == "400")
    check("7-5 空 files 被拒", plan("api", "overwrite", [])[1].get("Status") == "400")
    big = [f(TEST_API + "/big%d.json" % i, "{}") for i in range(801)]
    check("7-6 单次超过 800 个文件被拒", plan("api", "overwrite", big)[1].get("Status") == "400")
    huge = "x" * (2 * 1024 * 1024 + 10)
    st, resp = plan("api", "overwrite", [f(TEST_API + "/huge.json", huge)])
    check("7-7 单文件超 2MB 被跳过",
          ((resp.get("Result") or {}).get("summary") or {}).get("rejected") == 1)
    check("7-8 非 POST 方法被拒", call("/admin/api/batch/plan", "GET")[0] == 405)
    check("7-9 非法 backupId 被拒",
          call("/admin/api/batch/rollback?backupId=" + urllib.parse.quote("../etc"), "POST")[1].get("Status") == "400")
    check("7-10 备份列表可读", isinstance(call("/admin/api/batch/backups")[1].get("Result"), list))

    # ------------------------------------------------------------ 8) 未注册接口自动创建
    # 用一个全新的文件名，确保会真正落盘（否则只会被判为「无变化」）
    fresh = {"path": TEST_API + "/__batchtest_C.json",
             "content": json.dumps({"Status": "200", "Message": "未注册接口测试"}, ensure_ascii=False),
             "size": 0}
    fresh["size"] = len(fresh["content"].encode("utf-8"))
    st, resp = apply_("source", "overwrite", [fresh])
    res = resp.get("Result") or {}
    check("8-1 未注册接口目录自动创建", res.get("written") == 1, res)
    check("8-2 返回未注册警告",
          any("未在注册表" in (w.get("reason") or "") for w in (res.get("warnings") or [])), res)

    # ------------------------------------------------------------ 9) 认证与请求体上限
    req = urllib.request.Request(URL + "/admin/api/batch/backups")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            unauth = r.status
    except urllib.error.HTTPError as exc:
        unauth = exc.code
    check("9-1 批量接口受登录保护（无凭据 401）", unauth == 401, unauth)

    try:
        sock = socket.create_connection((HOST, PORT), timeout=10)
        sock.sendall(("POST /admin/api/batch/plan HTTP/1.1\r\nHost: %s\r\n"
                      "Authorization: Basic %s\r\nContent-Type: application/json\r\n"
                      "Content-Length: 20000000\r\n\r\n" % (HOST, AUTH)).encode())
        first = sock.recv(200).decode("utf-8", "replace")
        sock.close()
        check("9-2 超大请求体返回 413", "413" in first.split("\r\n")[0], first.split("\r\n")[0])
    except Exception as exc:
        check("9-2 超大请求体返回 413", False, exc)

finally:
    cleanup()

# ---------------------------------------------------------------- 10) 零污染校验
if real_hash_before:
    after = sha256(os.path.join(REAL_API_DIR, REAL_NAME))
    check("10-1 真实报文未被改动（哈希一致）", after == real_hash_before)
check("10-2 测试目录已清理", not os.path.isdir(API_DIR))

print("\n结果: %d 通过 / %d 失败" % (passed, failed))
sys.exit(0 if failed == 0 else 1)
