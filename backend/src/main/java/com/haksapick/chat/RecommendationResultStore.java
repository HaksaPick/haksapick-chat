package com.haksapick.chat;

import com.haksapick.chat.ChatContract.Snapshot;
import com.haksapick.chat.RecommendationHandoff.*;
import java.time.Instant;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

/** Transactional development store. Public web routes are intentionally not added. */
@Service
public class RecommendationResultStore {
    private final PreferenceService preferences;
    private final RecommendationRepository records;

    RecommendationResultStore(PreferenceService preferences, RecommendationRepository records) {
        this.preferences = preferences;
        this.records = records;
    }

    @Transactional
    void save(String owner, Snapshot snapshot, CheckedBatch batch) {
        if (!preferences.read(owner).equals(snapshot))
            throw new ResponseStatusException(HttpStatus.CONFLICT, "stale_recommendation_preferences");
        // Store only after the whole Core response was validated; failures remain explicit.
        for (Item item : batch.items()) {
            String key = RecommendationRecord.key(owner, snapshot.preference_version(), item.source());
            RecommendationRecord existing = records.findById(key).orElse(null);
            if (existing == null) records.save(new RecommendationRecord(owner, item));
            else {
                existing.toItem(owner, snapshot.preference_version(), item.source());
                existing.updateIfNewer(item);
            }
        }
        records.flush();
    }

    private List<Item> current(String owner, AuthorizedNotices source) {
        long version = preferences.read(owner).preference_version();
        List<Item> out = new ArrayList<>();
        for (NoticeRow row : source.rows()) {
            records.findById(RecommendationRecord.key(owner, version, row))
                    .ifPresent(r -> out.add(r.toItem(owner, version, row)));
        }
        return out;
    }

    /** Internal classification history view for the current authorized source and preference version. */
    @Transactional(readOnly = true)
    public List<CurrentResult> readCurrent(String owner, AuthorizedNotices source) {
        requireOwner(owner);
        return current(owner, source).stream().map(i -> new CurrentResult(i.source().id(),
                i.source().content_hash(), i.preferenceVersion(), i.bucket(), i.reason(),
                i.deadlineDate(), i.reasonCodes(), i.evaluatedAt())).toList();
    }

    /** Current C main cannot distinguish buckets. Only safe, still-open recommendations go to it. */
    @Transactional(readOnly = true)
    public Presentation forC(String owner, AuthorizedNotices source) {
        requireOwner(owner);
        Instant now = Instant.now();
        List<NoticeLink> notices = new ArrayList<>();
        List<NotificationCandidate> candidates = new ArrayList<>();
        for (Item i : current(owner, source)) {
            if (!i.visibleAt(now)) continue;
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
