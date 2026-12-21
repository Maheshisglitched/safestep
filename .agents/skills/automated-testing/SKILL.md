---
name: automated-testing
description: >-
  Write and run unit tests, API integration tests, and browser E2E checks using pytest,
  ruff, and Playwright MCP. Use when verifying features, catching regressions, or preparing
  for a merge or demo.
---

# Automated Testing

## Steps
1. **Run Fast Static & Unit Checks**:
   - Lint: `C:\Users\RAJU\AppData\Local\Programs\Python\Python313\python.exe -m ruff check .`
   - Unit tests: `C:\Users\RAJU\AppData\Local\Programs\Python\Python313\python.exe -m pytest`
   - Or run `.\scripts\verify_env.ps1`.
2. **Test Critical API Paths**: Verify `/health`, primary `POST`/`GET` flows, invalid input handling, and auth guards.
3. **Run Browser E2E Checks**: Use Playwright MCP or Chrome DevTools to verify navigation, form submission, console errors, and failed network requests on key pages.
4. **Isolate Test State**: Use temporary files/fixtures or in-memory SQLite so tests never corrupt dev data or require live production services.

## Verification
- Exit code `0` for both `ruff check` and `pytest`.
- Zero uncaught console errors or broken critical user flows in the browser.
