---
name: api-integration
description: >-
  Design, consume, and verify REST or third-party AI APIs safely with typed contracts,
  error handling, timeouts, and secure environment-variable credentials.
  Use when connecting frontend to backend or calling external APIs.
---

# API Integration

## Steps
1. **Check Current Docs First**: Use Context7 / official docs to verify exact endpoints, SDK versions, and auth headers (avoid outdated API patterns).
2. **Secure Credentials**: Store API keys in `.env`, load on the backend only, and never leak keys to frontend bundles or Git.
3. **Use Explicit Timeouts & Validation**: Set request timeouts, validate request/response schemas (e.g., Pydantic), and handle `4xx`/`5xx`/rate-limit errors gracefully.
4. **Return Consistent Error Shapes**: Use structured JSON errors (e.g., `{"detail": "...", "code": "..."}`) with accurate HTTP status codes.
5. **Document & Smoke-Test**: Keep a quick curl/httpx/PowerShell smoke check for each key endpoint.

## Verification
- Happy path, invalid payload (`400`/`422`), and missing/upstream-error cases all return clean, non-crashing responses.
