# 库存流水表 (inventory_logs)

表名: inventory_logs
用途: 记录商品库存变动的每一条流水，包括入库、出库、退货。

## 列（含示例值）

- log_id: VARCHAR(32), 主键, 流水唯一ID → 示例: 'inv_0001'
- product_id: VARCHAR(32), 商品ID, 关联 products.product_id → 示例: 'prod_001'
- shop_id: VARCHAR(32), 店铺ID, 关联 shops.shop_id → 示例: 'shop_001'
- change_type: VARCHAR(16), 变动类型, 'in'=入库/'out'=出库/'return'=退货入库 → 示例: 'out'
- quantity: INT, 变动数量 → 示例: 50
- after_stock: INT, 变动后库存 → 示例: 1150
- remark: VARCHAR(256), 备注, 可为NULL → 示例: 'mock'
- created_at: TIMESTAMP, 创建时间(自动) → 示例: '2026-06-16 10:30:00'

## 示例数据

| log_id | product_id | shop_id | change_type | quantity | after_stock | remark |
|--------|------------|---------|-------------|----------|------------|--------|
| inv_0001 | prod_001 | shop_001 | out | 50 | 1150 | mock |
| inv_0002 | prod_007 | shop_002 | in | 200 | 700 | mock |
| inv_0003 | prod_015 | shop_003 | return | 10 | 810 | mock |

## 关联关系

- inventory_logs.product_id → products.product_id（JOIN 获得商品名）
- inventory_logs.shop_id → shops.shop_id（JOIN 获得店铺名）

## 注意

- 共约 100 条库存流水数据
- 按变动类型汇总: GROUP BY change_type
- 查询某商品的库存变化历史: WHERE product_id = 'xxx' ORDER BY created_at
- 入库数量: SUM(CASE WHEN change_type='in' THEN quantity ELSE 0 END)
- 出库数量: SUM(CASE WHEN change_type='out' THEN quantity ELSE 0 END)
- 注意区分 products.stock（当前库存）和 inventory_logs.after_stock（变动后库存）
