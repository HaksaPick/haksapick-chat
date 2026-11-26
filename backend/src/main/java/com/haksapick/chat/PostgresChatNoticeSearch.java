package com.haksapick.chat;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.haksapick.chat.ChatContract.*;
import com.haksapick.chat.RecommendationHandoff.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Profile;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

/** No model-generated SQL, no writes, no access outside verified owner-selected active boards. */
@Service
@Profile("supabase")
@ConditionalOnProperty(name="haksapick.chat.notice-search-enabled",havingValue="true")
class PostgresChatNoticeSearch implements ChatNoticeSearch {
    private final NamedParameterJdbcTemplate db;
    private final RecommendationCoreClient core;
    private final ObjectMapper json;
    private final int days;
    PostgresChatNoticeSearch(NamedParameterJdbcTemplate db,RecommendationCoreClient core,ObjectMapper json,
            @Value("${haksapick.chat.search-lookback-days:90}") int days) {
        if (days<7 || days>365) throw new IllegalArgumentException("invalid_chat_search_window");
        this.db=db; this.core=core; this.json=json; this.days=days;
    }

    @Override public SearchResult search(String owner,SearchPlan plan,List<String> recentIds) {
        RecommendationIntegrationService.requireOwner(owner);
        ChatSearchValidation.plan(plan,true,recentIds);
        var args=new HashMap<String,Object>();
        args.put("owner",owner); args.put("days",days);
        Boolean linked=db.queryForObject("SELECT EXISTS(SELECT 1 FROM public.b_recommendation_owner_link WHERE owner_id=:owner)",args,Boolean.class);
        if (!Boolean.TRUE.equals(linked)) return new SearchResult("not_linked",List.of(),false);
        Boolean sites=db.queryForObject("""
            SELECT EXISTS(SELECT 1 FROM public.b_recommendation_owner_link l
              JOIN public.user_sites u ON u.user_id=l.a_user_id
              JOIN public.sites s ON s.site_id=u.site_id AND s.is_active WHERE l.owner_id=:owner)
            """,args,Boolean.class);
        if (!Boolean.TRUE.equals(sites)) return new SearchResult("no_sites",List.of(),false);
        StringBuilder sql=new StringBuilder("""
            SELECT n.notice_id,n.site_id,n.title,n.body,n.url,n.posted_at::text,n.content_hash
            FROM public.b_recommendation_owner_link l
            JOIN public.user_sites u ON u.user_id=l.a_user_id
            JOIN public.sites s ON s.site_id=u.site_id AND s.is_active
            JOIN public.notices n ON n.site_id=u.site_id
            WHERE l.owner_id=:owner AND length(trim(n.title))>0 AND length(n.title)<=500
              AND length(trim(n.body))>0 AND length(n.body)<=30000 AND length(n.url)<=2000
              AND n.content_hash=encode(sha256(convert_to(n.title||chr(10)||n.body,'UTF8')),'hex')
            """);
        if ("search".equals(plan.mode())) {
            sql.append(" AND (n.posted_at >= (now() AT TIME ZONE 'Asia/Seoul')::date-:days OR n.updated_at >= now()-(:days * interval '1 day'))");
        } else {
            args.put("ids",ChatSearchValidation.referenceIds(plan,recentIds).stream().map(Long::parseLong).toList());
            sql.append(" AND n.notice_id IN (:ids)");
        }
        if (!"details".equals(plan.mode())) {
            List<String> groups=new ArrayList<>();
            int index=0;
            for (List<String> group:plan.groups()) {
                List<String> terms=new ArrayList<>();
                for (String raw:group) {
                    String name="term"+index++;
                    // strpos is literal: %, _, quotes are never SQL patterns or executable text.
                    args.put(name,raw.strip().toLowerCase(Locale.ROOT));
                    terms.add("(strpos(lower(n.title||chr(10)||n.body),:"+name+")>0)");
                }
                groups.add("("+String.join(" AND ",terms)+")");
            }
            sql.append(" AND (").append(String.join(" OR ",groups)).append(")");
        }
        sql.append(" ORDER BY n.posted_at DESC,n.notice_id DESC LIMIT 31");
        List<NoticeRow> rows=db.query(sql.toString(),args,(rs,i)-> {
            try {
                return new NoticeRow(rs.getLong(1),rs.getString(2),rs.getString(3),rs.getString(4),
                        rs.getString(5),rs.getString(6),rs.getString(7));
            } catch (ResponseStatusException ex) { return null; }
        });
        boolean limited=rows.size()>30 || rows.stream().anyMatch(Objects::isNull);
        rows=rows.stream().filter(Objects::nonNull).limit(30).toList();
        if (rows.isEmpty()) return new SearchResult("empty",List.of(),limited);
        if (!"details".equals(plan.mode())) {
            // The literal AND/OR gate preserves qualifiers; the existing BM25+related-word
            // rank orders matching candidates, never widens scope. No paid ranking call.
            var conditions=new ArrayList<Condition>();
            int i=0;
            for (List<String> group:plan.groups()) for(String term:group)
                conditions.add(new Condition("q"+i++,"notices","include","preferred",term));
            Confirmed prefs=new Confirmed(List.copyOf(conditions));
            List<NoticeRow> page=new ArrayList<>();
            for (NoticeRow row:rows) {
                page.add(row);
                try {
                    if (json.writeValueAsBytes(request(prefs,page)).length>120*1024) {
                        page.remove(page.size()-1);
                        break;
                    }
                } catch (com.fasterxml.jackson.core.JsonProcessingException ex) {
                    throw new IllegalStateException("chat_search_encode_failed");
                }
            }
            limited=limited || page.size()<rows.size();
            if (!page.isEmpty()) {
                RankRequest rank=request(prefs,page);
                rows=RecommendationHandoff.ranked(rank,core.rank(rank));
            } else return new SearchResult("empty",List.of(),true);
        }
        int cap="details".equals(plan.mode())?3:5;
        limited=limited || rows.size()>cap;
        List<String> focus=plan.groups().stream().flatMap(Collection::stream).toList();
        List<NoticeHit> hits=rows.stream().limit(cap).map(r->new NoticeHit(r.id(),r.title(),r.site_id(),
                r.posted_at(),r.url(),excerpt(r.body(),focus,"details".equals(plan.mode())?900:240))).toList();
        return new SearchResult("found",hits,limited);
    }
    private RankRequest request(Confirmed prefs,List<NoticeRow> page) {
        return new RankRequest(prefs,page.stream().map(NoticeRow::site_id).distinct().toList(),List.copyOf(page));
    }
    static String excerpt(String body,List<String> terms,int limit) {
        String normalized=body.toLowerCase(Locale.ROOT);
        int match=terms.stream().map(t->normalized.indexOf(t.strip().toLowerCase(Locale.ROOT)))
                .filter(i->i>=0).min(Integer::compareTo).orElse(0);
        int start=Math.max(0,Math.min(body.length(),match)-60);
        if(start>0 && Character.isLowSurrogate(body.charAt(start))) start--;
        int end=Math.min(body.length(),start+limit);
        if(end<body.length() && Character.isHighSurrogate(body.charAt(end-1))) end--;
        return (start>0?"…":"")+body.substring(start,end).strip()+(end<body.length()?"…":"");
    }
}
