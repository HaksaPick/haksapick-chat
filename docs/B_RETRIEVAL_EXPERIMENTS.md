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
