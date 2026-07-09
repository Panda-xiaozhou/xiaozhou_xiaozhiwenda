# 营销活动表 (marketing_campaigns)

表名: marketing_campaigns
用途: 记录各店铺的营销活动信息，包括预算、实际花费和ROI。

## 列（含示例值）

- campaign_id: VARCHAR(32), 主键, 活动唯一ID → 示例: 'camp_001'
- shop_id: VARCHAR(32), 店铺ID, 关联 shops.shop_id → 示例: 'shop_001'
- name: VARCHAR(256), 活动名称 → 示例: '618满减券'
- type: VARCHAR(32), 活动类型, 'coupon'=优惠券/'flash_sale'=秒杀/'seeding'=种草/'live'=直播/'kol'=达人 → 示例: 'coupon'
- budget: DECIMAL(10,2), 预算(元) → 示例: 50000.00
- actual_cost: DECIMAL(10,2), 实际花费(元) → 示例: 42500.00
- roi: DECIMAL(5,2), 投资回报率, 可NULL → 示例: 2.35
- start_date: DATE, 开始日期, 格式 'YYYY-MM-DD' → 示例: '2026-06-01'
- end_date: DATE, 结束日期, 格式 'YYYY-MM-DD' → 示例: '2026-06-07'
- status: VARCHAR(16), 'pending'/'running'/'done' → 示例: 'done'

## 示例数据

| campaign_id | shop_id | name | type | budget | actual_cost | roi | start_date | end_date | status |
|-------------|---------|------|------|--------|------------|-----|-----------|---------|--------|
| camp_001 | shop_001 | 618满减券 | coupon | 50000.00 | 42500.00 | 2.35 | 2026-06-01 | 2026-06-07 | done |
| camp_005 | shop_003 | 达人带货 | live | 80000.00 | 78000.00 | 3.10 | 2026-06-15 | 2026-06-20 | done |
| camp_020 | shop_007 | 品牌直播日 | live | 100000.00 | 45000.00 | NULL | 2026-07-05 | 2026-07-12 | running |

## 关联关系

- marketing_campaigns.shop_id → shops.shop_id（JOIN 获得店铺名和平台）

## 注意

- 共约 30 条营销活动数据
- ROI = (活动收入 - 活动花费) / 活动花费, 值越高效果越好
- pending 状态表示未开始, running 表示进行中, done 表示已结束
- 当前日期之后的活动为 running 或 pending
- 查询某类型活动效果: SELECT type, AVG(roi) FROM marketing_campaigns WHERE status='done' GROUP BY type
- 某个活动的花费效率: actual_cost / budget（越接近 1 预算执行越准）
