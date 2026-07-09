"""批量向量化 —— 调用 BGE-M3 获取 dense + sparse 向量。"""
from loguru import logger

from app.llm.base import BaseEmbedClient, EmbedResult


async def embed_chunks(
    chunks: list[dict],
    client: BaseEmbedClient,
    batch_size: int = 32,
) -> list[dict]:
    """对 chunk 列表批量向量化，返回带向量字段的 chunk 列表。"""
    if not chunks:
        return []

    texts = [c["text"] for c in chunks]
    results: list[EmbedResult] = []

    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        batch_results = await client.embed(batch)
        results.extend(batch_results)
        logger.debug(f"embed batch {i//batch_size + 1}: {len(batch)} texts")

    for chunk, result in zip(chunks, results):
        chunk["dense_vector"] = result.dense
        chunk["sparse_vector"] = result.sparse  # dict[int, float] | None

    return chunks
