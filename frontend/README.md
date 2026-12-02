# HaksaPick B — 채팅 UI 독립 개발

> 2026-12-02: 시연 중 수정한 B 공통 코드를 반영했습니다. 아래 초기 개발 기록과
> 현재 통합 범위는 구분합니다. [최신 반영·검증 기록](../docs/technical-review/2026-12-02-publication.md)을 먼저 확인해 주세요.
> 이 저장소의 독립 실행은 Production 통합 서버나 운영 배포를 대신하지 않습니다.

기존 메인 '관심 조건' 화면을 대체할 채팅 UI입니다. 메인 서비스의 공지·알림 코드를 복사하지 않았습니다.

## 미리보기 실행 (Node.js 22)

~~~powershell
cd frontend
npm ci
npm run dev
~~~

브라우저 주소: http://127.0.0.1:5173/tools/haksapick/

**주의:** 기본 미리보기는 인메모리 시연 모드이며 실제 Claude·Backend·DB와 연결되지 않습니다. 새로고침하면 예시 대화와 조건이 사라집니다.

## 실제 서버 연결 모드 (B 독립 개발 전용)

Node.js 22, Java 17, Python 3.11, Poetry를 준비하고 frontend에서 실행합니다.

~~~powershell
npm ci
npm run dev:connected
~~~

http://127.0.0.1:5173/tools/haksapick/ 의 채팅 메뉴를 엽니다. 로컬 실행기가 Core Poetry 의존성 설치, Spring bootJar 빌드, 임시 JWKS/서명 JWT, FastAPI Mock, Spring, Vite를 기동합니다. 5173 포트의 기존 UI 시연 서버는 먼저 종료해야 합니다. Ctrl+C로 종료합니다. 실제 서버에 승인된 조건은 새로고침 후 유지되지만 프로세스 종료 시 테스트 H2 인메모리 DB가 사라집니다. 실제 Claude 키와 실제 계정은 사용하지 않습니다. 알림·맞춤 공지는 예시 화면입니다.

개발 전용 proxy는 loopback, 허용된 채팅 API, 동일 origin만 사용하며 서명 키와 토큰은 서버 메모리 안에만 존재합니다. 기존 Spring JWT 검증을 우회하지 않습니다. 운영 배포/메인 통합 금지. 일반 npm run dev 및 빌드에는 이 연결 모드를 활성화하지 않습니다.

CI 재현: npm run test:connected (Chrome/Chromium 필요). 실제 브라우저로 전송, 제안, 승인 전 불변, 승인 후 재조회, 취소, 새로고침, JWT 거부·소유권 분리를 검사합니다.

테스트 및 빌드:

~~~powershell
npm run typecheck
npm run lint
npm test
npm run build
npm run test:browser
~~~

## 하늘색 AI 구체(Orb) UI

- 기존 상단 메뉴 `알림 / 맞춤 공지 / 채팅`을 동일한 텍스트 버튼 형태로 유지합니다. 별도 파티클 아이콘·소개 페이지·하단 플로팅 버튼은 사용하지 않습니다.
- 독립 미리보기의 알림·맞춤 공지 화면은 기존 메인 서비스의 기본 목록/빈 상태 구조를 참고한 로컬 예시입니다. 실제 C 파트의 데이터 조회·라우팅·인증 구현은 복제하거나 변경하지 않습니다.
- 상단 채팅 버튼은 기존 메뉴 형태로 채팅 페이지를 열며, 중앙 3D 캐릭터는 그대로 유지합니다.
- 채팅 화면 내부는 완전한 원형 유리 구체 속 파란 3D 구체와 동그란 흰색 눈 두 개(Cobalt Sprite 참고, WebGL 자체 구현)로 변경했습니다. 채팅창 전체에서 포인터를 감지해 구체 반지름 기준 각도로 얼굴을 회전시키고 외부 유리 경계면은 별도의 느린 관성으로 기울입니다. 원형 눈과 눈 깜빡임은 유지합니다. 응답 대기 시 캐릭터 움직임이 빨라지고 입력창 테두리에 빛이 한 바퀴씩 이동합니다. **승인/취소 대기에는 이 효과가 활성화되지 않습니다.** 입력창은 메시지 입력 및 전송만 제공하며 첨부·음성·모델 선택은 추가하지 않습니다.
- 움직임 감소(`prefers-reduced-motion`) 설정에서는 자동 부유·깜빡임·이동을 끄지만 사용자의 포인터 방향에 따른 얼굴과 유리 회전은 유지하며 정착하면 RAF를 멈춥니다. GPU 미지원 폴백도 포인터에 반응합니다. 탭이 숨겨지면 렌더링을 중단하고, 컴포넌트 언마운트 시 리스너 및 ResizeObserver를 정리합니다. 구체는 장식 요소이며 상태는 텍스트로 제공합니다.
- 채팅 캐릭터는 WebGL에서 광선과 3D 구체의 교차, 반사·얇은 유리 굴절 근사, 적도 원형 테두리와 하단 반구를 직접 계산합니다. 외부 이미지·영상·Three.js 의존성은 없으며 WebGL 미지원 시 반응형 CSS 원형 폴백을 사용합니다. 개발자 도구에서 .hpc-cobalt-sprite의 data-render-state, data-motion, data-gaze-x/y 및 data-lean-x/y로 동작 상태를 확인할 수 있습니다. Originkit Cobalt Sprite 소스를 참고하되 원본 소스는 복제하지 않았습니다.
- 미리보기에서 대기 애니메이션을 보이게 하려고 **채팅 답변에만 약 1.4초의 인위적인 지연**을 넣었습니다. 실제 Backend 요청에는 이 지연을 추가하지 않습니다.

### 모듈 구성

| 모듈 | 역할 |
|---|---|
| `ChatExperience.tsx` | 독립 미리보기의 상단 메뉴와 채팅 진입/복귀 Shared Element 전환 |
| `SkyOrb.tsx`, `skyOrb.css` | Canvas 생명주기·정적 폴백·뷰 트랜지션 스타일 |
| `orbGeometry.ts` | 3D 입자 궤도와 원근 투영 계산 |
| `drawSkyOrb.ts` | 깊이에 따른 전후 파티클과 반투명 중심 구체 렌더링 |
| `ChatPanel.tsx`, `chat.css` | 채팅 화면, 실제 `gateway.send()` 대기 상태와 UI 연결 |
| `ChatMotion.tsx`, `chatMotion.css` | WebGL 렌더 생명주기·포인터 반응·입력창 테두리 조명 (SVG) |
| `cobaltRenderer.ts` | 3D 구체 광선 교차·조명·반사·굴절 근사 셰이더 |
| `chatExperience.css` | 독립 미리보기의 기존 목록 형태 및 상단 채팅 버튼 스타일 |

메인 서비스 통합 시에는 기존 `App.tsx`의 상단 메뉴와 라우팅을 유지하고 텍스트 메뉴를 통해 채팅 화면을 연결합니다. 별도 구체 아이콘을 추가하지 않습니다. 기존 알림·맞춤 공지·인증·라우팅은 유지합니다. `ChatExperience`와 `chatExperience.css`는 독립 미리보기 전용으로 메인에 복사하지 않습니다.

### 테스트

~~~powershell
cd frontend
npm ci
npm test
npm run build
~~~

정적 렌더 테스트는 버튼·접근성 상태·CSS 감소 동작을 확인하며, 수학/Canvas 테스트는 실제 입자 좌표 변화와 그리기 호출을 검증합니다. WebGL 단위 테스트는 컴파일/링크 실패, 그리기 실패와 리소스 정리를 확인합니다. 브라우저 기술 스모크 테스트는 Node 22와 설치된 Chrome/Chromium(필요 시 CHROME_BIN 지정)에서 실제 셰이더·픽셀, 대체 표시, 요청 실패 후 로더 종료, 숨김/언마운트 정리를 검증합니다. 이 테스트는 사용자 시각적 품질 검수를 대신하지 않습니다. **눈에 보이는 전환 타이밍/부드러움은 실제 브라우저에서 수동으로 확인**해야 하며, 이 테스트만으로 60fps를 보장하지 않습니다.
## 메인 통합 시에만 가져갈 파일

- frontend/src/features/chat/ChatPanel.tsx
- frontend/src/features/chat/ChatMotion.tsx
- frontend/src/features/chat/cobaltRenderer.ts
- frontend/src/features/chat/chatMotion.css
- frontend/src/features/chat/SkyOrb.tsx
- frontend/src/features/chat/skyOrb.css
- frontend/src/features/chat/orbGeometry.ts
- frontend/src/features/chat/drawSkyOrb.ts
- frontend/src/features/chat/chatApi.ts
- frontend/src/features/chat/chat.css
- frontend/src/features/chat/icons.tsx
- frontend/src/features/chat/의 API·ChatPanel·파티클 단위 테스트 (미리보기 전용 ChatExperience.test.tsx 제외)

**미리보기 전용이며 메인에 복사하지 않을 파일:** src/main.tsx, src/preview.css, src/features/chat/ChatExperience.tsx, src/features/chat/chatExperience.css, src/features/chat/previewGateway.ts. 인위적인 1.4초 지연도 메인에 복사하지 않습니다.

## 실제 연결 계약 (팀 합의 전 초안)

- 프론트의 ChatPanel에 Backend gateway를 주입합니다. 기존 session.request를 사용해 Bearer JWT를 붙이고, 기존 응답 adapter.unwrap을 전달합니다.
- FE → Spring Backend → Core → Claude의 단방향 호출 구조를 유지합니다. 브라우저에서 Core나 Claude를 직접 호출하지 않습니다.
- 후보 API 경로: GET /api/tools/haksapick/preferences, POST /api/tools/haksapick/chat, POST /api/tools/haksapick/proposals/{proposal_id}/approve 또는 cancel.
- 변경 제안에는 Backend 발급 proposal_id와 base_preference_version이 있어야 합니다. 둘 다 없으면 승인 가능한 변경안으로 표시하지 않습니다.
- 승인 API는 사용자가 임의로 바꾼 operations 배열을 받지 않고, 서버에 보관된 제안 ID를 검증해야 합니다.
- 승인 성공 후 확정 조건을 서버에서 재조회합니다. 조회 오류면 성공 상태를 보여주지 않습니다.
- 메인 App.tsx의 메뉴 이름과 PreferencesPage.tsx 연결은 **통합 PR에서만** 명시적으로 수정합니다.

## 미완료

B 저장소의 독립 Spring Backend에는 명시적인 로컬 연결 모드에서 접근합니다. 기본 UI 시연 모드는 기존과 동일하며 메인 서비스 통합은 미완료입니다. 실제 메인 서비스 인증·DB 통합, 세션 복원, 대화 보존 정책 및 Claude E2E 검증은 미완료입니다.
PRD/기존 검증 체계 원본은 수정하지 않았습니다.


## 실제 Claude 로컬 연결 (유료, 개발 전용)

PowerShell에서 기존 서버를 Ctrl+C로 종료하고 frontend 디렉터리에서 실행합니다.
키는 채팅·GitHub·명령 기록·.env에 붙여넣지 않습니다.

~~~powershell
$secret = Read-Host "Anthropic API key" -AsSecureString
$env:ANTHROPIC_API_KEY = [System.Net.NetworkCredential]::new("", $secret).Password
$env:HAKSAPICK_LOCAL_MAX_CALLS = "20"
$env:HAKSAPICK_LOCAL_BUDGET_USD = "1"
try { npm run dev:claude } finally { Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue; Remove-Variable secret -ErrorAction SilentlyContinue }
~~~

http://127.0.0.1:5173/tools/haksapick/ 에서 채팅 메뉴를 선택합니다. Claude 연결 배너와 [Core] JSON 로그에서 trace_id, input_guard, analyze, schema_validation, output_guard, branch, provider tokens/estimated_micro_usd를 확인할 수 있습니다. 부팅 검사는 실제 모델을 호출하지 않습니다. 실제 학생 개인정보를 입력하지 마세요. 키는 Core 프로세스에만 주입하고, CI는 Mock만 사용합니다. 기본은 고정 claude-haiku-4-5-20251001, 세션 최대 20회 및 $1 보수적 예약 예산입니다. 실패는 예약을 유지하고 재시작하면 예산은 초기화됩니다. 이 한도는 Anthropic 계정 실제 청구 상한과 다릅니다. 실제 공급자 사용량 한도를 별도로 설정하세요.

테스트 예: "Python 관련 특강 공지를 포함해줘" → 정상 제안 및 별도 승인, "파이썬 계산기 코드를 작성해줘" → 서비스 범위 안내(실제 모델 평가 필요). 개발용 Mock은 유한한 예시만 지원하므로 공격 성공률 검증에 사용하지 않습니다. `npm run dev:connected`는 계속 무료 Mock 모드입니다.


### 로컬 채팅 요청 디버깅

F12 → Network → chat → Headers의 `X-HaksaPick-Trace-Id`와 Console의 `[Frontend]` 응답 로그를 확인합니다. 서버 실행 터미널에서 동일 trace_id의 `[Backend]`, `[Core]`, `[Proxy]` 로그를 찾습니다. `provider start`는 호출 준비, `provider ok/error`는 공급자 결과, `provider_parse error`는 구조화 응답 검증 실패, `provider blocked`는 세션 예산 제한입니다. 429는 여러 제한에서 발생할 수 있으므로 단계별 로그를 확인합니다. API 키·대화·응답 원문은 공유하지 않습니다.


### 채팅 UX: 스크롤 및 응답 대기 효과

- 대화 영역에서 휠을 굴리면 내부를 먼저 스크롤합니다. 최상단/최하단에 도달한 방향으로 계속 휠을 굴리면 브라우저의 기본 scroll chaining을 통해 바깥 페이지로 이어집니다. 별도 wheel 이벤트 가로채기 없음.
- 응답 대기 중 입력창 테두리의 빛은 운영체제의 움직임 감소 설정과 무관하게 4.5초마다 순환합니다. 사용자 요청에 따른 대기 표시 한정 예외이며, 감소 모드에서는 투명도 전환만 제거합니다. 기존 봇 및 다른 화면의 접근성 동작은 유지합니다. 응답 또는 실패 후 사라지고 대기 중이 아니면 순환이 정지합니다.
- DevTools Console에서 `matchMedia('(prefers-reduced-motion: reduce)').matches`가 true여도 대기 빛이 이동해야 합니다. Mock/preview에서 비용 없이 테스트할 수 있습니다.

- 대기 빛은 CSS dashoffset 보간 대신 실제 둥근 테두리의 길이와 점 좌표를 계산해 SVG 경로 자체를 4.5초 주기로 이동합니다. 응답/실패/탭 숨김/언마운트 시 프레임 실행을 중지합니다. CI는 대기 상태 시작·종료 및 입력 방해 여부를 검사합니다. 빛의 실제 이동, 색상과 스크롤의 자연스러움은 사용자 환경에서 수동 확인합니다.
- 메시지 추가 및 승인 결과 반영 시 대화 영역만 자동으로 맨 아래로 이동합니다. 바깥 페이지 스크롤을 강제로 변경하지 않습니다. 사용자가 휠로 경계를 넘는 스크롤 연결은 유지합니다.
