"use strict";
// SafeStep 3.4 — Accessible collapsible mobile sidebar drawer controller.
(function () {
  const toggle = document.getElementById("menuToggle");
  const drawer = document.getElementById("mobileDrawer");
  const backdrop = document.getElementById("drawerBackdrop");
  const closeBtn = document.getElementById("drawerClose");
  const mobileLang = document.getElementById("mobileLanguage");
  const mainLang = document.getElementById("language");
  const mobileWatch = document.getElementById("mobileWatchClock");
  const mainWatch = document.getElementById("watchClock");
  const mobileAlarmBtn = document.getElementById("mobileAlarmBtn");

  if (!toggle || !drawer || !backdrop) return;

  function openDrawer() {
    drawer.classList.add("open");
    backdrop.classList.add("open");
    drawer.setAttribute("aria-hidden", "false");
    toggle.setAttribute("aria-expanded", "true");
    document.body.classList.add("drawer-open");
    if (mobileLang && mainLang) mobileLang.value = mainLang.value;
    if (mobileWatch && mainWatch) mobileWatch.textContent = mainWatch.textContent || "—";
    setTimeout(() => closeBtn?.focus(), 60);
  }

  function closeDrawer(restoreFocus = true) {
    if (!drawer.classList.contains("open")) return;
    drawer.classList.remove("open");
    backdrop.classList.remove("open");
    drawer.setAttribute("aria-hidden", "true");
    toggle.setAttribute("aria-expanded", "false");
    document.body.classList.remove("drawer-open");
    if (restoreFocus) toggle.focus();
  }

  toggle.addEventListener("click", openDrawer);
  closeBtn?.addEventListener("click", () => closeDrawer(true));
  backdrop.addEventListener("click", () => closeDrawer(true));

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && drawer.classList.contains("open")) {
      closeDrawer(true);
    }
  });

  // Close drawer cleanly after selecting any nav link or sheet action.
  drawer.addEventListener("click", (e) => {
    const item = e.target.closest("a.drawer-item, button.drawer-item");
    if (!item) return;
    if (item.dataset.drawerOpen) {
      e.preventDefault();
      closeDrawer(false);
      const targetBtn = document.querySelector(`[data-open="${item.dataset.drawerOpen}"]`);
      if (targetBtn) targetBtn.click();
      return;
    }
    closeDrawer(false);
  });

  // Keep mobile & desktop language selectors synchronized.
  if (mobileLang && mainLang) {
    mobileLang.value = mainLang.value;
    mobileLang.addEventListener("change", () => {
      mainLang.value = mobileLang.value;
      mainLang.dispatchEvent(new Event("change"));
    });
    mainLang.addEventListener("change", () => {
      mobileLang.value = mainLang.value;
    });
  }

  // Mirror live Watch Agent status text into the drawer pill.
  if (mobileWatch && mainWatch) {
    const observer = new MutationObserver(() => {
      mobileWatch.textContent = mainWatch.textContent || "—";
    });
    observer.observe(mainWatch, { childList: true, characterData: true, subtree: true });
    mobileWatch.textContent = mainWatch.textContent || "—";
  }

  // Wire mobile-only Offline Alarm button directly to existing #alarms control.
  if (mobileAlarmBtn) {
    mobileAlarmBtn.addEventListener("click", () => {
      document.getElementById("alarms")?.click();
    });
  }

  // Automatically close drawer if viewport expands back to desktop width.
  window.addEventListener("resize", () => {
    if (window.innerWidth > 920) closeDrawer(false);
  });
})();
