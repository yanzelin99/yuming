#!/bin/bash

# 域名扫描系统快速启动脚本
# 适用于 Ubuntu 24.04 LTS

set -e

echo "========================================="
echo "  域名扫描系统 - 快速启动脚本"
echo "========================================="
echo ""

# 检查Docker是否安装
if ! command -v docker &> /dev/null; then
    echo "❌ Docker未安装，正在安装Docker..."
    curl -fsSL https://get.docker.com -o get-docker.sh
    sudo sh get-docker.sh
    sudo usermod -aG docker $USER
    echo "✅ Docker安装完成，请重新登录后再次运行此脚本"
    exit 0
fi

# 检查Docker Compose是否安装
if ! command -v docker-compose &> /dev/null; then
    echo "❌ Docker Compose未安装，正在安装..."
    sudo curl -L "https://github.com/docker/compose/releases/latest/download/docker-compose-$(uname -s)-$(uname -m)" -o /usr/local/bin/docker-compose
    sudo chmod +x /usr/local/bin/docker-compose
    echo "✅ Docker Compose安装完成"
fi

# 检查.env文件
if [ ! -f .env ]; then
    echo "⚠️  .env文件不存在，正在创建..."
    cp .env.example .env
    echo "✅ .env文件已创建"
    echo "⚠️  请编辑.env文件修改数据库密码等配置"
    echo "   nano .env"
    echo ""
    read -p "按Enter继续（建议先修改.env文件）..."
fi

# 停止现有服务
echo "🛑 停止现有服务..."
docker-compose down 2>/dev/null || true

# 构建并启动服务
echo "🏗️  构建Docker镜像..."
docker-compose build

echo "🚀 启动服务..."
docker-compose up -d

# 等待服务启动
echo "⏳ 等待服务启动..."
sleep 10

# 检查服务状态
echo "📊 检查服务状态..."
docker-compose ps

# 测试健康检查
echo "🔍 测试健康检查..."
if curl -s http://localhost:18080/health > /dev/null; then
    echo "✅ 服务启动成功！"
else
    echo "❌ 服务启动失败，请查看日志："
    echo "   docker-compose logs"
    exit 1
fi

echo ""
echo "========================================="
echo "  🎉 部署完成！"
echo "========================================="
echo ""
echo "📍 访问地址："
echo "   前端页面: http://localhost:18080"
echo "   API文档:  http://localhost:18080/docs"
echo ""
echo "📝 常用命令："
echo "   查看日志: docker-compose logs -f"
echo "   停止服务: docker-compose stop"
echo "   重启服务: docker-compose restart"
echo "   删除服务: docker-compose down"
echo ""
echo "📚 更多信息请参考 README.md 和 DEPLOY.md"
echo "========================================="