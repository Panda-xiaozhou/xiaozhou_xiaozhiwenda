"""飞书机器人事件回调 —— 接收消息、调度 RAG、流式回复卡片消息。"""
import asyncio
import json
import re
import time
import uuid
from datetime import date, timedelta

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from loguru import logger

from app.core.config import settings
from app.core.security import decrypt_feishu_body, verify_feishu_signature

router = APIRouter(prefix="/api/feishu", tags=["feishu"])

# 飞书 Access Token 缓存（生产环境应换 Redis）
_token_cache: dict = {}
_token_expire_at: float = 0

# 复用 httpx 客户端，避免每次请求创建新连接
_card_client: httpx.AsyncClient | None = None

# 卡片更新版本号，防止非阻塞中间更新覆盖最终卡片
_card_version: dict[str, int] = {}

async def _get_card_client() -> httpx.AsyncClient:
    global _card_client
    if _card_client is None:
        _card_client = httpx.AsyncClient(timeout=httpx.Timeout(10.0))
    return _card_client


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

    # 签名校验（仅非加密事件需要；加密模式下飞书不发送签名头）
    if settings.feishu_encrypt_key and "encrypt" not in raw_data:
        # 飞书签名：加密事件用 encrypt_key，非加密事件用 verification_token
        ok = verify_feishu_signature(request, body, use_encrypt_key=True)
        if not ok:
            ok = verify_feishu_signature(request, body, use_encrypt_key=False)
        if not ok:
            logger.warning("飞书回调签名校验失败")
            raise HTTPException(status_code=401, detail="签名校验失败")

    # 处理事件
    event_type = data.get("header", {}).get("event_type", "")
    logger.info(f"飞书事件: type={event_type}")

    if event_type == "im.message.receive_v1":
        background_tasks.add_task(_handle_message_stream, data)
        return {"code": 0}

    if event_type in ("card.action.trigger", "card.action.trigger_v1"):
        background_tasks.add_task(_handle_card_action, data)
        return {"toast": {"type": "info", "content": "正在生成报表，请稍候..."}}

    return {"code": 0}


async def _handle_message_stream(data: dict) -> None:
    """异步处理飞书消息 —— 流式 RAG 回答。"""
    try:
        db_gen = None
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

        # 菜单关键词 —— 发送订单报表交互卡片
        _menu_keywords = {"菜单", "订单报表", "报表", "日报", "周报", "月报"}
        if text.strip() in _menu_keywords:
            await _send_menu_card(chat_id)
            return

        # 数据库查询路由
        # "##" → 导出飞书多维表格    "#" → 卡片内联表格预览
        BITABLE_QUERY_PREFIX = "##"
        DB_QUERY_PREFIX = "#"

        if text.startswith(BITABLE_QUERY_PREFIX):
            real_question = text[len(BITABLE_QUERY_PREFIX):].lstrip("：: ").strip()
            if real_question:
                await _handle_nl2sql_bitable(chat_id, real_question, sender_id, sender_name)
            else:
                await _send_text_reply(chat_id, "请在 ## 后输入你要查询的问题")
            return
        elif text.startswith(DB_QUERY_PREFIX):
            real_question = text[len(DB_QUERY_PREFIX):].lstrip("：: ").strip()
            if real_question:
                await _handle_nl2sql_stream(chat_id, real_question, sender_id, sender_name)
            else:
                await _send_text_reply(chat_id, "请在 # 后输入你要查询的问题")
            return

        logger.info(f"飞书消息: user={sender_name}({sender_id}), text={text[:100]}")

        # 1. 发送初始卡片并启动思考动画
        message_id = await _send_stream_card(chat_id, "小智正在思考")
        if not message_id:
            logger.error("卡片创建失败（message_id 为空），回退纯文本")
            await _send_text_reply(chat_id, "抱歉，服务暂时不可用，请稍后重试。")
            return
        anim_task = asyncio.create_task(_animate_dots(chat_id, message_id, "小智正在思考"))

        db_session = None
        sess = None
        history = []

        try:
            # 2. 获取数据库会话和对话历史
            from app.api.deps import get_db
            from app.services.chat_service import get_or_create_session, get_history, save_messages

            db_gen = get_db()
            db_session = await db_gen.__anext__()

            try:
                sess = await get_or_create_session(
                    user_id=sender_id,
                    user_name=sender_name,
                    source="feishu",
                    session=db_session,
                )
                history = await get_history(sess.id, db_session)
                logger.info(f"会话 {sess.id}: user={sender_id}, 历史消息数={len(history)}")
            except Exception as e:
                logger.error(f"会话初始化失败: {e}", exc_info=True)

            # 3. 执行检索阶段（动画同时运行）
            from app.api.deps import get_deepseek_client, get_siliconflow_client

            deepseek = get_deepseek_client()
            embed_client, rerank_client = get_siliconflow_client()

            # Query 改写（带历史）
            from app.rag.retrieval.query_rewrite import rewrite_query
            rewritten = await rewrite_query(text, history, deepseek)

            # 检索
            from app.rag.retrieval.hybrid_retriever import hybrid_retrieve
            candidates = await hybrid_retrieve(rewritten, embed_client)

            # Rerank
            from app.rag.retrieval.reranker import rerank_candidates
            ranked = await rerank_candidates(rewritten, candidates, rerank_client, top_k=20) if candidates else []
        finally:
            anim_task.cancel()
            try:
                await anim_task
            except asyncio.CancelledError:
                pass

        # 2.5 按得分阈值过滤
        SCORE_THRESHOLD = 0.4
        ranked = [r for r in ranked if r.get("rerank_score", 0) >= SCORE_THRESHOLD]
        top_score = ranked[0].get("rerank_score", 0) if ranked else 0
        logger.info(
            f"Rerank 过滤后: {len(ranked)} 条 >= {SCORE_THRESHOLD}, top_score={top_score:.4f}"
        )

        if not ranked:
            # 知识库无高相关匹配时，传空上下文给 LLM，让聊天助手自行应对
            ranked = []

        # 4. 开始流式生成回答
        from app.rag.generation.generator import generate_answer_stream

        session_id = sess.id if sess else str(uuid.uuid4())
        full_answer = ""
        citations = []
        last_len = 0
        last_update = 0.0
        min_interval = 0.1
        min_new_chars = 8
        version = 0

        async for chunk_data in generate_answer_stream(
            text, ranked, deepseek, history_messages=history
        ):
            full_answer = chunk_data["answer"]
            if chunk_data["done"]:
                citations = chunk_data["citations"]

            now = time.time()
            new_chars = len(full_answer) - last_len
            elapsed = now - last_update

            should_update = (
                chunk_data["done"]
                or (new_chars >= min_new_chars and elapsed >= min_interval)
            )

            if should_update:
                last_update = now
                last_len = len(full_answer)
                if chunk_data["done"]:
                    if sess and db_session:
                        try:
                            await save_messages(
                                sess.id, text, full_answer, citations, db_session
                            )
                            logger.info(f"消息已保存: session={sess.id}")
                        except Exception as e:
                            logger.error(f"保存消息失败: {e}", exc_info=True)

                    version += 1
                    await _update_stream_card_final(
                        chat_id, message_id, full_answer, citations, session_id, version
                    )
                else:
                    version += 1
                    clean = re.sub(r"\s*\[[\d,\s]+\]", "", full_answer).strip()
                    asyncio.create_task(
                        _update_stream_card(chat_id, message_id, clean[-800:], version)
                    )

    except Exception as e:
        logger.error(f"飞书消息处理异常: {e}", exc_info=True)

    finally:
        # 确保 DB 会话被关闭
        if db_gen is not None:
            try:
                await db_gen.aclose()
            except Exception:
                pass


# ── 菜单卡片 & 报表查询模板 ───────────────────────────────

def _get_report_question(report_type: str) -> tuple[str, str]:
    """根据报表类型生成带动态日期的 NL2SQL 问题。返回 (问题文本, 显示标签)。"""
    today = date.today()

    if report_type == "daily":
        label = "订单日报"
        question = (
            f"今天（{today.isoformat()}）所有订单的详细信息，"
            "需要关联 orders、shops、customers、products 四张表，"
            "查询字段：order_id、order_date、shops.shop_name、shops.platform、"
            "customers.name、products.product_name、quantity、unit_price、total_amount、"
            "orders.status、orders.channel，"
            "按 order_date 降序排列"
        )
    elif report_type == "weekly":
        label = "订单周报"
        monday = today - timedelta(days=today.weekday())
        sunday = monday + timedelta(days=6)
        question = (
            f"查询 {monday.isoformat()} 至 {sunday.isoformat()} 的订单汇总统计，"
            "从 orders 表 JOIN shops 表，"
            "按 order_date 和 shops.shop_name 和 shops.platform 分组，"
            "统计字段：order_date（日期）、shops.shop_name（店铺名）、shops.platform（平台）、"
            "COUNT(order_id)（订单数）、SUM(total_amount)（销售额总额）、"
            "ROUND(SUM(total_amount)/COUNT(order_id), 2)（平均客单价），"
            "排除 status 为 cancelled 和 refunded 的订单"
        )
    elif report_type == "monthly":
        label = "订单月报"
        month_start = today.replace(day=1)
        question = (
            f"查询 {month_start.isoformat()} 至 {today.isoformat()} 的订单汇总统计，"
            "从 orders 表 JOIN shops 表，"
            "按 order_date 和 shops.shop_name 和 shops.platform 分组，"
            "统计字段：order_date（日期）、shops.shop_name（店铺名）、shops.platform（平台）、"
            "COUNT(order_id)（订单数）、SUM(total_amount)（销售额总额）、"
            "ROUND(SUM(total_amount)/COUNT(order_id), 2)（平均客单价），"
            "排除 status 为 cancelled 和 refunded 的订单"
        )
    else:
        return "", ""

    return question, label


async def _send_menu_card(chat_id: str) -> None:
    """发送订单报表菜单卡片（含 3 个回调按钮）。"""
    token = await _get_tenant_access_token()
    if not token:
        await _send_text_reply(chat_id, "抱歉，服务暂时不可用，请稍后重试。")
        return

    card_content = {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": "订单报表生成"},
            "template": "blue",
        },
        "elements": [
            {
                "tag": "markdown",
                "content": "请选择要生成的报表类型，点击按钮即可自动生成飞书多维表格：",
            },
            {"tag": "hr"},
            {
                "tag": "action",
                "actions": [
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": "  订单日报  "},
                        "type": "primary",
                        "value": json.dumps({"action": "order_report", "type": "daily"}),
                    },
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": "  订单周报  "},
                        "type": "primary",
                        "value": json.dumps({"action": "order_report", "type": "weekly"}),
                    },
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": "  订单月报  "},
                        "type": "default",
                        "value": json.dumps({"action": "order_report", "type": "monthly"}),
                    },
                ],
            },
            {"tag": "hr"},
            {
                "tag": "note",
                "elements": [
                    {
                        "tag": "plain_text",
                        "content": "报表将自动导出为飞书多维表格，包含彩色样式字段",
                    }
                ],
            },
        ],
    }

    url = "https://open.feishu.cn/open-apis/im/v1/messages"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    body = {
        "receive_id": chat_id,
        "msg_type": "interactive",
        "content": json.dumps(card_content),
    }

    client = await _get_card_client()
    resp = await client.post(
        url, params={"receive_id_type": "chat_id"}, headers=headers, json=body
    )
    if resp.status_code != 200:
        logger.error(f"菜单卡片发送失败: {resp.status_code} {resp.text[:500]}")
        await _send_text_reply(chat_id, "菜单加载失败，请稍后重试。")
    else:
        logger.info(f"菜单卡片已发送至 chat_id={chat_id}")


async def _handle_nl2sql_bitable(
    chat_id: str, question: str, sender_id: str, sender_name: str
) -> None:
    """NL2SQL + 多维表格导出 —— "##" 前缀触发。"""
    db_gen = None
    db_session = None

    try:
        # 1. 发送初始卡片并启动动画
        message_id = await _send_stream_card(chat_id, "小智正在查询数据库并生成多维表格")
        if not message_id:
            await _send_text_reply(chat_id, "抱歉，服务暂时不可用，请稍后重试。")
            return
        anim_task = asyncio.create_task(
            _animate_dots(chat_id, message_id, "小智正在查询数据库并生成多维表格")
        )

        try:
            from app.api.deps import get_db, get_deepseek_client, get_siliconflow_client

            db_gen = get_db()
            db_session = await db_gen.__anext__()

            deepseek = get_deepseek_client()
            embed_client, _ = get_siliconflow_client()

            from app.rag.nl2sql import nl2sql_query

            result = await nl2sql_query(
                question=question,
                embed_client=embed_client,
                llm_client=deepseek,
                db_session=db_session,
            )
        finally:
            anim_task.cancel()
            try:
                await anim_task
            except asyncio.CancelledError:
                pass

        # 2. 查询失败
        if not result["success"]:
            error_msg = result.get("error", "未知错误")
            logger.error(f"NL2SQL bitable 查询失败: {error_msg}")
            await _update_card_msg(
                message_id,
                text=f"查询数据库时出了问题：{error_msg[:200]}",
                version=1,
            )
            return

        columns = result.get("columns", [])
        rows = result.get("rows", [])
        row_count = result.get("row_count", 0)
        answer = result.get("answer", "查询完成")

        if not columns or not rows:
            await _update_card_msg(
                message_id,
                text=f"{answer}\n\n查询结果为空，无需生成多维表格。",
                version=1,
            )
            return

        # 3. 生成多维表格（第二阶段动画）
        await _update_card_msg(message_id, text="小智正在生成多维表格", version=1)
        anim_task2 = asyncio.create_task(
            _animate_dots(chat_id, message_id, "小智正在生成多维表格")
        )

        try:
            from app.services.bitable_service import create_bitable_from_query
            from app.core.config import settings

            token = await _get_tenant_access_token()
            http_client = await _get_card_client()

            bitable_result = await create_bitable_from_query(
                question=question,
                columns=columns,
                rows=rows,
                row_count=row_count,
                token=token,
                client=http_client,
                max_rows=settings.bitable_max_rows,
                batch_size=settings.bitable_batch_size,
                base_name_prefix=settings.bitable_base_name_prefix,
            )
        finally:
            anim_task2.cancel()
            try:
                await anim_task2
            except asyncio.CancelledError:
                pass

        # 4. 发送结果
        if bitable_result.success:
            await _send_bitable_result_card(
                chat_id=chat_id,
                message_id=message_id,
                answer=answer,
                row_count=row_count,
                actual_count=bitable_result.row_count,
                base_url=bitable_result.base_url,
            )
        else:
            # 降级：多维表格创建失败，回退到内联表格
            logger.warning(f"Bitable 创建失败，降级为内联表格: {bitable_result.error}")
            card_elements = [
                {
                    "tag": "markdown",
                    "content": "多维表格生成失败，以下为内联表格展示：\n\n" + answer,
                },
            ]
            tbl = _build_table_element(columns, rows, max_rows=30, max_cols=10)
            if tbl:
                card_elements.append(tbl)
            ok = await _update_card_msg(message_id, elements=card_elements, version=1)
            if not ok:
                fallback_text = answer + _build_result_table(columns, rows, row_count)
                fallback_text = fallback_text[:2800]
                ok2 = await _update_card_msg(message_id, text=fallback_text, version=1)
                if not ok2:
                    await _send_text_reply(chat_id, fallback_text[:2000])

    except Exception as e:
        logger.error(f"NL2SQL bitable 处理异常: {e}", exc_info=True)
        await _send_text_reply(chat_id, "生成多维表格时发生异常，请稍后重试。")

    finally:
        if db_gen is not None:
            try:
                await db_gen.aclose()
            except Exception:
                pass


async def _send_bitable_result_card(
    chat_id: str,
    message_id: str,
    answer: str,
    row_count: int,
    actual_count: int,
    base_url: str,
) -> None:
    """发送多维表格导出成功的交互卡片（含跳转按钮）。"""
    truncated = answer[:1000]
    count_note = ""
    if actual_count < row_count:
        count_note = f"（已写入前 {actual_count} 行）"

    summary = f"**查询结果**\n\n{truncated}\n\n共 {row_count} 行数据{count_note}"

    elements = [
        {"tag": "markdown", "content": summary},
        {
            "tag": "action",
            "actions": [
                {
                    "tag": "button",
                    "text": {"tag": "plain_text", "content": "查看多维表格"},
                    "type": "primary",
                    "url": base_url,
                },
            ],
        },
    ]

    ok = await _update_card_msg(message_id, elements=elements, version=1)
    if not ok:
        fallback = f"{summary}\n\n点击链接查看：{base_url}"
        ok2 = await _update_card_msg(message_id, text=fallback[:2800], version=1)
        if not ok2:
            await _send_text_reply(chat_id, fallback[:2000])


# ── 卡片按钮回调处理 ────────────────────────────────────────

async def _handle_card_action(data: dict) -> None:
    """处理卡片按钮回调 —— 订单报表生成。"""
    db_gen = None
    db_session = None

    try:
        # 兼容新旧两种回调格式
        logger.info(f"卡片回调原始数据: {json.dumps(data, ensure_ascii=False)[:800]}")

        event = data.get("event", {})
        context: dict = {}
        if event and isinstance(event, dict):
            # 新版 card.action.trigger: data.event.action.value
            action = event.get("action", {})
            context = event.get("context", {}) if isinstance(event.get("context"), dict) else {}
            chat_id = context.get("open_chat_id", "")
        else:
            # 旧版 card.action.trigger_v1: 扁平结构
            action = data.get("action", {})
            chat_id = data.get("open_chat_id", "")

        # 防御：飞书部分字段可能是 JSON 字符串而非 dict
        if isinstance(action, str):
            action = json.loads(action)

        action_value_str = action.get("value", "{}")

        try:
            action_value = json.loads(action_value_str) if isinstance(action_value_str, str) else action_value_str
            # 飞书对 value 可能双重 JSON 编码，解码一次后仍是字符串则需要再解一层
            if isinstance(action_value, str):
                action_value = json.loads(action_value)
        except json.JSONDecodeError:
            logger.warning(f"无法解析卡片 action value: {action_value_str!r}")
            return

        action_type = action_value.get("type", "")

        if not chat_id:
            logger.warning("卡片回调缺少 open_chat_id")
            return

        # 映射到 NL2SQL 问题
        question, label = _get_report_question(action_type)
        if not question:
            logger.warning(f"未知的报表类型: {action_type}")
            return

        logger.info(f"卡片回调: 用户请求{label}, chat_id={chat_id}")

        # 1. 发送初始卡片 + 动画
        message_id = await _send_stream_card(chat_id, f"小智正在查询数据库并生成{label}")
        if not message_id:
            await _send_text_reply(chat_id, "抱歉，服务暂时不可用，请稍后重试。")
            return
        anim_task = asyncio.create_task(
            _animate_dots(chat_id, message_id, f"小智正在查询数据库并生成{label}")
        )

        try:
            from app.api.deps import get_db, get_deepseek_client, get_siliconflow_client

            db_gen = get_db()
            db_session = await db_gen.__anext__()

            deepseek = get_deepseek_client()
            embed_client, _ = get_siliconflow_client()

            from app.rag.nl2sql import nl2sql_query

            result = await nl2sql_query(
                question=question,
                embed_client=embed_client,
                llm_client=deepseek,
                db_session=db_session,
            )
        finally:
            anim_task.cancel()
            try:
                await anim_task
            except asyncio.CancelledError:
                pass

        # 2. 查询失败
        if not result["success"]:
            error_msg = result.get("error", "未知错误")
            logger.error(f"NL2SQL 报表查询失败: {error_msg}")
            await _update_card_msg(
                message_id,
                text=f"生成{label}时查询数据库失败：{error_msg[:200]}",
                version=1,
            )
            return

        columns = result.get("columns", [])
        rows = result.get("rows", [])
        row_count = result.get("row_count", 0)
        answer = result.get("answer", "查询完成")

        if not columns or not rows:
            await _update_card_msg(
                message_id,
                text=f"{answer}\n\n查询结果为空，无需生成多维表格。",
                version=1,
            )
            return

        # 3. 生成多维表格（第二阶段动画）
        await _update_card_msg(message_id, text=f"小智正在生成{label}多维表格", version=1)
        anim_task2 = asyncio.create_task(
            _animate_dots(chat_id, message_id, f"小智正在生成{label}多维表格")
        )

        try:
            from app.services.bitable_service import create_bitable_from_query

            token = await _get_tenant_access_token()
            http_client = await _get_card_client()

            bitable_result = await create_bitable_from_query(
                question=question,
                columns=columns,
                rows=rows,
                row_count=row_count,
                token=token,
                client=http_client,
                max_rows=settings.bitable_max_rows,
                batch_size=settings.bitable_batch_size,
                base_name_prefix=settings.bitable_base_name_prefix,
            )
        finally:
            anim_task2.cancel()
            try:
                await anim_task2
            except asyncio.CancelledError:
                pass

        # 4. 发送结果
        if bitable_result.success:
            await _send_bitable_result_card(
                chat_id=chat_id,
                message_id=message_id,
                answer=answer,
                row_count=row_count,
                actual_count=bitable_result.row_count,
                base_url=bitable_result.base_url,
            )
        else:
            # 降级：多维表格创建失败，回退到内联表格
            logger.warning(f"Bitable 报表创建失败，降级为内联表格: {bitable_result.error}")
            card_elements = [
                {
                    "tag": "markdown",
                    "content": f"{label}多维表格生成失败，以下为内联表格展示：\n\n" + answer,
                },
            ]
            tbl = _build_table_element(columns, rows, max_rows=30, max_cols=10)
            if tbl:
                card_elements.append(tbl)
            ok = await _update_card_msg(message_id, elements=card_elements, version=1)
            if not ok:
                fallback_text = answer + _build_result_table(columns, rows, row_count)
                fallback_text = fallback_text[:2800]
                ok2 = await _update_card_msg(message_id, text=fallback_text, version=1)
                if not ok2:
                    await _send_text_reply(chat_id, fallback_text[:2000])

    except Exception as e:
        logger.error(f"卡片回调处理异常: {e}", exc_info=True)
        await _send_text_reply(chat_id, "生成报表时发生异常，请稍后重试。")

    finally:
        if db_gen is not None:
            try:
                await db_gen.aclose()
            except Exception:
                pass


async def _handle_nl2sql_stream(
    chat_id: str, question: str, sender_id: str, sender_name: str
) -> None:
    """NL2SQL 流式处理 —— 自然语言查询数据库。"""
    db_gen = None
    db_session = None

    try:
        # 1. 发送初始消息并启动动画
        message_id = await _send_stream_card(chat_id, "小智正在查询数据库")
        if not message_id:
            await _send_text_reply(chat_id, "抱歉，服务暂时不可用，请稍后重试。")
            return
        anim_task = asyncio.create_task(_animate_dots(chat_id, message_id, "小智正在查询数据库"))

        try:
            # 2. 获取数据库会话和客户端
            from app.api.deps import get_db, get_deepseek_client, get_siliconflow_client

            db_gen = get_db()
            db_session = await db_gen.__anext__()

            deepseek = get_deepseek_client()
            embed_client, _ = get_siliconflow_client()

            # 3. 执行 NL2SQL
            from app.rag.nl2sql import nl2sql_query

            result = await nl2sql_query(
                question=question,
                embed_client=embed_client,
                llm_client=deepseek,
                db_session=db_session,
            )
        finally:
            anim_task.cancel()
            try:
                await anim_task
            except asyncio.CancelledError:
                pass

        # 4. 构建回复内容
        if result["success"]:
            answer = result.get("answer", "查询完成")
            rows = result.get("rows", [])
            columns = result.get("columns", [])
            row_count = result.get("row_count", 0)

            # 卡片元素：摘要 + 数据表格
            card_elements = [
                {"tag": "markdown", "content": answer},
            ]
            if columns and rows:
                tbl = _build_table_element(columns, rows, max_rows=20, max_cols=10)
                if tbl:
                    card_elements.append(tbl)

            ok = await _update_card_msg(message_id, elements=card_elements, version=1)
            if not ok:
                # 表格渲染失败时（如飞书 table 组件格式不兼容），用纯文本 + markdown 表格兜底
                logger.warning("卡片 table 更新失败，回退纯文本表格")
                fallback_text = answer
                if columns and rows:
                    fallback_text += _build_result_table(columns, rows, row_count)
                fallback_text = fallback_text[:2800]
                ok2 = await _update_card_msg(message_id, text=fallback_text, version=1)
                if not ok2:
                    await _send_text_reply(chat_id, fallback_text[:2000])
        else:
            error_msg = result.get('error', '')
            logger.error(f"NL2SQL 查询失败: {error_msg}")
            await _update_card_msg(message_id, text="抱歉，查询数据库时出了一点问题，你可以换个方式再问一次试试。")

    except Exception as e:
        logger.error(f"NL2SQL 处理异常: {e}", exc_info=True)
        await _send_text_reply(chat_id, "查询数据库时发生异常，请稍后重试。")

    finally:
        if db_gen is not None:
            try:
                await db_gen.aclose()
            except Exception:
                pass


# ---- 结果表格格式化 ----

# 内部技术列，默认隐藏
_HIDDEN_COLUMNS = {"created_at", "updated_at"}

# 日期列后缀
_DATE_COLUMNS = {"_date", "_at"}  # order_date, open_date, start_date, end_date, register_date

# 金额列后缀
_MONEY_COLUMNS = {"amount", "price", "cost", "budget", "sales"}

# 转化率列
_RATE_COLUMNS = {"rate", "roi"}


def _fmt_val(col: str, val) -> str:
    """根据列名智能格式化单个单元格的值。"""
    if val is None:
        return "-"

    col_lower = col.lower()

    # 日期类型
    if isinstance(val, str) and len(val) >= 19 and val[4] == "-" and val[10] == " ":
        return val[:10]  # 去时间部分，只留 YYYY-MM-DD

    # 浮点数格式化
    if isinstance(val, float):
        # 转化率列
        if any(kw in col_lower for kw in _RATE_COLUMNS):
            return f"{val * 100:.2f}%"
        # 金额/数量列
        if any(kw in col_lower for kw in _MONEY_COLUMNS):
            return f"{val:,.2f}"
        # 普通浮点
        return f"{val:.2f}"

    return str(val)


def _build_result_table(columns: list[str], rows: list[tuple], row_count: int) -> str:
    """构建优化后的数据展示表格。"""
    if not columns or not rows:
        return ""

    # 过滤隐藏列
    visible_idx = [i for i, c in enumerate(columns) if c.lower() not in _HIDDEN_COLUMNS]
    if not visible_idx:
        visible_idx = list(range(len(columns)))

    visible_cols = [columns[i] for i in visible_idx]

    # 列名美化（去掉下划线前缀，首字母大写处理）
    # 简单保留原始列名即可，不做过度翻译

    table = f"\n\n**查询结果**（共{row_count}行，展示前10行）\n\n"

    # 表头
    table += "| " + " | ".join(visible_cols) + " |\n"
    table += "| " + " | ".join(["---"] * len(visible_cols)) + " |\n"

    # 数据行
    for r in rows[:10]:
        cells = [_fmt_val(columns[i], r[i]) for i in visible_idx]
        table += "| " + " | ".join(cells) + " |\n"

    if row_count > 10:
        table += f"\n*... 还有 {row_count - 10} 行结果未展示*"

    return table


def _build_table_element(
    columns: list[str], rows: list[tuple], max_rows: int = 20, max_cols: int = 10
) -> dict | None:
    """构建飞书卡片 table 元素。

    rows 格式为对象数组: [{"col_name": "val"}, ...]（key 对应 columns[].name）。
    """
    if not columns or not rows:
        return None

    # 过滤隐藏列并限制列数
    visible_idx = [i for i, c in enumerate(columns) if c.lower() not in _HIDDEN_COLUMNS]
    if not visible_idx:
        visible_idx = list(range(len(columns)))
    visible_idx = visible_idx[:max_cols]

    # 构建唯一的列标识名（处理 JOIN 导致的重复列名）
    def _make_unique_names(indices: list[int]) -> list[str]:
        seen: dict[str, int] = {}
        result = []
        for i in indices:
            raw = columns[i]
            # 列名只保留字母数字和下划线，飞书 table 要求合法标识符
            safe = re.sub(r"[^a-zA-Z0-9_]", "_", raw).strip("_") or f"col_{i}"
            if safe not in seen:
                seen[safe] = 0
                result.append(safe)
            else:
                seen[safe] += 1
                result.append(f"{safe}_{seen[safe]}")
        return result

    col_names = _make_unique_names(visible_idx)

    # 推断列数据类型
    def infer_type(col: str, sample_val) -> str:
        col_lower = col.lower()
        if any(kw in col_lower for kw in _RATE_COLUMNS):
            return "number"
        if any(kw in col_lower for kw in _MONEY_COLUMNS):
            return "number"
        if isinstance(sample_val, (int, float)):
            return "number"
        return "text"

    sample_row = rows[0] if rows else []
    col_defs = []
    col_types = []  # 记录每列的 data_type，用于行值类型判断
    for j, i in enumerate(visible_idx):
        c = columns[i]
        sample = sample_row[i] if i < len(sample_row) else ""
        col_types.append(infer_type(c, sample))
        col_defs.append({
            "name": col_names[j],
            "display_name": c,
            "data_type": col_types[-1],
        })

    # 构建行数据（对象数组格式，key 对应 column name）
    # number 列传数值而非字符串，否则飞书可能拒绝渲染
    table_rows = []
    for r in rows[:max_rows]:
        row_obj = {}
        for j, i in enumerate(visible_idx):
            if i < len(r):
                raw_val = r[i]
                if raw_val is None:
                    row_obj[col_names[j]] = "-"
                elif col_types[j] == "number":
                    if isinstance(raw_val, (int, float)):
                        row_obj[col_names[j]] = raw_val
                    else:
                        try:
                            row_obj[col_names[j]] = float(str(raw_val))
                        except (ValueError, TypeError):
                            row_obj[col_names[j]] = _fmt_val(columns[i], raw_val)
                else:
                    row_obj[col_names[j]] = _fmt_val(columns[i], raw_val)
            else:
                row_obj[col_names[j]] = "-"
        table_rows.append(row_obj)

    return {
        "tag": "table",
        "columns": col_defs,
        "rows": table_rows,
        "row_height": "low",
    }


# ---- 发消息/卡片 ----

async def _send_text_reply(chat_id: str, text: str) -> None:
    """发送纯文本回复。"""
    token = await _get_tenant_access_token()
    url = "https://open.feishu.cn/open-apis/im/v1/messages"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    body = {
        "receive_id": chat_id,
        "msg_type": "text",
        "content": json.dumps({"text": text}),
    }

    client = await _get_card_client()
    resp = await client.post(url, params={"receive_id_type": "chat_id"}, headers=headers, json=body)
    if resp.status_code != 200:
        logger.error(f"飞书回复失败: {resp.status_code} {resp.text[:500]}")


async def _send_stream_card(chat_id: str, status_text: str) -> str:
    """发送初始文本消息，返回 message_id 供后续流式更新。"""
    return await _send_card_msg(chat_id, status_text)


async def _update_stream_card(chat_id: str, message_id: str, content: str, version: int = 0) -> None:
    """更新流式文本消息（不带引用）。"""
    await _update_card_msg(message_id, content, version=version)


async def _update_stream_card_final(
    chat_id: str, message_id: str, answer: str, citations: list[dict], session_id: str, version: int = 0
) -> None:
    """更新为最终文本消息（含参考来源）。"""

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
    await _update_card_msg(message_id, content, version=version)


async def _send_card_msg(chat_id: str, text: str) -> str:
    """发送卡片消息，返回 message_id 供后续流式更新。"""
    token = await _get_tenant_access_token()
    url = "https://open.feishu.cn/open-apis/im/v1/messages"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    body = {
        "receive_id": chat_id,
        "msg_type": "interactive",
        "content": json.dumps({"elements": [{"tag": "markdown", "content": text}]}),
    }

    client = await _get_card_client()
    resp = await client.post(url, params={"receive_id_type": "chat_id"}, headers=headers, json=body)
    if resp.status_code != 200:
        logger.error(f"飞书消息发送失败: {resp.status_code} {resp.text[:500]}")
        return ""

    data = resp.json()
    msg_id = data.get("data", {}).get("message_id", "")
    return msg_id


async def _update_card_msg(
    message_id: str, text: str = "", version: int = 0, elements: list[dict] | None = None
) -> bool:
    """更新卡片消息。传 elements 时使用自定义元素列表，否则用默认 markdown。

    Returns:
        True 表示更新成功，False 表示失败。
    """
    global _card_version
    if version > 0:
        latest = _card_version.get(message_id, 0)
        if version < latest:
            return True  # 被更新的版本覆盖，不算失败
        _card_version[message_id] = version

    if elements is None:
        elements = [{"tag": "markdown", "content": text}]

    token = await _get_tenant_access_token()
    url = f"https://open.feishu.cn/open-apis/im/v1/messages/{message_id}"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    body = {"content": json.dumps({"elements": elements})}

    client = await _get_card_client()
    resp = await client.patch(url, headers=headers, json=body)
    if resp.status_code != 200:
        logger.error(f"飞书消息更新失败: {resp.status_code} {resp.text[:500]}")
        return False
    return True


# ---- 思考动画 ----

async def _animate_dots(chat_id: str, message_id: str, base_text: str) -> None:
    """更新卡片文字的动态省略号动画，让用户感知思考在进行中。"""
    try:
        frames = [1, 2, 3, 4, 5]  # 点的数量
        i = 0
        while True:
            dots = "." * frames[i % len(frames)]
            # 发射后不管，不等待 HTTP 响应，保证动画节奏稳定 0.5s
            asyncio.create_task(_update_card_msg(message_id, f"{base_text}{dots}"))
            i += 1
            await asyncio.sleep(0.5)
    except asyncio.CancelledError:
        # 动画被取消，正常退出
        pass


# 不再使用硬编码欢迎文本，改为动态生成
_WELCOME_FALLBACK = (
    "你好，我是小智，你的电商运营知识助手。\n\n"
    "我可以帮你查询运营管理相关的各类问题，"
    "包括 SOP 流程、活动策划、数据分析、KPI 考核、内容规范等。\n\n"
    "请直接输入你的问题，我会基于知识库为你提供准确解答。"
)

# 动态欢迎消息缓存
_welcome_cache: dict[str, tuple[float, str]] = {}  # key -> (expire_time, text)


async def _send_welcome_card(chat_id: str) -> None:
    """发送欢迎/能力介绍卡片。

    优先使用动态生成的能力介绍（基于知识库真实文档标题），
    LLM 失败时回退到静态文本。
    """
    message_id = await _send_stream_card(chat_id, "小智正在思考")
    if not message_id:
        await _send_text_reply(chat_id, _WELCOME_FALLBACK)
        return

    anim_task = asyncio.create_task(_animate_dots(chat_id, message_id, "小智正在思考"))
    try:
        welcome_text = await _generate_dynamic_welcome()
    except Exception as e:
        logger.warning(f"动态欢迎生成失败: {e}，使用静态回退")
        welcome_text = _WELCOME_FALLBACK
    finally:
        anim_task.cancel()
        try:
            await anim_task
        except asyncio.CancelledError:
            pass

    await _update_stream_card_final(chat_id, message_id, welcome_text, [], "")


async def _generate_dynamic_welcome() -> str:
    """基于知识库真实文档标题，通过 LLM 动态生成能力介绍。

    结果缓存 1 小时，避免重复 LLM 调用。
    """
    global _welcome_cache

    cache_key = "welcome"
    now = time.time()

    if cache_key in _welcome_cache:
        expire, cached_text = _welcome_cache[cache_key]
        if now < expire:
            return cached_text

    # 从标题映射文件中提取唯一的规范化标题
    import json as _json
    import os as _os

    map_path = _os.path.join(
        _os.path.dirname(__file__), "..", "..", "config", "doc_title_map.json"
    )
    map_path = _os.path.normpath(map_path)
    try:
        with open(map_path, "r", encoding="utf-8") as f:
            title_map = _json.load(f)
    except Exception as e:
        logger.warning(f"标题映射文件加载失败: {e}")
        return _WELCOME_FALLBACK

    # 取非歧义键的规范化标题作为唯一集合
    seen_titles: set[str] = set()
    unique_titles: list[str] = []
    for raw_title in title_map:
        resolved = title_map[raw_title]
        if resolved and resolved not in seen_titles and len(resolved) >= 4:
            seen_titles.add(resolved)
            unique_titles.append(resolved)

    if not unique_titles:
        return _WELCOME_FALLBACK

    # 提取所有运营主题
    ops_keywords = ["运营", "活动", "内容", "社交媒体", "用户增长", "数据分析",
                    "竞品", "SEO", "EDM", "广告", "供应商", "库存", "供应链",
                    "定价", "促销", "KOL", "品牌", "危机", "KPI", "预算", "周报",
                    "月报", "培训", "SOP", "产品上架", "私域"]

    ops_titles = [t for t in unique_titles
                  if any(kw in t for kw in ops_keywords)]
    if not ops_titles:
        return _WELCOME_FALLBACK

    topic_lines = "、".join(ops_titles[:20])

    from app.api.deps import get_deepseek_client
    from app.llm.base import ChatMessage

    deepseek = get_deepseek_client()
    prompt = f"""你是一个智能助手"小智"的自我介绍生成器。请基于下方知识库覆盖的主题，生成一段友好、简洁的自我介绍。

## 知识库覆盖主题
{topic_lines}

## 要求
1. 以"你好，我是小智"开头，说明自己是电商运营知识助手
2. 概括能帮运营人员解决什么，简要列举 3-5 个典型使用场景
3. 结尾邀请用户直接提问
4. 总字数 250-350 字，禁止使用 Emoji
5. 场景列表每行以"**-** "开头，便于阅读"""

    messages = [ChatMessage(role="user", content=prompt)]

    try:
        resp = await deepseek.chat(messages, temperature=0.3, max_tokens=512)
        welcome_text = resp.content.strip()
        # 缓存 1 小时
        _welcome_cache[cache_key] = (now + 3600, welcome_text)
        logger.info(f"动态欢迎消息已生成并缓存（{len(welcome_text)} 字）")
        return welcome_text
    except Exception as e:
        logger.warning(f"动态欢迎 LLM 生成失败: {e}")
        return _WELCOME_FALLBACK


# ---- Token 管理 ----

async def _get_tenant_access_token() -> str:
    """获取飞书 tenant_access_token（带缓存）。"""
    global _token_cache, _token_expire_at

    now = time.time()
    if _token_cache.get("token") and now < _token_expire_at:
        return _token_cache["token"]

    if not settings.feishu_app_id or not settings.feishu_app_secret:
        logger.warning("飞书应用凭证未配置，使用占位 token")
        return ""

    url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
    body = {"app_id": settings.feishu_app_id, "app_secret": settings.feishu_app_secret}

    client = await _get_card_client()
    resp = await client.post(url, json=body)
    data = resp.json()
    token = data.get("tenant_access_token", "")
    expire = data.get("expire", 7200)
    _token_cache["token"] = token
    _token_expire_at = now + expire - 60  # 提前 1 分钟刷新
    return token
