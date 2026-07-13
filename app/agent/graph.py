"""Agent 图编排 —— LangGraph StateGraph 定义与执行入口。"""
from langgraph.graph import END, START, StateGraph

from app.agent.classifier import classify_intent
from app.agent.state import AgentState
from app.agent.tools import (
    chat_node,
    data_query_node,
    knowledge_qa_node,
    menu_node,
    report_export_node,
)
from app.llm.base import BaseEmbedClient, BaseLLMClient, BaseRerankClient


def _route_by_intent(state: AgentState) -> str:
    """条件边路由函数 —— 根据分类意图选择下游节点。"""
    return state["intent"]


async def _classify_node(state: AgentState, llm_client: BaseLLMClient) -> dict:
    """意图分类节点。"""
    intent = await classify_intent(state["question"], llm_client)
    return {"intent": intent}


def _build_graph(
    llm_client: BaseLLMClient,
    embed_client: BaseEmbedClient,
    rerank_client: BaseRerankClient,
    db_session=None,
) -> StateGraph:
    """构建 LangGraph StateGraph，通过闭包注入依赖。"""
    workflow = StateGraph(AgentState)

    # 节点 —— 通过 async 闭包函数注入依赖（不能用 lambda，因为需要 async）
    async def _classify_wrapper(state: AgentState) -> dict:
        return await _classify_node(state, llm_client)

    async def _knowledge_qa_wrapper(state: AgentState) -> dict:
        return await knowledge_qa_node(state, llm_client, embed_client, rerank_client)

    async def _data_query_wrapper(state: AgentState) -> dict:
        return await data_query_node(state, embed_client, llm_client, db_session)

    async def _report_export_wrapper(state: AgentState) -> dict:
        return await report_export_node(state, embed_client, llm_client, db_session)

    async def _chat_wrapper(state: AgentState) -> dict:
        return await chat_node(state, llm_client)

    workflow.add_node("classify", _classify_wrapper)
    workflow.add_node("knowledge_qa", _knowledge_qa_wrapper)
    workflow.add_node("data_query", _data_query_wrapper)
    workflow.add_node("report_export", _report_export_wrapper)
    workflow.add_node("menu", menu_node)
    workflow.add_node("chat", _chat_wrapper)

    # 边
    workflow.add_edge(START, "classify")
    workflow.add_conditional_edges(
        "classify",
        _route_by_intent,
        {
            "knowledge_qa": "knowledge_qa",
            "data_query": "data_query",
            "report_export": "report_export",
            "menu": "menu",
            "chat": "chat",
        },
    )
    workflow.add_edge("knowledge_qa", END)
    workflow.add_edge("data_query", END)
    workflow.add_edge("report_export", END)
    workflow.add_edge("menu", END)
    workflow.add_edge("chat", END)

    return workflow.compile()


async def run_agent(
    question: str,
    history: list,
    llm_client: BaseLLMClient,
    embed_client: BaseEmbedClient,
    rerank_client: BaseRerankClient,
    db_session=None,
) -> AgentState:
    """执行 Agent 路由 —— 意图分类 → 路由到对应管道。

    Args:
        question: 用户原始问题
        history: 对话历史 list[ChatMessage]
        llm_client: LLM 客户端
        embed_client: Embedding 客户端
        rerank_client: Rerank 客户端
        db_session: 数据库会话（NL2SQL 路径需要）

    Returns:
        AgentState: 包含 intent, answer, citations, sql_result 等结果
    """
    graph = _build_graph(llm_client, embed_client, rerank_client, db_session)

    initial_state: AgentState = {
        "question": question,
        "history": history,
        "intent": "",
        "answer": "",
        "citations": [],
        "error": "",
    }

    result = await graph.ainvoke(initial_state)
    return result
