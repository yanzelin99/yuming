"""
FastAPI后端API - 域名扫描系统
"""
import uuid
import asyncio
from typing import List, Optional
from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from starlette.middleware.cors import CORSMiddleware
import logging
import json
import time

from app.database import get_db, engine, SessionLocal, ensure_schema
from app.models import Base, ScanTask, ScanResult, TaskStatus, DomainCache
from app.schemas import ScanTaskCreate, ScanTaskResponse, ScanResultResponse, DomainCacheResponse
from app.tasks import scan_task, pause_task, resume_task
from app.domain_generator import validate_domain_pattern, compute_total_target
from app.config import settings

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# 创建数据库表
Base.metadata.create_all(bind=engine)
ensure_schema()

# 创建FastAPI应用
app = FastAPI(
    title="域名扫描系统",
    description="按模式生成域名并扫描可注册状态",
    version="1.0.0"
)

# CORS配置
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# 健康检查
@app.get("/health")
def health_check():
    """健康检查接口"""
    return {"status": "ok", "service": "domain-scanner"}


# 创建扫描任务
@app.post("/scan/pattern", response_model=ScanTaskResponse)
def create_scan_task(task_data: ScanTaskCreate, db: Session = Depends(get_db)):
    """
    创建扫描任务

    参数:
    - length: 域名总长度
    - prefix: 前缀（可选）
    - suffix: 后缀（可选）
    - tlds: TLD列表，如["com", "cn"]
    - max_to_scan: 最大扫描数量（可选）
    - start_cursor: 起始cursor（用于断点续扫）
    """
    task_id = str(uuid.uuid4())

    # 创建任务记录
    pattern = validate_domain_pattern(task_data.length, task_data.prefix, task_data.suffix, task_data.tlds)
    total_target = compute_total_target(
        pattern,
        start_cursor=task_data.start_cursor or 0,
        max_to_scan=task_data.max_to_scan
    )
    task = ScanTask(
        task_id=task_id,
        length=task_data.length,
        prefix=task_data.prefix,
        suffix=task_data.suffix,
        tlds=task_data.tlds,
        max_to_scan=task_data.max_to_scan,
        cursor=task_data.start_cursor,
        total_generated=total_target,
        cache_hit_count=0,
        status=TaskStatus.PENDING.value
    )

    db.add(task)
    db.commit()
    db.refresh(task)

    # 异步启动扫描任务
    scan_task.delay(
        task_id=task_id,
        length=task_data.length,
        prefix=task_data.prefix,
        suffix=task_data.suffix,
        tlds=task_data.tlds,
        max_to_scan=task_data.max_to_scan,
        start_cursor=task_data.start_cursor
    )

    logger.info(f"创建扫描任务: {task_id}")
    return task


# 获取任务进度
@app.get("/scan/{task_id}", response_model=ScanTaskResponse)
def get_scan_task(task_id: str, db: Session = Depends(get_db)):
    """获取扫描任务进度"""
    task = db.query(ScanTask).filter(ScanTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    return task


# SSE推送进度
@app.get("/scan/{task_id}/stream")
def stream_scan_progress(task_id: str):
    """使用SSE推送扫描进度"""

    async def event_generator():
        while True:
            db = SessionLocal()
            try:
                task = db.query(ScanTask).filter(ScanTask.task_id == task_id).first()
                if not task:
                    yield f"data: {json.dumps({'error': '任务不存在'})}\n\n"
                    break

                # 发送进度数据
                data = {
                    "task_id": task.task_id,
                    "cursor": task.cursor,
                    "total_generated": task.total_generated,
                    "total_target": task.total_generated,
                    "total_scanned": task.total_scanned,
                    "available_count": task.available_count,
                    "registered_count": task.registered_count,
                    "unknown_count": task.unknown_count,
                    "cache_hit_count": task.cache_hit_count,
                    "status": task.status,
                    "timestamp": time.time()
                }
                status = task.status
            finally:
                db.close()

            yield f"data: {json.dumps(data)}\n\n"

            # 如果任务完成或失败，停止推送
            if status in [TaskStatus.COMPLETED.value, TaskStatus.FAILED.value, TaskStatus.PAUSED.value]:
                break

            # 等待1秒后再次查询
            await asyncio.sleep(1)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


# 获取扫描结果
@app.get("/scan/{task_id}/results", response_model=List[ScanResultResponse])
def get_scan_results(
    task_id: str,
    status: Optional[str] = Query(None, description="过滤状态: available/registered/unknown"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db)
):
    """获取扫描结果（分页）"""
    # 验证任务是否存在
    task = db.query(ScanTask).filter(ScanTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    # 构建查询
    query = db.query(ScanResult).filter(ScanResult.task_id == task_id)

    # 状态过滤
    if status:
        query = query.filter(ScanResult.status == status)

    # 分页
    results = query.order_by(ScanResult.id.desc()).offset(offset).limit(limit).all()

    return results


# 获取域名缓存
@app.get("/cache/domains", response_model=List[DomainCacheResponse])
def list_domain_cache(
    status: Optional[str] = Query(None, description="过滤状态: available/registered/unknown"),
    q: Optional[str] = Query(None, description="域名模糊搜索"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db)
):
    """获取域名缓存数据（分页）"""
    query = db.query(DomainCache)
    if status:
        query = query.filter(DomainCache.status == status)
    if q:
        query = query.filter(DomainCache.domain.ilike(f"%{q}%"))

    results = query.order_by(DomainCache.checked_at.desc()).offset(offset).limit(limit).all()
    return results


# 导出CSV
@app.get("/scan/{task_id}/export.csv")
def export_scan_results(task_id: str, db: Session = Depends(get_db)):
    """导出扫描结果为CSV"""
    # 验证任务是否存在
    task = db.query(ScanTask).filter(ScanTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    # 获取所有结果
    results = db.query(ScanResult).filter(ScanResult.task_id == task_id).all()

    # 生成CSV
    csv_content = "domain,tld,status,error_message,rdap_server,response_time,scanned_at\n"
    for r in results:
        csv_content += f"{r.domain},{r.tld},{r.status},{r.error_message or ''},{r.rdap_server or ''},{r.response_time or ''},{r.scanned_at}\n"

    return StreamingResponse(
        iter([csv_content]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=scan_results_{task_id}.csv"}
    )


# 暂停任务
@app.post("/scan/{task_id}/pause")
def pause_scan_task(task_id: str, db: Session = Depends(get_db)):
    """暂停扫描任务"""
    task = db.query(ScanTask).filter(ScanTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    if task.status != TaskStatus.RUNNING.value:
        raise HTTPException(status_code=400, detail="任务未在运行中")

    # 异步暂停任务
    pause_task.delay(task_id)

    return {"message": "暂停请求已发送", "task_id": task_id}


# 恢复任务
@app.post("/scan/{task_id}/resume")
def resume_scan_task(task_id: str, db: Session = Depends(get_db)):
    """恢复扫描任务"""
    task = db.query(ScanTask).filter(ScanTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    if task.status != TaskStatus.PAUSED.value:
        raise HTTPException(status_code=400, detail="任务未暂停")

    # 异步恢复任务
    resume_task.delay(task_id)

    return {"message": "恢复请求已发送", "task_id": task_id}


# 删除任务
@app.delete("/scan/{task_id}")
def delete_scan_task(task_id: str, db: Session = Depends(get_db)):
    """删除扫描任务"""
    task = db.query(ScanTask).filter(ScanTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    # 删除任务和结果
    db.query(ScanResult).filter(ScanResult.task_id == task_id).delete()
    db.delete(task)
    db.commit()

    return {"message": "任务已删除", "task_id": task_id}


# 获取所有任务列表
@app.get("/scan", response_model=List[ScanTaskResponse])
def list_scan_tasks(
    status: Optional[str] = Query(None, description="过滤状态"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db)
):
    """获取扫描任务列表"""
    query = db.query(ScanTask)

    if status:
        query = query.filter(ScanTask.status == status)

    tasks = query.order_by(ScanTask.created_at.desc()).offset(offset).limit(limit).all()
    return tasks


# 前端页面
@app.get("/", response_class=HTMLResponse)
async def get_frontend():
    """返回前端页面"""
    with open("/app/frontend/index.html", "r", encoding="utf-8") as f:
        return f.read()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.environment == "development"
    )
