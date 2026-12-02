package com.haksapick.chat;

import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class RecommendationProgressController {
    private final ObjectProvider<RecommendationProgressService> services;
    public RecommendationProgressController(ObjectProvider<RecommendationProgressService> services) {
        this.services=services;
    }
    @GetMapping("/api/tools/haksapick/me/notices/status")
    public ResponseEntity<RecommendationProgress> status(@AuthenticationPrincipal Jwt jwt) {
        String owner=jwt==null?null:jwt.getSubject();
        if(owner==null || owner.isBlank()) throw new ResponseStatusException(HttpStatus.UNAUTHORIZED);
        var service=services.getIfAvailable();
        var progress=service==null?new RecommendationProgress("blocked","worker_unavailable",0,0,0,null):service.read(owner);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(progress);
    }
}
