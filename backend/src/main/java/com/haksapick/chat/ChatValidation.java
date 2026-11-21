package com.haksapick.chat;

import com.haksapick.chat.ChatContract.*;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

/** Only allow declared operations, valid lengths and existing owner-scoped condition IDs. */
public final class ChatValidation {
    private ChatValidation() {}

    private static boolean text(String value, int max) {
        return value != null && !value.isBlank() && value.length() <= max;
    }

    static void validateTurnHistory(List<Turn> turns) {
        if (turns == null) return;
        if (turns.size() > 12) badUser();
        for (Turn turn : turns) {
            if (turn == null || !("user".equals(turn.role()) || "assistant".equals(turn.role()))
                    || !text(turn.content(), 2000)) badUser();
        }
    }

    private static void draft(Draft c) {
        if (c == null || !text(c.scope(), 80) || !text(c.text(), 300)
                || !("include".equals(c.polarity()) || "exclude".equals(c.polarity()))
                || !("preferred".equals(c.strength()) || "required".equals(c.strength()))) bad();
    }

    static void validateCore(CoreReply reply, Snapshot snapshot) {
        if (reply == null || !text(reply.assistant_message(), 2000)
                || reply.proposed_changes() == null || reply.proposed_changes().size() > 8) bad();
        List<Operation> changes = reply.proposed_changes();
        if ("ask".equals(reply.decision())) {
            if (!changes.isEmpty() || !text(reply.clarification(), 500)) bad();
        } else if ("propose".equals(reply.decision())) {
            if (changes.isEmpty() || reply.clarification() != null) bad();
        } else if ("no_change".equals(reply.decision())) {
            if (!changes.isEmpty() || reply.clarification() != null) bad();
        } else bad();

        Set<String> existing = new HashSet<>();
        for (Condition condition : snapshot.confirmed_preferences().conditions()) existing.add(condition.condition_id());
        Set<String> touched = new HashSet<>();
        for (Operation op : changes) {
            if (op == null) bad();
            if ("add".equals(op.operation())) {
                if (op.target_condition_id() != null) bad();
                draft(op.condition());
            } else if ("update".equals(op.operation()) || "remove".equals(op.operation())) {
                if (!text(op.target_condition_id(), 128) || !existing.contains(op.target_condition_id())
                        || !touched.add(op.target_condition_id())) bad();
                if ("update".equals(op.operation())) draft(op.condition());
                else if (op.condition() != null) bad();
            } else bad();
        }
    }

    private static void badUser() { throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "invalid_chat_history"); }

    private static void bad() { throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "invalid_core_output"); }
}
