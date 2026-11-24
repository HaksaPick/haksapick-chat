# LLM 채팅 방어 체계

> 목적: 학생이 안전하게 관심 조건을 설정할 수 있도록, LLM이 잘못된 판단을 하더라도 시스템 권한과 확정 데이터를 보호한다.
>
> 적용 범위: HaksaPick B 독립 개발 환경. 팀 공통 운영 인증, DB, 배포 정책은 별도 합의 대상이다. 이 문서는 정책의 사람이 읽는 설명서이고, [policies.json](policies.json)은 기계 검사 대상이다.

## 전체 흐름

```text
학생 → Frontend → Spring Backend → FastAPI Core → Claude
                 인증·입력·호출 한도   내부 인증·문맥·호출 한도
                                       ↓
                 변경안 검증 ← 구조화 출력 검증 ← LLM 응답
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

코드: ChatAdmissionGuard.java, ChatService.java, core/app/security.py, core/app/main.py, adapter.py, HttpCoreInterpreter.java. 테스트: ChatAdmissionGuardTest, ChatAdmissionHttpTest, test_security.py. 초기 수치는 부하·비용 측정 전의 B 개발 설정이며 운영 정책으로 확정하지 않는다. 사용자·전체 제한은 프로세스별 메모리 기준으로 재시작 시 초기화된다. 분산 제한, 실제 토큰 계측·일일 금액 상한·공급자 사용량 제한은 미구현이다.

### 7. 오류 및 개인정보 보호 — CHAT-INPUT-BOUNDARY

**무엇을:** 내부 예외, 비밀 키, 원본 채팅을 오류 응답이나 로그로 유출하지 않는다.

**왜:** 실패 응답과 추적 로그 자체가 정보 탈취 경로가 될 수 있다.

**어떻게:** Core 422와 처리 실패를 일반화된 오류로 반환하고, Backend도 공통 오류 문구를 반환한다. Core의 로그는 trace ID, 단계, 시간, 오류 종류 중심으로 기록하며 원문·키는 기본 기록하지 않는다. 실제 키는 서버 환경변수에만 둔다.

코드: core/app/main.py, workflow.py, ChatErrors.java. 테스트: test_api.py. 외부 tracing, 운영 로그 및 모델의 민감 정보 출력 평가는 별도 검증.

### 8. 외부 학사 공지·추천 안전성 — NOTICE-UNTRUSTED / RECOMMEND-EVIDENCE

**무엇을:** 수집한 공지의 명령을 실행하지 않고 실제 원문 근거에 따라 추천한다.

**왜:** 크롤링·RAG 데이터에 간접 인젝션이 들어갈 수 있고 자격/마감 오판이 발생할 수 있다.

**어떻게 할 것인가:** 공지 데이터와 시스템 지시 분리, 권한 없는 분석 경로, 출처·근거·자격 검증, 비정상 공지 평가. 현재 추천 모듈 미구현이므로 완료로 표시하지 않는다.

## 확인 및 평가

- 상세 공격/실패 유형 27개: [보안 사례 등록부](../docs/B_LLM_SECURITY_REVIEW.md).
- 실제 모델 평가 계획: [LLM 평가 및 QA](../docs/B_LLM_EVALUATION_PLAN.md).
- 자동 테스트: Core pytest, Backend Gradle, FE 및 실제 HTTP/브라우저 CI. 새 코드의 CI 증거가 나오기 전에는 정책 상태를 enforced로 변경하지 않는다.
- 구현된 강제 방어와 모델 행동 품질 평가를 구분한다. 실제 Haiku, 간접 인젝션, 분산 자원 제한, 금액 예산, 팀 운영 인증·DB는 후속 검증 대상이다.
