# 코드 기반 기술 설명 자료

서비스 실행 코드에 Archify·ManimGL을 추가하지 않는다. 이 디렉터리는 **B 개발 문서 전용**이다. 기준 소스: [`2aa59b7`](https://github.com/HaksaPick/haksapick-chat/tree/2aa59b73b17e9ef85d75ef13335a2513df63bbfe). Production PR의 변경사항과 구별한다.

| 주제 | 바로 읽는 설명 | 렌더링 원본 |
|---|---|---|
| 대화와 승인 경계 | [대화 구조](../../technical-review/03_LANGGRAPH.md) | [Archify JSON](dialogue.architecture.json) |
| 추천 실행·캐시·저장 | [추천 실행](../../technical-review/05_RECOMMENDATION_RUNTIME.md) | [Archify JSON](recommendation.architecture.json) |
| 검색 전략 선택 | [검색 회고](../../technical-review/04_RETRIEVAL.md) | [ManimGL scene](scenes.py) · [평가 수치](metrics.json) |
| 공통 분석 캐싱 | [기존 실험](../../B_RECOMMENDATION_PIPELINE.md) | [ManimGL scene](scenes.py) |

## 1. 대화: LLM 호출이 항상 필요한가?

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="rendered/dialogue-dark.svg">
  <img alt="대화 및 승인 경계" src="rendered/dialogue-light.svg" width="100%">
</picture>

[Archify 인터랙티브 HTML 다운로드](https://github.com/HaksaPick/haksapick-chat/actions/runs/45999185070) — 실행 페이지 Artifacts의 archify-diagrams (14일 보관). 아래 SVG는 저장소에 보존한다.

```mermaid
flowchart TD
  S[입력과 확정 상태] --> R[state_router]
  R -->|규칙 응답 존재| G[output_guard]
  R -->|규칙 응답 없음| A[analyze: LLM]
  A --> G
  G --> Q[ask]
  G --> P[propose]
  G --> N[no_change]
  P --> V[Backend 변경안 저장]
  V -->|명시적 승인 요청| C[소유권·버전 검증 후 확정]
```

실제 [workflow.py](https://github.com/HaksaPick/haksapick-chat/blob/2aa59b73b17e9ef85d75ef13335a2513df63bbfe/core/app/dialogue/workflow.py#L80-L119) 기준. ask/propose/no_change는 출력 분류이며 검색 계획은 별도 필드이다. LangGraph 자체는 영속 사용자 상태를 저장하지 않는다.

## 2. 검색: 원래 구현에서 무엇이 달라졌는가?

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="rendered/recommendation-dark.svg">
  <img alt="추천 큐·검색·공통 분석·개인화 판단·결과 저장" src="rendered/recommendation-light.svg" width="100%">
</picture>

```mermaid
flowchart LR
  A[허용 공지] --> B[관련어 확장]
  B --> C[문자 Bigram]
  C --> D[BM25 정렬]
  D --> E[공통 원문 분석]
  E --> F[개인화 판단]
  F --> G[정책 분류]
```

| 전략 | 관련 gold 발견 | 양수 점수 후보 |
|---|---:|---:|
| Keyword | 6/29 | 6 |
| BM25 bigram | 27/29 | 95 |
| Dictionary bigram | 28/29 | 115 |
| Claude bigram | 28/29 | 158 |

원본·alias 점수 중 최댓값을 쓰며 alias는 0.7 가중치. [BM25 구현](https://github.com/HaksaPick/haksapick-chat/blob/2aa59b73b17e9ef85d75ef13335a2513df63bbfe/core/app/notice/bm25.py#L65-L103), [실험](../../B_RETRIEVAL_EXPERIMENTS.md). 동일 21개 공지 발췌와 15개 질의의 평가이며 gold는 검토용이다. 실제 전체 본문이나 독립 운영 성능을 입증하지 않는다. 양수 점수 후보는 실험 지표이며 런타임은 낮은 점수만으로 후보를 제거하지 않는다. 사전 기반 확장은 추가 LLM 생성 호출이 없다.

## 3. 캐시: 공통 분석만 공유

```mermaid
flowchart LR
  A[동일 공지 버전] --> B[공통 분석]
  B --> C[검증된 공통 분석 캐시]
  C --> D[사용자 A 개인화 판단]
  C --> E[사용자 B 개인화 판단]
  D --> F[A 전용 추천]
  E --> G[B 전용 추천]
```

기존 r13 합성 cold/warm 1쌍에서 호출 2→1, 지연 12281→4875ms, 추정 비용 USD 0.010008→0.005135. 단일 실험이며 현재 영속 캐시의 운영 평균 절감률을 의미하지 않는다. 공통 분석 재사용 시에도 사용자별 자격과 관심 조건은 다시 판단한다.

## 4. 재현 및 검증

도구 버전: [Archify 3.3.2](https://github.com/tt-a1i/archify/tree/d6b0f71f25a3337ed2fcd09c973cacf67be7baba) (Apache-2.0), [ManimGL](https://github.com/3b1b/manim/tree/fafa083a4fb274bba9cabde0b6e2f50ba6da0622) (MIT). 외부 도구는 별도의 환경에 설치하며 서비스 의존성은 수정하지 않는다.

[문서 렌더링 workflow](../../../.github/workflows/visual-docs.yml)에서 HTML과 MP4를 artifact로 보관한다. 성공한 실행의 artifact를 다운로드해 오프라인에서 확인한다. JSON은 코드에 근거해 작성한 아키텍처 표현이며 자동 의존성 분석 결과가 아니다. 최초 렌더 및 시각 검수 전에는 산출물 완성을 주장하지 않는다.

### 로컬 코드 구조 진단 (선택)

Archify 소스 검토 후, 별도 도구 경로에서 다음처럼 각 언어를 따로 실행한다. 결과 HTML에는 소스 일부가 포함될 수 있으므로 B 저장소 접근 권한이 있는 사람에게만 제공한다.

```powershell
$archify = "C:\\tools\\archify\\archify\\bin\\archify.mjs"
$repo = (Get-Location).Path
node $archify code-analysis prepare $repo --scope core --language py --out "$env:TEMP\\haksa-core"
node $archify code-analysis prepare $repo --scope backend --language java --out "$env:TEMP\\haksa-backend"
node $archify code-analysis prepare $repo --scope frontend --language ts --out "$env:TEMP\\haksa-frontend"
```

정적 분석은 언어별 파싱 범위와 한계를 확인하고, 런타임 호출/버그의 증거로 단정하지 않는다. 분석 결과와 렌더링 영상은 Production에 자동 반입하지 않는다.
