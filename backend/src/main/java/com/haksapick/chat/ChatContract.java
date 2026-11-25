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
    public record Snapshot(long preference_version, Confirmed confirmed_preferences) {}
    public record Turn(String role, String content) {}
    public record Message(
        @NotBlank @Size(max=2000) String message,
        @Size(max=12) List<Turn> recent_history,
        @Size(max=128) String active_proposal_id,
        @Size(max=500) String unresolved_question) {
        public Message(String message, List<Turn> recent_history) {
            this(message, recent_history, null, null);
        }
    }
    public record ProposalContext(String proposal_id, long base_preference_version, List<Operation> operations) {}
    public record CoreRequest(
        String message, long preference_version, Confirmed confirmed_preferences,
        List<Turn> recent_history, Object pending_proposal,
        String unresolved_question, String trace_id) {}
    public record CoreReply(
        String decision, String assistant_message, List<Operation> proposed_changes,
        String clarification, String trace_id) {}
    public record Reply(
        String decision, String assistant_message, List<Operation> proposed_changes,
        String clarification, String proposal_id, Long base_preference_version) {}
}
