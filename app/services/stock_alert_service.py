"""库存预警服务 —— 扫描、通知、生命周期管理。"""
import json
from datetime import datetime, timedelta

import httpx
from loguru import logger
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.ecommerce import Product, Shop, StockAlert


async def scan_low_stock_products(db_session: AsyncSession) -> list[dict]:
    """扫描所有库存低于预警阈值的商品（不区分冷却期）。

    Returns:
        [{product_id, product_name, shop_id, shop_name, platform, stock, alert_threshold}]
    """
    stmt = (
        select(
            Product.product_id,
            Product.product_name,
            Product.shop_id,
            Product.stock,
            Product.alert_threshold,
            Shop.shop_name,
            Shop.platform,
        )
        .join(Shop, Product.shop_id == Shop.shop_id)
        .where(
            Product.alert_threshold.isnot(None),
            Product.stock < Product.alert_threshold,
        )
        .order_by(Product.stock.asc())
    )
    result = await db_session.execute(stmt)
    rows = result.all()

    if not rows:
        return []

    products = []
    for r in rows:
        pid, pname, sid, stock, threshold, sname, platform = r
        products.append({
            "product_id": pid,
            "product_name": pname,
            "shop_id": sid,
            "shop_name": sname,
            "platform": platform,
            "stock": stock,
            "alert_threshold": threshold,
        })

    return products


async def _get_cooldown_hours(db_session: AsyncSession) -> int:
    """读取冷却时间（数据库优先，env 兜底）。"""
    from app.services.system_setting_service import get_setting
    raw = await get_setting("stock_alert_cooldown_hours", db_session)
    try:
        return int(raw)
    except (ValueError, TypeError):
        return settings.stock_alert_cooldown_hours


async def _filter_by_cooldown(db_session: AsyncSession, products: list[dict]) -> list[dict]:
    """过滤冷却期内已通知过的商品。"""
    if not products:
        return []

    cooldown_hours = await _get_cooldown_hours(db_session)
    cooldown_cutoff = datetime.now() - timedelta(hours=cooldown_hours)
    product_ids = [p["product_id"] for p in products]

    stmt = (
        select(StockAlert.product_id)
        .where(
            StockAlert.product_id.in_(product_ids),
            StockAlert.status == "triggered",
            StockAlert.last_notified_at > cooldown_cutoff,
        )
    )
    result = await db_session.execute(stmt)
    cooldown_ids = {r[0] for r in result.all()}

    if cooldown_ids:
        logger.info(f"冷却期内跳过: {len(cooldown_ids)} 个商品")

    return [p for p in products if p["product_id"] not in cooldown_ids]


async def trigger_alerts(products: list[dict], db_session: AsyncSession) -> list[dict]:
    """为低库存商品创建/更新预警记录。

    始终更新 stock_at_trigger，但 last_notified_at 仅在冷却期过后才更新，
    避免每次扫描都重置冷却计时。
    """
    now = datetime.now()
    cooldown_hours = await _get_cooldown_hours(db_session)
    cooldown_cutoff = now - timedelta(hours=cooldown_hours)

    for p in products:
        stmt = (
            select(StockAlert)
            .where(
                StockAlert.product_id == p["product_id"],
                StockAlert.status == "triggered",
            )
            .order_by(StockAlert.triggered_at.desc())
            .limit(1)
        )
        result = await db_session.execute(stmt)
        existing = result.scalar_one_or_none()

        if existing:
            existing.stock_at_trigger = p["stock"]
            # 仅在冷却期过后才更新通知时间（避免每次扫描重置冷却）
            if existing.last_notified_at is None or existing.last_notified_at <= cooldown_cutoff:
                existing.last_notified_at = now
        else:
            alert = StockAlert(
                product_id=p["product_id"],
                shop_id=p["shop_id"],
                status="triggered",
                stock_at_trigger=p["stock"],
                triggered_at=now,
                last_notified_at=now,
            )
            db_session.add(alert)

    if products:
        await db_session.commit()
        logger.info(f"预警记录已创建/更新: {len(products)} 条")

    # 返回所有商品（scan 阶段不过滤，通知阶段才过滤）
    return products


async def resolve_alerts(db_session: AsyncSession) -> list[dict]:
    """扫描所有已恢复库存的商品（stock >= alert_threshold），
    将对应的 triggered 预警标记为 resolved，返回需通知恢复的列表。
    """
    # 找到所有 triggered 状态但库存已恢复的预警
    stmt = (
        select(StockAlert, Product.product_name, Product.stock, Product.alert_threshold, Shop.shop_name, Shop.platform)
        .join(Product, StockAlert.product_id == Product.product_id)
        .join(Shop, StockAlert.shop_id == Shop.shop_id)
        .where(
            StockAlert.status == "triggered",
            Product.stock >= Product.alert_threshold,
        )
    )
    result = await db_session.execute(stmt)
    rows = result.all()

    if not rows:
        return []

    now = datetime.now()
    resolved = []

    for row in rows:
        alert = row[0]
        alert.status = "resolved"
        alert.resolved_at = now
        resolved.append({
            "product_id": alert.product_id,
            "product_name": row[1],
            "stock": row[2],
            "alert_threshold": row[3],
            "shop_name": row[4],
            "platform": row[5],
        })

    await db_session.commit()
    logger.info(f"库存恢复预警已解除: {len(resolved)} 条")
    return resolved


async def check_product_threshold(product_id: str, db_session: AsyncSession) -> dict | None:
    """事件驱动钩子 —— 单个商品库存变动后检查阈值。
    供未来 InventoryLog 写入路径调用。

    Returns:
        None 如果无需预警；否则返回商品信息 dict。
    """
    stmt = (
        select(Product, Shop.shop_name, Shop.platform)
        .join(Shop, Product.shop_id == Shop.shop_id)
        .where(
            Product.product_id == product_id,
            Product.alert_threshold.isnot(None),
        )
    )
    result = await db_session.execute(stmt)
    row = result.one_or_none()

    if not row:
        return None

    product, shop_name, platform = row
    if product.stock >= product.alert_threshold:
        return None

    return {
        "product_id": product.product_id,
        "product_name": product.product_name,
        "shop_id": product.shop_id,
        "shop_name": shop_name,
        "platform": platform,
        "stock": product.stock,
        "alert_threshold": product.alert_threshold,
    }


# ── 飞书消息构建 ────────────────────────────────────────

def build_alert_card(alerts: list[dict]) -> dict:
    """构建低库存预警飞书卡片（内嵌 table 组件）。"""
    if not alerts:
        return {"elements": [{"tag": "markdown", "content": "当前没有低库存商品。"}]}

    header_text = f"共 **{len(alerts)}** 个商品库存低于预警阈值，请及时补货"

    table_cols = [
        {"name": "product_name", "display_name": "商品名称", "data_type": "text"},
        {"name": "shop_name", "display_name": "店铺", "data_type": "text"},
        {"name": "platform", "display_name": "平台", "data_type": "text"},
        {"name": "stock", "display_name": "当前库存", "data_type": "number"},
        {"name": "threshold", "display_name": "预警阈值", "data_type": "number"},
    ]

    table_rows = []
    for a in alerts:
        table_rows.append({
            "product_name": a["product_name"],
            "shop_name": a["shop_name"],
            "platform": a["platform"],
            "stock": a["stock"],
            "threshold": a["alert_threshold"],
        })

    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": "低库存预警"},
            "template": "red",
        },
        "elements": [
            {"tag": "markdown", "content": header_text},
            {
                "tag": "table",
                "columns": table_cols,
                "rows": table_rows,
                "row_height": "low",
            },
            {"tag": "hr"},
            {
                "tag": "note",
                "elements": [
                    {
                        "tag": "plain_text",
                        "content": (
                            f"扫描间隔: {settings.stock_alert_check_interval_minutes} 分钟"
                            f" | 冷却期: {settings.stock_alert_cooldown_hours} 小时"
                        ),
                    }
                ],
            },
        ],
    }


def build_recovery_card(resolved: list[dict]) -> dict:
    """构建库存恢复通知卡片。"""
    if not resolved:
        return {}

    lines = []
    for r in resolved:
        lines.append(
            f"- {r['product_name']}（{r['shop_name']} · {r['platform']}）"
            f"：当前库存 {r['stock']}，已恢复至阈值 {r['alert_threshold']} 以上"
        )

    content = f"✅ **库存恢复通知**\n\n以下商品库存已恢复至安全水平：\n\n" + "\n".join(lines)

    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": "库存恢复通知"},
            "template": "green",
        },
        "elements": [
            {"tag": "markdown", "content": content},
        ],
    }


# ── 飞书发送 ────────────────────────────────────────────

async def _get_feishu_token() -> str:
    """获取飞书 tenant_access_token（独立请求，不依赖 API 层的缓存）。"""
    if not settings.feishu_app_id or not settings.feishu_app_secret:
        logger.warning("飞书凭证未配置，无法发送预警通知")
        return ""

    url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
    body = {"app_id": settings.feishu_app_id, "app_secret": settings.feishu_app_secret}

    async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
        resp = await client.post(url, json=body)
        data = resp.json()
        return data.get("tenant_access_token", "")


async def _send_to_chat(token: str, chat_id: str, card: dict) -> bool:
    """发送卡片消息到指定群聊。"""
    url = "https://open.feishu.cn/open-apis/im/v1/messages"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    body = {
        "receive_id": chat_id,
        "msg_type": "interactive",
        "content": json.dumps(card, ensure_ascii=False),
    }

    async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
        resp = await client.post(url, params={"receive_id_type": "chat_id"}, headers=headers, json=body)
        ok = resp.status_code == 200
        if not ok:
            logger.error(f"飞书群聊推送失败: {resp.status_code} {resp.text[:300]}")
        return ok


async def _send_to_user(token: str, open_id: str, card: dict) -> bool:
    """发送卡片消息到指定用户。"""
    url = "https://open.feishu.cn/open-apis/im/v1/messages"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    body = {
        "receive_id": open_id,
        "msg_type": "interactive",
        "content": json.dumps(card, ensure_ascii=False),
    }

    async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
        resp = await client.post(url, params={"receive_id_type": "open_id"}, headers=headers, json=body)
        ok = resp.status_code == 200
        if not ok:
            logger.error(f"飞书用户推送失败: {resp.status_code} {resp.text[:300]}")
        return ok


async def _get_feishu_ids(db_session: AsyncSession | None = None) -> tuple[list[str], list[str]]:
    """读取飞书通知目标（数据库优先，env 兜底）。"""
    from app.services.system_setting_service import get_setting

    chat_raw = settings.stock_alert_feishu_chat_ids
    user_raw = settings.stock_alert_feishu_user_ids
    if db_session is not None:
        chat_raw = await get_setting("stock_alert_feishu_chat_ids", db_session)
        user_raw = await get_setting("stock_alert_feishu_user_ids", db_session)
    return _parse_id_list(chat_raw), _parse_id_list(user_raw)


async def send_feishu_alert(alerts: list[dict], db_session: AsyncSession | None = None) -> None:
    """发送低库存预警到配置的群聊和用户。发送前按冷却期过滤，避免重复通知。"""
    if not alerts:
        return

    # 冷却期过滤：同一商品在冷却期内不重复通知
    if db_session is not None:
        notifiable = await _filter_by_cooldown(db_session, alerts)
    else:
        notifiable = alerts

    if not notifiable:
        logger.info("所有低库存商品均在冷却期内，跳过通知")
        return

    token = await _get_feishu_token()
    if not token:
        return

    card = build_alert_card(notifiable)

    chat_ids, user_ids = await _get_feishu_ids(db_session)
    for cid in chat_ids:
        await _send_to_chat(token, cid, card)
    for uid in user_ids:
        await _send_to_user(token, uid, card)

    skipped = len(alerts) - len(notifiable)
    info = f"预警通知已发送: {len(notifiable)} 个商品 → {len(chat_ids)} 群 {len(user_ids)} 人"
    if skipped:
        info += f"（{skipped} 个在冷却期内跳过）"
    logger.info(info)


async def send_feishu_recovery(resolved: list[dict], db_session: AsyncSession | None = None) -> None:
    """发送库存恢复通知到配置的群聊和用户。"""
    if not resolved:
        return

    token = await _get_feishu_token()
    if not token:
        return

    card = build_recovery_card(resolved)
    if not card:
        return

    chat_ids, user_ids = await _get_feishu_ids(db_session)
    for cid in chat_ids:
        await _send_to_chat(token, cid, card)
    for uid in user_ids:
        await _send_to_user(token, uid, card)

    logger.info(f"恢复通知已发送: {len(resolved)} 个商品")


def _parse_id_list(raw: str) -> list[str]:
    """解析逗号分隔的 ID 字符串。"""
    if not raw or not raw.strip():
        return []
    return [x.strip() for x in raw.split(",") if x.strip()]
