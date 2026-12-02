package com.haksapick.chat;

import com.fasterxml.jackson.databind.JsonNode;
import com.haksapick.chat.ChatContract.*;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.*;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

/** B-owned development contract. Only trusted Backend code supplies the owner and authorized rows. */
public final class RecommendationHandoff {
    private RecommendationHandoff() {}
    private static final ZoneId KST = ZoneId.of("Asia/Seoul");
    private static final Set<String> BUCKETS = Set.of("recommend", "review", "ineligible", "past", "excluded", "not_relevant");
    private static final Set<String> REASONS = Set.of("required_exclude_match", "preferred_exclude_match",
            "required_include_match", "condition_conflict", "condition_uncertain", "relevance_low", "relevance_unknown",
            "eligibility_unmet", "eligibility_unknown", "deadline_past", "deadline_unknown", "source_missing",
            "relevant_and_no_known_blocker", "include_unmatched");

    public record NoticeRow(long notice_id, String site_id, String title, String body,
                            String url, String posted_at, String content_hash) {
        public NoticeRow {
            if (notice_id <= 0 || !identifier(site_id, 128) || !bounded(title, 500)
                    || !bounded(body, 30000) || !bounded(url, 2000) || posted_at == null
                    || !posted_at.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}")
                    || content_hash == null || !content_hash.equals(hash(title + "\n" + body)))
                throw invalidSource();
            try {
                LocalDate.parse(posted_at);
                URI uri = URI.create(url);
                if (uri.getScheme() == null || !Set.of("http", "https").contains(uri.getScheme()) || uri.getHost() == null
                        || uri.getUserInfo() != null) throw invalidSource();
            } catch (IllegalArgumentException | DateTimeException ex) {
                throw invalidSource();
            }
        }
        String id() { return Long.toString(notice_id); }
        String digest() { return hash(jsonArray(title, body, url)); }
    }

    /** Source access is a precondition, not granted by this record. No browser endpoint accepts it. */
    public record AuthorizedNotices(List<String> selectedSiteIds, List<NoticeRow> rows) {
        public AuthorizedNotices {
            if (selectedSiteIds == null || rows == null || selectedSiteIds.size() > 100 || rows.size() > 100
                    || selectedSiteIds.stream().anyMatch(s -> !identifier(s, 128))
                    || new HashSet<>(selectedSiteIds).size() != selectedSiteIds.size()) throw invalidSource();
            Set<String> ids = new HashSet<>();
            for (NoticeRow row : rows) {
                if (row == null || !selectedSiteIds.contains(row.site_id()) || !ids.add(row.id()))
                    throw invalidSource();
            }
            selectedSiteIds = List.copyOf(selectedSiteIds);
            rows = List.copyOf(rows);
        }
    }

    record CoreRequest(long preference_version, Confirmed confirmed_preferences,
                       List<String> selected_site_ids, List<NoticeRow> notices, List<JsonNode> cached_analyses,
                       @com.fasterxml.jackson.annotation.JsonInclude(com.fasterxml.jackson.annotation.JsonInclude.Include.NON_NULL) AcademicProfile academic_profile) {
        CoreRequest(long preference_version, Confirmed confirmed_preferences,List<String> selected_site_ids,List<NoticeRow> notices,List<JsonNode> cached_analyses) {
            this(preference_version,confirmed_preferences,selected_site_ids,notices,cached_analyses,null);
        }
        CoreRequest(long preference_version, Confirmed confirmed_preferences,
                    List<String> selected_site_ids, List<NoticeRow> notices) {
            this(preference_version, confirmed_preferences, selected_site_ids, notices, List.of());
        }
    }
    record RankRequest(Confirmed confirmed_preferences, List<String> selected_site_ids,
                       List<NoticeRow> notices) {}
    record CachedCommon(NoticeRow row, String revision, JsonNode envelope) {}
    public record CurrentResult(String id, String notice_version, long preference_version,
                                String bucket, String reason, String deadline,
                                List<String> reason_codes, Instant evaluated_at) {}
    public record NoticeLink(String id, String notice_version, String reason) {}
    public record RecommendationCard(String id, String title, String category, String department,
                                     String publishedAt, String sourceUrl, String reason, List<String> tags,
                                     String notice_version, Instant evaluated_at,
                                     String bucket,List<String> checkItems,String deadline,String originalBucket) {
        public RecommendationCard(String id,String title,String category,String department,String publishedAt,String sourceUrl,String reason,List<String> tags,String notice_version,Instant evaluated_at) {
            this(id,title,category,department,publishedAt,sourceUrl,reason,tags,notice_version,evaluated_at,"recommend",List.of(),null,null);
        }
    }
    /** Current public source, not a claim that an old recommendation version is still current. */
    public record NoticeDetails(String id,String title,String content,String category,String department,
                                String publishedAt,String sourceUrl,String noticeVersion) {}
    // C main 8253075 uses content_version on the notification request.
    public record NotificationCandidate(String user_id, String notice_id, String content_version,
                                        boolean notify_candidate, String reason) {}
    public record Presentation(List<NoticeLink> notices, List<NotificationCandidate> notificationCandidates) {}
    public record Execution(String status, int inputCount, int succeeded, int failed, String runId) {
        Execution(String status, int inputCount, int succeeded, int failed) {
            this(status, inputCount, succeeded, failed, null);
        }
    }
    public record ConditionMatch(String condition_id, String match) {}
    public record DecisionDetails(String relevance, String eligibility, String deadline_status,
                                  List<ConditionMatch> condition_matches) {}
    public record HistoryResult(String id, String run_id, String result_id, String notice_id,
                                String notice_version, String title, String source_url, String site_id,
                                String posted_at, long preference_version, Instant evaluated_at,
                                String bucket, String reason, List<String> reason_codes,
                                String deadline_kind, String deadline_date, String deadline_time,
                                DecisionDetails details, String origin, String policy_revision) {}

    record Item(NoticeRow source, long preferenceVersion, Instant evaluatedAt, String bucket,
                String reason, List<String> reasonCodes, String deadlineKind, String deadlineDate,
                String deadlineTime, DecisionDetails details) {
        Item(NoticeRow source, long preferenceVersion, Instant evaluatedAt, String bucket,
             String reason, List<String> reasonCodes, String deadlineKind, String deadlineDate,
             String deadlineTime) {
            this(source, preferenceVersion, evaluatedAt, bucket, reason, reasonCodes,
                    deadlineKind, deadlineDate, deadlineTime, null);
        }
        boolean visibleAt(Instant now) {
            return "recommend".equals(bucket)
                    && Set.of("open", "not_applicable").contains(
                            deadlineStatus(deadlineKind, deadlineDate, deadlineTime, now));
        }
    }
    record CheckedBatch(Execution execution, List<Item> items, List<CachedCommon> commonAnalyses) {}

    static CoreRequest request(Snapshot snapshot, AuthorizedNotices source) {
        if (source.rows().size() > 3) throw invalidSource();
        return new CoreRequest(snapshot.preference_version(), snapshot.confirmed_preferences(),
                source.selectedSiteIds(), source.rows(),List.of(),snapshot.academic_profile());
    }

    static CheckedBatch validate(CoreRequest request, JsonNode response) {
        require(response != null && response.isObject());
        require(number(response, "preference_version") == request.preference_version());
        require(number(response, "input_count") == request.notices().size());
        // Backend sends selected rows only, so any exclusion is a contract failure.
        require(array(response, "excluded_notice_ids", 3).isEmpty());
        Instant evaluatedAt;
        try { evaluatedAt = OffsetDateTime.parse(value(response, "evaluated_at", 80)).toInstant(); }
        catch (DateTimeException ex) { throw invalidCore(); }
        require(!evaluatedAt.isAfter(Instant.now().plusSeconds(300)));
        require(Set.of("keyword", "bm25_bigram", "bm25_dictionary_bigram")
                .contains(value(response, "retrieval_used", 40)));
        long positive = number(response, "retrieval_positive_count");
        require(positive >= 0 && positive <= request.notices().size());
        String fallback = optional(response, "retrieval_fallback_reason", 80);
        require(fallback == null || "corpus_chars_limit".equals(fallback));
        JsonNode results = array(response, "results", 3);
        JsonNode failures = array(response, "failures", 3);
        String status = value(response, "status", 16);
        require(status.equals(failures.isEmpty() ? "complete" : results.isEmpty() ? "failed" : "partial"));
        Map<String, NoticeRow> outstanding = new HashMap<>();
        for (NoticeRow row : request.notices()) outstanding.put(row.id(), row);
        List<Item> items = new ArrayList<>();
        for (JsonNode result : results) {
            NoticeRow row = bind(result, request, outstanding);
            items.add(verifyResult(result, row, request, evaluatedAt));
        }
        for (JsonNode failure : failures) {
            NoticeRow row = bind(failure, request, outstanding);
            String stage = value(failure, "stage", 20);
            String reason = value(failure, "reason", 30);
            require("analysis_error".equals(value(failure, "primary_bucket", 20))
                    && Set.of("analysis", "recommendation").contains(stage)
                    && ("budget_blocked".equals(reason) || (stage + "_failed").equals(reason)));
            items.add(new Item(row, request.preference_version(), evaluatedAt, "analysis_error",
                    "공지 분석을 완료하지 못했습니다.", List.of(reason), "unknown", null, null));
        }
        require(outstanding.isEmpty());
        List<CachedCommon> common = new ArrayList<>();
        Set<String> cachedIds = new HashSet<>();
        if (response.has("common_analyses")) {
            Map<String, NoticeRow> byId = new HashMap<>();
            for (NoticeRow row : request.notices()) byId.put(row.id(), row);
            for (JsonNode entry : array(response, "common_analyses", 3)) {
                String revision = value(entry, "analysis_revision", 256);
                JsonNode analysis = entry.path("analysis");
                String id = value(analysis, "notice_id", 20);
                NoticeRow row = byId.get(id);
                require(row != null && cachedIds.add(id)
                        && row.content_hash().equals(value(analysis, "notice_version", 64))
                        && row.digest().equals(value(analysis, "content_sha256", 64))
                        && row.url().equals(value(analysis, "source_url", 2000))
                        && row.posted_at().equals(value(analysis, "published_at", 10))
                        && analysis.path("interpretation").isObject()
                        && id.equals(value(analysis.path("interpretation"), "notice_id", 20))
                        && entry.toString().getBytes(StandardCharsets.UTF_8).length <= 96 * 1024);
                common.add(new CachedCommon(row, revision, entry.deepCopy()));
            }
            for (JsonNode result : results) require(cachedIds.contains(value(result, "notice_id", 20)));
            long hits = number(response, "cache_hits");
            require(hits >= 0 && hits <= common.size());
        }
        return new CheckedBatch(new Execution(status, request.notices().size(), results.size(), failures.size()),
                List.copyOf(items), List.copyOf(common));
    }

    static List<NoticeRow> ranked(RankRequest request, JsonNode response) {
        require(response != null && response.isObject());
        long positive = number(response, "positive_count");
        require(positive >= 0 && positive <= request.notices().size());
        Map<String, NoticeRow> remaining = new HashMap<>();
        for (NoticeRow row : request.notices()) require(remaining.put(row.id(), row) == null);
        List<NoticeRow> out = new ArrayList<>();
        for (JsonNode id : array(response, "notice_ids", 30)) {
            require(id.isTextual());
            NoticeRow row = remaining.remove(id.textValue());
            require(row != null);
            out.add(row);
        }
        require(remaining.isEmpty());
        return List.copyOf(out);
    }

    private static NoticeRow bind(JsonNode result, CoreRequest request, Map<String, NoticeRow> outstanding) {
        NoticeRow row = outstanding.remove(value(result, "notice_id", 20));
        require(row != null);
        require(row.content_hash().equals(value(result, "notice_version", 64))
                && row.digest().equals(value(result, "content_sha256", 64))
                && row.url().equals(value(result, "source_url", 2000))
                && request.preference_version() == number(result, "preference_version"));
        return row;
    }

    private static Item verifyResult(JsonNode result, NoticeRow row, CoreRequest request, Instant evaluatedAt) {
        String bucket = value(result, "primary_bucket", 20);
        require(BUCKETS.contains(bucket));
        String relevance = value(result, "relevance", 20), eligibility = value(result, "eligibility", 40);
        require(Set.of("high", "medium", "low", "unknown").contains(relevance));
        require(Set.of("unknown", "not_applicable","unmet","met_stated_requirements").contains(eligibility));
        JsonNode judgment = result.path("judgment");
        require(row.id().equals(value(judgment, "notice_id", 20))
                && relevance.equals(value(judgment, "relevance", 20))
                && eligibility.equals(value(judgment, "eligibility", 40)));
        Set<String> profileFields=new HashSet<>();
        for(JsonNode f:array(judgment,"profile_fields",6)) {
            require(f.isTextual() && profileFields.add(f.textValue())
                    && AcademicProfileValidation.present(request.academic_profile(),f.textValue()));
        }
        require(!Set.of("unmet","met_stated_requirements").contains(eligibility) || !profileFields.isEmpty());
        value(judgment, "relevance_reason", 500);
        value(judgment, "eligibility_reason", 500);
        evidence(judgment, "relevance_evidence", 4, !"unknown".equals(relevance), row);
        evidence(judgment, "eligibility_evidence", 8, !"unknown".equals(eligibility), row);
        boolean conflict = bool(judgment, "condition_conflict");
        Map<String, Condition> conditions = new LinkedHashMap<>();
        for (Condition c : request.confirmed_preferences().conditions())
            if ("notices".equals(c.scope())) require(conditions.put(c.condition_id(), c) == null);
        boolean hardExclude = false, softExclude = false, requiredInclude = false, ambiguousExclude = false,
                ambiguousInclude = false, includePossible = false, excludePossible = false,
                hasInclude = false, matchedInclude = false;
        String matchedText = null;
        List<ConditionMatch> matches = new ArrayList<>();
        for (JsonNode a : array(judgment, "conditions", 100)) {
            Condition condition = conditions.remove(value(a, "condition_id", 128));
            require(condition != null);
            String match = value(a, "match", 16);
            require(Set.of("matched", "not_matched", "unknown").contains(match));
            matches.add(new ConditionMatch(condition.condition_id(), match));
            value(a, "reason", 300);
            evidence(a, "evidence", 3, !"unknown".equals(match), row);
            boolean include = "include".equals(condition.polarity());
            boolean required = "required".equals(condition.strength());
            if (include) {
                hasInclude = true;
                matchedInclude |= "matched".equals(match);
                includePossible |= !"not_matched".equals(match);
                if ("matched".equals(match)) {
                    require(!"low".equals(relevance));
                    requiredInclude |= required;
                    if (matchedText == null) matchedText = condition.text();
                }
                ambiguousInclude |= required && "unknown".equals(match);
            } else {
                excludePossible |= !"not_matched".equals(match);
                hardExclude |= required && "matched".equals(match);
                softExclude |= !required && "matched".equals(match);
                ambiguousExclude |= "unknown".equals(match);
            }
        }
        require(conditions.isEmpty() && (!conflict || (includePossible && excludePossible)));
        String exclusion = conflict ? "ambiguous" : hardExclude ? "required_match"
                : ambiguousExclude ? "ambiguous" : softExclude ? "preferred_match" : "none";
        require(exclusion.equals(value(result, "exclusion_match", 30))
                && requiredInclude == bool(result, "required_include_match")
                && softExclude == bool(result, "preferred_exclude_match"));

        JsonNode deadline = result.path("deadline");
        String kind = value(deadline, "kind", 20);
        String date = optional(deadline, "date", 10);
        String time = optional(deadline, "local_time", 5);
        String raw = optional(deadline, "raw_text", 600);
        require(Set.of("specified", "open_ended", "not_applicable", "unknown").contains(kind));
        evidence(deadline, "evidence", 3, !"unknown".equals(kind), row);
        if ("specified".equals(kind)) {
            require(date != null && raw != null && date.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}")
                    && (time == null || time.matches("(?:[01][0-9]|2[0-3]):[0-5][0-9]")));
        } else require(date == null && time == null);
        if (raw != null) {
            boolean found = false;
            for (JsonNode e : deadline.path("evidence"))
                found |= value(e, "quote", 600).contains(raw);
            require(found);
        }
        String deadlineState;
        try { deadlineState = deadlineStatus(kind, date, time, evaluatedAt); }
        catch (DateTimeException ex) { throw invalidCore(); }
        require(deadlineState.equals(value(result, "deadline_status", 20)));
        boolean includeUnmatched = hasInclude && !includePossible;
        boolean ambiguous = ambiguousExclude || ambiguousInclude || (hasInclude && !matchedInclude && includePossible);
        // Mirror only the deterministic policy at the persistence/delivery boundary.
        String expected = conflict ? "review" : hardExclude ? "excluded"
                : includeUnmatched ? "not_relevant"
                : "low".equals(relevance) && !ambiguous ? "not_relevant"
                : "past".equals(deadlineState) ? "past"
                : "unmet".equals(eligibility) ? "ineligible"
                : ambiguous || Set.of("unknown", "low").contains(relevance)
                    || "unknown".equals(eligibility) || "unknown".equals(deadlineState) ? "review" : "recommend";
        require(expected.equals(bucket));
        List<String> codes = new ArrayList<>();
        for (JsonNode code : array(result, "reason_codes", 16)) {
            require(code.isTextual() && REASONS.contains(code.textValue()) && !codes.contains(code.textValue()));
            codes.add(code.textValue());
        }
        List<String> expectedCodes = new ArrayList<>();
        if (hardExclude) expectedCodes.add("required_exclude_match");
        if (softExclude) expectedCodes.add("preferred_exclude_match");
        if (requiredInclude) expectedCodes.add("required_include_match");
        if (conflict) expectedCodes.add("condition_conflict");
        if (ambiguous) expectedCodes.add("condition_uncertain");
        if (includeUnmatched) expectedCodes.add("include_unmatched");
        if (Set.of("low", "unknown").contains(relevance)) expectedCodes.add("relevance_" + relevance);
        if (Set.of("unmet","unknown").contains(eligibility)) expectedCodes.add("eligibility_"+eligibility);
        if (Set.of("past", "unknown").contains(deadlineState)) expectedCodes.add("deadline_" + deadlineState);
        if (expectedCodes.isEmpty()) expectedCodes.add("relevant_and_no_known_blocker");
        require(new HashSet<>(codes).equals(new HashSet<>(expectedCodes)));
        // Display reason is derived from the owner's approved condition and validated labels,
        // not from arbitrary provider text. Raw model answers and notice body are not persisted.
        String reason = switch (bucket) {
            case "recommend" -> matchedText == null ? "확정 관심 조건과 관련된 공지입니다."
                    : "관심 조건 '" + matchedText + "'에 해당하는 공지입니다.";
            case "review" -> "관심 조건, 신청 자격 또는 마감 정보를 추가 확인해야 합니다.";
            case "ineligible" -> "확인된 지원 자격을 충족하지 않습니다. 원문 근거: "
                    + sourceExcerpt(judgment.path("eligibility_evidence"));
            case "past" -> "신청 기한이 지났습니다.";
            case "excluded" -> "필수 제외 조건에 해당합니다.";
            default -> "확정 관심 조건과 관련성이 낮습니다.";
        };
        return new Item(row, request.preference_version(), evaluatedAt, bucket, reason,
                List.copyOf(codes), kind, date, time,
                new DecisionDetails(relevance, eligibility, deadlineState, List.copyOf(matches)));
    }

    private static String sourceExcerpt(JsonNode evidence) {
        // Only previously validated verbatim public source quotes; never provider free text or profile values.
        StringBuilder text=new StringBuilder();
        for(JsonNode e:evidence) {
            if(!text.isEmpty()) text.append(" / ");
            text.append(e.path("quote").asText());
            if(text.length()>400) break;
        }
        String excerpt=text.toString();
        if(excerpt.length()<=400)return excerpt;
        int end=400;
        if(Character.isHighSurrogate(excerpt.charAt(end-1)))end--;
        return excerpt.substring(0,end)+"…";
    }

    static String deadlineStatus(String kind, String date, String time, Instant now) {
        if ("unknown".equals(kind) || "not_applicable".equals(kind)) return kind;
        if ("open_ended".equals(kind)) return "open";
        ZonedDateTime local = now.atZone(KST);
        int comparison = local.toLocalDate().compareTo(LocalDate.parse(date));
        if (comparison != 0) return comparison > 0 ? "past" : "open";
        if (time == null) return "unknown";
        return local.toLocalTime().withSecond(0).withNano(0).isAfter(LocalTime.parse(time)) ? "past" : "open";
    }

    private static void evidence(JsonNode parent, String name, int max, boolean needed, NoticeRow row) {
        JsonNode entries = array(parent, name, max);
        require(!needed || !entries.isEmpty());
        for (JsonNode entry : entries) {
            String field = value(entry, "field", 10), quote = value(entry, "quote", 600);
            require(Set.of("title", "content").contains(field));
            require(("title".equals(field) ? row.title() : row.body()).contains(quote));
        }
    }
    private static JsonNode array(JsonNode n, String key, int max) {
        JsonNode a = n.path(key);
        require(a.isArray() && a.size() <= max);
        return a;
    }
    private static String value(JsonNode n, String key, int max) {
        JsonNode v = n.path(key);
        require(v.isTextual() && bounded(v.textValue(), max));
        return v.textValue();
    }
    private static String optional(JsonNode n, String key, int max) {
        JsonNode v = n.get(key);
        return v == null || v.isNull() ? null : value(n, key, max);
    }
    private static long number(JsonNode n, String key) {
        JsonNode v = n.path(key);
        require(v.isIntegralNumber() && v.canConvertToLong());
        return v.longValue();
    }
    private static boolean bool(JsonNode n, String key) {
        JsonNode v = n.path(key);
        require(v.isBoolean());
        return v.booleanValue();
    }
    static boolean bounded(String s, int max) {
        return s != null && !s.isBlank() && s.codePointCount(0, s.length()) <= max;
    }
    private static boolean identifier(String s, int max) {
        return bounded(s, max) && s.equals(s.strip());
    }
    private static void require(boolean valid) {
        if (!valid) throw invalidCore();
    }
    static ResponseStatusException invalidCore() {
        return new ResponseStatusException(HttpStatus.BAD_GATEWAY, "invalid_recommendation_core_response");
    }
    static ResponseStatusException invalidSource() {
        return new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, "invalid_authorized_notice_source");
    }
    static String hash(String text) {
        try { return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                .digest(text.getBytes(StandardCharsets.UTF_8))); }
        catch (java.security.NoSuchAlgorithmException e) { throw new IllegalStateException("sha256_unavailable"); }
    }
    // Match Python json.dumps(..., ensure_ascii=False, separators=(",", ":")) for the content digest.
    static String jsonArray(String... fields) {
        StringJoiner out = new StringJoiner(",", "[", "]");
        for (String field : fields) {
            StringBuilder s = new StringBuilder("\"");
            for (int i = 0; i < field.length(); i++) {
                char c = field.charAt(i);
                switch (c) {
                    case '"' -> s.append("\\\"");
                    case '\\' -> s.append("\\\\");
                    case '\b' -> s.append("\\b");
                    case '\f' -> s.append("\\f");
                    case '\n' -> s.append("\\n");
                    case '\r' -> s.append("\\r");
                    case '\t' -> s.append("\\t");
                    default -> {
                        if (c < 32) s.append(String.format(Locale.ROOT, "\\u%04x", (int)c));
                        else s.append(c);
                    }
                }
            }
            out.add(s.append('"').toString());
        }
        return out.toString();
    }
}
