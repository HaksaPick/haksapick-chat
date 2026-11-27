package com.haksapick.chat;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;
import java.util.List;
import java.util.Map;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Profile;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/tools/haksapick")
@Profile("supabase")
@ConditionalOnProperty(name="haksapick.recommendation.worker-enabled", havingValue="true")
class RecommendationTriggerController {
    private final RecommendationWorkStore jobs;
    private final RecommendationIntegrationService integration;
    RecommendationTriggerController(RecommendationWorkStore jobs,RecommendationIntegrationService integration) {
        this.jobs=jobs; this.integration=integration;
    }
    record NoticeEvent(@NotEmpty @Size(max=100) List<@NotNull @Positive Long> notice_ids) {}
    @PostMapping("/me/recommendations/refresh")
    @ResponseStatus(HttpStatus.ACCEPTED)
    public Map<String,Object> refresh(@AuthenticationPrincipal Jwt jwt) {
        String owner=owner(jwt);
        integration.enqueue(owner);
        return Map.of("queued",true);
    }
    @PostMapping("/internal/recommendations/notices-changed")
    @ResponseStatus(HttpStatus.ACCEPTED)
    public Map<String,Object> changed(Authentication auth,@Valid @RequestBody NoticeEvent event) {
        if (auth==null || auth.getAuthorities().stream().noneMatch(a->"SCOPE_recommendation:enqueue".equals(a.getAuthority())))
            throw new ResponseStatusException(HttpStatus.FORBIDDEN);
        return Map.of("queuedOwners",jobs.enqueueChanged(event.notice_ids()));
    }
    @GetMapping("/me/recommendations/current")
    public Map<String,Object> current(@AuthenticationPrincipal Jwt jwt,
                                      @RequestParam(defaultValue="0") int page,
                                      @RequestParam(defaultValue="30") int size) {
        var result=integration.current(owner(jwt),page,size);
        return Map.of("items",result.items(),"page",result.page(),"size",result.size(),"hasMore",result.hasMore(),"totalCount",result.totalCount());
    }
    @GetMapping("/me/recommendations/notices/{noticeId}")
    public RecommendationHandoff.NoticeDetails notice(@AuthenticationPrincipal Jwt jwt,@PathVariable long noticeId) {
        return integration.noticeById(owner(jwt),noticeId)
                .orElseThrow(()->new ResponseStatusException(HttpStatus.NOT_FOUND));
    }
    @GetMapping("/me/recommendations/history")
    public Map<String,Object> history(@AuthenticationPrincipal Jwt jwt,
                                      @RequestParam(defaultValue="0") int page,
                                      @RequestParam(defaultValue="30") int size) {
        var result=integration.history(owner(jwt),page,size);
        return Map.of("items",result.items(),"page",result.page(),"size",result.size());
    }
    private String owner(Jwt jwt) {
        String owner=jwt==null?null:jwt.getSubject();
        RecommendationIntegrationService.requireOwner(owner);
        return owner;
    }
}
