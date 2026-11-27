# HaksaPick 기술 탐색 사이트 (문서 전용)

B 저장소의 기존 README·Mermaid·개발 문서를 대체하지 않는 선택형 정적 사이트다. 실제 Archify HTML 2개와 ManimGL GIF 2개를 제공한다. GIF는 [검증 성공 실행](https://github.com/HaksaPick/haksapick-chat/actions/runs/45999364886)의 결과물이다.

## Vercel 프로젝트 설정

- Repository: HaksaPick/haksapick-chat
- Root Directory: `docs/visual-site`
- Framework Preset: Other
- Build Command: `node build.mjs`
- Output Directory: `dist`
- Node.js: 22.x
- 최초 검증 브랜치: `docs/visual-explainers` (Preview); 병합 이후 main을 Production Branch로 유지한다.
- 환경변수: 없음. 서비스 API/DB 키를 복사하지 않는다.

배포 전 Vercel의 프로젝트 접근 보호(가능한 경우)를 적용한다. noindex는 접근 제어가 아니다. 공개용 산출물은 비공개 소스·경로 참조를 제거한 별도 사양에서 생성하며, 원본 소스 연계 HTML과 원본 MP4는 B 저장소의 비공개 CI에 유지한다. 실제 URL을 확인한 이후 문서 링크를 갱신한다.

로컬: 이 디렉터리에서 `node build.mjs` 후 `python -m http.server 8080 --directory dist`. 빌드 시 고정 Archify 커밋을 공개 GitHub에서 가져온다. 런타임 서버, LLM 호출, DB 접속은 없다.
