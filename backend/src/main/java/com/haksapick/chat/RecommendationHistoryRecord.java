package com.haksapick.chat;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.haksapick.chat.RecommendationHandoff.*;
import jakarta.persistence.*;
import java.time.Instant;
import java.util.List;

/** One immutable, validated notice judgment per recommendation execution. */
@Entity
@Table(name = "b_recommendation_history", indexes = @Index(name = "idx_b_history_owner_time",
        columnList = "owner_id,evaluated_at,id"),
        uniqueConstraints = @UniqueConstraint(name = "uq_b_history_run_notice", columnNames = {"run_id", "notice_id"}))
class RecommendationHistoryRecord {
    @Id @Column(length = 64) private String id;
    @Column(name = "run_id", nullable = false, length = 36) private String runId;
    @Column(name = "result_id", nullable = false, length = 64) private String resultId;
    @Column(name = "owner_id", nullable = false, length = 255) private String ownerId;
    @Column(name = "notice_id", nullable = false, length = 20) private String noticeId;
    @Column(name = "notice_version", nullable = false, length = 64) private String noticeVersion;
    @Column(name = "content_sha256", nullable = false, length = 64) private String contentSha256;
    @Column(name = "site_id", nullable = false, length = 128) private String siteId;
    @Column(name = "posted_at", nullable = false, length = 10) private String postedAt;
    @Column(nullable = false, length = 500) private String title;
    @Column(name = "source_url", nullable = false, length = 2000) private String sourceUrl;
    @Column(name = "preference_version", nullable = false) private long preferenceVersion;
    @Column(name = "evaluated_at", nullable = false) private Instant evaluatedAt;
    @Column(nullable = false, length = 20) private String bucket;
    @Column(nullable = false, length = 600) private String reason;
    @Column(name = "reason_codes", nullable = false, length = 600) private String reasonCodes;
    @Column(name = "deadline_kind", nullable = false, length = 20) private String deadlineKind;
    @Column(name = "deadline_date", length = 10) private String deadlineDate;
    @Column(name = "deadline_time", length = 5) private String deadlineTime;
    @Column(name = "decision_details_json", columnDefinition = "text") private String decisionDetailsJson;
    @Column(nullable = false, length = 16) private String origin;
    @Column(name="policy_revision", length=128) private String policyRevision;

    protected RecommendationHistoryRecord() {}

    RecommendationHistoryRecord(String owner, String runId, Item item, ObjectMapper json, String policyRevision) {
        var row = item.source();
        this.runId = runId;
        this.id = RecommendationHandoff.hash(RecommendationHandoff.jsonArray(runId, row.id()));
        this.resultId = RecommendationRecord.key(owner, item.preferenceVersion(), row);
        this.ownerId = owner;
        this.noticeId = row.id();
        this.noticeVersion = row.content_hash();
        this.contentSha256 = row.digest();
        this.siteId = row.site_id();
        this.postedAt = row.posted_at();
        this.title = row.title();
        this.sourceUrl = row.url();
        this.preferenceVersion = item.preferenceVersion();
        this.evaluatedAt = item.evaluatedAt();
        this.bucket = item.bucket();
        this.reason = item.reason();
        this.reasonCodes = String.join(",", item.reasonCodes());
        this.deadlineKind = item.deadlineKind();
        this.deadlineDate = item.deadlineDate();
        this.deadlineTime = item.deadlineTime();
        this.origin = "core";
        this.policyRevision = policyRevision;
        try {
            this.decisionDetailsJson = item.details() == null ? null : json.writeValueAsString(item.details());
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("recommendation_history_encode_failed");
        }
    }

    HistoryResult toView(ObjectMapper json) {
        try {
            var details = decisionDetailsJson == null ? null : json.readValue(decisionDetailsJson, DecisionDetails.class);
            return new HistoryResult(id, runId, resultId, noticeId, noticeVersion, title, sourceUrl, siteId,
                    postedAt, preferenceVersion, evaluatedAt, bucket, reason, List.of(reasonCodes.split(",")),
                    deadlineKind, deadlineDate, deadlineTime, details, origin, policyRevision);
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("recommendation_history_decode_failed");
        }
    }
}
