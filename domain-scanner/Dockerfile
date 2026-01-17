FROM python:3.12-slim

# 设置工作目录
WORKDIR /app

# 安装系统依赖
RUN apt-get update && apt-get install -y \
    gcc \
    curl \
    postgresql-client \
    && rm -rf /var/lib/apt/lists/*

# 复制依赖文件
COPY requirements.txt .

# 安装Python依赖
RUN pip install --no-cache-dir -r requirements.txt

# 复制应用代码
COPY app/ ./app/
COPY frontend/ ./frontend/

# 创建日志目录
RUN mkdir -p /app/logs

# 暴露端口
EXPOSE 18080

# 启动命令（根据环境变量选择启动API或Worker）
CMD ["sh", "-c", "if [ \"$SERVICE_TYPE\" = \"worker\" ]; then celery -A app.celery_app worker --loglevel=info --concurrency=4; else uvicorn app.main:app --host 0.0.0.0 --port 18080; fi"]
