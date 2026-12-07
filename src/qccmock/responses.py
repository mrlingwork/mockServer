# -*- coding: utf-8 -*-
"""
文件化响应存储：每个响应报文一个文件，文件名即匹配关键词。

目录约定：
    responses/
        <apiCode>/
            _default.json     # 匹配不上时返回的默认报文
            企查查.json        # 请求匹配参数包含「企查查」即返回
            北京小桔.json
            ...

匹配规则：取请求中该接口约定的匹配参数(如 keyword / searchKey / keyWord)的值(下称「入参」)，
与各场景文件名(不含扩展名、不含 _default)做双向包含比较，不区分大小写。
命中优先级由高到低：

    1) 精确相等  文件名 == 入参
    2) 反向包含  入参 ⊂ 文件名
       例：文件 9150022574287927X3重庆腾达牧业股份有限公司.json
           入参 9150022574287927X3          -> 命中
           入参 重庆腾达牧业股份有限公司      -> 命中
    3) 正向包含  文件名 ⊂ 入参
       例：文件 企查查.json，入参 企查查科技股份有限公司 -> 命中

同一优先级内「最长匹配优先」：文件名越长越具体，优先命中；长度相同再按字典序。
    例：入参 重庆腾达牧业股份有限公司，同时存在 重庆.json 与 重庆腾达牧业.json
        -> 命中 重庆腾达牧业.json（而非字典序靠前的 重庆.json）

全部未命中 -> 返回 _default.json。

分页接口：文件里放该场景的【全部数据】，引擎按 listKey + pageIndex/pageSize 自动切片。
"""

from __future__ import unicode_literals

import os

from . import confloader

_STRUCT_EXT = (".json", ".yaml", ".yml")


class ResponseStore(object):
    def __init__(self, responses_dir):
        self.dir = responses_dir
        self._cache = {}            # api_code -> (mtime, {scenario: filepath})
        self._default_cache = {}    # api_code -> (mtime, filepath or None)

    # ----------------------------------------------------------------- 内部
    @staticmethod
    def _stat_folder(folder):
        try:
            return int(os.stat(folder).st_mtime)
        except OSError:
            return 0

    def _scan(self, api_code):
        folder = os.path.join(self.dir, api_code)
        if not os.path.isdir(folder):
            return {}, None
        scenarios = {}
        default = None
        for name in sorted(os.listdir(folder)):
            if name.startswith("."):
                continue
            base, ext = os.path.splitext(name)
            if ext.lower() not in _STRUCT_EXT:
                continue
            full = os.path.join(folder, name)
            if base == "_default":
                default = full
            else:
                scenarios[base] = full
        return scenarios, default

    def _get(self, api_code):
        folder = os.path.join(self.dir, api_code)
        mtime = self._stat_folder(folder)
        cached = self._cache.get(api_code)
        if cached and cached[0] == mtime:
            scenarios = cached[1]
            default = self._default_cache.get(api_code, (None, None))[1]
        else:
            scenarios, default = self._scan(api_code)
            self._cache[api_code] = (mtime, scenarios)
            self._default_cache[api_code] = (mtime, default)
        return scenarios, default

    def clear_cache(self):
        self._cache.clear()
        self._default_cache.clear()

    # ----------------------------------------------------------------- 匹配
    # 命中优先级（数值越大越优先）：
    #   3 精确相等   文件名 == 入参
    #   2 反向包含   入参 ⊂ 文件名（如 入参 9150022574287927X3
    #                命中 9150022574287927X3重庆腾达牧业股份有限公司.json）
    #   1 正向包含   文件名 ⊂ 入参（如 文件名 企查查 命中 入参 企查查科技股份有限公司）
    # 同优先级内「最长匹配优先」：文件名越长越具体，优先命中；再相同则按字典序。
    MATCH_EXACT = 3
    MATCH_REVERSE = 2
    MATCH_FORWARD = 1

    @staticmethod
    def _match_level(name_lower, mv_lower):
        """返回该场景文件名对入参的命中级别，0 表示未命中。"""
        if not mv_lower or not name_lower:
            return 0
        if name_lower == mv_lower:
            return ResponseStore.MATCH_EXACT
        if mv_lower in name_lower:
            return ResponseStore.MATCH_REVERSE
        if name_lower in mv_lower:
            return ResponseStore.MATCH_FORWARD
        return 0

    @classmethod
    def pick_scenario(cls, scenario_names, match_value):
        """从候选场景名中挑出最佳命中，未命中返回 None。"""
        mv_l = (match_value or "").lower()
        if not mv_l:
            return None
        hits = []
        for name in scenario_names:
            level = cls._match_level(name.lower(), mv_l)
            if level:
                # 级别降序 -> 文件名长度降序(最长匹配优先) -> 字典序升序
                hits.append((-level, -len(name), name))
        if not hits:
            return None
        hits.sort()
        return hits[0][2]

    # ----------------------------------------------------------------- 对外
    def resolve(self, api_code, match_value):
        """返回 (content_dict_or_None, scenario_name, file_name)。

        scenario_name 为 _default 表示兜底；file_name 是实际命中的报文文件名
        （含扩展名，如 ``赵六.json``），没有可用报文时为 None。
        """
        scenarios, default = self._get(api_code)
        name = self.pick_scenario(scenarios.keys(), match_value)
        if name is not None:
            path = scenarios[name]
            return confloader.load_structured_file(path), name, os.path.basename(path)
        if default:
            return confloader.load_structured_file(default), "_default", os.path.basename(default)
        return None, "_default", None

    def list_scenarios(self, api_code):
        scenarios, default = self._get(api_code)
        names = sorted(scenarios.keys())
        if default:
            names = ["_default"] + names
        return names

    def count_scenarios(self, apis):
        counts = {}
        for api in apis:
            scenarios, default = self._get(api.api_code)
            counts[api.api_code] = len(scenarios) + (1 if default else 0)
        return counts
