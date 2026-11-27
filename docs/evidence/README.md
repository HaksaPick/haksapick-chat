# 실행 증거 보존 정책

| 구분 | 보관 방식 |
|---|---|
| 단위/통합/회귀 테스트 소스 | Git |
| 로컬 실행 요약 | 이 디렉터리의 날짜별 Markdown; 코드 SHA·명령·결과·검증 범위 |
| 실제 Claude 평가 원본 | 로컬 `core/evaluation/results/` (Git 제외), 안전한 별도 백업 |
| CI 결과 | Actions 실행 링크 및 테스트 단계 outcome/집계 JSON artifact (설정 후 실제 run 검증 필요) |
| UI 캡처/시연 | 개인정보·URL·토큰·로컬 경로 노출 제거 후 수동 등록 |
| 그림 | ../figures/ — 측정 그래프와 코드 기반 도식 |

원본 로그/DB/키/사용자 대화 자동 업로드 금지. CI artifact는 접근 권한과 보존 기간에
의존하며 영구 보존을 대신하지 않는다. 실패 또는 미실행을 통과로 기록하지 않는다.
과거 UI 스크린샷 및 로컬 원본은 아직 수집·검토되지 않았다.

## CI 설정

Quality Gate의 정책/코어/백엔드/프론트엔드 및 B-only Core job은 실행 종료 시
step outcome, 커밋·run ID, 가능한 JUnit 숫자 집계만 JSON artifact로 저장하도록 설정했다.
Frontend는 현재 개별 테스트 수 대신 기존 테스트/빌드와 연결 테스트 단계 상태를 기록한다.
실패 원문, stdout, XML 원본, 유료 모델 응답은 업로드하지 않는다. 보존 30일(저장소 정책 영향).
실제 artifact 생성 및 다운로드 검증은 첫 CI 실행 후 확인한다. 보관 실패가 테스트 통과로
바뀌지 않도록 기존 테스트는 blocking 상태 그대로 유지하며 보관 단계 실패는 별도 확인한다.

## 날짜별 기록

- [2026-11-26 기존 평가 및 검증](2026-11-26.md)
- [2026-11-27 추천 큐·캐시·발송 DB SQL 검증](2026-11-27-recommendation-queue.md)

- [2026-11-27 대화 탐색 개발 및 SQL 검증](2026-11-27-chat-search.md)

- [통합 전 Production QA (실제 통합 QA 회차별 기록)](production-qa/README.md)
