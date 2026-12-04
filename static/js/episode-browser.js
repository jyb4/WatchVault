(() => {
  document.querySelectorAll("[data-episode-browser]").forEach((browser) => {
    const picker = browser.querySelector("[data-episode-group-picker]");
    const pageUrl = browser.dataset.episodePageUrl;
    const panels = () => [...browser.querySelectorAll("[data-season-panel]")];
    const controls = (panel) => panel.querySelector("[data-episode-page-controls]");
    const loading = (panel) => panel.querySelector("[data-episode-loading]");
    const loadingMessage = (panel) => panel.querySelector("[data-episode-loading-message]");
    const retryButton = (panel) => panel.querySelector("[data-retry-episode-load]");
    const compactMobileGuide = window.matchMedia("(max-width: 720px)").matches;
    const episodePageSize = compactMobileGuide ? 12 : 25;
    const loadMoreLabel = `Load ${episodePageSize} more episodes`;
    let seasonController;
    let seasonRequestId = 0;

    const setLoading = (panel, isLoading) => {
      const status = loading(panel);
      if (status) status.hidden = !isLoading;
      panel.classList.toggle("is-loading", isLoading);
      if (isLoading) {
        const label = panel.querySelector(".episode-season-summary strong")?.textContent || "episodes";
        const message = loadingMessage(panel);
        if (message) message.textContent = `Loading ${label.toLowerCase()}…`;
        if (retryButton(panel)) retryButton(panel).hidden = true;
      }
    };

    const showLoadError = (panel) => {
      const status = loading(panel);
      if (status) status.hidden = false;
      const message = loadingMessage(panel);
      if (message) message.textContent = "Episode information is temporarily unavailable.";
      if (retryButton(panel)) retryButton(panel).hidden = false;
      panel.classList.remove("is-loading");
    };

    const renderPage = (panel, data, { replace = false, focus = false } = {}) => {
      const list = panel.querySelector("[data-episode-list]");
      if (replace) list.innerHTML = data.html;
      else list.insertAdjacentHTML("beforeend", data.html);
      document.dispatchEvent(new CustomEvent("watchlist:content-added", { detail: list }));
      document.dispatchEvent(new CustomEvent("image-fallback:content-added", { detail: list }));
      panel.dataset.episodeLoaded = "true";
      panel.dataset.episodeOffset = data.next_offset;
      const more = controls(panel);
      if (more) {
        more.hidden = !data.has_more;
        const button = more.querySelector("[data-load-more-episodes]");
        if (button) button.textContent = loadMoreLabel;
      }
      if (focus && data.episode) {
        const target = list.querySelector(`[data-overall-episode='${data.episode.overall_number}']`);
        target?.classList.add("is-overall-target");
        target?.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    };

    const fetchPage = async (panel, { overall, offset = 0, signal } = {}) => {
      const params = new URLSearchParams();
      if (overall) params.set("overall", overall);
      else {
        params.set("season", panel.dataset.sourceSeason);
        params.set("offset", offset);
      }
      if (compactMobileGuide) params.set("limit", episodePageSize);
      const response = await fetch(`${pageUrl}?${params.toString()}`, {
        headers: { Accept: "application/json" }, signal,
      });
      const data = await response.json().catch(() => null);
      if (!response.ok || !data) throw new Error(data?.detail || "We could not load more episodes.");
      return data;
    };

    const activate = async (group) => {
      const panel = panels().find((item) => item.dataset.seasonPanel === group);
      if (!panel) return;
      seasonController?.abort();
      const requestId = ++seasonRequestId;
      panels().forEach((item) => { item.hidden = item !== panel; });
      if (picker) picker.value = group;
      if (panel.dataset.episodeLoaded !== "true") {
        seasonController = new AbortController();
        setLoading(panel, true);
        let didFail = false;
        try {
          const data = await fetchPage(panel, { signal: seasonController.signal });
          if (requestId === seasonRequestId) renderPage(panel, data, { replace: true });
        } catch (error) {
          if (error.name !== "AbortError" && requestId === seasonRequestId) {
            didFail = true;
            showLoadError(panel);
          }
        } finally {
          if (requestId === seasonRequestId && !didFail) setLoading(panel, false);
        }
      }
    };

    picker?.addEventListener("change", () => { activate(picker.value); });

    // The initial page is rendered on the server for desktop. On a phone,
    // keep the first look at the guide shorter before any extra pages load.
    if (compactMobileGuide) {
      panels().forEach((panel) => {
        const list = panel.querySelector("[data-episode-list]");
        const cards = [...list.querySelectorAll(".episode-card")];
        if (cards.length <= episodePageSize) return;
        cards.slice(episodePageSize).forEach((card) => card.remove());
        panel.dataset.episodeOffset = String(episodePageSize);
        const more = controls(panel);
        if (more) {
          more.hidden = false;
          const button = more.querySelector("[data-load-more-episodes]");
          if (button) button.textContent = loadMoreLabel;
        }
      });
    }

    browser.addEventListener("click", async (event) => {
      const retry = event.target.closest("[data-retry-episode-load]");
      if (retry) {
        const panel = retry.closest("[data-season-panel]");
        activate(panel?.dataset.seasonPanel);
        return;
      }
      const button = event.target.closest("[data-load-more-episodes]");
      if (!button) return;
      const panel = button.closest("[data-season-panel]");
      button.disabled = true;
      button.textContent = "Loading episodes…";
      let didFail = false;
      try {
        const data = await fetchPage(panel, { offset: Number(panel.dataset.episodeOffset || 0) });
        renderPage(panel, data);
      } catch (_) {
        didFail = true;
        button.textContent = "Try loading episodes again";
      } finally {
        button.disabled = false;
        if (!didFail && button.isConnected && !button.closest("[hidden]")) button.textContent = loadMoreLabel;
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
          const data = await fetchPage(null, { overall: overallNumber, signal: lookupController.signal });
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
  document.querySelectorAll("[data-retry-episode-guide]").forEach((button) => {
    button.addEventListener("click", () => window.location.reload());
  });
})();
