# 실험 증거 및 평가 결과 보존

- [2026-12-02 검색·후속 질문 개선 적용](2026-12-02-search-task-improvement.md):
  작업 계약·기간 계산·반복 질문 보완과 실제 시연 검증 기록.
- [2026-12-02 검색 의미 해석과 Knowledge Wiki 검토](2026-12-02-search-semantics-and-knowledge-wiki.md):
  합성 요청 20개·두 방식 총 60회 비교. 실제 서비스 성공률 및 도입 검증과 구분합니다.
- [metrics_20261126.json](metrics_20261126.json): 기존 평가 문서에서 수치와 분모를 옮긴 검토용 요약. **원본 JSON을 복구한 것이 아니다.**
- [그래프 목록](../figures/README.md): 동일 요약에서 생성한 SVG.
- 로컬 `core/evaluation/results/` 및 `*.log`는 기존대로 Git 제외. 원본은 사용자 PC의 접근 통제된 별도 백업에 보존한다. API 키, 사용자 대화, 원문 공급자 출력, 개인정보가 포함된 파일은 커밋하지 않는다.
- 합성/공개 발췌 평가 JSON도 직접 검토 후 필요한 필드만 별도 보존한다. 실제 사용자 입력과 원문은 자동 반출하지 않는다.
- 원본이 없는 과거 실험은 재구성된 수치 요약으로 표시하고 원본 존재 여부를 확인할 때까지 원본 보존 완료로 표기하지 않는다.

## 새 평가 후 기록

실행일, 코드 SHA, dataset/prompt SHA, 모델·의존성, split, 정답 검토 상태, 분모, 실제 호출 및 오류, 토큰·비용·지연을 기록한다. 모델 응답은 정답이 아니다. 원본 JSON에서 숫자 및 고정된 진단 식별자만 확인하여 새 metrics 파일을 추가한다. 기존 결과를 덮어쓰지 않는다.

```powershell
# 저장소 루트, Node 22 (기존 Frontend 개발 환경)
node scripts/render_evidence.mjs
node scripts/render_evidence.mjs --check
# 같은 스키마의 새 검토 완료 metrics JSON으로 생성
node scripts/render_evidence.mjs docs/experiments/metrics_YYYYMMDD.json
```

새 실험은 고유한 chart id를 사용한다. 실제 원본과 대조된 숫자만 입력한다.
이미지 생성은 외부 호출 및 유료 평가가 필요 없다. 현재 스크립트는 검토된 요약 JSON을 입력으로 사용하며
서로 다른 평가기의 원본 JSON을 자동 수집/정제하지 않는다.

## 기록 범위
- 대화: 24개 합성 평가, V1 holdout 미실행.
- 본문 분석: V2~V6, 14개 합성 사례; 사람 의미 검토 pending.
- 추천: V1~V5, 고정 공통 분석 fixture 18개; 별도 E2E 6개는 재사용 holdout.
- 검색: 21개 공개 공지 발췌, 동일 코퍼스의 개발/보류 15질의; draft gold.
- cache: 단일 로컬 cold/warm 관측; 운영 API는 현재 cache 비활성.
- 그래프의 마지막 값 강조는 마지막 기록이라는 뜻이며 최적 성능 판정이 아니다.

## 기존 원본 JSON의 안전한 요약 추출

원본은 로컬에만 보존하고, 명시적으로 검토한 합성/공개 발췌 실험만 다음 명령으로 숫자 요약을 만든다.

```powershell
python scripts/export_evaluation_evidence.py core/evaluation/results/notice-claude-dev-v6.json docs/experiments/notice-claude-dev-v6-summary.json --confirm-reviewed
```

원본 SHA256, 확인 가능한 코드/데이터/프롬프트 SHA, 고정 상태, 허용된 숫자 집계만 보존한다.
원문, 사용자 정보, 리뷰어 이름, 사례별 응답, 자유 형식 오류 문자열은 출력하지 않는다.
대화·공지·추천의 summary 및 검색의 original.summary를 지원한다. E2E 등 다른 구조는 별도 검토 필요.
새 요약 파일은 자동 커밋하지 않으며 검토 후 metrics JSON에 반영하여 SVG를 생성한다.
