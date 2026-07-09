"""模型客户端工厂 —— 按配置实例化各能力客户端。"""
from app.llm.base import BaseEmbedClient, BaseLLMClient, BaseRerankClient
from app.llm.deepseek_client import DeepSeekClient
from app.llm.siliconflow_client import SiliconFlowEmbedClient, SiliconFlowRerankClient


def create_deepseek_client() -> DeepSeekClient:
    return DeepSeekClient()


def create_siliconflow_client() -> tuple[SiliconFlowEmbedClient, SiliconFlowRerankClient]:
    return SiliconFlowEmbedClient(), SiliconFlowRerankClient()


def get_llm_client() -> BaseLLMClient:
    return create_deepseek_client()


def get_embed_client() -> BaseEmbedClient:
    return SiliconFlowEmbedClient()


def get_rerank_client() -> BaseRerankClient:
    return SiliconFlowRerankClient()
