from __future__ import annotations

from sqlalchemy import Row, desc, or_, select
from sqlalchemy.orm import Session, joinedload

from app.models.document import Document, DocumentVersion


def list_documents(
    session: Session,
    *,
    dept_id: str | None = None,
    security_level: str | None = None,
    status: str | None = None,
    q: str | None = None,
    limit: int = 50,
) -> list[Row]:
    stmt = select(DocumentVersion, Document).join(
        Document, DocumentVersion.doc_id == Document.id
    )

    if dept_id:
        stmt = stmt.where(Document.dept_id == dept_id)
    if security_level:
        stmt = stmt.where(Document.security_level == security_level)
    if status:
        stmt = stmt.where(DocumentVersion.status == status)
    if q:
        stmt = stmt.where(
            or_(Document.title.ilike(f"%{q}%"), Document.id.ilike(f"%{q}%"))
        )

    stmt = stmt.options(joinedload(Document.dept))

    stmt = stmt.order_by(Document.id, desc(DocumentVersion.version)).limit(limit)

    return list(session.execute(stmt).all())


def get_document(session: Session, doc_id: str) -> Document | None:
    return session.get(Document, doc_id)


def add_version(session: Session, doc: Document, **fields) -> DocumentVersion:
    version = DocumentVersion(doc_id=doc.id, **fields)
    session.add(version)
    session.flush()
    return version
