# HaksaPick 기술 탐색 사이트 (문서 전용)

> 2026-12-02: B 안내 HTML과 홈 읽기 순서의 소스를 저장소에 보존했습니다.
> 아래 배포 기록은 과거 기록이며 이번 GitHub 게시로 Vercel을 다시 배포하지 않았습니다.


[배포 사이트](https://haksapick-technical-docs.vercel.app) — Vercel 인증 필요.

B 저장소의 기존 README·Mermaid·개발 문서를 대체하지 않는 선택형 정적 사이트다. 실제 Archify HTML 2개와 한국어 ManimGL GIF 2개를 제공한다. 한국어 GIF는 [검증 성공 실행](https://github.com/HaksaPick/haksapick-chat/actions/runs/46002316987)의 결과물이다. 카드 재생 또는 크게 보기 버튼으로 확대 창을 열 수 있다. 아래 배포 기록은 이전 영어 영상 배포 기준이다.

## 배포 기록

- 프로젝트: `haksapick-technical-docs` (실제 서비스와 분리)
- 배포 기준 커밋: `1d8c5fe5598d10b4af5ddb051963bc09db55a325`
- 배포 방식: Git 연동 없이 문서 사이트에 필요한 파일 11개만 직접 업로드. 비공개 GitHub 저장소를 Vercel Git 연동에서 읽지 못했으므로 현재 자동 재배포는 설정되지 않았다.
- 빌드: `node build.mjs`, 출력 `dist`, Node.js 22.x, 환경변수 없음
- [Vercel 배포 기록](https://vercel.com/hyunkns-projects/haksapick-technical-docs/6GmGEhMJMY6A1Uw7K2oNCiCML36X): READY
- 확인: 홈, CSS, Archify HTML 2개, Manim GIF 2개 모두 HTTP 200. 실제 브라우저 시각 검수는 별도 필요.

모든 배포에 Vercel 인증 보호를 적용했다. noindex는 접근 제어가 아니다. 배포용 사양에서 비공개 소스·경로 참조를 제거했으며, 원본 소스 연계 HTML과 MP4는 B 저장소의 비공개 CI에 유지한다. 공개 접근 설정은 별도 검토한다.

## 업데이트 방법

배포 원본은 `docs/visual-site`의 index.html, b-guide.html, style.css, viewer.js, build.mjs, vercel.json, specs/의 JSON 2개, licenses/의 라이선스 2개, assets/의 GIF 2개다. 홈에서 [B 파트 기능과 기술](https://haksapick-technical-docs.vercel.app/b-guide.html)을 먼저 읽고 구조도와 설명 영상으로 이어진다. 파일을 변경한 뒤 빌드를 검증하고 동일 문서 전용 Vercel 프로젝트에 선별 파일을 다시 배포한다. Git 연동을 허용할 경우에만 해당 저장소와 Root Directory `docs/visual-site`를 연결한다.

로컬: 이 디렉터리에서 `node build.mjs` 후 `python -m http.server 8080 --directory dist`. 빌드 시 고정 Archify 커밋을 공개 GitHub에서 가져온다. 런타임 서버, LLM 호출, DB 접속은 없다.
