package com.haksapick.chat;

import java.time.Instant;

/** Owner-scoped, read-only job state. Counts refer to the current approved preference version. */
public record RecommendationProgress(String state,String reason,long processedCount,long failedCount,
                                     long preferenceVersion,Instant updatedAt) {}
