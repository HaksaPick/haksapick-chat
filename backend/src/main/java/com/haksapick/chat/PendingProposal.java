package com.haksapick.chat;

import jakarta.persistence.*;
import java.time.Instant;

@Entity
@Table(name = "b_pending_proposal", indexes = @Index(name = "idx_b_proposal_owner", columnList = "owner_id"))
public class PendingProposal {
    public enum Status { PENDING, APPLIED, CANCELLED }
    @Id
    @Column(length = 64)
    private String id;
    @Column(name = "owner_id", nullable = false, length = 255)
    private String ownerId;
    @Column(nullable = false)
    private long baseVersion;
    @Column(nullable = false, columnDefinition = "text")
    private String operationsJson;
    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private Status status;
    @Column(nullable = false)
    private Instant expiresAt;
    @Version
    private Long lockVersion;

    protected PendingProposal() {}

    public PendingProposal(String id, String ownerId, long baseVersion, String operationsJson, Instant expiresAt) {
        this.id = id;
        this.ownerId = ownerId;
        this.baseVersion = baseVersion;
        this.operationsJson = operationsJson;
        this.expiresAt = expiresAt;
        this.status = Status.PENDING;
    }

    public String id() { return id; }
    public String ownerId() { return ownerId; }
    public long baseVersion() { return baseVersion; }
    public String operationsJson() { return operationsJson; }
    public Status status() { return status; }
    public boolean expired(Instant now) { return !expiresAt.isAfter(now); }
    public void apply() { if (status != Status.PENDING) throw new IllegalStateException(); status = Status.APPLIED; }
    public void cancel() { if (status != Status.PENDING) throw new IllegalStateException(); status = Status.CANCELLED; }
}
