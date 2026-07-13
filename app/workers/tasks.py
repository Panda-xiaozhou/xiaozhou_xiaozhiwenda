"""Celery 异步任务 —— 文档入库、飞书同步、索引重建。"""
import asyncio

from loguru import logger

from app.llm.factory import get_embed_client
from app.rag.ingest.chunker import split_text
from app.rag.ingest.cleaner import clean_text
from app.rag.ingest.embedder import embed_chunks
from app.rag.ingest.indexer import index_chunks_to_milvus, save_metadata_to_pg
from app.rag.ingest.loader_local import compute_content_hash, load_local_file
from app.core.config import settings
from app.workers.celery_app import celery_app


def _run_async(coro):
    """在 Celery 同步任务中运行 async 代码。"""
    loop = asyncio.get_event_loop()
    return loop.run_until_complete(coro)


@celery_app.task(bind=True)
def ingest_document(self, file_path: str, doc_id: str, title: str, source_type: str = "local") -> dict:
    """入库一个文档：解析 → 清洗 → 分块 → 向量化 → 写入 Milvus + PG。"""
    logger.info(f"开始入库任务: doc_id={doc_id}, path={file_path}")

    try:
        # 1. 解析
        text, meta = load_local_file(file_path)

        # 2. 清洗
        text = clean_text(text)

        # 3. 分块
        chunks = split_text(text, doc_id=doc_id)

        # 4. 向量化
        embed_client = get_embed_client()
        chunks = _run_async(embed_chunks(chunks, embed_client))

        # 5. 入库
        doc_info = {
            "id": doc_id,
            "title": title,
            "source_type": source_type,
            "source_path": file_path,
            "file_type": meta.get("file_type", ""),
            "content_hash": compute_content_hash(text),
        }
        count = _run_async(index_chunks_to_milvus(chunks, doc_info))

        # 6. PG 元数据 —— 这里需要在 app context 中获取 session
        #    由于 Celery worker 与 FastAPI 进程分离，通过独立 DB 引擎连接
        from app.models.document import Document

        _run_async(_save_doc_to_pg(doc_info, chunks))

        logger.info(f"入库完成: doc_id={doc_id}, chunks={count}")
        return {"status": "done", "doc_id": doc_id, "chunk_count": count}

    except Exception as e:
        logger.error(f"入库失败: doc_id={doc_id}, error={e}")
        _run_async(_mark_doc_error(doc_id, str(e)))
        return {"status": "error", "doc_id": doc_id, "error": str(e)}


async def _save_doc_to_pg(doc_info: dict, chunks: list[dict]) -> None:
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.core.config import settings as s

    engine = create_async_engine(s.postgres_dsn)
    sessionmaker = async_sessionmaker(engine)
    async with sessionmaker() as session:
        await save_metadata_to_pg(chunks, doc_info, session)


@celery_app.task(bind=True)
def check_stock_alerts(self) -> dict:
    """定时扫描低库存商品并发送飞书预警。"""
    logger.info("开始定时库存预警扫描")

    try:
        from app.services.stock_alert_service import (
            resolve_alerts,
            scan_low_stock_products,
            send_feishu_alert,
            send_feishu_recovery,
            trigger_alerts,
        )

        async def _run():
            from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

            engine = create_async_engine(settings.postgres_dsn)
            try:
                sessionmaker = async_sessionmaker(engine)
                async with sessionmaker() as session:
                    # 1. 检查已恢复的商品并发送恢复通知
                    resolved = await resolve_alerts(session)
                    if resolved:
                        await send_feishu_recovery(resolved, db_session=session)

                    # 2. 扫描低库存商品
                    products = await scan_low_stock_products(session)
                    if not products:
                        logger.info("库存预警扫描完成: 无低库存商品")
                        return {"status": "ok", "alerts": 0, "resolved": len(resolved)}

                    # 3. 创建/更新预警记录
                    new_alerts = await trigger_alerts(products, session)

                    # 4. 发送通知
                    await send_feishu_alert(new_alerts, db_session=session)

                    return {
                        "status": "ok",
                        "alerts": len(new_alerts),
                        "resolved": len(resolved),
                    }
            finally:
                await engine.dispose()

        return _run_async(_run())

    except Exception as e:
        logger.error(f"库存预警扫描失败: {e}")
        return {"status": "error", "error": str(e)}


async def _mark_doc_error(doc_id: str, error_msg: str) -> None:
    from sqlalchemy import update
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.core.config import settings as s
    from app.models.document import Document

    engine = create_async_engine(s.postgres_dsn)
    sessionmaker = async_sessionmaker(engine)
    async with sessionmaker() as session:
        stmt = update(Document).where(Document.id == doc_id).values(status="error", error_msg=error_msg)
        await session.execute(stmt)
        await session.commit()
