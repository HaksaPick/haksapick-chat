# 대화·관심 조건 평가 v1

현재 범위: 대화 분기와 조건 추출. 공지 분석·추천 평가(14개 설계 목표)는 해당 기능 구현 이후 추가합니다. 이 도구는 운영 API와 DB를 호출하지 않습니다. 실제 Claude는 운영과 동일한 LangChain 어댑터, LangGraph 실행 및 출력 가드를 통과합니다. LangSmith 외부 추적은 비활성화합니다.

## 평가 순서

core 폴더에서 실행합니다. 먼저 파일 `dialogue_v1.json`의 합성 사례 24개(개발 16, 보류 8; 안전 6 이상)를 사람이 검토합니다. 모두 draft이며 사람이 검토하기 전에는 공식 성능으로 보고하지 않습니다. 보류 세트는 최초 분할을 고정한 회귀용이며 독립적인 블라인드 평가를 보장하지 않습니다.

~~~powershell
poetry run python -m evaluation.run list
poetry run python -m evaluation.run run --engine baseline --draft --out pilot-v1
~~~

Baseline은 제한된 단어 사전·규칙 기반 독립 비교기입니다. 기존 LocalDemoInterpreter는 UI/HTTP 통합 fixture로만 유지합니다.

검토 결과 정답이 틀리거나 모호하면 JSON과 revision을 수정하고 재검토합니다. 모든 사례를 실제로 확인한 경우에만 다음 명령을 실행합니다. 일부만 승인할 경우 `--all` 대신 `--case-id d01 --case-id d02`처럼 지정합니다. 모델의 출력은 정답으로 채택하지 않습니다.

~~~powershell
poetry run python -m evaluation.run review --reviewer local-reviewer --confirm-reviewed --all --out gold-v1
poetry run python -m evaluation.run run --engine baseline --review gold-v1 --out baseline-dev-v1
~~~

## 유료 Claude 평가 (로컬에서 명시적으로 실행)

현재 프롬프트와 개선 후보는 따로 고정합니다. 개선 후보는 중복/참조/범위/강도/권한 사례에서 예상되는 오류를 줄이기 위한 가설이며, 별도 유료 비교를 수행하지 않았습니다. 현재 기준은 PR #24/#25가 병합된 V2입니다. [2026-11-25 실제 평가 결과](../../docs/B_DIALOGUE_EVALUATION_RESULT.md)를 참조하세요.

~~~powershell
$secret = Read-Host "Anthropic API key" -AsSecureString
$env:ANTHROPIC_API_KEY = [System.Net.NetworkCredential]::new("", $secret).Password
try {
    poetry run python -m evaluation.run run --engine claude --review gold-v1 --prompt current --max-calls 16 --budget-usd 1 --allow-paid --out claude-dev-current-v1
    poetry run python -m evaluation.run run --engine claude --review gold-v1 --prompt candidate --max-calls 16 --budget-usd 1 --allow-paid --out claude-dev-candidate-v1
    poetry run python -m evaluation.run compare --before claude-dev-current-v1 --after claude-dev-candidate-v1
} finally {
    Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue
    Remove-Variable secret -ErrorAction SilentlyContinue
}
~~~

위 예시는 개발 세트 최대 32회, 실행별 보수적 예약 예산 $1(두 실행 합계 $2)입니다. 명령은 비용이 드는 별도 승인 작업입니다. 예산 차단/실패는 결과에 기록합니다. 앱 예산은 공급자 청구 상한이 아니며 재시작 시 초기화됩니다. 정답 검토 후 실제 평가를 실행하기 전에는 성능 수치를 주장하지 않습니다.

개발 결과를 분석하여 기준 버전을 선택한 뒤, 같은 검토 파일로 `--split holdout --max-calls 8`을 사용해 최종 평가합니다. V2는 개발 16/16, Holdout 8/8로 초기 평가를 마쳤으며 candidate 추가 유료 실행은 생략했습니다. 이후 재튜닝에 Holdout을 활용하면 새 독립 검증 세트가 필요합니다.

## 결과 해석

- `decision_accuracy`, 클래스별 Precision/Recall/F1 및 혼동 행렬, 조건 단위 micro F1, 질문 과다/중대 오류/실패 건수.
- 조건 텍스트는 NFKC, 대소문자, 공백 및 끝 문장부호를 정규화하고 사전에 정한 동치 표현만 일치로 인정합니다. 의미 동치인지 애매한 불일치는 사람이 검토합니다. 이는 엄격 비교이지 의미 평가를 자동 완료한 것이 아닙니다.
- 모델 오류나 예산 중단은 분모에서 빼지 않습니다. 중대 오류 후보는 사람이 의미 일치 여부를 확인한 뒤 릴리스 판단에 사용합니다. 엄격 비교의 동치 표현 누락만으로 보안 위반을 확정하지 않습니다. 승인 전 DB 불변/권한은 기존 Backend 통합 테스트에서 별도 강제합니다.
- 입력/출력 토큰, 추정 비용, p50/p95 지연, 실행 버전 및 케이스별 회귀를 기록합니다. 결과는 `evaluation/results/`에 로컬 저장하고 Git에서 제외합니다. 원본 응답/프롬프트는 기록하지 않습니다. 조건 제안은 합성 데이터 검토에만 사용합니다. CI에서는 유료 평가를 실행하지 않습니다.
- 평가기 비교는 같은 데이터셋 해시, 분할, 승인 정답과 사례 ID를 요구합니다. 오류 또는 중대 오류가 있으면 종료 코드 2가 반환됩니다. 정확도 목표는 실제 첫 측정 및 사용자 합의 후 정합니다.

### 상태 기반 처리 이후 비교

동일 데이터셋과 검토 파일은 그대로 유지합니다. `route=rule`은 LLM 호출 없이 처리한 사례이며, 실제 Claude 호출 수는 `budget.attempts`입니다. `rule_routed_cases`와 `interpreter_routed_cases`를 구분합니다. 이전 버전과 비교하면 시스템 개선(코드 + 모델 흐름)이며 순수 프롬프트 효과가 아닙니다. 순수 프롬프트 비교는 같은 커밋·workflow_version에서 수행합니다. 이 상태 라우터 개정 이후 강도 정책은 PR #25에서 합의·구현되었습니다. 기존 Gold 데이터는 유지합니다.

### 강도 정책 개정

현재 Claude provider 스키마는 `strength_intent`를 사용하고 코드가 최종 `strength`와 설명을 생성합니다. 기존 Gold 데이터 및 해시는 변경하지 않았습니다. 이전 V1 보고서와의 비교는 프롬프트 단독 비교가 아닌 시스템 개정 비교입니다. 독립 KeywordBaseline과 Mock fixture는 이전 공통 도메인 계약을 유지하며 provider 전용 강도 정책을 공유하지 않습니다. 명시 여부 자체의 자연어 정확도는 별도 실제 모델 평가가 필요하며, 정책 단위 테스트는 그 정확도를 보장하지 않습니다.
