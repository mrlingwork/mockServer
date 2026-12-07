# -*- coding: utf-8 -*-
"""
Mock 引擎：编排「路由 -> 签名校验 -> 参数校验 -> 报文匹配 -> 报文组装」。

报文匹配为「文件化」：按 responses/<apiCode>/<场景名>.json 匹配，命中即返回该文件；
匹配不上返回 _default.json。分页接口由引擎按 listKey + pageIndex/pageSize 自动切片。
"""

from __future__ import unicode_literals

import copy
import json
import time

from . import response as resp
from . import logger
from . import sources as sources_mod


class MockResult(object):
    __slots__ = ("http_status", "payload", "rule_hit", "api_desc", "delay_ms",
                 "auth_summary", "source_code", "api_code", "matched_value", "auth_ok",
                 "matched_file")

    def __init__(self, http_status, payload, rule_hit="-", api_desc="-", delay_ms=0,
                 auth_summary="-", source_code="-", api_code="-", matched_value="",
                 auth_ok=False, matched_file=""):
        self.http_status = http_status
        self.payload = payload
        self.rule_hit = rule_hit
        self.api_desc = api_desc
        self.delay_ms = delay_ms
        self.auth_summary = auth_summary
        self.source_code = source_code
        self.api_code = api_code
        self.matched_value = matched_value
        self.auth_ok = auth_ok
        self.matched_file = matched_file


class MockEngine(object):
    def __init__(self, config, registry_manager, authenticator=None, response_store=None):
        self.config = config
        self.registry_manager = registry_manager
        self.auth = authenticator
        self.response_store = response_store

    # ------------------------------------------------------------ 工具
    def _err(self, key, order_prefix=None, detail=None):
        conf = dict((self.config.get("errorCode") or {}).get(key) or {})
        return resp.build_error(conf, order_prefix)

    @staticmethod
    def _to_int(value, default):
        try:
            text = str(value).strip()
            if text == "":
                return default
            return int(text)
        except (TypeError, ValueError):
            return default

    def _pick_match_field(self, api, params):
        """按 matchFields 顺序取第一个有值的字段，作为本次匹配依据。

        董监高类接口同时接收 personName 与 searchKey：searchKey 只用于定位企业，
        personName 才用于定位自然人。因此 personName 有值时**只按它匹配**，
        未命中就走 _default，不会回退 searchKey 串到其他人的报文上。
        matchFields 为空时退化为 [match]，与旧配置行为完全一致。
        """
        fields = list(getattr(api, "match_fields", None) or [])
        if not fields:
            fields = [api.match]
        for field in fields:
            raw = params.get(field)
            if raw is None:
                continue
            text = str(raw).strip()
            if text:
                return field, text
        return (api.match or fields[0]), ""

    def _extract_match_value(self, api, params):
        """取出用于匹配文件名的「关键词」。

        - 先按 matchFields 优先级选出字段（默认即 api.match）；
        - 当该字段就是 api.match 且存在 matchJsonPath（如 SFYJ 的 query.name）时，
          先把参数按 JSON 解析，再按点路径取内部字段。
        """
        field, raw = self._pick_match_field(api, params)
        if field != api.match or not api.match_json_path:
            return raw
        try:
            obj = json.loads(raw) if isinstance(raw, str) else raw
        except Exception:
            return ""
        node = obj
        for key in str(api.match_json_path).split("."):
            if isinstance(node, dict):
                node = node.get(key)
            else:
                return ""
        return node if node is not None else ""

    def _match_info(self, api, params):
        """返回 (实际匹配字段名, 最终匹配值)，已应用 matchJsonPath。"""
        field, _raw = self._pick_match_field(api, params)
        return field, self._extract_match_value(api, params)

    # ----------------------------------------------------- 参数校验(极简)
    def _validate_match(self, api, params):
        if not api.min_match_length:
            return True, None, None
        # 校验「实际用于匹配的那个字段」，而不是固定的 api.match：
        # personName 优先时，长度约束应作用在 personName 上。
        field, value = self._pick_match_field(api, params)
        text = "" if value is None else str(value).strip()
        if 0 < len(text) < int(api.min_match_length):
            return False, "paramTooShort", "参数 %s 长度需不小于 %s" % (field or api.match,
                                                                         api.min_match_length)
        return True, None, None

    # --------------------------------------------------------- 分页解析
    def _resolve_paging(self, api, params):
        page_index = self._to_int(params.get(api.page_index_param), 1)
        if page_index < 1:
            page_index = 1
        if api.accept_page_size:
            page_size = self._to_int(params.get(api.page_size_param), api.default_page_size)
        else:
            page_size = api.default_page_size
        if page_size < 1:
            page_size = api.default_page_size
        if api.max_page_size > 0:
            page_size = min(page_size, api.max_page_size)
        return page_index, page_size

    # ----------------------------------------------------- 文件 -> outcome
    def _file_to_outcome(self, content):
        """把报文文件内容转换为 outcome（供 _build_from_outcome 消费）。"""
        if isinstance(content, list):
            return {"result": content}
        if isinstance(content, dict):
            # 透传字段：错误/特殊报文可携带 delayMs / httpStatus / orderNumber / paging。
            # 只透传「报文里真的写了」的键：小写 paging 缺省为 None 时不能覆盖下面完整
            # 报文自带的大写 Paging，否则分页段会被抹成 null；显式 paging:false 仍保留。
            passthrough = {}
            for key in ("delayMs", "httpStatus", "orderNumber", "paging"):
                if content.get(key) is not None:
                    passthrough[key] = content.get(key)
            if "Result" in content:
                # 显式完整报文
                return {
                    "status": content.get("Status", "200"),
                    "message": content.get("Message"),
                    "result": content.get("Result"),
                    "paging": content.get("Paging"),
                    **passthrough,
                }
            if "Message" in content and "Status" in content:
                # 错误报文（Status/Message 必有，Result 可选）
                return {
                    "status": content.get("Status"),
                    "message": content.get("Message"),
                    "result": content.get("Result"),
                    **passthrough,
                }
            # 普通 Result 负载（如 {KeyNo, Name, Status:"存续"}）
            return {"result": content, **passthrough}
        return {"result": content}

    # --------------------------------------------------------- 出参组装
    def _build_from_outcome(self, api, outcome, params):
        """把 outcome 描述转换为最终 (http_status, payload, delay_ms)。"""
        outcome = outcome or {}
        delay_ms = self._to_int(outcome.get("delayMs"), 0)
        http_status = self._to_int(outcome.get("httpStatus"), 200)
        order_number = outcome.get("orderNumber") or resp.gen_order_number(api.order_prefix)

        # 1) 直接给出完整报文：原样返回，仅补齐 OrderNumber
        full = outcome.get("response")
        if full is not None:
            payload = copy.deepcopy(full)
            if isinstance(payload, dict):
                if not payload.get("OrderNumber"):
                    ordered = resp.build(
                        status=payload.get("Status", resp.SUCCESS_STATUS),
                        message=payload.get("Message", resp.SUCCESS_MESSAGE),
                        order_number=order_number,
                        result=payload.get("Result"),
                        paging=payload.get("Paging"),
                        extra=dict((k, v) for k, v in payload.items()
                                   if k not in ("Status", "Message", "OrderNumber",
                                                "Paging", "Result")))
                    payload = ordered
            return http_status, payload, delay_ms

        # 2) 仅给出业务错误码
        status = outcome.get("status")
        message = outcome.get("message")
        result = outcome.get("result")

        if status is not None and result is None:
            payload = resp.build(status=status,
                                 message=message or self._message_of(str(status)),
                                 order_number=order_number)
            return http_status, payload, delay_ms

        # 3) 给出 Result，由引擎补齐 Status/Message/Paging
        paging = None
        declared_total = self._declared_total(outcome.get("paging"))
        if api.paging_enabled and outcome.get("paging") is not False:
            page_index, page_size = self._resolve_paging(api, params)
            if isinstance(result, list):
                # Result 直接为数组（企查查多数分页接口的官方结构），直接切片
                result, paging = resp.slice_page(result, page_index, page_size, declared_total)
            elif isinstance(result, dict) and api.list_key:
                # 数组藏在 Result 内部，listKey 支持 "Data" 或 "Data.CompanyList" 点路径
                result, paging = self._slice_nested(result, api, page_index, page_size,
                                                    declared_total)
        elif isinstance(outcome.get("paging"), dict):
            paging = outcome.get("paging")

        payload = resp.build(status=status or resp.SUCCESS_STATUS,
                             message=message or resp.SUCCESS_MESSAGE,
                             order_number=order_number,
                             result=result,
                             paging=paging)
        return http_status, payload, delay_ms

    def _declared_total(self, paging):
        """从报文的 Paging.TotalRecords 取声明总数（零配置自动识别）。

        只接受非负整数；返回 None 表示报文没写、写的是非数字或不合法，
        此时维持原有行为：总数按数组实际长度计算。
        """
        if not isinstance(paging, dict):
            return None
        raw = paging.get("TotalRecords")
        if isinstance(raw, bool):
            return None
        try:
            total = int(raw)
        except (TypeError, ValueError):
            return None
        return total if total >= 0 else None

    def _slice_nested(self, result, api, page_index, page_size, declared_total=None):
        """对 Result 内部（可嵌套）的数组字段做分页切片。

        listKey 形如 "Data" 或 "Data.CompanyList"；命中不了则原样返回、不产生 Paging。
        总数字段仅在原报文已存在时同步刷新，避免往官方结构里塞多余字段。
        """
        keys = [k for k in str(api.list_key or "").split(".") if k]
        if not keys:
            return result, None
        node = result
        for key in keys[:-1]:
            if not isinstance(node, dict):
                return result, None
            node = node.get(key)
        if not isinstance(node, dict):
            return result, None
        leaf = keys[-1]
        inner = node.get(leaf)
        if not isinstance(inner, list):
            return result, None

        cloned = copy.deepcopy(result)
        target = cloned
        for key in keys[:-1]:
            target = target.get(key)
        sliced, paging = resp.slice_page(inner, page_index, page_size, declared_total)
        target[leaf] = sliced
        if api.total_count_key in target:
            target[api.total_count_key] = paging.get("TotalRecords", len(inner))
        return cloned, paging

    def _message_of(self, status):
        for conf in (self.config.get("errorCode") or {}).values():
            if str(conf.get("status")) == str(status):
                return conf.get("message")
        return resp.SUCCESS_MESSAGE if str(status) == "200" else "【有效请求】查询无结果"

    # ------------------------------------------------------------ 主流程
    def handle(self, path, method, headers, params, body):
        registry = self.registry_manager.registry
        api = registry.find(path)
        if api is None:
            return MockResult(404, self._err("apiNotFound"), "-",
                              "未注册的接口路径: %s" % path,
                              auth_summary="未执行(接口未注册)")

        api_desc = api.describe()
        source = api.source
        source_code = source.code if source else "-"

        if method.upper() not in api.methods:
            return MockResult(405, self._err("methodNotAllowed", api.order_prefix),
                              "-", api_desc, auth_summary="未执行(HTTP方法不支持)",
                              source_code=source_code, api_code=api.api_code)

        signer = source.signer if source else None
        creds = (source.auth_conf.get("credentials") or []) if source else []
        auth_result = signer.verify(headers, params, creds) if signer \
            else sources_mod.AuthResult(True, detail="无数据源上下文")
        auth_summary = auth_result.summary()

        if api.envelope == "raw":
            return self._handle_raw(api, method, headers, params, auth_result,
                                    api_desc, source_code)

        if not auth_result.ok:
            payload = self._err(auth_result.error_key, api.order_prefix)
            return MockResult(200, payload, "签名校验未通过，返回错误码报文", api_desc,
                              auth_summary=auth_summary, source_code=source_code,
                              api_code=api.api_code)

        ok, err_key, detail = self._validate_match(api, params)
        if not ok:
            logger.debug("参数校验失败: %s", detail)
            return MockResult(200, self._err(err_key, api.order_prefix),
                              "参数校验失败: %s" % detail, api_desc,
                              auth_summary=auth_summary, source_code=source_code,
                              api_code=api.api_code)

        match_field, match_value = self._match_info(api, params)
        content, scenario, matched_file = source.response_store.resolve(api.api_code, match_value)
        delay = 0
        if content is None:
            matched_file = ""
            payload = resp.build(result=None)
            hit = "无匹配场景且无默认报文 -> 返回空结果"
        else:
            outcome = self._file_to_outcome(content)
            _http, payload, delay = self._build_from_outcome(api, outcome, params)
            if scenario == "_default":
                hit = "未命中场景(%s=%s) -> 返回默认报文(_default)" % (match_field, match_value)
            else:
                hit = "命中报文文件「%s」(%s=%s)" % (scenario, match_field, match_value)

        global_delay = self._to_int((self.config.get("server") or {}).get("responseDelayMs"), 0)
        delay = max(delay, global_delay)
        if delay > 0:
            time.sleep(delay / 1000.0)
        return MockResult(200, payload, hit, api_desc, delay, auth_summary,
                          source_code=source_code, api_code=api.api_code,
                          matched_value=match_value, auth_ok=auth_result.ok,
                          matched_file=matched_file)

    # -------------------------------------------------- raw 信封（原样直出）
    def _handle_raw(self, api, method, headers, params, auth_result, api_desc, source_code):
        if not auth_result.ok:
            raw_err = {"success": False, "code": auth_result.error_key,
                       "message": auth_result.detail}
            return MockResult(401, raw_err, "鉴权失败", api_desc,
                              auth_summary=auth_result.summary(), source_code=source_code,
                              api_code=api.api_code, auth_ok=False)
        ok, err_key, detail = self._validate_match(api, params)
        if not ok:
            return MockResult(400, {"success": False, "code": err_key, "message": detail},
                              "参数校验失败", api_desc, auth_summary=auth_result.summary(),
                              source_code=source_code, api_code=api.api_code, auth_ok=True)

        match_field, match_value = self._match_info(api, params)
        content, scenario, matched_file = api.source.response_store.resolve(api.api_code, match_value)
        if content is None:
            return MockResult(404, {"success": False, "code": "NOT_FOUND",
                                    "message": "无匹配报文(且无可用的 _default)"},
                              "无匹配报文", api_desc, auth_summary=auth_result.summary(),
                              source_code=source_code, api_code=api.api_code,
                              matched_value=match_value, auth_ok=True)
        hit = "命中报文文件「%s」(%s=%s)" % (scenario, match_field, match_value) \
            if scenario != "_default" \
            else "未命中场景(%s=%s) -> 返回默认报文(_default)" % (match_field, match_value)
        return MockResult(200, content, hit, api_desc, 0, auth_summary=auth_result.summary(),
                          source_code=source_code, api_code=api.api_code,
                          matched_value=match_value, auth_ok=True,
                          matched_file=matched_file)
