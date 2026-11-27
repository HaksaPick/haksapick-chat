package com.haksapick.chat;

import com.fasterxml.jackson.databind.JsonNode;
import java.time.Duration;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.*;
import org.springframework.web.server.ResponseStatusException;

/** Internal transport only. No retries and no external notification delivery. */
@Component
final class HttpRecommendationCoreClient implements RecommendationCoreClient {
    private final RestClient client;
    private final String url;
    private final String rankUrl;
    private final RestClient rankClient;
    private final String token;

    HttpRecommendationCoreClient(@Value("${haksapick.core.recommend-url:}") String url,
                                 @Value("${haksapick.core.token:}") String token,
                                 @Value("${haksapick.core.rank-url:}") String rankUrl) {
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(Duration.ofSeconds(3));
        // At most three notices, two sequential model calls per notice, 20s provider timeout each.
        factory.setReadTimeout(Duration.ofSeconds(135));
        this.client = RestClient.builder().requestFactory(factory).build();
        SimpleClientHttpRequestFactory rankFactory = new SimpleClientHttpRequestFactory();
        rankFactory.setConnectTimeout(Duration.ofSeconds(3));
        rankFactory.setReadTimeout(Duration.ofSeconds(15));
        this.rankClient = RestClient.builder().requestFactory(rankFactory).build();
        this.rankUrl = rankUrl;
        this.url = url;
        this.token = token;
    }

    @Override
    public JsonNode recommend(RecommendationHandoff.CoreRequest request) {
        return call(client, url, request);
    }

    @Override
    public JsonNode rank(RecommendationHandoff.RankRequest request) {
        return call(rankClient, rankUrl, request);
    }

    private JsonNode call(RestClient client, String url, Object request) {
        if (url.isBlank() || token.isBlank())
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "recommendation_core_not_configured");
        try {
            JsonNode response = client.post().uri(url).header("X-HaksaPick-Internal-Token", token)
                    .body(request).retrieve().body(JsonNode.class);
            if (response == null) throw RecommendationHandoff.invalidCore();
            return response;
        } catch (RestClientResponseException ex) {
            int status = ex.getStatusCode().value();
            if (status == 429) throw new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS, "recommendation_capacity_limit");
            if (status == 413) throw new ResponseStatusException(HttpStatus.PAYLOAD_TOO_LARGE, "recommendation_context_limit");
            if (status == 400 || status == 422) throw RecommendationHandoff.invalidCore();
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "recommendation_core_unavailable");
        } catch (ResourceAccessException ex) {
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "recommendation_core_unavailable");
        } catch (RestClientException ex) {
            throw RecommendationHandoff.invalidCore();
        }
    }
}
