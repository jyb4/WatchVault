(() => {
  document.querySelectorAll("[data-episode-browser]").forEach((browser) => {
    const panels = browser.querySelectorAll("[data-season-panel]");
    const picker = browser.querySelector("[data-episode-group-picker]");
    const activate = (group) => {
      panels.forEach((panel) => { panel.hidden = panel.dataset.seasonPanel !== group; });
      if (picker) picker.value = group;
    };
    picker?.addEventListener("change", () => activate(picker.value));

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
        preview.textContent = `Episode ${overallNumber} → ${episode.dataset.groupLabel}, Episode ${episode.dataset.episode}: ${episode.dataset.episodeTitle}`;
        episode.classList.add("is-overall-target");
        jumpTimer = window.setTimeout(() => {
          activate(episode.dataset.episodeGroup);
          episode.scrollIntoView({ behavior: "smooth", block: "center" });
        }, 180);
      }
    };
    input.addEventListener("input", updatePreview);
  });
})();
