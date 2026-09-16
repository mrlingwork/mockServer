# -*- coding: utf-8 -*-
"""
迁移脚本：把旧版「规则引擎」配置 config/mock/*.{json,yaml,yml}
转换为新版「文件化报文」目录 responses/<apiCode>/<场景名>.json。

规则：
  - 每个旧规则 -> 一个报文文件；文件名 = 主匹配参数值（contains 直接用，in 取最短值）。
  - 命中关键字即「请求参数包含该文件名」。
  - default 规则 -> _default.json（兜底报文）。
  - 仅含 status 的规则 -> 错误报文 {"Status":..., "Message":...}。
  - 多条件规则（含次级匹配，如 searchType/level/status/areaCode）只保留主参数条件，次级忽略并告警。
  - 不支持的算子（如 regex）或其它异常情况跳过并告警。

运行：python3 tools/migrate_mock_to_responses.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
MOCK_DIR = os.path.join(BASE, "config", "mock")
RESP_DIR = os.path.join(BASE, "responses")

# 每个接口的主匹配参数（取自旧 mock 文件中的 match 键）
PRIMARY_PARAM = {
    "410": "keyword",
    "886": "searchKey",
    "731": "searchKey",
    "732": "searchKey",
    "733": "searchKey",
    "735": "searchKey",
    "642": "keyWord",
    "880": "searchKey",
}


def load_structured(path):
    ext = os.path.splitext(path)[1].lower()
    with open(path, "rb") as fp:
        text = fp.read().decode("utf-8-sig")
    if ext in (".yaml", ".yml"):
        try:
            import yaml
            return yaml.safe_load(text)
        except Exception:
            sys.path.insert(0, os.path.join(BASE, "src"))
            from qccmock import yamlmini
            return yamlmini.loads(text)
    return json.loads(text)


def api_code_of(filename):
    return filename.split("-")[0].split(".")[0]


def choose_filename(op, value):
    if op == "contains":
        return value if isinstance(value, str) else None
    if op == "in":
        if isinstance(value, (list, tuple)) and value:
            # 取最短值，最可能被查询串包含
            return min((str(v) for v in value), key=len)
        return str(value) if value else None
    return None  # 不支持的算子


def main():
    if not os.path.isdir(MOCK_DIR):
        print("未找到 config/mock 目录，跳过迁移。")
        return 0

    written = 0
    skipped = 0
    for name in sorted(os.listdir(MOCK_DIR)):
        if name.startswith("."):
            continue
        ext = os.path.splitext(name)[1].lower()
        if ext not in (".json", ".yaml", ".yml"):
            continue
        api = api_code_of(name)
        primary = PRIMARY_PARAM.get(api, "keyword")
        data = load_structured(os.path.join(MOCK_DIR, name)) or {}
        folder = os.path.join(RESP_DIR, api)
        os.makedirs(folder, exist_ok=True)

        # 默认报文
        default = data.get("default")
        if isinstance(default, dict) and "result" in default:
            out = os.path.join(folder, "_default.json")
            with open(out, "w", encoding="utf-8") as fp:
                json.dump(default["result"], fp, ensure_ascii=False, indent=2)
            written += 1
            print("  [%s] _default.json" % api)

        for rule in (data.get("rules") or []):
            match = rule.get("match") or {}
            cond = match.get(primary)
            if not isinstance(cond, dict):
                print("  [跳过] %s 规则「%s」：缺少主匹配参数 %s"
                      % (api, rule.get("name", "?"), primary))
                skipped += 1
                continue
            op = cond.get("op", "eq")
            value = cond.get("value")
            secondary = {k: v for k, v in match.items() if k != primary}
            if secondary:
                print("  [告警] %s 规则「%s」含多条件，仅保留主参数 %s（忽略 %s）"
                      % (api, rule.get("name", "?"), primary, ",".join(secondary.keys())))
            fname = choose_filename(op, value)
            if not fname:
                print("  [跳过] %s 规则「%s」：不支持的算子 %s"
                      % (api, rule.get("name", "?"), op))
                skipped += 1
                continue
            fname = fname.strip()
            if not fname:
                skipped += 1
                continue

            if "result" in rule:
                content = rule["result"]
            elif "status" in rule:
                content = {
                    "Status": str(rule["status"]),
                    "Message": rule.get("message") or "【有效请求】查询无结果",
                }
                if rule.get("delayMs"):
                    content["delayMs"] = rule["delayMs"]
            else:
                print("  [跳过] %s 规则「%s」：既无 result 也无 status"
                      % (api, rule.get("name", "?")))
                skipped += 1
                continue

            out = os.path.join(folder, fname + ".json")
            if os.path.exists(out):
                print("  [跳过] %s 文件「%s.json」已存在（命中冲突）" % (api, fname))
                skipped += 1
                continue
            with open(out, "w", encoding="utf-8") as fp:
                json.dump(content, fp, ensure_ascii=False, indent=2)
            written += 1
            print("  [%s] %s.json" % (api, fname))

    print("\n迁移完成：写入 %d 个报文文件，跳过 %d 条规则。" % (written, skipped))
    return 0


if __name__ == "__main__":
    sys.exit(main())
