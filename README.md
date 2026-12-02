# HaksaPick B · 공지 검색과 AI 개인화

학생이 필요한 공지를 찾고, 앞으로 받을 관심 조건을 검토·승인하는 기능을 개발했습니다.
이 저장소는 B의 코드·설계·실험·QA 기록을 관리합니다.
B·C 통합 실행은 [HaksaPick-Production](https://github.com/HaksaPick/HaksaPick-Production)에서 관리합니다.

> “학부생이 지원할 수 있는 AI 인턴 공지를 찾아주고, 다음 모집도 알려줘.”
>
> **이번 검색**은 원문을 찾아 보여주고, **앞으로 받을 설정**은 변경안을 승인한 뒤 저장합니다.
> 채팅의 “네”라는 답만으로 설정을 저장하지 않습니다.

## 먼저 읽을 자료

| 알고 싶은 내용 | 자료 |
|---|---|
| B에서 무엇을 만들었습니까? | [기능과 기술 HTML](docs/presentation/HaksaPick-B-기능과-기술.html) · [온라인 안내](https://haksapick-technical-docs.vercel.app/b-guide.html) — Vercel 인증 필요 |
| 시연 중 무엇을 왜 고쳤습니까? | [검색·추천·실행 안정성 기술 회고](docs/technical-review/2026-12-02-demo-engineering-review.md) |
| 코드는 어디까지 반영했습니까? | [저장소 반영 범위와 검증](docs/technical-review/2026-12-02-publication.md) |
| 영상에서 무엇을 확인했습니까? | [장면별 기록과 캡처 8개](docs/evidence/demo-20261202/README.md) |
| 추천 시간·비용은 어떻게 더 개선합니까? | [후속 최적화 계획](docs/technical-review/2026-12-02-recommendation-optimization-plan.md) — 미적용 제안 |

## 학생이 사용하는 순서

```mermaid
flowchart LR
    Q[학생의 질문] --> S[현재 공지 검색·원문 확인]
    Q --> P[앞으로 받을 관심 조건 제안]
    P --> A[학생의 승인]
    A --> W[서버가 소유자·버전을 확인해 저장]
    W --> R[공지 공통 분석·개인별 판단]
    R --> V[맞춤 공지·확인 필요 표시]
    R --> N[유효한 추천의 C 알림 전달 후보]
```

| 검색 · 영상 00:45 | 추천 중간 결과 · 영상 03:02 |
|---|---|
| ![AI 인턴 공지 검색 결과](docs/evidence/demo-20261202/02-search.jpg) | ![처리 중 확인 필요 2건이 표시된 화면](docs/evidence/demo-20261202/08-two-review-items.jpg) |

2026-12-02 제공 영상의 캡처입니다. 검색 화면은 오른쪽 학적 정보 영역을 잘랐습니다.
마지막은 **추천 0건·확인 필요 2건**의 처리 중 상태입니다.
전체 추천 완료나 이번 수정 이후 새 C 알림 도착을 확인한 증거는 아닙니다.

## 구현과 기술

| 맡은 일 | 구현 |
|---|---|
| 대화와 화면 | React·TypeScript·Vite, 학적 정보 입력, 원문 카드, 승인·취소, 사용자별 탭 대화 |
| 요청 해석 | Claude Haiku·LangChain, 엄격한 응답 형식, 조회/설정 구분, 최대 1회 형식 보완 |
| 대화 흐름 | LangGraph, 승인 대기·후속 질문 분기. SDK·일반 Python 대체 경로 유지 |
| 답 검사 | FastAPI·Pydantic, 현재 요청의 필터 근거, 최근 결과 범위와 원문 인용 검사 |
| 검색 | SQL·BM25·한국어 두 글자 검색·학사 용어 사전. 임베딩·벡터 DB 미도입 |
| 승인과 저장 | Spring Boot·JWT·PostgreSQL, 소유권·설정 버전·중복 승인 검사 |
| 추천 | 공지 공통 분석 재사용, 개인별 조건 비교, 서버의 최종 분류, 큐·Outbox·상태 조회 |

공지의 모집 대상·마감은 공통 분석으로 재사용하고, 학생의 학적 정보·관심 조건은 따로 비교합니다.
모델의 답은 신뢰하지 않는 제안이며 최종 추천 규칙과 설정 저장은 코드에서 검사합니다.
실패·불확실한 자격·근거 없는 마감을 정상 추천으로 꾸미지 않습니다.

별도 회원가입·로그인·로그아웃 화면은 구현하지 않습니다.
기존 서버가 식별한 사용자를 전제로 하며, 요청 본문의 임의 사용자 ID를 신뢰하지 않습니다.

## 실행과 검사

B 독립 미리보기·검사용입니다. 통합 실행은 [Production 실행 안내](https://github.com/HaksaPick/HaksaPick-Production#readme)를 따릅니다.
기준 환경은 Python 3.11·Java 17·Node 22이며 macOS/Linux는 `./gradlew`를 사용합니다.

```powershell
cd core
poetry install
poetry run pytest tests -q
cd ../backend
.\gradlew.bat --no-daemon test
cd ../frontend
npm ci
npm run lint
npm test
npm run build
npm run test:browser
npm run test:connected
```

Mock·단위 검사, 실제 DB 롤백, 유료 평가와 화면 검증은 [최종 검증 기록](docs/technical-review/2026-12-02-publication.md)에서 구분합니다.
[Quality Gate](.github/workflows/quality-gate.yml)의 권한·승인·오류·비용·연결 검사를 유지합니다.

## 설계와 개발 근거

| 주제 | 문서 |
|---|---|
| 제품·계약 | [PRD v0.3](docs/PRD.md) · [API](docs/API_SPEC.md) · [데이터](docs/DATA_MODEL.md) |
| 대화·승인 | [설계](docs/B_DIALOGUE_APPROVAL_DESIGN.md) · [모듈 경계](docs/B_MODULE_ARCHITECTURE.md) |
| 추천 처리 | [파이프라인](docs/B_RECOMMENDATION_PIPELINE.md) · [추천 정책](docs/B_RECOMMENDATION_DESIGN.md) |
| 검색·모델 실험 | [검색 비교](docs/B_RETRIEVAL_EXPERIMENTS.md) · [시연 검색 개선](docs/experiments/2026-12-02-search-task-improvement.md) · [형식 개선](docs/AI_OUTPUT_RELIABILITY.md) |
| 실행 상태 | [추천 상태 API·화면 계약](docs/RECOMMENDATION_PROGRESS.md) |
| QA·측정 | [회차별 QA](docs/evidence/production-qa/README.md) · [증거 목록](docs/evidence/README.md) · [실험](docs/experiments/README.md) |
| 설명·그림 | [회고](docs/technical-review/README.md) · [그림](docs/figures/README.md) · [시각 자료 소스](docs/visual-site/README.md) |
| 개발 규칙 | [절차](docs/DEVELOPMENT_PROCESS.md) · [Quality Gate](quality/README.md) · [AGENTS.md](AGENTS.md) |
| 이전 기록 | [원본 README](archive/HyunKN-HaksaPick-README.md) · [미병합 초기 실험](archive/unmerged-chat-ui-experiment/README.md) |

과거 문서의 미구현·로컬·미커밋 표시는 해당 측정 당시의 상태입니다.
현재 게시 범위와 한계는 날짜가 명시된 최신 반영 기록을 우선합니다.
계획·설계·합성 평가를 운영 검증 완료로 해석하지 않습니다.

## Production 반영 경계

두 저장소의 Git 이력을 통째로 병합하지 않습니다.
B 공통 코드를 선택 반영하고 인증·공통 응답·C 화면·실행기 차이는 따로 검토합니다.
실행 계약과 라이선스는 정확한 경로를 명시해 반영하며 연구·발표·품질 체계는 자동 복사하지 않습니다.
자세한 내용은 [통합 규칙](INTEGRATION.md)과 [이번 반영 기록](docs/technical-review/2026-12-02-publication.md)을 따릅니다.

비밀값·환경 파일·원본 로그·DB·개인 대화는 커밋하지 않습니다.
원본 시연 영상 대신 검토한 캡처와 메타데이터를 보관했습니다.
외부 로더의 저작권은 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)에 남겼습니다.
