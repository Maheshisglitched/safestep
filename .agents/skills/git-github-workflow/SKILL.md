---
name: git-github-workflow
description: >-
  Follow safe team Git workflows for 4+ hackathon teammates using feature branches,
  Conventional Commits, clean PRs, and conflict prevention. Use before branching,
  committing, merging, or resolving conflicts.
---

# Git & GitHub Workflow

## Steps
1. **Check Current State**: Run `git status` and `git branch` before making changes.
2. **Use Feature Branches**: Work on `feature/frontend`, `feature/backend`, `feature/ml-ai`, or `feature/testing` — never commit directly to `main`.
3. **Sync Frequently**: Fetch/pull `main` and merge into your feature branch every 2–3 hours to keep diffs small.
4. **Review Before Commit**: Inspect `git diff --cached` to confirm no `.env`, secrets, raw datasets, or unrelated files are staged.
5. **Use Conventional Commits**: `<type>(<scope>): <imperative summary>` (e.g., `feat(backend): add prediction endpoint`).
6. **Never Push Without Permission**: Confirm before pushing or modifying any remote repository, and never force-push `main`.

## Verification
- `git status` is clean after commit and no sensitive files are tracked.
- PR checklist in `CONTRIBUTING.md` is satisfied before merging to `main`.
