"""
Cost guard (tiêu chí 8).
"""
import time
from fastapi import HTTPException
from app.config import settings
from app.redis_client import r

# Giá USD / 1K tokens (tham khảo gpt-4o-mini)
PRICE_INPUT_PER_1K = 0.00015
PRICE_OUTPUT_PER_1K = 0.0006

_fallback_cost: dict[str, float] = {}


def _budget_key() -> str:
    day = time.strftime("%Y-%m-%d")
    return f"cost:daily:{day}:{settings.agent_api_key or 'default'}"


def check_budget() -> None:
    """Gọi TRƯỚC khi gọi LLM. Hết budget → raise HTTPException(status_code=402)."""
    budget = min(settings.daily_budget_usd, settings.monthly_budget_usd)
    if budget <= 0:
        raise HTTPException(status_code=402, detail="Budget exceeded")

    key = _budget_key()
    try:
        spent = float(r.get(key) or 0.0)
    except Exception:
        spent = _fallback_cost.get(key, 0.0)

    if spent >= budget:
        raise HTTPException(
            status_code=402,
            detail={
                "error": "Budget exceeded",
                "spent_usd": round(spent, 8),
                "budget_usd": budget,
            },
        )


def record_cost(input_tokens: int, output_tokens: int) -> float:
    """Gọi SAU khi gọi LLM. Cộng chi phí của request vào tổng, trả về chi phí request."""
    cost = (input_tokens / 1000.0) * PRICE_INPUT_PER_1K + (output_tokens / 1000.0) * PRICE_OUTPUT_PER_1K
    key = _budget_key()
    try:
        r.incrbyfloat(key, cost)
        r.expire(key, 32 * 24 * 3600)
    except Exception:
        _fallback_cost[key] = _fallback_cost.get(key, 0.0) + cost
    return cost
