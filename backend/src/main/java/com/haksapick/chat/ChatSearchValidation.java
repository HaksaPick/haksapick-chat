package com.haksapick.chat;

import com.haksapick.chat.ChatContract.SearchPlan;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

final class ChatSearchValidation {
    private ChatSearchValidation() {}
    static List<String> recent(List<String> input) {
        if (input==null) return List.of();
        if (!idsValid(input)) throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"invalid_search_context");
        return List.copyOf(input);
    }
    private static boolean idsValid(List<String> ids) {
        if (ids==null || ids.size()>8 || new HashSet<>(ids).size()!=ids.size()) return false;
        for (String id:ids) {
            if (id==null || !id.matches("[0-9]{1,19}")) return false;
            try { if (Long.parseLong(id)<=0) return false; }
            catch (NumberFormatException ex) { return false; }
        }
        return true;
    }
    static void plan(SearchPlan p, boolean enabled,List<String> recent) {
        if (p==null) return;
        if (!enabled || p.mode()==null || !Set.of("search","refine","details","current","history","reason").contains(p.mode())
                || p.groups()==null || p.groups().size()>4 || !idsValid(p.notice_ids()))
            throw invalid();
        for (List<String> group:p.groups()) {
            if (group==null || group.isEmpty() || group.size()>4) throw invalid();
            for (String t:group) if (t==null || t.isBlank() || t.length()>80
                    || t.chars().anyMatch(Character::isISOControl)) throw invalid();
        }
        if (p.site_name()!=null && (!Set.of("search","refine").contains(p.mode()) || p.site_name().isBlank()
                || p.site_name().length()>128 || p.site_name().chars().anyMatch(Character::isISOControl))) throw invalid();
        if (Boolean.TRUE.equals(p.eligibility_check()) && !Set.of("search","refine").contains(p.mode())) throw invalid();
        boolean dates=p.posted_from()!=null || p.posted_to()!=null;
        try {
            var from=p.posted_from()==null?null:java.time.LocalDate.parse(p.posted_from());
            var to=p.posted_to()==null?null:java.time.LocalDate.parse(p.posted_to());
            if ((from!=null && !from.toString().equals(p.posted_from())) || (to!=null && !to.toString().equals(p.posted_to()))
                    || (from!=null && to!=null && from.isAfter(to))) throw invalid();
        } catch (java.time.DateTimeException ex) { throw invalid(); }
        if (Set.of("current","history").contains(p.mode())) {
            if (!p.groups().isEmpty() || !p.notice_ids().isEmpty() || dates) throw invalid();
            return;
        }
        if ("search".equals(p.mode())) {
            if ((p.groups().isEmpty() && !dates) || !p.notice_ids().isEmpty()) throw invalid();
        } else if (recent.isEmpty() || !recent.containsAll(p.notice_ids())
                || ("refine".equals(p.mode()) && p.groups().isEmpty() && !dates
                    && !Boolean.TRUE.equals(p.eligibility_check()))
                || (Set.of("details","reason").contains(p.mode()) && (p.notice_ids().isEmpty() || dates))) throw invalid();
    }
    static List<String> referenceIds(SearchPlan plan,List<String> recent) {
        return "search".equals(plan.mode()) ? List.of() :
                plan.notice_ids().isEmpty()?recent:plan.notice_ids();
    }
    private static ResponseStatusException invalid() {
        return new ResponseStatusException(HttpStatus.BAD_GATEWAY,"invalid_core_search_plan");
    }
}
