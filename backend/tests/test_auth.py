from datetime import datetime, timedelta, timezone

from app.core.config import get_settings
from app.core.security import create_access_token
from app.db.seed_data import TEMP_PASSWORD

EMP_NO = "2016-0231"


def _token(emp_no: str, *, minutes: int = 5, now: datetime | None = None) -> str:
    secret = get_settings().jwt_secret.get_secret_value()
    return create_access_token(emp_no, secret=secret, minutes=minutes, now=now)


def test_login_returns_user_on_success(client):
    response = client.post(
        "/api/v1/auth/login",
        json={"emp_no": EMP_NO, "password": TEMP_PASSWORD},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["emp_no"] == EMP_NO
    assert body["name"] == "김지원"
    assert body["dept"] == "인사총무"
    assert body["role"] == "일반"
    assert body["clearance"] == "3급"
    assert len(body["access_token"].split(".")) == 3
    assert body["token_type"] == "bearer"


def test_login_response_has_no_password_hash(client):
    response = client.post(
        "/api/v1/auth/login",
        json={"emp_no": EMP_NO, "password": TEMP_PASSWORD},
    )

    assert response.status_code == 200
    assert "password_hash" not in response.json()


def test_login_fails_identically_for_wrong_password_and_unknown_emp_no(client):
    wrong_password = client.post(
        "/api/v1/auth/login",
        json={"emp_no": EMP_NO, "password": "틀린비밀번호"},
    )
    no_such_user = client.post(
        "/api/v1/auth/login",
        json={"emp_no": "0000-0000", "password": TEMP_PASSWORD},
    )

    assert wrong_password.status_code == 401
    assert no_such_user.status_code == 401
    assert wrong_password.json()["code"] == "auth_failed"
    assert wrong_password.json() == no_such_user.json()


def test_me_rejects_missing_token(client):
    r = client.get("/api/v1/auth/me")
    assert r.status_code == 401
    assert r.json()["code"] == "auth_failed"


def test_me_rejects_emp_no_header_alone(client):
    r = client.get("/api/v1/auth/me", headers={"X-Emp-No": EMP_NO})
    assert r.status_code == 401
    assert r.json()["code"] == "auth_failed"


def test_me_accepts_valid_token(client):
    login = client.post("/api/v1/auth/login",
                        json={"emp_no": EMP_NO, "password": TEMP_PASSWORD})
    token = login.json()["access_token"]

    r = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["name"] == "김지원"
    assert r.json()["clearance"] == "3급"
    assert "access_token" not in r.json()


def test_me_rejects_tampered_token(client):
    mine = _token(EMP_NO).split(".")
    other = _token("2011-0003").split(".")
    forged = ".".join([mine[0], other[1], mine[2]])

    r = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 401
    assert r.json()["code"] == "auth_failed"


def test_me_rejects_expired_token(client):
    past = datetime.now(timezone.utc) - timedelta(minutes=10)
    expired = _token(EMP_NO, minutes=1, now=past)

    r = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert r.status_code == 401
    assert r.json()["message"] == "다시 로그인해 주세요."
