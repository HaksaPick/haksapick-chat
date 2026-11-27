package com.haksapick.notification;

import com.haksapick.chat.RecommendationHandoff.NotificationCandidate;
import com.haksapick.chat.RecommendationNotificationPort;
import java.util.Objects;
import org.springframework.stereotype.Component;

/**
 * C integration example. Copy to C's backend/src/main/java/com/haksapick/notification/
 * when B and C sources are integrated in one Spring application.
 * This file is deliberately outside B's compiled source set: C owns NotificationService.
 * Based on C main NotificationService.createFromRecommendation and its request/receipt types.
 */
@Component
public class CRecommendationNotificationAdapter implements RecommendationNotificationPort {
    private final NotificationService notifications;

    public CRecommendationNotificationAdapter(NotificationService notifications) {
        this.notifications = notifications;
    }

    @Override
    public Receipt deliver(NotificationCandidate candidate) {
        Objects.requireNonNull(candidate, "candidate");
        if (!candidate.notify_candidate() || "demo-user".equals(candidate.user_id()))
            throw new IllegalArgumentException("invalid_recommendation_candidate");

        // Call the existing transactional Spring service, NOT the HTTP controller.
        // When called by B's non-transactional delivery worker, the service commit
        // completes before it returns; C's existing after-commit SSE remains intact.
        var result = notifications.createFromRecommendation(
                new RecommendationNotificationRequest(candidate.user_id(),
                        candidate.notice_id(), candidate.content_version(), true, candidate.reason()));
        return new Receipt(Status.valueOf(result.status().name()), result.notificationId());
    }
}
