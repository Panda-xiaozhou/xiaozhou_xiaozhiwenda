"""管理后台数据查询 —— 看板统计 / 列表查询。"""
from datetime import date, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ecommerce import Order, Product, Shop, StockAlert
from app.models.document import Document


async def get_dashboard_stats(db: AsyncSession) -> dict:
    """看板统计：店铺数、商品数、今日订单数、低库存商品数。"""
    shop_count = (await db.execute(select(func.count(Shop.shop_id)))).scalar() or 0
    product_count = (await db.execute(select(func.count(Product.product_id)))).scalar() or 0

    today = date.today()
    today_order_count = (await db.execute(
        select(func.count(Order.order_id)).where(func.date(Order.order_date) == today)
    )).scalar() or 0

    low_stock_count = (await db.execute(
        select(func.count(Product.product_id)).where(
            Product.alert_threshold.isnot(None),
            Product.stock < Product.alert_threshold,
        )
    )).scalar() or 0

    return {
        "shop_count": shop_count,
        "product_count": product_count,
        "today_order_count": today_order_count,
        "low_stock_count": low_stock_count,
    }


async def get_weekly_sales(db: AsyncSession) -> list[dict]:
    """近7天每日销售额。"""
    days = []
    today = date.today()
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        days.append({"date": d.isoformat(), "amount": 0})

    start = today - timedelta(days=6)
    rows = (await db.execute(
        select(func.date(Order.order_date).label("d"), func.sum(Order.total_amount).label("total"))
        .where(Order.order_date >= start)
        .group_by(text("d"))
        .order_by(text("d"))
    )).all()

    amount_map = {str(r.d): float(r.total or 0) for r in rows}
    for day in days:
        day["amount"] = round(amount_map.get(day["date"], 0), 2)

    return days


async def get_order_status_distribution(db: AsyncSession) -> list[dict]:
    """订单状态分布。"""
    rows = (await db.execute(
        select(Order.status, func.count(Order.order_id))
        .group_by(Order.status)
    )).all()
    return [{"status": r[0], "count": r[1]} for r in rows]


async def get_recent_alerts(db: AsyncSession, limit: int = 5) -> list[dict]:
    """最近预警记录。"""
    rows = (await db.execute(
        select(StockAlert, Product.product_name, Shop.shop_name)
        .join(Product, StockAlert.product_id == Product.product_id)
        .join(Shop, StockAlert.shop_id == Shop.shop_id)
        .order_by(StockAlert.triggered_at.desc())
        .limit(limit)
    )).all()

    return [{
        "product_name": r[1],
        "shop_name": r[2],
        "stock_at_trigger": r[0].stock_at_trigger,
        "triggered_at": r[0].triggered_at.strftime("%Y-%m-%d %H:%M"),
        "status": r[0].status,
    } for r in rows]


async def query_products(
    db: AsyncSession, search: str = "", shop_id: str = "",
    category: str = "", page: int = 1, page_size: int = 20,
) -> dict:
    """商品分页查询。"""
    base = select(Product, Shop.shop_name, Shop.platform).join(
        Shop, Product.shop_id == Shop.shop_id
    )
    if search:
        base = base.where(Product.product_name.ilike(f"%{search}%"))
    if shop_id:
        base = base.where(Product.shop_id == shop_id)
    if category:
        base = base.where(Product.category == category)

    count_stmt = select(func.count()).select_from(base.subquery())
    total = (await db.execute(count_stmt)).scalar() or 0

    offset = (page - 1) * page_size
    rows = (await db.execute(
        base.order_by(Product.stock.asc()).offset(offset).limit(page_size)
    )).all()

    items = [{
        "product_id": r[0].product_id,
        "product_name": r[0].product_name,
        "shop_id": r[0].shop_id,
        "shop_name": r[1],
        "platform": r[2],
        "category": r[0].category,
        "price": r[0].price,
        "stock": r[0].stock,
        "alert_threshold": r[0].alert_threshold,
        "is_low": r[0].alert_threshold is not None and r[0].stock < r[0].alert_threshold,
        "status": r[0].status,
    } for r in rows]

    return {"items": items, "total": total, "page": page, "page_size": page_size}


async def get_product_detail(db: AsyncSession, product_id: str) -> dict | None:
    """商品详情。"""
    row = (await db.execute(
        select(Product, Shop.shop_name, Shop.platform).join(
            Shop, Product.shop_id == Shop.shop_id
        ).where(Product.product_id == product_id)
    )).one_or_none()
    if not row:
        return None
    p, sname, plat = row
    return {
        "product_id": p.product_id, "product_name": p.product_name,
        "shop_id": p.shop_id, "shop_name": sname, "platform": plat,
        "category": p.category, "price": p.price, "cost": p.cost,
        "stock": p.stock, "alert_threshold": p.alert_threshold,
        "sku": p.sku, "status": p.status,
        "is_low": p.alert_threshold is not None and p.stock < p.alert_threshold,
    }


async def query_orders(
    db: AsyncSession, date_from: str = "", date_to: str = "",
    status: str = "", shop_id: str = "", page: int = 1, page_size: int = 20,
) -> dict:
    """订单分页查询。"""
    base = select(
        Order, Shop.shop_name, Product.product_name, Product.shop_id.label("p_shop_id")
    ).join(Shop, Order.shop_id == Shop.shop_id).join(
        Product, Order.product_id == Product.product_id
    )
    if date_from:
        base = base.where(Order.order_date >= date.fromisoformat(date_from))
    if date_to:
        base = base.where(Order.order_date <= date.fromisoformat(date_to))
    if status:
        base = base.where(Order.status == status)
    if shop_id:
        base = base.where(Order.shop_id == shop_id)

    total = (await db.execute(
        select(func.count()).select_from(base.subquery())
    )).scalar() or 0

    offset = (page - 1) * page_size
    rows = (await db.execute(
        base.order_by(Order.order_date.desc()).offset(offset).limit(page_size)
    )).all()

    items = [{
        "order_id": r[0].order_id, "order_date": str(r[0].order_date),
        "shop_name": r[1], "product_name": r[2],
        "quantity": r[0].quantity, "unit_price": r[0].unit_price,
        "total_amount": r[0].total_amount, "status": r[0].status,
        "channel": r[0].channel,
    } for r in rows]

    return {"items": items, "total": total, "page": page, "page_size": page_size}


async def query_stock_alerts(
    db: AsyncSession, status: str = "", page: int = 1, page_size: int = 20,
) -> dict:
    """预警记录分页查询。"""
    base = select(StockAlert, Product.product_name, Shop.shop_name).join(
        Product, StockAlert.product_id == Product.product_id
    ).join(Shop, StockAlert.shop_id == Shop.shop_id)
    if status:
        base = base.where(StockAlert.status == status)

    total = (await db.execute(
        select(func.count()).select_from(base.subquery())
    )).scalar() or 0

    offset = (page - 1) * page_size
    rows = (await db.execute(
        base.order_by(StockAlert.triggered_at.desc()).offset(offset).limit(page_size)
    )).all()

    items = [{
        "id": r[0].id,
        "product_name": r[1],
        "shop_name": r[2],
        "stock_at_trigger": r[0].stock_at_trigger,
        "triggered_at": r[0].triggered_at.strftime("%Y-%m-%d %H:%M") if r[0].triggered_at else "",
        "last_notified_at": r[0].last_notified_at.strftime("%Y-%m-%d %H:%M") if r[0].last_notified_at else "",
        "resolved_at": r[0].resolved_at.strftime("%Y-%m-%d %H:%M") if r[0].resolved_at else "",
        "status": r[0].status,
    } for r in rows]

    return {"items": items, "total": total, "page": page, "page_size": page_size}


async def get_order_detail(db: AsyncSession, order_id: str) -> dict | None:
    """订单详情 —— 关联 Shop + Customer + Product。"""
    from app.models.ecommerce import Customer
    row = (await db.execute(
        select(Order, Shop.shop_name, Shop.platform,
               Customer.name.label("customer_name"), Customer.level, Customer.city,
               Product.product_name, Product.category)
        .join(Shop, Order.shop_id == Shop.shop_id)
        .join(Customer, Order.customer_id == Customer.customer_id)
        .join(Product, Order.product_id == Product.product_id)
        .where(Order.order_id == order_id)
    )).one_or_none()
    if not row:
        return None
    o, sname, plat, cname, clevel, ccity, pname, pcat = row
    return {
        "order_id": o.order_id,
        "order_date": o.order_date.isoformat() if o.order_date else "",
        "status": o.status,
        "channel": o.channel,
        "quantity": o.quantity,
        "unit_price": float(o.unit_price) if o.unit_price else 0,
        "total_amount": float(o.total_amount) if o.total_amount else 0,
        "product_id": o.product_id,
        "product_name": pname,
        "product_category": pcat,
        "shop_id": o.shop_id,
        "shop_name": sname,
        "platform": plat,
        "customer_id": o.customer_id,
        "customer_name": cname,
        "customer_level": clevel,
        "customer_city": ccity,
    }


async def get_all_shops(db: AsyncSession) -> list[dict]:
    """所有店铺（下拉选项）。"""
    rows = (await db.execute(select(Shop).order_by(Shop.shop_name))).scalars().all()
    return [{"shop_id": s.shop_id, "shop_name": s.shop_name} for s in rows]
