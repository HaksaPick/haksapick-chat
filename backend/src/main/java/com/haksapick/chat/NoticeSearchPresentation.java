package com.haksapick.chat;

import java.util.*;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import com.haksapick.chat.RecommendationHandoff.NoticeRow;

/** Presentation only: no mutation of source, hash or recommendation identity. */
final class NoticeSearchPresentation {
    private NoticeSearchPresentation() {}
    record Grouped(List<NoticeRow> rows, Map<String,List<NoticeRow>> alternates) {}
    private static final Pattern HEADER=Pattern.compile("^(작성자|조회수|등록일|이메일)$");
    private static final Pattern FOOTER=Pattern.compile("(?i)^(개인정보\\s*처리방침|이메일\\s*무단\\s*수집\\s*거부|copyright\\b.*|all rights reserved\\b.*)$");
    private static final Pattern NUMBER=Pattern.compile("[0-9]+");
    static String sourceName(String name,String id) {
        return RecommendationHandoff.bounded(name,128)?name.strip():id;
    }
    static String cleanBody(String title,String body) {
        var lines=new ArrayList<>(Arrays.asList(body.split("\\R",-1)));
        int i=0;
        while(i<lines.size() && (lines.get(i).isBlank() || canonicalTitle(lines.get(i)).equals(canonicalTitle(title)))) i++;
        // Only strip a recognizable crawler header at the start, not in the real notice content.
        if(i<lines.size() && lines.get(i).strip().equals("작성자")) {
            int end=i;
            while(end<lines.size() && end<i+12) {
                String label=lines.get(end).strip();
                if(label.isEmpty()) {end++;continue;}
                if(!HEADER.matcher(label).matches()) break;
                end++;
                if(end<lines.size()) {
                    String next=lines.get(end).strip();
                    boolean value=switch(label) {
                        case "작성자" -> next.length()<=100 && !next.isEmpty();
                        case "조회수" -> next.matches("[0-9,]+");
                        case "등록일" -> next.matches("[0-9]{4}[./-][0-9]{1,2}[./-][0-9]{1,2}\\.?");
                        case "이메일" -> next.matches("[^\\s@]+@[^\\s@]+\\.[^\\s@]+");
                        default -> false;
                    };
                    if(value && !HEADER.matcher(next).matches()) end++;
                }
            }
            i=end;
        }
        var out=new ArrayList<String>();
        for(;i<lines.size();i++) {
            String line=lines.get(i).strip();
            if(FOOTER.matcher(line).matches()) break;
            if(out.isEmpty() && canonicalTitle(line).equals(canonicalTitle(title))) continue;
            if(!line.isEmpty()) out.add(line);
        }
        return out.isEmpty()?"본문을 확인하려면 공지 원문을 열어 주세요.":String.join("\n",out);
    }
    static String canonicalTitle(String title) {
        return title.strip().replaceFirst("^\\[(안내|공지)\\]\\s*","")
                .replaceAll("[\\s「」『』“”\"★☆]+","").toLowerCase(Locale.ROOT);
    }
    static String normalizedBody(NoticeRow row) {
        return cleanBody(row.title(),row.body()).replaceAll("[\\s\\p{Punct}「」『』“”]+","").toLowerCase(Locale.ROOT);
    }
    private static Set<String> grams(String value) {
        Set<String> out=new HashSet<>();
        for(int i=0;i+5<=value.length();i++)out.add(value.substring(i,i+5));
        return out;
    }
    private static Set<String> numbers(String value) {
        return NUMBER.matcher(value).results().map(java.util.regex.MatchResult::group).collect(Collectors.toSet());
    }
    static boolean similar(NoticeRow a,NoticeRow b) {
        if(a.site_id().equals(b.site_id()) || !canonicalTitle(a.title()).equals(canonicalTitle(b.title()))
                || Math.abs(java.time.temporal.ChronoUnit.DAYS.between(java.time.LocalDate.parse(a.posted_at()),
                    java.time.LocalDate.parse(b.posted_at())))>7) return false;
        String cleanA=cleanBody(a.title(),a.body()),cleanB=cleanBody(b.title(),b.body());
        String x=normalizedBody(a),y=normalizedBody(b);
        if(x.length()<150 || y.length()<150 || !numbers(cleanA).equals(numbers(cleanB)))return false;
        if(x.equals(y))return true;
        Set<String> g=grams(x),h=grams(y);int total=g.size()+h.size();
        g.retainAll(h);
        return total>0 && (double)g.size()/(total-g.size())>=0.85;
    }
    static Grouped group(List<NoticeRow> input) {
        List<NoticeRow> rows=new ArrayList<>();
        Map<String,List<NoticeRow>> other=new LinkedHashMap<>();
        for(NoticeRow row:input) {
            // SQL order: full title match then latest posting date. Keep first representative.
            var match=rows.stream().filter(r->similar(r,row)).findFirst();
            if(match.isPresent())other.computeIfAbsent(match.get().id(),k->new ArrayList<>()).add(row);
            else rows.add(row);
        }
        return new Grouped(List.copyOf(rows),other);
    }
}
