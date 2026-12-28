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
    @Autowired ProposalRepository proposals;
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
        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenReturn(propose(topic));
        String body = mvc.perform(send(user, topic)).andExpect(status().isOk())
                .andExpect(jsonPath("$.decision").value("propose"))
                .andReturn().getResponse().getContentAsString();
        return mapper.readTree(body).path("proposal_id").asText();
    }

    @Test
    void traceHeaderMatchesCoreRequestAndIgnoresClientTraceOnSuccessAndFailure() throws Exception {
        String user = newUser();
        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenReturn(propose("현장실습"));
        var ok = mvc.perform(send(user, "현장실습").header("X-HaksaPick-Trace-Id", "client-injected"))
                .andExpect(status().isOk()).andReturn().getResponse();
        var captured = org.mockito.ArgumentCaptor.forClass(CoreRequest.class);
        verify(core).interpret(captured.capture(), org.mockito.ArgumentMatchers.anyString());
        String trace = ok.getHeader("X-HaksaPick-Trace-Id");
        org.junit.jupiter.api.Assertions.assertEquals(captured.getValue().trace_id(), trace);
        org.junit.jupiter.api.Assertions.assertEquals(trace, UUID.fromString(trace).toString());
        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenThrow(new org.springframework.web.server.ResponseStatusException(
                org.springframework.http.HttpStatus.TOO_MANY_REQUESTS, "local_session_budget"));
        mvc.perform(send(user, "재요청")).andExpect(status().isTooManyRequests())
                .andExpect(header().exists("X-HaksaPick-Trace-Id"))
                .andExpect(jsonPath("$.error").value("B_REQUEST_FAILED"));
        mvc.perform(authenticated(get(ROOT + "/preferences"), user))
                .andExpect(jsonPath("$.preference_version").value(0));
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
        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenReturn(new CoreReply("propose", "삭제할까요?",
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
                .andExpect(status().isBadRequest());
    }

    @Test
    void modelServiceFailureCannotAppearSuccessful() throws Exception {
        String user = newUser();
        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenThrow(new org.springframework.web.server.ResponseStatusException(
                org.springframework.http.HttpStatus.SERVICE_UNAVAILABLE, "core_unavailable"));
        mvc.perform(send(user, "현장실습")).andExpect(status().isServiceUnavailable());
        mvc.perform(authenticated(get(ROOT + "/preferences"), user))
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(0)));
    }

    @Test
    void questionAndSmallTalkNeverCreateAProposal() throws Exception {
        String user = newUser();
        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenReturn(new CoreReply("no_change", "승인 버튼으로만 저장할 수 있어요.",
                List.of(), null, "trace-1"));
        mvc.perform(send(user, "응")).andExpect(status().isOk())
                .andExpect(jsonPath("$.proposal_id").isEmpty())
                .andExpect(jsonPath("$.decision").value("no_change"));
        mvc.perform(authenticated(get(ROOT + "/preferences"), user))
                .andExpect(jsonPath("$.preference_version").value(0));
    }

    private MockHttpServletRequestBuilder contextual(String user, String message, String id, String question) throws Exception {
        Map<String, Object> body = new HashMap<>();
        body.put("message", message);
        body.put("recent_history", List.of());
        body.put("active_proposal_id", id);
        body.put("unresolved_question", question);
        return authenticated(post(ROOT + "/chat").contentType(MediaType.APPLICATION_JSON)
                .content(mapper.writeValueAsString(body)), user);
    }

    @Test
    void activeOwnedProposalIsPassedAndDuplicateNeverStagesAgain() throws Exception {
        String user = newUser();
        String id = staged(user, "인턴 모집");
        long before = proposals.count();
        // Core intentionally returns the same proposal (simulated misbehaving model).
        mvc.perform(contextual(user, "좋아.", id, null))
                .andExpect(status().isOk()).andExpect(jsonPath("$.decision").value("no_change"))
                .andExpect(jsonPath("$.proposal_id").isEmpty());
        var captured = org.mockito.ArgumentCaptor.forClass(CoreRequest.class);
        verify(core, times(2)).interpret(captured.capture(), org.mockito.ArgumentMatchers.anyString());
        var pending = (ProposalContext) captured.getAllValues().get(1).pending_proposal();
        org.junit.jupiter.api.Assertions.assertEquals(id, pending.proposal_id());
        org.junit.jupiter.api.Assertions.assertEquals(before, proposals.count());
        mvc.perform(authenticated(get(ROOT + "/preferences"), user))
                .andExpect(jsonPath("$.preference_version").value(0));
        mvc.perform(authenticated(post(ROOT + "/proposals/" + id + "/approve"), user))
                .andExpect(status().isOk()).andExpect(jsonPath("$.preference_version").value(1));
    }

    @Test
    void foreignFinalizedAndExpiredProposalHintsCannotSupplyCoreContext() throws Exception {
        String user = newUser(), other = newUser();
        String foreign = staged(other, "인턴 모집");
        String own = staged(user, "장학금");
        mvc.perform(authenticated(post(ROOT + "/proposals/" + own + "/cancel"), user))
                .andExpect(status().isOk());
        String expired = UUID.randomUUID().toString();
        proposals.saveAndFlush(new PendingProposal(expired, user, 0,
                mapper.writeValueAsString(propose("취업").proposed_changes()), java.time.Instant.now().minusSeconds(30)));
        clearInvocations(core);
        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenReturn(new CoreReply("no_change", "검토해 주세요.", List.of(), null, "trace"));
        for (String hint : List.of(foreign, own, expired)) {
            mvc.perform(contextual(user, "좋아", hint, null)).andExpect(status().isOk());
        }
        var captured = org.mockito.ArgumentCaptor.forClass(CoreRequest.class);
        verify(core, times(3)).interpret(captured.capture(), org.mockito.ArgumentMatchers.anyString());
        for (CoreRequest request : captured.getAllValues())
            org.junit.jupiter.api.Assertions.assertNull(request.pending_proposal());
    }

    @Test
    void clarificationAndNewIntentAreForwardedWithoutAutoApproval() throws Exception {
        String user = newUser();
        String id = staged(user, "인턴 모집");
        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenReturn(propose("해외 현장실습"));
        mvc.perform(contextual(user, "좋아", id, "해외 현장실습도 포함할까요?"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.decision").value("propose"));
        var captured = org.mockito.ArgumentCaptor.forClass(CoreRequest.class);
        verify(core, times(2)).interpret(captured.capture(), org.mockito.ArgumentMatchers.anyString());
        org.junit.jupiter.api.Assertions.assertEquals("해외 현장실습도 포함할까요?", captured.getAllValues().get(1).unresolved_question());
        mvc.perform(authenticated(get(ROOT + "/preferences"), user))
                .andExpect(jsonPath("$.preference_version").value(0));
    }

    @Test
    void expiredProposalCannotBeApplied() throws Exception {
        String owner = newUser();
        String id = UUID.randomUUID().toString();
        String serialized = mapper.writeValueAsString(List.of(new Operation("add", null,
                new Draft("notices", "include", "preferred", "장학금"))));
        proposals.saveAndFlush(new PendingProposal(id, owner, 0, serialized,
                java.time.Instant.now().minusSeconds(60)));
        mvc.perform(authenticated(post(ROOT + "/proposals/" + id + "/approve"), owner))
                .andExpect(status().isGone());
        mvc.perform(authenticated(get(ROOT + "/preferences"), owner))
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(0)));
    }

    @Test
    void multipleIncludeExcludeChangesAreAtomicAtApproval() throws Exception {
        String user = newUser();
        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenReturn(new CoreReply("propose", "포함과 제외 조건을 적용할까요?",
                List.of(
                    new Operation("add", null, new Draft("notices", "include", "preferred", "현장실습")),
                    new Operation("add", null, new Draft("notices", "exclude", "required", "국가장학금"))
                ), null, "trace-3"));
        String response = mvc.perform(send(user, "현장실습은 포함하고 국가장학금은 제외"))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
        String id = mapper.readTree(response).path("proposal_id").asText();
        mvc.perform(authenticated(get(ROOT + "/preferences"), user))
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(0)));
        mvc.perform(authenticated(post(ROOT + "/proposals/" + id + "/approve"), user))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(2)))
                .andExpect(jsonPath("$.confirmed_preferences.conditions[1].polarity").value("exclude"));
    }

    @Test
    void updateAndRemoveRequireExistingOwnerScopedConditionId() throws Exception {
        String user = newUser();
        String initialId = staged(user, "장학금");
        String result = mvc.perform(authenticated(post(ROOT + "/proposals/" + initialId + "/approve"), user))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
        String conditionId = mapper.readTree(result).path("confirmed_preferences").path("conditions")
                .get(0).path("condition_id").asText();

        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenReturn(new CoreReply("propose", "기존 조건을 수정할까요?",
                List.of(new Operation("update", conditionId,
                        new Draft("notices", "exclude", "required", "국가장학금"))), null, "trace-4"));
        String update = mvc.perform(send(user, "기존 장학금 조건을 국가장학금 제외로 수정"))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
        String updatedProposalId = mapper.readTree(update).path("proposal_id").asText();
        mvc.perform(authenticated(post(ROOT + "/proposals/" + updatedProposalId + "/approve"), user))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.confirmed_preferences.conditions[0].condition_id").value(conditionId))
                .andExpect(jsonPath("$.confirmed_preferences.conditions[0].polarity").value("exclude"))
                .andExpect(jsonPath("$.preference_version").value(2));

        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenReturn(new CoreReply("propose", "조건 삭제 제안",
                List.of(new Operation("remove", conditionId, null)), null, "trace-5"));
        String remove = mvc.perform(send(user, "이 조건 삭제해줘"))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
        String removeId = mapper.readTree(remove).path("proposal_id").asText();
        mvc.perform(authenticated(post(ROOT + "/proposals/" + removeId + "/approve"), user))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(0)))
                .andExpect(jsonPath("$.preference_version").value(3));
    }

    @Test
    void repeatedConfirmedConditionNeverStagesOrIncrementsVersion() throws Exception {
        String owner = newUser();
        String id = staged(owner, "현장실습 모집");
        mvc.perform(authenticated(post(ROOT + "/proposals/" + id + "/approve"), owner))
                .andExpect(status().isOk());
        long count = proposals.count();
        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenReturn(propose("  현장실습   모집 "));
        mvc.perform(send(owner, "현장실습 모집 조건 추가")).andExpect(status().isOk())
                .andExpect(jsonPath("$.decision").value("no_change"))
                .andExpect(jsonPath("$.proposal_id").isEmpty());
        org.junit.jupiter.api.Assertions.assertEquals(count, proposals.count());
        mvc.perform(authenticated(get(ROOT + "/preferences"), owner))
                .andExpect(jsonPath("$.preference_version").value(1))
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(1)));
    }

    @Test
    void duplicateWithinSingleProposalIsNotStaged() throws Exception {
        String owner = newUser();
        Operation op = propose("장학금").proposed_changes().get(0);
        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenReturn(new CoreReply("propose", "검토", List.of(op, op), null, "trace"));
        mvc.perform(send(owner, "장학금 추가")).andExpect(status().isOk())
                .andExpect(jsonPath("$.decision").value("no_change"))
                .andExpect(jsonPath("$.proposal_id").isEmpty());
        mvc.perform(authenticated(get(ROOT + "/preferences"), owner))
                .andExpect(jsonPath("$.preference_version").value(0));
    }

    @Test void profileFormUsesOwnerVersionAndPreservesApprovedConditions() throws Exception {
        String alice=newUser(),bob=newUser();
        String id=staged(alice,"현장실습");
        mvc.perform(authenticated(post(ROOT+"/proposals/"+id+"/approve"),alice)).andExpect(status().isOk());
        String old=staged(alice,"장학금");
        var payload=Map.of("preference_version",1,"academic_profile",Map.of("department","컴퓨터융합학부","year",4,"enrollment_status","enrolled"));
        mvc.perform(authenticated(post(ROOT+"/preferences/profile").contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsBytes(payload)),alice))
            .andExpect(status().isOk()).andExpect(jsonPath("$.preference_version").value(2))
            .andExpect(jsonPath("$.academic_profile.year").value(4))
            .andExpect(jsonPath("$.confirmed_preferences.conditions",hasSize(1)));
        mvc.perform(authenticated(post(ROOT+"/proposals/"+old+"/approve"),alice)).andExpect(status().isConflict());
        mvc.perform(authenticated(post(ROOT+"/preferences/profile").contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsBytes(payload)),alice)).andExpect(status().isConflict());
        mvc.perform(authenticated(get(ROOT+"/preferences"),bob)).andExpect(jsonPath("$.preference_version").value(0));
        mvc.perform(authenticated(get(ROOT+"/preferences"),alice)).andExpect(jsonPath("$.academic_profile.department").value("컴퓨터융합학부"));
        clearInvocations(core);
        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenReturn(new CoreReply("no_change","안내",List.of(),null,"trace"));
        mvc.perform(send(alice,"안녕")).andExpect(status().isOk());
        verify(core).interpret(argThat(request->request.academic_profile()!=null && request.academic_profile().year()==4 && request.preference_version()==2), org.mockito.ArgumentMatchers.anyString());
        String next=staged(alice,"인턴");
        mvc.perform(authenticated(post(ROOT+"/proposals/"+next+"/approve"),alice))
            .andExpect(status().isOk()).andExpect(jsonPath("$.preference_version").value(3))
            .andExpect(jsonPath("$.academic_profile.year").value(4)).andExpect(jsonPath("$.confirmed_preferences.conditions",hasSize(2)));
    }

    @Test void profileSkipAndInvalidValuesAndForgedOwner() throws Exception {
        String user=newUser();
        var path=ROOT+"/preferences/profile";
        mvc.perform(post(path).contentType(MediaType.APPLICATION_JSON).content("{}")).andExpect(status().isUnauthorized());
        for(String profile:List.of("{\"year\":\"4\"}","{\"year\":true}","{\"year\":11}","{\"department\":\" \"}","{\"previous_term_gpa\":4.4,\"gpa_scale\":4.3}","{\"user_id\":\"other\"}","null")){
            mvc.perform(authenticated(post(path).contentType(MediaType.APPLICATION_JSON)
                .content("{\"preference_version\":0,\"academic_profile\":"+profile+"}"),user)).andExpect(status().isBadRequest());
        }
        mvc.perform(authenticated(post(path).contentType(MediaType.APPLICATION_JSON)
            .content("{\"preference_version\":0,\"academic_profile\":{},\"owner_id\":\"other\"}"),user)).andExpect(status().isBadRequest());
        mvc.perform(authenticated(get(ROOT+"/preferences"),user)).andExpect(jsonPath("$.preference_version").value(0));
        mvc.perform(authenticated(post(path).contentType(MediaType.APPLICATION_JSON)
            .content("{\"preference_version\":0,\"academic_profile\":{}}"),user)).andExpect(status().isOk()).andExpect(jsonPath("$.preference_version").value(1));
        mvc.perform(authenticated(post(path).contentType(MediaType.APPLICATION_JSON)
            .content("{\"preference_version\":1,\"academic_profile\":{}}"),user)).andExpect(status().isOk()).andExpect(jsonPath("$.preference_version").value(1));
    }

}
