# HaksaPick B — 채팅 UI 독립 개발

기존 메인 '관심 조건' 화면을 대체할 채팅 UI입니다. 메인 서비스의 공지·알림 코드를 복사하지 않았습니다.

## 미리보기 실행 (Node.js 22)

~~~powershell
cd frontend
npm ci
npm run dev
~~~

브라우저 주소: http://127.0.0.1:5173/tools/haksapick/

**주의:** 미리보기는 인메모리 시연 모드이며 실제 Claude·Backend·DB와 연결되지 않습니다. 새로고침하면 예시 대화와 조건이 사라집니다.

테스트 및 빌드:

~~~powershell
npm run typecheck
npm test
npm run build
~~~

## 메인 통합 시에만 가져갈 파일

- frontend/src/features/chat/ChatPanel.tsx
- frontend/src/features/chat/chatApi.ts
- frontend/src/features/chat/chat.css
- frontend/src/features/chat/icons.tsx
- frontend/src/features/chat/의 단위 테스트

**미리보기 전용이며 메인에 복사하지 않을 파일:** src/main.tsx, src/preview.css, src/features/chat/previewGateway.ts.

## 실제 연결 계약 (팀 합의 전 초안)

- 프론트의 ChatPanel에 Backend gateway를 주입합니다. 기존 session.request를 사용해 Bearer JWT를 붙이고, 기존 응답 adapter.unwrap을 전달합니다.
- FE → Spring Backend → Core → Claude의 단방향 호출 구조를 유지합니다. 브라우저에서 Core나 Claude를 직접 호출하지 않습니다.
- 후보 API 경로: GET /api/tools/haksapick/preferences, POST /api/tools/haksapick/chat, POST /api/tools/haksapick/proposals/{proposal_id}/approve 또는 cancel.
- 변경 제안에는 Backend 발급 proposal_id와 base_preference_version이 있어야 합니다. 둘 다 없으면 승인 가능한 변경안으로 표시하지 않습니다.
- 승인 API는 사용자가 임의로 바꾼 operations 배열을 받지 않고, 서버에 보관된 제안 ID를 검증해야 합니다.
- 승인 성공 후 확정 조건을 서버에서 재조회합니다. 조회 오류면 성공 상태를 보여주지 않습니다.
- 메인 App.tsx의 메뉴 이름과 PreferencesPage.tsx 연결은 **통합 PR에서만** 명시적으로 수정합니다.

## 미완료

B 저장소에 사용자별 승인·취소 및 버전 충돌 방어를 수행하는 **독립 Spring Backend 모듈**이 추가됐지만, 이 UI 미리보기는 아직 서버에 연결되지 않았습니다. 실제 메인 서비스 인증·DB 통합, 세션 복원, 대화 보존 정책 및 Claude E2E 검증은 미완료입니다.
PRD/기존 검증 체계 원본은 수정하지 않았습니다.
