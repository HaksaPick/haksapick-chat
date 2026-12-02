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
    // Official successor names. Source filtering is not proof of academic eligibility.
    static List<String> boardNames(String input) {
        String name=input.replaceAll("\\s+","").toLowerCase(Locale.ROOT);
        return Set.of("컴퓨터융합학부","인공지능학과","컴퓨터인공지능학부").contains(name)
                ? List.of("컴퓨터융합학부","인공지능학과","컴퓨터인공지능학부") : List.of(name);
    }

    // Only explicit single-department eligibility labels, never infer from publisher.
    private static final Pattern DEPT_REQUIREMENT=Pattern.compile(
        "(?:지원\\s*(?:자격|대상)|신청\\s*(?:자격|대상)|자격\\s*요건|모집\\s*대상)\\s*[:：]?\\s*([가-힣]{2,30}(?:학과|학부))\\s*(?:(?:[1-9]\\s*[,·~～-]\\s*)*[1-9]\\s*학년\\s*)?재학생(?:으로서|에\\s*한함|만|[.。\\n]|$)");
    static boolean explicitDepartmentMismatch(NoticeRow row,ChatContract.AcademicProfile profile) {
        if(profile==null||profile.department()==null) return false;
        String body=cleanBody(row.title(),row.body());
        var matcher=DEPT_REQUIREMENT.matcher(body);
        if(!matcher.find())return false;
        String required=matcher.group(1);
        // Multiple targets or alternative eligibility must remain uncertain.
        if(matcher.find()||body.matches("(?s).*(?:또는|혹은|이외|타\\s*학과|다른\\s*학과|전\\s*학과|모든\\s*학과|복수\\s*전공|부전공|예외).*"))return false;
        String actual=profile.department().replaceAll("\\s+","");
        if(!actual.matches("[가-힣]{2,30}(?:학과|학부)"))return false;
        return !required.equals(actual)&&!boardNames(actual).contains(required);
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
    static boolean relevant(NoticeRow row,List<List<String>> groups) {
        String title=row.title().toLowerCase(Locale.ROOT);
        String body=cleanBody(row.title(),row.body()).toLowerCase(Locale.ROOT);
        // Preserve independent OR alternatives; one restrictive group must not veto another.
        return groups.stream().anyMatch(group->relevantGroup(title,body,group));
    }
    private static boolean relevantGroup(String title,String body,List<String> group) {
        if(!group.stream().allMatch(t->(title+"\n"+body).contains(t.strip().toLowerCase(Locale.ROOT))))return false;
        // Only apply narrowly identified topic gates, rather than a universal title-only rule.
        boolean ai=group.stream().map(t->t.toLowerCase(Locale.ROOT))
                .anyMatch(t->Set.of("ai","인공지능","llm","컴퓨터비전","머신러닝","딥러닝").contains(t));
        boolean internship=group.stream().anyMatch(t->t.contains("인턴")||t.contains("현장실습"));
        if(internship && !title.matches(".*(인턴|현장실습|internship).*")
                && !body.matches("(?s).*(인턴(?:십)?|현장실습)\\s*(참가학생|참여학생|지원자|학생|인원|모집|선발|채용).*")) return false;
        if(ai && internship) {
            if(title.contains("서브인턴") || title.contains("의학과") || title.contains("의료 인턴")) return false;
            // AI as a tool/allowance is not evidence that the role itself is AI-related.
            String domain="(?i).*(인공지능|\\bai\\b|llm|컴퓨터비전|머신러닝|딥러닝|ai거점|ai-sw).*";
            boolean topic=title.matches(domain) || Arrays.stream(body.split("\\R"))
                .anyMatch(line->line.matches("(?i).*(ai\\s*개발|인공지능\\s*(개발|연구)|머신러닝|딥러닝|컴퓨터비전|llm\\s*(개발|연구)|ai-sw).*"));
            if(!topic) return false;
        }
        boolean sports=group.stream()
            .anyMatch(t->t.contains("운동")||t.contains("체육")||t.contains("스포츠")||t.contains("필라테스"));
        if(sports && !(title.matches(".*(운동|체육|스포츠|필라테스|헬스|요가|테니스|수영|축구|농구).*")
                || body.matches("(?s).*(운동|체육|스포츠|필라테스|헬스|요가|테니스|수영|축구|농구)\\s*(프로그램|강좌|수업|교실|강습|참가|모집).*"))) return false;
        return true;
    }
    static String evidence(NoticeRow row,boolean eligibility) {return evidence(row,eligibility,null);}
    static String evidence(NoticeRow row,boolean eligibility,ChatContract.AcademicProfile profile) {
        String body=cleanBody(row.title(),row.body());
        List<String> parts=new ArrayList<>();
        var fields=eligibility?List.of("지원 대상","지원 자격","신청 기간"):List.of("지원 자격","신청 방법","신청 기간");
        var terms=eligibility?List.of(List.of("지원자격","지원 자격","대상","학부","재학"),List.of("자격","학년","성적","학점"),List.of("신청기간","신청 기간","마감","접수")):
            List.of(List.of("지원자격","지원 자격","대상","학년"),List.of("신청방법","신청 방법","접수","제출","신청서"),List.of("신청기간","신청 기간","마감","모집기간"));
        boolean anyEvidence=false;
        Set<String> used=new HashSet<>();
        for(int i=0;i<fields.size();i++) {
            String quote=section(body,fields.get(i),terms.get(i),used);
            anyEvidence|=quote!=null;
            parts.add(fields.get(i)+": "+(quote!=null?quote:"원문에서 별도 확인 필요"));
        }
        if(!anyEvidence)parts.add("원문 일부: "+PostgresChatNoticeSearch.excerpt(body,List.of(),160));
        if(eligibility) {
            String note="지원 가능 여부: 확인 필요";
            if(profile!=null && profile.year()!=null) {
                // Compare only a whole, explicit single year requirement; do not parse OR clauses.
                var matcher=Pattern.compile("(?m)^(?:지원\\s*대상|지원\\s*자격)\\s*[:：]\\s*([1-9])학년\\s*(이상)?\\s*재학생[.。]?\\s*$").matcher(body);
                if(matcher.find()) {
                    int minimum=Integer.parseInt(matcher.group(1));
                    boolean year=matcher.group(2)==null?profile.year()==minimum:profile.year()>=minimum;
                    String status=profile.enrollment_status();
                    note="명시된 학년 조건: "+(year?"일치":"불일치")+" (내 정보 "+profile.year()+"학년)";
                    if(status!=null)note+=" · 재학 조건: "+("enrolled".equals(status)?"일치":Set.of("on_leave","graduated").contains(status)?"불일치":"확인 필요");
                    note+=". 다른 지원 요건은 확인 필요";
                }else note+=" (내 정보 "+profile.year()+"학년, 원문 조건 추가 확인 필요)";
            }
            parts.add(note+" (최종 자격 판단 아님)");
        }
        return String.join("\n\n",parts);
    }
    private static final Pattern SECTION_LABEL=Pattern.compile(
        "(?:지원|신청|모집|접수|선발)\\s*(?:대상|자격|요건|방법|기간|일정)|제출\\s*서류|자격\\s*요건|마감");
    private static String section(String body,String field,List<String> fallback,Set<String> used) {
        // Extract from a section label, not an arbitrary window preceding a keyword.
        var matcher=SECTION_LABEL.matcher(body);
        List<Integer> starts=new ArrayList<>(),ends=new ArrayList<>();
        List<String> labels=new ArrayList<>();
        while(matcher.find()) {
            starts.add(matcher.start());ends.add(matcher.end());
            labels.add(matcher.group().replaceAll("\\s+",""));
        }
        String kind=field.replaceAll("\\s+","");
        for(int i=0;i<starts.size();i++) {
            String label=labels.get(i);
            boolean matches=switch(kind) {
                case "지원대상" -> label.endsWith("대상");
                case "지원자격" -> label.endsWith("자격")||label.endsWith("요건");
                case "신청방법" -> label.endsWith("방법")||label.equals("제출서류");
                case "신청기간" -> label.endsWith("기간")||label.endsWith("일정")||label.equals("마감");
                default -> false;
            };
            if(!matches)continue;
            int end=i+1<starts.size()?starts.get(i+1):body.length();
            String quote=body.substring(ends.get(i),end).replaceFirst("^\\s*[:：]?\\s*","").strip();
            if(quote.isBlank())continue;
            if(quote.length()>340) {
                int cut=340;if(Character.isHighSurrogate(quote.charAt(cut-1)))cut--;
                quote=quote.substring(0,cut)+"…";
            }
            if(used.add(quote))return quote;
        }
        // Only a complete short line with specific evidence; avoid repeating a large generic window.
        for(String line:body.split("\\R")) {
            if(line.length()>340||line.isBlank())continue;
            boolean strong=switch(kind) {
                case "지원대상","지원자격" -> line.matches(".*(?:학년|학부생|재학생|지원자격|지원 자격).*");
                case "신청방법" -> line.matches(".*(?:온라인 접수|이메일 접수|방문 접수|신청서 제출|신청 방법|신청방법).*");
                case "신청기간" -> line.matches(".*(?:신청 기간|신청기간|접수 기간|접수기간|마감).*");
                default -> false;
            };
            if(strong&&used.add(line))return line;
        }
        return null;
    }
    static boolean similar(NoticeRow a,NoticeRow b) {
        if(a.site_id().equals(b.site_id())
                || Math.abs(java.time.temporal.ChronoUnit.DAYS.between(java.time.LocalDate.parse(a.posted_at()),
                    java.time.LocalDate.parse(b.posted_at())))>7) return false;
        String cleanA=cleanBody(a.title(),a.body()),cleanB=cleanBody(b.title(),b.body());
        String x=normalizedBody(a),y=normalizedBody(b);
        if (a.url().equals(b.url()) && canonicalTitle(a.title()).equals(canonicalTitle(b.title()))
                && (x.equals(y)||cleanA.equals("본문을 확인하려면 공지 원문을 열어 주세요.")||cleanB.equals("본문을 확인하려면 공지 원문을 열어 주세요."))) return true;
        if(x.length()<150 || y.length()<150 || !numbers(cleanA).equals(numbers(cleanB)))return false;
        if(x.equals(y))return true;
        boolean sameTitle=canonicalTitle(a.title()).equals(canonicalTitle(b.title()));
        Set<String> g=grams(x),h=grams(y);int total=g.size()+h.size();
        g.retainAll(h);
        return total>0 && (double)g.size()/(total-g.size())>=(sameTitle?0.85:0.94);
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
