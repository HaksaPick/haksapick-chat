# HaksaPick B Backend — 대화/조건 승인 1차 구현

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

## 다음 단계

1. UI에 인증된 requestApi/host response unwrap 연결 (실제 메인 통합 브랜치에서)
2. API 요청/응답 계약 확정 후 기존 C 파트의 응답 어댑터와 충돌 없는지 검증
3. DB 운영 스키마, 보존/삭제, 버전 충돌/다중 세션·동시 승인 부하 테스트
4. 실제 Core↔Claude 출력/에러 계약 및 E2E 검증
