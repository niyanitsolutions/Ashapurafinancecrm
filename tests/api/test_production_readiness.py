"""Failure-path contracts for deployment configuration and process lifecycle."""

import logging
from unittest.mock import AsyncMock, Mock

import pytest
from app.config.settings import Settings
from app.worker import worker_settings
from pydantic import ValidationError


def test_production_rejects_fixed_development_otp():
    with pytest.raises(ValidationError, match="OTP_MODE"):
        Settings(
            _env_file=None,
            app_env="production",
            debug=False,
            mongo_uri="mongodb://localhost",
            mongo_db_name="isolated_test",
            redis_url="redis://localhost",
            jwt_secret_key="j" * 40,
            encryption_key="e" * 40,
            otp_mode="development",
        )


async def test_worker_startup_checks_real_dependency_results_and_cleans_failed_start(
    monkeypatch,
):
    monkeypatch.setattr(worker_settings, "configure_logging", lambda **_: None)
    mongo = AsyncMock(return_value=False)
    close_mongo, close_redis = AsyncMock(), AsyncMock()
    monkeypatch.setattr(worker_settings, "ping_mongo", mongo)
    monkeypatch.setattr(worker_settings, "close_client", close_mongo)
    monkeypatch.setattr(worker_settings, "close_redis", close_redis)
    redis = AsyncMock()
    with pytest.raises(RuntimeError, match="dependencies"):
        await worker_settings._startup({"redis": redis})
    close_mongo.assert_awaited_once()
    close_redis.assert_awaited_once()


async def test_worker_shutdown_closes_redis_even_if_mongo_cleanup_fails(monkeypatch):
    close_redis = AsyncMock()
    monkeypatch.setattr(
        worker_settings, "close_client", AsyncMock(side_effect=RuntimeError("close"))
    )
    monkeypatch.setattr(worker_settings, "close_redis", close_redis)
    with pytest.raises(RuntimeError):
        await worker_settings._shutdown({})
    close_redis.assert_awaited_once()


async def test_api_startup_failure_always_releases_clients(monkeypatch):
    from app import main

    close_mongo, close_redis = AsyncMock(), AsyncMock()
    monkeypatch.setattr(main, "configure_logging", lambda **_: None)
    monkeypatch.setattr(main, "get_database", lambda: object())
    monkeypatch.setattr(
        main,
        "ensure_auth_indexes",
        AsyncMock(side_effect=RuntimeError("index conflict")),
    )
    monkeypatch.setattr(main, "close_client", close_mongo)
    monkeypatch.setattr(main, "close_redis", close_redis)
    with pytest.raises(RuntimeError, match="index conflict"):
        async with main.lifespan(main.app):
            pytest.fail("Startup must fail closed on an index conflict")
    close_mongo.assert_awaited_once()
    close_redis.assert_awaited_once()


@pytest.mark.parametrize(
    "mongo_ok,redis_ok", [(True, True), (False, True), (True, False)]
)
async def test_api_health_reports_dependency_failure_as_503(
    client, monkeypatch, mongo_ok, redis_ok
):
    from app.features.health import router

    monkeypatch.setattr(router, "ping_mongo", AsyncMock(return_value=mongo_ok))
    redis = AsyncMock()
    redis.ping.return_value = redis_ok
    monkeypatch.setattr(router, "get_redis", lambda: redis)
    response = await client.get("/api/v1/health")
    assert response.status_code == (200 if mongo_ok and redis_ok else 503)
    assert response.json()["data"] == {
        "mongo": mongo_ok,
        "redis": redis_ok,
        "status": "ok" if mongo_ok and redis_ok else "degraded",
    }


@pytest.mark.parametrize(
    "query", ["ssl_cert_reqs=none", "ssl_check_hostname=false"]
)
def test_encrypted_redis_refuses_disabled_verification(query):
    from app.config.redis import redis_tls_options

    with pytest.raises(ValueError, match="verification"):
        redis_tls_options("rediss://:synthetic@redis.example:6379/0?" + query)


def test_api_and_worker_redis_verify_certificate_hostnames(monkeypatch):
    from app.config import redis
    from app.config.settings import get_settings

    monkeypatch.setattr(
        get_settings(), "redis_url",
        "rediss://synthetic%40user:strong%3Ap%40ss%2Fword@redis.example:6379/0",
    )
    options = worker_settings._redis_settings()
    assert options.ssl and options.ssl_cert_reqs == "required" and options.ssl_check_hostname
    assert options.username == "synthetic@user"
    assert options.password == "strong:p@ss/word"
    factory = Mock()
    monkeypatch.setattr(redis, "_redis", None)
    monkeypatch.setattr(redis.Redis, "from_url", factory)
    redis.get_redis()
    assert factory.call_args.kwargs["ssl_cert_reqs"] == "required"
    assert factory.call_args.kwargs["ssl_check_hostname"] is True
    assert redis.redis_tls_options("redis://127.0.0.1:6379/0") == {}


async def test_health_never_returns_dependency_credentials(client, monkeypatch):
    from app.features.health import router

    monkeypatch.setattr(
        router,
        "ping_mongo",
        AsyncMock(side_effect=RuntimeError("mongodb://secret:password@host")),
    )
    redis = AsyncMock()
    redis.ping.return_value = True
    monkeypatch.setattr(router, "get_redis", lambda: redis)
    response = await client.get("/api/v1/health")
    assert response.status_code == 503
    assert "password" not in response.text and "secret" not in response.text


def test_worker_unicode_logging_is_idempotent_and_captures_arq(tmp_path, monkeypatch):
    from app import logging_config

    root = logging.getLogger()
    saved = root.handlers[:]
    root.handlers = []
    monkeypatch.setattr(logging_config, "LOG_DIR", tmp_path)
    try:
        logging_config.configure_logging(process="worker")
        logging_config.configure_logging(process="worker")
        logging.getLogger("arq.worker").info("completed \u2190 durable job")
        for handler in root.handlers:
            handler.flush()
        assert (tmp_path / "worker.log").read_text(encoding="utf-8").count(
            "completed \u2190 durable job"
        ) == 1
        assert worker_settings.WorkerSettings.health_check_interval == 15
        assert worker_settings.WorkerSettings.job_completion_wait == 30
    finally:
        for handler in root.handlers:
            handler.close()
        root.handlers = saved
