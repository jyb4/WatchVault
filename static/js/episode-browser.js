(() => {
  document.querySelectorAll("[data-episode-browser]").forEach((browser) => {
    const tabs = browser.querySelectorAll("[data-season-tab]");
    const panels = browser.querySelectorAll("[data-season-panel]");
    const activate = (season) => {
      tabs.forEach((tab) => {
        const active = tab.dataset.seasonTab === season;
        tab.setAttribute("aria-selected", String(active));
        tab.tabIndex = active ? 0 : -1;
      });
      panels.forEach((panel) => { panel.hidden = panel.dataset.seasonPanel !== season; });
    };
    tabs.forEach((tab) => {
      tab.addEventListener("click", () => activate(tab.dataset.seasonTab));
      tab.addEventListener("keydown", (event) => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        const index = Array.from(tabs).indexOf(tab);
        const next = (index + (event.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length;
        tabs[next].focus();
        activate(tabs[next].dataset.seasonTab);
      });
    });

    const overallForm = browser.querySelector("[data-overall-episode-form]");
    if (!overallForm) return;
    const input = overallForm.querySelector("[name='overall_episode']");
    const preview = overallForm.querySelector("[data-overall-episode-preview]");
    let jumpTimer;
    const updatePreview = () => {
      const overallNumber = Number(input.value);
      const episode = browser.querySelector(`[data-overall-episode='${overallNumber}']`);
      window.clearTimeout(jumpTimer);
      browser.querySelectorAll(".episode-card.is-overall-target").forEach((card) => {
        card.classList.remove("is-overall-target");
      });
      if (!overallNumber) {
        preview.textContent = "Enter a number to preview the match.";
      } else if (!episode) {
        preview.textContent = "That episode number is not available in this guide.";
      } else {
        preview.textContent = `Episode ${overallNumber} → ${episode.dataset.groupLabel} ${episode.dataset.season}, Episode ${episode.dataset.episode}: ${episode.dataset.episodeTitle}`;
        episode.classList.add("is-overall-target");
        jumpTimer = window.setTimeout(() => {
          activate(episode.dataset.season);
          episode.scrollIntoView({ behavior: "smooth", block: "center" });
        }, 180);
      }
    };
    input.addEventListener("input", updatePreview);
  });
})();
