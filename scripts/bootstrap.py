from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import select

from app.db.seed import seed_all
from app.db.session import session_scope
from app.models import DocumentVersion


def step_seed() -> None:
    print("1) 시드 :", seed_all())


def step_checkpointer() -> None:
    from app.db.checkpoint import prepare_tables
    prepare_tables()
    print("2) 승인 저장소(체크포인트 표) : 준비됨")


def step_ingest(force: bool) -> None:
    from app.services import document_service
    with session_scope() as s:
        todo = [(v.doc_id, v.version, v.file_path, len(v.chunks))
                for v in s.scalars(select(DocumentVersion)
                                   .order_by(DocumentVersion.doc_id, DocumentVersion.version))]
    print(f"3) 문서 적재 : 버전 {len(todo)}개 — 현행 7 · 만료 1 (처음에는 모델을 여느라 1~2분 걸린다)")
    ok = fail = 0
    for doc_id, version, path, have in todo:
        if have and not force:
            print(f"   - {doc_id} {version} : 청크 {have}개 있음 — 건너뜀")
            continue
        if not path or not Path(path).exists():
            print(f"   ✗ {doc_id} {version} : 파일 없음 ({path}) — uploads/ 를 확인")
            fail += 1
            continue
        t0 = time.perf_counter()
        try:
            out = document_service.ingest_document(doc_id=doc_id, version=version, path=path)
            print(f"   ✓ {doc_id} {version} : 청크 {out['chunks']} · 표 {out['tables']} · {time.perf_counter() - t0:.1f}초")
            ok += 1
        except Exception as exc:
            print(f"   ✗ {doc_id} {version} : {exc}")
            fail += 1
    print(f"   적재 {ok} · 실패 {fail}")


def step_approval() -> None:
    from app.db.checkpoint import open_checkpointer
    from app.services import approval_service
    with open_checkpointer() as cp:
        out = approval_service.request_approval(
            text="부산 출장(2박 3일) 신청서 승인 요청 — 테스트", requester_id=1, checkpointer=cp)
    print(f"4) 승인 요청 : {out['req_id']} · {out['status']} — 정현우(2014-0088)로 로그인해 승인함에서 처리")


def main() -> int:
    ap = argparse.ArgumentParser(description="새 DB 를 테스트할 수 있는 상태로")
    ap.add_argument("--skip-ingest", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--approval", action="store_true")
    a = ap.parse_args()
    step_seed()
    step_checkpointer()
    if a.skip_ingest:
        print("3) 문서 적재 : 건너뜀(--skip-ingest) — 검색 질문은 「근거 부족」으로 답한다")
    else:
        step_ingest(a.force)
    if a.approval:
        step_approval()
    print("끝.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
