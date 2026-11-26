-- Applied 2026-11-27; replaces the prior B-only selected-board policies.
-- Reference migration; already applied to shared Supabase. Do not replay blindly.
ALTER POLICY b_server_selected_sites ON public.sites USING (is_active);
ALTER POLICY b_server_selected_notices ON public.notices USING (EXISTS (SELECT 1 FROM public.sites s WHERE s.site_id=notices.site_id AND s.is_active));
DROP POLICY b_server_selected_user_sites ON public.user_sites;
REVOKE SELECT (user_id,site_id) ON public.user_sites FROM haksapick_b;
ALTER POLICY b_server_selected_sites ON public.sites RENAME TO b_server_active_sites;
ALTER POLICY b_server_selected_notices ON public.notices RENAME TO b_server_active_notices;
