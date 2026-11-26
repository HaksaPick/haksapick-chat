package com.haksapick.chat;

import com.haksapick.chat.ChatContract.*;
import java.time.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Profile;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.http.HttpStatus;

/** Explicit loopback-only fixture; not the real PostgreSQL source and never a production bean. */
@Service
@Profile("local & chat-search-fixture & !supabase")
@ConditionalOnProperty(name="haksapick.chat.fixture-enabled",havingValue="true")
class FixtureChatNoticeSearch implements ChatNoticeSearch {
    private final Clock clock;
    FixtureChatNoticeSearch(@Value("${server.address:}") String address,
                            @Value("${spring.datasource.url:}") String jdbc) {
        if (!Set.of("127.0.0.1","::1").contains(address) || !jdbc.startsWith("jdbc:h2:mem:"))
            throw new IllegalStateException("chat_fixture_requires_loopback_memory_db");
        this.clock=Clock.system(ZoneId.of("Asia/Seoul"));
    }
    private record Sample(String id,String title,String body,LocalDate date) {}
    @Override public SearchResult search(String owner,SearchPlan plan,List<String> recentIds) {
        if (owner==null || !owner.startsWith("local-dev-"))
            throw new ResponseStatusException(HttpStatus.FORBIDDEN,"fixture_owner_required");
        ChatSearchValidation.plan(plan,true,recentIds);
        LocalDate today=LocalDate.now(clock);
        var samples=List.of(
            new Sample("900001","[가상] AI 연구 인턴 모집","AI 인턴십 가상 예시. 대전 연구실. 지원 대상: 학부 3~4학년. 신청 마감: "+today.plusDays(7)+". 실제 모집이 아닙니다.",today),
            new Sample("900002","[가상] 동계 소프트웨어 현장실습","현장실습 가상 예시. 서울 기업. 지원자격: 재학생. 신청 방법: 예시 신청서 제출. 실제 모집이 아닙니다.",today.minusDays(1)),
            new Sample("900003","[가상] 교내 장학금 신청 안내","장학금 가상 예시. 신청 기간: "+today+" ~ "+today.plusDays(10)+". 실제 공지가 아닙니다.",today.minusDays(2)),
            new Sample("900004","[가상] 대전 AI 기업 현장실습","AI 기업 현장실습 가상 예시. 대전. 지원 대상: 재학생. 실제 공지가 아닙니다.",today.minusDays(3)));
        if (Set.of("current","history").contains(plan.mode()))
            return new SearchResult("unavailable",List.of(),false,plan.mode(),true);
        var refs=ChatSearchValidation.referenceIds(plan,recentIds);
        var focus=plan.groups().stream().flatMap(Collection::stream).toList();
        var hits=samples.stream().filter(s->"search".equals(plan.mode())||refs.contains(s.id()))
            .filter(s->plan.posted_from()==null||!s.date().isBefore(LocalDate.parse(plan.posted_from())))
            .filter(s->plan.posted_to()==null||!s.date().isAfter(LocalDate.parse(plan.posted_to())))
            .filter(s->!Set.of("search","refine").contains(plan.mode())||plan.groups().isEmpty()
                || plan.groups().stream().anyMatch(g->g.stream().allMatch(t->(s.title()+" "+s.body()).toLowerCase(Locale.ROOT).contains(t.strip().toLowerCase(Locale.ROOT)))))
            .map(s->new NoticeHit(s.id(),s.title(),"가상 테스트 게시판",s.date().toString(),
                    "https://example.invalid/"+s.id(),"reason".equals(plan.mode())?"가상 검색 결과로, 실제 추천 기록은 없습니다.":PostgresChatNoticeSearch.excerpt(s.body(),focus,240)))
            .toList();
        return new SearchResult(hits.isEmpty()?"empty":"found",hits,false,plan.mode(),true);
    }
}
