# -*- coding: utf-8 -*-
"""
数据源（多租户）抽象层。

每个「数据源」是一套独立的：
  - 路由前缀 basePath（如 "" / "/shesu"）
  - 鉴权方案 auth（可插拔：qcc MD5 签名 / 静态请求头 / 无签名）
  - 报文信封 envelope（qcc 标准信封 / 原始 JSON 直出）
  - 报文目录 responsesDir（responses/<code>/）

新增一个数据源 = 在 config/sources/ 下丢一个 <code>.json + 在 responses/<code>/ 下放报文，
无需改任何代码。若某数据源不需要签名，把 auth.type 设为 "none" 即可（相关字段留空）。
"""

from __future__ import unicode_literals

import hashlib
import json
import time

from . import auth as auth_mod
from . import logger


class AuthResult(object):
    """签名/鉴权校验结果（与 auth.AuthResult 字段保持一致）。"""

    __slots__ = ("ok", "error_key", "detail", "app_key")

    def __init__(self, ok, error_key=None, detail="", app_key=""):
        self.ok = ok
        self.error_key = error_key
        self.detail = detail
        self.app_key = app_key

    def summary(self):
        if self.ok:
            return "通过 (key=%s)" % self.app_key
        return "失败 [%s] %s" % (self.error_key, self.detail)


# --------------------------------------------------------------- 签名策略
class Signer(object):
    """鉴权策略基类。verify 用于请求校验；curl_auth 用于后台生成联调 curl。"""

    auth_type = "base"

    def verify(self, headers, params, creds):
        raise NotImplementedError

    def curl_auth(self, timespan, creds):
        """返回 (query_params:dict, headers:dict)，用于拼装 curl 鉴权部分。"""
        return {}, {}

    def token_info(self, creds, timespan):
        """返回后台 Token 面板展示的账号信息列表（每个元素 dict）。"""
        return []


class NoneSigner(Signer):
    """无需签名：任何请求都放行。auth.type='none'。"""

    auth_type = "none"

    def verify(self, headers, params, creds):
        return AuthResult(True, detail="无需签名(auth.type=none)")

    def token_info(self, creds, timespan):
        return [{"appKey": "(无)", "secretKey": "(无)", "remark": "该数据源未启用签名"}]


class QccSigner(Signer):
    """企查查式 MD5 动态签名：Token = MD5(key + Timespan + SecretKey) 大写。"""

    auth_type = "qcc"

    def __init__(self, auth_conf):
        conf = auth_conf or {}
        self.key_param = conf.get("keyParam", "key")
        self.timespan_header = conf.get("timespanHeader", "Timespan")
        self.token_header = conf.get("tokenHeader", "Token")
        self.token_location = conf.get("tokenLocation", "header")  # header / query
        self.verify_timespan = bool(conf.get("verifyTimespan", True))
        self.tolerance = int(conf.get("timespanToleranceSeconds", 300))
        self.algorithm = conf.get("algorithm", "md5")

    def _creds(self, creds):
        return dict((c.get("appKey"), c.get("secretKey", "")) for c in creds if c.get("appKey"))

    def verify(self, headers, params, creds):
        secret_map = self._creds(creds)
        app_key = (params.get(self.key_param) or "").strip()
        if not app_key:
            return AuthResult(False, "keyInvalid", "缺少必填参数 %s(AppKey)" % self.key_param)
        secret = secret_map.get(app_key)
        if secret is None:
            return AuthResult(False, "keyInvalid",
                              "AppKey 未在服务端凭据列表中登记: %s" % app_key, app_key)

        if self.token_location == "query":
            token = (params.get(self.token_header) or "").strip()
            timespan = (params.get(self.timespan_header) or "").strip()
        else:
            token = (headers.get(self.token_header.lower()) or "").strip()
            timespan = (headers.get(self.timespan_header.lower()) or "").strip()

        if not token:
            return AuthResult(False, "signInvalid", "缺少 %s" % self.token_header, app_key)
        if not timespan:
            return AuthResult(False, "signInvalid", "缺少 %s" % self.timespan_header, app_key)
        if not timespan.isdigit():
            return AuthResult(False, "signInvalid",
                              "%s 必须为秒级 Unix 时间戳数字" % self.timespan_header, app_key)

        if self.verify_timespan and self.tolerance > 0:
            now = int(time.time())
            ts = int(timespan)
            if len(timespan) >= 13:
                return AuthResult(False, "timespanExpired",
                                  "%s 应为秒级(10位)时间戳" % self.timespan_header, app_key)
            drift = abs(now - ts)
            if drift > self.tolerance:
                return AuthResult(False, "timespanExpired",
                                  "时间戳偏差 %ds 超过容差 %ds" % (drift, self.tolerance), app_key)

        expected = auth_mod.make_token(app_key, timespan, secret)
        if token.upper() != expected:
            return AuthResult(False, "signInvalid",
                              "Token 不匹配 期望=%s 实际=%s" % (expected, token.upper()), app_key)
        return AuthResult(True, detail="通过", app_key=app_key)

    def curl_auth(self, timespan, creds):
        secret_map = self._creds(creds)
        app_key = next(iter(secret_map), "")
        secret = secret_map.get(app_key, "")
        token = auth_mod.make_token(app_key, timespan, secret) if app_key else ""
        qp, hd = {}, {}
        if app_key:
            qp[self.key_param] = app_key
        if self.token_location == "query":
            if timespan:
                qp[self.timespan_header] = timespan
            if token:
                qp[self.token_header] = token
        else:
            if timespan:
                hd[self.timespan_header] = timespan
            if token:
                hd[self.token_header] = token
        return qp, hd

    def token_info(self, creds, timespan):
        secret_map = self._creds(creds)
        out = []
        for ak, sk in secret_map.items():
            out.append({
                "appKey": ak,
                "secretKey": sk,
                "remark": "",
                "Timespan": timespan,
                "Token": auth_mod.make_token(ak, timespan, sk),
            })
        return out


class HeaderSigner(Signer):
    """静态请求头鉴权：HTTP 头 headerName 的值为 JSON，含 uid/pwd 匹配凭据。

    例：司法研究院 shesu-auth: {"uid":"test","pwd":"12qw90op"}
    """

    auth_type = "header"

    def __init__(self, auth_conf):
        conf = auth_conf or {}
        self.header_name = conf.get("headerName", "Authorization")
        self.uid_key = conf.get("uidKey", "uid")
        self.pwd_key = conf.get("pwdKey", "pwd")

    def verify(self, headers, params, creds):
        raw = (headers.get(self.header_name.lower()) or "").strip()
        if not raw:
            return AuthResult(False, "authHeaderMissing",
                              "缺少鉴权请求头 %s" % self.header_name)
        try:
            obj = json.loads(raw)
        except Exception:
            return AuthResult(False, "authHeaderInvalid",
                              "%s 的值不是合法 JSON" % self.header_name)
        uid = (obj.get(self.uid_key) or "").strip()
        pwd = (obj.get(self.pwd_key) or "").strip()
        for c in creds:
            if c.get("uid") == uid and c.get("pwd") == pwd:
                return AuthResult(True, detail="通过 (uid=%s)" % uid, app_key=uid)
        return AuthResult(False, "authFailed",
                          "%s 凭据不匹配(uid=%s)" % (self.header_name, uid), app_key=uid)

    def curl_auth(self, timespan, creds):
        c = creds[0] if creds else {}
        uid = c.get("uid", "")
        pwd = c.get("pwd", "")
        value = json.dumps({self.uid_key: uid, self.pwd_key: pwd}, ensure_ascii=False)
        return {}, {self.header_name: value}

    def token_info(self, creds, timespan):
        out = []
        for c in creds:
            value = json.dumps({self.uid_key: c.get("uid", ""), self.pwd_key: c.get("pwd", "")},
                               ensure_ascii=False)
            out.append({
                "appKey": c.get("uid", ""),
                "secretKey": "(请求头值)",
                "remark": c.get("remark", ""),
                "headerName": self.header_name,
                "headerValue": value,
                "Timespan": timespan,
            })
        return out


def build_signer(auth_conf):
    """根据 auth.type 选择签名策略；未知或留空统一按 'none' 处理。"""
    conf = auth_conf or {}
    atype = (conf.get("type") or "none").lower()
    if atype == "qcc":
        return QccSigner(conf)
    if atype == "header":
        return HeaderSigner(conf)
    if atype == "none":
        return NoneSigner()
    logger.warn("未知 auth.type=%s，按 none(无签名)处理", atype)
    return NoneSigner()


class SourceContext(object):
    """单个数据源的运行时上下文。"""

    def __init__(self, raw, response_store):
        self.raw = raw or {}
        self.code = (self.raw.get("code") or "").strip()
        self.name = self.raw.get("name", self.code)
        self.config_file = raw.get("_config_file") or ""
        self.base_path = (self.raw.get("basePath") or "").strip()
        if self.base_path and not self.base_path.startswith("/"):
            self.base_path = "/" + self.base_path
        self.responses_dir = self.raw.get("responsesDir", "responses/%s" % self.code)
        self.auth_conf = self.raw.get("auth") or {"type": "none", "credentials": []}
        self.envelope = (self.raw.get("envelope") or "qcc").lower()
        self.signer = build_signer(self.auth_conf)
        self.response_store = response_store
        self.apis = []  # 该源下的 ApiDef 列表（加载后填充）

    def describe(self):
        return "[%s] %s (basePath=%s, envelope=%s, auth=%s)" % (
            self.code or "-", self.name, self.base_path or "/", self.envelope,
            self.signer.auth_type)


def load_sources(base_dir, sources_dir, ResponseStore):
    """扫描 config/sources/*.json，构建 SourceContext 列表。

    返回 (sources: list[SourceContext], file_map: {filepath:(mtime,size)},
            errors: list[str])，文件追踪用于热加载。
    """
    from . import confloader
    exts = (".json", ".yaml", ".yml")
    tracked = {}
    sources = []
    errors = []

    import os
    abs_dir = sources_dir if os.path.isabs(sources_dir) else os.path.join(base_dir, sources_dir)
    if not os.path.isdir(abs_dir):
        errors.append("未找到数据源目录: %s" % sources_dir)
        return sources, tracked, errors

    for fn in sorted(os.listdir(abs_dir)):
        if not fn.lower().endswith(exts):
            continue
        # 跳过隐藏文件：macOS 复制时会带入 AppleDouble 元数据文件(._xxx.json)、
        # .DS_Store 等，它们不是数据源配置，按 UTF-8 解析会报解码错误。
        if fn.startswith(".") or fn.startswith("_"):
            continue
        fp = os.path.join(abs_dir, fn)
        tracked[fp] = _stat(fp)
        try:
            raw = confloader.load_structured_file(fp) or {}
        except Exception as exc:
            errors.append("数据源加载失败 %s: %s" % (fp, exc))
            continue
        if not raw.get("code"):
            errors.append("数据源 %s 缺少 code 字段" % fn)
            continue
        raw["_config_file"] = fp
        resp_dir = raw.get("responsesDir", "responses/%s" % raw["code"])
        store = ResponseStore(resp_dir if os.path.isabs(resp_dir)
                              else os.path.join(base_dir, resp_dir))
        sources.append(SourceContext(raw, store))
    return sources, tracked, errors


def _stat(path):
    import os
    try:
        st = os.stat(path)
        return (int(st.st_mtime), st.st_size)
    except OSError:
        return (0, 0)
