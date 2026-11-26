package com.haksapick.chat;

import com.fasterxml.jackson.databind.JsonNode;

interface RecommendationCoreClient {
    JsonNode recommend(RecommendationHandoff.CoreRequest request);
}
