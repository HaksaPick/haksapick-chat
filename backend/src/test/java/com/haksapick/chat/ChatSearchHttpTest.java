package com.haksapick.chat;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.haksapick.chat.ChatContract.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import static org.mockito.Mockito.*;
import static org.mockito.ArgumentMatchers.*;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.jwt;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;
import static org.junit.jupiter.api.Assertions.*;

@SpringBootTest
@AutoConfigureMockMvc
class ChatSearchHttpTest {
    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;
    @MockBean CoreInterpreter core;
    @MockBean ChatNoticeSearch search;
    private static final String ROOT="/api/tools/haksapick";
    private String owner(){return "search-test-"+UUID.randomUUID();}
    private org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder send(String user,Map<String,Object> body)throws Exception{
        return post(ROOT+"/chat").with(jwt().jwt(t->t.subject(user)))
                .contentType(MediaType.APPLICATION_JSON).content(json.writeValueAsString(body));
    }
    private SearchResult found(){
        return new SearchResult("found",List.of(new NoticeHit("12","AI 인턴 공지","school","2026-11-26","https://example.edu/12","AI 인턴 모집 원문")),false);
    }
    private SearchPlan plan(){return new SearchPlan("search",List.of(List.of("AI","인턴"),List.of("현장실습")),List.of());}
    private Operation add(String text){return new Operation("add",null,new Draft("notices","include","preferred",text));}
    @Test void immediateSearchUsesAuthenticatedOwnerAndNoPreferenceWrite()throws Exception{
        String user=owner();
        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenReturn(new CoreReply("no_change","가상 공지를 찾았습니다",List.of(),null,"trace",plan()));
        when(search.search(user,plan(),List.of())).thenReturn(found());
        mvc.perform(send(user,Map.of("message","AI 인턴 찾아줘"))).andExpect(status().isOk())
            .andExpect(jsonPath("$.search_result.items[0].notice_id").value("12"))
            .andExpect(jsonPath("$.assistant_message").value(org.hamcrest.Matchers.not(org.hamcrest.Matchers.containsString("가상 공지"))))
            .andExpect(jsonPath("$.proposal_id").isEmpty());
        verify(search).search(user,plan(),List.of());
        mvc.perform(get(ROOT+"/preferences").with(jwt().jwt(t->t.subject(user))))
            .andExpect(jsonPath("$.preference_version").value(0));
    }
    @Test void emptySearchExplainsAllSourceScopeWithoutChangingPreferences()throws Exception{
        String user=owner();
        var scholarship=new SearchPlan("search",List.of(List.of("장학금")),List.of());
        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenReturn(new CoreReply("no_change","조회",List.of(),null,"trace",scholarship));
        when(search.search(user,scholarship,List.of())).thenReturn(new SearchResult("empty",List.of(),false));
        mvc.perform(send(user,Map.of("message","최근 장학금 공지 찾아줘"))).andExpect(status().isOk())
            .andExpect(jsonPath("$.search_result.status").value("empty"))
            .andExpect(jsonPath("$.assistant_message").value(org.hamcrest.Matchers.containsString("수집한 공지")))
            .andExpect(jsonPath("$.proposal_id").isEmpty());
        verify(search).search(user,scholarship,List.of());
        mvc.perform(get(ROOT+"/preferences").with(jwt().jwt(t->t.subject(user))))
            .andExpect(jsonPath("$.preference_version").value(0));
    }
    @Test void fullTitleGroupTakesPriorityOverIncidentalBodyMention(){
        assertTrue(PostgresChatNoticeSearch.titleGroupMatch("국가근로장학금 신청 안내",List.of(List.of("장학금"))));
        assertFalse(PostgresChatNoticeSearch.titleGroupMatch("해외 파견 학생 모집",List.of(List.of("장학금"))));
        assertTrue(PostgresChatNoticeSearch.titleGroupMatch("무료 필라테스 강좌 모집",List.of(List.of("무료","필라테스"))));
        assertFalse(PostgresChatNoticeSearch.titleGroupMatch("필라테스 결과 발표",List.of(List.of("무료","필라테스"))));
    }
    @Test void mixedSearchOffersAndOnlyExplicitApprovalCommits()throws Exception{
        String user=owner();
        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenReturn(new CoreReply("propose","검토",List.of(add("AI 인턴")),null,"trace",plan()));
        when(search.search(user,plan(),List.of())).thenReturn(found());
        var response=mvc.perform(send(user,Map.of("message","AI 인턴 받고 싶어"))).andExpect(status().isOk())
            .andExpect(jsonPath("$.search_result.items[0].title").value("AI 인턴 공지"))
            .andExpect(jsonPath("$.decision").value("propose")).andReturn().getResponse().getContentAsString();
        String id=json.readTree(response).path("proposal_id").asText();
        mvc.perform(get(ROOT+"/preferences").with(jwt().jwt(t->t.subject(user))))
            .andExpect(jsonPath("$.preference_version").value(0));
        mvc.perform(post(ROOT+"/proposals/"+id+"/approve").with(jwt().jwt(t->t.subject(user))))
            .andExpect(status().isOk()).andExpect(jsonPath("$.preference_version").value(1));
    }
    @Test void modelCannotReferenceUnlistedNoticeOrForgeOwner()throws Exception{
        String user=owner();
        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenReturn(new CoreReply("no_change","조회",List.of(),null,"trace",
                new SearchPlan("details",List.of(),List.of("99"))));
        mvc.perform(send(user,Map.of("message","그 공지","recent_notice_ids",List.of("12"))))
            .andExpect(status().isBadGateway());
        verifyNoInteractions(search);
    }
    @Test void refinedProposalInvalidatesOldBeforeEitherCanBeApproved()throws Exception{
        String user=owner();
        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenReturn(new CoreReply("propose","검토",List.of(add("현장실습")),null,"trace"));
        String first=json.readTree(mvc.perform(send(user,Map.of("message","현장실습 추가")))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString()).path("proposal_id").asText();
        when(core.interpret(any(), org.mockito.ArgumentMatchers.anyString())).thenReturn(new CoreReply("propose","검토",List.of(add("AI 인턴")),null,"trace"));
        String second=json.readTree(mvc.perform(send(user,Map.of("message","아니다 인턴만","active_proposal_id",first)))
                .andExpect(status().isOk()).andExpect(jsonPath("$.replaced_proposal_id").value(first))
                .andReturn().getResponse().getContentAsString()).path("proposal_id").asText();
        mvc.perform(post(ROOT+"/proposals/"+first+"/approve").with(jwt().jwt(t->t.subject(user)))).andExpect(status().isConflict());
        mvc.perform(post(ROOT+"/proposals/"+second+"/approve").with(jwt().jwt(t->t.subject(user))))
            .andExpect(status().isOk()).andExpect(jsonPath("$.confirmed_preferences.conditions[0].text").value("AI 인턴"));
    }
}
