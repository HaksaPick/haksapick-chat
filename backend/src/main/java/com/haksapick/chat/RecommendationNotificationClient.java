package com.haksapick.chat;

import com.fasterxml.jackson.databind.JsonNode;
import com.haksapick.chat.RecommendationHandoff.NotificationCandidate;
import java.net.URI;
import java.time.Duration;
import java.util.Set;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Profile;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

@Component
@Profile("supabase & standalone-notification-http")
@ConditionalOnProperty(name="haksapick.recommendation.worker-enabled", havingValue="true")
/** Optional separate-process verification only; never the default integrated delivery path. */
class RecommendationNotificationClient implements RecommendationNotificationPort {
    private final RestClient client;
    private final String url, token;
    RecommendationNotificationClient(@Value("${haksapick.c.notification-url:}") String url,
                                     @Value("${haksapick.c.notification-token:}") String token) {
        this.url=url; this.token=token;
        var factory=new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(Duration.ofSeconds(3));
        factory.setReadTimeout(Duration.ofSeconds(10));
        client=RestClient.builder().requestFactory(factory).build();
    }
    @Override
    public boolean available() { return !url.isBlank() && !token.isBlank(); }
    @Override
    public Receipt deliver(NotificationCandidate candidate) {
        if (!available() || !candidate.notify_candidate())
            throw new IllegalStateException("notification_not_configured");
        URI uri=URI.create(url);
        boolean local="http".equals(uri.getScheme()) && uri.getHost()!=null &&
                Set.of("localhost","127.0.0.1","::1","[::1]").contains(uri.getHost());
        if ((!local && !"https".equals(uri.getScheme())) || uri.getUserInfo()!=null
                || uri.getHost()==null || uri.getRawQuery()!=null || uri.getRawFragment()!=null
                || !"/api/tools/haksapick/internal/recommendations/notifications".equals(uri.getPath()))
            throw new IllegalStateException("invalid_notification_endpoint");
        JsonNode answer=client.post().uri(uri).headers(h->h.setBearerAuth(token))
                .body(candidate).retrieve().body(JsonNode.class);
        if (answer==null || !Set.of("CREATED","DUPLICATE").contains(answer.path("status").asText()))
            throw new IllegalStateException("notification_not_confirmed");
        return new Receipt(Status.valueOf(answer.path("status").asText()),
                UUID.fromString(answer.path("notificationId").asText()));
    }
}
