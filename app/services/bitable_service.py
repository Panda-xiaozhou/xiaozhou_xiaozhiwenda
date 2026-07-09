"""飞书多维表格（Bitable）服务 —— 将数据库查询结果导出为多维表格。"""
import datetime as dt
import json
import re
from dataclasses import dataclass, field
from enum import IntEnum

import httpx
from loguru import logger


# ── 类型定义 ──────────────────────────────────────────────

class BitableFieldType(IntEnum):
    TEXT = 1             # 多行文本
    NUMBER = 2           # 数字
    SINGLE_SELECT = 3    # 单选（带颜色标签）
    DATE_TIME = 5        # 日期时间（13位毫秒时间戳）

# 飞书选项颜色常量
_OPTION_COLORS = {
    "green":  3,  "red":    6,  "blue":   1,
    "orange": 5,  "yellow": 4,  "purple": 7,
    "grey":   0,  "cyan":   2,
}


@dataclass
class BitableCreateResult:
    success: bool = False
    app_token: str = ""
    table_id: str = ""
    table_name: str = ""
    base_url: str = ""
    row_count: int = 0
    error: str = ""


# ── 字段名处理 ────────────────────────────────────────────

def _sanitize_field_name(raw: str) -> str:
    """将数据库列名转为合法的飞书字段名（只保留字母数字中文下划线）。"""
    safe = re.sub(r"[^a-zA-Z0-9一-鿿_]", "_", raw).strip("_")
    if not safe:
        safe = "column"
    return safe[:100]


# ── 状态列检测 ──────────────────────────────────────────

_STATUS_EXACT = {"status", "state", "level", "platform", "channel", "source"}
_STATUS_SUFFIX = ("_status", "_state")
_STATUS_EXCLUDE = {"change_type", "data_type", "log_type"}


def _is_status_column(col_name: str, sample_value) -> bool:
    """判断列是否适合用单选框（有限枚举值 + 有业务含义）。"""
    col_lower = col_name.lower().strip()

    # 排除非业务列
    if col_lower in _STATUS_EXCLUDE:
        return False

    # 精确匹配
    if col_lower in _STATUS_EXACT:
        return True

    # 后缀匹配
    if any(col_lower.endswith(s) for s in _STATUS_SUFFIX):
        return True

    return False


def _status_color_map(value: str) -> int:
    """根据状态值语义分配飞书选项颜色。"""
    v = str(value).lower().strip()

    # 正面 / 活跃
    if v in ("active", "on_sale", "done", "paid", "running", "shipped",
             "正常", "vip", "gold", "已发货", "已完成", "进行中"):
        return _OPTION_COLORS["green"]

    # 负面 / 关闭
    if v in ("closed", "off_sale", "cancelled", "refunded",
             "关闭", "退款", "已取消", "已退款"):
        return _OPTION_COLORS["red"]

    # 中性 / 待定
    if v in ("pending", "normal", "organic", "silver", "待处理", "普通"):
        return _OPTION_COLORS["blue"]

    # 警示 / 特殊
    if v in ("live", "seeding", "kol", "flash_sale", "直播", "秒杀"):
        return _OPTION_COLORS["orange"]

    # 购物平台 —— 每种平台不同颜色
    if v == "淘宝":
        return _OPTION_COLORS["orange"]
    if v == "京东":
        return _OPTION_COLORS["red"]
    if v == "抖音":
        return _OPTION_COLORS["cyan"]
    if v == "拼多多":
        return _OPTION_COLORS["purple"]

    # 其他渠道/来源
    if v in ("app", "miniprogram", "pc", "小程序", "ad", "search", "social"):
        return _OPTION_COLORS["blue"]

    # 其他
    return _OPTION_COLORS["grey"]


# ── 类型映射 ──────────────────────────────────────────────

def map_column_to_bitable_field(col_name: str, sample_value) -> BitableFieldType:
    """列名语义 + 值类型双重推断飞书字段类型。"""
    col_lower = col_name.lower()

    # 日期语义
    date_keywords = ("_date", "_at", "date", "time")
    if any(kw in col_lower for kw in date_keywords):
        return BitableFieldType.DATE_TIME

    # 数值语义（优先于状态检测，避免 count/sales 等被误判）
    number_keywords = (
        "amount", "price", "cost", "budget", "sales", "quantity",
        "stock", "count", "rate", "roi", "revenue",
    )
    if any(kw in col_lower for kw in number_keywords):
        return BitableFieldType.NUMBER

    # 值类型检测（数字和日期优先）
    if sample_value is not None:
        if isinstance(sample_value, (int, float)):
            return BitableFieldType.NUMBER
        if isinstance(sample_value, (dt.date, dt.datetime)):
            return BitableFieldType.DATE_TIME

    # 状态列 → 单选框样式
    if _is_status_column(col_name, sample_value):
        return BitableFieldType.SINGLE_SELECT

    return BitableFieldType.TEXT


# ── 值格式化 ──────────────────────────────────────────────

def _to_bitable_dt_value(val) -> int | None:
    """Python datetime/date → 13位毫秒时间戳。"""
    if val is None:
        return None
    if isinstance(val, dt.datetime):
        return int(val.timestamp() * 1000)
    if isinstance(val, dt.date):
        d = dt.datetime.combine(val, dt.time(0, 0, 0))
        # 转 UTC+8 毫秒时间戳
        return int((d.timestamp() + 8 * 3600) * 1000)
    return None


def _format_cell_value(val, bitable_field_type: int):
    """将 Python 值转为飞书多维表格兼容格式。"""
    if val is None:
        return ""

    if bitable_field_type == BitableFieldType.SINGLE_SELECT:
        return str(val)

    if bitable_field_type == BitableFieldType.DATE_TIME:
        ts = _to_bitable_dt_value(val)
        return ts if ts is not None else ""

    if bitable_field_type == BitableFieldType.NUMBER:
        if isinstance(val, (int, float)):
            return val
        try:
            return float(str(val))
        except (ValueError, TypeError):
            return str(val)

    # TEXT: 统一转字符串
    if isinstance(val, dt.datetime):
        return val.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(val, dt.date):
        return val.isoformat()
    if isinstance(val, float):
        return f"{val:.2f}"
    return str(val)


# ── 命名 ──────────────────────────────────────────────────

def _make_base_name(question: str, prefix: str = "小智数据查询") -> str:
    summary = question.strip()[:15]
    ts = dt.datetime.now().strftime("%Y%m%d_%H%M")
    name = f"{prefix}_{summary}_{ts}"
    return name[:100]


def _make_table_name(question: str) -> str:
    summary = question.strip()[:20]
    return f"查询结果_{summary}" if summary else "查询结果"


# ── 飞书 API 调用 ─────────────────────────────────────────

FEISHU_BASE = "https://open.feishu.cn/open-apis"


async def _create_base(name: str, token: str, client: httpx.AsyncClient) -> dict:
    url = f"{FEISHU_BASE}/bitable/v1/apps"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    body = {"name": name}
    logger.debug(f"创建 Bitable Base: name={name!r}")
    resp = await client.post(url, headers=headers, json=body)
    if resp.status_code != 200:
        logger.error(f"创建 Bitable Base 失败: {resp.status_code} {resp.text[:500]}")
    resp.raise_for_status()
    return resp.json()


async def _add_table(
    app_token: str, table_name: str, fields: list[dict],
    token: str, client: httpx.AsyncClient,
) -> dict:
    url = f"{FEISHU_BASE}/bitable/v1/apps/{app_token}/tables"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    body = {
        "table": {
            "name": table_name,
            "default_view_name": "默认视图",
            "fields": fields,
        }
    }
    resp = await client.post(url, headers=headers, json=body)
    if resp.status_code != 200:
        logger.error(f"创建 Bitable Table 失败: {resp.status_code} {resp.text[:500]}")
    resp.raise_for_status()
    return resp.json()


async def _batch_create_records(
    app_token: str, table_id: str, records: list[dict],
    token: str, client: httpx.AsyncClient,
) -> dict:
    url = f"{FEISHU_BASE}/bitable/v1/apps/{app_token}/tables/{table_id}/records/batch_create"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    resp = await client.post(url, headers=headers, json={"records": records})
    resp.raise_for_status()
    return resp.json()


# ── 主入口 ─────────────────────────────────────────────────

async def create_bitable_from_query(
    question: str,
    columns: list[str],
    rows: list[tuple],
    row_count: int,
    token: str,
    client: httpx.AsyncClient,
    *,
    max_rows: int = 5000,
    batch_size: int = 500,
    base_name_prefix: str = "小智数据查询",
) -> BitableCreateResult:
    """完整流水线：创建 Base → 创建 Table → 分批写入 → 返回 URL。"""
    # 截断行数
    write_rows = rows[:max_rows]
    actual_row_count = min(row_count, max_rows)

    # 1. 过滤隐藏列
    _hidden = {"created_at", "updated_at"}
    visible_idx = [i for i, c in enumerate(columns) if c.lower() not in _hidden]
    if not visible_idx:
        visible_idx = list(range(len(columns)))

    # 2. 构建字段定义
    sample_row = write_rows[0] if write_rows else []
    fields = []
    field_names: list[str] = []
    seen_names: dict[str, int] = {}

    for idx in visible_idx:
        col = columns[idx]
        sample_val = sample_row[idx] if idx < len(sample_row) else None
        field_type = map_column_to_bitable_field(col, sample_val)

        fname = _sanitize_field_name(col)
        if fname not in seen_names:
            seen_names[fname] = 0
        else:
            seen_names[fname] += 1
            fname = f"{fname}_{seen_names[fname]}"

        field_names.append(fname)

        field_def: dict = {"field_name": fname, "type": field_type.value}

        # 单选字段：遍历全量数据收集唯一值 → 生成 options
        if field_type == BitableFieldType.SINGLE_SELECT:
            distinct_vals = set()
            for r in write_rows:
                v = r[idx] if idx < len(r) else None
                if v is not None:
                    distinct_vals.add(str(v))
            options = [
                {"name": v, "color": _status_color_map(v)}
                for v in sorted(distinct_vals)
            ]
            if options:
                field_def["property"] = {"options": options}

        fields.append(field_def)

    # 3. 创建 Base
    base_name = _make_base_name(question, base_name_prefix)
    try:
        base_resp = await _create_base(base_name, token, client)
    except Exception as e:
        logger.error(f"创建 Bitable Base 失败: {e}")
        return BitableCreateResult(success=False, error=f"创建 Base 失败: {e}")

    data = base_resp.get("data", {})
    app = data.get("app", {})
    app_token = app.get("app_token", "")
    if not app_token:
        return BitableCreateResult(success=False, error="创建 Base 成功但未返回 app_token")
    logger.info(f"Bitable Base 已创建: {app_token} ({base_name})")

    # 4. 创建 Table
    table_name = _make_table_name(question)
    try:
        table_resp = await _add_table(app_token, table_name, fields, token, client)
    except Exception as e:
        logger.error(f"创建 Bitable Table 失败: {e}")
        return BitableCreateResult(success=False, app_token=app_token, error=f"创建 Table 失败: {e}")

    logger.info(f"Table 创建响应: {json.dumps(table_resp, ensure_ascii=False)[:500]}")
    table_data = table_resp.get("data", {})
    # 飞书响应可能是 data.table 或 data 直接包含字段
    if isinstance(table_data, dict):
        table = table_data.get("table", table_data) if "table" in table_data else table_data
    else:
        table = {}
    table_id = table.get("table_id", "")
    # 有些版本飞书 API 返回的 table_id 在 data 顶层
    if not table_id:
        table_id = table_data.get("table_id", "")
    if not table_id:
        return BitableCreateResult(success=False, app_token=app_token, error="创建 Table 成功但未返回 table_id")
    logger.info(f"Bitable Table 已创建: {table_id} ({table_name})")

    # 5. 分批写入数据
    total_written = 0
    for batch_start in range(0, len(write_rows), batch_size):
        batch = write_rows[batch_start:batch_start + batch_size]
        records = []
        for row in batch:
            fields_data = {}
            for j, idx in enumerate(visible_idx):
                val = row[idx] if idx < len(row) else None
                ftype = fields[j]["type"]
                fields_data[field_names[j]] = _format_cell_value(val, ftype)
            records.append({"fields": fields_data})

        try:
            await _batch_create_records(app_token, table_id, records, token, client)
        except Exception as e:
            logger.error(f"Bitable 第 {batch_start // batch_size + 1} 批写入失败: {e}")
            return BitableCreateResult(
                success=False,
                app_token=app_token,
                table_id=table_id,
                row_count=total_written,
                error=f"第 {batch_start // batch_size + 1} 批写入失败: {e}",
            )
        total_written += len(batch)
        logger.debug(f"Bitable 已写入 {total_written}/{len(write_rows)} 行")

    # 6. 构建跳转 URL
    base_url = f"https://bytedance.feishu.cn/base/{app_token}?table={table_id}"

    return BitableCreateResult(
        success=True,
        app_token=app_token,
        table_id=table_id,
        table_name=table_name,
        base_url=base_url,
        row_count=total_written,
    )
