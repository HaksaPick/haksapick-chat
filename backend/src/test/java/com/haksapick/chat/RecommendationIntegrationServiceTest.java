package com.haksapick.chat;

import java.time.Instant;
import java.util.List;
import com.haksapick.chat.RecommendationHandoff.RecommendationCard;
import org.junit.jupiter.api.Test;
import org.springframework.web.server.ResponseStatusException;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class RecommendationIntegrationServiceTest {
    final RecommendationWorkStore jobs=mock(RecommendationWorkStore.class);
    final RecommendationResultStore results=mock(RecommendationResultStore.class);
    final RecommendationIntegrationService service=new RecommendationIntegrationService(jobs,results,"test-v1");

    @Test void authenticatedOwnerCanEnqueueAndReadWithoutHttpOrServiceToken() {
        when(jobs.enqueue("alice")).thenReturn(true);
        var card=new RecommendationCard("1","공지","학사","학과","2026-11-26",
                "https://example.edu/1","이유",List.of(),"version",Instant.now());
        when(jobs.cards("alice","test-v1",2,0)).thenReturn(List.of(card,card));
        when(jobs.cardCount("alice","test-v1")).thenReturn(2L);
        service.enqueue("alice");
        var page=service.current("alice",0,1);
        assertEquals(List.of(card),page.items());
        assertTrue(page.hasMore());
        assertEquals(2L,page.totalCount());
        when(results.readHistory("alice",0,1)).thenReturn(List.of());
        assertTrue(service.history("alice",0,1).items().isEmpty());
        verify(jobs).enqueue("alice");
        verify(results).readHistory("alice",0,1);
    }

    @Test void exactIdLookupIsOwnerScopedAndDoesNotDependOnFirstPage() {
        var card=new RecommendationCard("123","공지","학사","학과","2026-11-26",
            "https://example.edu/123","이유",List.of(),"version",Instant.now(),"review",List.of("확인 필요"),null,null);
        when(jobs.card("alice","test-v1",123L)).thenReturn(java.util.Optional.of(card));
        var detail=new RecommendationHandoff.NoticeDetails("123","공지","본문","학사","학과","2026-11-26","https://example.edu/123","newversion");
        when(jobs.noticeDetails("alice","test-v1",123L)).thenReturn(java.util.Optional.of(detail));
        assertEquals(card,service.currentById("alice",123).orElseThrow());
        assertEquals(detail,service.noticeById("alice",123).orElseThrow());
        assertTrue(service.noticeById("bob",123).isEmpty());
        assertThrows(ResponseStatusException.class,()->service.currentById("alice",0));
    }
    @Test void demoAndMissingOwnerAndInvalidPageRejectedBeforeQuery() {
        assertEquals(403,assertThrows(ResponseStatusException.class,
                ()->service.current("demo-user",0,30)).getStatusCode().value());
        assertEquals(401,assertThrows(ResponseStatusException.class,
                ()->service.enqueue(null)).getStatusCode().value());
        assertEquals(400,assertThrows(ResponseStatusException.class,
                ()->service.history("alice",0,101)).getStatusCode().value());
        verifyNoInteractions(jobs,results);
    }
}
