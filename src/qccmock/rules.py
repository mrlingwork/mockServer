# -*- coding: utf-8 -*-
"""
接口注册表（精简版）。

每个接口只描述三件事（无法靠报文文件名推断）：
  - path   : 对应的企查查接口路径
  - match  : 用请求里的哪个参数去匹配 responses/<apiCode>/ 下的文件名
  - paging : 是否分页、最大条数、数组藏在 Result 的哪个字段(listKey)

响应报文本身由 responses/<apiCode>/<场景名>.json 承载（见 responses.py）。

支持热加载：后台线程按 mtime 检测 apis.json 与 responses/ 变化，整体重建快照后原子替换。
"""

from __future__ import unicode_literals

import os
import threading
import time

from . import confloader, logger
from . import responses as responses_mod
from . import sources as sources_mod

_STRUCT_EXT = (".json", ".yaml", ".yml")


def _as_text(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return value if isinstance(value, str) else str(value)


def _norm_path(path):
    path = (path or "").strip()
    if not path.startswith("/"):
        path = "/" + path
    while "//" in path:
        path = path.replace("//", "/")
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    return path


class ApiDef(object):
    """接口定义（精简）。"""

    def __init__(self, api_code, raw, source=None):
        raw = raw or {}
        self.api_code = _as_text(api_code)
        self.name = raw.get("name", "")
        base = (source.base_path if source else "")
        self.path = _norm_path((base or "") + (raw.get("path") or ""))
        self.aliases = [_norm_path(p) for p in (raw.get("aliases") or [])]
        self.methods = [m.upper() for m in (raw.get("methods") or ["GET", "POST"])]
        self.order_prefix = raw.get("orderPrefix") or "QCCMOCK"
        self.match = raw.get("match") or "keyword"
        self.min_match_length = int(raw.get("minMatchLength", 0) or 0)
        # 数据源上下文（路由前缀、鉴权、报文目录、信封类型均来自所属源）
        self.source = source
        self.envelope = (raw.get("envelope") or (source.envelope if source else "qcc")).lower()
        # 匹配字段路径：当 match 指向一个 JSON 字符串参数时，用点路径取内部字段
        self.match_json_path = raw.get("matchJsonPath") or ""
        # 匹配字段优先级：一个接口有多个定位入参时（如董监高接口的 personName + searchKey），
        # 按此顺序取「第一个有值的字段」作为本次匹配依据；为空则退化为 [match]，兼容旧配置。
        self.match_fields = [str(f) for f in (raw.get("matchFields") or []) if f]

        # 分页配置：false / 数字固定 / 字典
        pg = raw.get("paging", False)
        if pg is False or pg is None:
            self.paging_enabled = False
            self.default_page_size = 10
            self.max_page_size = 20
            self.accept_page_size = True
            self.list_key = ""
        else:
            pg = pg if isinstance(pg, dict) else {}
            fixed = pg.get("fixedSize")
            self.paging_enabled = True
            if fixed:
                self.default_page_size = int(fixed)
                self.max_page_size = int(fixed)
                self.accept_page_size = False
            else:
                self.default_page_size = int(pg.get("defaultPageSize", 10))
                self.max_page_size = int(pg.get("maxPageSize", 20))
                self.accept_page_size = bool(pg.get("acceptPageSizeParam", True))
            self.list_key = pg.get("listKey") or ""
        self.page_index_param = (pg.get("pageIndexParam", "pageIndex")
                                 if isinstance(pg, dict) else "pageIndex")
        self.page_size_param = (pg.get("pageSizeParam", "pageSize")
                                if isinstance(pg, dict) else "pageSize")
        self.total_count_key = (pg.get("totalCountKey", "TotalCount")
                                if isinstance(pg, dict) else "TotalCount")

    def describe(self):
        return "[%s] %s %s" % (self.api_code or "-", self.name or "-", self.path)


class Registry(object):
    """一次加载形成的不可变快照。"""

    def __init__(self, apis, sources, files, errors):
        self.apis = apis
        self.sources = sources
        self.by_path = {}
        self.by_path_lower = {}
        for api in apis:
            self.by_path[api.path] = api
            self.by_path_lower.setdefault(api.path.lower(), api)
            for alias in api.aliases:
                self.by_path.setdefault(alias, api)
                self.by_path_lower.setdefault(alias.lower(), api)
        self.files = files
        self.errors = errors
        self.loaded_at = time.time()

    def find(self, path):
        """精确匹配优先；失败时按大小写不敏感兜底，避免上游大小写笔误导致 404。"""
        normalized = _norm_path(path)
        api = self.by_path.get(normalized)
        if api is not None:
            return api
        return self.by_path_lower.get(normalized.lower())

    def find_source(self, code):
        for s in self.sources:
            if s.code == code:
                return s
        return None

    def summary(self, scenario_counts=None):
        return {
            "loadedAt": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.loaded_at)),
            "apiCount": len(self.apis),
            "sourceCount": len(self.sources),
            "scenarioCount": sum((scenario_counts or {}).values()),
            "files": sorted(self.files.keys()),
            "errors": self.errors,
            "sources": [
                {
                    "code": s.code,
                    "name": s.name,
                    "basePath": s.base_path,
                    "envelope": s.envelope,
                    "authType": s.signer.auth_type,
                    "apiCount": len(s.apis),
                }
                for s in self.sources
            ],
            "apis": [
                {
                    "apiCode": a.api_code,
                    "name": a.name,
                    "path": a.path,
                    "source": a.source.code if a.source else "",
                    "methods": a.methods,
                    "match": a.match,
                    "paging": a.paging_enabled,
                    "envelope": a.envelope,
                    "scenarios": (scenario_counts or {}).get(a.source.code + "/" + a.api_code, 0)
                    if scenario_counts else 0,
                }
                for a in self.apis
            ],
        }


class RegistryManager(object):
    """负责加载与热加载多数据源 Mock 配置（config/sources/*.json）。"""

    def __init__(self, base_dir, mock_conf, response_store=None,
                 disable_auth=False, auth_env=None):
        self.base_dir = base_dir
        self.mock_conf = mock_conf or {}
        self.response_store = response_store
        self.disable_auth = disable_auth
        # auth_env: 仅当鉴权相关环境变量生效时传入，形如
        # {"override": {字段: 值, ...}, "credentials": [...]}，
        # 用于在加载后覆盖 qcc 类型数据源的 auth_conf（保持环境变量覆盖能力）。
        self.auth_env = auth_env
        self._lock = threading.Lock()
        self._registry = None
        self._stop = threading.Event()
        self._thread = None

    # -- 路径 ---------------------------------------------------------
    def _abs(self, relative):
        if os.path.isabs(relative):
            return relative
        return os.path.join(self.base_dir, relative)

    def _sources_dir(self):
        return self.mock_conf.get("sourcesDir", "config/sources")

    # -- 加载 ---------------------------------------------------------
    def load(self):
        errors = []
        sources, tracked, load_errs = sources_mod.load_sources(
            self.base_dir, self._sources_dir(), responses_mod.ResponseStore)
        errors.extend(load_errs)

        apis = []
        for src in sources:
            apis_cfg = src.raw.get("apis") or {}
            for api_code, raw in apis_cfg.items():
                if str(api_code).startswith("_"):   # 跳过 _comment 等元信息键
                    continue
                api = ApiDef(api_code, raw, source=src)
                if not api.path:
                    errors.append("数据源 %s 接口 %s 缺少 path" % (src.code, api_code))
                    continue
                src.apis.append(api)
                apis.append(api)

        # 场景计数按 源/接口 维度
        scenario_counts = {}
        for src in sources:
            try:
                cnt = src.response_store.count_scenarios(src.apis)
            except Exception as exc:
                logger.warn("场景计数失败 源=%s: %s", src.code, exc)
                cnt = {}
            for api_code, n in cnt.items():
                scenario_counts["%s/%s" % (src.code, api_code)] = n

        # 完整快照（含各源报文目录与报文文件）用于热加载变更检测。
        # 若只跟踪源配置文件，snap 会多出报文文件导致每轮都误判“配置变更”。
        tracked_full = dict(tracked)
        for src in sources:
            resp_dir = self._abs(src.responses_dir)
            if os.path.isdir(resp_dir):
                tracked_full[resp_dir] = _stat(resp_dir)
                for root, _dirs, files in os.walk(resp_dir):
                    for f in files:
                        if f.startswith("."):
                            continue
                        fp = os.path.join(root, f)
                        tracked_full[fp] = _stat(fp)
        registry = Registry(apis, sources, tracked_full, errors)
        # 鉴权相关环境变量覆盖（仅作用于 qcc 类型数据源，且与各源自身 auth 配置合并）
        if self.auth_env:
            for src in sources:
                if src.signer.auth_type != "qcc":
                    continue
                override = (self.auth_env.get("override") or {})
                for k, v in override.items():
                    if v is not None:
                        src.auth_conf[k] = v
                if self.auth_env.get("credentials"):
                    src.auth_conf["credentials"] = self.auth_env["credentials"]
                src.signer = sources_mod.build_signer(src.auth_conf)
        # 全局关闭签名校验（--no-auth，调试用）：所有数据源降级为无签名
        if self.disable_auth:
            for src in sources:
                src.auth_conf = dict(src.auth_conf)
                src.auth_conf["type"] = "none"
                src.signer = sources_mod.NoneSigner()
        with self._lock:
            self._registry = registry
        if errors:
            for msg in errors:
                logger.warn("配置加载告警: %s", msg)
        total_scenarios = sum(scenario_counts.values())
        logger.info("Mock 配置已加载: 数据源 %d 个, 接口 %d 个, 场景文件 %d 个",
                    len(sources), len(apis), total_scenarios)
        return registry

    @property
    def registry(self):
        with self._lock:
            if self._registry is None:
                return self.load()
            return self._registry

    def reload(self):
        # 各源独立 store 直接清缓存
        for s in (self.registry.sources if self._registry else []):
            try:
                s.response_store.clear_cache()
            except Exception:
                pass
        return self.load()

    # -- 热加载 -------------------------------------------------------
    def _changed(self):
        current = self.registry
        snap = {}
        for fp in current.files:
            snap[fp] = _stat(fp)
        return snap != current.files

    def start_watch(self):
        if not self.mock_conf.get("hotReload", True):
            logger.info("热加载已关闭 (mock.hotReload=false)")
            return
        interval = max(1, int(self.mock_conf.get("hotReloadIntervalSeconds", 2)))

        def _loop():
            while not self._stop.wait(interval):
                try:
                    if self._changed():
                        logger.info("检测到配置变更，正在热加载...")
                        self.reload()
                except Exception as exc:  # pragma: no cover
                    logger.warn("热加载检测异常: %s", exc)

        self._thread = threading.Thread(target=_loop, name="qccmock-hotreload")
        self._thread.daemon = True
        self._thread.start()
        logger.info("配置热加载已开启，检测间隔 %ds", interval)

    def stop_watch(self):
        self._stop.set()


def _stat(path):
    try:
        st = os.stat(path)
        return (int(st.st_mtime), st.st_size)
    except OSError:
        return (0, 0)
