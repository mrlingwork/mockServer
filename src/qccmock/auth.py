# -*- coding: utf-8 -*-
"""
签名认证模块。

与企查查开放平台真实规则保持一致：
    请求头 Token    = MD5(key + Timespan + SecretKey) 的 32 位「大写」字符串
    请求头 Timespan = 精确到秒的 Unix 时间戳
    Query  key      = 应用 AppKey

校验失败时返回对应错误码键，由响应层转换为官方错误码报文。
"""

from __future__ import unicode_literals

import hashlib
import time


class AuthResult(object):
    """签名校验结果。"""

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


def make_token(app_key, timespan, secret_key):
    """生成企查查签名 Token：MD5(key + Timespan + SecretKey) 大写。"""
    raw = "%s%s%s" % (app_key, timespan, secret_key)
    return hashlib.md5(raw.encode("utf-8")).hexdigest().upper()


class Authenticator(object):
    def __init__(self, auth_conf):
        self.reload(auth_conf)

    def reload(self, auth_conf):
        conf = auth_conf or {}
        self.enabled = bool(conf.get("enabled", True))
        self.token_header = conf.get("tokenHeader", "Token")
        self.timespan_header = conf.get("timespanHeader", "Timespan")
        self.key_param = conf.get("keyParam", "key")
        self.verify_timespan = bool(conf.get("verifyTimespan", True))
        self.tolerance = int(conf.get("timespanToleranceSeconds", 300))
        self.credentials = {}
        for item in conf.get("credentials") or []:
            app_key = (item or {}).get("appKey")
            if app_key:
                self.credentials[app_key] = (item or {}).get("secretKey", "")

    def secret_of(self, app_key):
        return self.credentials.get(app_key)

    def verify(self, headers, params):
        """
        执行签名校验。
        headers: dict（键已统一为小写）
        params : dict（合并后的入参）
        """
        app_key = (params.get(self.key_param) or "").strip()
        if not self.enabled:
            return AuthResult(True, detail="已关闭签名校验(auth.enabled=false)", app_key=app_key)

        token = (headers.get(self.token_header.lower()) or "").strip()
        timespan = (headers.get(self.timespan_header.lower()) or "").strip()

        if not app_key:
            return AuthResult(False, "keyInvalid", "缺少必填参数 %s(AppKey)" % self.key_param)
        secret_key = self.credentials.get(app_key)
        if secret_key is None:
            return AuthResult(False, "keyInvalid",
                              "AppKey 未在服务端凭据列表中登记: %s" % app_key, app_key)
        if not token:
            return AuthResult(False, "signInvalid",
                              "缺少请求头 %s" % self.token_header, app_key)
        if not timespan:
            return AuthResult(False, "signInvalid",
                              "缺少请求头 %s" % self.timespan_header, app_key)
        if not timespan.isdigit():
            return AuthResult(False, "signInvalid",
                              "%s 必须为秒级 Unix 时间戳数字，实际=%s"
                              % (self.timespan_header, timespan), app_key)

        if self.verify_timespan and self.tolerance > 0:
            now = int(time.time())
            ts = int(timespan)
            if len(timespan) >= 13:  # 上游误传毫秒级时间戳
                return AuthResult(False, "timespanExpired",
                                  "%s 应为秒级(10位)时间戳，实际传入 %d 位"
                                  % (self.timespan_header, len(timespan)), app_key)
            drift = abs(now - ts)
            if drift > self.tolerance:
                return AuthResult(False, "timespanExpired",
                                  "时间戳偏差 %ds 超过容差 %ds (服务端now=%d, 请求ts=%d)"
                                  % (drift, self.tolerance, now, ts), app_key)

        expected = make_token(app_key, timespan, secret_key)
        if token.upper() != expected:
            return AuthResult(False, "signInvalid",
                              "Token 不匹配 期望=%s 实际=%s (算法: MD5(key+Timespan+SecretKey).upper())"
                              % (expected, token.upper()), app_key)
        return AuthResult(True, detail="通过", app_key=app_key)
