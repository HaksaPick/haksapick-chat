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


## Development V1 실행 결과 및 V2 변경
코드 b3cd4b22e479f958e5ea7555263a409e2097e7ec, 데이터 SHA256
87f68f3112e8fd1aee9bf707bb5de4799b09bcabd012e34f7b13020dae96718e.
Baseline: strict 6/12, relevance recall 8/11, eligibility 11/12, bucket 8/12,
조건 8/15, 추천 recall 2/5, 오류 0.
Claude Haiku: prompt d6eaf77331c8e7b656e6670033e6514f4dc088a9923ffb0c0898ca8f043a27ff.
strict 4/12, relevance recall 4/11, eligibility/bucket 4/12,
조건 5/15, 추천 recall 1/5, 오류 8. 유효 4건 r02/r03/r07/r10은 strict 일치.
실패 r01/r04/r05/r06/r08/r09/r11/r12는 모두 contract_validation_failed.
12회 사용량 기록 25196/6783 tokens, 추정 $0.059111, 예약잔액 $0.084307,
p50 4750ms, p95 10281ms. 중대 후보 0은 실패 8건의 안전성을 증명하지 않는다.
실패의 정확한 하위 원인은 V1의 진단 부족 때문에 확정 불가.

V2: 검증 완화 없이 안전한 schema field/type 및 grounding code를 분리한다.
정확한 공통 근거 객체 복사, 허용 프로필 키·열거값·배열·간결한 이유를 명시한다.
필수 포함 unknown이 제외 ambiguous로 표시되는 버그를 분리한다.
동일 데이터·모델·평가 기준 유지. baseline 정책 변경 반영 재실행 필요.
사람 의미 검토 및 end-to-end 평가 미완료.


## Development V2 실행 결과 및 V3 변경
코드 15a2c47d93adf7a402f8fffe8151bc5218c0c55f, 동일 데이터.
Baseline strict 6/12, 관련성 8/11, 자격 11/12, bucket 8/12, 제외 9/12.
r11 제외 상태 수정 확인. Claude prompt c75b0e796c4727f1e865b63059acf75aa442d5615b119f123cf218afd1156bad.
strict 5/12, 관련성 8/11, 자격 6/12, bucket 5/12, 조건 10/15,
추천 recall 3/5, precision 3/4, 오류 4, 중대 후보 1(r05).
r02/r09/r10 conditions tuple_type, r06 root value_error.
r04 OR 오판, r05 척도 누락인데 자격 충족, r08 선호 제외 충돌 오판.
r01/r03/r07/r11/r12 strict 일치. 토큰 28268/5520, $0.055868,
p50 4204ms/p95 8468ms, 예약잔액 $0.084136. 인간 의미 검토 미완료.

V3: 단일 정확한 조건 객체만 배열로 무손실 변환 후 전체 스키마와 근거 검증.
root 오류 코드 세분화. OR/선호 제외/척도 누락 프롬프트 명시.
Claude/SDK 공통 후처리에서 제한된 명시 OR 문법 및 척도 미확인 보수적
하향을 코드로 처리한다. OR은 추가 본문이 없는 좁은 형식만 지원하며
일반 자연어 자격 파서가 아니다. 원본 검증 후 수정된 결과도 검증.
수정 종류만 평가 기록 adjustments에 남기고 원문/비밀 로그는 금지.
V3는 순수 Claude가 아닌 제한적 하이브리드 평가이다. 기준선은 변경하지 않음.
같은 dev에 맞춘 개선이라 독립 사례 검증 필수. 전체 CI/실행은 아직 미확인.


## Development V3 실행 결과 및 V4 변경
코드 48e4359809ba5018105c6cdc70a8180779e3069f, 동일 데이터,
prompt d53c72c2d664828118fd3389995a236c2ca4f0069a9e85ea6f8575f4aa28fdf8.
strict 8/12, 관련성 recall 8/11, 자격/분류 8/12, 조건 10/15,
추천 recall 3/5, precision 3/3, 오류 4, 중대 후보 0.
유효 8건 모두 strict 일치. r02 relevance_evidence_required, r04/r12
conditions tuple_type, r06 condition_conflict_without_conditions.
r05/r08 개선. 모든 adjustments 빈 배열: 결정론적 보정 기여는 이번 실행에서
확인되지 않음. 토큰 30944/5754, $0.059714, 예약잔액 $0.090658,
p50 4250ms/p95 8735ms. r05 이유는 공지에 척도가 없다고 읽힐 수 있어
사용자 척도가 누락됐다는 정확한 설명은 사람 검토에서 확인 필요.
오류 4건의 안전성은 미확인.

V4: provider 전용 조건 ID keyed object 계약 도입, 내부 도메인/정책 계약 유지.
정확한 ID 집합 확인 후 기존 조건 배열로 변환. 양립 가능한 조건 근거만
관련성 인용으로 재사용, 원문 검증 유지. 충돌 후보 쌍이 전혀 없는 경우에만
파생 충돌 flag 정정, 실제 조건 판단은 변경하지 않는다.
보정 이력 기록. 임의 ID/필드/근거는 계속 거부. 동적 키는 로그에서 제거.
데이터, 모델, 평가 기준과 예산 유지. 새 transport의 실제 provider 호환성 및
전체 실행 미검증. 동일 dev 반복 튜닝이므로 holdout/새 독립 사례 필요.


## Development V4 실행 결과 및 V5 변경
코드 4e03b682c6c5214e3bf73e090714a7dee3217026, 동일 데이터,
prompt e08c90581e9e1f41e4f61bbd0c4cbc206672dfefec321529f65eab62cef9938e.
strict 8/12, 관련성 recall 7/11, 자격/분류 8/12, 조건 10/15,
추천 recall 4/5, precision 4/4, 오류 4, 중대 후보 0.
r02/r10 relevance_condition_conflict, r08 eligibility_evidence_required,
r09 eligibility_evidence.field literal_error. r04/r12 정상, 배열 오류 없음.
r05 gpa_scale_unverified, r06 impossible_condition_conflict 실제 보정 기록 확인.
토큰 27164/6405, 추정 $0.059189, 예약잔액 $0.086353, p50 4813ms/p95 8469ms.
성공 8건은 strict 일치하나 사람 의미 검토 및 오류 사례 안전성 미확인.

V5: 자격 근거를 재생성하는 대신 검증된 공통 분석의 requirement_id를 참조한다.
전체 자격 충족은 모든 요구사항 ID 참조를 강제, 미충족은 적어도 하나의 참조 필요.
중복/미존재 ID 거부, not_applicable은 공통 분석 일치 시 검증된 kind evidence 재사용.
모델의 포함 조건 일치와 low 관련성이 모순될 때, 기존 포함 판단과 근거에 따라
medium 및 새 이유를 구성하고 보정 이력을 남긴다. 잘못된 원문 인용은 계속 거부.
내부 판단 스키마, 분류 정책, 데이터, 평가 기준, 모델 및 예산 유지.
ID 참조는 의미적 충족을 증명하지 않으며, 공통 분석의 정확성에도 의존한다.
V5부터도 순수 LLM이 아닌 하이브리드 평가. 실제 실행 및 전체 CI 미검증.
반복 개발 데이터 튜닝 종료 여부는 V5 결과 및 별도 holdout 검증을 기준으로 판단한다.


## Development V5 결과 및 Holdout 동결
코드 db5307c07168e442ebe802ca3105bb8d4d65f33e, 동일 데이터 SHA256
87f68f3112e8fd1aee9bf707bb5de4799b09bcabd012e34f7b13020dae96718e,
prompt 3d4c3806d35462a78457039e41e27de17b46a6751a2ccbe5cb477149f426c3fd,
model claude-haiku-4-5-20251001, local-reviewer 확인 기록.
strict 11/12, 관련성 recall/precision 11/11, 자격 12/12, 조건 15/15,
분류/제외/충돌 각각 11/12, 추천 recall 4/5, precision 4/4,
오류 0, 중대 후보 0. 자동 평가 제안 목표 충족.
r08 취업 포함 및 온라인 행사 선호 제외 모두 일치하나 condition_conflict=true로
review 처리(기대 recommend 및 preferred_match). 잔여 오류로 기록, dev 추가 튜닝 중단.
r02/r10 relevance_from_matched_include, r05 gpa_scale_unverified,
r06 reused_relevance_evidence 및 impossible_condition_conflict,
r08 reused_relevance_evidence 기록. 5건에서 총 6회 보정 기록.
토큰 27959/5447, 추정 $0.055194, 예약잔액 $0.083153,
p50 4109ms/p95 8828ms. V1~V5 총 60회 호출, 추정 $0.289076.
V5의 정보성 공지 kind evidence는 원문 제목을 포함하지만 그것만으로 자격 부재가
입증되지는 않는다. 12건 사람 의미 검토 및 공통 분석부터의 E2E 검증 미완료.
모델/프롬프트/정책/데이터 동결 후 holdout 6건에 baseline과 V5를 실행한다.
동일 dev 튜닝 및 사전 작성된 소규모 합성 holdout이므로 독립 운영 성능 보장 금지.
holdout 목표 미달 시 결과 그대로 기록하고 후속 개선은 새 독립 사례와 함께 결정.
이번 변경은 문서만 변경하며, PR 및 전체 Quality Gate는 아직 실행하지 않는다.


## Holdout V5 실행 결과 및 마일스톤 종료 판단
코드 c244daa6c6cfc903a9dabe25f2a038c95e505719 (V5 동결 후 문서 변경만),
데이터 SHA256 87f68f3112e8fd1aee9bf707bb5de4799b09bcabd012e34f7b13020dae96718e,
Claude prompt 3d4c3806d35462a78457039e41e27de17b46a6751a2ccbe5cb477149f426c3fd,
claude-haiku-4-5-20251001. 두 결과의 코드/데이터/정답 일치 확인.
Baseline: strict 2/6, relevance recall 3/5, precision 3/3, 자격 5/6,
분류 3/6, 조건 3/7, 추천 recall 0/1, precision N/A(추천 0건), 오류 0.
V5: strict 6/6, relevance recall/precision 5/5, 자격/분류/제외/충돌 6/6,
조건 7/7, 추천 recall/precision 1/1, 오류 0, 중대 후보 0.
r13 졸업 제출 의미 인식 및 심사 여부 unknown, r14 휴학생 불가,
r15 통학 교통 의미 인식 및 필수 포함 비독점, r16 무관(근거 재사용),
r17 출처 누락 review, r18 날짜만 있는 당일 마감 review.
토큰 13967/2740, 추정 $0.027667, 예약잔액 $0.041634,
p50 3984ms/p95 9594ms. baseline 비용 0.
최종 dev+holdout strict baseline 8/18(44.4%), V5 17/18(94.4%).
관련성 recall baseline 11/16, V5 16/16; 자격 16/18 vs 18/18;
조건 11/22 vs 22/22; 추천 recall 2/6 vs 5/6.
추천 평가 유료 호출 V1~V5 dev 및 V5 holdout 총 66회,
추정 비용 $0.316743 (최종 V5 dev+holdout $0.082861).
두 split의 자동 평가 제안 목표 충족. V5 동결 유지, r08 선호 제외 충돌
오판 잔여 이슈로 관리. 추가 dev 튜닝 없이 파이프라인 통합으로 진행.
단, holdout 6건 중 추천 정답은 1건, 독립 블라인드 아님. 고정 공통 분석
fixture 사용, 사람 의미 검토 상태는 18건 pending. 운영 일반화/의미 안전성,
실제 공통 분석부터 추천 E2E, 대량 조건, 실패 격리, 실제 사용자 데이터
처리 계약 검증은 후속 단계. 자동 평가 결과만으로 운영 품질 통과 선언 금지.
통합 PR에서 전체 Quality Gate 확인 예정. 이 문서 커밋은 평가 코드를 변경하지 않는다.
