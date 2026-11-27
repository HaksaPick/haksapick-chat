package com.haksapick.chat;

/**
 * Conservative cross-board identity for recommendation scheduling and display.
 * The original IDs, hashes, URLs, body and evidence are never rewritten.
 * Same date + title (only known category prefixes / generic 안내 suffix) + exact
 * body, or an explicitly recognized complete re-post layout with exact event dates
 * (which may be published on different days). Every substantive
 * section is retained in the key; changed qualifications, dates, links or
 * unrecognized extra lines do not collapse. No fuzzy semantic merging.
 */
final class RecommendationCrosspost {
    private RecommendationCrosspost() {}

    static String key(String alias) {
        if (!alias.matches("[a-z][a-z0-9_]*")) throw new IllegalArgumentException("invalid_sql_alias");
        return """
            encode(sha256(convert_to(jsonb_build_array(
                regexp_replace(regexp_replace(btrim(@.title),'^[[](기타|공지|안내)[]][[:blank:]]*',''),' 안내$',''),
                coalesce(to_jsonb(regexp_match(replace(@.body,chr(13),''),
                    '^(?:1[.] 관련: [가-힣A-Za-z0-9ㆍ· ]+-[0-9]+[(][0-9.]+[)]' || chr(10) || '2[.] )?'
                    || '([^[:cntrl:]]+ 사업을 추진)(?:하여 안내드립니다|하니, 관심있는 학생들의 참여 바랍니다|합니다)[.]'
                    || chr(10) || '(?:가|1)[.] (모집대상: [^[:cntrl:]]+)'
                    || chr(10) || '(?:나|2)[.] (활동기간: [0-9]{4}[.][^[:cntrl:]]+)'
                    || chr(10) || '(?:다|3)[.] (활동분야: [^[:cntrl:]]+)'
                    || chr(10) || '(?:라|4)[.] (신청방법: [0-9]{4}[.][^[:cntrl:]]+)'
                    || '(?:' || chr(10) || '붙임 1[.] [0-9]{4}학년도 겨울방학 대학생 재능기부[(]봉사활동[)] 안내문 1부[.]'
                    || chr(10) || '2[.] [0-9]{4}학년도 겨울방학 대학생 재능기부[(]봉사활동[)] 신청 대상학교 현황 1부[.])?$'
                )),to_jsonb(regexp_match(replace(@.body,chr(13),''),
                    '^(?:1[.] 관련: 국제교류과-[0-9]+[(][0-9.]+[)]호「[^[:cntrl:]]+」' || chr(10)
                    || '2[.] 국제화 지수 상승 및 글로벌 인재 양성을 위하여 [0-9]{4}학년도 겨울 계절학기에 해외 자매대학으로 파견할 학생들을 아래와 같이 특별 모집하고 있습니다[.]' || chr(10) || ')?'
                    || '가[.] (파견프로그램명: [^[:cntrl:]]+)' || chr(10)
                    || '나[.] (모집인원: [^[:cntrl:]]+)' || chr(10)
                    || '다[.] (파견기간: [0-9]{4}학년도[^[:cntrl:]]+)' || chr(10)
                    || '라[.] (파견장학금: [^[:cntrl:]]+)' || chr(10)
                    || '마[.] (지원서 접수: [0-9]{4}[.][^[:cntrl:]]+)' || chr(10)
                    || '바[.] (접수방법[[:blank:]]*:[^[:cntrl:]]+)' || chr(10)
                    || '사[.] (합격자 발표: [^[:cntrl:]]+)'
                    || '(?:' || chr(10) || '붙임 1[.] [0-9]{4} 겨울 계절학기 특별 파견 학생 모집 공고 1부[.]' || chr(10)
                    || '2[.] 파견대학 목록 1부[.]' || chr(10) || '3[.] 파견프로그램 정보 1부[.])?$'
                )),jsonb_build_array(@.posted_at,replace(@.body,chr(13),'')))
            )::text,'UTF8')),'hex')
            """.replace("@.", alias+".").strip();
    }
}
