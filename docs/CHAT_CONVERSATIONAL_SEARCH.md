# 대화형 공지 탐색 서비스 (2026-11-27)

> **사용자 존재 전제 (2026-11-27 사용자 확정):** HaksaPick에는 별도의 회원가입·로그인·로그아웃 기능/화면/흐름을 구현하지 않는다. 이미 존재하고 서버에서 식별 가능한 사용자가 서비스를 이용한다고 가정한다. 최초 서비스 진입/기존 사용자 문맥에서 학적 정보 및 확정 관심 조건을 조회하고, 필요 시 설정 및 추천을 실행한다. 독립 검증에서는 명시적으로 격리된 가상 사용자 문맥을 사용한다. 사용자 식별·소유권·데이터 분리 및 기존 공통 Backend 인증 계약은 유지하며, 임의의 클라이언트 user_id 신뢰나 인증 우회로 해석하지 않는다.

상태: B 개발 브랜치 코드 구현 / SQL 읽기 전용 부분 검증 / Mock+H2+가상 공지 전체 로컬 회귀 및 브라우저 E2E 통과(2026-11-27) / 실제 Claude·계정 연결·CI 검증 대기.
사용자 요구: 단순 관심 설정에서 끝나지 않고 실제 공지를 먼저 찾고, 후속 질문을 받고, 필요하면 지속 추천을 제안한다.
통합 Spring 전제, 독립 검증. A/C 저장소 및 원본 데이터 변경 없음. B 전용 읽기 정책 변경은 SUPABASE_READ_PREFLIGHT.md 참조.

## 참고 서비스 및 선택

공식 설명을 확인한 기능 사례이며 각 제품의 내부 구현을 추정하지 않는다.

| 서비스 | 참고한 기능 | B 적용 |
|---|---|---|
| [ChatGPT Search](https://help-lb.openai.com/en/articles/9237897-searching-the-web-with-chatgpt) / [Memory](https://help.openai.com/en/articles/8590148-memory-in-chatgpt) | 질문에 따른 검색, 출처 및 개인화 | 현재 탐색과 지속 관심 설정 분리; 저장은 명시 승인 |
| [Perplexity Pro Search](https://www.perplexity.ai/help-center/en/articles/10352903-what-is-pro-search) | 검색 결과 기반 연속 질문 | 최근 결과 ID 참조와 좁히기 |
| [NotebookLM](https://support.google.com/gemininotebook/answer/16179559) | 자료에 근거한 답변 | 원문 발췌와 링크; 생성된 사실을 원문처럼 표시하지 않음 |
| [Indeed Career Scout](https://www.indeed.com/career-advice/finding-a-job/what-is-indeed-career-scout) | 대화형 직무 탐색 | 인턴/현장실습 등 복수 탐색 의도 |
| [Copilot Search](https://www.microsoft.com/en-us/bing/copilot-search) | 출처 및 후속 탐색 | 결과 카드 및 상세 질문 |
| [LangGraph agentic retrieval](https://github.com/langchain-ai/docs/blob/main/src/oss/langgraph/agentic-rag.mdx) | 검색 실행과 모델 판단의 분리 | 기존 그래프/기본 Python 계약을 유지하고 제한된 검색 계획만 반환 |

실제 서비스 전체를 복제하거나 내부 구현을 동일하게 만든 것은 아니다. 검색 결과에 기반한 자유로운 요약 생성, 장기 메모리, 추가 검색 루프를 이번에 도입하지 않는다.

## 사용자 흐름

1. "AI 인턴이랑 현장실습 공지를 받고 싶어" → 현재 조회 + 선택 가능한 지속 관심 변경안.
2. "그중 대전만 보여줘" → 직전 결과 내 검색. 기존 변경안은 유지.
3. "이 공지 지원자격은?" → 참조 ID의 원문에서 관련 발췌. 확인되지 않은 자격/마감은 단정하지 않음.
4. "앞으로도 받아보기" 버튼 → 서버에 저장된 변경안 명시 승인. 설정 버전 갱신 및 기존 비동기 추천 트리거(활성화된 경우).
5. "이번에만 보기" 버튼 → 변경안 취소. 검색 결과/확정 조건은 변경하지 않음.
6. "장학금 공지 찾아줘" → 일회성 검색만.
7. "내 맞춤 공지", "이전에 추천한 것", "왜 추천했어" → 현재/과거/참조 공지의 저장된 실제 추천 판단 조회.

## 구현

```text
ChatPanel -> 공통 Spring ChatService -> Python Core interpret
                       <- decision + optional SearchPlan
                       -> ChatNoticeSearch -> 권한 검증된 A 원문 SQL
                       -> Core rank (BM25, 무과금)
                       <- source cards + optional pending proposal
ChatPanel 승인 -> PreferenceService -> 기존 비동기 추천 실행 (별도 경로)
```

- Core: app/schemas/dialogue.py, llm/adapter.py, dialogue/workflow.py,
  dialogue/notice_intent.py, dialogue/state_router.py, guardrails/output.py.
  기존 ask/propose/no_change 분기는 유지. SearchPlan은 실행 명령이나 SQL이 아니라 검증 대상 DTO.
- Backend: ChatContract, ChatService, ChatSearchValidation, ChatNoticeSearch,
  PostgresChatNoticeSearch, PreferenceService.stageReplacing.
  인증 owner와 활성 공개 공지 출처를 매 요청 재확인. 사용자 게시판 선택은 요구하지 않음. 최근 ID는 권한 부여 수단이 아닌 힌트.
  이름 있는 SQL 파라미터로 리터럴 키워드 검색. AND 그룹 내부, OR 그룹 사이.
  기본 게시일 최근 90일(수집/갱신일 제외), 제목 그룹 직접 일치 우선 후 게시일 역순 최대 30개 후보, 120KiB 컨텍스트 제한, 최대 5개 표시(상세 3).
  BM25는 검색 후보 정렬만 수행하고 별도 모델 호출 없음. 제목 그룹 일치 우선순위는 정렬 후에도 유지. 원문 버전 및 URL 검사.
  결과는 원문 발췌이며 개인화 추천/자격 적합성 판정이 아님.
- Frontend: ChatPanel.tsx, chatApi.ts, chat.css, previewGateway.ts.
  실제 검색 카드가 설정 변경안보다 먼저 표시. 출처와 자세히 보기 버튼.
  검색 모드별 종류/결과 없음/제한/연결 불가 상태 구분. 가상 공지 명시 및 실제 링크 비활성.
  최근 결과 ID/제목은 기존 대화 문맥과 함께 사용. 새로운 대화나 재접속 후 장기 복구는 미구현.
- 변경안 수정 시 현재 활성 변경안만 트랜잭션에서 취소하고 새 변경안 생성. 이전 변경안 승인 거절.
  조회만 하는 요청은 기존 대기 변경안을 바꾸지 않음. 다른 탭의 별도 대기안은 이 범위 외.
- 과거 추천은 실제 core 이력 100건 내 recommend 항목에서 중복 ID 제거 후 최대 5건.
  현재 추천은 기존 서비스가 활성화되어 있을 때만 제공. reason은 현 설정/원문 버전의 기존 판단만 조회.

## 로컬 실행

frontend 디렉터리에서 기존 의존성 설치 후:
```powershell
npm run dev:search
npm run dev:claude:search
npm run test:search
```
dev:search는 Mock Core + 가상 공지 + H2 메모리 DB, dev:claude:search는 실제 Claude + 가상 공지(유료, 기존 키/예산 설정 필요), test:search는 무과금 스모크 테스트.
기존 dev:claude는 기본 동작 유지. 가상 모드는 loopback/H2 메모리/local-dev 사용자만 허용.

실제 검색은 통합 Backend의 supabase 프로필, B_CHAT_NOTICE_SEARCH_ENABLED=true,
JDBC 및 A 읽기 권한, 검증된 owner mapping, B_CORE_RANK_URL/기존 Core 설정이 필요하다.
실제 사용자의 mapping은 현재 0건. 임의 매핑이나 운영 worker 활성화 금지.

## 평가 및 한계

[실행 기록](evidence/2026-11-27-chat-search.md).
새 코드의 테스트 소스 작성과 테스트 통과는 별개. 과거 대화 평가 결과는 새 프롬프트 성능이 아니다.
일회성 검색은 확정 설정/추천 이력/알림을 변경하지 않으며 검색+변경안은 pending만 기록한다.
검색은 문자열 기반 후보 선별, BM25 정렬, 원문 발췌까지. 의미 기반 후보 보완, 자격/마감의
정확한 판정, 원문에 근거한 자연어 합성, 장기 대화 저장, 실계정 다중 턴 품질 평가가 남았다.
검색어가 잘못 생성되거나 원문 표현이 다르면 누락 가능. 게시일 필터는 신청 마감 필터가 아니다.

### 실제 Claude 수동 확인 이후 보완
명확한 지역 후속 조회, ID 원문 요청, 기본 주제의 일회성 조회는 제한된 결정적 검색 계획을 사용한다. 임의 ID/사용자 소유권/활성 출처는 Backend에서 검사하며 복합 자연어는 모델에 위임한다. 검토 중인 기존 변경안은 일반 검색·상세 조회·무관한 응답 중에는 기존 위치에 유지한다. 사용자가 명시적으로 검토/승인/취소 의사를 밝히거나 변경안 직후 관련 응답을 할 때만 최신 응답에 이동한다. 채팅 입력창 바로 위의 작은 검토 대기 표시와 변경안 확인 버튼으로 기존 변경안을 다시 표시할 수 있다. 승인/취소 시 표시를 제거한다. 이 버튼은 네트워크 호출 없이 기존 카드 위치만 이동한다. 중복 생성하거나 대화만으로 승인하지 않는다. 지역 필터가 기존 관심 조건을 자동 변경하지 않는다. 실제 공지의 원문 링크는 기존 DB URL을 사용한다. 가상 공지는 링크가 없음을 표시한다.

### 첨부파일 지원 범위 확정 (2026-11-27)
현재는 게시판의 제목·본문·원문 링크를 이용한 검색 및 추천만 지원한다. 첨부파일 자체의 다운로드/파싱/OCR/내용 분석은 제외하며, 첨부에만 존재하는 정보는 원문 링크 확인을 안내하고 추정하지 않는다. 필요한 API 접근 제한이 해소되고 실제 서비스로 확장할 때 A에서 파싱·정규화한 첨부 데이터를 B가 소비하는 방식을 별도 설계한다. 현재 완료 판정 및 회귀 테스트 범위에는 첨부 분석을 포함하지 않는다.

### 실데이터 화면 개선 (2026-11-27)
검색/refine만 최대 60개 원본 후보를 가져온 뒤 동일한 정규화 제목과 충분히 유사한 본문(문자 5-gram Jaccard >=0.85, 숫자 집합 동일, 서로 다른 출처, 7일 이내)을 묶고, 유사 게시 출처 원문 링크 최대 5개를 대표 카드 아래 제공한다. 본문이 다르거나 숫자가 다르면 보존한다. 유사 판정은 완전 동일 사실을 보장하지 않으므로 추천 판단/저장/알림 dedup에는 사용하지 않는다. 정규화된 제목 전체 일치, 게시일 내림차순, 같은 날짜 내 BM25 순위 순으로 반환. 최대 30개 Core 후보/120KiB/5카드 유지. 사이트 표시명은 A sites.name. 발췌 표시용으로 반복 제목, 정형 헤더, footer를 제거하되 원본 해시/모델 입력은 변경하지 않는다. footer-only 원문은 정리 후 비어 있으면 원문 확인 안내. 관련도/최신성 및 유사도 기준은 보수적 초기 설정으로 실제 회귀 검증 필요.
