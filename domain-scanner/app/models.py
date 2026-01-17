"""
数据库模型定义
"""
from sqlalchemy import Column, Integer, String, DateTime, Text, Index, JSON
from sqlalchemy.sql import func
from app.database import Base
import enum


class TaskStatus(enum.Enum):
    """任务状态"""
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"


class ScanTask(Base):
    """扫描任务表"""
    __tablename__ = "scan_tasks"

    id = Column(Integer, primary_key=True, index=True)
    task_id = Column(String(36), unique=True, index=True, nullable=False)  # UUID

    # 任务配置
    length = Column(Integer, nullable=False)
    prefix = Column(String(100), default="")
    suffix = Column(String(100), default="")
    tlds = Column(JSON, nullable=False)  # ["com", "cn"]
    max_to_scan = Column(Integer, nullable=True)

    # 扫描进度
    cursor = Column(Integer, default=0, nullable=False)  # 当前扫描位置
    total_generated = Column(Integer, default=0)  # 总目标域名数
    total_scanned = Column(Integer, default=0)  # 已扫描域名数
    available_count = Column(Integer, default=0)  # 可注册域名数
    registered_count = Column(Integer, default=0)  # 已注册域名数
    unknown_count = Column(Integer, default=0)  # 未知状态数
    cache_hit_count = Column(Integer, default=0)  # 缓存命中数

    # 任务状态
    status = Column(String(20), default=TaskStatus.PENDING.value, nullable=False, index=True)
    error_message = Column(Text, nullable=True)

    # 时间戳
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # 索引
    __table_args__ = (
        Index('idx_status_created', 'status', 'created_at'),
    )

    def to_dict(self):
        """转换为字典"""
        return {
            "id": self.id,
            "task_id": self.task_id,
            "length": self.length,
            "prefix": self.prefix,
            "suffix": self.suffix,
            "tlds": self.tlds,
            "max_to_scan": self.max_to_scan,
            "cursor": self.cursor,
            "total_generated": self.total_generated,
            "total_scanned": self.total_scanned,
            "available_count": self.available_count,
            "registered_count": self.registered_count,
            "unknown_count": self.unknown_count,
            "cache_hit_count": self.cache_hit_count,
            "status": self.status,
            "error_message": self.error_message,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class ScanResult(Base):
    """扫描结果表"""
    __tablename__ = "scan_results"

    id = Column(Integer, primary_key=True, index=True)
    task_id = Column(String(36), index=True, nullable=False)  # 关联任务

    # 域名信息
    domain = Column(String(255), nullable=False, index=True)
    tld = Column(String(10), nullable=False, index=True)
    status = Column(String(20), nullable=False, index=True)  # available/registered/unknown
    error_message = Column(Text, nullable=True)

    # 扫描详情
    rdap_server = Column(String(255), nullable=True)
    response_time = Column(Integer, nullable=True)  # 毫秒

    # 时间戳
    scanned_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # 索引
    __table_args__ = (
        Index('idx_task_status', 'task_id', 'status'),
        Index('idx_domain_status', 'domain', 'status'),
    )

    def to_dict(self):
        """转换为字典"""
        return {
            "id": self.id,
            "task_id": self.task_id,
            "domain": self.domain,
            "tld": self.tld,
            "status": self.status,
            "error_message": self.error_message,
            "rdap_server": self.rdap_server,
            "response_time": self.response_time,
            "scanned_at": self.scanned_at.isoformat() if self.scanned_at else None,
        }


class DomainCache(Base):
    """域名查询缓存表（跨任务复用）"""
    __tablename__ = "domain_status_cache"

    id = Column(Integer, primary_key=True, index=True)
    domain = Column(String(255), unique=True, index=True, nullable=False)
    tld = Column(String(10), index=True, nullable=False)
    status = Column(String(20), nullable=False)
    error_message = Column(Text, nullable=True)
    rdap_server = Column(String(255), nullable=True)
    response_time = Column(Integer, nullable=True)  # 毫秒
    checked_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
