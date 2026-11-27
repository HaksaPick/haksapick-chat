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
                try(Statement stmt=connection.createStatement();
                    ResultSet rs=stmt.executeQuery("SELECT NOT has_any_column_privilege(current_user,'public.user_sites','SELECT'), NOT has_any_column_privilege(current_user,'public.notices','UPDATE')")) {
                    assertTrue(rs.next() && rs.getBoolean(1) && rs.getBoolean(2),"No board selection dependency or notice write privileges");
                }
                String owner=System.getenv("B_PREFLIGHT_OWNER");
                if(owner==null || owner.isBlank()) {
                    System.out.println("NOT VERIFIED: approved owner mapping / all-active-source read (B_PREFLIGHT_OWNER unset)");
                    return;
                }
                try(PreparedStatement stmt=connection.prepareStatement("""
                    SELECT count(DISTINCT s.site_id),count(DISTINCT n.notice_id),
                      count(DISTINCT n.notice_id) FILTER (WHERE strpos(lower(n.title||chr(10)||n.body),'장학금')>0)
                    FROM public.b_recommendation_owner_link l
                    JOIN public.sites s ON s.is_active
                    LEFT JOIN public.notices n ON n.site_id=s.site_id
                      AND length(trim(n.title))>0 AND length(n.title)<=500
                      AND length(trim(n.body))>0 AND length(n.body)<=30000
                      AND length(n.url)<=2000 AND n.url ~ '^https?://[^/[:space:]]+'
                      AND n.content_hash=encode(sha256(convert_to(n.title||chr(10)||n.body,'UTF8')),'hex')
                      AND n.posted_at >= (now() AT TIME ZONE 'Asia/Seoul')::date-90
                    WHERE l.owner_id=?
                    """)) {
                    stmt.setQueryTimeout(15);
                    stmt.setString(1,owner);
                    try(ResultSet rs=stmt.executeQuery()) {
                        assertTrue(rs.next());
                        long boards=rs.getLong(1),notices=rs.getLong(2);
                        assertTrue(boards>1,"Expected multiple active source boards, independent of user selections");
                        assertTrue(notices>0,"No valid recent notices visible for approved owner");
                        assertTrue(rs.getLong(3)>0,"Expected real recent scholarship notices");
                        System.out.println("PASS: all active boards="+boards+", valid recently posted notices="+notices+", scholarship matches="+rs.getLong(3));
                    }
                }
                // Execute the actual recommendation read queries with this read-only JDBC connection.
                var source=new org.springframework.jdbc.datasource.SingleConnectionDataSource(connection,true);
                var work=new RecommendationWorkStore(new org.springframework.jdbc.core.JdbcTemplate(source));
                var rows=work.pending(owner,0,"scope-regression-readonly",90,false);
                assertFalse(rows.isEmpty(),"Recommendation must see active public notice candidates");
                var first=rows.get(0);
                assertTrue(work.current(owner,first.notice_id()).isPresent(),"Current source must remain readable for mapped owner");
                String unmapped="unmapped-"+java.util.UUID.randomUUID();
                assertTrue(work.pending(unmapped,0,"scope-regression-readonly",90,false).isEmpty());
                assertTrue(work.current(unmapped,first.notice_id()).isEmpty());
                assertTrue(work.cards(unmapped,"scope-regression-readonly",5,0).isEmpty());
                System.out.println("PASS: real recommendation candidate/current/cards queries and owner isolation");
            } finally { connection.rollback(); }
        } catch(SQLException e) {
            // Do not log JDBC URL, username, server error text or personal data.
            fail("JDBC preflight failed (SQLState="+e.getSQLState()+")");
        }
    }
}
