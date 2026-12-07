# -*- coding: utf-8 -*-
"""
HTTP(S) 服务器与请求处理器。

- 支持 HTTPS（自签名证书，可自定义替换）与降级为 HTTP 的调试模式
- 支持 GET / POST（POST 兼容 form 与 JSON body，参数与 Query 合并）
- 内置管理接口：健康检查、配置重载、规则概览、签名生成
"""

from __future__ import unicode_literals

import base64
import hmac
import json
import os
import socket
import ssl
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs, quote, unquote, urlparse

from . import admin_ui
from . import auth as auth_mod
from . import calllog as calllog_mod
from . import logger
from . import response as resp

SERVER_BANNER = "QCC-Mock/1.0"


class ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    """多线程 HTTP 服务器（兼容 Python 3.6，不依赖 ThreadingHTTPServer）。"""

    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        text = str(exc)
        # 常见噪音：以 http:// 访问 https 端口、客户端提前断开
        if isinstance(exc, ssl.SSLError) or "SSL" in text or isinstance(exc, (ConnectionResetError, BrokenPipeError)):
            logger.debug("连接异常(已忽略) %s: %s", client_address, text)
            return
        logger.warn("处理请求异常 %s: %s", client_address, text)


class MockHTTPRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = SERVER_BANNER
    sys_version = ""

    # 由 create_server 注入
    engine = None
    config = None
    registry_manager = None
    authenticator = None
    call_log = None

    # 请求体上限（含批量导入的整目录报文），超出直接 413
    MAX_REQUEST_BODY = 16 * 1024 * 1024

    # ---------------------------------------------------------- 基础工具
    def log_message(self, fmt, *args):  # 屏蔽默认访问日志，使用自定义结构化日志
        logger.debug("http: " + fmt, *args)

    def _context_path(self):
        ctx = ((self.config or {}).get("server") or {}).get("contextPath") or ""
        ctx = ctx.strip()
        if ctx and not ctx.startswith("/"):
            ctx = "/" + ctx
        if ctx.endswith("/"):
            ctx = ctx[:-1]
        return ctx

    def _admin_prefix(self):
        server_conf = (self.config or {}).get("server") or {}
        return server_conf.get("adminPrefix", "/admin")

    # ------------------------------------------------- 管理后台登录保护（Basic）
    def _admin_auth_config(self):
        """返回 (username, password, realm)；未启用或未配置用户名时返回 None。"""
        server_conf = (self.config or {}).get("server") or {}
        auth_conf = server_conf.get("adminAuth") or {}
        if not auth_conf.get("enabled", False):
            return None
        username = auth_conf.get("username") or ""
        if not username:
            return None
        return (
            str(username),
            str(auth_conf.get("password") or ""),
            str(auth_conf.get("realm") or "QCC Mock 管理后台"),
        )

    def _admin_auth_exempt(self, sub_path):
        """健康检查默认免登录：容器平台探活/保活工具无法携带凭据。"""
        server_conf = (self.config or {}).get("server") or {}
        auth_conf = server_conf.get("adminAuth") or {}
        if not auth_conf.get("exemptHealth", True):
            return False
        return sub_path == "/health"

    def _admin_auth_ok(self):
        """校验 Authorization: Basic 头；未启用登录保护时直接放行。"""
        conf = self._admin_auth_config()
        if conf is None:
            return True
        username, password, _realm = conf
        header = self.headers.get("Authorization") or ""
        if not header.lower().startswith("basic "):
            return False
        token = header.split(None, 1)[1].strip() if len(header.split(None, 1)) > 1 else ""
        try:
            raw = base64.b64decode(token, validate=True).decode("utf-8")
        except Exception:
            return False
        given_user, sep, given_pwd = raw.partition(":")
        if not sep:
            return False
        return (
            hmac.compare_digest(given_user, username)
            and hmac.compare_digest(given_pwd, password)
        )

    def _send_auth_challenge(self, with_body=True):
        """401 质询：浏览器会弹出原生登录框，curl 可用 -u 传凭据。"""
        conf = self._admin_auth_config()
        realm = conf[2] if conf else "QCC Mock Admin"
        # HTTP 头只允许 latin-1，realm 含中文会直接抛异常导致连接被断，这里统一降级为 ASCII
        try:
            realm.encode("latin-1")
        except UnicodeEncodeError:
            realm = realm.encode("ascii", "ignore").decode("ascii").strip() or "QCC Mock Admin"
        payload = {
            "Status": "401",
            "Message": "需要登录：请使用管理后台用户名/密码（HTTP Basic 认证）",
        }
        body = resp.dumps(payload).encode("utf-8")
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="%s", charset="UTF-8"' % realm)
        self.send_header("Content-Type", "application/json;charset=UTF-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if with_body:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                logger.debug("客户端提前断开连接")
        return body.decode("utf-8")

    @staticmethod
    def _to_int(value, default):
        try:
            text = str(value).strip()
            if text == "":
                return default
            return int(text)
        except (TypeError, ValueError):
            return default

    def _send_json(self, http_status, payload, pretty=False):
        body = resp.dumps(payload, pretty=pretty).encode("utf-8")
        self.send_response(http_status)
        self.send_header("Content-Type", "application/json;charset=UTF-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            logger.debug("客户端提前断开连接")
        return body.decode("utf-8")

    def _send_binary(self, http_status, filename, content_type, data):
        """发送二进制附件（用于报文下载）。文件名按 RFC 5987 编码以兼容中文。"""
        ascii_name = "".join(ch if 32 <= ord(ch) < 127 and ch not in '"\\' else "_" for ch in filename) or "download"
        self.send_response(http_status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header(
            "Content-Disposition",
            "attachment; filename=\"%s\"; filename*=UTF-8''%s" % (ascii_name, quote(filename)),
        )
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Expose-Headers", "Content-Disposition")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            logger.debug("客户端提前断开下载连接")
        return filename

    def _send_redirect(self, location, permanent=False, with_body=True):
        """302/301 跳转。with_body=False 用于 HEAD 请求（不写响应体）。"""
        body = (
            '<!doctype html><meta charset="utf-8">'
            '<meta http-equiv="refresh" content="0;url=%s">'
            '<title>跳转中…</title>'
            '<p>正在跳转到管理后台：<a href="%s">%s</a></p>' % (location, location, location)
        ).encode("utf-8")
        self.send_response(301 if permanent else 302)
        self.send_header("Location", location)
        self.send_header("Content-Type", "text/html;charset=UTF-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if with_body:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                logger.debug("客户端提前断开连接")

    def _send_empty(self, http_status):
        self.send_response(http_status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _read_body(self):
        length = self.headers.get("Content-Length")
        if not length:
            return b""
        try:
            size = int(length)
        except ValueError:
            return b""
        if size <= 0:
            return b""
        if size > self.MAX_REQUEST_BODY:
            # 超大请求体：不读取内容，交由 _handle 统一回复 413 并断开连接，
            # 避免 keep-alive 连接因残留 body 而错位。
            self._body_overflow = True
            return b""
        return self.rfile.read(size)

    @staticmethod
    def _flatten_qs(query_string):
        parsed = parse_qs(query_string, keep_blank_values=True, encoding="utf-8")
        return dict((k, v[0] if len(v) == 1 else v) for k, v in parsed.items())

    def _parse_params(self, query_string, raw_body):
        params = self._flatten_qs(query_string)
        body_params = None
        if raw_body:
            ctype = (self.headers.get("Content-Type") or "").lower()
            text = raw_body.decode("utf-8", "replace")
            try:
                if "application/json" in ctype:
                    body_params = json.loads(text)
                elif "application/x-www-form-urlencoded" in ctype:
                    body_params = self._flatten_qs(text)
                else:
                    body_params = json.loads(text)
            except Exception:
                body_params = {"_raw": text}
            if isinstance(body_params, dict):
                for key, value in body_params.items():
                    if key not in params:
                        params[key] = value
        return params, body_params

    def _headers_dict(self):
        return dict((k.lower(), v) for k, v in self.headers.items())

    # ------------------------------------------------------------ 入口
    def do_OPTIONS(self):
        self._send_json(200, {"Status": "200", "Message": "ok"})

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_PUT(self):
        self._handle("PUT")

    def do_DELETE(self):
        self._handle("DELETE")

    def do_PATCH(self):
        self._handle("PATCH")

    def do_HEAD(self):
        self._handle("HEAD")

    def _handle(self, method):
        started = time.time()
        request_id = uuid.uuid4().hex[:12]
        parsed = urlparse(self.path)
        raw_path = unquote(parsed.path)

        ctx = self._context_path()
        path = raw_path
        if ctx and path.startswith(ctx):
            path = path[len(ctx):] or "/"

        raw_body = self._read_body() if method in ("POST", "PUT", "DELETE", "PATCH") else b""
        if getattr(self, "_body_overflow", False):
            self._body_overflow = False
            self.close_connection = True
            self._send_json(413, {
                "Status": "413",
                "Message": "请求体过大（上限 %d MB），请分批上传" % (self.MAX_REQUEST_BODY // 1048576),
            })
            return
        params, body_params = self._parse_params(parsed.query, raw_body)
        headers = self._headers_dict()

        server_conf = self.config.get("server") or {}
        admin_prefix = self._admin_prefix()
        admin_enabled = server_conf.get("adminEnabled", True)

        # 浏览器只输入到「IP:端口」（即访问根路径）时，自动跳转到可视化管理后台。
        # 根路径未注册任何 Mock 接口，可安全占用；可用 server.rootRedirect=false 关闭。
        if (method in ("GET", "HEAD") and path == "/"
                and admin_enabled and server_conf.get("rootRedirect", True)):
            self._send_redirect(ctx + admin_prefix + "/ui", with_body=(method != "HEAD"))
            return
        # 浏览器会自动请求站点图标，直接 204 应答，避免污染调用记录与日志
        if method in ("GET", "HEAD") and path == "/favicon.ico":
            self._send_empty(204)
            return

        matched_prefix = None
        if admin_enabled and path.startswith(admin_prefix):
            matched_prefix = admin_prefix
        if matched_prefix:
            sub_path = path[len(matched_prefix):] or "/"
            # 管理后台登录保护：/admin/* 全部需 Basic 认证（健康检查默认豁免）
            if not self._admin_auth_exempt(sub_path) and not self._admin_auth_ok():
                self._send_auth_challenge(with_body=(method != "HEAD"))
                return
            body_text = raw_body.decode("utf-8", "replace") if raw_body else ""
            self._handle_admin(sub_path, params, request_id, body_text)
            return

        try:
            result = self.engine.handle(path, method, headers, params, body_params)
            body_text = self._send_json(result.http_status, result.payload)
            biz_status = result.payload.get("Status") if isinstance(result.payload, dict) else "-"
            if not str(biz_status).strip("-"):
                biz_status = "-"
            auth_summary = result.auth_summary
            rule_hit = result.rule_hit
            api_desc = result.api_desc
            source_code = result.source_code
            api_code = result.api_code
            matched_value = result.matched_value
            matched_file = result.matched_file or ""
            auth_ok = result.auth_ok
            http_status = result.http_status
        except Exception as exc:  # pragma: no cover
            logger.exception("请求处理异常: %s", exc)
            payload = resp.build_error((self.config.get("errorCode") or {}).get("serverError"))
            body_text = self._send_json(500, payload)
            biz_status = payload.get("Status")
            auth_summary = "未执行(服务端异常)"
            rule_hit = "-"
            api_desc = "-"
            source_code = "-"
            api_code = "-"
            matched_value = ""
            matched_file = ""
            auth_ok = False
            http_status = 500

        cost_ms = int((time.time() - started) * 1000)
        if self.call_log is not None:
            # 路径 URL 解码后显示，避免前端出现 %E4%BC%81 这类转义
            display_path = unquote(raw_path + (("?" + parsed.query) if parsed.query else ""))
            # 限制出参长度，防止内存占用过大（单条最大 50KB，超长标记截断）
            resp_text = body_text or ""
            max_resp = 50000
            if len(resp_text) > max_resp:
                resp_text = resp_text[:max_resp] + "\n...（响应报文已截断，超过 %d 字符）" % max_resp
            self.call_log.record({
                "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(started)),
                "costMs": cost_ms,
                "method": method,
                "path": display_path,
                "source": source_code,
                "apiCode": api_code,
                "httpStatus": http_status,
                "bizStatus": biz_status,
                "authOk": auth_ok,
                "authSummary": auth_summary,
                "matchedValue": matched_value,
                "matchedFile": matched_file,
                "ruleHit": rule_hit,
                "client": "%s:%s" % self.client_address[:2],
                "responseBody": resp_text,
            })

        logger.log_request({
            "requestId": request_id,
            "client": "%s:%s" % self.client_address[:2],
            "method": method,
            "path": raw_path + (("?" + parsed.query) if parsed.query else ""),
            "apiDesc": api_desc,
            "headers": {
                "Token": headers.get("token", ""),
                "Timespan": headers.get("timespan", ""),
                "Content-Type": headers.get("content-type", ""),
                "User-Agent": headers.get("user-agent", ""),
            },
            "query": params,
            "body": body_params,
            "authResult": auth_summary,
            "ruleHit": rule_hit,
            "httpStatus": getattr(self, "_last_status", "-"),
            "bizStatus": biz_status,
            "responseBody": body_text,
            "costMs": cost_ms,
        })

    def send_response(self, code, message=None):
        self._last_status = code
        BaseHTTPRequestHandler.send_response(self, code, message)

    # -------------------------------------------------------- 管理接口
    def _count_scenarios(self):
        """汇总各数据源各自的响应存储场景数，键为 '<source>/<apiCode>'。"""
        registry = self.registry_manager.registry
        counts = {}
        for src in registry.sources:
            try:
                c = src.response_store.count_scenarios(src.apis)
            except Exception:
                c = {}
            for api_code, n in c.items():
                counts["%s/%s" % (src.code, api_code)] = n
        return counts

    def _handle_download(self, params):
        """报文下载：单文件直接返回 JSON，接口/数据源/全量打包 zip。"""
        if self.command.upper() != "GET":
            self._send_json(405, {"Status": "405", "Message": "方法不允许，请用 GET"})
            return
        result = self.admin_ui.export_payload(
            params.get("scope") or "file",
            params.get("source") or "",
            params.get("api") or "",
            params.get("name") or "",
        )
        status = str(result.get("Status") or "")
        if status != "200":
            try:
                http_status = int(status)
            except ValueError:
                http_status = 400
            if not 400 <= http_status <= 599:
                http_status = 400
            self._send_json(http_status, {"Status": status, "Message": result.get("Message") or "下载失败"})
            return
        payload = result.get("Result") or {}
        self._send_binary(
            200,
            payload.get("filename") or "download.json",
            payload.get("contentType") or "application/octet-stream",
            payload.get("data") or b"",
        )

    def _handle_admin(self, sub_path, params, request_id, body_text=""):
        sub_path = sub_path.rstrip("/") or "/"
        if sub_path == "/ui":
            html = self.admin_ui.index_html()
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html;charset=UTF-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)
            return
        if sub_path == "/api/apis":
            source = params.get("source", "")
            self._send_json(200, self.admin_ui.list_apis(source), pretty=True)
            return
        if sub_path == "/api/files":
            source = params.get("source", "")
            self._send_json(200, self.admin_ui.list_files(source, params.get("api", "")), pretty=True)
            return
        if sub_path == "/api/file":
            source = params.get("source", "")
            api_code = params.get("api", "")
            name = params.get("name", "")
            method = self.command.upper()
            if method == "GET":
                self._send_json(200, self.admin_ui.read_file(source, api_code, name), pretty=True)
            elif method == "POST":
                self._send_json(200, self.admin_ui.save_file(source, api_code, name, body_text), pretty=True)
            elif method == "DELETE":
                self._send_json(200, self.admin_ui.delete_file(source, api_code, name), pretty=True)
            else:
                self._send_json(405, {"Status": "405", "Message": "方法不允许"})
            return
        if sub_path == "/api/file/rename":
            if self.command.upper() != "POST":
                self._send_json(405, {"Status": "405", "Message": "方法不允许，请用 POST"})
                return
            self._send_json(200, self.admin_ui.rename_file(
                params.get("source", ""), params.get("api", ""),
                params.get("old", ""), params.get("new", "")), pretty=True)
            return
        if sub_path == "/api/file/clone":
            if self.command.upper() != "POST":
                self._send_json(405, {"Status": "405", "Message": "方法不允许，请用 POST"})
                return
            self._send_json(200, self.admin_ui.clone_file(
                params.get("source", ""), params.get("api", ""),
                params.get("from", ""), params.get("to", "")), pretty=True)
            return
        if sub_path in ("/api/batch/plan", "/api/batch/apply"):
            if self.command.upper() != "POST":
                self._send_json(405, {"Status": "405", "Message": "方法不允许，请用 POST"})
                return
            payload = None
            if body_text:
                try:
                    payload = json.loads(body_text)
                except ValueError as exc:
                    self._send_json(200, self.admin_ui._error("请求体不是合法 JSON: %s" % exc))
                    return
            if not isinstance(payload, dict):
                self._send_json(200, self.admin_ui._error("请求体必须是 JSON 对象"))
                return
            scope = payload.get("scope") or "api"
            source = payload.get("source") or ""
            api_code = payload.get("api") or ""
            policy = payload.get("policy") or "overwrite"
            files = payload.get("files") or []
            if sub_path.endswith("/plan"):
                result = self.admin_ui.batch_plan(scope, source, api_code, policy, files)
            else:
                result = self.admin_ui.batch_apply(
                    scope, source, api_code, policy, files,
                    bool(payload.get("confirm")), payload.get("mirrorConfirm") or "")
            self._send_json(200, result)
            return
        if sub_path == "/api/batch/rollback":
            if self.command.upper() != "POST":
                self._send_json(405, {"Status": "405", "Message": "方法不允许，请用 POST"})
                return
            backup_id = params.get("backupId", "")
            if not backup_id and body_text:
                try:
                    backup_id = (json.loads(body_text) or {}).get("backupId", "")
                except ValueError:
                    backup_id = ""
            self._send_json(200, self.admin_ui.batch_rollback(backup_id))
            return
        if sub_path == "/api/batch/backups":
            self._send_json(200, self.admin_ui.list_backups())
            return
        if sub_path == "/api/stat":
            self._send_json(200, self.admin_ui.stat_file(
                params.get("source", ""), params.get("api", ""),
                params.get("name", "")), pretty=True)
            return
        if sub_path == "/api/download":
            self._handle_download(params)
            return
        if sub_path == "/api/preview":
            source = params.get("source", "")
            api_code = params.get("api", "")
            name = params.get("name", "")
            # 透传前端可能带的 pageIndex/pageSize 等参数用于分页预览
            preview_params = dict(params)
            preview_params.pop("api", None)
            preview_params.pop("name", None)
            preview_params.pop("source", None)
            self._send_json(200, self.admin_ui.preview(source, api_code, name, preview_params), pretty=True)
            return
        if sub_path == "/api/config":
            source = params.get("source", "")
            method = self.command.upper()
            if method == "GET":
                self._send_json(200, self.admin_ui.get_config(source), pretty=True)
            elif method in ("POST", "PUT"):
                self._send_json(200, self.admin_ui.save_config(source, body_text), pretty=True)
            else:
                self._send_json(405, {"Status": "405", "Message": "方法不允许"})
            return
        if sub_path == "/api/curl":
            api_code = params.get("api", "")
            name = params.get("name", "")
            source = params.get("source", "")
            self._send_json(200, self.admin_ui.gen_curl(source, api_code, name), pretty=True)
            return
        if sub_path == "/api/sources":
            self._send_json(200, self.admin_ui.list_sources(), pretty=True)
            return
        if sub_path == "/calls":
            source = params.get("source", "")
            biz_status = params.get("status", "")
            q = params.get("q", "")
            limit = self._to_int(params.get("limit", "200"), 200)
            records = self.call_log.query(source=source, biz_status=biz_status, q=q, limit=limit) \
                if self.call_log else []
            self._send_json(200, {
                "Status": "200",
                "Message": "查询成功",
                "Result": {
                    "total": len(records),
                    "maxlen": self.call_log.maxlen if self.call_log else 0,
                    "calls": records,
                },
            }, pretty=True)
            return
        if sub_path == "/calls/clear":
            if self.call_log:
                self.call_log.clear()
            self._send_json(200, {"Status": "200", "Message": "调用记录已清空"})
            return
        if sub_path in ("/", "/health"):
            server_conf = self.config.get("server") or {}
            started = getattr(self, "started_at", None) or 0
            self._send_json(200, {
                "Status": "200",
                "Message": "QCC Mock Server 运行中",
                "Result": {
                    "server": SERVER_BANNER,
                    "https": bool(server_conf.get("https", True)),
                    "port": server_conf.get("port"),
                    "pid": os.getpid(),
                    "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "startedAt": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(started)) if started else "",
                    "uptimeSeconds": int(time.time() - started) if started else 0,
                    "registry": {
                        "apiCount": len(self.registry_manager.registry.apis),
                        "loadedAt": self.registry_manager.registry.summary()["loadedAt"],
                    },
                },
            }, pretty=True)
            return
        if sub_path == "/reload":
            registry = self.registry_manager.reload()
            counts = self._count_scenarios()
            self._send_json(200, {
                "Status": "200",
                "Message": "配置已重新加载",
                "Result": registry.summary(counts),
            }, pretty=True)
            return
        if sub_path in ("/rules", "/apis"):
            registry = self.registry_manager.registry
            counts = self._count_scenarios()
            self._send_json(200, {
                "Status": "200",
                "Message": "查询成功",
                "Result": registry.summary(counts),
            }, pretty=True)
            return
        if sub_path == "/token":
            source_code = params.get("source") or ""
            src = self.registry_manager.registry.find_source(source_code) \
                if source_code else (self.registry_manager.registry.sources[0]
                                     if self.registry_manager.registry.sources else None)
            if src is None:
                self._send_json(200, {"Status": "113",
                                      "Message": "未找到数据源: %s" % (source_code or "(无)")})
                return
            timespan = params.get("timespan") or str(int(time.time()))
            app_key = params.get("key") or ""
            if app_key:
                # 单账号查询（兼容：用 qcc 签名算法；非 qcc 源用 header 头值展示）
                if src.signer.auth_type == "qcc":
                    secret = dict((c.get("appKey"), c.get("secretKey", ""))
                                  for c in src.auth_conf.get("credentials", [])
                                  if c.get("appKey")).get(app_key)
                    if secret is None:
                        self._send_json(200, {"Status": "101",
                                              "Message": "【无效请求】当前的KEY无效或者还未生效中",
                                              "Result": None})
                        return
                    self._send_json(200, {
                        "Status": "200", "Message": "查询成功",
                        "Result": {
                            "key": app_key, "Timespan": timespan,
                            "Token": auth_mod.make_token(app_key, timespan, secret),
                            "algorithm": "MD5(key + Timespan + SecretKey).toUpperCase()",
                        },
                    }, pretty=True)
                    return
                # header / none 类型：直接返回该账号的请求头值
                for c in src.auth_conf.get("credentials", []):
                    if c.get("uid") == app_key:
                        import json as _json
                        value = _json.dumps({src.signer.uid_key: c.get("uid", ""),
                                             src.signer.pwd_key: c.get("pwd", "")}, ensure_ascii=False)
                        self._send_json(200, {
                            "Status": "200", "Message": "查询成功",
                            "Result": {"uid": app_key, "headerName": src.signer.header_name,
                                       "headerValue": value, "Timespan": timespan},
                        }, pretty=True)
                        return
                self._send_json(200, {"Status": "101",
                                      "Message": "【无效请求】当前账号无效或者还未生效中", "Result": None})
                return
            accounts = src.signer.token_info(src.auth_conf.get("credentials", []), timespan)
            self._send_json(200, {
                "Status": "200", "Message": "查询成功",
                "Result": {
                    "source": src.code,
                    "authType": src.signer.auth_type,
                    "accounts": accounts,
                    "algorithm": "MD5(key + Timespan + SecretKey).toUpperCase()" if src.signer.auth_type == "qcc" else "(%s)" % src.signer.auth_type,
                    "tolerance": getattr(src.signer, "tolerance", 0),
                },
            }, pretty=True)
            return
        self._send_json(404, {"Status": "404", "Message": "未知的管理接口: %s" % sub_path})


def _resolve(base_dir, path):
    if not path:
        return None
    return path if os.path.isabs(path) else os.path.join(base_dir, path)


def create_server(base_dir, config, registry_manager, authenticator, engine, call_log=None):
    server_conf = config.get("server") or {}
    host = server_conf.get("host", "0.0.0.0")
    port = int(server_conf.get("port", 8443))

    handler = MockHTTPRequestHandler
    handler.engine = engine
    handler.config = config
    handler.registry_manager = registry_manager
    handler.authenticator = authenticator
    handler.call_log = call_log
    # 记录服务启动时间戳（用于管理后台展示启动时间/运行时长）
    handler.started_at = time.time()
    handler.admin_ui = admin_ui.AdminUIHandler(base_dir, registry_manager, config, engine,
                                              authenticator, started_at=handler.started_at)

    try:
        httpd = ThreadedHTTPServer((host, port), handler)
    except socket.error as exc:
        raise RuntimeError("端口绑定失败 %s:%s -> %s" % (host, port, exc))

    scheme = "http"
    if server_conf.get("https", True):
        cert_file = _resolve(base_dir, server_conf.get("certFile"))
        key_file = _resolve(base_dir, server_conf.get("keyFile"))
        if not cert_file or not os.path.isfile(cert_file) or not os.path.isfile(key_file):
            raise RuntimeError(
                "未找到证书文件，请检查配置或先执行 tools/gen_cert.sh 生成自签名证书。\n"
                "  certFile=%s\n  keyFile =%s" % (cert_file, key_file))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        try:
            context.load_cert_chain(certfile=cert_file, keyfile=key_file)
        except Exception as exc:
            raise RuntimeError("证书加载失败: %s" % exc)
        httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
        scheme = "https"

    return httpd, scheme


def serve_forever(httpd):
    thread = threading.Thread(target=httpd.serve_forever, name="qccmock-http")
    thread.daemon = True
    thread.start()
    return thread
