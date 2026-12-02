(function () {
  "use strict";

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
    links.forEach((link) => {
      link.addEventListener("click", () => {
        const page = link.getAttribute("data-kave-page");
        document.querySelectorAll(".kave-bottom-link").forEach((item) => item.classList.remove("active"));
        link.classList.add("active");
        if (page && document.body.dataset.page) {
          document.body.dataset.page = page;
        }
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

  function initOccurrenceToggles() {
    document.querySelectorAll("[data-occurrence-toggle]").forEach((button) => {
      button.addEventListener("click", async (event) => {
        event.preventDefault();
        const form = button.closest("form");
        if (!form) return;
        const taskId = form.querySelector('input[name="task_id"]').value;
        const date = form.querySelector('input[name="date"]').value;
        const response = await fetch("/schedule/occurrence/toggle/", {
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
    initOccurrenceToggles();
    initImageModal();
    initNotifications();
    initPwa();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
