# Security Policy

## Supported Versions

Only the latest released version of this skill bundle receives security
updates. Install from the `main` branch or the newest tagged release.

| Version | Supported |
| ------- | --------- |
| latest release | yes |
| older tags | no |

## Reporting a Vulnerability

If you find a security issue in this repository (for example: a skill
instruction that could be abused for prompt injection, a script that
mishandles credentials, or an unsafe command pattern), please report it
privately:

- **Preferred:** open a private report via
  [GitHub Security Advisories](https://github.com/CodesbyFebin/linkedin-manager/security/advisories/new)
- **Alternative:** open a private security advisory on this GitHub repo

Please include:

1. A description of the issue and where it lives (file path, skill name)
2. Steps to reproduce or a proof of concept
3. The impact you believe it has

You can expect an acknowledgement within 72 hours and a fix or a public
disclosure decision within 14 days.

## Scope notes

- This bundle never ships hardcoded credentials. API tokens (Apify,
  Publora) are read from environment variables or `.env` files that are
  gitignored; see `.env.example`.
- Scripts in `lib/` and `scripts/` perform HTTP calls only to the Apify,
  Publora and Pixfaro APIs, and never build a command from remote content.
  One code path does execute a command: the optional Tier 2 "DIY" backend
  runs whatever `LINKEDIN_SKILLS_CUSTOM_POSTER` names, via `subprocess`
  with no shell. That variable is unset by default; anything able to write
  it gains code execution on the next approved publish, so treat it as a
  credential.
- Content fetched from LinkedIn through the Apify read layer is untrusted
  input to the agent. See `references/untrusted-content.md`.
- Publishing is gated by a single-use approval record (`lib/approval_store.py`,
  `scripts/approve.py`): an approval is bound by SHA-256 to the exact action,
  expires after 15 minutes, is consumed inside the transaction that opens the
  dispatch, and is required by `lib.publish` and by every Publora write method.
  Dispatches and a hash-chained ledger live in `testing/approvals.db`
  (gitignored; override with `LINKEDIN_MANAGER_APPROVAL_DB`). The confirmation
  prompt is a human gate; it does not protect against a host that is already
  fully compromised, because anything that can run commands as the user can
  also answer the prompt.
- Please do not test vulnerabilities against third-party services
  (LinkedIn, Apify, Publora) outside their own disclosure programs.
