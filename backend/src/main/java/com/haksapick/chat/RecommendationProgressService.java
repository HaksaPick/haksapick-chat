package com.haksapick.chat;

import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Profile;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@Profile("supabase")
class RecommendationProgressService {
    private final RecommendationWorkStore jobs;
    private final PreferenceService preferences;
    private final ObjectProvider<RecommendationWorker> workers;
    private final String revision;
    private final int dailyLimit;

    RecommendationProgressService(RecommendationWorkStore jobs,PreferenceService preferences,
            ObjectProvider<RecommendationWorker> workers,
            @Value("${haksapick.recommendation.policy-revision:2026-11-28-v2}") String revision,
            @Value("${haksapick.recommendation.daily-evaluation-limit:30}") int dailyLimit) {
        this.jobs=jobs;this.preferences=preferences;this.workers=workers;
        this.revision=revision;this.dailyLimit=dailyLimit;
    }

    @Transactional(readOnly=true)
    RecommendationProgress read(String owner) {
        RecommendationIntegrationService.requireOwner(owner);
        var snapshot=preferences.read(owner);
        long version=snapshot.preference_version();
        var job=jobs.progress(owner,version,revision);
        if (snapshot.confirmed_preferences().conditions().stream()
                .noneMatch(c->"notices".equals(c.scope()) && "include".equals(c.polarity())))
            return status("idle","no_conditions",job,version);
        // Completed work remains completed even when the worker is subsequently disabled.
        if (job!=null && job.completed())
            return status(job.lastError()==null?"completed":"failed",job.lastError(),job,version);
        if (!jobs.acceptsOwner(owner))return status("blocked","worker_scope_mismatch",job,version);
        var worker=workers.getIfAvailable();
        if (worker==null)return status("blocked","worker_unavailable",job,version);
        if (job==null)return status("idle",null,null,version);
        // The last allowed attempt may still be in flight; don't label it stopped.
        if (job.processing())return status("processing",null,job,version);
        if (jobs.scoped() && worker.launchLimitReached())
            return status("blocked","launch_attempt_limit",job,version);
        if (job.dailyAttempts()>=dailyLimit)return status("blocked","daily_budget_exhausted",job,version);
        if (job.lastError()!=null && RecommendationWorker.USER_DAILY_LIMITS.contains(job.lastError()))
            return status("blocked",job.lastError(),job,version);
        if (job.lastError()!=null)return status("retrying",job.lastError(),job,version);
        return status("queued",null,job,version);
    }

    private RecommendationProgress status(String state,String reason,RecommendationWorkStore.ProgressRow job,long version) {
        return new RecommendationProgress(state,reason,job==null?0:job.processed(),job==null?0:job.failed(),
                version,job==null?null:job.updatedAt());
    }
}
