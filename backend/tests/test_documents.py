from pathlib import Path

import pytest

from app.core.config import get_settings
from app.core.security import create_access_token
from app.repositories import document_repo

CLEARED = "2011-0003"


def _bearer(emp_no: str) -> dict:
    secret = get_settings().jwt_secret.get_secret_value()
    return {"Authorization": f"Bearer {create_access_token(emp_no, secret=secret, minutes=5)}"}


def test_repo_filters_by_dept_and_status(db_session) -> None:
    rows = document_repo.list_documents(db_session, dept_id="SE", status="현행")
    assert len(rows) == 2
    assert {document.id for _version, document in rows} == {"DOC-SE-003", "DOC-SE-011"}


def test_repo_returns_none_for_unknown_doc(db_session) -> None:
    assert document_repo.get_document(db_session, "DOC-XX-999") is None


def test_list_returns_seeded_versions(client) -> None:
    r = client.get("/api/v1/documents", params={"limit": 100}, headers=_bearer(CLEARED))
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 8
    assert "file_path" not in rows[0]


def test_list_filters_by_security_level(client) -> None:
    r = client.get("/api/v1/documents", params={"security_level": "대외비"},
                   headers=_bearer(CLEARED))
    assert r.status_code == 200
    assert {row["doc_id"] for row in r.json()} == {"DOC-PU-007", "DOC-SE-003"}


ROOT = Path(__file__).resolve().parents[2]
OK_DOCX = ROOT / "test_files" / "upload_ok_DOC-FI-009.docx"
BROKEN_DOCX = ROOT / "test_files" / "upload_broken_DOC-HR-030.docx"
GENERAL = "2019-0412"


def test_list_requires_login(client) -> None:
    assert client.get("/api/v1/documents", params={"limit": 100}).status_code == 401


def test_general_user_sees_only_general(client) -> None:
    rows = client.get("/api/v1/documents", params={"limit": 100}, headers=_bearer(GENERAL)).json()
    assert len(rows) == 5
    assert {row["security_level"] for row in rows} == {"일반"}


def test_unknown_doc_id_returns_404(client) -> None:
    r = client.get("/api/v1/documents/DOC-XX-999", headers=_bearer(CLEARED))
    assert r.status_code == 404
    assert r.json()["code"] == "not_found"


@pytest.fixture
def fake_embedder(monkeypatch):
    import app.rag.embedder as embedder

    class _Fake:
        dim = 1024

        def embed_documents(self, texts):
            return [[0.0] * 1024 for _ in texts]

        def embed_query(self, text):
            return [0.0] * 1024

    monkeypatch.setattr(embedder, "get_embedder", lambda: _Fake())


def _upload(client, tmp_path, monkeypatch, *, path: Path, version: str = "v1.0",
            doc_id: str = "DOC-QA-001", security_level: str = "일반", emp_no: str = CLEARED,
            filename: str | None = None):
    monkeypatch.chdir(tmp_path)
    data = {"doc_id": doc_id, "title": "품질 점검 지침", "dept_id": "PMO",
            "security_level": security_level, "version": version, "effective_from": "2026-09-23"}
    return client.post("/api/v1/documents", data=data, headers=_bearer(emp_no),
                       files={"file": (filename or path.name, path.read_bytes(), "application/octet-stream")})


def test_upload_rejects_other_formats_with_guidance(client, tmp_path, monkeypatch) -> None:
    hwp = tmp_path / "점검.hwp"
    hwp.write_bytes(b"dummy")
    r = _upload(client, tmp_path, monkeypatch, path=hwp)
    assert r.status_code == 422
    assert "HWPX" in r.json()["message"] and "DOCX" in r.json()["message"]


@pytest.mark.parametrize("name, chunks", [
    ("sample_DOC-HR-014_v2.0.hwpx", 53),
    ("sample_notice.pptx", 1),
    ("sample_table.xlsx", 1),
])
def test_upload_other_formats_ingest(client, tmp_path, monkeypatch, fake_embedder, name, chunks) -> None:
    r = _upload(client, tmp_path, monkeypatch, path=ROOT / "test_files" / name)
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["file_format"] == Path(name).suffix.lstrip(".")
    job = client.get(f"/api/v1/documents/jobs/{body['job_id']}", headers=_bearer(CLEARED)).json()
    assert job["status"] == "완료"
    assert job["chunk_count"] == chunks


def test_upload_text_formats_ingest(client, tmp_path, monkeypatch, fake_embedder) -> None:
    md = tmp_path / "지침.md"
    md.write_text("제1조(목적) 이 지침은 품질 점검 절차를 정한다.\n\n"
                  "제2조(주기) 점검은 분기마다 한 번 한다.", encoding="utf-8")
    r = _upload(client, tmp_path, monkeypatch, path=md)
    assert r.status_code == 201, r.json()
    job = client.get(f"/api/v1/documents/jobs/{r.json()['job_id']}", headers=_bearer(CLEARED)).json()
    assert job["status"] == "완료" and job["chunk_count"] == 2

    html = tmp_path / "안내.html"
    html.write_text("<html><body><p>제1조(목적) 점검 안내</p><table><tr><td>구분</td><td>주기</td></tr>"
                    "<tr><td>정기</td><td>분기</td></tr></table></body></html>", encoding="utf-8")
    r = _upload(client, tmp_path, monkeypatch, path=html, version="v1.1")
    assert r.status_code == 201, r.json()


def test_upload_docx_ingests_and_lists(client, tmp_path, monkeypatch, fake_embedder) -> None:
    r = _upload(client, tmp_path, monkeypatch, path=OK_DOCX)
    assert r.status_code == 201
    body = r.json()
    assert body["file_path"] == "uploads/DOC-QA-001_v1.0.docx"
    assert (tmp_path / "uploads" / "DOC-QA-001_v1.0.docx").exists()
    job = client.get(f"/api/v1/documents/jobs/{body['job_id']}", headers=_bearer(CLEARED)).json()
    assert job["status"] == "완료"
    assert job["chunk_count"] == 19
    rows = client.get("/api/v1/documents", params={"limit": 100}, headers=_bearer(CLEARED)).json()
    assert "DOC-QA-001" in {row["doc_id"] for row in rows}


def test_broken_file_is_rejected_before_registering(client, tmp_path, monkeypatch) -> None:
    r = _upload(client, tmp_path, monkeypatch, path=BROKEN_DOCX)
    assert r.status_code == 422
    assert "파일을 읽지 못했습니다" in r.json()["message"]
    rows = client.get("/api/v1/documents", params={"limit": 100}, headers=_bearer(CLEARED)).json()
    assert "DOC-QA-001" not in {row["doc_id"] for row in rows}
    assert list((tmp_path / "uploads").iterdir()) == []


def test_duplicate_version_keeps_existing_file(client, tmp_path, monkeypatch, fake_embedder) -> None:
    _upload(client, tmp_path, monkeypatch, path=OK_DOCX)
    saved = tmp_path / "uploads" / "DOC-QA-001_v1.0.docx"
    before = saved.read_bytes()
    pdf = ROOT / "uploads" / "DOC-HR-002_v3.1.pdf"
    r = _upload(client, tmp_path, monkeypatch, path=pdf, filename="DOC-QA-001.docx.pdf")
    assert r.status_code == 422
    assert "이미 등록되어 있습니다" in r.json()["message"]
    assert saved.read_bytes() == before


def test_upload_validates_ids_and_clearance(client, tmp_path, monkeypatch) -> None:
    assert _upload(client, tmp_path, monkeypatch, path=OK_DOCX, doc_id="../evil").status_code == 422
    assert _upload(client, tmp_path, monkeypatch, path=OK_DOCX, version="1.0").status_code == 422
    r = _upload(client, tmp_path, monkeypatch, path=OK_DOCX, security_level="대외비", emp_no=GENERAL)
    assert r.status_code == 422
    assert "보안 등급" in r.json()["message"]


def test_failed_ingest_rolls_back_new_version(client, tmp_path, monkeypatch, fake_embedder) -> None:
    import app.rag.embedder as embedder

    assert _upload(client, tmp_path, monkeypatch, path=OK_DOCX, version="v1.0").status_code == 201

    class _Broken:
        dim = 1024

        def embed_documents(self, texts):
            raise RuntimeError("모델 없음")

    monkeypatch.setattr(embedder, "get_embedder", lambda: _Broken())
    r = _upload(client, tmp_path, monkeypatch, path=OK_DOCX, version="v1.1")
    assert r.status_code == 201
    job = client.get(f"/api/v1/documents/jobs/{r.json()['job_id']}", headers=_bearer(CLEARED)).json()
    assert job["status"] == "실패"
    assert "등록을 취소했습니다" in job["message"]
    versions = client.get("/api/v1/documents/DOC-QA-001/versions", headers=_bearer(CLEARED)).json()
    assert [(v["version"], v["status"]) for v in versions] == [("v1.0", "현행")]
    assert not (tmp_path / "uploads" / "DOC-QA-001_v1.1.docx").exists()


def test_unknown_job_id_returns_404(client) -> None:
    r = client.get("/api/v1/documents/jobs/zzzzzzzz", headers=_bearer(CLEARED))
    assert r.status_code == 404
    assert r.json()["code"] == "not_found"
