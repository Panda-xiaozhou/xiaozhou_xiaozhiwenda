"""SQL 校验与安全防护 —— sqlglot 语法检查 + 白名单 + 关键词过滤。"""
import re

import sqlglot
from loguru import logger

# 禁止的 SQL 关键词（大写）
FORBIDDEN_KEYWORDS = [
    "DROP", "ALTER", "DELETE", "INSERT", "UPDATE", "TRUNCATE",
    "CREATE", "GRANT", "REVOKE", "EXEC", "EXECUTE", "CALL",
    "COPY", "LOAD", "IMPORT",
]

# 允许的最大 SQL 长度
MAX_SQL_LENGTH = 2000

# 允许的最大返回行数（会在 SQL 执行后限制）
MAX_RETURN_ROWS = 200


def extract_sql(text: str) -> str:
    """从 LLM 回复中提取纯 SQL。去除可能的 markdown 代码块和前后空白。"""
    text = text.strip()

    # 去除 markdown 代码块
    if text.startswith("```"):
        # 匹配 ```sql ... ``` 或 ``` ... ```
        m = re.search(r"```(?:\w+)?\s*\n?(.*?)```", text, re.DOTALL)
        if m:
            return m.group(1).strip()
        # 如果只有开头的 ``` 没有结尾 ```
        text = re.sub(r"^```(?:\w+)?\s*\n?", "", text)
        text = re.sub(r"\n?```$", "", text)

    # 去除可能的前缀说明文字（以 SELECT 开头为界）
    select_idx = text.upper().find("SELECT")
    if select_idx > 0:
        text = text[select_idx:]

    return text.strip()


def validate_sql(sql: str) -> tuple[bool, str]:
    """校验 SQL 语法和安全。

    Returns:
        (is_valid, message) — is_valid=True 时 message 为格式化后的 SQL
    """
    if not sql:
        return False, "SQL 为空，无法执行"

    if len(sql) > MAX_SQL_LENGTH:
        return False, f"SQL 超过最大长度限制 ({MAX_SQL_LENGTH} 字符)"

    # 关键词检查
    sql_upper = sql.upper()
    for kw in FORBIDDEN_KEYWORDS:
        if re.search(rf"\b{kw}\b", sql_upper):
            return False, f"禁止的操作: {kw}，只允许 SELECT 查询"

    # sqlglot 语法解析
    try:
        parsed = sqlglot.parse_one(sql)
    except Exception as e:
        return False, f"SQL 语法错误: {str(e)}"

    if parsed is None:
        return False, "SQL 无法解析，请检查语法"

    # AST 类型检查
    try:
        if parsed.key.upper() != "SELECT":
            return False, f"只允许 SELECT 查询，当前为: {parsed.key}"
    except Exception:
        pass

    # 格式化输出
    try:
        formatted = sqlglot.transpile(sql, read="postgres", pretty=True)[0]
    except Exception:
        formatted = sql

    return True, formatted.strip()


def ensure_limit(sql: str, limit: int = MAX_RETURN_ROWS) -> str:
    """如果 SQL 没有 LIMIT 子句，自动添加。"""
    sql_stripped = sql.strip().rstrip(";")
    if "LIMIT" not in sql_stripped.upper().split()[-3:]:
        return f"{sql_stripped} LIMIT {limit}"
    return sql_stripped
