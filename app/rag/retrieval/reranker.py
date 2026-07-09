"""Rerank 精排 —— BGE-Reranker-v2-m3。"""
from loguru import logger

from app.core.config import settings
from app.llm.base import BaseRerankClient


async def rerank_candidates(
    query: str,
    candidates: list[dict],
    rerank_client: BaseRerankClient,
    top_k: int | None = None,
) -> list[dict]:
    """对召回候选列表做 Rerank 精排，返回 top_k 条。"""
    top_k = top_k or settings.rerank_top_k

    if not candidates:
        return []

    documents = [c["text"] for c in candidates]
    results = await rerank_client.rerank(query, documents, top_k=top_k)

    ranked = []
    for rr in results:
        if rr.index < len(candidates):
            candidate = candidates[rr.index].copy()
            candidate["rerank_score"] = rr.score
            ranked.append(candidate)

    logger.info(f"Rerank: {len(candidates)} candidates → {len(ranked)} ranked")
    return ranked
