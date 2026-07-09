# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目概述

小智问答 — 电商运营知识智能问答系统。基于 RAG（检索增强生成）架构，通过飞书机器人为电商运营人员提供知识解答。

## 常用命令

```bash
# 启动全部服务（PostgreSQL + Redis + Milvus + App + Worker + ngrok）
docker compose up -d

# 仅启动基础设施（PG + Redis + Milvus），App 本地运行调试
docker compose up -d postgres redis etcd minio milvus
uvicorn app.api.main:app --reload --host 0.0.0.0 --port 8000

# 初始化 Milvus Collection（首次启动后执行一次）
python scripts/init_milvus.py

# 初始化/重置数据库表
python scripts/init_db.py
python scripts/reset_db.py

# 填充电商模拟数据
python scripts/seed_ecommerce.py

# 获取 ngrok 公网 URL
python scripts/get_ngrok_url.py

# 健康检查
curl http://localhost:8000/health

# 上传文档入库
curl -F "file=@test.docx" -F "title=测试文档" http://localhost:8000/api/admin/upload

# 测试问答
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"question":"如何申请退款？"}'

# 运行测试
pytest tests/ -v

# 代码检查
ruff check app/
mypy app/
```

## 系统架构

### 分层结构

```
app/
├── api/          # FastAPI 路由层：请求/响应模型、参数校验、依赖注入
├── core/         # 配置(环境变量)、日志、安全(飞书签名/解密)、合规(敏感词过滤)
├── llm/          # 模型抽象层：BaseLLMClient → DeepSeekClient, BaseEmbedClient/RerankClient → SiliconFlow
├── rag/          # RAG 核心管道（端到端编排），子模块: ingest(入库)/retrieval(检索)/generation(生成)/nl2sql
├── models/       # SQLAlchemy ORM：document/session/feedback + ecommerce 业务表
├── services/     # 业务服务：chat/ingest/feedback/bitable
├── workers/      # Celery 异步任务：文档入库等耗时操作
└── utils/
```

### RAG 管道 (app/rag/pipeline.py)

端到端 `run_rag_pipeline()` 完整流程：

1. **合规校验** — 检查输入是否命中敏感词 (app/core/safety.py)
2. **Query 改写** — 结合多轮对话历史改写查询 (app/rag/retrieval/query_rewrite.py)
3. **混合召回** — Milvus dense (HNSW/COSINE) + sparse (BM25/IP) 双路检索，加权 RRF 融合，dense 权重 2.0 > sparse 1.0 (app/rag/retrieval/hybrid_retriever.py)
4. **Rerank** — BGE-Reranker-v2-m3 重排序 (app/rag/retrieval/reranker.py)
5. **历史摘要** — 长对话(>10条)时压缩历史为摘要注入上下文
6. **生成** — DeepSeek chat 生成含引用的回答 (app/rag/generation/generator.py)
7. **输出合规** — 过滤回答中的敏感词

### 飞书集成 (app/api/feishu.py)

- 事件回调 URL `/api/feishu/webhook` 通过 ngrok 暴露公网 HTTPS
- 支持加密 (encrypt key) 和明文两种模式，自动适配
- 收到消息后立即 ack（飞书 5s 超时要求），后台异步处理 RAG
- 流式回答：发送初始卡片 → 思考动画 → 流式中途更新 → 最终卡片含引用来源
- 三个路由前缀：普通提问、`#` NL2SQL 内联表格、`##` NL2SQL + 多维表格导出

### NL2SQL 管道 (app/rag/nl2sql/pipeline.py)

自然语言 → SQL → 执行 → 摘要的完整流程：
1. 知识库检索相关 schema 文档
2. LLM 生成 SQL（最多 3 轮自修正）
3. SQL 校验 (app/rag/nl2sql/validator.py)
4. 连接 PostgreSQL 执行，失败时重试修正一次
5. 结果验证 + 自然语言摘要
6. `##` 前缀触发多维表格导出 (app/services/bitable_service.py)

### 文档入库管道 (app/workers/tasks.py)

Celery 异步任务 `ingest_document`：
解析(PDF/DOCX/XLSX/MD/TXT) → 清洗 → 分块(500/150 overlap) → BGE-M3 向量化 → 写入 Milvus + PG 元数据

### 模型抽象层 (app/llm/)

- `BaseLLMClient` — chat/chat_stream 抽象，`DeepSeekClient` 实现
- `BaseEmbedClient` — embed/embed_query 抽象（dense + sparse），`SiliconFlowEmbedClient` 实现
- `BaseRerankClient` — rerank 抽象，`SiliconFlowRerankClient` 实现
- `app/llm/factory.py` — 工厂函数，生产环境统一创建实例

### 会话管理 (app/services/chat_service.py)

- 基于 `user_id + source` 定位最近活跃会话
- 超过 `session_timeout_hours`(默认2小时) 自动新建
- 多轮历史以 `ChatMessage` 列表传递给 LLM

### Milvus Collection Schema

- 主键 `id` (VARCHAR)，`dense_vector` (1024维 FLOAT_VECTOR) + `sparse_vector` (SPARSE_FLOAT_VECTOR)
- 标量字段：`text`、`doc_id`、`doc_title`、`source_type`、`chunk_index`

## 基础设施 (docker-compose.yml)

| 服务 | 用途 | 端口 |
|---|---|---|
| postgres (16) | 元数据 + 电商业务数据库 | 5432 |
| redis (7) | Celery broker + 缓存 | 6379 |
| etcd + minio | Milvus 依赖 | 2379 / 9001 |
| milvus (2.4) | 向量库 (dense + sparse) | 19530 |
| app | FastAPI 应用 | 8000 |
| ngrok | 内网穿透，暴露飞书回调 URL | 4040(控制台) |
| worker | Celery 异步任务消费者 | — |

## 配置约定

- 所有配置通过环境变量读取，缺失即报错，禁止 `||` 兜底 (app/core/config.py)
- 默认从 `.env` 文件加载，docker-compose 通过 `environment` 传递
- LLM 调用统一 `temperature=0.0`（生成回答）、检索固定 `top_k=20`、rerank 后 `top_k=5`
- 敏感词库路径配置在 `SENSITIVE_WORDS_PATH`，支持文件扩展

## 数据库模型

- `app/models/document.py` — Document + DocumentChunk（RAG 文档元数据）
- `app/models/session.py` — ChatSession + ChatMessage（飞书/API 对话历史）
- `app/models/ecommerce.py` — 电商业务表：Shop/Product/Customer/Order/DailySales/MarketingCampaign/InventoryLog
- Schema 文档在 `docs/schema/` 目录，供 NL2SQL 检索使用
