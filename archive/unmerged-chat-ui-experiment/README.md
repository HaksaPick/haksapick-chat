# 미병합 채팅 API 초안 보존

2026-11-21에 `HaksaPick/haksapick`의 `agent/chat-page-redesign-20261121` 브랜치에서 작성했던 두 파일의 **내용을 그대로** 보존한 디렉터리입니다.

- `chatService.ts`
- `chatService.test.ts`

**기능 구현 완료 또는 실행 가능한 프론트엔드가 아닙니다.** 두 파일은 당시 메인 프론트엔드의 `responseAdapter.ts`, `types.ts`에 의존하므로 이 위치에서 직접 실행하도록 설계되지 않았습니다.

앞으로 B UI 코드는 B 저장소의 `frontend/src/features/chat/` 아래에서 독립 모듈로 다시 구현·테스트하고, 메인 저장소 UI에는 별도 통합 PR을 통해 연결합니다. 원본 메인 브랜치와 기능 브랜치를 변경하지 않았습니다.
