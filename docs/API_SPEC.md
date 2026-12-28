# HaksaPick B 파트 API 계약 v0.1

> **사용자 존재 전제 (2026-11-27 사용자 확정):** HaksaPick에는 별도의 회원가입·로그인·로그아웃 기능/화면/흐름을 구현하지 않는다. 이미 존재하고 서버에서 식별 가능한 사용자가 서비스를 이용한다고 가정한다. 최초 서비스 진입/기존 사용자 문맥에서 학적 정보 및 확정 관심 조건을 조회하고, 필요 시 설정 및 추천을 실행한다. 독립 검증에서는 명시적으로 격리된 가상 사용자 문맥을 사용한다. 사용자 식별·소유권·데이터 분리 및 기존 공통 Backend 인증 계약은 유지하며, 임의의 클라이언트 user_id 신뢰나 인증 우회로 해석하지 않는다.

> 최신 통합 전제(2026-11-27): 동일 Spring 내부 B/C 서비스 호출이 기본이다. 이전 B→C HTTP 계약은 선택적 독립 검증용이며, 문서 마지막의 통합 Backend 내부 서비스 절과 [C 연동 가이드](C_RECOMMENDATION_INTEGRATION.md)를 우선한다.

> 문서 상태: **합의된 동작 원칙 + 제안 API 형태** (2026-11-18)
> 기준: [PRD](PRD.md) · [데이터 구조](DATA_MODEL.md) · [개발 프로세스](DEVELOPMENT_PROCESS.md)
>
> **중요:** 현재 구현된 엔드포인트/검증 완료된 API를 설명하는 문서가 아니다. `확정(원칙)`과 `제안(경로·JSON 필드)`은 다르다. Backend·C 파트 연동 전 경로 및 필드명, 응답 래퍼를 합의해야 한다.

## 1. 확정된 통신·권한 계약

| 항목 | 상태 | 반드시 지킬 계약 |
|---|---|---|
| 브라우저 ↔ Backend | 확정(원칙) | Frontend는 `/api`를 통해 Spring Boot만 호출. Core/Claude 직접 호출 금지 |
| 인증·소유권 | 확정(원칙) | 인증이 필요한 요청은 JWT Bearer 전제. 사용자 식별과 권한 검사는 Backend 담당 |
| Backend ↔ Core | 확정(원칙) | Spring Boot가 FastAPI Core의 구조화된 HTTP API 호출 |
| Core ↔ LLM | 확정(기술 방향) | Claude Haiku, LangChain·LangGraph를 기본 채택하되 어댑터로 되돌릴 수 있게 설계 |
| 사용자 설정 변경 | 확정(업무 규칙) | Core/LLM은 **변경안을 제안**하고 Backend만 승인된 변경안을 검증·저장 |
| 승인 | 확정(업무 규칙) | 승인 전 확정 데이터 불변; 승인 시 소유권·기준 버전·중복 실행 검증 |
| 데이터 신뢰성 | 확정(업무 규칙) | 입력/LLM 결과를 구조 검증하고, 오류 발생 시 확정 설정을 변경하지 않음 |
| 추천 | 확정(업무 규칙) | 관련성과 자격을 구별, 출처·근거·불확실성을 제공 |
| 성공/오류 응답 | 팀 협의 필요 | 기존 Backend 공통 응답 규약을 따라야 함. 새 응답 래퍼 임의 확정 금지 |

아래 API 경로·필드·에러 코드는 **제안**이다. 확정된 상호운용 계약으로 취급하지 않는다.

## 2. 필요한 작업(operation)과 제안 경로

| 업무 작업 | FE → Backend 제안 경로 | Backend → Core 제안 경로 | 실행 주체/효과 |
|---|---|---|---|
| 확정 설정 조회 | `GET /api/tools/haksapick/preferences` | 없음 | Backend가 인증 사용자 설정 조회 |
| 대화 및 변경안 생성 | `POST /api/tools/haksapick/chat` | `POST /internal/haksapick/interpret` | Core는 질문/설정 변경안 **반환만** |
| 변경안 승인 | `POST /api/tools/haksapick/proposals/{proposal_id}/approve` | 없음(원칙적으로 불필요) | Backend가 본인·버전·원본 변경안 검사 후 DB 원자적 반영 |
| 변경안 취소 | `POST /api/tools/haksapick/proposals/{proposal_id}/cancel` | 없음 | Backend가 pending 취소 |
| 추천 분석 | `POST /api/tools/haksapick/recommendations/refresh` | `POST /internal/haksapick/recommend` | Backend가 수집된 공지 후보+확정 조건을 Core에 전달, 추천 결과 저장/반환 |
| 추천 결과/피드백 | 경로 미정 | 필요 시 내부 분석 호출 | C 파트와 협의; B는 판단 결과 계약만 제안 |

- 위의 **모든 경로는 미확정 예시**다. `toolCode`, 실제 Backend basePath 및 Core internal route는 연동 팀과 협의해 결정한다.
- 백엔드 공통 성공/예외 응답의 필드와 HTTP 상태 매핑은 기존 제품 규약에 맞춰 확정한다.
- 변경안 승인 요청에 `user_id`를 넣어 권한을 얻는 설계는 금지한다. 서버가 인증 주체를 결정한다.

## 3. Core 대화 해석 API — JSON 초안 (미확정)

요청은 Backend가 권한을 확인하고 필요한 컨텍스트만 선별해 구성한다. 아래 값은 모두 **가상 예시**다.

```json
{
  "message": "장학금 관련 공지는 알려주되 국가장학금은 빼줘",
  "preference_version": 3,
  "confirmed_preferences": {
    "interests": [],
    "conditions": []
  },
  "recent_history": [],
  "pending_change": null
}
```

응답 예시:

```json
{
  "assistant_message": "장학금 공지는 포함하고 국가장학금은 제외하는 조건으로 변경할까요?",
  "decision": "propose",
  "proposed_changes": [
    {
      "operation": "add",
      "target_condition_id": null,
      "condition": {
        "scope": "notices",
        "polarity": "include",
        "text": "장학금"
      }
    },
    {
      "operation": "add",
      "target_condition_id": null,
      "condition": {
        "scope": "notices",
        "polarity": "exclude",
        "text": "국가장학금"
      }
    }
  ]
}
```

- `decision`의 의미상 분기는 **`ask` / `propose` / `no_change`**로 합의된 방향이다. 정확한 열거형·필드명은 제안.
- 여러 조건의 추가/수정/삭제를 처리하며, 이미 확정된 조건은 자동으로 삭제하지 않는다.
- `proposed_changes`는 **명령이 아니라 신뢰되지 않는 제안**이다. LLM 응답에 있는 기존 `target_condition_id`가 실제로 사용자 소유인지 Backend에서 확인한다.
- 제안 저장소, 제안 ID 발급, 유효기간·승인 시 스냅샷 보존 방식은 Backend와 최종 합의가 필요하다.
- Core는 자체적으로 데이터베이스에 쓰거나 권한을 부여하지 않는다.
- 오류는 명시적으로 실패 처리하며 변경 제안이나 저장 성공으로 위장하지 않는다.

## 4. 변경안 승인 API — 업무 계약(확정) / 요청 형태(미확정)

- 변경안은 Backend에서 사용자·원본 내용·기준 버전과 연관된 상태로 관리되어야 한다.
- 승인 시 **이미 제시했던 변경안**을 검증하여 적용한다. 클라이언트가 자유롭게 첨부한 다른 `proposed_changes`를 그대로 적용하지 않는다.
- 버전이 오래되었거나 다른 사용자 제안이면 저장하지 않고 실패 처리한다.
- 동일 승인 재전송이나 병렬 승인도 **최대 한 번만** 반영한다.
- 승인/취소 결과를 사용자에게 명시하며, Core의 자체 추론이나 LangGraph 재개만으로 확정 상태가 변하지 않는다.
- HTTP 상태 코드(예: 충돌 409) 및 오류 스키마는 Backend 규약 확정 후 명시한다.

## 5. 공지 추천 API — 논리적 계약

**입력에 필요한 정보(의미 수준 확정):** 공지 식별자, 본문/제목, 출처, 게시/갱신 시점(확인 가능하면), 확정 사용자 조건 및 버전. 수집 저장소의 **실제 컬럼명과 포맷은 A·DB 팀이 정할 사항**이다.

**출력에 필요한 정보(의미 수준 확정):**
- `notice_id`를 통해 원본과 연결
- `relevance` (개인 관심 관련성)
- `eligibility` (지원 자격 충족 여부, 모름/불명확 포함)
- 추천 또는 제외 이유, 근거가 되는 공지 내용/원문 위치, 출처 링크
- 기한·자격 등의 불명확성 명시

JSON 필드명, 점수/라벨 방식, 한 번에 처리할 후보 수와 결과 저장 책임은 **미확정**이다. A 파트 수집 구현을 이 문서에서 변경하지 않는다.

## 6. 실제 연동 전에 반드시 합의할 부분

| 확인 사항 | 협의 대상 | 완료 조건 |
|---|---|---|
| 공지 ID·본문·출처·버전/갱신 필드 | A/DB ↔ B | 실제 샘플 JSON과 누락 필드 처리 규칙 확정 |
| 사용자 확정 설정 저장·조회 스키마 | Backend/DB ↔ B | 소유권·버전·승인 원자성 계약 확정 |
| FE 채팅/승인/추천 API 경로 및 공통 응답 래퍼 | Backend/C ↔ B | API_SPEC와 OpenAPI·클라이언트 타입 일치 |
| Core 요청·응답 필수 필드/오류 타입 | Backend ↔ Core | Pydantic/Java DTO 및 계약 테스트 통과 |
| 변경안 보관/삭제/대화 데이터 보존 정책 | 팀 협의 | 실제 사용자 데이터 저장 전에 확정 |

## 7. 코드화할 때의 검증 규칙

- Pydantic 모델과 Spring DTO에 **같은 계약**을 구현한다. 필드 불일치를 Mock 계약 테스트로 실패시키도록 한다.
- 정상 대화, 수정·제외·삭제, 승인 전 불변, 타인 권한, 동시성 충돌, 중복 승인, 악성 입력, 타임아웃을 필수 테스트로 분류한다.
- LangChain ↔ Claude SDK 및 LangGraph ↔ 기본 Python으로 교체해도 API 계약을 바꾸지 않는다.
- 테스트가 작성되지 않았거나 실제로 실행되지 않았다면 **코드 계약 구현 완료로 표시하지 않는다**.

### B 내부 대화 상태 전달 보완 (팀 통합 전 호환 확장)

기존 `POST /chat` 요청의 `message`, `recent_history`에 선택 필드 `active_proposal_id`(최대 128자), `unresolved_question`(최대 500자)를 추가한다. 기존 요청은 그대로 허용한다. 브라우저는 현재 화면의 검토 중 카드 ID와 마지막 추가 질문을 전달할 수 있다. Backend는 JWT 소유자, PENDING 상태, 유효기간, 현재 설정 버전을 모두 확인한 제안만 기존 Core `pending_proposal` 객체로 구성한다. 다른 사용자·취소·만료·낡은 제안은 컨텍스트에 포함하지 않는다. 질문 문자열은 신뢰되지 않는 문맥 힌트이고 승인 권한이 아니다. 기존 승인/취소 엔드포인트, 응답 JSON 및 DB 스키마는 유지한다. B 내부 확장이며 팀 공통 API 확정은 별도 협의한다.

### A/C 소스 기반 통합 준비 (2026-11-26)

[팀 연동 확인 및 계약](B_TEAM_INTEGRATION.md)에 A의 실제 스키마 및 C의 알림
입력 계약을 확인하여 기록했다. B 내부 7개 공지 컬럼 projection 어댑터를
추가했다. 이는 운영 API/DB 계약 확정이나 실연동 완료가 아니다.


### B 내부 추천 실행 API (개발 계약)

POST /internal/haksapick/recommend, X-HaksaPick-Internal-Token (기존
대화 API와 동일한 서버 간 인증). Backend만 호출하며 외부 공개 API가 아니다.
요청: preference_version (strict nonnegative int), confirmed_preferences,
academic_profile (optional), selected_site_ids (필수, Backend가 전달한 실제 후보 출처 ID allowlist; 빈 배열은 전체 허용 아님),
notices (A의 7개 projection 객체 배열, 개발용 최대 3건).
Core 서버 시계 사용, 사용자 ID 및 실행 시각 입력 없음. Backend가 소유권과
확정 스냅샷을 검증하고 조회한 데이터만 전달해야 한다. selected_site_ids는
내부 메타데이터 필터이며 사용자 게시판 선택이나 인증/권한 자체가 아니다. 검색 및 추천의 원천 후보는 전체 활성 수집 출처다.

응답: preference_version, evaluated_at, status (complete/partial/failed),
input_count, excluded_notice_ids, results (기존 RecommendationResult),
failures (기존 PipelineFailure), retrieval_used, retrieval_positive_count,
retrieval_fallback_reason. 명시적 실패는 관련 없음으로 변환하지 않는다.
입력 전체 검증 후 실행, 잘못된 행은 배치 422, 요청/컨텍스트 한도 413,
인증 401/미설정 503, 동시 실행 초과 429. 부분/전체 분석 실패는 HTTP 200
내 status 및 failures로 표현하므로 Backend는 status 검사 필수.
DB 쓰기/알림 발송 없음.

기본 실제 추천 호출 비활성화(503). Mock factory 주입으로 무과금 계약 테스트.
실제 활성화는 HAKSAPICK_RECOMMENDATION_ENABLED=1 명시 설정 필요;
기존 ANTHROPIC_API_KEY 및 HAKSAPICK_LOCAL_MAX_CALLS,
HAKSAPICK_LOCAL_BUDGET_USD 사용. 앱 인스턴스 공유 local budget,
프로세스 재시작 시 초기화, 분산/운영 과금 한도 아님. 요청 간 공통 분석
cache 비활성화(권한 범위 계약 미확정). 요청마다 새 파이프라인.
동기 개발용 3건 제한은 운영 성능 목표가 아니며 실제 Backend timeout 및
비동기 실행 방식/캐시·저장·스냅샷 버전 재검증은 후속 협의.
팀 공개 API 및 운영 계약 확정 아님.


### B 내부 추천 결과 저장 및 C main 대응 (개발 계약)

Backend 전용 `RecommendationExecutionService.execute(owner, AuthorizedNotices)`는
서버가 권한을 확인한 게시판·공지에만 사용한다. 새 공개 HTTP 엔드포인트는 추가하지 않는다.
Core의 기존 내부 추천 API는 그대로 사용하며 B_CORE_RECOMMEND_URL과 내부 토큰이 필요하다.
기본 미설정 상태에서는 외부 호출을 하지 않는다.

`RecommendationResultStore.readCurrent`는 현재 설정 및 원본 스냅샷의 분류/이유/마감/평가시각을 제공한다.
`forC`는 C main의 기존 UI에 맞춰 현재 추천 가능 결과만 id/notice_version/reason으로 투영하고,
알림 후보는 C의 기존 wire 이름으로 구성한다.

```json
{"user_id":"example-user","notice_id":"15","content_version":"example-content-hash","notify_candidate":true,"reason":"관심 조건과 관련된 공지입니다."}
```

위 값은 가상 예시이며 실제 content_version은 A content_hash(64자리)이다.
C가 인증 사용자와 A 원본을 조회하여 NoticeResponse를 구성해야 한다.
C 호출 및 화면 연결은 미구현, bucket 확장 계약은 팀 합의 전이다.


### 비동기 추천 실행·C 조회 (2026-11-27 개발 계약)
[RECOMMENDATION_RUNTIME.md](RECOMMENDATION_RUNTIME.md) 참조.
Core /internal/haksapick/rank는 최대 30건의 승인된 원본을 BM25로 정렬하며 LLM 호출 없음.
기존 /internal/haksapick/recommend에 optional cached_analyses 및 응답 common_analyses/cache_hits를 추가.
스냅샷 및 analysis_revision이 일치하는 캐시만 사용하고 재검증.
B refresh/notice-changed/current/history 경로, scope, 페이지 및 C 송신은 운영 가이드와 동일.
A/C 실제 연결 및 운영 계약 확인 전 worker 기본 비활성.


### 통합 Backend 내부 서비스 우선 (2026-11-27)

B/C 공통 Spring에서 RecommendationIntegrationService.enqueue/current/history 및
RecommendationNotificationPort.deliver를 Java로 직접 호출한다. 인증 owner는 공통 Controller에서
확립하며 B/C 내부 HTTP 또는 서비스 JWT는 필수가 아니다. 기존 HTTP 경로는 사용자 인증
진입점 또는 독립 검증용으로 유지한다. B→C HTTP 어댑터는 별도 standalone-notification-http
프로필에서만 등록. 자세한 연결 예시는 [C 연동 가이드](C_RECOMMENDATION_INTEGRATION.md).

### 대화형 공지 검색 (2026-11-27 개발 계약)

기존 POST /api/chat 요청의 선택 필드 recent_notice_ids(최대 8개, 양의 정수 ID 문자열).
Core interpret 요청에는 서버 설정 notice_search_enabled, today_kst 및 최근 ID가 추가된다.
기존 decision과 함께 optional search_plan(mode, groups, notice_ids, posted_from, posted_to)을 반환.
mode: search/refine/details/current/history/reason. groups 최대 4개, 그룹별 1~4개 키워드,
AND 내부/OR 사이. 게시일 ISO 날짜. 검색 계획의 ID 및 범위를 Backend가 검증한다.
Backend Reply optional search_result(status,items,limited,kind,synthetic), replaced_proposal_id.
카드: notice_id, title, site_id, posted_at, source_url, excerpt. 기존 승인 API를 재사용한다.
상세 [대화 탐색 문서](CHAT_CONVERSATIONAL_SEARCH.md). 신규 공개 검색 엔드포인트 없음.

**Production 로컬 검증 보완 (2026-12-01, 원격 병합 전):** `refine`에서
`eligibility_check=true`이면 새 키워드 없이 최근 결과의 지원 자격 근거를 확인할 수 있다.
이 경우에도 최근 결과가 없으면 재질문하며, 지정한 ID는 최근 결과 안에 있어야 한다.
Backend는 기존 결과 ID로만 조회하고 새 전체 검색으로 확대하지 않는다.
검색어·게시일·지원 자격 확인이 모두 없는 `refine`과 검색어·게시일 없는 신규 `search`는 거절한다.
공개 요청/응답 필드 및 사용자 승인·소유권·버전 계약은 바꾸지 않는다.
모델 제공사에 대한 엄격한 도구 형식 적용은 내부 전송 방식이며 이 API 계약을 대신하지 않는다.
개인 학적 자격을 확인하는 후속 `refine`에서는 사용자가 쓰지 않은 학년·학과를
원문 키워드나 게시판 조건으로 자동 변환하지 않는다. 명시하지 않은 게시일/게시판 조건을
제거하되 명시한 지역·주제·날짜·출처 조건은 보존한다. 원문/학적 정보가 부족하면 확인 필요이며,
검색 결과 0건을 특정 기간 문제의 증거로 해석하지 않는다.
독립적인 신규 검색은 이전 대화·결과 ID를 모델 문맥에서 제외하되 확정 조건·학적 정보·
승인 대기안과 버전은 유지한다. 이는 내부 문맥 선택이며 공개 DTO 변경은 아니다.

**Production 로컬 보완 (2026-12-02, 원격 병합 전):** 제공사 내부 검색 출력은
`operation`으로 새 검색·기존 결과 필터·자격 비교·상세 조회를 구분한다.
기간·게시판·자격 조건은 현재 사용자 요청의 인용을 검사하고, 상대 게시 기간은 서버가
기준 날짜로 계산한 뒤 기존 `SearchPlan`으로 변환한다. 문장 표현 목록에 없다는 이유로
날짜/게시판 필드를 금지하거나 삭제하지 않는다. 인용 존재 검사는 의미의 정확성을 보장하지
않으므로 별도 의미 평가를 수행한다. 현재 요청의 `request_kind`(조회/설정/일반 대화)를
먼저 분류하고 조회 작업이 생략되지 않았는지 검사한다. 과거 검색이 현재의 설정 전용 요청을
조회 요청으로 바꾸지 않는다. 사용하지 않는 근거 항목은 실제 필터를 만들지 않는다.
공개 DTO·승인·소유권·버전 계약과 요청당 최대 1회 보완 호출 정책은 유지한다.

## Production 로컬 추천 불일치 보완 (2026-12-02, 병합 전)

포함 관심 조건이 모두 `not_matched`이면 전체 관련성이 높아도 정상 추천하지 않는다.
기존 필수 제외 우선 분류가 없는 경우 `not_relevant`이며 `include_unmatched` 사유를 기록한다.
일치한 포함 조건이 없고 불확실성이 남으면 `review`를 기본으로 하되,
기한 경과·자격 미충족·필수 제외의 기존 우선 분류는 유지한다.
여러 조건 중 하나가 일치하면 기존 판단을 계속한다.
Core의 최종 분류와 Backend 저장 검증에 같은 규칙을 적용한다.
같은 결과·평가 시각의 이력에서 포함 조건 일치가 없는 과거 추천은 현재 목록과
새 C 알림 전달 후보에서 제외한다. 인증·소유권·설정 버전·원문 동일성 계약은 유지한다.
공개 요청·응답의 필드 구조나 새 DB 스키마를 추가하지 않는다.

## 2026-11-27: 초기 학적 폼 및 C 최신 계약 보완 (B 개발)
- GET /api/tools/haksapick/preferences: 기존 preference_version/confirmed_preferences에 academic_profile 추가. null은 초기 입력 미완료, 빈 객체(실제 반환은 필드 null 가능)는 명시적 건너뛰기. 학교는 현재 CNU 단일 수집 범위, 별도 계정 관리/학교 인증 없음.
- POST /api/tools/haksapick/preferences/profile: JWT subject 소유자, 정확히 {preference_version,academic_profile}. 프로필 필드는 department(최대120), year(1~10 정수), enrollment_status(enrolled/on_leave/graduated/other), completed_credits(0~500 정수), previous_term_gpa(0~5), gpa_scale(0 초과~5). 모두 선택. 평점은 만점 이하. 실제 사용자 입력을 학적 기관에서 검증한 사실로 간주하지 않는다. null 또는 누락 필드는 미입력; 전체 교체이며 명시적 빈 객체 허용. 400 형식, 401 인증, 409 버전 충돌. 동일 최신 프로필 재저장은 버전 증가 없음. 기존 관심 조건 불변. LLM은 프로필 변경 권한 없음. 변경은 사용자 폼으로만 가능.
- GET /me/recommendations/current: 기존 items/page/size/hasMore + totalCount(현재 설정·정책·원문 일치하는 표시 대상 전체, past 포함). 카드에 bucket/checkItems/deadline/originalBucket 추가. recommend/review/ineligible/past 표시, excluded/not_relevant/analysis_error 미표시. 마감 경과는 현재 KST 기준 past로 전환, 이전 분류가 확인될 때만 originalBucket. 날짜만 있고 오늘인 마감은 review. 알림은 기존 안전한 recommend만 유지. C Backend/Frontend 매핑 변경 필요.
- 내부 Java RecommendationIntegrationService.currentById(owner,id)는 같은 현재 표시 계약/소유권, 첫 페이지 제한 없이 조회. noticeById(owner,id)는 현재 표시 또는 과거 실제 recommend 이력이 있는 사용자·활성 출처의 현재 원문/버전 조회. GET /me/recommendations/notices/{noticeId}는 후자에 대응, 404 미소유/삭제·비활성/불량 원문. 과거 버전 원문 스냅샷 복원 아님.
- Production C main a210092: C가 PUT/DELETE /me/notices/{noticeId}/feedback 및 c_notice_feedback을 소유. B 중복 저장/API 없음. 사용자별·공지별 최신 평가 보존, 변경·취소 전 이력과 추천 품질 개선은 후속 범위. 공유 DB에 C 스키마 실제 적용 여부 별도 확인.


## 2026-12-02 반영 계약과 추천 상태 GET

이 문서의 ‘로컬/병합 전’ 표시는 당시 기록이며 현재 게시·검증 범위는
[반영 기록](technical-review/2026-12-02-publication.md)에서 구분합니다.
`SearchPlan`의 선택 필드 `site_name`과 기본값 false인 `eligibility_check`를 B에도 맞췄습니다.
`site_name`은 search/refine에서만 허용하며 1~128자·제어 문자 금지입니다.
자격 비교도 search/refine에서만 허용합니다. 출처 필터는 실제 수집된 게시판 범위에서만 적용합니다.
기존 호출의 기본 동작과 승인 요청 형식은 유지합니다.

`GET /api/tools/haksapick/me/notices/status`는 기존 Bearer 인증이 필요합니다.
소유자는 서버 인증 정보로 정하며 요청의 owner/user ID로 선택할 수 없습니다.
읽기 전용이며 작업 등록·모델 호출·설정 저장을 하지 않고 `Cache-Control: no-store`를 반환합니다.
응답 필드는 `state`, `reason`, `processedCount`, `failedCount`, `preferenceVersion`, `updatedAt`입니다.
B 독립 Backend는 DTO를 직접, Production dev는 기존 `{data: ...}` 어댑터로 감쌉니다.
이 차이를 Frontend의 응답 어댑터에서 처리합니다.

상태는 idle/queued/processing/retrying/completed/blocked/failed입니다.
처리 수는 현재 설정 버전·정책의 누적 기록이며 이번 요청의 완료율이 아닙니다.
completed도 정상 추천이나 알림이 존재한다는 의미는 아닙니다.
자세한 사유·폴링·중단 계약은 [추천 상태 문서](RECOMMENDATION_PROGRESS.md)를 따릅니다.


## 사용자별 AI 한도 내부 헤더

인증된 Backend owner를 내부 전용 `X-HaksaPick-Budget-Owner` 헤더로 전달합니다.
브라우저 값은 사용하지 않으며 모델 입력·장부·로그에 원래 ID를 넣지 않습니다.
Core가 가명 집계와 전체 집계를 한 트랜잭션에서 예약·정산합니다.
기존 본문 DTO와 승인·소유권 계약은 유지합니다.
개인 초과는 `user_daily_call_limit` / `user_daily_cost_limit` HTTP 429로 구분합니다.
기존 전체 장부는 보존하며 새 가명 개인 집계와 seed 메타데이터를 추가합니다.
[설정·귀속·마이그레이션·한계](operations/PER_USER_AI_BUDGET.md)를 참고하세요.
