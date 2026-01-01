# MOYAN Memory API - Docker 部署指南

本指南详细说明如何使用 Docker 部署 MOYAN Memory API 服务。

## 目录

1. [快速开始](#快速开始)
2. [系统要求](#系统要求)
3. [环境配置](#环境配置)
4. [部署模式](#部署模式)
5. [常用命令](#常用命令)
6. [生产部署](#生产部署)
7. [故障排查](#故障排查)
8. [备份与恢复](#备份与恢复)

---

## 快速开始

### 1. 配置环境变量

```bash
# 复制环境变量模板
cp docker/env.example .env

# 编辑 .env 文件，填入你的配置
# 至少需要配置：NEO4J_PASSWORD 和一个 LLM API Key
```

### 2. 启动服务

```bash
# 开发模式（带热重载）
docker-compose up -d

# 生产模式
docker-compose -f docker-compose.yml up -d

# 查看日志
docker-compose logs -f memory-api
```

### 3. 验证服务

```bash
# 健康检查 - Memory API
curl http://localhost:8000/health

# 健康检查 - Memorization Agent
curl http://localhost:8081/health

# 测试写入
curl -X POST http://localhost:8000/write \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: test" \
  -d '{"entries": [{"kind": "semantic", "modality": "text", "contents": ["测试记忆"]}]}'
```

### 4. 视频处理（Ingest Pipeline）

```bash
# 提交视频处理任务
curl -X POST http://localhost:8081/ingest \
  -H 'Content-Type: application/json' \
  -d '{
    "path": "demo/data/Jian.mp4",
    "tenant_id": "test_tenant",
    "run_id": "Jian.mp4",
    "user_ids": ["subject_1"],
    "memory_domain": "general"
  }'

# 查询任务状态
curl http://localhost:8081/ingest/Jian.mp4/status
```

---

## 系统要求

### 最低配置（开发环境）

| 组件 | 要求 |
|------|------|
| CPU | 4 cores |
| RAM | 16 GB |
| 磁盘 | 50 GB SSD |
| GPU | 可选（无 GPU 将使用 CPU 推理） |

### 推荐配置（生产环境）

| 组件 | 要求 |
|------|------|
| CPU | 8+ cores |
| RAM | 32+ GB |
| 磁盘 | 200+ GB NVMe SSD |
| GPU | NVIDIA GPU with 8GB+ VRAM (RTX 3060+) |

### 软件依赖

```bash
# Docker Engine 24.0+
docker --version

# Docker Compose v2
docker compose version

# NVIDIA Container Toolkit (GPU 支持)
nvidia-container-cli --version
```

### 安装 NVIDIA Container Toolkit

```bash
# Ubuntu/Debian
curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list | \
  sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' | \
  sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list
sudo apt-get update
sudo apt-get install -y nvidia-container-toolkit
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker

# 验证
docker run --rm --gpus all nvidia/cuda:12.1-runtime-ubuntu22.04 nvidia-smi
```

---

## 环境配置

### 必需配置

| 变量 | 说明 | 示例 |
|------|------|------|
| `NEO4J_PASSWORD` | Neo4j 数据库密码 | `your_secure_password` |
| `OPENROUTER_API_KEY` | OpenRouter API 密钥（主要 LLM 提供商） | `sk-or-...` |

> **关于 OpenRouter**: 项目使用 [OpenRouter](https://openrouter.ai/) 作为主要 LLM 提供商，支持通过单一 API 访问 Gemini、GPT-4、Claude、Qwen 等多种模型。

### 可选配置

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `LLM_PROVIDER` | LLM 提供商选择 | `openrouter` |
| `NEO4J_USER` | Neo4j 用户名 | `neo4j` |
| `QDRANT_API_KEY` | Qdrant API 密钥 | 空 |
| `OPENAI_API_KEY` | OpenAI API（备用） | 空 |
| `GOOGLE_API_KEY` | Google Gemini API（备用） | 空 |
| `ZHIPUAI_API_KEY` | 智谱 AI API（备用） | 空 |
| `DASHSCOPE_API_KEY` | 阿里 Qwen API（备用） | 空 |
| `MEMORY_AUTH_ENABLED` | 启用认证 | `false` |
| `MEMORY_SIGNING_REQUIRED` | 启用请求签名 | `false` |

---

## 部署模式

### 模式 1：完整栈（推荐）

包含 API + Qdrant + Neo4j，一键启动：

```bash
docker-compose up -d
```

架构图：

```
┌────────────────────────────────────────────────────────────────────────┐
│                         Docker Network (moyan-network)                 │
│                                                                        │
│  ┌──────────────────┐      ┌──────────────────┐                       │
│  │   Memory API     │◄─────│ Memorization     │                       │
│  │   :8000 (GPU)    │      │ Agent :8081 (GPU)│                       │
│  │                  │      │                  │                       │
│  │ • /search        │      │ • /ingest        │                       │
│  │ • /write         │      │ • /ingest/{id}   │                       │
│  │ • /graph/v0/*    │      │   /status        │                       │
│  └────────┬─────────┘      └──────────────────┘                       │
│           │                                                            │
│           ▼                                                            │
│  ┌─────────────────┐       ┌─────────────────┐                        │
│  │     Qdrant      │       │     Neo4j       │                        │
│  │   :6333/:6334   │       │   :7687/:7474   │                        │
│  │   (Vector DB)   │       │   (Graph DB)    │                        │
│  └────────┬────────┘       └────────┬────────┘                        │
│           │                         │                                  │
└───────────┼─────────────────────────┼──────────────────────────────────┘
            ▼                         ▼
     [qdrant_data]              [neo4j_data]
     (Docker Volume)            (Docker Volume)
```

**服务职责说明**：

| 服务 | 端口 | 职责 |
|------|------|------|
| Memory API | 8000 | 统一检索/写入/图查询 API |
| Memorization Agent | 8081 | 视频/媒体处理管线（ASR、VLM、知识抽取） |
| Qdrant | 6333 | 向量数据库（语义检索） |
| Neo4j | 7687 | 图数据库（实体/事件/关系） |

### 模式 2：仅 API（连接外部数据库）

如果你已有 Qdrant 和 Neo4j 实例：

```bash
# 在 .env 中配置外部数据库地址
QDRANT_HOST=your-qdrant-host.com
QDRANT_PORT=6333
NEO4J_URI=bolt://your-neo4j-host.com:7687

# 仅启动 API 服务
docker-compose up -d memory-api
```

---

## 常用命令

### 服务管理

```bash
# 启动所有服务
docker-compose up -d

# 停止所有服务（保留数据）
docker-compose down

# 停止并删除所有数据（危险！）
docker-compose down -v

# 重启单个服务
docker-compose restart memory-api

# 查看服务状态
docker-compose ps
```

### 日志查看

```bash
# 查看所有日志
docker-compose logs -f

# 只看 API 日志
docker-compose logs -f memory-api

# 查看最近 100 行
docker-compose logs --tail=100 memory-api
```

### 镜像管理

```bash
# 构建镜像
docker-compose build

# 强制重新构建（不使用缓存）
docker-compose build --no-cache

# 拉取最新基础镜像
docker-compose pull
```

### 进入容器调试

```bash
# 进入 API 容器
docker-compose exec memory-api bash

# 进入 Neo4j 容器
docker-compose exec neo4j bash

# 执行单次命令
docker-compose exec memory-api python -c "import torch; print(torch.cuda.is_available())"
```

---

## 生产部署

### 生产环境 Checklist

- [ ] 使用强密码（`NEO4J_PASSWORD`）
- [ ] 启用认证（`MEMORY_AUTH_ENABLED=true`）
- [ ] 配置 HTTPS 反向代理（Nginx/Traefik）
- [ ] 设置日志轮转
- [ ] 配置监控告警
- [ ] 设置自动备份
- [ ] 测试恢复流程

### 添加 HTTPS（Nginx 示例）

创建 `docker/nginx.conf`：

```nginx
server {
    listen 443 ssl http2;
    server_name your-domain.com;

    ssl_certificate /etc/nginx/ssl/cert.pem;
    ssl_certificate_key /etc/nginx/ssl/key.pem;

    location / {
        proxy_pass http://memory-api:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        
        # WebSocket support (if needed)
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }
}
```

### 资源调优

根据你的服务器配置，调整 `docker-compose.yml` 中的资源限制：

```yaml
deploy:
  resources:
    limits:
      cpus: '8'      # 调整为你的 CPU 核心数
      memory: 16G    # 调整为可用内存的 60-70%
    reservations:
      memory: 8G
```

---

## 故障排查

### 常见问题

#### 1. GPU 不可用

```bash
# 检查 GPU 是否被 Docker 识别
docker run --rm --gpus all nvidia/cuda:12.1-runtime-ubuntu22.04 nvidia-smi

# 如果失败，重新配置 nvidia-ctk
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker
```

#### 2. 服务启动失败

```bash
# 查看详细错误日志
docker-compose logs --tail=200 memory-api

# 检查容器状态
docker-compose ps -a

# 检查资源使用
docker stats
```

#### 3. 数据库连接失败

```bash
# 检查网络连通性
docker-compose exec memory-api curl http://qdrant:6333/healthz
docker-compose exec memory-api curl http://neo4j:7474

# 检查 Neo4j 日志
docker-compose logs neo4j
```

#### 4. 内存不足

```bash
# 降低资源限制
# 编辑 docker-compose.yml 或使用 override

# 检查内存使用
docker stats --format "table {{.Name}}\t{{.MemUsage}}\t{{.MemPerc}}"
```

---

## 备份与恢复

### 手动备份

```bash
# 创建备份目录
mkdir -p backups/$(date +%Y%m%d)

# 备份 Qdrant 数据
docker run --rm -v moyan_qdrant_data:/data -v $(pwd)/backups:/backup \
  alpine tar czf /backup/$(date +%Y%m%d)/qdrant_backup.tar.gz -C /data .

# 备份 Neo4j 数据
docker-compose exec neo4j neo4j-admin database dump neo4j --to-path=/backups
docker cp moyan-neo4j:/backups/neo4j.dump backups/$(date +%Y%m%d)/

# 或使用卷备份
docker run --rm -v moyan_neo4j_data:/data -v $(pwd)/backups:/backup \
  alpine tar czf /backup/$(date +%Y%m%d)/neo4j_backup.tar.gz -C /data .
```

### 自动备份（Cron）

```bash
# 添加到 crontab
0 3 * * * /path/to/your/project/docker/backup.sh >> /var/log/moyan-backup.log 2>&1
```

### 恢复数据

```bash
# 停止服务
docker-compose down

# 恢复 Qdrant
docker run --rm -v moyan_qdrant_data:/data -v $(pwd)/backups/20240101:/backup \
  alpine sh -c "rm -rf /data/* && tar xzf /backup/qdrant_backup.tar.gz -C /data"

# 恢复 Neo4j
docker run --rm -v moyan_neo4j_data:/data -v $(pwd)/backups/20240101:/backup \
  alpine sh -c "rm -rf /data/* && tar xzf /backup/neo4j_backup.tar.gz -C /data"

# 重启服务
docker-compose up -d
```

---

## 联系与支持

- 📖 API 文档：`开发者API 说明文档.md`
- 📖 SDK 文档：`SDK使用说明.md`
- 🐛 问题反馈：请提交 Issue

