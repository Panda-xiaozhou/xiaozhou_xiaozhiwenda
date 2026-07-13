"""意图分类器 —— 单次 LLM 调用判断用户意图。"""
from loguru import logger

from app.llm.base import BaseLLMClient, ChatMessage

INTENT_CLASSIFY_PROMPT = """判断用户问题的意图类型，只输出一个词（不要解释、不要标点）：

- knowledge_qa：运营知识问答（SOP流程、活动策划、KPI标准、平台规则、如何做/怎么办类问题）
- data_query：数据查询（查店铺/商品/订单/客户/库存/销售/低库存/库存不足/缺货/库存预警等数据库信息，结果以表格展示，先查看聊天历史是否能够回答用户的问题，或者除非意图特别明确和用户要求必须查数据库，尽量不要去查数据库）
- report_export：报表导出（日报、周报、月报、销售报表）
- menu：菜单请求（用户明确发送"菜单"二字或要求查看报表菜单，才归此类）
- chat：闲聊（你好、谢谢、你是谁、你能做什么、你有什么功能）

用户问题：{question}"""

# 简单问候关键词缓存，避免 LLM 调用
_CHAT_KEYWORDS = {
    "你好", "hi", "hello", "嗨", "在吗", "在不在", "谢谢", "感谢", "再见", "拜拜",
    "你是谁", "你叫什么", "你是什么", "小智", "小智你好",
}

# 菜单关键词缓存
_MENU_KEYWORDS = {"菜单", "报表菜单", "有哪些报表", "订单报表", "报表", "日报", "周报", "月报"}

# 库存查询关键词 —— 直接走 data_query / NL2SQL
_STOCK_QUERY_KEYWORDS = {
    "低库存", "库存不足", "缺货", "库存预警", "库存报警", "哪些商品库存",
    "哪些商品缺货", "查库存", "库存查询", "还有多少库存", "还剩多少",
}

# 数据查询启发式关键词（匹配直接走 data_query，不调 LLM）
_DATA_QUERY_PATTERNS = [
    "##",
]


def _match_data_query(text: str) -> bool:
    """检查文本是否命中数据查询启发式关键词。"""
    for kw in _DATA_QUERY_PATTERNS:
        if kw in text:
            return True
    return False


async def classify_intent(
    question: str,
    llm_client: BaseLLMClient,
) -> str:
    """对用户问题进行意图分类。

    Returns:
        意图标签: knowledge_qa | data_query | report_export | menu | chat
    """
    text = question.strip()

    # 快速路径：关键词匹配，避免不必要的 LLM 调用
    text_lower = text.lower().rstrip("!！~。.")
    if text_lower in _CHAT_KEYWORDS:
        return "chat"
    if text_lower in _MENU_KEYWORDS:
        return "menu"

    # 前缀快速路由：保留原有 # 和 ## 的快速通道
    if text.startswith("##"):
        return "report_export"
    if text.startswith("#"):
        return "data_query"

    # 库存查询快速通道
    for kw in _STOCK_QUERY_KEYWORDS:
        if kw in text:
            return "data_query"

    # 关键词启发式
    report_keywords = {"订单报表", "销售报表"}
    if text in report_keywords:
        return "report_export"

    # 数据查询启发式（自然语言查询数据库信息）
    if _match_data_query(text):
        return "data_query"

    # LLM 分类
    try:
        messages = [ChatMessage(role="user", content=INTENT_CLASSIFY_PROMPT.format(question=text))]
        resp = await llm_client.chat(messages, temperature=0.0, max_tokens=64)
        intent = resp.content.strip().lower()

        # 清洗可能的前后缀
        valid_intents = {"knowledge_qa", "data_query", "report_export", "menu", "chat"}
        if intent in valid_intents:
            return intent

        # 尝试模糊匹配 —— LLM 可能返回类似 "data_query。" 的文本
        for vi in valid_intents:
            if vi in intent:
                return vi

        logger.warning(f"LLM 返回未知意图: {intent!r}，回退到 knowledge_qa")
        return "knowledge_qa"

    except Exception as e:
        logger.error(f"意图分类 LLM 调用失败: {e}，回退到 knowledge_qa")
        return "knowledge_qa"
