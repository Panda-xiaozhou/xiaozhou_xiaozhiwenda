"""Tool 包装器 —— 将现有 RAG/NL2SQL 管道封装为 LangGraph 节点。

每个 tool 函数签名为 (state, **deps) -> state update dict。
由 graph.py 在构建图时通过闭包注入依赖。
"""
from loguru import logger

from app.agent.state import AgentState
from app.llm.base import BaseEmbedClient, BaseLLMClient, BaseRerankClient, ChatMessage


async def knowledge_qa_node(
    state: AgentState,
    llm_client: BaseLLMClient,
    embed_client: BaseEmbedClient,
    rerank_client: BaseRerankClient,
) -> dict:
    """RAG 知识问答节点 —— 调用现有 run_rag_pipeline。"""
    from app.rag.pipeline import run_rag_pipeline

    result = await run_rag_pipeline(
        question=state["question"],
        llm_client=llm_client,
        embed_client=embed_client,
        rerank_client=rerank_client,
        history=state["history"],
    )
    return {
        "answer": result["answer"],
        "citations": result["citations"],
        "intent": state["intent"],
    }


async def data_query_node(
    state: AgentState,
    embed_client: BaseEmbedClient,
    llm_client: BaseLLMClient,
    db_session,
) -> dict:
    """NL2SQL 数据查询节点 —— 调用现有 nl2sql_query。"""
    from app.rag.nl2sql import nl2sql_query

    result = await nl2sql_query(
        question=state["question"],
        embed_client=embed_client,
        llm_client=llm_client,
        db_session=db_session,
    )

    if result["success"]:
        return {
            "answer": result["answer"],
            "sql_result": {
                "columns": result["columns"],
                "rows": result["rows"],
                "row_count": result["row_count"],
                "sql": result["sql"],
            },
            "intent": state["intent"],
        }

    return {
        "answer": f"查询数据库时出现问题：{result.get('error', '未知错误')}",
        "sql_result": None,
        "error": result.get("error", ""),
        "intent": state["intent"],
    }


async def report_export_node(
    state: AgentState,
    embed_client: BaseEmbedClient,
    llm_client: BaseLLMClient,
    db_session,
) -> dict:
    """报表导出节点 —— NL2SQL + 多维表格导出。

    bitable 的实际创建由飞书 handler 负责（需要 token + http_client），
    这里只执行 NL2SQL 查询并标记 intent，后续流程由 feishu.py 处理。
    """
    from app.rag.nl2sql import nl2sql_query

    result = await nl2sql_query(
        question=state["question"],
        embed_client=embed_client,
        llm_client=llm_client,
        db_session=db_session,
    )

    if result["success"]:
        return {
            "answer": result["answer"],
            "sql_result": {
                "columns": result["columns"],
                "rows": result["rows"],
                "row_count": result["row_count"],
                "sql": result["sql"],
            },
            "intent": state["intent"],
        }

    return {
        "answer": f"生成报表时查询失败：{result.get('error', '未知错误')}",
        "sql_result": None,
        "error": result.get("error", ""),
        "intent": state["intent"],
    }


async def chat_node(state: AgentState, llm_client: BaseLLMClient) -> dict:
    """闲聊节点 —— 直接用 LLM 回复，无需检索。"""
    messages = [
        ChatMessage(
            role="system",
            content=(
                "你是小智，一个电商运营知识助手。请友好、简洁地回复用户的问候或闲聊。"
                "可以简要介绍自己：可以帮用户查询运营知识（SOP流程、活动策划、数据分析等）"
                "和数据库（销售数据、订单报表等），邀请用户直接提问。"
                "回复控制在 100 字以内。"
            ),
        ),
        ChatMessage(role="user", content=state["question"]),
    ]

    try:
        resp = await llm_client.chat(messages, temperature=0.0, max_tokens=256)
        answer = resp.content.strip()
    except Exception as e:
        logger.error(f"闲聊回复失败: {e}")
        answer = "你好！我是小智，你的电商运营助手，有什么可以帮你的吗？"

    return {
        "answer": answer,
        "citations": [],
        "intent": state["intent"],
    }


async def menu_node(state: AgentState) -> dict:
    """菜单节点 —— 标记为菜单意图，由飞书 handler 发送交互卡片。"""
    return {
        "answer": "",
        "intent": "menu",
    }
