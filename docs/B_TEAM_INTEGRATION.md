# B 팀 연동 확인 및 단계별 계약 (2026-11-26)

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
알림 중복 기준은 팀 합의 필요. 실제 첨부 내용 분석은 미구현.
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
| A/Backend | 운영 read-only 접속 방식, 선택 게시판의 권한 확인, 새 공지·수정 공지·기존 공지 조회 범위/페이지 및 예시 JSON. 빈 사이트 선택은 전체 접근이 아님. |
| A | 날짜 추정 여부, 본문 없음/첨부, URL/첨부 변경 버전 표시. |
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
