"""Priority 2 infrastructure tests: Redis shared rate limiting, outage fallback, and SMTP/SMS error handling."""

from project_watch.api.mfa import deliver_otp_email, deliver_otp_sms
from project_watch.api.rate_limit import check_rate_limit, reset_rate_limiter, reset_redis_client


class _FakePipe:
    def __init__(self, store: dict[str, int]):
        self._store = store
        self._key = ""

    def incr(self, key: str, amt: int = 1):
        self._key = key
        self._store[key] = self._store.get(key, 0) + amt
        return self

    def expire(self, _key: str, _ttl: int):
        return self

    def execute(self):
        return [self._store[self._key], True]


class _FakeRedis:
    def __init__(self, store: dict[str, int]):
        self._store = store

    def pipeline(self):
        return _FakePipe(self._store)


class _BrokenRedis:
    def pipeline(self):
        raise ConnectionError("Redis unreachable")


def test_redis_shared_rate_limiter_across_workers_and_outage_fallback(monkeypatch) -> None:
    reset_rate_limiter()
    reset_redis_client()
    shared_store: dict[str, int] = {}
    fake = _FakeRedis(shared_store)
    monkeypatch.setattr("project_watch.api.rate_limit._get_redis", lambda: fake)

    # Worker 1 + Worker 2 share the same Redis counter (limit=3)
    assert check_rate_limit("ip:1.2.3.4", 3, 60, is_auth_endpoint=True)[0] is True
    assert check_rate_limit("ip:1.2.3.4", 3, 60, is_auth_endpoint=True)[0] is True
    assert check_rate_limit("ip:1.2.3.4", 3, 60, is_auth_endpoint=True)[0] is True
    ok, reason = check_rate_limit("ip:1.2.3.4", 3, 60, is_auth_endpoint=True)
    assert ok is False and reason == "redis_limit_exceeded"

    # Redis outage on auth endpoint enforces strict local cap (max 5)
    reset_rate_limiter()
    monkeypatch.setattr("project_watch.api.rate_limit._get_redis", lambda: _BrokenRedis())
    for _ in range(5):
        assert check_rate_limit("ip:9.9.9.9", 100, 60, is_auth_endpoint=True)[0] is True
    ok_outage, reason_outage = check_rate_limit("ip:9.9.9.9", 100, 60, is_auth_endpoint=True)
    assert ok_outage is False and reason_outage == "redis_outage_auth_fail_closed"
    reset_rate_limiter()


def test_smtp_and_sms_delivery_failure_never_fakes_success(monkeypatch) -> None:
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("SMS_WEBHOOK_URL", raising=False)
    ok_email, detail_email = deliver_otp_email("user@example.in", "654321")
    ok_sms, detail_sms = deliver_otp_sms("+919437000000", "654321")
    assert ok_email is False and "not configured" in detail_email
    assert ok_sms is False and "not configured" in detail_sms


def test_live_redis_server_shared_counter_and_recovery(monkeypatch) -> None:
    import shutil
    import subprocess
    import time
    import pytest

    if not shutil.which("redis-server"):
        pytest.skip("redis-server binary not installed")

    proc = subprocess.Popen(
        ["redis-server", "--port", "6399", "--save", "", "--appendonly", "no", "--loglevel", "warning"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        time.sleep(0.5)
        monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6399/0")
        reset_redis_client()
        reset_rate_limiter()

        # 2 separate client resets simulating 2 workers sharing live Redis
        assert check_rate_limit("live:10.0.0.1", 2, 60, is_auth_endpoint=True) == (True, "redis_ok")
        reset_redis_client()
        assert check_rate_limit("live:10.0.0.1", 2, 60, is_auth_endpoint=True) == (True, "redis_ok")
        reset_redis_client()
        assert check_rate_limit("live:10.0.0.1", 2, 60, is_auth_endpoint=True) == (False, "redis_limit_exceeded")
    finally:
        reset_redis_client()
        reset_rate_limiter()
        proc.terminate()
        proc.wait(timeout=5)


def test_readiness_endpoint_healthy_and_degraded(db_session, monkeypatch) -> None:
    from fastapi.testclient import TestClient
    from project_watch.api.main import app
    from project_watch.db.session import get_db

    app.dependency_overrides[get_db] = lambda: db_session
    try:
        client = TestClient(app)
        monkeypatch.delenv("REDIS_URL", raising=False)
        r_ok = client.get("/ready")
        assert r_ok.status_code == 200
        assert r_ok.json()["status"] == "ready"

        monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6398/0")
        r_deg = client.get("/ready")
        assert r_deg.status_code == 503
        assert r_deg.json()["status"] == "degraded"
    finally:
        app.dependency_overrides.pop(get_db, None)
