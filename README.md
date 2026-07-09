# 小智问答 — RAG 智能问答系统

运营/客服知识智能问答系统，基于 RAG（检索增强生成）架构，通过飞书机器人为运营和客服人员提供知识解答。

## 技术栈

- **后端**: Python 3.11 + FastAPI
- **LLM**: DeepSeek API
- **Embedding & Rerank**: BGE-M3 / BGE-Reranker-v2-m3（硅基流动 SiliconFlow）
- **向量库**: Milvus（dense + sparse 混合检索）
- **元数据库**: PostgreSQL
- **缓存 & 队列**: Redis + Celery
- **内网穿透**: ngrok（将本地服务暴露为公网 HTTPS URL，供飞书回调）

## 前置准备

```bash
# 1. 注册 ngrok 账号并获取 authtoken
#    https://dashboard.ngrok.com/get-started/your-authtoken

# 2. 飞书开放平台创建自建应用
#    https://open.feishu.cn/app
#    - 开启「机器人」能力
#    - 开启事件订阅（请求地址先填临时 URL，启动 ngrok 后再更新）

# 3. 获取 API Key
#    - DeepSeek: https://platform.deepseek.com/api_keys
#    - 硅基流动: https://siliconflow.cn（注册送免费额度）
```

## 快速开始

```bash
# 1. 克隆项目
git clone <repo_url> && cd xiaozhiwenda

# 2. 配置环境变量
cp .env.example .env
# 编辑 .env 填入：
#   - DEEPSEEK_API_KEY
#   - SILICONFLOW_API_KEY
#   - NGROK_AUTH_TOKEN（ngrok 注册后获取）
#   - FEISHU_APP_ID / FEISHU_APP_SECRET 等（飞书开放平台获取）

# 3. 启动全部服务（含 ngrok）
docker compose up -d

# 4. 查看 ngrok 公网 URL
#    浏览器打开 http://localhost:4040
#    或在终端执行：
curl -s http://localhost:4040/api/tunnels | python -c "import sys,json; data=json.load(sys.stdin); print(data['tunnels'][0]['public_url'])"
#    输出类似 https://xxxx.ngrok-free.app

# 5. 配置飞书回调地址
#    将上面的 URL + /api/feishu/webhook 填入飞书开放平台「事件订阅」请求地址
#    例如：https://xxxx.ngrok-free.app/api/feishu/webhook

# 6. 初始化 Milvus Collection
python scripts/init_milvus.py

# 7. 验证
curl http://localhost:8000/health

# 8. 上传文档入库
curl -F "file=@test.docx" -F "title=测试文档" http://localhost:8000/api/admin/upload

# 9. 测试问答
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"question":"如何申请退款？"}'
```

## 飞书机器人接入流程

```
用户 @机器人提问
      │
      ▼
飞书服务器 ──POST──► ngrok 公网 URL (https://xxxx.ngrok-free.app)
      │                    │
      │                    ▼
      │            /api/feishu/webhook
      │              ├── 签名校验 (encrypt_key + verification_token)
      │              ├── 立即 ack (解决 5s 超时)
      │              └── 后台异步 RAG → 发消息 API 回复卡片
      │
      ▼
用户在飞书收到带引用 + 反馈按钮的卡片消息
```

### 飞书开放平台配置要点

| 配置项 | 值 |
|---|---|
| 事件订阅 - 请求地址 | `https://<ngrok-url>/api/feishu/webhook` |
| 订阅事件 | `im.message.receive_v1`（接收消息） |
| 机器人 - 消息卡片请求网址 | `https://<ngrok-url>` |

> **注意**：ngrok 免费版每次重启 URL 会变，需同步更新飞书后台的请求地址。付费版支持固定域名（`--domain` 参数），推荐生产使用。

## 项目结构

```
xiaozhiwenda/
├── app/
│   ├── api/          # FastAPI 路由（admin / chat / feishu）
│   ├── core/         # 配置、日志、安全、合规
│   ├── llm/          # 统一模型封装（DeepSeek + 硅基流动）
│   ├── rag/          # RAG 核心 —— 入库/检索/生成
│   ├── models/       # SQLAlchemy 数据模型（document / session / feedback）
│   ├── services/     # 业务服务（chat / ingest / feedback）
│   ├── workers/      # Celery 异步任务
│   └── utils/        # 工具
├── config/           # Prompt 模板、敏感词库
├── scripts/          # 初始化 Milvus、离线评测
├── tests/            # 测试
├── docker-compose.yml  # Milvus + PG + Redis + App + Worker + ngrok
└── Dockerfile
```

## ngrok 使用说明

### 获取 ngrok 公网 URL

```bash
# 方法 1: 浏览器打开 http://localhost:4040 查看

# 方法 2: 命令行
curl -s http://localhost:4040/api/tunnels | python -c "import sys,json; data=json.load(sys.stdin); print(data['tunnels'][0]['public_url'])"
```

### 固定域名（ngrok 付费版）

在 `docker-compose.yml` 的 ngrok command 中加入 `--domain=your-domain.ngrok-free.app`：

```yaml
ngrok:
  image: ngrok/ngrok:latest
  command:
    - "http"
    - "app:8000"
    - "--domain=your-fixed-domain.ngrok-free.app"  # 付费版固定域名
    - "--log=stdout"
```

### 不使用 Docker 的替代方案

```bash
# 直接本地安装 ngrok 并运行
ngrok http 8000

# 输出中可以看到 Forwarding URL
# https://xxxx.ngrok-free.app -> http://localhost:8000
```

## 配置与密钥

| 环境变量 | 说明 |
|---|---|
| `DEEPSEEK_API_KEY` | DeepSeek 平台 API Key |
| `SILICONFLOW_API_KEY` | 硅基流动平台 API Key |
| `NGROK_AUTH_TOKEN` | ngrok authtoken（注册获取） |
| `FEISHU_APP_ID` | 飞书应用 App ID |
| `FEISHU_APP_SECRET` | 飞书应用 App Secret |
| `FEISHU_ENCRYPT_KEY` | 飞书事件订阅 Encrypt Key |
| `FEISHU_VERIFICATION_TOKEN` | 飞书事件订阅 Verification Token |

## API 端点

| 端点 | 说明 |
|---|---|
| `GET /health` | 健康检查 |
| `POST /api/chat` | RAG 问答接口 |
| `POST /api/admin/upload` | 上传文档入库 |
| `GET /api/admin/documents` | 文档列表 |
| `GET /api/admin/documents/{id}` | 文档入库状态 |
| `POST /api/admin/feishu/sync` | 触发飞书知识库同步 |
| `POST /api/feishu/webhook` | 飞书事件回调 |
| `GET /docs` | 自动生成的 OpenAPI 文档 |
