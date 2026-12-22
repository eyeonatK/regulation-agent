# regulation-agent

사내 규정을 근거로 답하고, 업무 문서 초안을 만들고, 승인을 거쳐 실행하는 사내 업무 에이전트입니다.

| 화면 | 메뉴 | 하는 일 |
|---|---|---|
| 01 | 로그인 | 사번 · 비밀번호 로그인 (JWT) |
| 02 | AI 업무 도우미 | 규정 질문 → 근거 문서와 함께 답변 · (도구 사용) 업무 문서 초안 · Slack 승인 요청 |
| 04 · 05 · 06 | 문서 관리 | 문서 목록 · 버전 이력 · 재임베딩 · 새 문서 업로드 (DOCX · PDF · HWPX · XLSX · PPTX · TXT · MD · HTML) |
| 07 | 승인함 | 외부 전송(Slack) 요청을 사람이 승인 · 반려 |
| 08 | 운영 대시보드 | 질문 수 · 비용 · 응답 시간 · 근거 부족 비율 · 골든셋 정확도 |

## 실행 안내

Python 3.12 · Docker 가 필요합니다. 아래는 윈도우 PowerShell 기준입니다.

```powershell
# 1) 환경 설정 — 복사한 뒤 JWT_SECRET 을 채웁니다 (비우면 로그인이 401)
copy .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"

# 2) 패키지
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# 3) 모델 받기 (프로젝트 바로 옆 models 폴더, 약 4.6 GB)
.venv\Scripts\python scripts\download_models.py

# 4) DB 띄우고 새 DB 채우기 (시드 · 문서 적재 · 승인 요청 1건)
docker compose up -d postgres
.venv\Scripts\python scripts\bootstrap.py --approval

# 5) 서버와 화면 (각각 다른 창에서)
.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --port 8000
.venv\Scripts\python -m streamlit run frontend/app.py
```

- 전부 Docker 로 띄우려면 `docker compose up -d --build` (백엔드 `127.0.0.1:8000` · 화면 `8501`).
- `ANTHROPIC_API_KEY` 가 없어도 로그인 · 문서 관리 · 승인함 · 운영 화면은 동작합니다. 채팅에서 답변을 만드는 단계만 키가 필요합니다.
- 테스트: `.venv\Scripts\python -m pytest` (가짜 LLM 을 써서 키 없이 돌아갑니다)

## 폴더 구성

```
regulation-agent/
├── backend/               FastAPI 서버 · DB 모델 · 마이그레이션 · RAG · 에이전트 · 테스트
├── frontend/              Streamlit 화면
├── scripts/
│   ├── bootstrap.py       새 DB 를 바로 쓸 수 있게 채운다(시드 · 문서 적재 · 승인 요청 1건)
│   └── download_models.py 임베딩 · 리랭커 모델 받기
├── evals/                 골든셋 30문항 정확도 측정 (운영 대시보드 막대 그래프)
├── mcp_server/            MCP 도구 서버 — 검색 · 판 이력 도구를 Claude Desktop 같은 MCP 클라이언트에 내놓는다
├── uploads/               시드 문서 8개 — 화면에서 올린 문서도 여기에 저장된다
├── test_files/            업로드 테스트용 파일 (정상 DOCX · 깨진 DOCX · HWPX · PPTX · XLSX)
├── docker/                배포용 Dockerfile 두 개 (백엔드 · 화면)
├── docker-compose.yml     DB · 백엔드 · 화면 컨테이너 구성
├── .env.example           환경 설정 예시 — 복사해서 .env 를 만든다
└── requirements.txt       Python 3.12 패키지 목록
```

모델(약 4.6 GB)은 이 폴더 안이 아니라 **바로 옆 `models` 폴더**에 둡니다. (아래는 윈도우 예시 · 맥은 `~/dev/regulation-agent` 와 `~/dev/models`)

```
C:\dev\
├── regulation-agent\
└── models\
    ├── bge-m3\
    └── bge-reranker-v2-m3\
```

## 질문 한 건이 지나가는 길

```
검색 ─(근거 부족)─▶ 질문 고치기(호텔비→숙박비) ─▶ 다시 검색 (최대 2번)
  │                                              └─(그래도 부족)─▶ 「근거를 확인하지 못했습니다」 (모델 호출 없음)
  └─(근거 충분)─▶ 근거 문서 판 확인 ─▶ 답변 체인(형식 검증 · 최대 3회)
                                     └ 도구 사용 체크 시: 도구 루프(판 이력 · 초안 · Slack 승인 요청) ─▶ 필요하면 초안
```

순서는 LangGraph 의 supervisor 그래프가 정합니다(`backend/app/agent/`, `backend/app/services/chat_service.py`).

## 선택 기능

- **Upstage 문서 파서** — `.env` 에 `UPSTAGE_API_KEY` 를 넣으면 업로드한 PDF · DOCX · PPTX · XLSX 를 Upstage 로 읽습니다(표 구조 · 스캔본 OCR). 실패하면 로컬 파서로 읽습니다.
- **MCP 서버** — 로컬 실행 상태(DB 켜짐 · `.venv` 활성화)에서 `python mcp_server/server.py` 로 뜹니다. Claude Desktop 의 설정(`claude_desktop_config.json`)에 아래처럼 등록하면 대화에서 사내 규정 검색을 씁니다. MCP 에는 로그인이 없으므로 「일반」 등급 문서만 보입니다.

윈도우

```json
{
  "mcpServers": {
    "regulation-agent": {
      "command": "C:\\dev\\regulation-agent\\.venv\\Scripts\\python.exe",
      "args": ["C:\\dev\\regulation-agent\\mcp_server\\server.py"]
    }
  }
}
```

맥 (`<이름>` 은 `whoami` 로 확인)

```json
{
  "mcpServers": {
    "regulation-agent": {
      "command": "/Users/<이름>/dev/regulation-agent/.venv/bin/python",
      "args": ["/Users/<이름>/dev/regulation-agent/mcp_server/server.py"]
    }
  }
}
```

- **실행 기록 조회** — `GET /api/v1/chat/runs/{run_id}` (본인 기록만 · 관리자는 모두). 응답의 `run_id` 로 질문 · 답변 · 상태 · 걸린 시간을 다시 봅니다.

## 테스트 계정 (비밀번호 모두 `regagent2026!`)

| 사번 | 이름 | 역할 | 보안 등급 |
|---|---|---|---|
| 2019-0412 | 김민준 | 일반 | 일반 |
| 2014-0088 | 정현우 | 팀장 (승인 가능) | 3급 |
| 2011-0003 | 한서영 | 관리자 | 대외비 |
