package com.haksapick.chat;

import com.haksapick.chat.ChatContract.*;
import com.haksapick.chat.RecommendationHandoff.*;
import java.util.*;
import org.springframework.beans.factory.ObjectProvider;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.mockito.ArgumentMatchers.*;

class RecommendationDeliveryWorkerTest {
    final RecommendationWorkStore jobs=mock(RecommendationWorkStore.class);
    final PreferenceService prefs=mock(PreferenceService.class);
    final RecommendationResultStore results=mock(RecommendationResultStore.class);
    final RecommendationNotificationPort port=mock(RecommendationNotificationPort.class);
    @SuppressWarnings("unchecked")
    final ObjectProvider<RecommendationNotificationPort> ports=mock(ObjectProvider.class);
    final RecommendationDeliveryWorker worker=new RecommendationDeliveryWorker(jobs,prefs,results,ports);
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
        when(port.deliver(c)).thenReturn(new RecommendationNotificationPort.Receipt(
                RecommendationNotificationPort.Status.CREATED, UUID.randomUUID()));
        worker.process(d,port);
        verify(port).deliver(c);
        verify(jobs).finishDelivery(d,"sent",null,0);
    }
    @Test void changedPreferenceAndRemovedScopeNeverSend() {
        var d=delivery();
        when(jobs.current("owner",1)).thenReturn(Optional.of(row()));
        when(prefs.read("owner")).thenReturn(new Snapshot(3,new Confirmed(List.of())));
        worker.process(d,port);
        when(jobs.current("owner",1)).thenReturn(Optional.empty());
        worker.process(d,port);
        verify(jobs,times(2)).finishDelivery(d,"skipped","stale_or_out_of_scope",0);
        verifyNoInteractions(port);
    }
    @Test void missingCAdapterDoesNotConsumeOutbox() {
        when(ports.getIfAvailable()).thenReturn(null);
        worker.tick();
        verifyNoInteractions(jobs);
    }

    @Test void ambiguousAdaptersDoNotConsumeOutbox() {
        when(ports.getIfAvailable()).thenThrow(new org.springframework.beans.factory.NoUniqueBeanDefinitionException(
                RecommendationNotificationPort.class,2,"ambiguous adapters"));
        worker.tick();
        verifyNoInteractions(jobs);
    }

    @Test void disabledStandaloneAdapterDoesNotConsumeOutbox() {
        when(ports.getIfAvailable()).thenReturn(port);
        when(port.available()).thenReturn(false);
        worker.tick();
        verifyNoInteractions(jobs);
    }

    @Test void internalAdapterIsCalledWithoutHttpConfiguration() {
        var d=delivery();
        when(ports.getIfAvailable()).thenReturn(port);
        when(port.available()).thenReturn(true);
        when(jobs.claimDelivery()).thenReturn(Optional.of(d));
        when(jobs.current("owner",1)).thenReturn(Optional.of(row()));
        when(prefs.read("owner")).thenReturn(new Snapshot(2,new Confirmed(List.of())));
        var c=new NotificationCandidate("owner","1",row().content_hash(),true,"이유");
        when(results.forC(eq("owner"),any())).thenReturn(new Presentation(List.of(),List.of(c)));
        when(port.deliver(c)).thenReturn(new RecommendationNotificationPort.Receipt(
                RecommendationNotificationPort.Status.DUPLICATE, UUID.randomUUID()));
        worker.tick();
        verify(port).deliver(c);
        verify(jobs).finishDelivery(d,"sent",null,0);
    }

    @Test void rejectedReceiptRetainsPendingForRetry() {
        var d=delivery();
        when(jobs.current("owner",1)).thenReturn(Optional.of(row()));
        when(prefs.read("owner")).thenReturn(new Snapshot(2,new Confirmed(List.of())));
        var c=new NotificationCandidate("owner","1",row().content_hash(),true,"이유");
        when(results.forC(eq("owner"),any())).thenReturn(new Presentation(List.of(),List.of(c)));
        when(port.deliver(c)).thenReturn(new RecommendationNotificationPort.Receipt(
                RecommendationNotificationPort.Status.SKIPPED,null));
        worker.process(d,port);
        verify(jobs).finishDelivery(d,"pending","delivery_failed",15);
        verify(jobs,never()).finishDelivery(eq(d),eq("sent"),any(),anyLong());
    }

    @Test void missingNotificationIdIsNotAnAcknowledgement() {
        assertFalse(new RecommendationNotificationPort.Receipt(
                RecommendationNotificationPort.Status.CREATED,null).confirmed());
    }
}
