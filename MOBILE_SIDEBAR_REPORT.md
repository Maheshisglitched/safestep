# SafeStep 3.4 — Adaptive Mobile Sidebar Report

## Root Causes Diagnosed
1. **Overcrowded mobile header & duplicate bars:** On mobile (`<= 920px`), the desktop `<nav>` (5 items) and `.deskbar` (Citizen, Volunteer, Coordinator, Watch Agent, Offline alarm) were both active, causing Watch Agent overflow, label truncation, and overlapping language/bell controls.
2. **Offline Alarm buried/clipped:** Inside the horizontally scrolled `.deskbar`, Offline Alarm could disappear off the right edge of narrow phone screens (`320px–390px`).
3. **Hardcoded/conflicting z-index & stacking contexts:** The previous bottom bar competed with toasts, footers, and modals.

## Files Created & Modified
- **Created:** `frontend/css/mobile_sidebar.css` — Mobile-only (`<= 920px`) compact header, accessible left-side drawer (`min(82vw, 320px)`), backdrop blur, `prefers-reduced-motion` support, and visible emergency toolbar styling. Desktop (`> 920px`) untouched.
- **Created:** `frontend/js/mobile_nav.js` — Drawer open/close controller, Escape key handling, backdrop click close, body scroll lock, focus restoration, two-way `#language` sync, live `#watchClock` status mirror, and direct `#mobileAlarmBtn` trigger.
- **Modified:** `frontend/index.html` — Added `#menuToggle`, `#drawerBackdrop`, `#mobileDrawer` (Main Navigation, User Roles, Tools & Settings), and `#mobileAlarmBtn` in the visible emergency toolbar.
- **Modified:** `frontend/sw.js` — Bumped `CACHE_VERSION` to `safestep-shell-v28` and cached `mobile_sidebar.css` + `mobile_nav.js`.
- **Modified:** `tests/test_phase4_offline.py` & `tests/test_regressions_21.py` — Updated `CACHE_VERSION` check and added `test_mobile_sidebar_drawer_and_assets_served`.

## Emergency Control Placement
- **Always visible outside the drawer:** Location Picker, Live/Demo toggle, Refresh, **Offline alarm**, and **I need help**.
- **Organized inside the collapsible drawer:** Overview, Map, Disasters, Community Reports, Resources, Citizen, Volunteer, Coordinator, Watch Agent (with live mirrored status), Language selector, and Preferences.

## Test Results & Limitations
- **JavaScript syntax (`node --check`):** Passed on all first-party JS files including `mobile_nav.js`.
- **Automated tests (`pytest`):** All tests passed (see final summary output).
- **Not verified automatically:** Browser screenshot capture across `320px–1920px` and `scrollWidth === clientWidth` runtime auditing could not run on this host because Playwright / Chrome remote debugging are not installed in `.venv`. Please visually verify in Chrome DevTools (`Ctrl + Shift + M`) before I commit and push.
- **Git / Production:** Nothing committed or pushed pending your approval.
