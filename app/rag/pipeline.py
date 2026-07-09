"""RAG 端到端编排 —— 改写 → 检索 → rerank → 生成 → 合规校验。"""
from loguru import logger

from app.core.safety import check_sensitive, filter_sensitive
from app.llm.base import BaseEmbedClient, BaseLLMClient, BaseRerankClient, ChatMessage
from app.rag.generation.generator import generate_answer
from app.rag.retrieval.hybrid_retriever import hybrid_retrieve
from app.rag.retrieval.query_rewrite import rewrite_query, summarize_history
from app.rag.retrieval.reranker import rerank_candidates


async def run_rag_pipeline(
    question: str,
    llm_client: BaseLLMClient,
    embed_client: BaseEmbedClient,
    rerank_client: BaseRerankClient,
    history: list[ChatMessage] | None = None,
) -> dict:
    """端到端 RAG pipeline。

    Returns:
        {
            "answer": str,
            "citations": list[dict],
            "model": str,
            "usage": dict,
            "rewritten_query": str,
            "blocked": bool,
            "block_reason": str,
        }
    """
    history = history or []

    # 1. 输入合规校验
    is_blocked, hits = check_sensitive(question)
    if is_blocked:
        logger.warning(f"输入被合规拦截: question={question[:50]}..., hits={hits}")
        return {
            "answer": "抱歉，您的问题包含敏感内容，无法处理。",
            "citations": [],
            "model": "",
            "usage": {},
            "rewritten_query": question,
            "blocked": True,
            "block_reason": f"输入命中敏感词: {', '.join(hits)}",
        }

    # 2. Query 改写（多轮上下文）
    rewritten = await rewrite_query(question, history, llm_client)

    # 3. 混合召回
    candidates = await hybrid_retrieve(rewritten, embed_client)

    if not candidates:
        return {
            "answer": "抱歉，当前知识库中没有找到相关内容，建议联系人工处理。",
            "citations": [],
            "model": "",
            "usage": {},
            "rewritten_query": rewritten,
            "blocked": False,
            "block_reason": "",
        }

    # 4. Rerank
    ranked = await rerank_candidates(rewritten, candidates, rerank_client)

    # 5. 历史摘要压缩（长对话时生成摘要，作为额外上下文注入）
    history_summary = await summarize_history(history, llm_client) if len(history) > 10 else ""

    # 6. 生成 —— 传原始 history_messages 给 LLM 做多轮理解
    result = await generate_answer(question, ranked, llm_client, history_messages=history)

    # 如果需要，将历史摘要注入回答的开头作为背景
    if history_summary and result.get("answer"):
        result["answer"] = f"[对话背景] {history_summary}\n\n{result['answer']}"

    # 7. 输出合规校验
    filtered_answer, modified = filter_sensitive(result["answer"])
    if modified:
        logger.warning(f"输出合规过滤: question={question[:50]}...")
        result["answer"] = filtered_answer

    result["rewritten_query"] = rewritten
    result["blocked"] = False
    result["block_reason"] = ""

    return result
