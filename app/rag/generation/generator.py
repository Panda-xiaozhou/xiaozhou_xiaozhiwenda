"""生成回答 —— 组装上下文 → DeepSeek 生成 → 解析引用。"""
from collections.abc import AsyncGenerator

from loguru import logger

from app.llm.base import BaseLLMClient, ChatMessage
from app.rag.generation.prompt import build_context_text, parse_citations

SYSTEM_PROMPT = """你是一个专业的运营/客服知识助手，名叫"小智"。请严格遵循以下规则：

## 角色
- 语气：专业、友好、简洁
- 目标：帮助运营人员和客服人员快速获取准确解答

## 回答规则
1. **基于知识库**：所有回答必须基于下方提供的知识库文档片段，使用 `[编号]` 标注引用来源。
2. **拒答**：如果知识库中没有相关内容，请明确回答："抱歉，当前知识库中没有找到相关内容，建议联系人工处理。" 不要编造或猜测答案。
3. **准确性优先**：不确定的信息宁可不说，优先保证回答可靠。
4. **结构清晰**：多用列表和分段组织信息，便于阅读。
5. **禁止Emoji**：回答中绝对不允许出现任何Emoji图标（如状态图标、手势图标、符号图标等），使用纯文字描述。

## 知识库文档
{context}

## 对话历史
{history}

## 用户问题
{question}

## 回答（请严格遵循上述规则，需要引用时使用 [编号] 标注）"""


async def generate_answer(
    question: str,
    documents: list[dict],
    llm_client: BaseLLMClient,
    history: str = "",
) -> dict:
    """基于文档片段生成带引用的回答。"""
    context = build_context_text(documents)

    system_content = SYSTEM_PROMPT.format(
        context=context,
        history=history if history else "（无历史对话）",
        question=question,
    )

    messages = [
        ChatMessage(role="system", content=system_content),
        ChatMessage(role="user", content=question),
    ]

    resp = await llm_client.chat(messages, temperature=0.0, max_tokens=4096)
    answer = resp.content

    # 解析引用
    citations = parse_citations(answer, documents)

    logger.info(f"生成回答: question={question[:50]}... answer={len(answer)} chars, citations={len(citations)}")

    return {
        "answer": answer,
        "citations": citations,
        "model": resp.model,
        "usage": resp.usage,
    }


async def generate_answer_stream(
    question: str,
    documents: list[dict],
    llm_client: BaseLLMClient,
    history: str = "",
) -> AsyncGenerator[dict, None]:
    """流式生成回答 —— 逐 token yield，最后一条包含完整回答和引用。"""
    context = build_context_text(documents)

    system_content = SYSTEM_PROMPT.format(
        context=context,
        history=history if history else "（无历史对话）",
        question=question,
    )

    messages = [
        ChatMessage(role="system", content=system_content),
        ChatMessage(role="user", content=question),
    ]

    full_answer = ""
    async for chunk in llm_client.chat_stream(messages, temperature=0.0, max_tokens=4096):
        full_answer += chunk
        # 中途 yield 增量文本，done=False 表示仍在生成
        yield {"answer": full_answer, "chunk": chunk, "citations": [], "done": False}

    # 生成完成后解析引用
    citations = parse_citations(full_answer, documents)
    logger.info(f"流式生成完成: question={question[:50]}... answer={len(full_answer)} chars, citations={len(citations)}")

    yield {"answer": full_answer, "chunk": "", "citations": citations, "done": True}


SUGGESTION_PROMPT = """你是一个智能问答助手。用户提出了一个问题，但知识库中没有直接匹配的答案。

以下是知识库中与用户问题相对接近的文档（按相关度排序）：
{doc_list}

用户的问题是："{question}"

请基于以上文档，生成 3 个用户"可能真正想问"的问题。要求：
1. 这些问题必须是上述文档标题所覆盖的主题（知识库能回答的）
2. 尽量贴近用户原始问题的意图和主题方向
3. 每个问题简洁明了，不超过 30 字
4. 只输出 3 个问题，每行一个，格式为 "1. xxx" "2. xxx" "3. xxx"，不要输出其他内容"""


async def generate_suggested_questions(
    question: str,
    documents: list[dict],
    llm_client: BaseLLMClient,
) -> list[str]:
    """基于宽泛检索结果，生成 3 个相似追问建议。"""
    if not documents:
        return []

    # 去重取前 15 个文档标题
    seen_titles: set[str] = set()
    unique_docs: list[dict] = []
    for doc in documents:
        title = doc.get("doc_title", "未知")
        if title not in seen_titles:
            seen_titles.add(title)
            unique_docs.append(doc)
        if len(unique_docs) >= 15:
            break

    from app.rag.generation.prompt import _resolve_title

    doc_lines: list[str] = []
    for d in unique_docs:
        raw_title = d.get("doc_title", "未知来源")
        title = _resolve_title(raw_title)
        doc_lines.append(f"- 《{title}》")

    prompt = SUGGESTION_PROMPT.format(
        doc_list="\n".join(doc_lines),
        question=question,
    )

    messages = [ChatMessage(role="user", content=prompt)]

    try:
        resp = await llm_client.chat(messages, temperature=0.4, max_tokens=256)
        raw = resp.content.strip()

        # 解析 3 个问题
        suggestions: list[str] = []
        for line in raw.split("\n"):
            line = line.strip()
            # 匹配 "1. xxx" / "1、xxx" / "1) xxx"
            if line and (line[0].isdigit() and len(line) > 2):
                # 去掉前面的序号和分隔符
                cleaned = line.lstrip("0123456789.、) ） ")
                if cleaned and len(cleaned) >= 3:
                    suggestions.append(cleaned)
            if len(suggestions) >= 3:
                break

        return suggestions[:3] if suggestions else []
    except Exception as e:
        logger.warning(f"生成追问建议失败: {e}")
        return []


WELCOME_PROMPT = """你是一个智能助手的自我介绍生成器。请用友好、简洁的语气介绍"小智"的能力。

小智的知识库覆盖以下主题：

**客服知识**：退款、退货、订单、会员、优惠券、支付、发票、投诉、物流、售后、账号、隐私、FAQ、保修、积分、礼品卡、企业采购等
**运营知识**：SOP、活动策划、内容规范、社交媒体、用户增长、数据分析、竞品调研、SEO、EDM、广告投放、供应商、库存、供应链、定价、促销、用户分层、私域社群、KOL、品牌、危机公关、KPI 等

请生成一段友好的自我介绍，要求：
1. 打招呼，介绍自己是"小智"，是运营/客服知识助手
2. 简要说明能帮什么，列举 3-5 个典型使用场景，每个场景单独一行，用换行分隔
3. 结尾邀请用户直接提问
4. 总字数不超过 400 字，禁止使用 Emoji
5. 段落之间用空行分隔，保持清晰易读的排版
6. 场景列表每行以 "- " 开头，便于阅读"""

async def generate_welcome_message(llm_client: BaseLLMClient) -> str:
    """生成欢迎/帮助引导消息。"""
    messages = [ChatMessage(role="user", content=WELCOME_PROMPT)]
    try:
        resp = await llm_client.chat(messages, temperature=0.4, max_tokens=512)
        return resp.content.strip()
    except Exception as e:
        logger.warning(f"生成欢迎消息失败: {e}")
        return (
            "你好，我是小智，你的运营与客服知识助手。\n\n"
            "我可以帮你查询以下内容：\n\n"
            "- 退款退货政策与操作流程\n"
            "- 订单查询与物流追踪\n"
            "- 会员权益与优惠券使用规则\n"
            "- 运营 SOP 与活动策划指南\n"
            "- 数据分析与 KPI 考核标准\n\n"
            "请直接输入你的问题，我会基于知识库为你提供准确解答。"
        )
