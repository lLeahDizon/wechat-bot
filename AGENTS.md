# Repository Instructions

## Source synchronization

- This private GitHub repository, `lLeahDizon/wechat-bot`, is the durable source copy for the maintained Sub2API WeChat bot.
- Any bot source-code change made directly on the running server must be brought back into this repository, verified, committed, and pushed to GitHub before the work is considered complete. Do not leave server-only code fixes.
- For planned work, make and verify changes in this repository before deployment. If an emergency requires a direct server edit, backport it here immediately afterward and verify the repository version matches the deployed fix.
- Record user-facing behavior changes in `CHANGELOG.md`.

## Data boundary

- Commit source, tests, documentation, and sanitized examples only.
- Never commit production configuration, credentials, API keys, member identifiers, chat content, server logs, rollback archives, or generated runtime evidence.
- Keep `config/policy.json` and all server-specific runtime data out of Git; use the sanitized example configuration instead.

## 分群维护
先区分目标。家庭作业仅操作 homework/，读取 homework/README.md。原群使用根目录原有模块及对应发布流程。目标不清时先确认。核对已部署版本、远端需求分支及主分支差异，不从服务器反灌。未合并的家庭作业首次交付见 feature/homeworkSkills_20261210。
每群独立记录提交、变更、上线时间、哈希和验证结果，实际回执只存服务器。源推送与部署分开授权。回退仅触及目标群，保留数据、凭据和另一群服务。原群沿用既有变更对应的回退包，不能套用家庭作业脚本。
