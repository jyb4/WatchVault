(() => {
  const drawer = document.querySelector("[data-ai-guide-drawer]");
  if (!drawer) return;
  const trigger = document.querySelector("[data-ai-guide-open]");
  const backdrop = document.querySelector("[data-ai-guide-backdrop]");
  const closeButton = drawer.querySelector("[data-ai-guide-close]");
  const form = drawer.querySelector("[data-ai-guide-form]");
  const input = drawer.querySelector("textarea[name='q']");
  const status = drawer.querySelector("[data-ai-guide-status]");
  const answer = drawer.querySelector("[data-ai-guide-answer]");
  const answerText = drawer.querySelector("[data-ai-guide-answer-text]");
  const sources = drawer.querySelector("[data-ai-guide-sources]");
  const cards = drawer.querySelector("[data-ai-guide-cards]");

  const setOpen = (open) => {
    drawer.classList.toggle("is-open", open);
    drawer.setAttribute("aria-hidden", String(!open));
    backdrop.hidden = !open;
    trigger.setAttribute("aria-expanded", String(open));
    document.body.classList.toggle("has-ai-guide-open", open);
    if (open) input.focus();
    else {
      form.reset();
      status.textContent = "";
      answer.hidden = true;
      sources.hidden = true;
      cards.innerHTML = "";
    }
  };
  trigger.addEventListener("click", () => setOpen(true));
  closeButton.addEventListener("click", () => setOpen(false));
  backdrop.addEventListener("click", () => setOpen(false));
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") setOpen(false); });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      form.requestSubmit();
    }
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submit = form.querySelector("button[type='submit']");
    if (submit.disabled) return;
    submit.disabled = true;
    submit.textContent = "Finding shows…";
    status.textContent = "Searching WatchVault…";
    answer.hidden = true;
    sources.hidden = true;
    try {
      const response = await fetch(form.action, { method: "POST", body: new FormData(form), credentials: "same-origin", headers: { Accept: "application/json", "X-Requested-With": "XMLHttpRequest" } });
      const data = await response.json().catch(() => null);
      if (!response.ok || !data) throw new Error("WatchVault could not answer that right now.");
      if (data.error) throw new Error(data.error);
      answerText.textContent = data.answer;
      cards.innerHTML = data.cards;
      answer.hidden = !data.answer;
      sources.hidden = !data.cards;
      status.textContent = "";
      document.dispatchEvent(new CustomEvent("image-fallback:content-added", { detail: cards }));
    } catch (error) {
      status.textContent = error.message || "WatchVault could not answer that right now.";
    } finally {
      submit.disabled = false;
      submit.textContent = "Ask WatchVault";
    }
  });
})();
