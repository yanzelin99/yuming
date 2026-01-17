# Ubuntu 24 部署指南

本文档提供在Ubuntu Server 24 AMD64上部署域名扫描系统的详细步骤。

## 系统要求

- Ubuntu Server 24.04 LTS (AMD64)
- 至少 2GB RAM
- 至少 10GB 可用磁盘空间
- Root或sudo权限

## 部署步骤

### 1. 系统更新

```bash
# 更新系统包
sudo apt update && sudo apt upgrade -y

# 安装基础工具
sudo apt install -y curl wget git vim htop net-tools
```

### 2. 安装Docker

```bash
# 添加Docker官方GPG密钥
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /usr/share/keyrings/docker-archive-keyring.gpg

# 添加Docker仓库
echo "deb [arch=amd64 signed-by=/usr/share/keyrings/docker-archive-keyring.gpg] https://download.docker.com/linux/ubuntu $(lsb_release -cs) stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

# 更新包索引
sudo apt update

# 安装Docker
sudo apt install -y docker-ce docker-ce-cli containerd.io

# 启动Docker服务
sudo systemctl enable docker
sudo systemctl start docker

# 验证安装
docker --version
```

### 3. 安装Docker Compose

```bash
# 下载Docker Compose
sudo curl -L "https://github.com/docker/compose/releases/latest/download/docker-compose-$(uname -s)-$(uname -m)" -o /usr/local/bin/docker-compose

# 添加执行权限
sudo chmod +x /usr/local/bin/docker-compose

# 验证安装
docker-compose --version
```

### 4. 配置用户权限（可选）

```bash
# 将当前用户添加到docker组
sudo usermod -aG docker $USER

# 重新登录或执行以下命令使权限生效
newgrp docker

# 验证
docker ps
```

### 5. 创建项目目录

```bash
# 创建项目目录
sudo mkdir -p /opt/domain-scanner
cd /opt/domain-scanner

# 设置权限
sudo chown -R $USER:$USER /opt/domain-scanner
```

### 6. 上传项目文件

将以下文件上传到 `/opt/domain-scanner` 目录：

```
domain-scanner/
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── config.py
│   ├── models.py
│   ├── schemas.py
│   ├── domain_generator.py
│   ├── rdap_scanner.py
│   ├── tasks.py
│   ├── database.py
│   └── celery_app.py
├── frontend/
│   └── index.html
├── docker-compose.yml
├── Dockerfile
├── nginx.conf
├── requirements.txt
├── .env.example
└── .gitignore
```

上传方法：

**方法1：使用scp**
```bash
# 在本地执行
scp -r domain-scanner/* user@your-server-ip:/opt/domain-scanner/
```

**方法2：使用git**
```bash
cd /opt/domain-scanner
git clone <repository-url> .
```

**方法3：直接创建文件**
```bash
# 逐个创建文件并粘贴内容
nano app/main.py
# 粘贴内容，保存退出
```

### 7. 配置环境变量

```bash
# 复制环境变量示例文件
cp .env.example .env

# 编辑环境变量
nano .env
```

修改以下配置：

```bash
# 数据库配置（建议修改密码）
POSTGRES_DB=domain_scanner
POSTGRES_USER=scanner
POSTGRES_PASSWORD=your_secure_password_here

# Redis配置
REDIS_HOST=redis
REDIS_PORT=6379
REDIS_PASSWORD=

# API配置
API_HOST=0.0.0.0
API_PORT=18080
SECRET_KEY=your-secret-key-change-in-production
ENVIRONMENT=production

# 扫描配置
MAX_CONCURRENT_SCANS=50
RDAP_TIMEOUT=10
RDAP_RETRY_TIMES=3
RDAP_CACHE_TTL=86400
RESULT_CACHE_TTL=1800
```

### 8. 启动服务

```bash
# 构建并启动所有服务
docker-compose up -d

# 查看服务状态
docker-compose ps

# 查看日志
docker-compose logs -f
```

预期输出：
```
NAME                      STATUS
domain-scanner-postgres   Up (healthy)
domain-scanner-redis      Up (healthy)
domain-scanner-api        Up (healthy)
domain-scanner-worker     Up
domain-scanner-nginx      Up
```

### 9. 验证部署

```bash
# 测试健康检查
curl http://localhost:18080/health

# 预期输出
{"status":"ok","service":"domain-scanner"}
```

### 10. 配置防火墙

```bash
# 允许API端口
sudo ufw allow 18080/tcp

# 如果使用Nginx（80端口）
sudo ufw allow 80/tcp

# 启用防火墙
sudo ufw enable

# 查看防火墙状态
sudo ufw status
```

### 11. 访问应用

在浏览器中访问：

- **前端页面**：http://your-server-ip:18080
- **API文档**：http://your-server-ip:18080/docs

## 配置域名访问（可选）

### 使用Nginx反向代理

如果已有域名，可以配置Nginx反向代理：

#### 安装Nginx

```bash
sudo apt install -y nginx
sudo systemctl enable nginx
sudo systemctl start nginx
```

#### 配置Nginx

```bash
sudo nano /etc/nginx/sites-available/domain-scanner
```

添加以下配置：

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
        proxy_cache off;
    }
}
```

启用配置：

```bash
# 创建符号链接
sudo ln -s /etc/nginx/sites-available/domain-scanner /etc/nginx/sites-enabled/

# 测试配置
sudo nginx -t

# 重载Nginx
sudo systemctl reload nginx
```

#### 配置SSL（使用Let's Encrypt）

```bash
# 安装Certbot
sudo apt install -y certbot python3-certbot-nginx

# 获取SSL证书
sudo certbot --nginx -d your-domain.com

# 自动续期
sudo certbot renew --dry-run
```

## 常用运维命令

### 查看服务状态

```bash
# 查看所有容器状态
docker-compose ps

# 查看特定服务日志
docker-compose logs -f api
docker-compose logs -f worker
docker-compose logs -f postgres
docker-compose logs -f redis
```

### 重启服务

```bash
# 重启所有服务
docker-compose restart

# 重启特定服务
docker-compose restart api
docker-compose restart worker
```

### 停止服务

```bash
# 停止所有服务
docker-compose stop

# 停止并删除容器
docker-compose down

# 停止并删除容器和数据卷
docker-compose down -v
```

### 更新服务

```bash
# 拉取最新代码
git pull

# 重新构建并启动
docker-compose up -d --build

# 查看更新日志
docker-compose logs -f
```

### 数据库备份

```bash
# 备份数据库
docker-compose exec postgres pg_dump -U scanner domain_scanner > backup_$(date +%Y%m%d_%H%M%S).sql

# 恢复数据库
docker-compose exec -T postgres psql -U scanner domain_scanner < backup_20240101_120000.sql
```

### 查看资源使用

```bash
# 查看容器资源使用情况
docker stats

# 查看磁盘使用
df -h

# 查看内存使用
free -h
```

### 清理旧数据

```bash
# 清理Docker未使用的资源
docker system prune -a

# 清理未使用的数据卷
docker volume prune
```

## 性能优化

### 1. 增加Worker数量

编辑 `docker-compose.yml`：

```yaml
worker:
  # ... 其他配置
  deploy:
    replicas: 4  # 增加到4个worker
```

重启服务：
```bash
docker-compose up -d
```

### 2. 调整并发数

编辑 `.env`：

```bash
MAX_CONCURRENT_SCANS=100
```

重启服务：
```bash
docker-compose restart api worker
```

### 3. 数据库优化

编辑 `docker-compose.yml`，添加PostgreSQL配置：

```yaml
postgres:
  # ... 其他配置
  command:
    - "postgres"
    - "-c"
    - "shared_buffers=256MB"
    - "-c"
    - "max_connections=200"
```

### 4. Redis优化

编辑 `docker-compose.yml`：

```yaml
redis:
  # ... 其他配置
  command: redis-server --maxmemory 512mb --maxmemory-policy allkeys-lru
```

## 监控和日志

### 查看日志

```bash
# 实时查看API日志
docker-compose logs -f api

# 查看最近100行日志
docker-compose logs --tail=100 api

# 查看所有服务日志
docker-compose logs
```

### 配置日志轮转

创建 `/etc/logrotate.d/domain-scanner`：

```
/opt/domain-scanner/logs/*.log {
    daily
    rotate 7
    compress
    delaycompress
    missingok
    notifempty
    create 0644 root root
}
```

### 使用系统监控工具

```bash
# 安装htop
sudo apt install -y htop

# 运行htop
htop

# 安装iotop监控IO
sudo apt install -y iotop
sudo iotop
```

## 故障排查

### 问题1：服务无法启动

```bash
# 查看服务日志
docker-compose logs

# 检查端口占用
sudo netstat -tlnp | grep 18080

# 检查磁盘空间
df -h
```

### 问题2：数据库连接失败

```bash
# 检查PostgreSQL状态
docker-compose ps postgres

# 进入PostgreSQL容器
docker-compose exec postgres psql -U scanner -d domain_scanner

# 检查连接
\conninfo
```

### 问题3：Worker不处理任务

```bash
# 查看Worker日志
docker-compose logs worker

# 重启Worker
docker-compose restart worker

# 检查Redis连接
docker-compose exec redis redis-cli ping
```

### 问题4：内存不足

```bash
# 查看内存使用
free -h

# 查看容器内存使用
docker stats

# 增加swap空间
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
```

## 安全建议

1. **修改默认密码**：修改数据库密码和API密钥
2. **使用HTTPS**：配置SSL证书
3. **限制访问**：使用防火墙限制访问IP
4. **定期更新**：定期更新系统和Docker镜像
5. **备份数据**：定期备份数据库
6. **监控日志**：定期检查日志文件

## 卸载

```bash
# 停止并删除所有服务
cd /opt/domain-scanner
docker-compose down -v

# 删除项目文件
cd /opt
sudo rm -rf domain-scanner

# 卸载Docker（可选）
sudo apt remove -y docker-ce docker-ce-cli containerd.io
sudo apt remove -y docker-compose
```

## 支持

如有问题，请查看：
- 项目README.md
- API文档：http://your-server-ip:18080/docs
- 日志文件：`docker-compose logs`