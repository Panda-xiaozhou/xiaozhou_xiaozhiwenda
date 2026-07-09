# 多阶段构建 Dockerfile
# 构建阶段
FROM python:3.11-slim AS builder

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

# 运行阶段
FROM python:3.11-slim

WORKDIR /app

COPY --from=builder /root/.local /root/.local
COPY . .

ENV PATH=/root/.local/bin:$PATH
ENV PYTHONUNBUFFERED=1

# 默认启动 app 服务，worker 通过 docker-compose command 覆盖
CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
