# 订单表 (orders)

表名: orders
用途: 记录每笔交易订单的详细信息，关联店铺、客户、商品。最重要的业务核心表。

## 列（含示例值）

- order_id: VARCHAR(32), 主键, 订单唯一ID → 示例: 'ord_0001'
- shop_id: VARCHAR(32), 店铺ID, 关联 shops.shop_id → 示例: 'shop_001'
- customer_id: VARCHAR(32), 客户ID, 关联 customers.customer_id → 示例: 'cust_001'
- product_id: VARCHAR(32), 商品ID, 关联 products.product_id → 示例: 'prod_001'
- quantity: INT, 购买数量 → 示例: 1
- unit_price: DECIMAL(10,2), 下单时的商品单价(元) → 示例: 89.90
- total_amount: DECIMAL(10,2), 订单总金额(= quantity * unit_price) → 示例: 89.90
- order_date: DATE, 下单日期, 格式 'YYYY-MM-DD' → 示例: '2026-06-15'
- status: VARCHAR(32), 订单状态, 'paid'=已付款/'shipped'=已发货/'done'=已完成/'refunded'=已退款/'cancelled'=已取消 → 示例: 'done'
- channel: VARCHAR(32), 下单渠道, 'app'/'miniprogram'/'live'/'pc' → 示例: 'live'

## 示例数据

| order_id | shop_id | customer_id | product_id | quantity | unit_price | total_amount | order_date | status | channel |
|----------|---------|-------------|------------|----------|------------|-------------|------------|--------|---------|
| ord_0001 | shop_001 | cust_042 | prod_003 | 2 | 199.00 | 398.00 | 2026-06-15 | done | live |
| ord_0002 | shop_003 | cust_018 | prod_015 | 1 | 159.00 | 159.00 | 2026-06-16 | shipped | app |
| ord_0003 | shop_005 | cust_101 | prod_027 | 3 | 49.90 | 149.70 | 2026-06-16 | paid | miniprogram |

## 关联关系

- orders.shop_id → shops.shop_id（JOIN 获得店铺名、平台）
- orders.customer_id → customers.customer_id（JOIN 获得客户名、等级、城市）
- orders.product_id → products.product_id（JOIN 获得商品名、品类）

## 注意

- 共约 500 条订单，日期覆盖最近 90 天
- 查询销售额: SUM(total_amount)
- 查询订单量: COUNT(order_id)
- 客单价: AVG(total_amount) 或 SUM(total_amount) / COUNT(order_id)
- 要统计已退款/已取消的订单，用 WHERE status = 'refunded' / WHERE status = 'cancelled'
- 计算有效销售额时通常排除 refunded 和 cancelled: WHERE status NOT IN ('refunded', 'cancelled')
- order_date 范围: '2026-04-10' 至 '2026-07-09'
- 按渠道分析: GROUP BY channel
- order_date 是 DATE 类型（无时间），查询时用 'YYYY-MM-DD' 格式加单引号
