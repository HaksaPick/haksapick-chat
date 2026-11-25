# B 후보 검색 고도화 — WBS 50

기존 계획: 메타데이터 필터 → 키워드 baseline → BM25 비교 → 임베딩 비교 →
Hybrid Search 비교 → 성능 평가·선정. 기존 추천 엔진 V5 및 파이프라인은 유지한다.
이 브랜치는 비교 실험을 누적하고 최종 마일스톤에서 통합 PR을 생성한다.

## 1. 메타데이터 필터 개발 초안

학교 ID, 게시판 ID, 게시일 범위를 명시한 내부 Scope만 사용한다.
A/DB의 실제 컬럼 및 권한 계약은 미확정이다. 학교·게시판 값은 공지 본문에서
추론하지 않으며 신뢰된 수집 어댑터가 제공할 값이다.
게시일 범위는 KST 날짜, 양 끝 포함. timezone 없는 datetime과 미제공 메타데이터는
unknown으로 기록하며 관련성 손실 방지를 위해 유지한다. 명시적인 불일치만
제외하고 이유를 반환한다. 이 필터는 권한 검사가 아니며 Backend가 먼저
사용자에게 허용된 코퍼스를 제공해야 한다. unknown을 권한 부여로 사용하지 않는다.
공지 자격, 마감, 제외 키워드로 후보를 삭제하지 않는다.
기존 합성 14건은 모두 같은 게시일이고 학교/게시판 값이 없으므로
필터 동작은 별도 합성 경계 테스트로 검증한다. 실제 데이터 연동·누락 평가는 잔여.

## 2. BM25 비교

순수 Python 역색인(postings), 표준 BM25 IDF 및 문서 길이 정규화.
k1=1.2, b=0.75 고정. title+content, Unicode NFKC/casefold.
word(문자/숫자 단어), char_bigram(단어 내부 2글자, 한 글자는 그대로) 두 방식.
별도 한국어 형태소 분석기나 동의어 사전은 이번 비교에 넣지 않는다.
각 include 조건을 독립 query로 평가하고 최대 BM25 점수로 순위를 정한다.
강도/제외 판단은 기존 개인화 추천 단계에 남긴다. 동점은 notice_id 정렬.
0점도 모두 보존하며 Top-K와 양수만 선택하는 정책은 오프라인 비교용이다.
메모리 인덱스 내부 실험 한도 5000건 및 원문 2M 문자, 변경 시 재생성.
운영용 영속 인덱스, 증분 갱신, 후보 선별 정책은 후속 결정한다.

기존 후보 데이터 SHA와 코퍼스는 수정하지 않는다. 같은 10개 관심 조건 사례,
14개 공지, 관련 쌍 11개로 키워드와 두 BM25 토큰화를 비교.
Recall@3/5/10, Precision@K, binary nDCG@K, 양수 후보만 선택 시 누락,
원래/역순, 인덱스 생성 시간 및 query p50/p95를 기록한다.
작은 합성 draft이며 일반화, 대규모 성능, 사람 정답 검토는 별도 필요.
새 라이브러리나 유료 API 없음.

core 폴더:
```powershell
poetry run pytest tests/test_notice_candidates.py tests/test_candidate_evaluation.py tests/test_retrieval.py -q
poetry run python -m evaluation.retrieval_run --out retrieval-bm25-v1
```
현재 신규 구현·테스트 실행 대기. 결과 비교 후 임베딩 및 Hybrid 실험으로 진행.
운영 파이프라인 후보 제거를 아직 활성화하지 않는다. 기존 CI 설정 유지.


## 3. BM25 V1 실행 결과 (2026-11-26)
코드 7e8910e940383c03095424f6cee31abb0732f4f6.
데이터 SHA256 634b46c9e8ab985bbc4d5128346a1fc1af1339b8d7d0426a181bc4302b191ce3.
코퍼스 SHA256 61d72dcff7227785ad18973fa14f40f8174c75fd8fd050f20c408aaae213493e.
기존 데이터·코퍼스 및 10개 사용자 조건/14개 공지/11개 관련 쌍 유지.

| 방식 | Recall@3 | Recall@5 | Recall@10 | Precision@3 | nDCG@3 (원순서) | 양수 후보 hits/selected |
|---|---:|---:|---:|---:|---:|---:|
| 키워드 | 8/11 | 9/11 | 9/11 | 8/30 | .6631 | 7/7 |
| BM25 word | 10/11 | 10/11 | 10/11 | 10/30 | .8262 | 9/14 |
| BM25 char_bigram | 11/11 | 11/11 | 11/11 | 11/30 | 1.0000 | 11/24 |

원래/역순에서 BM25 두 방식의 순위가 모두 동일하다. 키워드 동점 순위는
입력 순서에 의존한다. word 양수 후보에서 c02/n02 장학생, c08/n11 봉사
두 건 누락. c02의 word Top3 적중은 0점 ID 동점에 따른 우연한 적중이다.
char_bigram은 관련 쌍 모두 최상위로 검색하나, c03에서 관련 1건 중
양수 후보 7건, c05에서도 1/7이므로 불필요 후보가 발생한다.
양수 후보 24/140으로 후보 수 82.9% 감소(LLM 호출 실측 아님).
원순서 query p50/p95(ms): keyword .1047/.1702, word .0344/.0545,
char_bigram .0383/.0908. index build .5106/.4591ms(word/bigram).
14건 단일 로컬 실행으로 대규모 처리 시간 및 운영 recall 보장 불가.
정답 draft, 사람 검토 pending. metadata 테스트 실행 결과 전문 미확인.
BM25 char_bigram을 후속 임베딩·Hybrid 비교의 우선 lexical 후보로 유지하되
최종 방식 선정 및 운영 후보 축소는 아직 하지 않는다.


## 4. 사용자 결정: 별도 임베딩 모델 도입 보류 (2026-11-26)

제출·배포 환경 제약으로 별도 임베딩 모델 및 벡터 DB 도입을 보류한다.
Embedding 검색 및 이를 결합한 Hybrid Search 비교도 이번 제출 범위에서는
보류 항목으로 추적한다(삭제하거나 완료 처리하지 않음).
기존 Claude를 활용한 Query Expansion + BM25를 대안으로 비교한다.
실제 학사 공지 기반의 독립 평가셋을 먼저 마련하고 키워드, word/char_bigram
BM25, 사전 기반 동의어 확장, Claude Query Expansion, 필요시 TF-IDF를
비교한다. 최종 방식은 검색 누락, 후보 수, 지연, 비용, 운영 복잡성으로 선정한다.
확장어는 확정 사용자 조건을 수정하지 않는 파생 검색 정보로 관리한다.
관심 조건 확정·변경 시 생성하고 버전/모델/프롬프트 기준 재사용하는 방식은
제안이며 실제 저장 계약은 팀 협의 대상이다.

후속 확장 설계 메모: 검색 모듈에 공통 입출력 계약을 두어 동일한 승인 조건과
허용 코퍼스에 대해 BM25, 확장 BM25, dense retrieval 및 Hybrid를 비교·교체할
수 있게 설계한다. 원본 notice ID/버전, 순위, 검색 방식 및 진단을 반환하고
기존 Claude 개인화 판단·정책 및 원문 근거 계약을 유지한다.
BM25와 dense 점수는 직접 호환되지 않으므로 전략별 인덱스 및 후보 정책을
검증하고, 임베딩 도입 시 별도 인덱스 생성·갱신·회귀 평가가 필요하다.
공통 검색 인터페이스 및 전환 기능은 아직 구현하지 않았다.
이번 변경은 결정 기록만이며 코드·의존성·PRD·기존 파이프라인 변경 없음.


## 5. 실제 공개 공지 발췌 평가셋 v1

2026-11-26 기준 충남대 지질환경과학과 및 대표 일반 공지의 연속 게시물을
확인했다. 2026-10-27~11-24 공지 21건의 제목·짧은 실제 원문 발췌·URL·게시일·
내부 게시판 ID를 보관한다. 동일 공지 1건 및 이미지/첨부 전용 4건은 제외
사유를 기록한다. 전문 재배포, 연락처, 개인정보, 첨부 파일은 포함하지 않는다.
검색 결과를 보고 골라 넣은 코퍼스가 아닌 게시판 연속 구간이다.
단, 짧은 발췌 선정에는 작성자 편향이 있을 수 있고 첨부 전용 제외 편향도 있다.
**전체 원문 실데이터 성능 평가가 아닌 실제 공개 공지 발췌 파일럿**이다.
추후 A의 허용 원문 export에 대해서 별도 코퍼스 및 정답을 검토해야 한다.

15개 질의: development 8개, holdout 7개, 직접 일치/표현 차이/의미 유사/
다수 관심 조건/유사하지만 무관/무관 질의를 포함한다.
정답은 제목·발췌에서 판단 가능한 관련성 초안이며 최종 자격·마감 판단이 아니다.
사람 검토 필요; 작성자가 전체 데이터를 본 상태로 진정한 blind holdout은 아니다.
holdout 질의는 검색어 확장 사전/프롬프트 선택이나 튜닝에 사용하지 않는다.
기존 합성 평가셋 유지. 기존 compare에 정답 0건을 지원한다.
정답 0건 Recall/nDCG null, macro nDCG 제외, precision 및 후보 수에 포함,
별도로 no-match 빈 결과 성공 수 및 불필요 후보 수 기록.
고정 Top-K에서 무관 질의에 후보가 강제로 선택되는 문제를 양수 방식과 비교한다.

core 폴더:
```powershell
poetry run pytest tests/test_notice_candidates.py tests/test_candidate_evaluation.py tests/test_retrieval.py tests/test_retrieval_public.py -q
poetry run python -m evaluation.retrieval_public_run --split development --out retrieval-public-dev-v1
```
holdout은 검색 전략 및 파라미터 고정 후 실행한다.
운영 선택/Claude 호출 없음. 사람 검토 및 실행 결과 대기.


### v1 평가기 오류 수정

사용자 로컬 실행(033e111): 26 passed, 1 failed. 메타데이터 및 기존 검색
단위 테스트는 통과. 실패는 양수 후보가 비어 있고 정답이 존재할 때 nDCG가
null로 계산되어 macro 평균에서 제외되는 오류였다. 정답 존재/검색 결과 없음은
0점, 정답 없음은 null로 구분한다. 단순 테스트 완화가 아닌 지표 계산 수정이며
두 상황을 함께 평가하는 회귀 테스트를 추가한다. 수정 후 재실행 대기.


## 6. 실제 공개 공지 발췌 Development v1 결과

코드 bc6930e3d2fc8ad45bb880f5ce43df9b5686774a,
데이터 SHA256 3d39f9e007e3d867b06068a0d8ca63097334b80843e7d3bfdd2b2c36a2bf6546.
21건 × 8개 질의 = 168쌍, 관련 정답 22쌍, 무관 질의 1개.

| 방식 | Recall@3 | Recall@5 | Recall@10 | 양수 후보 hits/selected | 양수 nDCG |
|---|---:|---:|---:|---:|---:|
| keyword | 8/22 | 11/22 | 14/22 | 6/6 | .2857 |
| BM25 word | 11/22 | 13/22 | 14/22 | 14/25 | .8790 |
| BM25 char_bigram | 11/22 | 13/22 | 21/22 | 21/53 | .9088 |

BM25 char_bigram 양수 후보 recall 95.5%, precision 39.6%, 168→53
(68.5% 후보 감소, LLM 비용 실측 아님). q05 연구실 경험에서 cnu-geo-1252
드림꾸러미 1건 누락, q07 셔틀버스 무관 질의에서 계절학기 공지 1건 오검색.
q01/q02에 각각 관련 공지 7건이므로 고정 Top5에는 구조적 누락이 존재한다.
두 BM25 순위는 역순 입력에서도 동일; keyword Top3 8→5, Top5 11→7.
검색 p50/p95(ms): keyword .2751/.3418, word .0493/.0775, bigram
.0539/.0623. 발췌 소규모 평가, 사람 정답 검토 pending.
수정 후 평가 실행 성공 확인; 전체 pytest 재실행 결과는 아직 전달받지 못함.
양수 nDCG는 기존 지표 정의(반환 길이 기준 ideal)를 유지하여 recall과 함께
해석하며, 가변 후보 길이 간 순위 품질의 단독 판정에는 사용하지 않는다.

## 7. 모델 없는 대안 비교

별도 모델 없이 일반 학사 도메인 관련어 사전 v1과 TF-IDF cosine을 추가.
사전은 원래 include 조건 문자열을 기준으로 한 번만 확장하고 조건당 최대
8개, 원래 BM25 점수와 0.7 × 각 확장어 점수의 최댓값을 취한다.
원래 조건을 수정하지 않고 exclude/다른 scope는 확장하지 않는다.
확장 계획은 condition_id와 원래 text 일치를 검증한다.
사전은 개발 데이터 결과를 본 뒤 만든 개발용 가설이며 독립 성능 증거가 아니다.
관련어는 논리적 동의어가 아니므로 최종 판단은 기존 추천 엔진이 수행한다.
TF-IDF는 word/char_bigram, smoothed IDF, sublinear TF 및 L2 정규화,
cosine, 조건별 최대 점수. sparse postings, 추가 의존성 없음.
기존 평가 지표, 코퍼스, 데이터 SHA, 원순서/역순 평가 유지.
운영 후보 제거 없음. Claude 확장 생성은 다음 단계이며 아직 미구현.

```powershell
poetry run pytest tests/test_notice_candidates.py tests/test_candidate_evaluation.py tests/test_retrieval.py tests/test_retrieval_public.py tests/test_retrieval_expansion.py -q
poetry run python -m evaluation.retrieval_public_run --split development --extended --out retrieval-public-dev-v2
```


## 8. Development v2 결과 및 Claude 비교

코드 d2cd61f3fadc9191d6dfb2561ac8ba383da3db17, 동일 데이터 SHA256
3d39f9e007e3d867b06068a0d8ca63097334b80843e7d3bfdd2b2c36a2bf6546.

| 방식 | Recall@3 | Recall@5 | Recall@10 | 양수 hits/selected | p50 ms |
|---|---:|---:|---:|---:|---:|
| keyword | 8/22 | 11/22 | 14/22 | 6/6 | .2776 |
| BM25 word | 11/22 | 13/22 | 14/22 | 14/25 | .0522 |
| BM25 bigram | 11/22 | 13/22 | 21/22 | 21/53 | .0580 |
| dictionary word | 11/22 | 13/22 | 20/22 | 20/34 | .1348 |
| dictionary bigram | 14/22 | 17/22 | 22/22 | 22/70 | .1433 |
| TF-IDF word | 11/22 | 14/22 | 14/22 | 14/25 | .0544 |
| TF-IDF bigram | 11/22 | 14/22 | 21/22 | 21/53 | .0567 |

q05 누락 복구 및 Top3 3/3. dictionary bigram 100% recall이나 후보 70/168,
precision 31.4%, 기존보다 17개 증가(관련 1, 무관 16). 무관 질의 오검색
1건 유지. TF-IDF 양수 후보 recall/precision은 BM25와 동일.
모든 비-keyword 순위는 역순에서도 동일. 개발용 관련어 사전이므로 독립
검증 필요, full-body/사람 검토 pending, pytest 전문 미확인.

Claude Haiku + 기존 LangChain 구조화 출력 사용. 질의당 최대 1회,
조건 8개까지, 조건별 확장어 최대 8개, 동일 alias weight .7 및 max 방식.
공지/정답/사용자 ID/대화 이력은 모델 입력에서 제외. 조건 text와 일회용
index만 전달. 원본 조건 불변, exclude 제외, 검증 실패 시 자동 재시도 없음.
같은 생성 결과를 word/bigram 및 원순서/역순에 재사용한다. 생성 시간/토큰/
추정 비용은 검색 시간과 분리한다. 오류 발생 시 명시적으로 Claude 비교
미완료 처리, 대체 결과를 Claude 성능으로 집계하지 않는다.
운영 저장 및 통합은 아직 하지 않는다. 개발용 8개 질의 먼저, holdout 보류.
유료 실행은 기존 local key/review SHA/명시적 비용·호출 제한 가드 재사용.

```powershell
poetry run pytest tests/test_notice_candidates.py tests/test_candidate_evaluation.py tests/test_retrieval.py tests/test_retrieval_public.py tests/test_retrieval_expansion.py tests/test_retrieval_claude.py -q
poetry run python -m evaluation.retrieval_claude_run list --split development
```

리뷰 및 명시적 유료 실행 허용 후 run --split development --review-sha <SHA>
--reviewer local-reviewer --confirm-reviewed --allow-paid --max-calls 8
--budget-usd 1 --out retrieval-claude-dev-v1.
모델 호출 및 신규 pytest는 아직 실행하지 않았다.


## 9. Claude Query Expansion development v1 결과 및 Holdout 고정

코드 b3de52889301e394d3b1c177150a1cc94e9c9694,
데이터 SHA256 3d39f9e007e3d867b06068a0d8ca63097334b80843e7d3bfdd2b2c36a2bf6546,
모델 claude-haiku-4-5-20251001, prompt SHA256
c0fa3d817d79d7d04b28faa6ae0045ff680becabe704bc6c1607a2516a32e5b3.
사용자 업로드 retrieval-claude-dev-v1.json: 8/8 생성 성공, 오류 0,
비교 완료, gold draft, relevance/alias 사람 검토 pending.

| 방식 | Top3 hits/22 | Top5 hits/22 | Top10 hits/22 | 양수 hits/selected | 무관 질의 후보 |
|---|---:|---:|---:|---:|---:|
| keyword | 8 | 11 | 14 | 6/6 | 0 |
| BM25 word | 11 | 13 | 14 | 14/25 | 1 |
| BM25 bigram | 11 | 13 | 21 | 21/53 | 1 |
| dictionary word | 11 | 13 | 20 | 20/34 | 1 |
| dictionary bigram | 14 | 17 | 22 | 22/70 | 1 |
| TF-IDF word | 11 | 14 | 14 | 14/25 | 1 |
| TF-IDF bigram | 11 | 14 | 21 | 21/53 | 1 |
| Claude word | 12 | 15 | 19 | 20/64 | 13 |
| Claude bigram | 13 | 17 | 22 | 22/99 | 14 |

Claude bigram과 dictionary bigram 모두 recall 100%, precision 각각
22.2%, 31.4%. Claude는 무관 후보 77개 vs 사전 48개. q01 장학금 질의
7/21 후보(사전 7/12, 원본 7/7), q06 2/18(사전 2/9), q07 무관
0/14(사전 0/1). 일반 표현을 포함하는 alias와 문자 중첩이 후보 과다의
가능한 원인(개별 토큰 기여도는 미실측). q05의 누락은 사전과 Claude
모두 복구. 모든 비-keyword 순위는 입력 역순에도 동일.
생성 input 7794/output 854 tokens, 추정 비용 $0.012064,
보수적 정산 $0.019858, 총 생성 시간 15.656s, 하위 중앙 순위
p50 1.234s/p95 6.453s. BM25 bigram 검색 p50 .0565ms,
dictionary .1469ms, Claude .1416ms(생성 제외).
pytest 전문은 미수신. 실제 공지 발췌 파일럿, 원문/새 코퍼스 일반화 미검증.

### Holdout 검증 계획 고정 (결과 확인 전)

추가 프롬프트/관련어 사전/토큰화 튜닝 없이 현재 9개 방식과 전체 후보
기준선을 동일 7개 holdout 질의에서 평가한다. 사전 v1, BM25 k1=1.2,
b=.75, alias weight .7, 최대 8개 alias, 기존 pinned Claude prompt 유지.
Top3/5/10과 양수 후보 지표를 그대로 보고한다. 우선 비교 정책은
양수 후보 방식(고정 K는 관련 공지 수가 K를 초과할 수 있어 진단용).
선정 기준: 관련 공지 누락 최소화 우선, 동등 recall이면 불필요 후보
최소화, 이후 추가 모델 호출/운영 복잡성/시간. 개발 결과에서는 사전
bigram 우선 후보이며 Claude를 기본으로 확정하지 않는다. Holdout은
같은 코퍼스의 다른 질의이지 독립 원문/새 코퍼스 검증이 아님.
누락 안전성 검증 전 운영에서 0점 공지를 폐기하지 않는다. 우선 검색
순서 개선 및 기존 전체 처리 fallback을 검토하고 실제 A 데이터 통합
후 후보 제외 기준을 재검증한다. 결과가 불충분해도 holdout 재튜닝으로
최종 성능을 포장하지 않는다. 임베딩/Hybrid는 보류 유지.

```powershell
poetry run python -m evaluation.retrieval_claude_run list --split holdout
# 리뷰 및 테스트 통과 후 명시적 승인 하에 run --split holdout
# --review-sha <SHA> --reviewer local-reviewer --confirm-reviewed
# --allow-paid --max-calls 7 --budget-usd 1 --out retrieval-claude-holdout-v1
```

이번 커밋은 결과/검증 계획 기록만 한다. 검색 코드 및 운영 설정 불변.


## 10. Holdout 결과와 제출용 검색 순위 전략 선정 (2026-11-26)

업로드 retrieval-claude-holdout-v1.json: 코드 593add05e43aa9fcd5dc407bccbc19cafd688bd3,
동일 dataset/prompt SHA 및 모델 유지. 21건 × 7질의 = 147쌍, gold 7쌍.
7/7 생성 성공, 오류 0. 입력 6857/출력 809 tokens, 추정 $0.010902,
보수적 정산 $0.017759, 생성 합계 13.797초, p50 1.281초.
비-keyword 전체 순위 역순 동일. 검색 p50 bigram .0587ms, dictionary
.1100ms, Claude .1185ms (생성 제외).

| 방식 | Holdout Top3/5/10 hits | Holdout 양수 hits/selected | Dev+Holdout 양수 hits/selected |
|---|---|---:|---:|
| keyword | 0/1/3 | 0/0 | 6/6 |
| BM25 word | 4/5/5 | 5/16 | 19/41 |
| BM25 bigram | 6/6/6 | 6/42 | 27/95 |
| dictionary word | 4/5/5 | 5/17 | 25/51 |
| dictionary bigram | 6/6/6 | 6/45 | 28/115 |
| TF-IDF word | 4/5/5 | 5/16 | 19/41 |
| TF-IDF bigram | 6/6/6 | 6/42 | 27/95 |
| Claude word | 6/6/6 | 6/22 | 26/86 |
| Claude bigram | 6/6/6 | 6/59 | 28/158 |
| all candidates | — | 7/147 | 29/315 |

Holdout 기준만 보면 Claude word는 같은 6/7 recall에 후보 22개로 가장 적고,
기본 bigram도 사전 bigram보다 3개 적다. q11 CPR 질의에서 Claude word
확장은 기본 word의 누락을 복구했다. 단, dev+holdout에서 사전 bigram은
28/29(96.6%) recall, 28/115(24.3%) precision, Claude bigram은
28/29, 28/158(17.7%). 추가 생성 비용 총 $0.022966/15회 추정.
두 split의 합산은 기술적 비교이지 독립 일반화 성능이 아니다.
q14 겨울방학 공기업 직무 체험 → cnu-geo-1263 수자원공사 오픈캠퍼스:
모든 검색 전략 양수 후보에서 누락. q13 주차 정기권 무관 질의에서
bigram 3, dictionary bigram 3, Claude bigram 5개 불필요 후보.
실제 원문과 사람 검토가 없는 한 0점 폐기 및 고정 K를 운영 확정할 수 없다.

결정: 누락 우선 기준과 개발/holdout 결과를 함께 고려하여 제출용 B 내부
**순위 정렬 기본값**으로 dictionary bigram 선택. Claude 확장과 TF-IDF는
비교 구현 유지, 기본 런타임에서 호출하지 않음. 임베딩/Hybrid 보류.
독립적인 검색 방식 전환을 위해 keyword/bm25_bigram/bm25_dictionary_bigram
공통 rank_for_recommendation 계약을 추가. 파이프라인 생성 시 전략 선택,
기존 확정 조건/공지 버전/추천 정책 유지, 전체 후보 보존. BM25 인덱스
문자 상한 초과 시 기존 keyword로 명시적 fallback, 다른 입력 오류는
기존처럼 거절. BatchResult 내부 진단에 requested/used/positive_count/
fallback_reason 포함. 검색 점수/확장어를 최종 추천 근거로 사용하지 않는다.
기존 메타데이터 필터는 신뢰할 수 있는 A/BE scope 계약 확인 후 연결하며
권한 검사를 대신하지 않는다. 현재 모든 허용 후보를 분석하므로 검색 자체의
LLM 호출 절감은 아직 실현되지 않았다. 실제 A 원문, 사용자 조건 및 운영
budget/후보 정책 검증은 연동 단계에서 계속한다. PRD와 공개 API/DB 계약 불변.

로컬 검증:
```powershell
poetry run pytest -q
```
새 순위 전략의 테스트, 회귀 테스트 및 CI는 미실행 상태.
추가 유료 호출 불필요. 통과 후 검색 마일스톤 PR/Quality Gate 진행.

### 검색 마일스톤 전체 회귀 결과

2026-11-26 사용자 로컬 Core 실행: `poetry run pytest -q` — 424 passed,
1 skipped, 0 failed, 11.99s (통합 코드 1e9ea3078cdc9d75abcb4e51144fcb9ffa27d1c5 기준).
skip 상세 사유는 전달된 출력에 없으므로 미확인이다. 유료 API 추가 호출 없음.
로컬 회귀 통과; PR Quality Gate 및 병합 확인 대기. 실제 A 원문/팀 연동,
사람 정답 검토, 후보 제거·비용 절감 검증은 남은 범위로 유지한다.
