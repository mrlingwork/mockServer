# -*- coding: utf-8 -*-
"""
配置加载器：统一读取 JSON / YAML 配置，并支持环境变量覆盖。

优先级（从低到高）：
    内置默认值  <  配置文件  <  环境变量
"""

from __future__ import unicode_literals

import copy
import json
import os

from . import yamlmini

try:  # 优先使用 PyYAML（若环境已安装），否则回退到内置子集解析器
    import yaml as _pyyaml
except Exception:  # pragma: no cover
    _pyyaml = None

YAML_BACKEND = "PyYAML" if _pyyaml else "yamlmini(内置子集)"

# ---------------------------------------------------------------- 默认配置
DEFAULT_CONFIG = {
    "server": {
        "host": "0.0.0.0",
        "port": 8443,
        "https": True,
        "certFile": "certs/server.crt",
        "keyFile": "certs/server.key",
        "contextPath": "",
        "responseDelayMs": 0,
        "adminEnabled": True,
        "adminPrefix": "/admin",
        "rootRedirect": True,
        # 管理后台登录保护（HTTP Basic）：默认开启，保护 /admin/* 下所有管理接口与后台页面。
        # 公网部署时请务必修改默认密码，或用环境变量 QCCMOCK_ADMIN_USER / QCCMOCK_ADMIN_PASSWORD 覆盖。
        # enabled=false 等价于关闭登录保护（管理后台裸奔），也可直接 adminEnabled=false 整体关闭后台。
        "adminAuth": {
            "enabled": True,
            "username": "admin",
            "password": "123456",
            "realm": "QCC Mock Admin",
            # 健康检查保持免登录，便于容器平台探活与保活（仅暴露端口/运行时长/接口数等无敏感信息）
            "exemptHealth": True,
        },
    },
    "auth": {
        "enabled": True,
        "tokenHeader": "Token",
        "timespanHeader": "Timespan",
        "keyParam": "key",
        "verifyTimespan": True,
        "timespanToleranceSeconds": 300,
        "credentials": [
            {
                "appKey": "qccmockappkey0000000000000000001",
                "secretKey": "qccmocksecretkey00000000000000001",
                "remark": "默认联调账号，请在 config/server.json 或环境变量中替换",
            }
        ],
    },
    "mock": {
        "apisFile": "config/apis.json",
        "responsesDir": "responses",
        "hotReload": True,
        "hotReloadIntervalSeconds": 2,
        "defaultPageSize": 10,
        "maxPageSize": 20,
    },
    "log": {
        "level": "INFO",
        "console": True,
        "file": True,
        "dir": "logs",
        "maxBodyChars": 2000,
        "logRequestHeaders": True,
    },
    "errorCode": {
        "signInvalid": {"status": "107", "message": "【无效请求】被禁止的IP或者签名错误"},
        "keyInvalid": {"status": "101", "message": "【无效请求】当前的KEY无效或者还未生效中"},
        "timespanExpired": {"status": "115", "message": "【无效请求】身份验证错误或者已过期"},
        "paramMissing": {"status": "202", "message": "【有效请求】查询参数错误，请检查"},
        "paramInvalid": {"status": "125", "message": "【无效请求】查询参数错误"},
        "paramTooShort": {"status": "213", "message": "【有效请求】参数长度不能小于2"},
        "notFound": {"status": "201", "message": "【有效请求】查询无结果"},
        "apiNotFound": {"status": "113", "message": "【无效请求】当前接口已被删除，请重新申请"},
        "methodNotAllowed": {"status": "118", "message": "【无效请求】当前接口不支持此方式的调用"},
        "serverError": {"status": "199", "message": "【无效请求】系统未知错误，请联系技术客服"},
    },
}

# 环境变量 -> 配置路径映射
ENV_MAPPING = {
    "QCCMOCK_HOST": ("server", "host", "str"),
    "QCCMOCK_PORT": ("server", "port", "int"),
    "QCCMOCK_HTTPS": ("server", "https", "bool"),
    "QCCMOCK_CERT_FILE": ("server", "certFile", "str"),
    "QCCMOCK_KEY_FILE": ("server", "keyFile", "str"),
    "QCCMOCK_CONTEXT_PATH": ("server", "contextPath", "str"),
    "QCCMOCK_RESPONSE_DELAY_MS": ("server", "responseDelayMs", "int"),
    "QCCMOCK_ADMIN_ENABLED": ("server", "adminEnabled", "bool"),
    "QCCMOCK_ROOT_REDIRECT": ("server", "rootRedirect", "bool"),
    "QCCMOCK_ADMIN_AUTH": ("server", "adminAuth", "enabled", "bool"),
    "QCCMOCK_ADMIN_USER": ("server", "adminAuth", "username", "str"),
    "QCCMOCK_ADMIN_PASSWORD": ("server", "adminAuth", "password", "str"),
    "QCCMOCK_AUTH_ENABLED": ("auth", "enabled", "bool"),
    "QCCMOCK_VERIFY_TIMESPAN": ("auth", "verifyTimespan", "bool"),
    "QCCMOCK_TIMESPAN_TOLERANCE": ("auth", "timespanToleranceSeconds", "int"),
    "QCCMOCK_RESPONSES_DIR": ("mock", "responsesDir", "str"),
    "QCCMOCK_APIS_FILE": ("mock", "apisFile", "str"),
    "QCCMOCK_HOT_RELOAD": ("mock", "hotReload", "bool"),
    "QCCMOCK_LOG_LEVEL": ("log", "level", "str"),
    "QCCMOCK_LOG_DIR": ("log", "dir", "str"),
    "QCCMOCK_LOG_FILE": ("log", "file", "bool"),
    "QCCMOCK_LOG_CONSOLE": ("log", "console", "bool"),
}

TRUE_SET = {"1", "true", "yes", "y", "on", "是"}
FALSE_SET = {"0", "false", "no", "n", "off", "否"}


def to_bool(value, default=False):
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    text = str(value).strip().lower()
    if text in TRUE_SET:
        return True
    if text in FALSE_SET:
        return False
    return default


def to_int(value, default=0):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def deep_merge(base, override):
    """递归合并字典，override 优先。"""
    result = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def load_structured_file(path):
    """按扩展名加载 .json / .yaml / .yml 文件。"""
    ext = os.path.splitext(path)[1].lower()
    with open(path, "rb") as fp:
        raw = fp.read().decode("utf-8-sig")
    if ext in (".yaml", ".yml"):
        if _pyyaml is not None:
            return _pyyaml.safe_load(raw)
        return yamlmini.loads(raw)
    return json.loads(raw)


def find_config_file(base_dir, relative):
    """支持在 .json / .yaml / .yml 之间自动探测同名配置文件。"""
    candidate = relative if os.path.isabs(relative) else os.path.join(base_dir, relative)
    if os.path.isfile(candidate):
        return candidate
    stem = os.path.splitext(candidate)[0]
    for ext in (".json", ".yaml", ".yml"):
        probe = stem + ext
        if os.path.isfile(probe):
            return probe
    return None


def apply_env_overrides(config):
    """应用环境变量覆盖，返回 (config, 生效项列表)。"""
    applied = []
    for env_name, spec in ENV_MAPPING.items():
        raw = os.environ.get(env_name)
        if raw is None or raw == "":
            continue
        # 三元组 (section, key, kind) 或四元组 (section, sub_section, key, kind)
        if len(spec) == 4:
            section, sub_section, key, kind = spec
            target = config.setdefault(section, {}).setdefault(sub_section, {})
            current = target.get(key)
            if kind == "int":
                value = to_int(raw, current if isinstance(current, int) else 0)
            elif kind == "bool":
                value = to_bool(raw, current if isinstance(current, bool) else False)
            else:
                value = raw
            target[key] = value
            applied.append("%s=%s" % (env_name, value))
            continue
        section, key, kind = spec
        if kind == "int":
            value = to_int(raw, config.get(section, {}).get(key, 0))
        elif kind == "bool":
            value = to_bool(raw, config.get(section, {}).get(key, False))
        else:
            value = raw
        config.setdefault(section, {})[key] = value
        applied.append("%s=%s" % (env_name, value))

    # AppKey / SecretKey 单独处理：环境变量存在时，作为第一顺位凭据
    app_key = os.environ.get("QCCMOCK_APP_KEY")
    secret_key = os.environ.get("QCCMOCK_SECRET_KEY")
    if app_key or secret_key:
        creds = config.setdefault("auth", {}).setdefault("credentials", [])
        first = creds[0] if creds else {}
        merged = {
            "appKey": app_key or first.get("appKey", ""),
            "secretKey": secret_key or first.get("secretKey", ""),
            "remark": "来自环境变量 QCCMOCK_APP_KEY / QCCMOCK_SECRET_KEY",
        }
        config["auth"]["credentials"] = [merged] + creds[1:]
        applied.append("QCCMOCK_APP_KEY/QCCMOCK_SECRET_KEY=已覆盖")
    return config, applied


def load_config(base_dir, config_path=None):
    """
    加载主配置。
    返回 (config_dict, meta)；meta 含实际配置文件路径与环境变量生效项。
    """
    meta = {"file": None, "env": [], "yamlBackend": YAML_BACKEND}
    relative = config_path or os.environ.get("QCCMOCK_CONFIG") or "config/server.json"
    resolved = find_config_file(base_dir, relative)
    file_conf = {}
    if resolved:
        file_conf = load_structured_file(resolved) or {}
        meta["file"] = resolved
    config = deep_merge(DEFAULT_CONFIG, file_conf)
    config, applied = apply_env_overrides(config)
    meta["env"] = applied
    return config, meta
