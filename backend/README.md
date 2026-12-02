# HaksaPick B Backend — 대화/조건 승인 1차 구현

> 2026-12-02: 시연 중 수정한 B 공통 코드를 반영했습니다. 아래 초기 개발 기록과
> 현재 통합 범위는 구분합니다. [최신 반영·검증 기록](../docs/technical-review/2026-12-02-publication.md)을 먼저 확인해 주세요.
> 이 저장소의 독립 실행은 Production 통합 서버나 운영 배포를 대신하지 않습니다.

## 이번 구현 범위

Spring Boot 3.3.10 / Java 17 / JPA / H2 기반으로 B 기능을 **별도 저장소에서 테스트**하기 위한 개발용 Backend 모듈입니다.

- 인증된 JWT subject로만 사용자 구분. 요청 본문의 user_id는 사용하지 않음
- GET /api/tools/haksapick/preferences: 확정 조건과 버전 조회
- POST /api/tools/haksapick/chat: Core 해석 요청 → 구조 검증 → 변경 제안만 보관
- POST /api/tools/haksapick/proposals/{proposalId}/approve: 소유권·버전·만료·중복 승인 확인 후 트랜잭션 저장
- POST /api/tools/haksapick/proposals/{proposalId}/cancel: 조건 수정 없이 제안 취소
- 검증에 실패한 Core 답변 또는 Core 장애는 설정을 변경하지 않고 오류 반환

## 주요 제약 (실제 배포 전 반드시 해결)

- **개발용 저장소**입니다. H2 파일 DB, JPA ddl-auto=update, 대화 원문 보존 정책 미확정 상태를 운영 환경으로 간주하지 마세요.
- 데이터 보존·삭제, 운영 DB 종류/마이그레이션, 플랫폼 CommonResponse, Spring 인증 통합은 팀 협의 후 확정해야 합니다.
- 기존 메인 프로젝트에는 이미 보안·응답 공통 계층이 있으므로 이 저장소의 bootstrap BChatApplication, ChatSecurity, 설정과 Gradle 프로젝트를 통째로 복사하지 않습니다.
- 통합은 B 담당 chat 패키지(코드/테스트)만 선택하고, 보안과 응답 설정은 기존 메인 시스템에 연결할 예정입니다.
- 현재 chat API 경로와 DTO는 초안입니다. Core의 /internal/haksapick/interpret API는 이미 있으며 Core token으로만 접근합니다.
- Chat history는 현재 요청에 포함된 최대 12개 메시지만 전달하며 서버에 저장하지 않습니다. History의 내용은 클라이언트 제공 비신뢰 데이터입니다.
- 실제 API 인증은 issuer, audience, JWKS URI가 설정되지 않으면 시작되지 않습니다.

## 실행과 CI 테스트

~~~powershell
cd backend
.\gradlew.bat test
~~~

CI는 GitHub Quality Gate의 backend-tests 작업에서 동일한 JUnit 테스트를 실행합니다. 이 테스트는 Mock Core와 Mock JWT를 사용하며 실제 Anthropic API나 민감 정보가 필요하지 않습니다.

서비스 실행에는 환경변수 B_JWT_ISSUER, B_JWT_AUDIENCE, B_JWT_JWKS_URI, B_CORE_URL, HAKSAPICK_CORE_INTERNAL_TOKEN과 별도 승인된 DB 설정이 필요합니다. 저장소에 토큰 실값을 커밋하지 않습니다.

## Spring Backend ↔ Core HTTP 계약 검증

이번 변경은 **Backend만** 수정하며 Python Core 구현 및 Frontend 파일을 변경하지 않습니다.

### 기본 회귀 테스트 — 별도 Python 서버 없이 자동 실행

~~~powershell
cd backend
.\gradlew.bat test
~~~

- `CoreHttpRoundTripTest`는 로컬 임시 포트에 HTTP 서버를 띄웁니다. 실제 `HttpCoreInterpreter`를 통해 전송하므로 Java의 CoreInterpreter Mock을 사용하지 않습니다.
- 실제 JSON, 내부 토큰 헤더, 최근 대화 및 확정 조건 전송, 변경안 생성과 승인 후 DB 적용을 검사합니다.
- 비인증 접근, ask/no_change, 잘못된 연산, 인증 실패/422/503/잘못된 JSON을 검사하고 확정 설정 불변을 확인합니다.
- **중요:** 이 임시 서버는 JUnit의 테스트 서버이지 Python FastAPI 프로세스가 아닙니다. 기본 CI 성공만으로 실제 Python 통합을 검증했다고 주장하지 않습니다.

### 실제 Python FastAPI Mock을 사용하는 네트워크 테스트

Quality Gate의 backend-tests Job은 기존 오프라인 테스트에 더해 실제 FastAPI Mock 프로세스를 띄우는 별도 단계를 실행합니다. 다음 명령으로 같은 검증을 재현할 수 있습니다 (Python 3.11, Java 17, Poetry 필요).

~~~powershell
cd core
poetry install
poetry run python ../scripts/run_backend_core_contract.py
~~~

임시 루프백 포트와 토큰을 생성하고, 실제 HTTP readiness 및 잘못된 토큰 401을 확인한 뒤 `RealCoreHttpContractTest`만 다시 실행합니다. JUnit XML에서 최소 3개 테스트가 실제 실행됐고 skip/failure/error가 없는지 확인하며, 종료 시 Core 프로세스를 정리합니다. Claude 키와 운영 DB는 사용하지 않습니다. 아래 두 터미널 방식은 수동 재현용입니다.

아래는 Windows PowerShell에서 Core와 Backend를 별도 터미널로 실행하는 방법입니다.
Mock Core는 로컬 전용이며 실제 Claude API나 사용자 DB에 접근하지 않습니다.

**PowerShell 터미널 A — Core 서버 실행**

~~~powershell
cd "C:\Users\hi\Desktop\projects_2026\haksapick-chat\core"
$env:HAKSAPICK_ENABLE_DEV_MOCK = "1"
$env:HAKSAPICK_CORE_INTERNAL_TOKEN = "local-test-secret-use-only-on-your-pc"
poetry install
poetry run uvicorn app.dev_mock:create_dev_app --factory --host 127.0.0.1 --port 8000
~~~

**PowerShell 터미널 B — Spring Backend에서 실제 FastAPI로 HTTP 요청**

~~~powershell
cd "C:\Users\hi\Desktop\projects_2026\haksapick-chat\backend"
$env:B_TEST_CORE_URL = "http://127.0.0.1:8000/internal/haksapick/interpret"
$env:B_TEST_CORE_TOKEN = "local-test-secret-use-only-on-your-pc"
.\gradlew.bat test --tests "com.haksapick.chat.RealCoreHttpContractTest" --rerun-tasks
~~~

이 테스트는 `MockMvc`로 Spring 채팅 API를 호출하고, **실제 RestClient → FastAPI Mock Core 서버**로 요청을 보낸 다음, 제안·별도 승인·확정 조건 조회 및 ask/no_change 처리를 확인합니다.
실제 Claude를 호출하지 않습니다. Gradle 테스트용 H2 인메모리 DB를 사용하며 운영 DB에는 접근하지 않습니다.

`B_TEST_CORE_URL`이 없으면 `RealCoreHttpContractTest`는 **명시적으로 건너뜁니다(활성화된 실제 Core 통합 테스트 아님)**. 이 테스트는 이 값이 설정됐을 때만 실행됩니다.
Core 서버의 토큰과 `B_TEST_CORE_TOKEN`은 일치해야 하고 외부 서버로 테스트하면 안 됩니다. 토큰 값을 GitHub에 커밋하지 마세요.

### HTTP 실패 응답

| Core 문제 | Spring 응답 |
|---|---|
| Core 요청이 잘못됐다는 400/422, 잘못된 JSON | 502 Bad Gateway (계약 불일치) |
| Core 인증 실패 401, 서비스 503, 네트워크 연결 실패/타임아웃 | 503 Service Unavailable |
| 잘못된 Core 조건 변경 명령 | 502 Bad Gateway (변경안 저장 안 함) |

정상 Core 응답은 **확정 조건을 직접 변경하지 않으며**, 별도 Backend 승인 API에서만 DB를 갱신합니다.
운영 환경에서는 별도 인증, DB 마이그레이션, 로그/모니터링 및 API 래퍼 합의가 필요합니다.
## 다음 단계

1. UI에 인증된 requestApi/host response unwrap 연결 (실제 메인 통합 브랜치에서)
2. API 요청/응답 계약 확정 후 기존 C 파트의 응답 어댑터와 충돌 없는지 검증
3. DB 운영 스키마, 보존/삭제, 버전 충돌/다중 세션·동시 승인 부하 테스트
4. 실제 Core↔Claude 출력/에러 계약 및 E2E 검증
