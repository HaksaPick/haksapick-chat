package com.haksapick.chat;

import java.sql.*;
import java.util.Locale;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import static org.junit.jupiter.api.Assertions.*;

/** Opt-in only. No writes, no model calls, no secrets or user IDs in output. */
@EnabledIfEnvironmentVariable(named="B_RUN_SUPABASE_PREFLIGHT",matches="1")
class SupabaseReadPreflightTest {
    private static String required(String name) {
        String value=System.getenv(name);
        assertTrue(value!=null && !value.isBlank(),name+" is required locally");
        return value;
    }
    @Test
    void readOnlyConnectionAndAuthorizedSource() throws SQLException {
        String url=required("B_JDBC_URL");
        String user=required("B_DB_USER");
        String password=required("B_DB_PASSWORD");
        String lower=url.toLowerCase(Locale.ROOT);
        assertTrue(lower.startsWith("jdbc:postgresql://") &&
            lower.matches(".*[?&]sslmode=(require|verify-ca|verify-full)(&.*)?"),
            "PostgreSQL JDBC with explicit SSL mode required");
        assertFalse(lower.contains("password="),"Keep credentials out of JDBC URL");
        assertFalse(user.equals("postgres") || user.startsWith("postgres."),"Use an approved limited server role");
        try(Connection connection=DriverManager.getConnection(url,user,password)) {
            connection.setReadOnly(true);
            connection.setAutoCommit(false);
            try {
                try(Statement stmt=connection.createStatement()) {
                    stmt.setQueryTimeout(15);
                    try(ResultSet rs=stmt.executeQuery("SELECT current_setting('transaction_read_only')='on', NOT (rolsuper OR rolbypassrls) FROM pg_roles WHERE rolname=current_user")) {
                        assertTrue(rs.next() && rs.getBoolean(1) && rs.getBoolean(2),"Read-only transaction and non-privileged role required");
                    }
                    try(ResultSet rs=stmt.executeQuery("SELECT EXISTS(SELECT 1 FROM public.b_recommendation_owner_link), EXISTS(SELECT 1 FROM public.b_user_preference)")) {
                        assertTrue(rs.next());
                        System.out.println("PASS: B tables readable; visible mapped owner exists="+rs.getBoolean(1));
                    }
                }
                String owner=System.getenv("B_PREFLIGHT_OWNER");
                if(owner==null || owner.isBlank()) {
                    System.out.println("NOT VERIFIED: approved owner mapping / selected-board read (B_PREFLIGHT_OWNER unset)");
                    return;
                }
                try(PreparedStatement stmt=connection.prepareStatement("""
                    SELECT count(DISTINCT s.site_id),count(DISTINCT n.notice_id)
                    FROM public.b_recommendation_owner_link l
                    JOIN public.user_sites u ON u.user_id=l.a_user_id
                    JOIN public.sites s ON s.site_id=u.site_id AND s.is_active
                    LEFT JOIN public.notices n ON n.site_id=s.site_id
                      AND length(trim(n.title))>0 AND length(n.title)<=500
                      AND length(trim(n.body))>0 AND length(n.body)<=30000
                      AND length(n.url)<=2000 AND n.url ~ '^https?://[^/[:space:]]+'
                      AND n.content_hash=encode(sha256(convert_to(n.title||chr(10)||n.body,'UTF8')),'hex')
                      AND (n.posted_at >= (now() AT TIME ZONE 'Asia/Seoul')::date-90 OR n.updated_at >= now()-interval '90 days')
                    WHERE l.owner_id=?
                    """)) {
                    stmt.setQueryTimeout(15);
                    stmt.setString(1,owner);
                    try(ResultSet rs=stmt.executeQuery()) {
                        assertTrue(rs.next());
                        long boards=rs.getLong(1),notices=rs.getLong(2);
                        assertTrue(boards>0,"No authorized active boards visible for approved owner");
                        assertTrue(notices>0,"No valid recent notices visible for approved owner");
                        System.out.println("PASS: scoped active boards="+boards+", valid recent notices="+notices);
                    }
                }
            } finally { connection.rollback(); }
        } catch(SQLException e) {
            // Do not log JDBC URL, username, server error text or personal data.
            fail("JDBC preflight failed (SQLState="+e.getSQLState()+")");
        }
    }
}
