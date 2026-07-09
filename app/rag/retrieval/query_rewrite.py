"""多轮查询改写 —— 补全指代 + 历史摘要压缩。"""
from loguru import logger

from app.llm.base import BaseLLMClient, ChatMessage

QUERY_REWRITE_PROMPT = """你是一个查询改写助手。结合对话历史，将用户当前问题改写为完整的独立检索查询。

## 规则
1. 补全指代（"他"、"那个"、"这个" 等）为具体实体。
2. 补全省略（"怎么操作？" 需要补全操作对象）。
3. **关键词扩展**：将口语化表达替换为规范术语（如"退货"→"退换货政策"、"退款怎么弄"→"退款申请流程"）。
4. **多角度覆盖**：如果问题涉及多个方面（流程、时效、条件），在改写中同时涵盖。
5. 只输出一条改写后的查询，不要添加解释。

## 对话历史
{history}

## 用户当前问题
{question}

## 改写后的查询"""


async def rewrite_query(
    question: str,
    history: list[ChatMessage],
    llm_client: BaseLLMClient,
) -> str:
    """结合历史改写查询为独立检索 query。"""
    if not history:
        return question

    # 取最近 10 轮
    recent = history[-10:]
    history_text = "\n".join(f"[{m.role}]: {m.content[:200]}" for m in recent)

    prompt = QUERY_REWRITE_PROMPT.format(history=history_text, question=question)
    messages = [ChatMessage(role="user", content=prompt)]

    try:
        resp = await llm_client.chat(messages, temperature=0.1, max_tokens=256)
        rewritten = resp.content.strip()
        logger.info(f"query 改写: '{question}' → '{rewritten}'")
        return rewritten if rewritten else question
    except Exception as e:
        logger.warning(f"query 改写失败: {e}，使用原始 query")
        return question


async def summarize_history(
    history: list[ChatMessage],
    llm_client: BaseLLMClient,
) -> str:
    """对长对话历史做摘要压缩。"""
    if len(history) < 10:
        return ""

    history_text = "\n".join(f"[{m.role}]: {m.content[:300]}" for m in history)

    prompt = f"请用 2-3 句话概括以下对话的主要内容：\n\n{history_text}\n\n摘要："
    messages = [ChatMessage(role="user", content=prompt)]

    try:
        resp = await llm_client.chat(messages, temperature=0.1, max_tokens=256)
        return resp.content.strip()
    except Exception as e:
        logger.warning(f"历史摘要失败: {e}")
        return ""
