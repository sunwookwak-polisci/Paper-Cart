(() => {
  const list = document.querySelector("[data-paper-list]");
  if (!list) return;
  const view = list.dataset.status || "";

  // A page restored by Back can be out of date; fetch the list as it is now.
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) window.location.reload();
  });

  list.addEventListener("submit", (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || !form.matches(".status-form, .star-form")) return;
    if (form.dataset.native === "1") {
      delete form.dataset.native;
      return;
    }
    event.preventDefault();
    if (form.dataset.pending === "1") return;
    form.dataset.pending = "1";
    const submitter = event.submitter;
    submitAction(form, submitter).finally(() => {
      delete form.dataset.pending;
    });
  });

  async function submitAction(form, submitter) {
    const body = new FormData(form);
    const starring = form.classList.contains("star-form");
    if (starring) body.set("inline", "1");
    if (submitter instanceof HTMLButtonElement && submitter.name) {
      body.set(submitter.name, submitter.value);
    }
    const article = form.closest("article");
    const star = article.querySelector(".star-button");
    const previousStar = star.value;
    const scrollY = window.scrollY;
    let response;
    try {
      response = await fetch(form.action, { method: "POST", body });
    } catch {
      submitNatively(form, submitter);
      return;
    }
    if (!response.ok) {
      submitNatively(form, submitter);
      return;
    }
    if (starring) {
      if (response.redirected) {
        window.location.assign(response.url);
        return;
      }
      const { count } = await response.json();
      document.querySelector('[data-count="starred"]').textContent = count;
      const starred = body.get("starred") === "1";
      if (!starred && view === "starred") {
        removeArticle(article);
      } else {
        submitter.setAttribute("aria-pressed", String(starred));
        submitter.title = starred ? "Unstar" : "Star";
        submitter.value = starred ? "0" : "1";
      }
      return;
    }
    if (!landedOnList(response, body)) {
      // Nothing moved here: the library was unavailable, or the paper had
      // already left this list. Show the page the server sent instead.
      window.location.assign(response.url);
      return;
    }
    const nextStatus = String(body.get("status") || "");
    const fresh = await replaceCounts(response);
    if (nextStatus === view) return;
    if (!article.isConnected) return;
    if ((view === "all" || view === "starred") && nextStatus !== "removed") {
      refreshArticle(article, fresh, previousStar);
    } else {
      removeArticle(article);
    }
    restoreScroll(scrollY);
  }

  // On All and Starred the paper stays; swap in its new status label and buttons.
  function refreshArticle(article, fresh, previousStar) {
    const doi = article.getAttribute("data-doi");
    const updated = Array.from(fresh.querySelectorAll("[data-paper-list] article")).find(
      (node) => node.getAttribute("data-doi") === doi
    );
    if (!updated) {
      removeArticle(article);
      return;
    }
    const replacement = document.importNode(updated, true);
    // A star click can still be saving when the status response arrives.
    const star = article.querySelector(".star-button");
    if (star.form.dataset.pending || star.value !== previousStar) {
      replacement.querySelector(".star-form").replaceWith(star.form);
    }
    const pick = article.querySelector("[data-bulk-pick]");
    const freshPick = replacement.querySelector("[data-bulk-pick]");
    if (pick instanceof HTMLInputElement && freshPick instanceof HTMLInputElement) {
      freshPick.checked = pick.checked;
    }
    const abstract = article.querySelector("details.abstract");
    const freshAbstract = replacement.querySelector("details.abstract");
    if (abstract instanceof HTMLDetailsElement && freshAbstract instanceof HTMLDetailsElement) {
      freshAbstract.open = abstract.open;
    }
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    article.replaceWith(replacement);
  }

  function landedOnList(response, body) {
    if (!response.url) return true;
    const landed = new URL(response.url, window.location.href);
    const expected = new URL(String(body.get("next") || "/"), window.location.href);
    return landed.pathname === expected.pathname && !landed.searchParams.has("moved_elsewhere");
  }

  function submitNatively(form, submitter) {
    form.dataset.native = "1";
    if (submitter instanceof HTMLElement) form.requestSubmit(submitter);
    else form.requestSubmit();
  }

  async function replaceCounts(response) {
    const html = await response.text();
    const fresh = new DOMParser().parseFromString(html, "text/html");
    document.querySelectorAll("[data-count]").forEach((node) => {
      const status = node.getAttribute("data-count");
      const updated = fresh.querySelector(`[data-count="${status}"]`);
      if (updated) node.textContent = updated.textContent;
    });
    // Undo and Redo now point at this move.
    const history = document.querySelector("[data-history]");
    const freshHistory = fresh.querySelector("[data-history]");
    if (history && freshHistory) history.replaceWith(document.importNode(freshHistory, true));
    return fresh;
  }

  function removeArticle(article) {
    const group = article.closest("details.journal-group");
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    article.remove();
    if (group) {
      const left = group.querySelectorAll("article").length;
      const count = group.querySelector("[data-journal-count]");
      if (!left) group.remove();
      else if (count) count.textContent = `${left} ${left === 1 ? "paper" : "papers"}`;
    }
    if (!list.querySelector("article")) {
      const empty = document.createElement("p");
      empty.className = "empty";
      empty.textContent = list.dataset.empty || "";
      list.append(empty);
    }
  }

  function restoreScroll(scrollY) {
    const apply = () => window.scrollTo(0, scrollY);
    apply();
    requestAnimationFrame(apply);
  }
})();
