"""Redis-backed sliding-window rate limiter with safe outage fallback policy."""

import os
import time
from typing import Optional

from project_watch.config.logging import get_logger
from project_watch.config.settings import get_settings

logger = get_logger(__name__)

_LOCAL_BUCKETS: dict[str, list[float]] = {}
_REDIS_CLIENT = None


def reset_rate_limiter() -> None:
    """Clear local fallback buckets (used in tests)."""
    _LOCAL_BUCKETS.clear()


def _get_redis():
    global _REDIS_CLIENT
    url = os.getenv("REDIS_URL", get_settings().redis_url)
    if not url:
        return None
    if _REDIS_CLIENT is None:
        import redis

        _REDIS_CLIENT = redis.Redis.from_url(url, socket_connect_timeout=1.5, socket_timeout=1.5, decode_responses=True)
    return _REDIS_CLIENT


def reset_redis_client() -> None:
    global _REDIS_CLIENT
    _REDIS_CLIENT = None


def check_rate_limit(key: str, max_requests: int, window_seconds: int = 60, is_auth_endpoint: bool = False) -> tuple[bool, str]:
    """Check sliding-window rate limit using Redis when configured, else local fallback.

    Policy on Redis outage:
    - Auth endpoints (/auth/*): fail-closed if RATE_LIMIT_FAIL_CLOSED_AUTH=true AND local fallback also exceeds strict cap.
    - Non-auth endpoints: fall back to in-memory window so service stays available without disabling limits.
    """
    now = time.time()
    client = _get_redis()
    if client is not None:
        try:
            rkey = f"pw:rl:{key}:{int(now // window_seconds)}"
            pipe = client.pipeline()
            pipe.incr(rkey, 1)
            pipe.expire(rkey, window_seconds + 2)
            count, _ = pipe.execute()
            if int(count) > max_requests:
                return False, "redis_limit_exceeded"
            return True, "redis_ok"
        except Exception as exc:
            logger.warning("Redis rate limiter unavailable (%s); applying fallback policy", type(exc).__name__)
            if is_auth_endpoint and get_settings().rate_limit_fail_closed_auth:
                # Strict local cap during Redis outage on auth endpoints (max 5/min)
                strict_cap = min(max_requests, 5)
                bucket = [ts for ts in _LOCAL_BUCKETS.get(f"outage:{key}", []) if now - ts < window_seconds]
                if len(bucket) >= strict_cap:
                    return False, "redis_outage_auth_fail_closed"
                bucket.append(now)
                _LOCAL_BUCKETS[f"outage:{key}"] = bucket
                return True, "redis_outage_auth_strict_fallback"

    bucket = [ts for ts in _LOCAL_BUCKETS.get(key, []) if now - ts < window_seconds]
    if len(bucket) >= max_requests:
        return False, "local_limit_exceeded"
    bucket.append(now)
    _LOCAL_BUCKETS[key] = bucket
    return True, "local_ok"
