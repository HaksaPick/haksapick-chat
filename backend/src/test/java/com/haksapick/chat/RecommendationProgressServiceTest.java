package com.haksapick.chat;

import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.web.server.ResponseStatusException;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class RecommendationProgressServiceTest {
    final RecommendationWorkStore jobs=mock(RecommendationWorkStore.class);
    final PreferenceService preferences=mock(PreferenceService.class);
    @SuppressWarnings("unchecked") final ObjectProvider<RecommendationWorker> workers=mock(ObjectProvider.class);
    final RecommendationWorker worker=mock(RecommendationWorker.class);
    final RecommendationProgressService service=new RecommendationProgressService(jobs,preferences,workers,"test-revision",30);
    RecommendationProgressServiceTest() {
        when(preferences.read("alice")).thenReturn(new ChatContract.Snapshot(2,new ChatContract.Confirmed(
            List.of(new ChatContract.Condition("c","notices","include","preferred","AI 인턴")))));
        when(jobs.acceptsOwner("alice")).thenReturn(true);
        when(workers.getIfAvailable()).thenReturn(worker);
    }
    void job(boolean completed,boolean processing,String error,long count,long failures,int daily) {
        when(jobs.progress("alice",2,"test-revision")).thenReturn(
                new RecommendationWorkStore.ProgressRow(completed,processing,error,count,failures,daily,null));
    }
    @Test void queuedAndProcessingAreReadOnlyAndScopedToCurrentOwnerAndPreferenceVersion() {
        job(false,false,null,0,0,0);
        assertEquals("queued",service.read("alice").state());
        job(false,true,null,1,0,1);
        assertEquals("processing",service.read("alice").state());
        verify(jobs,times(2)).progress("alice",2,"test-revision");
        verify(jobs,never()).enqueue(anyString());
        verifyNoInteractions(worker);
    }
    @Test void mismatchedDemoOwnerIsBlockedInsteadOfIndefinitelyQueuedAndLeaksNoOtherOwner() {
        job(false,false,null,0,0,0);
        when(jobs.acceptsOwner("alice")).thenReturn(false);
        var result=service.read("alice");
        assertEquals("blocked",result.state());assertEquals("worker_scope_mismatch",result.reason());
        verifyNoInteractions(workers,worker);
    }
    @Test void disabledWorkerAndLaunchAndSharedDailyCapsHaveDistinctReasons() {
        job(false,false,null,2,0,2);
        when(workers.getIfAvailable()).thenReturn(null);
        assertEquals("worker_unavailable",service.read("alice").reason());
        when(workers.getIfAvailable()).thenReturn(worker);
        when(jobs.scoped()).thenReturn(true);
        when(worker.launchLimitReached()).thenReturn(true);
        assertEquals("launch_attempt_limit",service.read("alice").reason());
        when(worker.launchLimitReached()).thenReturn(false);
        job(false,false,null,2,0,30);
        assertEquals("daily_budget_exhausted",service.read("alice").reason());
    }
    @Test void inFlightLastAttemptIsNotMisreportedAsBlockedAndCompletionSurvivesWorkerShutdown() {
        job(false,true,null,2,0,30);when(jobs.scoped()).thenReturn(true);when(worker.launchLimitReached()).thenReturn(true);
        assertEquals("processing",service.read("alice").state());
        job(true,false,null,3,1,30);when(workers.getIfAvailable()).thenReturn(null);
        var done=service.read("alice");assertEquals("completed",done.state());assertEquals(3,done.processedCount());assertEquals(1,done.failedCount());
    }
    @Test void retryAndFinalFailureAreDifferentAndUnapprovedUserGetsNoAnalysis() {
        job(false,false,"user_daily_call_limit",1,0,1);
        assertEquals("blocked",service.read("alice").state());
        assertEquals("user_daily_call_limit",service.read("alice").reason());
        job(false,false,"execution_failed",0,0,0);assertEquals("retrying",service.read("alice").state());
        job(true,false,"execution_failed",0,0,0);assertEquals("failed",service.read("alice").state());
        when(preferences.read("alice")).thenReturn(new ChatContract.Snapshot(0,new ChatContract.Confirmed(List.of())));
        assertEquals("no_conditions",service.read("alice").reason());
    }
    @Test void missingAndSyntheticDemoIdentitiesAreRejectedBeforeAnyQuery() {
        assertThrows(ResponseStatusException.class,()->service.read(null));
        assertThrows(ResponseStatusException.class,()->service.read("demo-user"));
        verifyNoInteractions(jobs,preferences,workers);
    }
}
