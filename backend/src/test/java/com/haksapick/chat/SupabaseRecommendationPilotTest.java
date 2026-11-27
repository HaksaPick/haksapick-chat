package com.haksapick.chat;

import java.util.*;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.jdbc.core.JdbcTemplate;
import com.haksapick.chat.RecommendationHandoff.*;
import static org.junit.jupiter.api.Assertions.*;

/** Explicit paid local pilot, never run in CI or with the worker. Commits development results only. */
@EnabledIfEnvironmentVariable(named="B_RUN_REAL_RECOMMENDATION_PILOT",matches="1")
@ActiveProfiles("supabase")
@SpringBootTest(properties={
    "spring.datasource.url=${B_JDBC_URL}",
    "spring.datasource.username=${B_DB_USER}",
    "spring.datasource.password=${B_DB_PASSWORD}",
    "spring.datasource.hikari.maximum-pool-size=2",
    "spring.jpa.hibernate.ddl-auto=validate",
    "spring.sql.init.mode=never",
    "haksapick.recommendation.worker-enabled=false",
    "haksapick.chat.notice-search-enabled=false",
    "haksapick.core.token=${HAKSAPICK_CORE_INTERNAL_TOKEN}",
    "haksapick.core.recommend-url=${B_CORE_RECOMMEND_URL}"
})
class SupabaseRecommendationPilotTest {
    private static final String OWNER="b-dev-supabase-20261127";
    @Autowired JdbcTemplate db;
    @Autowired PreferenceService preferences;
    @Autowired RecommendationExecutionService execution;
    @Autowired RecommendationResultStore results;
    @Autowired org.springframework.core.env.Environment env;

    @Test void evaluateThreeReviewedPublicNoticesAndPersistRealResults() {
        assertNull(System.getenv("CI"),"Local pilot only");
        assertEquals("haksapick_b",db.queryForObject("SELECT current_user",String.class));
        assertTrue(Boolean.TRUE.equals(db.queryForObject("SELECT NOT (rolsuper OR rolbypassrls) FROM pg_roles WHERE rolname=current_user",Boolean.class)));
        assertTrue(env.getRequiredProperty("haksapick.core.recommend-url").matches("http://127\\.0\\.0\\.1:[0-9]+/internal/haksapick/recommend"));
        boolean retry="1".equals(System.getenv("B_RETRY_FAILED_RECOMMENDATION_PILOT"));
        boolean partial="1".equals(System.getenv("B_RETRY_PARTIAL_RECOMMENDATION_PILOT"));
        boolean last="1".equals(System.getenv("B_RETRY_LAST_RECOMMENDATION_PILOT"));
        assertTrue((retry?1:0)+(partial?1:0)+(last?1:0)<=1);
        long oldHistory=last?9L:partial?6L:retry?3L:0L;
        assertEquals(retry||partial||last?3L:0L,count("b_recommendation_result"));
        assertEquals(oldHistory,count("b_recommendation_history"));
        if(retry) {
            assertEquals(3L,db.queryForObject("""
                SELECT count(*) FROM public.b_recommendation_result WHERE owner_id=? AND preference_version=1
                    AND origin='core' AND bucket='analysis_error' AND reason_codes='analysis_failed'
                    AND notice_id IN ('3738','3683','3783')
                """,Long.class,OWNER));
            assertEquals(3L,db.queryForObject("""
                SELECT count(*) FROM public.b_recommendation_history WHERE owner_id=? AND preference_version=1
                    AND run_id='2090f272-71aa-4eae-a467-5bcd4eb89d58' AND bucket='analysis_error'
                    AND notice_id IN ('3738','3683','3783')
                """,Long.class,OWNER));
        }
        if(partial) {
            assertEquals(3L,db.queryForObject("""
                SELECT count(*) FROM public.b_recommendation_result WHERE owner_id=? AND preference_version=1 AND origin='core'
                  AND ((notice_id='3738' AND bucket='review')
                    OR (notice_id='3683' AND bucket='analysis_error' AND reason_codes='recommendation_failed')
                    OR (notice_id='3783' AND bucket='analysis_error' AND reason_codes='analysis_failed'))
                """,Long.class,OWNER));
            assertEquals(3L,db.queryForObject("""
                SELECT count(*) FROM public.b_recommendation_history WHERE owner_id=? AND preference_version=1
                    AND run_id='0f599b28-4d24-4bf6-b2a1-60867b643c64'
                    AND ((notice_id='3738' AND bucket='review') OR (notice_id IN ('3683','3783') AND bucket='analysis_error'))
                """,Long.class,OWNER));
        }
        if(last) {
            assertEquals(1L,db.queryForObject("""
                SELECT count(*) FROM public.b_recommendation_history WHERE owner_id=? AND preference_version=1
                    AND run_id='38449710-5412-4039-8db8-63883778d117'
                    AND notice_id='3683' AND bucket='analysis_error'
                """,Long.class,OWNER));
            assertEquals(3L,db.queryForObject("""
                SELECT count(*) FROM public.b_recommendation_result WHERE owner_id=? AND preference_version=1 AND origin='core'
                  AND ((notice_id='3738' AND bucket='review')
                    OR (notice_id='3683' AND bucket='analysis_error' AND reason_codes='recommendation_failed')
                    OR (notice_id='3783' AND bucket='not_relevant'))
                """,Long.class,OWNER));
            assertEquals(2L,db.queryForObject("""
                SELECT count(*) FROM public.b_recommendation_history WHERE owner_id=? AND preference_version=1
                    AND run_id='f09f9e7c-ed54-4d09-976b-04ca270b7a1c'
                    AND ((notice_id='3683' AND bucket='analysis_error') OR (notice_id='3783' AND bucket='not_relevant'))
                """,Long.class,OWNER));
        }
        assertEquals(0L,count("b_recommendation_job"));
        assertEquals(0L,count("b_recommendation_outbox"));
        var snapshot=preferences.read(OWNER);
        assertEquals(1L,snapshot.preference_version());
        var conditions=snapshot.confirmed_preferences().conditions();
        assertEquals(2,conditions.size());
        assertTrue(conditions.stream().anyMatch(c->c.polarity().equals("include") && c.strength().equals("preferred") && c.text().equals("장학금 모집 또는 신청 안내 공지")));
        assertTrue(conditions.stream().anyMatch(c->c.polarity().equals("exclude") && c.strength().equals("required") && c.text().equals("장학생 선발 결과 발표 공지")));
        var work=new RecommendationWorkStore(db);
        Map<Long,String> hashes=Map.of(
            3738L,"b43fce5f5c4bdef9313a8a58a77cdce3a80a35842c29cad6ac30bc4f0c84c407",
            3683L,"bba057eb1fc43c1f750747b6e554eb3fd1da84cba94a16d63fc5ba397ed56164",
            3783L,"21d43630f34b4798519dacd68af9ce067e8d8ee02cb30922fea1ce236f1d37be");
        List<NoticeRow> rows=new ArrayList<>();
        for(long id:List.of(3738L,3683L,3783L)) {
            var row=work.current(OWNER,id).orElseThrow();
            assertEquals(hashes.get(id),row.content_hash(),"Reviewed source changed; stop before paid call");
            rows.add(row);
        }
        var source=new AuthorizedNotices(rows.stream().map(NoticeRow::site_id).distinct().toList(),rows);
        var before=results.readCurrent(OWNER,source);
        List<NoticeRow> target=last?rows.stream().filter(r->r.id().equals("3683")).toList():
                partial?rows.stream().filter(r->!r.id().equals("3738")).toList():rows;
        var run=execution.execute(OWNER,new AuthorizedNotices(target.stream().map(NoticeRow::site_id).distinct().toList(),target));
        int evaluated=target.size();
        System.out.println("PILOT execution="+run.status()+" succeeded="+run.succeeded()+" failed="+run.failed());
        var saved=results.readCurrent(OWNER,source);
        var history=results.readHistory(OWNER,0,10);
        assertEquals(3,saved.size());
        assertEquals(evaluated+oldHistory,history.size());
        for(var previous:before) {
            if(target.stream().noneMatch(r->r.id().equals(previous.id())))
                assertEquals(previous,saved.stream().filter(i->i.id().equals(previous.id())).findFirst().orElseThrow());
        }
        assertEquals(3L,count("b_recommendation_result"));
        assertEquals(evaluated+oldHistory,count("b_recommendation_history"));
        assertEquals(0L,count("b_recommendation_outbox"));
        assertEquals(0L,count("b_recommendation_job"));
        assertEquals(snapshot,preferences.read(OWNER));
        assertTrue(results.readCurrent("unmapped-"+UUID.randomUUID(),source).isEmpty());
        Map<String,String> expected=Map.of("3738","review","3683","review","3783","not_relevant");
        Map<String,String> actual=new TreeMap<>();
        for(var item:saved) actual.put(item.id(),item.bucket());
        if(retry) assertEquals(3,history.stream().filter(i->i.run_id().equals("2090f272-71aa-4eae-a467-5bcd4eb89d58") && i.bucket().equals("analysis_error")).count());
        assertEquals(evaluated,history.stream().filter(i->i.run_id().equals(run.runId())).count());
        for(var item:history) {
            if(!item.run_id().equals(run.runId())) continue;
            assertEquals(1L,item.preference_version());
            assertEquals("core",item.origin());
            assertTrue(expected.containsKey(item.notice_id()));
            var original=rows.stream().filter(r->r.id().equals(item.notice_id())).findFirst().orElseThrow();
            assertEquals(original.content_hash(),item.notice_version());
            assertEquals(original,work.current(OWNER,original.notice_id()).orElseThrow());
            actual.put(item.notice_id(),item.bucket());
            System.out.println("PILOT notice="+item.notice_id()+" expected="+expected.get(item.notice_id())+" actual="+item.bucket()+" reasons="+item.reason_codes());
            if(item.details()!=null) {
                System.out.println("PILOT relevance="+item.details().relevance()+" eligibility="+item.details().eligibility()+" deadline="+item.details().deadline_status()+" matches="+item.details().condition_matches().stream().map(DecisionDetailsMatch -> DecisionDetailsMatch.match()).toList());
            }
        }
        assertEquals("complete",run.status(),"Provider failure is explicitly stored; inspect before retry");
        assertEquals(expected,actual,"Pilot semantic judgment mismatch; results retained for review");
    }
    private long count(String table) {
        // Only constant B table names from this test.
        return db.queryForObject("SELECT count(*) FROM public."+table+" WHERE owner_id=?",Long.class,OWNER);
    }
}
