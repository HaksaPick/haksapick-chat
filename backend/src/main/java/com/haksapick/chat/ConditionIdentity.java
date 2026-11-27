package com.haksapick.chat;

import com.haksapick.chat.ChatContract.*;
import java.text.Normalizer;
import java.util.*;

/** Reject increases in exact normalized duplicates; never silently delete old data. */
final class ConditionIdentity {
    static final String GUIDANCE = "이미 같은 관심 조건이 있거나 변경안 안에 중복 조건이 있어요. 기존 조건은 유지됩니다. 다른 조건을 추가하거나 수정할 내용을 지정해 주세요.";
    private record Key(String scope, String polarity, String strength, String text) {}
    private static Key key(String scope, String polarity, String strength, String text) {
        String normalized = Normalizer.normalize(text, Normalizer.Form.NFKC)
                .replaceAll("(?U)\\s+", " ").strip().toLowerCase(Locale.ROOT);
        return new Key(scope, polarity, strength, normalized);
    }
    static boolean introducesDuplicate(Snapshot snapshot, List<Operation> changes) {
        Map<String, Key> original = new HashMap<>();
        Map<Key, Integer> before = new HashMap<>();
        for (Condition c : snapshot.confirmed_preferences().conditions()) {
            Key k = key(c.scope(), c.polarity(), c.strength(), c.text());
            original.put(c.condition_id(), k);
            before.merge(k, 1, Integer::sum);
        }
        Map<Key, Integer> after = new HashMap<>(before);
        for (Operation op : changes) {
            if ("update".equals(op.operation()) || "remove".equals(op.operation()))
                after.merge(original.get(op.target_condition_id()), -1, Integer::sum);
            if ("add".equals(op.operation()) || "update".equals(op.operation())) {
                Draft c = op.condition();
                after.merge(key(c.scope(), c.polarity(), c.strength(), c.text()), 1, Integer::sum);
            }
        }
        return after.entrySet().stream().anyMatch(e -> e.getValue() > Math.max(1, before.getOrDefault(e.getKey(), 0)));
    }
}
