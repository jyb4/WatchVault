(() => {
  const form = document.querySelector("[data-v2-discover-search]");
  const input = document.querySelector("[data-v2-discover-input]");
  const grid = document.querySelector("[data-v2-discover-grid]");
  const browseOnly = document.querySelectorAll("[data-v2-discover-browse-only]");
  if (!form || !input || !grid) return;

  let timer;
  let localController;
  let tvmazeController;
  let localItems = [];
  let tvmazeItems = [];
  const originalGrid = grid.innerHTML;

  const clear = () => {
    localItems = [];
    tvmazeItems = [];
    grid.innerHTML = originalGrid;
    browseOnly.forEach((element) => { element.hidden = false; });
  };

  const makeCard = (item) => {
    const link = document.createElement("a");
    link.className = "v2-discover-card";
    link.href = item.url;
    link.setAttribute("aria-label", "Open " + item.title + " profile");

    const header = document.createElement("header");
    const signal = document.createElement("span");
    const dot = document.createElement("i");
    signal.append(dot, document.createTextNode(item.source === "In WatchVault" ? "Catalog record" : "TVmaze result"));
    const year = document.createElement("small");
    const yearMatch = item.meta.match(/\b(\d{4})\b/);
    year.textContent = yearMatch ? yearMatch[1] : "";
    header.append(signal, year);

    const main = document.createElement("div");
    main.className = "v2-discover-card-main";
    const poster = document.createElement("span");
    poster.className = "v2-discover-poster";
    if (item.poster) {
      const image = document.createElement("img");
      image.src = item.poster;
      image.alt = "Poster for " + item.title;
      image.loading = "lazy";
      image.addEventListener("error", () => {
        const fallback = document.createElement("span");
        fallback.textContent = item.title.slice(0, 1);
        image.replaceWith(fallback);
      }, { once: true });
      poster.append(image);
    } else {
      poster.textContent = item.title.slice(0, 1);
    }
    const copy = document.createElement("div");
    const title = document.createElement("h2");
    title.textContent = item.title;
    const meta = document.createElement("p");
    meta.className = "v2-card-meta";
    meta.textContent = item.meta;
    const summary = document.createElement("p");
    summary.className = "v2-card-summary";
    summary.textContent = item.source === "In WatchVault"
      ? "A title from the WatchVault catalog."
      : "A TVmaze title ready to open in WatchVault.";
    copy.append(title, meta, summary);
    main.append(poster, copy);
    link.append(header, main);
    return link;
  };

  const render = (isLoading = false) => {
    const seen = new Set();
    const items = [...localItems, ...tvmazeItems].filter((item) => {
      const key = item.dedupe_key || item.source + ":" + item.title;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
    grid.replaceChildren();
    if (!items.length) {
      const empty = document.createElement("div");
      empty.className = "v2-empty-state";
      const heading = document.createElement("h2");
      heading.textContent = isLoading ? "Searching title matches…" : "No title matches found.";
      const message = document.createElement("p");
      message.textContent = isLoading
        ? "Checking WatchVault and TVmaze titles."
        : "Try another title or clear the search to browse the catalog.";
      empty.append(heading, message);
      grid.append(empty);
      return;
    }
    items.forEach((item) => { grid.append(makeCard(item)); });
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
    browseOnly.forEach((element) => { element.hidden = true; });
    localItems = [];
    tvmazeItems = [];
    render(true);
    try {
      // Local cards render first. TVmaze cards are appended only after local results are visible.
      localItems = await request("/v2/discover/search/local/?q=" + encodeURIComponent(query), localSignal);
      if (input.value.trim() !== query) return;
      render(true);
    } catch (error) {
      if (error.name !== "AbortError") render(true);
    }
    try {
      tvmazeItems = await request("/v2/discover/search/tvmaze/?q=" + encodeURIComponent(query), tvmazeSignal);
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
