"""
End-to-end regression tests for traveler & partner registration, login,
duplicate registration, JWT role enforcement, /auth/me, /auth/refresh, and /auth/logout.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models.user import User
from app.models.partner import Partner
from app.services.auth_utils import decode_token


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    session = TestingSession()

    def override_get_db():
        try:
            yield session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    session.close()
    Base.metadata.drop_all(bind=engine)


def test_traveler_signup_login_me_and_role_isolation(client):
    # 1. Traveler signup
    res = client.post(
        "/auth/signup",
        json={
            "username": "alice_traveler",
            "email": "alice@example.com",
            "password": "Password123!",
        },
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["role"] == "customer"
    assert data["email"] == "alice@example.com"
    assert data["username"] == "alice_traveler"
    assert data["token"]
    assert data["refresh_token"]

    claims = decode_token(data["token"])
    assert claims is not None
    assert claims["role"] == "customer"

    # 2. /auth/me returns customer profile
    me_res = client.get("/auth/me", headers={"Authorization": f"Bearer {data['token']}"})
    assert me_res.status_code == 200
    assert me_res.json()["role"] == "customer"
    assert me_res.json()["partner_id"] is None

    # 3. Traveler cannot access partner-only /partners/me (returns 403)
    partner_me = client.get("/partners/me", headers={"Authorization": f"Bearer {data['token']}"})
    assert partner_me.status_code == 403

    # 4. Duplicate email rejected
    dup_email = client.post(
        "/auth/signup",
        json={
            "username": "alice_other",
            "email": "ALICE@example.com",
            "password": "Password123!",
        },
    )
    assert dup_email.status_code == 400
    assert "already registered" in dup_email.json()["detail"].lower()

    # 5. Duplicate username rejected
    dup_user = client.post(
        "/auth/signup",
        json={
            "username": "alice_traveler",
            "email": "alice2@example.com",
            "password": "Password123!",
        },
    )
    assert dup_user.status_code == 400
    assert "username" in dup_user.json()["detail"].lower()

    # 6. Login with email works, wrong password fails
    bad_login = client.post(
        "/auth/login",
        json={"email": "alice@example.com", "password": "WrongPassword"},
    )
    assert bad_login.status_code == 400

    ok_login = client.post(
        "/auth/login",
        json={"email": "alice@example.com", "password": "Password123!"},
    )
    assert ok_login.status_code == 200
    assert ok_login.json()["role"] == "customer"


def test_partner_signup_login_me_and_duplicate_checks(client):
    # 1. Partner signup
    res = client.post(
        "/auth/partner/signup",
        json={
            "business_name": "Sunrise Resorts",
            "email": "sunrise@resorts.com",
            "password": "PartnerPass123!",
            "partner_type": "resort",
            "city": "Goa",
            "state": "Goa",
        },
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["role"] == "partner"
    assert data["email"] == "sunrise@resorts.com"
    assert data["business_name"] == "Sunrise Resorts"
    assert data["partner_type"] == "resort"
    assert data["partner_id"] is not None
    assert data["token"]
    assert data["refresh_token"]

    claims = decode_token(data["token"])
    assert claims is not None
    assert claims["role"] == "partner"

    # 2. /auth/me returns partner info
    me_res = client.get("/auth/me", headers={"Authorization": f"Bearer {data['token']}"})
    assert me_res.status_code == 200
    assert me_res.json()["role"] == "partner"
    assert me_res.json()["business_name"] == "Sunrise Resorts"

    # 3. Partner can access /partners/me
    partner_me = client.get("/partners/me", headers={"Authorization": f"Bearer {data['token']}"})
    assert partner_me.status_code == 200
    assert partner_me.json()["business_name"] == "Sunrise Resorts"

    # 4. Duplicate partner email rejected
    dup_partner = client.post(
        "/auth/partner/signup",
        json={
            "business_name": "Another Resort",
            "email": "sunrise@resorts.com",
            "password": "PartnerPass123!",
            "partner_type": "hotel",
        },
    )
    assert dup_partner.status_code == 400

    # 5. Traveler signup with partner's email rejected
    cross_dup = client.post(
        "/auth/signup",
        json={
            "username": "sunrise_user",
            "email": "sunrise@resorts.com",
            "password": "Password123!",
        },
    )
    assert cross_dup.status_code == 400

    # 6. Partner login returns partner role and metadata
    login_res = client.post(
        "/auth/login",
        json={"email": "sunrise@resorts.com", "password": "PartnerPass123!"},
    )
    assert login_res.status_code == 200
    login_data = login_res.json()
    assert login_data["role"] == "partner"
    assert login_data["business_name"] == "Sunrise Resorts"


def test_refresh_and_logout_revokes_session(client):
    signup_res = client.post(
        "/auth/signup",
        json={
            "username": "session_user",
            "email": "session@example.com",
            "password": "Password123!",
        },
    )
    assert signup_res.status_code == 200
    refresh_token = signup_res.json()["refresh_token"]

    # Refresh works
    ref_res = client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert ref_res.status_code == 200
    assert ref_res.json()["token"]

    # Logout revokes refresh token
    out_res = client.post("/auth/logout", json={"refresh_token": refresh_token})
    assert out_res.status_code == 200

    # Refresh fails after logout
    ref_after = client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert ref_after.status_code == 401


def test_overlong_password_rejected_and_invalid_token_returns_401(client):
    long_pw = "a" * 73
    res = client.post(
        "/auth/signup",
        json={"username": "longpw_user", "email": "longpw@example.com", "password": long_pw},
    )
    assert res.status_code == 422

    bad_me = client.get("/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"})
    assert bad_me.status_code == 401


def test_partner_register_upgrade_returns_partner_jwt(client):
    signup_res = client.post(
        "/auth/signup",
        json={"username": "upgrade_user", "email": "upgrade@example.com", "password": "Password123!"},
    )
    assert signup_res.status_code == 200
    old_token = signup_res.json()["token"]

    reg_res = client.post(
        "/partners/register",
        headers={"Authorization": f"Bearer {old_token}"},
        json={"business_name": "Upgrade Hotel", "partner_type": "hotel"},
    )
    assert reg_res.status_code == 200, reg_res.text
    new_token = reg_res.json().get("token")
    assert new_token
    claims = decode_token(new_token)
    assert claims is not None
    assert claims["role"] == "partner"
