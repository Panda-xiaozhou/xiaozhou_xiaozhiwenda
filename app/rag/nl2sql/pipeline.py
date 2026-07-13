"""NLP-to-SQL 主流程 —— schema 检索 → SQL 生成 → 校验 → 修正 → 执行 → 摘要。"""
import asyncio
import re
from datetime import date

from loguru import logger
from sqlalchemy import text

from app.llm.base import BaseLLMClient, ChatMessage
from app.rag.generation.prompt import build_context_text
from app.rag.nl2sql.prompts import SQL_GEN_PROMPT, RESULT_SUMMARY_PROMPT, RESULT_VERIFY_PROMPT
from app.rag.nl2sql.validator import ensure_limit, extract_sql, validate_sql
from app.rag.retrieval.hybrid_retriever import hybrid_retrieve

# 最大修正轮数
MAX_RETRY_ROUNDS = 3

# 今天日期（用于日期相关的查询）
TODAY = date.today()
TODAY_STR = TODAY.isoformat()


def _build_schema_context(documents: list[dict]) -> str:
    """将检索到的 schema 文档组装为 LLM 上下文。"""
    if not documents:
        return "（无 schema 文档匹配，请根据 PostgtreSQL 标准语法生成 SQL）"

    parts = []
    for doc in documents:
        title = doc.get("doc_title", "")
        text = doc.get("text", "")
        parts.append(f"### {title}\n{text}")

    return "\n\n---\n\n".join(parts)


def _extract_schema_titles(documents: list[dict]) -> list[str]:
    """从 schema 文档中提取表名列表，用于 SQL 中的表名前缀过滤。"""
    titles = []
    for doc in documents:
        title = doc.get("doc_title", "")
        if title:
            titles.append(title)
    return titles


def _format_history_context(history: list) -> str:
    """将对话历史格式化为 NL2SQL 上下文文本。"""
    if not history:
        return ""
    lines = ["## 对话历史（供参考，了解用户之前问过什么、得到了什么结果）", ""]
    for msg in history[-6:]:  # 最近 6 条（3 轮对话）
        role = "用户" if msg.role == "user" else "小智"
        content = msg.content[:500] if msg.content else ""
        lines.append(f"{role}：{content}")
        lines.append("")
    return "\n".join(lines)


async def nl2sql_query(
    question: str,
    embed_client,
    llm_client: BaseLLMClient,
    db_session,
    history: list | None = None,
) -> dict:
    """NLP-to-SQL 完整流程。

    Args:
        history: 对话历史 list[ChatMessage]，用于多轮上下文理解。

    Returns:
        {success, answer, sql, columns, rows, row_count, error}
    """
    result = {"success": False, "answer": "", "sql": "", "columns": [], "rows": [], "row_count": 0, "error": ""}

    history_context = _format_history_context(history or [])

    # ── 1. 检索相关 schema ──
    try:
        candidates = await hybrid_retrieve(question, embed_client)
    except Exception as e:
        logger.error(f"NL2SQL schema 检索失败: {e}")
        candidates = []

    # 只保留 schema 文档，按 RRF 融合分数过滤
    schema_docs = [c for c in candidates if c.get("doc_title") and c.get("score", 0) >= 0.3]
    if not schema_docs:
        schema_docs = candidates[:5] if candidates else []

    schema_text = _build_schema_context(schema_docs)
    logger.info(f"NL2SQL schema 检索: {len(schema_docs)} 个相关表")

    # ── 2. 生成 SQL（带自修正循环）──
    sql = ""
    for attempt in range(MAX_RETRY_ROUNDS):
        if attempt == 0:
            prompt = SQL_GEN_PROMPT.format(schema=schema_text, question=question)
            if history_context:
                prompt = history_context + "\n---\n\n" + prompt
        else:
            # 修正轮：注入错误信息
            prompt = (
                f"上次生成的 SQL 有问题：\n{sql}\n\n"
                f"错误信息：{result['error']}\n\n"
                f"请修正 SQL，确保语法正确且符合表结构定义。"
                f"\n\n原始问题：{question}"
            )

        messages = [ChatMessage(role="user", content=prompt)]
        try:
            resp = await llm_client.chat(messages, temperature=0.0, max_tokens=1024)
            raw = resp.content.strip()
        except Exception as e:
            result["error"] = f"LLM 调用失败: {e}"
            logger.error(f"NL2SQL LLM 失败: {e}")
            continue

        sql = extract_sql(raw)
        logger.info(f"NL2SQL 第{attempt+1}轮生成: {sql[:200]}")

        # 校验 SQL
        is_valid, msg = validate_sql(sql)
        if is_valid:
            sql = msg  # 格式化后的 SQL
            result["error"] = ""
            break
        else:
            result["error"] = msg
            logger.warning(f"NL2SQL 校验失败(第{attempt+1}轮): {msg}")

    if result["error"]:
        result["success"] = False
        return result

    # ── 3. 执行 SQL ──
    sql = ensure_limit(sql)

    try:
        raw_conn = await db_session.connection()
        exec_result = await raw_conn.execute(text(sql))
        rows = exec_result.fetchall()
        columns = list(exec_result.keys())

        result["columns"] = columns
        result["rows"] = [tuple(r) for r in rows]
        result["row_count"] = len(rows)
        result["sql"] = sql
        logger.info(f"NL2SQL 执行成功: {len(rows)} 行, {len(columns)} 列")

    except Exception as e:
        # 执行失败 —— 如果还有重试次数，让 LLM 修正
        error_msg = str(e)
        logger.error(f"NL2SQL 执行失败: {error_msg}")

        if result.get("_retry_count", 0) < 1:
            result["_retry_count"] = result.get("_retry_count", 0) + 1
            result["error"] = f"SQL 执行错误: {error_msg}"
            # 重试一次
            correction_prompt = (
                f"以下 SQL 执行时报错：\n{sql}\n\n"
                f"数据库错误: {error_msg}\n\n"
                f"请根据错误信息修正 SQL。\n原始问题: {question}"
            )
            try:
                messages = [ChatMessage(role="user", content=correction_prompt)]
                resp = await llm_client.chat(messages, temperature=0.0, max_tokens=1024)
                corrected_sql = extract_sql(resp.content.strip())
                is_valid2, msg2 = validate_sql(corrected_sql)
                if is_valid2:
                    corrected_sql = ensure_limit(msg2)
                    raw_conn = await db_session.connection()
                    exec_result2 = await raw_conn.execute(text(corrected_sql))
                    rows = exec_result2.fetchall()
                    columns = list(exec_result2.keys())
                    result["columns"] = columns
                    result["rows"] = [tuple(r) for r in rows]
                    result["row_count"] = len(rows)
                    result["sql"] = corrected_sql
                    result["error"] = ""
                    logger.info(f"NL2SQL 修正后执行成功: {len(rows)} 行")
                else:
                    result["error"] = f"SQL 执行错误且修正失败: {error_msg}; 修正校验: {msg2}"
                    return result
            except Exception as e2:
                result["error"] = f"SQL 执行错误且修正失败: {error_msg}; 重试异常: {e2}"
                return result
        else:
            result["error"] = f"SQL 执行错误: {error_msg}"
            return result

    # ── 4. 结果验证 ──
    verify_prompt = RESULT_VERIFY_PROMPT.format(
        question=question,
        sql=sql,
        row_count=len(rows),
        preview=str(rows[:5]) if rows else "（空结果）",
    )
    try:
        messages = [ChatMessage(role="user", content=verify_prompt)]
        resp = await llm_client.chat(messages, temperature=0.0, max_tokens=256)
        verify_result = resp.content.strip()
        logger.info(f"NL2SQL 结果验证: {verify_result[:100]}")
    except Exception:
        verify_result = "验证跳过"

    # ── 5. 生成自然语言摘要 ──
    data_rows_str = "\n".join(str(r) for r in rows[:30]) if rows else "（无结果）"

    summary_prompt = RESULT_SUMMARY_PROMPT.format(
        question=question,
        sql=result["sql"],
        row_count=len(rows),
        data_rows=data_rows_str,
    )
    if history_context:
        summary_prompt = history_context + "\n---\n\n" + summary_prompt
    try:
        messages = [ChatMessage(role="user", content=summary_prompt)]
        resp = await llm_client.chat(messages, temperature=0.0, max_tokens=1024)
        result["answer"] = resp.content.strip()
    except Exception as e:
        result["answer"] = f"查询完成，共 {len(rows)} 条结果。"
        logger.error(f"NL2SQL 摘要生成失败: {e}")

    result["success"] = True
    return result
