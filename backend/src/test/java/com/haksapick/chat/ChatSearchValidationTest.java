package com.haksapick.chat;

import com.haksapick.chat.ChatContract.SearchPlan;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.web.server.ResponseStatusException;
import static org.junit.jupiter.api.Assertions.*;

class ChatSearchValidationTest {
    @Test void dateAndReferencesAreBounded(){
        assertDoesNotThrow(()->ChatSearchValidation.plan(new SearchPlan("search",List.of(),List.of(),"2026-11-23","2026-11-27"),true,List.of()));
        assertThrows(ResponseStatusException.class,()->ChatSearchValidation.plan(new SearchPlan("search",List.of(),List.of(),"2026-11-27","2026-11-23"),true,List.of()));
        assertThrows(ResponseStatusException.class,()->ChatSearchValidation.plan(new SearchPlan("reason",List.of(),List.of("99")),true,List.of("1")));
        assertThrows(ResponseStatusException.class,()->ChatSearchValidation.recent(List.of("9223372036854775808")));
        assertThrows(ResponseStatusException.class,()->ChatSearchValidation.plan(new SearchPlan("search",List.of(List.of("x")),List.of()),false,List.of()));
    }
    @Test void fixtureIsExplicitAndCannotReadActualAccounts(){
        assertThrows(IllegalStateException.class,()->new FixtureChatNoticeSearch("0.0.0.0","jdbc:h2:mem:test"));
        assertThrows(IllegalStateException.class,()->new FixtureChatNoticeSearch("127.0.0.1","jdbc:postgresql://example.invalid/db"));
        var fixture=new FixtureChatNoticeSearch("127.0.0.1","jdbc:h2:mem:test");
        var plan=new SearchPlan("search",List.of(List.of("AI","인턴"),List.of("현장실습")),List.of());
        assertThrows(ResponseStatusException.class,()->fixture.search("real-user",plan,List.of()));
        var result=fixture.search("local-dev-test",plan,List.of());
        assertTrue(result.synthetic());
        assertEquals(3,result.items().size());
        assertTrue(result.items().stream().allMatch(r->r.title().startsWith("[가상]")));
        var refine=fixture.search("local-dev-test",new SearchPlan("refine",List.of(List.of("대전")),List.of()),
                result.items().stream().map(r->r.notice_id()).toList());
        assertEquals(2,refine.items().size());
    }
    @Test void eligibilityOnlyRefinementUsesRecentSources() {
        var recent=List.of("1","2");
        var plan=new SearchPlan("refine",List.of(),List.of(),null,null,null,true);
        assertDoesNotThrow(()->ChatSearchValidation.plan(plan,true,recent));
        assertEquals(recent,ChatSearchValidation.referenceIds(plan,recent));
    }

    @Test void eligibilityOnlyRefinementCannotExpandSourceScope() {
        var recent=List.of("1","2");
        for (var plan:List.of(
                new SearchPlan("refine",List.of(),List.of("99"),null,null,null,true),
                new SearchPlan("refine",List.of(),List.of(),null,null,null,false),
                new SearchPlan("search",List.of(),List.of(),null,null,null,true))) {
            assertThrows(ResponseStatusException.class,()->ChatSearchValidation.plan(plan,true,recent));
        }
        var plan=new SearchPlan("refine",List.of(),List.of(),null,null,null,true);
        assertThrows(ResponseStatusException.class,()->ChatSearchValidation.plan(plan,true,List.of()));
        assertThrows(ResponseStatusException.class,()->ChatSearchValidation.plan(plan,false,recent));
    }
}
