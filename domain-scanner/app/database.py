"""
数据库连接和会话管理
"""
from sqlalchemy import create_engine, text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from app.config import settings

# 创建数据库引擎
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    echo=settings.environment == "development"
)

# 创建会话工厂
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# 创建基类
Base = declarative_base()


def get_db():
    """获取数据库会话（依赖注入用）"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_schema():
    """确保必要字段存在（简单运行时补齐）"""
    with engine.begin() as conn:
        conn.execute(
            text(
                "ALTER TABLE scan_tasks "
                "ADD COLUMN IF NOT EXISTS cache_hit_count INTEGER NOT NULL DEFAULT 0"
            )
        )
