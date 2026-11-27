# 2026-11-27 KST 추천 큐·캐시·발송 저장 검증

## 실제 반영
- e8df262: Core 영속 캐시 및 무과금 rank API.
- c24d5ec: Backend 공통 분석 저장 및 PostgreSQL 큐.
- 98527e1: worker, A/C 이벤트 및 알림 송신.
- 098162c: 잠금/상한 및 C 조회.
- 5bd8431: 선택적 lexical miss 보류.
- DB migration b_recommendation_queue_cache_outbox / b_recommendation_server_role /
  b_recommendation_lexical_deferral 적용 성공. 기존 demo 결과/history 1건 유지.

## 실제 SQL 검증
- 롤백형 DO 블록: 대기 중 중복 enqueue generation=1 유지; 실행 중 이벤트 generation=2,
  completed_generation=1 유지; 일일 최대 1 예약 후 두 번째 예약 0행;
  동일 outbox ID 재삽입 0행. 예외 없이 종료.
- rollback 후 job/link/budget/outbox 테스트 데이터 부재 4/4 true.
- 실제 RecommendationWorkStore.pending / cards SQL을 가상 미연결 owner로 실행, 각각 0행.
  SQL EXPLAIN도 반환되었으나 성능 실측이 아님.
- B 테이블 11/11 RLS 및 anon/authenticated SELECT 차단.
- b_recommendation_writer: history INSERT=true, UPDATE=false, DELETE=false, LOGIN=false.
- Security Advisor: B 신규 지적 없음, 기존 A 3개 테이블 RLS enabled/no policy INFO만 남음.
- 실제 연결 사용자 0, queued owner 0, pending outbox 0, demo result/history 각각 1.
- A 기존 테이블/역할·사용자 데이터 수정 없음, paid 호출/알림 발송 0회.

## 미실행
- Core pytest / Gradle test (원격 clone DNS 실패, LangChain/LangGraph/Anthropic/Gradle 미설치).
- 브랜치 GitHub workflow runs 없음. PR/CI/merge 하지 않음.
- 실제 Spring JDBC 및 A 사용자 mapping, 실제 Core→DB→C E2E는 미검증.
- 검색 저점수 후보 보류의 운영 누락률/비용 개선 실측 없음; 기본 비활성.


## 통합 기본 경로 수정 (c05c0e8)

B/C 동일 Spring 내부 호출을 기본 계약으로 변경했다. DB 마이그레이션 추가 없음.
RecommendationIntegrationService 및 RecommendationNotificationPort, C 어댑터 예제 추가.
포트 미등록/비활성 시 미소비, 직접 전달 성공/중복 승인, SKIPPED/ID 누락 실패,
인증 owner/페이지 제한 테스트 작성. 실제 테스트 실행 및 C Bean 연결은 대기.
별도 HTTP 프로필은 선택적 검증 전용. 통합 서비스 JWT 필요 없음.

추가 코드 검토: Java assertion import 보완, 다중 포트 등록 시 미소비 및 HTTP 어댑터 프로필 분리 테스트 추가. 실행 대기.

## 사용자 로컬 실행 결과 (2026-11-27 03:13 KST)

Backend 65 tests completed, 60 passed, 2 failed, 3 skipped. 두 실패는 RecommendationHandoffTest의
repeatedJudgmentsAppendHistoryAndKeepOnlyLatestCurrentResult / rejectsForgedIdentityEvidenceAndDuplicateResultsBeforeStore.
두 테스트 모두 44행 NPE. Mockito Answer 재설정 시 null 인자 호출을 피하도록 doAnswer로 변경했다.
Core 전체 결과 505 passed, 1 failed, 1 skipped. 상세는 [대화 검색 검증 기록](2026-11-27-chat-search.md).
수정 후 재실행 대기. PostgreSQL worker 및 실제 연동 E2E 완료를 뜻하지 않는다.

## 사용자 로컬 회귀 재실행 (2026-11-27 03:37 KST)

커밋 d6960f6에서 Core 508 passed, 1 skipped; Backend test --rerun-tasks BUILD SUCCESSFUL (25s, 5 executed).
Backend 테스트 개수는 로그에 출력되지 않았다. 실제 PostgreSQL worker/JDBC/사용자 매핑/C Bean 통합 완료를 의미하지 않는다.
