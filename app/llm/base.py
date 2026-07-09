"""第三方模型服务抽象接口。"""
from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field


@dataclass
class ChatMessage:
    role: str  # system / user / assistant
    content: str


@dataclass
class ChatResponse:
    content: str
    model: str = ""
    usage: dict[str, int] = field(default_factory=dict)


@dataclass
class EmbedResult:
    dense: list[float]
    sparse: dict[int, float] | None = None  # BGE-M3 sparse 向量 {index: value}


@dataclass
class RerankResult:
    index: int
    score: float
    text: str


class BaseLLMClient(ABC):
    """LLM 客户端抽象 —— chat 能力。"""

    @abstractmethod
    async def chat(
        self,
        messages: list[ChatMessage],
        temperature: float = 0.3,
        max_tokens: int = 2048,
    ) -> ChatResponse:
        ...

    @abstractmethod
    async def chat_stream(
        self,
        messages: list[ChatMessage],
        temperature: float = 0.3,
        max_tokens: int = 2048,
    ) -> AsyncGenerator[str, None]:
        """流式对话 —— 逐 token yield 文本增量。"""
        ...


class BaseEmbedClient(ABC):
    """Embedding 客户端抽象 —— 输出 dense + sparse。"""

    @abstractmethod
    async def embed(self, texts: list[str]) -> list[EmbedResult]:
        ...

    @abstractmethod
    async def embed_query(self, text: str) -> EmbedResult:
        """单条查询向量化 —— 可能与批量 embed 行为不同（如 instruction 前缀）。"""
        ...


class BaseRerankClient(ABC):
    """Rerank 客户端抽象。"""

    @abstractmethod
    async def rerank(
        self,
        query: str,
        documents: list[str],
        top_k: int = 5,
    ) -> list[RerankResult]:
        ...
