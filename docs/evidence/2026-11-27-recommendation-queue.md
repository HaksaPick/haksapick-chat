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
