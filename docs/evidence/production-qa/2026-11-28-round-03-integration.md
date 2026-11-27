# Round 03 — 실제 공유 DB·Claude 통합 QA (2026-11-28 KST)

## 범위

- 최종 수동 검증 대상: [Production 8b4d77e](https://github.com/HaksaPick/HaksaPick-Production/commit/8b4d77ecfecd12cf8457e52513b0634a561fcca5).
- Windows 로컬 빌드 UI, Spring Boot 3.3.10, Java 21 런타임, Python/FastAPI Core, 실제 Supabase PostgreSQL 제한 계정, Claude Haiku 4.5.
- 실제 A 수집 본문 사용, 첨부 분석 제외. 게스트 쿠키 기반 사용자 가정; 실제 플랫폼 로그인은 범위 밖. 테스트 소유자 1명, 실행당 추천 분석 시도 5건, 공유 일일 제한 및 예산 유지.
- 자료: 사용자가 공유한 화면·Backend/Core 로그와 테스트 사용자에 한정한 DB 읽기 조회. 토큰, 계정 ID, 절대 경로, 접속 비밀, trace ID는 문서에 기록하지 않음. 기능 PASS와 분석 품질은 분리.

## 수정 이력

| Production PR | 원인 및 해결 | 검증 |
|---|---|---|
| [#1](https://github.com/HaksaPick/HaksaPick-Production/pull/1) | 실제 A/B/C 통합 및 B 코드 범위 | 공유 DB 롤백/인증 경로 검증 |
| [#2](https://github.com/HaksaPick/HaksaPick-Production/pull/2) | 근거 있는 마감 날짜의 연도/날짜 해석 불일치. deadline unknown으로 하향, 허위 근거 거부 유지 | CI 및 유료 shared smoke 통과; 동일 오류 경로 실제 재현 여부 미확인 |
| [#3](https://github.com/HaksaPick/HaksaPick-Production/pull/3) | 테스트 소유자 전용 실제 추천 Worker 모드, 복구 작업 제외 및 5건 제한 | 실제 브라우저 통합에 사용 |
| [#4](https://github.com/HaksaPick/HaksaPick-Production/pull/4) | 충남대 학적 맥락·지역 재학 자격, 후보/표시/발송 중복 처리, 마감 시각 불확실성 하향, localhost 안내 통일 | CI 통과; 실제 공지 6건→2그룹 SQL 검증 |
| [#5](https://github.com/HaksaPick/HaksaPick-Production/pull/5) | #4의 n.*가 B 제한 계정 미허용 컬럼을 조회. 명시 컬럼 SELECT 및 제한 역할 PostgreSQL 회귀 추가 | CI 통과; 실제 정상 추천 및 알림 검증 |
| [#6](https://github.com/HaksaPick/HaksaPick-Production/pull/6) | 공통 분석의 근거 ID 카탈로그 및 단일 근거 배열 정규화, 분석 캐시 v4 | FIXED-PENDING: [Integration checks 통과](https://github.com/HaksaPick/HaksaPick-Production/actions/runs/46041880575), 실제 Claude 재검증 전 |

#4에서 관리자 읽기 전용 SQL 검증이 실제 애플리케이션 역할의 컬럼 권한 차이를 놓쳤다. #5에서 권한 확대 없이 조회 범위를 수정하고 실제 제한 역할 회귀를 CI에 추가했다.

## 검증 결과

| ID | 검증 | 관찰 | 상태 |
|---|---|---|---|
| I01 | 관심 조건·학적 | 장학금/봉사활동/재능기부 조건 승인 및 저장, 재접속 후 유지 | PASS |
| I02 | 사용자 분리 | localhost와 127.0.0.1의 별도 게스트 쿠키/조건 | PASS (게스트 한정) |
| I03 | 실제 후보 조회·요청 | A 수집 DB 사용, 새 요청 후 Worker 실행 | PASS |
| I04 | 실제 추천·DB | 재능기부 notice 3810 recommend, 울버햄튼 notice 3782 review | PASS (사례 기준) |
| I05 | 중복 | 이전 review 6건(재능기부 4, 해외 파견 2), SQL상 2그룹, 수정 후 재능기부 대표 1건 | PASS (사례 기준) |
| I06 | C 추천 카드 | 추천 1건, 관심 이유, 마감 2026-12-08, 원문 링크 | PASS |
| I07 | 알림 | 상단 미확인 1, 동일 공지 목록, B outbox sent 1회, 실제 C DB 알림 1건 | PASS |
| I08 | 읽음 | 읽음 표시 및 상단 배지 제거 | PASS; 읽음 상태 F5 유지 별도 미확인 |
| I09 | 피드백 | 사용자 보고: F5 후 상태 유지, 도움돼요로 변경 가능 | PASS; 동일 버튼 재클릭 취소 별도 미확인 |
| I10 | SSE | 이전 afterCompletion IllegalStateException 관찰; 이후 배지 갱신 확인 | PARTIAL, 재연결 오류 미해결 |
| I11 | A 신규 수집 자동 실행 | 기존 공지에 대한 수동 요청만 검증 | NOT-RUN |
| I12 | 공통 분석 안정성 | 최신 5건 중 3건 성공, 2건 검증 실패 | FAIL; #6 FIXED-PENDING |

## 로그 증거

Backend (KST, 사용자 제공):
```text
02:08:43 Started CampusNoticeApplication
02:10:15 recommendation_worker_batch status=complete succeeded=1 failed=0
02:10:34 recommendation_worker_batch status=complete succeeded=1 failed=0
```

Core: 제공된 전/후 tail 80 로그는 동일한 실행을 겹쳐 담고 있어 합산하지 않음. 마지막 Uvicorn 기동 뒤 5개 요청만 집계.

| 측정 | 결과 |
|---|---:|
| 공통 분석 호출 | 5 |
| 개인화 호출 | 3 |
| Claude API 성공 | 8/8 |
| 분석 성공 | 3/5 |
| 분석 실패 | 2/5 |
| 당일 누적 호출 (이전 실행 포함) | 54/200 |
| 당일 누적 장부 정산 추정 | 0.637689 USD / 5 USD |

실패 로그 (trace ID 등 제외):
```text
notice_provider_parse error schema_validation_failed
schema_errors: [{"field":"kind_evidence","type":"tuple_type"}]
notice_analysis_validation error interpreter_failed

notice_provider_parse ok
notice_analysis_validation error evidence_not_in_source
```

첫 오류의 실제 반환 값은 로그에 없으므로 정확한 형태는 미확인. 두 번째는 원문 근거 불일치만 확인; 공백 차이인지 환각인지는 단정할 수 없음. HTTP 200은 분석 성공을 의미하지 않는다. 3/5는 소규모 통합 표본이며 전체 모델 정확도/재현율이 아니다.

## 보완 설계

- **근거 ID:** 공통 분석도 코드 생성 원문 구간에 번호를 부여하고 LangChain/SDK 공통 provider 스키마에서 정수 ID 배열을 선택. 긴 구간은 겹쳐 나누고 지나치게 많은 줄은 전체 본문 윈도우로 전환하여 후반부 정보도 보존. 원문 evidence로 복원 후 기존 NoticeInterpretation 및 정확 일치 검증 유지. 명시 단일 ID/레거시 단일 근거 객체만 배열화; 미등록/중복 ID, bool/문자열 ID, null/임의 값은 추정하지 않음. 레거시 인용은 정확 일치할 때만 허용. 의미적으로 잘못된 ID를 선택할 가능성은 남음.
- **마감:** 원문과 비교하는 raw_text 검증 유지. 불확실한 날짜·시간은 unknown; 정상 추천/알림으로 강제 승격하지 않음.
- **기관 맥락:** 충남대 전용 학적 입력이라는 서비스 가정 제공. 실제 학적 인증 아님. 소득/성적/추가 첨부 자격은 확인 필요 유지.
- **중복:** 정확 일치 및 검증한 두 재게시 양식 중심. A 원문/URL/ID/해시는 그대로 보존. 일반적인 의미적 중복·첨부 차이 검출까지 해결한 것은 아님. A의 공통 공지 중복 저장 최소화는 향후 발전 사항이며 B의 2차 방어 유지.
- **버전:** 추천 정책 v2 유지로 이미 유효한 추천·알림을 일괄 무효화하지 않음. 공통 분석 캐시 v4 갱신; 기존 분석 실패 결과는 1시간 재시도 보류 적용. 이번 수정에는 추가 유료 실행 또는 공유 DB 직접 변경 없음.
- **개발 저장소 역반영:** B 전용 owner_link, 독립 실행 설정을 유지하고 공통 분석/기관 맥락/중복/권한 로직과 회귀 테스트를 역반영. Production 전용 로컬 통합 실행기·C 코드·공용 소유자 연결 방식은 복사하지 않음.

## 화면 증거 인덱스

사용자 제공 캡처 9장으로 별도 ZIP을 생성했다. 알림 화면 2장의 내부 공지 버전 해시만 가렸다. 경로: docs/evidence/production-qa/screenshots/2026-11-28-round-03/. PNG 9장이 해당 디렉터리에 등록되었다. [전체 화면 증거](screenshots/2026-11-28-round-03/README.md).

| 파일 | 내용 |
|---|---|
| [01-before-review-duplicates.png](screenshots/2026-11-28-round-03/01-before-review-duplicates.png) | 수정 전 확인 필요 6건, 재능기부 중복 |
| [02-before-empty-notifications.png](screenshots/2026-11-28-round-03/02-before-empty-notifications.png) | 수정 전 알림 0건 |
| [03-before-feedback.png](screenshots/2026-11-28-round-03/03-before-feedback.png) | 수정 전 피드백 선택 |
| [04-before-empty-recommend.png](screenshots/2026-11-28-round-03/04-before-empty-recommend.png) | 수정 전 추천 0건 |
| [05-after-pr4-empty.png](screenshots/2026-11-28-round-03/05-after-pr4-empty.png) | PR4 적용 후 새 요청 0건 |
| [06-after-pr5-request.png](screenshots/2026-11-28-round-03/06-after-pr5-request.png) | PR5 적용 후 요청 접수 |
| [07-after-pr5-recommend.png](screenshots/2026-11-28-round-03/07-after-pr5-recommend.png) | 정상 추천 1건 및 상단 알림 1 |
| [08-after-pr5-notification.png](screenshots/2026-11-28-round-03/08-after-pr5-notification.png) | 알림 목록 미확인 |
| [09-after-pr5-read.png](screenshots/2026-11-28-round-03/09-after-pr5-read.png) | 읽음 표시, 배지 제거 |

## 후속 사항

- B: #6 실제 Claude 재검증, 피드백 취소 및 읽음 상태 새로고침 확인.
- A: 신규 수집 이벤트 연동 검증, 수집 단계 공통 공지 중복 저장 개선.
- C: 알림 화면 내부 notice_version 해시 노출 제거, SSE 연결 예외 및 재연결 처리 보완.
- 공통: 실제 플랫폼 로그인/JWT, 배포 환경 확인.

기존 A 수집 데이터→B 실제 판단→C 표시/알림 경로의 기본 통합 검증은 완료. 위 미검증 항목과 분석 오류는 남은 상태로 기록한다.
