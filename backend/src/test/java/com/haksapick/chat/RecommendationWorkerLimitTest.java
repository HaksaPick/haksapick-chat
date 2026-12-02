package com.haksapick.chat;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class RecommendationWorkerLimitTest {
    @Test void expandedDailyLimitStillHasAHardUpperBound() {
        assertDoesNotThrow(()->new RecommendationWorker(mock(RecommendationWorkStore.class),mock(PreferenceService.class),
            mock(RecommendationCoreClient.class),mock(RecommendationExecutionService.class),new ObjectMapper(),"test",90,200,false));
        for (int invalid:new int[]{0,201}) assertThrows(IllegalArgumentException.class,
            ()->new RecommendationWorker(mock(RecommendationWorkStore.class),mock(PreferenceService.class),
                mock(RecommendationCoreClient.class),mock(RecommendationExecutionService.class),new ObjectMapper(),"test",90,invalid,false));
    }
    private RecommendationWorker worker(RecommendationWorkStore jobs) {
        return new RecommendationWorker(jobs,mock(PreferenceService.class),mock(RecommendationCoreClient.class),
                mock(RecommendationExecutionService.class),new ObjectMapper(),"test",90,30,false);
    }

    @Test void scopedWorkerStopsAtConfiguredLaunchCapBeforeClaimingMorePaidWork() {
        var jobs=mock(RecommendationWorkStore.class);
        when(jobs.scoped()).thenReturn(true);
        var worker=worker(jobs);
        ReflectionTestUtils.setField(worker,"scopedAttemptLimit",20);
        ReflectionTestUtils.setField(worker,"scopedAttempts",20);
        worker.validateScopedLimit();
        worker.tick();
        worker.tick();
        verify(jobs,never()).claim(anyInt());
    }

    @Test void increasingLaunchCapKeepsDailyCapAndOwnerSelectionInWorkStore() {
        var jobs=mock(RecommendationWorkStore.class);
        when(jobs.scoped()).thenReturn(true);
        when(jobs.claim(30)).thenReturn(Optional.empty());
        var worker=worker(jobs);
        ReflectionTestUtils.setField(worker,"scopedAttemptLimit",20);
        ReflectionTestUtils.setField(worker,"scopedAttempts",5);
        worker.tick();
        verify(jobs).claim(30);
    }

    @Test void invalidLaunchCapFailsStartup() {
        var worker=worker(mock(RecommendationWorkStore.class));
        for (int limit:new int[]{0,-1,31}) {
            ReflectionTestUtils.setField(worker,"scopedAttemptLimit",limit);
            assertThrows(IllegalArgumentException.class,worker::validateScopedLimit);
        }
    }

    @Test void unscopedServiceDoesNotStopAfterFiveUsersOrAttemptsAndKeepsSharedDailyCap() {
        var jobs=mock(RecommendationWorkStore.class);
        when(jobs.scoped()).thenReturn(false);
        when(jobs.claim(30)).thenReturn(Optional.empty());
        var worker=worker(jobs);
        ReflectionTestUtils.setField(worker,"scopedAttempts",20);
        worker.tick();
        verify(jobs).claim(30);
    }

    @Test void localServiceDoesNotAutomaticallyScanHistoricalUsersWhenRecoveryIsOff() {
        var jobs=mock(RecommendationWorkStore.class);
        var worker=worker(jobs);
        ReflectionTestUtils.setField(worker,"recoveryEnabled",false);
        worker.recovery();
        verifyNoInteractions(jobs);
    }
}
