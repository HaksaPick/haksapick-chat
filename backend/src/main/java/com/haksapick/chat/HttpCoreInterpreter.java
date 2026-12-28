package com.haksapick.chat;

import com.haksapick.chat.ChatContract.CoreReply;
import com.haksapick.chat.ChatContract.CoreRequest;
import java.time.Duration;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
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
    private static final Logger log = LoggerFactory.getLogger(HttpCoreInterpreter.class);
    private final RestClient client;
    private final String url;
    private final String token;

    public HttpCoreInterpreter(@Value("${haksapick.core.url:}") String url,
                               @Value("${haksapick.core.token:}") String token) {
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(Duration.ofSeconds(3));
        factory.setReadTimeout(Duration.ofSeconds(50)); // At most two 20s provider attempts for structured output
        this.client = RestClient.builder().requestFactory(factory).build();
        this.url = url;
        this.token = token;
    }
    @Override
    public CoreReply interpret(CoreRequest request) {
        return interpret(request, "");
    }
    @Override
    public CoreReply interpret(CoreRequest request, String owner) {
        long started = System.nanoTime();
        if (url.isBlank() || token.isBlank()) {
            log.warn("[Backend] trace_id={} stage=core_http status=error reason=not_configured", request.trace_id());
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "core_not_configured");
        }
        try {
            CoreReply reply = client.post().uri(url)
                    .header("X-HaksaPick-Internal-Token", token)
                    .header("X-HaksaPick-Budget-Owner", owner)
                    .body(request).retrieve().body(CoreReply.class);
            if (reply == null) {
                log.warn("[Backend] trace_id={} stage=core_http status=error reason=empty_response", request.trace_id());
                throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "empty_core_response");
            }
            log.info("[Backend] trace_id={} stage=core_http status=ok duration_ms={}", request.trace_id(), elapsed(started));
            return reply;
        } catch (RestClientResponseException ex) {
            // A 400/422 from Core means the Backend/Core contract is incompatible.
            // Do not leak provider responses or tokens in exception bodies.
            int status = ex.getStatusCode().value();
            log.warn("[Backend] trace_id={} stage=core_http status=error upstream_http_status={} duration_ms={}",
                    request.trace_id(), status, elapsed(started));
            if (status == 429) {
                String reason="core_capacity_limit";
                try {
                    var body=new com.fasterxml.jackson.databind.ObjectMapper().readTree(ex.getResponseBodyAsByteArray());
                    if(body!=null && body.isObject()) {
                        String value=body.path("detail").asText();
                        if(java.util.Set.of("daily_call_limit","daily_cost_limit","user_daily_call_limit","user_daily_cost_limit","local_session_budget").contains(value)) reason=value;
                    }
                } catch (Exception ignored) { /* Never expose upstream error text. */ }
                throw new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS,reason);
            }
            if (status == 413) throw new ResponseStatusException(HttpStatus.PAYLOAD_TOO_LARGE, "core_context_limit");
            if (status == 400 || status == 422) {
                throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "invalid_core_request_contract");
            }
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "core_unavailable");
        } catch (ResourceAccessException ex) {
            log.warn("[Backend] trace_id={} stage=core_http status=error reason=transport_failure error_type={} duration_ms={}",
                    request.trace_id(), ex.getMostSpecificCause().getClass().getSimpleName(), elapsed(started));
            // Connection refused and read/connect timeouts are transient availability failures.
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "core_unavailable");
        } catch (RestClientException ex) {
            log.warn("[Backend] trace_id={} stage=core_http status=error reason=invalid_core_response duration_ms={}",
                    request.trace_id(), elapsed(started));
            // Invalid JSON / deserialization from Core is an upstream contract violation.
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "invalid_core_response");
        }
    }
    private static long elapsed(long started) {
        return (System.nanoTime() - started) / 1_000_000;
    }
}
