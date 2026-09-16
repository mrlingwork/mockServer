# -*- coding: utf-8 -*-
"""
管理后台登录保护（HTTP Basic）回归测试。

覆盖：
  - 未带凭据访问 /admin/ui、/admin/api/* → 401 且带 WWW-Authenticate: Basic
  - 正确凭据 → 200；错误密码 / 错误用户名 → 401
  - /admin/health 免登录 → 200（探活/保活用）
  - 根路径 / → 302 跳转 /admin/ui（不跟随跳转）
  - 业务 Mock 接口不受管理认证影响 → 200

用法：先启动服务，再执行  python3 tools/test_admin_auth.py
凭据来源：config/server.json 的 server.adminAuth，可用 QCCMOCK_ADMIN_USER / QCCMOCK_ADMIN_PASSWORD 覆盖。
"""
import base64
import json
import os
import sys
import urllib.error
import urllib.request

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CONF = json.load(open(os.path.join(BASE_DIR, "config", "server.json"), encoding="utf-8"))
_SRV = _CONF.get("server") or {}
_AUTH = _SRV.get("adminAuth") or {}

HOST = os.environ.get("QCCMOCK_TEST_HOST", "127.0.0.1")
PORT = int(os.environ.get("QCCMOCK_PORT") or _SRV.get("port", 8087))
BASE = "http://%s:%s" % (HOST, PORT)

USER = os.environ.get("QCCMOCK_ADMIN_USER") or _AUTH.get("username") or "admin"
PWD = os.environ.get("QCCMOCK_ADMIN_PASSWORD")
if PWD is None:
    PWD = _AUTH.get("password") or "123456"
AUTH_ENABLED = bool(_AUTH.get("enabled", False)) and bool(_AUTH.get("username"))

# 业务接口示例（不依赖具体报文内容，未命中也会返回 200 + 业务状态）
BIZ_PATH = os.environ.get("QCCMOCK_TEST_BIZ_PATH",
                         "/CustomerDueDiligence/KYC?searchKey=9150022574287927X3")

passed = 0
failed = 0


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                      urllib.request.HTTPCookieProcessor())
_OPENER_NO_REDIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                                  _NoRedirect)


def call(path, user=None, pwd=None, follow=True):
    opener = _OPENER if follow else _OPENER_NO_REDIRECT
    req = urllib.request.Request(BASE + path)
    if user is not None:
        token = base64.b64encode(("%s:%s" % (user, pwd)).encode("utf-8")).decode("ascii")
        req.add_header("Authorization", "Basic " + token)
    try:
        with opener.open(req, timeout=15) as resp:
            return resp.status, dict(resp.headers), resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read().decode("utf-8", "replace")
    except Exception as exc:  # noqa
        return 0, {}, "EXC: %s" % exc


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print("  [PASS] %s" % name)
    else:
        failed += 1
        print("  [FAIL] %s%s" % (name, (" -> " + detail) if detail else ""))


def main():
    if not AUTH_ENABLED:
        print("注意：server.adminAuth.enabled=false，登录保护未开启，跳过认证断言。")

    print("== 管理后台登录保护 ==")
    if AUTH_ENABLED:
        status, headers, _ = call("/admin/ui")
        check("未带凭据 /admin/ui -> 401", status == 401, "status=%s" % status)
        check("401 带 WWW-Authenticate: Basic",
              "Basic" in (headers.get("WWW-Authenticate") or ""),
              headers.get("WWW-Authenticate") or "无该头")

        status, _, body = call("/admin/ui", USER, PWD)
        check("正确凭据 /admin/ui -> 200", status == 200, "status=%s" % status)
        check("管理页返回 HTML", "<!DOCTYPE html>" in body or "<html" in body.lower())

        status, _, _ = call("/admin/ui", USER, PWD + "-wrong")
        check("错误密码 -> 401", status == 401, "status=%s" % status)

        status, _, _ = call("/admin/ui", "not-exist-user", PWD)
        check("错误用户名 -> 401", status == 401, "status=%s" % status)

        status, _, _ = call("/admin/api/sources")
        check("未带凭据 /admin/api/sources -> 401", status == 401, "status=%s" % status)

        status, _, body = call("/admin/api/sources", USER, PWD)
        check("正确凭据 /admin/api/sources -> 200", status == 200, "status=%s" % status)

        status, _, _ = call("/admin/rules")
        check("未带凭据 /admin/rules -> 401", status == 401, "status=%s" % status)
    else:
        status, _, _ = call("/admin/ui")
        check("未启用保护时 /admin/ui -> 200", status == 200, "status=%s" % status)

    print("== 豁免与业务隔离 ==")
    status, _, body = call("/admin/health")
    check("/admin/health 免登录 -> 200", status == 200, "status=%s" % status)
    check("/admin/health 返回运行信息", "Status" in body)

    status, headers, _ = call("/", follow=False)
    check("根路径 / -> 302", status == 302, "status=%s" % status)
    check("根路径跳转指向 /admin/ui",
          (headers.get("Location") or "").endswith("/admin/ui"),
          headers.get("Location") or "无 Location")

    status, _, _ = call(BIZ_PATH)
    check("业务接口无需管理凭据 -> 200", status == 200, "status=%s" % status)

    print()
    print("=" * 41)
    print("管理认证测试：PASS=%d  FAIL=%d" % (passed, failed))
    print("=" * 41)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
