package com.haksapick.chat;

import com.haksapick.chat.RecommendationHandoff.RecommendationCard;
import java.sql.DriverManager;
import java.time.Instant;
import java.util.List;
import java.util.stream.Stream;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.util.ReflectionTestUtils;
import static org.junit.jupiter.api.Assertions.assertEquals;

class RecommendationCardMappingTest {
    private static final Instant NOW = Instant.parse("2026-12-03T03:00:00Z");
    private static final Instant EVALUATED_AT = Instant.parse("2026-12-02T03:00:00Z");

    static Stream<Arguments> cards() {
        return Stream.of(
            Arguments.of("recommend", "", "open_ended", null, null,
                "recommend", "관심 분야 일치", List.of(), null),
            Arguments.of("recommend", "", "specified", "2026-12-03", "12:00",
                "recommend", "관심 분야 일치", List.of(), null),
            Arguments.of("recommend", "", "specified", "2026-12-03", "11:59",
                "past", "신청 기한이 지났습니다. 관심 분야 일치", List.of(), "recommend"),
            Arguments.of("recommend", "deadline_unknown", "specified", "2026-12-03", null,
                "review", "마감 시각 확인이 필요합니다.", List.of("신청 마감일 또는 시각을 확인해 주세요."), null),
            Arguments.of("review", "eligibility_unknown,condition_uncertain", "unknown", null, null,
                "review", "관심 분야 일치", List.of("지원 자격을 원문에서 확인해 주세요.",
                    "관심 조건을 추가 확인해 주세요.", "신청 마감일 또는 시각을 확인해 주세요."), null),
            Arguments.of("past", "", "specified", "2026-12-02", "12:00",
                "past", "신청 기한이 지났습니다. 관심 분야 일치", List.of(), null)
        );
    }

    @ParameterizedTest
    @MethodSource("cards")
    void preservesCardFieldsAndDeadlineBoundaries(String storedBucket, String reasonCodes,
            String deadlineKind, String deadlineDate, String deadlineTime, String bucket,
            String reason, List<String> checks, String originalBucket) throws Exception {
        String projection = (String) ReflectionTestUtils.getField(RecommendationWorkStore.class, "DISPLAY_SELECT");
        String query = projection + """
            FROM (VALUES ('42', '관심 분야 일치', 'source-v1',
                TIMESTAMP WITH TIME ZONE '2026-12-02 03:00:00+00', ?, ?, ?, ?, ?))
                r(notice_id,reason,notice_version,evaluated_at,bucket,reason_codes,deadline_kind,deadline_date,deadline_time)
            CROSS JOIN (VALUES ('AI 인턴 모집', DATE '2026-12-01', 'https://example.test/42'))
                n(title,posted_at,url)
            CROSS JOIN (VALUES (CAST(NULL AS VARCHAR), '학과 공지')) s(category,name)
            """;
        // Exercise the production projection and mapper using actual JDBC column labels.
        try (var connection = DriverManager.getConnection("jdbc:h2:mem:card-mapping;MODE=PostgreSQL");
             var statement = connection.prepareStatement(query)) {
            statement.setString(1, storedBucket);
            statement.setString(2, reasonCodes);
            statement.setString(3, deadlineKind);
            statement.setString(4, deadlineDate);
            statement.setString(5, deadlineTime);
            try (var resultSet = statement.executeQuery()) {
                resultSet.next();
                var store = new RecommendationWorkStore(new JdbcTemplate());
                RecommendationCard actual = ReflectionTestUtils.invokeMethod(store, "displayCard", resultSet, NOW);
                assertEquals(new RecommendationCard("42", "AI 인턴 모집", null, "학과 공지",
                    "2026-12-01", "https://example.test/42", reason, List.of(), "source-v1",
                    EVALUATED_AT, bucket, checks, deadlineDate, originalBucket), actual);
            }
        }
    }
}
