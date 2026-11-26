package com.haksapick.chat;

import com.fasterxml.jackson.databind.JsonNode;

interface RecommendationCoreClient {
    JsonNode recommend(RecommendationHandoff.CoreRequest request);
    default JsonNode rank(RecommendationHandoff.RankRequest request) {
        throw new UnsupportedOperationException("recommendation_rank_unavailable");
    }
}
