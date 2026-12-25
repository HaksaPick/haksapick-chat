package com.haksapick.chat;

import com.haksapick.chat.ChatContract.*;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.stereotype.Service;

/** Chats never commit confirmed conditions: only stage provisional changes. */
@Service
public class ChatService {
    private static final Logger log = LoggerFactory.getLogger(ChatService.class);
    private final PreferenceService preferences;
    private final CoreInterpreter core;
    private final ChatAdmissionGuard admission;
    private ChatNoticeSearch noticeSearch;
    @org.springframework.beans.factory.annotation.Autowired(required=false)
    void setNoticeSearch(ChatNoticeSearch search) { this.noticeSearch=search; }

    public ChatService(PreferenceService preferences, CoreInterpreter core, ChatAdmissionGuard admission) {
        this.preferences = preferences;
        this.core = core;
        this.admission = admission;
    }

    public Reply send(String owner, Message message) {
        return send(owner, message, UUID.randomUUID().toString());
    }

    // traceId originates at the authenticated controller, not a client header.
    Reply send(String owner, Message message, String traceId) {
        long started = System.nanoTime();
        String stage = "request_validation";
        log.info("[Backend] trace_id={} stage=request_received status=ok", traceId);
        try {
            ChatValidation.validateTurnHistory(message.recent_history());
            stage = "admission";
            try (var permit = admission.acquire(owner)) {
                log.info("[Backend] trace_id={} stage=admission status=ok", traceId);
                stage = "interpret";
                Reply reply = interpret(owner, message, traceId);
                log.info("[Backend] trace_id={} stage=response status=ok http_status=200 decision={} duration_ms={}",
                        traceId, reply.decision(), elapsed(started));
                return reply;
            }
        } catch (ResponseStatusException ex) {
            log.warn("[Backend] trace_id={} stage={} status=error http_status={} duration_ms={}",
                    traceId, stage, ex.getStatusCode().value(), elapsed(started));
            throw ex;
        } catch (RuntimeException ex) {
            log.warn("[Backend] trace_id={} stage={} status=error http_status=500 duration_ms={}",
                    traceId, stage, elapsed(started));
            throw ex;
        }
    }

    private static long elapsed(long started) {
        return (System.nanoTime() - started) / 1_000_000;
    }

    private static boolean sameOperations(List<Operation> left, List<Operation> right) {
        if (left.size() != right.size()) return false;
        var remaining = new java.util.ArrayList<>(left);
        for (Operation op : right) if (!remaining.remove(op)) return false;
        return remaining.isEmpty();
    }

    private Reply interpret(String owner, Message message, String traceId) {
        List<String> recent=ChatSearchValidation.recent(message.recent_notice_ids());
        Snapshot before = preferences.read(owner);
        List<Turn> history = message.recent_history() == null ? List.of() : List.copyOf(message.recent_history());
        ProposalContext pending = preferences.activeProposal(owner, message.active_proposal_id(), before.preference_version());
        // The question is a browser conversation hint, not trusted authorization or persisted state.
        String question = message.unresolved_question();
        if (question != null && question.isBlank()) question = null;
        log.info("[Backend] trace_id={} stage=core_request status=start", traceId);
        CoreReply result = core.interpret(new CoreRequest(
                message.message(), before.preference_version(), before.confirmed_preferences(),
                history, pending, question, traceId, noticeSearch!=null,recent,java.time.LocalDate.now(java.time.ZoneId.of("Asia/Seoul")).toString(),before.academic_profile()),owner);
        log.info("[Backend] trace_id={} stage=core_response status=received", traceId);
        try {
            ChatValidation.validateCore(result, before);
        } catch (ResponseStatusException ex) {
            log.warn("[Backend] trace_id={} stage=core_validation status=error reason=invalid_core_output", traceId);
            throw ex;
        }
        log.info("[Backend] trace_id={} stage=core_validation status=ok decision={}", traceId, result.decision());
        ChatSearchValidation.plan(result.search_plan(),noticeSearch!=null,recent);
        if ("ask".equals(result.decision()) && result.search_plan()!=null)
            throw new ResponseStatusException(org.springframework.http.HttpStatus.BAD_GATEWAY,"invalid_core_search_plan");
        SearchResult search=result.search_plan()==null?null:noticeSearch.search(owner,result.search_plan(),recent);
        String answer=search==null?result.assistant_message():(search.synthetic()?"[가상 공지 검증 모드] ":"")+searchMessage(search,result.search_plan());
        if (!"propose".equals(result.decision())) {
            return new Reply(result.decision(), answer,
                    List.of(), result.clarification(), null, null,search,null);
        }
        // Defense at the staging boundary, even if a Core implementation omits its duplicate guard.
        if (pending != null && sameOperations(pending.operations(), result.proposed_changes())) {
            log.info("[Backend] trace_id={} stage=proposal_duplicate status=blocked", traceId);
            return new Reply("no_change", "같은 변경안이 이미 있어요. 기존 변경안을 확인하고 승인하거나 취소해 주세요.",
                    List.of(), null, null, null,search,null);
        }
        if (ConditionIdentity.introducesDuplicate(before, result.proposed_changes())) {
            log.info("[Backend] trace_id={} stage=confirmed_duplicate status=blocked", traceId);
            return new Reply("no_change", ConditionIdentity.GUIDANCE, List.of(), null, null, null,search,null);
        }
        String replaced=pending==null?null:pending.proposal_id();
        String proposalId = preferences.stageReplacing(owner,before.preference_version(),result.proposed_changes(),replaced);
        log.info("[Backend] trace_id={} stage=proposal_staged status=ok", traceId);
        return new Reply(result.decision(), search==null?answer:answer+"\n앞으로도 이런 소식을 받고 싶다면 아래 변경안을 확인하고 승인해 주세요.",
                result.proposed_changes(), null, proposalId, before.preference_version(),search,replaced);
    }

    private String searchMessage(SearchResult result,SearchPlan plan) {
        if ("not_linked".equals(result.status())) return "공지 검색에 필요한 계정 연결을 확인하지 못했어요. 계정을 연결해 주세요.";
        if ("no_sites".equals(result.status())) return "아직 수집 중인 게시판이 없어요. 잠시 후 다시 시도해 주세요.";
        if ("unavailable".equals(result.status())) return "추천 기록은 아직 볼 수 없어요. 공지 검색은 이용할 수 있어요.";
        if ("empty".equals(result.status())) return "current".equals(result.kind())
                ? "현재 관심 조건에 맞는 저장된 추천 공지가 아직 없어요." : "history".equals(result.kind())
                ? "이전에 추천한 공지 기록이 아직 없어요." : "refine".equals(result.kind())
                ? "앞서 찾은 공지에서 추가 조건에 맞는 후보를 찾지 못했어요. 조건을 바꾸거나 공지 원문을 확인해 주세요."
                : "수집한 공지 중 검색 조건에 맞는 공지를 찾지 못했어요."+ (result.limited()?" 일부 후보만 확인했을 수 있어요.":"")+" 다른 검색어나 기간으로 찾아보세요.";
        if ("current".equals(result.kind())) return "현재 관심 조건과 최신 원문에 맞는 저장된 추천이에요.";
        if ("history".equals(result.kind())) return "이전에 추천한 공지예요. 지금도 조건에 맞는지, 신청할 수 있는지는 원문을 확인해 주세요.";
        if ("reason".equals(result.kind())) return "현재 설정과 공지 버전에 대한 추천 기록이에요. 기록이 없는 경우도 함께 표시해요.";
        if (Boolean.TRUE.equals(plan.eligibility_check())) return "지원 자격을 확인할 후보 공지를 찾았어요. 원문에서 관련 근거를 표시하지만, 지원 가능 여부는 아직 확인이 필요해요.";
        String heading="details".equals(plan.mode())?"선택한 공지의 지원 자격, 신청 방법, 신청 기간 관련 원문을 정리했어요.":"수집한 공지에서 검색어와 일치하는 소식을 찾았어요.";
        return heading+(result.limited()?" 일부 결과만 보여드리고 있어요.":"")+" 신청할 수 있는지와 마감일은 원문에서 확인해 주세요.";
    }
}
