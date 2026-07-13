"""数据库迁移 —— 添加商品预警阈值字段和预警记录表。

运行方式:
    python scripts/migrate_add_alert_threshold.py

幂等安全：重复执行不会报错（检测字段/表是否已存在）。
"""
import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings

# 各品类默认预警阈值
CATEGORY_DEFAULT_THRESHOLD = {
    "服装": 20,
    "食品": 20,
    "数码": 15,
    "家居": 15,
    "美妆": 10,
}

# 逐条拆分以兼容 asyncpg（不支持多语句 prepared statement）
_MIGRATE_STMTS = [
    # 1. 新增 alert_threshold 字段
    """
    DO $$ BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_name = 'products' AND column_name = 'alert_threshold'
        ) THEN
            ALTER TABLE products ADD COLUMN alert_threshold INTEGER;
            RAISE NOTICE '[OK] alert_threshold column added';
        ELSE
            RAISE NOTICE '[SKIP] alert_threshold already exists';
        END IF;
    END $$;
    """,
    # 2. 新增 stock_alerts 表
    """
    DO $$ BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM information_schema.tables WHERE table_name = 'stock_alerts'
        ) THEN
            CREATE TABLE stock_alerts (
                id SERIAL PRIMARY KEY,
                product_id VARCHAR(32) NOT NULL REFERENCES products(product_id),
                shop_id VARCHAR(32) NOT NULL REFERENCES shops(shop_id),
                status VARCHAR(16) NOT NULL DEFAULT 'triggered',
                stock_at_trigger INTEGER NOT NULL,
                triggered_at TIMESTAMP NOT NULL DEFAULT NOW(),
                last_notified_at TIMESTAMP NOT NULL DEFAULT NOW(),
                resolved_at TIMESTAMP,
                created_at TIMESTAMP NOT NULL DEFAULT NOW()
            );
            RAISE NOTICE '[OK] stock_alerts table created';
        ELSE
            RAISE NOTICE '[SKIP] stock_alerts already exists';
        END IF;
    END $$;
    """,
    # 3. 创建索引（幂等，单独执行以克服 DO block 内 CREATE INDEX 限制）
    "CREATE INDEX IF NOT EXISTS idx_stock_alerts_product ON stock_alerts(product_id)",
    "CREATE INDEX IF NOT EXISTS idx_stock_alerts_shop ON stock_alerts(shop_id)",
    "CREATE INDEX IF NOT EXISTS idx_stock_alerts_status ON stock_alerts(status)",
]


async def _fill_default_thresholds() -> None:
    """为现有商品按品类填充默认预警阈值（仅填充 NULL 值）。"""
    engine = create_async_engine(settings.postgres_dsn)
    async with engine.begin() as conn:
        for category, threshold in CATEGORY_DEFAULT_THRESHOLD.items():
            result = await conn.execute(
                text(
                    "UPDATE products SET alert_threshold = :threshold "
                    "WHERE category = :category AND alert_threshold IS NULL"
                ),
                {"threshold": threshold, "category": category},
            )
            count = result.rowcount
            if count > 0:
                print(f"  [OK] {category}: {count} products set threshold={threshold}")
            else:
                print(f"  [SKIP] {category}: no update needed")
    await engine.dispose()


async def main() -> None:
    print("=" * 50)
    print("Stock Alert — Database Migration")
    print("=" * 50)

    engine = create_async_engine(settings.postgres_dsn)
    async with engine.begin() as conn:
        for stmt in _MIGRATE_STMTS:
            await conn.execute(text(stmt))
    await engine.dispose()

    print("\nFilling default alert thresholds...")
    await _fill_default_thresholds()

    print("\nMigration complete.")


if __name__ == "__main__":
    asyncio.run(main())
