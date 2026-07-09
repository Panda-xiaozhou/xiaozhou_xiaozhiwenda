"""会话管理服务 —— 历史记录、消息存取、会话总结。"""
import json
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.llm.base import ChatMessage
from app.models.session import ChatMessage as ChatMessageModel
from app.models.session import ChatSession


async def get_or_create_session(
    user_id: str,
    user_name: str,
    source: str,
    session: AsyncSession,
) -> ChatSession:
    """获取最近的活跃会话或创建新会话。"""
    stmt = (
        select(ChatSession)
        .where(ChatSession.user_id == user_id)
        .order_by(ChatSession.updated_at.desc())
        .limit(1)
    )
    result = await session.execute(stmt)
    s = result.scalar_one_or_none()

    if s is None:
        s = ChatSession(
            id=str(uuid.uuid4()),
            user_id=user_id,
            user_name=user_name,
            source=source,
        )
        session.add(s)
        await session.commit()
        await session.refresh(s)

    return s


async def save_messages(
    session_id: str,
    question: str,
    answer: str,
    citations: list[dict],
    db_session: AsyncSession,
) -> None:
    """保存一轮问答到会话历史。"""
    user_msg = ChatMessageModel(
        id=str(uuid.uuid4()),
        session_id=session_id,
        role="user",
        content=question,
    )
    db_session.add(user_msg)

    assistant_msg = ChatMessageModel(
        id=str(uuid.uuid4()),
        session_id=session_id,
        role="assistant",
        content=answer,
        citations=json.dumps(citations, ensure_ascii=False) if citations else None,
    )
    db_session.add(assistant_msg)

    # 更新会话计数
    stmt = select(ChatSession).where(ChatSession.id == session_id)
    result = await db_session.execute(stmt)
    s = result.scalar_one_or_none()
    if s:
        s.message_count += 2
        s.updated_at = datetime.now()

    await db_session.commit()


async def get_history(
    session_id: str,
    db_session: AsyncSession,
    max_messages: int = 20,
) -> list[ChatMessage]:
    """获取会话最近的对话历史。"""
    stmt = (
        select(ChatMessageModel)
        .where(ChatMessageModel.session_id == session_id)
        .order_by(ChatMessageModel.created_at.desc())
        .limit(max_messages)
    )
    result = await db_session.execute(stmt)
    rows = list(result.scalars())
    rows.reverse()  # 正序

    return [ChatMessage(role=r.role, content=r.content) for r in rows]
