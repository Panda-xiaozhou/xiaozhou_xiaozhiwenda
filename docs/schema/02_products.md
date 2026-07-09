# 商品表 (products)

表名: products
用途: 存储每个店铺的在售商品信息，包含价格、成本、库存等。

## 列（含示例值）

- product_id: VARCHAR(32), 主键, 商品唯一ID → 示例: 'prod_001'
- shop_id: VARCHAR(32), 所属店铺ID, 关联 shops.shop_id → 示例: 'shop_001'
- product_name: VARCHAR(256), 商品名称 → 示例: '韩版宽松T恤'
- category: VARCHAR(64), 商品品类 → 示例: '服装'
- price: DECIMAL(10,2), 销售价格(元) → 示例: 89.90
- cost: DECIMAL(10,2), 成本(元), 通常为 price 的 30%-65% → 示例: 35.00
- stock: INT, 当前库存数量 → 示例: 1200
- sku: VARCHAR(64), SKU编码 → 示例: 'SKU-prod_001'
- status: VARCHAR(16), 'on_sale'=在售/'off_sale'=下架 → 示例: 'on_sale'

## 示例数据

| product_id | shop_id | product_name | category | price | cost | stock |
|------------|---------|-------------|----------|-------|------|-------|
| prod_001 | shop_001 | 韩版宽松T恤 | 服装 | 89.90 | 35.00 | 1200 |
| prod_007 | shop_002 | 无线降噪耳机 | 数码 | 299.00 | 120.00 | 500 |
| prod_013 | shop_003 | 保湿精华液 | 美妆 | 159.00 | 55.00 | 800 |

## 关联关系

- products.product_id → orders.product_id
- products.product_id → daily_sales.product_id
- products.product_id → inventory_logs.product_id

## 注意

- 共约 48 条商品，每个店铺 6 个商品
- 毛利 = price - cost
- 毛利率 = (price - cost) / price
- 查询需要区分价格和成本字段
