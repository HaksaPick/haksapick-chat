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
        var b=row(2,"b","[안내] 장학금 모집",text+" 관심 있는 학생은 신청 바랍니다.","2026-11-25");
        var c=row(3,"c","장학금 모집",text.replace("30일","29일"),"2026-11-25");
        var d=row(4,"a","장학금 모집",text,"2026-11-25");
        var group=NoticeSearchPresentation.group(List.of(a,b,c,d));
        assertEquals(List.of(a,c,d),group.rows());
        assertEquals(List.of(b),group.alternates().get(a.id()));
        assertFalse(NoticeSearchPresentation.similar(a,c));
    }
}
