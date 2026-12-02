# 시연 준비 중 사용한 모델 비교 실험

이 폴더는 Production에서 사용한 합성 입력 실험의 재현 소스입니다.
일반 Core 단위 테스트나 자동 유료 실행 단계가 아닙니다.

`structured_output_reliability.py`, `search_semantics.py`, `search_task_holdout.py`는
Production 루트의 `run_host.py` 설정 도우미와 기존 `.runtime` 비용 장부를 사용합니다.
B 독립 미리보기에는 그 실행기가 없으므로 **Production 체크아웃에서 실행**해야 합니다.
평가 결과 원본과 환경 파일은 Git에 올리지 않습니다.

읽는 순서는 [첫 비교와 실패](../../docs/experiments/2026-12-02-search-semantics-and-knowledge-wiki.md)
→ [채택한 개선과 검증](../../docs/experiments/2026-12-02-search-task-improvement.md)입니다.
이미 사용한 문장을 개선에 재사용했으므로 전체 실사용 정확도의 증거로 해석하지 않습니다.
