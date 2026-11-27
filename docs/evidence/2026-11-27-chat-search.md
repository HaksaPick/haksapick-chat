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

## 사용자 로컬 회귀 실행 (2026-11-27 03:13~03:14 KST)

사용자 제공 실행 로그 기준. Core 505 passed, 1 failed, 1 skipped (13.74s).
Backend 65 tests completed, 2 failed, 3 skipped (33s). 실패 두 건은 RecommendationHandoffTest 44행 NPE:
Mockito when(any()).thenAnswer 재설정이 기존 Answer를 null 인자로 실행하는 문제로 판단.
Core 실패는 test_dev_mock.py:79 응답 키 search_plan 추가에 대한 기존 정확 일치 테스트 미갱신.
Frontend npm test는 테스트 결과 출력이 없어 통과로 기록하지 않음; Windows .cmd spawn 실행기 수정.
TypeScript/Vite build 성공(743ms). test:search는 가상 공지 혼합 검색, 후속 범위, 설정 미승인,
취소 및 JWT/프록시 안전성 HTTP 검사 성공. Chrome 실행 경로 미발견으로 브라우저 단계 실패.
실제 유료 Claude 호출/실제 Supabase 사용자 추천 실행은 이 로그로 검증되지 않음.
수정: 기존 응답 계약에 optional search_plan 명시 및 HTTP 추가 검사, Mockito doAnswer 재설정,
Windows Node 테스트 실행기 및 Chrome 자동 탐색 보완, 브라우저 검색 결과/후속 질문 검증 추가.
수정 후 로컬 재실행 및 CI는 대기. A/C 저장소/공유 DB 변경 없음.

## 사용자 로컬 재검증 (2026-11-27 03:37~03:39 KST)

커밋 d6960f6, frontend/package-lock.json 로컬 변경 및 core/poetry.lock 미추적 상태.
Core 508 passed, 1 skipped (8.83s). Backend test --rerun-tasks 성공(25s, 5 executed;
테스트 수는 콘솔 미출력). Frontend 40/40, build 성공(653ms).
가상 공지 HTTP 검색/후속 범위/미승인 설정 유지/취소 및 JWT·프록시 검사 통과.
Chrome 실행 및 브라우저 승인·H2 저장·취소·응답 스크롤·내부 휠 검사 통과.
실패: browser-smoke.mjs:170, wheel at chat bottom chains to outer page; scrollY=0.
이후 상단 경계, reload 및 브라우저 검색 카드/후속 질문 검사는 도달하지 못함.
현재 CSS의 overscroll-behavior-y:auto 확인. 실제 UI 결함과 CDP 휠 래칭을 분리하기 위해
새 제스처 대기, 실제 hit test, 전후 스크롤 값 진단을 보완하며 기존 합격 조건은 유지한다.
제품 코드 수정 없음. 수정 후 브라우저 재실행 대기. 실제 Claude/Supabase 연동은 미검증.

## 사용자 로컬 재검증 (2026-11-27 03:41 KST)

acc940c의 WHEEL_BEFORE/AFTER 진단 확인. 내부 40→120 (delta=80), 외부 0 유지.
새 제스처로 내부 최하단 771/771, 외부 0/362, delta=180 입력 시 모두 불변.
실제 브라우저 자동화에서 재현, exit=1. HTTP 검색/권한/승인·취소/내부 스크롤 통과.
네이티브 스크롤 전달만 의존하지 않고 경계에서 바깥 방향 수직 wheel을 가장 가까운 이동 가능한 외부 컨테이너 또는 문서에 전달한다.
내부 여유 구간, 확대·가로 입력, 중첩 스크롤은 기존 동작 유지; passive:false 리스너 및 cleanup.
경계·단위·수정키 단위 테스트 추가. 기존 브라우저 합격 조건 변경 없음. 새 코드 로컬 실행 및 실제 마우스 검증 대기.

## 사용자 로컬 재검증 성공 (2026-11-27 03:44 KST)

72331c3 변경이 포함된 사용자 로컬 로그: Frontend 42 passed/0 failed, typecheck 및 Vite build 성공(650ms), test:search exit=0.
HTTP 및 브라우저 전체 시나리오 통과(가상 공지 3건→대전 2건, 검색 전후 설정 버전 동일, 승인/취소,
새로고침 후 H2 저장 조건 재조회, 별도 JWT subject 격리). 내부 40→120, 외부 0→0;
최하단 내부 771→771, 외부 0→180; 최상단 내부 0→0, 외부 362→182.
기존 E2E 합격 조건 그대로 충족. Core/Backend 회귀는 앞선 d6960f6 실행 증거를 사용한다(이후 제품 변경은 Frontend).
Windows Node 24 DEP0190 경고(개발 실행기의 Gradle batch shell 호출), JDK 탐색/Gradle 경고는 비차단.
해당 경고의 안전한 실행기 개선 및 실제 마우스/호스트 화면 확인은 후속 대상이다.
실제 Claude/Supabase 연결/운영 사용자 mapping/CI는 이번 결과로 검증하지 않았다.

## 실제 Claude 가상 공지 수동 확인 및 후속 수정 (2026-11-27)

사용자 제공 화면: 최초 혼합 검색과 AI 인턴/현장실습 변경안 생성 성공. 후속 지역 요청은 카드 없이 내부 ID/텍스트, 상세 원문 요청은 실제 조회 대신 일반 안내, 지속 수신 의사에는 기존 변경안의 버튼이 최신 답변에 없음. 최근 장학금 조회에 불필요한 추가 질문. 제외 조건 취소 및 기존 2개 확정 유지 확인. 화면 증거이며 provider 원시 search_plan/비용 로그 미확보.
수정: 명확한 지역 좁히기, 단일 참조/명시 ID 원문, 단순 공지 조회는 좁은 read-only route에서 계획 생성(동일 Backend 권한 재검증); 복합/새 조건은 기존 모델 해석 유지. 기존 pending 카드를 최신 답변에 한 번만 이동, 동일 ID 승인/취소 유지. 일반 텍스트 강조 기호 정리. 모델 지시 보완. 단위 및 브라우저 회귀 추가. 실제 원문 링크는 검증된 DB URL만 표시, synthetic 링크 생성 금지. 상세는 원문 발췌 및 링크이며 전체 본문이나 첨부 분석으로 주장하지 않음. 변경 후 실행 및 실제 Claude 재검증 대기.

## 사용자 범위 확정 (2026-11-27)
첨부파일 분석은 필요한 API 접근 제한으로 현재 범위에서 제외한다. 게시판 제목·본문·원문 링크만 활용하고 첨부에만 있는 정보는 확인 불가로 안내한다. 향후 실제 서비스 확장 시 A가 파싱·정규화한 첨부 데이터를 B가 읽는 형태를 별도 설계한다. 현재 개발 완료 및 검증 목록에 첨부 분석을 미완료 필수 항목으로 남기지 않는다. 문서 변경만 수행.

## 사용자 로컬 회귀 (2026-11-27 03:53 KST, 32f9dab)
Core 523 passed/1 skipped (7.11s), Frontend 42/42, typecheck/Vite 성공(690ms). HTTP 및 기존 스크롤/재조회 검증 통과. 후속 지역 검색, 상세 카드, 장학금 일회성 조회, 최신 답변에 기존 승인 버튼 하나 표시 및 자동 승인 없음까지 통과. 마지막 승인 후 버전 2/승인 상태 확인 실패(exit=1). 진단에 마지막 승인 HTTP 요청 기록이 없으며 UI 버전 1 유지. 버튼 표시 확인 시점에 busy/disabled 해제가 완료됐는지 검사하지 않았으므로 실행기 타이밍 가능성을 먼저 검증한다(원인 확정 아님). 최신 카드 버튼의 활성화 대기, 한 번만 클릭, 새 승인 HTTP 200 및 기존 저장 조건 확인을 추가한다. 제품 코드 변경 없음. 34c131c는 첨부 범위 문서 변경만 포함하므로 기존 결과 유효. 실제 Claude 재검증 및 Supabase 연동은 대기.

## 사용자 실제 Claude UI 재검토 (2026-11-27)
사용자 화면에서 최초 가상 공지 3건→대전 2건, 상세 1건 카드, 장학금 카드, 최신 승인 버튼 및 제외 조건 취소 확인. 다만 모든 후속 응답마다 대기 변경안이 이동해 검색을 방해하는 UX 문제 제기. 변경안 표시 정책을 명시적 검토/승인/취소 또는 직전 변경안 문맥의 관련 응답으로 제한. 검색 및 상세 응답은 기존 카드 위치 유지; 우측 작은 검토 버튼으로 동일 카드 재표시(무과금 UI 동작). 신규 제안/서버 승인·취소·권한 검사는 기존 유지. 단위 테스트 및 pending 상태 검색·상세 브라우저 회귀 추가, 실행 대기. 실제 Supabase 연동 및 실제 원문 링크는 미검증.

## 사용자 로컬 회귀 (2026-11-27 04:02 KST, 148d1be)
Frontend 44/44, typecheck/Vite 성공(690ms). 기존 HTTP/브라우저 스크롤/저장/취소/검색 통과. 검토 대기 카드가 일반 검색 응답에 따라오지 않는 검증 통과. 이후 상세 요청 및 명시적 재검토 요청은 Backend admission HTTP 429로 Core에 도달하지 못함. 같은 사용자로 선행 HTTP 2건 + 브라우저 8건을 보내 기본 10회/60초 한도 도달. 상세 검증의 기존 DOM 조건이 직전 검색 응답에도 참이어서 429에도 PASS가 출력된 결함을 확인했다. 해당 PASS는 무효. 테스트에만 61초 요청 간격 및 새 HTTP 200/새 assistant 응답 확인을 추가. 제품 코드 및 보안 한도 변경 없음. 최종 재검토/승인 검증은 대기. Gradle/JDK/DEP0190 경고는 비차단이며 cd frontend 오류는 이미 해당 경로에 있었기 때문.

## 사용자 로컬 재검증 성공 (2026-11-27 04:05 KST, a6aa342)
사용자 제공 npm run test:search 로그: Gradle bootJar 성공(7s, cached), HTTP/브라우저 전 시나리오 통과 및 정상 프롬프트 복귀. 명시적 exit code 출력은 없음. 61초 경과 후 상세 조회/명시적 재검토 각각 새로운 HTTP 200 및 새 assistant 답변 확인, 일반 검색·상세 조회 중 기존 카드 유지, 명시적 재검토 시 동일 카드 하나 재표시, 버튼 활성화, 단일 승인 HTTP 200, 버전 2 및 승인 상태, 독립 JWT subject 격리 모두 PASS. 429 없음. 이전 148d1be의 Frontend 44/44 및 build, 32f9dab의 Core 523/1 skipped, 이전 Backend 회귀 결과와 함께 기록한다. 이번 환경은 Mock Core/H2/가상 공지이며 실제 Claude에서 수정된 표시 정책의 수동 재검증, 우측 검토 버튼 직접 클릭, 실제 Supabase 및 원문 URL, A/C 실연동과 CI는 별도 확인 필요. 첨부 분석은 범위 제외.

## 수동 검토 및 변경안 발견성 개선 (2026-11-27)
사용자 Mock/H2 화면에서 상세 공지 1건, 승인 완료 상태, 오른쪽 확정 조건 2개 및 버전 1 확인. 사용자는 우측 안내 영역의 검토 버튼 위치를 별도 설명 전까지 알지 못했다고 보고했다. 버튼을 입력창 바로 위의 단일 compact 검토 대기 표시로 이전하고 기존 대기 카드만 재표시한다. 승인/취소 시 표시 제거, 검색 중 큰 카드 반복 없음. 새 API/LLM 호출 및 승인 자동화 없음. 브라우저 테스트에서 위치, 클릭, 무네트워크, 기존 카드 단일성, 승인/취소 후 제거 확인 추가(재실행 대기). 실제 Claude/DB 연동은 별도 검증.

## 최종 입력창 UI 회귀 성공 (2026-11-27 04:16 KST, c310cd5)
사용자 제공 로그: Frontend 44/44, TypeScript/Vite build 성공(843ms), HTTP/브라우저 E2E 전 시나리오 PASS. 입력창 인접 대기 버튼 및 동일 변경안 재표시, 네트워크 호출 없음, 승인/취소 시 대기 표시 제거, 사용자 격리까지 확인. 정상 프롬프트 복귀(명시 exit code 없음). 사용자 수동 확인 후 UI 작업 종료 결정. Mock/H2/가상 공지 범위이며 실제 DB 검증은 별도.
