package com.haksapick.chat;

import jakarta.persistence.*;
import java.time.Instant;
import java.util.List;

/** Development result snapshot. No original notice text, model output, or profile is stored. */
@Entity
@Table(name = "b_recommendation_result", indexes = @Index(name = "idx_b_rec_owner_version",
        columnList = "owner_id,preference_version"))
class RecommendationRecord {
    @Id @Column(length = 64)
    private String id;
    @Column(name = "owner_id", nullable = false, length = 255)
    private String ownerId;
    @Column(name = "notice_id", nullable = false, length = 20)
    private String noticeId;
    @Column(name = "notice_version", nullable = false, length = 64)
    private String noticeVersion;
    @Column(name = "content_sha256", nullable = false, length = 64)
    private String contentSha256;
    @Column(name = "site_id", nullable = false, length = 128)
    private String siteId;
    @Column(name = "posted_at", nullable = false, length = 10)
    private String postedAt;
    @Column(name = "preference_version", nullable = false)
    private long preferenceVersion;
    @Column(name = "evaluated_at", nullable = false)
    private Instant evaluatedAt;
    @Column(nullable = false, length = 20)
    private String bucket;
    @Column(nullable = false, length = 600)
    private String reason;
    @Column(name = "reason_codes", nullable = false, length = 600)
    private String reasonCodes;
    @Column(name = "deadline_kind", nullable = false, length = 20)
    private String deadlineKind;
    @Column(name = "deadline_date", length = 10)
    private String deadlineDate;
    @Column(name = "deadline_time", length = 5)
    private String deadlineTime;
    @Column(name="policy_revision", length=128)
    private String policyRevision;
    @org.hibernate.annotations.ColumnDefault("'core'")
    @Column(length=16, nullable=false)
    private String origin = "core";
    @Version
    private Long lockVersion;

    protected RecommendationRecord() {}

    static String key(String owner, long version, RecommendationHandoff.NoticeRow row) {
        return RecommendationHandoff.hash(RecommendationHandoff.jsonArray(owner, Long.toString(version),
                row.id(), row.content_hash(), row.digest(), row.site_id(), row.posted_at()));
    }

    RecommendationRecord(String owner, RecommendationHandoff.Item item, String policyRevision) {
        var row = item.source();
        id = key(owner, item.preferenceVersion(), row);
        ownerId = owner;
        noticeId = row.id();
        noticeVersion = row.content_hash();
        contentSha256 = row.digest();
        siteId = row.site_id();
        postedAt = row.posted_at();
        preferenceVersion = item.preferenceVersion();
        this.policyRevision = policyRevision;
        assign(item);
    }

    boolean usable(String revision) { return "core".equals(origin) && revision.equals(policyRevision); }
    void updateIfNewer(RecommendationHandoff.Item item, String revision) {
        if (item.evaluatedAt().isAfter(evaluatedAt)) {
            policyRevision = revision;
            origin = "core";
            assign(item);
        }
    }
    private void assign(RecommendationHandoff.Item item) {
        evaluatedAt = item.evaluatedAt();
        bucket = item.bucket();
        reason = item.reason();
        reasonCodes = String.join(",", item.reasonCodes());
        deadlineKind = item.deadlineKind();
        deadlineDate = item.deadlineDate();
        deadlineTime = item.deadlineTime();
    }
    RecommendationHandoff.Item toItem(String owner, long version, RecommendationHandoff.NoticeRow row) {
        // Check full owner/source identity as well as the lookup key.
        if (!ownerId.equals(owner) || preferenceVersion != version || !noticeId.equals(row.id())
                || !noticeVersion.equals(row.content_hash()) || !contentSha256.equals(row.digest())
                || !siteId.equals(row.site_id()) || !postedAt.equals(row.posted_at()))
            throw new IllegalStateException("recommendation_record_identity_mismatch");
        return new RecommendationHandoff.Item(row, preferenceVersion, evaluatedAt, bucket, reason,
                List.of(reasonCodes.split(",")), deadlineKind, deadlineDate, deadlineTime);
    }
}
