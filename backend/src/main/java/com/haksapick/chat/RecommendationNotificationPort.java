package com.haksapick.chat;

import com.haksapick.chat.RecommendationHandoff.NotificationCandidate;
import java.util.UUID;

/**
 * In-process B -> C boundary in the integrated Spring application.
 * C supplies a bean that calls its NotificationService directly. No HTTP or service JWT is
 * required by this contract. Only trusted server code may implement/use it.
 * A successful receipt means C's notification transaction has committed (or already existed).
 */
public interface RecommendationNotificationPort {
    /** False only for an explicitly disabled development adapter. */
    default boolean available() { return true; }

    Receipt deliver(NotificationCandidate candidate);

    enum Status { CREATED, DUPLICATE, SKIPPED }

    record Receipt(Status status, UUID notificationId) {
        public boolean confirmed() {
            return (status == Status.CREATED || status == Status.DUPLICATE)
                    && notificationId != null;
        }
    }
}
