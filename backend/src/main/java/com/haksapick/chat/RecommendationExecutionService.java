package com.haksapick.chat;

import com.haksapick.chat.RecommendationHandoff.*;
import org.springframework.stereotype.Service;
import java.util.UUID;

/**
 * Backend-only orchestration. The worker supplies rows from the trusted A scope JOIN.
 * No browser-provided source rows. Outbox staging is tied to the validated worker claim.
 */
@Service
public class RecommendationExecutionService {
    private final PreferenceService preferences;
    private final RecommendationCoreClient core;
    private final RecommendationResultStore store;
    private final RecommendationAnalysisCache cache;

    RecommendationExecutionService(PreferenceService preferences, RecommendationCoreClient core,
                                   RecommendationResultStore store, RecommendationAnalysisCache cache) {
        this.preferences = preferences;
        this.core = core;
        this.store = store;
        this.cache = cache;
    }

    public Execution execute(String owner, AuthorizedNotices source) {
        RecommendationResultStore.requireOwner(owner);
        var snapshot = preferences.read(owner);
        return execute(owner, source, snapshot, null);
    }

    Execution execute(String owner, AuthorizedNotices source, ChatContract.Snapshot snapshot,
                      RecommendationWorkStore.Claim claim) {
        RecommendationResultStore.requireOwner(owner);
        var request = cache.attach(RecommendationHandoff.request(snapshot, source));
        if (request.notices().isEmpty()) return new Execution("complete", 0, 0, 0);
        // Model work is outside the persistence transaction.
        var batch = RecommendationHandoff.validate(request, core.recommend(request, owner));
        String runId = UUID.randomUUID().toString();
        store.save(owner, snapshot, batch, runId, claim);
        var result = batch.execution();
        return new Execution(result.status(), result.inputCount(), result.succeeded(), result.failed(), runId);
    }
}
