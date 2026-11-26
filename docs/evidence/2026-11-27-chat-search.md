# 2026-11-27 대화형 검색 개발 및 검증

## 코드 반영

- f1d7d7d: Core 검색 계획, 조회/설정 혼합.
- fabd71d: Spring 조회 및 변경안 교체.
- abb42d0: 검색 UI/후속 문맥 및 계약 테스트.
- 9605f44: 게시일/현재·과거 추천/이유.
- 9ca5757: 격리 가상 공지 모드/스모크 시나리오.

## 실제 수행

Supabase execute_sql 읽기 전용: 현재 검증된 owner mapping 0건, 미연결 사용자 조회 0건.
VALUES CTE의 AND/OR 리터럴 조건 결과 [1,2], 퍼센트 기호 리터럴 검색 [5].
SQL 의미 확인에 한정되며 실제 연결 사용자 조회 성공, JDBC 또는 전체 서비스 통과를 의미하지 않는다.
실제 사용자 매핑 추가, DB 쓰기/마이그레이션, 유료 Claude 호출 없음.

코드 원격 조회/정적 검토 수행. 실행 환경에서 GitHub clone/ls-remote는 DNS 실패;
전체 소스와 LangGraph/LangChain/Gradle 의존성이 확보되지 않아 전체 테스트 미실행.
새 테스트는 다음 명령으로 독립 검증한다.

```powershell
cd core
poetry run pytest -q
cd ../backend
.\gradlew.bat test
cd ../frontend
npm test
npm run build
npm run test:search
```

대상: test_chat_search_plan.py, ChatSearchHttpTest, ChatSearchValidationTest,
chatApi.test.ts, ChatPanel.test.tsx, connected-dev의 가상 공지 시나리오.
기대: 즉시 검색 + 선택 승인, 대전 좁히기, 상세 ID 검증, 검색 전후 설정 버전 동일,
취소 및 변경안 교체, 잘못된 참조/URL 차단, 날짜·격리 경계.
실제 실행 증거/새 모델 평가 및 양·음성 사용자 권한 통합 검증은 후속 기록으로 남긴다.
