"""Create the anonymous CPR quota view from active OAuth accounts.

The view runs in the CPR database. Identity matching and account numbering
happen inside PostgreSQL, and only bounded, non-identifying quota fields are
projected to the existing ``wechat_cpr_ro`` reader.
"""

from guard.account_quota import PLAN_LABELS

VIEW_MARKER = "sub2api-wechat-cpr-account-quota-v2"
MAX_ACCOUNTS = 8
MAX_RECORDS_PER_ACCOUNT = 16
ELIGIBLE = (
    "a.enabled AND a.provider_kind='openai' AND a.authentication_kind='oauth' "
    "AND NOT coalesce(a.quota_paused,false)"
)
ACCOUNT_ID = "nullif(btrim(a.upstream_account_id),'')"
USER_ID = "nullif(btrim(a.upstream_user_id),'')"
IDENTITY = f"""CASE WHEN {ACCOUNT_ID} IS NOT NULL AND {USER_ID} IS NOT NULL
 THEN encode(sha256(convert_to(jsonb_build_array({ACCOUNT_ID},{USER_ID})::text,'UTF8')),'hex') END"""
PLAN_CODE = "regexp_replace(lower(btrim(a.plan_type)),'[[:space:]_-]+','','g')"
KNOWN_PLAN_CODES = ",".join(f"'{code}'" for code in PLAN_LABELS)


def view_sql(bindings=None):
    """Return the dynamic CPR view definition.

    ``bindings`` is retained as a compatibility argument for old operator
    callers. It is rejected so a stale two-slot rollout cannot pin the view.
    """
    if bindings is not None:
        raise ValueError("dynamic_quota_view_does_not_accept_bindings")

    columns = ["e.quota_observed_epoch AS sampled_at"]
    columns.extend(
        [
            "CASE WHEN jsonb_typeof(e.short_window)='object' AND e.short_window->>'reset_at' ~ '^[0-9]+(\\.[0-9]+)?$' THEN (e.short_window->>'reset_at')::double precision END AS short_reset_at",
            "CASE WHEN jsonb_typeof(e.short_window)='object' AND e.short_window->>'used_percent' ~ '^[0-9]{1,3}(\\.[0-9]{1,8})?$' THEN (e.short_window->>'used_percent')::numeric END AS short_used_percent",
            "CASE WHEN jsonb_typeof(e.short_window)='object' AND e.short_window->>'limit_window_seconds' ~ '^[0-9]{1,8}$' THEN ((e.short_window->>'limit_window_seconds')::integer / 60) END AS short_window_minutes",
            "CASE WHEN jsonb_typeof(e.weekly_window)='object' AND e.weekly_window->>'reset_at' ~ '^[0-9]+(\\.[0-9]+)?$' THEN (e.weekly_window->>'reset_at')::double precision END AS weekly_reset_at",
            "CASE WHEN jsonb_typeof(e.weekly_window)='object' AND e.weekly_window->>'used_percent' ~ '^[0-9]{1,3}(\\.[0-9]{1,8})?$' THEN (e.weekly_window->>'used_percent')::numeric END AS weekly_used_percent",
            "CASE WHEN jsonb_typeof(e.weekly_window)='object' AND e.weekly_window->>'limit_window_seconds' ~ '^[0-9]{1,8}$' THEN ((e.weekly_window->>'limit_window_seconds')::integer / 60) END AS weekly_window_minutes",
        ]
    )
    credits = "e.extra->'credits'"
    reset_credits = "e.extra->'rate_limit_reset_credits'"
    balance = f"btrim({credits}->>'balance')"
    columns.extend(
        [
            f"coalesce(jsonb_typeof({reset_credits})='object',false) AS reset_credit_snapshot_present",
            f"CASE WHEN {reset_credits}->>'available_count' ~ '^[0-9]{{1,2}}$' THEN ({reset_credits}->>'available_count')::integer END AS reset_credit_count",
            f"CASE WHEN jsonb_typeof({reset_credits})='object' THEN '[]'::jsonb END AS reset_credit_expirations",
            "e.identity_records AS eligible_records",
            "e.record_order",
            f"coalesce(jsonb_typeof({credits})='object',false) AS points_present",
            f"CASE WHEN jsonb_typeof({credits}->'has_credits')='boolean' THEN ({credits}->>'has_credits')::boolean END AS points_available",
            f"CASE WHEN jsonb_typeof({credits}->'unlimited')='boolean' THEN ({credits}->>'unlimited')::boolean END AS points_unlimited",
            f"CASE WHEN jsonb_typeof({credits}->'balance')='string' AND {balance} ~ '^[0-9]{{1,15}}(\\.[0-9]{{1,12}})?$' THEN {balance} END AS points_balance",
            "e.quota_observed_epoch AS points_sampled_at",
            "e.account_slot",
            "e.plan_code",
        ]
    )
    projection = ",\n ".join(columns)
    selection = f"""WITH eligible AS (
 SELECT a.id,a.created_at,a.provider_quota_json AS extra,
  extract(epoch FROM a.quota_observed_at)::double precision AS quota_observed_epoch,
  CASE WHEN jsonb_typeof(a.provider_quota_json->'rate_limits_by_limit_id'->'codex'->'primary_window')='object'
    THEN a.provider_quota_json->'rate_limits_by_limit_id'->'codex'->'primary_window' END AS primary_window,
  CASE WHEN jsonb_typeof(a.provider_quota_json->'rate_limits_by_limit_id'->'codex'->'secondary_window')='object'
    THEN a.provider_quota_json->'rate_limits_by_limit_id'->'codex'->'secondary_window' END AS secondary_window,
  {ACCOUNT_ID} AS account_identity,
  {USER_ID} AS user_identity,
  {PLAN_CODE} AS raw_plan_code
 FROM provider_accounts a WHERE {ELIGIBLE}
), normalized AS (
 SELECT e.*,
  CASE WHEN account_identity IS NOT NULL AND user_identity IS NOT NULL
   THEN encode(sha256(convert_to(jsonb_build_array(account_identity,user_identity)::text,'UTF8')),'hex') END AS identity_fingerprint,
  (SELECT j.w FROM (VALUES (e.primary_window),(e.secondary_window)) j(w)
   WHERE jsonb_typeof(j.w)='object'
     AND j.w->>'limit_window_seconds' ~ '^[0-9]{{1,8}}$'
     AND (j.w->>'limit_window_seconds')::integer BETWEEN 60 AND 86399 LIMIT 1) AS short_window,
  (SELECT j.w FROM (VALUES (e.primary_window),(e.secondary_window)) j(w)
   WHERE jsonb_typeof(j.w)='object'
     AND j.w->>'limit_window_seconds' ~ '^[0-9]{{1,8}}$'
     AND (j.w->>'limit_window_seconds')::integer BETWEEN 86400 AND 31536000
   ORDER BY (j.w->>'limit_window_seconds')::integer DESC LIMIT 1) AS weekly_window
 FROM eligible e
), identity_groups AS (
 SELECT identity_fingerprint,
  row_number() OVER (ORDER BY min(created_at) NULLS LAST,min(id))::integer AS account_slot,
  count(*)::integer AS eligible_records
 FROM normalized
 WHERE identity_fingerprint IS NOT NULL
 GROUP BY identity_fingerprint
), bounded_groups AS (
 SELECT * FROM identity_groups WHERE account_slot <= {MAX_ACCOUNTS}
), scope AS (
 SELECT count(*)::integer AS eligible_records_total,
  count(DISTINCT identity_fingerprint)::integer AS identity_count,
  count(*) FILTER (WHERE identity_fingerprint IS NULL)::integer AS unidentified_records,
  (count(DISTINCT identity_fingerprint) > {MAX_ACCOUNTS}) AS account_limit_exceeded
 FROM normalized
), with_slots AS (
 SELECT n.*,g.account_slot,g.eligible_records AS identity_records
 FROM normalized n JOIN bounded_groups g ON g.identity_fingerprint=n.identity_fingerprint
), plan_ranked AS (
 SELECT account_slot,
  CASE WHEN raw_plan_code='chatgptpro' THEN 'pro'
   WHEN raw_plan_code IN ({KNOWN_PLAN_CODES}) THEN raw_plan_code END AS plan_code,
  row_number() OVER (PARTITION BY account_slot ORDER BY created_at DESC NULLS LAST,id DESC) AS latest
 FROM with_slots
), latest_plan AS (
 SELECT account_slot,plan_code FROM plan_ranked WHERE latest=1
), ranked AS (
 SELECT w.*,
  row_number() OVER (PARTITION BY w.account_slot ORDER BY w.id)::integer AS record_order,
  row_number() OVER (PARTITION BY w.account_slot ORDER BY w.id DESC)::integer AS latest_record_order,
  l.plan_code,
  s.identity_count,s.unidentified_records,s.account_limit_exceeded,
  s.identity_count AS account_count
 FROM with_slots w
 JOIN latest_plan l ON l.account_slot=w.account_slot
 CROSS JOIN scope s
), limited AS (
 SELECT * FROM ranked
 WHERE record_order=1 OR latest_record_order < {MAX_RECORDS_PER_ACCOUNT}
), projected AS (
 SELECT s.identity_count AS account_count,1 AS identity_count,s.unidentified_records,
  s.account_limit_exceeded,
  l.id,l.extra,l.quota_observed_epoch,l.short_window,l.weekly_window,
  l.account_slot,l.plan_code,l.record_order,l.identity_records
 FROM scope s LEFT JOIN limited l ON true
 WHERE l.id IS NOT NULL
 ORDER BY l.account_slot,l.record_order
), sentinel AS (
 SELECT s.identity_count AS account_count,s.identity_count,s.unidentified_records,
  s.account_limit_exceeded,
  NULL::text AS id,NULL::jsonb AS extra,NULL::double precision AS quota_observed_epoch,
  NULL::jsonb AS short_window,NULL::jsonb AS weekly_window,NULL::integer AS account_slot,
  NULL::text AS plan_code,NULL::integer AS record_order,NULL::integer AS identity_records
 FROM scope s
 WHERE s.identity_count=0
)
SELECT account_count,identity_count,unidentified_records,account_limit_exceeded,
 {projection}
FROM (
 SELECT * FROM projected
 UNION ALL
 SELECT * FROM sentinel
) e;"""
    return f"""BEGIN;
SET LOCAL lock_timeout='1s'; SET LOCAL statement_timeout='5s';
DO $guard$ BEGIN
 IF to_regclass('wechat_cpr.quota') IS NULL
 OR to_regclass('provider_accounts') IS NULL
 OR NOT has_schema_privilege('wechat_cpr_ro','wechat_cpr','USAGE') THEN
  RAISE EXCEPTION 'cpr_quota_role_or_schema_mismatch';
 END IF;
 IF obj_description(to_regclass('wechat_cpr.quota'),'pg_class') IS NOT NULL
    AND obj_description(to_regclass('wechat_cpr.quota'),'pg_class') IS DISTINCT FROM '{VIEW_MARKER}' THEN
  RAISE EXCEPTION 'cpr_quota_view_collision';
 END IF;
END $guard$;
DROP VIEW IF EXISTS wechat_cpr.quota;
CREATE VIEW wechat_cpr.quota WITH (security_barrier=true) AS
{selection}
COMMENT ON VIEW wechat_cpr.quota IS '{VIEW_MARKER}';
REVOKE ALL ON wechat_cpr.quota FROM PUBLIC;
GRANT USAGE ON SCHEMA wechat_cpr TO wechat_cpr_ro;
GRANT SELECT ON wechat_cpr.quota TO wechat_cpr_ro;
COMMIT;
"""
