package com.haksapick.chat;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.haksapick.chat.ChatContract.*;
import com.haksapick.chat.RecommendationHandoff.*;
import java.time.Instant;
import java.util.*;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.web.server.ResponseStatusException;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

@SpringBootTest
class RecommendationHandoffTest {
    @Autowired RecommendationExecutionService service;
    @Autowired RecommendationResultStore store;
    @Autowired PreferenceService preferences;
    @Autowired ObjectMapper mapper;
    @MockBean RecommendationCoreClient core;

    private String owner() { return UUID.randomUUID().toString(); }

    private NoticeRow row(long id, String site, String url) {
        String title = "현장실습 모집", body = "현장실습 모집 안내\n신청 자격 및 마감 없음";
        return new NoticeRow(id, site, title, body, url, "2026-11-25",
                RecommendationHandoff.hash(title + "\n" + body));
    }
    private NoticeRow row() { return row(15, "board-a", "https://example.edu/15"); }
    private AuthorizedNotices source(NoticeRow row) {
        return new AuthorizedNotices(List.of("board-a"), List.of(row));
    }
    private void add(String owner, String text) {
        var current = preferences.read(owner);
        String proposal = preferences.stage(owner, current.preference_version(), List.of(
                new Operation("add", null, new Draft("notices", "include", "preferred", text))));
        preferences.approve(owner, proposal);
    }
    private ObjectNode response(RecommendationHandoff.CoreRequest request, boolean failure) {
        NoticeRow row = request.notices().get(0);
        var batch = mapper.createObjectNode();
        batch.put("preference_version", request.preference_version()).put("input_count", 1)
                .put("evaluated_at", Instant.now().toString()).put("status", failure ? "failed" : "complete")
                .put("retrieval_used", "bm25_dictionary_bigram").put("retrieval_positive_count", 1)
                .putNull("retrieval_fallback_reason");
        batch.putArray("excluded_notice_ids");
        var results = batch.putArray("results");
        var failures = batch.putArray("failures");
        var item = (failure ? failures : results).addObject();
        item.put("notice_id", row.id()).put("notice_version", row.content_hash())
                .put("content_sha256", row.digest()).put("source_url", row.url())
                .put("preference_version", request.preference_version());
        if (failure) {
            item.put("primary_bucket", "analysis_error").put("stage", "analysis").put("reason", "analysis_failed");
            return batch;
        }
        item.put("primary_bucket", "recommend").put("relevance", "high").put("eligibility", "not_applicable")
                .put("deadline_status", "not_applicable").put("exclusion_match", "none")
                .put("required_include_match", false).put("preferred_exclude_match", false);
        item.putArray("reason_codes").add("relevant_and_no_known_blocker");
        var deadline = item.putObject("deadline").put("kind", "not_applicable")
                .putNull("date").putNull("local_time").putNull("raw_text");
        deadline.putArray("evidence").addObject().put("field", "content").put("quote", "신청 자격 및 마감 없음");
        var judgment = item.putObject("judgment").put("notice_id", row.id()).put("relevance", "high")
                .put("relevance_reason", "관련 공지").put("eligibility", "not_applicable")
                .put("eligibility_reason", "신청 자격 없음").put("condition_conflict", false);
        judgment.putArray("profile_fields");
        judgment.putArray("relevance_evidence").addObject().put("field", "title").put("quote", "현장실습");
        judgment.putArray("eligibility_evidence").addObject().put("field", "content").put("quote", "신청 자격 및 마감 없음");
        var conditions = judgment.putArray("conditions");
        for (Condition condition : request.confirmed_preferences().conditions()) {
            var a = conditions.addObject().put("condition_id", condition.condition_id())
                    .put("match", "matched").put("reason", "일치");
            a.putArray("evidence").addObject().put("field", "title").put("quote", "현장실습");
        }
        return batch;
    }

    @Test
    void currentCContractAndOwnerScope() {
        String user = owner(), other = owner();
        add(user, "현장실습");
        add(other, "현장실습");
        var source = source(row());
        doAnswer(call -> response(call.getArgument(0), false)).when(core).recommend(any(), org.mockito.ArgumentMatchers.anyString());
        assertEquals("complete", service.execute(user, source).status());
        verify(core).recommend(any(), org.mockito.ArgumentMatchers.eq(user));
        assertEquals("recommend", store.readCurrent(user, source).get(0).bucket());
        var view = store.forC(user, source);
        assertEquals("15", view.notices().get(0).id());
        assertTrue(view.notices().get(0).reason().contains("현장실습"));
        var candidate = mapper.valueToTree(view.notificationCandidates().get(0));
        assertEquals(Set.of("user_id", "notice_id", "content_version", "notify_candidate", "reason"),
                fieldNames(candidate));
        assertEquals(user, candidate.path("user_id").asText());
        assertEquals(row().content_hash(), candidate.path("content_version").asText());
        assertTrue(candidate.path("notify_candidate").asBoolean());
        assertTrue(store.forC(other, source).notices().isEmpty());
        assertTrue(store.forC(user, new AuthorizedNotices(List.of(), List.of())).notices().isEmpty());
        // A changed URL is not included in the crawler hash; B still invalidates the old result.
        assertTrue(store.forC(user, source(row(15, "board-a", "https://example.edu/new"))).notices().isEmpty());
        add(user, "장학금");
        assertTrue(store.forC(user, source).notificationCandidates().isEmpty());
    }

    @Test
    void explicitFailureIsStoredButNotPresented() {
        String user = owner();
        add(user, "현장실습");
        var source = source(row());
        doAnswer(call -> response(call.getArgument(0), true)).when(core).recommend(any(), org.mockito.ArgumentMatchers.anyString());
        assertEquals("failed", service.execute(user, source).status());
        assertEquals("analysis_error", store.readCurrent(user, source).get(0).bucket());
        assertTrue(store.forC(user, source).notices().isEmpty());
        assertTrue(store.forC(user, source).notificationCandidates().isEmpty());
    }

    @Test
    void rejectsForgedIdentityEvidenceAndDuplicateResultsBeforeStore() {
        String user = owner();
        add(user, "현장실습");
        var source = source(row());
        for (String fault : List.of("id", "version", "evidence", "duplicate", "bucket", "coverage")) {
            doAnswer(call -> {
                ObjectNode batch = response(call.getArgument(0), false);
                ObjectNode item = (ObjectNode) batch.path("results").get(0);
                switch (fault) {
                    case "id" -> item.put("notice_id", "99");
                    case "version" -> item.put("notice_version", "0".repeat(64));
                    case "evidence" -> ((ObjectNode)item.path("judgment").path("relevance_evidence").get(0))
                            .put("quote", "없는 문장");
                    case "duplicate" -> ((com.fasterxml.jackson.databind.node.ArrayNode)batch.path("results")).add(item.deepCopy());
                    case "bucket" -> item.put("primary_bucket", "past");
                    case "coverage" -> ((com.fasterxml.jackson.databind.node.ArrayNode)item.path("judgment").path("conditions")).removeAll();
                }
                return batch;
            }).when(core).recommend(any(), org.mockito.ArgumentMatchers.anyString());
            assertEquals(502, assertThrows(ResponseStatusException.class,
                    () -> service.execute(user, source)).getStatusCode().value(), fault);
            assertTrue(store.readCurrent(user, source).isEmpty());
            assertTrue(store.readHistory(user, 0, 10).isEmpty());
        }
    }

    @Test
    void stalePreferenceSnapshotIsNotCommittedAndEmptyScopeDoesNotCallCore() {
        String user = owner();
        add(user, "현장실습");
        var source = source(row());
        doAnswer(call -> {
            ObjectNode batch = response(call.getArgument(0), false);
            add(user, "장학금");
            return batch;
        }).when(core).recommend(any(), org.mockito.ArgumentMatchers.anyString());
        assertEquals(409, assertThrows(ResponseStatusException.class,
                () -> service.execute(user, source)).getStatusCode().value());
        assertTrue(store.readCurrent(user, source).isEmpty());
        assertTrue(store.readHistory(user, 0, 10).isEmpty());
        clearInvocations(core);
        assertEquals(0, service.execute(user, new AuthorizedNotices(List.of(), List.of())).inputCount());
        verifyNoInteractions(core);
        assertThrows(ResponseStatusException.class, () -> new AuthorizedNotices(List.of(), List.of(row())));
    }

    @Test
    void currentCViewDoesNotExposeReviewOrExpiredRecommendations() {
        String user = owner();
        add(user, "현장실습");
        var source = source(row());
        doAnswer(call -> {
            ObjectNode batch = response(call.getArgument(0), false);
            ObjectNode item = (ObjectNode) batch.path("results").get(0);
            item.put("primary_bucket", "review").put("eligibility", "unknown");
            ((ObjectNode) item.path("judgment")).put("eligibility", "unknown");
            item.putArray("reason_codes").add("eligibility_unknown");
            return batch;
        }).when(core).recommend(any(), org.mockito.ArgumentMatchers.anyString());
        service.execute(user, source);
        assertEquals("review", store.readCurrent(user, source).get(0).bucket());
        assertTrue(store.forC(user, source).notices().isEmpty());
        assertEquals("unknown", RecommendationHandoff.deadlineStatus("specified",
                "2026-11-26", null, Instant.parse("2026-11-26T03:00:00Z")));
        assertEquals("past", RecommendationHandoff.deadlineStatus("specified",
                "2026-11-26", "12:00", Instant.parse("2026-11-26T03:01:00Z")));
    }

    @Test
    void relativeAndCredentialBearingSourceUrlsAreRejected() {
        for (String url : List.of("/relative/path", "https://user:password@example.edu/15")) {
            assertEquals(422, assertThrows(ResponseStatusException.class,
                    () -> row(15, "board-a", url)).getStatusCode().value());
        }
    }

    @Test
    void repeatedJudgmentsAppendHistoryAndKeepOnlyLatestCurrentResult() {
        String user = owner(), other = owner();
        add(user, "현장실습");
        var source = source(row());
        doAnswer(call -> response(call.getArgument(0), false)).when(core).recommend(any(), org.mockito.ArgumentMatchers.anyString());
        var first = service.execute(user, source);
        doAnswer(call -> {
            var batch = response(call.getArgument(0), true);
            batch.put("evaluated_at", Instant.now().plusSeconds(1).toString());
            return batch;
        }).when(core).recommend(any(), org.mockito.ArgumentMatchers.anyString());
        var second = service.execute(user, source);
        assertNotEquals(first.runId(), second.runId());
        var rows = store.readHistory(user, 0, 10);
        assertEquals(2, rows.size());
        assertEquals(second.runId(), rows.get(0).run_id());
        assertEquals("analysis_error", rows.get(0).bucket());
        assertNull(rows.get(0).details());
        assertEquals(first.runId(), rows.get(1).run_id());
        assertEquals("recommend", rows.get(1).bucket());
        assertEquals("high", rows.get(1).details().relevance());
        assertEquals("matched", rows.get(1).details().condition_matches().get(0).match());
        assertEquals(rows.get(0).result_id(), rows.get(1).result_id());
        assertNotEquals(rows.get(0).id(), rows.get(1).id());
        assertEquals("analysis_error", store.readCurrent(user, source).get(0).bucket());
        assertTrue(store.forC(user, source).notices().isEmpty());
        assertTrue(store.readHistory(other, 0, 10).isEmpty());
        assertEquals(1, store.readHistory(user, 1, 1).size());
        add(user, "장학금");
        assertTrue(store.readCurrent(user, source).isEmpty());
        assertEquals(2, store.readHistory(user, 0, 10).size());
        assertThrows(ResponseStatusException.class, () -> store.readHistory(user, 0, 101));
    }

    @Test
    void validatedCommonAnalysisIsPersistedAndSuppliedToDifferentOwner() {
        String first=owner(),second=owner();
        add(first,"현장실습");
        add(second,"현장실습");
        var src=source(row());
        doAnswer(call -> {
            RecommendationHandoff.CoreRequest req=call.getArgument(0);
            if (req.preference_version()!=1) throw new IllegalStateException("unexpected_version");
            var batch=response(req,false);
            NoticeRow row=req.notices().get(0);
            var entry=batch.putArray("common_analyses").addObject().put("analysis_revision","mock-v1");
            var a=entry.putObject("analysis").put("notice_id",row.id())
                .put("notice_version",row.content_hash()).put("content_sha256",row.digest())
                .put("source_url",row.url()).put("published_at",row.posted_at());
            var interpretation=a.putObject("interpretation").put("notice_id",row.id())
                .put("kind","informational").put("eligibility_kind","not_applicable");
            interpretation.putArray("kind_evidence").addObject().put("field","title").put("quote",row.title());
            interpretation.putArray("topics");
            interpretation.putArray("requirements");
            interpretation.putArray("actions");
            var deadline=interpretation.putObject("deadline").put("kind","not_applicable")
                .putNull("date").putNull("local_time").putNull("raw_text");
            deadline.putArray("evidence").addObject().put("field","content").put("quote","신청 자격 및 마감 없음");
            batch.put("cache_hits",req.cached_analyses().size());
            return batch;
        }).when(core).recommend(any(), org.mockito.ArgumentMatchers.anyString());
        service.execute(first,src);
        service.execute(second,src);
        var captured=org.mockito.ArgumentCaptor.forClass(RecommendationHandoff.CoreRequest.class);
        verify(core,times(2)).recommend(captured.capture(), org.mockito.ArgumentMatchers.anyString());
        assertTrue(captured.getAllValues().get(0).cached_analyses().isEmpty());
        var cached=captured.getAllValues().get(1).cached_analyses();
        assertEquals(1,cached.size());
        assertEquals("mock-v1",cached.get(0).path("analysis_revision").asText());
        assertFalse(cached.get(0).toString().contains(first));
        assertEquals(1,store.readHistory(first,0,10).size());
        assertEquals(1,store.readHistory(second,0,10).size());
    }

    private Set<String> fieldNames(com.fasterxml.jackson.databind.JsonNode node) {
        Set<String> names = new HashSet<>();
        node.fieldNames().forEachRemaining(names::add);
        return names;
    }

    @Test void profileBasedEligibilityIsBoundToStoredSnapshotAndMissingFieldsAreRejected() {
        String user=owner();
        add(user,"현장실습");
        var before=preferences.read(user);
        var updated=preferences.saveProfile(user,before.preference_version(),new AcademicProfile("컴퓨터융합학부",1,"enrolled",null,null,null));
        String title="현장실습 모집",body="3학년 이상 재학생";
        var row=new NoticeRow(55,"board-a",title,body,"https://example.edu/55","2026-11-25",RecommendationHandoff.hash(title+"\n"+body));
        var authorized=source(row);
        doAnswer(call->{
            RecommendationHandoff.CoreRequest request=call.getArgument(0);
            assertEquals(updated.academic_profile(),request.academic_profile());
            var batch=response(request,false);
            var item=(ObjectNode)batch.path("results").get(0);
            item.put("primary_bucket","ineligible").put("eligibility","unmet");
            item.putArray("reason_codes").add("eligibility_unmet");
            var j=(ObjectNode)item.path("judgment");
            j.put("eligibility","unmet");
            j.putArray("profile_fields").add("year");
            j.putArray("eligibility_evidence").addObject().put("field","content").put("quote",body);
            ((ObjectNode)item.path("deadline")).putArray("evidence").addObject().put("field","title").put("quote",title);
            return batch;
        }).when(core).recommend(any(), org.mockito.ArgumentMatchers.anyString());
        assertEquals("complete",service.execute(user,authorized).status());
        var current=store.readCurrent(user,authorized).get(0);
        assertEquals("ineligible",current.bucket());
        assertTrue(current.reason().contains(body));
        assertTrue(store.forC(user,authorized).notices().isEmpty());
        // Changing academic information invalidates prior judgment just like condition changes.
        preferences.saveProfile(user,updated.preference_version(),new AcademicProfile(null,null,null,null,null,null));
        assertTrue(store.readCurrent(user,authorized).isEmpty());
        // Verify the actual handoff rejects a provider's nonexistent profile reference.
        var request=RecommendationHandoff.request(preferences.read(user),authorized);
        var batch=response(request,false);
        var item=(ObjectNode)batch.path("results").get(0);
        item.put("primary_bucket","ineligible").put("eligibility","unmet");
        item.putArray("reason_codes").add("eligibility_unmet");
        var judgment=(ObjectNode)item.path("judgment");
        judgment.put("eligibility","unmet");
        judgment.putArray("profile_fields").add("year");
        judgment.putArray("eligibility_evidence").addObject().put("field","content").put("quote",body);
        ((ObjectNode)item.path("deadline")).putArray("evidence").addObject().put("field","title").put("quote",title);
        assertEquals(502,assertThrows(ResponseStatusException.class,()->RecommendationHandoff.validate(request,batch)).getStatusCode().value());
    }

}
