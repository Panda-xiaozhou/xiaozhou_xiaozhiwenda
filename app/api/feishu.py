"""飞书机器人事件回调 —— 接收消息、调度 RAG、流式回复卡片消息。"""
import asyncio
import json
import re
import time
import uuid

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from loguru import logger

from app.core.config import settings
from app.core.security import decrypt_feishu_body, verify_feishu_signature

router = APIRouter(prefix="/api/feishu", tags=["feishu"])

# 飞书 Access Token 缓存（生产环境应换 Redis）
_token_cache: dict = {}
_token_expire_at: float = 0


@router.post("/webhook")
async def feishu_webhook(request: Request, background_tasks: BackgroundTasks):
    """飞书事件订阅回调接口。"""
    body = await request.body()
    raw_data = json.loads(body)

    # 飞书配置了 Encrypt Key 时 body 为加密格式 {"encrypt": "..."}，需先解密
    if "encrypt" in raw_data:
        data = decrypt_feishu_body(raw_data["encrypt"])
    else:
        data = raw_data

    # URL 验证 —— 必须在签名校验之前，飞书 challenge 不要求验签
    challenge = data.get("challenge")
    if challenge:
        logger.info(f"飞书 URL 验证: challenge={challenge}")
        return {"challenge": challenge}

    # 签名校验（生产环境强制启用，加密模式下飞书不发送签名头）
    if settings.feishu_encrypt_key and "encrypt" not in raw_data:
        if not verify_feishu_signature(request, body):
            logger.warning("飞书回调签名校验失败")
            raise HTTPException(status_code=401, detail="签名校验失败")

    # 处理事件
    event_type = data.get("header", {}).get("event_type", "")
    logger.info(f"飞书事件: type={event_type}")

    if event_type == "im.message.receive_v1":
        # 立即 ack 飞书（5s 超时），后台异步处理
        background_tasks.add_task(_handle_message_stream, data)
        return {"code": 0}

    return {"code": 0}


async def _handle_message_stream(data: dict) -> None:
    """异步处理飞书消息 —— 流式 RAG 回答。"""
    try:
        event = data.get("event", {})
        message = event.get("message", {})
        chat_id = message.get("chat_id", "")
        content_str = message.get("content", "{}")

        content = json.loads(content_str) if isinstance(content_str, str) else content_str
        text = content.get("text", "")

        # 解析 @提及
        mentions = event.get("message", {}).get("mentions", [])
        if mentions:
            for mention in mentions:
                text = text.replace(f"@_user_{mention.get('id', '_')}", "").strip()
                text = text.replace(mention.get("name", ""), "").strip()

        sender_id = event.get("sender", {}).get("sender_id", {}).get("open_id", "")
        sender_name = "用户"

        if not text:
            await _send_text_reply(chat_id, "请发送文字问题，我来帮您解答。")
            return

        logger.info(f"飞书消息: user={sender_name}({sender_id}), text={text[:100]}")

        # 欢迎/帮助检测 —— 匹配时直接返回能力介绍，跳过 RAG
        if _is_greeting_or_help(text):
            await _send_welcome_card(chat_id)
            return

        # 1. 发送初始卡片并启动思考动画
        message_id = await _send_stream_card(chat_id, "小智正在思考")
        anim_task = asyncio.create_task(_animate_dots(chat_id, message_id, "小智正在思考"))

        try:
            # 2. 执行检索阶段（动画同时运行）
            from app.api.deps import get_deepseek_client, get_siliconflow_client

            deepseek = get_deepseek_client()
            embed_client, rerank_client = get_siliconflow_client()

            # Query 改写
            from app.rag.retrieval.query_rewrite import rewrite_query
            rewritten = await rewrite_query(text, [], deepseek)

            # 检索
            from app.rag.retrieval.hybrid_retriever import hybrid_retrieve
            candidates = await hybrid_retrieve(rewritten, embed_client)

            # Rerank
            from app.rag.retrieval.reranker import rerank_candidates
            ranked = await rerank_candidates(rewritten, candidates, rerank_client, top_k=20) if candidates else []
        finally:
            anim_task.cancel()
            # 等待取消完成
            try:
                await anim_task
            except asyncio.CancelledError:
                pass

        # 2.5 按得分阈值过滤，低分排除
        SCORE_THRESHOLD = 0.6
        ranked = [r for r in ranked if r.get("rerank_score", 0) >= SCORE_THRESHOLD]
        top_score = ranked[0].get("rerank_score", 0) if ranked else 0
        logger.info(
            f"Rerank 过滤后: {len(ranked)} 条 >= {SCORE_THRESHOLD}, top_score={top_score:.4f}"
        )

        if not ranked:
            # 宽泛检索并生成追问建议
            broad_candidates = await hybrid_retrieve(rewritten, embed_client, top_k=30)
            if broad_candidates:
                from app.rag.generation.generator import generate_suggested_questions

                suggestions = await generate_suggested_questions(
                    text, broad_candidates, deepseek
                )
                if suggestions:
                    lines = "\n".join(f"**{i}. {q}**" for i, q in enumerate(suggestions, 1))
                    reply = (
                        f"抱歉，当前知识库中没有找到关于「{text[:50]}」的相关内容。\n\n"
                        f"您是不是想问以下问题：\n\n{lines}"
                    )
                else:
                    reply = "抱歉，当前知识库中没有找到相关内容，建议联系人工处理。"
            else:
                reply = "抱歉，当前知识库中没有找到相关内容，建议联系人工处理。"

            await _update_stream_card_final(
                chat_id, message_id, reply, [], ""
            )
            return

        # 3. 开始流式生成回答
        from app.rag.generation.generator import generate_answer_stream

        session_id = str(uuid.uuid4())
        full_answer = ""
        citations = []
        last_len = 0       # 上次更新时的文字长度
        last_update = 0.0  # 上次更新时间
        min_interval = 1.5   # 最小更新间隔（秒）
        min_new_chars = 40   # 至少累积这么多新字符才更新

        async for chunk_data in generate_answer_stream(
            text, ranked, deepseek, history=""
        ):
            full_answer = chunk_data["answer"]
            if chunk_data["done"]:
                citations = chunk_data["citations"]

            now = time.time()
            new_chars = len(full_answer) - last_len
            elapsed = now - last_update

            # 累积足够文字且间隔足够才更新，或者已是最后一块
            should_update = (
                chunk_data["done"]
                or (new_chars >= min_new_chars and elapsed >= min_interval)
            )

            if should_update:
                last_update = now
                last_len = len(full_answer)
                if chunk_data["done"]:
                    await _update_stream_card_final(
                        chat_id, message_id, full_answer, citations, session_id
                    )
                else:
                    clean = re.sub(r"\s*\[[\d,\s]+\]", "", full_answer)
                    await _update_stream_card(
                        chat_id, message_id, f"小智正在回答...\n\n{clean[:2900]}"
                    )

    except Exception as e:
        logger.error(f"飞书消息处理异常: {e}", exc_info=True)


# ---- 发消息/卡片 ----

async def _send_text_reply(chat_id: str, text: str) -> None:
    """发送纯文本回复。"""
    import httpx

    token = await _get_tenant_access_token()
    url = "https://open.feishu.cn/open-apis/im/v1/messages"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    body = {
        "receive_id": chat_id,
        "msg_type": "text",
        "content": json.dumps({"text": text}),
    }

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(url, params={"receive_id_type": "chat_id"}, headers=headers, json=body)
        if resp.status_code != 200:
            logger.error(f"飞书回复失败: {resp.status_code} {resp.text[:500]}")


async def _send_stream_card(chat_id: str, status_text: str) -> str:
    """发送初始状态卡片，返回 message_id 供后续更新。"""
    import httpx

    return await _do_send_card(chat_id, status_text, False)


async def _update_stream_card(chat_id: str, message_id: str, content: str) -> None:
    """更新流式卡片内容（不带引用和按钮）。"""
    await _do_update_card(message_id, content, False)


async def _update_stream_card_final(
    chat_id: str, message_id: str, answer: str, citations: list[dict], session_id: str
) -> None:
    """更新为最终卡片（含引用和反馈按钮）。"""

    # 去除回答中的引用标记 [1] [2,3] 等
    clean_answer = re.sub(r"\s*\[[\d,\s]+\]", "", answer)

    # 构建去重引用列表
    ref_lines = ""
    if citations:
        seen_titles = set()
        unique_refs = []
        for c in citations:
            title = c.get("doc_title", "未知")
            if title not in seen_titles:
                seen_titles.add(title)
                unique_refs.append(title)
        if unique_refs:
            ref_lines = "\n\n**【参考来源】**\n"
            for title in unique_refs:
                ref_lines += f"\n- {title}"

    content = f"{clean_answer[:2800]}{ref_lines}"
    await _do_update_card(message_id, content, True, session_id)


async def _do_send_card(chat_id: str, content: str, final: bool, session_id: str = "") -> str:
    """发送卡片消息，返回 message_id。"""
    import httpx

    token = await _get_tenant_access_token()
    url = "https://open.feishu.cn/open-apis/im/v1/messages"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    elements = [
        {"tag": "markdown", "content": content},
    ]

    card = {
        "header": {"title": {"tag": "plain_text", "content": "小智问答"}, "template": "blue"},
        "elements": elements,
    }

    body = {
        "receive_id": chat_id,
        "msg_type": "interactive",
        "content": json.dumps(card),
    }

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(url, params={"receive_id_type": "chat_id"}, headers=headers, json=body)
        if resp.status_code != 200:
            logger.error(f"飞书卡片发送失败: {resp.status_code} {resp.text[:500]}")
            return ""

        data = resp.json()
        msg_id = data.get("data", {}).get("message_id", "")
        return msg_id


async def _do_update_card(
    message_id: str, content: str, final: bool, session_id: str = ""
) -> None:
    """更新已发送的卡片消息。"""
    import httpx

    token = await _get_tenant_access_token()
    url = f"https://open.feishu.cn/open-apis/im/v1/messages/{message_id}"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    elements = [
        {"tag": "markdown", "content": content},
    ]

    card = {
        "header": {"title": {"tag": "plain_text", "content": "小智问答"}, "template": "blue"},
        "elements": elements,
    }

    body = {"content": json.dumps(card)}

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.patch(url, headers=headers, json=body)
        if resp.status_code != 200:
            logger.error(f"飞书卡片更新失败: {resp.status_code} {resp.text[:500]}")


# ---- 思考动画 ----

async def _animate_dots(chat_id: str, message_id: str, base_text: str) -> None:
    """更新卡片文字的动态省略号动画，让用户感知思考在进行中。"""
    try:
        frames = [1, 2, 3, 4, 5]  # 点的数量
        i = 0
        while True:
            dots = "." * frames[i % len(frames)]
            # 发射后不管，不等待 HTTP 响应，保证动画节奏稳定 0.5s
            asyncio.create_task(_do_update_card(message_id, f"{base_text}{dots}", False))
            i += 1
            await asyncio.sleep(0.5)
    except asyncio.CancelledError:
        # 动画被取消，正常退出
        pass


# ---- 欢迎引导 ----

_GREETING_PATTERNS = [
    "你好", "您好", "嗨", "hi", "hello", "hey",
    "在吗", "在不在", "在么",
]
_HELP_PATTERNS = [
    "能做什么", "能干啥", "有什么功能", "能帮我", "能帮我什么",
    "会什么", "会干啥", "你会什么", "怎么用", "如何使用",
    "使用说明", "使用指南", "帮助", "help", "可以查",
    "能查什么", "能查啥", "可以问", "能问什么",
]


def _is_greeting_or_help(text: str) -> bool:
    """检测用户消息是否为问候或能力询问。"""
    text_lower = text.strip().lower()
    for p in _GREETING_PATTERNS:
        if p in text_lower:
            return True
    for p in _HELP_PATTERNS:
        if p in text_lower:
            return True
    return False


async def _send_welcome_card(chat_id: str) -> None:
    """发送欢迎/能力介绍卡片。"""
    from app.api.deps import get_deepseek_client
    from app.rag.generation.generator import generate_welcome_message

    message_id = await _send_stream_card(chat_id, "小智正在思考")
    anim_task = asyncio.create_task(_animate_dots(chat_id, message_id, "小智正在思考"))

    try:
        deepseek = get_deepseek_client()
        welcome_text = await generate_welcome_message(deepseek)
    finally:
        anim_task.cancel()
        try:
            await anim_task
        except asyncio.CancelledError:
            pass

    await _update_stream_card_final(chat_id, message_id, welcome_text, [], "")


# ---- Token 管理 ----

async def _get_tenant_access_token() -> str:
    """获取飞书 tenant_access_token（带缓存）。"""
    import httpx

    global _token_cache, _token_expire_at

    now = time.time()
    if _token_cache.get("token") and now < _token_expire_at:
        return _token_cache["token"]

    if not settings.feishu_app_id or not settings.feishu_app_secret:
        logger.warning("飞书应用凭证未配置，使用占位 token")
        return ""

    url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
    body = {"app_id": settings.feishu_app_id, "app_secret": settings.feishu_app_secret}

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(url, json=body)
        data = resp.json()
        token = data.get("tenant_access_token", "")
        expire = data.get("expire", 7200)
        _token_cache["token"] = token
        _token_expire_at = now + expire - 60  # 提前 1 分钟刷新
        return token
