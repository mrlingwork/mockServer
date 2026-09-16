#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
企查查开放平台 HTTPS Mock 接口服务 —— 启动入口

用法:
    python3 run.py                    # 按 config/server.json 启动（HTTPS）
    python3 run.py --http -p 8080     # 明文 HTTP 调试模式
    python3 run.py --check            # 仅校验配置与规则
    python3 run.py --gen-cert         # 生成自签名证书
"""

import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE_DIR, "src"))
os.environ.setdefault("QCCMOCK_HOME", BASE_DIR)

if sys.version_info < (3, 6):
    sys.stderr.write("需要 Python 3.6 及以上版本，当前为 %s\n" % sys.version.split()[0])
    sys.exit(1)

from qccmock.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
