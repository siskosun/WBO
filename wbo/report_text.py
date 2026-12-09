"""Shared report text extraction; retains numeric-check visibility semantics."""
from __future__ import annotations

import re
import yaml
from markdown_it import MarkdownIt
from .tabular import filter_text

_MARKDOWN_FRONTMATTER = re.compile(
    r"\A---[ \t]*\r?\n(.*?)^(?:---|\.\.\.)[ \t]*(?:\r?\n|\Z)", re.MULTILINE | re.DOTALL
)
_MARKDOWN = MarkdownIt("commonmark")


def _markdown_body(text):
    frontmatter = _MARKDOWN_FRONTMATTER.match(text)
    if frontmatter:
        try:
            metadata = yaml.safe_load(frontmatter.group(1))
        except yaml.YAMLError:
            metadata = None
        if isinstance(metadata, dict):
            return text[frontmatter.end():]
    return text


def _strip_comments(lines, prose_indexes):
    """Remove HTML comments after CommonMark has selected prose source lines."""
    visible = []
    in_comment = False
    for index, line in enumerate(lines):
        if index not in prose_indexes:
            continue
        parts = []
        remaining = line
        while remaining:
            if in_comment:
                _, end, remaining = remaining.partition("-->")
                in_comment = not end
            else:
                before, start, remaining = remaining.partition("<!--")
                parts.append(before)
                in_comment = bool(start)
        value = "".join(parts)
        if value.strip():
            visible.append((index, value))
    return visible


def markdown_source_map(text):
    """Map visible Markdown source lines and parsed headings to their locations.

    CommonMark owns container and fence boundaries.  The raw source spelling is
    retained for visible lines so report matching keeps its established contract.
    """
    lines = _markdown_body(text).splitlines()
    tokens = _MARKDOWN.parse("\n".join(lines))
    prose_indexes = set()
    headings = []
    for position, token in enumerate(tokens):
        if token.map and (token.type == "inline"
                          or (token.type == "html_block" and token.content.lstrip().startswith("<!--"))):
            prose_indexes.update(range(token.map[0], token.map[1]))
        if token.type == "heading_open" and token.map and position + 1 < len(tokens):
            inline = tokens[position + 1]
            if inline.type == "inline":
                headings.append({
                    "line": token.map[0],
                    "content_start": token.map[1],
                    "level": int(token.tag[1:]),
                    "title": inline.content,
                })
    return {"lines": _strip_comments(lines, prose_indexes), "headings": headings}


def _markdown_blocks(text):
    return [line for _, line in markdown_source_map(text)["lines"]]


def _docx_table_blocks(table):
    blocks = []
    for row in table.rows:
        unique_cells = []
        seen_tcs = []
        for cell in row.cells:
            tc = getattr(cell, "_tc", None)
            if tc is not None and any(tc is existing for existing in seen_tcs):
                continue
            if tc is not None:
                seen_tcs.append(tc)
            unique_cells.append(cell)
        value = " | ".join(cell.text.replace("\n", " ") for cell in unique_cells)
        if value.strip(" |"):
            blocks.append(value)
        for cell in unique_cells:
            for nested in getattr(cell, "tables", ()):
                blocks.extend(_docx_table_blocks(nested))
    return blocks


def _docx_blocks(path):
    try:
        from docx import Document
        from docx.oxml.table import CT_Tbl
        from docx.oxml.text.paragraph import CT_P
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError:
        raise RuntimeError('Reading DOCX reports requires: pip install "wanba-business-os[extract]"') from None
    document = Document(path)
    blocks = []
    for child in document.element.body.iterchildren():
        if isinstance(child, CT_P):
            value = Paragraph(child, document).text
            if value.strip():
                blocks.append(value)
        elif isinstance(child, CT_Tbl):
            blocks.extend(_docx_table_blocks(Table(child, document)))
    return blocks


def _pptx_shape_blocks(shape):
    blocks = []
    if getattr(shape, "has_text_frame", False):
        value = "\n".join(paragraph.text for paragraph in shape.text_frame.paragraphs)
        if value.strip():
            blocks.append(value)
    if getattr(shape, "has_table", False):
        for row in shape.table.rows:
            value = " | ".join(cell.text.replace("\n", " ") for cell in row.cells)
            if value.strip():
                blocks.append(value)
    if getattr(shape, "shape_type", None) == 6 and hasattr(shape, "shapes"):
        for child in shape.shapes:
            blocks.extend(_pptx_shape_blocks(child))
    return blocks


def extract_report_blocks(path, config):
    suffix = path.suffix.lower()
    if suffix in {".md", ".markdown", ".txt", ".csv", ".tsv"}:
        text = path.read_text(encoding="utf-8-sig")
        return _markdown_blocks(text) if suffix in {".md", ".markdown"} else [line for line in text.splitlines() if line.strip()]
    if suffix == ".docx":
        return _docx_blocks(path)
    if suffix == ".pptx":
        try:
            from pptx import Presentation
        except ImportError:
            raise RuntimeError('Reading PPTX reports requires: pip install "wanba-business-os[extract]"') from None
        presentation = Presentation(path)
        return [
            block for slide in presentation.slides
            for shape in slide.shapes for block in _pptx_shape_blocks(shape)
        ]
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise RuntimeError('Reading PDF reports requires: pip install "wanba-business-os[extract]"') from None
        reader = PdfReader(path)
        return [page.extract_text() or "" for page in reader.pages]
    if suffix in {".xlsx", ".xlsm"}:
        try:
            from openpyxl import load_workbook
        except ImportError:
            raise RuntimeError('Reading XLSX reports requires: pip install "wanba-business-os[extract]"') from None
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            sheet_name = config.get("sheet") if isinstance(config, dict) else None
            sheets = [workbook[sheet_name]] if sheet_name else workbook.worksheets
            blocks = []
            for sheet in sheets:
                for row in sheet.iter_rows(values_only=True):
                    values = [filter_text(item) for item in row if item is not None]
                    if values:
                        blocks.append(" | ".join(values))
            return blocks
        finally:
            workbook.close()
    raise ValueError(f"Unsupported report format: {suffix or '(no extension)'}; use Markdown, TXT, DOCX, PPTX, PDF or XLSX")


