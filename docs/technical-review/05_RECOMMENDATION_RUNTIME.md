# 05. 추천 판단의 서비스 실행 및 저장

- 날짜: 2026-11-27 KST (11월 26일 저녁부터 이어진 개발)
- 범위: B 저장소 feat/team-integration, 공유 Supabase의 B 전용 테이블.
- 상태: 코드 반영 및 DB SQL 검증 완료, 신규 Python/Java 실행 및 실제 서비스 E2E 미검증.
- 계약: [운영 가이드](../RECOMMENDATION_RUNTIME.md), [C 연동](../C_RECOMMENDATION_INTEGRATION.md).
- 증거: [실제 검증](../evidence/2026-11-27-recommendation-queue.md).

## 무엇을 했는가 / 왜 했는가

이전에는 Python Core가 추천 판단을 반환하고 평가 과정의 결과만 별도 JSON에 남겼다.
사용자별 서비스용 최신 결과, 과거 기록, 호출 계기와 전달 작업이 연결되지 않았다.
이를 매 로그인·수집·설정 변경 때마다 전체 공지를 분석하는 식으로 연결하면
동일 공통 분석 반복, 사용자별 중복 호출, 동시 호출 증가와 전달 누락이 발생할 수 있다.

이번에는 최신 결과와 append-only 이력을 분리하고, 공개 공지 공통 분석을 사용자 간
재사용하며, 실제 판단이 필요한 항목만 작업 큐에서 처리한다.
추천 결과를 DB에 먼저 저장하고 나서 C Backend에 알림 후보를 전달한다.

## 대안과 선택

| 대안 | 선택 및 이유 |
|---|---|
| 로그인 요청 안에서 AI 분석 | 대기 지연과 반복 호출 때문에 비동기 큐로 분리 |
| 사용자마다 공통 분석 | 원문 스냅샷·분석 revision이 같을 때 공개 공통 분석 재사용 |
| Python 메모리 캐시만 | 재시작 후에도 재사용하도록 Spring 관리 PostgreSQL 저장소 추가 |
| Redis/Celery 등 별도 서비스 | 초기 규모에서는 기존 PostgreSQL 큐와 lease로 구현; 별도 인프라 도입은 보류 |
| 검색 저점수 영구 제거 | 추천 누락 검증이 부족해 사용하지 않음; 선택적 6시간 보류 기본 OFF |
| 저장 후 즉시 전달만 | DB 트랜잭션 내 outbox 기록, 별도 발송 worker와 재시도 |
| B → 브라우저 직접 전송 | 통합 Spring 내부 C NotificationService와 기존 SSE 재사용; 브라우저 직접 DB 접근 없음 |
| B/C를 별도 HTTP 서비스로 고정 | 같은 Spring의 Java 서비스/포트 계약을 기본으로 하고 독립 HTTP는 선택적 검증으로 분리 |

## 어떻게 구현했는가

1. C 서비스 진입/수동 갱신, A 신규/수정 ID 이벤트, B 승인, 주기 보충을 사용자 작업으로 통합한다.
   `RecommendationTriggerController`, `PreferenceService.approve`, `RecommendationWorker.recovery`.
   A와 C의 실제 발신 연결은 담당자 작업이다.
2. `RecommendationWorkStore`: owner mapping과 A의 활성 sites/notices JOIN으로
   사용자 게시판 선택 없이 전체 활성 공개 수집 공지를 가져온다. 현재 설정·공지 버전·digest·정책 revision에 해당하는
   기존 정상 결과는 새 모델 호출 대상에서 제외한다.
3. PostgreSQL job/generation/lease 및 일일 예산 예약으로 작업 중복 및 처리량을 제한한다.
   현재 초기값: 전역 worker 1개, 최대 후보 30건, 평가 1건/turn, 30회 평가 시도/일,
   최근 게시·갱신 90일. 운영 부하 측정에 의해 확정된 값은 아니다.
4. `core/app/notice/rank_api.py`에서 기존 BM25 Bigram+관련어 확장으로 우선순위를 계산한다.
   모델 호출 없이 최대 30건 정렬. 검색 미일치는 기본적으로 버리지 않는다.
5. `RecommendationAnalysisCache`, `NoticeAnalysisRecord`, Core의 `batch_api.py`,
   `pipeline.py`: 동일 공개 공지의 공통 의미 분석 JSON을 공급·검증·저장한다.
   Core에서 source/digest/revision/evidence를 재검증하며 사용자별 판단은 공유하지 않는다.
6. `RecommendationExecutionService`, `RecommendationHandoff`, `RecommendationResultStore`:
   Core 결과 및 설정/원본/lease를 검증한 뒤 최신 결과·이력·공통 분석·outbox를 동일
   트랜잭션에 저장한다. 이력에는 run_id와 당시 조건/공지/정책 버전, 분류, 이유가 남는다.
7. `RecommendationDeliveryWorker`, `RecommendationNotificationPort`: 커밋 이후
   발송 대기를 조회하고 최신 상태를 재확인해 C NotificationService를 내부 호출한다.
   C의 중복 키와 재전송을 활용한다. C 포트 Bean이 없으면 pending 유지.
   독립 HTTP 검증은 별도 프로필에서만 RecommendationNotificationClient 사용.
8. `RecommendationIntegrationService`: 인증 사용자별 큐 등록·결과·이력 조회를 C에 제공.
   `RecommendationTriggerController`는 기존 인증 HTTP 진입점으로 이 서비스를 재사용한다.

## 데이터 및 도입 전후

| 항목 | 이전 | 현재 |
|---|---|---|
| 추천 결과 | Core 응답·평가 JSON | b_recommendation_result 최신 스냅샷 |
| 과거 판단 | 서비스 기록 없음 | b_recommendation_history 실행별 기록 |
| 공통 분석 | 프로세스 메모리 LRU/비활성 | b_notice_analysis 영속 캐시 계약 |
| 이벤트 | 미연결 | 큐 등록 수신부 및 승인/복구 코드 |
| 전달 | DTO 변환 | DB outbox와 C 호출 코드 |
| 비용 제한 | Core 프로세스 예산 | 기존 예산 + DB 일일 평가 예약 + 전역 worker |

DB 적용 및 SQL 검증 결과와 코드 구현을 구별한다.
동일 공지에 대한 cold 2회/warm 1회라는 구조적 절감 가능성은 기존 엔진 동작에 기반한
설명이고, 이번 영속화의 운영 절감률을 측정한 것은 아니다.
중복 enqueue, 실행 중 새 generation 보존, 일일 상한, outbox 중복 방지의 SQL 검증은
실제 공유 DB에서 롤백 방식으로 수행했다. B 11개 테이블의 RLS와 브라우저 SELECT 차단,
history 서버 역할 UPDATE/DELETE 불가도 확인했다.

## 변경 기록 및 남은 문제

- ac3a831 / a76e44cb: 추천 실행·검증·최신 스냅샷과 C DTO.
- 32e0d65: Supabase 시연용 결과 및 연동 문서.
- 00696da / 8591352: 누적 이력 및 PostgreSQL 설정, C 연동 가이드.
- e8df262 / c24d5ec: 공통 분석 캐시 계약·DB 재사용과 작업 큐.
- 98527e1 / 098162c: 트리거·worker·송신, 잠금/상한과 C 조회.
- 5bd8431 / 6121992: 선택적 보류, DB 스키마·검증·운영 가이드.

자동 실행은 기본 비활성이고 실제 사용자 매핑/DB 로그인 역할·A 읽기 권한 및 C 포트 Bean 적용이
필요하다. 통합 B→C 서비스 JWT 발급은 필요하지 않다. 신규 Java/Python 테스트와 실제 Claude→Supabase→C 통합은 아직 실행 검증 전이다.
C main과 A main은 변경하지 않았다. 기존 시연 결과는 origin=demo로 분리한다.
현재 C SSE는 알림 생성에 기반하므로 추천 제거/만료/중복 알림에서 목록 갱신이 보장되지
않으며 C와 별도 갱신 계약이 필요하다. 처리량·누락률·비용, 실제 데이터 보존/삭제 정책도
추가 검증 및 팀 합의가 필요하다.


### 통합 전제 수정

c05c0e8: 공통 Spring 내부 호출 기본화, C 포트 구현 예제, 직접 서비스 조회/큐 등록,
포트 미등록 시 outbox 보존 및 확인되지 않은 응답의 재시도 테스트 작성.
기존 HTTP 송신은 명시적 독립 검증 프로필로 제한. Java 테스트 미실행.


## 추천 실행 구조 (기준 커밋 2aa59b7)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/visual-explainers/rendered/recommendation-dark.svg">
  <img alt="추천 실행 구조" src="../figures/visual-explainers/rendered/recommendation-light.svg" width="100%">
</picture>
