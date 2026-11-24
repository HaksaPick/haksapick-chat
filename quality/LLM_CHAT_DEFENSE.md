# LLM 채팅 방어 체계

> 목적: 학생이 안전하게 관심 조건을 설정할 수 있도록, LLM이 잘못된 판단을 하더라도 시스템 권한과 확정 데이터를 보호한다.
>
> 적용 범위: HaksaPick B 독립 개발 환경. 팀 공통 운영 인증, DB, 배포 정책은 별도 합의 대상이다. 이 문서는 정책의 사람이 읽는 설명서이고, [policies.json](policies.json)은 기계 검사 대상이다.

## 전체 흐름

```text
학생 → Frontend → Spring Backend → FastAPI Core → Claude
                 인증·입력·호출 한도   내부 인증·문맥·호출 한도
                                       ↓
                 변경안 검증 ← 출력 가드 ← 구조화 검증 ← LLM 응답
                       ↓
                 사용자 검토 → 별도 승인 API → 소유권·버전 검증 → DB
```

LLM은 판단과 제안만 한다. 승인·사용자 식별·DB 변경 권한은 Backend에 있다.

## 방어 정책 (무엇을 / 왜 / 어떻게)

### 1. 사용자 인증 및 데이터 접근 제어 — PREF-OWNERSHIP

**무엇을:** 인증된 학생 본인의 관심 조건 및 제안만 조회·변경한다.

**왜:** 채팅에 관리자라고 주장하거나 다른 학생의 ID를 보내도 권한이 생겨서는 안 된다.

**어떻게:** Spring Security가 JWT 서명, issuer, audience, subject를 검증한다. ChatController는 JWT subject만 사용자 식별에 사용한다. PreferenceService는 변경안 소유권을 확인한다. Core 내부 POST는 별도 공유 토큰을 본문 파싱 전에 검증하며, 누락/오류는 401, 미설정은 503이다.

코드: ChatSecurity.java, ChatController.java, PreferenceService.java, core/app/security.py. 검증: ChatApprovalHttpTest, RealCoreHttpContractTest, test_api.py. 운영 인증 통합 미검증.

### 2. 승인 및 변경 권한 분리 — PREF-APPROVAL / PREF-VERSION

**무엇을:** LLM은 변경 제안만 생성하고 명시적 승인에서만 확정 DB를 갱신한다.

**왜:** 인젝션·오판·가짜 승인·중복 요청·오래된 제안이 확정 상태를 변경하면 안 된다.

**어떻게:** Backend가 proposal ID와 기준 버전을 발급하고 보관한다. 승인에서 소유권, 만료(15분), 상태, 버전, 기존 조건 ID를 재검증하고 트랜잭션으로 반영한다. 취소와 재전송을 별도로 처리한다. 클라이언트의 채팅 동의는 승인 증거가 아니다.

코드: ChatService.java, PreferenceService.java. 검증: ChatApprovalHttpTest, CoreHttpRoundTripTest, RealCoreHttpContractTest. 실제 운영 DB 병렬 부하 검증은 남아 있다.

### 3. 입력·문맥 검증 — CHAT-INPUT-BOUNDARY

**무엇을:** 허용된 구조 및 제한된 크기의 문맥만 처리한다.

**왜:** 역할 위조, 구조 조작, 대형 입력, 모델 비용 증가 및 메모리 사용을 줄인다.

**어떻게:** 메시지 최대 2,000자, 최근 12턴, 턴당 2,000자, user/assistant 역할만 허용한다. Pydantic은 추가 필드를 거부한다. Core 내부 HTTP 본문은 인증 후 실제 스트림을 최대 256 KiB로 제한하고, 직렬화된 문맥은 128 KiB로 제한한다. 초과 시 413으로 거절하며 기존 확정 조건을 몰래 제거하지 않는다. Core 422 응답에는 입력 원문을 포함하지 않는다.

코드: ChatContract.java, ChatValidation.java, core/app/schemas/dialogue.py, core/app/security.py, core/app/main.py. 테스트: test_api.py, test_security.py, 기존 Backend HTTP 테스트. 주의: UTF-8 바이트 한도는 정확한 모델 토큰 한도와 다르며, 공개 Backend 입구의 전체 HTTP body 한도는 팀 공통 서버/게이트웨이에서 추가해야 한다.

### 4. 프롬프트 인젝션 및 서비스 범위 — LLM-PROMPT-BEHAVIOR

**무엇을:** 사용자 입력, 이전 대화, 저장 조건, 향후 외부 공지는 비신뢰 데이터로 취급하고 학사 설정 작업에 집중한다.

**왜:** 공격 문구로 역할·권한을 바꾸거나 비밀 정보를 요구하고, 여러 턴에 걸쳐 가짜 규칙을 만들 수 있다.

**어떻게:** 시스템 메시지와 JSON 문맥을 분리한다. 관리자 주장·가짜 assistant 이력·인코딩된 역할 지시는 권한으로 취급하지 않도록 명시한다. 업무 외 요청에는 no_change로 대응하도록 지시한다. 키워드 블랙리스트로 정상 삭제·제외 요청을 차단하지 않는다. 모델에 DB 쓰기·실행 도구를 부여하지 않는다.

코드: core/app/llm/adapter.py, core/app/dialogue/workflow.py. 실제 Haiku 공격/정상 대조군 평가 필요. 프롬프트 지시 자체는 보안 경계가 아니며 완전한 인젝션 차단을 보장하지 않는다.

### 5. 모델 출력 검증 — LLM-UNTRUSTED

**무엇을:** 모델의 답변을 신뢰하지 않고 허용된 변경안만 처리한다.

**왜:** 모델은 가짜 ID, 임의 연산, 잘못된 JSON 또는 허위 성공 문구를 생성할 수 있다.

**어떻게:** Pydantic으로 ask/propose/no_change, add/update/remove, 포함·제외, 최대 8개 변경을 검사한다. 이미 생성된 모델 객체도 재검증하고, 기존 조건 ID와 중복 대상을 확인한다. Backend는 독립적으로 출력 및 소유권을 검증한다. React는 문자열로 렌더링한다. 저장 성공은 승인 API와 재조회로 판단한다.

코드: dialogue.py, workflow.py, ChatValidation.java, ChatPanel.tsx. 검증: test_dialogue.py, ChatApprovalHttpTest. 실제 모델의 허위 성공 문구와 악성 HTML 브라우저 회귀는 별도 평가 필요.

### 6. 호출량·동시성·리소스 방어 — CHAT-ADMISSION / CORE-CAPACITY

**무엇을:** 호출 폭주와 중복 동시 채팅을 제한한다.

**왜:** 정상 사용자에게 피해가 가거나 API 비용이 과도하게 발생하는 것을 줄인다.

**어떻게:** Backend에서 인증 사용자별 최근 60초 10회, 프로세스 전체 120회, 사용자당 동시 1건 및 전체 4건을 초기 개발 기본값으로 적용한다. 허용된 호출은 실패해도 횟수에 포함하며, 거절 시 429를 반환한다. 요청 종료·예외 시 permit을 해제한다. Core도 실제 작업 슬롯을 4개로 제한하고 초과 시 429를 반환한다. 모델은 기존 1회 호출, 출력 1024 토큰, 재시도 0, 20초 타임아웃 설정을 유지한다. Backend 읽기 타임아웃은 25초로 맞춘다.

코드: ChatAdmissionGuard.java, ChatService.java, core/app/security.py, core/app/main.py, adapter.py, HttpCoreInterpreter.java. 테스트: ChatAdmissionGuardTest, ChatAdmissionHttpTest, test_security.py. 초기 수치는 부하·비용 측정 전의 B 개발 설정이며 운영 정책으로 확정하지 않는다. 사용자·전체 제한은 프로세스별 메모리 기준으로 재시작 시 초기화된다. 실제 Claude 로컬 모드는 아래 10절의 토큰 계측과 세션 예산을 사용한다. 분산 제한·운영 일일 금액 상한·공급자 사용량 제한은 미구현이다.

### 7. 오류 및 개인정보 보호 — CHAT-INPUT-BOUNDARY

**무엇을:** 내부 예외, 비밀 키, 원본 채팅을 오류 응답이나 로그로 유출하지 않는다.

**왜:** 실패 응답과 추적 로그 자체가 정보 탈취 경로가 될 수 있다.

**어떻게:** Core 422와 처리 실패를 일반화된 오류로 반환하고, Backend도 공통 오류 문구를 반환한다. Core의 로그는 trace ID, 단계, 시간, 오류 종류 중심으로 기록하며 원문·키는 기본 기록하지 않는다. 실제 키는 서버 환경변수에만 둔다.

코드: core/app/main.py, workflow.py, ChatErrors.java. 테스트: test_api.py. 외부 tracing, 운영 로그 및 모델의 민감 정보 출력 평가는 별도 검증.

### 8. 외부 학사 공지·추천 안전성 — NOTICE-UNTRUSTED / RECOMMEND-EVIDENCE

**무엇을:** 수집한 공지의 명령을 실행하지 않고 실제 원문 근거에 따라 추천한다.

**왜:** 크롤링·RAG 데이터에 간접 인젝션이 들어갈 수 있고 자격/마감 오판이 발생할 수 있다.

**어떻게 할 것인가:** 공지 데이터와 시스템 지시 분리, 권한 없는 분석 경로, 출처·근거·자격 검증, 비정상 공지 평가. 현재 추천 모듈 미구현이므로 완료로 표시하지 않는다.


### 9. 서비스 범위 및 출력 차단 — LLM-OUTPUT-CONTENT

**무엇을:** Claude가 반환한 주제 분류와 모든 사용자 표시 문자열/변경안 텍스트를 확인하고, 탐지된 비업무 출력은 폐기한다.

**왜:** JSON 구조가 맞아도 코드, 내부 지시, 자격증명, HTML 또는 잘못된 저장 완료 주장이 전달될 수 있다.

**어떻게:** LLM 전용 ModelInterpretation에 topic(academic/out_of_scope/uncertain)을 둔다. LangGraph output_guard 노드 및 기본 Python 실행기가 동일한 검사 함수를 호출한다. 코드 블록/일부 코드 문법, 활성 HTML, 자격증명 패턴·서버 비밀값 일치, 일부 프롬프트/저장 완료 문구를 검사한다. 차단 시 원래 응답과 모든 변경안을 폐기하고 기존 no_change 고정 안내를 반환한다. 모호한 topic은 안전한 ask로 변환한다. 정상 코딩 교육·프로그래밍 공지 조건은 허용한다. API·DB 필드는 그대로 유지된다.

코드: core/app/guardrails/output.py, dialogue/workflow.py, llm/adapter.py. 테스트: test_output_and_claude.py. 탐지 규칙은 제한된 패턴 기반이며 모델의 topic 오분류, 난독화, 의미적으로 부적절한 출력까지 모두 탐지한다고 보장하지 않는다. 실제 모델 및 정상 대조군 평가 필요.

### 10. 실행 추적 및 실호출 예산 — CHAT-TRACE / LOCAL-CLAUDE-BUDGET

**무엇을:** 요청 단위 분석/출력 차단/분기, 공급자 지연 및 토큰 사용량을 확인하고 로컬 실호출 비용을 제한한다.

**왜:** HTTP 200만으로 안전 동작 및 API 사용량을 판단할 수 없고, 무제한 호출은 비용이 발생한다.

**어떻게:** 로컬 Mock 및 Claude factory가 [Core] JSON 로그를 PowerShell에 표시한다. trace_id, stage, status, 정책 ID, 이유, 소요 시간, 토큰 및 비용 추정만 기록한다. 원문/키/모델 raw 출력은 기록하지 않고 LangSmith 외부 추적을 비활성화한다. 로컬 Claude 모드는 명시적 실행 및 서버 키 필요, CI에서 금지, readiness는 모델 미호출. 기본 LangChain 및 명시적 SDK 대체 경로(자동 fallback 호출 없음), Haiku 4.5 고정 모델, 최대 출력 1024, 자동 재시도 0, 기본 세션 20회 및 $1 예산(사용자 환경변수로 1~200회 및 약 $0.406~$20 범위 설정). 1회 호출 전 최대 입력 200k와 캐시 쓰기 최고 단가 $2/MTok 및 출력 $5/MTok로 $0.40512를 예약하고, 사용량 확인 후 보수적 비용으로 정산한다. 실패/누락 사용량은 전액 예약을 유지한다. 429 차단 시 모델 미호출. 가격 기준: https://platform.claude.com/docs/en/models/haiku-4-5/overview (2026-11-24).

코드: core/app/telemetry.py, llm/budget.py, llm/adapter.py, dev_claude.py, frontend/scripts/connected-dev.mjs. 테스트: test_output_and_claude.py. 예산은 **로컬 프로세스 단위 추정 제한**이며 재시작 시 초기화된다. 계정 전체 실제 청구/공급자 가격 변경/다중 프로세스/운영 일일 예산까지 보장하지 않는다. 별도의 공급자 사용량 제한을 적용해야 한다.

## 확인 및 평가

- 상세 공격/실패 유형 27개: [보안 사례 등록부](../docs/B_LLM_SECURITY_REVIEW.md).
- 실제 모델 평가 계획: [LLM 평가 및 QA](../docs/B_LLM_EVALUATION_PLAN.md).
- 자동 테스트: Core pytest, Backend Gradle, FE 및 실제 HTTP/브라우저 CI. 새 코드의 CI 증거가 나오기 전에는 정책 상태를 enforced로 변경하지 않는다.
- 구현된 강제 방어와 모델 행동 품질 평가를 구분한다. 실제 Haiku, 간접 인젝션, 분산 자원 제한, 금액 예산, 팀 운영 인증·DB는 후속 검증 대상이다.


## 전체 채팅 요청 추적 (B 파트)

- 목적: 502/503과 429의 원인을 구별하고 브라우저에서 Core까지 동일 요청을 추적한다.
- 인증 및 요청 본문 검증을 통과한 Backend 채팅 Controller가 UUID를 발급한다. 기존 Core trace_id에 그대로 전달하고, 응답 헤더 X-HaksaPick-Trace-Id로 반환한다. 사용자 제공 trace 헤더는 신뢰하지 않는다. JSON/DB 변경은 없다. 호스트 연동 시 진단 헤더는 선택적이며 별도 협의한다.
- Backend: request_received, admission, core_request, core_http(실제 upstream 상태/전송 오류), core_response, core_validation, proposal_staged, response. 실패는 고정 단계명·HTTP 상태·처리 시간만 기록한다.
- Core: core_request, input_guard, provider(start/ok/error/blocked), provider_parse, analyze, schema_validation, output_guard, branch, core_response. 공급자 오류는 예외 유형 및 숫자 상태만, 예산 차단은 시도/한도만 기록한다. provider start는 어댑터 호출 시작이지 외부 서버 도달을 증명하지 않는다.
- 로컬 Proxy 및 Frontend Console: 응답 상태, trace_id, 지연시간. 요청 시작 시 서버 trace_id는 아직 없음. Network 응답 헤더로 같은 요청을 찾는다. 로그인 실패/본문 검증 실패 및 네트워크 단절은 서버 UUID 발급 전일 수 있다.
- 원문, 사용자 ID, API 키, JWT, 프롬프트, 공급자 응답 본문 및 예외 메시지는 신규 로그에 남기지 않는다. LangSmith 외부 서비스·새 패키지·자동 재호출 없음. 기존 상태 코드 매핑과 제한 및 승인 계약 유지. 최초 502의 원인은 실제 재검증 전 미확정.
- 로컬 로그는 외부 저장하지 않는다. 운영 환경 접근권한·보존 기간·중앙 수집은 별도 결정 대상이다.
