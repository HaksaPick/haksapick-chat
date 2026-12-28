package com.haksapick.chat;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.haksapick.chat.ChatContract.Snapshot;
import com.haksapick.chat.RecommendationHandoff.*;
import java.util.*;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Profile;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

/** Bounded asynchronous recommendation execution; no provider call in the HTTP event handler. */
@Component
@EnableScheduling
@Profile("supabase")
@ConditionalOnProperty(name="haksapick.recommendation.worker-enabled", havingValue="true")
class RecommendationWorker {
    private static final Logger LOG=LoggerFactory.getLogger(RecommendationWorker.class);
    private static final java.time.ZoneId BUDGET_ZONE=java.time.ZoneId.of("Asia/Seoul");
    static final Set<String> USER_DAILY_LIMITS=Set.of("user_daily_call_limit","user_daily_cost_limit");
    private final RecommendationWorkStore jobs;
    private final PreferenceService preferences;
    private final RecommendationCoreClient core;
    private final RecommendationExecutionService execution;
    private final ObjectMapper json;
    private final String revision;
    private final int lookbackDays, dailyLimit;
    private final boolean deferLexicalMisses;
    @Value("${haksapick.recommendation.test-attempt-limit:5}")
    private int scopedAttemptLimit=5;
    private volatile int scopedAttempts;
    private boolean scopedLimitReported;
    @Value("${haksapick.recommendation.recovery-enabled:true}")
    private boolean recoveryEnabled=true;

    boolean launchLimitReached() { return scopedAttempts>=scopedAttemptLimit; }

    @jakarta.annotation.PostConstruct
    void validateScopedLimit() {
        if (scopedAttemptLimit<1 || scopedAttemptLimit>30)
            throw new IllegalArgumentException("invalid_scoped_attempt_limit");
    }

    RecommendationWorker(RecommendationWorkStore jobs, PreferenceService preferences, RecommendationCoreClient core,
                         RecommendationExecutionService execution, ObjectMapper json,
                         @Value("${haksapick.recommendation.policy-revision:2026-11-28-v2}") String revision,
                         @Value("${haksapick.recommendation.lookback-days:90}") int lookbackDays,
                         @Value("${haksapick.recommendation.daily-evaluation-limit:30}") int dailyLimit,
                         @Value("${haksapick.recommendation.defer-lexical-misses:false}") boolean deferLexicalMisses) {
        if (lookbackDays<7 || lookbackDays>365 || dailyLimit<1 || dailyLimit>200
                || !RecommendationHandoff.bounded(revision,128))
            throw new IllegalArgumentException("invalid_recommendation_worker_limits");
        this.jobs=jobs; this.preferences=preferences; this.core=core; this.execution=execution;
        this.json=json; this.revision=revision; this.lookbackDays=lookbackDays; this.dailyLimit=dailyLimit;
        this.deferLexicalMisses=deferLexicalMisses;
    }

    @Scheduled(fixedDelayString="${haksapick.recommendation.worker-delay-ms:5000}",scheduler="bRecommendationScheduler")
    void tick() {
        if (jobs.scoped() && scopedAttempts>=scopedAttemptLimit) {
            if (!scopedLimitReported) {
                LOG.warn("recommendation_worker_paused reason=launch_attempt_limit used={} limit={}; daily and cost caps remain active",
                        scopedAttempts,scopedAttemptLimit);
                scopedLimitReported=true;
            }
            return;
        }
        try { jobs.claim(dailyLimit).ifPresent(this::process); }
        catch (RuntimeException ex) { LOG.warn("recommendation_queue_tick_failed type={}",ex.getClass().getSimpleName()); }
    }

    @Scheduled(fixedDelayString="${haksapick.recommendation.recovery-delay-ms:300000}",scheduler="bRecommendationScheduler")
    void recovery() {
        if (!recoveryEnabled) return;
        try { jobs.recover(); }
        catch (RuntimeException ex) { LOG.warn("recommendation_recovery_failed type={}",ex.getClass().getSimpleName()); }
    }

    void process(RecommendationWorkStore.Claim claim) {
        try {
            Snapshot snapshot=preferences.read(claim.owner());
            if (snapshot.confirmed_preferences().conditions().stream()
                    .noneMatch(c->"notices".equals(c.scope()) && "include".equals(c.polarity()))) {
                jobs.finish(claim,false,null,0);
                return;
            }
            List<NoticeRow> candidates=jobs.pending(claim.owner(),snapshot.preference_version(),revision,lookbackDays,deferLexicalMisses);
            if (candidates.isEmpty()) {
                jobs.finish(claim,false,null,0);
                return;
            }
            // Rank a bounded page cheaply. One paid notice per turn gives other owners a chance.
            RankRequest request=fitPage(snapshot,candidates);
            var response=core.rank(request);
            List<NoticeRow> ranked=RecommendationHandoff.ranked(request,response);
            NoticeRow next=ranked.get(0);
            if (deferLexicalMisses) {
                int positive=response.path("positive_count").intValue();
                if (positive<ranked.size()) {
                    List<NoticeRow> due=jobs.deferLexicalMisses(claim,snapshot,
                            ranked.subList(positive,ranked.size()),revision);
                    if (positive==0) {
                        if (due.isEmpty()) {
                            jobs.finish(claim,true,null,2);
                            return;
                        }
                        next=due.get(0);
                    }
                }
            }
            if (!jobs.reserve(claim,dailyLimit)) {
                jobs.finish(claim,true,"daily_budget_exhausted",300);
                return;
            }
            if (jobs.scoped()) scopedAttempts++;
            var result=execution.execute(claim.owner(),new AuthorizedNotices(List.of(next.site_id()),List.of(next)),
                    snapshot,claim);
            LOG.info("recommendation_worker_batch status={} succeeded={} failed={}",
                    result.status(),result.succeeded(),result.failed());
            jobs.finish(claim,true,null,2);
        } catch (RuntimeException ex) {
            if (ex instanceof ResponseStatusException limited && limited.getReason()!=null
                    && USER_DAILY_LIMITS.contains(limited.getReason())) {
                // Retrying today cannot succeed and would spend the evaluation cap shared with other owners.
                LOG.info("recommendation_job_deferred reason={}",limited.getReason());
                jobs.finish(claim,true,limited.getReason(),secondsUntilBudgetReset());
                return;
            }
            LOG.warn("recommendation_job_failed type={}",ex.getClass().getSimpleName());
            long delay=Math.min(3600,30L * (1L << Math.min(7,claim.attempts())));
            jobs.finish(claim,claim.attempts()<4,"execution_failed",delay);
        }
    }

    private static long secondsUntilBudgetReset() {
        var now=java.time.ZonedDateTime.now(BUDGET_ZONE);
        var reset=now.toLocalDate().plusDays(1).atStartOfDay(BUDGET_ZONE);
        return java.time.Duration.between(now,reset).toSeconds()+5;
    }

    RankRequest fitPage(Snapshot snapshot,List<NoticeRow> candidates) {
        List<NoticeRow> page=new ArrayList<>();
        for (NoticeRow row:candidates) {
            page.add(row);
            RankRequest request=new RankRequest(snapshot.confirmed_preferences(),sites(page),List.copyOf(page));
            try {
                if (json.writeValueAsBytes(request).length>120*1024) {
                    page.remove(page.size()-1);
                    break;
                }
            } catch (JsonProcessingException ex) {
                throw new IllegalStateException("rank_context_encode_failed");
            }
        }
        if (page.isEmpty()) throw new ResponseStatusException(HttpStatus.PAYLOAD_TOO_LARGE,"rank_context_limit");
        return new RankRequest(snapshot.confirmed_preferences(),sites(page),List.copyOf(page));
    }

    private List<String> sites(List<NoticeRow> rows) {
        return rows.stream().map(NoticeRow::site_id).distinct().toList();
    }
}
