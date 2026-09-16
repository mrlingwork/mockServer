# -*- coding: utf-8 -*-
"""
yamlmini —— 极简 YAML 子集解析器（零依赖回退方案）

设计目标：
    在未安装 PyYAML 的环境（如最小化安装的麒麟/CentOS）中，仍可解析 Mock 规则
    配置常用的 YAML 子集。若环境中存在 PyYAML，loader 会优先使用 PyYAML。

支持的语法子集：
    - 注释（# 开头，或行内非引号中的 #）
    - 映射：key: value / 嵌套映射（缩进）
    - 序列：- item / - key: value（内联映射项）
    - 标量：字符串（裸串、单引号、双引号）、整数、浮点、布尔、null/~
    - 内联集合：[a, b, c] 与 {a: 1, b: 2}
    - 块标量：| 、|- 、> 、>-
    - 文档分隔符 --- （仅取第一个文档）

不支持：锚点/引用（&/*）、复杂键、多文档、标签（!!）等高级特性。
如需完整 YAML 能力，请安装 PyYAML（pip install pyyaml）。
"""

from __future__ import unicode_literals

import re


class YamlMiniError(Exception):
    """YAML 子集解析异常。"""


class _Line(object):
    __slots__ = ("indent", "text", "lineno")

    def __init__(self, indent, text, lineno):
        self.indent = indent
        self.text = text
        self.lineno = lineno

    def __repr__(self):  # pragma: no cover - 仅调试用
        return "<_Line %d:%d %r>" % (self.lineno, self.indent, self.text)


_INT_RE = re.compile(r"^[-+]?\d+$")
_FLOAT_RE = re.compile(r"^[-+]?(\d+\.\d*|\.\d+|\d+)([eE][-+]?\d+)?$")


def _strip_comment(raw):
    """去掉行尾注释，忽略引号内的 #。"""
    out = []
    quote = None
    i = 0
    while i < len(raw):
        ch = raw[i]
        if quote:
            out.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < len(raw):
                out.append(raw[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = None
        else:
            if ch in ("'", '"'):
                quote = ch
                out.append(ch)
            elif ch == "#":
                # 仅当 # 前是行首或空白时才视作注释
                if not out or out[-1] in (" ", "\t"):
                    break
                out.append(ch)
            else:
                out.append(ch)
        i += 1
    return "".join(out).rstrip()


def _split_key(text):
    """拆分 `key: value`，返回 (key, has_colon, value)。忽略引号内的冒号。"""
    quote = None
    i = 0
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\" and quote == '"':
                i += 2
                continue
            if ch == quote:
                quote = None
        else:
            if ch in ("'", '"'):
                quote = ch
            elif ch == ":":
                after = text[i + 1:i + 2]
                if after in ("", " ", "\t"):
                    return text[:i].strip(), True, text[i + 1:].strip()
        i += 1
    return text.strip(), False, ""


def _unquote(token):
    if len(token) >= 2 and token[0] == token[-1] and token[0] in ("'", '"'):
        body = token[1:-1]
        if token[0] == '"':
            body = (body.replace("\\n", "\n").replace("\\t", "\t")
                        .replace('\\"', '"').replace("\\\\", "\\"))
        else:
            body = body.replace("''", "'")
        return body
    return None


def _split_inline(body, close):
    """按顶层逗号切分内联集合内容。"""
    parts = []
    depth = 0
    quote = None
    buf = []
    for ch in body:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
        elif ch in "[{":
            depth += 1
            buf.append(ch)
        elif ch in "]}":
            depth -= 1
            buf.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    if close:
        pass
    return [p for p in parts if p != ""]


def _parse_scalar(token):
    token = token.strip()
    if token == "":
        return None
    unq = _unquote(token)
    if unq is not None:
        return unq
    if token.startswith("[") and token.endswith("]"):
        return [_parse_scalar(x) for x in _split_inline(token[1:-1], "]")]
    if token.startswith("{") and token.endswith("}"):
        result = {}
        for item in _split_inline(token[1:-1], "}"):
            k, has_colon, v = _split_key(item)
            if not has_colon:
                raise YamlMiniError("内联映射格式错误: %r" % item)
            key = _unquote(k)
            result[key if key is not None else k] = _parse_scalar(v)
        return result
    low = token.lower()
    if low in ("null", "~", "none"):
        return None
    if low == "true":
        return True
    if low == "false":
        return False
    if _INT_RE.match(token):
        return int(token)
    if _FLOAT_RE.match(token) and not _INT_RE.match(token):
        try:
            return float(token)
        except ValueError:
            return token
    return token


def _tokenize(text):
    lines = []
    for no, raw in enumerate(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1):
        if raw.strip() in ("---", "..."):
            if lines:
                break
            continue
        stripped = _strip_comment(raw)
        if stripped.strip() == "":
            lines.append(_Line(-1, "", no))  # 空行占位，块标量需要
            continue
        indent = len(raw) - len(raw.lstrip(" \t"))
        lines.append(_Line(indent, stripped.strip(), no))
    return lines


def _skip_blank(lines, pos):
    while pos < len(lines) and lines[pos].indent == -1:
        pos += 1
    return pos


def _read_block_scalar(lines, pos, parent_indent, style):
    """读取 | / > 块标量。"""
    chunks = []
    base_indent = None
    while pos < len(lines):
        line = lines[pos]
        if line.indent == -1:
            chunks.append("")
            pos += 1
            continue
        if line.indent <= parent_indent:
            break
        if base_indent is None:
            base_indent = line.indent
        pad = " " * max(0, line.indent - base_indent)
        chunks.append(pad + line.text)
        pos += 1
    while chunks and chunks[-1] == "":
        chunks.pop()
    if style.startswith("|"):
        value = "\n".join(chunks)
    else:
        value = " ".join([c for c in chunks if c != ""])
    if not style.endswith("-"):
        value += "\n"
    return value, pos


def _parse_node(lines, pos, indent):
    pos = _skip_blank(lines, pos)
    if pos >= len(lines):
        return None, pos
    if lines[pos].text.startswith("- ") or lines[pos].text == "-":
        return _parse_seq(lines, pos, indent)
    return _parse_map(lines, pos, indent)


def _parse_value_after_colon(lines, pos, indent, rest):
    """处理 `key:` 之后的值（同行标量 / 下一层块）。返回 (value, next_pos)。"""
    if rest in ("|", "|-", "|+", ">", ">-", ">+"):
        return _read_block_scalar(lines, pos + 1, indent, rest.rstrip("+"))
    if rest != "":
        return _parse_scalar(rest), pos + 1
    nxt = _skip_blank(lines, pos + 1)
    if nxt < len(lines) and lines[nxt].indent > indent:
        return _parse_node(lines, nxt, lines[nxt].indent)
    # 同级出现的 `- ` 序列（YAML 允许序列与父键同缩进）
    if nxt < len(lines) and lines[nxt].indent == indent and lines[nxt].text.startswith("-"):
        return _parse_seq(lines, nxt, indent)
    return None, pos + 1


def _parse_map(lines, pos, indent):
    node = {}
    while True:
        pos = _skip_blank(lines, pos)
        if pos >= len(lines):
            break
        line = lines[pos]
        if line.indent < indent:
            break
        if line.indent > indent:
            raise YamlMiniError("第 %d 行缩进异常" % line.lineno)
        if line.text.startswith("- "):
            break
        key_raw, has_colon, rest = _split_key(line.text)
        if not has_colon:
            raise YamlMiniError("第 %d 行不是合法的键值对: %r" % (line.lineno, line.text))
        key = _unquote(key_raw)
        if key is None:
            key = key_raw
        value, pos = _parse_value_after_colon(lines, pos, indent, rest)
        node[key] = value
    return node, pos


def _parse_seq(lines, pos, indent):
    node = []
    while True:
        pos = _skip_blank(lines, pos)
        if pos >= len(lines):
            break
        line = lines[pos]
        if line.indent != indent or not (line.text == "-" or line.text.startswith("- ")):
            break
        rest = line.text[1:].strip()
        if rest == "":
            nxt = _skip_blank(lines, pos + 1)
            if nxt < len(lines) and lines[nxt].indent > indent:
                value, pos = _parse_node(lines, nxt, lines[nxt].indent)
            else:
                value, pos = None, pos + 1
            node.append(value)
            continue
        key_raw, has_colon, tail = _split_key(rest)
        if has_colon:
            # `- key: value` 视为以虚拟缩进开始的映射块
            inner_indent = indent + 2
            lines[pos] = _Line(inner_indent, rest, line.lineno)
            value, pos = _parse_map(lines, pos, inner_indent)
            node.append(value)
        else:
            node.append(_parse_scalar(rest))
            pos += 1
    return node, pos


def loads(text):
    """解析 YAML 文本（子集），返回 Python 对象。"""
    lines = _tokenize(text)
    pos = _skip_blank(lines, 0)
    if pos >= len(lines):
        return None
    value, _ = _parse_node(lines, pos, lines[pos].indent)
    return value


def load(path, encoding="utf-8"):
    with open(path, "rb") as fp:
        raw = fp.read().decode(encoding)
    return loads(raw)
