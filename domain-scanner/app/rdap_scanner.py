"""
RDAP扫描引擎 - 查询域名注册状态

核心功能：
1. 从IANA获取RDAP bootstrap信息（缓存24小时）
2. 根据TLD找到对应的RDAP服务器
3. 并发查询域名状态（全局50，单服务器5）
4. 指数退避重试机制
5. 结果缓存（30分钟）
"""
import asyncio
import aiohttp
import json
import time
from typing import Dict, List, Optional, Set, Tuple
from dataclasses import dataclass
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class DomainStatus(Enum):
    """域名状态"""
    AVAILABLE = "available"      # 404 - 可注册
    REGISTERED = "registered"    # 200 - 已注册
    UNKNOWN = "unknown"          # 超时/429/5xx - 未知


@dataclass
class ScanResult:
    """扫描结果"""
    domain: str
    status: DomainStatus
    error: Optional[str] = None
    rdap_server: Optional[str] = None
    response_time: float = 0.0


class RDAPBootstrapCache:
    """RDAP bootstrap缓存（从IANA获取）"""

    IANA_BOOTSTRAP_URL = "https://data.iana.org/rdap/dns.json"
    CACHE_TTL = 86400  # 24小时

    def __init__(self):
        self._cache: Dict[str, str] = {}  # tld -> rdap_server
        self._last_update = 0
        self._lock = asyncio.Lock()

    async def get_rdap_server(self, tld: str, session: aiohttp.ClientSession) -> Optional[str]:
        """获取TLD对应的RDAP服务器"""
        async with self._lock:
            # 检查缓存是否过期
            if time.time() - self._last_update > self.CACHE_TTL or not self._cache:
                await self._update_bootstrap(session)

            return self._cache.get(tld)

    async def _update_bootstrap(self, session: aiohttp.ClientSession):
        """从IANA更新bootstrap信息"""
        try:
            logger.info("从IANA更新RDAP bootstrap信息...")
            async with session.get(self.IANA_BOOTSTRAP_URL, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                resp.raise_for_status()
                data = await resp.json()

                # 解析RDAP服务器映射
                self._cache.clear()
                for entry in data.get("services", []):
                    tlds = entry[0]  # TLD列表
                    servers = entry[1]  # RDAP服务器列表

                    if servers:
                        rdap_server = servers[0]  # 使用第一个服务器
                        for tld in tlds:
                            self._cache[tld] = rdap_server

                self._last_update = time.time()
                logger.info(f"RDAP bootstrap更新完成，共{len(self._cache)}个TLD")

        except Exception as e:
            logger.error(f"更新RDAP bootstrap失败: {e}")
            # 如果更新失败且缓存为空，使用默认值
            if not self._cache:
                self._cache = {
                    "com": "https://rdap.verisign.com/com/v1/",
                    "net": "https://rdap.verisign.com/net/v1/",
                    "org": "https://rdap.publicinterestregistry.org/",
                    "cn": "https://rdap.cnnic.cn/",
                }


class WhoisBootstrapCache:
    """WHOIS服务器缓存（优先内置映射，缺失则查IANA）"""

    IANA_WHOIS_HOST = "whois.iana.org"
    CACHE_TTL = 86400  # 24小时
    STATIC_MAP = {
        "com": "whois.verisign-grs.com",
        "net": "whois.verisign-grs.com",
        "org": "whois.pir.org",
        "cn": "whois.cnnic.cn",
        "io": "whois.nic.io",
        "cc": "ccwhois.verisign-grs.com",
        "me": "whois.nic.me",
        "co": "whois.nic.co",
    }

    def __init__(self):
        self._cache: Dict[str, Tuple[str, float]] = {}
        self._lock = asyncio.Lock()

    async def get_whois_server(self, tld: str, query_fn) -> Optional[str]:
        tld = tld.lower()
        if tld in self.STATIC_MAP:
            return self.STATIC_MAP[tld]

        async with self._lock:
            cached = self._cache.get(tld)
            if cached and time.time() - cached[1] < self.CACHE_TTL:
                return cached[0]

            server = await self._query_iana(tld, query_fn)
            if server:
                self._cache[tld] = (server, time.time())
            return server

    async def _query_iana(self, tld: str, query_fn) -> Optional[str]:
        try:
            response = await query_fn(self.IANA_WHOIS_HOST, tld)
        except Exception:
            return None

        for line in response.splitlines():
            line = line.strip()
            if not line:
                continue
            if line.lower().startswith("refer:") or line.lower().startswith("whois:"):
                parts = line.split(":", 1)
                if len(parts) == 2:
                    return parts[1].strip()
        return None


class TokenBucketLimiter:
    """令牌桶限流器"""

    def __init__(self, rate: float, capacity: int):
        """
        Args:
            rate: 令牌生成速率（每秒）
            capacity: 桶容量
        """
        self.rate = rate
        self.capacity = capacity
        self._tokens = capacity
        self._last_update = time.time()
        self._lock = asyncio.Lock()

    async def acquire(self, tokens: int = 1):
        """获取令牌"""
        async with self._lock:
            now = time.time()
            # 补充令牌
            elapsed = now - self._last_update
            self._tokens = min(self.capacity, self._tokens + elapsed * self.rate)
            self._last_update = now

            # 检查是否有足够令牌
            if self._tokens < tokens:
                wait_time = (tokens - self._tokens) / self.rate
                await asyncio.sleep(wait_time)
                self._tokens = 0
            else:
                self._tokens -= tokens


class RDAPScanner:
    """RDAP扫描引擎"""

    def __init__(self, max_concurrent: int = 50, per_server_concurrent: int = 5, timeout: int = 10,
                 whois_max_concurrent: int = 10, whois_timeout: int = 10):
        self.max_concurrent = max_concurrent
        self.per_server_concurrent = per_server_concurrent
        self.timeout = timeout
        self.whois_timeout = whois_timeout
        self.bootstrap = RDAPBootstrapCache()
        self.whois_bootstrap = WhoisBootstrapCache()
        self._semaphores: Dict[str, asyncio.Semaphore] = {}  # rdap_server -> semaphore
        self._global_semaphore = asyncio.Semaphore(max_concurrent)
        self._whois_semaphore = asyncio.Semaphore(whois_max_concurrent)
        self._session: Optional[aiohttp.ClientSession] = None
        self._owns_session = False

    async def __aenter__(self):
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
            self._owns_session = True
        return self

    async def __aexit__(self, exc_type, exc, tb):
        await self.close()

    async def close(self):
        """关闭内部会话"""
        if self._owns_session and self._session and not self._session.closed:
            await self._session.close()
        self._session = None
        self._owns_session = False

    async def scan_domain(self, domain: str, session: Optional[aiohttp.ClientSession] = None) -> ScanResult:
        """扫描单个域名"""
        # 解析域名
        parts = domain.rsplit(".", 1)
        if len(parts) != 2:
            return ScanResult(domain=domain, status=DomainStatus.UNKNOWN, error="无效域名格式")

        domain_name, tld = parts
        owns_session = False
        if session is None:
            if self._session and not self._session.closed:
                session = self._session
            else:
                session = aiohttp.ClientSession()
                owns_session = True

        try:
            # 获取RDAP服务器
            rdap_server = await self.bootstrap.get_rdap_server(tld, session)
            if not rdap_server:
                result = ScanResult(
                    domain=domain,
                    status=DomainStatus.UNKNOWN,
                    error=f"未找到TLD {tld} 的RDAP服务器"
                )
            else:
                # 获取或创建服务器级别的信号量
                if rdap_server not in self._semaphores:
                    self._semaphores[rdap_server] = asyncio.Semaphore(self.per_server_concurrent)

                # 扫描（带重试）
                result = await self._scan_with_retry(domain, rdap_server, session)

            # 二次确认：对未知和可注册状态做WHOIS兜底
            if result.status in (DomainStatus.UNKNOWN, DomainStatus.AVAILABLE):
                fallback_status, fallback_error = await self._confirm_with_whois(domain, tld)
                if fallback_status in (DomainStatus.REGISTERED, DomainStatus.AVAILABLE):
                    if fallback_status != result.status:
                        logger.info(f"{domain}: WHOIS修正状态 {result.status.value} -> {fallback_status.value}")
                    result.status = fallback_status
                    result.error = None if fallback_status != DomainStatus.UNKNOWN else result.error
                elif fallback_error and result.status == DomainStatus.UNKNOWN:
                    result.error = f"{result.error or ''}; whois: {fallback_error}".strip("; ").strip()

            return result
        finally:
            if owns_session:
                await session.close()

    async def _scan_with_retry(self, domain: str, rdap_server: str, session: aiohttp.ClientSession, max_retries: int = 3) -> ScanResult:
        """带重试的扫描"""
        base_url = f"{rdap_server.rstrip('/')}/domain/{domain}"
        last_error = None

        for attempt in range(max_retries):
            try:
                async with self._global_semaphore, self._semaphores[rdap_server]:
                    start_time = time.time()
                    async with session.get(
                        base_url,
                        timeout=aiohttp.ClientTimeout(total=self.timeout)
                    ) as resp:
                        response_time = time.time() - start_time

                        # 200 - 已注册
                        if resp.status == 200:
                            return ScanResult(
                                domain=domain,
                                status=DomainStatus.REGISTERED,
                                rdap_server=rdap_server,
                                response_time=response_time
                            )

                        # 404 - 可注册
                        elif resp.status == 404:
                            return ScanResult(
                                domain=domain,
                                status=DomainStatus.AVAILABLE,
                                rdap_server=rdap_server,
                                response_time=response_time
                            )

                        # 429 - 限流，需要重试
                        elif resp.status == 429:
                            last_error = f"限流 (429), 尝试 {attempt + 1}/{max_retries}"
                            logger.warning(f"{domain}: {last_error}")
                            await asyncio.sleep(2 ** attempt)  # 指数退避
                            continue

                        # 5xx - 服务器错误
                        elif resp.status >= 500:
                            last_error = f"服务器错误 ({resp.status}), 尝试 {attempt + 1}/{max_retries}"
                            logger.warning(f"{domain}: {last_error}")
                            await asyncio.sleep(2 ** attempt)
                            continue

                        # 其他状态码
                        else:
                            return ScanResult(
                                domain=domain,
                                status=DomainStatus.UNKNOWN,
                                error=f"未知状态码: {resp.status}",
                                rdap_server=rdap_server
                            )

            except asyncio.TimeoutError:
                last_error = f"超时, 尝试 {attempt + 1}/{max_retries}"
                logger.warning(f"{domain}: {last_error}")
                await asyncio.sleep(2 ** attempt)

            except aiohttp.ClientError as e:
                last_error = f"网络错误: {str(e)}, 尝试 {attempt + 1}/{max_retries}"
                logger.warning(f"{domain}: {last_error}")
                await asyncio.sleep(2 ** attempt)

        # 所有重试都失败
        return ScanResult(
            domain=domain,
            status=DomainStatus.UNKNOWN,
            error=last_error or "扫描失败",
            rdap_server=rdap_server
        )

    async def scan_batch(self, domains: List[str]) -> List[ScanResult]:
        """批量扫描域名"""
        if self._session and not self._session.closed:
            return await self._scan_batch_with_session(domains, self._session)

        async with aiohttp.ClientSession() as session:
            return await self._scan_batch_with_session(domains, session)

    async def _scan_batch_with_session(self, domains: List[str], session: aiohttp.ClientSession) -> List[ScanResult]:
        tasks = [self.scan_domain(domain, session=session) for domain in domains]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # 处理异常
        final_results = []
        for domain, result in zip(domains, results):
            if isinstance(result, Exception):
                final_results.append(ScanResult(
                    domain=domain,
                    status=DomainStatus.UNKNOWN,
                    error=str(result)
                ))
            else:
                final_results.append(result)

        return final_results

    async def _confirm_with_whois(self, domain: str, tld: str) -> Tuple[DomainStatus, Optional[str]]:
        whois_server = await self.whois_bootstrap.get_whois_server(tld, self._raw_whois_query)
        if not whois_server:
            return DomainStatus.UNKNOWN, "未找到WHOIS服务器"

        async with self._whois_semaphore:
            try:
                response = await self._raw_whois_query(whois_server, domain)
            except Exception as e:
                return DomainStatus.UNKNOWN, str(e)

        status = self._parse_whois_status(response)
        if status == DomainStatus.UNKNOWN:
            return status, "WHOIS响应无法判定"
        return status, None

    async def _raw_whois_query(self, host: str, query: str) -> str:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, 43),
            timeout=self.whois_timeout
        )
        writer.write((query + "\r\n").encode("ascii", errors="ignore"))
        await writer.drain()

        chunks: List[bytes] = []
        deadline = time.monotonic() + self.whois_timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                data = await asyncio.wait_for(reader.read(4096), timeout=remaining)
            except asyncio.TimeoutError:
                break
            if not data:
                break
            chunks.append(data)

        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass

        return b"".join(chunks).decode("utf-8", errors="ignore")

    def _parse_whois_status(self, response: str) -> DomainStatus:
        if not response:
            return DomainStatus.UNKNOWN

        text = response.lower()
        available_markers = [
            "no match for",
            "not found",
            "no data found",
            "no entries found",
            "no such domain",
            "no matching",
            "domain not found",
            "status: free",
            "object does not exist",
            "the queried object does not exist",
            "is free",
        ]
        registered_markers = [
            "domain name:",
            "registry domain id",
            "registrar:",
            "name server:",
            "registrant",
            "sponsoring registrar",
            "registration time",
            "created on",
        ]

        if any(marker in text for marker in registered_markers):
            return DomainStatus.REGISTERED
        if any(marker in text for marker in available_markers):
            return DomainStatus.AVAILABLE
        return DomainStatus.UNKNOWN


# 测试代码
if __name__ == "__main__":
    async def test():
        scanner = RDAPScanner(max_concurrent=10, per_server_concurrent=2, timeout=5)

        # 测试单个域名
        print("测试单个域名:")
        result = await scanner.scan_domain("google.com")
        print(f"{result.domain}: {result.status.value}")

        # 测试批量
        print("\n测试批量扫描:")
        domains = ["google.com", "nonexistentdomain12345.com", "github.com"]
        results = await scanner.scan_batch(domains)
        for r in results:
            print(f"{r.domain}: {r.status.value} ({r.response_time:.2f}s)")

    asyncio.run(test())
