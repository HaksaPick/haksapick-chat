# B 팀 연동 확인 및 단계별 계약 (2026-11-26)

> 2026-12-02 현재 B·C 통합 코드는 Production에서 관리합니다. 아래 초기 인수 항목은
> 당시 기준이며, 최신 변경과 미검증 범위는 [반영 기록](technical-review/2026-12-02-publication.md)을 따릅니다.

> **사용자 존재 전제 (2026-11-27 사용자 확정):** HaksaPick에는 별도의 회원가입·로그인·로그아웃 기능/화면/흐름을 구현하지 않는다. 이미 존재하고 서버에서 식별 가능한 사용자가 서비스를 이용한다고 가정한다. 최초 서비스 진입/기존 사용자 문맥에서 학적 정보 및 확정 관심 조건을 조회하고, 필요 시 설정 및 추천을 실행한다. 독립 검증에서는 명시적으로 격리된 가상 사용자 문맥을 사용한다. 사용자 식별·소유권·데이터 분리 및 기존 공통 Backend 인증 계약은 유지하며, 임의의 클라이언트 user_id 신뢰나 인증 우회로 해석하지 않는다.

> 최신 통합 기준 (2026-11-27): B와 C는 동일 Spring Boot 애플리케이션 내부 Java 서비스를 사용한다.
> 이전 절의 HTTP/notice:notify 기록은 당시 독립 검증 계약이다. 현재 [C 연동 가이드](C_RECOMMENDATION_INTEGRATION.md)와 13절을 우선한다.

상태: 저장소 소스 기반 확인 / B 내부 어댑터 구현 / 팀 합의 및 실제 연결 대기.
PRD v0.3 및 기존 WBS를 변경하지 않는다.

## 1. 확인한 저장소와 기준 리비전

- A [Database-Crawler](https://github.com/HaksaPick/Database-Crawler/tree/34d89b21a54274d2bf8e4f451827f803e6e50316): schema_pg.sql, main.py, crawler.py.
- C [haksapick](https://github.com/HaksaPick/haksapick/tree/8253075701411d95797d09fa18e8422735f65a96): API_SPEC.md, NoticeService.java, NoticeResponse.java, RecommendationNotificationRequest.java, schema.sql.
- B main 88e21d0fdb98128aa4d1c3fc4db678ed3f116c29 (PR 41 병합). PR head의 Quality Gate/B-only checks 성공 확인.

A 실제 코드 구조를 읽었지만 운영 Supabase의 데이터 및 배포 스키마는 조회하지
않았다. C 공지 조회는 예시 데이터, 알림 저장·중복·SSE는 구현되어 있다.

## 2. A → B 필드 매핑

| A public.notices (SELECT projection) | B 내부 값 |
|---|---|
| notice_id bigint | notice_id 문자열 (10진수, 동일 식별자) |
| site_id text | ScopedNotice.board_id |
| title text | title |
| body text | content |
| url text | source_url |
| posted_at date | published_at (date-only) |
| content_hash text | version |
| CNU 전용 adapter context | school_id=cnu |

정확한 A 코드 hash: SHA256(title + newline + body, UTF-8). B 자체
content digest와 별개이며 cache의 URL/게시일 검사도 유지한다.
위 7개 필드만 조회하는 projection으로 테스트한다. author/사용자 정보는
전달하지 않는다. 빈 body/첨부 전용 공지는 명시적 분석 입력 실패로
처리한다. 원문을 추측·잘라내거나 관련 없음으로 변환하지 않는다.
해시 불일치 및 형식 오류도 거절한다. 게시일을 읽지 못하면 A가 수집일로
대체하는 코드가 있으므로 날짜 진실성은 보장하지 않는다. 날짜 제한을
자동 적용하지 않고 A와 결측·추정 구분 정책을 협의한다.
A의 content_hash는 제목·본문만 포함하므로 첨부/URL만 바뀐 버전 및
알림 중복 기준은 팀 합의 필요. 첨부 내용 분석은 현재 범위 제외(2026-11-27 사용자 확정).
B 내부 제한(본문 30000자 등) 유지. 모의 행으로 검증, 실데이터 없음.

A의 F1~F5 FastAPI는 사이트 선택·보충 수집·관리, S1~S4 공지 조회는
Supabase Data API. Spring Backend가 승인된 범위로 조회하고 Core에
전달한다는 방향을 유지한다. Core에 DB 관리자 키를 추가하지 않는다.

## 3. C 연동 확인

C API_SPEC v0.2의 내부 알림 생성:
POST /api/tools/haksapick/internal/recommendations/notifications
서비스 Bearer JWT + notice:notify 필요. body는 user_id, notice_id,
content_version, notify_candidate, reason. 중복 키 user/notice/version.
CREATED/DUPLICATE/SKIPPED 응답. C notice 화면 DTO는 id,title,category,
department,publishedAt,sourceUrl,reason,tags. 현재 B의 전체 판단 근거,
eligibility/deadline/bucket 전달 계약은 미확정. C 쪽 코드를 변경하지 않음.

## 4. 합의 필요한 사항 (차단 항목)

| 담당 | 확인 |
|---|---|
| A/Backend | bigint users.user_id와 플랫폼 JWT sub 문자열의 안전한 매핑 및 F1~F3 소유권 검사. 현재 A 코드에 사용자별 JWT 인증 없음. |
| A/Backend | 운영 read-only 접속 방식, 활성 공개 공지 출처의 범위, 새 공지·수정 공지·기존 공지 조회 범위/페이지 및 예시 JSON. 사용자 게시판 선택은 B 범위에서 제외. |
| A | 날짜 추정 여부, 본문 없음 처리, URL 변경 버전 표시. 첨부 추출·변경 감지는 실제 서비스 확장 시 별도 협의. |
| B/Backend | 승인 설정 스냅샷·버전으로 추천 실행, 실패 및 재처리, 결과 저장 책임 및 비용 상한. |
| B/C | 알림 후보 결정(권고: 안전한 recommend만, review 별도 표시), 사용자 소유권·버전 재확인 및 결과 전달 주체. |
| 공통 | 플랫폼 지정 CommonResponse, 인증/서비스 scope 및 팀 통합 DB. |

실제 사용자 매핑/인증 우회, 임의 DB 변경, 원문 조회·유료 호출은 하지
않는다. 다음 작업은 B 내부 추천 실행 계약 및 Backend mock 연동,
그 다음 A read-only 실제 데이터 검증 및 팀 계약 확정이다.

## 5. 검증

core에서:
```powershell
poetry run pytest tests/test_crawler_adapter.py tests/test_retrieval.py tests/test_retrieval_pipeline.py -q
```

테스트는 A 스키마에 맞춘 명시적인 가상 행이며 운영 데이터가 아니다.
현재 로컬 실행 및 새 CI는 대기. A/C 저장소 소스 변경 없음.

## 6. 어댑터 회귀 및 내부 추천 실행 API

2026-11-26 사용자 로컬: 50 passed in 0.90s (09f7293 코드). 신규 내부
추천 API 개발 계약은 API_SPEC.md 참조. 기존 인증/본문 제한/공유 동시 실행
슬롯을 재사용한다. 실제 추천은 기본 비활성, Mock 통합 검증 우선.
A/C 저장소 변경 없음. 신규 테스트 미실행.

```powershell
poetry run pytest tests/test_recommendation_api.py tests/test_api.py tests/test_security.py tests/test_crawler_adapter.py -q
```

사용자 로컬 실행 (f38fb670b43f1fcac2f8dda9ea7fcc894aa95b71): 62 passed in 1.40s.
원본 터미널 로그는 미확보. 전체 통합 CI 및 실데이터 연동은 별도 확인한다.

## 7. 공통 DB 결정 및 사용자 시연 결함 (2026-11-26)

사용자 확인: 통합 DB는 Supabase PostgreSQL. H2는 B 독립 개발/테스트용으로 유지한다.
운영 JDBC 접속 방식/권한/RLS, A 사용자 ID 매핑, 스키마 생성 및 데이터 이관은 별도 합의와 검증이 필요하다.
공통 DB 확정은 실제 접속 및 테이블 생성 완료를 의미하지 않는다.

UI 시연에서 '현장실습 모집 공지를 알려줘'가 조건 추가로 반복 처리되어 동일 조건이 2개 승인된 문제를 확인했다.
시연 gateway는 실제 Backend/Claude/Supabase에 접속하지 않는다. 실제 Core의 기존 중복 방지는 대기 중인 동일 제안만 대상으로 했고 Backend 승인 단계에도 확정 조건 중복 검사 부재.
수정: 좁은 공지 조회 의도에 대해 no_change 및 연결 미완료 안내, 명시적 변경 요청 유지.
Core 및 Backend(제안/승인)와 시연 gateway에서 scope/polarity/strength 및 정규화한 text가 같은 중복 증가 차단.
기존 중복 자동 삭제 금지, 혼합 변경안은 일부만 조용히 적용하지 않고 전체 차단. 의미상 유사 조건 탐지는 별도.
실제 공지 조회와 표시, 추천 Backend 연결 및 Supabase 스키마 적용은 아직 미완료.
신규 회귀 테스트 및 Claude 프롬프트 변경 후 품질 평가 대기. 기존 gold 및 과거 평가 결과는 변경하지 않는다.


## 8. C main 표시 계약과 B 내부 저장 준비 (2026-11-26)

C main `8253075701411d95797d09fa18e8422735f65a96` 기준으로 실제 소스를 재확인했다.
`GET /api/tools/haksapick/me/notices`의 NoticeResponse는 id/title/category/department/
publishedAt/sourceUrl/reason/tags를 사용한다. 현재 main의 NoticeService는 예시 두 건을
반환하며 사용자별 분류 탭 및 bucket/checkItems/deadline은 아직 없다.
알림 생성 API는 `user_id, notice_id, content_version, notify_candidate, reason`를 받으며
중복 기준은 user/notice/version이다. 이 구현에 맞춰 C의 현재 wire 이름 content_version을 사용한다.
회의 제안인 notice_version으로의 외부 이름 변경은 아직 반영하지 않는다.

B 개발용 Backend에 RecommendationExecutionService, RecommendationHandoff,
RecommendationResultStore 및 JPA b_recommendation_result를 추가했다.
신뢰된 서버 코드가 소유자와 전체 활성 공지에서 검증한 후보 목록을 제공하고, Spring이 승인된 설정
스냅샷을 읽은 뒤 Core 내부 API를 호출한다(최대 3건, 기본 URL 미설정, 재시도 없음).
응답의 ID/버전/본문+URL digest/출처/설정 버전/처리 수/실패/조건 및 원문 근거를 검사하고
결정 정책과 불일치하면 배치 전체를 거절한다. 저장 직전 설정 스냅샷을 재확인한다.
학적 정보 제공자가 아직 없으므로 이 경로는 프로필 없이 호출하고 프로필 의존 자격 판정을 거절한다.
추천 이력은 현재 설정·공지/게시판/게시일/원문 버전 단위의 최신 판단만 저장하며
실패는 analysis_error로 남긴다. 원문 전문, 모델 자유응답, 개인 학적 정보는 저장하지 않는다.
reason은 검증된 분류 및 사용자 승인 조건에 기반한 문장으로 구성한다.
동일 스냅샷의 오래된 평가 시각이 최신 기록을 덮어쓰지 않도록 하고,
동시 수정은 JPA 버전 충돌/트랜잭션으로 실패 처리한다.

- readCurrent: 현재 소유자/설정 버전/승인된 공지의 판단(7개 분류)을 제공한다.
- forC: 현재 C main이 분류를 표현하지 못하므로 recommend 중 현재 마감 상태가
  open 또는 not_applicable인 공지만 id/notice_version/reason 및 C 알림 후보 DTO로 반환한다.
  C는 공지 ID를 기준으로 A 원본의 제목·부서·게시일·링크 등을 결합한다.
- category/tags는 현재 B 판단 DTO에 공통 분석 주제가 반환되지 않으므로 임의 생성하지 않는다.
- 분석 결과 저장과 알림 전송은 구분한다. 알림 후보 DTO 반환은 전송 완료가 아니다.
  실제 발송 직전 소유권/활성 출처/현재 버전을 다시 확인해야 하며 C의 중복 방지 계약을 재사용한다.
  실행 트리거 및 데이터 공급 어댑터는 아직 연결되지 않았다.

새 테이블은 기존 독립 개발용 H2에서 생성하는 개발 계약이며 Supabase에 SQL을 실행하지 않았다.
영속 공통 분석 캐시, 전체 실행 이력, 보존/삭제 규칙, 운영 DB SQL/권한/RLS,
실제 A 조회 및 C의 실제 조회/알림 전송은 후속 협의·검증 대상이다.
새로운 공개 API, C 저장소 수정, 실제 유료 호출은 하지 않았다.

검증 명령 (로컬 backend):
```powershell
.\gradlew.bat test --tests com.haksapick.chat.RecommendationHandoffTest
```
H2 + Mock Core 기반 신규 테스트를 추가했으나 현재 실행 및 CI 검증 대기.


## 9. 공통 Supabase 시연용 추천 결과 1건 (2026-11-27 KST)

공통 Supabase 프로젝트에 migration `b_recommendation_result_development`를 적용하여
`public.b_recommendation_result` 및 `idx_b_rec_owner_version`을 생성했다.
A의 기존 테이블 및 사용자 계정은 수정하지 않았다. RLS를 활성화하고 PUBLIC/anon/
authenticated/service_role의 기존 테이블 권한을 회수한 뒤 service_role에는 SELECT만 부여했다.
실제 B JDBC 쓰기 역할과 운영 권한은 별도 확정이 필요하다.

시연용 수동 fixture: owner_id=demo-user, preference_version=0, notice_id=3760,
bucket=recommend, deadline_kind=not_applicable. 실제 A 공지 제목은
"[안내] 2026년 11, 12월 인재개발원 진로·취업 프로그램 안내"이며, 시연용 추천 이유에는
실제 AI 판단이 아니라는 문구를 명시했다. 837번 현장실습 공지는 지원 자격 검토가 필요한
예시이므로 현재 C의 추천 전용 목록을 검증하기 위해 대신 3760번 정보성 공지를 선택했다.
가상의 소유자는 실제 로그인 계정이나 A 사용자 ID가 아니다.
설정 버전 0은 테스트 전용이며 실제 사용자 설정 테이블은 아직 Supabase에 생성하지 않았다.
삽입 시 A의 content_hash를 재계산했고 B의 스냅샷 ID 및 digest를 코드와 동일한
compact JSON 배열 기반 SHA256으로 구성했다. 별도 JOIN 조회에서 1건과 digest_matches=true를 확인했다.
평가시각 DB 반환값은 2026-11-26 15:36:39.386691 UTC(11-27 00:36:39 KST).
권한 조회 결과 RLS=true, anon SELECT=false, authenticated SELECT=false,
service_role SELECT=true, INSERT=false. Security Advisor의 RLS enabled no policy
INFO는 브라우저 직접 접근을 허용하지 않는 의도적인 상태이다.

C의 개발용 DB JOIN 검증 예시(SQL Editor 또는 권한 있는 서버에서만 실행):
```sql
SELECT r.notice_id AS id, n.title, s.category,
       s.name AS department, n.posted_at AS "publishedAt",
       n.url AS "sourceUrl", r.reason
FROM public.b_recommendation_result r
JOIN public.notices n ON n.notice_id::text = r.notice_id
 AND n.content_hash = r.notice_version
 AND n.site_id = r.site_id
 AND n.posted_at::text = r.posted_at
JOIN public.sites s ON s.site_id = n.site_id
WHERE r.owner_id = 'demo-user'
  AND r.preference_version = 0
  AND r.bucket = 'recommend';
```
위 쿼리로 실제 공지와 추천 이유가 결합되는 것을 확인했다. C의 NoticeResponse에 맞추려면
tags는 빈 배열(미확인 정보), 날짜는 ISO 형식 문자열로 변환한다.
department에는 별도 학과 필드가 아니라 sites.name을 출처명으로 사용한다.

이 SQL은 개발용 fixture 조회이며 운영 쿼리로 그대로 배포하면 안 된다.
운영은 인증 주체, 현재 설정 버전, 권한 있는 게시판 범위, 원문 digest 및 현재 마감 상태를
검증해야 한다. demo-user를 일반 사용자의 JWT 주체로 대체하거나 실제 알림을 발송하지 않는다.
C main은 현재 mock NoticeService를 사용하므로 실제 연결 코드는 C 담당자가 개발해야 한다.
C 저장소 변경이나 알림 생성은 수행하지 않았다. B Java의 Supabase JDBC 연결 및 실제 AI
추천 저장 E2E 역시 아직 미검증이다.

## 10. 추천 기록 누적 저장 및 C 전달 (2026-11-27)

[C 추천 결과 연동 가이드](C_RECOMMENDATION_INTEGRATION.md) 참조. Supabase 테이블 및 fixture 조회 검증 완료, Java/실제 JDBC 실행 검증 대기.


## 11. 자동 추천 실행 및 이벤트 연결 준비 (2026-11-27 KST)
[추천 실행·연동 운영 가이드](RECOMMENDATION_RUNTIME.md)를 최신 기준으로 사용한다.
A/C API 수신부, B 승인 트리거, 큐, 캐시, 비용 상한, 선택적 보류, C 발송 outbox 및 조회 경로 추가.
공유 Supabase B 전용 11개 테이블과 NOLOGIN B 역할 생성, SQL 검증 완료.
실제 JDBC/사용자 매핑/A 읽기 권한/C 인증·호출/화면 및 Java·Core 테스트는 미검증.
A/C 저장소 및 A 기존 DB 테이블 변경 없음.


## 12. 개발 회고 및 C 전달용 최신 계약 (2026-11-27)

- [05 추천 실행 및 저장](technical-review/05_RECOMMENDATION_RUNTIME.md): 무엇/왜/어떻게, 대안, 코드 경로, 실제 검증과 한계.
- [C 추천 결과 연동 가이드](C_RECOMMENDATION_INTEGRATION.md): 현재 API/DB, C main mock 및 기존 SSE 갱신 변경 지점, 개발용 SQL.
- [추천 운영 가이드](RECOMMENDATION_RUNTIME.md): 전체 실행·비용·권한·테스트 설정.

C main 8253075의 기존 SSE가 알림만 갱신하는 것을 확인하여 맞춤 공지 재조회 필요성을 명시했다.
기존 A/C 소스는 수정하지 않았으며 실제 통합과 신규 테스트 실행은 대기 상태다.

## 13. 통합 Spring 우선 계약 수정 (2026-11-27)

사용자 명시: 통합을 전제로 개발하고 검증은 독립적으로 수행한다.
C는 RecommendationIntegrationService.enqueue/current/history를 내부 호출하고,
B는 RecommendationNotificationPort를 통해 C NotificationService를 호출한다.
C 구현 예제는 backend/integration-examples/CRecommendationNotificationAdapter.java.
B-only 빌드에서는 C 포트가 없으면 outbox pending을 유지한다.
별도 HTTP는 standalone-notification-http 프로필의 선택적 검증 경로로 분리했다.
통합 B↔C URL/서비스 JWT 발급 필요 없음. 외부 사용자 JWT와 A/Core 경계 인증 유지.
기존 DB/큐/이력 유지. C 포트 실제 적용 및 Java 실행 검증 대기. A/C 저장소 미수정.

## 14. 대화 검색 연동 (2026-11-27)

[대화 탐색 계약](CHAT_CONVERSATIONAL_SEARCH.md). 공통 Spring의 기존 채팅 API를 확장한다.
B ChatPanel 및 기존 인증 transport를 사용하며 C의 별도 B HTTP 호출/서비스 JWT는 필요하지 않다.
C 화면 통합 시 search_result를 설정 변경안보다 먼저 표시하고 기존 승인/취소 계약 유지.
A 데이터는 전체 활성 sites/notices를 읽기 전용으로 사용하며 사용자별 owner link는 소유권 확인에만 유지한다. A/C 저장소 및 A 데이터 변경 없음. B 전용 RLS/grant 변경은 별도 기록.
실제 사용자 연결/DB 권한/통합 E2E 미검증.

### 확정된 A/B 첨부 범위
필요 API 접근 제한으로 현재 A는 게시판 제목·본문·URL 및 기존 메타데이터를 제공하고 B는 이 데이터만 읽어 검색·분석·추천한다. 첨부 데이터 확보는 현재 인수 조건이 아니다. 향후 실서비스에서 A가 첨부를 파싱하여 읽기 쉬운 데이터로 제공할 수 있고 계약이 정해지면 B가 소비하는 방식으로 확장 검토한다. 첨부 전용 정보는 현재 확인 불가로 안내한다.

## 15. 통합 인계 기준 (2026-11-27 19:48 KST)
**최신 상태는 이 절 및 [실행 증거](SUPABASE_READ_PREFLIGHT.md)를 우선한다.** 독립 B 로컬 전체 회귀, 실제 Claude 관심 조건 설정·승인·저장·복원, 전체 활성 공지 검색, 제한 실제 추천 pilot, 실제 PostgreSQL worker rollback/C mock 경계 검증을 수행했다. 운영 사용자 매핑 및 팀 통합은 미완료. A/C 저장소 미변경.

기준 소스: B a07be4c, C main 8253075(변경 없음), A main d1a4a2839a5680bfc7580c727e1bf620b1c44701(재확인).
- A main.py refresh는 new_notice_ids를 반환하나 선택 사이트 및 bigint user_id를 사용한다. crawler.py는 신규 저장 및 수정 시 commit한다. 변경 ID를 commit 후 B 이벤트에 전달하는 연결은 아직 없다. B는 user_sites를 읽지 않으며 A 데이터/사이트 선택 기능 자체 삭제는 요구하지 않는다.
- C NoticeService.getNotices()는 예시 2건을 반환한다. C의 /me/notices 및 NotificationController에서 인증 사용자 기반 조회로 교체, 페이지 매핑, RecommendationNotificationPort 구현 등록, SSE 후 공지/알림 재조회 필요. 기존 NotificationService.createFromRecommendation은 사용자/공지/버전 중복 처리 및 변경 이벤트를 구현한다.
- C SecurityConfiguration의 /internal/**는 현재 notice:notify만 허용한다. 통합 시 외부 A notices-changed 경로에 recommendation:enqueue를 별도 매칭(넓은 규칙보다 우선), 사용자 JWT/기존 guest(dev) 경로 및 C 알림 권한 유지, B ChatSecurity와 중복 filter chain/JwtDecoder 통합. 공통 Backend API 응답/예외 어댑터, B schema validate 및 기존 C schema 초기화 충돌 해결. 공유 DB에 DDL 재적용 금지.
- B 운영 설정: 기본 worker off, 정책/공통 분석 revision 확인, 제한 JDBC와 서버 사용자 매핑 사용, Core 내부 인증 및 예산 상한. 90일 전체 활성 후보의 초기 backlog와 일 30건 제한은 운영 합의 필요. 전체 worker를 바로 활성화하지 않는다.
- 실제 개발 owner 관심 조건 v1의 현재 판단 3건: review 2, not_relevant 1. C current는 recommend만 반환하므로 이 owner의 현재 추천 목록은 비어 있는 것이 정책상 정상. 관련 공지 중 자격/마감 불명인 review를 별도 목록으로 표시할지는 B/C 합의 대상(알림은 recommend만 유지 권고). 실제 지원 자격 추정 금지. 이 판단 표본을 전체 정확도로 해석하지 않는다.
- 남은 실제 통합 검증: A 변경 이벤트 → B queue, 실제 worker → C 조회/알림 중복 → 화면 SSE 갱신, 신뢰된 사용자 식별/데이터 분리, 독립된 추가 사례에서 recommend/excluded/past 검증. 현 단계에는 상대 저장소 직접 수정·운영 알림·전체 유료 재평가를 하지 않는다.

## 16. 최종 통합 저장소 및 남은 범위 수정 (2026-11-27 사용자 확정)
C 및 통합 대상은 HaksaPick/HaksaPick-Production (main a210092), A는 Database-Crawler, B는 haksapick-chat feat/team-integration. Production 최신 C 코드는 추천 Source 경계, 초기 refresh, 피드백 API/DB 저장, 분류 화면 및 SSE 목록 갱신을 준비했다. [최신 C 계약](C_RECOMMENDATION_INTEGRATION.md#7-최종-통합-대상-변경-및-최신-계약-2026-11-27).
통합 전 1~3: 초기 학적 폼/저장 및 개인화, C 분류·확인사항·마감·전체 개수, 정확한 공지 ID 조회 코드 구현. 4: 신규/전체 회귀와 실제 PostgreSQL rollback 검증 대상. B 피드백 중복 수신/저장 개발 제외; C 기존 데이터 사용, 후속 품질 개선/추가 평가/임베딩 비교/첨부 분석은 추후 개발. 자동 트리거/Worker 코드 구현 및 기존 rollback 검증은 완료, 실제 통합 시 활성화 검증. Production/A 저장소는 변경하지 않았다. 신규 코드 실행 결과는 아직 미확인.

### 통합 전 1~4 검증 종료 (2026-11-27 20:31 KST)
학적 정보, C 표시 계약, 정확한 공지 ID 조회, 신규 및 기존 회귀/실DB rollback을 독립 B 범위에서 검증했다. d9f09f8 CI 전체 success; 증거는 [실행 기록](SUPABASE_READ_PREFLIGHT.md). 신규 학적 정보가 적용된 실제 Claude 평가 및 자동 Worker와 A/C 실제 통합은 후속 통합 검증. Draft PR #42는 병합하지 않았으며 Production/A 미변경. 다음은 5번 제출/통합 준비 및 이후 실제 통합이다.
