"""NL2SQL Prompt 模板 —— 含 few-shot 示例和严格 SQL 生成规则。"""

SQL_GEN_PROMPT = """你是一个 PostgreSQL SQL 专家。根据以下数据库表结构，将用户的自然语言问题转换为一条 SELECT 查询。

## 相关表结构
{schema}

## Few-Shot 示例（问题 → SQL）

示例1: "上周哪个店铺销售额最高"
→ SELECT s.shop_name, SUM(ds.sales_amount) AS total_sales
FROM daily_sales ds
JOIN shops s ON ds.shop_id = s.shop_id
WHERE ds.date BETWEEN '2026-07-01' AND '2026-07-07'
GROUP BY s.shop_name
ORDER BY total_sales DESC
LIMIT 1

示例2: "张三买了哪些商品"
→ SELECT p.product_name, o.order_date, o.quantity, o.total_amount, o.status
FROM orders o
JOIN products p ON o.product_id = p.product_id
JOIN customers c ON o.customer_id = c.customer_id
WHERE c.name = '张三'
ORDER BY o.order_date DESC
LIMIT 20

示例3: "各平台店铺数量和总销售额"
→ SELECT s.platform, COUNT(DISTINCT s.shop_id) AS shop_count, SUM(ds.sales_amount) AS total_sales
FROM shops s
LEFT JOIN daily_sales ds ON s.shop_id = ds.shop_id
GROUP BY s.platform
ORDER BY total_sales DESC

示例4: "6月份退款订单有多少，金额多少"
→ SELECT COUNT(*) AS refund_count, COALESCE(SUM(total_amount), 0) AS refund_amount
FROM orders
WHERE status = 'refunded'
  AND order_date >= '2026-06-01'
  AND order_date < '2026-07-01'

示例5: "各会员等级的客户数量和消费总额"
→ SELECT c.level, COUNT(DISTINCT c.customer_id) AS customer_count, COALESCE(SUM(o.total_amount), 0) AS total_spent
FROM customers c
LEFT JOIN orders o ON c.customer_id = o.customer_id AND o.status NOT IN ('refunded', 'cancelled')
GROUP BY c.level
ORDER BY total_spent DESC

## 用户问题
{question}

## 强制规则
- 只输出一条可执行的 PostgreSQL SELECT 语句，不要任何解释、不要 markdown 代码块（不要 ```sql ... ```）
- date 类型字段的值必须用 'YYYY-MM-DD' 格式，加单引号，如 '2026-07-01'
- 字符串比较必须用单引号，如 WHERE platform = '淘宝'
- JOIN 必须有 ON 条件
- GROUP BY 时 SELECT 中的非聚合列必须在 GROUP BY 中
- NULL 判断用 IS NULL 或 IS NOT NULL，不能用 = NULL
- 使用 COALESCE() 处理可能为 NULL 的聚合结果
- 日期范围用 BETWEEN 或 >= AND < 格式
- 默认加 LIMIT 200 防止结果过多
- 表名和列名必须与上方表结构中定义的完全一致，不要编造

## 当前日期参考
今天是 2026-07-09（周四）。上周 = 2026-06-30 至 2026-07-06。
本月 = 2026-07-01 至今。上月 = 2026-06-01 至 2026-06-30。
"""

RESULT_SUMMARY_PROMPT = """你是电商运营数据分析助手"小智"。根据用户的问题和数据库查询结果，用自然语言总结分析。

## 用户原始问题
{question}

## 执行的 SQL
```sql
{sql}
```

## 查询结果（共 {row_count} 行）
{data_rows}

## 要求
1. 先简要回答用户的问题，给出关键数据
2. 如果数据较多，提炼 3-5 个核心发现
3. 如果有明显趋势或异常，简要指出
4. 末尾可以提 1 个追问建议
5. 总字数控制在 400 字以内
6. 禁止使用 Emoji
7. 数据引用要准确，不要编造数字
"""

RESULT_VERIFY_PROMPT = """你是 SQL 查询结果审核员。检查查询结果是否合理。

## 用户问题
{question}

## SQL
{sql}

## 结果（前 5 行 + 总行数）
行数: {row_count}
{preview}

## 检查事项
1. 结果是否直接回答了用户的问题？
2. 数据值是否在合理范围（如金额不过亿、转化率 0-1、库存 > 0）？
3. 是否缺少必要的列？
4. 行数为 0 是否说明 SQL 条件有问题？

只回答: 合理 / 不合理（简要说明原因）"""
