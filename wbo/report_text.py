"""Shared report text extraction; retains numeric-check visibility semantics."""
from __future__ import annotations

import re
import yaml
from .tabular import filter_text

_MARKDOWN_FRONTMATTER = re.compile(
    r"\A---[ \t]*\r?\n(.*?)^(?:---|\.\.\.)[ \t]*(?:\r?\n|\Z)", re.MULTILINE | re.DOTALL
)
_MARKDOWN_FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")


def _markdown_blocks(text):
    frontmatter = _MARKDOWN_FRONTMATTER.match(text)
    if frontmatter:
        try:
            metadata = yaml.safe_load(frontmatter.group(1))
        except yaml.YAMLError:
            metadata = None
        if isinstance(metadata, dict):
            text = text[frontmatter.end():]

    blocks = []
    fence = None
    in_comment = False
    for line in text.splitlines():
        marker = _MARKDOWN_FENCE.match(line)
        if fence is not None:
            if (
                marker and marker[1][0] == fence[0]
                and len(marker[1]) >= len(fence) and not marker[2].strip()
            ):
                fence = None
            continue
        if not in_comment and marker and (marker[1][0] == "~" or "`" not in marker[2]):
            fence = marker[1]
            continue

        visible = []
        while line:
            if in_comment:
                _, end, line = line.partition("-->")
                in_comment = not end
            else:
                before, start, line = line.partition("<!--")
                visible.append(before)
                in_comment = bool(start)
        visible_line = "".join(visible)
        if visible_line.strip():
            blocks.append(visible_line)
    return blocks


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


