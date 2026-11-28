"""
tests/test_phase9_backend.py
Backend tests for Phase 9 CORS and HttpOnly cookie authentication support.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.engine import get_db
from database.models import Base

TEST_DATABASE_URL = "sqlite:///./data/test_phase9_backend.db"
TEST_JWT_SECRET = "phase9-test-secret-key-at-least-32-bytes-long"


@pytest.fixture(autouse=True)
def env_setup(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", TEST_JWT_SECRET)


@pytest.fixture(scope="function")
def engine():
    eng = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    yield eng
    Base.metadata.drop_all(bind=eng)
    eng.dispose()
    try:
        os.remove("data/test_phase9_backend.db")
    except FileNotFoundError:
        pass


@pytest.fixture(scope="function")
def client(engine):
    from app.main import app

    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    def override_get_db():
        session = Session()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def test_cors_allows_frontend_origin(client):
    resp = client.options(
        "/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert resp.headers.get("access-control-allow-credentials") == "true"


def test_httponly_cookie_auth_flow_register_me_refresh_logout(client):
    reg = client.post(
        "/auth/register",
        json={"email": "cookie@example.com", "password": "StrongPassword123!", "full_name": "Cookie User"},
    )
    assert reg.status_code == 201
    assert "access_token" in reg.cookies
    assert "refresh_token" in reg.cookies

    # /auth/me works via HttpOnly cookie without Authorization header
    me = client.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "cookie@example.com"

    # /auth/refresh works via HttpOnly cookie without JSON body
    ref = client.post("/auth/refresh")
    assert ref.status_code == 200
    assert "access_token" in ref.cookies

    # /auth/logout revokes cookie tokens and clears cookies
    out = client.post("/auth/logout")
    assert out.status_code == 200
    assert client.get("/auth/me").status_code == 401
