package com.haksapick.chat;

import com.fasterxml.jackson.databind.JsonNode;
import com.haksapick.chat.ChatContract.AcademicProfile;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

/** Strict JSON input; user-supplied academic facts, not an external identity assertion. */
final class AcademicProfileValidation {
    private static final Set<String> FIELDS=Set.of("department","year","enrollment_status","completed_credits","previous_term_gpa","gpa_scale");
    private AcademicProfileValidation(){}
    static AcademicProfile parse(JsonNode node){
        if(node==null || !node.isObject()) throw invalid();
        var it=node.fieldNames();
        while(it.hasNext()) if(!FIELDS.contains(it.next())) throw invalid();
        String department=text(node,"department",120),status=text(node,"enrollment_status",20);
        if(status!=null && !Set.of("enrolled","on_leave","graduated","other").contains(status)) throw invalid();
        Integer year=integer(node,"year",1,10),credits=integer(node,"completed_credits",0,500);
        Double gpa=number(node,"previous_term_gpa",0),scale=number(node,"gpa_scale",0);
        if(scale!=null && (scale<=0 || (gpa!=null && gpa>scale))) throw invalid();
        return new AcademicProfile(department,year,status,credits,gpa,scale);
    }
    private static String text(JsonNode n,String field,int max){
        var v=n.path(field); if(v.isMissingNode()||v.isNull())return null;
        if(!v.isTextual()||v.textValue().isBlank()||v.textValue().length()>max||v.textValue().chars().anyMatch(c->Character.isISOControl(c)))throw invalid();
        return v.textValue().strip();
    }
    private static Integer integer(JsonNode n,String field,int min,int max){
        var v=n.path(field);if(v.isMissingNode()||v.isNull())return null;
        if(!v.isIntegralNumber()||!v.canConvertToInt()||v.intValue()<min||v.intValue()>max)throw invalid();
        return v.intValue();
    }
    private static Double number(JsonNode n,String field,double min){
        var v=n.path(field);if(v.isMissingNode()||v.isNull())return null;
        if(!v.isNumber()||!Double.isFinite(v.doubleValue())||v.doubleValue()<min||v.doubleValue()>5)throw invalid();
        return v.doubleValue();
    }
    static boolean present(AcademicProfile p,String field){
        if(p==null)return false;
        return switch(field){
            case "department"->p.department()!=null; case "year"->p.year()!=null;
            case "enrollment_status"->p.enrollment_status()!=null;case "completed_credits"->p.completed_credits()!=null;
            case "previous_term_gpa"->p.previous_term_gpa()!=null;case "gpa_scale"->p.gpa_scale()!=null;default->false;
        };
    }
    private static ResponseStatusException invalid(){return new ResponseStatusException(HttpStatus.BAD_REQUEST,"invalid_academic_profile");}
}
