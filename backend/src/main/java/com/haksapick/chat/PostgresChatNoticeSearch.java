package com.haksapick.chat;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.haksapick.chat.ChatContract.*;
import com.haksapick.chat.RecommendationHandoff.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Profile;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

/** No model-generated SQL, no writes, only verified owner and all active public source boards. */
@Service
@Profile("supabase")
@ConditionalOnProperty(name="haksapick.chat.notice-search-enabled",havingValue="true")
class PostgresChatNoticeSearch implements ChatNoticeSearch {
    private final NamedParameterJdbcTemplate db;
    private final RecommendationCoreClient core;
    private final ObjectMapper json;
    private final int days;
    private final RecommendationResultStore results;
    private final PreferenceService preferences;
    private final ObjectProvider<RecommendationIntegrationService> integration;
    PostgresChatNoticeSearch(NamedParameterJdbcTemplate db,RecommendationCoreClient core,ObjectMapper json,
            RecommendationResultStore results,PreferenceService preferences,ObjectProvider<RecommendationIntegrationService> integration,
            @Value("${haksapick.chat.search-lookback-days:90}") int days) {
        if (days<7 || days>365) throw new IllegalArgumentException("invalid_chat_search_window");
        this.db=db; this.core=core; this.json=json; this.days=days; this.results=results; this.preferences=preferences; this.integration=integration;
    }

    @Override public SearchResult search(String owner,SearchPlan plan,List<String> recentIds) {
        RecommendationIntegrationService.requireOwner(owner);
        ChatSearchValidation.plan(plan,true,recentIds);
        if ("history".equals(plan.mode())) return savedHistory(owner);
        var args=new HashMap<String,Object>();
        args.put("owner",owner); args.put("days",days);
        Boolean sites=db.queryForObject("""
            SELECT EXISTS(SELECT 1 FROM public.sites s WHERE s.is_active)
            """,args,Boolean.class);
        if (!Boolean.TRUE.equals(sites)) return new SearchResult("no_sites",List.of(),false,plan.mode());
        if ("current".equals(plan.mode())) return savedCurrent(owner);
        StringBuilder sql=new StringBuilder("""
            SELECT n.notice_id,n.site_id,n.title,n.body,n.url,n.posted_at::text,n.content_hash,s.name
            FROM public.sites s
            JOIN public.notices n ON n.site_id=s.site_id
            WHERE s.is_active AND length(trim(n.title))>0 AND length(n.title)<=500
              AND length(trim(n.body))>0 AND length(n.body)<=30000 AND length(n.url)<=2000
              AND n.url ~ '^https?://[^/[:space:]]+' AND n.posted_at IS NOT NULL
              AND n.content_hash=encode(sha256(convert_to(n.title||chr(10)||n.body,'UTF8')),'hex')
            """);
        if ("search".equals(plan.mode())) {
            if (plan.posted_from()==null && plan.posted_to()==null)
                sql.append(" AND n.posted_at >= (now() AT TIME ZONE 'Asia/Seoul')::date - :days");
            // Explicit posting-date filters override the default lookback; never substitute deadline dates.
            // Reject unbounded historical scans: the DB scope is all active public notice sources.
            if (plan.posted_from()==null && plan.posted_to()!=null) {
                args.put("postedFrom",java.sql.Date.valueOf(java.time.LocalDate.parse(plan.posted_to()).minusDays(365)));
                sql.append(" AND n.posted_at >= :postedFrom");
            }
        } else {
            args.put("ids",ChatSearchValidation.referenceIds(plan,recentIds).stream().map(Long::parseLong).toList());
            sql.append(" AND n.notice_id IN (:ids)");
        }
        if (plan.posted_from()!=null) {args.put("fromDate",java.sql.Date.valueOf(plan.posted_from()));sql.append(" AND n.posted_at >= :fromDate");}
        if (plan.posted_to()!=null) {args.put("toDate",java.sql.Date.valueOf(plan.posted_to()));sql.append(" AND n.posted_at <= :toDate");}
        if (plan.site_name()!=null) {
            var names=NoticeSearchPresentation.boardNames(plan.site_name());
            var sourceFilters=new ArrayList<String>();
            for(int i=0;i<names.size();i++) {
                String key="siteName"+i;
                args.put(key,names.get(i));
                sourceFilters.add("strpos(lower(regexp_replace(s.name, '[[:space:]]+', '', 'g')),:"+key+")>0");
            }
            sql.append(" AND (").append(String.join(" OR ",sourceFilters)).append(")");
        }
        List<String> titleGroups=new ArrayList<>();
        if (Set.of("search","refine").contains(plan.mode()) && !plan.groups().isEmpty()) {
            List<String> groups=new ArrayList<>();
            int index=0;
            for (List<String> group:plan.groups()) {
                List<String> terms=new ArrayList<>(),titleTerms=new ArrayList<>();
                for (String raw:group) {
                    String name="term"+index++;
                    // strpos is literal: %, _, quotes are never SQL patterns or executable text.
                    args.put(name,raw.strip().toLowerCase(Locale.ROOT));
                    terms.add("(strpos(lower(n.title||chr(10)||n.body),:"+name+")>0)");
                    titleTerms.add("(strpos(lower(n.title),:"+name+")>0)");
                }
                groups.add("("+String.join(" AND ",terms)+")");
                titleGroups.add("("+String.join(" AND ",titleTerms)+")");
            }
            sql.append(" AND (").append(String.join(" OR ",groups)).append(")");
        }
        sql.append(" ORDER BY ");
        if (!titleGroups.isEmpty()) sql.append("CASE WHEN (").append(String.join(" OR ",titleGroups)).append(") THEN 0 ELSE 1 END,");
        boolean listMode=Set.of("search","refine").contains(plan.mode());
        sql.append("n.posted_at DESC,n.notice_id DESC LIMIT ").append(listMode?61:31);
        Map<String,String> sourceNames=new HashMap<>();
        List<NoticeRow> rows=db.query(sql.toString(),args,(rs,i)-> {
            try {
                var row=new NoticeRow(rs.getLong(1),rs.getString(2),rs.getString(3),rs.getString(4),
                        rs.getString(5),rs.getString(6),rs.getString(7));
                sourceNames.put(row.id(),NoticeSearchPresentation.sourceName(rs.getString(8),row.site_id()));
                return row;
            } catch (ResponseStatusException ex) { return null; }
        });
        boolean limited=rows.size()>(listMode?60:30) || rows.stream().anyMatch(Objects::isNull)
                || ("search".equals(plan.mode()) && plan.posted_from()==null && plan.posted_to()!=null);
        rows=rows.stream().filter(Objects::nonNull).limit(listMode?60:30).toList();
        // Require substantive title/domain evidence for obvious incidental matches.
        if (listMode && !plan.groups().isEmpty()) rows=rows.stream()
            .filter(row->NoticeSearchPresentation.relevant(row,plan.groups())).toList();
        AcademicProfile profile=Boolean.TRUE.equals(plan.eligibility_check())?preferences.read(owner).academic_profile():null;
        if(profile!=null) rows=rows.stream().filter(row->!NoticeSearchPresentation.explicitDepartmentMismatch(row,profile)).toList();
        // Group only in the result list. Exact references and persisted source rows are unchanged.
        var grouped=listMode?NoticeSearchPresentation.group(rows):new NoticeSearchPresentation.Grouped(rows,Map.of());
        limited=limited || grouped.rows().size()>30;
        rows=grouped.rows().stream().limit(30).toList();
        if (rows.isEmpty()) return new SearchResult("empty",List.of(),limited,plan.mode());
        if ("reason".equals(plan.mode())) return savedReasons(owner,rows,limited);
        if (Set.of("search","refine").contains(plan.mode()) && !plan.groups().isEmpty()) {
            // The literal AND/OR gate preserves qualifiers; the existing BM25+related-word
            // rank orders matching candidates, never widens scope. No paid ranking call.
            var conditions=new ArrayList<Condition>();
            int i=0;
            for (List<String> group:plan.groups())
                conditions.add(new Condition("q"+i++,"notices","include","preferred",String.join(" ",group)));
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
                // Keep full title-group matches ahead of incidental body mentions.
                // Latest posting date first; stable sorting preserves BM25 order within each date and tier.
                rows=rows.stream().sorted(Comparator.<NoticeRow>comparingInt(r->titleGroupMatch(r.title(),plan.groups())?0:1)
                        ).toList();
            } else return new SearchResult("empty",List.of(),true,plan.mode());
        }
        int cap="details".equals(plan.mode())?3:5;
        limited=limited || rows.size()>cap;
        List<String> focus=plan.groups().stream().flatMap(Collection::stream).toList();
        List<NoticeHit> hits=rows.stream().limit(cap).map(r->new NoticeHit(r.id(),r.title(),r.site_id(),
                r.posted_at(),r.url(),("details".equals(plan.mode()) || Boolean.TRUE.equals(plan.eligibility_check()))
                    ? NoticeSearchPresentation.evidence(r,Boolean.TRUE.equals(plan.eligibility_check()),profile)
                    : excerpt(NoticeSearchPresentation.cleanBody(r.title(),r.body()),focus,240),
                sourceNames.get(r.id()),grouped.alternates().getOrDefault(r.id(),List.of()).stream().limit(5)
                    .map(a->new AlternateSource(sourceNames.get(a.id()),a.url())).toList())).toList();
        return new SearchResult("found",hits,limited,plan.mode());
    }
    private SearchResult savedCurrent(String owner) {
        RecommendationIntegrationService service=integration.getIfAvailable();
        if (service==null) return new SearchResult("unavailable",List.of(),false,"current");
        var page=service.current(owner,0,5);
        var hits=page.items().stream().map(r->new NoticeHit(r.id(),r.title(),r.department(),r.publishedAt(),
                r.sourceUrl(),r.reason())).toList();
        return new SearchResult(hits.isEmpty()?"empty":"found",hits,page.hasMore(),"current");
    }
    private SearchResult savedHistory(String owner) {
        var records=results.readHistory(owner,0,100);
        Map<String,NoticeHit> unique=new LinkedHashMap<>();
        for (HistoryResult row:records) {
            if (!"recommend".equals(row.bucket())) continue;
            unique.putIfAbsent(row.notice_id(),new NoticeHit(row.notice_id(),row.title(),row.site_id(),
                    row.posted_at(),row.source_url(),"추천 당시 판단: "+row.reason()));
        }
        var hits=unique.values().stream().limit(5).toList();
        return new SearchResult(hits.isEmpty()?"empty":"found",hits,records.size()==100 || unique.size()>5,"history");
    }
    private SearchResult savedReasons(String owner,List<NoticeRow> rows,boolean limited) {
        var authorized=new AuthorizedNotices(rows.stream().map(NoticeRow::site_id).distinct().toList(),rows);
        Map<String,CurrentResult> byId=new HashMap<>();
        for (CurrentResult r:results.readCurrent(owner,authorized)) byId.put(r.id(),r);
        var hits=rows.stream().limit(5).map(row->{
            CurrentResult r=byId.get(row.id());
            String text=r==null?"현재 설정과 원문 버전에 해당하는 추천 판단 기록이 없어요. 검색 결과로 표시되었을 수 있어요.":r.reason();
            return new NoticeHit(row.id(),row.title(),row.site_id(),row.posted_at(),row.url(),text);
        }).toList();
        return new SearchResult("found",hits,limited || rows.size()>5,"reason");
    }
    private RankRequest request(Confirmed prefs,List<NoticeRow> page) {
        return new RankRequest(prefs,page.stream().map(NoticeRow::site_id).distinct().toList(),List.copyOf(page));
    }
    static boolean titleGroupMatch(String title,List<List<String>> groups) {
        String normalized=title.toLowerCase(Locale.ROOT);
        return groups.stream().anyMatch(g->!g.isEmpty() && g.stream().allMatch(t->normalized.contains(t.strip().toLowerCase(Locale.ROOT))));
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
