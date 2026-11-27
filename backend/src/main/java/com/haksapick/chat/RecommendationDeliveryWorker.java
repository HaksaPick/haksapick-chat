package com.haksapick.chat;

import com.haksapick.chat.RecommendationHandoff.AuthorizedNotices;
import java.util.List;
import org.springframework.beans.factory.ObjectProvider;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Profile;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Component
@Profile("supabase")
@ConditionalOnProperty(name="haksapick.recommendation.worker-enabled", havingValue="true")
class RecommendationDeliveryWorker {
    private static final Logger LOG=LoggerFactory.getLogger(RecommendationDeliveryWorker.class);
    private final RecommendationWorkStore jobs;
    private final PreferenceService preferences;
    private final RecommendationResultStore results;
    private final ObjectProvider<RecommendationNotificationPort> ports;
    RecommendationDeliveryWorker(RecommendationWorkStore jobs, PreferenceService preferences,
                                 RecommendationResultStore results, ObjectProvider<RecommendationNotificationPort> ports) {
        this.jobs=jobs; this.preferences=preferences; this.results=results; this.ports=ports;
    }
    @Scheduled(fixedDelayString="${haksapick.recommendation.delivery-delay-ms:3000}",scheduler="bRecommendationScheduler")
    void tick() {
        try {
            // Integrated C provides exactly one port bean. In B-only development it may be absent.
            // Missing/ambiguous adapters never consume work or silently acknowledge delivery.
            RecommendationNotificationPort port=ports.getIfAvailable();
            if (port==null || !port.available()) return;
            jobs.claimDelivery().ifPresent(d -> process(d,port));
        } catch (RuntimeException ex) {
            LOG.warn("recommendation_delivery_tick_failed type={}",ex.getClass().getSimpleName());
        }
    }
    void process(RecommendationWorkStore.Delivery d, RecommendationNotificationPort port) {
        try {
            var notice=jobs.current(d.owner(),d.noticeId()).orElse(null);
            var version=preferences.read(d.owner()).preference_version();
            if (notice==null || !RecommendationRecord.key(d.owner(),version,notice).equals(d.resultId())) {
                jobs.finishDelivery(d,"skipped","stale_or_out_of_scope",0);
                return;
            }
            var presentation=results.forC(d.owner(),new AuthorizedNotices(List.of(notice.site_id()),List.of(notice)));
            if (presentation.notificationCandidates().isEmpty()) {
                jobs.finishDelivery(d,"skipped","not_current_recommendation",0);
                return;
            }
            var receipt=port.deliver(presentation.notificationCandidates().get(0));
            if (receipt==null || !receipt.confirmed())
                throw new IllegalStateException("notification_not_confirmed");
            jobs.finishDelivery(d,"sent",null,0);
        } catch (RuntimeException ex) {
            LOG.warn("recommendation_delivery_failed type={}",ex.getClass().getSimpleName());
            boolean exhausted=d.attempts()>=4;
            jobs.finishDelivery(d,exhausted?"failed":"pending","delivery_failed",
                    exhausted?0:Math.min(600,15L*(1L<<Math.min(5,d.attempts()))));
        }
    }
}
