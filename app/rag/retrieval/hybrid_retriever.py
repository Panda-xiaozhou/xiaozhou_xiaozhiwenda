"""混合检索 —— BGE-M3 dense + sparse 双路召回，加权 RRF 融合。"""
from loguru import logger
from pymilvus import Collection, connections

from app.core.config import settings
from app.llm.base import BaseEmbedClient

# 稠密向量在 RRF 融合中的权重
DENSE_WEIGHT = 2.0
SPARSE_WEIGHT = 1.0
RRF_K = 60


async def hybrid_retrieve(
    query: str,
    embed_client: BaseEmbedClient,
    top_k: int | None = None,
) -> list[dict]:
    """稠密 + 稀疏双路召回，加权 RRF 融合（稠密权重更高）。"""
    top_k = top_k or settings.retriever_top_k

    # 获取 query 的 dense + sparse 向量
    embed_result = await embed_client.embed_query(query)
    dense = embed_result.dense
    sparse = embed_result.sparse or {}

    connections.connect(host=settings.milvus_host, port=settings.milvus_port)
    col = Collection(name=settings.milvus_collection_name)

    # 分别搜索，各取 top_k * 2 用于融合
    search_limit = top_k * 2
    output_fields = ["text", "doc_id", "doc_title", "source_type", "chunk_index"]

    # 稠密搜索
    dense_hits = col.search(
        data=[dense],
        anns_field="dense_vector",
        param={"metric_type": "COSINE", "params": {"ef": 256}},
        limit=search_limit,
        output_fields=output_fields,
    )

    # 稀疏搜索
    sparse_hits = col.search(
        data=[sparse if sparse else {}],
        anns_field="sparse_vector",
        param={"metric_type": "IP"},
        limit=search_limit,
        output_fields=output_fields,
    )

    # 手工加权 RRF 融合
    # 用 doc_id 去重，记录每路排名
    doc_map: dict[str, dict] = {}  # id -> 文档数据
    dense_rank: dict[str, int] = {}  # id -> 稠密排名 (0-based)
    sparse_rank: dict[str, int] = {}  # id -> 稀疏排名 (0-based)

    for rank, hit in enumerate(dense_hits[0]):
        eid = str(hit.id)
        if eid not in doc_map:
            doc_map[eid] = {
                "id": hit.id,
                "text": hit.entity.get("text", ""),
                "doc_id": hit.entity.get("doc_id", ""),
                "doc_title": hit.entity.get("doc_title", ""),
                "source_type": hit.entity.get("source_type", ""),
            }
        dense_rank[eid] = rank

    for rank, hit in enumerate(sparse_hits[0]):
        eid = str(hit.id)
        if eid not in doc_map:
            doc_map[eid] = {
                "id": hit.id,
                "text": hit.entity.get("text", ""),
                "doc_id": hit.entity.get("doc_id", ""),
                "doc_title": hit.entity.get("doc_title", ""),
                "source_type": hit.entity.get("source_type", ""),
            }
        sparse_rank[eid] = rank

    # 计算加权 RRF 分数
    scored: list[tuple[float, dict]] = []
    for eid, doc in doc_map.items():
        rrf = 0.0
        if eid in dense_rank:
            rrf += DENSE_WEIGHT / (RRF_K + dense_rank[eid] + 1)
        if eid in sparse_rank:
            rrf += SPARSE_WEIGHT / (RRF_K + sparse_rank[eid] + 1)
        doc["score"] = rrf
        scored.append((rrf, doc))

    # 按 RRF 分数降序排列
    scored.sort(key=lambda x: x[0], reverse=True)
    results = [doc for _, doc in scored[:top_k]]

    logger.info(f"加权RRF融合: query={query[:50]}... dense={len(dense_hits[0])} sparse={len(sparse_hits[0])} → fused={len(results)}")
    return results
