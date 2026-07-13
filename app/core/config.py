"""应用配置 —— 全部从环境变量读取，缺失即启动报错，禁止兜底。"""
from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # DeepSeek LLM
    deepseek_api_key: str
    deepseek_base_url: str = "https://api.deepseek.com/v1"
    deepseek_model: str = "deepseek-chat"

    # 硅基流动 — Embedding & Rerank
    siliconflow_api_key: str
    siliconflow_base_url: str = "https://api.siliconflow.cn/v1"
    embed_model: str = "BAAI/bge-m3"
    rerank_model: str = "BAAI/bge-reranker-v2-m3"

    # PostgreSQL
    postgres_dsn: str

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Milvus
    milvus_host: str = "localhost"
    milvus_port: int = 19530
    milvus_collection_name: str = "knowledge_base"

    # 飞书
    feishu_app_id: str = ""
    feishu_app_secret: str = ""
    feishu_encrypt_key: str = ""
    feishu_verification_token: str = ""

    # ngrok —— 内网穿透公网地址（用于飞书回调）
    # 启动后可通过 ngrok web 控制台 http://localhost:4040 或 ngrok 日志获取
    ngrok_auth_token: str = ""
    public_base_url: str = ""

    # 合规
    sensitive_words_path: str = "config/sensitive_words.txt"

    # 代理
    https_proxy: str = ""

    # 日志
    log_level: str = "INFO"
    log_file: str = "logs/app.log"

    # 飞书多维表格（Bitable）
    bitable_max_rows: int = 5000
    bitable_batch_size: int = 500
    bitable_base_name_prefix: str = "小智数据查询"

    # 库存预警
    stock_alert_cooldown_hours: int = 24
    stock_alert_feishu_chat_ids: str = ""
    stock_alert_feishu_user_ids: str = ""
    stock_alert_check_interval_minutes: int = 30

    # 后台管理
    admin_username: str = Field(min_length=1)
    admin_password: str = Field(min_length=1)
    admin_secret_key: str = Field(min_length=1)

    # RAG 参数
    chunk_size: int = 500
    chunk_overlap: int = 150
    retriever_top_k: int = 20
    rerank_top_k: int = 5
    max_history_messages: int = 20
    session_timeout_hours: int = 2  # 会话超时（小时），超时后自动新建

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}


settings = Settings()
