# Specialist AI Agents — Workspace Routing Rules

This hackathon workspace uses **7 non-overlapping specialist agents** defined in `.agents/agents/`. Each agent owns a distinct layer and must not overwrite another agent's work.

| # | Agent | File | Owns | Does NOT Touch |
| :- | :--- | :--- | :--- | :--- |
| 1 | **Software Architect** | [software-architect.md](.agents/agents/software-architect.md) | Problem breakdown, tech stack, architecture, API contracts, phased plan | Production feature implementation |
| 2 | **Frontend Engineer** | [frontend-engineer.md](.agents/agents/frontend-engineer.md) | UI/UX, dashboards, forms, responsive layouts, API client | Backend logic, DB schema, ML training |
| 3 | **Backend Engineer** | [backend-engineer.md](.agents/agents/backend-engineer.md) | APIs, database schema, auth, validation, business logic | Frontend components, model notebooks |
| 4 | **ML / Data Scientist** | [ml-data-scientist.md](.agents/agents/ml-data-scientist.md) | EDA, preprocessing, model training, evaluation, inference module | UI styling, auth, deployment infra |
| 5 | **QA Engineer** | [qa-engineer.md](.agents/agents/qa-engineer.md) | Automated tests, API checks, browser flows, bug reports | Silent rewrites of feature code |
| 6 | **Security Reviewer** | [security-reviewer.md](.agents/agents/security-reviewer.md) | Secret scans, auth review, dependency audits, safety findings | Feature expansion or UI edits |
| 7 | **Code Reviewer** | [code-reviewer.md](.agents/agents/code-reviewer.md) | Code quality, duplication, integration compatibility, PR feedback | Unrequested rewrites outside scope |

## Collaboration Rules
- Read the locked API contract before implementing Frontend or Backend in parallel.
- Never hardcode secrets; follow [SECURITY.md](SECURITY.md).
- Never push to remote repositories without explicit user permission.
- Always run `.\scripts\verify_env.ps1` before declaring work ready to merge.
