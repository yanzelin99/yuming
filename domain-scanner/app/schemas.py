"""
Pydantic schemas - 用于API请求和响应验证
"""
from pydantic import BaseModel, Field, validator
from typing import List, Optional
from datetime import datetime


class ScanTaskCreate(BaseModel):
    """创建扫描任务请求"""
    length: int = Field(..., ge=1, le=63, description="域名总长度")
    prefix: str = Field("", max_length=50, description="前缀（可选）")
    suffix: str = Field("", max_length=50, description="后缀（可选）")
    tlds: List[str] = Field(..., min_items=1, description="TLD列表，如['com', 'cn']")
    max_to_scan: Optional[int] = Field(None, ge=1, description="最大扫描数量（可选）")
    start_cursor: Optional[int] = Field(0, ge=0, description="起始cursor（用于断点续扫）")

    @validator('prefix', 'suffix')
    def validate_prefix_suffix(cls, v):
        if v and not v.isalpha():
            raise ValueError('前缀和后缀只能包含字母')
        if v and v != v.lower():
            raise ValueError('前缀和后缀只能使用小写字母')
        return v

    @validator('tlds')
    def validate_tlds(cls, v):
        for tld in v:
            if not tld.isalpha():
                raise ValueError(f'TLD "{tld}" 只能包含字母')
        return [tld.lower() for tld in v]

    @validator('length')
    def validate_length(cls, v, values):
        prefix_len = len(values.get('prefix', ''))
        suffix_len = len(values.get('suffix', ''))
        if prefix_len + suffix_len > v:
            raise ValueError('前缀+后缀长度不能超过总长度')
        return v


class ScanTaskResponse(BaseModel):
    """扫描任务响应"""
    id: int
    task_id: str
    length: int
    prefix: str
    suffix: str
    tlds: List[str]
    max_to_scan: Optional[int]
    cursor: int
    total_generated: int
    total_scanned: int
    available_count: int
    registered_count: int
    unknown_count: int
    cache_hit_count: int
    status: str
    error_message: Optional[str]
    created_at: Optional[datetime]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    updated_at: Optional[datetime]

    class Config:
        from_attributes = True


class ScanResultResponse(BaseModel):
    """扫描结果响应"""
    id: int
    task_id: str
    domain: str
    tld: str
    status: str
    error_message: Optional[str]
    rdap_server: Optional[str]
    response_time: Optional[int]
    scanned_at: Optional[datetime]

    class Config:
        from_attributes = True


class DomainCacheResponse(BaseModel):
    """域名缓存响应"""
    id: int
    domain: str
    tld: str
    status: str
    error_message: Optional[str]
    rdap_server: Optional[str]
    response_time: Optional[int]
    checked_at: Optional[datetime]

    class Config:
        from_attributes = True


class ScanProgressUpdate(BaseModel):
    """扫描进度更新（用于SSE）"""
    task_id: str
    cursor: int
    total_generated: int
    total_target: int
    total_scanned: int
    available_count: int
    registered_count: int
    unknown_count: int
    cache_hit_count: int
    status: str
    timestamp: float


class ErrorResponse(BaseModel):
    """错误响应"""
    error: str
    detail: Optional[str] = None
