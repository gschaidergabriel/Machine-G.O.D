/* MGD Media drawer: right-side panel for inbox images, charts, diagrams, HTML. No external deps, no eval. */
(function () {
  "use strict";

  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };

  var MEDIA_API = "/api/media";
  var DELETE_API = "/api/media/delete";
  var POLL_OPEN_MS = 4000;
  var POLL_CLOSED_MS = 10000;

  var prefersReduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var drawer = null;
  var listEl = null;
  var badgeEl = null;
  var pollTimer = null;
  var lastSeenTs = 0;
  var isOpen = false;
  var pendingCount = 0;

  function ready(fn) {
    document.readyState !== "loading" ? fn() : document.addEventListener("DOMContentLoaded", fn);
  }

  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt != null) e.textContent = txt;
    return e;
  }

  function formatTime(ts) {
    var d = new Date(ts * 1000);
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0") +
      " " + String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
  }

  function humanSize(bytes) {
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
    return (bytes / (1024 * 1024)).toFixed(1) + " MB";
  }

  function mimeToIcon(mime) {
    if (mime.startsWith("image/")) return "🖼";
    if (mime === "video/mp4") return "🎬";
    if (mime === "text/html") return "🌐";
    if (mime === "image/svg+xml") return "📐";
    if (mime === "application/pdf") return "📄";
    if (mime === "text/markdown") return "📝";
    if (mime === "text/csv") return "📊";
    if (mime === "application/json") return "🔧";
    return "📎";
  }

  function isImage(mime) {
    return mime.startsWith("image/") && mime !== "image/svg+xml";
  }

  function isSandboxed(mime) {
    return mime === "text/html" || mime === "image/svg+xml" || mime === "application/pdf";
  }

  function isText(mime) {
    return mime === "text/markdown" || mime === "text/plain" || mime === "text/csv" || mime === "application/json";
  }

  function createThumb(entry) {
    var wrap = el("div", "mgd-media-item");
    wrap.dataset.id = entry.id;
    wrap.dataset.ts = entry.ts;

    var thumb = el("div", "mgd-media-thumb");
    if (isImage(entry.mime)) {
      var img = el("img");
      img.src = MEDIA_API + "/" + entry.id;
      img.alt = entry.name;
      img.loading = "lazy";
      thumb.appendChild(img);
    } else if (entry.mime === "video/mp4") {
      var tv = el("video");
      tv.src = MEDIA_API + "/" + entry.id + "#t=0.5";
      tv.muted = true; tv.preload = "metadata";
      thumb.appendChild(tv);
    } else {
      thumb.textContent = mimeToIcon(entry.mime);
      thumb.classList.add("mgd-media-icon");
    }

    var info = el("div", "mgd-media-info");
    var title = el("div", "mgd-media-title", entry.title || entry.name);
    var meta = el("div", "mgd-media-meta", formatTime(entry.ts) + " · " + humanSize(entry.bytes) + " · " + entry.mime);
    info.appendChild(title);
    info.appendChild(meta);

    var actions = el("div", "mgd-media-actions");
    var delBtn = el("button", "mgd-media-del", "×");
    delBtn.title = "Delete";
    delBtn.setAttribute("aria-label", "Delete " + (entry.title || entry.name));
    delBtn.addEventListener("click", function (e) {
      e.stopPropagation();
      deleteEntry(entry.id, wrap);
    });
    actions.appendChild(delBtn);

    wrap.appendChild(thumb);
    wrap.appendChild(info);
    wrap.appendChild(actions);

    wrap.addEventListener("click", function () { openLightbox(entry); });

    return wrap;
  }

  function renderList(entries) {
    if (!listEl) return;
    var empty = listEl.querySelector(".mgd-media-empty");
    if (entries.length === 0) {
      if (!empty) {
        empty = el("div", "mgd-media-empty", "No media yet. Use mgd-show or drag files to the inbox.");
        listEl.appendChild(empty);
      }
      return;
    }
    if (empty) empty.remove();

    var fragment = document.createDocumentFragment();
    entries.forEach(function (e) { fragment.appendChild(createThumb(e)); });
    listEl.innerHTML = "";
    listEl.appendChild(fragment);
  }

  function fetchMedia(after) {
    var url = MEDIA_API + (after != null ? "?after=" + after : "");
    return fetch(url).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    });
  }

  function refresh(after) {
    fetchMedia(after).then(function (entries) {
      if (after != null) {
        // incremental update: prepend new entries
        var fragment = document.createDocumentFragment();
        entries.forEach(function (e) { fragment.insertBefore(createThumb(e), fragment.firstChild); });
        listEl.insertBefore(fragment, listEl.firstChild);
        updateBadge(entries.length);
      } else {
        renderList(entries);
        if (entries.length) lastSeenTs = entries[0].ts;
        updateBadge(0);
      }
    }).catch(function (err) {
      console.warn("[mgd-media] fetch failed:", err);
    });
  }

  function deleteEntry(id, wrapEl) {
    fetch(DELETE_API, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-MGD": "1" },
      body: JSON.stringify({ id: id })
    }).then(function (r) { return r.json(); }).then(function (res) {
      if (res.ok) {
        if (wrapEl && wrapEl.parentNode) wrapEl.remove();
        var empty = listEl.querySelector(".mgd-media-empty");
        if (!listEl.children.length || (listEl.children.length === 1 && empty)) {
          if (!empty) {
            empty = el("div", "mgd-media-empty", "No media yet. Use mgd-show or drag files to the inbox.");
            listEl.appendChild(empty);
          }
        }
        updateBadge(-1);
      } else {
        alert("Delete failed: " + (res.error || "unknown"));
      }
    }).catch(function (err) {
      alert("Delete error: " + err.message);
    });
  }

  function openLightbox(entry) {
    var existing = $("#mgd-lightbox");
    if (existing) existing.remove();

    var box = el("div", "mgd-lightbox");
    box.id = "mgd-lightbox";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-modal", "true");
    box.setAttribute("aria-label", entry.title || entry.name);

    var content = el("div", "mgd-lightbox-content");

    if (isImage(entry.mime)) {
      var img = el("img");
      img.src = MEDIA_API + "/" + entry.id;
      img.alt = entry.name;
      content.appendChild(img);
    } else if (entry.mime === "video/mp4") {
      var vid = el("video");
      vid.src = MEDIA_API + "/" + entry.id;
      vid.controls = true; vid.autoplay = true; vid.loop = true;
      vid.style.cssText = "max-width:100%;max-height:100%";
      content.appendChild(vid);
    } else if (entry.mime === "application/pdf") {
      var iframe = el("iframe");
      iframe.src = MEDIA_API + "/" + entry.id;
      iframe.sandbox = "allow-scripts allow-same-origin";
      content.appendChild(iframe);
    } else if (entry.mime === "text/html" || entry.mime === "image/svg+xml") {
      var iframe = el("iframe");
      iframe.src = MEDIA_API + "/" + entry.id;
      iframe.sandbox = ""; // no allow-scripts for html/svg
      content.appendChild(iframe);
    } else if (isText(entry.mime)) {
      var pre = el("pre", "mgd-lightbox-text");
      fetch(MEDIA_API + "/" + entry.id).then(function (r) { return r.text(); }).then(function (txt) {
        pre.textContent = txt;
      }).catch(function () { pre.textContent = "Failed to load"; });
      content.appendChild(pre);
    } else {
      var pre = el("pre", "mgd-lightbox-text", "Unsupported type: " + entry.mime);
      content.appendChild(pre);
    }

    var closeBtn = el("button", "mgd-lightbox-close", "×");
    closeBtn.setAttribute("aria-label", "Close");
    closeBtn.addEventListener("click", closeLightbox);
    content.appendChild(closeBtn);

    box.appendChild(content);
    document.body.appendChild(box);

    // force reflow for animation
    box.offsetHeight;
    box.classList.add("open");

    function onKey(e) {
      if (e.key === "Escape") closeLightbox();
    }
    document.addEventListener("keydown", onKey);
    box.addEventListener("click", function (e) {
      if (e.target === box) closeLightbox();
    });

    function closeLightbox() {
      document.removeEventListener("keydown", onKey);
      box.classList.remove("open");
      setTimeout(function () { box.remove(); }, prefersReduced ? 0 : 200);
    }
  }

  function updateBadge(delta) {
    if (delta > 0) pendingCount += delta;
    else if (delta < 0) pendingCount = Math.max(0, pendingCount + delta);
    else pendingCount = 0;

    if (badgeEl) {
      if (pendingCount > 0) {
        badgeEl.textContent = pendingCount > 99 ? "99+" : String(pendingCount);
        badgeEl.style.display = "inline-flex";
      } else {
        badgeEl.style.display = "none";
      }
    }
  }

  function createDrawer() {
    if (drawer) return drawer;

    drawer = el("aside", "mgd-media-drawer");
    drawer.id = "mgd-media";

    var header = el("div", "mgd-media-header");
    var title = el("h3", "", "Media Inbox");
    var closeBtn = el("button", "mgd-media-close", "×");
    closeBtn.setAttribute("aria-label", "Close media drawer");
    closeBtn.addEventListener("click", toggle);
    header.appendChild(title);
    header.appendChild(closeBtn);

    listEl = el("div", "mgd-media-list");
    listEl.setAttribute("role", "list");
    listEl.setAttribute("aria-label", "Media entries");

    drawer.appendChild(header);
    drawer.appendChild(listEl);
    document.body.appendChild(drawer);

    return drawer;
  }

  function open() {
    if (isOpen) return;
    createDrawer();
    isOpen = true;
    drawer.classList.add("open");
    document.body.classList.add("mgd-media-open");
    refresh(null);
    startPoll(POLL_OPEN_MS);
  }

  function close() {
    if (!isOpen) return;
    isOpen = false;
    if (drawer) drawer.classList.remove("open");
    document.body.classList.remove("mgd-media-open");
    stopPoll();
    startPoll(POLL_CLOSED_MS);
  }

  function toggle() {
    isOpen ? close() : open();
  }

  function startPoll(interval) {
    stopPoll();
    pollTimer = setInterval(function () { refresh(lastSeenTs); }, interval);
  }

  function stopPoll() {
    if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
  }

  function initBadge() {
    var tab = document.querySelector('.tab[data-t="media"]');
    if (!tab) {
      // try to find #tmedia
      tab = $("#tmedia");
    }
    if (tab) {
      badgeEl = el("span", "mgd-badge");
      badgeEl.style.display = "none";
      tab.appendChild(badgeEl);
    }
  }

  ready(function () {
    initBadge();
    // initial closed poll
    startPoll(POLL_CLOSED_MS);

    // expose API
    window.MGDMedia = {
      toggle: toggle,
      open: open,
      close: close,
      refresh: function () { refresh(lastSeenTs); }
    };
  });
})();
