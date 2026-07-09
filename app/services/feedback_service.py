"""用户反馈服务 —— 点赞/点踩记录。"""
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.feedback import Feedback


async def save_feedback(
    message_id: str,
    session_id: str,
    user_id: str,
    rating: str,
    comment: str = "",
    db_session: AsyncSession = None,
) -> Feedback:
    """保存用户反馈。"""
    fb = Feedback(
        id=str(uuid.uuid4()),
        message_id=message_id,
        session_id=session_id,
        user_id=user_id,
        rating=rating,
        comment=comment or None,
    )

    if db_session:
        db_session.add(fb)
        await db_session.commit()

    return fb


async def get_feedback_stats(session: AsyncSession) -> dict:
    """获取反馈统计。"""
    stmt = select(Feedback)
    result = await session.execute(stmt)
    feedbacks = result.scalars().all()

    total = len(feedbacks)
    useful = sum(1 for f in feedbacks if f.rating == "useful")
    useless = sum(1 for f in feedbacks if f.rating == "useless")

    return {
        "total": total,
        "useful": useful,
        "useless": useless,
        "useful_rate": useful / total if total > 0 else 0,
    }
