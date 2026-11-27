# 2026-11-28 · Round 02 후속 수정 및 통합 준비

기존 Round 01/02 QA와 증빙은 PR #44를 통해 main에 병합되었다. 변경 파일 목록에서 PNG 79장(55+24)을 확인했다. 기존 판정(24개 중 PASS 14, PARTIAL 9, 판정 대기 1)은 유지한다. 사용자 요청에 따라 추가 수동 회귀 검증을 생략하고 통합 준비를 진행한다.

## 변경 사항

Production PR #1 (feature/integrate-b-chat), 수정 전 a01666f, 수정 후 3ee5ab6.

| 항목 | 변경 | 검증 상태 |
|---|---|---|
| R01 | 명시적인 넓은 AI 인턴 요청과 제한된 기존 관심 조건의 구분, 범위 확인 질문 및 모델 지침 | FIXED-PENDING |
| R02 | 대상이 명확한 단일 pending 수정에 직접 변경안 제시, 관련 없는 작업 유지 | FIXED-PENDING |
| R03 | 단일 명확한 포함 요청의 필수 표현을 중요도 정책에 반영 | FIXED-PENDING |
| R05 | 동일 URL·동일 제목 및 원문 조건이 맞는 재게시 중복 추가 처리. 다른 URL의 본문 미수집 재게시까지 동일 공지로 단정하지 않음 | FIXED-PENDING (부분 개선) |
| R07 | 키워드 주변 임의 발췌 대신 항목 제목 기반 원문 구간과 제한적 완전한 줄 추출, 동일 발췌 중복 방지 | FIXED-PENDING |
| R09 | 공식 학과 통합 명칭을 출처 검색 별칭으로 적용. 사업단 게시판은 독립 출처 유지; URL 리다이렉트 및 sites ID 확인은 미실행 | FIXED-PENDING |
| R12 | 명시적 단일 학과 재학생 요건이 다른 경우 후보 제외. 복합/예외 및 통합 학과 간 실제 학적 자격은 확정하지 않음 | FIXED-PENDING |
| R18 | 현재 추천 없음과 이력 없음 안내 구분 | FIXED-PENDING |
| R19 | 네트워크 예외 한국어 안내, 하단 중복 재시도 버튼 제거 | FIXED-PENDING |
| R22 | 명시적인 승인 우회 요청에 승인 버튼 안내, 저장 경로 변경 없음 | FIXED-PENDING |

커밋: [fcb90c8](https://github.com/HaksaPick/HaksaPick-Production/commit/fcb90c8f773daa658f5c6d4f0851c875088fd25c), [3ee5ab6](https://github.com/HaksaPick/HaksaPick-Production/commit/3ee5ab6110ee408a398e2c35fa944d481540f4bd). 기존 스키마 및 승인 절차 유지. DB 스키마/데이터, 운영 Worker 설정 변경 없음.

## 자동 CI 상태

[Actions run 46024705937](https://github.com/HaksaPick/HaksaPick-Production/actions/runs/46024705937), 문서 기록 시점:

- backend: in_progress
- host-launcher (windows-latest): success
- transfer-scope: success
- host-launcher (ubuntu-latest): success
- frontend: success
- core: success

추가 수동 테스트 및 유료 호출은 수행하지 않았다. CI 완료 전 병합하지 않는 것을 권장한다.

## 남은 검증 및 한계

- R17 취소 후 복원, R19 동일 메시지 중복 및 미완료 요청, R23 제한별 안내/동일 일자 재시작 지속성은 기존 미확인 판정 유지.
- R08 전체 게시일 및 R05 검색 회수율, R07 전체 원문 링크 검증 미완료.
- 학과 별칭은 공식 통합 명칭에 한정한 코드 매핑이며 A sites 메타데이터나 URL 기반 관계 테이블 구축은 아님.
- 필수 관심 조건 표시와 실제 추천에서의 개인별 자격 판단은 별개. 실제 추천 Worker/알림/A 수집 이벤트/플랫폼 인증 및 배포(TEST 11~14)는 통합 이후 확인 필요.
- 동일 URL이 아닌 본문 미수집 재게시 중복, 복합 지원 요건, 첨부파일 분석, 안전한 최대 토큰 예약액 최적화는 해결 완료로 간주하지 않음.
- Production PR 병합과 운영 배포는 별도 판단. 본 문서에는 새 통과 증빙 이미지 없음.
