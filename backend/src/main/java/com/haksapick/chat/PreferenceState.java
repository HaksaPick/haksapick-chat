package com.haksapick.chat;

import jakarta.persistence.*;

@Entity
@Table(name = "b_user_preference")
public class PreferenceState {
    @Id
    @Column(name = "owner_id", nullable = false, length = 255)
    private String ownerId;
    @Version
    private Long lockVersion;
    @Column(nullable = false)
    private long stateVersion;
    @Column(nullable = false, columnDefinition = "text")
    private String conditionsJson;

    protected PreferenceState() {}

    public PreferenceState(String ownerId, long stateVersion, String conditionsJson) {
        this.ownerId = ownerId;
        this.stateVersion = stateVersion;
        this.conditionsJson = conditionsJson;
    }

    public long stateVersion() { return stateVersion; }
    public String conditionsJson() { return conditionsJson; }
    public void apply(long nextVersion, String json) {
        if (nextVersion != stateVersion + 1) throw new IllegalArgumentException("state version must increase by one");
        stateVersion = nextVersion;
        conditionsJson = json;
    }
}
