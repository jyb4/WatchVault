(() => {
  const shell = document.querySelector("[data-concierge-theme], [data-theme]");
  if (!shell) return;
  const storageKey = "watchvault-concierge-theme";
  const allowed = new Set(["rosewood", "sage-clay", "noir-violet"]);
  const applyTheme = (theme) => {
    const safeTheme = allowed.has(theme) ? theme : "rosewood";
    if (shell.hasAttribute("data-theme")) {
      shell.dataset.theme = safeTheme;
    } else {
      shell.dataset.conciergeTheme = safeTheme;
    }
    document.querySelectorAll("[data-concierge-theme-button]").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.conciergeThemeButton === safeTheme));
    });
    try { localStorage.setItem(storageKey, safeTheme); } catch (_) { /* Private browsing can block storage. */ }
  };
  try { applyTheme(localStorage.getItem(storageKey) || "rosewood"); } catch (_) { applyTheme("rosewood"); }
  document.querySelectorAll("[data-concierge-theme-button]").forEach((button) => {
    button.addEventListener("click", () => applyTheme(button.dataset.conciergeThemeButton));
  });
})();
