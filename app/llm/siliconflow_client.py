"""硅基流动 SiliconFlow 客户端 —— BGE-M3 Embedding + BGE-Reranker。"""
import httpx
from loguru import logger

from app.core.config import settings
from app.llm.base import BaseEmbedClient, BaseRerankClient, EmbedResult, RerankResult


class SiliconFlowEmbedClient(BaseEmbedClient):
    """BGE-M3 Embedding 客户端，返回 dense + sparse 向量。"""

    def __init__(self) -> None:
        self._base_url = settings.siliconflow_base_url.rstrip("/")
        self._model = settings.embed_model
        self._headers = {
            "Authorization": f"Bearer {settings.siliconflow_api_key}",
            "Content-Type": "application/json",
        }
        self._timeout = httpx.Timeout(30.0, connect=10.0)
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            proxy = settings.https_proxy or None
            self._client = httpx.AsyncClient(
                headers=self._headers,
                timeout=self._timeout,
                proxy=proxy,
            )
        return self._client

    async def embed(self, texts: list[str]) -> list[EmbedResult]:
        if not texts:
            return []

        payload = {
            "model": self._model,
            "input": texts,
            "encoding_format": "float",  # dense 返回 float
        }

        client = await self._get_client()
        resp = await client.post(f"{self._base_url}/embeddings", json=payload)
        resp.raise_for_status()
        data = resp.json()

        results: list[EmbedResult] = []
        for item in data.get("data", []):
            dense = item.get("embedding", [])
            sparse = item.get("sparse_embedding", None)

            # 硅基流动 BGE-M3 sparse 返回格式：{indices: [int], values: [float]}
            sparse_dict: dict[int, float] | None = None
            if sparse and sparse.get("indices") and sparse.get("values"):
                sparse_dict = dict(zip(sparse["indices"], sparse["values"]))

            results.append(EmbedResult(dense=dense, sparse=sparse_dict))

        logger.debug(f"siliconflow embed: {len(texts)} texts → {len(results)} results")
        return results

    async def embed_query(self, text: str) -> EmbedResult:
        # BGE-M3 查询侧 instruction 前缀，与文档侧（无前缀）对齐，提升检索 recall
        instruction = "为这个句子生成表示以用于检索相关文章："
        results = await self.embed([instruction + text])
        return results[0] if results else EmbedResult(dense=[], sparse=None)


class SiliconFlowRerankClient(BaseRerankClient):
    """BGE-Reranker-v2-m3 精排客户端。"""

    def __init__(self) -> None:
        self._base_url = settings.siliconflow_base_url.rstrip("/")
        self._model = settings.rerank_model
        self._headers = {
            "Authorization": f"Bearer {settings.siliconflow_api_key}",
            "Content-Type": "application/json",
        }
        self._timeout = httpx.Timeout(30.0, connect=10.0)
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            proxy = settings.https_proxy or None
            self._client = httpx.AsyncClient(
                headers=self._headers,
                timeout=self._timeout,
                proxy=proxy,
            )
        return self._client

    async def rerank(
        self,
        query: str,
        documents: list[str],
        top_k: int = 5,
    ) -> list[RerankResult]:
        if not documents:
            return []

        payload = {
            "model": self._model,
            "query": query,
            "documents": documents,
            "top_n": min(top_k, len(documents)),
        }

        client = await self._get_client()
        resp = await client.post(f"{self._base_url}/rerank", json=payload)
        resp.raise_for_status()
        data = resp.json()

        results = [
            RerankResult(
                index=item["index"],
                score=item["relevance_score"],
                text=documents[item["index"]],
            )
            for item in data.get("results", [])
        ]
        logger.debug(f"siliconflow rerank: {len(documents)} docs → {len(results)} ranked")
        return results
