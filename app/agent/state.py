"""Agent 状态定义 —— LangGraph StateGraph 的 State 类型。"""
from typing import NotRequired, TypedDict

from app.llm.base import ChatMessage


class AgentState(TypedDict):
    # 输入
    question: str
    history: list[ChatMessage]

    # 分类
    intent: str

    # RAG 结果
    answer: str
    citations: list[dict]

    # NL2SQL 结果
    sql_result: NotRequired[dict | None]
    bitable_url: NotRequired[str | None]

    # 错误
    error: str
