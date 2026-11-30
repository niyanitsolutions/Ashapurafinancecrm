import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "production_preflight",
    Path(__file__).resolve().parents[2] / "scripts/production_preflight.py",
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def config(tmp_path, **changes):
    values = {
        "APP_ENV": "production",
        "DEBUG": "false",
        "OTP_MODE": "production",
        "MONGO_URI": "mongodb://user:synthetic@mongo.test.invalid/db?replicaSet=rs0&tls=true",
        "MONGO_DB_NAME": "isolated_test",
        "REDIS_URL": "rediss://:synthetic@redis.test.invalid/0",
        "JWT_SECRET_KEY": "j" * 40,
        "ENCRYPTION_KEY": "e" * 40,
        "FRONTEND_BASE_URL": "https://crm.test.invalid",
        "CORS_ORIGINS": "https://crm.test.invalid",
        "S3_BUCKET_NAME": "isolated-test-bucket",
    }
    values.update(changes)
    path = tmp_path / "release.env"
    path.write_text(
        "\n".join(key + "=" + value for key, value in values.items()), encoding="utf-8"
    )
    return path


def test_complete_configuration_is_checked_without_connecting(tmp_path):
    assert module.validate(config(tmp_path)) == []


@pytest.mark.parametrize(
    "field,value",
    [
        ("OTP_MODE", "development"),
        ("DEBUG", "true"),
        ("MONGO_URI", "mongodb://user:secret@host/db?replicaSet=rs0"),
        ("REDIS_URL", "redis://:secret@host/0"),
        ("TRUSTED_PROXY_IPS", "*"),
        ("CORS_ORIGINS", "*"),
        ("S3_BUCKET_NAME", ""),
        ("JWT_SECRET_KEY", "change-me"),
    ],
)
def test_unsafe_or_incomplete_release_inputs_are_refused(tmp_path, field, value):
    assert module.validate(config(tmp_path, **{field: value}))
