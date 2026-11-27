package com.haksapick.chat;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Profile;
import org.springframework.scheduling.concurrent.ThreadPoolTaskScheduler;

@Configuration
@Profile("supabase")
@ConditionalOnProperty(name="haksapick.recommendation.worker-enabled",havingValue="true")
class RecommendationSchedulerConfig {
    @Bean(name="bRecommendationScheduler")
    ThreadPoolTaskScheduler recommendationScheduler() {
        var scheduler=new ThreadPoolTaskScheduler();
        scheduler.setPoolSize(3);
        scheduler.setThreadNamePrefix("b-recommendation-");
        return scheduler;
    }
}
