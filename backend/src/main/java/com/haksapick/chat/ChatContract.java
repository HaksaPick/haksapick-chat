package com.haksapick.chat;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import java.util.List;

/** B internal contract. Concrete API paths and wrapper need B/C sign-off before main integration. */
public final class ChatContract {
    private ChatContract() {}

    public record Condition(
        String condition_id, String scope, String polarity, String strength, String text) {}
    public record Draft(
        String scope, String polarity, String strength, String text) {}
    public record Operation(
        String operation, String target_condition_id, Draft condition) {}
    public record Confirmed(List<Condition> conditions) {}
    public record Snapshot(long preference_version, Confirmed confirmed_preferences, AcademicProfile academic_profile) {
        public Snapshot(long preference_version, Confirmed confirmed_preferences) { this(preference_version,confirmed_preferences,null); }
    }
    public record AcademicProfile(String department,Integer year,String enrollment_status,Integer completed_credits,
                                  Double previous_term_gpa,Double gpa_scale) {}
    public record Turn(String role, String content) {}
    public record Message(
        @NotBlank @Size(max=2000) String message,
        @Size(max=12) List<Turn> recent_history,
        @Size(max=128) String active_proposal_id,
        @Size(max=500) String unresolved_question,
        @Size(max=8) List<String> recent_notice_ids) {
        public Message(String message, List<Turn> recent_history) {
            this(message, recent_history, null, null, null);
        }
        public Message(String message, List<Turn> recent_history, String active_proposal_id, String unresolved_question) {
            this(message,recent_history,active_proposal_id,unresolved_question,null);
        }
    }
    public record SearchPlan(String mode,List<List<String>> groups,List<String> notice_ids,String posted_from,String posted_to,String site_name,Boolean eligibility_check) {
        public SearchPlan(String mode,List<List<String>> groups,List<String> notice_ids) {this(mode,groups,notice_ids,null,null,null,false);}
        public SearchPlan(String mode,List<List<String>> groups,List<String> notice_ids,String from,String to) {this(mode,groups,notice_ids,from,to,null,false);}
    }
    public record AlternateSource(String site_name,String source_url) {}
    public record NoticeHit(String notice_id,String title,String site_id,String posted_at,String source_url,String excerpt,
                            String site_name,List<AlternateSource> alternate_sources) {
        public NoticeHit(String notice_id,String title,String site_id,String posted_at,String source_url,String excerpt) {
            this(notice_id,title,site_id,posted_at,source_url,excerpt,null,List.of());
        }
    }
    public record SearchResult(String status,List<NoticeHit> items,boolean limited,String kind,boolean synthetic) {
        public SearchResult(String status,List<NoticeHit> items,boolean limited) {this(status,items,limited,"search",false);}
        public SearchResult(String status,List<NoticeHit> items,boolean limited,String kind) {this(status,items,limited,kind,false);}
    }
    public record ProposalContext(String proposal_id, long base_preference_version, List<Operation> operations) {}
    public record CoreRequest(
        String message, long preference_version, Confirmed confirmed_preferences,
        List<Turn> recent_history, Object pending_proposal,
        String unresolved_question, String trace_id, boolean notice_search_enabled,List<String> recent_notice_ids,String today_kst,
        @com.fasterxml.jackson.annotation.JsonInclude(com.fasterxml.jackson.annotation.JsonInclude.Include.NON_NULL) AcademicProfile academic_profile) {
        public CoreRequest(String message,long preference_version,Confirmed confirmed_preferences,List<Turn> recent_history,Object pending_proposal,String unresolved_question,String trace_id,boolean notice_search_enabled,List<String> recent_notice_ids,String today_kst) {
            this(message,preference_version,confirmed_preferences,recent_history,pending_proposal,unresolved_question,trace_id,notice_search_enabled,recent_notice_ids,today_kst,null);
        }
        public CoreRequest(String message,long preference_version,Confirmed confirmed_preferences,List<Turn> recent_history,Object pending_proposal,String unresolved_question,String trace_id) {
            this(message,preference_version,confirmed_preferences,recent_history,pending_proposal,unresolved_question,trace_id,false,List.of(),java.time.LocalDate.now(java.time.ZoneId.of("Asia/Seoul")).toString());
        }
    }
    public record CoreReply(
        String decision, String assistant_message, List<Operation> proposed_changes,
        String clarification, String trace_id, SearchPlan search_plan) {
        public CoreReply(String decision,String assistant_message,List<Operation> proposed_changes,String clarification,String trace_id) {
            this(decision,assistant_message,proposed_changes,clarification,trace_id,null);
        }
    }
    public record Reply(
        String decision, String assistant_message, List<Operation> proposed_changes,
        String clarification, String proposal_id, Long base_preference_version,SearchResult search_result,String replaced_proposal_id) {
        public Reply(String decision,String assistant_message,List<Operation> proposed_changes,String clarification,String proposal_id,Long base_preference_version) {
            this(decision,assistant_message,proposed_changes,clarification,proposal_id,base_preference_version,null,null);
        }
    }
}
