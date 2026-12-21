# Continuing work in Antigravity

Open the complete extracted SafeStep folder. Read README.md, HANDOFF.md, SECURITY.md and VERIFICATION.md. Keep each change small and run the regression suite before merging. Never commit .env, .venv, database files or private links.

Keep the server-side approval gate, explicit data modes, receipt checks and three translated playbook actions intact. When changing the offline shell, bump its cache version in frontend/sw.js and the matching test. Check desktop and mobile layouts, including optional large text. Preserve the vendor licences.

Use a separate local branch if you initialize Git. Review staged files before committing. Sharing and deployment require a separate decision.
