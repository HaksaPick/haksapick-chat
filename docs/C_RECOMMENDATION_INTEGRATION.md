# C 파트 추천 결과 연동 가이드

기준: B feat/team-integration, 2026-11-27. C main은 수정하지 않음.

## DB 조회 계약

- public.b_recommendation_result: 최신 스냅샷(사용자/설정/원본 버전 단위).
- public.b_recommendation_history: 실행별 판단 기록, 덮어쓰지 않음.
- history.id: 기록 ID, run_id: 실행 ID, result_id: 최신 스냅샷 연결 키.
- owner_id: 서버가 인증한 JWT subject. A bigint ID와 동일하다고 가정하지 않음.
- notice_id: A notices.notice_id의 문자열 표현.
- notice_version: A content_hash, content_sha256: B 원문+URL digest.
- preference_version: 판단 당시 설정 버전, evaluated_at: UTC timestamp.
- bucket: recommend/review/ineligible/past/excluded/not_relevant/analysis_error.
- reason: 사용자용 이유, reason_codes: 쉼표 구분 코드.
- deadline_kind/date/time: 마감 정보. history의 title/source_url은 당시 원본 메타데이터.
- decision_details_json: relevance, eligibility, deadline_status, condition_matches (ID와 match).
  실패 및 demo는 null 가능. 원문 전문/모델 자유응답/학적 프로필은 저장하지 않음.
- origin: core 또는 demo. demo는 실제 사용자에게 전달하지 않음.

## C 개발용 조회

SQL Editor 또는 승인된 서버 역할에서만 실행. 실제 fixture 1건:

```sql
SELECT notice_id, title, source_url, bucket, reason, evaluated_at, run_id, origin
FROM public.b_recommendation_history
WHERE owner_id='demo-user' AND origin='demo'
ORDER BY evaluated_at DESC,id DESC;
```

현재 화면은 기존 B_TEAM_INTEGRATION.md 9절 JOIN으로 테스트 가능.
운영에서는 인증 subject로 바인딩하고 history는 origin='core'를 조회.
최신 목록은 RecommendationResultStore.forC(owner, authorizedNotices) 사용을 권장.
원본 digest/게시판/현재 설정/마감 검증을 건너뛰지 말 것.
C NoticeResponse의 title/category/department/publishedAt/sourceUrl은 A 원본에서 결합,
tags는 미확인 시 빈 배열. 알림은 별도 C 계약 content_version 사용.

## 자동 저장 호출

RecommendationExecutionService.execute(owner, authorizedNotices) 호출 시
검증된 Core 배치 결과와 history를 동일 트랜잭션에 저장한다.
실행별 UUID를 반환하며 history에서 같은 run_id로 묶을 수 있다.
readHistory(owner,page,size)는 과거 설정 버전까지 포함하며 최대 100건/페이지.
별도 공개 API나 로그인/수집 자동 실행 트리거는 아직 없음.
Core transport 실패/검증 거부는 판단 결과가 아니므로 history를 생성하지 않는다.
실행 전체 감사 로그/비용/공통 의미 분석 영속 캐시는 이번 범위 외.

## DB 설정 및 검증

Supabase profile: SPRING_PROFILES_ACTIVE=supabase, B_JDBC_URL,
B_DB_USER, B_DB_PASSWORD, 기존 JWT/Core 설정 및 B_CORE_RECOMMEND_URL.
PostgreSQL JDBC SSL 설정 및 승인된 서버 DB 역할 필요. ddl-auto=validate.
현재 service_role은 추천 두 테이블 SELECT만 허용; 브라우저 직접 접근 금지.
JDBC 쓰기 역할은 아직 배정/검증하지 않았으며 비밀값을 저장소에 넣지 않는다.
기존 H2 파일의 LOB -> text 전환은 별도 검증/백업 필요.
Supabase 4개 테이블 및 RLS 확인, demo history 1건과 result_id 연결 확인.
Java 테스트 작성, 실행/CI/실제 Claude→JDBC E2E 미검증.

```powershell
cd backend
.\gradlew.bat test --tests com.haksapick.chat.RecommendationHandoffTest
```


## 최신 구현 추가 (2026-11-27)

이전 절은 이력 저장 도입 시점 기록. 현재는 [추천 실행·연동 운영 가이드](RECOMMENDATION_RUNTIME.md)가 우선한다.
C 로그인/수동 요청: POST /api/tools/haksapick/me/recommendations/refresh (사용자 JWT, 202).
현재 목록: GET /api/tools/haksapick/me/recommendations/current (C NoticeResponse 호환 필드).
과거 기록: GET /api/tools/haksapick/me/recommendations/history.
C 알림 전달: 기존 notifications API의 content_version 계약 유지, outbox를 거친 재전송.
예시 데이터 origin=demo는 SQL Editor에서 확인 가능; 실제 사용자 연결 전 운영 API는 빈 목록.
A/C 호출 연결, JDBC/서비스 토큰, 로컬 테스트는 아직 검증 필요.
