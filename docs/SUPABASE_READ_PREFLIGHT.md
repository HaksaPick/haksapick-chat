# Supabase 실데이터 읽기 전용 사전검증 (2026-11-27)

## 관리 연결에서 확인한 사실

- 실제 A notices 3,774건, 활성 사이트 178개(직전 조회), 활성 사이트 소속 공지 2,322건.
- 활성 사이트, 제목 1~500자, 본문 1~30000자, URL 길이 <=2000 및 HTTP(S) 형태, A SHA256(title + newline + body) 일치 조건을 만족한 공지 2,285건. 최근 90일 게시/갱신 조건까지 만족한 건수도 2,285건. SQL 기준이며 Java DTO/실제 검색 결과 품질은 별도.
- 장학금 문자열 후보 269건(활성 게시판 전체, 제목/본문 길이 및 해시 조건; 사용자 선택 범위나 날짜/URL 형식 검증을 모두 적용한 검색 결과가 아님).
- B 테이블 11개, RLS 활성. 추천 결과 및 이력 각 1건은 기존 demo, 연결 owner 및 job 0건.
- b_recommendation_writer는 B 테이블 SELECT 허용, A notices/sites/user_sites SELECT 미부여. 직접 로그인 가능한 그룹 회원은 조회 시 postgres(관리 권한, RLS 우회)뿐. 앱용 제한된 로그인 역할의 실제 사용은 확인되지 않았다.

관리 연결로 SQL을 읽은 결과이며 앱의 JDBC 권한과 실제 사용자의 검색 성공을 입증하지 않는다. 공유 DB의 스키마, 데이터, 권한을 변경하지 않았으며 paid 호출 0회.

## 팀 연동 선행 조건

1. A/공통 Backend 담당자와 기존 사용자 JWT subject ↔ A bigint user_id 매핑 및 해당 사용자 선택 게시판을 확인한다. 회원가입/로그인 UI를 추가하지 않는다. 실제 사용자에 대한 임의 매핑 금지.
2. 승인된 제한된 서버 JDBC 역할(관리 계정 금지)에 B 그룹 역할과 필요한 A 읽기 권한/RLS 정책을 마련한다. A 게시글은 읽기 전용. 브라우저/anon/authenticated에 직접 권한을 주지 않는다. 기존 공유 DB 변경은 팀 합의 후 수행한다.
3. 승인된 JDBC URL(SSL), 사용자명, 비밀번호를 로컬 B_JDBC_URL, B_DB_USER, B_DB_PASSWORD 환경변수에 설정한다. 값은 채팅/로그/저장소에 넣지 않는다.
4. 아래 읽기 전용 테스트를 실행한다. 연결 준비 확인이며 아직 전체 Spring/LLM 검증은 아니다.

```powershell
# backend 디렉터리
$env:B_RUN_SUPABASE_PREFLIGHT = "1"
.\gradlew.bat test --tests com.haksapick.chat.SupabaseReadPreflightTest --rerun-tasks --console=plain
Remove-Item Env:B_RUN_SUPABASE_PREFLIGHT
```

선택적으로 팀에서 확인된 테스트 JWT subject를 로컬 B_PREFLIGHT_OWNER에 지정하면 선택 게시판과 실제 조회 가능한 공지 수를 확인한다. ID 자체는 출력하지 않는다. 지정하지 않으면 사용자 범위는 미검증으로 표시. JDBC 연결은 PostgreSQL read-only 트랜잭션, 명시적인 SSL 모드(verify-full 권장), 관리자/RLS 우회 역할 거절, 15초 query timeout. SQL은 SELECT만 실행하고 rollback한다. 사용자/게시판/권한 생성 없음.

이후 실제 Spring JDBC + Core rank + 실제 공지 카드/URL을 먼저 확인하고, 그다음 제한된 유료 추천 및 결과 저장, C 내부 계약을 검증한다. 첨부파일 분석과 별도 회원가입/로그인/로그아웃은 범위 제외.

## 제한된 JDBC 계정 생성 (2026-11-27)
사용자 승인 후 공유 DB에 migration `b_limited_jdbc_login_and_scoped_source_read` 적용. 기존 프로젝트/사용자/공지 데이터 변경 없음. `haksapick_b`: LOGIN, INHERIT, NOBYPASSRLS, 관리자 권한 없음, CONNECTION LIMIT 5, 초기 PASSWORD NULL(비밀번호 미등록 상태). 기존 b_recommendation_writer 그룹 상속. A의 notices/site/user_sites 중 B 조회에 필요한 열만 SELECT 허용. A 행 정책은 검증된 owner mapping의 선택 게시판 및 활성 사이트로 한정. users, attachments, crawl_logs 읽기 불가. B history는 SELECT/INSERT만, owner link SELECT만. 모든 public 테이블 DELETE/TRUNCATE 권한 없음. 카탈로그 권한 검사와 트랜잭션 내 실제 SET ROLE 조회 성공(관리 역할 전환 권한 일시 부여 후 rollback); 매핑 0건에서 A 조회 0건, B 설정 테이블 접근 성공. 기존 A RLS 정책 및 데이터 미변경. Security Advisor는 기존 users/crawl_logs RLS no policy INFO 2건만 표시. 실제 사용자 매핑과 매핑 후 양성 조회, 비밀번호 및 네트워크 JDBC 로그인은 아직 미검증.

### 로컬 연결 준비
비밀번호는 관리자 권한을 가진 팀원이 로컬 psql의 `\\password haksapick_b`로 설정하고 안전하게 보관한다. 채팅/저장소/명령줄 인자에 비밀번호를 넣지 않는다. Supabase Connect에서 Session pooler 호스트를 복사한다(지역으로 호스트 추측 금지). JDBC URL은 `jdbc:postgresql://<session-pooler-host>:5432/postgres?sslmode=verify-full`, 사용자명은 `haksapick_b.<project-ref>` (direct 연결은 haksapick_b). 로컬 인증서/네트워크 준비 후 실제 연결을 검증한다. 연결 제한 5에 맞춰 애플리케이션 실행 시 SPRING_DATASOURCE_HIKARI_MAXIMUM_POOL_SIZE=4를 지정한다. Worker와 유료 호출은 초기 검증 중 비활성. 기존 사용자 매핑은 신뢰된 팀 확인 후 별도 등록한다.

## 실제 로컬 접속 검증 (2026-11-27)
- 사용자 로컬 psql 17.12에서 Session pooler / sslmode=require 접속 성공: current_user=haksapick_b, current_database=postgres. 관리자 비밀번호 변경 없이 B 비밀번호만 로컬 생성 및 설정. 비밀값 미수집.
- 코드 f75e254에서 B_RUN_SUPABASE_PREFLIGHT=1, Gradle test --tests com.haksapick.chat.SupabaseReadPreflightTest --rerun-tasks --console=plain: BUILD SUCCESSFUL in 9s, 5 tasks executed. JUnit 상세 XML은 미제공. B_PREFLIGHT_OWNER 미설정이므로 owner 범위 검증 미완료. Spring 전체 기동/실검색/저장은 별도.
- 관리 연결 재조회: 기존 A 사용자 1명, 게시판 선택 사용자 1명, 활성 선택 게시판 1건, 해당 선택 범위 내 적격 최근 공지 15건(기존 길이/URL/해시/90일 조건). owner link 0건. 임의 실제 사용자 매핑하지 않음.
- 다음: 팀 승인된 기존 사용자와 개발용 subject의 명시적 매핑(회원가입/로그인 기능 추가 없음), owner preflight, 실제 검색, 추천/저장 검증. 로컬 환경변수는 현재 PowerShell 세션 한정이며 sslmode=require는 암호화만 검증; 운영은 인증서 및 verify-full 설정 별도 확인.

## 승인된 개발용 매핑 및 실검색 (2026-11-27)
- 사용자 승인 후 기존 A 사용자 1명과 `b-dev-supabase-20261127`을 연결. A 사용자/선택 게시판 데이터는 수정하지 않음. A user_id UNIQUE이므로 통합 시 실제 subject로 이관해야 하며 개발 subject를 운영 인증에 사용하지 않는다.
- 제한된 role에서 활성 선택 게시판 1개(체육진흥원), 적격 공지 15건, 선택 외 공지 접근 차단 확인. 장학금 및 현장실습 문자열 일치 0건. 필라테스 공지 존재. 실제 JDBC scope 테스트와 Spring 서버 테스트는 로컬 실행 필요.
- `B_PREFLIGHT_OWNER=b-dev-supabase-20261127` 지정 후 기존 preflight 실행. Frontend의 `npm run test:supabase:search`는 `B_RUN_REAL_SEARCH_TEST=1`에만 실행, 기존 환경변수 이용. Loopback 임시 JWKS/Mock Core(실제 BM25 rank endpoint), PostgreSQL profile, DDL validate, worker 및 유료 호출 OFF. 실검색/원문 링크/상세/미선택 공지/미연결 subject/설정 불변 테스트. 검색용 mock 계획은 생산 LLM 평가가 아님. 실제 DB 데이터 변경 및 추천 실행 금지. CI 사용 금지.

## 실검색 통합 검증 통과 (2026-11-27 04:56 KST)
코드 d2336e7, 사용자 제공 로컬 로그. owner preflight Gradle BUILD SUCCESSFUL 8s(5 tasks); Spring supabase profile 기동 5.83s, Hikari PostgreSQL 접속 및 Hibernate validate 성공. Mock Core readiness, 실제 /rank HTTP 200. 실제 필라테스 검색 317ms(Backend 처리), 상세 252ms, 장학금 empty 246ms, 미매핑 subject not_linked 154ms; 모두 HTTP 200, synthetic=false, no_change, 실제 제목/HTTP URL 형식, 상세 ID 일치, 설정 snapshot 불변. JWT 누락/잘못된 audience 및 proxy cross-origin 차단 PASS. 원문 URL 실제 외부 도달성, 브라우저 실제 공지 렌더링, Claude 검색 계획 품질은 미검증. 유료 호출 0회. Java toolchain 경고, Gradle deprecated 및 Node DEP0190은 비차단.

## 실제 Claude + Supabase 수동 검증 모드
`npm run dev:claude:supabase`는 `B_RUN_REAL_CLAUDE_DEV=1`일 때만 실행(로컬 loopback, CI 금지, 고정 개발 owner). 기존 B_JDBC_URL/B_DB_USER/B_DB_PASSWORD 및 ANTHROPIC_API_KEY 로컬 환경변수, 명시적인 HAKSAPICK_LOCAL_MAX_CALLS/HAKSAPICK_LOCAL_BUDGET_USD 필요. Supabase profile, schema validate, worker 및 recommendation Core 호출 비활성, 기존 검색 rank endpoint 활성. 기존 Mock/test 및 H2 모드는 유지. 개발 사용자 관심 조건 승인 시 실제 B 테이블에 저장됨. 다른 사용자나 A 데이터 수정 금지. 실행 시 기존 설정을 초기화하지 않는다. 예: 필라테스 무료 강좌 관련 자연어 검색 → 상세 버튼 → 장학금 검색(없음) → 필라테스 강좌 관심 조건 제안 및 사용자 승인 → 서버 재시작 후 설정 복원 확인. 검색 계획 품질/실제 카드/승인 저장은 사용자 수동 실행 후 검증.

## 실제 Claude 수동 검증에서 발견한 의도 분류 문제 (2026-11-27)
첫 질문 "무료로 참여할 수 있는 필라테스 강좌가 있을까?"에서 공지 카드 없이 SAFE_MESSAGE와 동일한 범위 안내가 표시됨(사용자 스크린샷). 모델 topic out_of_scope 또는 다른 guard 차단 가능성; 해당 trace 로그 미제공으로 정확한 reason 미확정. Mock 검색 성공과 실제 언어 이해 실패를 구분. SYSTEM_PROMPT/ModelInterpretation topic 설명을 대학 게시판 전체(체육, 문화, 시설, 복지 등)로 명확히 하고 공지 명시 없이 존재/이용 가능 여부를 묻는 검색 의도, 일회성 조회 vs 구독, 비관련 요청 예시 추가. 출력 guard와 권한 검증은 완화하지 않음. 모의 provider 결과를 통한 guard 회귀 테스트 추가(실제 모델 정확도 검증 아님). 재실행 시 첫 질문, 테니스장 예약, 장학금 공지(결과 없음), 관련 없는 운동 자세 질문, 미래 구독 제안 검증; 실제 provider trace 및 사용자 확인 필요. 이전 사용자 조건/DB 데이터 미변경. 

### 추가 수동 테스트 화면 검토
- 장학금 검색은 empty 응답: 기존 체육진흥원 선택 범위와 일치. 오류 아님. Backend empty 안내에 선택 게시판 범위를 명시하고 게시판 선택 확인 제안; 범위 자동 확대 금지. HTTP 회귀 테스트 1개 추가.
- 미래 수신 요청에서 '필라테스', '무료 운동 프로그램' 두 조건이 preferred, pending으로 정상 생성. 승인 화면까지 확인됐으나 실제 승인/저장/재시작 여부는 미확인. 두 조건에서 사용자가 요청한 모집 목적 누락: 결과 발표/시설 안내까지 넓어질 수 있음(실제 오추천 미확인). 프롬프트와 provider schema의 조건 텍스트 설명에 공유 목적과 개별 수식어 보존 추가. 필라테스에 무료 조건을 임의 전파하지 않음. 두 runner의 조건 보존/좁은 제외 회귀 테스트 4개 추가. 모델 응답 품질은 실제 Claude 재검증 필요. provider_parse에 topic/decision/search_mode 메타데이터만 추가해 guard 차단과 계획 누락 구분(입력/원문/키 미출력). 실제 DB 수정 및 유료 호출 없음.

## 2026-11-27 설계 정정: 사용자 게시판 선택 제거 (이전 범위 설명을 대체)
- 사용자 결정: 검색과 개인화 추천 모두 활성 수집 게시판 전체 대상. `user_sites`는 A 자체 데이터로 유지하되 B 조회/추천/이벤트/결과 카드에서 사용하지 않음. 기존 owner link는 인증 사용자와 B 데이터 소유권 확인에만 유지. `selected_site_ids` 내부 Core wire 필드는 Backend가 실제 전달한 후보의 출처 allowlist이며 사용자 선택을 의미하지 않음.
- Supabase migration `b_all_active_public_notice_scope` 적용. B 역할의 active sites/notices SELECT RLS를 전체 활성 공개 수집 공지로 변경, B 전용 user_sites SELECT 정책 및 열 grant 제거. A 기존 anon/authenticated 정책, A 데이터, 사용자 및 B 설정 데이터 유지. 제한 역할 실제 SQL에서 active posted 90일 유효 공지 1,187건(129개 출처), 장학금 본문/제목 일치 197건, 제목 일치 99건 확인. 직전 게시 또는 갱신 90일 기준 2,285/269/112와는 기간 의미가 다름. 비활성 출처 및 A write/선택 테이블 접근 차단 확인.
- 일반 검색 기본 기간은 게시일 최근 90일(기존 설정값 유지)로 수정; 재수집 updated_at으로 과거 공지를 최근 공지로 오인하지 않음. 추천은 신규/갱신 후보 조건과 예산/버전/마감 검증 유지. SQL title-group 일치 우선 후 게시일 내림차순 후보 최대30, Core BM25 rank 후에도 제목 일치 우선, 카드 최대5. 장학금 예시는 실제 2026-11-26 공지이며 정확한 top5는 로컬 검증 필요. 기존 필라테스 공지는 2025-12-24/2026-01-08 게시로 최근 90일에는 없을 수 있음; 역사 조회는 명시적 기간 사용. 원문 클릭/모델 품질 별도.
- 추천 변경 이벤트는 활성 출처 변경이면 모든 연결 owner를 dedup enqueue; pending/current/cards는 전체 활성 공지와 owner 별 버전/원문 검증. Worker는 비활성 유지, 유료 호출 없음. Opt-in preflight에서 실제 read-only recommendation SQL과 미매핑 owner 차단 검사. 기존 검색 smoke의 장학금 empty 기대를 실제 제목/URL/상세/설정 불변 검증으로 전환. 로컬 테스트 아직 실행하지 않음.

### 전체 활성 출처 검색 로컬 검증 (2026-11-27 18:59 KST)
- 사용자 제공 로그, f93dce7. B 전용 비밀번호 재설정 후 psql current_user=haksapick_b / current_database=postgres 확인. 앞선 28P01 인증 실패는 재시도 성공, 정확한 원인 미확정. 비밀값 기록 없음.
- Gradle bootJar BUILD SUCCESSFUL 8s(4 up-to-date), Python readiness, Spring Supabase profile 6.277s 기동, Hikari PostgreSQL 접속 및 Hibernate schema validate 정상. JWT/Proxy 보안 체크 6개 PASS. 실제 장학금 검색 HTTP 200 및 Core rank 200, Backend 921ms. 모든 반환 제목에 장학금 포함, HTTP URL 형식, synthetic=false, no_change. 상세 동일 ID 251ms, 미연결 subject 차단 143ms. 검색 전후 preference snapshot 동일. 종료 프롬프트 복귀 및 모든 harness PASS 확인.
- 검증 한계: Mock Core 및 결정적 검색 route, 실제 Claude 호출 0회. 제목/URL 전체 값은 로그에 출력되지 않아 실제 최종 순위 및 URL 접속, 브라우저 렌더링 미확인. 전체 Java/Core 회귀 및 수정 후 recommendation read-only preflight는 이 실행에 포함되지 않음. worker OFF. 다음: read-only recommendation SQL preflight 및 실제 사용자 승인/저장, 제한된 실데이터 추천 검증.

### 전체 출처 추천 preflight 및 실제 Claude 설정 저장 (2026-11-27)
- 사용자 제공 Gradle 로그: SupabaseReadPreflightTest --rerun-tasks BUILD SUCCESSFUL 19s, 5 tasks executed. XML 미제공으로 skipped 여부 및 개별 assertion 출력 미확인.
- 사용자 수동 화면 7장: 실제 Claude 연결 모드에서 장학금 모집/신청 안내 include preferred 및 장학생 선발 결과 발표 exclude required 제안. 검색 중 pending 유지, 장학금 실공지 5건/원문 링크 UI, 명시적 승인 및 새로고침 후 버전1/조건2개 확인. SQL로 개발 owner state_version=1, conditions_json 두 조건의 의미 및 polarity/strength 일치 직접 확인. 추천 job/result 0건, worker 미활성. 서버 재기동 복원/실제 Claude 호출 로그 및 지연/비용은 미확인.
- 실데이터 UI 품질 개선 항목: 5개 중 국가근로장학금 추가모집 3건이 서로 다른 게시판에 중복 게시됨. SQL 원문 표본은 신청 요건/기간/문의 일치하나 본문 완전성 차이 존재. 일부 A 원문에는 제목/작성자/조회수/등록일 또는 사이트 footer만 존재. 원본/해시 보존, 표시용 발췌 정리 및 사이트 표시명 사용 검토, 중복은 제목만으로 삭제 금지, 날짜/관련도 순위 조정은 별도 평가. 이 항목은 미수정. 일회성 검색이 승인된 추천 제외 조건을 자동 적용하지 않는 것은 정상.
- 다음: 실제 추천 입력/출력, DB 저장 및 근거 검증. 전체 worker를 바로 켜지 말고 승인된 조건 버전1과 소수 공개 공지에 대한 명시적 예산의 제한 실행으로 검증. C 알림 송신 금지. 

### 제한 실데이터 추천 pilot
사용자 승인 조건 버전1(장학금 모집 또는 신청 안내 include preferred, 장학생 선발 결과 발표 exclude required) 고정. 실제 원본 ID 3738(국가근로장학금 추가모집, 자격 미확인 → review 기대), 3683(학생성공장학금 사전선발, 11/26 12시 마감 → past 기대), 3783(도서관 독서 행사 → not_relevant 기대)의 원문 해시와 일치하는 경우에만 실행. 실제 장학생 결과 발표 공지는 조회 표본에서 확보하지 못해 제외 분류 실데이터 검증은 별도. 테스트는 결과/이력/공통분석을 개발 owner에 실제 커밋하며 worker/알림/C 전달 없음. 최초 실행만(기존 추천 결과/이력 있으면 중단; 실패도 기록되므로 무조건 재시도 금지). provider 호출 최대6회, 로컬 내부 예산 $1(청구 보장 아님), CI 금지, 명시 플래그 필요. Java 서비스의 직접 실행 및 원본/설정/응답/저장 검증이지 scheduler/worker lease/outbox 통합 검증이 아님. 모델 실제 분류 결과는 기대값과 비교하며 미일치도 이력에 보존. 아직 실행되지 않음.

### 실제 추천 pilot 1차 실패 및 개선 (2026-11-27 19:26 KST)
- 8add205 Java compile/test 기동 성공. 실제 Claude 공통 분석 3회, 사용자별 판단 0회. 3683 output 1024 token에서 max_tokens, parse 거부. 3738/3783 parse 성공 후 공통 검증 실패(원래 상세 코드 미기록, 원인 미확정). HTTP 200 status=failed. DB 제한 owner 버전1의 current 3건 및 history run 2090f272-71aa-4eae-a467-5bcd4eb89d58 3건 모두 analysis_error/analysis_failed, 삭제 금지. 예상 청구 추정 합계 $0.023392 (내부 보수 사용액 $0.034314), 실제 청구 미확인.
- 원문 직접 재확인: 3683 마감 '11/26(목) 12:00까지' 연도 없음, 3738 종료 '12. 2.(수) 18:00' 연도 없음, 3783 종료 '12. 18.(금)' 연도 없음. 기존 엄격한 날짜 계약상 3683 기대값 past→review로 정정(사용자 자격 및 마감 확인 필요). 이는 마감 판정 성공으로 보지 않음. 별도 명시 연도 과거 공지 검증 필요.
- 공통 출력 한도 1024→3072, 예산 reserve/settle/사전 검사 동일한 한도 적용, 대화 및 개인 판단 한도 불변. LangChain bind_tools raw 호출 후 자체 schema/source 검증으로 교체하여 eager parser traceback 방지. 프롬프트에 부분 날짜·짧은 원문 근거 사례 추가, 기존 날짜/근거 가드 유지. 고정 오류코드 로깅 추가. 새 코드 로컬 검증 전. 
- 명시 B_RETRY_FAILED_RECOMMENDATION_PILOT=1 에서만 기존 3건/이력 run 정확히 일치하는 상태에서 한 차례 재평가 허용. 최신 결과 갱신 + 새 이력 3건, 이전 이력 유지. 다른 데이터/설정/worker/알림 변경 없음. 재실행 6회/$1 제한 동일. 실패 시 무조건 반복 금지.

### 2차 pilot 부분 성공 (2026-11-27 19:30 KST)
- a017550: 공통 분석 2/3, 개인 판단 1/3, 호출 5회(추정 $0.041094, 보수 내부 $0.060288). 3738 review(관련 high, 자격/마감 unknown, 포함 matched 제외 not_matched), 3683 conditions dict_type, 3783 deadline_text_not_in_evidence. DB current 3개 및 이력 6개 확인(run 0f599b28-4d24-4bf6-b2a1-60867b643c64 및 기존 run). 실제 결제 미확인.
- provider conditions 배열이 명시 ID와 완전한 항목을 가진 경우에만 map 변환하고 기존 schema, 중복/누락/범위/근거 검증 유지. raw tool binding으로 eager parser 방지. 배열 형태였는지는 원본 미기록으로 미확정. 공통 분석의 모든 원문 인용이 정확하고 raw_text만 근거와 불일치할 경우 해당 마감의 날짜/시각/문구를 폐기하고 unknown으로 보수적 하향, 인용 근거와 나머지 검증 유지. 원문에 없는 인용은 여전히 실패. 성공/실패 사례 회귀 추가.
- B_RETRY_PARTIAL_RECOMMENDATION_PILOT=1에서만 두 번째 run/현재 3행 및 history 6행 검증 후 3683,3783만 재평가. 3738 성공 current 그대로 유지, 기존 이력 보존, 신규 2행 기대. worker/알림 비활성, 캐시 사용 가능. 로컬 상한 6회/$1 유지, 실제 대상 2건 최대 4회. 신규 코드 실행 전.

### 3차 pilot 부분 성공 (2026-11-27 19:33 KST)
- f32b742: 공통 분석 캐시 3683 재사용, 3783 마감 문구만 unknown 하향 성공. 3783 not_relevant 및 3738 기존 review 유지, 3683 conditions dict_type 재발. 3회 호출 추정 $0.023846, 보수 내부 $0.035257. DB current 3개/history 8개 확인(run f09f9e7c-ed54-4d09-976b-04ca270b7a1c). 정확한 조건 원본 타입 미확인.
- Provider tool schema를 명시 condition_id가 있는 고정 객체 배열로 변경(동적 키 제거). 기존 내부 map/domain 계약 및 evidence/coverage 검증 유지. 단일 제한 JSON 문자열 역직렬화 지원, 중복 키/유효하지 않은 JSON/누락/추가/위조 근거 거부. 조건 타입만 로그로 추가. 실제 형태와 성공 여부는 재실행 전 미확정. B_RETRY_LAST_RECOMMENDATION_PILOT=1은 history 8개 및 이전 두 성공 유지 확인 후 3683만 재평가. 최대 2회, 공통 분석 캐시 유효하면 1회. 원문/성공 결과/이력 보존. 신규 코드 로컬 테스트 미실행.

### 4차 pilot 근거 오류 및 참조 기반 개선 (2026-11-27 19:37 KST)
- 456cc46: 공통 캐시 적중, 실제 호출 1회, 12.297초, 추정 $0.009504 (보수 내부 $0.013828). conditions shape=list, dict_type 해소. judgment_evidence_not_in_source로 실패. 정확한 불일치 인용문은 로그에서 알 수 없음. DB current 3개(2개 정상, 3683 실패), history 9개, 최신 실패 run 38449710-5412-4039-8db8-63883778d117 직접 확인.
- Provider 전용 근거 필드를 정수 ID 배열로 교체. 코드가 제목/검증된 공통 분석 근거/제한된 원문 구간을 카탈로그로 제공하고 ID를 정확한 원문 인용으로 복원. 잘못된 ID/중복/문자열 ID/위조 기존 인용 거부. 기존 도메인/DB 계약과 원문 근거 검증 유지. 참조 일치가 의미적 타당성까지 보장하지는 않음. 3683만 재평가하도록 기존 last 플래그의 선행 이력 검증을 9건으로 갱신. 성공 결과/이력 보존. 로컬 회귀 및 실제 평가 미실행.

### 5차 pilot 성공 (2026-11-27 19:41 KST)
- 13ac73a, 사용자 로컬 회귀 test_recommendation_interpreters.py: 101 passed in 0.58s. SupabaseRecommendationPilotTest BUILD SUCCESSFUL 32s, 5 tasks executed, 1건 재평가 complete/succeeded=1/failed=0. Claude 공통 캐시 적중, 개인 판단 1회, input 6217/output 699, 8734ms, 추정 $0.009712(보수 내부 $0.015929), 실제 결제 미확인. 조건 배열→map 정규화 및 parse 성공. 3683 review/high/eligibility unknown/deadline unknown/include matched/exclude not_matched. 기존 두 성공 결과 동일성, 이력 10건, 설정 불변, 미연결 owner 접근 차단, 원문 동일성 assertion 통과. SQL 직접 조회 current 3개(3683 review, 3738 review, 3783 not_relevant, 모두 preference_version=1), job/outbox 0건 확인.
- 누적 3/3 기대 분류 일치(각기 다른 수정 revision에서 재평가한 개발 표본, 단일 최종 revision의 독립 정확도 평가 아님). 실제 추천 표시 bucket recommend, 명시 연도 마감 past, required exclude, worker lease/트리거/C 실제 전달은 이 pilot에서 검증하지 않음. 실데이터 검색 UI 개선 및 전체 회귀 재검증 필요. 자동 worker 활성화 전 개인화 정책 revision 갱신 및 기존 공통 분석 cache revision 검토, 처리량/비용 평가 필요. A/C 저장소와 데이터 미변경.

### 전체 회귀 (2026-11-27 19:43 KST)
- 사용자 로컬 45402c6: Core pytest 578 passed, 1 skipped (7.86s), Backend Gradle test BUILD SUCCESSFUL (14s, 1 executed/4 up-to-date), Frontend 44 passed/0 failed/0 skipped (0.973s), TypeScript typecheck 및 Vite build 성공 (732ms). Java 설치 경로 및 Gradle 9 호환 경고는 비차단. Backend 개별 테스트 수/skip 수는 콘솔만으로 미확인. 유료 pilot/실 DB opt-in tests는 기본 회귀와 분리.
- 검색 표시 변경 이후 실제 HTTP smoke 및 실 PostgreSQL worker/C 계약 검증은 다음 단계. 테스트 전용 rollback 트랜잭션으로 queue/lease/budget/result/history/outbox/C mock 연결 검증하도록 별도 opt-in 테스트 추가. 실제 의미 판단이나 C 운영 알림 전달 검증으로 간주하지 않는다.

### 실 PostgreSQL worker rollback 및 검색 회귀 (2026-11-27 19:46~19:48 KST)
- a07be4c, 사용자 로컬 SupabaseWorkerRollbackTest --rerun-tasks BUILD SUCCESSFUL 20s, 5 tasks executed, Spring/JPA 종료 로그 확인. 테스트 XML 및 개별 PASS stdout 미제공. 실제 PostgreSQL 및 Spring 서비스, 수동 worker.process, Mock Core rank/recommend와 Mock C receipt를 사용하는 rollback 통합 테스트. 별도 SQL 직접 확인: 개발 owner current 3/history 10, 전체 job/outbox 0, rollback-worker-smoke-v1 result/history 0, lease_token 보유 gate 0, KST 당일 예산 attempts 0. 합성 결과/이력/작업/알림/예산이 남지 않았다.
- test:supabase:search 2회 통과(19:46,19:48), Gradle 8s/7s, Java21.0.2, Supabase profile Hikari/PostgreSQL 연결 및 JPA 초기화. JWT/프록시 6개 검사 통과, 실공지 검색/원문 링크/상세 ID 보존/제목 우선/미연결 사용자 접근 차단/설정 불변 확인. Backend 검색/상세/미연결 처리 606/256/154ms, 재실행 595/257/142ms. Mock Core 및 실제 rank 사용, 무과금. 브라우저 표시/유사 게시 묶음 실제 결과 수/원문 링크 도달 가능성은 미검증. Java 경로, Gradle 호환 및 Node DEP0190 경고 비차단.
- B 독립 개발 범위 통합 준비 완료 수준. 실제 scheduler 상시 실행, A 이벤트 송신, C 실제 서비스/화면/알림, 최종 정책 revision 갱신 및 운영 비용/처리량은 미검증. C main 8253075와 A main d1a4a28 재확인. A/C 소스 미변경. 

### 2026-11-27 20:28–20:31 KST: 학적 정보 및 C 조회 계약 검증
- 사용자 로컬 전체 회귀(2d07419): Core 579 passed/1 skipped(10.63s), Backend BUILD SUCCESSFUL 31s, FE 46/46(1.269s), TypeScript/Vite 빌드 성공(1.24s). lint는 기존 pilot 빈 catch(no-empty)로 실패, 후속 ab98d16/d9f09f8에서 수정.
- 실DB SupabaseWorkerRollbackTest 확장판 두 차례 BUILD SUCCESSFUL 19s(20:29,20:30), 모두 5 tasks executed. 테스트 XML 미제공, 로컬 최초 pull 2d07419 확인; 이후 재실행의 정확한 HEAD 미제공이나 Java 테스트 코드 동일. 실제 DB에서 기존 배열형 설정 읽기, review 2건/비관련 제외, exact-ID/소유권 조회, 프로필 변경 버전 증가/조건 보존/이전 목록 무효화, 과거 추천 원문 조회, Worker와 C Mock 경계 검증. 종료 후 직접 SQL 확인: preference_version=1, storage_format=array, current=3/history=10, synthetic result/history=0, jobs/outbox=0, locked_gates=0, KST 당일 attempts=0. 신규 학적 정보와 합성 결과는 남지 않았다. 실제 Claude 학적 판단/실제 C 알림은 검증하지 않았다.
- d9f09f8 Draft PR #42 CI: [Quality Gate](https://github.com/HaksaPick/haksapick-chat/actions/runs/45990839677) 전체 success, [B-only checks](https://github.com/HaksaPick/haksapick-chat/actions/runs/45990839688) success. Core/Backend/FE/정책/전송 범위 검사, 실제 Spring–FastAPI 3/3, 브라우저 최초 학적 폼 표시·빈 선택 저장·조건 승인/재접속/사용자 분리, 스크롤 회귀 모두 통과. 유료 호출 없음. 신규 폼 비어 있지 않은 입력은 HTTP/FE 단위 검증 및 실제 DB rollback으로 검증했고 실제 브라우저 CI는 빈 프로필 저장 경로이다. 별도 search-fixture 브라우저 실행은 이번 CI에 포함되지 않았다.
