package com.haksapick.chat;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.haksapick.chat.ChatContract.*;
import java.time.Clock;
import java.time.Duration;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

/** Stores only approved condition data; all writes require authenticated owner, proposal and version. */
@Service
public class PreferenceService {
    private final PreferenceRepository preferences;
    private final ProposalRepository proposals;
    private final ObjectMapper json;
    private final Clock clock;
    private RecommendationWorkStore recommendationJobs;

    @org.springframework.beans.factory.annotation.Autowired(required=false)
    void setRecommendationJobs(RecommendationWorkStore jobs) { this.recommendationJobs=jobs; }

    @org.springframework.beans.factory.annotation.Autowired
    public PreferenceService(PreferenceRepository preferences, ProposalRepository proposals, ObjectMapper json) {
        this(preferences, proposals, json, Clock.systemUTC());
    }
    PreferenceService(PreferenceRepository preferences, ProposalRepository proposals, ObjectMapper json, Clock clock) {
        this.preferences = preferences;
        this.proposals = proposals;
        this.json = json;
        this.clock = clock;
    }

    @Transactional(readOnly = true)
    public Snapshot read(String owner) {
        if (owner == null || owner.isBlank()) throw new ResponseStatusException(HttpStatus.UNAUTHORIZED);
        return preferences.findById(owner)
                .map(this::decodeSnapshot)
                .orElseGet(() -> new Snapshot(0, new Confirmed(List.of())));
    }

    /** Client ID is only a lookup hint. Never return another owner's, stale or finalized proposal. */
    @Transactional(readOnly = true)
    public ProposalContext activeProposal(String owner, String id, long version) {
        if (id == null || id.isBlank()) return null;
        return proposals.findById(id)
                .filter(p -> p.ownerId().equals(owner) && p.status() == PendingProposal.Status.PENDING
                        && p.baseVersion() == version && !p.expired(clock.instant()))
                .map(p -> new ProposalContext(p.id(), p.baseVersion(), List.copyOf(decodeOperations(p.operationsJson()))))
                .orElse(null);
    }

    @Transactional
    public String stage(String owner, long baseVersion, List<Operation> operations) {
        return stageReplacing(owner,baseVersion,operations,null);
    }

    /** A newer complete proposal replaces only the active, owned, same-version draft. */
    @Transactional
    public String stageReplacing(String owner,long baseVersion,List<Operation> operations,String replaced) {
        Snapshot latest = read(owner);
        if (latest.preference_version() != baseVersion) throw conflict();
        ChatValidation.validateCore(new CoreReply("propose", "Proposal requires review", operations, null, null), latest);
        if (ConditionIdentity.introducesDuplicate(latest, operations)) throw conflict();
        if (replaced!=null) {
            PendingProposal old=loadOwned(owner,replaced);
            if (old.status()!=PendingProposal.Status.PENDING || old.baseVersion()!=baseVersion
                    || old.expired(clock.instant())) throw conflict();
            old.cancel();
            proposals.saveAndFlush(old);
        }
        String id = UUID.randomUUID().toString();
        PendingProposal pending = new PendingProposal(id, owner, baseVersion, encode(operations),
                clock.instant().plus(Duration.ofMinutes(15)));
        proposals.saveAndFlush(pending);
        return id;
    }

    @Transactional
    public Snapshot approve(String owner, String id) {
        PendingProposal proposal = loadOwned(owner, id);
        if (proposal.status() == PendingProposal.Status.APPLIED) return read(owner);
        if (proposal.status() != PendingProposal.Status.PENDING) throw conflict();
        if (proposal.expired(clock.instant())) throw new ResponseStatusException(HttpStatus.GONE, "proposal_expired");

        Snapshot before = read(owner);
        if (before.preference_version() != proposal.baseVersion()) throw conflict();
        List<Operation> operations = decodeOperations(proposal.operationsJson());
        ChatValidation.validateCore(new CoreReply("propose", "Applying reviewed proposal", operations, null, null), before);

        if (ConditionIdentity.introducesDuplicate(before, operations)) throw conflict();
        List<Condition> updated = new ArrayList<>(before.confirmed_preferences().conditions());
        for (Operation op : operations) {
            if ("add".equals(op.operation())) {
                Draft c = op.condition();
                updated.add(new Condition(UUID.randomUUID().toString(),
                        c.scope(), c.polarity(), c.strength(), c.text()));
            } else if ("update".equals(op.operation())) {
                Draft c = op.condition();
                for (int i = 0; i < updated.size(); i++) {
                    if (updated.get(i).condition_id().equals(op.target_condition_id())) {
                        updated.set(i, new Condition(op.target_condition_id(),
                                c.scope(), c.polarity(), c.strength(), c.text()));
                        break;
                    }
                }
            } else if ("remove".equals(op.operation())) {
                updated.removeIf(c -> c.condition_id().equals(op.target_condition_id()));
            }
        }
        if (updated.size() > 100) throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, "too_many_conditions");

        PreferenceState state = preferences.findById(owner).orElse(null);
        if (state == null) {
            state = new PreferenceState(owner, 1, encode(updated));
        } else {
            state.apply(before.preference_version() + 1, encodeSettings(updated,before.academic_profile()));
        }
        preferences.saveAndFlush(state);
        proposal.apply();
        proposals.saveAndFlush(proposal);
        if (recommendationJobs != null) recommendationJobs.enqueue(owner);
        return new Snapshot(before.preference_version() + 1, new Confirmed(List.copyOf(updated)),before.academic_profile());
    }

    @Transactional
    public void cancel(String owner, String id) {
        PendingProposal proposal = loadOwned(owner, id);
        if (proposal.status() == PendingProposal.Status.CANCELLED) return;
        if (proposal.status() != PendingProposal.Status.PENDING) throw conflict();
        proposal.cancel();
        proposals.saveAndFlush(proposal);
    }

    private PendingProposal loadOwned(String owner, String id) {
        PendingProposal proposal = proposals.findById(id)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND));
        // Respond with 404 for missing and cross-user proposals alike; no ownership disclosure.
        if (!proposal.ownerId().equals(owner)) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        return proposal;
    }
    private static ResponseStatusException conflict() {
        return new ResponseStatusException(HttpStatus.CONFLICT, "stale_or_finalized_proposal");
    }
    private String encode(Object data) {
        try { return json.writeValueAsString(data); }
        catch (JsonProcessingException e) { throw new IllegalStateException("serialization_failed"); }
    }
    /** Legacy array rows stay readable. Profile and conditions share one version/transaction. */
    private Snapshot decodeSnapshot(PreferenceState state) {
        try {
            var node=json.readTree(state.conditionsJson());
            var conditions=node.isArray()?node:node.path("conditions");
            if (!conditions.isArray()) throw new IllegalStateException("stored_conditions_invalid");
            List<Condition> values=json.convertValue(conditions,new TypeReference<List<Condition>>() {});
            AcademicProfile profile=node.isArray()?null:AcademicProfileValidation.parse(node.path("academic_profile"));
            return new Snapshot(state.stateVersion(),new Confirmed(List.copyOf(values)),profile);
        } catch (JsonProcessingException | IllegalArgumentException | ResponseStatusException e) { throw new IllegalStateException("stored_settings_invalid"); }
    }
    private String encodeSettings(List<Condition> conditions,AcademicProfile profile) {
        return profile==null?encode(conditions):encode(Map.of("conditions",conditions,"academic_profile",profile));
    }
    /** Explicit user form save, never a model operation. All fields optional, empty profile means skipped. */
    @Transactional
    public Snapshot saveProfile(String owner,long baseVersion,AcademicProfile profile) {
        RecommendationResultStore.requireOwner(owner);
        if (profile==null) throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"profile_required");
        profile=AcademicProfileValidation.parse(json.valueToTree(profile));
        var before=read(owner);
        if (before.preference_version()!=baseVersion) throw conflict();
        if (profile.equals(before.academic_profile())) return before;
        var state=preferences.findById(owner).orElse(null);
        String value=encodeSettings(before.confirmed_preferences().conditions(),profile);
        if(state==null) state=new PreferenceState(owner,1,value);
        else state.apply(baseVersion+1,value);
        preferences.saveAndFlush(state);
        if(recommendationJobs!=null) recommendationJobs.enqueue(owner);
        return new Snapshot(baseVersion+1,before.confirmed_preferences(),profile);
    }
    private List<Operation> decodeOperations(String content) {
        try { return json.readValue(content, new TypeReference<List<Operation>>() {}); }
        catch (JsonProcessingException e) { throw new IllegalStateException("stored_proposal_invalid"); }
    }
}
