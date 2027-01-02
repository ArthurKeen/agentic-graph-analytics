"""Report text as HTML, for the HTML download of a report (FR-42).

Report sections hold Markdown. The workspace shows it with
``frontend/src/components/workspace/MarkdownView.tsx``, and this follows the same
rules, so a downloaded report reads like the one on screen. It also draws tables,
keeps single line breaks, and reads ``_text_`` as italic, because the report
generator writes all three.

Everything is escaped, and no links or images are made, so text cannot add markup
of its own. Anything not recognised is shown as it was written.
"""

import html
import re
from typing import List

_FENCE = re.compile(r"^```")
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_BULLET = re.compile(r"^\s*[-*•]\s+")
_NUMBERED = re.compile(r"^\s*(\d{1,9})\.\s+")
_TABLE_RULE = re.compile(r"^\s*\|(\s*:?-+:?\s*\|)+\s*$")
# The marks must touch the text and stand outside a word, so that names such as
# uc_001_results and sums such as 2 * 3 * 4 stay as they are.
_INLINE = re.compile(
    r"`(?P<code>[^`\n]+)`"
    r"|(?<!\w)\*\*(?!\s)(?P<bold>[^*\n]+)(?<!\s)\*\*"
    r"|(?<![\w*])\*(?![\s*])(?P<star>[^*\n]+)(?<!\s)\*(?![\w*])"
    r"|(?<!\w)_(?![\s_])(?P<underscore>[^_\n]+)(?<!\s)_(?!\w)"
)
# Headings inside a section come below its own title, which is an <h3>.
_SECTION_HEADING_LEVEL = 3


def markdown_to_html(text: str) -> str:
    """``text`` as HTML blocks: paragraphs, lists, tables, headings and code."""

    lines = text.replace("\r\n", "\n").split("\n")
    blocks: List[str] = []
    i = 0
    while i < len(lines):
        start = i
        if not lines[i].strip():
            i += 1
        elif _FENCE.match(lines[i]):
            i += 1
            while i < len(lines) and not _FENCE.match(lines[i]):
                i += 1
            code = "\n".join(lines[start + 1 : i])
            blocks.append(f"<pre>{html.escape(code)}</pre>")
            i += 1
        elif heading := _HEADING.match(lines[i]):
            level = min(_SECTION_HEADING_LEVEL + len(heading[1]), 6)
            blocks.append(f"<h{level}>{_inline(heading[2])}</h{level}>")
            i += 1
        elif _is_table(lines, i):
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                i += 1
            blocks.append(_table(lines[start:i]))
        elif _BULLET.match(lines[i]) or _NUMBERED.match(lines[i]):
            marker = _BULLET if _BULLET.match(lines[i]) else _NUMBERED
            while i < len(lines) and (
                marker.match(lines[i]) or _continues_item(lines[i])
            ):
                i += 1
            blocks.append(_list(lines[start:i], marker))
        else:
            i += 1
            while i < len(lines) and not _starts_block(lines, i):
                i += 1
            blocks.append(f"<p>{_lines(lines[start:i])}</p>")
    return "".join(blocks)


def _starts_block(lines: List[str], i: int) -> bool:
    """Whether line ``i`` ends the paragraph before it."""

    return (
        not lines[i].strip()
        or any(p.match(lines[i]) for p in (_FENCE, _HEADING, _BULLET, _NUMBERED))
        or _is_table(lines, i)
    )


def _is_table(lines: List[str], i: int) -> bool:
    return (
        lines[i].lstrip().startswith("|")
        and i + 1 < len(lines)
        and bool(_TABLE_RULE.match(lines[i + 1]))
    )


def _continues_item(line: str) -> bool:
    """Whether an indented line is more text for the list item above it."""

    return bool(re.match(r"\s+\S", line)) and not (
        _BULLET.match(line) or _NUMBERED.match(line)
    )


def _list(lines: List[str], marker: "re.Pattern[str]") -> str:
    items: List[List[str]] = []
    for line in lines:
        if marker.match(line):
            items.append([marker.sub("", line, count=1)])
        else:
            items[-1].append(line.strip())
    body = "".join(f"<li>{_lines(item)}</li>" for item in items)
    first = _NUMBERED.match(lines[0]) if marker is _NUMBERED else None
    if first is None:
        return f"<ul>{body}</ul>"
    # A list that blank lines interrupt goes on counting.
    start = "" if int(first[1]) == 1 else f' start="{int(first[1])}"'
    return f"<ol{start}>{body}</ol>"


def _table(lines: List[str]) -> str:
    def row(line: str, tag: str) -> str:
        cells = line.strip().removeprefix("|").removesuffix("|").split("|")
        return (
            "<tr>"
            + "".join(f"<{tag}>{_inline(cell.strip())}</{tag}>" for cell in cells)
            + "</tr>"
        )

    return (
        f"<table><thead>{row(lines[0], 'th')}</thead><tbody>"
        + "".join(row(line, "td") for line in lines[2:])
        + "</tbody></table>"
    )


def _lines(lines: List[str]) -> str:
    return "<br/>".join(_inline(line) for line in lines)


def _inline(text: str) -> str:
    parts: List[str] = []
    end = 0
    for match in _INLINE.finditer(text):
        parts.append(html.escape(text[end : match.start()]))
        if match["code"] is not None:
            parts.append(f"<code>{html.escape(match['code'])}</code>")
        elif match["bold"] is not None:
            parts.append(f"<strong>{_inline(match['bold'])}</strong>")
        else:
            parts.append(f"<em>{_inline(match['star'] or match['underscore'])}</em>")
        end = match.end()
    parts.append(html.escape(text[end:]))
    return "".join(parts)
