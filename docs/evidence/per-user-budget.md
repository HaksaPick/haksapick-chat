# 사용자·전체 AI 한도 검증

기준: `46b985a` (`origin/main`), 브랜치 `codex/per-user-daily-budget`.
검증 대상은 이 브랜치의 로컬 변경이며 CI 결과나 운영 배포 결과가 아닙니다.
최종 커밋은 이 문서를 포함한 Git 이력에서 확인할 수 있습니다.

## 실제 실행한 검사

| 검사 | 명령 | 결과 |
|---|---|---|
| Core 전체 | `cd core; python -m pytest -q --tb=short` | 744 passed, 1 skipped |
| Backend 전체 | `cd backend; .\gradlew.bat test --console=plain` | 111개 중 102 통과, 9 skip, 실패·오류 0 |
| Frontend | `npm run lint`, `npm test`, `npm run build` | lint·typecheck·build 통과, 63개 통과 |
| 정책 | `python quality/checks/verify.py` | PASS |
| 정책 실패 사례 | `python -m unittest discover -s quality/tests -p 'test_*.py' -q` | 7개 통과 |
| 증거 도구 | `python -m unittest discover -s scripts -p 'test_evidence.py' -q` | 3개 통과 |
| diff 공백 | `git diff --check` | 통과 |

Core는 기존 로컬 Python 3.13 가상환경을 사용하고 `PYTHONPATH`를 이 worktree의
`core`로 지정했습니다. 기존 환경의 코드를 수정하지 않았습니다.
Node는 24.11.1로 프로젝트 지정 22.x와 다릅니다. CI의 Python 3.11/Node 22 검사는 실행하지 않았습니다.
Backend는 기존 Gradle 캐시 접근 권한으로 재실행했습니다. 최초 sandbox 실행에서는 캐시 lock 접근이 거부됐습니다.

## 완료 조건별 근거

- `test_user_budget.py`: A 개인 초과 후 B 허용, 전체 초과 후 B 차단, 양쪽 비용 정산,
  사용량 미확인 예약 유지, 원래 ID가 장부에 없는지 확인했습니다.
- 독립 SQLite 연결 24개 시도를 8개 스레드로 실행해 A/B 개인 3회씩만 예약되고,
  C/D 요청까지 합쳐 전체 8회 제한이 유지됨을 확인했습니다.
- SQLite trigger로 예약 및 정산 중 쓰기 실패를 강제했습니다.
  개인만 또는 전체만 바뀌는 결과가 남지 않았습니다.
- 재시작·KST 자정·전날 진행 중 요청 정산을 확인했습니다.
- `settled` 컬럼도 없던 기존 합계 장부를 열어 호출·예약을 유지하고 개인 집계를 추가했습니다.
- 실제 FastAPI TestClient 경계에서 내부 인증 누락, owner 누락, 개인 한도 429 사유,
  A 실패 후 B의 모델 경로 진입을 가짜 어댑터로 확인했습니다.
- 추천도 개인 한도 초과 시 공통 분석용 pipeline 생성 전에 429로 막히고 B는 정상 진행했습니다.
- LangChain/직접 SDK의 기존 가짜 응답 fixture로 개인 추천 정산과 한도 초과 전파,
  owner가 모델 문맥·로그에 포함되지 않음을 확인했습니다.
- `CoreHttpRoundTripTest`: 실제 Backend HTTP 클라이언트와 loopback Core fixture 사이에서
  브라우저가 조작한 owner 헤더가 무시되고 JWT subject가 전송됨을 확인했습니다.
- `RecommendationHandoffTest`: 추천 클라이언트에도 인증 owner가 전달됨을 확인했습니다.
- 기존 Frontend 한도 안내 테스트에서 개인/전체 사유별 문구를 구분했습니다.
- 추천 도중 개인 또는 전체 한도에 걸려도 이미 비용을 낸 공통 분석과 추천 결과를 돌려주고,
  막힌 공지만 `budget_blocked`로 표시하는지 두 실행 엔진에서 확인했습니다.
- `RecommendationWorkerTest`: 개인 한도 429를 받으면 작업을 닫지 않고 한국 시간 다음 날로 미룹니다.
- `RecommendationProgressServiceTest`: 미뤄진 작업은 `blocked`와 개인 한도 사유로 조회됩니다.

## 실패 이력과 한계

구현 중 Backend Mock이 기존 1인자 메서드만 흉내 내어 실패했습니다. 보안·승인 검사를
제거하지 않고 2인자 owner 계약으로 fixture를 수정했습니다.
Core에서는 예외 import 누락과 테스트 배치 오류를 수정한 뒤 전체 검사를 다시 통과했습니다.
첫 커밋(`1a575be`)은 추천 도중 한도 초과를 요청 전체의 429로 처리해 이미 비용을 낸 결과를 버렸습니다.
Worker도 이를 일반 오류로 재시도해 공유 일일 평가 횟수를 쓰고 작업을 종료할 수 있었습니다.
push 전 재현으로 확인해 후속 커밋에서 수정하고 위 회귀 테스트를 추가했습니다.

Core skip 1개는 기존 직접 SDK에 적용하지 않는 LangChain 전용 tool-binding 사례입니다.
Backend skip 9개는 실제 FastAPI 계약 3개, PostgreSQL 3개, Supabase 관련 3개입니다.
이번에는 실제 서비스, 실제 `.env`, 실제 사용 장부, 공유 PostgreSQL 또는 유료 Claude를
사용하지 않았습니다. 새 API 키·제공사 토큰 계산 API도 사용하지 않았습니다.
운영의 다중 호스트, 실제 결제액, 사용자 원문 로그 전수 조사나 배포 검증으로 해석하지 않습니다.

설정·비용 귀속·개인정보·예약액 개선 제안은
[사용자별 한도 설명](../operations/PER_USER_AI_BUDGET.md)에 있습니다.
