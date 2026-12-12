(() => {
  const drawer = document.querySelector("[data-ai-guide-drawer], [data-ai-guide-concierge]");
  if (!drawer) return;
  const isConcierge = drawer.hasAttribute("data-ai-guide-concierge");
  if (isConcierge) {
    initConciergeChat(drawer);
    return;
  }
  const trigger = document.querySelector("[data-ai-guide-open]");
  const backdrop = document.querySelector("[data-ai-guide-backdrop]");
  const closeButton = drawer.querySelector("[data-ai-guide-close]");
  const form = drawer.querySelector("[data-ai-guide-form]");
  const input = drawer.querySelector("input[name='q']");
  const log = drawer.querySelector("[data-ai-guide-log]");
  if (!form || !input || !log) return;
  const scrollArea = drawer.querySelector("[data-chat-scroll]") || log;
  const hero = drawer.querySelector("#concierge-hero");
  const status = drawer.querySelector("[data-chat-status]");
  const scrollBottomButton = drawer.querySelector("[data-chat-scroll-bottom]");
  const welcome = log.innerHTML;
  let activeTopic = "";
  let activeScope = "";
  let shownShowIds = [];
  let responseNumber = 0;
  let selectedVibe = "";
  let awaitingFavorite = false;

  const vibeLabels = { funny: "Funny", dark: "Dark", mysterious: "Mysterious", action: "Action-packed", emotional: "Emotional", scary: "Scary" };
  const setStatus = (text = "Online") => {
    if (!status) return;
    status.textContent = text;
    status.closest(".chat-contact")?.classList.toggle("is-typing", text === "typing...");
  };
  const refreshMessageGroups = () => {
    const messages = [...log.querySelectorAll("[data-sender]")];
    messages.forEach((message, index) => {
      const previous = messages[index - 1];
      const next = messages[index + 1];
      const samePrevious = previous?.dataset.sender === message.dataset.sender;
      const sameNext = next?.dataset.sender === message.dataset.sender;
      message.classList.toggle("is-grouped-with-previous", Boolean(samePrevious));
      message.classList.toggle("is-grouped-with-next", Boolean(sameNext));
    });
  };
  const updateOverflowState = () => {
    const overflow = scrollArea.scrollHeight > scrollArea.clientHeight + 4;
    const hasConversation = log.querySelectorAll("[data-sender]").length > 1;
    drawer.classList.toggle("has-chat-overflow", overflow && hasConversation);
    if (scrollBottomButton) {
      const nearBottom = scrollArea.scrollHeight - scrollArea.scrollTop - scrollArea.clientHeight < 44;
      scrollBottomButton.hidden = !overflow || !hasConversation || nearBottom;
    }
  };
  const scrollToNewest = (behavior = "smooth") => {
    scrollArea.scrollTo({ top: scrollArea.scrollHeight, behavior });
    requestAnimationFrame(updateOverflowState);
  };
  const addMessage = (kind, text = "") => {
    const message = document.createElement("article");
    const sender = kind.includes("user") ? "user" : "assistant";
    message.className = `ask-vault-message chat-message ${kind}`;
    message.dataset.sender = sender;
    if (sender === "assistant") {
      const avatar = document.createElement("div");
      avatar.className = "chat-message-avatar";
      avatar.setAttribute("aria-hidden", "true");
      avatar.textContent = "WV";
      message.append(avatar);
    }
    const bubble = document.createElement("div");
    bubble.className = "chat-message-bubble";
    if (kind.includes("is-loading")) {
      bubble.classList.add("chat-typing-bubble");
      bubble.setAttribute("aria-label", "WatchVault is typing");
      bubble.innerHTML = '<span></span><span></span><span></span>';
    } else {
      const paragraph = document.createElement("p");
      paragraph.textContent = text;
      bubble.append(paragraph);
    }
    const meta = document.createElement("small");
    meta.className = "chat-message-meta";
    meta.textContent = sender === "user" ? "Sent" : "Online";
    message.append(bubble, meta);
    log.append(message);
    refreshMessageGroups();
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
    hero?.classList.remove("is-hidden");
    setStatus();
    refreshMessageGroups();
    scrollToNewest("auto");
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
    const target = message.querySelector(".chat-message-bubble") || message;
    const answerLines = answer.split(/\r?\n/).map((line) => line.replace(/^[-*•]\s*/, "").trim()).filter(Boolean);
    const fitLabel = document.createElement("p");
    fitLabel.className = "concierge-fit-label";
    fitLabel.textContent = "WHY THIS FITS YOU";
    target.append(fitLabel);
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
      target.append(list);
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
    target.append(text);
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
    hero?.classList.add("is-hidden");
    addMessage("user", displayQuery);
    input.value = "";
    submit.disabled = true;
    setStatus("typing...");
    const pending = addMessage("assistant is-loading");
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
      const bubble = pending.querySelector(".chat-message-bubble");
      bubble.classList.remove("chat-typing-bubble");
      bubble.removeAttribute("aria-label");
      bubble.innerHTML = "";
      if (data.taste_saved) {
        const saved = document.createElement("p");
        saved.className = "ask-vault-profile-note";
        saved.textContent = data.favorite_found ? "I’ll use this vibe and favorite show for future picks." : "I’ll use this vibe for future picks.";
        bubble.append(saved);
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
        bubble.append(sources);
        document.dispatchEvent(new CustomEvent("image-fallback:content-added", { detail: sources }));
        document.dispatchEvent(new CustomEvent("watchlist:content-added", { detail: sources }));
      }
    } catch (error) {
      pending.classList.remove("is-loading");
      const bubble = pending.querySelector(".chat-message-bubble");
      bubble.classList.remove("chat-typing-bubble");
      bubble.innerHTML = "";
      const paragraph = document.createElement("p");
      paragraph.textContent = error.message || "WatchVault could not answer that right now.";
      bubble.append(paragraph);
    } finally {
      submit.disabled = false;
      setStatus();
      refreshMessageGroups();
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
      (followup.querySelector(".chat-message-bubble") || followup).append(controls);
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
  scrollArea.addEventListener("scroll", updateOverflowState, { passive: true });
  scrollBottomButton?.addEventListener("click", () => scrollToNewest());
  new ResizeObserver(updateOverflowState).observe(scrollArea);
  new MutationObserver(() => {
    refreshMessageGroups();
    updateOverflowState();
  }).observe(log, { childList: true, subtree: true });
  refreshMessageGroups();
  updateOverflowState();
  function initConciergeChat(stage) {
    const form = stage.querySelector("[data-ai-guide-form]");
    const input = stage.querySelector("input[name='q']");
    const stream = stage.querySelector("[data-ai-guide-log]");
    const hero = stage.querySelector("#concierge-hero");
    const scrollArea = stage.querySelector("[data-chat-scroll]");
    const status = stage.querySelector("[data-chat-status]");
    const scrollButton = stage.querySelector("[data-chat-scroll-bottom]");
    if (!form || !input || !stream || !scrollArea) return;

    let activeTopic = "";
    let activeScope = "";
    let shownShowIds = [];
    let responseNumber = 0;
    let lastSender = null;
    let isGenerating = false;
    let followNewest = true;
    let automaticScrollUntil = 0;

    const setStatus = (text = "Online · catalog ready", typing = false) => {
      if (!status) return;
      status.textContent = text;
      status.classList.toggle("t-positive-text", !typing);
      status.classList.toggle("t-text-muted", typing);
    };
    const time = () => new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" }).format(new Date());
    const pause = (milliseconds) => new Promise((resolve) => window.setTimeout(resolve, milliseconds));
    const nearBottom = () => scrollArea.scrollHeight - scrollArea.scrollTop - scrollArea.clientHeight < 160;
    const scrollToBottom = (force = false) => {
      if (!force && !followNewest) return;
      requestAnimationFrame(() => requestAnimationFrame(() => {
        if (force || followNewest) {
          automaticScrollUntil = Date.now() + 550;
          scrollArea.scrollTo({ top: scrollArea.scrollHeight, behavior: "smooth" });
        }
      }));
    };
    const updateScrollButton = () => {
      const overflow = scrollArea.scrollHeight > scrollArea.clientHeight + 4;
      const distance = scrollArea.scrollHeight - scrollArea.scrollTop - scrollArea.clientHeight;
      const show = !stream.classList.contains("hidden") && overflow && distance > 120;
      stage.classList.toggle("has-chat-overflow", overflow);
      scrollButton.classList.toggle("hidden", !show);
      scrollButton.classList.toggle("flex", show);
    };
    const ensureConversation = () => {
      if (!stream.classList.contains("hidden")) return;
      hero.classList.add("hidden");
      stream.classList.remove("hidden");
      const divider = document.createElement("div");
      divider.className = "flex justify-center my-3";
      divider.innerHTML = '<span class="px-3 py-0.5 rounded-full t-surface border t-border text-[10px] font-mono t-text-muted">Today · Session Started</span>';
      stream.append(divider);
    };
    const appendUser = (text) => {
      const grouped = lastSender === "user";
      lastSender = "user";
      const row = document.createElement("div");
      row.className = `${grouped ? "mt-1" : "mt-4"} flex flex-col items-end animate-msg-out`;
      row.innerHTML = `<div class="max-w-[82%] sm:max-w-[70%] px-4 py-2.5 ${grouped ? "rounded-2xl rounded-tr-md rounded-br-sm" : "rounded-2xl rounded-br-sm"} t-user-bubble text-sm leading-relaxed"></div><div class="user-receipt flex items-center gap-1.5 mt-1 px-1 text-[10px] font-mono t-text-muted"><span>${time()}</span><span>·</span><span class="receipt-status">Sent</span></div>`;
      row.querySelector("div").textContent = text;
      if (grouped) stream.querySelectorAll(".user-receipt").forEach((receipt, index, list) => { if (index === list.length - 1) receipt.classList.add("hidden"); });
      stream.append(row);
      return row;
    };
    const markReceiptSeen = (row) => {
      const receipt = row.querySelector(".receipt-status");
      if (!receipt) return;
      receipt.textContent = "Seen";
      receipt.classList.add("is-seen");
    };
    const createAssistantTurn = () => {
      const grouped = lastSender === "assistant";
      lastSender = "assistant";
      const row = document.createElement("div");
      row.className = `${grouped ? "mt-1.5" : "mt-4"} flex items-end gap-2.5 animate-msg-in`;
      const radius = grouped ? "rounded-2xl rounded-tl-md rounded-bl-sm" : "rounded-2xl rounded-bl-sm";
      row.innerHTML = `${grouped ? '<div class="w-7 shrink-0"></div>' : '<div class="w-7 h-7 rounded-full t-accent-bg flex items-center justify-center font-serif text-sm font-bold shrink-0 mb-5 shadow-sm">W</div>'}<div class="flex-1 min-w-0 flex flex-col items-start"><div class="typing-bubble inline-flex items-center gap-2.5 px-4 py-3 ${radius} t-bot-bubble"><div class="flex items-center gap-1"><span class="w-1.5 h-1.5 rounded-full msg-typing-dot" style="background-color:var(--accent)"></span><span class="w-1.5 h-1.5 rounded-full msg-typing-dot" style="background-color:var(--accent)"></span><span class="w-1.5 h-1.5 rounded-full msg-typing-dot" style="background-color:var(--accent)"></span></div><span class="text-[11px] font-mono t-text-muted">Finding the best catalog match...</span></div><div class="assistant-delivery hidden w-full flex flex-col items-start"><div class="assistant-answer max-w-[88%] sm:max-w-[78%] px-4 py-2.5 ${radius} t-bot-bubble text-sm leading-relaxed animate-msg-in"></div><div class="assistant-extra hidden w-full mt-2"></div><div class="flex flex-wrap items-center gap-1.5 mt-1 px-1 text-[10px] font-mono t-text-muted"><span>${time()}</span><span>·</span><span class="t-positive-text">✓ Catalog-grounded</span></div></div></div>`;
      stream.append(row);
      return row;
    };
    const appendAnswer = (target, answer, prefix) => {
      const lines = String(answer || "").split(/\r?\n/).map((line) => line.replace(/^[-*•]\s*/, "").trim()).filter(Boolean);
      if (lines.length > 1) {
        const list = document.createElement("ul"); list.className = "ask-vault-answer-list";
        lines.forEach((line) => { const item = document.createElement("li"); const hit = line.match(/^\[(\d+)\]\s*/); const clean = hit ? line.slice(hit[0].length) : line; if (hit) { const link = document.createElement("a"); link.href = `#${prefix}${hit[1]}`; link.className = "ask-vault-citation"; link.textContent = `[${hit[1]}]`; item.append(link, document.createTextNode(" ")); } const divider = clean.indexOf(":"); if (divider > 0) { const title = document.createElement("strong"); title.textContent = clean.slice(0, divider); item.append(title, document.createTextNode(clean.slice(divider))); } else item.append(clean); list.append(item); });
        target.append(list);
      } else {
        const text = document.createElement("p"); const clean = lines[0] || String(answer || ""); const divider = clean.indexOf(":"); if (divider > 0) { const title = document.createElement("strong"); title.textContent = clean.slice(0, divider); text.append(title, document.createTextNode(clean.slice(divider))); } else text.textContent = clean; target.append(text);
      }
    };
    const bindRecommendationActions = (container) => {
      container.querySelectorAll("[data-concierge-accept]").forEach((form) => {
        if (form.dataset.bound) return;
        form.dataset.bound = "true";
        form.addEventListener("submit", async (event) => {
          event.preventDefault();
          const button = form.querySelector("button");
          if (!button || button.disabled) return;
          const originalLabel = button.textContent;
          button.disabled = true;
          button.textContent = "Adding…";
          try {
            const response = await fetch(form.action, {
              method: "POST",
              body: new FormData(form),
              credentials: "same-origin",
              headers: { Accept: "application/json", "X-Requested-With": "XMLHttpRequest" },
            });
            const data = await response.json().catch(() => null);
            if (!response.ok || !data) throw new Error("Could not add this show to your WatchVault.");
            button.textContent = "✓ Watching";
            form.closest("[data-concierge-recommendation]")?.classList.add("is-accepted");
          } catch (error) {
            button.disabled = false;
            button.textContent = originalLabel;
          }
        });
      });
      container.querySelectorAll("[data-concierge-skip]").forEach((button) => {
        if (button.dataset.bound) return;
        button.dataset.bound = "true";
        button.addEventListener("click", () => {
          if (isGenerating) return;
          button.closest("[data-concierge-recommendation]")?.classList.add("is-skipped");
          send({ query: "Not the vibe", displayQuery: "Not the vibe", scope: activeScope });
        });
      });
    };
    const reset = () => { stream.replaceChildren(); stream.classList.add("hidden"); hero.classList.remove("hidden"); scrollButton.classList.add("hidden"); scrollButton.classList.remove("flex"); activeTopic = ""; activeScope = ""; shownShowIds = []; responseNumber = 0; lastSender = null; followNewest = true; setStatus(); form.reset(); input.focus(); };
    const send = async ({ query, displayQuery = query, scope = activeScope }) => {
      if (!query || isGenerating) return;
      followNewest = true;
      ensureConversation();
      const userRow = appendUser(displayQuery); scrollToBottom(true);
      const request = new FormData(form); request.set("q", query); if (activeTopic) { request.set("context_query", activeTopic); request.set("shown_ids", shownShowIds.join(",")); } if (scope) request.set("scope", scope);
      isGenerating = true; form.querySelector("button[type='submit']").disabled = true; input.value = ""; setStatus("typing...", true);
      const responsePromise = fetch(form.action, { method: "POST", body: request, credentials: "same-origin", headers: { Accept: "application/json", "X-Requested-With": "XMLHttpRequest" } });
      window.setTimeout(() => markReceiptSeen(userRow), 260);
      await pause(180);
      const row = createAssistantTurn(); scrollToBottom();
      try {
        const response = await responsePromise;
        const data = await response.json().catch(() => null); if (!response.ok || !data || data.error) throw new Error(data?.error || "WatchVault could not answer that right now.");
        activeTopic = data.topic_query || query; activeScope = scope; shownShowIds = data.mode === "new" ? (data.show_ids || []) : [...new Set([...shownShowIds, ...(data.show_ids || [])])];
        row.querySelector(".typing-bubble")?.remove(); const delivered = row.querySelector(".assistant-delivery"); const answer = row.querySelector(".assistant-answer"); delivered.classList.remove("hidden");
        const prefix = `catalog-evidence-${++responseNumber}-`; appendAnswer(answer, data.answer, prefix);
        if (data.cards) { const extra = row.querySelector(".assistant-extra"); const sources = document.createElement("section"); sources.className = "ask-vault-sources"; sources.innerHTML = '<div class="ask-vault-cards"></div>'; sources.querySelector(".ask-vault-cards").innerHTML = data.cards; sources.querySelectorAll("[id^='catalog-evidence-']").forEach((card) => { card.id = `${prefix}${card.id.replace("catalog-evidence-", "")}`; }); extra.append(sources); extra.classList.remove("hidden"); bindRecommendationActions(sources); document.dispatchEvent(new CustomEvent("image-fallback:content-added", { detail: sources })); }
      } catch (error) {
        row.querySelector(".typing-bubble")?.remove(); const delivered = row.querySelector(".assistant-delivery"); delivered.classList.remove("hidden"); const answer = row.querySelector(".assistant-answer"); answer.textContent = error.message || "WatchVault could not answer that right now.";
      } finally { isGenerating = false; form.querySelector("button[type='submit']").disabled = false; setStatus(); input.focus(); scrollToBottom(); updateScrollButton(); }
    };
    form.addEventListener("submit", (event) => { event.preventDefault(); const query = input.value.trim(); if (query) send({ query }); });
    input.addEventListener("keydown", (event) => { if (event.key === "Enter") { event.preventDefault(); form.requestSubmit(); } });
    document.querySelector("[data-ai-guide-reset]")?.addEventListener("click", reset);
    document.querySelectorAll("[data-ai-guide-fill]").forEach((button) => button.addEventListener("click", () => send({ query: button.dataset.aiGuideFill || "", displayQuery: button.textContent.trim().replace(/[\"“”]/g, ""), scope: button.dataset.aiGuideScope || "" })));
    scrollArea.addEventListener("scroll", () => { if (Date.now() >= automaticScrollUntil) followNewest = nearBottom(); updateScrollButton(); }, { passive: true }); scrollButton.addEventListener("click", () => { followNewest = true; scrollToBottom(true); }); new ResizeObserver(updateScrollButton).observe(scrollArea); new MutationObserver(updateScrollButton).observe(stream, { childList: true, subtree: true });
  }
})();
