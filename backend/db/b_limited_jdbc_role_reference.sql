-- Applied migration: b_limited_jdbc_login_and_scoped_source_read
-- Reference only. Do not replay in shared DB; do not include credentials.
CREATE ROLE haksapick_b LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 5 PASSWORD NULL;
GRANT b_recommendation_writer TO haksapick_b;
GRANT USAGE ON SCHEMA public TO haksapick_b;
GRANT SELECT (notice_id,site_id,title,body,url,posted_at,content_hash,updated_at) ON public.notices TO haksapick_b;
GRANT SELECT (site_id,name,category,is_active) ON public.sites TO haksapick_b;
GRANT SELECT (user_id,site_id) ON public.user_sites TO haksapick_b;
CREATE POLICY b_server_selected_user_sites ON public.user_sites FOR SELECT TO haksapick_b USING (EXISTS (SELECT 1 FROM public.b_recommendation_owner_link l WHERE l.a_user_id=user_sites.user_id));
CREATE POLICY b_server_selected_sites ON public.sites FOR SELECT TO haksapick_b USING (is_active AND EXISTS (SELECT 1 FROM public.user_sites u WHERE u.site_id=sites.site_id));
CREATE POLICY b_server_selected_notices ON public.notices FOR SELECT TO haksapick_b USING (EXISTS (SELECT 1 FROM public.user_sites u JOIN public.sites s ON s.site_id=u.site_id AND s.is_active WHERE u.site_id=notices.site_id));
