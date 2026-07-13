# 小智问答 — 电商运营智能助手

电商运营知识智能问答系统，基于 RAG（检索增强生成）架构，通过飞书机器人为电商运营人员提供知识解答与数据查询。

## 功能特性

- **RAG 智能问答** — 基于 50+ 篇电商运营文档的检索增强生成，回答 SOP、活动策划、数据分析、KPI 考核等运营问题
- **NL2SQL 数据库查询** — 自然语言转 SQL，直接查询 PostgreSQL 中的电商业务数据，支持 LLM Agent 意图分类自动路由，内联表格预览和多维表格导出
- **订单报表菜单** — 发送"菜单"即可呼出交互卡片，一键生成日报/周报/月报/低库存预警并自动导出为飞书多维表格（Bitable）
- **库存预警** — Celery Beat 定时扫描低库存商品，自动推送飞书预警卡片和库存恢复通知
- **后台管理面板** — Web UI 管理商品、订单、库存预警、系统设置、文档入库，支持 Cookie 认证
- **飞书机器人** — 完整的事件订阅、签名校验、加密解密、流式卡片回复、多维表格导出
- **混合检索** — Milvus Dense（语义匹配）+ Sparse（关键词匹配）双路检索，加权 RRF 融合
- **合规过滤** — 输入输出双向敏感词过滤

## 快速开始

### 前置准备

1. 注册 [DeepSeek](https://platform.deepseek.com/api_keys) 获取 API Key
2. 注册 [硅基流动 SiliconFlow](https://siliconflow.cn) 获取 API Key（新用户有免费额度）
3. 注册 [ngrok](https://dashboard.ngrok.com/get-started/your-authtoken) 获取 authtoken
4. 在[飞书开放平台](https://open.feishu.cn/app)创建自建应用，开启「机器人」和「事件订阅」能力

### 启动服务

```bash
# 1. 配置环境变量
cp .env.example .env
# 编辑 .env 填入 DEEPSEEK_API_KEY、SILICONFLOW_API_KEY、NGROK_AUTH_TOKEN 等

# 2. 启动全部服务（PostgreSQL + Redis + Milvus + App + Worker + ngrok）
docker compose up -d

# 3. 获取 ngrok 公网 URL
curl -s http://localhost:4040/api/tunnels | python -c "import sys,json; print(json.load(sys.stdin)['tunnels'][0]['public_url'])"

# 4. 将上面的 URL + /api/feishu/webhook 填入飞书开放平台「事件订阅」请求地址
#    例如：https://xxxx.ngrok-free.app/api/feishu/webhook

# 5. 初始化 Milvus Collection
python scripts/init_milvus.py

# 6. 验证服务
curl http://localhost:8000/health
```

### 本地开发

```bash
# 仅启动基础设施，App 本地运行
docker compose up -d postgres redis etcd minio milvus
uvicorn app.api.main:app --reload --host 0.0.0.0 --port 8000

# 如需 ngrok，本地安装后运行
ngrok http 8000
```

## 技术栈

| 组件 | 技术 | 说明 |
|---|---|---|
| 后端框架 | Python 3.11 + FastAPI | 异步 REST API |
| LLM | DeepSeek Chat | 问答生成、Query 改写、NL2SQL |
| Embedding | BGE-M3 (SiliconFlow) | 1024 维 Dense + Sparse 双向量 |
| Reranker | BGE-Reranker-v2-m3 | 检索结果重排序 |
| 向量库 | Milvus 2.4 | Dense (COSINE) + Sparse (IP) 混合索引 |
| 元数据库 | PostgreSQL 16 | 文档元数据、会话历史、电商业务表 |
| 任务队列 | Redis 7 + Celery | 文档入库等异步耗时任务 |
| 内网穿透 | ngrok | 本地服务暴露公网 HTTPS URL |
| 文档解析 | Unstructured + PyMuPDF + python-docx | PDF / DOCX / XLSX / MD / TXT |

## 系统架构

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│  飞书客户端   │────▶│  ngrok 隧道   │────▶│  FastAPI App │
│  (用户提问)   │     │  (公网HTTPS)  │     │  (Port 8000) │
└──────────────┘     └──────────────┘     └──────┬───────┘
                                                  │
              ┌───────────────────────────────────┼───────────────────────────┐
              │                                   │                           │
       ┌──────▼──────┐   ┌────────────┐   ┌──────▼──────┐   ┌────────────┐  │
       │  PostgreSQL │   │   Redis    │   │   Milvus    │   │   Celery   │  │
       │  (元数据+DB) │   │ (缓存+队列) │   │  (向量库)   │   │  (Worker)  │  │
       └─────────────┘   └────────────┘   └─────────────┘   └────────────┘  │
                                                                             │
       ┌─────────────┐   ┌────────────┐   ┌─────────────┐                   │
       │  DeepSeek   │   │ SiliconFlow│   │   飞书 API   │                   │
       │  (LLM生成)  │   │ (向量+Rerank)│   │ (消息/表格) │                   │
       └─────────────┘   └────────────┘   └─────────────┘                   │
```

### 分层结构

```
app/
├── api/            FastAPI 路由层 —— 请求/响应模型、参数校验、依赖注入
│   ├── main.py     FastAPI 应用入口、healtcheck
│   ├── admin.py    后台管理 API（文档上传、列表、状态查询）
│   ├── chat.py     REST 问答接口（调试/备用）
│   └── feishu.py   飞书事件回调、流式卡片、报表菜单、卡片按钮交互
├── core/           基础设施
│   ├── config.py   应用配置（pydantic-settings，全部环境变量读取）
│   ├── logging.py  日志配置（loguru）
│   ├── security.py 飞书签名校验、消息解密（AES-256-CBC）
│   └── safety.py   敏感词过滤
├── llm/            模型抽象层
│   ├── base.py           BaseLLMClient / BaseEmbedClient / BaseRerankClient
│   ├── deepseek_client.py  DeepSeek 实现（chat + chat_stream）
│   ├── siliconflow_client.py  硅基流动实现（embed + rerank）
│   └── factory.py        工厂函数，统一创建实例
├── rag/            RAG 核心管道
│   ├── pipeline.py      端到端 RAG 流程编排
│   ├── ingest/          文档入库（解析→清洗→分块→向量化→写入）
│   ├── retrieval/       混合检索（query_rewrite / hybrid_retriever / reranker）
│   ├── generation/      生成（prompt 构建 / generator）
│   └── nl2sql/          NL2SQL 管道（schema检索→SQL生成→校验→执行→摘要）
├── models/         SQLAlchemy ORM
│   ├── document.py      Document + DocumentChunk（文档元数据）
│   ├── session.py       ChatSession + ChatMessage（对话历史）
│   └── ecommerce.py     Shop / Product / Customer / Order / DailySales / ...
├── services/       业务服务层
│   ├── chat_service.py    会话管理（创建/获取/超时/历史）
│   ├── ingest_service.py  文档入库编排
│   ├── feedback_service.py 用户反馈
│   └── bitable_service.py  飞书多维表格创建
├── workers/       Celery 异步任务
│   └── tasks.py          文档入库（PDF/DOCX/XLSX 解析 + 分块 + 向量化）
└── utils/         工具函数
```

## RAG 管道

端到端 `run_rag_pipeline()` 完整提问流程：

```
用户提问
  │
  ├─ 1. 合规校验 ──────────── 检查敏感词 (app/core/safety.py)
  ├─ 2. Query 改写 ────────── 结合多轮对话历史改写查询
  ├─ 3. 混合召回 ──────────── Milvus Dense (HNSW/COSINE) + Sparse (BM25/IP)
  │                           加权 RRF 融合，Dense 权重 2.0，Sparse 权重 1.0
  ├─ 4. Rerank 重排序 ─────── BGE-Reranker-v2-m3，top_k=20 → rerank → top_k=5
  ├─ 5. 得分过滤 ──────────── rerank_score >= 0.4
  ├─ 6. 历史摘要 ──────────── 长对话 (>10条) 压缩历史为摘要注入上下文
  ├─ 7. LLM 生成 ──────────── DeepSeek Chat，temperature=0.0，含引用来源
  └─ 8. 输出合规 ──────────── 过滤回答中的敏感词
```

## NL2SQL 管道

自然语言 → SQL → 执行 → 摘要的完整管线：

```
用户提问（# 或 ## 前缀）
  │
  ├─ 1. Schema 检索 ──────── 从知识库检索相关表结构文档 (docs/schema/)
  ├─ 2. SQL 生成 ─────────── LLM 根据 schema + 自然语言生成 SQL
  ├─ 3. SQL 校验 ─────────── sqlglot 语法校验，自动补充 LIMIT
  ├─ 4. 修正循环 ─────────── 校验失败时进行最多 3 轮自修正
  ├─ 5. SQL 执行 ─────────── 连接 PostgreSQL 异步执行，失败时重试修正一次
  ├─ 6. 结果验证 + 摘要 ──── 校验结果合理性，LLM 生成自然语言摘要
  └─ 7. 输出：
       #  → 卡片内联表格预览
       ## → 飞书多维表格导出
```

### 飞书机器人触发方式

| 输入 | 行为 |
|---|---|
| 普通文本 | LLM Agent 意图分类 → RAG 知识问答 / NL2SQL 数据查询 / 闲聊，流式卡片回复（含引用来源） |
| `菜单` / `报表` / `日报` / `周报` / `月报` | 发送交互卡片（日报/周报/月报/低库存预警 4 个按钮） |
| `###清空对话` | 清空当前用户的对话历史，开始新会话 |
| 卡片按钮回调 | 日报/周报/月报 → NL2SQL + 多维表格导出；低库存预警 → NL2SQL 内联表格查询 |

## 数据库模型

### RAG 元数据

| 表 | 说明 |
|---|---|
| `documents` | 已入库文档（标题、来源类型、入库状态、块数量） |
| `document_chunks` | 文档分块（文本内容、向量、页码、块序号） |
| `chat_sessions` | 对话会话（用户 ID、来源 feishu/api、超时自动新建） |
| `chat_messages` | 对话消息（问题、回答、引用、反馈评分） |

### 电商业务表（NL2SQL 可查询）

| 表 | 说明 |
|---|---|
| `shops` | 店铺信息（名称、平台、开店日期、状态） |
| `products` | 商品（名称、类目、价格、成本、库存） |
| `customers` | 客户（名称、等级、注册日期、渠道来源） |
| `orders` | 订单（订单号、日期、商品、数量、金额、状态、渠道） |
| `daily_sales` | 每日销售汇总（日期、店铺、销售额、订单数、客单价） |
| `marketing_campaigns` | 营销活动（名称、类型、预算、花费、ROI、状态） |
| `inventory_logs` | 库存日志（商品、变动类型、变动数量、操作原因） |

Schema 文档位于 `docs/schema/` 目录，供 NL2SQL 检索使用。

## 飞书集成

### 事件回调流程

```
用户 @机器人提问
      │
      ▼
飞书服务器 ──POST──► ngrok (https://xxxx.ngrok-free.app)
      │                    │
      │                    ▼
      │            /api/feishu/webhook
      │              ├── 加密事件？→ AES-256-CBC 解密
      │              ├── URL 验证？→ 返回 challenge
      │              ├── 签名校验 (encrypt_key → verification_token 双密钥回退)
      │              ├── 立即 ack 返回 {"code": 0}（飞书 5s 超时）
      │              └── background_tasks 异步处理
      │                    ├── 文本 → RAG 流式卡片回答
      │                    ├── 菜单 → 交互卡片（日报/周报/月报）
      │                    ├── # → NL2SQL + 内联表格
      │                    └── ## → NL2SQL + 多维表格导出
      │
      ▼
用户收到流式更新的卡片消息（含引用 + 跳转按钮）
```

### 飞书开放平台配置

| 配置项 | 值 |
|---|---|
| 事件订阅 - 请求地址 | `https://<ngrok-url>/api/feishu/webhook` |
| 订阅事件 | `im.message.receive_v1`、`card.action.trigger` / `card.action.trigger_v1` |
| 机器人 - 消息卡片请求网址 | `https://<ngrok-url>` |

## API 端点

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/health` | 健康检查 |
| `GET` | `/docs` | OpenAPI 文档（Swagger UI） |
| `POST` | `/api/chat` | RAG 问答（REST 接口，调试/备用） |
| `POST` | `/api/admin/upload` | 上传文档入库（支持 PDF/DOCX/XLSX/MD/TXT） |
| `GET` | `/api/admin/documents` | 文档列表 |
| `GET` | `/api/admin/documents/{id}` | 文档入库状态 |
| `POST` | `/api/feishu/webhook` | 飞书事件回调（消息 + 卡片按钮） |
| `GET/POST` | `/admin/login` | 管理后台登录页 |
| `GET` | `/admin/dashboard` | 管理后台仪表盘（需登录） |
| `GET` | `/admin/products` | 商品管理列表 |
| `GET` | `/admin/orders` | 订单管理列表 |
| `GET` | `/admin/stock-alerts` | 库存预警记录 |
| `GET` | `/admin/documents` | 文档管理（上传/删除） |

## 脚本工具

| 脚本 | 说明 |
|---|---|
| `scripts/init_milvus.py` | 初始化 Milvus Collection（首次启动执行） |
| `scripts/init_db.py` | 初始化数据库表（创建 ORM 表） |
| `scripts/reset_db.py` | 重置数据库（删除并重建所有表） |
| `scripts/seed_ecommerce.py` | 填充电商模拟数据（店铺、商品、客户、订单等） |
| `scripts/batch_ingest.py` | 批量导入 `docs/` 下的所有文档 |
| `scripts/get_ngrok_url.py` | 获取 ngrok 公网 URL |
| `scripts/test_upload.py` | 测试文档上传 |
| `scripts/run_eval.py` | 离线 RAG 评测 |
| `scripts/gen_title_map.py` | 生成文档标题映射（用于欢迎消息动态生成） |
| `scripts/fix_doc_titles.py` | 修复文档标题 |
| `scripts/migrate_add_alert_threshold.py` | 迁移：给 products 表添加 alert_threshold 字段 |
| `scripts/migrate_system_settings.py` | 迁移：创建 system_settings 表 |

## 配置说明

全部配置通过环境变量读取（`.env` 文件），缺失即报错，不设兜底。

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `DEEPSEEK_API_KEY` | **必填** | DeepSeek API Key |
| `DEEPSEEK_MODEL` | `deepseek-chat` | DeepSeek 模型名 |
| `SILICONFLOW_API_KEY` | **必填** | 硅基流动 API Key |
| `EMBED_MODEL` | `BAAI/bge-m3` | Embedding 模型 |
| `RERANK_MODEL` | `BAAI/bge-reranker-v2-m3` | Rerank 模型 |
| `POSTGRES_DSN` | **必填** | PostgreSQL asyncpg 连接串 |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis 连接串 |
| `MILVUS_HOST` | `localhost` | Milvus 地址 |
| `MILVUS_PORT` | `19530` | Milvus 端口 |
| `FEISHU_APP_ID` | — | 飞书应用 App ID |
| `FEISHU_APP_SECRET` | — | 飞书应用 App Secret |
| `FEISHU_ENCRYPT_KEY` | — | 飞书事件加密密钥 |
| `FEISHU_VERIFICATION_TOKEN` | — | 飞书事件验证 Token |
| `NGROK_AUTH_TOKEN` | — | ngrok authtoken |
| `LOG_LEVEL` | `INFO` | 日志级别 |
| `CHUNK_SIZE` | `500` | 文档分块大小（字数） |
| `CHUNK_OVERLAP` | `150` | 分块重叠字数 |
| `SESSION_TIMEOUT_HOURS` | `2` | 会话超时（小时） |
| `BITABLE_MAX_ROWS` | `5000` | 多维表格最大写入行数 |
| `BITABLE_BATCH_SIZE` | `500` | 多维表格批量写入大小 |
| `ADMIN_SECRET_KEY` | **必填** | 管理后台 Cookie 签名密钥 |
| `ADMIN_USERNAME` | **必填** | 管理后台用户名，请勿公开真实账号 |
| `ADMIN_PASSWORD` | **必填** | 管理后台密码，请勿公开真实密码 |
| `STOCK_ALERT_COOLDOWN_HOURS` | `24` | 库存预警冷却期（同商品不重复通知） |
| `STOCK_ALERT_CHECK_INTERVAL_MINUTES` | `30` | 库存预警定时扫描间隔 |

## 基础服务

| 服务 | 端口 | 用途 |
|---|---|---|
| PostgreSQL 16 | 5432 | 元数据 + 电商业务数据库 |
| Redis 7 | 6379 | Celery broker + 缓存 |
| Milvus 2.4 | 19530 | 向量库（Dense + Sparse） |
| MinIO | 9000 | Milvus 对象存储 |
| etcd | 2379 | Milvus 元数据协调 |
| FastAPI App | 8000 | 应用主服务 |
| ngrok | 4040 | Web 控制台查看公网 URL |
| Celery Worker | — | 异步文档入库 |
| Celery Beat | — | 定时任务调度（库存预警扫描） |

## 运行测试

```bash
pytest tests/ -v
```

## 代码检查

```bash
ruff check app/
mypy app/
```

## License

MIT
