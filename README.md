# WeChat Bot

Source for an AstrBot-based WeChat group assistant connected to Sub2API.

The bot supports general question answering, public web research, League of Legends knowledge, read-only service diagnostics, reminders, usage summaries, and investment research. Runtime credentials, group bindings, and deployment evidence are supplied separately and are not part of this repository.

Run the offline test suite with:

```sh
python3 -m pip install -r plugin/requirements.txt
python3 -B -m unittest discover -s tests
```

Public research can extract text from PDFs up to the existing 2 MiB download limit, 40 pages, and 40,000 characters. Parsing stays within the per-page fetch deadline; encrypted, image-only, or otherwise unreadable PDFs remain unsupported, and truncated reports are labeled partial. PDF bytes are processed in memory and are not cached.

The Native WeChat adapter under `vendor/astrbot_plugin_wechat_native` is vendored from its upstream project; its license is included with the source. Use `config/policy.example.json` as a template. The runtime `config/policy.json` is ignored and must be supplied separately.

CPR can supply model responses and the group’s member usage and account quota.
The model receives its own runtime Key, and public search keeps its separate
credential. The CPR query role can read limited views and call fixed aggregate
functions. An operator provisions them with private, pinned CPR IDs using
`admin/provision_cpr.py`. Historical answers cover CPR records within its
configured retention, and fees may include estimates or missing prices.

## AIHOT group briefs

In the configured group, mention the bot from the member list and ask
`今天 AI 圈有啥`, `这周 Codex 更新了什么`, `现在最热的 AI 事件`, or `AI 日报`.
This integration is for internal, noncommercial group discussion. It does
not publish news on a schedule. The first reply uses the [AIHOT API](https://aihot.news/agent)
and local selection only. It shows up to three original summaries with sources
and Beijing timestamps, prioritizing developer news for general questions.
Ask for a specific count to get up to six. Today starts at Beijing midnight,
recent means the last 24 hours, and daily reports show the actual issue date.
Keyword search covers seven days. If a regular search has no usable results,
the bot may label and show results from official public feeds. Naming AIHOT
explicitly restricts the answer to AIHOT.

Mention the bot again with `第 2 条原文` to get the source link, or ask
`第 2 条值得升级吗` for analysis. Numbering refers to a successfully sent brief
and stays in memory for 15 minutes. A quoted brief takes priority, then the
asker's latest brief, then a single unambiguous brief in the group. Quote the
original message when several briefs are active. Expired or missing references
need a new title or brief. Restarting the plugin clears these associations.

Only deeper questions can request official sources and model analysis. The
news route passes fixed product keywords to search and public evidence to the
model. Group messages, code, member details and credentials stay out of those
requests. Treat missing official evidence as a limitation of the analysis.

## Group usage rankings

Mention the bot and ask for `Token排行` or `费用排行` to get both boards for
today in Beijing time, or include a date or range. Each board shows up to ten
eligible members. The number in parentheses ranks that member among all keys
with usage for the same metric and period, including service keys and retained
records for deleted keys. Ties use the original totals before display rounding
and share a place (1, 1, 3). Fees use priced USD amounts. Unpriced usage gets
a warning and no fee rank when the amount is unknown.

The final two totals cover keys outside the complete binding list. A member
outside the top ten or with a disabled binding stays out of those totals.
Records without a usable key reference are excluded. The bot receives no
individual entries for unbound keys. Personal queries still use the original
member lookup.

For an existing CPR installation, apply the SQL returned by
`admin.provision_cpr.ranking_upgrade_sql()` as the provisioning owner before
loading the updated query service and bot. The script adds the ranking function
without recreating roles or bindings. Fresh installs use `setup_sql()`.
To run the database tests with a cached `postgres:18-bookworm` image, use
`BOT_TEST_POSTGRES=1 python3 -B -m unittest discover -s tests`. The tests create
and remove a separate container with networking disabled.

## Source synchronization

This private GitHub repository is the durable source copy. Server-side code fixes must be brought back here, verified, committed, and pushed; planned changes should be developed from this repository. See `AGENTS.md`. Record user-facing changes in `CHANGELOG.md`.

## Storage warning stability

The monitor emits the 1 GiB bot-data warning only after two consecutive valid
samples at or above the threshold. A normal or unavailable sample interrupts a
pending warning; a 2 GiB sample immediately opens or upgrades a critical alert.
Two valid below-threshold samples are still needed for recovery. The independent
maintenance collector retains its immediate 2 GiB and low-disk stop protection.

On 2026-11-20 this change was verified with 406 local tests, including isolated
spikes, consecutive warnings, missing samples, critical escalation and existing
maintenance thresholds. Correctness lint, diff review and a task-diff secret
scan passed; browser E2E is not applicable. Working commit `dc3449c` was merged
into the user-selected `main` source as `c194a18` and pushed under
`automatic_source_policy`. The verified deployment restarted only the query
service once; a server-side fixture reproduced the threshold cases without model
calls or group messages. Runtime monitor state, configuration, other containers
and Native login were preserved. Receipt and rollback evidence remain on the
server outside Git; future naturally occurring spikes remain observational.

## Passive risk diagnostics

True mentions may request passive host/Sub2API risk checks. Fixed readers expose anonymous
listener counts, UFW policy/rule counts, bounded SSH authentication event counts, declared
container version tags, task-owned archive metadata, and retained host metric summaries.
No model-supplied shell, SQL, path or network target is accepted. Raw log lines, addresses,
ports, account identifiers, registry names and archive names do not leave the readers.
An SSH failure is a signal, not proof of intrusion; local listeners do not prove public
reachability, UFW does not cover cloud security groups, version tags do not verify binaries
or vulnerability applicability, and archives do not prove backup coverage or recoverability.
There is no active scan or additional automatic risk alert.
When the protected query service cannot run UFW status, the reader aggregates fixed
UFW configuration files instead. It reports partial coverage and an unknown live
kernel state, without weakening the service's filesystem protection or creating locks.

Diagnostics default to 15 minutes. `traffic`, `events`, `ssh`, and `history` accept integer
`range_start_epoch`/`range_end_epoch` for retained historical data. Current gateway logs
are limited to an 8 MiB tail, SSH journal output to 5,000 rows/1 MiB, and metric history
to 1,000 samples. Coverage, truncation and unavailable data remain explicit. Database
reads retain the read-only role, transaction and statement timeout; time ranges do not
grant access to additional tables. Instantaneous host/service readers cannot reconstruct
past state. Existing member usage date ranges and accounting remain unchanged.

The production diagnostic entry uses a disposable worker with a hard 60-second parent
timeout, at most ten fixed queries and four model calls, including follow-up planning.
Other workflow budgets stay independent. Shared Responses requests, including
weekly summaries and AIHOT analysis, use `gpt-6-luna` with `medium` reasoning.
Standalone web searches use `gpt-6.1-sol` with `medium` reasoning on a separate
gateway. Server-side routing determines the actual upstream model. Verify it
against request records when testing a real mention. Local replies and initial
AIHOT briefs do not invoke either model. A killed in-flight request may still be
charged upstream, and its final usage is unavailable to this worker.

Implementation checkpoint `botReadonlyRisk20261120`: source delivery target is `main`
in the original `work/wechat-bot` checkout; isolated work is
`feature/botReadonlyRiskSession1_20261120`, based on `720971a`.
Checklist: 5/5 implementation/runtime checks complete: (1) baseline/isolation;
(2) fixed readers and limits; (3) model/controller and compatibility verification;
(4) verification, review and source push; (5) deployment and runtime verification.
Current repository suite: 402 passed. The server's older suite ran 340 tests after
the patch versus 329 from the backup, with the same five pre-existing failures in
legacy ranking/unit expectations and no added failures. This comparison does not
turn those stale server tests into passing tests. Ruff correctness checks and the
task diff's sensitive-information scan passed; browser E2E is not applicable.
Source commit/push authorization: `automatic_source_policy`, with `main` as the
explicit user-selected delivery target. Deployment verification and true-mention
acceptance are separate from source delivery.
Working commits `155439a` and `ded4da8` were merged back into `main` as `5d51de5`
and `4e05e1a` and pushed. The original main checkout stayed clean at each merge.
Runtime verification passed for all six new readers, the isolated no-key worker
smoke test and the actual high-effort request payload. Native stayed online;
the cursor did not regress and uncertain receipts, bindings, private configuration,
and protected service start times were preserved. The query service was restarted
twice (including the verified UFW fallback correction), AstrBot once, Native never.
The operator receipt is `admin-evidence/readonly-risk-20261120.json` on the server;
it and rollback archives are excluded from Git. On 2026-11-20, the user confirmed
both the server-risk question and the public-web question received correct replies.
The two most recent group delivery records, at 17:06 and 17:07 Beijing, are
`replied`, with Native send receipts `accepted`; no message text was used to match
them to the two questions. Four bot-key records in the same test period show
requested and upstream `gpt-6.1-sol` with `high` effort; one other record has a
null effort and its effective effort remains unverified. No message bodies or
member identities are retained in this record.
Preserve Native login/cursor/history/bindings and uncertain-send state when loading changes.

## Investment failure diagnostics

Investment model failures retain only a normalized error code and timestamp in the existing delivery metadata for up to seven days. From the deployed source directory, operators can run `python3 admin/model_failures.py --limit 20` to read them. The output omits message text, sender IDs, and credentials.

## Upstream account quota

CPR supplies the stored account snapshot. Alongside a successful account
query the bot checks AIHOT's recent Codex announcements, cached in memory
for ten minutes. Only explicit team posts qualify. A pending extra reset
appears until its announced deadline. A confirmed manual reset card appears
separately on the Beijing calendar day of confirmation. Unclear eligibility
is labeled. A public announcement cannot establish receipt on any account.
If the feed fails or lacks applicable evidence, the usual reply stands alone.
Normal reset times and verified card counts (including zero) remain visible.
An unavailable card count is omitted. This check uses no model or account
management API and never redeems a card.

### Sub2API quota view and legacy rollout

True mentions asking `账号用量`, `账号剩余额度`, or `账号重置时间和剩余重置次数`
use a fixed read-only query. Existing `我的用量`, member aliases, Token/cost queries,
and rankings retain their separate personal-Key accounting. Ambiguous bare usage
questions are clarified. Ordinary account quota replies and a short development
recommendation use no model call; explicit detailed follow-ups use at most one
ordinary model call and retain the locally verified quota figures.

The dedicated `wechat_cpr.quota` view discovers every enabled, schedulable
OpenAI OAuth account with complete upstream account and user identity fields.
Identity matching happens inside PostgreSQL. Repeated
authorizations for one upstream identity share one numbered block, ordered by
CPR creation time. The view exposes at most eight accounts and sixteen
authorizations per account. If the account limit is exceeded, the reply refuses
to show a partial result. Missing identity records are excluded with a warning,
and a response with no identifiable account fails closed. Each account uses its
own latest valid window snapshot. Missing, invalid, and expired windows are
labeled per account. `codex_usage_updated_at` timestamps the stored account
snapshot. The reply labels samples over five minutes old as previous records.
Percentages have two decimals. Reset, sample, and expiry times use Beijing time
to the minute.

Reset opportunities and spendable Codex points use each account's first created
active authorization. The view ranks these records internally by creation order.
Other authorization caches do not override this choice, even when newer or
different. The reset count has no independent sampling timestamp and is labeled
as cached, possibly changed, with each opportunity's expiry; expiry is not a
replenishment date. Missing, incomplete, or expired data in the selected record
remains unknown and does not fall back to another authorization.

Points are shown separately from reset opportunities and personal Key costs,
with two decimals and their own Beijing sampling time. A stale point snapshot is
labeled as a previous record; missing data is not reported as zero, and unlimited
points are explicit. Quota sampling times cannot date either of these caches.
Replies combine each value with its timestamp, use one Beijing-time heading,
and shorten same-year dates to month/day while retaining years across year
boundaries. Cached or unavailable data remains explicit.

Each query reads the current subscription code and displays the recognized
Sub2API plan label, including `Plus`, `Pro 100`, and `Pro 200`. A new eligible
account appears on the next query, and a plan change keeps the account number.
Missing or conflicting plan codes are shown as unconfirmed. All account blocks
share one short recommendation.

The reader never calls usage/quota management APIs, probes a model, refreshes
credentials, consumes reset opportunities, or changes account mappings. Only
the existing read-only role gains SELECT on this view; it gains no access to
account/credential base tables. Apply `admin.account_quota_view.view_sql()` only
through the scoped rollout after backing up the previous task-owned view and
runtime files. Load the changed query service and AstrBot modules once; preserve
Native login, inbox/cursor, member bindings, and uncertain-send records.

`admin.account_quota_rollout` applies a hash-checked patch to a fixed source-file
allowlist, preserving server-specific text and configuration. Its stages are
`prepare --patch-sha256 HASH` (patch on stdin), `verify-prepared`, `activate`, and
`verify-live`. Run them from the deployed source directory through the operator
route. Preparation saves the previous files and view definition in the existing
restricted rollback/evidence locations. Verification uses a network-disabled
framework fixture and the read-only database role. Activation records each
restart attempt before issuing it; an interrupted or uncertain activation must
be reconciled from its receipt rather than rerun.
The bounded `--revision primary-reset-points` rollout uses a separate receipt
and rollback snapshot for the primary-record selection and points extension.
`--revision concise-replies` loads the presentation change with an AstrBot-only
restart and verifies that the query service's process invocation is unchanged.
`--revision dynamic-accounts` uses a separate receipt and rollback snapshot for
dynamic account discovery. It does not store account fingerprints or names in
the repository or in the public view. New eligible accounts are picked up on
the next read without another deployment.
