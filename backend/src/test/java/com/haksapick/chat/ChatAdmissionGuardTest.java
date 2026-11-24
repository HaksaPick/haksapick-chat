package com.haksapick.chat;

import static org.junit.jupiter.api.Assertions.*;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;
import org.junit.jupiter.api.Test;
import org.springframework.web.server.ResponseStatusException;

class ChatAdmissionGuardTest {
    private static void limited(Runnable r) {
        assertEquals(429, assertThrows(ResponseStatusException.class, r::run).getStatusCode().value());
    }

    @Test void perOwnerSlidingWindowAndExpiry() {
        AtomicLong now = new AtomicLong();
        var gate = new ChatAdmissionGuard(2, 5, 2, now::get);
        gate.acquire("a").close();
        gate.acquire("a").close();
        limited(() -> gate.acquire("a"));
        gate.acquire("b").close();
        now.addAndGet(TimeUnit.MINUTES.toNanos(1));
        gate.acquire("a").close();
    }

    @Test void concurrentOwnerAndGlobalSlotsAreReleasedEvenOnException() {
        var gate = new ChatAdmissionGuard(10, 20, 2, System::nanoTime);
        try (var a = gate.acquire("a"); var b = gate.acquire("b")) {
            limited(() -> gate.acquire("a"));
            limited(() -> gate.acquire("c"));
        }
        assertThrows(IllegalStateException.class, () -> {
            try (var c = gate.acquire("c")) { throw new IllegalStateException("synthetic"); }
        });
        gate.acquire("c").close();
    }

    @Test void totalRateLimitIncludesDistinctOwnersAndDoubleCloseIsSafe() {
        var gate = new ChatAdmissionGuard(2, 3, 2, System::nanoTime);
        var a = gate.acquire("a");
        a.close();
        try (var again = gate.acquire("a")) {
            a.close();
            limited(() -> gate.acquire("a"));
        }
        gate.acquire("b").close();
        limited(() -> gate.acquire("c"));
    }

    @Test void rejectsInvalidConfigurationAndAnonymousIdentity() {
        assertThrows(IllegalArgumentException.class, () -> new ChatAdmissionGuard(0, 3, 2, System::nanoTime));
        var gate = new ChatAdmissionGuard(2, 3, 2, System::nanoTime);
        assertEquals(401, assertThrows(ResponseStatusException.class, () -> gate.acquire(" ")).getStatusCode().value());
    }
}
