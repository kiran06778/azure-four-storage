(function () {
  "use strict";

  var html = document.documentElement;
  var themeToggle = document.getElementById("theme-toggle");

  function updateToggleLabel(theme) {
    if (!themeToggle) return;
    var next = theme === "dark" ? "light" : "dark";
    themeToggle.setAttribute("aria-label", "Switch to " + next + " theme");
    themeToggle.setAttribute("title", "Switch to " + next + " theme");
  }

  updateToggleLabel(html.getAttribute("data-theme") || "light");

  if (themeToggle) {
    themeToggle.addEventListener("click", function () {
      var current = html.getAttribute("data-theme") === "dark" ? "dark" : "light";
      var next = current === "dark" ? "light" : "dark";
      html.setAttribute("data-theme", next);
      try {
        localStorage.setItem("theme", next);
      } catch (e) {
        // Ignore storage restrictions
      }
      updateToggleLabel(next);
    });
  }

  // Blob dropzone enhancement
  var dropzone = document.getElementById("blob-dropzone");
  var fileInput = document.getElementById("blob-file-input");
  var dropTitle = document.getElementById("dropzone-title");
  var dropHint = document.getElementById("dropzone-hint");

  function formatBytes(bytes) {
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
    return (bytes / (1024 * 1024)).toFixed(2) + " MB";
  }

  function showSelectedFile(files) {
    if (!files || !files.length || !dropTitle || !dropHint) return;
    var file = files[0];
    dropTitle.textContent = file.name;
    dropHint.textContent = "Ready to upload (" + formatBytes(file.size) + ")";
  }

  if (fileInput) {
    fileInput.addEventListener("change", function () {
      showSelectedFile(fileInput.files);
    });
  }

  if (dropzone && fileInput) {
    ["dragenter", "dragover"].forEach(function (evtName) {
      dropzone.addEventListener(evtName, function (e) {
        e.preventDefault();
        dropzone.classList.add("is-dragover");
      });
    });

    ["dragleave", "drop"].forEach(function (evtName) {
      dropzone.addEventListener(evtName, function (e) {
        e.preventDefault();
        dropzone.classList.remove("is-dragover");
      });
    });

    dropzone.addEventListener("drop", function (e) {
      var dt = e.dataTransfer;
      if (dt && dt.files && dt.files.length) {
        try {
          fileInput.files = dt.files;
        } catch (err) {
          // Fallback if DataTransfer assignment is unsupported
        }
        showSelectedFile(dt.files);
      }
    });
  }

  // File Storage live character & line counter
  var fileTextarea = document.getElementById("file-content-input");
  var fileStats = document.getElementById("file-stats");

  function updateFileStats() {
    if (!fileTextarea || !fileStats) return;
    var val = fileTextarea.value || "";
    var chars = val.length;
    var lines = val.length ? val.split(/\r\n|\r|\n/).length : 0;
    fileStats.textContent = chars + " chars · " + lines + (lines === 1 ? " line" : " lines");
  }

  if (fileTextarea) {
    fileTextarea.addEventListener("input", updateFileStats);
    updateFileStats();
  }

  // Copy shared notes preview
  var copyBtn = document.getElementById("copy-file-btn");
  var previewEl = document.getElementById("file-preview");

  if (copyBtn && previewEl) {
    copyBtn.addEventListener("click", function () {
      var text = previewEl.dataset.empty === "true" ? "" : previewEl.textContent;
      if (!text) return;

      var markCopied = function () {
        var original = copyBtn.textContent;
        copyBtn.textContent = "Copied";
        setTimeout(function () {
          copyBtn.textContent = original;
        }, 1600);
      };

      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(markCopied).catch(function () {});
      } else {
        var ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        try {
          document.execCommand("copy");
          markCopied();
        } catch (e) {}
        document.body.removeChild(ta);
      }
    });
  }

  // Prevent accidental double submits on forms
  document.querySelectorAll("form").forEach(function (form) {
    form.addEventListener("submit", function () {
      var btn = form.querySelector("button[type='submit']");
      if (btn && !btn.classList.contains("is-busy")) {
        btn.classList.add("is-busy");
      }
    });
  });

  // Toast auto-dismiss & clean URL query param
  var toast = document.getElementById("toast-banner");
  var toastClose = document.getElementById("toast-close");

  if (window.location.search.indexOf("toast=") !== -1 && window.history && window.history.replaceState) {
    var url = new URL(window.location.href);
    url.searchParams.delete("toast");
    window.history.replaceState({}, document.title, url.pathname + url.search + url.hash);
  }

  if (toast) {
    var dismissToast = function () {
      if (toast.parentNode) {
        toast.parentNode.removeChild(toast);
      }
    };
    if (toastClose) {
      toastClose.addEventListener("click", dismissToast);
    }
    setTimeout(dismissToast, 4000);
  }
})();
