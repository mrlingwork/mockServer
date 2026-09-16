# -*- coding: utf-8 -*-
"""
应用入口：装配配置、日志、规则引擎、签名器与 HTTP(S) 服务器。
"""

from __future__ import unicode_literals

import argparse
import os
import subprocess
import sys
import time

from . import __version__, auth as auth_mod, confloader, engine as engine_mod
from . import logger, rules as rules_mod, server as server_mod
from . import responses as responses_mod
from . import calllog as calllog_mod
from . import sources as sources_mod

CERT_SUBJECT = "/C=CN/ST=Jiangsu/L=Suzhou/O=QCC Mock Server/OU=Dev/CN=localhost"
CERT_SAN = "subjectAltName=DNS:localhost,DNS:api.qichacha.com,DNS:openapi.qcc.com,IP:127.0.0.1,IP:0.0.0.0"


def _resolve(base_dir, path):
    if not path:
        return path
    return path if os.path.isabs(path) else os.path.join(base_dir, path)


def generate_self_signed_cert(cert_file, key_file, days=3650):
    """调用 openssl 生成自签名证书；返回 (ok, message)。"""
    cert_dir = os.path.dirname(cert_file)
    if cert_dir and not os.path.isdir(cert_dir):
        os.makedirs(cert_dir)
    base_cmd = [
        "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
        "-keyout", key_file, "-out", cert_file,
        "-days", str(days), "-subj", CERT_SUBJECT,
    ]
    for cmd in (base_cmd + ["-addext", CERT_SAN], base_cmd):
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            _, err = proc.communicate()
            if proc.returncode == 0 and os.path.isfile(cert_file) and os.path.isfile(key_file):
                try:
                    os.chmod(key_file, 0o600)
                except OSError:
                    pass
                return True, "已生成自签名证书: %s" % cert_file
        except OSError as exc:
            return False, "未找到 openssl 命令(%s)，请手动放置证书或安装 openssl" % exc
    return False, "openssl 执行失败: %s" % (err.decode("utf-8", "replace") if err else "unknown")


def ensure_cert(base_dir, config):
    server_conf = config.get("server") or {}
    if not server_conf.get("https", True):
        return True
    cert_file = _resolve(base_dir, server_conf.get("certFile"))
    key_file = _resolve(base_dir, server_conf.get("keyFile"))
    if os.path.isfile(cert_file) and os.path.isfile(key_file):
        return True
    logger.warn("未检测到证书文件，尝试自动生成自签名证书...")
    ok, msg = generate_self_signed_cert(cert_file, key_file)
    logger.info(msg) if ok else logger.error(msg)
    return ok


def build_parser():
    parser = argparse.ArgumentParser(
        prog="qcc-mock-server",
        description="企查查开放平台 HTTPS Mock 接口服务 v%s（零第三方依赖）" % __version__)
    parser.add_argument("-c", "--config", help="主配置文件路径，默认 config/server.json")
    parser.add_argument("-H", "--host", help="监听地址，覆盖配置文件")
    parser.add_argument("-p", "--port", type=int, help="监听端口，覆盖配置文件")
    parser.add_argument("--http", action="store_true", help="以明文 HTTP 启动（调试用）")
    parser.add_argument("--https", action="store_true", help="强制以 HTTPS 启动")
    parser.add_argument("--no-auth", action="store_true", help="关闭签名校验（调试用）")
    parser.add_argument("--gen-cert", action="store_true", help="仅生成自签名证书后退出")
    parser.add_argument("--check", action="store_true", help="仅校验配置与规则文件后退出")
    parser.add_argument("--version", action="store_true", help="打印版本后退出")
    return parser


def apply_cli(config, args):
    server_conf = config.setdefault("server", {})
    if args.host:
        server_conf["host"] = args.host
    if args.port:
        server_conf["port"] = args.port
    if args.http:
        server_conf["https"] = False
    if args.https:
        server_conf["https"] = True
    return config


# 仅当这些环境变量生效时，才需要把顶层 config["auth"] 合并回 qcc 数据源
AUTH_ENV_NAMES = {
    "QCCMOCK_AUTH_ENABLED", "QCCMOCK_VERIFY_TIMESPAN",
    "QCCMOCK_TIMESPAN_TOLERANCE", "QCCMOCK_APP_KEY", "QCCMOCK_SECRET_KEY",
}


def _build_auth_env_override(top_auth, env_applied):
    """若鉴权相关环境变量生效，把对应字段装配成覆盖字典，供 qcc 数据源合并。

    顶层 config["auth"] 现已从 server.json 移除（签名配置下沉到各数据源，
    如 config/sources/qcc.json）。鉴权类环境变量仍通过该机制覆盖 qcc 源，
    避免回归此前 QCCMOCK_TIMESPAN_TOLERANCE 等用法。
    """
    if not top_auth:
        return None
    applied = set(str(e).split("=")[0] for e in (env_applied or []))
    if not (applied & AUTH_ENV_NAMES):
        return None
    override = {}
    if "QCCMOCK_AUTH_ENABLED" in applied:
        override["enabled"] = top_auth.get("enabled")
    if "QCCMOCK_VERIFY_TIMESPAN" in applied:
        override["verifyTimespan"] = top_auth.get("verifyTimespan")
    if "QCCMOCK_TIMESPAN_TOLERANCE" in applied:
        override["timespanToleranceSeconds"] = top_auth.get("timespanToleranceSeconds")
    credentials = None
    if ("QCCMOCK_APP_KEY" in applied or "QCCMOCK_SECRET_KEY" in applied) and top_auth.get("credentials"):
        credentials = top_auth["credentials"]
    if not override and not credentials:
        return None
    return {"override": override, "credentials": credentials}


def print_banner(config, meta, scheme, registry, authenticator, response_store):
    server_conf = config.get("server") or {}
    host = server_conf.get("host")
    port = server_conf.get("port")
    display_host = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    base_url = "%s://%s:%s%s" % (scheme, display_host, port, server_conf.get("contextPath") or "")

    lines = [
        "",
        "==========================================================================",
        " 企查查 / 多数据源 Mock 服务 v%s  已启动" % __version__,
        "==========================================================================",
        " 监听地址   : %s://%s:%s" % (scheme, host, port),
        " 访问基址   : %s" % base_url,
        " 配置文件   : %s" % (meta.get("file") or "(未找到，使用内置默认配置)"),
        " YAML 解析  : %s" % meta.get("yamlBackend"),
        " 环境变量   : %s" % (", ".join(meta.get("env")) or "无"),
        " 数据源数   : %d" % len(registry.sources),
        " 热加载     : %s" % ("开启" if (config.get("mock") or {}).get("hotReload", True) else "关闭"),
        "--------------------------------------------------------------------------",
    ]
    for s in registry.sources:
        lines.append(" 数据源 [%s] %s" % (s.code, s.name))
        lines.append("   basePath=%s  信封=%s  鉴权=%s  接口 %d 个"
                     % (s.base_path or "/", s.envelope, s.signer.auth_type, len(s.apis)))
        if s.signer.auth_type == "qcc" and s.auth_conf.get("credentials"):
            ak = s.auth_conf["credentials"][0].get("appKey", "")
            sk = s.auth_conf["credentials"][0].get("secretKey", "")
            ts = str(int(time.time()))
            tk = auth_mod.make_token(ak, ts, sk) if ak else ""
            lines.append("   AppKey=%s  SecretKey=%s" % (ak, sk))
            lines.append("   当前 Token(示例)=%s Timespan=%s" % (tk, ts))
        elif s.signer.auth_type == "header" and s.auth_conf.get("credentials"):
            c = s.auth_conf["credentials"][0]
            lines.append("   头 %s = {\"%s\":\"%s\",\"%s\":\"%s\"}"
                         % (s.signer.header_name, s.signer.uid_key, c.get("uid", ""),
                            s.signer.pwd_key, c.get("pwd", "")))
        else:
            lines.append("   无签名（auth.type=none）")
    admin = server_conf.get("adminPrefix", "/admin")
    lines += [
        "--------------------------------------------------------------------------",
        " 管理接口   : GET %s%s/health       健康检查" % (base_url, admin),
        "              GET %s%s/reload       手动重载配置" % (base_url, admin),
        "              GET %s%s/rules        查看已加载规则" % (base_url, admin),
        "              GET %s%s/token?source=<code>  生成联调凭据" % (base_url, admin),
        "              浏览器  %s%s/ui         可视化管理后台" % (base_url, admin),
    ]
    if server_conf.get("rootRedirect", True) and server_conf.get("adminEnabled", True):
        lines.append("              浏览器  %s/  直接访问根路径将自动跳转到管理后台" % base_url)
    admin_auth = server_conf.get("adminAuth") or {}
    if server_conf.get("adminEnabled", True) and admin_auth.get("enabled", False):
        lines.append("")
        lines.append(" 管理后台登录: 已开启（用户名 %s，密码 %s）"
                     % (admin_auth.get("username", "admin"),
                        "******" if admin_auth.get("password") else "(空)"))
        if str(admin_auth.get("password") or "") in ("123456", ""):
            lines.append("               ⚠ 当前使用默认密码，公网部署前请在 config/server.json "
                         "或环境变量 QCCMOCK_ADMIN_PASSWORD 中修改")
    lines += [
        "==========================================================================",
        "",
    ]
    if registry.errors:
        lines.append(" 配置告警:")
        for err in registry.errors:
            lines.append("   - %s" % err)
        lines.append("")
    logger.info("\n".join(lines))


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.version:
        print("qcc-mock-server %s" % __version__)
        return 0

    base_dir = os.environ.get("QCCMOCK_HOME") or os.path.dirname(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    config, meta = confloader.load_config(base_dir, args.config)
    config = apply_cli(config, args)
    logger.setup(config.get("log"), base_dir)

    if args.gen_cert:
        server_conf = config.get("server") or {}
        ok, msg = generate_self_signed_cert(_resolve(base_dir, server_conf.get("certFile")),
                                            _resolve(base_dir, server_conf.get("keyFile")))
        print(msg)
        return 0 if ok else 1

    responses_dir = _resolve(base_dir, (config.get("mock") or {}).get("responsesDir", "responses"))
    response_store = responses_mod.ResponseStore(responses_dir)
    # 鉴权相关环境变量（仅当其生效时）仍存在 config["auth"]，需覆盖到 qcc 数据源
    auth_env = _build_auth_env_override(config.get("auth"), meta.get("env"))
    registry_manager = rules_mod.RegistryManager(
        base_dir, config.get("mock"), response_store,
        disable_auth=bool(args.no_auth), auth_env=auth_env)
    registry = registry_manager.load()

    if args.check:
        counts = {}
        for s in registry.sources:
            try:
                cnt = s.response_store.count_scenarios(s.apis)
            except Exception:
                cnt = {}
            for k, v in cnt.items():
                counts["%s/%s" % (s.code, k)] = v
        summary = registry.summary(counts)
        print("数据源 %d 个 / 接口 %d 个 / 场景文件 %d 个 / 配置文件 %d 个"
              % (summary["sourceCount"], summary["apiCount"], summary["scenarioCount"],
                  len(summary["files"])))
        for s in summary["sources"]:
            print("  源[%s] %s  basePath=%s 信封=%s 鉴权=%s 接口 %d 个"
                  % (s["code"], s["name"], s["basePath"] or "/", s["envelope"],
                     s["authType"], s["apiCount"]))
        for api in summary["apis"]:
            print("   [%s] %-16s %-44s 场景 %d 个"
                  % (api["source"], api["apiCode"], api["path"], api["scenarios"]))
        if summary["errors"]:
            print("存在 %d 条告警:" % len(summary["errors"]))
            for err in summary["errors"]:
                print("  - %s" % err)
            return 1
        print("配置校验通过。")
        return 0

    if not ensure_cert(base_dir, config):
        logger.error("HTTPS 证书不可用，启动终止。可使用 --http 以明文模式调试。")
        return 2

    authenticator = None  # 实际鉴权由各数据源自身的 signer 完成，顶层 Authenticator 已废弃
    call_log = calllog_mod.CallLog(maxlen=int((config.get("mock") or {}).get("callLogMax", 500)))
    mock_engine = engine_mod.MockEngine(config, registry_manager, authenticator, response_store)

    try:
        httpd, scheme = server_mod.create_server(base_dir, config, registry_manager,
                                                 authenticator, mock_engine, call_log)
    except RuntimeError as exc:
        logger.error("%s", exc)
        return 3

    registry_manager.start_watch()
    print_banner(config, meta, scheme, registry, authenticator, response_store)

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        logger.info("收到中断信号，正在关闭服务...")
    finally:
        registry_manager.stop_watch()
        try:
            httpd.shutdown()
        except Exception:
            pass
        httpd.server_close()
        logger.info("服务已停止。")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
