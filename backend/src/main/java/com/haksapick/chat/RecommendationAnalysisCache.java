package com.haksapick.chat;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.core.JsonProcessingException;
import java.util.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import com.haksapick.chat.RecommendationHandoff.*;

@Service
class RecommendationAnalysisCache {
    private final NoticeAnalysisRepository records;
    private final ObjectMapper json;
    RecommendationAnalysisCache(NoticeAnalysisRepository records, ObjectMapper json) {
        this.records = records; this.json = json;
    }
    @Transactional(readOnly=true)
    CoreRequest attach(CoreRequest request) {
        List<JsonNode> entries = new ArrayList<>();
        for (NoticeRow row : request.notices()) {
            records.findById(NoticeAnalysisRecord.key(row)).ifPresent(record -> {
                try {
                    JsonNode value = json.readTree(record.json());
                    if (value == null || !value.isObject()
                            || !value.path("analysis").isObject()
                            || !row.id().equals(value.path("analysis").path("notice_id").asText())) return;
                    entries.add(value);
                    if (bytes(new CoreRequest(request.preference_version(), request.confirmed_preferences(),
                            request.selected_site_ids(), request.notices(), List.copyOf(entries),request.academic_profile())) > 120 * 1024)
                        entries.remove(entries.size()-1);
                } catch (JsonProcessingException ignored) { /* corrupt cache is a miss */ }
            });
        }
        return new CoreRequest(request.preference_version(), request.confirmed_preferences(),
                request.selected_site_ids(), request.notices(), List.copyOf(entries),request.academic_profile());
    }
    private int bytes(Object value) {
        try { return json.writeValueAsBytes(value).length; }
        catch (JsonProcessingException ex) { throw new IllegalStateException("recommendation_cache_encode_failed"); }
    }
    @Transactional
    void save(List<CachedCommon> values) {
        for (CachedCommon common : values) {
            var current = records.findById(NoticeAnalysisRecord.key(common.row())).orElse(null);
            if (current == null) records.save(new NoticeAnalysisRecord(common));
            else current.replace(common);
        }
    }
}
