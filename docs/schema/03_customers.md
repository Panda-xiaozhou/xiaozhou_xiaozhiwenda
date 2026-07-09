# 客户表 (customers)

表名: customers
用途: 存储所有注册客户的基本信息和会员等级。

## 列（含示例值）

- customer_id: VARCHAR(32), 主键, 客户唯一ID → 示例: 'cust_001'
- name: VARCHAR(64), 客户姓名(中文), 可重名 → 示例: '张伟'
- level: VARCHAR(16), 会员等级, 'vip'/'gold'/'silver'/'normal' → 示例: 'gold'
- gender: VARCHAR(4), 性别, '男'/'女'/'未知' → 示例: '女'
- city: VARCHAR(64), 所在城市(中文) → 示例: '杭州'
- register_date: DATE, 注册日期, 格式 'YYYY-MM-DD' → 示例: '2025-06-15'
- source: VARCHAR(32), 注册来源, 'organic'/'ad'/'search'/'social' → 示例: 'search'

## 示例数据

| customer_id | name | level | gender | city | register_date | source |
|-------------|------|-------|--------|------|---------------|--------|
| cust_001 | 张伟 | gold | 女 | 杭州 | 2025-06-15 | search |
| cust_002 | 李芳 | normal | 女 | 北京 | 2024-03-20 | ad |
| cust_003 | 王强 | vip | 男 | 深圳 | 2023-11-01 | organic |

## 关联关系

- customers.customer_id → orders.customer_id

## 注意

- 共 200 条客户数据
- 客户姓名可能重复, 查询时建议同时显示 customer_id 或 city 区分
- level 分布: vip 约5%, gold 约12%, silver 约25%, normal 约58%
- 按城市分组查询可做地域分析
