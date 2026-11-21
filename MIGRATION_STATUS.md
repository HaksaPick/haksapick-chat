# B 파트 자료 전체 이전 검증 기록

- 기준: 2026-11-21
- 원본: [HyunKN/HaksaPick](https://github.com/HyunKN/HaksaPick) `main` @ `69b7fb6527258fbdffd7f39d26eef0985c198ae3`
- 목표: [HaksaPick/haksapick-chat](https://github.com/HaksaPick/haksapick-chat)
- 메인 서비스 [HaksaPick/haksapick](https://github.com/HaksaPick/haksapick)는 **수정하지 않음**

## Git Blob SHA 원본 대조

| 종류 | 원본 개수 | 대상 경로 | 검증 |
|---|---:|---|---|
| `core/` Python 실행 코드·Pytest·Poetry 설정 | 12 | 동일 경로 | 12/12 일치 |
| `docs/` B 설계·API·데이터·평가 문서 | 8 | 동일 경로 | 8/8 일치 |
| `quality/` 정책·검사기·부정 테스트 | 4 | 동일 경로 | 4/4 일치 |
| `AGENTS.md` | 1 | 동일 경로 | 1/1 일치 |
| `.github/` CI 및 PR 템플릿 | 2 | 동일 경로 | 2/2 일치 |
| 기존 `README.md` | 1 | `archive/HyunKN-HaksaPick-README.md` | 1/1 일치 |
| **합계** | **28** | | **28/28 동일한 Blob SHA** |

추가로 메인 서비스의 **미병합** UI 실험 브랜치 `agent/chat-page-redesign-20261121`에서 `chatService.ts` 및 `chatService.test.ts` 2개 파일을 `archive/unmerged-chat-ui-experiment/`로 **원본 그대로** 보존했습니다(2/2 SHA 일치). 현재 직접 실행 가능한 B 프론트엔드는 아닙니다.

## 현재 개발/통합 경계

- B 저장소에서는 **설계·검증·실제 코드**를 모두 보관하고 개발합니다.
- 메인 서비스에서 참조할 채팅 UI 및 인증 연결 파일 8개는 `scripts/sync_main_reference.py`를 통해 `.local-reference/`(gitignored)에서만 확인합니다.
- 완성 후 메인 통합용 PR에는 **B 기능 코드와 런타임에 필요한 테스트·설정만** 선택 반영합니다. 메인 C 파트 문서·검증체계를 B의 문서로 덮어쓰지 않습니다.
- 현재 `scripts/verify_integration_scope.py`는 실수로 B의 문서/QA를 보내는 것을 검사하지만, 메인 리포지토리의 모든 PR을 자동으로 차단하는 것은 아닙니다.
- 원래 Git 기록까지 복사한 것은 아닙니다. 원본 파일 내용은 동일하며, 새 저장소의 커밋 기록은 독립적으로 관리합니다.

## 실제 검증

이번 이전 PR에서 각 Git Blob SHA를 비교한 뒤, GitHub Actions에서 원래 `Quality Gate` (`policy-check`, `core-tests`, Backend/Frontend 소스 부재에 따른 skip 포함)와 B 전용 `B-only checks`의 결과를 별도 확인합니다. **테스트가 실제 완료되기 전에는 통과로 기록하지 않습니다.**
