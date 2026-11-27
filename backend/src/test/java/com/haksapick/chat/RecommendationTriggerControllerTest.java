package com.haksapick.chat;

import java.time.Instant;
import java.util.*;
import org.junit.jupiter.api.Test;
import org.springframework.security.authentication.TestingAuthenticationToken;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.server.ResponseStatusException;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class RecommendationTriggerControllerTest {
    final RecommendationWorkStore jobs=mock(RecommendationWorkStore.class);
    final RecommendationResultStore results=mock(RecommendationResultStore.class);
    final RecommendationIntegrationService integration=new RecommendationIntegrationService(jobs,results,"test-v1");
    final RecommendationTriggerController controller=new RecommendationTriggerController(jobs,integration);

    private Jwt jwt(String owner) {
        return Jwt.withTokenValue("test-token").header("alg","none").subject(owner)
                .issuedAt(Instant.now()).expiresAt(Instant.now().plusSeconds(60)).build();
    }
    @Test void refreshOnlyUsesAuthenticatedSubject() {
        when(jobs.enqueue("alice")).thenReturn(true);
        assertEquals(true,controller.refresh(jwt("alice")).get("queued"));
        verify(jobs).enqueue("alice");
        assertEquals(409,assertThrows(ResponseStatusException.class,
                ()->controller.refresh(jwt("unlinked"))).getStatusCode().value());
        assertEquals(403,assertThrows(ResponseStatusException.class,
                ()->controller.refresh(jwt("demo-user"))).getStatusCode().value());
    }
    @Test void onlyServiceScopeCanEnqueueNoticeChanges() {
        var event=new RecommendationTriggerController.NoticeEvent(List.of(1L,2L));
        assertEquals(403,assertThrows(ResponseStatusException.class,
                ()->controller.changed(new TestingAuthenticationToken("user","x","SCOPE_read"),event)).getStatusCode().value());
        verifyNoInteractions(jobs);
        when(jobs.enqueueChanged(List.of(1L,2L))).thenReturn(1);
        assertEquals(1,controller.changed(new TestingAuthenticationToken("crawler","x","SCOPE_recommendation:enqueue"),event).get("queuedOwners"));
    }
}
