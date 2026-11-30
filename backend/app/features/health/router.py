import asyncio
from typing import Any

from fastapi import APIRouter, Response

from app.config.database import ping as ping_mongo
from app.config.redis import get_redis
from app.core.response import ApiResponse

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
async def health_check(response: Response) -> ApiResponse[dict[str, Any]]:
    async def probe(check: Any) -> bool:
        try:
            return bool(await asyncio.wait_for(check(), timeout=5))
        except Exception:  # noqa: BLE001 -- health must be bounded and never expose connection details
            return False

    mongo_ok, redis_ok = await asyncio.gather(probe(ping_mongo), probe(get_redis().ping))
    if not (mongo_ok and redis_ok):
        response.status_code = 503
    return ApiResponse[dict[str, Any]].ok(
        data={
            "mongo": mongo_ok,
            "redis": redis_ok,
            "status": "ok" if mongo_ok and redis_ok else "degraded",
        }
    )
