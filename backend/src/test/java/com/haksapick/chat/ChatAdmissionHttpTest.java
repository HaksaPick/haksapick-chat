package com.haksapick.chat;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.jwt;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;
import java.util.List;
import java.util.UUID;
import com.haksapick.chat.ChatContract.CoreReply;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

@SpringBootTest(properties={"haksapick.chat.requests-per-user-minute=2","haksapick.chat.requests-per-minute=10"})
@AutoConfigureMockMvc
class ChatAdmissionHttpTest {
    @Autowired MockMvc mvc;
    @MockBean CoreInterpreter core;
    private static final String API="/api/tools/haksapick";

    @Test void rejectedChatNeverReachesCoreAndOtherUserCanStillChat() throws Exception {
        String a=UUID.randomUUID().toString(), b=UUID.randomUUID().toString();
        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenReturn(new CoreReply("no_change","안내",List.of(),null,"trace"));
        for(int i=0;i<2;i++) mvc.perform(post(API+"/chat").with(jwt().jwt(t->t.subject(a)))
            .contentType(MediaType.APPLICATION_JSON).content("{\"message\":\"안녕\"}")).andExpect(status().isOk());
        mvc.perform(post(API+"/chat").with(jwt().jwt(t->t.subject(a)))
            .contentType(MediaType.APPLICATION_JSON).content("{\"message\":\"안녕\"}")).andExpect(status().isTooManyRequests());
        verify(core,times(2)).interpret(any(), org.mockito.ArgumentMatchers.anyString());
        mvc.perform(get(API+"/preferences").with(jwt().jwt(t->t.subject(a))))
            .andExpect(status().isOk()).andExpect(jsonPath("$.preference_version").value(0));
        mvc.perform(post(API+"/chat").with(jwt().jwt(t->t.subject(b)))
            .contentType(MediaType.APPLICATION_JSON).content("{\"message\":\"안녕\"}")).andExpect(status().isOk());
        verify(core,times(3)).interpret(any(), org.mockito.ArgumentMatchers.anyString());
    }
}
