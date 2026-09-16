# -*- coding: utf-8 -*-
"""全量接口冒烟测试：遍历 config/sources/*.json 中每个数据源的每个接口各发一次请求。

校验项（按数据源 envelope 区分）：
  - qcc 信封：HTTP 200 + 报文含 Status/Message/OrderNumber + Status == 200
  - raw 信封：HTTP 200 + 返回原始 JSON（dict，含 success 字段）

鉴权按数据源 auth.type 自适应：
  - qcc  ：MD5(key+Timespan+SecretKey) 签名
  - header：静态请求头（如 shesu-auth）
  - none  ：无附加鉴权

用法：先启动服务，再执行 `python3 tools/smoke_all.py`
"""

from __future__ import print_function, unicode_literals

import glob
import hashlib
import json
import os
import ssl
import sys
import time

try:
    from urllib.request import Request, urlopen, build_opener, ProxyHandler, HTTPSHandler
    from urllib.parse import urlencode
except ImportError:                                     # Python 2
    from urllib2 import Request, urlopen, build_opener, ProxyHandler, HTTPSHandler  # noqa
    from urllib import urlencode                        # noqa

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_json(path):
    with open(path, "r") as fp:
        return json.loads(fp.read())


def sign(app_key, secret):
    ts = str(int(time.time()))
    token = hashlib.md5((app_key + ts + secret).encode("utf-8")).hexdigest().upper()
    return token, ts


def dig(obj, dotted):
    for key in [k for k in str(dotted or "").split(".") if k]:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(key)
    return obj


def build_auth(source, api):
    """为某个数据源 + 接口构造 (query_params, headers)。"""
    auth = source.get("auth") or {}
    atype = (auth.get("type") or "none").lower()
    creds = auth.get("credentials") or []
    qp, hd = {}, {}
    if atype == "qcc":
        c = creds[0] if creds else {}
        app_key = c.get("appKey", "")
        secret = c.get("secretKey", "")
        token, ts = sign(app_key, secret)
        key_param = auth.get("keyParam", "key")
        qp[key_param] = app_key
        if (auth.get("tokenLocation") or "header") == "query":
            qp[auth.get("timespanHeader", "Timespan")] = ts
            qp[auth.get("tokenHeader", "Token")] = token
        else:
            hd[auth.get("timespanHeader", "Timespan")] = ts
            hd[auth.get("tokenHeader", "Token")] = token
    elif atype == "header":
        c = creds[0] if creds else {}
        value = json.dumps({auth.get("uidKey", "uid"): c.get("uid", ""),
                            auth.get("pwdKey", "pwd"): c.get("pwd", "")},
                           ensure_ascii=False)
        hd[auth.get("headerName", "Authorization")] = value
    # none：无需附加
    return qp, hd


def main():
    server_conf = load_json(os.path.join(BASE_DIR, "config", "server.json"))
    srv = server_conf.get("server") or {}
    host = "127.0.0.1"
    port = srv.get("port", 8443)
    scheme = "https" if srv.get("https", True) else "http"
    context_path = (srv.get("contextPath") or "").rstrip("/")

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    # 绕过本机透明代理（环境可能注入 HTTP_PROXY），直连 Mock 服务
    if scheme == "https":
        opener = build_opener(ProxyHandler({}), HTTPSHandler(context=ctx))
    else:
        opener = build_opener(ProxyHandler({}))

    sources_dir = (server_conf.get("mock") or {}).get("sourcesDir", "config/sources")
    sources_glob = os.path.join(BASE_DIR, sources_dir, "*.json")
    source_files = sorted(glob.glob(sources_glob))

    passed, failed = 0, []
    total = 0
    for sf in source_files:
        if os.path.basename(sf).startswith("_"):
            continue
        source = load_json(sf)
        if not source.get("code"):
            continue
        base_path = (source.get("basePath") or "").rstrip("/")
        envelope = (source.get("envelope") or "qcc").lower()
        apis = source.get("apis") or {}
        for code in sorted([c for c in apis.keys() if not str(c).startswith("_")]):
            total += 1
            api = apis[code]
            path = (base_path + (api.get("path") or "")) or "/"
            match = api.get("match", "keyword")
            match_json_path = api.get("matchJsonPath") or ""
            # 匹配值：raw 信封且含 JSON 路径时，构造带对应字段的 JSON；qcc 用「企查查」命中示例
            if match_json_path:
                leaf = str(match_json_path).split(".")[-1]
                value = json.dumps({leaf: "冒烟测试默认机构"}, ensure_ascii=False)
            elif envelope == "qcc":
                value = "企查查"
            else:
                value = "冒烟测试"
            params = {match: value}

            paging = api.get("paging") or {}
            page_size = 2
            if paging and not (isinstance(paging, dict) and paging.get("fixedSize")):
                params["pageIndex"] = "1"
                if (isinstance(paging, dict) and paging.get("acceptPageSizeParam", True)) \
                        or not isinstance(paging, dict):
                    params["pageSize"] = str(page_size)

            auth_qp, auth_hd = build_auth(source, api)
            params.update(auth_qp)

            url = "%s://%s:%s%s%s?%s" % (scheme, host, port, context_path, path, urlencode(params))
            req = Request(url, headers=auth_hd)
            label = "[%s/%s] %s" % (source.get("code", "?"), code, api.get("name", ""))
            try:
                resp = opener.open(req, timeout=20)
                body = resp.read().decode("utf-8")
                if resp.getcode() != 200:
                    failed.append((label, "HTTP %s" % resp.getcode()))
                    continue
                data = json.loads(body)
            except Exception as exc:
                failed.append((label, "请求异常: %s" % exc))
                continue

            problems = []
            if envelope == "qcc":
                for field in ("Status", "Message", "OrderNumber"):
                    if field not in data:
                        problems.append("缺少 %s" % field)
                if data.get("Status") != "200":
                    problems.append("Status=%s" % data.get("Status"))
                prefix = api.get("orderPrefix", "")
                if prefix and not str(data.get("OrderNumber", "")).startswith(prefix):
                    problems.append("OrderNumber 前缀异常: %s" % data.get("OrderNumber"))
                if paging:
                    pg = data.get("Paging")
                    if not isinstance(pg, dict):
                        problems.append("分页接口缺少 Paging")
                    else:
                        for field in ("PageSize", "PageIndex", "TotalRecords"):
                            if field not in pg:
                                problems.append("Paging 缺少 %s" % field)
                        expect = (paging.get("fixedSize") if isinstance(paging, dict) else None) or page_size
                        items = data.get("Result")
                        if isinstance(paging, dict) and paging.get("listKey"):
                            items = dig(data.get("Result"), paging["listKey"])
                        if isinstance(items, list) and len(items) > expect:
                            problems.append("返回 %d 条 > pageSize %d" % (len(items), expect))
            else:  # raw 信封
                if not isinstance(data, dict):
                    problems.append("raw 信封应返回原始 JSON 对象")
                elif "success" not in data and "code" not in data:
                    problems.append("raw 响应缺少 success/code 字段")

            if problems:
                failed.append((label, "; ".join(problems)))
            else:
                passed += 1

    print("=" * 70)
    print("全量冒烟测试：%d/%d 通过" % (passed, total))
    if failed:
        print("-" * 70)
        for label, reason in failed:
            print("  FAIL %-48s %s" % (label, reason))
    print("=" * 70)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
