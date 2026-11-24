package com.haksapick.chat;

import java.util.ArrayDeque;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.TimeUnit;
import java.util.function.LongSupplier;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ResponseStatusException;

/** B-only per-process sliding-window admission. The caller supplies authenticated JWT subject. */
@Component
public class ChatAdmissionGuard {
    private record Attempt(String owner, long time) {}
    private final ArrayDeque<Attempt> attempts = new ArrayDeque<>();
    private final Set<String> active = new HashSet<>();
    private final int perOwner, total, parallel;
    private final LongSupplier clock;
    private static final long WINDOW = TimeUnit.MINUTES.toNanos(1);

    @Autowired
    public ChatAdmissionGuard(
            @Value("${haksapick.chat.requests-per-user-minute:10}") int perOwner,
            @Value("${haksapick.chat.requests-per-minute:120}") int total,
            @Value("${haksapick.chat.max-concurrent:4}") int parallel) {
        this(perOwner, total, parallel, System::nanoTime);
    }

    ChatAdmissionGuard(int perOwner, int total, int parallel, LongSupplier clock) {
        if (perOwner < 1 || total < perOwner || total > 10000 || parallel < 1 || parallel > total)
            throw new IllegalArgumentException("invalid chat admission configuration");
        this.perOwner = perOwner;
        this.total = total;
        this.parallel = parallel;
        this.clock = clock;
    }

    public synchronized Permit acquire(String owner) {
        if (owner == null || owner.isBlank())
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED);
        long now = clock.getAsLong();
        while (!attempts.isEmpty() && now - attempts.peekFirst().time() >= WINDOW)
            attempts.removeFirst();
        long ownerCount = attempts.stream().filter(a -> a.owner().equals(owner)).count();
        if (attempts.size() >= total || ownerCount >= perOwner || active.contains(owner) || active.size() >= parallel)
            throw new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS, "chat_admission_limit");
        // Count accepted attempts even when Core fails. Bounded by global window limit.
        attempts.addLast(new Attempt(owner, now));
        active.add(owner);
        return new Permit(owner);
    }

    public final class Permit implements AutoCloseable {
        private final String owner;
        private boolean closed;
        private Permit(String owner) { this.owner = owner; }
        @Override public void close() {
            synchronized (ChatAdmissionGuard.this) {
                if (!closed) {
                    active.remove(owner);
                    closed = true;
                }
            }
        }
    }
}
