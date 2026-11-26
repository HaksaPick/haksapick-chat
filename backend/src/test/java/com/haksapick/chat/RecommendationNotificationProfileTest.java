package com.haksapick.chat;

import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import static org.junit.jupiter.api.Assertions.*;

class RecommendationNotificationProfileTest {
    private final ApplicationContextRunner runner=new ApplicationContextRunner()
            .withUserConfiguration(RecommendationNotificationClient.class)
            .withPropertyValues("haksapick.recommendation.worker-enabled=true");

    @Test void integratedProfileDoesNotCreateHttpAdapter() {
        runner.withPropertyValues("spring.profiles.active=supabase")
                .run(context -> assertTrue(context.getBeansOfType(RecommendationNotificationPort.class).isEmpty()));
    }

    @Test void separateHttpAdapterRequiresExplicitProfile() {
        runner.withPropertyValues("spring.profiles.active=supabase,standalone-notification-http")
                .run(context -> {
                    var beans=context.getBeansOfType(RecommendationNotificationPort.class);
                    assertEquals(1,beans.size());
                    assertFalse(beans.values().iterator().next().available());
                });
    }
}
