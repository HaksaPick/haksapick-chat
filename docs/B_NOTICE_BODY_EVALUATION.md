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
