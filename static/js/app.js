(function () {
  "use strict";

  const shownNotificationIds = new Set();
  let lastPolledId = 0;

  function csrfToken() {
    const input = document.querySelector('input[name="csrfmiddlewaretoken"]');
    return input ? input.value : "";
  }

  function setClock() {
    const todayEl = document.getElementById("kaveCurrentDate");
    const dateEl = document.getElementById("kaveDashboardDate");
    const timeEl = document.getElementById("kaveDashboardTime");
    const now = new Date();
    const todayText = now.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric", year: "numeric" });
    const timeText = now.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
    if (todayEl) todayEl.textContent = todayText;
    if (dateEl) dateEl.textContent = todayText;
    if (timeEl) timeEl.textContent = timeText;
    document.title = `KAVE Things · ${now.toLocaleDateString(undefined, { month: "short", day: "numeric" })}`;
  }

  function initSidebar() {
    const sidebar = document.getElementById("kaveSidebar");
    const backdrop = document.getElementById("kaveSidebarBackdrop");
    if (!sidebar || !backdrop) return;
    document.querySelectorAll("[data-kave-open-sidebar]").forEach((button) => {
      button.addEventListener("click", () => {
        sidebar.classList.add("open");
        backdrop.classList.add("show");
      });
    });
    backdrop.addEventListener("click", () => {
      sidebar.classList.remove("open");
      backdrop.classList.remove("show");
    });
    sidebar.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => {
        sidebar.classList.remove("open");
        backdrop.classList.remove("show");
      });
    });
    window.addEventListener("resize", () => {
      if (window.innerWidth >= 992) {
        sidebar.classList.remove("open");
        backdrop.classList.remove("show");
      }
    });
  }

  function initHomeLink() {
    const link = document.querySelector("[data-kave-home]");
    if (!link) return;
    link.addEventListener("click", (event) => {
      event.preventDefault();
      const url = link.getAttribute("href");
      const target = new URL(url, window.location.origin);
      if (window.location.pathname === target.pathname) {
        window.location.reload();
      } else {
        window.location.assign(url);
      }
    });
  }

  function initBottomNav() {
    const links = document.querySelectorAll(".kave-bottom-nav a");
    const page = document.body.dataset.page;
    links.forEach((link) => {
      if (link.getAttribute("data-kave-page") === page) link.classList.add("active");
      link.addEventListener("click", () => {
        document.querySelectorAll(".kave-bottom-link").forEach((item) => item.classList.remove("active"));
        link.classList.add("active");
      });
    });
  }

  function initTaskToggles() {
    document.querySelectorAll("[data-task-toggle]").forEach((button) => {
      button.addEventListener("click", async (event) => {
        event.preventDefault();
        const form = button.closest("form");
        if (!form) return;
        const taskId = button.getAttribute("data-task-id");
        const response = await fetch(`/tasks/${taskId}/toggle/`, {
          method: "POST",
          headers: { "X-Requested-With": "XMLHttpRequest", "X-CSRFToken": csrfToken(), "Content-Type": "application/json", "Accept": "application/json" },
          body: JSON.stringify({}),
          credentials: "same-origin",
        });
        const data = await response.json();
        const card = button.closest(".kave-task-card");
        const checkbox = button.querySelector(".kave-task-checkbox");
        const completed = Boolean(data.completed);
        button.classList.toggle("is-completed", completed);
        card?.classList.toggle("is-completed", completed);
        if (checkbox) {
          checkbox.innerHTML = completed
            ? '<i class="bi bi-check2-circle-fill"></i>'
            : '<i class="bi bi-circle"></i>';
        }
        if (data.stats) {
          const progress = document.querySelector(".kave-progress-bar");
          const progressText = document.querySelector(".kave-progress-numbers");
          if (progress && progressText) {
            const percent = data.stats.progress;
            progress.style.width = `${percent}%`;
            progressText.innerHTML = `<small>${data.stats.completed} completed</small><small>${data.stats.pending} pending</small>`;
          }
        }
      });
    });
  }

  // ---------------------------------------------------------------------
  // Todo Lists – AJAX checkbox toggle (moves completed items to the tab)
  // ---------------------------------------------------------------------
  function initTodoToggles() {
    document.querySelectorAll("[data-todo-toggle]").forEach((button) => {
      button.addEventListener("click", async (event) => {
        event.preventDefault();
        const form = button.closest("form");
        if (!form) return;
        const todoId = button.getAttribute("data-todo-id");
        button.disabled = true;
        try {
          const response = await fetch(`/todo/${todoId}/toggle/`, {
            method: "POST",
            headers: { "X-Requested-With": "XMLHttpRequest", "X-CSRFToken": csrfToken(), "Content-Type": "application/json", "Accept": "application/json" },
            body: JSON.stringify({}),
            credentials: "same-origin",
          });
          if (!response.ok) {
            form.submit();
            return;
          }
          const data = await response.json();
          const card = button.closest(".kave-task-card");
          const checkbox = button.querySelector(".kave-task-checkbox");
          const completed = Boolean(data.completed);
          card?.classList.toggle("is-completed", completed);
          if (checkbox) {
            checkbox.innerHTML = completed
              ? '<i class="bi bi-check2-circle-fill"></i>'
              : '<i class="bi bi-circle"></i>';
          }
          // Re-tab: completed todos belong on the Completed tab, so refresh
          // when the current view no longer shows the item.
          window.setTimeout(() => {
            const current = new URL(window.location.href);
            const tab = current.searchParams.get("tab") || "my";
            if (completed && tab !== "completed") window.location.reload();
            if (!completed && tab === "completed") window.location.reload();
          }, 450);
        } catch (error) {
          form.submit();
        } finally {
          button.disabled = false;
        }
      });
    });
  }

  // ---------------------------------------------------------------------
  // Confirmation dialogs before destructive submits
  // ---------------------------------------------------------------------
  function initConfirmDialogs() {
    document.querySelectorAll("form[data-confirm]").forEach((form) => {
      form.addEventListener("submit", (event) => {
        const message = form.getAttribute("data-confirm") || "Are you sure?";
        if (!window.confirm(message)) event.preventDefault();
      });
    });
    document.querySelectorAll("[data-confirm][target-form]").forEach((button) => {
      button.addEventListener("click", (event) => {
        const target = document.getElementById(button.getAttribute("target-form"));
        const message = button.getAttribute("data-confirm");
        if (!target || !window.confirm(message)) event.preventDefault();
      });
    });
  }

  // ---------------------------------------------------------------------
  // In-app toast stack (foreground notifications)
  // ---------------------------------------------------------------------
  function ensureToastStack() {
    let stack = document.getElementById("kaveToastStack");
    if (!stack) {
      stack = document.createElement("div");
      stack.className = "kave-toast-stack";
      stack.id = "kaveToastStack";
      stack.setAttribute("aria-live", "polite");
      document.body.appendChild(stack);
    }
    return stack;
  }

  function showToast(title, body, url) {
    const stack = ensureToastStack();
    const toast = document.createElement("div");
    toast.className = "kave-toast";
    toast.innerHTML = `<i class="bi bi-bell-fill"></i><span><strong></strong><small></small></span>`;
    toast.querySelector("strong").textContent = title || "KAVE Things";
    toast.querySelector("small").textContent = body || "";
    toast.addEventListener("click", () => {
      if (url) window.location.assign(url);
      toast.remove();
    });
    stack.appendChild(toast);
    window.setTimeout(() => toast.remove(), 7000);
  }

  // ---------------------------------------------------------------------
  // Foreground notification display: service-worker messages + polling
  // ---------------------------------------------------------------------
  function initNotificationFeed() {
    // Push delivered while this tab is focused → show in-app instead of a
    // duplicate system notification.
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.addEventListener("message", (event) => {
        const data = event.data || {};
        if (data.type !== "kave-notify") return;
        if (data.id) shownNotificationIds.add(data.id);
        showToast(data.title, data.body, data.url);
      });
    }

    // Poll for server-created reminders (works when Web Push is not
    // configured). The first poll only records a baseline.
    async function poll() {
      try {
        const response = await fetch(`/notifications/poll/?since=${lastPolledId}`, {
          headers: { "X-Requested-With": "XMLHttpRequest", "Accept": "application/json" },
          credentials: "same-origin",
        });
        if (!response.ok) return;
        const data = await response.json();
        const items = data.notifications || [];
        if (!items.length) return;
        const baseline = lastPolledId === 0;
        items.forEach((item) => {
          shownNotificationIds.add(item.id);
          if (!baseline) showToast(item.title, item.message, item.url);
        });
        lastPolledId = Math.max(lastPolledId, ...items.map((item) => item.id));
        updateBell(items.length, baseline ? 0 : items.length);
      } catch (error) {
        /* offline – the service worker covers the shell */
      }
    }

    function setBadge(badge, next) {
      if (!badge) return;
      if (next > 0) badge.textContent = String(next);
      else badge.remove();
    }

    function updateBell(total, unreadDelta) {
      if (!unreadDelta) return;
      const bump = (badge) => {
        const current = parseInt(badge.textContent, 10) || 0;
        setBadge(badge, current + unreadDelta);
      };
      // Topbar bell badge (create it if the page rendered with zero unread).
      let topbarBadge = document.querySelector(".kave-topbar-actions .kave-badge");
      if (!topbarBadge) {
        const summary = document.querySelector(".kave-topbar-actions summary");
        if (summary) {
          topbarBadge = document.createElement("span");
          topbarBadge.className = "kave-badge";
          summary.appendChild(topbarBadge);
        }
      }
      if (topbarBadge) bump(topbarBadge);
      // Sidebar notifications badge.
      let navBadge = document.querySelector(".kave-nav-notifications .kave-nav-badge");
      if (!navBadge) {
        const link = document.querySelector(".kave-nav-notifications");
        if (link) {
          navBadge = document.createElement("span");
          navBadge.className = "kave-nav-badge";
          link.appendChild(navBadge);
        }
      }
      if (navBadge) bump(navBadge);
      void total;
    }

    poll();
    window.setInterval(poll, 45000);
  }

  // ---------------------------------------------------------------------
  // Snooze a reminder from the Notifications page
  // ---------------------------------------------------------------------
  function initSnoozeButtons() {
    document.querySelectorAll("[data-snooze-id]").forEach((button) => {
      button.addEventListener("click", async (event) => {
        event.preventDefault();
        const id = button.getAttribute("data-snooze-id");
        const minutes = parseInt(button.getAttribute("data-snooze-minutes") || "10", 10);
        button.disabled = true;
        try {
          const response = await fetch(`/notifications/${id}/snooze/`, {
            method: "POST",
            headers: { "X-Requested-With": "XMLHttpRequest", "X-CSRFToken": csrfToken(), "Content-Type": "application/json", "Accept": "application/json" },
            body: JSON.stringify({ minutes }),
            credentials: "same-origin",
          });
          const data = await response.json();
          if (data.ok) {
            const card = button.closest(".kave-notification-card");
            showToast("Reminder snoozed", `Back in ${minutes} minute${minutes === 1 ? "" : "s"}.`, "/notifications/");
            if (card) {
              card.classList.add("kave-notification-read");
              button.closest(".kave-task-actions")?.remove();
            }
          } else {
            showToast("Could not snooze", data.error || "Try again.", null);
            button.disabled = false;
          }
        } catch (error) {
          button.disabled = false;
        }
      });
    });
  }

  function initOccurrenceToggles() {
    document.querySelectorAll("[data-occurrence-toggle]").forEach((button) => {
      button.addEventListener("click", async (event) => {
        event.preventDefault();
        const form = button.closest("form");
        if (!form) return;
        const taskId = form.querySelector('input[name="task_id"]').value;
        const date = form.querySelector('input[name="date"]').value;
        const response = await fetch("/calendar/occurrence/toggle/", {
          method: "POST",
          headers: { "X-Requested-With": "XMLHttpRequest", "X-CSRFToken": csrfToken(), "Content-Type": "application/json", "Accept": "application/json" },
          body: JSON.stringify({ task_id: taskId, date }),
        });
        const data = await response.json();
        const item = button;
        item.classList.toggle("is-completed", Boolean(data.completed));
        const checkbox = item.querySelector(".kave-task-checkbox");
        if (checkbox) checkbox.innerHTML = data.completed ? '<i class="bi bi-check2-circle-fill"></i>' : '<i class="bi bi-circle"></i>';
      });
    });
  }

  function initImageModal() {
    const modalElement = document.getElementById("kaveImageModal");
    const source = document.getElementById("kaveImageSource");
    const caption = document.getElementById("kaveImageCaption");
    const deleteButton = document.getElementById("kaveImageDelete");
    const modal = modalElement ? bootstrap.Modal.getOrCreateInstance(modalElement) : null;
    if (!modal || !source) return;
    document.querySelectorAll("[data-image-url]").forEach((trigger) => {
      trigger.addEventListener("click", (event) => {
        event.preventDefault();
        source.src = trigger.getAttribute("data-image-url");
        caption.textContent = trigger.getAttribute("data-caption") || "KAVE Things";
        const deleteUrl = trigger.getAttribute("data-delete-url");
        if (deleteUrl) {
          deleteButton.href = deleteUrl;
          deleteButton.style.display = "inline-flex";
        } else if (deleteButton) deleteButton.style.display = "none";
        modal.show();
      });
    });
    if (deleteButton) {
      deleteButton.addEventListener("click", (event) => {
        event.preventDefault();
        const url = deleteButton.getAttribute("href");
        if (!url) return;
        fetch(url, { method: "POST", headers: { "X-Requested-With": "XMLHttpRequest", "X-CSRFToken": csrfToken(), "Content-Type": "application/json", "Accept": "application/json" }, body: JSON.stringify({}), credentials: "same-origin" }).then(() => modal.hide());
      });
    }
  }

  function initNotifications() {
    const details = document.querySelector(".kave-notification-dropdown");
    if (!details) return;
    const summary = details.querySelector("summary");
    const pop = details.querySelector(".kave-notification-pop");
    if (summary && pop) {
      summary.addEventListener("click", (event) => {
        event.preventDefault();
        const open = details.open;
        if (open) details.removeAttribute("open");
        else details.setAttribute("open", "");
        if (open) summary.removeAttribute("tabindex");
      });
      document.addEventListener("click", (event) => {
        if (!details.contains(event.target)) details.removeAttribute("open");
      });
    }
  }

  function initPwa() {
    if ("serviceWorker" in navigator) {
      window.addEventListener("load", () => {
        navigator.serviceWorker.register("/sw.js").then(() => console.log("KAVE Things service worker registered")).catch((error) => console.warn("Service worker registration failed", error));
      });
    }
    const button = document.getElementById("kaveInstallButton");
    if (button && "beforeinstallprompt" in window) {
      const handler = (event) => {
        event.preventDefault();
        window.__kaveInstallPrompt = event;
        button.style.display = "inline-flex";
        button.addEventListener("click", () => {
          window.__kaveInstallPrompt.prompt();
          window.__kaveInstallPrompt.userChoice.then((choice) => {
            if (choice.outcome === "accepted") window.__kaveInstallPrompt.prompt();
            delete window.__kaveInstallPrompt;
          });
        });
      };
      window.addEventListener("beforeinstallprompt", handler);
      window.addEventListener("appinstalled", () => {
        const fallback = document.getElementById("kaveInstallFallback");
        if (fallback) fallback.style.display = "none";
        if (button) button.style.display = "none";
      });
    }
  }

  function init() {
    setClock();
    window.setInterval(setClock, 30000);
    initSidebar();
    initHomeLink();
    initBottomNav();
    initTaskToggles();
    initTodoToggles();
    initConfirmDialogs();
    initNotificationFeed();
    initSnoozeButtons();
    initOccurrenceToggles();
    initImageModal();
    initNotifications();
    initPwa();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
