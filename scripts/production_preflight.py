"""Validate an explicit release environment without connecting or printing secrets."""

import argparse
import json
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from app.config.settings import Settings
from dotenv import dotenv_values
from pydantic import ValidationError


def validate(path: Path) -> list[str]:
    raw = dotenv_values(path, interpolate=False)
    required = {
        "MONGO_URI",
        "MONGO_DB_NAME",
        "REDIS_URL",
        "JWT_SECRET_KEY",
        "ENCRYPTION_KEY",
        "FRONTEND_BASE_URL",
        "CORS_ORIGINS",
        "S3_BUCKET_NAME",
        "APP_ENV",
        "DEBUG",
        "OTP_MODE",
    }
    errors = {key for key in required if not raw.get(key)}
    errors.update(
        key
        for key, value in raw.items()
        if value and ("REPLACE_ME" in value or "example.invalid" in value)
    )
    if raw.get("APP_ENV") != "production":
        errors.add("APP_ENV")
    if raw.get("DEBUG", "").lower() not in {"false", "0"}:
        errors.add("DEBUG")
    if raw.get("OTP_MODE") != "production":
        errors.add("OTP_MODE")
    if "*" in raw.get("TRUSTED_PROXY_IPS", ""):
        errors.add("TRUSTED_PROXY_IPS")
    for key in ("FRONTEND_BASE_URL", "CORS_ORIGINS"):
        for origin in raw.get(key, "").split(","):
            if (
                urlsplit(origin.strip()).scheme != "https"
                or not urlsplit(origin.strip()).hostname
            ):
                errors.add(key)
    try:
        mongo = urlsplit(raw.get("MONGO_URI", ""))
        options = {key.lower(): value.lower() for key, value in parse_qsl(mongo.query)}
        if mongo.scheme not in {"mongodb", "mongodb+srv"} or not mongo.hostname:
            errors.add("MONGO_URI")
        if (
            options.get(
                "tls",
                options.get(
                    "ssl", "true" if mongo.scheme == "mongodb+srv" else "false"
                ),
            )
            != "true"
        ):
            errors.add("MONGO_URI")
        if mongo.scheme == "mongodb" and not options.get("replicaset"):
            errors.add("MONGO_URI")
        if any(
            options.get(key) == "true"
            for key in (
                "tlsinsecure",
                "tlsallowinvalidcertificates",
                "tlsallowinvalidhostnames",
            )
        ):
            errors.add("MONGO_URI")
        if not mongo.username and options.get("authmechanism") != "mongodb-aws":
            errors.add("MONGO_URI")
        redis = urlsplit(raw.get("REDIS_URL", ""))
        redis_options = dict(parse_qsl(redis.query))
        if redis.scheme != "rediss" or not redis.hostname or not redis.password:
            errors.add("REDIS_URL")
        if redis_options.get("ssl_cert_reqs", "required").lower() != "required":
            errors.add("REDIS_URL")
        if redis_options.get("ssl_check_hostname", "true").lower() != "true":
            errors.add("REDIS_URL")
        values = {
            key.lower(): value
            for key, value in raw.items()
            if key.lower() in Settings.model_fields
        }
        Settings(_env_file=None, **values)
    except (ValidationError, ValueError):
        errors.add("settings_validation")
    return sorted(errors)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("env_file", type=Path)
    args = parser.parse_args()
    if not args.env_file.is_file():
        parser.error("Environment file is missing")
    errors = validate(args.env_file)
    print(
        json.dumps(
            {"valid": not errors, "invalid_fields": errors, "network_connections": 0}
        )
    )
    raise SystemExit(1 if errors else 0)


if __name__ == "__main__":
    main()
