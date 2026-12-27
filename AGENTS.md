# Repository Instructions

## Source synchronization

- This GitHub repository, `lLeahDizon/wechat-bot`, is the durable source copy for the maintained Sub2API WeChat bot.
- Any bot source-code change made directly on the running server must be brought back into this repository, verified, committed, and pushed to GitHub before the work is considered complete. Do not leave server-only code fixes.
- For planned work, make and verify changes in this repository before deployment. If an emergency requires a direct server edit, backport it here immediately afterward and verify the repository version matches the deployed fix.
- Record user-facing behavior changes in `CHANGELOG.md`.

## Data boundary

- Commit source, tests, documentation, and sanitized examples only.
- Never commit production configuration, credentials, API keys, member identifiers, chat content, server logs, rollback archives, or generated runtime evidence.
- Keep `config/policy.json` and all server-specific runtime data out of Git; use the sanitized example configuration instead.

## 原群维护
使用根目录原有模块及对应发布流程。目标不清时先确认。核对已部署版本、远端需求分支及主分支差异，不从服务器反灌。
记录提交、变更、上线时间、哈希和验证结果，实际回执只存服务器。源推送与部署分开授权。回退使用对应变更的回退包，仅触及目标群，保留数据、凭据和其他服务。
