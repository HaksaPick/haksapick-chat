package com.haksapick.chat;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;
import java.util.List;
import java.util.Map;
import org.springframework.beans.factory.annotation.Value;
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
    private final RecommendationResultStore results;
    private final String revision;
    RecommendationTriggerController(RecommendationWorkStore jobs,RecommendationResultStore results,
                                    @Value("${haksapick.recommendation.policy-revision:2026-11-27-v1}") String revision) {
        this.jobs=jobs; this.results=results; this.revision=revision;
    }
    record NoticeEvent(@NotEmpty @Size(max=100) List<@NotNull @Positive Long> notice_ids) {}
    @PostMapping("/me/recommendations/refresh")
    @ResponseStatus(HttpStatus.ACCEPTED)
    public Map<String,Object> refresh(@AuthenticationPrincipal Jwt jwt) {
        String owner=owner(jwt);
        if (!jobs.enqueue(owner)) throw new ResponseStatusException(HttpStatus.CONFLICT,"recommendation_owner_not_linked");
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
        String owner=owner(jwt);
        if (page<0 || page>10000 || size<1 || size>100)
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"invalid_recommendation_page");
        var rows=jobs.cards(owner,revision,size+1,page*size);
        boolean more=rows.size()>size;
        return Map.of("items",more?rows.subList(0,size):rows,"page",page,"size",size,"hasMore",more);
    }
    @GetMapping("/me/recommendations/history")
    public Map<String,Object> history(@AuthenticationPrincipal Jwt jwt,
                                      @RequestParam(defaultValue="0") int page,
                                      @RequestParam(defaultValue="30") int size) {
        return Map.of("items",results.readHistory(owner(jwt),page,size),"page",page,"size",size);
    }
    private String owner(Jwt jwt) {
        String owner=jwt==null?null:jwt.getSubject();
        RecommendationResultStore.requireOwner(owner);
        if ("demo-user".equals(owner)) throw new ResponseStatusException(HttpStatus.FORBIDDEN);
        return owner;
    }
}
