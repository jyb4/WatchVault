(() => {
  const drawer = document.querySelector("[data-ai-guide-drawer], [data-ai-guide-concierge]");
  if (!drawer) return;
  const isConcierge = drawer.hasAttribute("data-ai-guide-concierge");
  const trigger = document.querySelector("[data-ai-guide-open]");
  const backdrop = document.querySelector("[data-ai-guide-backdrop]");
  const closeButton = drawer.querySelector("[data-ai-guide-close]");
  const form = drawer.querySelector("[data-ai-guide-form]");
  const input = drawer.querySelector("input[name='q']");
  const log = drawer.querySelector("[data-ai-guide-log]");
  const welcome = log.innerHTML;
  let activeTopic = "";
  let activeScope = "";
  let shownShowIds = [];
  let responseNumber = 0;
  let selectedVibe = "";
  let awaitingFavorite = false;

  const vibeLabels = { funny: "Funny", dark: "Dark", mysterious: "Mysterious", action: "Action-packed", emotional: "Emotional", scary: "Scary" };
  const scrollToNewest = () => { log.scrollTop = log.scrollHeight; };
  const addMessage = (kind, text = "") => {
    const message = document.createElement("article");
    message.className = `ask-vault-message ${kind}`;
    const paragraph = document.createElement("p");
    paragraph.textContent = text;
    message.append(paragraph);
    log.append(message);
    scrollToNewest();
    return message;
  };
  const resetConversation = () => {
    form.reset();
    log.innerHTML = welcome;
    activeTopic = "";
    activeScope = "";
    shownShowIds = [];
    responseNumber = 0;
    selectedVibe = "";
    awaitingFavorite = false;
    input.placeholder = "Ask WatchVault...";
  };
  const setOpen = (open) => {
    if (isConcierge) {
      input.focus();
      return;
    }
    drawer.classList.toggle("is-open", open);
    drawer.setAttribute("aria-hidden", String(!open));
    backdrop.hidden = !open;
    trigger.setAttribute("aria-expanded", String(open));
    document.body.classList.toggle("has-ai-guide-open", open);
    if (open) input.focus();
    else resetConversation();
  };
  const appendAnswer = (message, answer, evidenceTargetPrefix) => {
    const answerLines = answer.split(/\r?\n/).map((line) => line.replace(/^[-*•]\s*/, "").trim()).filter(Boolean);
    const fitLabel = document.createElement("p");
    fitLabel.className = "concierge-fit-label";
    fitLabel.textContent = "WHY THIS FITS YOU";
    message.append(fitLabel);
    if (answerLines.length > 1) {
      const list = document.createElement("ul");
      list.className = "ask-vault-answer-list";
      answerLines.forEach((line) => {
        const item = document.createElement("li");
        const citation = line.match(/^\[(\d+)\]\s*/);
        const citedLine = citation ? line.slice(citation[0].length) : line;
        if (citation) {
          const sourceLink = document.createElement("a");
          sourceLink.className = "ask-vault-citation";
          sourceLink.href = `#${evidenceTargetPrefix}${citation[1]}`;
          sourceLink.textContent = `[${citation[1]}]`;
          sourceLink.setAttribute("aria-label", `View catalog evidence ${citation[1]}`);
          item.append(sourceLink, document.createTextNode(" "));
        }
        const separator = citedLine.indexOf(":");
        if (separator > 0) {
          const title = document.createElement("strong");
          title.textContent = citedLine.slice(0, separator);
          item.append(title, document.createTextNode(citedLine.slice(separator)));
        } else item.append(citedLine);
        list.append(item);
      });
      message.append(list);
      return;
    }
    const text = document.createElement("p");
    const singleLine = answerLines[0] || answer;
    const citation = singleLine.match(/^\[(\d+)\]\s*/);
    const citedLine = citation ? singleLine.slice(citation[0].length) : singleLine;
    const separator = citedLine.indexOf(":");
    if (separator > 0) {
      const title = document.createElement("strong");
      title.textContent = citedLine.slice(0, separator);
      text.append(title, document.createTextNode(citedLine.slice(separator)));
    } else text.textContent = citedLine;
    message.append(text);
  };
  const sendGuideRequest = async ({ query, displayQuery = query, vibe = "", favoriteTitle = "", saveTaste = false, scope = activeScope }) => {
    const submit = form.querySelector("button[type='submit']");
    if (!query || submit.disabled) return;
    const requestData = new FormData(form);
    requestData.set("q", query);
    if (activeTopic) {
      requestData.set("context_query", activeTopic);
      requestData.set("shown_ids", shownShowIds.join(","));
    }
    if (scope) requestData.set("scope", scope);
    if (vibe) requestData.set("vibe", vibe);
    if (favoriteTitle) requestData.set("favorite_title", favoriteTitle);
    if (saveTaste) requestData.set("save_taste", "1");
    addMessage("user", displayQuery);
    input.value = "";
    submit.disabled = true;
    const pending = addMessage("assistant is-loading", "Finding shows in the Vault…");
    try {
      const response = await fetch(form.action, { method: "POST", body: requestData, credentials: "same-origin", headers: { Accept: "application/json", "X-Requested-With": "XMLHttpRequest" } });
      const data = await response.json().catch(() => null);
      if (!response.ok || !data) throw new Error("WatchVault could not answer that right now.");
      if (data.error) throw new Error(data.error);
      const evidenceTargetPrefix = `catalog-evidence-${++responseNumber}-`;
      activeTopic = data.topic_query || query;
      activeScope = scope;
      if (data.mode === "new") shownShowIds = data.show_ids || [];
      else shownShowIds = [...new Set([...shownShowIds, ...(data.show_ids || [])])];
      pending.classList.remove("is-loading");
      pending.innerHTML = "";
      if (data.taste_saved) {
        const saved = document.createElement("p");
        saved.className = "ask-vault-profile-note";
        saved.textContent = data.favorite_found ? "I’ll use this vibe and favorite show for future picks." : "I’ll use this vibe for future picks.";
        pending.append(saved);
      }
      appendAnswer(pending, data.answer, evidenceTargetPrefix);
      if (data.cards) {
        const sources = document.createElement("section");
        sources.className = "ask-vault-sources";
        sources.innerHTML = '<p class="eyebrow">BASED ON THESE CATALOG RECORDS</p><div class="ask-vault-cards"></div>';
        sources.querySelector(".ask-vault-cards").innerHTML = data.cards;
        sources.querySelectorAll("[id^='catalog-evidence-']").forEach((card) => {
          const evidenceNumber = card.id.replace("catalog-evidence-", "");
          card.id = `${evidenceTargetPrefix}${evidenceNumber}`;
        });
        pending.append(sources);
        document.dispatchEvent(new CustomEvent("image-fallback:content-added", { detail: sources }));
        document.dispatchEvent(new CustomEvent("watchlist:content-added", { detail: sources }));
      }
    } catch (error) {
      pending.classList.remove("is-loading");
      pending.textContent = error.message || "WatchVault could not answer that right now.";
    } finally {
      submit.disabled = false;
      input.focus();
      scrollToNewest();
    }
  };

  if (trigger) trigger.addEventListener("click", () => setOpen(true));
  if (closeButton) closeButton.addEventListener("click", () => setOpen(false));
  if (backdrop) backdrop.addEventListener("click", () => setOpen(false));
  if (!isConcierge) document.addEventListener("keydown", (event) => { if (event.key === "Escape") setOpen(false); });
  document.querySelector("[data-concierge-start]")?.addEventListener("click", () => {
    input.focus();
    log.querySelector("[data-ai-guide-vibe]")?.scrollIntoView({ behavior: "smooth", block: "center" });
  });
  document.querySelector("[data-ai-guide-reset]")?.addEventListener("click", () => {
    resetConversation();
    input.focus();
  });
  document.querySelectorAll("[data-ai-guide-fill]").forEach((button) => {
    button.addEventListener("click", () => {
      const query = button.dataset.aiGuideFill || "";
      const scope = button.dataset.aiGuideScope || "";
      sendGuideRequest({ query, displayQuery: button.textContent.trim().replace(/["“”]/g, ""), scope });
    });
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      form.requestSubmit();
    }
  });
  const handleVibe = (vibeButton) => {
      selectedVibe = vibeButton.dataset.aiGuideVibe;
      awaitingFavorite = true;
      addMessage("user", vibeLabels[selectedVibe] || selectedVibe);
      const followup = addMessage("assistant", "Great choice. Name one show you loved, or skip and I’ll make picks from that vibe.");
      const controls = document.createElement("div");
      controls.className = "ask-vault-followup";
      const skip = document.createElement("button");
      skip.type = "button";
      skip.className = "ask-vault-skip";
      skip.dataset.aiGuideSkipFavorite = "true";
      skip.textContent = "Skip for now";
      controls.append(skip);
      followup.append(controls);
      input.placeholder = "Name a show you loved...";
      input.focus();
  };
  document.querySelectorAll("[data-ai-guide-vibe]").forEach((button) => {
    if (!log.contains(button)) button.addEventListener("click", () => handleVibe(button));
  });
  log.addEventListener("click", (event) => {
    const vibeButton = event.target.closest("[data-ai-guide-vibe]");
    if (vibeButton) {
      handleVibe(vibeButton);
      return;
    }
    if (event.target.closest("[data-ai-guide-skip-favorite]") && selectedVibe && awaitingFavorite) {
      awaitingFavorite = false;
      input.placeholder = "Ask WatchVault...";
      sendGuideRequest({ query: `${selectedVibe} TV shows`, displayQuery: "Skip for now", vibe: selectedVibe, saveTaste: true });
    }
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const typed = input.value.trim();
    if (!typed) return;
    if (awaitingFavorite && selectedVibe) {
      awaitingFavorite = false;
      input.placeholder = "Ask WatchVault...";
      sendGuideRequest({ query: `${selectedVibe} TV shows`, displayQuery: typed, vibe: selectedVibe, favoriteTitle: typed, saveTaste: true });
      return;
    }
    sendGuideRequest({ query: typed });
  });
})();
