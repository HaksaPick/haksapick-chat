# 대화 컨텍스트와 LangChain
현재 메시지만 보내면 지시대명사, 기존 조건, 승인 대기 상태를 해석하기 어렵다.
[ChatPanel](../../frontend/src/features/chat/ChatPanel.tsx)의 entries는 React 임시 상태이며 최근 12개 메시지를 전송한다.
새로고침 시 대화 기록 소실; 영속 대화 저장/compaction 미구현. [ChatService](../../backend/src/main/java/com/haksapick/chat/ChatService.java)는
DB 확정 조건·버전 및 검증된 대기 변경안을 추가한다. 미해결 질문은 브라우저 힌트이다.
LangChain은 Claude 호출 및 구조화 출력 경계를 담당한다. 직접 SDK 대체 경로를 유지하고 계약 검증을 공유한다.
프레임워크 자체의 품질 향상은 별도 실측하지 않았다.
V1 → V2 상태 라우터 및 강도 정책 변경 결과: 개발 엄격 일치 14/16 → 16/16, 호출 16 → 15, 추정 비용 $0.044703 → $0.047918.
V2 holdout 8/8, baseline 5/8; V1 holdout 미실행. 작은 합성 평가로 운영 성능을 주장하지 않는다.
[평가 상세](../B_DIALOGUE_EVALUATION_RESULT.md).
