package com.haksapick.chat;

import java.util.Map;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.*;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.orm.ObjectOptimisticLockingFailureException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/** Never leak Core exceptions, internal URLs, JWT values, or private message contents. */
@RestControllerAdvice(assignableTypes = {ChatController.class, RecommendationTriggerController.class})
public class ChatErrors {
    @ExceptionHandler(ResponseStatusException.class)
    ResponseEntity<Object> expected(ResponseStatusException ex) {
        return ResponseEntity.status(ex.getStatusCode())
                .body(Map.of("error", "B_REQUEST_FAILED", "message", "요청을 처리하지 못했습니다."));
    }

    @ExceptionHandler({ObjectOptimisticLockingFailureException.class, DataIntegrityViolationException.class})
    ResponseEntity<Object> conflict(Exception ex) {
        return ResponseEntity.status(HttpStatus.CONFLICT)
                .body(Map.of("error", "PREFERENCE_VERSION_CONFLICT", "message", "확정 설정이 변경되었습니다."));
    }

    @ExceptionHandler({MethodArgumentNotValidException.class, HttpMessageNotReadableException.class})
    ResponseEntity<Object> invalid(Exception ex) {
        return ResponseEntity.badRequest()
                .body(Map.of("error", "INVALID_REQUEST", "message", "요청 형식이 올바르지 않습니다."));
    }

    @ExceptionHandler(Exception.class)
    ResponseEntity<Object> unexpected(Exception ex) {
        return ResponseEntity.status(HttpStatus.INTERNAL_SERVER_ERROR)
                .body(Map.of("error", "B_INTERNAL_ERROR", "message", "서버 오류가 발생했습니다."));
    }
}
