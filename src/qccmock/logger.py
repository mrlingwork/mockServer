# -*- coding: utf-8 -*-
"""
日志模块：控制台 + 按天滚动文件，输出结构化请求日志。

请求日志包含：请求ID、客户端、方法、路径、Query 入参、Body 入参、
签名校验结果、命中的 Mock 规则、HTTP 状态、业务 Status、响应报文、耗时。
"""

from __future__ import unicode_literals

import json
import logging
import os
import sys
from logging.handlers import TimedRotatingFileHandler

LOGGER_NAME = "qccmock"
_LEVELS = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARN": logging.WARNING,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
}

_logger = None
_max_body_chars = 2000
_log_headers = True


def _make_stream_handler(fmt):
    stream = sys.stdout
    # Windows GBK 控制台下避免中文写入报错
    try:
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    handler = logging.StreamHandler(stream)
    handler.setFormatter(fmt)
    return handler


def setup(log_conf, base_dir):
    """初始化全局日志器。"""
    global _logger, _max_body_chars, _log_headers
    log_conf = log_conf or {}
    _max_body_chars = int(log_conf.get("maxBodyChars", 2000))
    _log_headers = bool(log_conf.get("logRequestHeaders", True))

    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(_LEVELS.get(str(log_conf.get("level", "INFO")).upper(), logging.INFO))
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S")

    if log_conf.get("console", True):
        logger.addHandler(_make_stream_handler(fmt))

    if log_conf.get("file", True):
        log_dir = log_conf.get("dir", "logs")
        if not os.path.isabs(log_dir):
            log_dir = os.path.join(base_dir, log_dir)
        try:
            if not os.path.isdir(log_dir):
                os.makedirs(log_dir)
            file_handler = TimedRotatingFileHandler(
                os.path.join(log_dir, "qcc-mock.log"),
                when="midnight", backupCount=30, encoding="utf-8")
            file_handler.suffix = "%Y-%m-%d"
            file_handler.setFormatter(fmt)
            logger.addHandler(file_handler)
        except Exception as exc:  # pragma: no cover
            logger.warning("日志文件初始化失败，仅输出到控制台: %s", exc)

    _logger = logger
    return logger


def get_logger():
    global _logger
    if _logger is None:
        _logger = setup({}, os.getcwd())
    return _logger


def _truncate(text):
    if text is None:
        return ""
    if _max_body_chars > 0 and len(text) > _max_body_chars:
        return text[:_max_body_chars] + "...<已截断,共%d字符>" % len(text)
    return text


def _dump(obj):
    try:
        return json.dumps(obj, ensure_ascii=False, sort_keys=False)
    except Exception:
        return str(obj)


def log_request(record):
    """输出一次完整的请求-响应日志。record 为 dict。"""
    logger = get_logger()
    lines = [
        "",
        "┌── 请求 %s ───────────────────────────────" % record.get("requestId", "-"),
        "│ 客户端    : %s" % record.get("client", "-"),
        "│ 请求      : %s %s" % (record.get("method", "-"), record.get("path", "-")),
        "│ 接口      : %s" % record.get("apiDesc", "未匹配到接口"),
    ]
    if _log_headers:
        lines.append("│ 请求头    : %s" % _dump(record.get("headers", {})))
    lines.append("│ Query入参 : %s" % _dump(record.get("query", {})))
    if record.get("body"):
        lines.append("│ Body入参  : %s" % _truncate(_dump(record.get("body"))))
    lines.append("│ 签名校验  : %s" % record.get("authResult", "-"))
    lines.append("│ 命中规则  : %s" % record.get("ruleHit", "-"))
    lines.append("│ 响应      : HTTP %s / Status %s / 耗时 %sms"
                 % (record.get("httpStatus", "-"), record.get("bizStatus", "-"),
                    record.get("costMs", "-")))
    lines.append("│ 响应报文  : %s" % _truncate(record.get("responseBody", "")))
    lines.append("└──────────────────────────────────────────────────")
    logger.info("\n".join(lines))


def info(msg, *args):
    get_logger().info(msg, *args)


def warn(msg, *args):
    get_logger().warning(msg, *args)


def error(msg, *args):
    get_logger().error(msg, *args)


def debug(msg, *args):
    get_logger().debug(msg, *args)


def exception(msg, *args):
    get_logger().exception(msg, *args)
