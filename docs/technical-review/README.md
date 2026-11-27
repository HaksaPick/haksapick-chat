# 사용자 흐름 기반 기술 회고

목표: 사용한 기술의 원리, 선택 이유, 대안, 실제 코드 변경 및 검증 결과를 스스로 설명할 수 있도록 정리한다.
기존 설계/평가 문서를 증거로 유지하며 새 문서에서 검증되지 않은 효과를 주장하지 않는다.

| 사용자 흐름 | 회고 자료 |
|---|---|
| 요청 및 인증 | [01 요청·인증](01_REQUEST_AND_AUTH.md) |
| 대화 컨텍스트와 모델 호출 | [02 컨텍스트·LangChain](02_CONTEXT_AND_LANGCHAIN.md) |
| 실행 순서 및 상태 | [03 LangGraph](03_LANGGRAPH.md) |
| 승인·저장 | [설계 문서](../B_DIALOGUE_APPROVAL_DESIGN.md) — 상세 회고 추가 예정 |
| 공지 검색 | [04 검색](04_RETRIEVAL.md) |
| 공통 의미 분석·추천 | [본문 평가](../B_NOTICE_BODY_EVALUATION.md) / [추천 평가](../B_RECOMMENDATION_EVALUATION.md) — 상세 회고 추가 예정 |
| 추천 실행·저장·통합 | [05 추천 실행 및 저장](05_RECOMMENDATION_RUNTIME.md) / [팀 연동](../B_TEAM_INTEGRATION.md) — 실제 연동 미검증 |

| 대화형 공지 탐색 | [06 대화 탐색 서비스](../CHAT_CONVERSATIONAL_SEARCH.md) — 참고 사례, 구현 및 검증 범위 |

각 항목: 문제 → 대안 → 선택 → 코드 흐름 → 측정 결과 → 한계.
자료: [평가 그림](../figures/README.md), [실행 기록](../evidence/README.md).

[시각 기술 설명 자료](../figures/visual-explainers/README.md): 대화·승인 경계, 검색 전략 비교, 추천 큐·공통 분석 캐시. 실제 소스 커밋 및 제한된 평가 근거와 연결한다.
