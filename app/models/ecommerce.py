"""电商业务数据模型 —— 店铺、商品、订单、客户、日销、营销、库存。"""
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.document import Base


class Shop(Base):
    __tablename__ = "shops"

    shop_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    shop_name: Mapped[str] = mapped_column(String(128))
    platform: Mapped[str] = mapped_column(String(32))  # 淘宝/京东/抖音/拼多多
    category: Mapped[str] = mapped_column(String(64))  # 服装/数码/美妆/食品/家居
    open_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), default="active")  # active/closed
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Product(Base):
    __tablename__ = "products"

    product_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    shop_id: Mapped[str] = mapped_column(String(32), ForeignKey("shops.shop_id"), index=True)
    product_name: Mapped[str] = mapped_column(String(256))
    category: Mapped[str] = mapped_column(String(64))
    price: Mapped[float] = mapped_column(Numeric(10, 2))
    cost: Mapped[float] = mapped_column(Numeric(10, 2))
    stock: Mapped[int] = mapped_column(Integer, default=0)
    alert_threshold: Mapped[int | None] = mapped_column(Integer, nullable=True)  # NULL=不预警
    sku: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="on_sale")  # on_sale/off_sale
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Customer(Base):
    __tablename__ = "customers"

    customer_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(64), index=True)
    level: Mapped[str] = mapped_column(String(16), default="normal")  # vip/gold/silver/normal
    gender: Mapped[str] = mapped_column(String(4))  # 男/女/未知
    city: Mapped[str] = mapped_column(String(64))
    register_date: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(32), default="organic")  # organic/ad/search/social
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Order(Base):
    __tablename__ = "orders"

    order_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    shop_id: Mapped[str] = mapped_column(String(32), ForeignKey("shops.shop_id"), index=True)
    customer_id: Mapped[str] = mapped_column(String(32), ForeignKey("customers.customer_id"), index=True)
    product_id: Mapped[str] = mapped_column(String(32), ForeignKey("products.product_id"), index=True)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    unit_price: Mapped[float] = mapped_column(Numeric(10, 2))
    total_amount: Mapped[float] = mapped_column(Numeric(10, 2))
    order_date: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(32), default="paid")  # paid/shipped/done/refunded/cancelled
    channel: Mapped[str] = mapped_column(String(32))  # app/miniprogram/live/pc
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class DailySales(Base):
    __tablename__ = "daily_sales"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    shop_id: Mapped[str] = mapped_column(String(32), ForeignKey("shops.shop_id"), index=True)
    product_id: Mapped[str] = mapped_column(String(32), ForeignKey("products.product_id"))
    sales_amount: Mapped[float] = mapped_column(Numeric(12, 2))
    order_count: Mapped[int] = mapped_column(Integer, default=0)
    visitor_count: Mapped[int] = mapped_column(Integer, default=0)
    conversion_rate: Mapped[float] = mapped_column(Numeric(5, 4))  # 0.0349 表示 3.49%
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class MarketingCampaign(Base):
    __tablename__ = "marketing_campaigns"

    campaign_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    shop_id: Mapped[str] = mapped_column(String(32), ForeignKey("shops.shop_id"), index=True)
    name: Mapped[str] = mapped_column(String(256))
    type: Mapped[str] = mapped_column(String(32))  # coupon/flash_sale/seeding/live/kol
    budget: Mapped[float] = mapped_column(Numeric(10, 2))
    actual_cost: Mapped[float] = mapped_column(Numeric(10, 2))
    roi: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending/running/done
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class InventoryLog(Base):
    __tablename__ = "inventory_logs"

    log_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    product_id: Mapped[str] = mapped_column(String(32), ForeignKey("products.product_id"), index=True)
    shop_id: Mapped[str] = mapped_column(String(32), ForeignKey("shops.shop_id"), index=True)
    change_type: Mapped[str] = mapped_column(String(16))  # in/out/return
    quantity: Mapped[int] = mapped_column(Integer)
    after_stock: Mapped[int] = mapped_column(Integer)
    remark: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class StockAlert(Base):
    """低库存预警记录 —— 跟踪每次预警的生命周期。"""
    __tablename__ = "stock_alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[str] = mapped_column(String(32), ForeignKey("products.product_id"), index=True)
    shop_id: Mapped[str] = mapped_column(String(32), ForeignKey("shops.shop_id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="triggered")  # triggered/resolved
    stock_at_trigger: Mapped[int] = mapped_column(Integer)
    triggered_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    last_notified_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
