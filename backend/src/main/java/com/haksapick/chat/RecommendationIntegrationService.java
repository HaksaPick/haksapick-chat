package com.haksapick.chat;

import com.haksapick.chat.RecommendationHandoff.HistoryResult;
import com.haksapick.chat.RecommendationHandoff.RecommendationCard;
import java.util.List;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Profile;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

/**
 * Public Java service for C controllers/services in the same Spring application.
 * Owner is the authenticated JWT subject established by the common Backend, never a
 * browser-supplied user ID. This is not an HTTP endpoint or an authentication provider.
 */
@Service
@Profile("supabase")
@ConditionalOnProperty(name="haksapick.recommendation.worker-enabled",havingValue="true")
public class RecommendationIntegrationService {
    private final RecommendationWorkStore jobs;
    private final RecommendationResultStore results;
    private final String revision;

    RecommendationIntegrationService(RecommendationWorkStore jobs, RecommendationResultStore results,
            @Value("${haksapick.recommendation.policy-revision:2026-11-27-v1}") String revision) {
        this.jobs=jobs; this.results=results; this.revision=revision;
    }

    public record CurrentPage(List<RecommendationCard> items,int page,int size,boolean hasMore,long totalCount) {}
    public record HistoryPage(List<HistoryResult> items,int page,int size) {}

    public void enqueue(String authenticatedOwner) {
        requireOwner(authenticatedOwner);
        if (!jobs.enqueue(authenticatedOwner))
            throw new ResponseStatusException(HttpStatus.CONFLICT,"recommendation_owner_not_linked");
    }

    public CurrentPage current(String authenticatedOwner,int page,int size) {
        requireOwner(authenticatedOwner);
        requirePage(page,size);
        var rows=jobs.cards(authenticatedOwner,revision,size+1,page*size);
        boolean more=rows.size()>size;
        return new CurrentPage(List.copyOf(more?rows.subList(0,size):rows),page,size,more,jobs.cardCount(authenticatedOwner,revision));
    }

    /** Exact current visible card; for feedback ownership checks without a first-page cap. */
    public java.util.Optional<RecommendationCard> currentById(String authenticatedOwner,long noticeId) {
        requireOwner(authenticatedOwner);
        requireNoticeId(noticeId);
        return jobs.card(authenticatedOwner,revision,noticeId);
    }

    /** Current raw source of a historically recommended notice, independent of current settings. */
    public java.util.Optional<RecommendationHandoff.NoticeDetails> noticeById(String authenticatedOwner,long noticeId) {
        requireOwner(authenticatedOwner);
        requireNoticeId(noticeId);
        return jobs.historicalNotice(authenticatedOwner,noticeId);
    }
    private static void requireNoticeId(long id) {
        if(id<=0)throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"invalid_notice_id");
    }

    public HistoryPage history(String authenticatedOwner,int page,int size) {
        requireOwner(authenticatedOwner);
        requirePage(page,size);
        return new HistoryPage(results.readHistory(authenticatedOwner,page,size),page,size);
    }

    static void requireOwner(String owner) {
        RecommendationResultStore.requireOwner(owner);
        if ("demo-user".equals(owner)) throw new ResponseStatusException(HttpStatus.FORBIDDEN);
    }

    private static void requirePage(int page,int size) {
        if (page<0 || page>10000 || size<1 || size>100)
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"invalid_recommendation_page");
    }
}
