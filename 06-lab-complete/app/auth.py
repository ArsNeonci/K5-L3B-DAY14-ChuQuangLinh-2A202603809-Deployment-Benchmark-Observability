"""
API Key authentication (tiêu chí 6).
"""
import os
from fastapi import HTTPException, Security
from fastapi.security.api_key import APIKeyHeader
from app.config import settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def verify_api_key(api_key: str | None = Security(api_key_header)) -> str:
    """Dependency cho FastAPI — dùng trong /ask: Depends(verify_api_key)."""
    expected_key = os.getenv("AGENT_API_KEY", settings.agent_api_key)
    if not api_key or not expected_key or api_key != expected_key:
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing API key in X-API-Key header",
        )
    return api_key
