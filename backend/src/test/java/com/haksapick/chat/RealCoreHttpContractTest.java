package com.haksapick.chat;

import static org.hamcrest.Matchers.hasSize;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.jwt;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

/**
 * Opt-in live network test: Spring ChatService -> HttpCoreInterpreter ->
 * real Python FastAPI dev_mock on loopback. No Claude key is necessary.
 *
 * Requires B_TEST_CORE_URL and B_TEST_CORE_TOKEN matching the running Mock Core.
 * The normal offline suite skips this class without a live Core URL.
 * The separate CI network step requires this class to execute without skips.
 */
@SpringBootTest
@AutoConfigureMockMvc
@EnabledIfEnvironmentVariable(
    named = "B_TEST_CORE_URL",
    matches = "http://(127\\.0\\.0\\.1|localhost):[0-9]+/internal/haksapick/interpret")
class RealCoreHttpContractTest {
    private static final String API = "/api/tools/haksapick";

    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;

    @DynamicPropertySource
    static void coreEndpoint(DynamicPropertyRegistry props) {
        props.add("haksapick.core.url", () -> System.getenv("B_TEST_CORE_URL"));
        props.add("haksapick.core.token", () -> System.getenv("B_TEST_CORE_TOKEN"));
    }

    private MockHttpServletRequestBuilder user(MockHttpServletRequestBuilder request, String owner) {
        return request.with(jwt().jwt(token -> token.subject(owner).claim("aud", List.of("haksapick"))));
    }

    private MockHttpServletRequestBuilder send(String owner, String content) throws Exception {
        return user(post(API + "/chat")
                .contentType(MediaType.APPLICATION_JSON)
                .content(json.writeValueAsBytes(Map.of("message", content, "recent_history", List.of()))), owner);
    }

    @Test
    void realFastApiProposalIsOnlySavedAfterExplicitSpringApproval() throws Exception {
        String owner = "real-core-" + UUID.randomUUID();
        String response = mvc.perform(send(owner,
                        "현장실습 모집은 포함하고 국가장학금 신청 안내는 제외해줘"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.decision").value("propose"))
                .andExpect(jsonPath("$.proposed_changes", hasSize(2)))
                .andExpect(jsonPath("$.base_preference_version").value(0))
                .andReturn().getResponse().getContentAsString();
        String proposalId = json.readTree(response).path("proposal_id").asText();
        org.junit.jupiter.api.Assertions.assertFalse(proposalId.isBlank());

        mvc.perform(user(get(API + "/preferences"), owner))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.preference_version").value(0))
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(0)));

        mvc.perform(user(post(API + "/proposals/" + proposalId + "/approve"), owner))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.preference_version").value(1))
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(2)))
                .andExpect(jsonPath("$.confirmed_preferences.conditions[0].polarity").value("include"))
                .andExpect(jsonPath("$.confirmed_preferences.conditions[1].polarity").value("exclude"));

        mvc.perform(user(post(API + "/proposals/" + proposalId + "/approve"), owner))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.preference_version").value(1));
    }

    @Test
    void realFastApiProposalCannotBeApprovedByAnotherUserOrAfterCancellation() throws Exception {
        String owner = "real-core-" + UUID.randomUUID();
        String other = "real-core-" + UUID.randomUUID();
        String response = mvc.perform(send(owner, "인턴 모집을 포함해줘"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.decision").value("propose"))
                .andReturn().getResponse().getContentAsString();
        String proposalId = json.readTree(response).path("proposal_id").asText();
        org.junit.jupiter.api.Assertions.assertFalse(proposalId.isBlank());

        mvc.perform(user(post(API + "/proposals/" + proposalId + "/approve"), other))
                .andExpect(status().isNotFound());
        mvc.perform(user(post(API + "/proposals/" + proposalId + "/cancel"), owner))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("cancelled"));
        mvc.perform(user(post(API + "/proposals/" + proposalId + "/approve"), owner))
                .andExpect(status().isConflict());
        for (String subject : List.of(owner, other)) {
            mvc.perform(user(get(API + "/preferences"), subject))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.preference_version").value(0))
                    .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(0)));
        }
    }

    @Test
    void realFastApiDoesNotTreatAcknowledgementOrAmbiguityAsApproval() throws Exception {
        String owner = "real-core-" + UUID.randomUUID();
        mvc.perform(send(owner, "응"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.decision").value("no_change"))
                .andExpect(jsonPath("$.proposal_id").isEmpty());
        mvc.perform(send(owner, "그 조건 삭제해줘"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.decision").value("ask"))
                .andExpect(jsonPath("$.proposal_id").isEmpty());
        mvc.perform(user(get(API + "/preferences"), owner))
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(0)));
    }
}
