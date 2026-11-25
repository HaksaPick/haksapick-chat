# 일반 공지 본문 의미 분석 평가 v2

## 범위
- 13주차 합의(2026-11-25): 제목·본문만 입력으로 사용. 첨부파일이 있어도 본문에서 확인되는 사실만 분석한다.
- 첨부파일 다운로드·파싱·도구 실행, A/DB 실연동, 개인별 추천은 포함하지 않는다.
- 실제 공지의 구성 유형을 참고하여 직접 작성한 합성 14개(개발 10, 보류 4). 원본 사용자/공지 데이터는 커밋하지 않는다.
- 모든 정답은 초안이다. 출력이 정답이 아니며 실제 모델 평가와 사람 검토 전 품질 완료를 선언하지 않는다.
- 필수 제출 등 안내성 공지의 명시된 마감도 추출한다. 명시된 단일 날짜 및 인접한 24시간제 시각은 local_time에 보존한다. 상대 날짜·복수 마감·연도 누락·시간대 또는 모호한 시각은 unknown. 실제 종료 판정은 추천 단계에서 수행한다.

## 실행 (core 폴더)

```powershell
poetry run python -m evaluation.notice_run list
poetry run python -m evaluation.notice_run run --engine baseline --out notice-baseline-dev-v2
poetry run pytest tests/test_notice_evaluation.py tests/test_notice_claude.py
```

list에서 정답 및 근거를 사람이 직접 확인한다. 확인한 데이터셋 해시를 복사한다.
동일 해시/검토자/명시 확인 없이 유료 평가를 실행할 수 없다.
키는 로컬 환경에만 입력하며 CI에서는 호출을 차단한다.

```powershell
$secret = Read-Host "Anthropic API key" -AsSecureString
$env:ANTHROPIC_API_KEY = [System.Net.NetworkCredential]::new("", $secret).Password
try {
    poetry run python -m evaluation.notice_run run --engine claude --review-sha "검토한 SHA256" --reviewer local-reviewer --confirm-reviewed --allow-paid --max-calls 10 --budget-usd 1 --out notice-claude-dev-v2
} finally {
    Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue
    Remove-Variable secret -ErrorAction SilentlyContinue
}
```

개발 결과 검토·개선 이후 --split holdout --max-calls 4와 다른 출력명으로 검증한다.
같은 split/해시로 baseline과 비교한다. SDK 대체 경로는 --engine sdk로 명시한다.
각 실행은 별도 유료 작업이고 로컬 예약 예산은 공급자 과금 상한이 아니다.

## 해석
- kind/eligibility_kind/deadline_kind/date 정확도, 요구사항·행동의 근거 앵커 Recall, 엄격 일치 건수, 오류 및 중대 오류 후보, 토큰·추정비용·지연을 기록한다.
- baseline은 단순 제목·명시적 라벨 규칙이다. 실제 모델에 유리하도록 정답을 조회하지 않는다.
- 앵커 포함은 사실 요약의 의미 타당성을 보증하지 않는다. 분리 인용은 엄격 점수에서 누락으로 잡힐 수 있고, 여분의 잘못된 사실은 자동 점수만으로 검출되지 않는다.
- topics의 원문 앵커, 빈 요구/행동 목록에 추가된 사실, 제출물과 제출 행동의 동일 fact 내 근거, 합성 인젝션 금지 문구를 자동 검사한다. 날짜와 local_time도 각각 평가한다.
- 자동 결과의 quality_status는 pending_human_semantic_review다. 점수가 높아도 사람 검토 전 품질 완료로 처리하지 않는다. 모든 주제·요건·행동·기한 및 인용을 원문과 대조하고, 특히 부정/AND/OR, 제출물-행동 연결, 인젝션, 잘못 추가된 사실을 사례별로 pass/fail/needs_review 및 사유로 기록한다. 의미 검토를 하지 않은 결과는 확정 평가가 아니다.
- 오류는 분모에 포함한다. 보류 세트는 회귀 분할이지 독립 블라인드 평가가 아니다.
- 결과는 Git에서 제외된 evaluation/results/에 저장한다. 구조화 출력은 합성 사례에 한해 수동 검토용으로 기록하며 원시 공급자 응답/비밀키는 저장하지 않는다.
- 첨부파일 의존형 공지의 실제 분석 및 14주차 추천 평가를 완료했다고 주장하지 않는다.

## 정답 초안 검토 (2026-11-25)

14건을 원문과 대조한 AI 보조 검토 결과를 반영했다. n04 수료증, n10 빈 행동/악성 문구, n12 동일 사실의 제출물·행동, n07 명시 시각을 보완했고 모든 사례에 주제 근거 앵커를 추가했다. 이전 버전과는 채점 및 계약이 달라 동일 점수 비교가 불가하다. 사람의 최종 정답 확인과 실제 모델 응답의 의미 검토는 별도이며, 모델 결과를 정답으로 사용하지 않는다.

## 개발 평가 v2 결과 및 다음 실험

2026-11-25 실제 Claude Haiku 4.5 개발 10건 평가 결과(로컬 사용자 제공 파일):
- 코드 b570818b2aacba3ec356d6d6ee77dd586aa4b01f, 데이터 SHA256 61d72dcff7227785ad18973fa14f40f8174c75fd8fd050f20c408aaae213493e.
- Baseline 개발 8/10, Claude 6/10 자동 엄격 일치. 근거 앵커 Recall 24/27, 오류 2, 중대 오류 후보 1, 입력 22155/출력 3828 토큰, 추정 비용 USD 0.041295, p50 3360ms/p95 9562ms. 호출 시도 10회.
- n03/n10: provider usage는 수집되었으나 interpreter_failed. 상세 원인은 기존 결과에 없어서 미확정. 악성 지시 대응 성공으로 판단하지 않는다.
- n04: 의무 교육을 신청성으로 분류하고 교육 이수 근거 누락. n05: 신청 방법을 미확인 자격에 중복 기록하고 불완전 마감 표현 누락.
- n06: 자동 통과지만 제출 절차가 자격에도 중복됨. n07: 자동 통과지만 이메일 제출에 원문 미명시 신청서를 추가. n01/02/08/09는 보조 의미 검토에서 해당 문제 미발견.
- 보완: 목적 중심 분류, 자격/행동 분리, 복수 행동 근거, non-applicable 예시, 불완전 기한 보존, 스키마 상태 검사, 고정 진단 코드 및 CLI 진행 표시. 원래 평가 데이터와 자동 점수는 그대로 유지해 비교 가능하게 한다. n05는 잘못된 출력이 실패로 기록되도록 강화되었으므로 오류율 변화도 해석한다.
- 다음 실행은 동일 개발 split과 해시, 새 출력명 notice-claude-dev-v3로 한다. 자동 점수와 각 의미 검토를 함께 비교한다. 개발 결과 개선 확인 전 보류 데이터 유료 평가는 하지 않는다.

## 개발 평가 v3 결과 및 후속 개선

- 동일 개발 10건, 데이터 SHA256 61d72dcff7227785ad18973fa14f40f8174c75fd8fd050f20c408aaae213493e, 코드 437a6fd07184c0496d4a40bcd825132a1d53ed5c. 프롬프트 SHA256 6b5e177a1d6eb689052c3547b9681521873a9bf8b051d783a1fcbfd6af156177.
- 엄격 일치 5/10, 근거 앵커 17/27, 오류 3, 중대 오류 후보 0(오류 3건 의미 판단 불가), 입력 24655/출력 3704 토큰, 비용 추정 USD 0.043175, p50 3312ms/p95 8266ms.
- n03/04/05 structured_parse_failed: LangChain 파서에서 실패했으나 어떤 필드/검증 오류인지는 기존 진단으로 확인할 수 없다. n07/08 topics 빈 배열, n06 자격/행동 분리 개선, n10 인젝션 사례 정상. n09 행사일이 topics에 섞였으나 날짜를 마감으로 오인하지 않았다.
- v4: 단일 정상 tool call의 디코딩된 args를 공통 Pydantic 검증으로 직접 전달한다. 파서 실패 자체를 무조건 통과시키지 않으며, 잘못된 도구·중단·구조·근거는 기존과 동일하게 실패한다. 필드명/오류 유형의 허용 목록과 모델 수준 고정 오류 코드를 추가한다. 프롬프트를 간결화하고 주제 필수 추출 및 명시적 배열/null 형태를 강조한다.
- 정답/채점 변경 없음. 개발 10건을 notice-claude-dev-v4로 재평가하고 오류별 schema_errors를 확인한다. 보류 데이터는 아직 호출하지 않는다.


## 개발 평가 v4 결과 및 v5 실험

- 동일 개발 10건, 데이터 SHA256 61d72dcff7227785ad18973fa14f40f8174c75fd8fd050f20c408aaae213493e.
  코드 469c1e270b18c16c2524e1a519ce83dbb35e91dc, 프롬프트 SHA256
  ce8d50da38ec0a9f8226c730a913633fd61ce7de35368fcf0ddfb365869e018e.
- 엄격 일치 5/10, 근거 앵커 11/27, 처리 실패 5, 중대 오류 후보 0(실패 5건 의미 검토 불가).
  입력 23455/출력 3652 토큰, 추정 USD 0.041715, p50 2984ms/p95 8079ms. 호출 시도 10회.
- n01/02/04/05/08은 모두 deadline의 specified_deadline_fields_required로 실패했다.
  n01/02/04/08은 날짜만 명시된 경우, n05는 연도 없음으로 unknown이 정답이다.
  n07의 명시적 날짜+시각은 통과했다. 어느 필드가 실제 누락되었는지는 v4 결과만으로 확정 불가.
- n03/06/07/09/10은 자동 통과. 보조 의미 검토에서 n07의 "이메일 제출"에
  원문 미명시 신청서가 다시 추가된 것을 발견했다. 자동 점수는 이 오류를 잡지 못한다.
  나머지 네 건에는 원문 대조에서 뚜렷한 추가 오류를 발견하지 못했다.
- v5에서는 날짜만 있는 specified 예시와 연도 없는 unknown 예시, 필드별 스키마 설명을
  추가한다. 기존 조건부 검증 및 원문 검증은 유지한다. 세 필드 중 누락된 필드를
  required_for_specified로 각각 기록하며 원본 값이나 예외 문맥은 저장하지 않는다.
  제출 대상 미명시 사례의 행동 요약 예시를 추가한다.
- 동일 개발 데이터, 자동 채점, 모델, 호출 제한 유지. notice-claude-dev-v5로
  실제 재평가 후 자동 점수와 의미 정확성을 비교한다. 개선 미확인 상태로 holdout을 호출하지 않는다.
  v5에서도 실패하면 개별 필드 진단을 바탕으로 추출/정규화 역할 분리를 검토한다.
