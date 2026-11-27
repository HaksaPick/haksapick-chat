-- Reference baseline for a NEW isolated PostgreSQL development DB only.
-- The shared team DB already has the equivalent migrations applied; do NOT run again there.
-- No A tables, login accounts, real owner mappings, or secrets are created here.
BEGIN;
CREATE TABLE public.b_user_preference (
 owner_id varchar(255) PRIMARY KEY, lock_version bigint,
 state_version bigint NOT NULL CHECK(state_version>=0), conditions_json text NOT NULL
);
CREATE TABLE public.b_pending_proposal (
 id varchar(64) PRIMARY KEY, owner_id varchar(255) NOT NULL,
 base_version bigint NOT NULL CHECK(base_version>=0), operations_json text NOT NULL,
 status varchar(20) NOT NULL CHECK(status IN ('PENDING','APPLIED','CANCELLED')),
 expires_at timestamptz NOT NULL, lock_version bigint
);
CREATE INDEX idx_b_proposal_owner ON public.b_pending_proposal(owner_id);
CREATE TABLE public.b_recommendation_result (
 id varchar(64) PRIMARY KEY, owner_id varchar(255) NOT NULL, notice_id varchar(20) NOT NULL,
 notice_version varchar(64) NOT NULL, content_sha256 varchar(64) NOT NULL,
 site_id varchar(128) NOT NULL, posted_at varchar(10) NOT NULL,
 preference_version bigint NOT NULL CHECK(preference_version>=0),
 evaluated_at timestamptz NOT NULL,
 bucket varchar(20) NOT NULL CHECK(bucket IN ('recommend','review','ineligible','past','excluded','not_relevant','analysis_error')),
 reason varchar(600) NOT NULL, reason_codes varchar(600) NOT NULL,
 deadline_kind varchar(20) NOT NULL CHECK(deadline_kind IN ('specified','open_ended','not_applicable','unknown')),
 deadline_date varchar(10), deadline_time varchar(5), lock_version bigint,
 policy_revision varchar(128), origin varchar(16) NOT NULL DEFAULT 'core' CHECK(origin IN ('core','demo'))
);
CREATE INDEX idx_b_rec_owner_version ON public.b_recommendation_result(owner_id,preference_version);
CREATE TABLE public.b_recommendation_history (
 id varchar(64) PRIMARY KEY, run_id varchar(36) NOT NULL, result_id varchar(64) NOT NULL,
 owner_id varchar(255) NOT NULL, notice_id varchar(20) NOT NULL,
 notice_version varchar(64) NOT NULL, content_sha256 varchar(64) NOT NULL,
 site_id varchar(128) NOT NULL, posted_at varchar(10) NOT NULL, title varchar(500) NOT NULL,
 source_url varchar(2000) NOT NULL, preference_version bigint NOT NULL CHECK(preference_version>=0),
 evaluated_at timestamptz NOT NULL,
 bucket varchar(20) NOT NULL CHECK(bucket IN ('recommend','review','ineligible','past','excluded','not_relevant','analysis_error')),
 reason varchar(600) NOT NULL, reason_codes varchar(600) NOT NULL,
 deadline_kind varchar(20) NOT NULL CHECK(deadline_kind IN ('specified','open_ended','not_applicable','unknown')),
 deadline_date varchar(10), deadline_time varchar(5), decision_details_json text,
 origin varchar(16) NOT NULL CHECK(origin IN ('core','demo')), policy_revision varchar(128),
 CONSTRAINT uq_b_history_run_notice UNIQUE(run_id,notice_id)
);
CREATE INDEX idx_b_history_owner_time ON public.b_recommendation_history(owner_id,evaluated_at,id);
CREATE TABLE public.b_notice_analysis (
 id varchar(64) PRIMARY KEY, notice_id varchar(20) NOT NULL,
 analysis_revision varchar(256) NOT NULL, analysis_json text NOT NULL,
 updated_at timestamptz NOT NULL, lock_version bigint
);
CREATE TABLE public.b_recommendation_owner_link (
 owner_id varchar(255) PRIMARY KEY CHECK(owner_id<>'demo-user'),
 a_user_id bigint UNIQUE NOT NULL CHECK(a_user_id>0), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.b_recommendation_job (
 owner_id varchar(255) PRIMARY KEY CHECK(owner_id<>'demo-user'),
 generation bigint NOT NULL DEFAULT 1, completed_generation bigint NOT NULL DEFAULT 0,
 available_at timestamptz NOT NULL DEFAULT now(), last_checked_at timestamptz,
 attempts integer NOT NULL DEFAULT 0 CHECK(attempts>=0), last_error varchar(64),
 lease_token varchar(36), lease_until timestamptz,
 CHECK(completed_generation>=0 AND generation>=completed_generation),
 CHECK((lease_token IS NULL)=(lease_until IS NULL))
);
CREATE INDEX idx_b_rec_job_ready ON public.b_recommendation_job(available_at,owner_id)
 WHERE generation>completed_generation;
CREATE TABLE public.b_recommendation_worker_gate (
 id integer PRIMARY KEY CHECK(id=1), lease_token varchar(36), lease_until timestamptz,
 CHECK((lease_token IS NULL)=(lease_until IS NULL))
);
INSERT INTO public.b_recommendation_worker_gate(id) VALUES(1);
CREATE TABLE public.b_recommendation_daily_budget (
 day date PRIMARY KEY, attempts integer NOT NULL CHECK(attempts>=0)
);
CREATE TABLE public.b_recommendation_outbox (
 id varchar(64) PRIMARY KEY, owner_id varchar(255) NOT NULL CHECK(owner_id<>'demo-user'),
 notice_id bigint NOT NULL CHECK(notice_id>0), result_id varchar(64) NOT NULL,
 state varchar(16) NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','sent','skipped','failed')),
 attempts integer NOT NULL DEFAULT 0 CHECK(attempts>=0), available_at timestamptz NOT NULL DEFAULT now(),
 last_error varchar(64), lease_token varchar(36), lease_until timestamptz,
 CHECK((lease_token IS NULL)=(lease_until IS NULL))
);
CREATE INDEX idx_b_rec_outbox_ready ON public.b_recommendation_outbox(available_at,id) WHERE state='pending';
CREATE TABLE public.b_recommendation_deferred (
 id varchar(64) PRIMARY KEY, owner_id varchar(255) NOT NULL CHECK(owner_id<>'demo-user'),
 notice_id varchar(20) NOT NULL, notice_version varchar(64) NOT NULL,
 content_sha256 varchar(64) NOT NULL, site_id varchar(128) NOT NULL, posted_at varchar(10) NOT NULL,
 preference_version bigint NOT NULL CHECK(preference_version>=0), policy_revision varchar(128) NOT NULL,
 not_before timestamptz NOT NULL, reason varchar(32) NOT NULL CHECK(reason='lexical_no_hit')
);
CREATE INDEX idx_b_rec_deferred_scope ON public.b_recommendation_deferred(owner_id,preference_version,policy_revision,notice_id);

-- Supabase predefined anon/authenticated/service_role are assumed.
-- For plain PostgreSQL create equivalent test roles first, never login roles with public credentials.
CREATE ROLE b_recommendation_writer NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
GRANT USAGE ON SCHEMA public TO b_recommendation_writer;
DO $schema$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['b_user_preference','b_pending_proposal','b_recommendation_result',
  'b_recommendation_history','b_notice_analysis','b_recommendation_owner_link','b_recommendation_job',
  'b_recommendation_worker_gate','b_recommendation_daily_budget','b_recommendation_outbox','b_recommendation_deferred']
 LOOP
  EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('REVOKE ALL ON public.%I FROM PUBLIC,anon,authenticated,service_role',t);
 END LOOP;
 FOREACH t IN ARRAY ARRAY['b_user_preference','b_pending_proposal','b_recommendation_result',
  'b_notice_analysis','b_recommendation_job','b_recommendation_daily_budget','b_recommendation_outbox']
 LOOP
  EXECUTE format('GRANT SELECT,INSERT,UPDATE ON public.%I TO b_recommendation_writer',t);
  EXECUTE format('CREATE POLICY b_server_rw ON public.%I TO b_recommendation_writer USING(true) WITH CHECK(true)',t);
 END LOOP;
 FOREACH t IN ARRAY ARRAY['b_recommendation_history','b_recommendation_deferred']
 LOOP
  EXECUTE format('GRANT SELECT,INSERT ON public.%I TO b_recommendation_writer',t);
  EXECUTE format('CREATE POLICY b_server_read ON public.%I FOR SELECT TO b_recommendation_writer USING(true)',t);
  EXECUTE format('CREATE POLICY b_server_append ON public.%I FOR INSERT TO b_recommendation_writer WITH CHECK(true)',t);
 END LOOP;
END $schema$;
GRANT SELECT,UPDATE ON public.b_recommendation_worker_gate TO b_recommendation_writer;
CREATE POLICY b_server_rw ON public.b_recommendation_worker_gate TO b_recommendation_writer USING(true) WITH CHECK(true);
GRANT SELECT ON public.b_recommendation_owner_link TO b_recommendation_writer;
CREATE POLICY b_server_read ON public.b_recommendation_owner_link FOR SELECT TO b_recommendation_writer USING(true);
GRANT SELECT ON public.b_recommendation_result,public.b_recommendation_history TO service_role;
COMMIT;
