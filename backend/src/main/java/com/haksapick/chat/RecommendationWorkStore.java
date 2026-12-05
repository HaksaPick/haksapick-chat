package com.haksapick.chat;

import com.haksapick.chat.ChatContract.Snapshot;
import com.haksapick.chat.RecommendationHandoff.*;
import java.time.*;
import java.util.*;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Profile;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

/** PostgreSQL-only durable queue. Only persisted authenticated-user preferences identify recommendation recipients. */
@Service
@Profile("supabase")
class RecommendationWorkStore {
    private final JdbcTemplate db;
    private final NamedParameterJdbcTemplate named;
    @Value("${haksapick.recommendation.test-owner:}")
    private String testOwner="";

    boolean scoped() { return !testOwner.isEmpty(); }
    boolean acceptsOwner(String owner) { return !scoped() || testOwner.equals(owner); }

    record ProgressRow(boolean completed,boolean processing,String lastError,long processed,long failed,
                       int dailyAttempts,Instant updatedAt) {}

    @Transactional(readOnly=true)
    ProgressRow progress(String owner,long version,String revision) {
        var rows=db.query("""
            SELECT j.generation<=j.completed_generation AS completed,
                   j.lease_token IS NOT NULL AND j.lease_until>now() AS processing,j.last_error,
                   coalesce(r.processed,0) AS processed,coalesce(r.failed,0) AS failed,
                   coalesce((SELECT attempts FROM public.b_recommendation_daily_budget
                     WHERE day=(now() AT TIME ZONE 'Asia/Seoul')::date),0) AS daily_attempts,
                   greatest(j.last_checked_at,r.updated_at) AS updated_at
            FROM public.b_recommendation_job j
            LEFT JOIN LATERAL (
                SELECT count(*) AS processed,count(*) FILTER (WHERE bucket='analysis_error') AS failed,
                       max(evaluated_at) AS updated_at
                FROM public.b_recommendation_result
                WHERE owner_id=j.owner_id AND preference_version=? AND policy_revision=? AND origin='core'
            ) r ON true
            WHERE j.owner_id=?
            """,(rs,i)->new ProgressRow(rs.getBoolean("completed"),rs.getBoolean("processing"),rs.getString("last_error"),
                    rs.getLong("processed"),rs.getLong("failed"),rs.getInt("daily_attempts"),
                    rs.getTimestamp("updated_at")==null?null:rs.getTimestamp("updated_at").toInstant()),version,revision,owner);
        return rows.isEmpty()?null:rows.get(0);
    }
    RecommendationWorkStore(JdbcTemplate db) {
        this.db = db;
        this.named = new NamedParameterJdbcTemplate(db);
    }

    record Claim(String owner, long generation, String token, int attempts) {}
    record Delivery(String id, String owner, long noticeId, String resultId, String token, int attempts) {}

    private static final String UPSERT = """
        ON CONFLICT (owner_id) DO UPDATE SET
          generation=CASE WHEN b_recommendation_job.lease_token IS NOT NULL OR
             b_recommendation_job.generation=b_recommendation_job.completed_generation
             THEN b_recommendation_job.generation+1 ELSE b_recommendation_job.generation END,
          available_at=CASE WHEN b_recommendation_job.generation=b_recommendation_job.completed_generation
             THEN now() ELSE b_recommendation_job.available_at END,
          attempts=CASE WHEN b_recommendation_job.generation=b_recommendation_job.completed_generation
             THEN 0 ELSE b_recommendation_job.attempts END
        """;

    @Transactional
    boolean enqueue(String owner) {
        RecommendationResultStore.requireOwner(owner);
        return db.update("""
            INSERT INTO public.b_recommendation_job(owner_id)
            SELECT owner_id FROM public.b_user_preference WHERE owner_id=?
            """ + UPSERT, owner) > 0;
    }

    @Transactional
    int enqueueChanged(List<Long> ids) {
        if (ids == null || ids.isEmpty() || ids.size()>100 || ids.stream().anyMatch(v -> v==null || v<=0)
                || new HashSet<>(ids).size()!=ids.size()) throw RecommendationHandoff.invalidSource();
        return named.update("""
            INSERT INTO public.b_recommendation_job(owner_id)
            SELECT l.owner_id FROM public.b_user_preference l
            WHERE EXISTS (SELECT 1 FROM public.notices n JOIN public.sites s ON s.site_id=n.site_id AND s.is_active
                          WHERE n.notice_id IN (:ids))
            """ + UPSERT, Map.of("ids", ids));
    }

    /** Bounded periodic recovery: only owners not checked in the last six hours. */
    @Transactional
    int recover() {
        if (scoped()) return 0;
        return db.update("""
            INSERT INTO public.b_recommendation_job(owner_id)
            SELECT l.owner_id FROM public.b_user_preference l
            LEFT JOIN public.b_recommendation_job j ON j.owner_id=l.owner_id
            WHERE j.owner_id IS NULL OR (j.generation=j.completed_generation
                 AND j.last_checked_at < now()-interval '6 hours')
            ORDER BY j.last_checked_at NULLS FIRST,l.owner_id LIMIT 100
            """ + UPSERT);
    }

    @Transactional
    Optional<Claim> claim(int dailyLimit) {
        Integer used=db.queryForObject("""
            SELECT coalesce((SELECT attempts FROM public.b_recommendation_daily_budget
                WHERE day=(now() AT TIME ZONE 'Asia/Seoul')::date),0)
            """,Integer.class);
        if (used!=null && used>=dailyLimit) return Optional.empty();
        String token = UUID.randomUUID().toString();
        if (db.update("""
            UPDATE public.b_recommendation_worker_gate SET lease_token=?, lease_until=now()+interval '5 minutes'
            WHERE id=1 AND (lease_until IS NULL OR lease_until<=now())
            """, token)!=1) return Optional.empty();
        List<Claim> rows=db.query("""
            SELECT owner_id,generation,attempts FROM public.b_recommendation_job
            WHERE generation>completed_generation AND available_at<=now()
              AND (lease_until IS NULL OR lease_until<=now())
              AND (CAST(? AS text)='' OR owner_id=?)
            ORDER BY available_at,owner_id LIMIT 1 FOR UPDATE SKIP LOCKED
            """,(rs,i)->new Claim(rs.getString(1),rs.getLong(2),token,rs.getInt(3)),testOwner,testOwner);
        if (rows.isEmpty()) {
            releaseGate(token);
            return Optional.empty();
        }
        Claim c=rows.get(0);
        db.update("""
            UPDATE public.b_recommendation_job SET lease_token=?,lease_until=now()+interval '5 minutes'
            WHERE owner_id=?
            """,token,c.owner());
        return Optional.of(c);
    }

    /** Durable attempt cap across process restarts. Reserve before paid inference, not refunded. */
    @Transactional
    boolean reserve(Claim c, int maximum) {
        assertLease(c);
        return db.update("""
            INSERT INTO public.b_recommendation_daily_budget(day,attempts)
            VALUES ((now() AT TIME ZONE 'Asia/Seoul')::date,1)
            ON CONFLICT(day) DO UPDATE SET attempts=b_recommendation_daily_budget.attempts+1
            WHERE b_recommendation_daily_budget.attempts < ?
            """, maximum)==1;
    }

    private static final RowMapper<NoticeRow> NOTICE=(rs,i)->new NoticeRow(rs.getLong("notice_id"),
            rs.getString("site_id"),rs.getString("title"),rs.getString("body"),rs.getString("url"),
            rs.getString("posted_at"),rs.getString("content_hash"));

    /** The database JOIN is the scope check. Input notice IDs are never an authorization grant. */
    @Transactional(readOnly=true)
    List<NoticeRow> pending(String owner, long version, String revision, int days, boolean deferLexicalMisses) {
        // Group before the page limit. A verified current result on any active
        // equivalent source satisfies the group; errors retain the one-hour retry.
        return db.query("""
            WITH source_rows AS MATERIALIZED (
                SELECT n.notice_id,n.site_id,n.title,n.body,n.url,n.posted_at,n.content_hash,
                       %s AS crosspost_key
                FROM public.notices n JOIN public.sites s ON s.site_id=n.site_id AND s.is_active
                WHERE (n.posted_at >= (now() AT TIME ZONE 'Asia/Seoul')::date-?
                  OR n.updated_at >= now()-(? * interval '1 day'))
                  AND length(trim(n.title))>0 AND length(n.title)<=500
                  AND length(trim(n.body))>0 AND length(n.body)<=30000
                  AND length(n.url)<=2000 AND n.url ~ '^https?://[^/[:space:]]+'
                  AND n.content_hash=encode(sha256(convert_to(n.title||chr(10)||n.body,'UTF8')),'hex')
            ), owner_scope AS MATERIALIZED (
                SELECT owner_id,conditions_json FROM public.b_user_preference WHERE owner_id=?
            ), interest_terms AS MATERIALIZED (
                SELECT DISTINCT word AS term
                FROM owner_scope l
                CROSS JOIN LATERAL jsonb_array_elements(CASE
                  WHEN jsonb_typeof(l.conditions_json::jsonb)='array' THEN l.conditions_json::jsonb
                  ELSE l.conditions_json::jsonb->'conditions' END) c
                CROSS JOIN LATERAL regexp_split_to_table(lower(c->>'text'),'[^a-z0-9가-힣]+') word
                WHERE c->>'scope'='notices' AND c->>'polarity'='include' AND length(word)>=2
                  AND word NOT IN ('관련','모집','공지','또는','대한','알려줘','찾아줘','주세요')
                ORDER BY word LIMIT 64
            ), evaluated_keys AS MATERIALIZED (
                    SELECT DISTINCT done.crosspost_key FROM public.b_recommendation_result r
                    JOIN owner_scope l ON r.owner_id=l.owner_id
                    JOIN source_rows done ON r.notice_id=done.notice_id::text
                     AND r.notice_version=done.content_hash AND r.site_id=done.site_id
                     AND r.posted_at=done.posted_at::text
                     AND r.content_sha256=encode(sha256(convert_to(
                        array_to_json(ARRAY[done.title,done.body,done.url])::text,'UTF8')),'hex')
                    WHERE r.owner_id=l.owner_id AND r.preference_version=?
                      AND r.policy_revision=? AND r.origin='core'
                      AND (r.bucket<>'analysis_error' OR r.evaluated_at>now()-interval '1 hour')
            ), deferred_keys AS MATERIALIZED (
                    SELECT DISTINCT done.crosspost_key FROM public.b_recommendation_deferred d
                    JOIN owner_scope l ON d.owner_id=l.owner_id
                    JOIN source_rows done ON d.notice_id=done.notice_id::text
                     AND d.notice_version=done.content_hash AND d.site_id=done.site_id
                     AND d.posted_at=done.posted_at::text
                     AND d.content_sha256=encode(sha256(convert_to(
                        array_to_json(ARRAY[done.title,done.body,done.url])::text,'UTF8')),'hex')
                    WHERE ? AND d.owner_id=l.owner_id AND d.preference_version=? AND d.policy_revision=?
                      AND d.not_before>now()
            ), representatives AS (
                SELECT DISTINCT ON (n.crosspost_key) n.*
                FROM owner_scope l CROSS JOIN source_rows n
                WHERE NOT EXISTS (SELECT 1 FROM evaluated_keys done WHERE done.crosspost_key=n.crosspost_key)
                  AND NOT EXISTS (SELECT 1 FROM deferred_keys done WHERE done.crosspost_key=n.crosspost_key)
                ORDER BY n.crosspost_key,length(n.body) DESC,n.notice_id DESC
            )
            SELECT notice_id,site_id,title,body,url,posted_at::text,content_hash
            FROM representatives n
            ORDER BY coalesce((SELECT sum(CASE WHEN strpos(lower(n.title),t.term)>0 THEN 3
                WHEN strpos(lower(n.body),t.term)>0 THEN 1 ELSE 0 END) FROM interest_terms t),0) DESC,
                posted_at DESC,notice_id DESC LIMIT 30
            """.formatted(RecommendationCrosspost.key("n")),(rs,i)-> {
                try { return NOTICE.mapRow(rs,i); }
                catch (ResponseStatusException ex) { return null; }
            }, days,days,owner,version,revision,deferLexicalMisses,version,revision).stream().filter(Objects::nonNull).toList();
    }

    /**
     * Optional lexical-miss deferral, never a negative recommendation. Once the
     * six-hour hold expires the same source/preference/policy snapshot is eligible
     * again and cannot be deferred a second time.
     */
    @Transactional
    List<NoticeRow> deferLexicalMisses(Claim claim,Snapshot snapshot,List<NoticeRow> rows,String revision) {
        assertLease(claim);
        List<NoticeRow> due=new ArrayList<>();
        for (NoticeRow row:rows) {
            String resultId=RecommendationRecord.key(claim.owner(),snapshot.preference_version(),row);
            String id=RecommendationHandoff.hash(RecommendationHandoff.jsonArray(resultId,revision));
            int inserted=db.update("""
                INSERT INTO public.b_recommendation_deferred
                    (id,owner_id,notice_id,notice_version,content_sha256,site_id,posted_at,
                     preference_version,policy_revision,not_before,reason)
                VALUES (?,?,?,?,?,?,?,?,?,now()+interval '6 hours','lexical_no_hit')
                ON CONFLICT(id) DO NOTHING
                """,id,claim.owner(),row.id(),row.content_hash(),row.digest(),row.site_id(),
                row.posted_at(),snapshot.preference_version(),revision);
            if (inserted==0 && Boolean.TRUE.equals(db.queryForObject("""
                SELECT not_before<=now() FROM public.b_recommendation_deferred WHERE id=?
                """,Boolean.class,id))) due.add(row);
        }
        return List.copyOf(due);
    }

    @Transactional(readOnly=true)
    Optional<NoticeRow> current(String owner,long noticeId) {
        return db.query("""
            SELECT n.notice_id,n.site_id,n.title,n.body,n.url,n.posted_at::text,n.content_hash
            FROM public.b_user_preference l
            JOIN public.sites s ON s.is_active
            JOIN public.notices n ON n.site_id=s.site_id
            WHERE l.owner_id=? AND n.notice_id=?
            """,(rs,i)-> {
                try { return NOTICE.mapRow(rs,i); }
                catch (ResponseStatusException ex) { return null; }
            },owner,noticeId).stream().filter(Objects::nonNull).findFirst();
    }

    // Same ownership/source scope for count, page and exact-ID lookup. Lists group crossposts;
    // exact lookup keeps previously displayed links and feedback accessible.
    private static final String DISPLAY_FROM = """
            FROM public.b_recommendation_result r
            JOIN public.b_user_preference p ON p.owner_id=r.owner_id AND p.state_version=r.preference_version
            JOIN public.b_user_preference l ON l.owner_id=r.owner_id
            JOIN public.sites s ON s.site_id=r.site_id AND s.is_active
            JOIN public.notices n ON n.notice_id::text=r.notice_id AND n.site_id=r.site_id
               AND n.content_hash=r.notice_version AND n.posted_at::text=r.posted_at
            WHERE r.owner_id=? AND r.origin='core' AND r.policy_revision=?
              AND r.bucket IN ('recommend','review','ineligible','past')
              AND (r.bucket<>'recommend' OR NOT EXISTS (
                SELECT 1 FROM public.b_recommendation_history h
                WHERE h.result_id=r.id AND h.evaluated_at=r.evaluated_at
                  AND h.decision_details_json IS NOT NULL
                  AND EXISTS (SELECT 1 FROM jsonb_array_elements(
                    CASE WHEN jsonb_typeof(p.conditions_json::jsonb)='array' THEN p.conditions_json::jsonb
                      ELSE p.conditions_json::jsonb->'conditions' END) c
                    WHERE c->>'scope'='notices' AND c->>'polarity'='include')
                  AND NOT EXISTS (
                    SELECT 1 FROM jsonb_array_elements(h.decision_details_json::jsonb->'condition_matches') m
                    JOIN jsonb_array_elements(CASE WHEN jsonb_typeof(p.conditions_json::jsonb)='array'
                      THEN p.conditions_json::jsonb ELSE p.conditions_json::jsonb->'conditions' END) c
                    ON c->>'condition_id'=m->>'condition_id'
                    WHERE c->>'scope'='notices' AND c->>'polarity'='include' AND m->>'match'='matched'
                  )
              ))
              AND r.content_sha256=encode(sha256(convert_to(
                 array_to_json(ARRAY[n.title,n.body,n.url])::text,'UTF8')),'hex')
            """;
    private static final String DISPLAY_SELECT = """
            SELECT r.notice_id,n.title,s.category,s.name AS department,n.posted_at::text AS posted_at,
                   n.url AS source_url,r.reason,
                   r.notice_version,r.evaluated_at,r.bucket,r.reason_codes,r.deadline_kind,r.deadline_date,r.deadline_time
            """;
    private RecommendationCard displayCard(java.sql.ResultSet row, Instant now) throws java.sql.SQLException {
        String storedBucket = row.getString("bucket");
        String bucket = storedBucket;
        String originalBucket = null;
        String reason = row.getString("reason");
        String deadlineDate = row.getString("deadline_date");
        String deadlineStatus = RecommendationHandoff.deadlineStatus(
                row.getString("deadline_kind"), deadlineDate, row.getString("deadline_time"), now);
        if ("past".equals(deadlineStatus) && !"past".equals(storedBucket)) {
            originalBucket = storedBucket;
            bucket = "past";
        } else if ("recommend".equals(storedBucket) && "unknown".equals(deadlineStatus)) {
            bucket = "review";
        }
        List<String> checkItems = new ArrayList<>();
        for (String reasonCode : row.getString("reason_codes").split(",")) {
            switch (reasonCode) {
                case "eligibility_unknown" -> checkItems.add("지원 자격을 원문에서 확인해 주세요.");
                case "eligibility_unmet" -> checkItems.add("지원 자격 미충족 판단. " + reason);
                case "deadline_unknown" -> checkItems.add("신청 마감일 또는 시각을 확인해 주세요.");
                case "condition_conflict", "condition_uncertain" -> checkItems.add("관심 조건을 추가 확인해 주세요.");
                case "relevance_unknown", "relevance_low" -> checkItems.add("관심 조건과 관련성이 불명확합니다.");
                default -> {}
            }
        }
        if ("review".equals(bucket) && "unknown".equals(deadlineStatus)
                && !checkItems.contains("신청 마감일 또는 시각을 확인해 주세요."))
            checkItems.add("신청 마감일 또는 시각을 확인해 주세요.");
        if ("past".equals(bucket)) reason = "신청 기한이 지났습니다. " + reason;
        if ("review".equals(bucket) && "recommend".equals(storedBucket)) reason = "마감 시각 확인이 필요합니다.";
        return new RecommendationCard(
                row.getString("notice_id"), row.getString("title"), row.getString("category"),
                row.getString("department"), row.getString("posted_at"), row.getString("source_url"),
                reason, List.of(), row.getString("notice_version"), row.getTimestamp("evaluated_at").toInstant(),
                bucket, List.copyOf(checkItems), deadlineDate, originalBucket);
    }

    @Transactional(readOnly=true)
    List<RecommendationCard> cards(String owner,String revision,int limit,int offset) {
        Instant now=Instant.now();
        return db.query("SELECT * FROM ("+DISPLAY_SELECT+
                ",row_number() OVER (PARTITION BY "+RecommendationCrosspost.key("n")+
                " ORDER BY length(n.body) DESC,n.notice_id DESC) AS crosspost_rank "+DISPLAY_FROM+
                ") grouped WHERE crosspost_rank=1 ORDER BY posted_at DESC,notice_id::bigint DESC LIMIT ? OFFSET ?",
                (rs,i)->displayCard(rs,now),owner,revision,limit,offset);
    }

    @Transactional(readOnly=true)
    long cardCount(String owner,String revision) {
        return db.queryForObject("SELECT count(DISTINCT "+RecommendationCrosspost.key("n")+") "+DISPLAY_FROM,
                Long.class,owner,revision);
    }

    @Transactional(readOnly=true)
    Optional<RecommendationCard> card(String owner,String revision,long noticeId) {
        Instant now=Instant.now();
        return db.query(DISPLAY_SELECT+DISPLAY_FROM+" AND n.notice_id=?",
                (rs,i)->displayCard(rs,now),owner,revision,noticeId).stream().findFirst();
    }

    /** A currently visible or previously recommended notice can be resolved even after the latter leaves the current list.
     * No arbitrary owner/ID enumeration or inactive sources. Return current source version explicitly.
     */
    @Transactional(readOnly=true)
    Optional<NoticeDetails> noticeDetails(String owner,String revision,long noticeId) {
        return db.query("""
            SELECT n.notice_id,n.site_id,n.title,n.body,n.url,n.posted_at::text,n.content_hash,s.category,s.name
            FROM public.b_user_preference l
            JOIN public.sites s ON s.is_active
            JOIN public.notices n ON n.site_id=s.site_id
            WHERE l.owner_id=? AND n.notice_id=?
              AND (EXISTS (SELECT 1 FROM public.b_recommendation_history h WHERE h.owner_id=l.owner_id
                    AND h.notice_id=n.notice_id::text AND h.origin='core' AND h.bucket='recommend')
                   OR EXISTS (SELECT 1
            """+DISPLAY_FROM+" AND n.notice_id=?))",(rs,i)->{
                try {
                    NoticeRow row=NOTICE.mapRow(rs,i);
                    return new NoticeDetails(row.id(),row.title(),row.body(),rs.getString("category"),
                        rs.getString("name"),row.posted_at(),row.url(),row.content_hash());
                } catch(ResponseStatusException ex) {return null;}
            },owner,noticeId,owner,revision,noticeId).stream().filter(Objects::nonNull).findFirst();
    }

    private void assertLease(Claim claim) {
        List<Integer> gate=db.query("""
            SELECT id FROM public.b_recommendation_worker_gate
            WHERE id=1 AND lease_token=? AND lease_until>clock_timestamp() FOR UPDATE
            """,(rs,i)->rs.getInt(1),claim.token());
        List<String> valid=gate.isEmpty()?List.of():db.query("""
            SELECT owner_id FROM public.b_recommendation_job
            WHERE owner_id=? AND lease_token=? AND lease_until>clock_timestamp() FOR UPDATE
            """,(rs,i)->rs.getString(1),claim.owner(),claim.token());
        if (valid.size()!=1) throw new ResponseStatusException(HttpStatus.CONFLICT,"recommendation_lease_lost");
    }

    /** Runs inside result/history/outbox transaction. Do not hold a DB transaction during LLM call. */
    @Transactional
    void checkClaim(Claim claim, Snapshot snapshot,List<NoticeRow> rows) {
        // Serialize with a preference approval, not with the remote model call.
        // Lock preference before queue rows: approval takes these locks in the same order.
        List<Long> version=db.query("SELECT state_version FROM public.b_user_preference WHERE owner_id=? FOR SHARE",
                (rs,i)->rs.getLong(1),claim.owner());
        if (version.size()!=1 || version.get(0)!=snapshot.preference_version())
            throw new ResponseStatusException(HttpStatus.CONFLICT,"recommendation_preferences_changed");
        assertLease(claim);
        for (NoticeRow row:rows) if (!current(claim.owner(),row.notice_id()).filter(row::equals).isPresent())
            throw new ResponseStatusException(HttpStatus.CONFLICT,"recommendation_source_changed");
    }

    @Transactional
    void stageNotifications(String owner,Snapshot snapshot,List<Item> items,String revision) {
        for (Item item:items) {
            if (!item.visibleAt(Instant.now())) continue;
            NoticeRow row=item.source();
            String resultId=RecommendationRecord.key(owner,snapshot.preference_version(),row);
            String id=RecommendationHandoff.hash(RecommendationHandoff.jsonArray(resultId,revision));
            // Only a persisted, current recommendation can create an outbox entry.
            db.update("""
                INSERT INTO public.b_recommendation_outbox(id,owner_id,notice_id,result_id)
                SELECT ?,r.owner_id,r.notice_id::bigint,r.id FROM public.b_recommendation_result r
                JOIN public.notices n ON n.notice_id::text=r.notice_id AND n.content_hash=r.notice_version
                WHERE r.id=? AND r.bucket='recommend' AND r.origin='core' AND r.policy_revision=?
                  AND NOT EXISTS (
                    SELECT 1 FROM public.b_recommendation_outbox o
                    JOIN public.b_recommendation_result prior ON prior.id=o.result_id
                    JOIN public.notices old ON old.notice_id::text=prior.notice_id
                     AND old.content_hash=prior.notice_version AND old.posted_at::text=prior.posted_at
                     AND prior.content_sha256=encode(sha256(convert_to(
                       array_to_json(ARRAY[old.title,old.body,old.url])::text,'UTF8')),'hex')
                    WHERE o.owner_id=r.owner_id AND o.state='sent' AND %s=%s
                  )
                ON CONFLICT(id) DO NOTHING
                """.formatted(RecommendationCrosspost.key("old"),RecommendationCrosspost.key("n")),id,resultId,revision);
        }
    }

    @Transactional
    void finish(Claim c,boolean more,String error,long delaySeconds) {
        // Lock gate before job, in the same order as claim/checkClaim.
        db.query("SELECT id FROM public.b_recommendation_worker_gate WHERE id=1 AND lease_token=? FOR UPDATE",
                (rs,i)->rs.getInt(1),c.token());
        // New requests arriving while running have a higher generation and are not lost.
        db.update("""
            UPDATE public.b_recommendation_job SET
              completed_generation=CASE WHEN ? THEN completed_generation ELSE ? END,
              available_at=now()+(? * interval '1 second'),
              last_checked_at=now(), last_error=?,
              attempts=CASE WHEN CAST(? AS varchar) IS NULL THEN 0 ELSE least(attempts+1,1000) END,
              lease_token=NULL,lease_until=NULL
            WHERE owner_id=? AND lease_token=?
            """,more,c.generation(),delaySeconds,error,error,c.owner(),c.token());
        releaseGate(c.token());
    }
    private void releaseGate(String token) {
        db.update("UPDATE public.b_recommendation_worker_gate SET lease_token=NULL,lease_until=NULL WHERE id=1 AND lease_token=?",token);
    }

    @Transactional
    Optional<Delivery> claimDelivery() {
        String token=UUID.randomUUID().toString();
        List<Delivery> rows=db.query("""
            SELECT id,owner_id,notice_id,result_id,attempts FROM public.b_recommendation_outbox
            WHERE state='pending' AND available_at<=now() AND (lease_until IS NULL OR lease_until<=now())
              AND (CAST(? AS text)='' OR owner_id=?)
            ORDER BY available_at,id LIMIT 1 FOR UPDATE SKIP LOCKED
            """,(rs,i)->new Delivery(rs.getString(1),rs.getString(2),rs.getLong(3),rs.getString(4),token,rs.getInt(5)),testOwner,testOwner);
        if (rows.isEmpty()) return Optional.empty();
        Delivery d=rows.get(0);
        db.update("UPDATE public.b_recommendation_outbox SET lease_token=?,lease_until=now()+interval '1 minute' WHERE id=?",token,d.id());
        return Optional.of(d);
    }

    @Transactional
    void finishDelivery(Delivery d,String state,String error,long delaySeconds) {
        db.update("""
            UPDATE public.b_recommendation_outbox SET state=?,last_error=?,attempts=attempts+1,
              available_at=now()+(? * interval '1 second'),lease_token=NULL,lease_until=NULL
            WHERE id=? AND lease_token=?
            """,state,error,delaySeconds,d.id(),d.token());
    }
}
