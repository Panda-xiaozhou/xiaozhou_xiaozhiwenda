"""后台管理路由 —— Dashboard / 商品 / 订单 / 预警 / 文档。"""
from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.auth import require_auth
from app.admin.queries import (
    get_all_shops,
    get_dashboard_stats,
    get_order_status_distribution,
    get_product_detail,
    get_recent_alerts,
    get_weekly_sales,
    query_orders,
    query_products,
    query_stock_alerts,
)
from app.admin.template_utils import render
from app.api.deps import get_db
from app.models.ecommerce import Product
from app.services.ingest_service import list_documents, save_uploaded_file, trigger_ingest

router = APIRouter(dependencies=[Depends(require_auth)])
UPLOAD_DIR = "uploads"


# ── Dashboard ──

@router.get("/admin")
@router.get("/admin/dashboard")
async def dashboard(request: Request, db: AsyncSession = Depends(get_db)):
    stats = await get_dashboard_stats(db)
    weekly = await get_weekly_sales(db)
    dist = await get_order_status_distribution(db)
    alerts = await get_recent_alerts(db)
    return render(request, "dashboard.html", active="dashboard",
                  stats=stats, weekly=weekly, dist=dist, alerts=alerts,
                  user=getattr(request.state, "admin_user", ""))


# ── 商品管理 ──

@router.get("/admin/products")
async def products_list(
    request: Request, search: str = "", shop_id: str = "",
    category: str = "", page: int = 1, db: AsyncSession = Depends(get_db),
):
    result = await query_products(db, search, shop_id, category, page)
    shops = await get_all_shops(db)
    categories = ["服装", "数码", "美妆", "食品", "家居"]
    return render(request, "products.html", active="products",
                  items=result["items"], total=result["total"],
                  page=page, page_size=result["page_size"],
                  search=search, shop_id=shop_id, category=category,
                  shops=shops, categories=categories, user=getattr(request.state, "admin_user", ""))


@router.get("/admin/products/{product_id}")
async def products_detail(request: Request, product_id: str, db: AsyncSession = Depends(get_db)):
    product = await get_product_detail(db, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="商品不存在")
    return render(request, "products_detail.html", active="products", product=product, user=getattr(request.state, "admin_user", ""))


@router.post("/admin/products/{product_id}/threshold")
async def update_threshold(
    request: Request, product_id: str, threshold: int = Form(...),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import update
    await db.execute(update(Product).where(Product.product_id == product_id).values(alert_threshold=threshold))
    await db.commit()
    product = await get_product_detail(db, product_id)
    return render(request, "products_detail.html", active="products", product=product,
                  msg="预警阈值已更新", user=getattr(request.state, "admin_user", ""))


@router.post("/admin/products/{product_id}/edit")
async def edit_product(
    request: Request, product_id: str, db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import update
    form = await request.form()
    fields = {}
    name = (form.get("product_name") or "").strip()
    if name:
        fields["product_name"] = name
    try:
        price = form.get("price", "")
        if price.strip():
            fields["price"] = float(price)
    except (ValueError, TypeError):
        pass
    try:
        cost = form.get("cost", "")
        if cost.strip():
            fields["cost"] = float(cost)
    except (ValueError, TypeError):
        pass
    try:
        stock = form.get("stock", "")
        if stock.strip():
            fields["stock"] = int(stock)
    except (ValueError, TypeError):
        pass
    category = (form.get("category") or "").strip()
    if category:
        fields["category"] = category
    sku = (form.get("sku") or "").strip()
    if sku:
        fields["sku"] = sku
    status = (form.get("status") or "").strip()
    if status and status in ("on_sale", "off_sale"):
        fields["status"] = status

    if fields:
        await db.execute(update(Product).where(Product.product_id == product_id).values(**fields))
        await db.commit()
    product = await get_product_detail(db, product_id)
    return render(request, "products_detail.html", active="products", product=product,
                  msg="商品信息已更新", user=getattr(request.state, "admin_user", ""))


# ── 订单管理 ──

@router.get("/admin/orders")
async def orders_list(
    request: Request, date_from: str = "", date_to: str = "",
    status: str = "", shop_id: str = "", page: int = 1,
    db: AsyncSession = Depends(get_db),
):
    result = await query_orders(db, date_from, date_to, status, shop_id, page)
    shops = await get_all_shops(db)
    statuses = ["paid", "shipped", "done", "refunded", "cancelled"]
    return render(request, "orders.html", active="orders",
                  items=result["items"], total=result["total"],
                  page=page, page_size=result["page_size"],
                  date_from=date_from, date_to=date_to,
                  status=status, shop_id=shop_id,
                  shops=shops, statuses=statuses, user=getattr(request.state, "admin_user", ""))


# ── 订单详情 ──

@router.get("/admin/orders/{order_id}")
async def orders_detail(request: Request, order_id: str, db: AsyncSession = Depends(get_db)):
    from app.admin.queries import get_order_detail
    order = await get_order_detail(db, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="订单不存在")
    return render(request, "orders_detail.html", active="orders", order=order,
                  user=getattr(request.state, "admin_user", ""))


# ── 预警记录 ──

@router.get("/admin/stock-alerts")
async def stock_alerts_list(
    request: Request, status: str = "", page: int = 1,
    db: AsyncSession = Depends(get_db),
):
    result = await query_stock_alerts(db, status, page)
    from app.services.system_setting_service import get_all_alert_settings
    alert_settings = await get_all_alert_settings(db)
    return render(request, "stock_alerts.html", active="stock_alerts",
                  items=result["items"], total=result["total"],
                  page=page, page_size=result["page_size"],
                  status=status, alert_settings=alert_settings,
                  user=getattr(request.state, "admin_user", ""))


@router.post("/admin/stock-alerts/settings")
async def stock_alerts_save(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    from app.services.system_setting_service import set_setting, get_all_alert_settings
    form = await request.form()
    for key in ["stock_alert_cooldown_hours", "stock_alert_check_interval_minutes",
                "stock_alert_feishu_chat_ids", "stock_alert_feishu_user_ids"]:
        val = form.get(key, "")
        await set_setting(key, val, db)
    alert_settings = await get_all_alert_settings(db)
    result = await query_stock_alerts(db, "", 1)
    return render(request, "stock_alerts.html", active="stock_alerts",
                  items=result["items"], total=result["total"],
                  page=1, page_size=result["page_size"], status="",
                  alert_settings=alert_settings,
                  msg="预警设置已保存",
                  user=getattr(request.state, "admin_user", ""))


@router.post("/admin/stock-alerts/scan")
async def stock_alerts_scan(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    from app.services.stock_alert_service import (
        resolve_alerts, scan_low_stock_products, send_feishu_alert,
        send_feishu_recovery, trigger_alerts,
    )
    from app.services.system_setting_service import get_all_alert_settings

    # 1. 恢复检查
    resolved = await resolve_alerts(db)
    if resolved:
        await send_feishu_recovery(resolved, db_session=db)

    # 2. 低库存扫描
    products = await scan_low_stock_products(db)
    new_count = 0
    if products:
        new_alerts = await trigger_alerts(products, db)
        if new_alerts:
            await send_feishu_alert(new_alerts, db_session=db)
            new_count = len(new_alerts)

    alert_settings = await get_all_alert_settings(db)
    result = await query_stock_alerts(db, "", 1)
    return render(request, "stock_alerts.html", active="stock_alerts",
                  items=result["items"], total=result["total"],
                  page=1, page_size=result["page_size"], status="",
                  alert_settings=alert_settings,
                  msg=f"手动扫描完成: 发现 {new_count} 个低库存商品, {len(resolved)} 个已恢复",
                  user=getattr(request.state, "admin_user", ""))


# ── 文档管理 ──

@router.get("/admin/documents")
async def documents_list(request: Request, db: AsyncSession = Depends(get_db)):
    docs = await list_documents(db)
    return render(request, "documents.html", active="documents", docs=docs, user=getattr(request.state, "admin_user", ""))


@router.post("/admin/documents/upload")
async def documents_upload(
    request: Request, file: UploadFile, title: str = Form(""),
    db: AsyncSession = Depends(get_db),
):
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="文件内容为空")
    filepath = save_uploaded_file(UPLOAD_DIR, file.filename, content)
    doc_title = title or file.filename.rsplit(".", 1)[0]
    await trigger_ingest(file_path=filepath, title=doc_title, source_type="local", session=db)
    docs = await list_documents(db)
    return render(request, "documents.html", active="documents", docs=docs,
                  msg=f"'{doc_title}' 已提交入库", user=getattr(request.state, "admin_user", ""))


@router.post("/admin/documents/{doc_id}/delete")
async def documents_delete(
    request: Request, doc_id: str, db: AsyncSession = Depends(get_db),
):
    from app.services.ingest_service import delete_document
    chunk_count = await delete_document(doc_id, db)
    docs = await list_documents(db)
    return render(request, "documents.html", active="documents", docs=docs,
                  msg=f"已删除文档及其 {chunk_count} 个分块", user=getattr(request.state, "admin_user", ""))
