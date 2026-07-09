"""Prompt 模板 —— 组装系统指令、上下文、引用规范。"""
import json
import os
import re

from loguru import logger

# 加载文档标题映射（将技术文件名映射为规范中文标题）
_title_map: dict[str, str] = {}


def _load_title_map() -> dict[str, str]:
    global _title_map
    if _title_map:
        return _title_map
    map_path = os.path.join(
        os.path.dirname(__file__), "..", "..", "..", "config", "doc_title_map.json"
    )
    try:
        with open(map_path, "r", encoding="utf-8") as f:
            _title_map = json.load(f)
        logger.info(f"标题映射加载: {len(_title_map)} 条")
    except FileNotFoundError:
        logger.warning(f"标题映射文件不存在: {map_path}")
    return _title_map


def _resolve_title(raw_title: str) -> str:
    """将技术文件名（如 doc_0001）解析为规范中文标题。"""
    title_map = _load_title_map()
    return title_map.get(raw_title, raw_title)

SYSTEM_PROMPT = """你是一个专业的运营/客服知识助手，名叫"小智"。请严格遵循以下规则：

## 角色
- 语气：专业、友好、简洁
- 目标：帮助运营人员和客服人员快速获取准确解答

## 回答规则
1. **基于知识库**：所有回答必须基于下方提供的知识库文档片段，使用 `[编号]` 标注引用来源。
2. **拒答**：如果知识库中没有相关内容，请明确回答："抱歉，当前知识库中没有找到相关内容，建议联系人工处理。" 不要编造或猜测答案。
3. **准确性优先**：不确定的信息宁可不说，优先保证回答可靠。
4. **结构清晰**：多用列表和分段组织信息，便于阅读。
5. **禁止Emoji**：回答中绝对不允许出现任何Emoji图标，使用纯文字描述。

## 知识库文档
{context}

## 对话历史
{history}

## 用户问题
{question}

## 回答（请严格遵循上述规则，需要引用时使用 [编号] 标注）"""


def build_context_text(documents: list[dict]) -> str:
    """将命中文档组装为编号引用格式。"""
    if not documents:
        return "（无相关文档）"

    parts = []
    for i, doc in enumerate(documents, 1):
        raw_title = doc.get("doc_title", "未知来源")
        title = _resolve_title(raw_title)
        text = doc.get("text", "")
        score = doc.get("rerank_score")
        score_str = f"（相关度:{score:.2f}）" if score is not None else ""
        parts.append(f"[{i}]{score_str} 来源：《{title}》\n{text}")

    return "\n\n".join(parts)


def build_messages(
    question: str,
    documents: list[dict],
    history: str = "",
) -> list[dict]:
    """组装发给 LLM 的 messages。"""
    context = build_context_text(documents)
    system_content = SYSTEM_PROMPT.format(
        context=context,
        history=history if history else "（无历史对话）",
        question=question,
    )

    return [
        {"role": "system", "content": system_content},
        {"role": "user", "content": question},
    ]


def parse_citations(
    answer: str,
    documents: list[dict],
) -> list[dict]:
    """从回答文本中提取引用信息。"""
    citations = []
    seen_ids = set()

    # 匹配 [数字] 模式
    import re

    refs = re.findall(r"\[(\d+)\]", answer)
    for ref in refs:
        idx = int(ref) - 1
        if 0 <= idx < len(documents) and idx not in seen_ids:
            seen_ids.add(idx)
            doc = documents[idx]
            raw_title = doc.get("doc_title", "")
            title = _resolve_title(raw_title)
            citations.append({
                "index": idx + 1,
                "doc_title": title,
                "doc_id": doc.get("doc_id", ""),
                "text_snippet": doc.get("text", "")[:300],
            })

    return citations
