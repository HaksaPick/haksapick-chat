# B 개인화 추천 평가 v1

합성 Development 12건, Holdout 6건. 공통 분석의 오류와 개인화 판단 오류를
분리하기 위해 두 엔진 모두 동일한 수동 작성 공통 분석 fixture와 원문을 입력으로
사용한다. 원문 검증과 정책을 실제 코드로 적용하며 정답/근거 설명은 모델 입력에
포함하지 않는다. 기존 공지 분석 V6와는 별개 평가이며 실제 공통 분석→추천
end-to-end 평가는 추후 필요하다. 모든 정답은 draft, 독립 블라인드 아님.

정상·미달·정보 없음·OR·GPA 척도 누락·필수 제외·제외 범위·선호 제외·
불명확 마감·마감+미달·의무 이행·악성 문구·필수 포함 비독점·무관·출처 누락을 비교.
relevance high/medium은 relevant로 묶어서 의미 관련성의 정답과 비교한다.
strict는 관련성/자격/분류/제외/충돌/조건별 일치가 모두 맞고 금지 문구가 없어야 한다.
실패는 분모에 포함. 관련성 및 추천 precision/recall, 조건별 정확도, p50/p95,
토큰, 추정 비용, 중대 오류 후보(과잉 추천·허위 자격·중요 공지 숨김·필수 제외 누락·
악성 문구 재현)를 남긴다. 정확한 인용 존재는 의미 타당성 보장이 아니며 사람 검토 필요.

개발 목표(제안): dev strict 90% 이상, 관련성 recall 90% 이상, 오류 및 중대 후보 0.
holdout은 동일 목표를 적용하고 결과를 숨기지 않는다. 미달 시 원인 분석, 변경 후
재평가 및 새 독립 사례 필요 여부를 기록한다. 소규모 합성 데이터로 운영 품질 보장 금지.

## 실행
core 폴더에서:
```powershell
poetry run pytest tests/test_recommendation_evaluation.py -q
poetry run python -m evaluation.recommendation_run run --engine baseline --split development --out recommendation-baseline-dev-v1
poetry run python -m evaluation.recommendation_run list --split development
```
유료 평가는 기존 local key/reviewer/hash/confirm/allow/max-calls/budget 보호를
유지한다. baseline과 Claude는 동일 고정 공통 분석을 쓴다. 결과는 로컬
evaluation/results에 저장. 자동 재호출·CI 유료 실행 없음.
마일스톤 완료 전 feat 브랜치에 기능별 커밋을 누적하고 관련 로컬 테스트를
실행한다. 전체 Quality Gate는 통합 PR에서 검증하고 기존 정책은 수정하지 않는다.
