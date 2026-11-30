from typing import TypedDict
from urllib.parse import parse_qs, urlsplit

from redis.asyncio import Redis

from app.config.settings import get_settings

_redis: Redis | None = None

_SOCKET_CONNECT_TIMEOUT_S = 5  # fail fast rather than hang if Redis is unreachable


class RedisTLSOptions(TypedDict, total=False):
    ssl_cert_reqs: str
    ssl_check_hostname: bool


def redis_tls_options(url: str) -> RedisTLSOptions:
    """Require certificate identity verification on every encrypted connection."""
    parsed = urlsplit(url)
    if parsed.scheme != "rediss":
        return {}
    query = parse_qs(parsed.query)
    if any(value.lower() != "required" for value in query.get("ssl_cert_reqs", [])) or any(
        value.lower() not in {"true", "1", "yes"}
        for value in query.get("ssl_check_hostname", [])
    ):
        raise ValueError("Encrypted Redis requires certificate and hostname verification.")
    return {"ssl_cert_reqs": "required", "ssl_check_hostname": True}


def get_redis() -> Redis:
    global _redis
    if _redis is None:
        settings = get_settings()
        _redis = Redis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_connect_timeout=_SOCKET_CONNECT_TIMEOUT_S,
            **redis_tls_options(settings.redis_url),
        )
    return _redis


async def close_redis() -> None:
    global _redis
    if _redis is not None:
        await _redis.aclose()
        _redis = None
