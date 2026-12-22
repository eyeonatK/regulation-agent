from __future__ import annotations

from datetime import date, timedelta
from uuid import uuid4

from app.core.exceptions import NotFound, ValidationFailed
from app.db.session import session_scope
from app.models.document import Document, DocumentVersion
from app.repositories import document_repo


def _to_out(version: DocumentVersion, document: Document) -> dict:
    return {
        "doc_id": document.id,
        "title": document.title,
        "dept": document.dept.name,
        "version": version.version,
        "security_level": document.security_level,
        "file_format": version.file_format,
        "status": version.status,
        "effective_from": version.effective_from,
        "expires_at": version.expires_at,
        "index_status": version.index_status,
        "index_progress": version.index_progress,
    }


def list_documents(
    *,
    dept_id: str | None = None,
    security_level: str | None = None,
    status: str | None = None,
    q: str | None = None,
    limit: int = 50,
) -> list[dict]:
    with session_scope() as s:
        rows = document_repo.list_documents(
            s,
            dept_id=dept_id,
            security_level=security_level,
            status=status,
            q=q,
            limit=limit,
        )
        return [_to_out(version, document) for version, document in rows]


def get_document(*, doc_id: str) -> dict:
    with session_scope() as s:
        document = document_repo.get_document(s, doc_id)
        if document is None:
            raise NotFound(f"문서를 찾을 수 없습니다: {doc_id}")
        current = document.current
        if current is None:
            raise NotFound(f"현행 버전이 없습니다: {doc_id}")
        return _to_out(current, document)


def create_document(
    *,
    doc_id: str,
    title: str,
    dept_id: str,
    security_level: str,
    version: str,
    effective_from: date,
    file_path: str,
    file_format: str,
    owner_id: int | None = None,
    uploader_clearance: str | None = None,
) -> dict:
    from app.models import Department
    from app.rag import policy

    with session_scope() as s:
        if s.get(Department, dept_id) is None:
            raise ValidationFailed(f"없는 부서 코드입니다: {dept_id}")
        document = document_repo.get_document(s, doc_id)
        created = document is None
        if (document is not None and uploader_clearance is not None
                and not policy.clearance_allowed(uploader_clearance, document.security_level,
                                                 policy=policy.DEFAULT)):
            raise ValidationFailed("본인 보안 등급보다 높은 등급의 문서에는 새 버전을 올릴 수 없습니다.")
        if document is None:
            document = Document(
                id=doc_id,
                title=title,
                dept_id=dept_id,
                security_level=security_level,
                owner_id=owner_id,
            )
            s.add(document)
            s.flush()
        elif any(v.version == version for v in document.versions):
            raise ValidationFailed(
                f"{doc_id} 의 {version} 은(는) 이미 등록되어 있습니다. "
                "판 번호를 올려 다시 올려 주세요."
            )

        replaced = None
        for past in document.versions:
            if past.status == "현행":
                replaced = past.version
                past.status = "만료"
                past.expires_at = effective_from - timedelta(days=1)
                past.index_status = "보관"

        document_repo.add_version(
            s,
            document,
            version=version,
            status="현행",
            effective_from=effective_from,
            expires_at=None,
            file_path=file_path,
            file_format=file_format,
            index_status="대기",
        )
        return {
            "doc_id": document.id,
            "title": document.title,
            "version": version,
            "file_format": file_format,
            "file_path": file_path,
            "created": created,
            "replaced": replaced,
        }


def list_versions(*, doc_id: str) -> list[dict]:
    with session_scope() as s:
        document = document_repo.get_document(s, doc_id)
        if document is None:
            raise NotFound(f"문서를 찾을 수 없습니다: {doc_id}")
        return [
            {
                "version": v.version,
                "status": v.status,
                "effective_from": v.effective_from,
                "expires_at": v.expires_at,
                "chunk_count": v.chunk_count,
                "embed_model": v.embed_model,
                "index_status": v.index_status,
                "indexed_at": v.indexed_at,
                "searchable": v.is_searchable,
                "period": v.period,
            }
            for v in sorted(document.versions, key=lambda v: v.version, reverse=True)
        ]


def ingest_document(*, doc_id: str, version: str, path: str) -> dict:
    from app.rag import chunker, embedder, parser, store
    with session_scope() as s:
        document = document_repo.get_document(s, doc_id)
        dv = next((v for v in document.versions if v.version == version), None) if document else None
        if dv is None:
            raise NotFound(f"버전을 찾을 수 없습니다: {doc_id} {version}")
        parsed = parser.parse(path)
        if parsed is None:
            raise ValidationFailed(f"파일을 읽지 못했습니다: {path}")
        drafts = chunker.chunk(parsed)
        vectors = embedder.embed_documents([d.text for d in drafts])
        store.save_chunks(s, dv, drafts, vectors)
        dv.index_status = "완료" if dv.status == "현행" else "보관"
        dv.index_progress = 100
        dv.embed_model = embedder.model_label()
        dv.indexed_at = date.today()
        return {"chunks": len(drafts), "tables": parsed.table_count,
                "vectors": len(vectors), "summary": chunker.summarize(drafts)}


_JOBS: dict[str, dict] = {}

_STEP_NAMES = ["파일 검증", "문서 파싱", "표 → 마크다운 변환", "청킹",
               "임베딩", "검색 반영 및 현행 버전 지정"]


def start_ingest_job(*, doc_id: str, version: str, path: str,
                     kind: str = "upload", replaced: str | None = None) -> str:
    job_id = uuid4().hex[:8]
    _JOBS[job_id] = {
        "job_id": job_id, "doc_id": doc_id, "version": version, "path": path,
        "kind": kind, "replaced": replaced,
        "status": "대기", "progress": 0,
        "steps": [{"name": n, "state": "todo"} for n in _STEP_NAMES],
        "chunk_count": 0, "message": "",
    }
    return job_id


def run_ingest_job(job_id: str) -> None:
    job = _JOBS.get(job_id)
    if job is None:
        return
    try:
        job["status"] = "진행 중"
        steps = job["steps"]
        result = ingest_document(doc_id=job["doc_id"], version=job["version"], path=job["path"])
        for i in range(6):
            steps[i]["state"] = "ok"
        steps[1]["time"] = f"표 {result['tables']}개 인식"
        steps[2]["time"] = f"표 {result['tables']}개"
        steps[3]["time"] = f"{result['chunks']}청크"
        steps[4]["time"] = f"{result['vectors']}벡터"
        steps[5]["time"] = "현행 지정 완료"
        job["progress"] = int(6 / len(steps) * 100)
        job["chunk_count"] = result["chunks"]
        job["message"] = result["summary"]
        job["status"] = "완료"
    except Exception as exc:
        job["status"] = "실패"
        job["message"] = str(exc)
        try:
            if job["kind"] == "upload":
                discard_upload(doc_id=job["doc_id"], version=job["version"],
                               path=job["path"], replaced=job["replaced"])
                job["message"] += " — 등록을 취소했습니다"
            else:
                _restore_index_status(doc_id=job["doc_id"], version=job["version"])
        except Exception as cleanup_exc:
            job["message"] += f" (정리 실패: {cleanup_exc})"


def start_reindex_job(*, doc_id: str, version: str) -> str:
    with session_scope() as s:
        document = document_repo.get_document(s, doc_id)
        dv = next((v for v in document.versions if v.version == version), None) if document else None
        if dv is None:
            raise NotFound(f"버전을 찾을 수 없습니다: {doc_id} {version}")
        path = dv.file_path or ""
        dv.index_status = "재임베딩"
        dv.index_progress = 0
    return start_ingest_job(doc_id=doc_id, version=version, path=path, kind="reindex")


def get_job(job_id: str) -> dict:
    job = _JOBS.get(job_id)
    if job is None:
        raise NotFound(f"작업을 찾을 수 없습니다: {job_id}")
    return job


def check_readable(path: str) -> None:
    from pathlib import Path

    from app.rag import parser

    try:
        parser.check_parse(path)
    except ValidationFailed:
        Path(path).unlink(missing_ok=True)
        raise


def discard_upload(*, doc_id: str, version: str, path: str, replaced: str | None) -> None:
    from pathlib import Path

    with session_scope() as s:
        document = document_repo.get_document(s, doc_id)
        if document is None:
            return
        for v in list(document.versions):
            if v.version == version:
                s.delete(v)
            elif v.version == replaced:
                v.status = "현행"
                v.expires_at = None
                v.index_status = "완료" if v.chunk_count else "대기"
        s.flush()
        s.refresh(document)
        if not document.versions:
            s.delete(document)
    Path(path).unlink(missing_ok=True)


def _restore_index_status(*, doc_id: str, version: str) -> None:
    with session_scope() as s:
        document = document_repo.get_document(s, doc_id)
        dv = next((v for v in document.versions if v.version == version), None) if document else None
        if dv is not None:
            dv.index_status = "완료" if dv.status == "현행" else "보관"
            dv.index_progress = 100
