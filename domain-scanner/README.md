# 域名扫描系统

按模式生成域名并扫描可注册状态的完整系统，支持断点续扫、并发控制和结果导出。

## 功能特性

- ✅ **灵活的域名生成模式**
  - 固定长度模式：例如扫描所有4个字母的.com域名
  - 前缀/后缀约束：支持 `ab??.com` 或 `??xy.cn` 等模式
  - 用户自定义：length、prefix、suffix、TLD列表

- ✅ **高效的扫描引擎**
  - RDAP协议优先（IANA自动查找RDAP服务器）
  - WHOIS兜底二次确认（对可注册/未知状态再确认）
  - 全局并发控制：最多50个并发请求
  - 结果缓存：12小时内相同域名复用缓存结果
  - 单服务器限流：每个RDAP服务器最多5个并发
  - 指数退避重试：最多3次重试
  - 结果缓存：30分钟缓存避免重复查询

- ✅ **断点续扫**
  - 使用base-26编码的cursor机制
  - 支持暂停/恢复任务
  - 任务状态持久化到数据库

- ✅ **实时进度推送**
  - SSE（Server-Sent Events）实时推送进度
  - 统计信息：已扫描、可注册、已注册、未知数量
  - 进度条可视化

- ✅ **结果导出**
  - CSV格式导出
  - 按状态过滤查看
  - 分页加载结果

## 技术栈

- **后端**：FastAPI + Celery
- **数据库**：PostgreSQL
- **缓存/队列**：Redis
- **前端**：原生HTML + JavaScript
- **部署**：Docker Compose

## 项目结构

```
domain-scanner/
├── app/
│   ├── __init__.py
│   ├── main.py              # FastAPI入口
│   ├── config.py            # 配置管理
│   ├── models.py            # 数据库模型
│   ├── schemas.py           # Pydantic schemas
│   ├── domain_generator.py  # 域名生成器（base-26 cursor）
│   ├── rdap_scanner.py      # RDAP扫描引擎
│   ├── tasks.py             # Celery异步任务
│   ├── database.py          # 数据库连接
│   └── celery_app.py        # Celery配置
├── frontend/
│   └── index.html           # 前端页面
├── docker-compose.yml       # Docker Compose配置
├── Dockerfile               # Docker镜像
├── nginx.conf               # Nginx配置
├── requirements.txt         # Python依赖
├── .env.example             # 环境变量示例
└── README.md                # 项目文档
```

## 快速开始

### 1. 克隆项目

```bash
git clone <repository-url>
cd domain-scanner
```

### 2. 配置环境变量

```bash
cp .env.example .env
# 编辑.env文件，根据需要修改配置
```

主要配置项：
```bash
# 数据库配置
POSTGRES_DB=domain_scanner
POSTGRES_USER=scanner
POSTGRES_PASSWORD=scanner_password_2024

# Redis配置
REDIS_HOST=redis
REDIS_PORT=6379

# API配置
API_PORT=18080
```

### 3. 启动服务

```bash
# 构建并启动所有服务
docker-compose up -d

# 查看日志
docker-compose logs -f

# 停止服务
docker-compose down
```

### 4. 访问应用

- **前端页面**：http://your-server-ip:18080
- **API文档**：http://your-server-ip:18080/docs
- **健康检查**：http://your-server-ip:18080/health

## Ubuntu 24 部署步骤

### 前置要求

```bash
# 更新系统
sudo apt update && sudo apt upgrade -y

# 安装Docker
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh

# 安装Docker Compose
sudo apt install docker-compose-plugin -y

# 启用Docker服务
sudo systemctl enable docker
sudo systemctl start docker

# 将当前用户添加到docker组（可选，避免每次使用sudo）
sudo usermod -aG docker $USER
# 重新登录或执行：newgrp docker
```

### 部署步骤

```bash
# 1. 创建项目目录
mkdir -p /opt/domain-scanner
cd /opt/domain-scanner

# 2. 上传项目文件
# 将所有项目文件上传到此目录

# 3. 配置环境变量
cp .env.example .env
nano .env
# 修改数据库密码等敏感信息

# 4. 启动服务
docker compose up -d

# 5. 查看服务状态
docker compose ps

# 6. 查看日志
docker compose logs -f api
docker compose logs -f worker

# 7. 测试服务
curl http://localhost:18080/health
```

### 配置防火墙

```bash
# 允许HTTP访问
sudo ufw allow 18080/tcp

# 如果使用Nginx（80端口）
sudo ufw allow 80/tcp

# 启用防火墙
sudo ufw enable
```

### 配置Nginx反向代理（可选）

如果需要使用域名访问，可以配置Nginx：

```nginx
server {
    listen 80;
    server_name your-domain.com;

    location / {
        proxy_pass http://localhost:18080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # SSE支持
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_buffering off;
    }
}
```

## 核心算法说明

### Base-26 Cursor编码方案

域名生成器使用base-26编码来实现高效的cursor机制：

**原理**：
- 将字母a-z映射为数字0-25
- cursor是一个整数，表示当前可变部分的索引
- 通过cursor可以计算出当前的域名组合

**示例1**：length=4, prefix="", suffix=""
- 可变部分长度=4
- cursor=0 → "aaaa"
- cursor=1 → "aaab"
- cursor=26 → "aaba"
- cursor=26×26 → "baaa"

**示例2**：length=4, prefix="ab", suffix=""
- 可变部分长度=2
- cursor=0 → "abaa"
- cursor=1 → "abab"
- cursor=26 → "abba"

**示例3**：length=4, prefix="", suffix="xy"
- 可变部分长度=2
- cursor=0 → "aaxy"
- cursor=1 → "abxy"

**优势**：
- 内存高效：不需要一次性生成所有域名
- 断点续扫：保存cursor即可恢复扫描
- 分片支持：可以按cursor范围分片扫描

### RDAP扫描流程

1. **获取RDAP服务器**：从IANA bootstrap获取TLD对应的RDAP服务器（缓存24小时）
2. **并发控制**：全局50并发，单服务器5并发
3. **状态判断**：
   - 200 → 已注册
   - 404 → 可注册
   - 429/5xx/超时 → 未知（重试）
4. **结果缓存**：30分钟缓存避免重复查询

## API文档

### 创建扫描任务

```bash
POST /scan/pattern
Content-Type: application/json

{
  "length": 4,
  "prefix": "ab",
  "suffix": "",
  "tlds": ["com", "cn"],
  "max_to_scan": 1000
}
```

### 获取任务进度

```bash
GET /scan/{task_id}
```

### SSE实时进度

```bash
GET /scan/{task_id}/stream
```

### 获取扫描结果

```bash
GET /scan/{task_id}/results?status=available&limit=50&offset=0
```

### 导出CSV

```bash
GET /scan/{task_id}/export.csv
```

### 暂停/恢复任务

```bash
POST /scan/{task_id}/pause
POST /scan/{task_id}/resume
```

## 性能优化建议

1. **增加Worker数量**：修改docker-compose.yml中的`deploy.replicas`
2. **调整并发数**：在.env中修改`MAX_CONCURRENT_SCANS`
3. **使用SSD**：数据库和Redis使用SSD提升性能
4. **监控资源**：使用`docker stats`监控容器资源使用

## 故障排查

### 查看日志

```bash
# 查看所有服务日志
docker compose logs

# 查看特定服务日志
docker compose logs -f api
docker compose logs -f worker
docker compose logs -f postgres
docker compose logs -f redis
```

### 重启服务

```bash
# 重启所有服务
docker compose restart

# 重启特定服务
docker compose restart api
docker compose restart worker
```

### 重新构建

```bash
# 重新构建并启动
docker compose up -d --build

# 清理并重新构建
docker compose down -v
docker compose up -d --build
```

### 数据库连接问题

```bash
# 检查PostgreSQL是否正常运行
docker compose ps postgres

# 进入PostgreSQL容器
docker compose exec postgres psql -U scanner -d domain_scanner

# 检查表结构
\dt
```

## 维护建议

1. **定期备份数据库**
   ```bash
   docker compose exec postgres pg_dump -U scanner domain_scanner > backup.sql
   ```

2. **清理旧数据**
   - 定期清理已完成的任务和结果
   - 使用数据库索引优化查询性能

3. **监控资源使用**
   ```bash
   docker stats
   ```

4. **更新依赖**
   ```bash
   docker compose pull
   docker compose up -d
   ```

## 许可证

MIT License

## 联系方式

如有问题，请提交Issue或联系开发者。
