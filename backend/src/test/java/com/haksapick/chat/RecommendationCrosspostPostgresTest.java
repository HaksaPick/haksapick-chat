package com.haksapick.chat;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import static org.junit.jupiter.api.Assertions.*;

/** Synthetic VALUES only, against the disposable loopback PostgreSQL CI service. */
@EnabledIfEnvironmentVariable(named="HAKSAPICK_CROSSPOST_TEST_DB",matches="1")
class RecommendationCrosspostPostgresTest {
    private final JdbcTemplate db = new JdbcTemplate(new DriverManagerDataSource(
            "jdbc:postgresql://127.0.0.1:5432/haksapick_test",
            "haksapick_test", "local-ci-only"));
    private static final String TITLE="대전교육서포터즈단 대학생(겨울방학) 재능기부(봉사활동) 희망자 모집 안내";
    private static final String INTRO="대전광역시에서 운영하는 교육기부 공동체인「대전교육서포터즈단」에서 대학생 재능기부(봉사활동) 사업을 추진";
    private static final String DETAILS="""
        가. 모집대상: 대전ㆍ충청권 소재 대학교 대학생(재학생, 휴학생)
        나. 활동기간: 2027. 1.~ 2월말까지(학교 겨울방학 중)
        다. 활동분야: 캠프, 학습지도, 도서관, 행정, 교무, 보건, 급식지원 업무 등
        라. 신청방법: 2026. 12. 8.(화)까지 이메일(volunteer@korea.kr) 직접 신청(붙임1 참고)
        """.strip();
    private String key(String title,String body,String day) {
        return db.queryForObject("SELECT "+RecommendationCrosspost.key("n")+
            " FROM (VALUES (CAST(? AS text),CAST(? AS text),CAST(? AS date))) n(title,body,posted_at)",
            String.class,title,body,day);
    }
    @Test void recognizedCopiesMatchButChangedConditionsAndDatesDoNot() {
        String a=INTRO+"하여 안내드립니다.\n"+DETAILS+
            "\n붙임 1. 2026학년도 겨울방학 대학생 재능기부(봉사활동) 안내문 1부."+
            "\n2. 2026학년도 겨울방학 대학생 재능기부(봉사활동) 신청 대상학교 현황 1부.";
        String b=INTRO+"하니, 관심있는 학생들의 참여 바랍니다.\n"+
            DETAILS.replace("가. ","1. ").replace("나. ","2. ").replace("다. ","3. ").replace("라. ","4. ");
        String day="2026-11-27", k=key(TITLE,a,day);
        assertEquals(k,key("[기타] "+TITLE,b,day));
        assertNotEquals(k,key(TITLE,b.replace("재학생, 휴학생","재학생"),day));
        assertNotEquals(k,key(TITLE,b.replace("12. 8.","12. 9."),day));
        assertNotEquals(k,key(TITLE,b+"\n추가 자격: 3학년 이상",day));
        assertEquals(k,key(TITLE,b,"2026-11-28")); // same explicit application/activity dates
        assertEquals(key("일반 공지","본문","2026-11-27"),key("[공지] 일반 공지","본문","2026-11-27"));
        assertNotEquals(key("일반 공지","본문","2026-11-27"),key("일반 공지","다른 본문","2026-11-27"));
        assertNotEquals(key("일반 공지","본문","2026-11-27"),key("일반 공지","본문","2026-11-28"));
        // Without explicit event years, do not group across publication days.
        String undated=b.replace("2027. 1.","1.").replace("2026. 12.","12.");
        assertNotEquals(key(TITLE,undated,day),key(TITLE,undated,"2026-11-28"));
    }

    @Test void exchangeCopiesAcrossDaysKeepApplicationDetailsInKey() {
        String title="2026학년도 겨울 계절학기 특별 파견 학생 모집(영국 예시대학)";
        String body="""
            가. 파견프로그램명: 영국 예시대학교 2026 겨울 계절학기 파견
            나. 모집인원: 7명
            다. 파견기간: 2026학년도 겨울 계절학기 (2027. 2. 1. ~ 2. 12.)
            라. 파견장학금: 1인당 2,000,000원
            마. 지원서 접수: 2026. 11. 29.(일)까지
            바. 접수방법 : 온라인접수(https://example.org/form)
            사. 합격자 발표: 2026. 12. 4.(금) 18:00 예정
            """.strip();
        String intro="1. 관련: 국제교류과-12345(2026.11.25.)호「겨울 계절학기 특별 파견 학생 모집」\n"+
            "2. 국제화 지수 상승 및 글로벌 인재 양성을 위하여 2026학년도 겨울 계절학기에 해외 자매대학으로 파견할 학생들을 아래와 같이 특별 모집하고 있습니다.\n";
        String attachment="\n붙임 1. 2026 겨울 계절학기 특별 파견 학생 모집 공고 1부.\n"+
            "2. 파견대학 목록 1부.\n3. 파견프로그램 정보 1부.";
        String original=key(title,body+attachment,"2026-11-26");
        assertEquals(original,key(title+" 안내",intro+body,"2026-11-27"));
        assertNotEquals(original,key(title,body.replace("2,000,000원","1,000,000원"),"2026-11-27"));
        assertNotEquals(original,key(title,body.replace("example.org/form","example.org/other"),"2026-11-27"));
        assertNotEquals(original,key(title,body+"\n자격: 3학년 이상","2026-11-27"));
    }

    @Test void pendingUsesOnlyGrantedSourceColumns() throws Exception {
        // Disposable CI PostgreSQL only. All DDL/fixtures/role changes are rolled
        // back on one connection; no connection to the shared service database.
        try (var connection = java.sql.DriverManager.getConnection(
                "jdbc:postgresql://127.0.0.1:5432/haksapick_test",
                "haksapick_test", "local-ci-only")) {
            connection.setAutoCommit(false);
            var single = new org.springframework.jdbc.datasource.SingleConnectionDataSource(connection, true);
            var sql = new JdbcTemplate(single);
            try {
                sql.execute("CREATE ROLE b_crosspost_reader NOLOGIN");
                sql.execute("CREATE TABLE public.sites(site_id text PRIMARY KEY,is_active boolean)");
                sql.execute("""
                    CREATE TABLE public.notices(
                      notice_id bigint PRIMARY KEY,site_id text,title text,body text,url text,
                      posted_at date,updated_at timestamptz,content_hash text,author text,article_no text)
                    """);
                sql.execute("CREATE TABLE public.b_user_preference(owner_id text PRIMARY KEY,conditions_json text NOT NULL DEFAULT '[]')");
                sql.execute("""
                    CREATE TABLE public.b_recommendation_result(
                      owner_id text,notice_id text,notice_version text,site_id text,posted_at text,
                      content_sha256 text,preference_version bigint,policy_revision text,origin text,
                      bucket text,evaluated_at timestamptz)
                    """);
                sql.execute("""
                    CREATE TABLE public.b_recommendation_deferred(
                      owner_id text,notice_id text,notice_version text,site_id text,posted_at text,
                      content_sha256 text,preference_version bigint,policy_revision text,not_before timestamptz)
                    """);
                sql.execute("INSERT INTO public.sites VALUES ('site-a',true),('site-b',true)");
                sql.execute("INSERT INTO public.b_user_preference(owner_id) VALUES ('test-owner')");
                String body=INTRO+"하여 안내드립니다.\n"+DETAILS;
                String copy=INTRO+"하니, 관심있는 학생들의 참여 바랍니다.\n"+
                        DETAILS.replace("가. ","1. ").replace("나. ","2. ").replace("다. ","3. ").replace("라. ","4. ");
                String insert="""
                    INSERT INTO public.notices(notice_id,site_id,title,body,url,posted_at,updated_at,content_hash)
                    VALUES (?,?,?,?,?,(now() AT TIME ZONE 'Asia/Seoul')::date,now(),?)
                    """;
                sql.update(insert,1L,"site-a",TITLE,body,"https://example.org/a",
                        RecommendationHandoff.hash(TITLE+"\n"+body));
                sql.update(insert,2L,"site-b",TITLE,copy,"https://example.org/b",
                        RecommendationHandoff.hash(TITLE+"\n"+copy));
                sql.execute("GRANT USAGE ON SCHEMA public TO b_crosspost_reader");
                sql.execute("GRANT SELECT(site_id,is_active) ON public.sites TO b_crosspost_reader");
                sql.execute("""
                    GRANT SELECT(notice_id,site_id,title,body,url,posted_at,updated_at,content_hash)
                    ON public.notices TO b_crosspost_reader
                    """);
                sql.execute("""
                    GRANT SELECT ON public.b_user_preference,public.b_recommendation_result,
                        public.b_recommendation_deferred TO b_crosspost_reader
                    """);
                sql.execute("SET LOCAL ROLE b_crosspost_reader");
                assertFalse(Boolean.TRUE.equals(sql.queryForObject(
                        "SELECT has_column_privilege(current_user,'public.notices','author','SELECT')",
                        Boolean.class)));
                var rows = new RecommendationWorkStore(sql).pending("test-owner",3L,"test-revision",90,false);
                assertEquals(1,rows.size());
                assertEquals(TITLE,rows.get(0).title());
            } finally {
                connection.rollback();
            }
        }
    }

}
