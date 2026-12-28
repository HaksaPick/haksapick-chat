package com.haksapick.chat;

import static org.hamcrest.Matchers.hasSize;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.jwt;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

/**
 * Actual loopback TCP/HTTP from production HttpCoreInterpreter to a deterministic
 * wire-level Core fixture. Unlike ChatApprovalHttpTest, CoreInterpreter is NOT mocked.
 * The real FastAPI process is tested separately through RealCoreHttpContractTest.
 */
@SpringBootTest
@AutoConfigureMockMvc
class CoreHttpRoundTripTest {
    private static final String API = "/api/tools/haksapick";
    private static final String TOKEN = "wire-contract-test-token";
    private static final AtomicInteger calls = new AtomicInteger();
    private static final AtomicReference<String> lastBody = new AtomicReference<>();
    private static final AtomicReference<String> lastHeader = new AtomicReference<>();
    private static final AtomicReference<String> lastBudgetOwner = new AtomicReference<>();
    private static final HttpServer core = startCore();

    @Autowired MockMvc mvc;
    @Autowired ObjectMapper mapper;

    private static HttpServer startCore() {
        try {
            HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
            server.createContext("/internal/haksapick/interpret", CoreHttpRoundTripTest::handle);
            server.setExecutor(Executors.newCachedThreadPool(r -> {
                Thread thread = new Thread(r, "wire-core-fixture");
                thread.setDaemon(true);
                return thread;
            }));
            server.start();
            return server;
        } catch (IOException e) {
            throw new IllegalStateException("Cannot start local HTTP contract fixture", e);
        }
    }

    @AfterAll
    static void stopCore() { core.stop(0); }

    @DynamicPropertySource
    static void configureCore(DynamicPropertyRegistry registry) {
        registry.add("haksapick.core.url", () ->
                "http://127.0.0.1:" + core.getAddress().getPort() + "/internal/haksapick/interpret");
        registry.add("haksapick.core.token", () -> TOKEN);
    }

    private static void handle(HttpExchange exchange) throws IOException {
        calls.incrementAndGet();
        lastHeader.set(exchange.getRequestHeaders().getFirst("X-HaksaPick-Internal-Token"));
        lastBudgetOwner.set(exchange.getRequestHeaders().getFirst("X-HaksaPick-Budget-Owner"));
        String body = new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
        lastBody.set(body);
        String response;
        int status = 200;

        if (!TOKEN.equals(lastHeader.get())) {
            status = 401;
            response = "{\"detail\":\"unauthorized\"}";
        } else if (body.contains("upstream-401")) {
            status = 401;
            response = "{\"detail\":\"invalid_internal_token\"}";
        } else if (body.contains("upstream-422")) {
            status = 422;
            response = "{\"detail\":\"invalid_payload\"}";
        } else if (body.contains("upstream-503")) {
            status = 503;
            response = "{\"detail\":\"provider secret information must not leak\"}";
        } else if (body.contains("invalid-json")) {
            response = "{definitely-not-valid-json";
        } else if (body.contains("invalid-operation")) {
            response = """
                {"decision":"propose","assistant_message":"malformed",
                 "proposed_changes":[{"operation":"delete_everything","target_condition_id":null,"condition":null}],
                 "clarification":null,"trace_id":"wire-fixture"}
                """;
        } else if (body.contains("고마워") || body.contains("응")) {
            response = """
                {"decision":"no_change","assistant_message":"별도 승인이 필요합니다.",
                 "proposed_changes":[],"clarification":null,"trace_id":"wire-fixture"}
                """;
        } else if (body.contains("모호")) {
            response = """
                {"decision":"ask","assistant_message":"어떤 조건인가요?",
                 "proposed_changes":[],"clarification":"수정할 조건을 알려주세요.","trace_id":"wire-fixture"}
                """;
        } else {
            response = """
                {"decision":"propose","assistant_message":"변경안을 검토해 주세요.",
                 "proposed_changes":[
                   {"operation":"add","target_condition_id":null,
                    "condition":{"scope":"notices","polarity":"include","strength":"preferred","text":"현장실습 모집"}},
                   {"operation":"add","target_condition_id":null,
                    "condition":{"scope":"notices","polarity":"exclude","strength":"required","text":"국가장학금 신청 안내"}}],
                 "clarification":null,"trace_id":"wire-fixture"}
                """;
        }
        byte[] bytes = response.getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "application/json; charset=utf-8");
        exchange.sendResponseHeaders(status, bytes.length);
        try (var out = exchange.getResponseBody()) { out.write(bytes); }
    }

    private MockHttpServletRequestBuilder user(MockHttpServletRequestBuilder builder, String owner) {
        return builder.with(jwt().jwt(token -> token.subject(owner).claim("aud", List.of("haksapick"))));
    }

    private MockHttpServletRequestBuilder message(String owner, String message) throws Exception {
        return user(post(API + "/chat").contentType(MediaType.APPLICATION_JSON)
                .content(mapper.writeValueAsBytes(java.util.Map.of(
                        "message", message, "recent_history",
                        List.of(java.util.Map.of("role", "user", "content", "학사 공지 관심"))))), owner);
    }

    @Test
    void budgetOwnerComesFromJwtAndIgnoresBrowserHeader() throws Exception {
        String owner = "budget-" + UUID.randomUUID();
        mvc.perform(message(owner, "고마워").header("X-HaksaPick-Budget-Owner", "other-student"))
                .andExpect(status().isOk());
        org.junit.jupiter.api.Assertions.assertEquals(owner, lastBudgetOwner.get());
        org.junit.jupiter.api.Assertions.assertFalse(lastBody.get().contains(owner));
        org.junit.jupiter.api.Assertions.assertFalse(lastBody.get().contains("other-student"));
    }

    @Test
    void realHttpRoundTripStagesWithoutApplyingAndApprovalPersists() throws Exception {
        String owner = "wire-" + UUID.randomUUID();
        String chat = mvc.perform(message(owner, "현장실습 포함, 국가장학금 제외"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.decision").value("propose"))
                .andExpect(jsonPath("$.base_preference_version").value(0))
                .andExpect(jsonPath("$.proposed_changes", hasSize(2)))
                .andReturn().getResponse().getContentAsString();
        JsonNode coreRequest = mapper.readTree(lastBody.get());
        org.junit.jupiter.api.Assertions.assertEquals(TOKEN, lastHeader.get());
        org.junit.jupiter.api.Assertions.assertEquals("현장실습 포함, 국가장학금 제외", coreRequest.path("message").asText());
        org.junit.jupiter.api.Assertions.assertEquals(0, coreRequest.path("preference_version").asInt());
        org.junit.jupiter.api.Assertions.assertEquals(0, coreRequest.path("confirmed_preferences").path("conditions").size());
        org.junit.jupiter.api.Assertions.assertEquals("학사 공지 관심", coreRequest.path("recent_history").get(0).path("content").asText());
        org.junit.jupiter.api.Assertions.assertTrue(coreRequest.path("pending_proposal").isNull());
        org.junit.jupiter.api.Assertions.assertFalse(coreRequest.has("user_id"));
        org.junit.jupiter.api.Assertions.assertFalse(coreRequest.path("trace_id").asText().isBlank());

        mvc.perform(user(get(API + "/preferences"), owner))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(0)));
        String proposalId = mapper.readTree(chat).path("proposal_id").asText();
        org.junit.jupiter.api.Assertions.assertFalse(proposalId.isBlank());
        mvc.perform(user(post(API + "/proposals/" + proposalId + "/approve"), owner))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.preference_version").value(1))
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(2)))
                .andExpect(jsonPath("$.confirmed_preferences.conditions[1].polarity").value("exclude"));
        mvc.perform(user(post(API + "/proposals/" + proposalId + "/approve"), owner))
                .andExpect(status().isOk()).andExpect(jsonPath("$.preference_version").value(1));
    }

    @Test
    void askAndAcknowledgementNeverStageProposals() throws Exception {
        String owner = "wire-" + UUID.randomUUID();
        mvc.perform(message(owner, "모호"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.decision").value("ask"))
                .andExpect(jsonPath("$.proposal_id").isEmpty());
        mvc.perform(message(owner, "응"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.decision").value("no_change"))
                .andExpect(jsonPath("$.proposal_id").isEmpty());
        mvc.perform(user(get(API + "/preferences"), owner))
                .andExpect(jsonPath("$.preference_version").value(0));
    }

    @Test
    void unauthenticatedRequestNeverReachesInternalCore() throws Exception {
        int before = calls.get();
        mvc.perform(post(API + "/chat").contentType(MediaType.APPLICATION_JSON)
                .content("{\"message\":\"현장실습\"}"))
                .andExpect(status().isUnauthorized());
        org.junit.jupiter.api.Assertions.assertEquals(before, calls.get());
    }

    @Test
    void malformedCoreResponseCannotStageOrMutateSettings() throws Exception {
        String owner = "wire-" + UUID.randomUUID();
        mvc.perform(message(owner, "invalid-operation")).andExpect(status().isBadGateway());
        mvc.perform(user(get(API + "/preferences"), owner))
                .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(0)));
    }

    @Test
    void failedUpstreamStatusNeverClaimsSuccessOrChangesPreferences() throws Exception {
        for (String phrase : List.of("upstream-401", "upstream-422", "upstream-503", "invalid-json")) {
            String owner = "wire-" + UUID.randomUUID();
            mvc.perform(message(owner, phrase))
                    .andExpect(phrase.equals("upstream-422") || phrase.equals("invalid-json")
                            ? status().isBadGateway() : status().isServiceUnavailable());
            mvc.perform(user(get(API + "/preferences"), owner))
                    .andExpect(jsonPath("$.confirmed_preferences.conditions", hasSize(0)));
        }
    }

    @Test
    void wrongInternalTokenFailsClosedWithoutExposingCredentials() {
        String endpoint = "http://127.0.0.1:" + core.getAddress().getPort()
                + "/internal/haksapick/interpret";
        HttpCoreInterpreter wrong = new HttpCoreInterpreter(endpoint, "incorrect-token");
        var request = new ChatContract.CoreRequest(
                "현장실습", 0, new ChatContract.Confirmed(List.of()), List.of(), null, null, "wire-test");
        var error = org.junit.jupiter.api.Assertions.assertThrows(
                org.springframework.web.server.ResponseStatusException.class, () -> wrong.interpret(request));
        org.junit.jupiter.api.Assertions.assertTrue(error.getStatusCode().is5xxServerError());
        org.junit.jupiter.api.Assertions.assertFalse(error.toString().contains(TOKEN));
    }
}
