import secrets

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.db.init_db import init_db
from app.db.seed import seed_all
from app.db.session import get_engine, get_sessionmaker
from app.main import app

REAL_DATABASE_URL = Settings().database_url


@pytest.fixture
def travel_doc() -> dict:
    return {
        "doc_id": "DOC-HR-014",
        "title": "국내출장 여비 규정",
        "dept": "인사",
        "version": "v2.0",
        "security_level": "일반",
        "file_format": "docx",
        "status": "현행",
    }


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def test_db(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'test.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("JWT_SECRET", secrets.token_urlsafe(32))
    monkeypatch.setenv("WARM_UP_MODELS", "false")
    monkeypatch.setenv("UPSTAGE_API_KEY", "")
    monkeypatch.setenv("ALLOW_EXTERNAL_SEND", "false")
    monkeypatch.setenv("SLACK_BOT_TOKEN", "")
    monkeypatch.setenv("LANGFUSE_ENABLED", "false")
    get_settings.cache_clear()

    engine = get_engine(url)
    init_db(engine)
    with get_sessionmaker(engine)() as session:
        seed_all(session)
        session.commit()

    yield engine
    get_settings.cache_clear()


@pytest.fixture
def db_session(test_db):
    with get_sessionmaker(test_db)() as session:
        yield session


@pytest.fixture
def bearer():
    from app.core.config import get_settings
    from app.core.security import create_access_token

    def make(emp_no: str) -> dict:
        secret = get_settings().jwt_secret.get_secret_value()
        return {"Authorization": f"Bearer {create_access_token(emp_no, secret=secret, minutes=5)}"}

    return make


@pytest.fixture
def pg_session():
    from sqlalchemy import create_engine, inspect
    from sqlalchemy.orm import Session

    if not REAL_DATABASE_URL.startswith("postgresql"):
        pytest.skip(f"PostgreSQL 주소가 아닙니다: {REAL_DATABASE_URL}")
    engine = create_engine(REAL_DATABASE_URL)
    try:
        conn = engine.connect()
    except Exception as exc:
        engine.dispose()
        pytest.skip(f"PostgreSQL 에 접속하지 못했습니다(DB 컨테이너를 켜세요): {type(exc).__name__}")
    has_chunks = inspect(conn).has_table("chunks")
    conn.rollback()
    if not has_chunks:
        conn.close()
        engine.dispose()
        pytest.skip("chunks 표가 없습니다 — alembic upgrade head 를 먼저 실행하세요")
    trans = conn.begin()
    session = Session(bind=conn)
    try:
        yield session
    finally:
        session.close()
        trans.rollback()
        conn.close()
        engine.dispose()
