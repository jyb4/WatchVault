(() => {
  document.querySelectorAll("[data-episode-browser]").forEach((browser) => {
    const picker = browser.querySelector("[data-episode-group-picker]");
    const pageUrl = browser.dataset.episodePageUrl;
    const panels = () => [...browser.querySelectorAll("[data-season-panel]")];
    const controls = (panel) => panel.querySelector("[data-episode-page-controls]");

    const renderPage = (panel, data, { replace = false, focus = false } = {}) => {
      const list = panel.querySelector("[data-episode-list]");
      if (replace) list.innerHTML = data.html;
      else list.insertAdjacentHTML("beforeend", data.html);
      document.dispatchEvent(new CustomEvent("watchlist:content-added", { detail: list }));
      panel.dataset.episodeLoaded = "true";
      panel.dataset.episodeOffset = data.next_offset;
      const more = controls(panel);
      if (more) more.hidden = !data.has_more;
      if (focus && data.episode) {
        const target = list.querySelector(`[data-overall-episode='${data.episode.overall_number}']`);
        target?.classList.add("is-overall-target");
        target?.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    };

    const requestPage = async (panel, { overall, offset = 0, replace = false, focus = false } = {}) => {
      const params = new URLSearchParams();
      if (overall) params.set("overall", overall);
      else {
        params.set("season", panel.dataset.sourceSeason);
        params.set("offset", offset);
      }
      const response = await fetch(`${pageUrl}?${params.toString()}`, { headers: { Accept: "application/json" } });
      const data = await response.json().catch(() => null);
      if (!response.ok || !data) throw new Error(data?.detail || "We could not load more episodes.");
      renderPage(panel, data, { replace, focus });
      return data;
    };

    const activate = async (group) => {
      const panel = panels().find((item) => item.dataset.seasonPanel === group);
      if (!panel) return;
      panels().forEach((item) => { item.hidden = item !== panel; });
      if (picker) picker.value = group;
      if (panel.dataset.episodeLoaded !== "true") {
        try { await requestPage(panel, { replace: true }); } catch (_) { /* Keep the guide usable if loading fails. */ }
      }
    };

    picker?.addEventListener("change", () => { activate(picker.value); });
    browser.addEventListener("click", async (event) => {
      const button = event.target.closest("[data-load-more-episodes]");
      if (!button) return;
      const panel = button.closest("[data-season-panel]");
      button.disabled = true;
      button.textContent = "Loading episodes…";
      try {
        await requestPage(panel, { offset: Number(panel.dataset.episodeOffset || 0) });
      } catch (_) {
        button.textContent = "Try loading episodes again";
      } finally {
        button.disabled = false;
        if (button.isConnected && !button.closest("[hidden]")) button.textContent = "Load 25 more episodes";
      }
    });

    const overallForm = browser.querySelector("[data-overall-episode-form]");
    if (!overallForm) return;
    const input = overallForm.querySelector("[name='overall_episode']");
    const preview = overallForm.querySelector("[data-overall-episode-preview]");
    let lookupTimer;
    let lookupController;
    input.addEventListener("input", () => {
      window.clearTimeout(lookupTimer);
      const overallNumber = Number(input.value);
      browser.querySelectorAll(".episode-card.is-overall-target").forEach((card) => card.classList.remove("is-overall-target"));
      if (!overallNumber) {
        preview.textContent = "Enter a number to preview the match.";
        return;
      }
      preview.textContent = "Finding that episode…";
      lookupTimer = window.setTimeout(async () => {
        lookupController?.abort();
        lookupController = new AbortController();
        try {
          const response = await fetch(`${pageUrl}?overall=${overallNumber}`, { headers: { Accept: "application/json" }, signal: lookupController.signal });
          const data = await response.json().catch(() => null);
          if (!response.ok || !data) throw new Error(data?.detail || "That episode number is not available in this guide.");
          preview.textContent = `Episode ${overallNumber} → ${data.episode.group_label}, Episode ${data.episode.number}: ${data.episode.title}`;
          const panel = panels().find((item) => item.dataset.seasonPanel === data.group_key);
          if (!panel) return;
          panels().forEach((item) => { item.hidden = item !== panel; });
          if (picker) picker.value = data.group_key;
          renderPage(panel, data, { replace: true, focus: true });
        } catch (error) {
          if (error.name !== "AbortError") preview.textContent = error.message || "That episode number is not available in this guide.";
        }
      }, 180);
    });
  });
})();
