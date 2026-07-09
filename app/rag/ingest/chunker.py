"""递归字符分块 —— 按语义边界拆分，带 overlap。"""
import re
import uuid

from app.core.config import settings


def split_text(
    text: str,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
    doc_id: str | None = None,
) -> list[dict]:
    chunk_size = chunk_size or settings.chunk_size
    chunk_overlap = chunk_overlap or settings.chunk_overlap

    # 先按段落切分
    paragraphs = re.split(r"\n\n+", text)

    chunks: list[dict] = []
    current = ""
    chunk_index = 0

    for para in paragraphs:
        para = para.strip()
        if not para:
            continue

        # 段落本身已超限，按句子再切
        if len(para) > chunk_size:
            sentences = re.split(r"(?<=[。！？.!?])\s*", para)
            for sent in sentences:
                sent = sent.strip()
                if not sent:
                    continue
                if len(current) + len(sent) <= chunk_size:
                    current = (current + sent) if current else sent
                else:
                    if current:
                        chunks.append(_make_chunk(current, chunk_index, doc_id or ""))
                        chunk_index += 1
                    # 带 overlap
                    current = (current[-chunk_overlap:] + sent) if current else sent
        else:
            if len(current) + len(para) <= chunk_size:
                current = (current + "\n" + para) if current else para
            else:
                if current:
                    chunks.append(_make_chunk(current, chunk_index, doc_id or ""))
                    chunk_index += 1
                current = para

    # 尾块
    if current:
        chunks.append(_make_chunk(current, chunk_index, doc_id or ""))

    return chunks


def _make_chunk(text: str, chunk_index: int, doc_id: str) -> dict:
    return {
        "id": str(uuid.uuid4()),
        "doc_id": doc_id,
        "chunk_index": chunk_index,
        "text": text,
    }
