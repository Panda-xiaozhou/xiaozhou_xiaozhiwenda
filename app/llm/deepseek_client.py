"""DeepSeek LLM 客户端 —— OpenAI 兼容接口，httpx。"""
import json
from collections.abc import AsyncGenerator

import httpx
from loguru import logger

from app.core.config import settings
from app.llm.base import BaseLLMClient, ChatMessage, ChatResponse


class DeepSeekClient(BaseLLMClient):
    def __init__(self) -> None:
        self._base_url = settings.deepseek_base_url.rstrip("/")
        self._model = settings.deepseek_model
        self._headers = {
            "Authorization": f"Bearer {settings.deepseek_api_key}",
            "Content-Type": "application/json",
        }
        self._timeout = httpx.Timeout(60.0, connect=10.0)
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

    async def chat(
        self,
        messages: list[ChatMessage],
        temperature: float = 0.3,
        max_tokens: int = 2048,
    ) -> ChatResponse:
        payload = {
            "model": self._model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        max_retries = 3
        for attempt in range(max_retries):
            try:
                client = await self._get_client()
                resp = await client.post(f"{self._base_url}/chat/completions", json=payload)
                resp.raise_for_status()
                data = resp.json()
                choice = data["choices"][0]
                usage = data.get("usage", {})
                return ChatResponse(
                    content=choice["message"]["content"],
                    model=data.get("model", self._model),
                    usage={
                        "prompt_tokens": usage.get("prompt_tokens", 0),
                        "completion_tokens": usage.get("completion_tokens", 0),
                        "total_tokens": usage.get("total_tokens", 0),
                    },
                )
            except httpx.HTTPStatusError as e:
                logger.error(f"DeepSeek API error (attempt {attempt+1}/{max_retries}): {e.response.status_code} {e.response.text[:500]}")
                if attempt == max_retries - 1:
                    raise
            except httpx.RequestError as e:
                logger.error(f"DeepSeek request error (attempt {attempt+1}/{max_retries}): {e}")
                if attempt == max_retries - 1:
                    raise

        raise RuntimeError("DeepSeek API 调用失败：已达最大重试次数")

    async def chat_stream(
        self,
        messages: list[ChatMessage],
        temperature: float = 0.3,
        max_tokens: int = 2048,
    ) -> AsyncGenerator[str, None]:
        """流式对话 —— 逐 token yield 文本增量（SSE 协议）。"""
        payload = {
            "model": self._model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }

        client = await self._get_client()
        async with client.stream("POST", f"{self._base_url}/chat/completions", json=payload) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line or not line.startswith("data: "):
                    continue
                data_str = line[6:]
                if data_str == "[DONE]":
                    break
                try:
                    data = json.loads(data_str)
                    delta = data["choices"][0].get("delta", {})
                    content = delta.get("content", "")
                    if content:
                        yield content
                except (json.JSONDecodeError, KeyError, IndexError):
                    continue
