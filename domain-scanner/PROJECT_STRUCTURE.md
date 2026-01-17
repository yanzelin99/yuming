# 项目结构说明

## 目录结构

```
domain-scanner/
├── app/                          # 后端应用代码
│   ├── __init__.py              # 包初始化
│   ├── main.py                  # FastAPI应用入口，定义所有API端点
│   ├── config.py                # 配置管理（数据库、Redis、Celery等）
│   ├── models.py                # SQLAlchemy数据库模型（ScanTask、ScanResult）
│   ├── schemas.py               # Pydantic数据验证模型
│   ├── domain_generator.py      # 域名生成器（核心算法：base-26 cursor）
│   ├── rdap_scanner.py          # RDAP扫描引擎（并发控制、重试机制）
│   ├── tasks.py                 # Celery异步任务（扫描任务执行）
│   ├── database.py              # 数据库连接和会话管理
│   └── celery_app.py            # Celery应用配置
│
├── frontend/                     # 前端代码
│   └── index.html               # 单页应用（HTML + CSS + JavaScript）
│
├── docker-compose.yml           # Docker Compose编排配置
├── Dockerfile                   # Docker镜像构建文件
├── nginx.conf                   # Nginx反向代理配置
├── requirements.txt             # Python依赖列表
├── .env.example                 # 环境变量示例
├── .gitignore                   # Git忽略文件配置
├── start.sh                     # 快速启动脚本
├── README.md                    # 项目说明文档
├── DEPLOY.md                    # Ubuntu 24部署指南
└── PROJECT_STRUCTURE.md         # 本文件 - 项目结构说明
```

## 核心模块说明

### 1. domain_generator.py - 域名生成器

**核心功能**：
- 使用base-26编码实现cursor机制
- 支持前缀、后缀、固定长度约束
- 迭代器模式，避免一次性生成所有域名

**关键类**：
- `DomainPattern`: 域名模式配置（length、prefix、suffix、tlds）
- `DomainGenerator`: 域名生成器（cursor编码/解码、迭代器）

**核心算法**：
```
cursor_to_string(cursor):
    将整数cursor转换为可变部分的字符串
    例如：cursor=0 -> "aaa", cursor=26 -> "baa"

string_to_cursor(string):
    将字符串转换为cursor
    与cursor_to_string互为逆操作
```

### 2. rdap_scanner.py - RDAP扫描引擎

**核心功能**：
- 从IANA获取RDAP bootstrap信息（缓存24小时）
- 并发查询域名状态（全局50，单服务器5）
- 指数退避重试机制
- 结果缓存（30分钟）

**关键类**：
- `RDAPBootstrapCache`: RDAP服务器缓存
- `TokenBucketLimiter`: 令牌桶限流器
- `RDAPScanner`: 扫描引擎（核心类）

**状态判断**：
- 200 → 已注册（REGISTERED）
- 404 → 可注册（AVAILABLE）
- 429/5xx/超时 → 未知（UNKNOWN）

### 3. models.py - 数据库模型

**表结构**：

**scan_tasks** - 扫描任务表
```
- id: 主键
- task_id: 任务UUID
- length/prefix/suffix/tlds: 任务配置
- cursor: 当前扫描位置
- total_generated/total_scanned: 总目标/已扫描数量
- available_count/registered_count/unknown_count: 统计信息
- status: 任务状态（pending/running/paused/completed/failed）
- created_at/started_at/completed_at: 时间戳
```

**scan_results** - 扫描结果表
```
- id: 主键
- task_id: 关联任务ID
- domain/tld: 域名信息
- status: 扫描状态
- rdap_server/response_time: 扫描详情
- scanned_at: 扫描时间
```

**domain_status_cache** - 域名缓存表
```
- id: 主键
- domain/tld: 域名信息
- status: 缓存状态
- error_message/rdap_server/response_time: 缓存详情
- checked_at: 最近查询时间
```

### 4. tasks.py - Celery异步任务

**任务定义**：
- `scan_task`: 执行域名扫描（批量扫描、保存结果、更新进度）
- `pause_task`: 暂停任务
- `resume_task`: 恢复任务

**执行流程**：
1. 创建域名生成器
2. 从cursor开始迭代生成域名
3. 批量扫描（每批50个）
4. 保存结果到数据库
5. 更新任务进度
6. 检查是否暂停/完成

### 5. main.py - FastAPI API

**API端点**：

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | /scan/pattern | 创建扫描任务 |
| GET | /scan/{task_id} | 获取任务进度 |
| GET | /scan/{task_id}/stream | SSE实时进度推送 |
| GET | /scan/{task_id}/results | 获取扫描结果（分页） |
| GET | /scan/{task_id}/export.csv | 导出CSV |
| POST | /scan/{task_id}/pause | 暂停任务 |
| POST | /scan/{task_id}/resume | 恢复任务 |
| DELETE | /scan/{task_id} | 删除任务 |
| GET | /scan | 获取任务列表 |
| GET | /health | 健康检查 |
| GET | / | 前端页面 |

### 6. frontend/index.html - 前端页面

**功能模块**：
- 创建任务表单（length、prefix、suffix、tlds、max_to_scan）
- 实时进度展示（进度条、统计卡片）
- 结果表格（分页加载、状态过滤）
- 暂停/继续/新建任务
- CSV导出

**技术实现**：
- 原生HTML + CSS + JavaScript
- SSE实时接收进度更新
- Fetch API调用后端接口

## Docker Compose服务

### 服务列表

| 服务 | 镜像 | 端口 | 说明 |
|------|------|------|------|
| postgres | postgres:15-alpine | 15432 | PostgreSQL数据库 |
| redis | redis:7-alpine | 16379 | Redis缓存和消息队列 |
| api | 自定义构建 | 18080 | FastAPI应用 |
| worker | 自定义构建 | - | Celery Worker（2个副本） |
| nginx | nginx:alpine | 80 | Nginx反向代理 |

### 网络配置

- **网络名**: domain-scanner-network
- **驱动**: bridge
- **服务间通信**: 使用服务名（postgres、redis、api）

### 数据卷

- **postgres_data**: PostgreSQL数据持久化
- **redis_data**: Redis数据持久化

## 环境变量

### 数据库配置
```bash
POSTGRES_DB=domain_scanner
POSTGRES_USER=scanner
POSTGRES_PASSWORD=scanner_password_2024
POSTGRES_HOST=postgres
POSTGRES_PORT=5432
```

### Redis配置
```bash
REDIS_HOST=redis
REDIS_PORT=6379
REDIS_PASSWORD=
```

### Celery配置
```bash
CELERY_BROKER_URL=redis://redis:6379/0
CELERY_RESULT_BACKEND=redis://redis:6379/0
```

### API配置
```bash
API_HOST=0.0.0.0
API_PORT=18080
SECRET_KEY=your-secret-key-change-in-production
ENVIRONMENT=production
```

### 扫描配置
```bash
MAX_CONCURRENT_SCANS=50
RDAP_TIMEOUT=10
RDAP_RETRY_TIMES=3
RDAP_CACHE_TTL=86400
RESULT_CACHE_TTL=1800
```

## 数据流图

```
用户请求
    ↓
FastAPI (main.py)
    ↓
Celery任务队列 (tasks.py)
    ↓
Celery Worker
    ↓
域名生成器 (domain_generator.py)
    ↓
RDAP扫描引擎 (rdap_scanner.py)
    ↓
PostgreSQL (models.py)
    ↓
Redis (缓存结果)
    ↓
SSE推送 → 前端实时更新
```

## 性能优化点

1. **并发控制**：全局50并发，单服务器5并发
2. **结果缓存**：30分钟缓存避免重复查询
3. **批量处理**：每批50个域名
4. **数据库索引**：task_id、status、domain等字段建立索引
5. **连接池**：数据库连接池大小10，最大溢出20

## 扩展建议

1. **水平扩展**：增加Worker副本数量
2. **负载均衡**：使用Nginx作为API负载均衡
3. **监控告警**：集成Prometheus + Grafana
4. **日志分析**：使用ELK Stack
5. **分布式追踪**：使用Jaeger或Zipkin

## 安全建议

1. 修改默认密码（数据库、API密钥）
2. 使用HTTPS（配置SSL证书）
3. 限制访问IP（防火墙）
4. 定期更新依赖
5. 备份数据库
6. 监控异常访问
