# -*- coding: utf-8 -*-
"""
响应报文构造：统一 Status / Message / OrderNumber / Paging / Result 结构。

对齐企查查官网示例报文，例如：
{
    "Status": "200",
    "Message": "查询成功",
    "OrderNumber": "ECIBRANCH2020042117372044921323",
    "Paging": {"PageSize": 10, "PageIndex": 1, "TotalRecords": 1},
    "Result": [...]
}
"""

from __future__ import unicode_literals

import collections
import datetime
import json
import random

SUCCESS_STATUS = "200"
SUCCESS_MESSAGE = "查询成功"


def gen_order_number(prefix):
    """生成订单号：接口前缀(大写) + yyyyMMddHHmmss + 8 位随机数字。"""
    stamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    tail = "".join([str(random.randint(0, 9)) for _ in range(8)])
    return "%s%s%s" % ((prefix or "QCCMOCK").upper(), stamp, tail)


def build(status=SUCCESS_STATUS, message=SUCCESS_MESSAGE, order_number=None,
          result=None, paging=None, extra=None):
    """按官方字段顺序构造报文。"""
    payload = collections.OrderedDict()
    payload["Status"] = str(status)
    payload["Message"] = message
    if order_number:
        payload["OrderNumber"] = order_number
    if paging is not None:
        payload["Paging"] = paging
    if result is not None:
        payload["Result"] = result
    for key, value in (extra or {}).items():
        payload[key] = value
    return payload


def build_error(error_conf, order_prefix=None, extra=None):
    """根据 config.errorCode 中的定义构造错误报文。"""
    conf = error_conf or {}
    return build(status=conf.get("status", "199"),
                 message=conf.get("message", "【无效请求】系统未知错误，请联系技术客服"),
                 order_number=gen_order_number(order_prefix) if order_prefix else None,
                 result=None, paging=None, extra=extra)


def make_paging(page_index, page_size, total):
    paging = collections.OrderedDict()
    paging["PageSize"] = page_size
    paging["PageIndex"] = page_index
    paging["TotalRecords"] = total
    return paging


def slice_page(items, page_index, page_size, declared_total=None):
    """对列表结果做分页切片。

    declared_total：报文里显式声明的总数（Paging.TotalRecords）。零配置自动识别——
    大于数组实际长度时以它为准，便于表达「本页只放几条、总数 N」的联调场景；
    小于数组长度时忽略，避免报文写小了导致前端翻到空页。
    """
    total = len(items)
    if declared_total is not None and declared_total > total:
        total = declared_total
    if page_size <= 0:
        return items, make_paging(page_index, total, total)
    start = max(0, (page_index - 1) * page_size)
    end = start + page_size
    return items[start:end], make_paging(page_index, page_size, total)


def dumps(payload, pretty=False):
    if pretty:
        return json.dumps(payload, ensure_ascii=False, indent=2)
    return json.dumps(payload, ensure_ascii=False)
