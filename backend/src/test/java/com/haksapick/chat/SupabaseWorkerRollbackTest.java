package com.haksapick.chat;

import java.time.Instant;
import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.haksapick.chat.RecommendationHandoff.*;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.annotation.Rollback;
import org.springframework.test.context.transaction.AfterTransaction;
import org.springframework.transaction.annotation.Transactional;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.mockito.ArgumentMatchers.any;

/** Real PostgreSQL/Spring integration, mock semantic result and C port. Never commits or starts a scheduler. */
@EnabledIfEnvironmentVariable(named="B_RUN_SUPABASE_WORKER_SMOKE",matches="1")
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
    "haksapick.recommendation.policy-revision=rollback-worker-smoke-v1"
})
@Import(SupabaseWorkerRollbackTest.ManualBeans.class)
class SupabaseWorkerRollbackTest {
    static final String OWNER="b-dev-supabase-20261127", REV="rollback-worker-smoke-v1";
    @TestConfiguration
    static class ManualBeans {
        @Bean RecommendationWorkStore rollbackWorkStore(JdbcTemplate db) { return new RecommendationWorkStore(db); }
    }
    @Autowired JdbcTemplate db;
    @Autowired RecommendationWorkStore jobs;
    @Autowired PreferenceService prefs;
    @Autowired RecommendationExecutionService execution;
    @Autowired RecommendationResultStore results;
    @Autowired ObjectMapper json;
    @Autowired ObjectProvider<RecommendationNotificationPort> ports;
    @MockBean RecommendationCoreClient core;
    private Long initialResults, initialHistory;
    private Integer initialBudget;
    private boolean baselineCaptured;
    private com.haksapick.chat.ChatContract.Snapshot initialSnapshot;
    private long count(String sql) { return db.queryForObject(sql,Long.class); }
    private int budget() {
        return db.queryForObject("SELECT coalesce((SELECT attempts FROM public.b_recommendation_daily_budget WHERE day=(now() AT TIME ZONE 'Asia/Seoul')::date),0)",Integer.class);
    }
    @Test @Transactional @Rollback
    void queueWorkerAndDeliveryWithRealDbWithoutCommit() {
        assertNull(System.getenv("CI"),"local smoke only");
        assertEquals("haksapick_b",db.queryForObject("SELECT current_user",String.class));
        assertTrue(Boolean.TRUE.equals(db.queryForObject("SELECT NOT (rolsuper OR rolbypassrls) FROM pg_roles WHERE rolname=current_user",Boolean.class)));
        assertEquals(1L,count("SELECT count(*) FROM public.b_recommendation_owner_link"));
        assertEquals(1L,db.queryForObject("SELECT count(*) FROM public.b_recommendation_owner_link WHERE owner_id=?",Long.class,OWNER));
        assertEquals(0L,count("SELECT count(*) FROM public.b_recommendation_job"));
        assertEquals(0L,count("SELECT count(*) FROM public.b_recommendation_outbox"));
        assertEquals(1L,count("SELECT count(*) FROM public.b_recommendation_worker_gate WHERE id=1 AND (lease_until IS NULL OR lease_until<=now())"));
        initialResults=count("SELECT count(*) FROM public.b_recommendation_result");
        initialHistory=count("SELECT count(*) FROM public.b_recommendation_history");
        initialBudget=budget();
        assertTrue(initialBudget<100);
        baselineCaptured=true;
        int cap=initialBudget+1;
        var snapshot=prefs.read(OWNER);
        initialSnapshot=snapshot;
        var actual=new RecommendationIntegrationService(jobs,results,"2026-11-27-v1");
        var actualPage=actual.current(OWNER,0,10);
        assertEquals(2L,actualPage.totalCount());
        assertEquals(Set.of("3683","3738"),actualPage.items().stream().map(RecommendationCard::id).collect(java.util.stream.Collectors.toSet()));
        assertTrue(actualPage.items().stream().allMatch(c->"review".equals(c.bucket()) && !c.checkItems().isEmpty()));
        assertTrue(actual.currentById(OWNER,3783L).isEmpty());
        assertTrue(actual.noticeById(OWNER,3683L).isPresent());
        assertTrue(actual.noticeById("unmapped-smoke-owner",3683L).isEmpty());
        assertEquals(1L,snapshot.preference_version());
        assertEquals(2,snapshot.confirmed_preferences().conditions().size());
        assertTrue(snapshot.confirmed_preferences().conditions().stream().anyMatch(c->"include".equals(c.polarity()) && "preferred".equals(c.strength())));
        assertTrue(snapshot.confirmed_preferences().conditions().stream().anyMatch(c->"exclude".equals(c.polarity()) && "required".equals(c.strength())));
        var cService=new RecommendationIntegrationService(jobs,results,REV);
        cService.enqueue(OWNER);
        cService.enqueue(OWNER);
        assertEquals(1L,count("SELECT count(*) FROM public.b_recommendation_job WHERE generation=1 AND completed_generation=0"));
        var claim=jobs.claim(cap).orElseThrow();
        assertEquals(OWNER,claim.owner());
        assertTrue(jobs.claim(cap).isEmpty());
        // Simulate an A update during an active generation.
        assertEquals(1,jobs.enqueueChanged(List.of(3738L)));
        assertEquals(1L,count("SELECT count(*) FROM public.b_recommendation_job WHERE generation=2 AND completed_generation=0"));
        doAnswer(call->{
            RankRequest req=call.getArgument(0);
            var rank=json.createObjectNode().put("positive_count",req.notices().size());
            var ids=rank.putArray("notice_ids");
            req.notices().forEach(r->ids.add(r.id()));
            return rank;
        }).when(core).rank(any());
        doAnswer(call->syntheticPositive(call.getArgument(0))).when(core).recommend(any(), org.mockito.ArgumentMatchers.anyString());
        // Manual tick, real queue/lease/source/write logic, never a scheduler or real model.
        var worker=new RecommendationWorker(jobs,prefs,core,execution,json,REV,90,cap,false);
        worker.process(claim);
        verify(core,times(1)).rank(any());
        verify(core,times(1)).recommend(any(), org.mockito.ArgumentMatchers.anyString());
        assertEquals(cap,budget());
        assertTrue(jobs.claim(cap).isEmpty(),"daily cap");
        assertEquals(initialHistory+1,count("SELECT count(*) FROM public.b_recommendation_history"));
        assertEquals(1L,count("SELECT count(*) FROM public.b_recommendation_outbox WHERE state='pending'"));
        assertEquals(1L,count("SELECT count(*) FROM public.b_recommendation_job WHERE generation=2 AND completed_generation=0 AND lease_token IS NULL"));
        var page=cService.current(OWNER,0,10);
        assertEquals(1,page.items().size());
        var card=page.items().get(0);
        assertEquals("recommend",cService.history(OWNER,0,1).items().get(0).bucket());
        assertTrue(cService.current("unmapped-smoke-owner",0,10).items().isEmpty());
        var port=mock(RecommendationNotificationPort.class);
        when(port.deliver(any())).thenReturn(new RecommendationNotificationPort.Receipt(RecommendationNotificationPort.Status.CREATED,UUID.randomUUID()));
        var delivery=jobs.claimDelivery().orElseThrow();
        new RecommendationDeliveryWorker(jobs,prefs,results,ports).process(delivery,port);
        verify(port).deliver(argThat(candidate->OWNER.equals(candidate.user_id()) && card.id().equals(candidate.notice_id()) && candidate.notify_candidate()));
        assertEquals(1L,count("SELECT count(*) FROM public.b_recommendation_outbox WHERE state='sent'"));
        assertTrue(jobs.claimDelivery().isEmpty());
        assertEquals(snapshot,prefs.read(OWNER));
        long noticeId=Long.parseLong(card.id());
        assertEquals(1L,page.totalCount());
        assertEquals(card,cService.currentById(OWNER,noticeId).orElseThrow());
        assertEquals(card.title(),cService.noticeById(OWNER,noticeId).orElseThrow().title());
        var updated=prefs.saveProfile(OWNER,snapshot.preference_version(),new com.haksapick.chat.ChatContract.AcademicProfile("검증 학과",4,"enrolled",120,null,null));
        assertEquals(2L,updated.preference_version());
        assertEquals(snapshot.confirmed_preferences(),updated.confirmed_preferences());
        assertEquals(updated,prefs.read(OWNER));
        assertEquals(0L,cService.current(OWNER,0,10).totalCount());
        assertTrue(cService.currentById(OWNER,noticeId).isEmpty());
        assertTrue(cService.noticeById(OWNER,noticeId).isPresent());
        System.out.println("PASS: real PostgreSQL queue, generation, gate, budget, persistence, C current/history and mock C receipt");
    }
    @AfterTransaction
    void verifyRollback() {
        if(!baselineCaptured)return;
        assertEquals(0L,count("SELECT count(*) FROM public.b_recommendation_job"));
        assertEquals(0L,count("SELECT count(*) FROM public.b_recommendation_outbox"));
        assertEquals(initialResults.longValue(),count("SELECT count(*) FROM public.b_recommendation_result"));
        assertEquals(initialHistory.longValue(),count("SELECT count(*) FROM public.b_recommendation_history"));
        assertEquals(initialBudget.intValue(),budget());
        if(initialSnapshot!=null) assertEquals(initialSnapshot,prefs.read(OWNER));
        assertEquals(0L,count("SELECT count(*) FROM public.b_recommendation_result WHERE policy_revision='rollback-worker-smoke-v1'"));
        System.out.println("PASS: rollback confirmed; no persistent synthetic recommendation, job, outbox or budget change");
    }
    private ObjectNode syntheticPositive(CoreRequest request) {
        assertEquals(1,request.notices().size());
        var row=request.notices().get(0);
        var batch=json.createObjectNode().put("preference_version",request.preference_version()).put("input_count",1)
                .put("evaluated_at",Instant.now().toString()).put("status","complete")
                .put("retrieval_used","bm25_dictionary_bigram").put("retrieval_positive_count",1).putNull("retrieval_fallback_reason");
        batch.putArray("excluded_notice_ids"); batch.putArray("failures");
        var item=batch.putArray("results").addObject().put("notice_id",row.id()).put("notice_version",row.content_hash())
                .put("content_sha256",row.digest()).put("source_url",row.url()).put("preference_version",request.preference_version())
                .put("primary_bucket","recommend").put("relevance","high").put("eligibility","not_applicable")
                .put("deadline_status","not_applicable").put("exclusion_match","none")
                .put("required_include_match",false).put("preferred_exclude_match",false);
        item.putArray("reason_codes").add("relevant_and_no_known_blocker");
        var deadline=item.putObject("deadline").put("kind","not_applicable").putNull("date").putNull("local_time").putNull("raw_text");
        deadline.putArray("evidence").addObject().put("field","title").put("quote",row.title());
        var judgment=item.putObject("judgment").put("notice_id",row.id()).put("relevance","high")
                .put("eligibility","not_applicable").put("relevance_reason","합성 검증 응답").put("eligibility_reason","합성 검증 응답").put("condition_conflict",false);
        judgment.putArray("profile_fields");
        judgment.putArray("relevance_evidence").addObject().put("field","title").put("quote",row.title());
        judgment.putArray("eligibility_evidence").addObject().put("field","title").put("quote",row.title());
        var conditions=judgment.putArray("conditions");
        request.confirmed_preferences().conditions().forEach(c->conditions.addObject().put("condition_id",c.condition_id())
                .put("match","include".equals(c.polarity())?"matched":"not_matched").put("reason","합성 검증 응답")
                .putArray("evidence").addObject().put("field","title").put("quote",row.title()));
        return batch;
    }
}
