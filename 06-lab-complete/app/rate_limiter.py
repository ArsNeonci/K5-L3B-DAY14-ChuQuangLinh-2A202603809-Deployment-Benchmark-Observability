"""
Rate limiting (tiêu chí 7).
"""
import secrets
import time
from collections import defaultdict, deque
from fastapi import HTTPException
from app.config import settings
from app.redis_client import r

_fallback_windows: dict[str, deque] = defaultdict(deque)
WINDOW_SECONDS = 60


def check_rate_limit(key: str) -> None:
    now = time.time()
    window_start = now - WINDOW_SECONDS
    limit = settings.rate_limit_per_minute
    redis_key = f"ratelimit:{key}"

    try:
        pipe = r.pipeline()
        pipe.zremrangebyscore(redis_key, "-inf", window_start)
        pipe.zcard(redis_key)
        _, current_count = pipe.execute()

        if current_count >= limit:
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded. Try again later.",
                headers={"Retry-After": str(WINDOW_SECONDS)},
            )

        member = f"{now:.6f}:{secrets.token_hex(4)}"
        write_pipe = r.pipeline()
        write_pipe.zadd(redis_key, {member: now})
        write_pipe.expire(redis_key, WINDOW_SECONDS)
        write_pipe.execute()
    except HTTPException:
        raise
    except Exception:
        # Fallback in-memory chỉ khi không có Redis
        win = _fallback_windows[key]
        while win and win[0] < window_start:
            win.popleft()
        if len(win) >= limit:
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded. Try again later.",
                headers={"Retry-After": str(WINDOW_SECONDS)},
            )
        win.append(now)
