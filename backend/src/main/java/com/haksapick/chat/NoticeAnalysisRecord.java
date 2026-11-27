package com.haksapick.chat;

import jakarta.persistence.*;
import java.time.Instant;
import com.haksapick.chat.RecommendationHandoff.NoticeRow;

/** Only public notice analysis, never owner-specific context. Core revalidates on every hit. */
@Entity
@Table(name = "b_notice_analysis")
class NoticeAnalysisRecord {
    @Id @Column(length=64) private String id;
    @Column(name="notice_id", nullable=false, length=20) private String noticeId;
    @Column(name="analysis_revision", nullable=false, length=256) private String analysisRevision;
    @Column(name="analysis_json", nullable=false, columnDefinition="text") private String analysisJson;
    @Column(name="updated_at", nullable=false) private Instant updatedAt;
    @Version private Long lockVersion;
    protected NoticeAnalysisRecord() {}
    static String key(NoticeRow row) {
        return RecommendationHandoff.hash(RecommendationHandoff.jsonArray(row.id(), row.site_id(),
                row.content_hash(), row.digest(), row.posted_at()));
    }
    NoticeAnalysisRecord(RecommendationHandoff.CachedCommon common) {
        id = key(common.row());
        noticeId = common.row().id();
        replace(common);
    }
    void replace(RecommendationHandoff.CachedCommon common) {
        analysisRevision = common.revision();
        analysisJson = common.envelope().toString();
        updatedAt = Instant.now();
    }
    String json() { return analysisJson; }
}
