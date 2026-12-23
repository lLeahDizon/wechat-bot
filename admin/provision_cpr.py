"""Build the task-owned CPR read-only projection. Run only by the operator."""
import re

from diagnostics.protocol import SUBJECT_RE

# Keep the existing personal lookup separate. Only this aggregate can see
# unbound keys, and it never returns a key reference or an unbound row.
RANKING_SQL = """
CREATE OR REPLACE FUNCTION wechat_cpr.ranking(p_start timestamptz, p_end timestamptz)
RETURNS json LANGUAGE sql STABLE STRICT SECURITY DEFINER
SET search_path=pg_catalog,pg_temp AS $ranking$
    WITH bounds AS (
        -- A deleted key's retained usage can predate every surviving key.
        SELECT greatest(least((SELECT min(created_at) FROM public.client_api_keys),
                              (SELECT min(started_at) FROM public.request_analytics_facts)),
                        now()-make_interval(days=>coalesce(
                            (SELECT usage_retention_days::integer FROM public.runtime_settings LIMIT 1),31)))
               AS available_since
    ), totals AS (
        SELECT r.client_api_key_ref,coalesce(sum(r.total_tokens),0)::bigint AS total_tokens,
               sum(r.cost_amount) FILTER (WHERE r.cost_currency='USD') AS usd_amount,
               coalesce(bool_or(r.total_tokens>0 AND
                   (r.cost_currency IS DISTINCT FROM 'USD' OR r.cost_amount IS NULL)),false) AS cost_incomplete,
               coalesce(bool_or(r.cost_source='calculated' AND r.cost_currency='USD'),false) AS cost_estimated
        FROM public.request_analytics_facts r CROSS JOIN bounds t
        WHERE r.started_at>=greatest(p_start,t.available_since) AND r.started_at<least(p_end,now())
          AND r.client_api_key_ref ~ '[^[:space:]]'
        GROUP BY r.client_api_key_ref
    ), ranked AS (
        SELECT b.subject,t.total_tokens,t.usd_amount,t.cost_incomplete,t.cost_estimated,
               rank() OVER (ORDER BY t.total_tokens DESC) AS token_rank,
               CASE WHEN t.usd_amount>0 THEN rank() OVER (ORDER BY t.usd_amount DESC NULLS LAST) END AS usd_rank
        FROM totals t LEFT JOIN wechat_cpr.bindings b ON b.key_ref=t.client_api_key_ref
    ), members AS (
        SELECT r.* FROM ranked r JOIN wechat_cpr.subjects s USING(subject) WHERE s.available
    )
    SELECT json_build_object(
        'source','cpr','as_of',floor(extract(epoch FROM now()))::bigint,
        'covered_since',extract(epoch FROM t.available_since)::bigint,
        'coverage',CASE WHEN p_end<=t.available_since THEN 'unavailable'
                        WHEN p_start<t.available_since THEN 'partial' ELSE 'available' END,
        'token_items',ARRAY(
            SELECT json_build_object('subject',subject,'binding_available',true,
                                     'total_tokens',total_tokens,'global_rank',token_rank)
            FROM members WHERE total_tokens>0 ORDER BY token_rank,subject LIMIT 10),
        'usd_items',ARRAY(
            SELECT json_build_object('subject',subject,'binding_available',true,
                                     'usd_amount',usd_amount::text,'global_rank',usd_rank,
                                     'cost_incomplete',cost_incomplete,'cost_estimated',cost_estimated)
            FROM members WHERE usd_amount>0 OR cost_incomplete
            ORDER BY usd_rank NULLS LAST,subject LIMIT 10),
        'other_totals',(
            SELECT json_build_object('total_tokens',coalesce(sum(total_tokens),0)::bigint,
                                     'usd_amount',sum(usd_amount)::text,
                                     'cost_incomplete',coalesce(bool_or(cost_incomplete),false),
                                     'cost_estimated',coalesce(bool_or(cost_estimated),false))
            FROM ranked WHERE subject IS NULL))
    FROM bounds t
$ranking$;
REVOKE ALL ON FUNCTION wechat_cpr.ranking(timestamptz,timestamptz) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION wechat_cpr.ranking(timestamptz,timestamptz) TO wechat_cpr_ro;
"""


def ranking_upgrade_sql():
    """Add the ranking function to an existing installation without rebinding keys."""
    return "BEGIN; SET LOCAL lock_timeout='1s'; SET LOCAL statement_timeout='8s';\n" + RANKING_SQL + "COMMIT;\n"


def setup_sql(bindings, account, password):
    if (not bindings or len(set(bindings.values())) != len(bindings)
            or not all(SUBJECT_RE.fullmatch(subject) and re.fullmatch(r'key_[a-z0-9]+', key)
                       for subject, key in bindings.items())
            or not re.fullmatch(r'acct_[a-z0-9]+', account)
            or not re.fullmatch(r'[a-f0-9]{48}', password)):
        raise ValueError('invalid_cpr_binding')
    rows = ','.join(f"('{subject}','{key}')" for subject,key in sorted(bindings.items()))
    return f"""
BEGIN;
SET LOCAL statement_timeout='8s';
SET LOCAL lock_timeout='1s';
CREATE ROLE wechat_cpr_ro LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION
    CONNECTION LIMIT 4 PASSWORD '{password}';
ALTER ROLE wechat_cpr_ro SET default_transaction_read_only=on;
CREATE SCHEMA wechat_cpr;
REVOKE ALL ON SCHEMA wechat_cpr FROM PUBLIC;
CREATE TABLE wechat_cpr.bindings(subject text PRIMARY KEY, key_ref text UNIQUE NOT NULL);
INSERT INTO wechat_cpr.bindings VALUES {rows};
CREATE VIEW wechat_cpr.subjects AS
SELECT b.subject,coalesce(k.enabled AND (k.starts_at IS NULL OR k.starts_at<=now())
    AND (k.expires_at IS NULL OR k.expires_at>now()),false) AS available
FROM wechat_cpr.bindings b LEFT JOIN public.client_api_keys k ON k.id=b.key_ref;
CREATE VIEW wechat_cpr.coverage AS
SELECT greatest((SELECT min(created_at) FROM public.client_api_keys),
               now()-make_interval(days=>coalesce((SELECT usage_retention_days::integer FROM public.runtime_settings LIMIT 1),31)))
       AS available_since;
CREATE FUNCTION wechat_cpr.usage(p_start timestamptz, p_end timestamptz)
RETURNS TABLE(subject text, binding_available boolean, total_tokens bigint, usd_amount text,
              cost_incomplete boolean, cost_estimated boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $usage$
    SELECT b.subject,s.available,coalesce(sum(r.total_tokens),0)::bigint,
           sum(r.cost_amount) FILTER (WHERE r.cost_currency='USD')::text,
           coalesce(bool_or(r.total_tokens>0 AND
               (r.cost_currency IS DISTINCT FROM 'USD' OR r.cost_amount IS NULL)),false),
           coalesce(bool_or(r.cost_source='calculated' AND r.cost_currency='USD'),false)
    FROM wechat_cpr.bindings b JOIN wechat_cpr.subjects s ON s.subject=b.subject
    CROSS JOIN wechat_cpr.coverage t
    LEFT JOIN public.request_analytics_facts r ON r.client_api_key_ref=b.key_ref AND s.available
        AND r.started_at>=greatest(p_start,t.available_since)
        AND r.started_at<least(p_end,now())
    GROUP BY b.subject,s.available
$usage$;
REVOKE ALL ON FUNCTION wechat_cpr.usage(timestamptz,timestamptz) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION wechat_cpr.usage(timestamptz,timestamptz) TO wechat_cpr_ro;
{RANKING_SQL}
CREATE VIEW wechat_cpr.quota AS
SELECT 1 AS record_order,1 AS eligible_records,1 AS identity_count,0 AS unidentified_records,
       CASE WHEN a.plan_type IN ('free','go','plus','prolite','pro','promax','team','business','enterprise')
            THEN a.plan_type END AS plan_code,
       extract(epoch FROM a.quota_observed_at)::double precision AS sampled_at,
       (s.w->>'reset_at')::double precision AS short_reset_at,
       (s.w->>'used_percent')::numeric AS short_used_percent,
       (s.w->>'limit_window_seconds')::integer / 60 AS short_window_minutes,
       (l.w->>'reset_at')::double precision AS weekly_reset_at,
       (l.w->>'used_percent')::numeric AS weekly_used_percent,
       (l.w->>'limit_window_seconds')::integer / 60 AS weekly_window_minutes,
       jsonb_typeof(a.provider_quota_json->'credits')='object' AS points_present,
       (a.provider_quota_json#>>'{{credits,has_credits}}')::boolean AS points_available,
       (a.provider_quota_json#>>'{{credits,unlimited}}')::boolean AS points_unlimited,
       (a.provider_quota_json#>>'{{credits,balance}}')::numeric AS points_balance,
       extract(epoch FROM a.quota_observed_at)::double precision AS points_sampled_at
FROM public.provider_accounts a
LEFT JOIN LATERAL (
    SELECT w FROM (VALUES (a.provider_quota_json#>'{{rate_limits_by_limit_id,codex,primary_window}}'),
                          (a.provider_quota_json#>'{{rate_limits_by_limit_id,codex,secondary_window}}')) j(w)
    WHERE (w->>'limit_window_seconds')::integer BETWEEN 60 AND 86399 LIMIT 1
) s ON true
LEFT JOIN LATERAL (
    SELECT w FROM (VALUES (a.provider_quota_json#>'{{rate_limits_by_limit_id,codex,primary_window}}'),
                          (a.provider_quota_json#>'{{rate_limits_by_limit_id,codex,secondary_window}}')) j(w)
    WHERE (w->>'limit_window_seconds')::integer BETWEEN 86400 AND 31536000
    ORDER BY (w->>'limit_window_seconds')::integer DESC LIMIT 1
) l ON true
WHERE a.id='{account}' AND a.enabled AND a.provider_kind='openai';
GRANT USAGE ON SCHEMA wechat_cpr TO wechat_cpr_ro;
GRANT SELECT ON wechat_cpr.coverage,wechat_cpr.quota TO wechat_cpr_ro;
COMMIT;
"""
