"""检索归一、正文分块和转义后的 HTML。"""

from __future__ import annotations

import hashlib
import html
import re
import unicodedata

_FENCE = re.compile(r"```[a-zA-Z0-9]*\n(.*?)```", re.S)
_DISPLAY_OR_CODE = re.compile(r"`(?:(?!\n\s*\n)[^`])+`|\$\$(.+?)\$\$", re.S)
_INLINE = re.compile(r"\\\((.+?)\\\)|`([^`]+)`|\[([^\]]+)\]\(([^)\s]+)\)")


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
    blocks = []
    for chunk in re.split(r"\n\s*\n", source.strip()):
        if not chunk.strip():
            continue
        inlines = _inlines(re.sub(r"\s*\n\s*", " ", chunk.strip()))
        if inlines:
            blocks.append({"type": "paragraph", "inlines": inlines})
    return blocks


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
        else:
            href = match.group(4)
            if _safe_href(href):
                items.append({"type": "link", "text": match.group(3), "href": href})
            else:
                items.append({"type": "text", "text": match.group(0)})
        cursor = match.end()
    if cursor < len(source):
        items.append({"type": "text", "text": source[cursor:]})
    return [item for item in items if item.get("text") != ""]


def _safe_href(href: str) -> bool:
    return href.startswith("/") and not href.startswith("//") or href.startswith("https://")


def render_blocks(blocks: list[dict]) -> str:
    parts: list[str] = []
    for block in blocks:
        if block["type"] == "formula":
            parts.append(
                '<div class="formula-scroll"><code class="formula-src">'
                + html.escape(block["text"])
                + "</code></div>"
            )
        elif block["type"] == "code":
            parts.append(
                '<pre class="code-block"><code>' + html.escape(block["text"]) + "</code></pre>"
            )
        elif block["type"] == "paragraph":
            parts.append("<p>" + "".join(_inline_html(item) for item in block["inlines"]) + "</p>")
    return "".join(parts)


def _inline_html(item: dict) -> str:
    if item["type"] == "text":
        return html.escape(item["text"])
    if item["type"] == "formula":
        return (
            '<span class="formula-scroll formula-inline"><code class="formula-src">'
            + html.escape(item["text"])
            + "</code></span>"
        )
    if item["type"] == "code":
        return "<code>" + html.escape(item["text"]) + "</code>"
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
