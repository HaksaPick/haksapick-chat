# 공지 검색 — 메타데이터, 관련어 확장, Bigram, BM25
전체 활성 수집 공지에서 제목/본문을 검색한다. Backend가 전달한 배치의 출처 ID allowlist를 Core에서 재검증하며
사용자 게시판 선택은 요구하지 않는다. 채팅 검색 기본 기간은 게시일 최근 90일, SQL title-group 직접 일치 우선 및 BM25 정렬. 메타데이터 필터는 사용자 소유권 검사를 대신하지 않는다.
[query_expansion.py](../../core/app/notice/query_expansion.py): 학사 사전 13개 그룹, include 조건만 최대 8개 alias, 원본 유지.
[bm25.py](../../core/app/notice/bm25.py): 문자 2-gram 토큰화, TF/IDF/문서 길이 기반 순위.
원본 점수 및 각 alias 점수의 0.7배 중 최댓값, 여러 조건도 최대 점수. [retrieval.py](../../core/app/notice/retrieval.py) 기본값 bm25_dictionary_bigram.
관련 정답 29개 중 baseline 6, BM25 bigram 27, 사전 bigram 28, Claude bigram 28.
사전 bigram 양수 후보 115개, Claude bigram 158개, 생성 추가 비용 없이 선정.
보류만 보면 Claude word 후보가 더 적으며 동일 코퍼스의 분리 질의, draft gold, 실제 전체 본문 미검증.
현재 허용 공지를 전부 처리하므로 BM25는 순위만 지정, 후보 제거·비용 절감 미입증. 벡터/임베딩/Hybrid 보류.
[검색 실험](../B_RETRIEVAL_EXPERIMENTS.md), [그래프](../figures/README.md).

[검색 기술 설명 애니메이션 (선택)](https://haksapick-technical-docs.vercel.app/#retrieval) — Vercel 인증 필요.
