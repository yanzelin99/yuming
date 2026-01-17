from pydantic_settings import BaseSettings
from typing import List


class Settings(BaseSettings):
    # 数据库配置
    postgres_db: str = "domain_scanner"
    postgres_user: str = "scanner"
    postgres_password: str = "scanner_password_2024"
    postgres_host: str = "postgres"
    postgres_port: int = 5432

    @property
    def database_url(self) -> str:
        return f"postgresql://{self.postgres_user}:{self.postgres_password}@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"

    # Redis配置
    redis_host: str = "redis"
    redis_port: int = 6379
    redis_password: str = ""

    @property
    def redis_url(self) -> str:
        if self.redis_password:
            return f"redis://:{self.redis_password}@{self.redis_host}:{self.redis_port}/0"
        return f"redis://{self.redis_host}:{self.redis_port}/0"

    # Celery配置
    celery_broker_url: str = None
    celery_result_backend: str = None

    # FastAPI配置
    api_host: str = "0.0.0.0"
    api_port: int = 18080
    secret_key: str = "your-secret-key-change-in-production"
    environment: str = "production"

    # 扫描配置
    max_concurrent_scans: int = 50
    rdap_timeout: int = 10
    rdap_retry_times: int = 3
    rdap_cache_ttl: int = 86400  # 24小时
    result_cache_ttl: int = 1800  # 30分钟

    # 远程扫描配置
    remote_scan_urls: str = ""
    remote_scan_token: str = ""
    remote_scan_timeout: int = 30
    remote_max_concurrent: int = 50
    remote_per_server_concurrent: int = 5
    remote_whois_max_concurrent: int = 10
    remote_whois_timeout: int = 10

    @property
    def remote_scan_url_list(self) -> List[str]:
        return [url.strip() for url in self.remote_scan_urls.split(",") if url.strip()]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # 动态设置Celery配置
        if self.celery_broker_url is None:
            self.celery_broker_url = self.redis_url
        if self.celery_result_backend is None:
            self.celery_result_backend = self.redis_url


settings = Settings()
