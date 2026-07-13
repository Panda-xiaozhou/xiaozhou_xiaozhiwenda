"""创建电商模拟表并填充 mock 数据 —— 运行: python scripts/seed_ecommerce.py"""
import asyncio
import random
from datetime import date, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.models.ecommerce import (
    Customer,
    DailySales,
    InventoryLog,
    MarketingCampaign,
    Order,
    Product,
    Shop,
)
from app.models.document import Base

# ── 常量 ──────────────────────────────────────────────
PLATFORMS = ["淘宝", "京东", "抖音", "拼多多"]
CATEGORIES = ["服装", "数码", "美妆", "食品", "家居"]
CITIES = ["北京", "上海", "广州", "深圳", "杭州", "成都", "武汉", "南京", "重庆", "西安",
          "长沙", "郑州", "苏州", "天津", "青岛", "厦门", "合肥", "宁波", "东莞", "福州"]
CHANNELS = ["app", "miniprogram", "live", "pc"]
LEVELS = {"vip": 0.05, "gold": 0.12, "silver": 0.25, "normal": 0.58}
ORDER_STATUSES = {"paid": 0.30, "shipped": 0.25, "done": 0.35, "refunded": 0.07, "cancelled": 0.03}
CAMPAIGN_TYPES = ["coupon", "flash_sale", "seeding", "live", "kol"]

# 各品类默认预警阈值
CATEGORY_ALERT_THRESHOLD = {"服装": 20, "食品": 20, "数码": 15, "家居": 15, "美妆": 10}

TODAY = date.today()
DAYS_AGO_90 = TODAY - timedelta(days=89)

# ── 店铺 ──────────────────────────────────────────────
SHOP_DATA = [
    ("shop_001", "潮品服饰旗舰店", "淘宝", "服装", DAYS_AGO_90 - timedelta(days=365)),
    ("shop_002", "数码先锋专营店", "京东", "数码", DAYS_AGO_90 - timedelta(days=540)),
    ("shop_003", "美妆小屋", "抖音", "美妆", DAYS_AGO_90 - timedelta(days=200)),
    ("shop_004", "养生食品馆", "拼多多", "食品", DAYS_AGO_90 - timedelta(days=420)),
    ("shop_005", "温馨家居生活馆", "淘宝", "家居", DAYS_AGO_90 - timedelta(days=300)),
    ("shop_006", "潮流女装官方店", "抖音", "服装", DAYS_AGO_90 - timedelta(days=180)),
    ("shop_007", "零食大本营", "京东", "食品", DAYS_AGO_90 - timedelta(days=600)),
    ("shop_008", "智能生活馆", "拼多多", "数码", DAYS_AGO_90 - timedelta(days=250)),
]

# ── 商品名池 ──────────────────────────────────────────
PRODUCT_NAMES = {
    "服装": ["韩版宽松T恤", "高腰直筒牛仔裤", "冰丝防晒衫", "羊绒开衫", "百搭小白鞋",
             "真丝连衣裙", "弹力运动裤", "复古格子衬衫", "轻薄羽绒服", "针织开衫"],
    "数码": ["无线降噪耳机", "65W快充头", "便携蓝牙音箱", "机械键盘", "手机支架",
             "智能手表", "USB-C扩展坞", "无线鼠标", "高清摄像头", "充电宝20000mAh"],
    "美妆": ["保湿精华液", "防晒霜SPF50", "哑光口红", "眼影盘12色", "卸妆水",
             "面膜套装", "BB霜", "眉笔双头", "定妆散粉", "香水小样套装"],
    "食品": ["坚果礼盒", "即食燕窝", "有机杂粮粥", "辣味牛肉干", "抹茶曲奇",
             "原味酸奶", "即溶咖啡", "红枣枸杞茶", "海苔脆片", "低脂鸡肉肠"],
    "家居": ["记忆棉枕头", "遮光窗帘", "防滑地垫", "不锈钢锅具套装", "多功能收纳盒",
             "纯棉四件套", "LED台灯", "真空保温杯", "硅胶铲勺套装", "折叠晾衣架"],
}

# ── 客户名池 ──────────────────────────────────────────
SURNAMES = ["张", "李", "王", "刘", "陈", "杨", "黄", "赵", "周", "吴",
            "徐", "孙", "马", "朱", "胡", "郭", "林", "何", "高", "罗",
            "郑", "梁", "谢", "宋", "唐", "韩", "冯", "于", "董", "萧"]
GIVENS = ["伟", "芳", "娜", "敏", "静", "丽", "强", "磊", "洋", "勇",
          "艳", "杰", "军", "秀英", "涛", "明", "超", "秀兰", "霞", "平",
          "刚", "桂英", "文", "华", "飞", "玉兰", "斌", "玲", "建国", "建华"]

# ════════════════════════════════════════════════════════
# 主函数
# ════════════════════════════════════════════════════════

async def main():
    engine = create_async_engine(settings.postgres_dsn, echo=False)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        print("✓ 表结构已创建")

        tables = ["inventory_logs", "marketing_campaigns", "daily_sales",
                   "orders", "customers", "products", "shops"]
        for t in tables:
            await conn.execute(text(f"TRUNCATE TABLE {t} CASCADE"))
        print("✓ 旧数据已清空")

    async with async_session() as session:
        # ── 店铺 ──
        shops = [Shop(shop_id=s[0], shop_name=s[1], platform=s[2], category=s[3],
                      open_date=s[4]) for s in SHOP_DATA]
        session.add_all(shops)
        await session.flush()
        print(f"✓ 店铺 {len(shops)} 条")

        # ── 商品 ──
        products = []
        pid_counter = 1
        for s in SHOP_DATA:
            cat = s[3]
            names = PRODUCT_NAMES[cat].copy()
            random.shuffle(names)
            for n in names[:6]:
                price = round(random.uniform(9.9, 999.0), 2)
                cost = round(price * random.uniform(0.3, 0.65), 2)
                stock = random.randint(0, 2000)
                alert_threshold = CATEGORY_ALERT_THRESHOLD.get(cat, 20)
                pid = f"prod_{pid_counter:03d}"
                products.append(Product(
                    product_id=pid, shop_id=s[0], product_name=n,
                    category=cat, price=price, cost=cost, stock=stock,
                    alert_threshold=alert_threshold,
                    sku=f"SKU-{pid}", status="on_sale" if stock > 0 else "off_sale"
                ))
                pid_counter += 1
        session.add_all(products)
        await session.flush()

        # 追加低库存演示商品，方便测试预警功能
        demo_low_stock = [
            ("prod_low_001", "shop_001", "韩版宽松T恤（演示）", "服装", 3, 20),
            ("prod_low_002", "shop_001", "真丝连衣裙（演示）", "服装", 5, 20),
            ("prod_low_003", "shop_002", "无线降噪耳机（演示）", "数码", 2, 15),
            ("prod_low_004", "shop_003", "保湿精华液（演示）", "美妆", 1, 10),
            ("prod_low_005", "shop_004", "坚果礼盒（演示）", "食品", 4, 20),
            ("prod_low_006", "shop_005", "记忆棉枕头（演示）", "家居", 6, 15),
        ]
        for pid, sid, name, cat, stock, threshold in demo_low_stock:
            price = round(random.uniform(19.9, 499.0), 2)
            cost = round(price * random.uniform(0.3, 0.6), 2)
            session.add(Product(
                product_id=pid, shop_id=sid, product_name=name,
                category=cat, price=price, cost=cost, stock=stock,
                alert_threshold=threshold,
                sku=f"SKU-{pid}", status="on_sale",
            ))
        await session.flush()
        print(f"✓ 商品 {len(products)} 条 + {len(demo_low_stock)} 条低库存演示")

        # ── 客户 ──
        customers = []
        used_names = set()
        for i in range(200):
            while True:
                name = random.choice(SURNAMES) + random.choice(GIVENS)
                if len(name) <= 4 and name not in used_names:
                    used_names.add(name)
                    break
            level = random.choices(list(LEVELS.keys()), weights=list(LEVELS.values()))[0]
            gender = random.choices(["男", "女", "未知"], weights=[0.45, 0.50, 0.05])[0]
            city = random.choice(CITIES)
            reg_date = DAYS_AGO_90 - timedelta(days=random.randint(0, 730))
            source = random.choices(["organic", "ad", "search", "social"], weights=[0.35, 0.25, 0.30, 0.10])[0]
            customers.append(Customer(
                customer_id=f"cust_{i+1:03d}", name=name, level=level,
                gender=gender, city=city, register_date=reg_date, source=source
            ))
        session.add_all(customers)
        await session.flush()
        print(f"✓ 客户 {len(customers)} 条")

        # ── 订单 ──
        orders: list[Order] = []
        for _ in range(500):
            d = DAYS_AGO_90 + timedelta(days=random.randint(0, 89))
            s = random.choice(shops)
            p = random.choice([pr for pr in products if pr.shop_id == s.shop_id])
            c = random.choice(customers)
            qty = random.randint(1, 5)
            unit_price = float(p.price)
            total = round(unit_price * qty, 2)
            status = random.choices(list(ORDER_STATUSES.keys()), weights=list(ORDER_STATUSES.values()))[0]
            channel = random.choices(CHANNELS, weights=[0.35, 0.25, 0.25, 0.15])[0]
            oid = f"ord_{len(orders)+1:04d}"
            orders.append(Order(
                order_id=oid, shop_id=s.shop_id, customer_id=c.customer_id,
                product_id=p.product_id, quantity=qty, unit_price=unit_price,
                total_amount=total, order_date=d, status=status, channel=channel
            ))
        session.add_all(orders)
        await session.flush()
        print(f"✓ 订单 {len(orders)} 条")

        # ── 日销售汇总 ──
        daily_sales = []
        daily_shop_date_products: dict[tuple[str, date], set[str]] = {}
        for o in orders:
            key = (o.shop_id, o.order_date)
            if key not in daily_shop_date_products:
                daily_shop_date_products[key] = set()
            daily_shop_date_products[key].add(o.product_id)

        for (sid, d), pids in daily_shop_date_products.items():
            for pid in pids:
                order_count = random.randint(1, 80)
                matched = [pr for pr in products if pr.product_id == pid]
                avg_price = float(matched[0].price) if matched else 100.0
                sales = round(avg_price * order_count * random.uniform(0.8, 1.5), 2)
                visitors = random.randint(order_count, order_count * 50)
                conv = round(order_count / visitors, 4) if visitors > 0 else 0.0
                daily_sales.append(DailySales(
                    date=d, shop_id=sid, product_id=pid,
                    sales_amount=sales, order_count=order_count,
                    visitor_count=visitors, conversion_rate=conv
                ))
        session.add_all(daily_sales)
        await session.flush()
        print(f"✓ 日销售汇总 {len(daily_sales)} 条")

        # ── 营销活动 ──
        campaigns = []
        campaign_names = {
            "coupon": ["618满减券", "新客专享券", "会员日优惠", "限时折扣券"],
            "flash_sale": ["周末秒杀", "品牌闪购", "限时抢购", "爆款直降"],
            "seeding": ["小红书香草", "抖音种草计划", "B站UP合作", "知乎问答种草"],
            "live": ["店播专场", "达人带货", "品牌直播日", "新品首发直播"],
            "kol": ["头部达播合作", "中腰部达人矩阵", "明星代言直播", "KOC素人铺量"],
        }
        for i in range(30):
            s = random.choice(shops)
            ctype = random.choice(CAMPAIGN_TYPES)
            cname = random.choice(campaign_names[ctype])
            budget = round(random.uniform(5000, 100000), 2)
            actual = round(budget * random.uniform(0.6, 1.2), 2)
            roi_value = round(actual / budget * random.uniform(1.0, 5.0), 2) if budget > 0 else 0
            start = DAYS_AGO_90 + timedelta(days=random.randint(0, 60))
            end = start + timedelta(days=random.randint(3, 21))
            campaigns.append(MarketingCampaign(
                campaign_id=f"camp_{i+1:03d}", shop_id=s.shop_id, name=cname,
                type=ctype, budget=budget, actual_cost=actual, roi=roi_value,
                start_date=start, end_date=end,
                status="done" if end < TODAY else "running"
            ))
        session.add_all(campaigns)
        await session.flush()
        print(f"✓ 营销活动 {len(campaigns)} 条")

        # ── 库存流水 ──
        logs = []
        for i in range(100):
            p = random.choice(products)
            ctype = random.choices(["in", "out", "return"], weights=[0.4, 0.5, 0.1])[0]
            qty = random.randint(1, 200)
            after = p.stock + (qty if ctype in ("in", "return") else -qty)
            logs.append(InventoryLog(
                log_id=f"inv_{i+1:04d}", product_id=p.product_id,
                shop_id=p.shop_id, change_type=ctype, quantity=qty,
                after_stock=max(0, after), remark="mock"
            ))
        session.add_all(logs)
        await session.flush()
        print(f"✓ 库存流水 {len(logs)} 条")

        await session.commit()

    await engine.dispose()
    print("\n===== Mock 数据写入完成 =====")
    print(f"shops: {len(shops)}")
    print(f"products: {len(products)} + {len(demo_low_stock)} 低库存演示")
    print(f"customers: {len(customers)}")
    print(f"orders: {len(orders)}")
    print(f"daily_sales: {len(daily_sales)}")
    print(f"marketing_campaigns: {len(campaigns)}")
    print(f"inventory_logs: {len(logs)}")
    print(f"总计: {len(shops)+len(products)+len(demo_low_stock)+len(customers)+len(orders)+len(daily_sales)+len(campaigns)+len(logs)} 条记录")


if __name__ == "__main__":
    asyncio.run(main())
