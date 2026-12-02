package com.haksapick.chat;

import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.test.util.ReflectionTestUtils;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.mockito.ArgumentMatchers.*;

class ScopedRecommendationWorkStoreTest {
    @Test void scopedClaimAndDeliveryUseOwnerPredicateAndSkipGlobalRecovery() {
        var db=mock(JdbcTemplate.class);
        var store=new RecommendationWorkStore(db);
        String owner="89caaadd-1f2a-4ae1-9147-1f476339c29e";
        ReflectionTestUtils.setField(store,"testOwner",owner);
        assertTrue(store.scoped());
        assertTrue(store.acceptsOwner(owner));
        assertFalse(store.acceptsOwner("another-owner"));
        assertEquals(0,store.recover());
        verifyNoInteractions(db);
        when(db.queryForObject(contains("b_recommendation_daily_budget"),eq(Integer.class))).thenReturn(0);
        when(db.update(contains("UPDATE public.b_recommendation_worker_gate SET lease_token=?"),anyString())).thenReturn(1);
        when(db.query(contains("owner_id=?"),any(RowMapper.class),eq(owner),eq(owner))).thenReturn(List.of());
        assertTrue(store.claim(30).isEmpty());
        assertTrue(store.claimDelivery().isEmpty());
        verify(db).query(argThat(sql->sql.contains("FROM public.b_recommendation_job")
                && sql.contains("AND (CAST(? AS text)='' OR owner_id=?)")),any(RowMapper.class),eq(owner),eq(owner));
        verify(db).query(argThat(sql->sql.contains("FROM public.b_recommendation_outbox")
                && sql.contains("AND (CAST(? AS text)='' OR owner_id=?)")),any(RowMapper.class),eq(owner),eq(owner));
    }

    @Test void normalModeRemainsUnscoped() {
        var store=new RecommendationWorkStore(mock(JdbcTemplate.class));
        assertFalse(store.scoped());
        assertTrue(store.acceptsOwner("alice"));
    }

    @Test void progressReadBindsOwnerPreferenceVersionAndRevisionWithoutWriting() {
        var db=mock(JdbcTemplate.class);
        var store=new RecommendationWorkStore(db);
        when(db.query(anyString(),any(RowMapper.class),eq(2L),eq("rev"),eq("alice"))).thenReturn(List.of());
        assertNull(store.progress("alice",2,"rev"));
        verify(db).query(argThat(sql->sql.contains("WHERE j.owner_id=?")
            && sql.contains("owner_id=j.owner_id AND preference_version=? AND policy_revision=?")),
            any(RowMapper.class),eq(2L),eq("rev"),eq("alice"));
        verifyNoMoreInteractions(db);
    }
}
