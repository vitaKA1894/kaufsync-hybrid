import asyncio
import json
import os
import re
import sys
from pathlib import Path
import httpx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
import main
import models
import auth
from database import SessionLocal


def test_requirements_pinned_and_firebase_installed():
    assert main.firebase_admin is not None, "firebase-admin must be installed in backend environment"
    req_path = Path(__file__).resolve().parent / "requirements.txt"
    lines = [
        line.strip()
        for line in req_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert len(lines) >= 12
    for line in lines:
        assert re.search(r"(==|>=|<=|~=)", line), f"Dependency must be pinned or bounded: {line!r}"
    otel_lines = [line for line in lines if line.lower().startswith("opentelemetry-api")]
    assert len(otel_lines) == 1, "requirements.txt must explicitly pin opentelemetry-api"


def test_asgi_auth_login_assetlinks_cors_and_telemetry_regression(monkeypatch, tmp_path):
    db = SessionLocal()
    test_email = "asgi-smoke@test.local"

    def _cleanup():
        existing = db.query(models.User).filter(models.User.email == test_email).first()
        if existing:
            main._permanently_delete_user_account(db, existing)
            db.commit()

    async def _run_asgi_checks():
        transport = httpx.ASGITransport(app=ProxyHeadersMiddleware(main.app, trusted_hosts="*"))
        async with httpx.AsyncClient(transport=transport, base_url="https://einkaufsliste.kotrini.de") as client:
            # 1. Valid login returns 200 JSON (same-origin)
            ok_resp = await client.post(
                "/api/auth/login",
                json={"email": test_email, "password": "smoke-password-123"},
            )
            assert ok_resp.status_code == 200, ok_resp.text
            ok_json = ok_resp.json()
            assert ok_json["access_token"]
            assert ok_json["user"]["name"] == "ASGI Smoke User"

            # 2. Invalid credentials returns client JSON error (never 500 or TypeError)
            bad_resp = await client.post(
                "/api/auth/login",
                json={"email": test_email, "password": "wrong-password"},
            )
            assert bad_resp.status_code in (400, 401), bad_resp.text
            assert bad_resp.status_code < 500
            assert "detail" in bad_resp.json()

            # 3. Android App Links endpoint returns 200 valid JSON
            asset_resp = await client.get("/.well-known/assetlinks.json")
            assert asset_resp.status_code == 200
            asset_json = asset_resp.json()
            assert isinstance(asset_json, list) and len(asset_json) == 1
            assert asset_json[0]["target"]["package_name"] == "com.kaufpilot.app"

            # 4. Cross-origin CORS headers for Android Capacitor origins
            for origin in ("https://localhost", "http://localhost"):
                preflight = await client.options(
                    "/api/auth/login",
                    headers={
                        "Origin": origin,
                        "Access-Control-Request-Method": "POST",
                        "Access-Control-Request-Headers": "content-type,authorization",
                    },
                )
                assert preflight.status_code == 200
                assert preflight.headers.get("access-control-allow-origin") == origin
                assert preflight.headers.get("access-control-allow-credentials") == "true"

                cors_login = await client.post(
                    "/api/auth/login",
                    headers={"Origin": origin},
                    json={"email": test_email, "password": "smoke-password-123"},
                )
                assert cors_login.status_code == 200
                assert cors_login.headers.get("access-control-allow-origin") == origin
                assert cors_login.headers.get("access-control-allow-credentials") == "true"

                cors_asset = await client.get("/.well-known/assetlinks.json", headers={"Origin": origin})
                assert cors_asset.status_code == 200
                assert cors_asset.headers.get("access-control-allow-origin") == origin

    try:
        _cleanup()
        user = models.User(
            email=test_email,
            display_name="ASGI Smoke User",
            password_hash=auth.get_password_hash("smoke-password-123"),
            status="active",
        )
        db.add(user)
        db.commit()

        # Verify FastAPI native telemetry is safely disabled when supported
        if hasattr(main.app, "_native_telemetry"):
            assert main.app._native_telemetry.enabled() is False

        # First pass: normal environment
        asyncio.run(_run_asgi_checks())

        # Second pass: simulate opentelemetry-api 1.46.0 signature + moved ProxyLoggerProvider module
        try:
            from opentelemetry import _logs as otel_logs

            class MovedProxyLoggerProvider:
                pass

            MovedProxyLoggerProvider.__module__ = "opentelemetry.logs"

            def strict_one_pos_arg_get_logger(name, *, version=None, schema_url=None, attributes=None, logger_provider=None):
                return object()

            monkeypatch.setattr(otel_logs, "get_logger_provider", lambda: MovedProxyLoggerProvider())
            monkeypatch.setattr(otel_logs, "get_logger", strict_one_pos_arg_get_logger)
        except ImportError:
            pass

        # Simulate active FIREBASE_CREDENTIALS_PATH initialization alongside HTTP handling
        fake_sa = tmp_path / "firebase-service-account.json"
        fake_sa.write_text(json.dumps({"type": "service_account", "project_id": "test"}), encoding="utf-8")
        fake_app = object()
        monkeypatch.setenv("FIREBASE_CREDENTIALS_PATH", str(fake_sa))
        monkeypatch.setattr(main.firebase_credentials, "Certificate", lambda path: {"path": path})
        monkeypatch.setattr(main.firebase_admin, "_apps", {})
        monkeypatch.setattr(main.firebase_admin, "initialize_app", lambda cred, options=None: fake_app)

        main._reset_fcm_state()
        assert main._get_fcm_app() is fake_app

        asyncio.run(_run_asgi_checks())
    finally:
        main._reset_fcm_state()
        _cleanup()
        db.close()
