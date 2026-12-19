(() => {
  const form = document.querySelector("[data-v2-discover-search]");
  const input = document.querySelector("[data-v2-discover-input]");
  const panel = document.querySelector("[data-v2-discover-live]");
  const results = document.querySelector("[data-v2-discover-results]");
  const status = document.querySelector("[data-v2-discover-status]");
  if (!form || !input || !panel || !results || !status) return;

  let timer;
  let localController;
  let tvmazeController;
  let localItems = [];
  let tvmazeItems = [];

  const clear = () => {
    localItems = [];
    tvmazeItems = [];
    panel.hidden = true;
    results.replaceChildren();
  };

  const render = () => {
    const seen = new Set();
    const items = [...localItems, ...tvmazeItems].filter((item) => {
      const key = item.dedupe_key || `${item.source}:${item.title}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
    results.replaceChildren();
    if (!items.length) {
      results.textContent = "No title matches yet. Keep typing or try a different title.";
      return;
    }
    items.forEach((item) => {
      const link = document.createElement("a");
      link.className = "v2-live-search-result";
      link.href = item.url;
      const poster = document.createElement(item.poster ? "img" : "span");
      if (item.poster) {
        poster.src = item.poster;
        poster.alt = `Poster for ${item.title}`;
        poster.loading = "lazy";
        poster.addEventListener("error", () => {
          const fallback = document.createElement("span");
          fallback.className = "v2-live-search-fallback";
          fallback.textContent = item.title.slice(0, 1);
          poster.replaceWith(fallback);
        }, { once: true });
      } else {
        poster.className = "v2-live-search-fallback";
        poster.textContent = item.title.slice(0, 1);
      }
      const copy = document.createElement("span");
      const title = document.createElement("strong");
      title.textContent = item.title;
      const meta = document.createElement("small");
      meta.textContent = `${item.meta} · ${item.source}`;
      copy.append(title, meta);
      const action = document.createElement("b");
      action.textContent = item.source === "In WatchVault" ? "Open" : "Add";
      link.append(poster, copy, action);
      results.append(link);
    });
  };

  const request = async (url, controller) => {
    const response = await fetch(url, { signal: controller.signal, headers: { Accept: "application/json" } });
    if (!response.ok) return [];
    const data = await response.json();
    return data.results || [];
  };

  const search = async () => {
    const query = input.value.trim();
    if (query.length < 2) {
      clear();
      return;
    }
    if (localController) localController.abort();
    if (tvmazeController) tvmazeController.abort();
    localController = new AbortController();
    tvmazeController = new AbortController();
    const localSignal = localController;
    const tvmazeSignal = tvmazeController;
    panel.hidden = false;
    status.textContent = `TITLE MATCHES FOR “${query}”`;
    localItems = [];
    tvmazeItems = [];
    results.textContent = "Searching titles…";
    try {
      // Local response gets first paint. TVmaze is supplemental and never blocks it.
      localItems = await request(`/v2/discover/search/local/?q=${encodeURIComponent(query)}`, localSignal);
      if (input.value.trim() !== query) return;
      render();
    } catch (error) {
      if (error.name !== "AbortError") render();
    }
    try {
      tvmazeItems = await request(`/v2/discover/search/tvmaze/?q=${encodeURIComponent(query)}`, tvmazeSignal);
      if (input.value.trim() !== query) return;
      render();
    } catch (error) {
      // Local results remain useful if TVmaze is slow, unavailable, or rate-limited.
      if (error.name !== "AbortError") render();
    }
  };

  const schedule = () => {
    window.clearTimeout(timer);
    timer = window.setTimeout(search, 300);
  };
  input.addEventListener("input", schedule);
  form.addEventListener("submit", (event) => {
    // JavaScript enhances the form; without it this remains an ordinary GET search.
    event.preventDefault();
    window.clearTimeout(timer);
    search();
  });
})();
