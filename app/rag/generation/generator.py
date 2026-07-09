"""生成回答 —— 组装上下文 → DeepSeek 生成 → 解析引用。"""
from collections.abc import AsyncGenerator

from loguru import logger

from app.llm.base import BaseLLMClient, ChatMessage
from app.rag.generation.prompt import build_context_text, parse_citations, SYSTEM_PROMPT


async def generate_answer(
    question: str,
    documents: list[dict],
    llm_client: BaseLLMClient,
    history_messages: list[ChatMessage] | None = None,
) -> dict:
    """基于文档片段生成带引用的回答。

    history_messages: 最近 N 轮对话历史（list[ChatMessage]），
    直接拼入 messages 数组让 LLM 原生理解对话上下文。
    """
    context = build_context_text(documents)
    system_content = SYSTEM_PROMPT.format(context=context, question=question)

    messages = [ChatMessage(role="system", content=system_content)]
    if history_messages:
        messages.extend(history_messages[-12:])  # 最近 6 轮（12 条消息）
    messages.append(ChatMessage(role="user", content=question))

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
    history_messages: list[ChatMessage] | None = None,
) -> AsyncGenerator[dict, None]:
    """流式生成回答 —— 逐 token yield，最后一条包含完整回答和引用。

    history_messages: 最近 N 轮对话历史（list[ChatMessage]），
    直接拼入 messages 数组让 LLM 原生理解对话上下文。
    """
    context = build_context_text(documents)
    system_content = SYSTEM_PROMPT.format(context=context, question=question)

    messages = [ChatMessage(role="system", content=system_content)]
    if history_messages:
        messages.extend(history_messages[-12:])  # 最近 6 轮（12 条消息）
    messages.append(ChatMessage(role="user", content=question))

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

    doc_lines: list[str] = []
    for d in unique_docs:
        title = d.get("doc_title", "未知来源")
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

小智是电商运营团队的专属知识助手，知识库覆盖以下主题：

SOP、活动策划、内容规范、社交媒体、用户增长、数据分析、竞品调研、SEO、EDM、广告投放、供应商、库存、供应链、产品上架、定价、促销、用户分层、私域社群、KOL、品牌、危机公关、KPI、预算、周报月报、入职培训等

请生成一段友好的自我介绍，要求：
1. 打招呼，介绍自己是"小智"，是电商运营知识助手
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
            "你好，我是小智，你的电商运营知识助手。\n\n"
            "我可以帮你查询以下内容：\n\n"
            "- 每日运营工作流程 SOP\n"
            "- 活动策划与执行全流程\n"
            "- 数据分析指标与报告模板\n"
            "- 社交媒体与私域社群运营指南\n"
            "- 定价策略、促销活动与 KPI 考核\n\n"
            "请直接输入你的问题，我会基于知识库为你提供准确解答。"
        )
