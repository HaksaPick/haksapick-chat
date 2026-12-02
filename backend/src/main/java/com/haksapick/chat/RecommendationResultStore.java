package com.haksapick.chat;

import com.haksapick.chat.ChatContract.Snapshot;
import com.haksapick.chat.RecommendationHandoff.*;
import java.time.Instant;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.persistence.EntityManager;
import org.springframework.data.domain.PageRequest;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.beans.factory.ObjectProvider;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

/** Transactional current result/history/common-analysis store with worker outbox staging. */
@Service
public class RecommendationResultStore {
    private final PreferenceService preferences;
    private final RecommendationRepository records;
    private final RecommendationHistoryRepository history;
    private final EntityManager entityManager;
    private final ObjectMapper json;
    private final RecommendationAnalysisCache cache;
    private final ObjectProvider<RecommendationWorkStore> work;
    private final String policyRevision;

    RecommendationResultStore(PreferenceService preferences, RecommendationRepository records,
                              RecommendationHistoryRepository history, EntityManager entityManager, ObjectMapper json,
                              RecommendationAnalysisCache cache, ObjectProvider<RecommendationWorkStore> work,
                              @Value("${haksapick.recommendation.policy-revision:2026-11-28-v2}") String policyRevision) {
        this.preferences = preferences;
        this.records = records;
        this.history = history;
        this.entityManager = entityManager;
        this.json = json;
        this.cache = cache;
        this.work = work;
        if (!RecommendationHandoff.bounded(policyRevision, 128)) throw new IllegalArgumentException("invalid_policy_revision");
        this.policyRevision = policyRevision;
    }

    @Transactional
    void save(String owner, Snapshot snapshot, CheckedBatch batch, String runId, RecommendationWorkStore.Claim claim) {
        RecommendationWorkStore jobs = work.getIfAvailable();
        if (claim != null) {
            if (jobs == null || !owner.equals(claim.owner())) throw new IllegalStateException("worker_claim_mismatch");
            jobs.checkClaim(claim, snapshot, batch.items().stream().map(Item::source).toList());
        }
        if (!preferences.read(owner).equals(snapshot))
            throw new ResponseStatusException(HttpStatus.CONFLICT, "stale_recommendation_preferences");
        cache.save(batch.commonAnalyses());
        // Store only after the whole Core response was validated; failures remain explicit.
        for (Item item : batch.items()) {
            String key = RecommendationRecord.key(owner, snapshot.preference_version(), item.source());
            RecommendationRecord existing = records.findById(key).orElse(null);
            if (existing == null) records.save(new RecommendationRecord(owner, item, policyRevision));
            else {
                existing.toItem(owner, snapshot.preference_version(), item.source());
                existing.updateIfNewer(item, policyRevision);
            }
            // Same transaction: a failed history insert rolls back the current result as well.
            entityManager.persist(new RecommendationHistoryRecord(owner, runId, item, json, policyRevision));
        }
        records.flush();
        if (claim != null) jobs.stageNotifications(owner, snapshot, batch.items(), policyRevision);
    }

    private List<Item> current(String owner, AuthorizedNotices source) {
        long version = preferences.read(owner).preference_version();
        List<Item> out = new ArrayList<>();
        for (NoticeRow row : source.rows()) {
            records.findById(RecommendationRecord.key(owner, version, row))
                    .filter(r -> r.usable(policyRevision))
                    .ifPresent(r -> out.add(r.toItem(owner, version, row)));
        }
        return out;
    }

    /** Historical judgments, including earlier setting/source versions; owner from authenticated server code. */
    @Transactional(readOnly = true)
    public List<HistoryResult> readHistory(String owner, int page, int size) {
        requireOwner(owner);
        if (page < 0 || page > 10000 || size < 1 || size > 100)
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "invalid_history_page");
        return history.findByOwnerIdAndOriginOrderByEvaluatedAtDescIdDesc(owner, "core", PageRequest.of(page, size))
                .stream().map(row -> row.toView(json)).toList();
    }

    /** Current classification view for the current authorized source and preference version. */
    @Transactional(readOnly = true)
    public List<CurrentResult> readCurrent(String owner, AuthorizedNotices source) {
        requireOwner(owner);
        return current(owner, source).stream().map(i -> new CurrentResult(i.source().id(),
                i.source().content_hash(), i.preferenceVersion(), i.bucket(), i.reason(),
                i.deadlineDate(), i.reasonCodes(), i.evaluatedAt())).toList();
    }

    /** Only safe, still-open recommendations are eligible for notification delivery. */
    @Transactional(readOnly = true)
    public Presentation forC(String owner, AuthorizedNotices source) {
        requireOwner(owner);
        Instant now = Instant.now();
        List<NoticeLink> notices = new ArrayList<>();
        List<NotificationCandidate> candidates = new ArrayList<>();
        for (Item i : current(owner, source)) {
            if (!i.visibleAt(now)) continue;
            var jobs=work.getIfAvailable();
            if (jobs!=null && jobs.card(owner,policyRevision,i.source().notice_id()).isEmpty()) continue;
            String id = i.source().id(), version = i.source().content_hash();
            notices.add(new NoticeLink(id, version, i.reason()));
            candidates.add(new NotificationCandidate(owner, id, version, true, i.reason()));
        }
        return new Presentation(List.copyOf(notices), List.copyOf(candidates));
    }

    static void requireOwner(String owner) {
        if (!RecommendationHandoff.bounded(owner, 255))
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "missing_recommendation_owner");
    }
}
