"""问答 REST API —— 直接对话接口（调试/备用）。"""
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from app.api.deps import get_db, get_deepseek_client, get_siliconflow_client
from app.rag.pipeline import run_rag_pipeline
from app.services.chat_service import get_history, get_or_create_session, save_messages

router = APIRouter(prefix="/api/chat", tags=["chat"])


class ChatRequest(BaseModel):
    question: str
    session_id: str = ""
    user_id: str = "anonymous"
    user_name: str = ""


class ChatResponse(BaseModel):
    answer: str
    citations: list[dict]
    session_id: str
    model: str = ""
    usage: dict = {}
    rewritten_query: str = ""
    blocked: bool = False
    block_reason: str = ""


@router.post("", response_model=ChatResponse)
async def chat(
    req: ChatRequest,
    session: AsyncSession = Depends(get_db),
):
    """RAG 问答接口。"""
    deepseek = get_deepseek_client()
    embed_client, rerank_client = get_siliconflow_client()

    # 会话管理
    sess = await get_or_create_session(
        user_id=req.user_id,
        user_name=req.user_name,
        source="api",
        session=session,
    )

    # 获取历史
    history = await get_history(sess.id, session)

    # 执行 RAG pipeline
    result = await run_rag_pipeline(
        question=req.question,
        llm_client=deepseek,
        embed_client=embed_client,
        rerank_client=rerank_client,
        history=history,
    )

    # 保存问答记录
    await save_messages(
        session_id=sess.id,
        question=req.question,
        answer=result["answer"],
        citations=result.get("citations", []),
        db_session=session,
    )

    return ChatResponse(
        answer=result["answer"],
        citations=result.get("citations", []),
        session_id=sess.id,
        model=result.get("model", ""),
        usage=result.get("usage", {}),
        rewritten_query=result.get("rewritten_query", ""),
        blocked=result.get("blocked", False),
        block_reason=result.get("block_reason", ""),
    )
