"""Create only the anonymous quota view using the existing read-only role."""

import re

from guard.account_quota import PLAN_LABELS

from .provision_diagnostics import MARKER

VIEW_MARKER = MARKER + "-account-quota-v1"
ELIGIBLE = "a.deleted_at IS NULL AND a.platform='openai' AND a.type='oauth' AND a.status='active' AND a.schedulable"
ACCOUNT_ID = "nullif(btrim(a.credentials->>'chatgpt_account_id'),'')"
USER_ID = "nullif(btrim(a.credentials->>'chatgpt_user_id'),'')"
IDENTITY = f"""CASE WHEN jsonb_typeof(a.credentials->'chatgpt_account_id')='string'
 AND jsonb_typeof(a.credentials->'chatgpt_user_id')='string'
 AND {ACCOUNT_ID} IS NOT NULL AND {USER_ID} IS NOT NULL
 THEN encode(sha256(convert_to(jsonb_build_array({ACCOUNT_ID},{USER_ID})::text,'UTF8')),'hex') END"""


def binding_sql(second_name):
    """Establish the initial slots using the unique named new authorization."""
    if not isinstance(second_name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}", second_name):
        raise ValueError("invalid_second_account_name")
    return f"""BEGIN READ ONLY; SET LOCAL statement_timeout='3s';
WITH known AS (
 SELECT {IDENTITY} AS identity, lower(btrim(a.name))='{second_name.lower()}' AS named_second
 FROM public.accounts a WHERE {ELIGIBLE}
), scope AS (
 SELECT count(DISTINCT identity) AS identities, count(*) FILTER (WHERE identity IS NULL) AS unknown,
        count(*) FILTER (WHERE named_second) AS second_matches,
        max(identity) FILTER (WHERE named_second) AS second_identity FROM known
)
SELECT CASE WHEN identities=2 AND unknown=0 AND second_matches=1 THEN json_build_array(
 (SELECT min(identity) FROM known WHERE identity<>second_identity), second_identity) ELSE 'null'::json END
FROM scope;
ROLLBACK;"""


def validate_bindings(bindings):
    if (not isinstance(bindings, (list, tuple)) or len(bindings) != 2
            or any(not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value) for value in bindings)
            or bindings[0] == bindings[1]):
        raise ValueError("two_distinct_quota_bindings_required")
    return bindings


def _number(key, integer=False):
    value = "a.extra->>'" + key + "'"
    regex = "^[0-9]{1,8}$" if integer else "^[0-9]{1,3}(\\.[0-9]{1,8})?$"
    cast = "integer" if integer else "numeric"
    return f"CASE WHEN {value} ~ '{regex}' THEN ({value})::{cast} END"


def _stamp(key):
    value = "a.extra->>'" + key + "'"
    regex = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,9})?(Z|[+-][0-9]{2}:[0-9]{2})$"
    return f"CASE WHEN {value} ~ '{regex}' THEN {value} END"


def view_sql(bindings=None):
    columns = [_stamp("codex_usage_updated_at") + " AS sampled_at"]
    for prefix, upstream in [("short", "5h"), ("weekly", "7d")]:
        columns.extend(
            [
                _number(f"codex_{upstream}_used_percent")
                + f" AS {prefix}_used_percent",
                _number(f"codex_{upstream}_window_minutes", True)
                + f" AS {prefix}_window_minutes",
                _stamp(f"codex_{upstream}_reset_at") + f" AS {prefix}_reset_at",
            ]
        )
    snapshot = "a.extra->'codex_reset_credit_snapshot'"
    count = f"{snapshot}->>'available_count'"
    credits = f"{snapshot}->'credits'"
    expiry = "credit->>'expires_at'"
    stamp_regex = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,9})?(Z|[+-][0-9]{2}:[0-9]{2})$"
    columns.extend(
        [
            f"coalesce(jsonb_typeof({snapshot})='object',false) AS reset_credit_snapshot_present",
            f"CASE WHEN {count} ~ '^[0-9]{{1,2}}$' THEN ({count})::integer END AS reset_credit_count",
            f"CASE WHEN jsonb_typeof({credits})='array' THEN CASE WHEN jsonb_array_length({credits})<=32 THEN "
            f"(SELECT coalesce(jsonb_agg(CASE WHEN {expiry} ~ '{stamp_regex}' THEN {expiry} END),'[]'::jsonb) "
            f"FROM jsonb_array_elements({credits}) credit) END END AS reset_credit_expirations",
        ]
    )
    points = "a.extra->'codex_credits_snapshot'"
    details = f"{points}->'credits'"
    balance = f"btrim({details}->>'balance')"
    sampled = f"{points}->>'fetched_at'"
    order = "ORDER BY a.id" if bindings is None else "PARTITION BY a.account_slot ORDER BY a.id"
    columns.extend([
        f"row_number() OVER ({order}) AS record_order",
        f"coalesce(jsonb_typeof({details})='object',false) AS points_present",
        f"CASE WHEN jsonb_typeof({details}->'has_credits')='boolean' THEN ({details}->>'has_credits')::boolean END AS points_available",
        f"CASE WHEN jsonb_typeof({details}->'unlimited')='boolean' THEN ({details}->>'unlimited')::boolean END AS points_unlimited",
        f"CASE WHEN jsonb_typeof({details}->'balance')='string' AND {balance} ~ '^[0-9]{{1,15}}(\\.[0-9]{{1,12}})?$' THEN {balance} END AS points_balance",
        f"CASE WHEN {sampled} ~ '^[0-9]{{1,12}}$' THEN ({sampled})::bigint END AS points_sampled_at",
    ])
    if bindings is None:
        projection = ",\n ".join(columns)
        selection = f"""WITH eligible AS (
 SELECT a.id,a.extra,
  CASE WHEN jsonb_typeof(a.credentials->'chatgpt_account_id')='string' THEN {ACCOUNT_ID} END AS account_identity,
  CASE WHEN jsonb_typeof(a.credentials->'chatgpt_user_id')='string' THEN {USER_ID} END AS user_identity
 FROM public.accounts a WHERE {ELIGIBLE}
), scope AS (
 SELECT count(*) AS eligible_records,
  count(DISTINCT (account_identity,user_identity)) FILTER(WHERE account_identity IS NOT NULL AND user_identity IS NOT NULL) AS identity_count,
  count(*) FILTER(WHERE account_identity IS NULL OR user_identity IS NULL) AS unidentified_records FROM eligible
) SELECT scope.eligible_records,scope.identity_count,scope.unidentified_records,
 {projection}
FROM eligible a CROSS JOIN scope;"""
    else:
        first, second = validate_bindings(bindings)
        plan_codes = ",".join(f"'{code}'" for code in PLAN_LABELS)
        columns.extend([
            "a.account_slot",
            "CASE WHEN a.plan_code='chatgptpro' THEN 'pro' "
            f"WHEN a.plan_code IN ({plan_codes}) THEN a.plan_code END AS plan_code",
        ])
        projection = ",\n ".join(columns)
        selection = f"""WITH bound(account_slot, fingerprint) AS (
 VALUES (1,'{first}'),(2,'{second}')
), eligible AS (
 SELECT a.id,a.extra,b.account_slot,
  regexp_replace(lower(btrim(a.credentials->>'plan_type')),'[[:space:]_-]+','','g') AS plan_code
 FROM public.accounts a JOIN bound b ON b.fingerprint=({IDENTITY})
 WHERE {ELIGIBLE}
) SELECT count(*) OVER (PARTITION BY a.account_slot) AS eligible_records,
 1::bigint AS identity_count, 0::bigint AS unidentified_records,
 {projection}
FROM eligible a;"""
    return f"""BEGIN;
SET LOCAL lock_timeout='1s'; SET LOCAL statement_timeout='5s';
DO $guard$ BEGIN
 IF (SELECT obj_description(oid,'pg_namespace') FROM pg_namespace WHERE nspname='bot_diagnostics') IS DISTINCT FROM '{MARKER}'
 OR (SELECT shobj_description(oid,'pg_authid') FROM pg_roles WHERE rolname='bot_diagnostics_ro') IS DISTINCT FROM '{MARKER}' THEN
  RAISE EXCEPTION 'quota_role_or_schema_mismatch';
 END IF;
 IF to_regclass('bot_diagnostics.account_quota') IS NOT NULL AND
    obj_description(to_regclass('bot_diagnostics.account_quota'),'pg_class') IS DISTINCT FROM '{VIEW_MARKER}' THEN
  RAISE EXCEPTION 'quota_view_collision';
 END IF;
END $guard$;
CREATE OR REPLACE VIEW bot_diagnostics.account_quota WITH (security_barrier=true) AS
{selection}
COMMENT ON VIEW bot_diagnostics.account_quota IS '{VIEW_MARKER}';
REVOKE ALL ON bot_diagnostics.account_quota FROM PUBLIC;
GRANT SELECT ON bot_diagnostics.account_quota TO bot_diagnostics_ro;
COMMIT;
"""
