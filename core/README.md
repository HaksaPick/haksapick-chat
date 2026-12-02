# HaksaPick B Core — 첫 실행 단위

> 2026-12-02: 시연 중 수정한 B 공통 코드를 반영했습니다. 아래 초기 개발 기록과
> 현재 통합 범위는 구분합니다. [최신 반영·검증 기록](../docs/technical-review/2026-12-02-publication.md)을 먼저 확인해 주세요.
> 이 저장소의 독립 실행은 Production 통합 서버나 운영 배포를 대신하지 않습니다.

범위: **사용자 메시지 → LangChain(Claude) 구조화 조건 해석 → LangGraph ask/propose/no_change 분기 → 변경안 반환**.

- 실제 DB 수정/승인 기능은 **없음**. Core가 반환한 변경안은 반드시 Spring Backend에서 검증·보관·명시적 사용자 승인 후 저장해야 합니다.
- Core API 경로와 JSON 필드명은 B 파트의 **초안**입니다. `docs/API_SPEC.md`, `docs/B_DIALOGUE_APPROVAL_DESIGN.md` 및 팀 공통 계약과 최종 합의 전까지 외부 확정 API로 간주하지 않습니다.
- 인증은 내부 Backend-to-Core용 공유 토큰의 **임시 최소 방어**입니다. 공개 인터넷에 Core를 노출하지 말고 실제 배포 시 네트워크 제한/인증 체계를 검토해야 합니다.
- LangGraph는 이 첫 단계에서 요청마다 새로 실행하며 영속 체크포인트를 사용하지 않습니다. 이전 대화·미해결 질문·승인 대기 제안은 Backend가 필요한 범위만 전달합니다.
- 별도 LangSmith/벡터 DB는 사용하지 않습니다.

## 설치와 실행

Python 3.11 권장. Poetry의 가상환경에 설치해 프로젝트 간 의존성 충돌을 피합니다.

```bash
cd core
poetry install
poetry run pytest tests -q
```

실제 Claude 연결 시 **서버 환경변수**로 설정합니다(값은 GitHub에 커밋하지 않음).

```bash
export HAKSAPICK_CLAUDE_MODEL=claude-haiku-4-5-20251001
export ANTHROPIC_API_KEY="<securely-provisioned-key>"
export HAKSAPICK_CORE_INTERNAL_TOKEN="<random-server-secret>"
poetry run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Backend 내부 호출의 예시(개발용 Mock 입력; 실제 계정/개인정보 사용 금지):

```bash
curl -X POST http://127.0.0.1:8000/internal/haksapick/interpret \
  -H "Content-Type: application/json" \
  -H "X-HaksaPick-Internal-Token: $HAKSAPICK_CORE_INTERNAL_TOKEN" \
  -d '{"message":"현장실습 모집은 포함하고 국가장학금 신청 안내는 제외해줘","preference_version":0,"confirmed_preferences":{"conditions":[]},"trace_id":"dev-test-01"}'
```

**테스트는 Claude API 키가 필요 없습니다.** `tests/test_dialogue.py`는 Mock 의도 결과로 실제 LangGraph 분기를 검증하고 기본 Python 대체 실행도 같은 계약으로 검증합니다. `tests/test_api.py`는 내부 인증/실패 응답을 확인합니다.


## 개발용 Mock Core HTTP 서버 (이번 모듈)

**목적:** 실제 Claude 키나 비용 없이 Spring Backend의 **실제 HTTP 호출 형식**을 점검합니다.
기존 app.main:app은 실제 Claude 어댑터를 사용하고, 이번에 추가한 app.dev_mock:create_dev_app은 개발 전용입니다.
Mock은 언어모델이 아닙니다. 현장실습·장학금·인턴 등 한정된 시나리오만 고정 응답으로 처리합니다.

Windows PowerShell에서 core 폴더로 이동해 실행:

~~~powershell
cd core
$env:HAKSAPICK_ENABLE_DEV_MOCK = "1"
$env:HAKSAPICK_CORE_INTERNAL_TOKEN = "local-only-change-before-real-testing"
poetry install
poetry run uvicorn app.dev_mock:create_dev_app --factory --host 127.0.0.1 --port 8000
~~~

별도의 PowerShell 창에서 HTTP 호출을 확인:

~~~powershell
$body = @{
    message = "현장실습 모집은 포함하고 국가장학금 신청 안내는 제외해줘"
    preference_version = 0
    confirmed_preferences = @{ conditions = @() }
    recent_history = @()
    trace_id = "manual-local-1"
} | ConvertTo-Json -Depth 6

Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/internal/haksapick/interpret" -ContentType "application/json; charset=utf-8" -Headers @{ "X-HaksaPick-Internal-Token" = "local-only-change-before-real-testing" } -Body ([System.Text.Encoding]::UTF8.GetBytes($body))
~~~

응답은 decision, assistant_message, proposed_changes, clarification, trace_id 필드로 구성됩니다.
**proposal_id는 Core가 발급하지 않습니다.** Backend가 인증 사용자·확정 버전·변경안 소유권을 확인하고 생성합니다.
Core는 확정 조건을 저장하거나 승인하지 않습니다.

### 안전 경계

- HAKSAPICK_ENABLE_DEV_MOCK=1, HAKSAPICK_CORE_INTERNAL_TOKEN이 모두 없으면 서버를 시작하지 않습니다.
- 원격 클라이언트는 403으로 차단합니다. 반드시 127.0.0.1에 바인딩하고 운영 배포에 사용하지 마세요.
- 내부 토큰이 잘못되면 401, 요청 형식이 잘못되면 422입니다.
- 만료·사용자 소유권·DB 반영·중복 승인 방어는 **Spring Backend의 책임**입니다.
- 이 Demo는 실제 NLP 추출 정확도나 Claude API의 안정성을 입증하지 않습니다.
- ANTHROPIC_API_KEY와 HAKSAPICK_CLAUDE_MODEL 환경변수가 필요하지 않습니다.

### Mock Core 계약 테스트

~~~powershell
cd core
poetry run pytest tests/test_dev_mock.py -q
poetry run pytest tests -q
~~~

이 테스트는 FastAPI 경로, 내부 토큰, 루프백 제한, 구조화 JSON, ask/propose/no_change, 삭제 ID, 불법 입력 거절을 검증합니다.
ASGI TestClient 기반이며 Spring·Claude와 실제 네트워크를 사용하지 않습니다. Spring→Core 실전 통합은 다음 모듈에서 진행합니다.

## 다음 구현 경계

1. Backend의 사용자 인증·소유권·변경안 보관 및 승인 트랜잭션
2. 실제 Claude 구조화 출력 평가 및 프롬프트 안정성 테스트
3. A 공지와 개인화 추천 모듈 연동

`poetry.lock`은 의존성을 실제 해결할 수 있는 개발/CI 환경에서 생성하고 검토해 커밋해야 합니다. Lock 파일 생성 전에는 설치 버전이 완전히 고정됐다고 주장하지 않습니다.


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

실행 추적 및 출력 가드는 [LLM 채팅 방어 정책](../quality/LLM_CHAT_DEFENSE.md)을 참고합니다. 실제 모델 호출 테스트는 CI에 포함되지 않으며 계정 및 키가 필요한 수동 검증입니다.

### SDK 대체 경로 (선택)

기존 LangChain Anthropic 의존성에 포함된 Anthropic SDK를 직접 사용하는 비교/롤백 경로도 제공한다. 실행 전 `$env:HAKSAPICK_LOCAL_ADAPTER = "sdk"`로 설정하고, 기본 LangChain 경로로 돌아오려면 `Remove-Item Env:HAKSAPICK_LOCAL_ADAPTER -ErrorAction SilentlyContinue`를 실행한다. 자동 실패 재시도는 하지 않는다. 두 어댑터는 동일한 스키마, 출력 가드, 세션 예산을 사용한다. 실제 SDK 연결 역시 수동 검증 대상이다.

## LLM 대화 평가

합성 데이터셋, 독립 규칙 기반 Baseline, 정답 검토, Claude 비교 및 보고 명령은 [evaluation/README.md](evaluation/README.md)를 참조합니다. 운영 프롬프트는 변경하지 않으며 실제 유료 평가 결과 확인 후 개선 후보를 선택합니다.
