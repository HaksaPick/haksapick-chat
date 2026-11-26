package com.haksapick.chat;

import java.util.List;
import org.springframework.data.domain.Pageable;
import org.springframework.data.repository.Repository;

/** Append/read only: no history update or delete operation exposed to application code. */
interface RecommendationHistoryRepository extends Repository<RecommendationHistoryRecord, String> {
    List<RecommendationHistoryRecord> findByOwnerIdAndOriginOrderByEvaluatedAtDescIdDesc(String ownerId, String origin, Pageable page);
}
