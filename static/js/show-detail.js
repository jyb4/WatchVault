(() => {
  const synopsis = document.querySelector("[data-mobile-synopsis]");
  const toggle = document.querySelector("[data-mobile-synopsis-toggle]");
  if (!synopsis || !toggle) return;

  const refresh = () => {
    const isPhone = window.matchMedia("(max-width: 720px)").matches;
    const needsToggle = isPhone && synopsis.scrollHeight > synopsis.clientHeight + 2;
    toggle.hidden = !needsToggle && !synopsis.classList.contains("is-expanded");
  };

  toggle.addEventListener("click", () => {
    const expanded = synopsis.classList.toggle("is-expanded");
    toggle.textContent = expanded ? "Show less" : "Read more";
    toggle.setAttribute("aria-expanded", String(expanded));
  });
  window.addEventListener("resize", refresh);
  requestAnimationFrame(refresh);
})();
