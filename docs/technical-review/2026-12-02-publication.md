# 2026-12-02 검색·추천 변경의 저장소 반영

이 문서는 시연 준비 중 분산된 코드와 문서를 두 저장소에 반영한 범위를 설명합니다.
PR에 올라온 구현, main 병합, 운영 배포와 실제 기능 검증은 각각 구분합니다.

## 무엇을 반영했습니까?

| 변경 | 이유 | 구현과 확인 위치 |
|---|---|---|
| 현재 검색과 향후 설정 요청 구분 | 이전 대화를 답으로 재사용하거나 불필요한 필터를 붙이던 문제 | `core/app/dialogue/search_task.py`, `core/app/llm/adapter.py` |
| 엄격한 모델 응답 형식과 제한된 보완 | 형식 누락을 줄이면서 기존 권한·근거 검사를 유지 | `core/app/llm/structured.py`, `core/tests/test_strict_provider_transport.py` |
| 포함 관심 조건의 일치 검사 | AI 인턴 관심 조건에 봉사 공지가 추천되던 문제 | `RecommendationHandoff.java`, `RecommendationWorkStore.java`, `test_recommendation_policy.py` |
| 후보 조회 순서와 중복 계산 개선 | 관련 후보가 날짜순 첫 30건 밖에 있던 문제 | `RecommendationWorkStore.java`, 실제 SQL 측정 기록 |
| 추천 상태 조회와 중간 결과 갱신 | 기다리는 이유와 처리 중인 상태를 볼 수 없던 문제 | `RecommendationProgressService.java`, `frontend/src/recommendationProgress.ts` |
| 여러 사용자 실행·자식 프로세스 정리 | 한 사용자 고정 실행과 남은 포트 문제 | Production `run_host.py`, `windows_process_job.py`, 실행기 테스트 |

상세한 원인·실험·수정·한계는 [기술 회고](2026-12-02-demo-engineering-review.md),
아직 적용하지 않은 최적화는 [후속 개선안](2026-12-02-recommendation-optimization-plan.md)에 기록했습니다.
영상은 [8개 캡처와 관찰](../evidence/demo-20261202/README.md)로 연결합니다.
원본 영상·환경 파일·원본 로그·DB·모델 응답은 커밋 대상에서 제외했습니다.

## 두 저장소의 차이

B 저장소는 Core, B 전용 Backend, 독립 채팅 UI, 평가 도구와 개발 기록을 관리합니다.
Production은 B·C를 같은 Spring Boot와 화면에 연결한 실행 환경입니다.
두 저장소의 Git 이력 전체를 병합하지 않았습니다.

- Core 및 B 공통 처리 로직을 B에 반영했습니다. 기존 B의 보안·오류·비용 테스트는 유지하고,
  엄격한 제공사 요청 형식을 검증하도록 테스트 대역을 수정했습니다.
- B의 독립 학적 폼·합성 모드 안내와 기존 승인·원문·스크롤 테스트를 보존했습니다.
  초기 재반영에서 생긴 엄격한 도구 형식/문구 불일치와 빈 프로필 저장 차이를 수정했습니다.
- B의 상태 컨트롤러는 기존 `Jwt` subject를 사용하고 직접 DTO를 반환합니다.
  Production은 기존 `CurrentUser`와 공통 응답 어댑터를 사용합니다.
- C 알림 이벤트, 실제 맞춤 공지 페이지와 호스트 실행기는 Production 소유로 유지합니다.
  B에는 재사용 가능한 상태 표시·폴링 모듈과 테스트를 보존했습니다.
- Production에는 실행 계약·라이선스·검토한 숫자 집계만 명시적으로 허용했습니다.
  B의 연구·발표·품질 검사 체계를 통째로 반입하지 않았습니다.

## 재현 명령과 검증 결과

최종 코드의 로컬 검사 결과입니다. CI 결과는 각 PR에서 별도로 확인합니다.

| 검사 | 실제 결과 |
|---|---|
| B Core `pytest` | 727 passed, 1 skipped |
| B Frontend lint / 타입·빌드 / 단위 검사 | PASS, 63 passed |
| B Backend `gradlew test` | 94 passed, 9 skipped, 실패·오류 0 |
| 실제 Spring→FastAPI 계약 | 3 passed, 0 skipped |
| 실제 연결 브라우저 | PASS: 변경안·승인·취소·새로고침·사용자 격리·스크롤 |
| 독립 브라우저 검사 | PASS: 실패 복구·입력·장식 렌더러 수명·합성 변경안 표시 |
| 정책 검사 / 음성 테스트 / 증거 유틸리티 | PASS / 7 passed / 3 passed |
| SVG 재현 | 1 passed, 12개 그림 일치 |
| 문서 사이트 빌드 | PASS: 고정된 Archify 커밋으로 2개 구조도 생성 |
| 로컬 문서 검토 | 링크·JSON·8개 캡처 해시·57개 측정 당시 소스 해시 확인 |

Core의 skip 1개는 SDK 경로에 적용되지 않는 LangChain 전용 시험입니다.
유료 모델 호출은 이번 게시 검사에서 실행하지 않았습니다.
Backend의 외부 PostgreSQL 및 선택 계약 시험 skip은 미실행으로 구분합니다.
개발 환경은 Python 3.13, Node 24, Java 컴파일 toolchain 17입니다.
저장소 기준 Node 22·Python 3.11·Java 17의 실행은 CI에서 별도로 확인합니다.
합성·Mock 검사와 PostgreSQL 검사는 구분합니다. 공유 DB나 유료 모델을 자동 호출하지 않습니다.

```powershell
cd core
poetry install
poetry run pytest tests -q
cd ../backend
.\gradlew.bat --no-daemon test
cd ../frontend
npm ci
npm run lint
npm test
npm run build
```

## 남아 있는 한계

영상 종료는 **추천 0건·확인 필요 2건**의 중간 상태입니다.
이 수정 이후 신규 유효 추천부터 C 알림 도착까지 전체 흐름을 완주한 증거는 없습니다.
전체 추천 소요 시간, 다수 사용자의 유료 처리량, 실사용 정확도 개선을 보장하지 않습니다.

기존 소스·실행 명세의 미커밋 표시는 **당시 관찰 시점**의 기록입니다.
공개 PR 상태를 반영하려고 과거 측정의 해시·실패 이력을 덮어쓰지 않습니다.
