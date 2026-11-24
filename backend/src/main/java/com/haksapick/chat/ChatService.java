package com.haksapick.chat;

import com.haksapick.chat.ChatContract.*;
import java.util.List;
import java.util.UUID;
import org.springframework.stereotype.Service;

/** Chats never commit confirmed conditions: only stage provisional changes. */
@Service
public class ChatService {
    private final PreferenceService preferences;
    private final CoreInterpreter core;
    private final ChatAdmissionGuard admission;

    public ChatService(PreferenceService preferences, CoreInterpreter core, ChatAdmissionGuard admission) {
        this.preferences = preferences;
        this.core = core;
        this.admission = admission;
    }

    public Reply send(String owner, Message message) {
        ChatValidation.validateTurnHistory(message.recent_history());
        try (var permit = admission.acquire(owner)) {
            return interpret(owner, message);
        }
    }

    private Reply interpret(String owner, Message message) {
        Snapshot before = preferences.read(owner);
        List<Turn> history = message.recent_history() == null ? List.of() : List.copyOf(message.recent_history());
        CoreReply result = core.interpret(new CoreRequest(
                message.message(), before.preference_version(), before.confirmed_preferences(),
                history, null, null, UUID.randomUUID().toString()));
        ChatValidation.validateCore(result, before);
        if (!"propose".equals(result.decision())) {
            return new Reply(result.decision(), result.assistant_message(),
                    List.of(), result.clarification(), null, null);
        }
        String proposalId = preferences.stage(owner, before.preference_version(), result.proposed_changes());
        return new Reply(result.decision(), result.assistant_message(),
                result.proposed_changes(), null, proposalId, before.preference_version());
    }
}
