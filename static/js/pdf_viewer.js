/*
 * KAVE Things in-app document viewer.
 *
 * Renders PDFs with a vendored copy of PDF.js inside a fullscreen overlay so
 * that opening/closing a document on mobile never leaves the PWA. Also powers
 * the "Documents" picker (My Works / Schedule / Shared To-Do).
 */
(function () {
  "use strict";

  var viewer = document.getElementById("kavePdfViewer");
  if (!viewer) return;

  var els = {
    close: document.getElementById("kavePdfClose"),
    title: document.getElementById("kavePdfTitle"),
    meta: document.getElementById("kavePdfMeta"),
    stage: document.getElementById("kavePdfStage"),
    loading: document.getElementById("kavePdfLoading"),
    error: document.getElementById("kavePdfError"),
    canvas: document.getElementById("kavePdfCanvas"),
    image: document.getElementById("kavePdfImage"),
    unsupported: document.getElementById("kavePdfUnsupported"),
    unsupportedDownload: document.getElementById("kavePdfUnsupportedDownload"),
    controls: document.getElementById("kavePdfControls"),
    prev: document.getElementById("kavePdfPrev"),
    next: document.getElementById("kavePdfNext"),
    page: document.getElementById("kavePdfPage"),
    zoomIn: document.getElementById("kavePdfZoomIn"),
    zoomOut: document.getElementById("kavePdfZoomOut"),
    download: document.getElementById("kavePdfDownload"),
  };

  var state = {
    pdf: null,
    page: 1,
    scale: 1,
    fitScale: 1,
    rendering: false,
    pendingPage: null,
    loading: false,
    loadToken: 0,
  };

  var PDFJS_SRC = viewer.dataset.pdfjs;
  var PDFJS_WORKER = viewer.dataset.pdfjsWorker;
  var PICKER_URL = viewer.dataset.pickerUrl;
  var IMAGE_TYPES = ["jpg", "jpeg", "png", "gif", "webp", "bmp"];

  /* ------------------------------------------------------------------ */
  /* PDF.js loading (lazy, once)                                         */
  /* ------------------------------------------------------------------ */
  var pdfjsPromise = null;
  function loadPdfJs() {
    if (window.pdfjsLib) return Promise.resolve(window.pdfjsLib);
    if (!pdfjsPromise) {
      pdfjsPromise = new Promise(function (resolve, reject) {
        var script = document.createElement("script");
        script.src = PDFJS_SRC;
        script.async = true;
        script.onload = function () {
          if (window.pdfjsLib) {
            window.pdfjsLib.GlobalWorkerOptions.workerSrc = PDFJS_WORKER;
            resolve(window.pdfjsLib);
          } else {
            reject(new Error("PDF.js loaded without the pdfjsLib global."));
          }
        };
        script.onerror = function () {
          pdfjsPromise = null;
          reject(new Error("Could not load the PDF renderer."));
        };
        document.head.appendChild(script);
      });
    }
    return pdfjsPromise;
  }

  /* ------------------------------------------------------------------ */
  /* State helpers                                                       */
  /* ------------------------------------------------------------------ */
  function show(block) {
    [els.loading, els.error, els.canvas, els.image, els.unsupported].forEach(
      function (node) {
        node.hidden = node !== block;
      }
    );
  }

  function setError(message) {
    els.error.textContent = message;
    show(els.error);
    els.controls.hidden = true;
  }

  function updatePageIndicator() {
    if (!state.pdf) {
      els.page.textContent = "–";
      return;
    }
    els.page.textContent = state.page + " / " + state.pdf.numPages;
    els.prev.disabled = state.page <= 1;
    els.next.disabled = state.page >= state.pdf.numPages;
  }

  /* ------------------------------------------------------------------ */
  /* Rendering                                                           */
  /* ------------------------------------------------------------------ */
  function renderPage(pageNumber) {
    if (!state.pdf) return;
    if (state.rendering) {
      state.pendingPage = pageNumber;
      return;
    }
    state.rendering = true;
    state.page = pageNumber;
    updatePageIndicator();

    state.pdf.getPage(pageNumber).then(function (page) {
      var base = page.getViewport({ scale: 1 });
      var fit = els.stage.clientWidth / base.width;
      state.fitScale = Math.min(Math.max(fit, 0.2), 3);
      if (!state.scale) state.scale = state.fitScale;

      var viewport = page.getViewport({ scale: state.scale });
      var dpr = Math.min(window.devicePixelRatio || 1, 2);
      var canvas = els.canvas;
      var context = canvas.getContext("2d", { alpha: false });

      canvas.width = Math.floor(viewport.width * dpr);
      canvas.height = Math.floor(viewport.height * dpr);
      canvas.style.width = Math.floor(viewport.width) + "px";
      canvas.style.height = Math.floor(viewport.height) + "px";

      var renderTask = page.render({
        canvasContext: context,
        viewport: viewport,
        transform: dpr !== 1 ? [dpr, 0, 0, dpr, 0, 0] : null,
      });

      renderTask.promise.then(function () {
        state.rendering = false;
        if (state.pendingPage !== null) {
          var next = state.pendingPage;
          state.pendingPage = null;
          renderPage(next);
        }
      });
    });
  }

  function rerender() {
    if (state.pdf) renderPage(state.page);
  }

  /* ------------------------------------------------------------------ */
  /* Open / close                                                        */
  /* ------------------------------------------------------------------ */
  function extensionOf(url) {
    var clean = url.split("?")[0].split("#")[0];
    var last = clean.substring(clean.lastIndexOf("/") + 1);
    var dot = last.lastIndexOf(".");
    return dot === -1 ? "" : last.substring(dot + 1).toLowerCase();
  }

  function open(url, title, meta, type) {
    var token = ++state.loadToken;

    state.pdf = null;
    state.page = 1;
    state.scale = 0;
    state.rendering = false;
    state.pendingPage = null;

    els.title.textContent = title || "Document";
    els.meta.textContent = meta || "";
    els.download.href = url;
    els.unsupportedDownload.href = url;
    els.controls.hidden = true;
    updatePageIndicator();
    show(els.loading);

    if (viewer.hidden) {
      // Class-based lock: Bootstrap modals restore inline body styles on
      // hide, which would clobber a plain inline overflow value.
      document.body.classList.add("kave-pdf-viewer-open");
      viewer.hidden = false;
      viewer.setAttribute("aria-hidden", "false");
    }
    els.close.focus();

    // Prefer the explicit type from the trigger; the preview endpoint URL
    // ("/documents/<id>/preview/") carries no extension of its own.
    var ext = (type || extensionOf(url) || "pdf").toLowerCase();
    if (ext === "preview") ext = "pdf";

    if (ext === "pdf") {
      state.loading = true;
      Promise.all([loadPdfJs(), fetch(url, { credentials: "same-origin" })])
        .then(function (results) {
          if (token !== state.loadToken) return;
          var response = results[1];
          if (!response.ok) throw new Error("The document could not be loaded.");
          return response.arrayBuffer().then(function (data) {
            if (token !== state.loadToken) return;
            return results[0].getDocument({ data: data }).promise;
          });
        })
        .then(function (pdf) {
          if (!pdf || token !== state.loadToken) return;
          state.loading = false;
          state.pdf = pdf;
          show(els.canvas);
          els.controls.hidden = false;
          renderPage(1);
        })
        .catch(function (err) {
          if (token !== state.loadToken) return;
          state.loading = false;
          setError(err && err.message ? err.message : "Could not open this document.");
        });
      return;
    }

    if (IMAGE_TYPES.indexOf(ext) !== -1) {
      els.image.onload = function () {
        if (token !== state.loadToken) return;
        show(els.image);
      };
      els.image.onerror = function () {
        if (token !== state.loadToken) return;
        setError("This image could not be loaded.");
      };
      els.image.src = url;
      return;
    }

    show(els.unsupported);
  }

  function close() {
    state.loadToken += 1;
    state.pdf = null;
    state.rendering = false;
    state.pendingPage = null;
    viewer.hidden = true;
    viewer.setAttribute("aria-hidden", "true");
    els.image.removeAttribute("src");
    els.canvas.hidden = true;
    document.body.classList.remove("kave-pdf-viewer-open");
  }

  /* ------------------------------------------------------------------ */
  /* Document picker                                                     */
  /* ------------------------------------------------------------------ */
  function pickerModal() {
    var modalEl = document.getElementById("kaveDocPicker");
    if (!modalEl || !window.bootstrap) return null;
    return window.bootstrap.Modal.getOrCreateInstance(modalEl);
  }

  function renderPickerList(documents) {
    var list = document.getElementById("kaveDocPickerList");
    if (!list) return;
    list.innerHTML = "";

    if (!documents.length) {
      var empty = document.createElement("div");
      empty.className = "kave-doc-picker-empty";
      empty.innerHTML =
        '<i class="bi bi-folder2-open"></i><p>No documents available yet.</p>';
      list.appendChild(empty);
      return;
    }

    documents.forEach(function (doc) {
      var button = document.createElement("button");
      button.type = "button";
      button.className = "kave-doc-picker-item";
      button.dataset.kavePdfUrl = doc.preview_url;
      button.dataset.kavePdfTitle = doc.title;
      button.dataset.kavePdfType = doc.extension || "pdf";
      button.dataset.kavePdfMeta =
        (doc.extension || "").toUpperCase() + " · " + doc.size_label;
      button.dataset.kavePdfDownload = doc.download_url;

      var icon = document.createElement("span");
      icon.className = "kave-doc-picker-icon";
      icon.innerHTML = '<i class="bi bi-file-earmark-pdf"></i>';

      var copy = document.createElement("span");
      copy.className = "kave-doc-picker-copy";
      var name = document.createElement("strong");
      name.textContent = doc.title;
      var sub = document.createElement("small");
      sub.textContent =
        doc.category +
        " · " +
        (doc.extension || "").toUpperCase() +
        (doc.is_owner ? "" : " · shared with you");
      copy.appendChild(name);
      copy.appendChild(sub);

      button.appendChild(icon);
      button.appendChild(copy);
      button.appendChild(
        Object.assign(document.createElement("i"), {
          className: "bi bi-chevron-right",
        })
      );
      list.appendChild(button);
    });
  }

  function openPicker() {
    var modal = pickerModal();
    var list = document.getElementById("kaveDocPickerList");
    if (list) {
      list.innerHTML = '<div class="kave-doc-picker-loading">Loading documents…</div>';
    }
    if (modal) modal.show();

    fetch(PICKER_URL, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (response) {
        if (!response.ok) throw new Error("Could not load documents.");
        return response.json();
      })
      .then(function (data) {
        renderPickerList((data && data.documents) || []);
      })
      .catch(function (err) {
        if (!list) return;
        list.innerHTML = "";
        var failed = document.createElement("div");
        failed.className = "kave-doc-picker-empty";
        failed.textContent = err.message || "Could not load documents.";
        list.appendChild(failed);
      });
  }

  /* ------------------------------------------------------------------ */
  /* Events                                                              */
  /* ------------------------------------------------------------------ */
  document.addEventListener("click", function (event) {
    var trigger = event.target.closest("[data-kave-pdf-url]");
    if (trigger) {
      event.preventDefault();
      var meta = trigger.dataset.kavePdfMeta || "";
      var download = trigger.dataset.kavePdfDownload;
      open(
        trigger.dataset.kavePdfUrl,
        trigger.dataset.kavePdfTitle,
        meta,
        trigger.dataset.kavePdfType
      );
      if (download) {
        els.download.href = download;
        els.unsupportedDownload.href = download;
      }
      var modal = pickerModal();
      if (modal && document.getElementById("kaveDocPicker").classList.contains("show")) {
        modal.hide();
      }
      return;
    }

    var pickerTrigger = event.target.closest("[data-kave-doc-picker]");
    if (pickerTrigger) {
      event.preventDefault();
      openPicker();
    }
  });

  els.close.addEventListener("click", close);
  els.prev.addEventListener("click", function () {
    if (state.pdf && state.page > 1) renderPage(state.page - 1);
  });
  els.next.addEventListener("click", function () {
    if (state.pdf && state.page < state.pdf.numPages) renderPage(state.page + 1);
  });
  els.zoomIn.addEventListener("click", function () {
    state.scale = Math.min(state.scale * 1.25, state.fitScale * 4);
    rerender();
  });
  els.zoomOut.addEventListener("click", function () {
    state.scale = Math.max(state.scale / 1.25, state.fitScale * 0.5);
    rerender();
  });

  document.addEventListener("keydown", function (event) {
    if (viewer.hidden) return;
    if (event.key === "Escape") {
      event.preventDefault();
      close();
    } else if (event.key === "ArrowLeft") {
      els.prev.click();
    } else if (event.key === "ArrowRight") {
      els.next.click();
    }
  });
})();
