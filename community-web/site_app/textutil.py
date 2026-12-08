"""检索归一、正文分块和转义后的 HTML。"""

from __future__ import annotations

import hashlib
import html
import re
import unicodedata

_FENCE = re.compile(r"```[a-zA-Z0-9]*\n(.*?)```", re.S)
_DISPLAY_OR_CODE = re.compile(r"`(?:(?!\n\s*\n)[^`])+`|\$\$(.+?)\$\$", re.S)
# 顺序即优先级：公式 > 行内代码 > 链接 > 反斜杠转义 > 三星 > 双星 > 单星。
_INLINE = re.compile(
    r"\\\((.+?)\\\)"
    r"|`([^`]+)`"
    r"|\[([^\]]+)\]\(([^)\s]+)\)"
    r"|\\([*`|])"
    r"|\*\*\*(?!\s)((?:\\.|(?!\*\*\*)[^\n])+?)(?<![\\\s])\*\*\*"
    r"|\*\*(?!\s)((?:\\.|(?!\*\*)[^\n])+?)(?<![\\\s])\*\*"
    r"|(?<!\*)\*(?!\s)((?:\\.|[^*\n])+?)(?<![\\\s])\*(?!\*)"
)

_HEADING = re.compile(r"^(#{1,3})[ \t]+(\S.*?)[ \t]*$")
_QUOTE = re.compile(r"^>[ \t]?(.*)$")
_BULLET = re.compile(r"^[-*+][ \t]+(\S.*?)[ \t]*$")
_ORDERED = re.compile(r"^\d{1,9}[.)][ \t]+(\S.*?)[ \t]*$")
_SEPARATOR_CELL = re.compile(r":?-+:?")


def normalize_query(value: str) -> str:
    text = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(text.split())


def content_digest(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def parse_blocks(source: str) -> list[dict]:
    blocks: list[dict] = []
    cursor = 0
    for match in _FENCE.finditer(source):
        if match.start() > cursor:
            blocks.extend(_prose(source[cursor:match.start()]))
        blocks.append({"type": "code", "text": match.group(1).strip("\n")})
        cursor = match.end()
    if cursor < len(source):
        blocks.extend(_prose(source[cursor:]))
    return blocks


def _prose(source: str) -> list[dict]:
    blocks: list[dict] = []
    cursor = 0
    for match in _DISPLAY_OR_CODE.finditer(source):
        if match.group(1) is None:
            continue
        if match.start() > cursor:
            blocks.extend(_paragraphs(source[cursor:match.start()]))
        blocks.append({"type": "formula", "display": True, "text": match.group(1).strip()})
        cursor = match.end()
    if cursor < len(source):
        blocks.extend(_paragraphs(source[cursor:]))
    return blocks


def _paragraphs(source: str) -> list[dict]:
    """按行切块：表格 / 标题 / 引用 / 列表 / 段落，其余行仍按单换行折叠成空格。"""
    lines = source.split("\n")
    blocks: list[dict] = []
    index = 0
    total = len(lines)
    while index < total:
        line = lines[index]
        if not line.strip():
            index += 1
            continue

        table = _table(lines, index)
        if table is not None:
            blocks.append(table[0])
            index = table[1]
            continue

        heading = _HEADING.match(line)
        if heading:
            inlines = _inlines(heading.group(2))
            if inlines:
                blocks.append({"type": "heading", "level": len(heading.group(1)) + 2, "inlines": inlines})
            index += 1
            continue

        if _QUOTE.match(line):
            items: list[list[dict]] = []
            current: list[str] = []
            while index < total:
                quoted = _QUOTE.match(lines[index])
                if not quoted:
                    break
                text = quoted.group(1).strip()
                if text:
                    current.append(text)
                elif current:
                    items.append(_inlines(" ".join(current)))
                    current = []
                index += 1
            if current:
                items.append(_inlines(" ".join(current)))
            items = [item for item in items if item]
            if items:
                blocks.append({"type": "quote", "items": items})
            continue

        bullet = _BULLET.match(line)
        ordered = None if bullet else _ORDERED.match(line)
        if bullet or ordered:
            pattern = _BULLET if bullet else _ORDERED
            items = []
            while index < total:
                item = pattern.match(lines[index])
                if not item:
                    break
                inlines = _inlines(item.group(1))
                if inlines:
                    items.append(inlines)
                index += 1
            if items:
                blocks.append({"type": "list", "ordered": bool(ordered), "items": items})
            continue

        chunk: list[str] = []
        while index < total:
            candidate = lines[index]
            if not candidate.strip():
                break
            if chunk and _starts_block(lines, index):
                break
            chunk.append(candidate.strip())
            index += 1
        inlines = _inlines(" ".join(chunk))
        if inlines:
            blocks.append({"type": "paragraph", "inlines": inlines})
    return blocks


def _starts_block(lines: list[str], index: int) -> bool:
    line = lines[index]
    if _HEADING.match(line) or _QUOTE.match(line) or _BULLET.match(line) or _ORDERED.match(line):
        return True
    return _is_table_start(lines, index)


def _split_row(text: str) -> list[str] | None:
    stripped = text.strip()
    if not stripped.startswith("|"):
        return None
    if stripped.endswith("|") and not stripped.endswith("\\|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", stripped[1:])]


def _is_table_start(lines: list[str], index: int) -> bool:
    if index + 1 >= len(lines):
        return False
    head = _split_row(lines[index])
    separator = _split_row(lines[index + 1])
    if head is None or separator is None:
        return False
    if len(head) != len(separator) or not separator:
        return False
    return all(_SEPARATOR_CELL.fullmatch(cell) for cell in separator)


def _table(lines: list[str], index: int) -> tuple[dict, int] | None:
    if not _is_table_start(lines, index):
        return None
    head = _split_row(lines[index]) or []
    width = len(head)
    rows: list[list[list[dict]]] = []
    cursor = index + 2
    while cursor < len(lines):
        cells = _split_row(lines[cursor])
        if cells is None:
            break
        padded = (cells + [""] * width)[:width]
        rows.append([_inlines(cell) for cell in padded])
        cursor += 1
    block = {
        "type": "table",
        "head": [_inlines(cell) for cell in head],
        "rows": rows,
    }
    return block, cursor


def _inlines(source: str) -> list[dict]:
    items: list[dict] = []
    cursor = 0
    for match in _INLINE.finditer(source):
        if match.start() > cursor:
            items.append({"type": "text", "text": source[cursor:match.start()]})
        if match.group(1) is not None:
            items.append({"type": "formula", "text": match.group(1)})
        elif match.group(2) is not None:
            items.append({"type": "code", "text": match.group(2)})
        elif match.group(3) is not None:
            href = match.group(4)
            if _safe_href(href):
                items.append({"type": "link", "text": match.group(3), "href": href})
            else:
                items.append({"type": "text", "text": match.group(0)})
        elif match.group(5) is not None:
            items.append({"type": "text", "text": match.group(5)})
        elif match.group(6) is not None:
            items.append({"type": "strongem", "inlines": _inlines(match.group(6))})
        elif match.group(7) is not None:
            items.append({"type": "strong", "inlines": _inlines(match.group(7))})
        elif match.group(8) is not None:
            items.append({"type": "em", "inlines": _inlines(match.group(8))})
        cursor = match.end()
    if cursor < len(source):
        items.append({"type": "text", "text": source[cursor:]})
    return [item for item in items if item.get("text") != "" and item.get("inlines") != []]


def _safe_href(href: str) -> bool:
    return href.startswith("/") and not href.startswith("//") or href.startswith("https://")


def render_blocks(blocks: list[dict]) -> str:
    parts: list[str] = []
    for block in blocks:
        kind = block["type"]
        if kind == "formula":
            parts.append(
                '<div class="formula-scroll"><code class="formula-src">'
                + html.escape(block["text"])
                + "</code></div>"
            )
        elif kind == "code":
            parts.append(
                '<pre class="code-block"><code>' + html.escape(block["text"]) + "</code></pre>"
            )
        elif kind == "paragraph":
            parts.append("<p>" + _join(block["inlines"]) + "</p>")
        elif kind == "heading":
            level = block["level"]
            parts.append(f"<h{level}>" + _join(block["inlines"]) + f"</h{level}>")
        elif kind == "quote":
            parts.append(
                '<blockquote class="md-quote">'
                + "".join("<p>" + _join(item) + "</p>" for item in block["items"])
                + "</blockquote>"
            )
        elif kind == "list":
            tag = "ol" if block["ordered"] else "ul"
            parts.append(
                f'<{tag} class="md-list">'
                + "".join("<li>" + _join(item) + "</li>" for item in block["items"])
                + f"</{tag}>"
            )
        elif kind == "table":
            head = "".join("<th>" + _join(cell) + "</th>" for cell in block["head"])
            body = "".join(
                "<tr>" + "".join("<td>" + _join(cell) + "</td>" for cell in row) + "</tr>"
                for row in block["rows"]
            )
            parts.append(
                '<div class="md-table"><table><thead><tr>'
                + head
                + "</tr></thead><tbody>"
                + body
                + "</tbody></table></div>"
            )
    return "".join(parts)


def _join(inlines: list[dict]) -> str:
    return "".join(_inline_html(item) for item in inlines)


def _inline_html(item: dict) -> str:
    kind = item["type"]
    if kind == "text":
        return html.escape(item["text"])
    if kind == "formula":
        return (
            '<span class="formula-scroll formula-inline"><code class="formula-src">'
            + html.escape(item["text"])
            + "</code></span>"
        )
    if kind == "code":
        return "<code>" + html.escape(item["text"]) + "</code>"
    if kind == "strong":
        return "<strong>" + _join(item["inlines"]) + "</strong>"
    if kind == "em":
        return "<em>" + _join(item["inlines"]) + "</em>"
    if kind == "strongem":
        return "<strong><em>" + _join(item["inlines"]) + "</em></strong>"
    return (
        '<a href="'
        + html.escape(item["href"], quote=True)
        + '">'
        + html.escape(item["text"])
        + "</a>"
    )


def format_occurred(value: str, precision: str) -> str:
    if precision == "year":
        return value[:4]
    if precision == "month":
        return value[:7]
    if precision == "day":
        return value[:10]
    raise ValueError(precision)
