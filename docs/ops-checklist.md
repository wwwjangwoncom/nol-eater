# Operations and account risk checklist

This is a proposed owner-operated checklist. No account setting, public post, appeal, or authentication was changed by the V3.3 work.

## GitHub 2FA — person required
- Owner-provided enrollment deadline: **2027-02-11**. Reconfirm the exact account notification; the read-only account API did not return a usable 2FA boolean (null), so enrollment is not verified here.
- One-click procedure: [Password and authentication settings](https://github.com/settings/security) → Enable two-factor authentication → authenticator app → confirm code → save recovery codes privately; add a passkey/security key as backup.
- Keep recovery codes and TOTP seed only in the owner's secure password manager, never a repository, log, screenshot, chat, shared report or replay fixture. The owner confirms successful enrollment and safe recovery before marking this completed.
- Official [GitHub mandatory 2FA](https://docs.github.com/en/authentication/securing-your-account-with-two-factor-authentication-2fa/about-mandatory-two-factor-authentication), [configuration](https://docs.github.com/en/authentication/securing-your-account-with-two-factor-authentication-2fa/configuring-two-factor-authentication), [recovery methods](https://docs.github.com/en/authentication/securing-your-account-with-two-factor-authentication-2fa/configuring-two-factor-authentication-recovery-methods).

## X — genuine manual activity only
- If locked/limited: stop publishing, replying, following and promotions. Open [official account recovery guidance](https://help.x.com/en/managing-your-account/locked-and-limited-accounts), satisfy the platform's own instructions, and use official appeal only where appropriate. No alternate account, proxy, CAPTCHA evasion, bulk replies or repeated URL posts.
- Until the owner verifies access restoration, outbound cap = **0**. Recommended conservative owner-controlled launch schedule after restoration: one distinct original launch update per 24 hours at most, no duplicate promotional replies, respond only to substantive genuine inbound questions at the owner's discretion. These are internal quality/safety limits, not X's guaranteed safe thresholds; lower limits/restrictions prevail. Never try to tune around enforcement.
- Official [authenticity rules](https://help.x.com/en/rules-and-policies/authenticity), [automation rules](https://help.x.com/en/rules-and-policies/x-automation), [technical limits](https://help.x.com/en/rules-and-policies/x-limits). No automated posting without an explicitly authorized and compliant mechanism.

## Local laptop offline / cloud fallback
1. Before changing source, confirm the exact authorized checkout/ref, no dirty user work, and protected paths. Keep uncommitted local changes and secrets local; if they are unavailable, mark the affected work HOLD rather than inventing results.
2. Use the authorized cloud computer for a fresh public clone or GitHub-hosted CI on the exact candidate. This is a separate machine: record OS, runner, candidate SHA, inputs and clocks; do not compare raw timings across machines as though measured identically. Private histories, Windows DPAPI credentials and local CLI quota are not transferable assumptions.
3. Repeat the narrow current tests in the reachable environment, save receipt/checksums and backup, and restore/reconcile only explicitly authorized files when the laptop reconnects. No background automation may merge, force-push, publish, or bypass approval.

## Pre-push workflow scope (read-only first)
```sh
git status -sb
git branch --show-current
git diff --name-only origin/main...HEAD
gh auth status -h github.com
```
- Candidate must be the explicitly authorized isolated branch, not main; check protected raw-byte pins and intended diff. Never print tokens, use `gh auth status --show-token`, or put tokens in URLs.
- If workflow files changed, verify `workflow` scope on the existing authorized OAuth CLI. If absent, HOLD and ask the owner to approve official `gh auth refresh -h github.com -s workflow` (see [gh auth refresh](https://cli.github.com/manual/gh_auth_refresh)). Do not remove the workflow or use another account to evade scope.
- After owner approval and all applicable local gates, a normal non-force branch push and main-target PR are separate permitted operations. Verify remote SHA and actual current-candidate checks per OS; a previous green run or historical HOLD is not current PASS. No merge or tag without separate authorization.
