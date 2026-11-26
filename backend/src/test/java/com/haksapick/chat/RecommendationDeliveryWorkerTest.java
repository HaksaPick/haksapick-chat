package com.haksapick.chat;

import com.haksapick.chat.ChatContract.*;
import com.haksapick.chat.RecommendationHandoff.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.mockito.Mockito.*;
import static org.mockito.ArgumentMatchers.*;

class RecommendationDeliveryWorkerTest {
    final RecommendationWorkStore jobs=mock(RecommendationWorkStore.class);
    final PreferenceService prefs=mock(PreferenceService.class);
    final RecommendationResultStore results=mock(RecommendationResultStore.class);
    final RecommendationNotificationClient client=mock(RecommendationNotificationClient.class);
    final RecommendationDeliveryWorker worker=new RecommendationDeliveryWorker(jobs,prefs,results,client);
    private NoticeRow row() {
        return new NoticeRow(1,"site","공지","내용","https://example.edu/1","2026-11-26",
                RecommendationHandoff.hash("공지\n내용"));
    }
    private RecommendationWorkStore.Delivery delivery() {
        return new RecommendationWorkStore.Delivery("id","owner",1,RecommendationRecord.key("owner",2,row()),"lease",0);
    }
    @Test void sendsOnlyCurrentRecommendation() {
        var d=delivery();
        when(jobs.current("owner",1)).thenReturn(Optional.of(row()));
        when(prefs.read("owner")).thenReturn(new Snapshot(2,new Confirmed(List.of())));
        var c=new NotificationCandidate("owner","1",row().content_hash(),true,"이유");
        when(results.forC(eq("owner"),any())).thenReturn(new Presentation(List.of(),List.of(c)));
        worker.process(d);
        verify(client).deliver(c);
        verify(jobs).finishDelivery(d,"sent",null,0);
    }
    @Test void changedPreferenceAndRemovedScopeNeverSend() {
        var d=delivery();
        when(jobs.current("owner",1)).thenReturn(Optional.of(row()));
        when(prefs.read("owner")).thenReturn(new Snapshot(3,new Confirmed(List.of())));
        worker.process(d);
        when(jobs.current("owner",1)).thenReturn(Optional.empty());
        worker.process(d);
        verify(jobs,times(2)).finishDelivery(d,"skipped","stale_or_out_of_scope",0);
        verifyNoInteractions(client);
    }
    @Test void unconfiguredClientDoesNotConsumeOutbox() {
        when(client.configured()).thenReturn(false);
        worker.tick();
        verifyNoInteractions(jobs);
    }
}
