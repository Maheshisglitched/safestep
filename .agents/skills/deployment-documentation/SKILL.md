---
name: deployment-documentation
description: >-
  Prepare a hackathon project for reliable local or cloud deployment with clear setup docs,
  health checks, environment templates, and a demo-day runbook. Use before submission or
  judging demos.
---

# Deployment & Documentation

## Steps
1. **Freeze & Verify Dependencies**: Pin/export Python dependencies (`requirements.txt` or `pyproject.toml`) and verify `package-lock.json` is up to date.
2. **Audit Environment Variables**: Confirm every required runtime variable is listed (without values) in `.env.example`.
3. **Update `README.md`**: Include a 30-second pitch, architecture summary, prerequisites, exact local run commands (Windows PowerShell compatible), and test command.
4. **Confirm Health & Demo Readiness**: Verify `/health`, seed demo data if needed, run `.\scripts\verify_env.ps1`, and record a backup demo script/screenshots.
5. **Tag Stable Release**: Only after verification (and team approval), tag the demo commit (`git tag demo-ready`).

## Verification
- A teammate on a clean checkout can follow `README.md` to start the app and hit the main demo flow with zero guesswork.
