"""本地文件解析 —— 按扩展名分发到对应解析器。"""
import hashlib
from pathlib import Path

from loguru import logger


def _parse_ext(file_path: str) -> str:
    return Path(file_path).suffix.lower()


def compute_content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def load_local_file(file_path: str) -> tuple[str, dict]:
    """解析本地文件，返回 (文本内容, 元数据字典)。"""
    ext = _parse_ext(file_path)
    logger.info(f"解析本地文件: {file_path} (ext={ext})")

    if ext == ".pdf":
        return _load_pdf(file_path)
    elif ext in (".docx", ".doc"):
        return _load_docx(file_path)
    elif ext in (".xlsx", ".xls"):
        return _load_excel(file_path)
    elif ext in (".md", ".markdown"):
        return _load_markdown(file_path)
    elif ext in (".txt",):
        return _load_text(file_path)
    else:
        raise ValueError(f"不支持的文件类型: {ext}")


def _load_pdf(file_path: str) -> tuple[str, dict]:
    import fitz  # pymupdf

    doc = fitz.open(file_path)
    pages = [page.get_text() for page in doc]
    doc.close()
    text = "\n\n".join(pages)
    meta = {"page_count": len(pages), "file_type": "pdf"}
    return text, meta


def _load_docx(file_path: str) -> tuple[str, dict]:
    import docx

    d = docx.Document(file_path)
    paragraphs = [p.text for p in d.paragraphs if p.text.strip()]
    # 表格也提取
    for table in d.tables:
        for row in table.rows:
            row_text = " | ".join(cell.text for cell in row.cells)
            paragraphs.append(row_text)
    text = "\n".join(paragraphs)
    meta = {"paragraph_count": len(paragraphs), "file_type": "docx"}
    return text, meta


def _load_excel(file_path: str) -> tuple[str, dict]:
    import openpyxl

    wb = openpyxl.load_workbook(file_path, data_only=True)
    rows_all = []
    sheet_count = 0
    for sheet_name in wb.sheetnames:
        sheet = wb[sheet_name]
        rows_all.append(f"## Sheet: {sheet_name}")
        for row in sheet.iter_rows(values_only=True):
            row_text = " | ".join(str(cell) if cell is not None else "" for cell in row)
            rows_all.append(row_text)
        sheet_count += 1
    text = "\n".join(rows_all)
    meta = {"sheet_count": sheet_count, "file_type": "excel"}
    return text, meta


def _load_markdown(file_path: str) -> tuple[str, dict]:
    with open(file_path, "r", encoding="utf-8") as f:
        text = f.read()
    return text, {"file_type": "markdown"}


def _load_text(file_path: str) -> tuple[str, dict]:
    with open(file_path, "r", encoding="utf-8") as f:
        text = f.read()
    return text, {"file_type": "text"}
