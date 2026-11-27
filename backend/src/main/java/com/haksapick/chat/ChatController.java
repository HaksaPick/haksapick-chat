package com.haksapick.chat;

import com.haksapick.chat.ChatContract.*;
import jakarta.validation.Valid;
import jakarta.servlet.http.HttpServletResponse;
import java.util.UUID;
import java.util.Map;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/** The authenticated JWT subject, never user text or Core output, determines ownership. */
@RestController
@RequestMapping("/api/tools/haksapick")
public class ChatController {
    private final PreferenceService preferences;
    private final ChatService chat;

    public ChatController(PreferenceService preferences, ChatService chat) {
        this.preferences = preferences;
        this.chat = chat;
    }

    private String owner(Jwt jwt) {
        String subject = jwt == null ? null : jwt.getSubject();
        if (subject == null || subject.isBlank()) throw new ResponseStatusException(HttpStatus.UNAUTHORIZED);
        return subject;
    }

    @GetMapping("/preferences")
    public Snapshot preferences(@AuthenticationPrincipal Jwt jwt) {
        return preferences.read(owner(jwt));
    }

    @PostMapping("/preferences/profile")
    public Snapshot saveProfile(@AuthenticationPrincipal Jwt jwt,@RequestBody com.fasterxml.jackson.databind.JsonNode body) {
        if(body==null || !body.isObject() || body.size()!=2 || !body.path("preference_version").isIntegralNumber()
                || !body.path("preference_version").canConvertToLong() || body.path("preference_version").longValue()<0)
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"invalid_profile_request");
        return preferences.saveProfile(owner(jwt),body.path("preference_version").longValue(),
                AcademicProfileValidation.parse(body.path("academic_profile")));
    }

    @PostMapping("/chat")
    public Reply chat(@AuthenticationPrincipal Jwt jwt, @Valid @RequestBody Message message,
                      HttpServletResponse response) {
        String owner = owner(jwt);
        String traceId = UUID.randomUUID().toString();
        response.setHeader("X-HaksaPick-Trace-Id", traceId);
        return chat.send(owner, message, traceId);
    }

    @PostMapping("/proposals/{proposalId}/approve")
    public Snapshot approve(@AuthenticationPrincipal Jwt jwt, @PathVariable String proposalId) {
        return preferences.approve(owner(jwt), proposalId);
    }

    @PostMapping("/proposals/{proposalId}/cancel")
    public Map<String, String> cancel(@AuthenticationPrincipal Jwt jwt, @PathVariable String proposalId) {
        preferences.cancel(owner(jwt), proposalId);
        return Map.of("status", "cancelled");
    }
}
