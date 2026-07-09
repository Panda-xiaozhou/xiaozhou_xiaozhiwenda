"""将 docs/ 目录中的技术文件名映射为规范中文标题，更新到 PG 和 Milvus。"""
import os
import sys
import asyncio

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from app.models.document import Document

DOCS_DIR = os.path.join(os.path.dirname(__file__), "..", "docs")


def build_title_map() -> dict[str, str]:
    """从 docs/ 目录构建 文件名 → 中文标题 的映射。"""
    title_map = {}
    for filename in sorted(os.listdir(DOCS_DIR)):
        if not filename.endswith(".md"):
            continue
        title = filename.replace(".md", "")
        # 去掉数字前缀（如 "01_"）
        if title[0].isdigit() and "_" in title:
            title = title.split("_", 1)[1]
        title_map[filename] = title
    return title_map


async def fix_titles() -> None:
    title_map = build_title_map()
    print(f"标题映射表: {len(title_map)} 条")

    # 构建反向映射：从 safe_name (doc_XXXX) → 中文标题
    # batch_ingest 按文件名排序上传，顺序与 docs/ 目录一致
    doc_files = sorted([f for f in os.listdir(DOCS_DIR) if f.endswith(".md")])
    safe_to_title: dict[str, str] = {}
    for i, filename in enumerate(doc_files, 1):
        safe_name = f"doc_{i:04d}"
        safe_to_title[safe_name] = title_map[filename]

    engine = create_async_engine(settings.postgres_dsn)
    async with engine.begin() as conn:
        for safe_name, cn_title in safe_to_title.items():
            # 更新 PG documents 表
            stmt = (
                update(Document)
                .where(Document.title == safe_name)
                .values(title=cn_title)
            )
            result = await conn.execute(stmt)
            updated = result.rowcount
            if updated > 0:
                print(f"  PG: {safe_name} -> {cn_title} ({updated} rows)")

        await conn.commit()

    print(f"\nPG 文档标题更新完成")

    # 更新 Milvus 中的 doc_title
    from pymilvus import Collection, connections

    connections.connect(host=settings.milvus_host, port=settings.milvus_port)
    col = Collection(name=settings.milvus_collection_name)
    col.load()

    for safe_name, cn_title in safe_to_title.items():
        try:
            # Milvus 通过 expr 更新
            col.query(expr=f'doc_title == "{safe_name}"', output_fields=["id"], limit=1)
            # 批量更新：先查到所有 entity id，再逐条 upsert
            results = col.query(
                expr=f'doc_title == "{safe_name}"',
                output_fields=["id", "dense_vector", "sparse_vector", "text",
                               "doc_id", "doc_title", "source_type", "chunk_index"],
                limit=1000,
            )
            if results:
                for r in results:
                    r["doc_title"] = cn_title
                col.upsert(results)
                print(f"  Milvus: {safe_name} -> {cn_title} ({len(results)} entities)")
        except Exception as e:
            print(f"  Milvus skip: {safe_name} -> {e}")

    print("Milvus 文档标题更新完成")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(fix_titles())
