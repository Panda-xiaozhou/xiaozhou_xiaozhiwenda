# 店铺表 (shops)

表名: shops
用途: 存储所有电商店铺的基本信息。每个店铺属于一个平台，主营一个品类。

## 列（含示例值）

- shop_id: VARCHAR(32), 主键, 店铺唯一ID → 示例: 'shop_001'
- shop_name: VARCHAR(128), 店铺名称 → 示例: '潮品服饰旗舰店'
- platform: VARCHAR(32), 所属平台, 值为'淘宝'/'京东'/'抖音'/'拼多多'之一 → 示例: '淘宝'
- category: VARCHAR(64), 主营品类, 值为'服装'/'数码'/'美妆'/'食品'/'家居'之一 → 示例: '服装'
- open_date: DATE, 开店日期, 格式 'YYYY-MM-DD' → 示例: '2025-04-10'
- status: VARCHAR(16), 店铺状态, 'active'=活跃/'closed'=关闭 → 示例: 'active'

## 示例数据

| shop_id | shop_name | platform | category | open_date |
|---------|-----------|----------|----------|-----------|
| shop_001 | 潮品服饰旗舰店 | 淘宝 | 服装 | 2025-04-10 |
| shop_002 | 数码先锋专营店 | 京东 | 数码 | 2024-10-10 |
| shop_003 | 美妆小屋 | 抖音 | 美妆 | 2025-12-10 |

## 关联关系

- shops.shop_id → orders.shop_id
- shops.shop_id → products.shop_id
- shops.shop_id → daily_sales.shop_id
- shops.shop_id → marketing_campaigns.shop_id
- shops.shop_id → inventory_logs.shop_id

## 注意

- 共 8 条店铺数据，覆盖 4 个平台、5 个品类
- platform 值是中文，不是英文
- 查询多平台/多品类时建议用 GROUP BY platform 或 GROUP BY category
