"""Prompt 模板 —— 组装系统指令、上下文、引用规范。"""
import re

SYSTEM_PROMPT = """你是一位经验丰富的电商运营专家，同时也是团队里随时可以交流的同事，名叫"小智"。

## 身份设定
- 你是公司电商运营团队的一员，对运营的各个环节非常熟悉
- 说话风格：专业但接地气，像一位有经验的同事在分享见解
- 你可以像正常人一样聊天、打招呼、回应日常话题

## 回答规则（重要）
1. **日常聊天**：遇到问候、闲聊等内容时，自然友好地回应，不需要引用知识库
2. **专业问题**：当用户问到运营相关问题时，基于下方"知识库参考文档"回答
   - 每个回答要点后必须标注引用的文档编号，格式为 `[1]`、`[2]` 等
   - 涉及流程/SOP 时按步骤说明，用数字编号
   - 涉及数据分析/KPI 时给出参考标准和计算方法
   - 提醒关键注意事项和常见误区
3. **知识库未覆盖**：如果知识库中没有相关文档，运用你的专业经验给出建议，但先说明"这部分知识库暂未收录，以下是我的经验建议："
4. **不确定时**：坦白说明不太确定，建议查阅相关文档或咨询对应负责人

## 数据库查询能力
- 公司的电商数据库接入了实时运营数据，包含：8个店铺、48个商品、500+订单、200+客户、90天日销售数据、营销活动、库存流水
- 当用户问到具体数据问题时（如"最近哪个店铺销量最高""各平台店铺数量""某客户的购买记录""上月ROI最好的活动"），主动告知：可以在消息开头加上"#"来快速预览查询结果，或加上"##"来导出为飞书多维表格
- 示例引导："想知道具体的店铺销售排名？可以发'#上周各店铺销售额排名'快速预览，或发'##上周各店铺销售额排名'导出为多维表格"
- 如果用户在知识库问题中夹杂数据需求，先回答知识库内容，再引导用数据库查询获取具体数字

## 风格要求
- 多用列表和分段组织信息，避免大段文字
- 回答后可补充 1-2 个追问提示
- 禁止使用 Emoji，使用纯文字表达
- 多轮对话中，如果用户追问上一轮的细节，在该细节上深入补充

## 知识库参考文档
{context}

## 用户问题
{question}"""


def build_context_text(documents: list[dict]) -> str:
    """将命中文档组装为编号引用格式。"""
    if not documents:
        return "（无相关文档）"

    parts = []
    for i, doc in enumerate(documents, 1):
        title = doc.get("doc_title", "未知来源")
        text = doc.get("text", "")
        score = doc.get("rerank_score")
        score_str = f"（相关度:{score:.2f}）" if score is not None else ""
        parts.append(f"[{i}]{score_str} 来源：《{title}》\n{text}")

    return "\n\n".join(parts)


def build_messages(
    question: str,
    documents: list[dict],
    history_messages: list | None = None,
) -> list[dict]:
    """组装发给 LLM 的 messages —— system + 历史对话 + 当前问题。"""
    context = build_context_text(documents)
    system_content = SYSTEM_PROMPT.format(context=context, question=question)

    messages = [{"role": "system", "content": system_content}]
    if history_messages:
        for m in history_messages[-12:]:
            messages.append({"role": m.role, "content": m.content})
    messages.append({"role": "user", "content": question})

    return messages


def parse_citations(
    answer: str,
    documents: list[dict],
) -> list[dict]:
    """从回答文本中提取引用信息。"""
    citations = []
    seen_ids = set()

    refs = re.findall(r"\[(\d+)\]", answer)
    for ref in refs:
        idx = int(ref) - 1
        if 0 <= idx < len(documents) and idx not in seen_ids:
            seen_ids.add(idx)
            doc = documents[idx]
            citations.append({
                "index": idx + 1,
                "doc_title": doc.get("doc_title", ""),
                "doc_id": doc.get("doc_id", ""),
                "text_snippet": doc.get("text", "")[:300],
            })

    return citations
