"""知识入库服务 —— 触发 Celery 任务、状态查询。"""
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document
from app.workers.tasks import ingest_document


async def trigger_ingest(
    file_path: str,
    title: str,
    source_type: str,
    session: AsyncSession,
) -> dict:
    """提交入库任务。"""
    doc_id = str(uuid.uuid4())

    # 先在 PG 写入 pending 记录
    doc = Document(
        id=doc_id,
        title=title,
        source_type=source_type,
        source_path=file_path,
        status="pending",
    )
    session.add(doc)
    await session.commit()

    # 提交 Celery 任务
    task = ingest_document.delay(file_path, doc_id, title, source_type)

    return {"task_id": task.id, "doc_id": doc_id, "status": "pending"}


async def get_doc_status(doc_id: str, session: AsyncSession) -> dict | None:
    """查询文档入库状态。"""
    stmt = select(Document).where(Document.id == doc_id)
    result = await session.execute(stmt)
    doc = result.scalar_one_or_none()
    if doc is None:
        return None
    return {
        "id": doc.id,
        "title": doc.title,
        "status": doc.status,
        "chunk_count": doc.chunk_count,
        "error_msg": doc.error_msg,
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
    }


async def list_documents(session: AsyncSession) -> list[dict]:
    """列出所有文档。"""
    stmt = select(Document).order_by(Document.created_at.desc()).limit(100)
    result = await session.execute(stmt)
    return [
        {
            "id": d.id,
            "title": d.title,
            "source_type": d.source_type,
            "status": d.status,
            "chunk_count": d.chunk_count,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in result.scalars()
    ]


async def delete_document(doc_id: str, session: AsyncSession) -> int:
    """删除文档及其所有分块（PG + Milvus）。"""
    from app.models.document import DocumentChunk

    # 1. 查所有分块的 milvus_id
    stmt = select(DocumentChunk.milvus_id).where(DocumentChunk.doc_id == doc_id)
    result = await session.execute(stmt)
    milvus_ids = [r[0] for r in result.all()]

    # 2. 从 Milvus 删除向量
    if milvus_ids:
        try:
            from pymilvus import Collection, connections
            from app.core.config import settings
            connections.connect(host=settings.milvus_host, port=settings.milvus_port)
            col = Collection(name=settings.milvus_collection_name)
            col.delete(expr=f"id in {milvus_ids}")
            col.flush()
        except Exception as e:
            from loguru import logger
            logger.warning(f"Milvus 删除向量失败: {e}")

    # 3. 删分块
    from sqlalchemy import delete as sqla_delete
    chunk_result = await session.execute(sqla_delete(DocumentChunk).where(DocumentChunk.doc_id == doc_id))

    # 4. 删文档
    await session.execute(sqla_delete(Document).where(Document.id == doc_id))
    await session.commit()

    return len(milvus_ids)


def save_uploaded_file(upload_dir: str, filename: str, content: bytes) -> str:
    """保存上传文件到本地目录。"""
    path = Path(upload_dir)
    path.mkdir(parents=True, exist_ok=True)
    filepath = path / filename
    filepath.write_bytes(content)
    return str(filepath)
