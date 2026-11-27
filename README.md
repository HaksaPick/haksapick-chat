# HaksaPick B — 대화형 관심 조건 및 AI 개인화

> **사용자 존재 전제 (2026-11-27 사용자 확정):** HaksaPick에는 별도의 회원가입·로그인·로그아웃 기능/화면/흐름을 구현하지 않는다. 이미 존재하고 서버에서 식별 가능한 사용자가 서비스를 이용한다고 가정한다. 최초 서비스 진입/기존 사용자 문맥에서 학적 정보 및 확정 관심 조건을 조회하고, 필요 시 설정 및 추천을 실행한다. 독립 검증에서는 명시적으로 격리된 가상 사용자 문맥을 사용한다. 사용자 식별·소유권·데이터 분리 및 기존 공통 Backend 인증 계약은 유지하며, 임의의 클라이언트 user_id 신뢰나 인증 우회로 해석하지 않는다.

**현재 B 파트의 기준 개발 저장소**입니다. 기존 `HyunKN/HaksaPick`의 **코드·설계 문서·검증 체계 전체**를 이전했습니다. 메인 서비스는 [HaksaPick/haksapick](https://github.com/HaksaPick/HaksaPick-Production)이며, **B 저장소 전체를 메인에 병합하지 않습니다.**

## 무엇을 개발하나?

- **대화 설정:** 사용자 ↔ Claude Haiku (LangChain), 추가 질문·조건 변경 분기 (LangGraph)
- **사용자 승인:** B 저장소의 개발용 Spring Backend에서 소유권·설정 버전·중복 승인 검증 및 JPA 저장을 1차 구현하고 HTTP 테스트를 추가했습니다. 메인 서비스 인증·운영 DB 통합은 미완료입니다.
- **공지 개인화:** A 파트의 공지 입력을 변환하고 후보 검색, 의미 분석, 최종 추천 정책을 독립 모듈로 구현 (후속 구현)
- **채팅 UI:** 독립 React 컴포넌트와 시연용 Mock 화면을 구현했습니다. 메인 서비스의 '관심 조건'→'채팅' 메뉴 변경 및 실제 인증 연동은 아직 진행하지 않았습니다.

## 기존 개발 자료 — 모두 이 저장소에 보관

| 자료 | 파일 |
|---|---|
| 제품 요구사항 | [docs/PRD.md](docs/PRD.md) |
| API 계약 | [docs/API_SPEC.md](docs/API_SPEC.md) |
| DB/데이터 계약 | [docs/DATA_MODEL.md](docs/DATA_MODEL.md) |
| 대화·변경안 승인 설계 | [docs/B_DIALOGUE_APPROVAL_DESIGN.md](docs/B_DIALOGUE_APPROVAL_DESIGN.md) |
| 공지 추천 정책 | [docs/B_RECOMMENDATION_DESIGN.md](docs/B_RECOMMENDATION_DESIGN.md) |
| LangChain·LangGraph 모듈 경계 | [docs/B_MODULE_ARCHITECTURE.md](docs/B_MODULE_ARCHITECTURE.md) |
| LLM 평가·QA | [docs/B_LLM_EVALUATION_PLAN.md](docs/B_LLM_EVALUATION_PLAN.md) |
| 검증 기반 개발 절차 | [docs/DEVELOPMENT_PROCESS.md](docs/DEVELOPMENT_PROCESS.md) |
| 개발 시 지켜야 할 규칙 | [AGENTS.md](AGENTS.md) |
| 원래의 문서/구조 검사 체계 | [quality/README.md](quality/README.md), [quality/policies.json](quality/policies.json) |
| 기존 GitHub Actions 품질 검사 | [.github/workflows/quality-gate.yml](.github/workflows/quality-gate.yml) |
| 원본 저장소 README 보존본 | [archive/HyunKN-HaksaPick-README.md](archive/HyunKN-HaksaPick-README.md) |
| 메인 쪽에서 작업했던 미병합 채팅 API 초안 | [archive/unmerged-chat-ui-experiment](archive/unmerged-chat-ui-experiment/README.md) (실행 불가 참고용) |

원래 Core 구현과 테스트는 `core/`에 있으며, [실행 방법](core/README.md)을 참조하세요. **이전된 문서의 설계·가정은 구현 완료를 뜻하지 않습니다.**

## 실행·테스트

Python 3.11 및 Poetry 기준:

```bash
cd core
poetry install
poetry run pytest tests -q
cd ..
python quality/checks/verify.py
python -m unittest discover -s quality/tests -p 'test_*.py' -v
```

GitHub Actions의 `Quality Gate`는 현재 Core·Frontend·Backend 실제 테스트를 실행합니다. B 저장소 전용 `B-only checks`도 유지합니다. Mock 기반 테스트 통과는 운영 인증·DB·Claude E2E 검증 완료를 뜻하지 않습니다.

## 메인과 분리해 작업하는 방법

- B 저장소에서는 B 관련 코드·문서·QA 도구를 모두 개발·관리합니다.
- 메인 저장소의 채팅 UI·인증 코드가 변경되면 `scripts/sync_main_reference.py`로 **필요한 8개 파일만 로컬 참고용 폴더**에 갱신합니다. 전체 `git pull upstream main` / `git merge upstream/main`을 사용하지 않습니다.
- 메인 통합은 최신 `HaksaPick-Production`의 새 기능 브랜치에서 **B의 필요한 실행 코드 및 테스트만** 선택 반영해 PR로 만듭니다. B의 `docs/`, `quality/`, `.github/`와 임시 개발 기록은 자동 이전하지 않습니다.
- 통합 시 허용 파일 목록 검사기(`scripts/verify_integration_scope.py`)를 사용하고, 공통 `App.tsx`·`PreferencesPage.tsx` 수정은 별도 리뷰합니다. 상세: [INTEGRATION.md](INTEGRATION.md).

**주의:** `.gitignore`는 이미 추적되는 파일의 이관을 막지 않습니다. 실제 통합 PR의 변경 경로를 검사하고 검증해야 합니다. 비밀키·토큰·사용자 개인정보는 저장소에 커밋하지 않습니다.

## B 아키텍처 한눈에 보기

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/visual-explainers/rendered/dialogue-dark.svg">
  <img alt="대화·변경안 승인·설정 저장 아키텍처" src="docs/figures/visual-explainers/rendered/dialogue-light.svg" width="100%">
</picture>

[추천 실행 구조 및 기술 설명 더 보기](docs/figures/visual-explainers/README.md)

## 개발 증거 및 기술 회고

- [사용자 흐름 기술 회고](docs/technical-review/README.md)
- [실험 데이터 및 재현](docs/experiments/README.md)
- [성능 그래프 및 아키텍처](docs/figures/README.md)
- [테스트·CI 실행 기록](docs/evidence/README.md)

> 위 독립 개발 설명은 당시 기록이다. B main 통합 전 검증은 PR #42에서 완료되었고, Production 통합은 별도 [PR #1](https://github.com/HaksaPick/HaksaPick-Production/pull/1)에서 진행한다.

- [인터랙티브 아키텍처와 기술 설명 자료](docs/figures/visual-explainers/README.md) — 문서 전용 렌더링 원본 및 재현 방법
