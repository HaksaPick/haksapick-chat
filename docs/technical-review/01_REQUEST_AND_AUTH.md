# 사용자 요청 수신 및 인증
사용자 메시지 → React → Spring Backend → FastAPI Core. FE 직접 Claude 호출은 키 노출 및 신뢰 경계 문제 때문에 채택하지 않음.
[ChatSecurity](../../backend/src/main/java/com/haksapick/chat/ChatSecurity.java)는 JWT 서명·issuer·audience·sub 검증,
[ChatContract](../../backend/src/main/java/com/haksapick/chat/ChatContract.java)는 메시지 길이(2000), 최근 기록(12) 제한.
[ChatAdmissionGuard](../../backend/src/main/java/com/haksapick/chat/ChatAdmissionGuard.java)는 60초 sliding window와 동시 실행 슬롯을 관리.
기본 한도: 사용자 10/분, 전체 120/분, 사용자 동시 1, 전체 동시 4. 예외 시 permit 반환.
[HTTP 테스트](../../backend/src/test/java/com/haksapick/chat/ChatAdmissionHttpTest.java)는 제한된 요청이 Core에 전달되지 않고 다른 사용자가 정상 처리됨을 검증.
실제 비용 절감량 및 분산 환경 성능은 미측정. 운영 사용자 식별/공통 인증 연동은 팀 합의 필요.
