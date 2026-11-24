package com.haksapick.chat;

import com.haksapick.chat.ChatContract.CoreReply;
import com.haksapick.chat.ChatContract.CoreRequest;
import java.time.Duration;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.http.HttpStatus;

/** Internal Core HTTP transport. No client-side Claude token or direct FE-to-Core calls. */
@Component
public class HttpCoreInterpreter implements CoreInterpreter {
    private final RestClient client;
    private final String url;
    private final String token;

    public HttpCoreInterpreter(@Value("${haksapick.core.url:}") String url,
                               @Value("${haksapick.core.token:}") String token) {
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(Duration.ofSeconds(3));
        factory.setReadTimeout(Duration.ofSeconds(25)); // Core provider timeout is 20s
        this.client = RestClient.builder().requestFactory(factory).build();
        this.url = url;
        this.token = token;
    }
    @Override
    public CoreReply interpret(CoreRequest request) {
        if (url.isBlank() || token.isBlank()) {
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "core_not_configured");
        }
        try {
            CoreReply reply = client.post().uri(url)
                    .header("X-HaksaPick-Internal-Token", token)
                    .body(request).retrieve().body(CoreReply.class);
            if (reply == null) throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "empty_core_response");
            return reply;
        } catch (RestClientResponseException ex) {
            // A 400/422 from Core means the Backend/Core contract is incompatible.
            // Do not leak provider responses or tokens in exception bodies.
            int status = ex.getStatusCode().value();
            if (status == 429) throw new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS, "core_capacity_limit");
            if (status == 413) throw new ResponseStatusException(HttpStatus.PAYLOAD_TOO_LARGE, "core_context_limit");
            if (status == 400 || status == 422) {
                throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "invalid_core_request_contract");
            }
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "core_unavailable");
        } catch (ResourceAccessException ex) {
            // Connection refused and read/connect timeouts are transient availability failures.
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "core_unavailable");
        } catch (RestClientException ex) {
            // Invalid JSON / deserialization from Core is an upstream contract violation.
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "invalid_core_response");
        }
    }
}
