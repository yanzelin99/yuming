"""
Celery异步任务 - 执行域名扫描
"""
import asyncio
from typing import List, Dict, Tuple
from datetime import datetime, timedelta
from contextlib import contextmanager
import httpx
from app.celery_app import celery_app
from app.database import SessionLocal, Base, engine, ensure_schema
from app.models import ScanTask, ScanResult, TaskStatus, DomainCache
from app.domain_generator import DomainGenerator, validate_domain_pattern, compute_total_target
from app.rdap_scanner import RDAPScanner, DomainStatus, ScanResult as RDAPScanResult
from app.config import settings
import logging

logger = logging.getLogger(__name__)
CACHE_TTL_HOURS = 12

Base.metadata.create_all(bind=engine)
ensure_schema()


def _estimate_start_cursor(current_cursor: int, total_scanned: int, tld_count: int) -> int:
    if tld_count <= 0:
        return 0
    processed_cursors = total_scanned // tld_count
    return max(current_cursor - processed_cursors, 0)


def _fetch_cached_domains(db, domains: List[str]) -> Dict[str, DomainCache]:
    if not domains:
        return {}
    cutoff = datetime.now() - timedelta(hours=CACHE_TTL_HOURS)
    rows = db.query(DomainCache).filter(
        DomainCache.domain.in_(domains),
        DomainCache.checked_at >= cutoff
    ).all()
    return {row.domain: row for row in rows}


async def _remote_scan_batch(client: httpx.AsyncClient, base_url: str,
                             domains: List[str]) -> Tuple[List[RDAPScanResult], set]:
    headers = {}
    if settings.remote_scan_token:
        headers["X-Scanner-Token"] = settings.remote_scan_token

    response = await client.post(
        f"{base_url.rstrip('/')}/remote/scan",
        json={"domains": domains},
        headers=headers
    )
    response.raise_for_status()
    payload = response.json()
    results = []
    seen = set()
    for item in payload.get("results", []):
        domain = item.get("domain")
        if not domain:
            continue
        seen.add(domain)
        status_value = item.get("status", DomainStatus.UNKNOWN.value)
        try:
            status = DomainStatus(status_value)
        except ValueError:
            status = DomainStatus.UNKNOWN

        results.append(RDAPScanResult(
            domain=domain,
            status=status,
            error=item.get("error"),
            rdap_server=item.get("rdap_server"),
            response_time=item.get("response_time") or 0.0
        ))

    return results, seen


async def _scan_domains(domains: List[str], scanner: RDAPScanner,
                        remote_client: httpx.AsyncClient = None) -> List[RDAPScanResult]:
    remote_urls = settings.remote_scan_url_list
    if not remote_urls or remote_client is None:
        return await scanner.scan_batch(domains)

    buckets: List[List[str]] = [[] for _ in remote_urls]
    for index, domain in enumerate(domains):
        bucket_index = index % len(remote_urls)
        buckets[bucket_index].append(domain)

    remote_tasks = []
    for url, bucket in zip(remote_urls, buckets):
        if bucket:
            remote_tasks.append((bucket, _remote_scan_batch(remote_client, url, bucket)))

    results: List[RDAPScanResult] = []
    if remote_tasks:
        task_results = await asyncio.gather(*(task for _, task in remote_tasks), return_exceptions=True)
        for (bucket, _), response in zip(remote_tasks, task_results):
            if isinstance(response, Exception):
                logger.warning(f"远程扫描失败，回退本地扫描: {response}")
                results.extend(await scanner.scan_batch(bucket))
                continue

            remote_results, seen = response
            missing = [domain for domain in bucket if domain not in seen]
            results.extend(remote_results)
            if missing:
                results.extend(await scanner.scan_batch(missing))

    return results


@contextmanager
def get_db():
    """获取数据库会话"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@celery_app.task(bind=True, name="app.tasks.scan_task")
def scan_task(self, task_id: str, length: int, prefix: str, suffix: str, tlds: List[str],
              max_to_scan: int = None, start_cursor: int = 0):
    """
    执行域名扫描任务

    Args:
        task_id: 任务ID
        length: 域名总长度
        prefix: 前缀
        suffix: 后缀
        tlds: TLD列表
        max_to_scan: 最大扫描数量
        start_cursor: 起始cursor
    """
    with get_db() as db:
        try:
            # 更新任务状态为运行中
            task = db.query(ScanTask).filter(ScanTask.task_id == task_id).first()
            if not task:
                logger.error(f"任务 {task_id} 不存在")
                return {"error": "任务不存在"}

            task.status = TaskStatus.RUNNING.value
            task.started_at = datetime.now()
            task.cursor = start_cursor
            db.commit()

            # 创建域名生成器
            pattern = validate_domain_pattern(length, prefix, suffix, tlds)
            generator = DomainGenerator(pattern)
            generator.set_cursor(start_cursor)

            # 批量扫描
            scanned_count = task.total_scanned
            tld_count = len(pattern.tlds)

            if task.total_generated == 0 or task.total_generated <= task.total_scanned:
                estimated_start = start_cursor
                if task.total_scanned and tld_count and task.total_scanned % tld_count == 0:
                    estimated_start = _estimate_start_cursor(start_cursor, task.total_scanned, tld_count)
                task.total_generated = compute_total_target(
                    pattern,
                    start_cursor=estimated_start,
                    max_to_scan=max_to_scan,
                    scanned_count=task.total_scanned
                )
                db.commit()

            async def run_scan():
                nonlocal scanned_count
                async with RDAPScanner(
                    max_concurrent=settings.max_concurrent_scans,
                    per_server_concurrent=5,
                    timeout=settings.rdap_timeout,
                    whois_max_concurrent=settings.remote_whois_max_concurrent,
                    whois_timeout=settings.remote_whois_timeout
                ) as scanner:
                    remote_client = None
                    if settings.remote_scan_url_list:
                        remote_client = httpx.AsyncClient(timeout=settings.remote_scan_timeout)
                    try:
                        for cursor, domains in generator.iterator(start_cursor=start_cursor):
                            # 检查任务是否被暂停
                            db.refresh(task)
                            if task.status == TaskStatus.PAUSED.value:
                                logger.info(f"任务 {task_id} 已暂停")
                                break

                            remaining = max_to_scan - scanned_count if max_to_scan is not None else None
                            if remaining is not None:
                                if remaining <= 0:
                                    break
                                if remaining < len(domains):
                                    domains = domains[:remaining]

                            if not domains:
                                break

                            cache_map = _fetch_cached_domains(db, domains)
                            cached_domains = [domain for domain in domains if domain in cache_map]
                            scan_domains = [domain for domain in domains if domain not in cache_map]
                            cached_count = 0

                            for domain in cached_domains:
                                cached = cache_map[domain]
                                scan_result = ScanResult(
                                    task_id=task_id,
                                    domain=domain,
                                    tld=cached.tld,
                                    status=cached.status,
                                    error_message=cached.error_message,
                                    rdap_server=cached.rdap_server,
                                    response_time=cached.response_time
                                )
                                db.add(scan_result)

                                if cached.status == DomainStatus.AVAILABLE.value:
                                    task.available_count += 1
                                elif cached.status == DomainStatus.REGISTERED.value:
                                    task.registered_count += 1
                                else:
                                    task.unknown_count += 1
                                cached_count += 1

                            if cached_count:
                                task.cache_hit_count += cached_count

                            # 批量扫描（优先远端）
                            results = await _scan_domains(scan_domains, scanner, remote_client) if scan_domains else []

                            # 保存结果
                            existing_cache = {}
                            if results:
                                rows = db.query(DomainCache).filter(DomainCache.domain.in_(scan_domains)).all()
                                for row in rows:
                                    existing_cache[row.domain] = row

                            for result in results:
                                scan_result = ScanResult(
                                    task_id=task_id,
                                    domain=result.domain,
                                    tld=result.domain.split('.')[-1],
                                    status=result.status.value,
                                    error_message=result.error,
                                    rdap_server=result.rdap_server,
                                    response_time=int(result.response_time * 1000) if result.response_time else None
                                )
                                db.add(scan_result)

                                # 更新统计
                                if result.status == DomainStatus.AVAILABLE:
                                    task.available_count += 1
                                elif result.status == DomainStatus.REGISTERED:
                                    task.registered_count += 1
                                else:
                                    task.unknown_count += 1

                                cache_row = existing_cache.get(result.domain)
                                if not cache_row:
                                    cache_row = DomainCache(
                                        domain=result.domain,
                                        tld=result.domain.split('.')[-1]
                                    )
                                    db.add(cache_row)

                                cache_row.status = result.status.value
                                cache_row.error_message = result.error
                                cache_row.rdap_server = result.rdap_server
                                cache_row.response_time = int(result.response_time * 1000) if result.response_time else None
                                cache_row.checked_at = datetime.now()

                            # 更新进度
                            next_cursor = min(cursor + 1, pattern.total_combinations)
                            task.cursor = next_cursor
                            task.total_scanned += cached_count + len(results)
                            scanned_count += cached_count + len(results)

                            db.commit()
                    finally:
                        if remote_client:
                            await remote_client.aclose()

            loop = asyncio.new_event_loop()
            try:
                asyncio.set_event_loop(loop)
                loop.run_until_complete(run_scan())
            finally:
                loop.close()

            # 标记任务完成
            db.refresh(task)
            if task.status != TaskStatus.PAUSED.value:
                task.status = TaskStatus.COMPLETED.value
                task.completed_at = datetime.now()
                db.commit()

            if task.status == TaskStatus.PAUSED.value:
                logger.info(f"任务 {task_id} 已暂停，共扫描 {task.total_scanned} 个域名")
            else:
                logger.info(f"任务 {task_id} 完成，共扫描 {task.total_scanned} 个域名")

            return {
                "task_id": task_id,
                "total_scanned": task.total_scanned,
                "available_count": task.available_count,
                "registered_count": task.registered_count,
                "unknown_count": task.unknown_count,
                "status": task.status
            }

        except Exception as e:
            logger.error(f"任务 {task_id} 执行失败: {e}", exc_info=True)

            # 更新任务状态为失败
            task = db.query(ScanTask).filter(ScanTask.task_id == task_id).first()
            if task:
                task.status = TaskStatus.FAILED.value
                task.error_message = str(e)
                task.completed_at = datetime.now()
                db.commit()

            return {"error": str(e)}


@celery_app.task(name="app.tasks.pause_task")
def pause_task(task_id: str):
    """暂停任务"""
    with get_db() as db:
        task = db.query(ScanTask).filter(ScanTask.task_id == task_id).first()
        if task and task.status == TaskStatus.RUNNING.value:
            task.status = TaskStatus.PAUSED.value
            db.commit()
            logger.info(f"任务 {task_id} 已暂停")
            return {"success": True}
        return {"success": False, "error": "任务不存在或未在运行"}


@celery_app.task(name="app.tasks.resume_task")
def resume_task(task_id: str):
    """恢复任务"""
    with get_db() as db:
        task = db.query(ScanTask).filter(ScanTask.task_id == task_id).first()
        if task and task.status == TaskStatus.PAUSED.value:
            # 重新启动扫描任务
            scan_task.delay(
                task_id=task.task_id,
                length=task.length,
                prefix=task.prefix,
                suffix=task.suffix,
                tlds=task.tlds,
                max_to_scan=task.max_to_scan,
                start_cursor=task.cursor
            )
            task.status = TaskStatus.RUNNING.value
            db.commit()
            logger.info(f"任务 {task_id} 已恢复")
            return {"success": True}
        return {"success": False, "error": "任务不存在或未暂停"}
