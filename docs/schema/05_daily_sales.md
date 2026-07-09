# 日销售汇总表 (daily_sales)

表名: daily_sales
用途: 记录每个店铺每天每个商品的销售汇总数据，用于趋势分析和报表。数据由每天订单表按 date + shop_id + product_id 聚合生成。

## 列（含示例值）

- id: INT, 自增主键
- date: DATE, 销售日期, 格式 'YYYY-MM-DD' → 示例: '2026-06-15'
- shop_id: VARCHAR(32), 店铺ID, 关联 shops.shop_id → 示例: 'shop_001'
- product_id: VARCHAR(32), 商品ID, 关联 products.product_id → 示例: 'prod_001'
- sales_amount: DECIMAL(12,2), 当日该商品销售额(元) → 示例: 15800.00
- order_count: INT, 当日该商品订单数 → 示例: 42
- visitor_count: INT, 当日该商品访客数 → 示例: 1205
- conversion_rate: DECIMAL(5,4), 转化率(小数), 0.0349 表示 3.49% → 示例: 0.0349

## 示例数据

| date | shop_id | product_id | sales_amount | order_count | visitor_count | conversion_rate |
|------|---------|------------|-------------|-------------|---------------|-----------------|
| 2026-06-15 | shop_001 | prod_001 | 15800.00 | 42 | 1205 | 0.0349 |
| 2026-06-15 | shop_002 | prod_007 | 22300.00 | 67 | 1890 | 0.0354 |
| 2026-06-16 | shop_001 | prod_001 | 14200.00 | 38 | 1102 | 0.0345 |

## 关联关系

- daily_sales.shop_id → shops.shop_id（JOIN 获得店铺名和平台）
- daily_sales.product_id → products.product_id（JOIN 获得商品名）

## 注意

- date 范围: '2026-04-10' 至 '2026-07-09'（最近 90 天）
- 查询"上周"时计算日期：例如今天是 2026-07-09，上周是 2026-06-30 至 2026-07-06
- 按店铺汇总销量: GROUP BY shop_id, 然后 SUM(sales_amount)
- 转化率是小数（0.03 表示 3%）, 不是百分比数。展示时可乘以 100
- 对比不同时期时用 GROUP BY date, 或把 date 按周/月 GROUP
- 查询每天总销售额: SELECT date, SUM(sales_amount) FROM daily_sales GROUP BY date
- 平均客单价 = sales_amount / order_count
