# B 추천 실행·연동 운영 가이드 (개발 계약)

> **사용자 존재 전제 (2026-11-27 사용자 확정):** HaksaPick에는 별도의 회원가입·로그인·로그아웃 기능/화면/흐름을 구현하지 않는다. 이미 존재하고 서버에서 식별 가능한 사용자가 서비스를 이용한다고 가정한다. 최초 서비스 진입/기존 사용자 문맥에서 학적 정보 및 확정 관심 조건을 조회하고, 필요 시 설정 및 추천을 실행한다. 독립 검증에서는 명시적으로 격리된 가상 사용자 문맥을 사용한다. 사용자 식별·소유권·데이터 분리 및 기존 공통 Backend 인증 계약은 유지하며, 임의의 클라이언트 user_id 신뢰나 인증 우회로 해석하지 않는다.

2026-11-27 KST / feat/team-integration.
B 코드와 B 전용 Supabase 스키마만 변경. A/C 저장소 및 기존 A 테이블은 변경하지 않았다.
기본 비활성 상태이며 실제 유료 모델 호출·알림 송신을 자동 활성화하지 않는다.
**최종 구조는 B/C가 하나의 Spring Boot 애플리케이션에 통합되는 구조다.**
독립 실행은 개발 검증용이다. B↔C는 내부 Java 서비스 호출이 기본이며 별도 HTTP/JWT를 요구하지 않는다.
Frontend→Backend 사용자 JWT, Backend→Python Core 인증, 외부 A 수집 이벤트 인증은 유지한다.

## 1. 실행 계기 및 담당자

| 계기 | 호출 | 처리 |
|---|---|---|
| C 기존 사용자 서비스 진입(필요 시)/수동 추천 갱신 | RecommendationIntegrationService.enqueue(authenticatedOwner); 필요 시 기존 refresh HTTP 경로를 사용자 API로 사용 | 공통 Backend가 검증한 JWT sub로 한 사용자 작업 등록 |
| A 신규/수정 수집 완료 | POST /api/tools/haksapick/internal/recommendations/notices-changed | 서비스 JWT scope recommendation:enqueue, 변경 ID 배열 최대 100개; 활성 출처 변경이면 모든 검증된 연결 사용자 작업 등록 |
| B 관심 조건 승인 | PreferenceService.approve | 설정 변경과 작업 등록 같은 DB 트랜잭션, 중복 승인에는 재등록 없음 |
| 주기적 보충 | RecommendationWorker.recovery | 5분마다 최대 100명, 최근 확인 후 6시간 지난 완료 작업 및 신규 연결 사용자 |

A 이벤트 예시: {"notice_ids":[3760,3761]}. 원문과 사용자의 권한은 DB에서 다시 확인한다.
A는 새/수정 공지 DB commit 이후에 이벤트를 보내고, C는 기존 사용자 서비스 진입 시 기존 결과부터 읽고 필요한 경우 refresh를 요청한다. 로그인 이벤트는 요구하지 않는다.
A의 기존 API는 신규 ID를 반환하지만 수정 ID 전달/콜백은 아직 A 담당자가 연결해야 한다.
이벤트 경로는 B의 제안·구현 계약으로 C/A 팀에 공유; 다른 저장소 수정 및 운영 합의 완료가 아니다.

## 2. 처리량과 비용 제한

- b_recommendation_job: 사용자당 한 행, generation으로 중복/실행 중 새 요청 병합.
- DB 전역 worker gate lease 5분. 5초 간격으로 한 사용자·공지 한 건씩 실행.
  외부 모델 호출은 DB 트랜잭션 밖에서 수행. 저장 전 lease, 사용자 설정, 원문/활성 출처 재검증.
- b_recommendation_daily_budget: KST 날짜별 개인화 공지 평가 시도 30건 기본, 1~100 설정 가능.
  paid 실행 전에 원자적으로 예약, 실패해도 환불하지 않는다.
  공통+개인 모델 최대 2회/건(캐시 히트면 1회). Core의 별도 기존 프로세스 예산도 유지.
  이 수치는 운영 SLA 또는 실제 비용 측정이 아니라 보수적인 개발 기본값이다.
- 전체 활성 수집 출처 중 게시/갱신 최근 90일(7~365일 설정). SQL에서 기존 정상 결과의
  사용자/설정/원본/게시판/날짜/digest/정책 버전 일치 시 제외한다.
  실패는 1시간 냉각 후 재대상, 배치 통신/검증 실패는 지수 backoff 5회 후 주기 복구.
- 최대 30건/120KiB 후보를 무과금 Core rank API로 정렬하고 한 건만 개인화 평가.
  기존 rank의 BM25 Bigram 및 관련어 확장을 재사용하며 모든 ID의 순서 검증.
- B_RECOMMENDATION_DEFER_LEXICAL_MISSES=true일 때만 score=0 후보를 별도
  b_recommendation_deferred에 6시간 보류. 같은 스냅샷은 한 번만 보류, 도래 후 재대상.
  not_relevant로 기록하지 않으며 보류/예산/처리량 때문에 6시간 내 추천을 보장하지 않는다.
  기본 false: 기존 검색 평가가 모든 저점수 후보의 안전한 제외를 입증하지 않았기 때문.
- 공통 의미 분석 캐시 b_notice_analysis에는 공지 ID, 해시/게시판/게시일로 식별한
  스냅샷, 분석 revision(모델·프롬프트 해시·어댑터), 검증된 공통 분석 JSON만 저장.
  다른 사용자도 동일한 공개 원본일 때만 재사용. Core가 매번 출처·버전·근거를 재검증.
  개인화 판단은 사용자 간 공유하지 않는다. 개인화 정책 변경 시 B_RECOMMENDATION_POLICY_REVISION을 갱신.
- 공지 입력 한도/빈 본문/해시 불일치/URL 형식 오류는 모델로 보내지 않는다.
  이 경우 원본 품질 개선이 필요하며 관련 없음으로 판단하지 않는다. 첨부 전문 분석은 현재 범위 제외(2026-11-27 확정). A의 파싱 데이터가 제공되는 실제 서비스 확장 단계에서 별도 검토하며, 현재 worker 인수 기준에 포함하지 않는다.

## 3. C 조회 및 알림

통합 Spring에서 C는 RecommendationIntegrationService의 enqueue/current/history를 직접 호출한다.
공통 Backend가 인증한 JWT subject만 전달하며, 서비스 간 JWT를 발급하지 않는다.
아래 HTTP 경로는 사용자 인증 진입점 또는 독립 검증용으로 유지한다(기존 계약 호환).
- GET /api/tools/haksapick/me/recommendations/current?page=0&size=30
  items/page/size/hasMore. 기존 C NoticeResponse의 id/title/category/department/publishedAt/
  sourceUrl/reason/tags 및 notice_version/evaluated_at. tags는 확인된 데이터가 없어 빈 배열.
  현재 사용자·설정·활성 출처·원본 해시/digest·정책 revision·마감 상태 일치만 반환.
- GET /api/tools/haksapick/me/recommendations/history?page=0&size=30
  items/page/size. 과거 판단, 실행 ID와 당시 원본 제목/URL, 이유, 분류, 조건 일치 결과.
  최대 100건/페이지. origin=core만 조회; demo-user는 운영 API 사용 금지.
- 추천 결과/이력/공통 분석/알림 outbox는 동일 트랜잭션에 저장.
  Outbox는 커밋 이후 전달 worker가 조회, 최신 설정/공지 및 추천 여부 재검증.
  RecommendationNotificationPort를 통해 C의 NotificationService.createFromRecommendation을 직접 호출한다.
  user_id/notice_id/content_version/notify_candidate/reason을 Java DTO로 전달하며,
  C의 커밋된 CREATED/DUPLICATE + notificationId만 sent, 실패 최대 5회 후 failed.
  C가 포트 구현 Bean을 등록하지 않은 독립 B 환경에서는 pending 유지. C 중복 키 재사용.
  C 통합 어댑터는 backend/integration-examples/CRecommendationNotificationAdapter.java에 제공한다.
  B 독립 빌드의 소스 세트 밖에 두었으며 C 코드와 합칠 때 적용한다.
  별도 서버 HTTP 검증은 supabase,standalone-notification-http 프로필을 명시할 때만 가능하다.
  그 경우에만 기존 C HTTP API와 notice:notify JWT를 사용한다. 통합의 필수 요건이 아니다.
  C 수신 시점의 소유권·최신 상태 재검증은 여전히 필요하다.
- C의 기존 notifications-changed SSE는 새 알림 생성 시에만 발생한다.
  추천 목록에도 재조회가 필요하고, 삭제/마감/중복 알림의 경우 별도 목록 새로고침이 필요하다.
  기존 C NoticeService mock 교체와 SSE 화면 구독은 C 팀 연동 작업.
- Supabase의 demo-user/notice 3760 예시 결과와 이력은 유지, origin=demo 표시.
  C 개발용 SQL은 C_RECOMMENDATION_INTEGRATION.md 참조. 운영 API의 결과는 현재 0건이 정상.

## 4. 실제 적용 스키마와 접근 권한

공유 Supabase에 이전 4개와 이번 7개 B 테이블(총 11개) 존재.
- 이번 migration: b_recommendation_queue_cache_outbox, b_recommendation_server_role,
  b_recommendation_lexical_deferral.
- backend/db/recommendation_schema.sql은 새 개발 DB에만 적용할 전체 기준 SQL;
  공유 DB에 재실행 금지. 역할과 테이블은 이미 생성했다.
- 모든 B 테이블 RLS, anon/authenticated 접근 없음. service_role은 기존 추천 결과/이력 SELECT만.
  b_recommendation_writer는 NOLOGIN 서버 그룹, B 테이블 필요한 SELECT/INSERT/UPDATE만;
  history INSERT/SELECT, UPDATE/DELETE 불가. 제한 로그인 역할 haksapick_b 연결 및 JDBC 접속 검증 완료.
- B 제한 서버는 A의 활성 notices/sites만 SELECT 가능. user_sites는 B에서 읽지 않으며 기존 A 데이터와 정책은 유지.
  A의 기존 권한은 변경하지 않았다. 관리자 postgres 계정을 운영 앱에 그대로 쓰지 말 것.
- b_recommendation_owner_link에는 인증 JWT subject와 A bigint user_id를 팀이 검증해 연결한다.
  브라우저나 모델이 매핑을 생성할 수 없으며 개발 검증용 연결 1명(운영 subject 이관 필요). 임의 사용자 매핑 금지.
- 보존/삭제 주기(캐시, 큐, 이력, 보류, outbox)와 실제 사용자 데이터 정책은 팀 승인 필요.

## 5. 로컬 및 통합 실행

신규 검증 전 worker와 paid 호출은 비활성. H2와 mock 테스트 우선.
```powershell
git pull --ff-only origin feat/team-integration
cd core
poetry run pytest -q
cd ../backend
.\gradlew.bat test
```
기존 파일 H2의 LOB→text 변경은 백업 또는 새 개발 DB에서 검증한다.
PostgreSQL profile은 ddl-auto=validate, 기존 schema 자동 수정 없음.

환경변수(값을 저장소/채팅/로그에 노출하지 않는다):
- SPRING_PROFILES_ACTIVE=supabase
- B_JDBC_URL (팀이 승인한 PostgreSQL direct/session-pooler SSL JDBC 연결)
- B_DB_USER / B_DB_PASSWORD
- B_JWT_ISSUER / B_JWT_AUDIENCE / B_JWT_JWKS_URI
- HAKSAPICK_CORE_INTERNAL_TOKEN
- B_CORE_URL / B_CORE_RECOMMEND_URL / B_CORE_RANK_URL
- B_RECOMMENDATION_WORKER_ENABLED=true (검증 후 명시적으로 활성화)
- B_RECOMMENDATION_POLICY_REVISION=2026-11-27-v1 (프롬프트/정책 변경 시 갱신)
- B_RECOMMENDATION_LOOKBACK_DAYS=90 / B_RECOMMENDATION_DAILY_LIMIT=30
- B_RECOMMENDATION_DEFER_LEXICAL_MISSES=false (누락 평가 후 실험)
- 통합: C의 RecommendationNotificationPort Bean 등록. B_C_NOTIFICATION_URL/TOKEN 불필요.
- 선택적 별도 프로세스 검증에만 SPRING_PROFILES_ACTIVE=supabase,standalone-notification-http 및
  B_C_NOTIFICATION_URL / B_C_NOTIFICATION_TOKEN(C scoped JWT)을 사용한다. 통합에서는 해당 프로필 금지.
Core: HAKSAPICK_RECOMMENDATION_ENABLED=1, ANTHROPIC_API_KEY,
HAKSAPICK_LOCAL_MAX_CALLS, HAKSAPICK_LOCAL_BUDGET_USD를 명시.
실제 유료 실험은 기존 로컬 예산/검증 정책을 준수한다.

## 6. 검증 및 남은 경계

SQL 실검증: 중복 enqueue 통합, 실행 중 새 요청 generation 보존, 일일 상한,
outbox 중복 삽입 차단을 트랜잭션 안에서 검사하고 rollback. 테스트 행 없음 확인.
실제 pending/cards SQL을 미연결 가상 사용자로 실행해 0건 확인.
B 11개 RLS, 브라우저 SELECT 차단, history writer UPDATE/DELETE 불가, NOLOGIN 검증.
SQL 검증은 실제 Spring 실행이나 모델 추론 성능 검증을 대신하지 않는다.
Java 및 Python 테스트 작성(실행 대기). 원격 저장소 clone 네트워크/DNS와 빌드 의존성 제약으로
현재 작업 환경에서 실행 불가. 해당 브랜치 CI run 없음. 사용자 로컬 테스트 후 PR/CI.
실제 A 사용자 매핑/서버 read 권한·JDBC 비밀값, Core 유료 테스트, C 내부 포트 Bean 적용 및
상대팀 이벤트/화면 연결이 남아 있다. 통합 B→C 서비스 토큰 발급은 필요하지 않다. 채팅의 실시간 공지 검색과 사용자별 주기 설정 UI는 이번 범위 외.

### 실제 DB 연결 준비 (2026-11-27)
[실데이터 읽기 전용 사전검증](SUPABASE_READ_PREFLIGHT.md) 참조. 공유 DB 관리 연결에서 실제 공지 형식/해시/후보 수 및 접근 준비 상태를 조회했다. 제품의 JDBC 접속 및 이전 검색 smoke는 통과. 전체 활성 출처로 변경한 후 신규 Spring/worker SQL 회귀는 로컬 검증 필요하며, worker 활성화·유료 추천 호출·실제 알림 전송은 보류한다.

2026-11-27 사용자 승인으로 제한 JDBC 계정 haksapick_b와 A 읽기 전용 RLS 정책을 실제 적용했다. 비밀번호는 미설정이며 실제 JDBC 로그인 및 사용자 매핑은 대기. 자세한 권한/검증은 SUPABASE_READ_PREFLIGHT.md 참조. 연결 제한 5에 맞춰 Hikari 최대 4로 설정한다.

### 추천 pilot 결과 업데이트 (2026-11-27 19:41 KST)
위 초기 준비 기록 이후 제한 JDBC 인증/실제 대화 저장/전체 출처 검색/실제 Claude 추천 직접 실행 검증을 수행했다. [세부 검증 이력](SUPABASE_READ_PREFLIGHT.md) 참조. 원문 참조 ID 방식 적용 후 관련 Python 회귀 101개 및 제한 실데이터 pilot 통과. 개발 owner의 현재 결과 3건은 review 2/not_relevant 1, worker job/outbox 0건. 기존 기록의 운영 결과 0건 문구는 개발 owner 결과를 포함한 전체 DB 수량으로 해석하지 않는다. 다음은 무과금 전체 회귀와 수정된 검색 smoke, worker 및 C 전달 mock 검증, 이후 격리된 실제 worker 검증. 운영 활성화 전 새 policy revision 및 공통 cache revision 검토와 비용/후보 범위 합의가 필요하다.

### 전체 회귀 및 rollback worker smoke (2026-11-27)
Core 578 passed/1 skipped, Backend BUILD SUCCESSFUL, Frontend 44 passed 및 build 성공. 공유 DB에서 worker scheduler를 활성화하지 말고 `B_RUN_SUPABASE_WORKER_SMOKE=1`로 `SupabaseWorkerRollbackTest`만 실행한다. 실제 PostgreSQL/Spring 트랜잭션, B 코드의 enqueue/claim/reserve/process/결과 저장/C 조회/알림 outbox 및 delivery worker를 실행하되 Core 응답 및 C port는 테스트 mock이다. 기존 개발 owner 1명, 기존 작업/대기열 비어 있고 gate 비사용일 때만 실행. 테스트용 정책 revision, 현재 실제 공지에 대한 합성 긍정 결과는 같은 rollback 트랜잭션 밖에 남기지 않는다. 유료 호출/실제 알림 없음. 자동 주기 실행과 실제 A/C 팀 코드 연결은 미검증. 신규 테스트 로컬 실행 전.

### 19:48 실DB rollback 및 검색 검증 완료
위 rollback worker smoke의 사용자 로컬 Gradle 성공 및 실제 DB rollback 상태 확인 완료. 검색 smoke 2회 성공. [상세 증거](SUPABASE_READ_PREFLIGHT.md). Core/C mock이며 실제 상시 worker 또는 실제 C 알림이 아님. 다음 단계는 상대 팀과 통합 및 시연 정책 합의이며, 같은 테스트를 무조건 반복하지 않는다.
