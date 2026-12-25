package com.haksapick.chat;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.haksapick.chat.ChatContract.*;
import com.haksapick.chat.RecommendationHandoff.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.mockito.ArgumentMatchers.*;

class RecommendationWorkerTest {
    final RecommendationWorkStore jobs=mock(RecommendationWorkStore.class);
    final PreferenceService prefs=mock(PreferenceService.class);
    final RecommendationCoreClient core=mock(RecommendationCoreClient.class);
    final RecommendationExecutionService exec=mock(RecommendationExecutionService.class);
    final ObjectMapper json=new ObjectMapper();
    final RecommendationWorker worker=new RecommendationWorker(jobs,prefs,core,exec,json,"test-v1",90,30,false);
    final RecommendationWorkStore.Claim claim=new RecommendationWorkStore.Claim("owner",1,"claim",0);
    final Snapshot snapshot=new Snapshot(2,new Confirmed(List.of(new Condition("c","notices","include","preferred","인턴"))));
    private NoticeRow row(long id) {
        String t="인턴 모집",b="내용";
        return new NoticeRow(id,"site",t,b,"https://example.edu/"+id,"2026-11-26",
                RecommendationHandoff.hash(t+"\n"+b));
    }
    private com.fasterxml.jackson.databind.JsonNode rankResponse(String... ids) {
        var node=json.createObjectNode().put("positive_count",ids.length);
        var array=node.putArray("notice_ids");
        for (String id:ids) array.add(id);
        return node;
    }
    @Test void emptyOrAlreadyEvaluatedDoesNotCallCore() {
        when(prefs.read("owner")).thenReturn(snapshot);
        when(jobs.pending("owner",2,"test-v1",90,false)).thenReturn(List.of());
        worker.process(claim);
        verifyNoInteractions(core,exec);
        verify(jobs).finish(claim,false,null,0);
    }
    @Test void rankingUsesOneNoticeAndReservesBeforeInference() {
        when(prefs.read("owner")).thenReturn(snapshot);
        when(jobs.pending("owner",2,"test-v1",90,false)).thenReturn(List.of(row(1),row(2)));
        when(core.rank(any())).thenReturn(rankResponse("2","1"));
        when(jobs.reserve(claim,30)).thenReturn(true);
        when(exec.execute(eq("owner"),any(),eq(snapshot),eq(claim))).thenReturn(new Execution("complete",1,1,0));
        worker.process(claim);
        var order=inOrder(jobs,core,exec);
        order.verify(core).rank(any());
        order.verify(jobs).reserve(claim,30);
        order.verify(exec).execute(eq("owner"),eq(new AuthorizedNotices(List.of("site"),List.of(row(2)))),eq(snapshot),eq(claim));
        verify(jobs).finish(claim,true,null,2);
    }
    @Test void userDailyLimitWaitsForNextKoreanDayWithoutClosingTheJob() {
        var exhausted=new RecommendationWorkStore.Claim("owner",1,"claim",9);
        when(prefs.read("owner")).thenReturn(snapshot);
        when(jobs.pending("owner",2,"test-v1",90,false)).thenReturn(List.of(row(1)));
        when(core.rank(any())).thenReturn(rankResponse("1"));
        when(jobs.reserve(exhausted,30)).thenReturn(true);
        when(exec.execute(eq("owner"),any(),eq(snapshot),eq(exhausted))).thenThrow(
                new org.springframework.web.server.ResponseStatusException(
                        org.springframework.http.HttpStatus.TOO_MANY_REQUESTS,"user_daily_cost_limit"));
        var zone=java.time.ZoneId.of("Asia/Seoul");
        var before=java.time.ZonedDateTime.now(zone);
        worker.process(exhausted);
        var delay=org.mockito.ArgumentCaptor.forClass(Long.class);
        verify(jobs).finish(eq(exhausted),eq(true),eq("user_daily_cost_limit"),delay.capture());
        assertTrue(before.plusSeconds(delay.getValue()).toLocalDate().isAfter(before.toLocalDate()));
        assertTrue(delay.getValue()<=86_405);
    }
    @Test void budgetExhaustionAndForgedRankNeverCallPaidExecution() {
        when(prefs.read("owner")).thenReturn(snapshot);
        when(jobs.pending("owner",2,"test-v1",90,false)).thenReturn(List.of(row(1)));
        when(core.rank(any())).thenReturn(rankResponse("1"));
        when(jobs.reserve(claim,30)).thenReturn(false);
        worker.process(claim);
        verify(jobs).finish(claim,true,"daily_budget_exhausted",300);
        when(core.rank(any())).thenReturn(rankResponse("99"));
        worker.process(claim);
        verify(jobs).finish(claim,true,"execution_failed",30);
        verifyNoInteractions(exec);
    }
    @Test void lexicalMissIsDeferredNotClassifiedNegativeAndDueMissCanRun() {
        var deferring=new RecommendationWorker(jobs,prefs,core,exec,json,"test-v1",90,30,true);
        when(prefs.read("owner")).thenReturn(snapshot);
        when(jobs.pending("owner",2,"test-v1",90,true)).thenReturn(List.of(row(1)));
        var rank=json.createObjectNode().put("positive_count",0);
        rank.putArray("notice_ids").add("1");
        when(core.rank(any())).thenReturn(rank);
        when(jobs.deferLexicalMisses(claim,snapshot,List.of(row(1)),"test-v1")).thenReturn(List.of());
        deferring.process(claim);
        verifyNoInteractions(exec);
        verify(jobs,never()).reserve(any(),anyInt());
        when(jobs.deferLexicalMisses(claim,snapshot,List.of(row(1)),"test-v1")).thenReturn(List.of(row(1)));
        when(jobs.reserve(claim,30)).thenReturn(true);
        when(exec.execute(eq("owner"),any(),eq(snapshot),eq(claim))).thenReturn(new Execution("complete",1,1,0));
        deferring.process(claim);
        verify(exec).execute(eq("owner"),any(),eq(snapshot),eq(claim));
    }
    @Test void noPositiveInterestDoesNotAnalyze() {
        when(prefs.read("owner")).thenReturn(new Snapshot(0,new Confirmed(List.of())));
        worker.process(claim);
        verifyNoInteractions(core,exec);
        verify(jobs).finish(claim,false,null,0);
    }
}
