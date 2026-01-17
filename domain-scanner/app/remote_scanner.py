"""
远程扫描服务 - 仅负责查询并返回结果
"""
from typing import List, Optional
import logging
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from app.config import settings
from app.rdap_scanner import RDAPScanner, DomainStatus

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Remote Domain Scanner",
    description="远程扫描服务，仅提供查询能力",
    version="1.0.0"
)


class RemoteScanRequest(BaseModel):
    domains: List[str] = Field(..., min_items=1, max_items=500)


class RemoteScanResult(BaseModel):
    domain: str
    status: str
    error: Optional[str] = None
    rdap_server: Optional[str] = None
    response_time: Optional[float] = None


class RemoteScanResponse(BaseModel):
    results: List[RemoteScanResult]


def _verify_token(request: Request):
    if settings.remote_scan_token:
        token = request.headers.get("X-Scanner-Token", "")
        if token != settings.remote_scan_token:
            raise HTTPException(status_code=401, detail="unauthorized")


@app.get("/health")
def health_check():
    return {"status": "ok", "service": "remote-scanner"}


@app.post("/remote/scan", response_model=RemoteScanResponse)
async def remote_scan(request_body: RemoteScanRequest, request: Request):
    _verify_token(request)

    async with RDAPScanner(
        max_concurrent=settings.remote_max_concurrent,
        per_server_concurrent=settings.remote_per_server_concurrent,
        timeout=settings.rdap_timeout,
        whois_max_concurrent=settings.remote_whois_max_concurrent,
        whois_timeout=settings.remote_whois_timeout
    ) as scanner:
        results = await scanner.scan_batch(request_body.domains)

    payload: List[RemoteScanResult] = []
    for result in results:
        payload.append(RemoteScanResult(
            domain=result.domain,
            status=result.status.value if isinstance(result.status, DomainStatus) else str(result.status),
            error=result.error,
            rdap_server=result.rdap_server,
            response_time=result.response_time
        ))

    return RemoteScanResponse(results=payload)
