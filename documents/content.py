"""ドキュメント本文の構造化データ（ProseMirror / TipTap 互換の JSON）の変換。

第2段のリアルタイム同時編集（Yjs）へ移行できるよう、本文の正は
Markdown 文字列ではなくこの構造化データに置く。Markdown は書き出しと
検索用のキャッシュとしてここから生成する。

ノード: paragraph / heading / bulletList / orderedList / listItem /
blockquote / codeBlock / horizontalRule / image / table / tableRow /
tableHeader / tableCell / hardBreak / text
マーク: bold / italic / strike / code / link
"""

import re
from html import escape

_BLOCK_TYPES = {
    "paragraph",
    "heading",
    "bulletList",
    "orderedList",
    "listItem",
    "blockquote",
    "codeBlock",
    "horizontalRule",
    "image",
    "table",
    "tableRow",
    "tableHeader",
    "tableCell",
}
_INLINE_TYPES = {"text", "hardBreak", "image"}
_MARK_TYPES = {"bold", "italic", "strike", "code", "link"}
_MAX_DEPTH = 12
_IMAGE_SRC_RE = re.compile(r"^/documents/images/(\d+)/$")
_SAFE_HREF_RE = re.compile(r"^(https?://|mailto:|#|/(?!/))", re.IGNORECASE)


def empty_document():
    return {"type": "doc", "content": [{"type": "paragraph"}]}


def _clean_href(href):
    href = str(href or "").strip()
    return href if _SAFE_HREF_RE.match(href) else ""


def _clean_image_src(src):
    src = str(src or "").strip()
    if _IMAGE_SRC_RE.match(src) or re.match(r"^https?://", src, re.IGNORECASE):
        return src
    return ""


def _normalize_node(node, depth=0):
    if not isinstance(node, dict) or depth > _MAX_DEPTH:
        return None
    node_type = node.get("type")
    if node_type not in _BLOCK_TYPES and node_type not in _INLINE_TYPES:
        return None

    cleaned = {"type": node_type}
    attrs = node.get("attrs") if isinstance(node.get("attrs"), dict) else {}

    if node_type == "heading":
        try:
            level = int(attrs.get("level", 2))
        except (TypeError, ValueError):
            level = 2
        cleaned["attrs"] = {"level": min(6, max(1, level))}
    elif node_type == "orderedList":
        try:
            start = int(attrs.get("start", 1))
        except (TypeError, ValueError):
            start = 1
        if start != 1:
            cleaned["attrs"] = {"start": max(1, start)}
    elif node_type == "image":
        src = _clean_image_src(attrs.get("src"))
        if not src:
            return None
        cleaned["attrs"] = {"src": src, "alt": str(attrs.get("alt") or "")[:300]}
        return cleaned
    elif node_type == "text":
        text = node.get("text")
        if not isinstance(text, str) or text == "":
            return None
        cleaned["text"] = text
        marks = []
        for mark in node.get("marks") or []:
            if not isinstance(mark, dict) or mark.get("type") not in _MARK_TYPES:
                continue
            if mark["type"] == "link":
                href = _clean_href((mark.get("attrs") or {}).get("href"))
                if not href:
                    continue
                marks.append({"type": "link", "attrs": {"href": href}})
            elif mark["type"] not in [m["type"] for m in marks]:
                marks.append({"type": mark["type"]})
        if marks:
            cleaned["marks"] = marks
        return cleaned
    elif node_type in ("horizontalRule", "hardBreak"):
        return cleaned

    children = []
    for child in node.get("content") or []:
        normalized = _normalize_node(child, depth + 1)
        if normalized is not None:
            children.append(normalized)
    if children:
        cleaned["content"] = children
    return cleaned


def normalize_document(data):
    """外部から来た JSON を、許可したノードだけの文書に整える。"""
    if not isinstance(data, dict) or data.get("type") != "doc":
        return empty_document()
    children = []
    for child in data.get("content") or []:
        normalized = _normalize_node(child)
        if normalized is not None and normalized["type"] in _BLOCK_TYPES:
            children.append(normalized)
    if not children:
        return empty_document()
    return {"type": "doc", "content": children}


def collect_image_ids(data):
    """本文中で参照されているアップロード画像の id を集める。"""
    ids = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "image":
                match = _IMAGE_SRC_RE.match(
                    str((node.get("attrs") or {}).get("src") or "")
                )
                if match:
                    ids.append(int(match.group(1)))
            for child in node.get("content") or []:
                walk(child)

    walk(data)
    return ids


# --- HTML への変換（詳細・印刷・編集画面の初期表示） ---------------------


def _inline_html(node):
    node_type = node.get("type")
    if node_type == "hardBreak":
        return "<br>"
    if node_type == "image":
        attrs = node.get("attrs") or {}
        return (
            f'<img src="{escape(attrs.get("src", ""), quote=True)}" '
            f'alt="{escape(attrs.get("alt", ""), quote=True)}">'
        )
    if node_type != "text":
        return "".join(_inline_html(c) for c in node.get("content") or [])

    html = escape(node.get("text", ""))
    for mark in node.get("marks") or []:
        mark_type = mark.get("type")
        if mark_type == "bold":
            html = f"<strong>{html}</strong>"
        elif mark_type == "italic":
            html = f"<em>{html}</em>"
        elif mark_type == "strike":
            html = f"<s>{html}</s>"
        elif mark_type == "code":
            html = f"<code>{html}</code>"
        elif mark_type == "link":
            href = escape((mark.get("attrs") or {}).get("href", ""), quote=True)
            html = f'<a href="{href}" rel="noopener noreferrer">{html}</a>'
    return html


def _children_html(node):
    return "".join(_block_html(c) for c in node.get("content") or [])


def _block_html(node):
    node_type = node.get("type")
    if node_type == "paragraph":
        inner = "".join(_inline_html(c) for c in node.get("content") or [])
        return f"<p>{inner}</p>"
    if node_type == "heading":
        level = (node.get("attrs") or {}).get("level", 2)
        inner = "".join(_inline_html(c) for c in node.get("content") or [])
        return f"<h{level}>{inner}</h{level}>"
    if node_type == "bulletList":
        return f"<ul>{_children_html(node)}</ul>"
    if node_type == "orderedList":
        start = (node.get("attrs") or {}).get("start", 1)
        start_attr = f' start="{start}"' if start != 1 else ""
        return f"<ol{start_attr}>{_children_html(node)}</ol>"
    if node_type == "listItem":
        return f"<li>{_children_html(node)}</li>"
    if node_type == "blockquote":
        return f"<blockquote>{_children_html(node)}</blockquote>"
    if node_type == "codeBlock":
        text = "".join(
            c.get("text", "") for c in node.get("content") or []
        )
        return f"<pre><code>{escape(text)}</code></pre>"
    if node_type == "horizontalRule":
        return "<hr>"
    if node_type == "image":
        return f"<p>{_inline_html(node)}</p>"
    if node_type == "table":
        return (
            '<div class="documents-table-wrap"><table>'
            f"{_children_html(node)}</table></div>"
        )
    if node_type == "tableRow":
        return f"<tr>{_children_html(node)}</tr>"
    if node_type in ("tableHeader", "tableCell"):
        tag = "th" if node_type == "tableHeader" else "td"
        return f"<{tag}>{_children_html(node)}</{tag}>"
    return ""


def document_to_html(data):
    doc = normalize_document(data)
    return "\n".join(_block_html(c) for c in doc["content"])


# --- Markdown への変換（書き出し・キャッシュ） ---------------------------


def _inline_markdown(node):
    node_type = node.get("type")
    if node_type == "hardBreak":
        return "  \n"
    if node_type == "image":
        attrs = node.get("attrs") or {}
        return f"![{attrs.get('alt', '')}]({attrs.get('src', '')})"
    if node_type != "text":
        return "".join(_inline_markdown(c) for c in node.get("content") or [])

    text = node.get("text", "")
    marks = [m.get("type") for m in node.get("marks") or []]
    if "code" in marks:
        return f"`{text}`"
    if "bold" in marks:
        text = f"**{text}**"
    if "italic" in marks:
        text = f"*{text}*"
    if "strike" in marks:
        text = f"~~{text}~~"
    for mark in node.get("marks") or []:
        if mark.get("type") == "link":
            href = (mark.get("attrs") or {}).get("href", "")
            text = f"[{text}]({href})"
    return text


def _cell_markdown(cell):
    parts = []
    for block in cell.get("content") or []:
        parts.append(
            "".join(_inline_markdown(c) for c in block.get("content") or [])
        )
    return " ".join(parts).replace("|", "\\|").strip()


def _block_markdown(node, depth=0):
    node_type = node.get("type")
    if node_type == "paragraph":
        return "".join(_inline_markdown(c) for c in node.get("content") or [])
    if node_type == "heading":
        level = (node.get("attrs") or {}).get("level", 2)
        inner = "".join(_inline_markdown(c) for c in node.get("content") or [])
        return f"{'#' * level} {inner}"
    if node_type in ("bulletList", "orderedList"):
        lines = []
        start = (node.get("attrs") or {}).get("start", 1)
        for index, item in enumerate(node.get("content") or []):
            marker = "-" if node_type == "bulletList" else f"{start + index}."
            blocks = [
                _block_markdown(b, depth + 1) for b in item.get("content") or []
            ]
            first = blocks[0] if blocks else ""
            lines.append(f"{'  ' * depth}{marker} {first}")
            for extra in blocks[1:]:
                for line in extra.split("\n"):
                    lines.append(f"{'  ' * (depth + 1)}{line}")
        return "\n".join(lines)
    if node_type == "blockquote":
        inner = "\n\n".join(
            _block_markdown(c, depth) for c in node.get("content") or []
        )
        return "\n".join(f"> {line}" if line else ">" for line in inner.split("\n"))
    if node_type == "codeBlock":
        text = "".join(c.get("text", "") for c in node.get("content") or [])
        return f"```\n{text}\n```"
    if node_type == "horizontalRule":
        return "---"
    if node_type == "image":
        return _inline_markdown(node)
    if node_type == "table":
        rows = []
        for row in node.get("content") or []:
            cells = [_cell_markdown(c) for c in row.get("content") or []]
            rows.append(cells)
        if not rows:
            return ""
        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
        lines = ["| " + " | ".join(rows[0]) + " |"]
        lines.append("| " + " | ".join("---" for _ in range(width)) + " |")
        for row in rows[1:]:
            lines.append("| " + " | ".join(row) + " |")
        return "\n".join(lines)
    return ""


def document_to_markdown(data):
    doc = normalize_document(data)
    blocks = [_block_markdown(c) for c in doc["content"]]
    return "\n\n".join(b for b in blocks if b.strip() != "") + "\n"


def document_to_text(data):
    doc = normalize_document(data)
    texts = []

    def walk(node):
        if node.get("type") == "text":
            texts.append(node.get("text", ""))
        for child in node.get("content") or []:
            walk(child)

    walk(doc)
    return " ".join(texts)


# --- 旧 Markdown 本文の取り込み ------------------------------------------

_INLINE_RE = re.compile(
    r"(!\[(?P<alt>[^\]]*)\]\((?P<img>[^)\s]+)\))"
    r"|(\[(?P<link_text>[^\]]+)\]\((?P<href>[^)\s]+)\))"
    r"|(\*\*(?P<bold>.+?)\*\*)"
    r"|(~~(?P<strike>.+?)~~)"
    r"|(`(?P<code>[^`]+)`)"
    r"|(\*(?P<italic>[^*]+?)\*)"
)


def _parse_inline(text):
    nodes = []
    pos = 0
    for match in _INLINE_RE.finditer(text):
        if match.start() > pos:
            nodes.append({"type": "text", "text": text[pos : match.start()]})
        if match.group("img"):
            src = _clean_image_src(match.group("img"))
            if src:
                nodes.append(
                    {
                        "type": "image",
                        "attrs": {"src": src, "alt": match.group("alt") or ""},
                    }
                )
            else:
                nodes.append({"type": "text", "text": match.group(0)})
        elif match.group("href"):
            href = _clean_href(match.group("href"))
            node = {"type": "text", "text": match.group("link_text")}
            if href:
                node["marks"] = [{"type": "link", "attrs": {"href": href}}]
            nodes.append(node)
        elif match.group("bold") is not None:
            nodes.append(
                {
                    "type": "text",
                    "text": match.group("bold"),
                    "marks": [{"type": "bold"}],
                }
            )
        elif match.group("strike") is not None:
            nodes.append(
                {
                    "type": "text",
                    "text": match.group("strike"),
                    "marks": [{"type": "strike"}],
                }
            )
        elif match.group("code") is not None:
            nodes.append(
                {
                    "type": "text",
                    "text": match.group("code"),
                    "marks": [{"type": "code"}],
                }
            )
        elif match.group("italic") is not None:
            nodes.append(
                {
                    "type": "text",
                    "text": match.group("italic"),
                    "marks": [{"type": "italic"}],
                }
            )
        pos = match.end()
    if pos < len(text):
        nodes.append({"type": "text", "text": text[pos:]})
    return [n for n in nodes if n.get("type") != "text" or n.get("text")]


def _paragraph(text):
    node = {"type": "paragraph"}
    content = _parse_inline(text)
    if content:
        node["content"] = content
    return node


def markdown_to_document(markdown):
    """初版の Markdown 本文を構造化データへ変換する（簡易版）。"""
    lines = (markdown or "").replace("\r\n", "\n").split("\n")
    blocks = []
    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if not stripped:
            index += 1
            continue
        if stripped.startswith("```"):
            code_lines = []
            index += 1
            while index < len(lines) and not lines[index].strip().startswith("```"):
                code_lines.append(lines[index])
                index += 1
            index += 1
            blocks.append(
                {
                    "type": "codeBlock",
                    "content": [{"type": "text", "text": "\n".join(code_lines)}],
                }
            )
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading:
            blocks.append(
                {
                    "type": "heading",
                    "attrs": {"level": len(heading.group(1))},
                    "content": _parse_inline(heading.group(2)),
                }
            )
            index += 1
            continue
        if re.match(r"^(-{3,}|\*{3,}|_{3,})$", stripped):
            blocks.append({"type": "horizontalRule"})
            index += 1
            continue
        if stripped.startswith(">"):
            quote_lines = []
            while index < len(lines) and lines[index].strip().startswith(">"):
                quote_lines.append(re.sub(r"^\s*>\s?", "", lines[index]))
                index += 1
            blocks.append(
                {
                    "type": "blockquote",
                    "content": [_paragraph(" ".join(quote_lines))],
                }
            )
            continue
        bullet = re.match(r"^[-*+]\s+(.*)$", stripped)
        ordered = re.match(r"^(\d+)[.)]\s+(.*)$", stripped)
        if bullet or ordered:
            list_type = "bulletList" if bullet else "orderedList"
            items = []
            pattern = r"^[-*+]\s+(.*)$" if bullet else r"^\d+[.)]\s+(.*)$"
            while index < len(lines):
                item_match = re.match(pattern, lines[index].strip())
                if not item_match:
                    break
                items.append(
                    {
                        "type": "listItem",
                        "content": [_paragraph(item_match.group(1))],
                    }
                )
                index += 1
            node = {"type": list_type, "content": items}
            if ordered and int(ordered.group(1)) != 1:
                node["attrs"] = {"start": int(ordered.group(1))}
            blocks.append(node)
            continue
        # 表（| ... | の行が続く場合）
        if stripped.startswith("|") and index + 1 < len(lines) and re.match(
            r"^\|?[\s:|-]+\|?$", lines[index + 1].strip()
        ):
            rows = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                cells = [
                    c.strip()
                    for c in lines[index].strip().strip("|").split("|")
                ]
                if not all(re.match(r"^:?-{3,}:?$", c) for c in cells):
                    rows.append(cells)
                index += 1
            table_rows = []
            for row_index, cells in enumerate(rows):
                cell_type = "tableHeader" if row_index == 0 else "tableCell"
                table_rows.append(
                    {
                        "type": "tableRow",
                        "content": [
                            {"type": cell_type, "content": [_paragraph(c)]}
                            for c in cells
                        ],
                    }
                )
            if table_rows:
                blocks.append({"type": "table", "content": table_rows})
            continue
        paragraph_lines = [stripped]
        index += 1
        while index < len(lines) and lines[index].strip():
            paragraph_lines.append(lines[index].strip())
            index += 1
        blocks.append(_paragraph(" ".join(paragraph_lines)))

    if not blocks:
        return empty_document()
    return normalize_document({"type": "doc", "content": blocks})
