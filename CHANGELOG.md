# Changelog

User-facing bot changes are recorded here in reverse chronological order. Dates use `YYYY-MM-DD`.

## Unreleased

- 修复动态账号额度部署验证中详细建议追问的模型调用挂钩，确保验证覆盖实际插件入口。

- 家庭作业群按任务选择模型，支持确认后制作手抄报、线稿、插画、学习海报和思维导图，提供 PNG 或 A4 PDF。

- 家庭作业群支持暂存和恢复本人多个任务，待确认方案 30 分钟后解除关联。新话题不再被旧取页方案拦截。明确要求生成手抄报线稿时提示工具缺失。

- 家庭作业群新上传 PDF 后可直接发“页码 4”核对取页。意图判断省去附件全文，修复异常编码导致模型接口拒绝请求的问题。

- 家庭作业群支持按上次顺序继续取页、引用本人文件或指定编号处理。可结束当前任务，保留历史文件。精简进度提示，减少表情和闲聊触发的回复。

- 家庭作业群保留每批首次上传的相同文件。无待确认方案时直接提示下一步，避免将孤立确认词及附件发给模型。

- 家庭作业群可先发指令再发附件。最多等候两分钟，静默五秒后核对，缺件时不生成替代文档。补充脱敏错误阶段。

- 家庭作业支持本地 PDF 页操作、按编号补发和顺序确认。能力缺失时在群内提示，脱敏事件保留七天。

- 家庭作业群单独发布。出题时按场景选择规则，管理员可通过“运行状态”查询版本。原群保持独立。

- Allow pypdf 7 for public PDF research when running AstrBot 4.30.5.

## 2026-12-24

- Preserve safe, fixed logging fields required by AstrBot 4.30 while continuing to redact messages, paths and context.

## 2026-12-15

- Switched shared model requests and weekly summaries to `gpt-6-luna`. Standalone search retains `gpt-6.1-sol`. Both request `medium` reasoning.
- Added on-demand AIHOT briefs with developer highlights, original links and 15-minute group follow-ups. Only deeper questions use model analysis.
- Show verified upcoming extra Codex resets and same-day manual card announcements alongside account quota. Omit unknown card counts and keep normal quota replies available during feed outages.

- Show each member's CPR-wide place on both the Token and fee boards for the requested period. Equal totals share a place.
- End ranking replies with the combined Token and USD usage of unbound keys. All member bindings are excluded, including those outside the top ten.
- Discover all active, schedulable OpenAI OAuth accounts for quota replies, merge repeated authorizations by upstream identity, and number accounts by CPR creation order. New accounts and plan changes appear on the next read, while incomplete identities and more than eight accounts fail safely without exposing account details.

## 2026-12-14

- Moved model replies, member Token and cost rankings, and single-account quota snapshots to CPR. Public web search retains its separate gateway credential.
- CPR usage reports distinguish retained history, missing prices and estimated charges. Account quota reports use the saved snapshot without fetching reset-card inventory.

## 2026-12-10

- Removed automatic @ mentions from bot replies to reduce group reply latency. Replies still require a real @ of the bot to trigger.

## 2026-12-09

- Restored shared question-answering and public web search to medium reasoning effort; model selection and workflow budgets are unchanged.

## 2026-12-04

- Show two separate upstream accounts with fixed numbers, current stored subscription labels, and each account's own usage windows, reset opportunities, and Codex points. The two account blocks share one short recommendation.

## 2026-11-20

- Require two consecutive 1 GiB storage samples for a warning; 2 GiB critical alerts and the independent storage protection remain immediate.
- Added passive, aggregated risk queries for listener exposure, UFW, SSH authentication events, declared service versions and task backup metadata, with explicit evidence limitations.
- Kept firewall diagnostics available in the protected query service through a configuration-only fallback, explicitly leaving live kernel state unverified.
- Added bounded historical host metric queries and explicit time ranges for request/event/SSH evidence; raw logs and infrastructure identities stay private.
- Expanded diagnostic planning to ten queries and four model calls within an isolated 60-second deadline, preserving all other workflow budgets and the group mention/read-only boundary.
- Raised shared question-answering, research, suggestion review, weekly summaries and public search reasoning to high, subject to effective server model mapping.

## 2026-11-19

- Simplified Token usage replies to show only each member's total, while preserving automatic units, ranking context, and separate fee rankings.

## 2026-11-18

- Token and cost ranking requests now return both leaderboards for the same Beijing-time period. The default is today; explicit dates, ranges, and all retained history remain available.
- Repeating a usage question in a new message runs a fresh query. Duplicate delivery of the same message is still ignored.

## 2026-11-17

- Split a previously shared member-usage binding into independent Key statistics, added a public member alias, and removed the old shared ranking label. Personal queries and historical ranges use each member's newly bound Key only.
- Added anonymous shared-account quota queries, distinct from personal Key Token/cost usage and rankings. Duplicate authorizations share one latest valid quota snapshot; invalid, expired, or stale windows are labeled explicitly.
- Added a local development-use recommendation, with one optional model call for detailed follow-ups. Suggestions account for server mapping and never invent per-model quota savings or remaining request counts.
- Show natural reset/sample times and cached reset-opportunity expiry times in Beijing time to the minute. Reset opportunities use the first created active authorization, with caches lacking sampling time labeled accordingly; other authorizations do not override that count.
- Include spendable Codex points from the same authorization, with two decimals and a separate sampling time. Missing, zero, unlimited, and stale snapshots remain distinct. Queries never probe models, refresh credentials, or perform resets.
- Condensed account quota replies by combining sampling/reset times, reset opportunities and expiry times, and the point snapshot; all times share one Beijing-time heading, with the year retained for cross-year dates.

## 2026-11-16

- Added an optional isolated IP model routing proxy for the Sub2API gateway, including HTTP/SSE and Responses WebSocket support, unchanged API-key attribution, deterministic tests, deployment guidance, and rollback steps.

## 2026-11-13

- Updated private member bindings and aliases for an existing shared usage bucket; rankings label the shared bucket and count its usage once.

## 2026-11-11

- Added an AI Berkshire-inspired investment research flow with 22 fixed research entry points for A-shares, Hong Kong, U.S., and Taiwan stocks, using verifiable public sources with data timestamps.
- Added source cross-checking, explicit missing-data handling, and per-question limits of six model calls, ten public pages, and 90 seconds. Technical indicators or backtests run only when verifiable public daily data is available.
- Limited personalized position analysis to information explicitly shared by the asking member in the current question or relevant group history; the bot does not persist investment profiles.
- Answered stock-research capability questions locally instead of sending them through company research.
- Resolved company names without requiring a security code, searched across supported markets when needed, prioritized matching public sources, and avoided exposing an internal unknown-market marker.
- Added bounded text extraction for public PDF reports so verified financial figures can reach the existing research answer and cross-check table; partial documents are labeled accordingly.
- Increased the per-page public research fetch allowance to eight seconds while preserving the 90-second per-question deadline.
- Added seven-day retention of normalized investment failure codes for operator diagnosis, without storing chat text or credentials.
