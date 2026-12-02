package com.haksapick.chat;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
import com.haksapick.chat.RecommendationHandoff.NoticeRow;
class NoticeSearchPresentationTest {
    private NoticeRow row(long id,String site,String title,String body,String date) {
        return new NoticeRow(id,site,title,body,"https://example.edu/"+id,date,RecommendationHandoff.hash(title+"\n"+body));
    }
    @Test void stripsOnlyPresentationHeaderAndFooter() {
        String title="장학금 모집";
        String body=title+"\n"+title+"\n작성자\n경제학과\n조회수\n34\n등록일\n2026.11.24\n이메일\n신청 기간 11월 30일까지\n등록일\n본문 내용\n개인정보 처리방침\n주소";
        assertEquals("신청 기간 11월 30일까지\n등록일\n본문 내용",NoticeSearchPresentation.cleanBody(title,body));
        assertEquals("본문을 확인하려면 공지 원문을 열어 주세요.",NoticeSearchPresentation.cleanBody(title,"개인정보 처리방침\n주소"));
    }
    @Test void groupsSimilarCrossPostsButRetainsChangedDeadlinesAndSameBoard() {
        String text="운영개요 대학생을 대상으로 학업 장려 장학금을 지원합니다. 지원 대상 학부 재학생이며 장학금 신청은 학교 학사지원시스템을 통해 접수합니다. ".repeat(5)+"신청 기간 11월 30일까지.";
        var a=row(1,"a","「장학금 모집」",text,"2026-11-26");
        var b=row(2,"b","[안내] 장학금 모집",text+" 신청 바랍니다.","2026-11-25");
        var c=row(3,"c","장학금 모집",text.replace("30일","29일"),"2026-11-25");
        var d=row(4,"a","장학금 모집",text,"2026-11-25");
        var group=NoticeSearchPresentation.group(List.of(a,b,c,d));
        assertEquals(List.of(a,c,d),group.rows());
        assertEquals(List.of(b),group.alternates().get(a.id()));
        assertFalse(NoticeSearchPresentation.similar(a,c));
    }

    @Test void rejectsIncidentalTopicMatchesButKeepsAiDevelopment() {
        var ai=List.of(List.of("AI","인턴"));
        assertFalse(NoticeSearchPresentation.relevant(row(1,"a","의대 서브인턴 모집","AI 관련 안내","2026-11-26"),ai));
        assertFalse(NoticeSearchPresentation.relevant(row(2,"a","이차전지 학부연구생","AI 활용비 지급","2026-11-26"),ai));
        assertTrue(NoticeSearchPresentation.relevant(row(3,"a","인텔 R&D 인턴","AI 개발 및 데이터 분석","2026-11-26"),ai));
        assertFalse(NoticeSearchPresentation.relevant(row(4,"a","프랑스어문학 연구 프로그램","연구 활동 모집","2026-11-26"),List.of(List.of("운동","프로그램"))));
    }
    @Test void groupsNearIdenticalBodiesDespiteDifferentTitles() {
        String text="운영개요 대학생 대상으로 장학금을 지원합니다. 지원 대상 학부 재학생이며 장학금 신청은 학교 학사지원시스템을 통해 접수합니다. ".repeat(5)+"신청 기간 11월 30일까지.";
        var a=row(1,"a","장학금 모집 안내",text,"2026-11-26");
        var b=row(2,"b","2026 장학금 홍보",text,"2026-11-26");
        assertTrue(NoticeSearchPresentation.similar(a,b));
        assertFalse(NoticeSearchPresentation.similar(a,row(3,"c","장학금 홍보",text.replace("30일","29일"),"2026-11-26")));
    }
    @Test void evidenceDoesNotAssertEligibility() {
        var r=row(1,"a","장학금 모집","지원 자격: 3학년 재학생. 신청 방법: 온라인 접수. 신청 기간: 11월 30일까지.","2026-11-26");
        String evidence=NoticeSearchPresentation.evidence(r,true);
        assertTrue(evidence.contains("3학년"));
        assertTrue(evidence.contains("확인 필요"));
    }

    @Test void validOrAlternativeIsNotVetoedByAiConstraint() {
        var r=row(1,"a","일반 현장실습 모집","현장실습 신청 안내","2026-11-26");
        assertTrue(NoticeSearchPresentation.relevant(r,List.of(List.of("AI","인턴"),List.of("현장실습"))));
    }
    @Test void comparesOnlyExplicitYearAndEnrollmentWithoutClaimingFullEligibility() {
        var r=row(1,"a","장학금 모집","지원 자격: 4학년 이상 재학생\n신청 방법: 온라인 접수.","2026-11-26");
        String result=NoticeSearchPresentation.evidence(r,true,new ChatContract.AcademicProfile(null,3,"enrolled",null,null,null));
        assertTrue(result.contains("학년 조건: 불일치"));
        assertTrue(result.contains("재학 조건: 일치"));
        assertTrue(result.contains("최종 자격 판단 아님"));
    }
}
