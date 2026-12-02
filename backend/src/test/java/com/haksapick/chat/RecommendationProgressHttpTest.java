package com.haksapick.chat;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.test.web.servlet.MockMvc;
import static org.mockito.Mockito.*;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.jwt;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(properties="spring.datasource.url=jdbc:h2:mem:test-recommendation-progress;MODE=PostgreSQL;DATABASE_TO_LOWER=TRUE;DEFAULT_NULL_ORDERING=HIGH;DB_CLOSE_DELAY=-1")
@AutoConfigureMockMvc
class RecommendationProgressHttpTest {
    @Autowired MockMvc mvc;
    @MockBean RecommendationProgressService progress;

    @Test void anonymousReadIsRejected() throws Exception {
        mvc.perform(get("/api/tools/haksapick/me/notices/status")).andExpect(status().isUnauthorized());
        verifyNoInteractions(progress);
    }
    @Test void authenticatedSubjectIsUsedAndClientOwnerCannotSelectAnotherUser() throws Exception {
        when(progress.read("alice")).thenReturn(new RecommendationProgress("processing",null,2,0,4,null));
        mvc.perform(get("/api/tools/haksapick/me/notices/status?owner_id=bob")
            .with(jwt().jwt(t->t.subject("alice"))))
            .andExpect(status().isOk()).andExpect(header().string("Cache-Control","no-store"))
            .andExpect(jsonPath("$.state").value("processing"))
            .andExpect(jsonPath("$.processedCount").value(2))
            .andExpect(jsonPath("$.owner_id").doesNotExist());
        verify(progress).read("alice");verify(progress,never()).read("bob");
    }
}
