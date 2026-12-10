(() => {
  const drawer = document.querySelector("[data-ai-guide-drawer]");
  if (!drawer) return;
  const trigger = document.querySelector("[data-ai-guide-open]");
  const backdrop = document.querySelector("[data-ai-guide-backdrop]");
  const closeButton = drawer.querySelector("[data-ai-guide-close]");
  const form = drawer.querySelector("[data-ai-guide-form]");
  const input = drawer.querySelector("input[name='q']");
  const log = drawer.querySelector("[data-ai-guide-log]");
  const welcome = log.innerHTML;
  let activeTopic = "";
  let shownShowIds = [];
  let responseNumber = 0;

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
  const setOpen = (open) => {
    drawer.classList.toggle("is-open", open);
    drawer.setAttribute("aria-hidden", String(!open));
    backdrop.hidden = !open;
    trigger.setAttribute("aria-expanded", String(open));
    document.body.classList.toggle("has-ai-guide-open", open);
    if (open) input.focus();
    else {
      form.reset();
      log.innerHTML = welcome;
      activeTopic = "";
      shownShowIds = [];
    }
  };
  trigger.addEventListener("click", () => setOpen(true));
  closeButton.addEventListener("click", () => setOpen(false));
  backdrop.addEventListener("click", () => setOpen(false));
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") setOpen(false); });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      form.requestSubmit();
    }
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const query = input.value.trim();
    const submit = form.querySelector("button[type='submit']");
    if (!query || submit.disabled) return;
    // Preserve the question before clearing the composer. FormData is created
    // after the visual reset so the message stays in the request as well.
    const requestData = new FormData(form);
    requestData.set("q", query);
    if (activeTopic) {
      requestData.set("context_query", activeTopic);
      requestData.set("shown_ids", shownShowIds.join(","));
    }
    addMessage("user", query);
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
      if (data.mode === "new") shownShowIds = data.show_ids || [];
      else shownShowIds = [...new Set([...shownShowIds, ...(data.show_ids || [])])];
      pending.classList.remove("is-loading");
      pending.innerHTML = "";
      const answerLines = data.answer.split(/\r?\n/).map((line) => line.replace(/^[-*•]\s*/, "").trim()).filter(Boolean);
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
          } else {
            item.append(citedLine);
          }
          list.append(item);
        });
        pending.append(list);
      } else {
        const text = document.createElement("p");
        text.textContent = data.answer;
        pending.append(text);
      }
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
      }
    } catch (error) {
      pending.classList.remove("is-loading");
      pending.textContent = error.message || "WatchVault could not answer that right now.";
    } finally {
      submit.disabled = false;
      input.focus();
      scrollToNewest();
    }
  });
})();
