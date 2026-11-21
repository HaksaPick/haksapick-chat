package com.haksapick.chat;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.oauth2.core.*;
import org.springframework.security.oauth2.jwt.*;
import org.springframework.security.web.SecurityFilterChain;

/** Fail-closed JWT resource server; do not issue or trust user IDs in request bodies. */
@Configuration
public class ChatSecurity {
    @Bean
    SecurityFilterChain chatFilter(HttpSecurity http) throws Exception {
        http.csrf(csrf -> csrf.disable());
        http.sessionManagement(session -> session.sessionCreationPolicy(SessionCreationPolicy.STATELESS));
        http.authorizeHttpRequests(auth -> auth.anyRequest().authenticated());
        http.oauth2ResourceServer(resource -> resource.jwt(jwt -> {}));
        return http.build();
    }

    @Bean
    JwtDecoder chatJwtDecoder(@Value("${haksapick.jwt.issuer:}") String issuer,
                              @Value("${haksapick.jwt.audience:}") String audience,
                              @Value("${haksapick.jwt.jwks-uri:}") String jwksUri) {
        if (issuer.isBlank() || audience.isBlank() || jwksUri.isBlank()) {
            throw new IllegalStateException("JWT issuer, audience and JWK set URI are required");
        }
        NimbusJwtDecoder decoder = NimbusJwtDecoder.withJwkSetUri(jwksUri).build();
        OAuth2TokenValidator<Jwt> audienceValidator = jwt -> {
            if (jwt.getSubject() == null || jwt.getSubject().isBlank()
                    || jwt.getAudience() == null || !jwt.getAudience().contains(audience)) {
                return OAuth2TokenValidatorResult.failure(new OAuth2Error("invalid_token", "Invalid identity or audience", null));
            }
            return OAuth2TokenValidatorResult.success();
        };
        decoder.setJwtValidator(new DelegatingOAuth2TokenValidator<>(
                JwtValidators.createDefaultWithIssuer(issuer), audienceValidator));
        return decoder;
    }
}
