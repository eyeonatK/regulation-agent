from __future__ import annotations

from pydantic import BaseModel, Field

DOC_ID_PATTERN = r"^DOC-[A-Z]+-\d+$"


class ChatRequest(BaseModel):
    question: str = Field(
        min_length=2,
        max_length=2000,
        description="사용자 질문. 두 글자 이상 2000자 이하",
    )


class AnswerSource(BaseModel):
    doc_id: str = Field(pattern=DOC_ID_PATTERN, description="인용한 문서 번호. 예: DOC-HR-014")
    title: str = Field(description="문서 제목")
    version: str = Field(description="문서 버전. 예: v2.0")
    locator: str = Field(description="문서 안 위치. 예: 제12조 · p.6")
    score: float = Field(default=0.0, description="유사도 점수. 0~1 · 높을수록 가깝다")


class AnswerOut(BaseModel):
    answer: str = Field(description="한국어 답변 본문")
    sources: list[AnswerSource] = Field(description="답변이 인용한 근거 목록")
    enough_evidence: bool = Field(description="근거가 충분했는가. 부족하면 false")


class DraftOut(BaseModel):
    doc_type: str = Field(description="문서 양식 이름. 예: 국내출장 신청서")
    fields: dict[str, str] = Field(description="양식의 칸과 값. 값은 전부 문자열이다")
    body: str = Field(description="사람이 그대로 읽는 초안 전문")


class ApprovalRef(BaseModel):
    req_id: str = Field(description="승인 요청 번호. 예: REQ-0148")
    status: str = Field(description="요청 상태. 만든 직후에는 「대기중」")
    text: str = Field(description="팀장이 승인하면 Slack 으로 보낼 문구")


class AskOut(AnswerOut):
    run_id: str = Field(description="이 질문 한 건의 실행 번호. 예: RUN-8821")
    steps: list[dict] = Field(default_factory=list, description="검색 과정 단계 목록")
    attempts: int = Field(default=1, description="스키마 검증에 성공하기까지 부른 횟수")
    fallback_used: bool = Field(
        default=False,
        description="세 번 모두 실패해 폴백 답변으로 대체했는가",
    )
    draft: DraftOut | None = Field(default=None, description="도구가 만든 문서 초안. 없으면 null")
    approval: ApprovalRef | None = Field(default=None, description="모델이 만든 Slack 승인 요청. 없으면 null")
