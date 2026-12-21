---
name: fullstack-app-development
description: >-
  Scaffold and wire a complete frontend and backend application cleanly for fast hackathon
  iteration. Use when building end-to-end web apps, dashboards, or interactive demos.
---

# Full-Stack Application Development

## Steps
1. **Establish Clean Folder Boundaries**:
   - `backend/` — API routes, schemas, business logic, DB access
   - `frontend/` — UI components, pages, API client
   - `ml/` — optional preprocessing and inference module
   - `tests/` — unit, API, and E2E checks
2. **Start with a Walking Skeleton**: Build `/health` on backend, fetch and display it on frontend, confirm CORS and env vars work immediately.
3. **Implement Core Vertical Slice First**: Complete one user journey end-to-end (form -> API -> DB/ML -> rendered result) before polishing secondary views.
4. **Handle All UI States**: Add explicit loading, empty, error, and success states for every API call.
5. **Keep Configs Clean**: Use `.env` (git-ignored) and mirror every required variable name in `.env.example`.

## Verification
- Backend starts cleanly and `/health` returns `200 OK`.
- Frontend loads without console or CORS errors and completes the primary user flow.
