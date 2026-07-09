"""写入 Milvus + PostgreSQL 元数据。"""
from loguru import logger
from pymilvus import Collection, connections
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.document import Document, DocumentChunk


async def index_chunks_to_milvus(
    chunks: list[dict],
    doc: dict,
) -> int:
    """将向量化后的 chunks 写入 Milvus。"""
    if not chunks:
        return 0

    connections.connect(host=settings.milvus_host, port=settings.milvus_port)
    col = Collection(name=settings.milvus_collection_name)

    rows = []
    for c in chunks:
        row = {
            "id": c["id"],
            "dense_vector": c.get("dense_vector", []),
            "sparse_vector": c.get("sparse_vector") or {},
            "text": c["text"],
            "doc_id": doc["id"],
            "doc_title": doc.get("title", ""),
            "source_type": doc.get("source_type", "local"),
            "chunk_index": c["chunk_index"],
        }
        rows.append(row)

    col.insert(rows)
    col.flush()
    logger.info(f"写入 Milvus: {len(rows)} chunks, doc={doc['title']}")
    return len(rows)


async def save_metadata_to_pg(
    chunks: list[dict],
    doc: dict,
    session: AsyncSession,
) -> None:
    """写入 PG 文档元数据与分块记录。"""
    doc_record = Document(
        id=doc["id"],
        title=doc.get("title", ""),
        source_type=doc.get("source_type", "local"),
        source_path=doc.get("source_path", ""),
        file_type=doc.get("file_type", ""),
        content_hash=doc.get("content_hash", ""),
        status="done",
        chunk_count=len(chunks),
    )
    # merge: 如果 id 已存在（由 trigger_ingest 创建了 pending 记录）则更新，否则插入
    await session.merge(doc_record)

    for c in chunks:
        chunk_record = DocumentChunk(
            id=c["id"],
            doc_id=doc["id"],
            chunk_index=c["chunk_index"],
            text=c["text"],
            milvus_id=c["id"],
        )
        session.add(chunk_record)

    await session.commit()
    logger.info(f"写入 PG 元数据: doc={doc['title']}, chunks={len(chunks)}")
