# B-only 작업 저장소 · 안전 동기화 / 통합 규칙

> **2026-12-02 현재 통합 대상은 [HaksaPick/HaksaPick-Production](https://github.com/HaksaPick/HaksaPick-Production)입니다.**
> 아래 `haksapick` upstream/8개 파일 추출 절차는 초기 참고 도구의 기록입니다.
> 현재 통합은 최신 Production main의 별도 `codex/` 브랜치에서 선택적 코드 반영과
> 명시적 공통 파일·실행 문서 검토로 진행합니다. 전체 이력·품질 체계 자동 병합은 하지 않습니다.
> 이번 범위·차이·검증은 [반영 기록](docs/technical-review/2026-12-02-publication.md)을 따릅니다.

**메인 프로젝트:** HaksaPick/haksapick  
**B 작업 프로젝트:** HaksaPick/haksapick-chat

두 저장소는 독립적인 Git 이력입니다. B 저장소로 메인 전체를 병합하거나 복제하지 않습니다.

## 1. 메인 코드 중 필요한 부분만 로컬에서 참고

Windows PowerShell:

    git clone https://github.com/HaksaPick/haksapick-chat.git
    cd haksapick-chat
    git remote add upstream https://github.com/HaksaPick/haksapick.git
    python scripts/sync_main_reference.py

스크립트는 메인의 채팅 UI 및 기존 인증 연동을 이해하는 데 필요한 8개 코드 파일만 .local-reference/haksapick/ 경로에 추출합니다.

- .local-reference/ 폴더는 Git 추적에서 제외됩니다. git add -f를 사용하지 마세요.
- 메인 docs/, quality/, .github/, 알림/공지 담당 파일은 **추출하지 않습니다**.
- 동일 스크립트를 다시 실행하면 메인 코드의 변경을 **참고용 폴더에만** 반영합니다.
- B 작업 디렉터리의 실제 소스 코드를 자동 덮어쓰지 않습니다.
- git fetch는 메인 기록을 내부 .git 객체로 받지만 메인 소스 파일을 커밋 대상에 추가하지 않습니다.
- **git pull upstream main / git merge upstream/main은 사용하지 않습니다.**

## 2. B에서 작성할 코드

- Python AI Core: core/app/, core/tests/, core/pyproject.toml
- B 전용 UI: frontend/src/features/chat/ (구현 완료, 메인 통합 전)
- B 전용 Spring Backend: backend/src/main/java/com/haksapick/chat/ (개발용 구현 및 Mock HTTP 검증, 운영 통합 전)
- B 전용 Spring 테스트: backend/src/test/java/com/haksapick/chat/ (JUnit HTTP 회귀 테스트 추가)

이 저장소의 CI / 개인화 연구 문서 / 작업 도구는 B 저장소에만 남깁니다. 기존 메인 문서·검증 체계와 자동 병합하지 않습니다.

## 3. 메인에 기능만 반영하는 PR

1. 별도 폴더에 메인 저장소를 최신화합니다: git clone 또는 git pull --ff-only origin main
2. 메인 main 기반의 feature/integrate-b-chat 브랜치를 새로 만듭니다.
3. B 모듈에서 통합에 필요한 실제 코드·테스트 파일만 해당 경로로 복사합니다.
4. **복사한 경로**를 다음 검사기로 검증합니다.

    python ../haksapick-chat/scripts/verify_integration_scope.py core/app/main.py frontend/src/features/chat/ChatPanel.tsx

브랜치 전체의 커밋된 변경을 검사할 때:

    git diff --name-only --no-renames main...HEAD | python ../haksapick-chat/scripts/verify_integration_scope.py

커밋 전 작업 내용도 별도로 검사합니다:

    git diff --name-only | python ../haksapick-chat/scripts/verify_integration_scope.py
    git diff --cached --name-only | python ../haksapick-chat/scripts/verify_integration_scope.py

검사기는 docs/, quality/, .github/, 메인 App.tsx/PreferencesPage.tsx 및 타 파트 코드의 자동 반입을 거부합니다.

5. 기존 채팅 UI의 메뉴 이름과 페이지 연결(App.tsx, PreferencesPage.tsx)은 **별도의 명시적 통합 변경**으로 직접 검토합니다. 이 공통 파일들은 자동 복사 허용 대상이 아닙니다.
6. 변경 파일을 GitHub PR Files changed에서 직접 확인하고, 메인의 기존 FE/BE 회귀 테스트와 B 기능 테스트를 모두 실행합니다.
7. 메인 저장소에서 feature/integrate-b-chat → main PR을 만들고, 리뷰 완료 후 병합합니다. main 직접 push 금지.

## 4. 운영상 주의

- 기능만 이전하더라도 실제 서비스가 정상 실행되려면 B Core 의존성/Backend 라우트, 프록시, 배포 설정 변경이 필요할 수 있습니다. 이런 공통 변경은 통합 PR에서 **사전 승인 및 코드 리뷰** 후 반영합니다.
- 메인 문서/검증체계 변경이 꼭 필요한 경우에도 별도 이유를 적은 PR로 분리합니다.
- 비밀키, 환경변수 실값, 개인 대화, 수집 개인정보, SQLite DB는 어느 저장소에도 올리지 않습니다.
- 충돌을 완전히 제거하는 방식은 없습니다. 파일 소유권 분리 + 선택적 복사 + PR 범위 검사 + 회귀 테스트로 위험을 줄입니다.
