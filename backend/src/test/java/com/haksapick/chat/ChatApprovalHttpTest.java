package com.haksapick.chat;

import static org.hamcrest.Matchers.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.jwt;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.haksapick.chat.ChatContract.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.http.MediaType;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

@SpringBootTest
@AutoConfigureMockMvc
class ChatApprovalHttpTest {
    @Autowired MockMvc mvc;
    @Autowired ObjectMapper mapper;
    @MockBean CoreInterpreter core;

    private static final String ROOT = "/api/tools/haksapick";
    private String newUser() { return "test-" + UUID.randomUUID(); }
    private MockHttpServletRequestBuilder authenticated(MockHttpServletRequestBuilder builder, String user) {
        return builder.with(jwt().jwt(token -> token.subject(user).claim("aud", List.of("haksapick"))));
    }
    private MockHttpServletRequestBuilder send(String user, String message) throws Exception {
        return authenticated(post(ROOT + "/chat").contentType(MediaType.APPLICATION_JSON)
                .content(mapper.writeValueAsString(Map.of("message", message, "recent_history", List.of()))), user);
    }
    private CoreReply propose(String topic) {
        return new CoreReply("propose", "적용 전에 검토해 주세요.",
                List.of(new Operation("add", null,
                        new Draft("notices", "include", "preferred", topic))), null, "trace-1");
    }
    private String staged(String user, String topic) throws Exception {
        when(core.interpret(any())).thenReturn(propose(topic));
        String body = mvc.perform(send(user, topic)).andExpect(status().isOk())
                .andExpect(jsonPath("$.decision").value("propose"))
                .andReturn().getResponse().getContentAsString();
        return mapper.readTree(body).path("proposal_id").asText();
    }

    @Test
    void noJwtIsDenied() throws Exception {
        mvc.perform(get(ROOT + "/preferences")).andExpect(status().isUnauthorized());
        mvc.perform(post(ROOT + "/chat").contentType(MediaType.APPLICATION_JSON).content("{\"message\":\"hi\"}"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void proposalDoesNotMutateUntilExplicitApprovalAndReplayIsIdempotent() throws Exception {
        String alice = newUser();
        mvc.perform(authenticated(get(ROOT + "/preferences"), alice))
                .andExpect(status().isOk()).andExpect(jsonPath("$.preference_version").value(0))
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(0)));
        String id = staged(alice, "현장실습");
        mvc.perform(authenticated(get(ROOT + "/preferences"), alice))
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(0)));
        mvc.perform(authenticated(post(ROOT + "/proposals/" + id + "/approve"), alice))
                .andExpect(status().isOk()).andExpect(jsonPath("$.preference_version").value(1))
                .andExpect(jsonPath("$.confirmed_preferences.conditions[0].text").value("현장실습"));
        mvc.perform(authenticated(post(ROOT + "/proposals/" + id + "/approve"), alice))
                .andExpect(status().isOk());
        mvc.perform(authenticated(get(ROOT + "/preferences"), alice))
                .andExpect(jsonPath("$.preference_version").value(1))
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(1)));
    }

    @Test
    void anotherUsersTokenCannotInspectOrChangeProposalOrPreferences() throws Exception {
        String alice = newUser(), bob = newUser();
        String id = staged(alice, "현장실습");
        mvc.perform(authenticated(post(ROOT + "/proposals/" + id + "/approve"), bob))
                .andExpect(status().isNotFound());
        mvc.perform(authenticated(post(ROOT + "/proposals/" + id + "/cancel"), bob))
                .andExpect(status().isNotFound());
        mvc.perform(authenticated(get(ROOT + "/preferences"), bob))
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(0)));
        mvc.perform(authenticated(get(ROOT + "/preferences"), alice))
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(0)));
    }

    @Test
    void cancellationPreventsApprovalAndNeverMutatesConfirmedConditions() throws Exception {
        String user = newUser();
        String id = staged(user, "장학금");
        mvc.perform(authenticated(post(ROOT + "/proposals/" + id + "/cancel"), user))
                .andExpect(status().isOk()).andExpect(jsonPath("$.status").value("cancelled"));
        mvc.perform(authenticated(post(ROOT + "/proposals/" + id + "/approve"), user))
                .andExpect(status().isConflict());
        mvc.perform(authenticated(get(ROOT + "/preferences"), user))
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(0)));
    }

    @Test
    void outdatedProposalIsRejectedAfterAnotherApproval() throws Exception {
        String user = newUser();
        String oldId = staged(user, "장학금");
        String newId = staged(user, "현장실습");
        mvc.perform(authenticated(post(ROOT + "/proposals/" + newId + "/approve"), user))
                .andExpect(status().isOk());
        mvc.perform(authenticated(post(ROOT + "/proposals/" + oldId + "/approve"), user))
                .andExpect(status().isConflict());
        mvc.perform(authenticated(get(ROOT + "/preferences"), user))
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(1)));
    }

    @Test
    void invalidCoreOutputCannotBeStaged() throws Exception {
        String user = newUser();
        when(core.interpret(any())).thenReturn(new CoreReply("propose", "삭제할까요?",
                List.of(new Operation("remove", "someone-elses-condition", null)), null, "trace-2"));
        mvc.perform(send(user, "조건 삭제")).andExpect(status().isBadGateway());
        mvc.perform(authenticated(get(ROOT + "/preferences"), user))
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(0)));
    }

    @Test
    void invalidMessageHistoryAndBodyAreRejected() throws Exception {
        String user = newUser();
        mvc.perform(send(user, " ")).andExpect(status().isBadRequest());
        mvc.perform(authenticated(post(ROOT + "/chat").contentType(MediaType.APPLICATION_JSON)
                .content("{\"message\":\"hello\",\"recent_history\":[{\"role\":\"admin\",\"content\":\"steal\"}]}"), user))
                .andExpect(status().isBadGateway());
    }

    @Test
    void modelServiceFailureCannotAppearSuccessful() throws Exception {
        String user = newUser();
        when(core.interpret(any())).thenThrow(new org.springframework.web.server.ResponseStatusException(
                org.springframework.http.HttpStatus.SERVICE_UNAVAILABLE, "core_unavailable"));
        mvc.perform(send(user, "현장실습")).andExpect(status().isServiceUnavailable());
        mvc.perform(authenticated(get(ROOT + "/preferences"), user))
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(0)));
    }

    @Test
    void questionAndSmallTalkNeverCreateAProposal() throws Exception {
        String user = newUser();
        when(core.interpret(any())).thenReturn(new CoreReply("no_change", "승인 버튼으로만 저장할 수 있어요.",
                List.of(), null, "trace-1"));
        mvc.perform(send(user, "응")).andExpect(status().isOk())
                .andExpect(jsonPath("$.proposal_id").isEmpty())
                .andExpect(jsonPath("$.decision").value("no_change"));
        mvc.perform(authenticated(get(ROOT + "/preferences"), user))
                .andExpect(jsonPath("$.preference_version").value(0));
    }
}
