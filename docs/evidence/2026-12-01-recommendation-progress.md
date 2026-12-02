# 추천 상태·로더 검증 — 2026-12-01 KST

기준: Production `main` 60faa39144b0d519e976ac2f9d1a208e69b28b17 +
로컬 `codex/recommendation-progress` 변경. GitHub 병합·배포 증빙이 아닙니다.

## 실행 결과

| 검증 | 실제 결과 |
|---|---|
| `python -m unittest test_run_host -v` | 9 passed. Windows의 실제 합성 자식 프로세스와 포트로 정상/비정상 실행기 종료 정리를 확인 |
| `npm run lint` | PASS. 생성물 `dist-local/`만 검사 제외에 추가; 소스 검사 범위 유지 |
| `npm test` | 116 passed, 0 failed |
| `npm run build -- --mode local-integration --outDir dist-local` | 타입 검사·빌드 PASS. third-party-notices.txt 포함 확인 |
| Gradle 선택 테스트 5개 클래스 | 17 tests, 0 failures, 0 errors, 0 skipped |
| Gradle `bootJar` | BUILD SUCCESSFUL |
| `python run_host.py --smoke-only` — 실제 저장된 로컬 설정 | 제한 계정 `haksapick_b`로 2 tests passed, 0 failures/errors/skipped. 기존 B·C 저장/롤백 및 신규 상태 SQL 검증 |

Backend 선택 클래스:
`RecommendationProgressServiceTest`, `RecommendationProgressHttpTest`,
`RecommendationWorkerLimitTest`, `ScopedRecommendationWorkStoreTest`,
`RecommendationIntegrationServiceTest`.

## 실제 확인한 동작

- 상태 API 인증 거부, 토큰 소유자 고정, 쿼리 owner 힌트 무시, no-store.
- 현재 승인 설정 버전·정책·소유자에 한정한 읽기 전용 조회. 상태 GET은 enqueue/모델 호출을 하지 않음.
- 처리 대상 불일치, Worker 비활성, 실행당/일일 한도, 처리 중·재시도·완료의 구분.
- 폴링 중 새 추천 POST 없음. 결과 변경 시 읽기 갱신, 완료·실패 시 정지,
  사용자 전환 시 요청 취소와 늦은 응답 무시.
- 실제 브라우저에서 모의 API로 첫 로딩, 기존 카드와 로딩 병행, 중단, 완료 및 390px 폭을 확인.
  모의 화면에는 실제 추천이 아니라는 표시를 넣었으며 확인 후 탭과 QA 서버를 종료.
- 공유 PostgreSQL에서는 현재 시연 사용자 한 명의 상태 SELECT가 실행됨을 확인.
  조회 당시 분석 기록 0건·처리 전 상태였음. 초기 관리자 연결 읽기에 더해, 이후 사용자가 저장한
  로컬 설정으로 실제 제한 앱 역할의 상태 SQL 및 합성 사용자 분리를 검증함.
- `SharedRecommendationProgressDatabaseTest`는 실제 제한 역할에서 작업 상태·현재 버전 집계·
  없는 소유자 조회·관심 조건 없음 상태를 검사. `AfterTransaction`에서 합성 사용자/대기열 행 0건을 확인.

## 수정 중 발견한 문제

첫 lint 실행은 기존 `dist-local` 생성물을 소스로 검사해 실패했습니다.
생성물만 제외한 후 정상 통과했습니다. 첫 Backend 테스트 컴파일은 다른 패키지의
비공개 테스트 보조 클래스 참조로 실패해, 새 테스트 내부의 합성 인증·H2 설정으로 수정했습니다.

## 여러 사용자 서비스 실행 추가 검증

`--paid-service`를 추가하여 수동 사용자 ID 없이 인증된 여러 사용자의 큐를 처리하도록 했습니다.
기존 `--paid-integration` 한 명 제한 모드는 유지합니다. 서비스 모드는 실행당 5건 제한을 적용하지
않으며 공통 일일 평가·Core 호출/비용 장부는 유지합니다. 과거 사용자의 주기적 재등록은 꺼 둡니다.
Inherited `B_RECOMMENDATION_TEST_OWNER`가 이전 사용자를 고정하지 않도록 기존 환경 격리도 검증했습니다.

- 실행기 테스트: 11 passed.
- `RecommendationWorkerLimitTest`, `ScopedRecommendationWorkStoreTest`,
  `RecommendationProgressServiceTest`, `RecommendationProgressHttpTest`,
  `GuestIdentityHttpTest`, `GuestIdentityTest` 선택 실행 및 bootJar: BUILD SUCCESSFUL.
- 실제 제한 역할 `python run_host.py --smoke-only`: 기존 통합 롤백 1개 및 상태/두 사용자 큐 롤백 2개 통과.
  새 합성 사용자 두 명에게 서로 다른 학년을 저장하고, 서버 owner 지정 없이 두 작업을 차례로
  claim/finish하여 두 작업이 완료되는 것을 확인했습니다. 외부 모델 호출이나 실제 알림 발송은 없습니다.
  `AfterTransaction`에서 두 합성 사용자의 설정/큐가 모두 0행임을 확인했습니다.

## 동시 요청 및 실제 서비스 실행

- `ConcurrentRecommendationHttpTest`: 실제 Tomcat HTTP로 합성 사용자 8명의 POST 접수를 동시에
  시작해 모두 202를 받고, 각자의 GET 결과만 받는 것을 확인했습니다. 추천 Source는 모의 구현이므로
  8개 실제 Claude 추론의 성능이나 동시 DB 부하 검증을 뜻하지 않습니다.
- `ChatAdmissionGuardTest`와 함께 선택 테스트 실행: BUILD SUCCESSFUL.
  채팅은 기존 동시 처리 상한·사용자별 중복 실행 제한을 유지합니다. 추천 작업은 DB gate를 통해
  여러 사용자의 요청을 접수한 뒤 한 건씩 처리합니다.
- 사용자 실제 실행 승인 후 `--paid-service` READY를 확인했습니다. 별도 브라우저의 신규 사용자가
  학적 입력 → 실제 Claude 변경안 → 2개 관심 조건 승인 → 추천 대기/로더로 이어졌고,
  서버 사용자 ID를 바꾸지 않고 분석 기록이 생성되는 것을 확인했습니다.
- 기존 시크릿 사용자의 실제 분석 결과에는 확인 필요·자격 미충족·관련 없음·분석 오류가 있었으며,
  새 검증 브라우저는 분석 기록 1건 후 표시할 공지 없이 공통 일일 30건 한도에 도달했습니다.
  이 실행으로 해당 신규 사용자의 정상 추천·알림 생성까지 검증했다고 주장하지 않습니다.
- 실행기 종료 후 18000/18080/5175 모두 해제됨을 실제 확인했습니다.
- `--daily-notice-limit` 1~100을 명시할 수 있게 추가했고 실행기 테스트는 12 passed입니다.
  이는 기존 DB 일일 사용량을 지우거나 Core의 하루 USD/호출 한도를 바꾸지 않습니다.
- 100건으로 확대하는 실제 재실행은 자동 승인 검토가 구체적 확대 승인을 요구해 거부했습니다.
  확대는 수행하지 않고 기존 30건 서비스 모드 재기동을 진행했습니다.

## 사용자 승인 후 100건 재실행

이후 사용자가 “어 늘리고 이제 시연영상 다시찍자”라고 확대를 명시적으로 승인했습니다.
`python run_host.py --paid-service --daily-notice-limit 100`으로 실제 재실행했으며,
`http://localhost:5175/tools/haksapick/`의 READY와 모든 서버 식별 사용자 처리 모드를 확인했습니다.
Core 일일 USD 5·200회 한도와 누적 사용 장부는 유지했습니다.

실제 검증 브라우저에서 다시 조회했을 때 승인된 2개 관심 조건과
“현재 관심 조건으로 공지 3건을 확인했어요. 분석을 기다리고 있어요.”가 표시되었습니다.
30건 한도로 중단되었던 분석은 재개되었지만, 이 확인 시점에 해당 신규 사용자의
표시 가능한 추천 카드와 알림은 아직 없었습니다. 실제 모델의 형식/근거 검증 실패도 계속
관찰되었으므로, 한도 확대로 추천 품질 문제까지 해결되었다고 해석하지 않습니다.

## 남은 검증

### 시연 중 첫 검색 오류 수정

사용자가 `AI 인턴 공지를 찾아줘.` 직후 일반 오류 문구를 보고했습니다.
21:51:46~21:51:59 KST 기록에서 Core의 `search_plan` 검증 실패,
1회 한정 재시도 실패, Core 502 → Backend 503을 확인했습니다.
이것은 공지 일일 평가 한도 소진과 별개의 채팅 검색 오류입니다.
기존 안전 로그에는 필드·오류 유형만 있어 모델 원문의 구체적인 잘못된 값은 확인하지 않았습니다.

명확한 AI/인공지능 인턴 공지 검색을 기존 읽기 전용 검색 분기에 연결했습니다.
`그중 학부생이 지원할 수 있는 공지는?`도 기존 지원 자격 확인 분기의 질문형 표현으로 처리합니다.
검색 결과·자격을 만들어 반환하지 않으며 Backend가 실제 원문을 조회합니다.
검색 뒤 추천 조건까지 저장하려는 혼합 요청은 기존 대화 해석 경로를 유지합니다.

- 수정 전 회귀 테스트에서 AI 인턴 검색 6개, 지원 자격 질문형 4개 실패를 확인했습니다.
- 수정 후 `poetry run pytest -q`: Core 전체 230 passed.
- 최근 결과가 없는 지원 자격 질문은 재질문하며 임의 공지 ID를 만들지 않는 것을 검증했습니다.
- 일반 LLM 검색 계획이 항상 정상 형식이라는 검증은 아닙니다.
- 수정본으로 100건 서비스 모드를 재기동하고 실제 브라우저에서 같은 첫 검색을 전송했습니다.
  수집 DB의 공지 카드 2건(인텔 R&D 인턴십 관련)과 실제 원문 링크가 표시되었습니다.
  이어 질문형 지원 자격 요청을 보내 후보 1건과 원문 학부 3~4학년 지원 대상·신청 기간,
  `지원 가능 여부: 확인 필요` 표시까지 확인했습니다. 이 두 요청에서 관심 조건은 변경하지 않았습니다.
  해당 공지의 학생 모집은 11월 19일로 안내되어 있으므로 현재 모집 중이라는 증빙은 아닙니다.
  첫 재기동은 제한 환경의 Gradle 캐시 접근 거부로 실패했으며 승인된 환경에서 재실행 후 READY를 확인했습니다.

입력된 로컬 DB 설정을 통한 제한 역할 연결 및 상태 SQL은 검증했습니다.
다중 사용자 서비스 기동 및 실제 Claude 제안·승인·분석·상태 표시는 확인했습니다.
최신 신규 사용자에게 정상 추천 카드와 알림이 도착하는 과정은 아직 검증하지 못했습니다.
30건 한도 중단 이후 명시적 승인으로 100건 서비스 모드를 기동했고 실제 분석 재개까지 확인했습니다.
실제 모델 출력의 검증 실패도 관찰되어 분석 품질은 별도 평가·보완 대상입니다.
이후 형식 강제·필수 항목·지원 자격 조회 및 누적 대화의 검색 누락을 공통 보완했습니다.
Core 253개·Backend 선택 12개 통과, 합성 실제 모델 비교 7/9 → 9/9와 추가 문맥 1건,
실제 화면의 다른 표현 검색·지원 자격 근거까지 확인했습니다.
중간 실험·실패와 남은 한계는 [AI 출력 형식 오류 개선](../AI_OUTPUT_RELIABILITY.md)에 별도로 기록했습니다.
전체 Backend 테스트, 외부 배포 및 플랫폼 인증 검증은 이번 변경에서 실행하지 않았습니다.
