# -*- coding: utf-8 -*-
"""
调用记录（请求审计）内存环形缓冲。

- 仅保存在内存，最多保留 maxlen 条，防止无限增长；重启即清空。
- 每次 Mock 请求结束后由 server 层埋点记录一条。
- 支持按 数据源(source) / 业务状态(bizStatus) / 关键字(q) 过滤查询。
"""

from __future__ import unicode_literals

import threading
from collections import deque


class CallLog(object):
    def __init__(self, maxlen=500):
        self._lock = threading.Lock()
        self._buf = deque(maxlen=maxlen)
        self.maxlen = maxlen

    def record(self, entry):
        """entry: dict，至少含 time/method/path/source/apiCode/httpStatus/bizStatus/costMs/client/authOk/matchedValue/authSummary/ruleHit。"""
        with self._lock:
            self._buf.append(entry)

    def clear(self):
        with self._lock:
            self._buf.clear()

    def query(self, source=None, biz_status=None, q=None, limit=100):
        """返回最近 limit 条（按时间倒序），可按 source / bizStatus / 关键字过滤。

        q 模糊匹配 path / apiCode / matchedValue / matchedFile / client。
        """
        source = (source or "").strip()
        biz_status = (biz_status or "").strip()
        q = (q or "").strip().lower()
        out = []
        with self._lock:
            items = list(self._buf)
        items.reverse()  # 最新在前
        for e in items:
            if source and e.get("source") != source:
                continue
            if biz_status and str(e.get("bizStatus")) != biz_status:
                continue
            if q:
                hay = "%s %s %s %s %s" % (e.get("path", ""), e.get("apiCode", ""),
                                          e.get("matchedValue", ""), e.get("matchedFile", ""),
                                          e.get("client", ""))
                if q not in hay.lower():
                    continue
            out.append(e)
            if len(out) >= limit:
                break
        return out

    def size(self):
        with self._lock:
            return len(self._buf)
