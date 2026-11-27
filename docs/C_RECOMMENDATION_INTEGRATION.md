# C 파트 추천 결과 연동 가이드

> **사용자 존재 전제 (2026-11-27 사용자 확정):** HaksaPick에는 별도의 회원가입·로그인·로그아웃 기능/화면/흐름을 구현하지 않는다. 이미 존재하고 서버에서 식별 가능한 사용자가 서비스를 이용한다고 가정한다. 최초 서비스 진입/기존 사용자 문맥에서 학적 정보 및 확정 관심 조건을 조회하고, 필요 시 설정 및 추천을 실행한다. 독립 검증에서는 명시적으로 격리된 가상 사용자 문맥을 사용한다. 사용자 식별·소유권·데이터 분리 및 기존 공통 Backend 인증 계약은 유지하며, 임의의 클라이언트 user_id 신뢰나 인증 우회로 해석하지 않는다.

기준: B feat/team-integration (c05c0e8), C main (8253075), 2026-11-27 KST.
**B와 C는 최종적으로 하나의 Spring Boot Backend로 통합한다.**
내부 Java 서비스 호출을 기본으로 하고, 독립 개발 검증은 Mock 또는 명시적 HTTP 어댑터로 수행한다.
통합 B↔C에 별도 서버 URL, 서비스 JWT 발급/갱신은 필요하지 않다.
B의 개발 계약이며 A/C 저장소는 수정하지 않았다. 최신 API 및 DB 구조를 아래에 정리한다.
독립 B Java/Python 회귀, 제한 JDBC 및 실제 Claude pilot, 실제 PostgreSQL rollback/C Mock port 검증 완료(2026-11-27 19:48). 실제 A/C 통합 테스트는 아직 미검증이다. 최신 증거는 [실행 기록](SUPABASE_READ_PREFLIGHT.md) 참조.
[상세 운영 가이드](RECOMMENDATION_RUNTIME.md) · [DB SQL 검증 기록](evidence/2026-11-27-recommendation-queue.md)

## 1. C의 작업 항목

| 작업 | 연결 방법 |
|---|---|
| 기존 사용자 서비스 진입 (필요 시) | 기존 추천 목록 먼저 조회, RecommendationIntegrationService.enqueue로 비동기 작업 등록 |
| 사용자 수동 추천 갱신 | 공통 Backend의 인증 API에서 enqueue 호출, 202는 대기 등록 성공이지 추천 완료가 아님 |
| 맞춤 공지 목록 | 기존 NoticeService.getNotices()의 예시 공지 2건을 B RecommendationIntegrationService.current 직접 호출로 교체 |
| 추천 기록 화면이 필요할 때 | B RecommendationIntegrationService.history 직접 호출 (전체 판단, 추천만 표시하려면 bucket=recommend) |
| 추천 도착 신호 | C가 RecommendationNotificationPort 구현 Bean 등록, 기존 NotificationService 직접 호출; SSE 수신 시 맞춤 공지와 알림 재조회 |
| 목록 갱신 보완 | 추천 취소·마감·중복 알림·알림 미생성 시에는 SSE가 보장되지 않아 별도 재조회 정책 협의 |
| 사용자 연결 | 공통 사용자 JWT sub ↔ A bigint 매핑 협의. 통합 B↔C 별도 서비스 JWT 불필요 |

C main의 NoticeController는 /api/tools/haksapick/me/notices에서 items/totalCount/nextCursor를
반환한다. B current는 items/page/size/hasMore이므로 페이지 계약을 변환하거나 합의한다.
기존 C 공개 /me/notices 경로와 C 화면의 NoticeResponse 필드를 유지하는 통합을 권장한다.
C의 NotificationController에서도 NoticeService를 호출하므로 사용자별 조회로 전환할 때
알림에 포함하는 공지 정보도 사용자 소유권에 맞게 처리한다.

C frontend의 App.tsx는 startNotificationEvents(actions.refresh, ...)를 연결하고,
noticeActions.ts의 refresh()는 refreshAlerts(true)만 호출한다.
따라서 현재 맞춤 공지 목록은 SSE로 갱신되지 않는다.
기존 SSE 구독을 재사용하되 공지 목록도 GET하여 반영한다.
연결/재연결 및 읽음 이벤트 때문에 매번 AI 추천 refresh POST를 재호출하지 말 것.
서비스 진입 시 초기 갱신/명시적 수동 추천 요청과 단순 조회·알림 갱신을 구분한다.

## 2. C → B 내부 서비스 계약 (기본)

C의 공통 Controller/Service에 `com.haksapick.chat.RecommendationIntegrationService`를
주입해서 호출한다. 외부 요청의 JWT는 공통 Spring Security에서 검증하고 owner는 인증
principal의 subject에서 결정한다. 사용자 입력의 임의 owner를 전달하지 않는다.

```java
recommendations.enqueue(authenticatedOwner);
var current = recommendations.current(authenticatedOwner, 0, 30);
var history = recommendations.history(authenticatedOwner, 0, 30);
```

기존 C /me/notices 등의 공개 API를 유지하고 반환 DTO/페이지 형식만 매핑한다.
B의 아래 HTTP 경로는 외부 사용자 인증 진입점 또는 독립 검증용으로 유지한다.
C Backend가 B Backend를 HTTP로 재호출할 필요는 없다.

공통 prefix: /api/tools/haksapick. HTTP 진입점은 사용자 JWT Bearer 사용.

| Method / path | 응답 |
|---|---|
| POST /me/recommendations/refresh (body 없음) | 202 {"queued":true}; 미연결 owner 409 |
| GET /me/recommendations/current?page=0&size=30 | items/page/size/hasMore |
| GET /me/recommendations/history?page=0&size=30 | items/page/size |

page 0부터, size 1~100 (기본 30). current는 최신 사용자 설정·게시판·공지 버전·digest·
정책 revision·마감 상태가 일치하는 recommend만 조회한다.
실제 사용자 연결 및 worker 활성화 전에는 개발 예시 SQL만 사용한다.

### current 응답 예시 (형식 설명용, 실제 API 응답 아님)

```json
{
  "items": [{
    "id": "3760",
    "title": "[안내] 2026년 11, 12월 인재개발원 진로·취업 프로그램 안내",
    "category": "학과(부)",
    "department": "무역학과 공지사항",
    "publishedAt": "2026-11-26",
    "sourceUrl": "https://trade.cnu.ac.kr/trade/community/notice.do?mode=view&articleNo=604371",
    "reason": "진로·취업 관련 관심 조건에 해당합니다.",
    "tags": [],
    "notice_version": "1808533276311829265d3e1fafc81cb4fff837e66b7bd9694925f9ca6661d243",
    "evaluated_at": "2026-11-26T15:36:39Z"
  }],
  "page": 0,
  "size": 30,
  "hasMore": false
}
```

title/category/department/publishedAt/sourceUrl은 A 데이터에서 결합한다.
category는 사이트 분류, department는 사이트 이름(실제 소속 학과가 항상 보장되지는 않음),
publishedAt은 A의 날짜 문자열로 게시 시각은 제공하지 않는다. tags는 현재 빈 배열이다.

## 3. B → C 추천 알림 (내부 직접 호출 기본)

B는 검증된 recommend 결과와 outbox를 DB에 저장한다.
커밋 이후 RecommendationDeliveryWorker가 현재 사용자/공지/조건/추천 여부를 재확인하고
`com.haksapick.chat.RecommendationNotificationPort.deliver(NotificationCandidate)`를 호출한다.

C 담당자는 [CRecommendationNotificationAdapter.java](../backend/integration-examples/CRecommendationNotificationAdapter.java)
를 통합 Spring의 notification 패키지에 적용하면 된다.
실제 C main의 서비스 시그니처에 맞춘 Java 소스이며 B-only 컴파일 대상은 아니다.
핵심은 기존 HTTP Controller를 호출하는 것이 아니라 다음 메서드를 직접 호출하는 것이다.

```java
var result = notifications.createFromRecommendation(
    new RecommendationNotificationRequest(
        candidate.user_id(), candidate.notice_id(),
        candidate.content_version(), true, candidate.reason()));
return new Receipt(Status.valueOf(result.status().name()), result.notificationId());
```

C의 CREATED 또는 DUPLICATE 및 유효한 notificationId(UUID)를 발송 성공으로 인정한다.
C의 트랜잭션 커밋 이후 반환하는 계약을 유지한다. 별도 트랜잭션을 worker 전체에 열지 않는다.
기존 C 중복 키 user_id/notice_id/content_version, 커밋 후 notifications-changed SSE는 유지한다.
B는 최대 5회 재시도하며 C 포트 Bean이 없으면 outbox를 소비하지 않고 pending을 유지한다.
C 수신 시점의 소유권·현재 버전 재검증도 협의한다.

전달 DTO 예시(실제 발송 아님, 내부 Java record의 필드):
```json
{
  "user_id": "<authenticated-user-sub>",
  "notice_id": "3760",
  "content_version": "1808533276311829265d3e1fafc81cb4fff837e66b7bd9694925f9ca6661d243",
  "notify_candidate": true,
  "reason": "진로·취업 관련 관심 조건에 해당합니다."
}
```
공지 목록에는 notice_version, 알림 요청에는 content_version으로 동일 A content_hash 사용.

**독립 HTTP 검증은 선택 사항이다.** 기존 C /internal/recommendations/notifications
POST는 C의 외부 서버 진입점으로 유지되며 호출할 경우 기존 notice:notify JWT가 필요하다.
B의 HTTP 어댑터는 supabase + standalone-notification-http 프로필에서만 등록된다.
통합 환경에서는 해당 프로필/URL/서비스 토큰을 사용하지 않는다.
Frontend 사용자 JWT와 소유권 검증은 그대로 유지한다.

## 4. DB 계약과 시연 데이터

| 테이블 | 용도 |
|---|---|
| public.b_recommendation_result | 사용자/설정/원본 단위 최신 판단 |
| public.b_recommendation_history | 실행별 누적 판단, 덮어쓰지 않음 |

공통: owner_id(JWT sub), notice_id(A bigint를 문자열로 표현), notice_version(A content_hash),
content_sha256(B 원문+URL digest), site_id, posted_at, preference_version, evaluated_at(UTC),
bucket, reason, reason_codes(쉼표 구분), deadline_kind/date/time, policy_revision, origin.
이력 추가: id, run_id, result_id, title, source_url, decision_details_json
(relevance, eligibility, deadline_status, condition_matches; 실패 및 demo는 null 가능).
JSON API는 reason_codes를 배열, decision_details_json을 details 객체로 반환한다.
bucket: recommend/review/ineligible/past/excluded/not_relevant/analysis_error.
현재 목록은 recommend만, history는 전체 실제 판단을 반환한다.
이력 보존과 화면 표시 정책은 별개이며 history를 현재 추천 목록으로 사용하지 않는다.

SQL Editor 또는 승인된 서버 역할에서 개발용 조회:
```sql
SELECT r.notice_id, n.title, s.category, s.name AS department,
       n.posted_at, n.url AS source_url, r.reason, r.notice_version,
       r.evaluated_at, r.origin
FROM public.b_recommendation_result r
JOIN public.notices n ON n.notice_id::text = r.notice_id
                     AND n.content_hash = r.notice_version
JOIN public.sites s ON s.site_id = n.site_id
WHERE r.owner_id = 'demo-user' AND r.origin = 'demo';

SELECT notice_id, title, source_url, bucket, reason, evaluated_at, run_id, origin
FROM public.b_recommendation_history
WHERE owner_id = 'demo-user' AND origin = 'demo'
ORDER BY evaluated_at DESC, id DESC;
```
실제 Supabase에 demo-user / 공지 3760의 결과 1건과 이력 1건이 존재한다.
실제 AI 판단이 아닌 연동 시연 데이터다. demo-user는 운영 API에서 차단하며 실제 추천/알림
대상에 포함하지 않는다. 위 SQL은 개발용이며 운영 필터를 모두 포함한 쿼리가 아니다.
브라우저에서 Supabase 직접 조회하지 말 것. 실제 목록은 B current/API 또는 동일한 검증
서비스를 사용한다.

## 5. 통합 전 확인

- 공유 Supabase B 11개 테이블 생성 및 SQL 검증 완료. B 전용 JDBC 로그인/권한 및
  A source SELECT/RLS 권한은 별도 연결 필요, 현재 verified owner mapping 0명.
- B worker 기본 비활성. 실제 유료 모델/알림 발송은 하지 않았다.
- A가 변경된 공지를 알려주는 이벤트는 별도 담당자 연동.
- B current/history DTO는 현재 코드 계약이며 C 공개 API 변경은 별도 협의.
- C 기존 mock 교체, 서비스 진입/수동 내부 서비스 호출, C 포트 Bean 적용 및 SSE 맞춤 공지 조회는 C 통합 작업이다.
- B→C HTTP/서비스 JWT는 통합 필수 요건에서 제거했다. A의 외부 이벤트와 Core 인증은 유지한다.
- Java/Python 신규 테스트와 전체 실제 E2E 실행 전이며 완료/운영 검증으로 표시하지 않는다.

## 6. 인계 시 유의 (2026-11-27 19:48 KST)
독립 B에서 C 내부 서비스 current/history 및 mock C receipt 경계를 실제 PostgreSQL rollback으로 검증했다. DB에 합성 결과·이력·queue/outbox가 남지 않았음을 확인했다. 실제 C NotificationService Bean 및 UI 연동은 미완료. 제한 JDBC 권한과 개발 owner 매핑 1개는 검증 완료, 운영 subject 매핑은 별도. 실제 관심 조건 v1 결과는 review 2/not_relevant 1이므로 current의 recommend 전용 정책상 빈 목록이 정상이다. review를 사용자에게 별도로 보여주는 UI 정책은 합의 필요하며, 이를 recommend나 알림으로 임의 승격하지 않는다. 이전 5절의 미검증 상태 중 독립 B 테스트 관련 항목은 이 절이 대체한다.

## 7. 최종 통합 대상 변경 및 최신 계약 (2026-11-27)
최종 대상은 [HaksaPick-Production main a210092](https://github.com/HaksaPick/HaksaPick-Production/tree/a210092ea88bc16fc1eddffbe442a1caf5b747bd). 기존 haksapick main 8253075는 과거 참조. Production의 INTEGRATION_C.md, RecommendationSource, NoticeFeedbackController/Service/Entity, NoticeResponse, noticeBuckets.ts, NoticesPage, PreferencesPage 및 schema.sql을 확인했다.
- C는 기존 추천 Source 인터페이스/refresh/SSE 목록 재조회/피드백 저장을 구현했다. B 어댑터 등록 시 ExampleRecommendationSource 제거, C NoticeResponse에 bucket/checkItems/deadline/originalBucket 추가 및 withMyFeedback에서 보존, current 페이지의 totalCount 전달. C의 탭별 전체 개수·후속 페이지 로딩 정책은 별도 연결. 표시 대상 전체 totalCount는 past 포함이며 현재 받은 페이지의 항목 수와 다르다.
- C의 피드백 소유권 확인은 현재 첫 100개 조회에 의존한다. 통합 시 B currentById(owner,id)로 교체. 알림 정보는 noticeById(owner,id)를 사용해 현재 목록에서 제외된 과거 추천의 활성 원문을 조회할 수 있다. 과거 notification version과 현재 source version 구분; 원문 삭제/비활성 시 정보 없음 처리. B는 C 알림 port 기존 방식 유지.
- C 피드백 테이블 c_notice_feedback (owner_id, notice_id PK; notice_version, helpful/not_relevant, created_at, updated_at) 재사용. B에 중복 피드백 수신/저장 구현 없음. 품질 개선 및 평가 변경 이력 추가는 후속 개발. C DB 적용 및 실제 통합 검증 전.
- B AcademicProfileForm + ChatGateway.saveProfile을 C 최초 진입에서 호스트 인증 컨텍스트로 연결하고 미입력 시 건너뛰기 가능. 기존 B ChatPanel은 설정 화면에서 편집 가능. B의 ChatExperience는 독립 개발용 첫 진입 폼이며 C의 화면 전체를 복사하지 않는다.
- 공통 SecurityConfiguration의 넓은 internal/** notice:notify 규칙 앞에 A notices-changed 추천 실행 scope를 배치. C/B 단일 Spring, JWT subject 및 기존 C 응답 계약 유지. Production 저장소 직접 변경 없음. 신규 테스트 실행/CI 확인 전.
