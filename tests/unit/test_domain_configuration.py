"""Public origin compatibility; no network, database or deployment operations."""

from unittest.mock import patch

import pytest
from app.config.settings import Settings
from app.features.customer.service import CustomerService
from app.features.integrations.oauth import build_authorize_url
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from httpx import ASGITransport, AsyncClient

ORIGIN = "https://portal.ashapurafinancialservices.com"


def settings(origins):
    return Settings(
        _env_file=None,
        app_env="development",
        mongo_uri="mongodb://127.0.0.1:1",
        mongo_db_name="unused_domain_test",
        redis_url="redis://127.0.0.1:1/0",
        jwt_secret_key="domain-test-only-not-a-production-secret",
        frontend_base_url=ORIGIN,
        cors_origins=origins,
    )


@pytest.mark.parametrize(
    ("configured", "expected"),
    [
        (f'["{ORIGIN}"]', [ORIGIN]),
        (
            f' [ "{ORIGIN}", "http://localhost:5173" ] ',
            [ORIGIN, "http://localhost:5173"],
        ),
        (ORIGIN, [ORIGIN]),
        (f"{ORIGIN}, http://localhost:5173, ", [ORIGIN, "http://localhost:5173"]),
        ("http://localhost:5173", ["http://localhost:5173"]),
        ("[]", []),
        ("", []),
    ],
)
def test_cors_keeps_csv_and_accepts_json_configuration(configured, expected):
    assert settings(configured).cors_origin_list == expected


@pytest.mark.parametrize(
    "configured", ['["incomplete"', "[42]", "[null]", '[{"host":"invalid"}]']
)
def test_invalid_json_origins_fail_without_echoing_configuration(configured):
    with pytest.raises(ValueError, match="CORS_ORIGINS") as error:
        _ = settings(configured).cors_origin_list
    assert configured not in str(error.value)


async def test_preflight_accepts_new_production_origin_and_preserves_local_support():
    app = FastAPI()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings(
            f'["{ORIGIN}","http://localhost:5173"]'
        ).cors_origin_list,
        allow_methods=["GET"],
        allow_headers=["Authorization"],
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        for origin in (ORIGIN, "http://localhost:5173"):
            response = await client.options(
                "/api/v1/example",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "GET",
                    "Access-Control-Request-Headers": "Authorization",
                },
            )
            assert response.status_code == 200
            assert response.headers["access-control-allow-origin"] == origin
        response = await client.options(
            "/api/v1/example",
            headers={
                "Origin": "https://unapproved.invalid",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert response.status_code == 400
        assert "access-control-allow-origin" not in response.headers


def test_secure_link_preserves_path_and_oauth_preserves_registered_callback():
    from urllib.parse import parse_qs, urlsplit

    with patch(
        "app.features.customer.service.get_settings", return_value=settings(ORIGIN)
    ):
        service = object.__new__(CustomerService)
        assert (
            service.build_secure_link_url("dummy-code") == ORIGIN + "/apply/dummy-code"
        )
    callback = ORIGIN + "/api/v1/integration-configs/oauth/callback"
    authorization = build_authorize_url(
        app_id="dummy-app", redirect_uri=callback, state="dummy-state"
    )
    assert parse_qs(urlsplit(authorization).query)["redirect_uri"] == [callback]
