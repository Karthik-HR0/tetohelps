/**
 * TetoHelps Field Co-Pilot — Application State, REST/WS Client & Markdown UI
 */
(function () {
  "use strict";

  const DEFAULT_READY_REPLY =
    "Ready. Point the camera at your workspace and ask a question by voice or text.";

  const state = {
    projectId: "default-workspace",
    projects: [],
    viewMode: "desktop",
    health: null,
    presence: { sensors: 0, desktops: 0 },
    markdown: "",
    pendingRemoteMarkdown: null,
    activeMemoryTab: "rendered",
    transcript: [],
    latestReply: DEFAULT_READY_REPLY,
    statusState: "idle",
    latestFrameB64: null,
    latestFrameSource: null,
    aiCamSource: "auto",
    videoDisplayMode: "auto",
    videoFitMode: "contain",
    videoRotateDeg: 0,
    sensorOrientation: null,
    cameraStream: null,
    screenStream: null,
    remoteStream: null,
    rtcPc: null,
    rtcConnected: false,
    lastBlobUrl: null,
    streamingReplyText: "",
    facingMode: "environment",
    liveSyncEnabled: true,
    liveSyncTimer: null,
    ttsEnabled: true,
    ws: null,
    wsConnectionSeq: 0,
    reconnectTimer: null,
    reconnectDelayMs: 1000,
    pendingResumeProjectId: null,
    recorder: null,
    isRecording: false,
    isVadSpeaking: false,
    vad: null,
    vadEnabled: false,
    vadInterruptedUtterance: false,
    listeningResetTimer: null,
    terminalEntries: [],
    pendingApprovals: [],
    ptyRunning: false,
    ptyActiveId: null,
    ptyWaitingPassword: false,
    terminalExpanded: false,
    activeTerminalTab: "pty",
    collapsedSections: new Set(),
    prefs: {
      autoApproveCommands: false,
      confirmDestructiveCommands: true,
      autoScreenSnip: true,
      accent: "rose",
      density: "comfortable",
      ttsRate: 1.05,
      ttsVoicePreset: "natural",
      ttsVoiceUri: "",
      vadSensitivity: "balanced",
      vadBargeInMode: "safe",
      terminalExpanded: false,
    },
    activeSettingsTab: "permissions",
  };

  const els = {};

  function $(id) {
    return document.getElementById(id);
  }

  function cacheElements() {
    const ids = [
      "env-pill",
      "presence-pill",
      "presence-dot",
      "presence-text",
      "ws-reconnect-pill",
      "project-select",
      "mode-toggle-btn",
      "desktop-header-actions",
      "open-qr-btn",
      "open-new-project-btn",
      "import-md-btn",
      "import-md-input",
      "toast-container",
      // Sensor Mode
      "sensor-view",
      "sensor-video",
      "sensor-snap-preview",
      "sensor-camera-fallback",
      "sensor-camera-error-msg",
      "sensor-retry-cam-btn",
      "sensor-flip-cam-btn",
      "sensor-live-sync-btn",
      "sensor-native-snap-input",
      "sensor-frame-meta",
      "sensor-pin-frame-btn",
      "sensor-warnings-banner",
      "sensor-warnings-list",
      "sensor-clear-warnings-btn",
      "sensor-status-indicator",
      "sensor-status-dot",
      "sensor-status-text",
      "sensor-interrupt-btn",
      "sensor-latest-reply",
      "sensor-latest-snapshot-card",
      "sensor-snapshot-label",
      "sensor-snapshot-img",
      "sensor-interim-caption",
      "sensor-mic-btn",
      "sensor-mic-dot",
      "sensor-mic-label",
      "sensor-audio-wave",
      "sensor-vad-btn",
      "sensor-tts-btn",
      "sensor-query-form",
      "sensor-query-input",
      // Desktop Mode
      "desktop-view",
      "desktop-mirror-badge",
      "desktop-local-badge",
      "desktop-screen-btn",
      "desktop-cam-source-btn",
      "desktop-webcam-btn",
      "desktop-video-display",
      "desktop-monitor-stage",
      "desktop-monitor-viewport",
      "desktop-cam-fit-btn",
      "desktop-cam-rotate-btn",
      "desktop-remote-video",
      "desktop-feed-img",
      "desktop-local-video",
      "desktop-screen-video",
      "desktop-feed-empty",
      "desktop-cam-res-pill",
      "desktop-frame-meta",
      "desktop-pin-frame-btn",
      "desktop-status-indicator",
      "desktop-status-dot",
      "desktop-status-text",
      "desktop-interrupt-btn",
      "desktop-transcript-list",
      "desktop-interim-caption",
      "desktop-query-form",
      "desktop-query-input",
      "desktop-mic-btn",
      "desktop-audio-wave",
      "desktop-vad-btn",
      "desktop-tts-btn",
      "desktop-memory-pane",
      "desktop-drop-overlay",
      "memory-file-badge",
      "memory-synced-badge",
      "tab-rendered",
      "tab-raw",
      "tab-edit",
      "export-md-btn",
      "checkpoint-btn",
      "reset-session-btn",
      "panel-rendered",
      "md-collapse-all-btn",
      "md-expand-all-btn",
      "markdown-rendered",
      "panel-raw",
      "markdown-raw",
      "panel-edit",
      "desktop-terminal-pane",
      "terminal-status-pill",
      "terminal-tab-pty",
      "terminal-tab-logs",
      "terminal-tab-system",
      "terminal-ctrlc-btn",
      "terminal-clear-btn",
      "terminal-toggle-btn",
      "terminal-pending-area",
      "terminal-log",
      "terminal-logs-view",
      "terminal-system-view",
      "terminal-cmd-form",
      "terminal-prompt-char",
      "terminal-cmd-input",
      "dirty-conflict-banner",
      "conflict-load-latest-btn",
      "conflict-overwrite-btn",
      "markdown-editor",
      "editor-dirty-status",
      "cancel-edit-btn",
      "save-md-btn",
      // Modals
      "qr-modal",
      "qr-code-container",
      "qr-url-text",
      "qr-copy-btn",
      "new-project-modal",
      "new-project-form",
      "new-project-name",
      "new-project-template",
      "pin-frame-modal",
      "pin-frame-form",
      "pin-frame-label",
      "gen-image-modal",
      "gen-image-form",
      "gen-image-prompt",
      "gen-image-pin",
      "desktop-gen-image-btn",
      "sensor-gen-image-btn",
      "reset-modal",
      "confirm-reset-btn",
      "open-api-keys-btn",
      "open-settings-btn",
      "settings-modal",
      "settings-tab-permissions",
      "settings-tab-appearance",
      "settings-tab-voice",
      "settings-tab-apikeys",
      "settings-panel-permissions",
      "settings-panel-appearance",
      "settings-panel-voice",
      "settings-panel-apikeys",
      "pref-auto-approve",
      "pref-confirm-destructive",
      "pref-auto-snip",
      "pref-terminal-expanded",
      "pref-tts-enabled",
      "pref-tts-rate",
      "pref-tts-rate-label",
      "pref-tts-voice-preset",
      "pref-tts-voice-uri",
      "pref-vad-enabled",
      "pref-vad-sensitivity",
      "pref-vad-barge-mode",
      "refresh-diagnostics-btn",
      "settings-diagnostics-summary",
      "api-keys-form",
      "api-keys-status-summary",
      "api-keys-mode",
      "api-key-single",
      "api-key-fg",
      "api-key-bg",
      "api-key-backup",
      "api-keys-persist",
      "snapshot-lightbox-modal",
      "lightbox-title",
      "lightbox-img",
    ];
    ids.forEach((id) => {
      els[id] = $(id);
    });
  }

  // ---------------------------------------------------------------------------
  // Toasts & Modals
  // ---------------------------------------------------------------------------

  function showToast(message, type = "info") {
    const container = els["toast-container"];
    if (!container || !message) {
      return;
    }
    const toast = document.createElement("div");
    const styles = {
      error: "border-red-500/60 bg-red-950/95 text-red-100",
      warning: "border-amber-500/60 bg-amber-950/95 text-amber-100",
      success: "border-emerald-500/60 bg-emerald-950/95 text-emerald-100",
      info: "border-[#FB7185]/45 bg-[#211721]/95 text-[#FFF1F2]",
    };
    toast.className =
      "pointer-events-auto anim-msg rounded-xl border px-3.5 py-2.5 text-xs sm:text-sm shadow-xl flex items-start justify-between gap-2 " +
      (styles[type] || styles.info);

    const textSpan = document.createElement("span");
    textSpan.textContent = String(message);

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.textContent = "Dismiss";
    closeBtn.className = "shrink-0 text-[11px] uppercase tracking-wider opacity-75 hover:opacity-100 font-semibold";
    closeBtn.addEventListener("click", () => toast.remove());

    toast.appendChild(textSpan);
    toast.appendChild(closeBtn);
    container.appendChild(toast);

    if (type !== "error") {
      setTimeout(() => {
        if (toast.parentNode) {
          toast.remove();
        }
      }, 4500);
    }
  }

  function openModal(modalId) {
    const modal = els[modalId];
    if (modal) {
      modal.classList.remove("hidden");
    }
  }

  function closeModal(modalId) {
    const modal = els[modalId];
    if (modal) {
      modal.classList.add("hidden");
    }
  }

  // ---------------------------------------------------------------------------
  // REST Client
  // ---------------------------------------------------------------------------

  async function apiRequest(path, options = {}) {
    const fetchOpts = {
      method: options.method || "GET",
      headers: { ...(options.headers || {}) },
    };
    if (options.body !== undefined) {
      fetchOpts.headers["Content-Type"] = "application/json";
      fetchOpts.body = JSON.stringify(options.body);
    }

    const res = await fetch(path, fetchOpts);
    const text = await res.text();
    let payload = null;
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch (_) {
        payload = { detail: text };
      }
    }

    if (!res.ok) {
      const detail = payload && payload.detail ? payload.detail : `HTTP ${res.status}`;
      throw new Error(detail);
    }
    return payload;
  }

  // ---------------------------------------------------------------------------
  // Markdown Helpers (Warnings Parser, Latest Snapshot, Safe Renderer, Editor)
  // ---------------------------------------------------------------------------

  function parseWarningsFromMarkdown(markdown) {
    if (!markdown) {
      return [];
    }
    const lines = String(markdown).split(/\r?\n/);
    let inWarningsSection = false;
    const warnings = [];

    for (const line of lines) {
      if (/^##\s+Warnings\s*&\s*Quirks\b/i.test(line.trim())) {
        inWarningsSection = true;
        continue;
      }
      if (inWarningsSection && /^##\s+/.test(line.trim())) {
        break;
      }
      if (!inWarningsSection) {
        continue;
      }
      const match = line.match(/^\s*[-*]\s+(.+)$/);
      if (!match) {
        continue;
      }
      const item = match[1].trim();
      const normalized = item.replace(/^[(*_\s]+|[)*_\s.]+$/g, "").toLowerCase();
      if (!item || normalized === "none recorded yet" || normalized === "none") {
        continue;
      }
      warnings.push(item);
    }
    return warnings;
  }

  function extractSnapshotTimestamp(url) {
    const m = String(url || "").match(/frame-(\d+)\.jpg/i);
    return m ? Number(m[1]) : 0;
  }

  function extractLatestSnapshot(markdown) {
    if (!markdown) {
      return null;
    }
    const regex = /!\[([^\]]*)\]\((\/project-assets\/[^)\s]+)\)/g;
    let match;
    let latest = null;
    let bestTs = -1;
    while ((match = regex.exec(markdown)) !== null) {
      const url = match[2];
      const ts = extractSnapshotTimestamp(url);
      if (!latest || ts >= bestTs) {
        bestTs = ts;
        latest = {
          label: match[1] ? match[1].trim() : "Pinned Snapshot",
          url,
        };
      }
    }
    return latest;
  }

  function openSnapshotLightbox(url, label) {
    if (!els["snapshot-lightbox-modal"] || !els["lightbox-img"]) {
      window.open(url, "_blank", "noopener");
      return;
    }
    els["lightbox-img"].src = url;
    els["lightbox-title"].textContent = label || "Workspace Snapshot";
    openModal("snapshot-lightbox-modal");
  }

  function buildSnapshotGalleryGrid(sectionBody) {
    const imgs = Array.from(sectionBody.querySelectorAll("img"));
    if (imgs.length === 0) {
      return;
    }
    const items = imgs.map((img, idx) => {
      const url = img.getAttribute("src") || "";
      const alt = (img.getAttribute("alt") || "").trim();
      const li = img.closest("li");
      let caption = alt || "Pinned Snapshot";
      if (li) {
        const clone = li.cloneNode(true);
        clone.querySelectorAll("img").forEach((n) => n.remove());
        const txt = (clone.textContent || "").replace(/\s+/g, " ").trim();
        if (txt) {
          caption = txt;
        }
      }
      return {
        url,
        caption,
        ts: extractSnapshotTimestamp(url),
        idx,
      };
    });
    // Sort newest first (largest timestamp first, fallback preserves latest-top order)
    items.sort((a, b) => {
      if (a.ts !== b.ts) return b.ts - a.ts;
      return a.idx - b.idx;
    });

    const grid = document.createElement("div");
    grid.className = "md-snapshot-grid";
    items.forEach((item) => {
      const card = document.createElement("button");
      card.type = "button";
      card.className = "md-snapshot-card text-left";
      const thumb = document.createElement("img");
      thumb.src = item.url;
      thumb.alt = item.caption;
      thumb.loading = "lazy";
      const cap = document.createElement("div");
      cap.className = "md-snapshot-caption truncate";
      cap.title = item.caption;
      cap.textContent = item.caption;
      card.appendChild(thumb);
      card.appendChild(cap);
      card.addEventListener("click", () => openSnapshotLightbox(item.url, item.caption));
      grid.appendChild(card);
    });

    // Replace existing lists/paragraphs that held snapshots while preserving non-image text if any
    Array.from(sectionBody.children).forEach((child) => {
      if (child.querySelector && child.querySelector("img")) {
        child.remove();
      }
    });
    sectionBody.appendChild(grid);
  }

  function enhanceRenderedMarkdown(container) {
    if (!container) return;
    const children = Array.from(container.childNodes);
    const h2Indices = [];
    children.forEach((node, idx) => {
      if (node.nodeType === Node.ELEMENT_NODE && node.tagName === "H2") {
        h2Indices.push(idx);
      }
    });
    if (h2Indices.length === 0) {
      buildSnapshotGalleryGrid(container);
      return;
    }

    const fragment = document.createDocumentFragment();
    for (let i = 0; i < h2Indices[0]; i += 1) {
      fragment.appendChild(children[i]);
    }

    for (let s = 0; s < h2Indices.length; s += 1) {
      const start = h2Indices[s];
      const end = s + 1 < h2Indices.length ? h2Indices[s + 1] : children.length;
      const headingEl = children[start];
      const titleText = (headingEl.textContent || "").trim();
      const key = titleText.toLowerCase();

      const sectionEl = document.createElement("section");
      const isCollapsed = state.collapsedSections.has(key);
      sectionEl.className = isCollapsed ? "md-section is-collapsed" : "md-section";
      sectionEl.dataset.sectionKey = key;

      const bodyEl = document.createElement("div");
      bodyEl.className = "md-section-body";
      for (let j = start + 1; j < end; j += 1) {
        bodyEl.appendChild(children[j]);
      }

      if (key.includes("snapshot") || bodyEl.querySelector("img")) {
        buildSnapshotGalleryGrid(bodyEl);
      } else if (key.includes("goal") || key.includes("context")) {
        bodyEl.querySelectorAll("ul").forEach((ul) => {
          ul.classList.add("teto-check-list");
          ul.querySelectorAll(":scope > li").forEach((li) => {
            li.classList.add("teto-check-item");
            if (!li.querySelector(".teto-check-icon")) {
              const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
              icon.setAttribute("viewBox", "0 0 20 20");
              icon.setAttribute("fill", "none");
              icon.setAttribute("stroke", "currentColor");
              icon.setAttribute("stroke-width", "1.8");
              icon.setAttribute("class", "teto-check-icon");
              icon.innerHTML =
                '<circle cx="10" cy="10" r="7.5" opacity="0.65"></circle><path stroke-linecap="round" stroke-linejoin="round" d="M6.8 10.2l2.1 2.1 4.4-4.6"></path>';
              const span = document.createElement("span");
              while (li.firstChild) span.appendChild(li.firstChild);
              li.appendChild(icon);
              li.appendChild(span);
            }
          });
        });
      } else if (key.includes("component") || key.includes("pinout")) {
        bodyEl.querySelectorAll("ul").forEach((ul) => {
          ul.classList.add("teto-pill-grid");
          ul.querySelectorAll(":scope > li").forEach((li) => {
            li.classList.add("teto-component-pill");
            if (!li.querySelector(".teto-chip-dot")) {
              const dot = document.createElement("span");
              dot.className = "teto-chip-dot h-1.5 w-1.5 rounded-full bg-[#FB7185] shrink-0";
              li.insertBefore(dot, li.firstChild);
            }
          });
        });
      }

      const itemCount =
        bodyEl.querySelectorAll("li, .md-snapshot-card, tr").length ||
        bodyEl.querySelectorAll("p, pre, blockquote").length;

      const toggleBtn = document.createElement("button");
      toggleBtn.type = "button";
      toggleBtn.className = "md-section-toggle";
      toggleBtn.setAttribute("aria-expanded", isCollapsed ? "false" : "true");

      const leftSpan = document.createElement("span");
      leftSpan.className = "flex items-center gap-2 min-w-0";
      const titleSpan = document.createElement("span");
      titleSpan.className = "truncate";
      titleSpan.textContent = titleText;
      leftSpan.appendChild(titleSpan);
      if (itemCount > 0) {
        const badge = document.createElement("span");
        badge.className =
          "px-1.5 py-0.5 rounded bg-[#120D12] text-[10px] font-mono text-[#FDA4AF] border border-[#3A2536]";
        badge.textContent = String(itemCount);
        leftSpan.appendChild(badge);
      }

      const chevron = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      chevron.setAttribute("viewBox", "0 0 20 20");
      chevron.setAttribute("fill", "currentColor");
      chevron.setAttribute("class", "md-chevron");
      const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
      path.setAttribute("fill-rule", "evenodd");
      path.setAttribute(
        "d",
        "M5.23 7.21a.75.75 0 011.06.02L10 11.168l3.71-3.938a.75.75 0 111.08 1.04l-4.25 4.5a.75.75 0 01-1.08 0l-4.25-4.5a.75.75 0 01.02-1.06z"
      );
      path.setAttribute("clip-rule", "evenodd");
      chevron.appendChild(path);

      const toggleRight = document.createElement("span");
      toggleRight.className = "flex items-center gap-2 shrink-0";
      if (key.includes("warning")) {
        const clearWarnBtn = document.createElement("span");
        clearWarnBtn.role = "button";
        clearWarnBtn.tabIndex = 0;
        clearWarnBtn.textContent = "Clear";
        clearWarnBtn.title = "Clear all Warnings & Quirks";
        clearWarnBtn.className =
          "px-2 py-0.5 rounded border border-amber-400/45 bg-amber-500/15 hover:bg-amber-500/30 text-[10px] font-semibold text-amber-200 transition";
        clearWarnBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          clearProjectWarnings();
        });
        clearWarnBtn.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            e.stopPropagation();
            clearProjectWarnings();
          }
        });
        toggleRight.appendChild(clearWarnBtn);
      }
      toggleRight.appendChild(chevron);

      toggleBtn.appendChild(leftSpan);
      toggleBtn.appendChild(toggleRight);
      toggleBtn.addEventListener("click", () => {
        const nextCollapsed = !sectionEl.classList.contains("is-collapsed");
        sectionEl.classList.toggle("is-collapsed", nextCollapsed);
        toggleBtn.setAttribute("aria-expanded", nextCollapsed ? "false" : "true");
        if (nextCollapsed) {
          state.collapsedSections.add(key);
        } else {
          state.collapsedSections.delete(key);
        }
      });

      const collapseWrap = document.createElement("div");
      collapseWrap.className = "md-section-collapse-wrap";
      collapseWrap.appendChild(bodyEl);

      sectionEl.appendChild(toggleBtn);
      sectionEl.appendChild(collapseWrap);
      fragment.appendChild(sectionEl);
    }

    container.replaceChildren(fragment);
  }

  function sanitizeRenderedHtml(html) {
    const template = document.createElement("template");
    template.innerHTML = html;

    const blockedTags = template.content.querySelectorAll("script, iframe, object, embed, style");
    blockedTags.forEach((node) => node.remove());

    const allEls = template.content.querySelectorAll("*");
    allEls.forEach((el) => {
      for (const attr of Array.from(el.attributes)) {
        const name = attr.name.toLowerCase();
        const val = attr.value.trim().toLowerCase();
        if (name.startsWith("on")) {
          el.removeAttribute(attr.name);
        } else if ((name === "href" || name === "src") && val.startsWith("javascript:")) {
          el.removeAttribute(attr.name);
        }
      }
    });
    return template.content;
  }

  function renderMarkdownViews() {
    const md = state.markdown || "";
    els["memory-file-badge"].textContent = `projects/${state.projectId}.md`;

    if (typeof marked !== "undefined" && typeof marked.parse === "function") {
      const rawHtml = marked.parse(md, { breaks: true, gfm: true });
      const safeFrag = sanitizeRenderedHtml(rawHtml);
      els["markdown-rendered"].replaceChildren(safeFrag);
      enhanceRenderedMarkdown(els["markdown-rendered"]);
    } else {
      els["markdown-rendered"].textContent = md;
    }

    els["markdown-raw"].textContent = md;
    renderWarningsBanner();
    renderLatestSnapshotCard();
  }

  function renderWarningsBanner() {
    const warnings = parseWarningsFromMarkdown(state.markdown);
    const banner = els["sensor-warnings-banner"];
    const list = els["sensor-warnings-list"];
    list.innerHTML = "";

    if (warnings.length === 0) {
      banner.classList.add("hidden");
      return;
    }

    warnings.forEach((item) => {
      const li = document.createElement("li");
      li.textContent = item;
      list.appendChild(li);
    });
    banner.classList.remove("hidden");
  }

  function renderLatestSnapshotCard() {
    const snap = extractLatestSnapshot(state.markdown);
    const card = els["sensor-latest-snapshot-card"];
    if (!snap) {
      card.classList.add("hidden");
      els["sensor-snapshot-img"].removeAttribute("src");
      return;
    }
    els["sensor-snapshot-label"].textContent = snap.label || "Snapshot";
    els["sensor-snapshot-img"].src = snap.url;
    card.classList.remove("hidden");
  }

  function isEditorDirty() {
    return (
      state.activeMemoryTab === "edit" &&
      els["markdown-editor"].value !== state.markdown
    );
  }

  function updateEditorDirtyStatus() {
    const dirty = els["markdown-editor"].value !== state.markdown;
    els["editor-dirty-status"].textContent = dirty
      ? "Unsaved changes"
      : "No unsaved changes";
    els["editor-dirty-status"].className = dirty
      ? "text-xs font-medium text-amber-300"
      : "text-xs text-slate-400";
  }

  function setMemoryTab(tab) {
    state.activeMemoryTab = tab;

    const tabs = {
      rendered: els["tab-rendered"],
      raw: els["tab-raw"],
      edit: els["tab-edit"],
    };
    Object.entries(tabs).forEach(([key, btn]) => {
      if (!btn) return;
      if (key === tab) {
        btn.className = "px-2.5 py-1 rounded-md font-medium bg-[#E11D48]/25 text-[#FDA4AF]";
      } else {
        btn.className = "px-2.5 py-1 rounded-md font-medium text-[#B99AB0] hover:text-white";
      }
    });

    els["panel-rendered"].classList.toggle("hidden", tab !== "rendered");
    els["panel-raw"].classList.toggle("hidden", tab !== "raw");
    els["panel-edit"].classList.toggle("hidden", tab !== "edit");
    els["panel-edit"].classList.toggle("flex", tab === "edit");

    if (tab === "rendered") els["panel-rendered"].classList.add("anim-panel");
    if (tab === "raw") els["panel-raw"].classList.add("anim-panel");
    if (tab === "edit") els["panel-edit"].classList.add("anim-panel");

    if (tab === "edit") {
      if (!state.pendingRemoteMarkdown) {
        els["markdown-editor"].value = state.markdown || "";
        els["dirty-conflict-banner"].classList.add("hidden");
      }
      updateEditorDirtyStatus();
    }
  }

  function focusTerminalForPassword() {
    state.ptyWaitingPassword = true;
    const input = els["terminal-cmd-input"];
    const form = els["terminal-cmd-form"];
    if (!input) return;
    input.type = "password";
    input.placeholder = "Enter sudo password (masked) and press Enter...";
    if (form) {
      form.classList.add("terminal-pw-ring");
    }
    if (state.viewMode === "desktop") {
      setTimeout(() => {
        try {
          input.focus({ preventScroll: true });
        } catch (_) {
          input.focus();
        }
      }, 20);
    }
  }

  function clearTerminalPasswordFocus() {
    state.ptyWaitingPassword = false;
    const input = els["terminal-cmd-input"];
    const form = els["terminal-cmd-form"];
    if (form) {
      form.classList.remove("terminal-pw-ring");
    }
    if (input) {
      input.type = "text";
    }
  }

  function updateTerminalChrome() {
    const pill = els["terminal-status-pill"];
    if (pill) {
      if (state.ptyWaitingPassword) {
        pill.textContent = "PASSWORD";
        pill.className = "px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider border border-amber-400/70 bg-amber-500/25 text-amber-200 animate-pulse";
      } else if (state.ptyRunning) {
        pill.textContent = "RUNNING";
        pill.className = "px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider border border-emerald-500/50 bg-emerald-500/20 text-emerald-300 animate-pulse";
      } else if (state.pendingApprovals.length > 0) {
        pill.textContent = `APPROVAL (${state.pendingApprovals.length}) [Y/N]`;
        pill.className = "px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider border border-amber-500/50 bg-amber-500/20 text-amber-300 animate-pulse";
      } else {
        pill.textContent = "IDLE";
        pill.className = "px-2 py-0.5 rounded-full font-mono text-[10px] font-bold uppercase tracking-wider border border-[#F43F5E]/40 bg-[#E11D48]/15 text-[#FDA4AF]";
      }
    }
    if (els["terminal-ctrlc-btn"]) {
      els["terminal-ctrlc-btn"].classList.toggle("hidden", !state.ptyRunning);
    }
    if (els["terminal-prompt-char"]) {
      els["terminal-prompt-char"].textContent = state.ptyWaitingPassword ? "pw:" : state.ptyRunning ? ">" : "$";
    }
    if (els["terminal-cmd-input"] && !state.ptyRunning) {
      clearTerminalPasswordFocus();
      els["terminal-cmd-input"].placeholder =
        state.pendingApprovals.length > 0
          ? "Press Y to approve, N to reject, or type command..."
          : "Run command (e.g. lsusb, cmatrix, sudo pacman -S ...)...";
    } else if (els["terminal-cmd-input"] && state.ptyRunning && !state.ptyWaitingPassword) {
      els["terminal-cmd-input"].placeholder = "Process running — type stdin (or y/n) and press Enter...";
    }
  }

  function renderTerminal() {
    updateTerminalChrome();

    const pendingArea = els["terminal-pending-area"];
    if (pendingArea) {
      pendingArea.innerHTML = "";
      pendingArea.classList.toggle("hidden", state.pendingApprovals.length === 0);
      state.pendingApprovals.forEach((req) => {
        const isSys = req.terminalTarget === "system";
        const card = document.createElement("div");
        card.className = "anim-msg rounded-lg border border-amber-500/40 bg-slate-950/90 p-2.5 flex flex-wrap items-center justify-between gap-2";

        const info = document.createElement("div");
        info.className = "min-w-0 flex-1 space-y-1";
        const topRow = document.createElement("div");
        topRow.className = "flex items-center gap-1.5 flex-wrap";
        const targetBadge = document.createElement("span");
        targetBadge.className = isSys
          ? "px-1.5 py-0.5 rounded text-[10px] font-bold bg-violet-500/20 text-violet-200 border border-violet-500/40"
          : "px-1.5 py-0.5 rounded text-[10px] font-bold bg-cyan-500/15 text-cyan-200 border border-cyan-500/35";
        targetBadge.textContent = isSys ? "SYSTEM TERMINAL" : "WEB PTY";
        const hintBadge = document.createElement("span");
        hintBadge.className = "text-[10px] font-mono text-amber-300/90";
        hintBadge.textContent = "Press Y/N or say 'approve'";
        topRow.appendChild(targetBadge);
        topRow.appendChild(hintBadge);

        const cmdBox = document.createElement("code");
        cmdBox.className = "block font-mono text-xs text-amber-200 break-all";
        cmdBox.textContent = `$ ${req.command}`;
        const reason = document.createElement("p");
        reason.className = "text-[11px] text-slate-400";
        reason.textContent = req.reason || "Permission requested";
        info.appendChild(topRow);
        info.appendChild(cmdBox);
        info.appendChild(reason);

        const actions = document.createElement("div");
        actions.className = "flex items-center gap-2 shrink-0";
        const approveBtn = document.createElement("button");
        approveBtn.type = "button";
        approveBtn.textContent = isSys ? "[Y] Open Terminal" : "[Y] Approve";
        approveBtn.className = "rounded-md bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold px-3 py-1 text-xs";
        approveBtn.addEventListener("click", () => respondToCommandApproval(req.id, true));
        const cancelBtn = document.createElement("button");
        cancelBtn.type = "button";
        cancelBtn.textContent = "[N] Reject";
        cancelBtn.className = "rounded-md border border-slate-700 bg-slate-800 hover:bg-slate-700 text-slate-200 px-3 py-1 text-xs";
        cancelBtn.addEventListener("click", () => respondToCommandApproval(req.id, false));
        actions.appendChild(approveBtn);
        actions.appendChild(cancelBtn);

        card.appendChild(info);
        card.appendChild(actions);
        pendingArea.appendChild(card);
      });
    }

    const log = els["terminal-log"];
    if (!log) return;
    log.innerHTML = "";
    if (state.terminalEntries.length === 0) {
      const empty = document.createElement("p");
      empty.className = "text-slate-500 text-center py-4";
      empty.textContent = "Live agentic PTY terminal ready. Commands, installs, and sudo prompts stream here.";
      log.appendChild(empty);
      return;
    }

    state.terminalEntries.forEach((item) => {
      const block = document.createElement("div");
      block.className = "anim-msg rounded-lg border border-[#3A2536] bg-[#160F16]/90 p-2.5 space-y-1.5";
      const head = document.createElement("div");
      head.className = "flex items-center justify-between gap-2";
      const cmdLine = document.createElement("span");
      cmdLine.className = "text-[#FDA4AF] font-semibold break-all";
      cmdLine.textContent = `$ ${item.command}`;
      const badge = document.createElement("span");
      if (item.running) {
        badge.className = "shrink-0 px-1.5 py-0.5 rounded text-[10px] font-bold bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 animate-pulse";
        badge.textContent = "RUNNING";
      } else {
        badge.className = item.ok
          ? "shrink-0 px-1.5 py-0.5 rounded text-[10px] font-bold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30"
          : "shrink-0 px-1.5 py-0.5 rounded text-[10px] font-bold bg-red-500/15 text-red-300 border border-red-500/30";
        badge.textContent = item.ok ? "OK" : `ERR (${item.returncode ?? "?"})`;
      }
      head.appendChild(cmdLine);
      head.appendChild(badge);
      block.appendChild(head);

      if (item.output) {
        const pre = document.createElement("pre");
        pre.className = "text-[11px] leading-relaxed whitespace-pre-wrap break-words " + (item.running || item.ok ? "text-slate-200" : "text-red-200");
        pre.textContent = item.output;
        block.appendChild(pre);
      }
      log.appendChild(block);
    });
    log.scrollTop = log.scrollHeight;
    renderTerminalAuxViews();
  }

  function renderTerminalAuxViews() {
    const logsView = els["terminal-logs-view"];
    if (logsView) {
      logsView.innerHTML = "";
      if (state.terminalEntries.length === 0) {
        const p = document.createElement("p");
        p.className = "text-[#8D6E84] text-center py-4";
        p.textContent = "No command logs yet.";
        logsView.appendChild(p);
      } else {
        state.terminalEntries.forEach((entry, idx) => {
          const row = document.createElement("div");
          row.className = "flex items-center justify-between gap-2 rounded border border-[#3A2536] bg-[#160F16] px-2.5 py-1.5";
          const left = document.createElement("span");
          left.className = "truncate text-[#F3E8EE]";
          left.textContent = `#${idx + 1}  $ ${entry.command}`;
          const right = document.createElement("span");
          right.className = entry.running
            ? "text-emerald-300 text-[10px] font-bold"
            : entry.ok
            ? "text-emerald-300 text-[10px] font-bold"
            : "text-[#FB7185] text-[10px] font-bold";
          right.textContent = entry.running ? "RUNNING" : entry.ok ? "EXIT 0" : `EXIT ${entry.returncode ?? 1}`;
          row.appendChild(left);
          row.appendChild(right);
          logsView.appendChild(row);
        });
      }
    }
  }

  async function refreshTerminalSystemView() {
    const sysView = els["terminal-system-view"];
    if (!sysView) return;
    try {
      const diag = await apiRequest("/api/diagnostics");
      const sttStr = diag.stt && diag.stt.available ? `${diag.stt.model} (${diag.stt.loaded ? "loaded" : "idle"})` : "unavailable";
      sysView.innerHTML = "";
      [
        `Mode: ${diag.mode} | Live: ${diag.live_model} | Memory: ${diag.memory_model}`,
        `Whisper STT: ${sttStr}`,
        `WebRTC: ${state.rtcConnected ? "Connected" : "Fallback / Idle"} | WS: ${state.ws && state.ws.readyState === 1 ? "Open" : "Reconnecting"}`,
        `Sensors: ${state.presence.sensors || 0} | Desktops: ${state.presence.desktops || 0}`,
      ].forEach((line) => {
        const div = document.createElement("div");
        div.className = "rounded border border-[#3A2536] bg-[#160F16] px-2.5 py-1.5 text-[#F3D5DE]";
        div.textContent = line;
        sysView.appendChild(div);
      });
    } catch (err) {
      sysView.textContent = `Diagnostics unavailable: ${err.message}`;
    }
  }

  function setTerminalTab(tab) {
    state.activeTerminalTab = tab;
    ["pty", "logs", "system"].forEach((key) => {
      const btn = els[`terminal-tab-${key}`];
      if (btn) {
        btn.className =
          key === tab
            ? "py-1.5 font-semibold border-b-2 border-[#F43F5E] text-[#FDA4AF]"
            : "py-1.5 font-medium border-b-2 border-transparent text-[#8D6E84] hover:text-[#F3D5DE]";
      }
    });
    if (els["terminal-log"]) els["terminal-log"].classList.toggle("hidden", tab !== "pty");
    if (els["terminal-logs-view"]) els["terminal-logs-view"].classList.toggle("hidden", tab !== "logs");
    if (els["terminal-system-view"]) els["terminal-system-view"].classList.toggle("hidden", tab !== "system");
    if (tab === "logs") renderTerminalAuxViews();
    if (tab === "system") refreshTerminalSystemView();
  }

  function applyIncomingMarkdown(newMarkdown, reason = "update") {
    const nextMd = String(newMarkdown || "");
    if (state.activeMemoryTab === "edit" && isEditorDirty()) {
      state.pendingRemoteMarkdown = nextMd;
      els["dirty-conflict-banner"].classList.remove("hidden");
      return;
    }

    state.markdown = nextMd;
    state.pendingRemoteMarkdown = null;
    els["dirty-conflict-banner"].classList.add("hidden");

    if (state.activeMemoryTab === "edit") {
      els["markdown-editor"].value = nextMd;
      updateEditorDirtyStatus();
    }

    renderMarkdownViews();
    if (reason !== "init") {
      flashMemorySynced();
    }
  }

  function flashMemorySynced() {
    const badge = els["memory-synced-badge"];
    badge.classList.remove("hidden", "memory-synced-flash");
    void badge.offsetWidth;
    badge.classList.add("memory-synced-flash");
    clearTimeout(flashMemorySynced._timer);
    flashMemorySynced._timer = setTimeout(() => {
      badge.classList.add("hidden");
    }, 2200);
  }

  async function saveMarkdownEdits() {
    const updatedMd = els["markdown-editor"].value;
    if (!updatedMd.trim()) {
      showToast("Markdown content cannot be empty.", "warning");
      return;
    }

    try {
      const detail = await apiRequest(`/api/projects/${encodeURIComponent(state.projectId)}`, {
        method: "PUT",
        body: { markdown: updatedMd },
      });
      state.markdown = detail.markdown;
      state.pendingRemoteMarkdown = null;
      els["dirty-conflict-banner"].classList.add("hidden");
      els["markdown-editor"].value = detail.markdown;
      updateEditorDirtyStatus();
      renderMarkdownViews();
      flashMemorySynced();
      showToast("Project memory saved.", "success");
    } catch (err) {
      showToast(`Failed to save Markdown: ${err.message}`, "error");
    }
  }

  // ---------------------------------------------------------------------------
  // Transcript & Status Rendering
  // ---------------------------------------------------------------------------

  function renderStatus() {
    const busy = state.statusState === "thinking" || state.statusState === "compiling";
    const listening = state.statusState === "listening";
    const active = busy || listening;
    const speaking = Boolean(window.ParallaxMedia && window.ParallaxMedia.isSpeaking());
    const showStop = busy || speaking;

    const label =
      state.statusState === "compiling"
        ? "Compiling memory..."
        : listening
        ? "Listening..."
        : "Thinking...";

    const indicatorCls = listening
      ? "inline-flex items-center gap-1.5 text-xs font-medium text-emerald-300"
      : "inline-flex items-center gap-1.5 text-xs font-medium text-[#FDA4AF]";
    const dotCls = listening
      ? "h-2 w-2 rounded-full bg-emerald-400 animate-ping"
      : "h-2 w-2 rounded-full bg-[#FB7185] animate-pulse";

    els["sensor-status-indicator"].className = active ? indicatorCls : "hidden " + indicatorCls;
    if (els["sensor-status-dot"]) els["sensor-status-dot"].className = dotCls;
    els["sensor-status-text"].textContent = label;
    if (els["sensor-interrupt-btn"]) {
      els["sensor-interrupt-btn"].classList.toggle("hidden", !showStop);
    }

    els["desktop-status-indicator"].className = active ? indicatorCls : "hidden " + indicatorCls;
    if (els["desktop-status-dot"]) els["desktop-status-dot"].className = dotCls;
    els["desktop-status-text"].textContent = label;
    if (els["desktop-interrupt-btn"]) {
      els["desktop-interrupt-btn"].classList.toggle("hidden", !showStop);
    }
  }

  function renderPresence() {
    const sensors = Number(state.presence.sensors || 0);
    if (sensors > 0) {
      els["presence-dot"].className = "h-2 w-2 rounded-full bg-emerald-400 animate-pulse";
      els["presence-text"].textContent = `Phone Sensor: Connected (${sensors})`;
      els["presence-pill"].className =
        "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border border-[#F43F5E]/45 bg-[#E11D48]/15 text-[#FDA4AF]";
    } else {
      els["presence-dot"].className = "h-2 w-2 rounded-full bg-[#7A5B72]";
      els["presence-text"].textContent = "No Phone Sensor";
      els["presence-pill"].className =
        "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border border-[#3A2536] bg-[#120D12]/80 text-[#B99AB0]";
    }
    updateDesktopMirrorBadge();
  }

  function updateDesktopMirrorBadge() {
    const showMirror =
      state.latestFrameSource === "sensor" || Number(state.presence.sensors || 0) > 0;
    els["desktop-mirror-badge"].classList.toggle("hidden", !showMirror);
  }

  function renderTranscript() {
    els["sensor-latest-reply"].textContent = state.latestReply || DEFAULT_READY_REPLY;

    const list = els["desktop-transcript-list"];
    list.innerHTML = "";

    if (state.transcript.length === 0) {
      const empty = document.createElement("p");
      empty.className = "text-xs text-slate-500 text-center py-6";
      empty.textContent = "Conversation turns from both Phone Sensor and Desktop appear here.";
      list.appendChild(empty);
      return;
    }

    state.transcript.forEach((turn) => {
      const wrapper = document.createElement("div");
      wrapper.className = "space-y-1.5 anim-msg";

      if (turn.user_text) {
        const userBubble = document.createElement("div");
        userBubble.className = "rounded-lg border border-[#3A2536] bg-[#160F16]/90 px-3 py-2";

        const meta = document.createElement("div");
        meta.className = "flex items-center gap-1.5 mb-1";

        const badge = document.createElement("span");
        const role = turn.source_role || "desktop";
        badge.textContent = turn.isBtw ? "BTW" : role.toUpperCase();
        badge.className = turn.isBtw
          ? "px-1.5 py-0.5 rounded font-mono text-[10px] font-bold bg-[#FB7185]/20 text-[#FDA4AF] border border-[#FB7185]/40"
          : role === "sensor"
          ? "px-1.5 py-0.5 rounded font-mono text-[10px] font-bold bg-amber-500/15 text-amber-300 border border-amber-500/35"
          : role === "system"
          ? "px-1.5 py-0.5 rounded font-mono text-[10px] font-bold bg-[#3A2536] text-[#FDA4AF] border border-[#FB7185]/30"
          : "px-1.5 py-0.5 rounded font-mono text-[10px] font-bold bg-[#2A1B2A] text-[#F3D5DE] border border-[#3A2536]";

        const userLabel = document.createElement("span");
        userLabel.className = "text-[11px] font-semibold text-[#B99AB0]";
        userLabel.textContent = turn.isBtw ? "Side Note (Kept Processing)" : "Field Query";

        meta.appendChild(badge);
        meta.appendChild(userLabel);

        const body = document.createElement("p");
        body.className = "text-xs sm:text-sm text-[#F8EEF3] whitespace-pre-wrap";
        body.textContent = turn.user_text;

        userBubble.appendChild(meta);
        userBubble.appendChild(body);
        wrapper.appendChild(userBubble);
      }

      if (turn.approval) {
        const card = document.createElement("div");
        card.className = "rounded-lg border border-amber-500/40 bg-amber-950/30 px-3 py-2.5 space-y-2";
        const hdr = document.createElement("div");
        hdr.className = "text-[11px] font-bold uppercase tracking-wider text-amber-300";
        hdr.textContent = "Command Approval Requested";
        const cmdCode = document.createElement("code");
        cmdCode.className = "block text-xs font-mono bg-slate-950 border border-slate-800 rounded px-2 py-1.5 text-cyan-200 break-all";
        cmdCode.textContent = turn.approval.command;
        const reason = document.createElement("p");
        reason.className = "text-xs text-slate-300";
        reason.textContent = turn.approval.reason || "";
        card.appendChild(hdr);
        card.appendChild(cmdCode);
        card.appendChild(reason);

        if (turn.approval.status === "pending") {
          const actions = document.createElement("div");
          actions.className = "flex items-center gap-2 pt-0.5";
          const approveBtn = document.createElement("button");
          approveBtn.type = "button";
          approveBtn.textContent = "Approve & Run";
          approveBtn.className = "rounded-md bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold px-3 py-1 text-xs";
          approveBtn.addEventListener("click", () => respondToCommandApproval(turn.approval.id, true));
          const cancelBtn = document.createElement("button");
          cancelBtn.type = "button";
          cancelBtn.textContent = "Cancel";
          cancelBtn.className = "rounded-md border border-slate-700 bg-slate-800 hover:bg-slate-700 text-slate-200 px-3 py-1 text-xs";
          cancelBtn.addEventListener("click", () => respondToCommandApproval(turn.approval.id, false));
          actions.appendChild(approveBtn);
          actions.appendChild(cancelBtn);
          card.appendChild(actions);
        } else {
          const statusEl = document.createElement("div");
          statusEl.className = "text-[11px] font-semibold " + (turn.approval.status === "ran" ? "text-emerald-300" : "text-slate-400");
          statusEl.textContent = turn.approval.resultText || turn.approval.status;
          card.appendChild(statusEl);
        }
        wrapper.appendChild(card);
      }

      if (turn.text) {
        const isVerifier = turn.source_role === "verifier";
        const aiBubble = document.createElement("div");
        aiBubble.className = isVerifier
          ? "rounded-lg border border-[#F43F5E]/45 bg-[#E11D48]/[0.12] px-3 py-2"
          : "rounded-lg border border-[#FB7185]/35 bg-[#E11D48]/[0.08] px-3 py-2";

        const aiLabel = document.createElement("div");
        aiLabel.className =
          "text-[11px] font-bold uppercase tracking-wider mb-1 " +
          (isVerifier ? "text-[#FDA4AF]" : "text-[#FB7185]");
        aiLabel.textContent = isVerifier ? "TETO (Verified)" : "TETO";

        const aiBody = document.createElement("p");
        aiBody.className = "text-xs sm:text-sm text-[#FFF1F2] whitespace-pre-wrap leading-relaxed";
        aiBody.textContent = turn.text;

        aiBubble.appendChild(aiLabel);
        aiBubble.appendChild(aiBody);
        wrapper.appendChild(aiBubble);
      }

      if (turn.generatedImage) {
        const g = turn.generatedImage;
        const card = document.createElement("div");
        card.className = "rounded-lg border border-violet-500/40 bg-slate-950/90 p-2.5 space-y-2";

        const hdr = document.createElement("div");
        hdr.className = "flex items-center justify-between gap-2";
        const left = document.createElement("div");
        left.className = "flex items-center gap-1.5 min-w-0";
        const gBadge = document.createElement("span");
        gBadge.className = "px-1.5 py-0.5 rounded text-[10px] font-bold bg-violet-500/20 text-violet-300 border border-violet-500/40 shrink-0";
        gBadge.textContent = g.generator === "svg-guide" ? "VISUAL GUIDE" : "AI IMAGE";
        const gTitle = document.createElement("span");
        gTitle.className = "text-xs font-semibold text-slate-200 truncate";
        gTitle.textContent = g.title || "Visual Guide";
        left.appendChild(gBadge);
        left.appendChild(gTitle);

        const actions = document.createElement("div");
        actions.className = "flex items-center gap-1.5 shrink-0";
        const pinBtn = document.createElement("button");
        pinBtn.type = "button";
        pinBtn.className = "rounded border border-cyan-500/40 bg-cyan-500/15 hover:bg-cyan-500/25 px-2 py-0.5 text-[11px] font-semibold text-cyan-200";
        pinBtn.textContent = g.pinned ? "Pinned" : "Pin";
        pinBtn.disabled = Boolean(g.pinned);
        pinBtn.addEventListener("click", async () => {
          try {
            await apiRequest(`/api/projects/${encodeURIComponent(state.projectId)}/pin-asset`, {
              method: "POST",
              body: { url: g.url, label: g.title || "Visual Guide" },
            });
            g.pinned = true;
            renderTranscript();
            showToast("Pinned guide to Project Memory.", "success");
          } catch (err) {
            showToast(err.message || "Failed to pin guide.", "error");
          }
        });
        const dlLink = document.createElement("a");
        dlLink.href = g.url;
        dlLink.download = "";
        dlLink.target = "_blank";
        dlLink.rel = "noopener";
        dlLink.className = "rounded border border-slate-700 bg-slate-800 hover:bg-slate-700 px-2 py-0.5 text-[11px] text-slate-200";
        dlLink.textContent = "Open";
        actions.appendChild(pinBtn);
        actions.appendChild(dlLink);

        hdr.appendChild(left);
        hdr.appendChild(actions);
        card.appendChild(hdr);

        const img = document.createElement("img");
        img.src = g.url;
        img.alt = g.title || "Generated visual guide";
        img.className = "w-full max-h-64 object-contain rounded border border-slate-800 bg-slate-950 cursor-pointer";
        img.addEventListener("click", () => openSnapshotLightbox(g.url, g.title || "Visual Guide"));
        card.appendChild(img);
        wrapper.appendChild(card);
      }

      list.appendChild(wrapper);
    });

    if (state.streamingReplyText) {
      const liveBubble = document.createElement("div");
      liveBubble.className = "rounded-lg border border-[#F43F5E]/55 bg-[#E11D48]/15 px-3 py-2";
      const liveLabel = document.createElement("div");
      liveLabel.className = "text-[11px] font-bold uppercase tracking-wider text-[#FDA4AF] mb-1";
      liveLabel.textContent = "TETO (Streaming)";
      const liveBody = document.createElement("p");
      liveBody.className = "text-xs sm:text-sm text-[#FFF1F2] whitespace-pre-wrap leading-relaxed";
      liveBody.textContent = state.streamingReplyText;
      liveBubble.appendChild(liveLabel);
      liveBubble.appendChild(liveBody);
      list.appendChild(liveBubble);
    }

    list.scrollTop = list.scrollHeight;
  }

  // ---------------------------------------------------------------------------
  // Camera, Live Sync & Frame Normalization
  // ---------------------------------------------------------------------------

  function stripDataUriPrefix(b64) {
    if (!b64) {
      return null;
    }
    const str = String(b64);
    const idx = str.indexOf(",");
    return str.startsWith("data:") && idx >= 0 ? str.slice(idx + 1) : str;
  }

  function toImageSrc(b64) {
    if (!b64) {
      return "";
    }
    return String(b64).startsWith("data:")
      ? String(b64)
      : "data:image/jpeg;base64," + String(b64);
  }

  function sendSensorOrientation() {
    if (state.viewMode !== "sensor" || !state.ws || state.ws.readyState !== WebSocket.OPEN) {
      return;
    }
    const v = els["sensor-video"];
    const vw = v && v.videoWidth ? v.videoWidth : 0;
    const vh = v && v.videoHeight ? v.videoHeight : 0;
    const isPortrait = vh > 0 && vw > 0 ? vh > vw : window.innerHeight > window.innerWidth;
    const angle =
      window.screen && window.screen.orientation && typeof window.screen.orientation.angle === "number"
        ? window.screen.orientation.angle
        : typeof window.orientation === "number"
        ? window.orientation
        : 0;
    state.ws.send(
      JSON.stringify({
        type: "sensor_orientation",
        orientation: isPortrait ? "portrait" : "landscape",
        angle,
        width: vw,
        height: vh,
      })
    );
  }

  function _applyVideoTransformAndFit(el, fitMode, rotateDeg, isSplit) {
    if (!el) return;
    el.style.objectFit = fitMode === "cover" ? "cover" : "contain";
    el.style.transform = rotateDeg ? `rotate(${rotateDeg}deg)` : "";
    if (isSplit) {
      el.className = "w-full h-full flex-1 min-w-0 bg-[#0E090E] transition-transform duration-300";
    }
  }

  function syncDesktopMonitorLayout() {
    const remoteVideo = els["desktop-remote-video"];
    const remoteImg = els["desktop-feed-img"];
    const localVideo = els["desktop-local-video"];
    const screenVideo = els["desktop-screen-video"];
    const viewport = els["desktop-monitor-viewport"];

    const hasRemoteVideo = Boolean(state.remoteStream && state.rtcConnected);
    const hasRemoteImg = Boolean(
      !hasRemoteVideo &&
        (state.lastBlobUrl ||
          (state.latestFrameB64 &&
            (state.latestFrameSource !== "desktop" || !state.cameraStream)))
    );
    const hasPhone = hasRemoteVideo || hasRemoteImg;
    const hasLocalCam = Boolean(state.cameraStream && state.viewMode === "desktop");
    const hasScreen = Boolean(state.screenStream && screenVideo && screenVideo.srcObject);

    const mode = state.videoDisplayMode || "auto";
    const fitMode = state.videoFitMode || "contain";
    const rotDeg = Number(state.videoRotateDeg || 0);

    let showRemoteVideo = false;
    let showRemoteImg = false;
    let showLocalMain = false;
    let showLocalPip = false;
    let showScreen = false;
    const isSplit = mode === "split";

    if (mode === "phone") {
      showRemoteVideo = hasRemoteVideo;
      showRemoteImg = hasRemoteImg;
    } else if (mode === "webcam") {
      showLocalMain = hasLocalCam;
    } else if (mode === "screen") {
      showScreen = hasScreen;
    } else if (mode === "split") {
      showRemoteVideo = hasRemoteVideo;
      showRemoteImg = hasRemoteImg;
      showLocalMain = hasLocalCam;
      showScreen = hasScreen && !hasLocalCam;
    } else {
      showRemoteVideo = hasRemoteVideo;
      showRemoteImg = hasRemoteImg;
      if (hasLocalCam) {
        if (hasPhone) {
          showLocalPip = true;
        } else {
          showLocalMain = true;
        }
      }
    }

    if (remoteVideo) {
      remoteVideo.className = isSplit
        ? (showRemoteVideo ? "w-1/2 h-full border-r border-[#3A2536] transition-transform duration-300" : "hidden")
        : (showRemoteVideo ? "w-full h-full transition-transform duration-300" : "hidden");
      _applyVideoTransformAndFit(remoteVideo, fitMode, rotDeg, false);
    }
    if (remoteImg) {
      remoteImg.className = isSplit
        ? (showRemoteImg ? "w-1/2 h-full border-r border-[#3A2536] transition-transform duration-300" : "hidden")
        : (showRemoteImg ? "w-full h-full transition-transform duration-300" : "hidden");
      _applyVideoTransformAndFit(remoteImg, fitMode, rotDeg, false);
    }
    if (screenVideo) {
      screenVideo.className = isSplit
        ? (showScreen ? "w-1/2 h-full transition-transform duration-300" : "hidden")
        : (showScreen ? "w-full h-full transition-transform duration-300" : "hidden");
      _applyVideoTransformAndFit(screenVideo, fitMode, 0, false);
    }
    if (localVideo) {
      if (showLocalPip) {
        localVideo.className =
          "absolute bottom-2 right-2 w-36 aspect-video rounded-lg border-2 border-[#FB7185]/70 shadow-xl object-cover z-10";
        localVideo.style.transform = "";
        localVideo.style.objectFit = "cover";
      } else if (showLocalMain) {
        localVideo.className = isSplit
          ? "w-1/2 h-full transition-transform duration-300"
          : "w-full h-full transition-transform duration-300";
        _applyVideoTransformAndFit(localVideo, fitMode, isSplit ? 0 : rotDeg, false);
      } else {
        localVideo.className = "hidden";
      }
    }

    const anyVisible = showRemoteVideo || showRemoteImg || showLocalMain || showScreen;
    els["desktop-feed-empty"].classList.toggle("hidden", anyVisible);
    els["desktop-local-badge"].classList.toggle("hidden", !hasLocalCam);
    updateDesktopMirrorBadge();

    // Detect active video natural dimensions & adapt viewport to phone tilt (portrait vs landscape)
    let dimsW = 0;
    let dimsH = 0;
    if (showRemoteVideo && remoteVideo.videoWidth) {
      dimsW = remoteVideo.videoWidth;
      dimsH = remoteVideo.videoHeight;
    } else if (showRemoteImg && remoteImg.naturalWidth) {
      dimsW = remoteImg.naturalWidth;
      dimsH = remoteImg.naturalHeight;
    } else if (showScreen && screenVideo && screenVideo.videoWidth) {
      dimsW = screenVideo.videoWidth;
      dimsH = screenVideo.videoHeight;
    } else if (showLocalMain && localVideo.videoWidth) {
      dimsW = localVideo.videoWidth;
      dimsH = localVideo.videoHeight;
    }

    let isPortrait = false;
    if (!isSplit && !showScreen) {
      if (dimsW > 0 && dimsH > 0) {
        isPortrait = dimsH > dimsW;
      } else if ((showRemoteVideo || showRemoteImg) && state.sensorOrientation) {
        isPortrait = state.sensorOrientation.orientation === "portrait";
      }
      if (rotDeg === 90 || rotDeg === 270) {
        isPortrait = !isPortrait;
      }
    }

    if (viewport) {
      if (isSplit) {
        viewport.className =
          "relative aspect-video max-h-[34vh] w-full bg-[#0E090E] flex flex-row items-center justify-center overflow-hidden transition-all duration-300";
      } else if (isPortrait) {
        viewport.className =
          "relative aspect-[3/4] max-h-[38vh] h-[38vh] max-w-full bg-[#0E090E] flex items-center justify-center overflow-hidden transition-all duration-300";
      } else {
        viewport.className =
          "relative aspect-video max-h-[34vh] w-full bg-[#0E090E] flex items-center justify-center overflow-hidden transition-all duration-300";
      }
    }

    const resPill = els["desktop-cam-res-pill"];
    if (resPill) {
      resPill.classList.toggle("hidden", !anyVisible);
      if (anyVisible) {
        const dims = dimsW && dimsH ? `${dimsW}x${dimsH}` : "";
        const orientTag = isSplit ? "SPLIT" : isPortrait ? "PORTRAIT" : "LANDSCAPE";
        const srcTag = showScreen ? "SCREEN" : showLocalMain && !showRemoteVideo && !showRemoteImg ? "WEBCAM" : state.rtcConnected ? "WebRTC" : "LIVE";
        resPill.textContent = dims ? `${dims} · ${orientTag} · ${srcTag}` : `${orientTag} · ${srcTag}`;
      }
    }
  }

  function showDesktopFrameImage(frameB64, source) {
    const raw = stripDataUriPrefix(frameB64);
    if (!raw) {
      return;
    }
    state.latestFrameB64 = raw;
    state.latestFrameSource = source || state.latestFrameSource;

    if (source === "desktop" && state.cameraStream && state.viewMode === "desktop") {
      syncDesktopMonitorLayout();
      return;
    }
    if (!state.rtcConnected) {
      els["desktop-feed-img"].src = toImageSrc(raw);
    }
    els["desktop-frame-meta"].textContent = state.rtcConnected
      ? `WebRTC live (${source || "sensor"})`
      : `Live feed (${source || "remote"})`;
    syncDesktopMonitorLayout();
  }

  function showDesktopFrameBlob(blob) {
    if (!blob || state.rtcConnected) {
      return;
    }
    const url = URL.createObjectURL(blob);
    const prevUrl = state.lastBlobUrl;
    state.lastBlobUrl = url;
    state.latestFrameSource = "sensor";
    els["desktop-feed-img"].src = url;
    if (prevUrl) {
      URL.revokeObjectURL(prevUrl);
    }
    els["desktop-frame-meta"].textContent = `Live feed (${new Date().toLocaleTimeString()})`;
    syncDesktopMonitorLayout();
  }

  function clearFrameDisplays() {
    state.latestFrameB64 = null;
    state.latestFrameSource = null;
    if (state.lastBlobUrl) {
      URL.revokeObjectURL(state.lastBlobUrl);
      state.lastBlobUrl = null;
    }

    els["desktop-feed-img"].removeAttribute("src");
    els["desktop-frame-meta"].textContent = "No frame cached yet";

    els["sensor-snap-preview"].removeAttribute("src");
    els["sensor-snap-preview"].classList.add("hidden");
    els["sensor-frame-meta"].textContent = "Waiting for camera frame...";
    syncDesktopMonitorLayout();
  }

  function getActiveVideoElement() {
    return state.viewMode === "sensor" ? els["sensor-video"] : els["desktop-local-video"];
  }

  function attachStreamToActiveVideo() {
    if (!state.cameraStream) {
      return;
    }
    const target = getActiveVideoElement();
    const other =
      state.viewMode === "sensor" ? els["desktop-local-video"] : els["sensor-video"];

    if (other && other.srcObject) {
      other.srcObject = null;
    }
    if (target) {
      target.playsInline = true;
      target.muted = true;
      target.srcObject = state.cameraStream;
      target.play().catch(() => {});
    }

    if (state.viewMode === "desktop") {
      els["desktop-webcam-btn"].textContent = "Stop Local Webcam";
      syncDesktopMonitorLayout();
    } else {
      els["sensor-camera-fallback"].classList.add("hidden");
      els["sensor-snap-preview"].classList.add("hidden");
      els["sensor-video"].classList.remove("hidden");
      els["sensor-frame-meta"].textContent = `Camera live (${state.facingMode})`;
    }
  }

  async function startActiveCamera() {
    stopActiveCamera(false);
    const targetVideo = getActiveVideoElement();
    try {
      const stream = await window.ParallaxMedia.startCamera(targetVideo, state.facingMode);
      state.cameraStream = stream;
      attachStreamToActiveVideo();
      startLiveSyncLoop();
      if (state.viewMode === "sensor" && Number(state.presence.desktops || 0) > 0) {
        startSensorRtcOffer();
      }
    } catch (err) {
      state.cameraStream = null;
      if (state.viewMode === "sensor") {
        els["sensor-camera-error-msg"].textContent =
          err.message || "Camera permission denied or unavailable. Use Native Snap below.";
        els["sensor-camera-fallback"].classList.remove("hidden");
        els["sensor-frame-meta"].textContent = "Camera unavailable — use Native Snap";
      } else {
        showToast(err.message || "Unable to access local webcam.", "error");
        els["desktop-webcam-btn"].textContent = "Use Local Webcam";
        syncDesktopMonitorLayout();
      }
    }
  }

  function stopActiveCamera(clearUi = true) {
    stopLiveSyncLoop();
    if (state.viewMode === "sensor") {
      closeRtc();
    }
    if (state.cameraStream) {
      window.ParallaxMedia.stopCamera(state.cameraStream, els["sensor-video"]);
      window.ParallaxMedia.stopCamera(null, els["desktop-local-video"]);
      state.cameraStream = null;
    }
    if (clearUi) {
      els["desktop-webcam-btn"].textContent = "Use Local Webcam";
      syncDesktopMonitorLayout();
    }
  }

  function captureCurrentFrame() {
    if (state.cameraStream) {
      const b64 = window.ParallaxMedia.captureAndDownscaleFromVideo(
        getActiveVideoElement(),
        640,
        640,
        0.6
      );
      if (b64) {
        if (state.viewMode === "sensor" || !Number(state.presence.sensors || 0)) {
          state.latestFrameB64 = b64;
        }
        return b64;
      }
    }
    return state.latestFrameB64;
  }

  function captureFrameForQuery(userText = "") {
    const wantsScreen = /\b(screen|monitor|display|window|terminal|console|ide|vscode|editor|browser|tab|error|traceback|snip|screenshot)\b/i.test(
      userText || ""
    );
    if (
      wantsScreen &&
      state.screenStream &&
      els["desktop-screen-video"] &&
      els["desktop-screen-video"].readyState >= 2
    ) {
      const screenB64 = window.ParallaxMedia.captureAndDownscaleFromVideo(
        els["desktop-screen-video"],
        1280,
        720,
        0.75
      );
      if (screenB64) {
        return { frame_b64: screenB64, frame_source: "screen" };
      }
    }

    // If both phone and laptop webcam are active, respect user's AI Cam source choice
    if (state.viewMode === "desktop" && Number(state.presence.sensors || 0) > 0) {
      if (state.aiCamSource === "desktop" && state.cameraStream) {
        return {
          frame_b64: window.ParallaxMedia.captureAndDownscaleFromVideo(
            els["desktop-local-video"],
            640,
            640,
            0.6
          ),
          frame_source: "desktop",
        };
      }
      // Prefer phone sensor feed (already cached/streamed on backend or via remote video)
      if (
        state.rtcConnected &&
        els["desktop-remote-video"] &&
        els["desktop-remote-video"].readyState >= 2
      ) {
        return {
          frame_b64: window.ParallaxMedia.captureAndDownscaleFromVideo(
            els["desktop-remote-video"],
            640,
            640,
            0.6
          ),
          frame_source: "sensor",
        };
      }
      return { frame_b64: null, frame_source: "sensor" };
    }
    return {
      frame_b64: captureCurrentFrame(),
      frame_source: state.viewMode,
    };
  }

  function updateScreenShareButton() {
    const btn = els["desktop-screen-btn"];
    if (!btn) return;
    if (state.screenStream) {
      btn.textContent = "Screen: ON";
      btn.className =
        "rounded-lg border border-emerald-500/60 bg-emerald-500/20 px-2.5 py-1 text-xs font-semibold text-emerald-200 transition";
    } else {
      btn.textContent = "Share Screen";
      btn.className =
        "rounded-lg border border-slate-700 bg-slate-800 hover:bg-slate-700 px-2.5 py-1 text-xs font-medium text-slate-300 transition";
    }
  }

  function stopScreenShare() {
    if (state.screenStream) {
      window.ParallaxMedia.stopCamera(state.screenStream, els["desktop-screen-video"]);
      state.screenStream = null;
    }
    updateScreenShareButton();
    syncDesktopMonitorLayout();
  }

  async function toggleScreenShare() {
    if (state.screenStream) {
      stopScreenShare();
      return;
    }
    try {
      const stream = await window.ParallaxMedia.startScreenShare(els["desktop-screen-video"]);
      state.screenStream = stream;
      const track = stream.getVideoTracks()[0];
      if (track) {
        track.onended = () => stopScreenShare();
      }
      updateScreenShareButton();
      syncDesktopMonitorLayout();
      showToast("Screen auto-snip active.", "success");
    } catch (err) {
      stopScreenShare();
      showToast(err.message || "Screen share cancelled.", "warning");
    }
  }

  let _sendingBinaryFrame = false;

  async function sendFramePulse() {
    if (!state.liveSyncEnabled || !state.cameraStream) {
      return;
    }
    if (!state.ws || state.ws.readyState !== WebSocket.OPEN) {
      return;
    }
    // Never let desktop webcam spam overwrite an active phone sensor feed
    if (
      state.viewMode === "desktop" &&
      Number(state.presence.sensors || 0) > 0 &&
      state.aiCamSource !== "desktop"
    ) {
      return;
    }

    if (state.viewMode === "sensor" && !state.rtcConnected) {
      if (_sendingBinaryFrame) {
        return;
      }
      _sendingBinaryFrame = true;
      try {
        const blob = await window.ParallaxMedia.captureBlobFromVideo(
          els["sensor-video"],
          640,
          640,
          0.55
        );
        if (blob && state.ws && state.ws.readyState === WebSocket.OPEN) {
          state.ws.send(blob);
          els["sensor-frame-meta"].textContent = `Live feed (${new Date().toLocaleTimeString()})`;
        }
      } finally {
        _sendingBinaryFrame = false;
      }
      return;
    }

    const b64 = captureCurrentFrame();
    if (!b64) {
      return;
    }
    state.ws.send(JSON.stringify({ type: "frame", frame_b64: b64 }));
    if (state.viewMode === "sensor") {
      els["sensor-frame-meta"].textContent = state.rtcConnected
        ? `WebRTC live + AI sync (${new Date().toLocaleTimeString()})`
        : `Synced pulse (${new Date().toLocaleTimeString()})`;
    } else {
      els["desktop-frame-meta"].textContent = `Local pulse sent (${new Date().toLocaleTimeString()})`;
    }
  }

  function startLiveSyncLoop() {
    stopLiveSyncLoop();
    if (!state.liveSyncEnabled || !state.cameraStream) {
      return;
    }
    sendFramePulse();
    const intervalMs = state.viewMode === "sensor" && !state.rtcConnected ? 350 : 2000;
    state.liveSyncTimer = setInterval(sendFramePulse, intervalMs);
  }

  function stopLiveSyncLoop() {
    if (state.liveSyncTimer !== null) {
      clearInterval(state.liveSyncTimer);
      state.liveSyncTimer = null;
    }
  }

  function updateLiveSyncButton() {
    const btn = els["sensor-live-sync-btn"];
    if (state.liveSyncEnabled) {
      btn.textContent = state.rtcConnected ? "WebRTC: LIVE" : "Live Feed: ON";
      btn.className =
        "rounded-lg border border-emerald-500/50 bg-emerald-950/80 backdrop-blur px-2.5 py-1.5 text-xs font-semibold text-emerald-300";
    } else {
      btn.textContent = "Live Feed: OFF";
      btn.className =
        "rounded-lg border border-slate-700/80 bg-slate-950/80 backdrop-blur px-2.5 py-1.5 text-xs font-semibold text-slate-300";
    }
  }

  function updateAiCamSourceButton() {
    const btn = els["desktop-cam-source-btn"];
    if (!btn) return;
    const labels = {
      auto: "AI Cam: Auto",
      sensor: "AI Cam: Phone",
      desktop: "AI Cam: Laptop",
    };
    btn.textContent = labels[state.aiCamSource] || "AI Cam: Auto";
  }

  // ---------------------------------------------------------------------------
  // WebRTC Peer-to-Peer Video (Phone Sensor -> Desktop Monitor)
  // ---------------------------------------------------------------------------

  function closeRtc() {
    if (state.rtcPc) {
      try {
        state.rtcPc.onicecandidate = null;
        state.rtcPc.ontrack = null;
        state.rtcPc.onconnectionstatechange = null;
        state.rtcPc.close();
      } catch (_) {
        // Ignore
      }
      state.rtcPc = null;
    }
    state.rtcConnected = false;
    state.remoteStream = null;
    if (els["desktop-remote-video"]) {
      els["desktop-remote-video"].srcObject = null;
    }
    updateLiveSyncButton();
    if (state.viewMode === "desktop") {
      syncDesktopMonitorLayout();
    }
  }

  function createRtcPeerConnection() {
    closeRtc();
    if (typeof RTCPeerConnection === "undefined") {
      return null;
    }
    const pc = new RTCPeerConnection({
      iceServers: [{ urls: "stun:stun.l.google.com:19302" }],
    });
    pc.onicecandidate = (event) => {
      if (event.candidate && state.ws && state.ws.readyState === WebSocket.OPEN) {
        state.ws.send(JSON.stringify({ type: "rtc_ice", candidate: event.candidate }));
      }
    };
    pc.onconnectionstatechange = () => {
      const connState = pc.connectionState;
      const connected = connState === "connected";
      if (state.rtcConnected !== connected) {
        state.rtcConnected = connected;
        updateLiveSyncButton();
        if (state.cameraStream && state.liveSyncEnabled) {
          startLiveSyncLoop();
        }
        if (state.viewMode === "desktop") {
          els["desktop-frame-meta"].textContent = connected
            ? "WebRTC live (sensor)"
            : "Live feed fallback";
          syncDesktopMonitorLayout();
        }
      }
      if (connState === "failed" || connState === "closed") {
        closeRtc();
      }
    };
    state.rtcPc = pc;
    return pc;
  }

  async function startSensorRtcOffer() {
    if (
      state.viewMode !== "sensor" ||
      !state.cameraStream ||
      !state.ws ||
      state.ws.readyState !== WebSocket.OPEN
    ) {
      return;
    }
    const pc = createRtcPeerConnection();
    if (!pc) return;
    state.cameraStream.getTracks().forEach((track) => pc.addTrack(track, state.cameraStream));
    try {
      const offer = await pc.createOffer();
      await pc.setLocalDescription(offer);
      state.ws.send(JSON.stringify({ type: "rtc_offer", sdp: pc.localDescription }));
    } catch (_) {
      closeRtc();
    }
  }

  async function handleRtcOffer(msg) {
    if (state.viewMode !== "desktop" || !msg.sdp) {
      return;
    }
    const pc = createRtcPeerConnection();
    if (!pc) return;
    pc.ontrack = (event) => {
      const stream = event.streams && event.streams[0];
      if (!stream) return;
      state.remoteStream = stream;
      state.rtcConnected = true;
      const remoteVideo = els["desktop-remote-video"];
      if (remoteVideo) {
        remoteVideo.playsInline = true;
        remoteVideo.muted = true;
        remoteVideo.srcObject = stream;
        remoteVideo.play().catch(() => {});
      }
      els["desktop-frame-meta"].textContent = "WebRTC live (sensor)";
      syncDesktopMonitorLayout();
    };
    try {
      await pc.setRemoteDescription(new RTCSessionDescription(msg.sdp));
      const answer = await pc.createAnswer();
      await pc.setLocalDescription(answer);
      if (state.ws && state.ws.readyState === WebSocket.OPEN) {
        state.ws.send(JSON.stringify({ type: "rtc_answer", sdp: pc.localDescription }));
      }
    } catch (_) {
      closeRtc();
    }
  }

  async function handleRtcAnswer(msg) {
    if (state.viewMode !== "sensor" || !state.rtcPc || !msg.sdp) {
      return;
    }
    try {
      await state.rtcPc.setRemoteDescription(new RTCSessionDescription(msg.sdp));
    } catch (_) {
      // Ignore stale answer
    }
  }

  async function handleRtcIce(msg) {
    if (!state.rtcPc || !msg.candidate) {
      return;
    }
    try {
      await state.rtcPc.addIceCandidate(new RTCIceCandidate(msg.candidate));
    } catch (_) {
      // Ignore late ICE candidate
    }
  }

  async function handleNativeSnapFile(file) {
    if (!file) {
      return;
    }
    try {
      const b64 = await window.ParallaxMedia.captureAndDownscaleFromFile(file, 640, 480, 0.65);
      state.latestFrameB64 = b64;
      state.latestFrameSource = state.viewMode;

      els["sensor-camera-fallback"].classList.add("hidden");
      els["sensor-video"].classList.add("hidden");
      els["sensor-snap-preview"].src = toImageSrc(b64);
      els["sensor-snap-preview"].classList.remove("hidden");
      els["sensor-frame-meta"].textContent = `Native snap ready (${new Date().toLocaleTimeString()})`;

      if (state.ws && state.ws.readyState === WebSocket.OPEN) {
        state.ws.send(JSON.stringify({ type: "frame", frame_b64: b64 }));
      }
      showToast("Snapshot captured and synced.", "success");
    } catch (err) {
      showToast(err.message || "Failed to process captured photo.", "error");
    }
  }

  // ---------------------------------------------------------------------------
  // View Mode Switching & URL Deep-Linking
  // ---------------------------------------------------------------------------

  function syncUrlParams() {
    const url = new URL(window.location.href);
    url.searchParams.set("project", state.projectId);
    url.searchParams.set("mode", state.viewMode);
    window.history.replaceState({}, "", url.toString());
  }

  function applyViewMode(autoStartSensorCam = true) {
    const isSensor = state.viewMode === "sensor";

    els["sensor-view"].classList.toggle("hidden", !isSensor);
    els["sensor-view"].classList.toggle("flex", isSensor);

    els["desktop-view"].classList.toggle("hidden", isSensor);
    els["desktop-view"].classList.toggle("grid", !isSensor);

    els["desktop-header-actions"].classList.toggle("hidden", isSensor);
    els["desktop-header-actions"].classList.toggle("flex", !isSensor);

    els["mode-toggle-btn"].textContent = isSensor ? "Desktop View" : "Sensor View";

    if (state.cameraStream) {
      attachStreamToActiveVideo();
      if (state.liveSyncEnabled) {
        startLiveSyncLoop();
      }
    } else if (isSensor && autoStartSensorCam) {
      startActiveCamera();
    } else if (!isSensor) {
      els["desktop-webcam-btn"].textContent = "Use Local Webcam";
      els["desktop-local-badge"].classList.add("hidden");
    }
  }

  function toggleViewMode() {
    state.viewMode = state.viewMode === "sensor" ? "desktop" : "sensor";
    syncUrlParams();
    applyViewMode(true);

    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify({ type: "set_role", role: state.viewMode }));
      if (state.viewMode === "sensor") {
        sendSensorOrientation();
      }
    }
  }

  // ---------------------------------------------------------------------------
  // WebSocket Client & Reconnect
  // ---------------------------------------------------------------------------

  function sendWsMessage(payload) {
    if (!state.ws || state.ws.readyState !== WebSocket.OPEN) {
      showToast("WebSocket is not connected yet. Reconnecting...", "warning");
      return false;
    }
    state.ws.send(JSON.stringify(payload));
    return true;
  }

  function connectWebSocket(projectId) {
    state.wsConnectionSeq += 1;
    const seq = state.wsConnectionSeq;

    if (state.reconnectTimer !== null) {
      clearTimeout(state.reconnectTimer);
      state.reconnectTimer = null;
    }

    if (state.ws) {
      try {
        state.ws.close(1000, "Switching connection");
      } catch (_) {
        // Ignore close error
      }
      state.ws = null;
    }

    const wsProto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${wsProto}//${window.location.host}/ws/${encodeURIComponent(projectId)}?role=${encodeURIComponent(state.viewMode)}`;
    const ws = new WebSocket(wsUrl);
    ws.binaryType = "blob";
    state.ws = ws;

    ws.onopen = () => {
      if (seq !== state.wsConnectionSeq) {
        return;
      }
      state.reconnectDelayMs = 1000;
      els["ws-reconnect-pill"].classList.add("hidden");
      els["ws-reconnect-pill"].classList.remove("inline-flex");

      if (state.viewMode === "desktop") {
        ws.send(JSON.stringify({ type: "rtc_request" }));
      } else if (state.viewMode === "sensor") {
        sendSensorOrientation();
        if (state.cameraStream) {
          startSensorRtcOffer();
        }
      }

      if (state.pendingResumeProjectId === projectId) {
        state.pendingResumeProjectId = null;
        ws.send(JSON.stringify({ type: "resume_briefing" }));
      }
    };

    ws.onmessage = (event) => {
      if (seq !== state.wsConnectionSeq) {
        return;
      }
      if (event.data instanceof Blob) {
        showDesktopFrameBlob(event.data);
        return;
      }
      let msg;
      try {
        msg = JSON.parse(event.data);
      } catch (_) {
        return;
      }
      handleServerMessage(msg);
    };

    ws.onclose = (event) => {
      if (seq !== state.wsConnectionSeq) {
        return;
      }
      state.ws = null;

      if (event.code === 1008) {
        showToast(event.reason || "Project not found.", "error");
        return;
      }

      els["ws-reconnect-pill"].classList.remove("hidden");
      els["ws-reconnect-pill"].classList.add("inline-flex");

      const delay = state.reconnectDelayMs;
      state.reconnectDelayMs = Math.min(8000, state.reconnectDelayMs * 2);
      state.reconnectTimer = setTimeout(() => {
        if (seq === state.wsConnectionSeq) {
          connectWebSocket(state.projectId);
        }
      }, delay);
    };

    ws.onerror = () => {
      // Handled via onclose reconnect flow
    };
  }

  function handleServerMessage(msg) {
    switch (msg.type) {
      case "presence": {
        const prevSensors = Number(state.presence.sensors || 0);
        const prevDesktops = Number(state.presence.desktops || 0);
        state.presence = {
          sensors: Number(msg.sensors || 0),
          desktops: Number(msg.desktops || 0),
        };
        renderPresence();
        if (state.presence.sensors === 0 && state.rtcConnected) {
          closeRtc();
        }
        if (
          state.viewMode === "sensor" &&
          state.cameraStream &&
          state.presence.desktops > prevDesktops
        ) {
          startSensorRtcOffer();
        }
        if (
          state.viewMode === "desktop" &&
          state.presence.sensors > prevSensors &&
          !state.rtcConnected &&
          state.ws &&
          state.ws.readyState === WebSocket.OPEN
        ) {
          state.ws.send(JSON.stringify({ type: "rtc_request" }));
        }
        break;
      }

      case "rtc_request":
        if (state.viewMode === "sensor" && state.cameraStream) {
          startSensorRtcOffer();
        }
        break;

      case "rtc_offer":
        handleRtcOffer(msg);
        break;

      case "rtc_answer":
        handleRtcAnswer(msg);
        break;

      case "rtc_ice":
        handleRtcIce(msg);
        break;

      case "frame_sync":
        showDesktopFrameImage(msg.frame_b64, msg.source || "sensor");
        break;

      case "sensor_orientation":
        state.sensorOrientation = {
          orientation: msg.orientation === "portrait" ? "portrait" : "landscape",
          angle: Number(msg.angle || 0),
          width: Number(msg.width || 0),
          height: Number(msg.height || 0),
        };
        syncDesktopMonitorLayout();
        break;

      case "status":
        if (state.listeningResetTimer) {
          clearTimeout(state.listeningResetTimer);
          state.listeningResetTimer = null;
        }
        state.statusState = msg.state || "idle";
        if (state.statusState === "thinking") {
          state.streamingReplyText = "";
          window.ParallaxMedia.stopSpeaking();
        } else if (state.statusState === "listening") {
          state.listeningResetTimer = setTimeout(() => {
            if (state.statusState === "listening") {
              state.statusState = "idle";
              renderStatus();
            }
          }, 4000);
        }
        renderStatus();
        break;

      case "interrupted":
        window.ParallaxMedia.stopSpeaking();
        state.streamingReplyText = "";
        state.statusState = "listening";
        renderTranscript();
        renderStatus();
        break;

      case "btw_noted":
        state.transcript.push({
          user_text: msg.user_text || "btw",
          text: "",
          source_role: "system",
          isBtw: true,
        });
        renderTranscript();
        break;

      case "generated_image":
        state.transcript.push({
          user_text: "",
          text: "",
          source_role: "system",
          generatedImage: {
            url: msg.url,
            title: msg.title || "Visual Guide",
            prompt: msg.prompt || "",
            generator: msg.generator || "svg-guide",
            pinned: false,
          },
        });
        renderTranscript();
        if (els["sensor-latest-snapshot-card"] && els["sensor-snapshot-img"] && msg.url) {
          els["sensor-snapshot-img"].src = msg.url;
          if (els["sensor-snapshot-label"]) {
            els["sensor-snapshot-label"].textContent = msg.title || "Visual Guide";
          }
          els["sensor-latest-snapshot-card"].classList.remove("hidden");
          els["sensor-latest-snapshot-card"].open = true;
        }
        break;

      case "reply_chunk": {
        const chunkText = (msg.text || "").trim();
        if (chunkText) {
          state.streamingReplyText = state.streamingReplyText
            ? `${state.streamingReplyText} ${chunkText}`
            : chunkText;
          state.latestReply = state.streamingReplyText;
          renderTranscript();
          if (!state.isVadSpeaking && !state.isRecording) {
            window.ParallaxMedia.speakChunk(chunkText, state.ttsEnabled);
          }
          renderStatus();
        }
        break;
      }

      case "reply":
        state.streamingReplyText = "";
        state.transcript.push({
          user_text: msg.user_text || "",
          text: msg.text || "",
          source_role: msg.source_role || "desktop",
        });
        state.latestReply = msg.text || "";
        renderTranscript();
        if (msg.text && !msg.streamed && msg.speak !== false && !state.isVadSpeaking && !state.isRecording) {
          window.ParallaxMedia.speakText(msg.text, state.ttsEnabled);
        }
        renderStatus();
        break;

      case "settings_updated":
        applyAgentSettingsUpdate(msg.backend || {}, msg.client || {});
        break;

      case "pty_started":
        state.ptyRunning = true;
        state.ptyActiveId = msg.id;
        state.terminalEntries.push({
          id: msg.id,
          command: msg.command,
          running: true,
          ok: true,
          output: "",
        });
        renderTerminal();
        if (els["terminal-cmd-input"]) {
          els["terminal-cmd-input"].focus();
        }
        break;

      case "pty_output": {
        let entry = state.terminalEntries.find((e) => e.id === msg.id && e.running);
        if (!entry) {
          entry = {
            id: msg.id,
            command: "(running)",
            running: true,
            ok: true,
            output: "",
          };
          state.terminalEntries.push(entry);
        }
        entry.output += msg.chunk || "";
        if (msg.is_password_prompt) {
          focusTerminalForPassword();
        }
        renderTerminal();
        break;
      }

      case "pty_exit": {
        state.ptyRunning = false;
        state.ptyActiveId = null;
        clearTerminalPasswordFocus();
        const entry = state.terminalEntries.find((e) => e.id === msg.id);
        if (entry) {
          entry.running = false;
          entry.ok = Boolean(msg.ok);
          entry.returncode = msg.returncode;
          if (msg.output) entry.output = msg.output;
        }
        renderTerminal();
        break;
      }

      case "tool_event":
        state.terminalEntries.push({
          command: msg.command,
          running: false,
          ok: Boolean(msg.ok),
          returncode: msg.returncode ?? (msg.ok ? 0 : 1),
          output: msg.output || "",
        });
        renderTerminal();
        break;

      case "command_approval":
        state.pendingApprovals.push({
          id: msg.id,
          command: msg.command,
          reason: msg.reason,
          needsSudo: Boolean(msg.needs_sudo),
          terminalTarget: msg.terminal_target || "web",
        });
        renderTerminal();
        showToast(
          msg.terminal_target === "system"
            ? `Press [Y/N] to open in system terminal: ${msg.command}`
            : `Press [Y/N] to approve: ${msg.command}`,
          "warning"
        );
        break;

      case "command_result": {
        state.pendingApprovals = state.pendingApprovals.filter((p) => p.id !== msg.id);
        const existing = state.terminalEntries.find((e) => e.id === msg.id);
        if (existing) {
          existing.running = false;
          existing.ok = Boolean(msg.ok);
          existing.returncode = msg.returncode ?? (msg.ok ? 0 : 1);
          if (msg.output) existing.output = msg.output;
        } else {
          state.terminalEntries.push({
            id: msg.id,
            command: msg.command,
            running: false,
            ok: Boolean(msg.ok),
            returncode: msg.returncode ?? (msg.ok ? 0 : 1),
            output: msg.output || "",
          });
        }
        renderTerminal();
        break;
      }

      case "memory_updated":
        applyIncomingMarkdown(msg.markdown, msg.reason || "compiler");
        break;

      case "session_reset":
        applySessionReset(msg.markdown);
        break;

      case "error":
        state.statusState = "idle";
        renderStatus();
        showToast(msg.message || "Backend error occurred.", "error");
        break;

      default:
        break;
    }
  }

  // ---------------------------------------------------------------------------
  // Queries, Audio Recording & TTS
  // ---------------------------------------------------------------------------

  function respondToCommandApproval(cmdId, approved) {
    state.pendingApprovals = state.pendingApprovals.filter((p) => p.id !== cmdId);
    renderTerminal();
    sendWsMessage({
      type: "command_approval_response",
      id: cmdId,
      approved: Boolean(approved),
    });
  }

  function sendTextQuery(inputEl) {
    const text = (inputEl.value || "").trim();
    if (!text) {
      return;
    }
    const { frame_b64, frame_source } = captureFrameForQuery(text);
    const payload = { type: "query", text, frame_source };
    if (frame_b64) {
      payload.frame_b64 = frame_b64;
    }
    if (sendWsMessage(payload)) {
      inputEl.value = "";
    }
  }

  function updateMicUi(recording, interimText = "", fromVad = false) {
    if (fromVad) {
      state.isVadSpeaking = recording;
    } else {
      state.isRecording = recording;
    }

    // Sensor Mic Button
    if (recording) {
      els["sensor-mic-btn"].className =
        "flex-1 rounded-xl border border-[#F43F5E] bg-[#E11D48]/30 hover:bg-[#E11D48]/40 py-3 px-4 text-sm font-bold text-white flex items-center justify-center gap-2 transition";
      els["sensor-mic-dot"].className = "h-2.5 w-2.5 rounded-full bg-[#FB7185] animate-ping";
      els["sensor-mic-label"].textContent = fromVad ? "Hearing Speech..." : "Recording... Tap to Send";

      els["desktop-mic-btn"].className =
        "shrink-0 rounded-lg border border-[#F43F5E] bg-[#E11D48]/30 px-2.5 py-2 text-xs font-semibold text-white animate-pulse";
      els["desktop-mic-btn"].textContent = fromVad ? "Speaking..." : "Stop & Send";
    } else {
      els["sensor-mic-btn"].className =
        "flex-1 rounded-xl border border-[#F43F5E]/50 bg-[#E11D48]/20 hover:bg-[#E11D48]/30 py-3 px-4 text-sm font-bold text-[#FFE4E6] flex items-center justify-center gap-2 transition active:scale-[0.99]";
      els["sensor-mic-dot"].className = "h-2.5 w-2.5 rounded-full bg-[#FB7185]";
      els["sensor-mic-label"].textContent = "Tap to Speak";

      els["desktop-mic-btn"].className =
        "shrink-0 rounded-lg border border-[#3A2536] bg-[#211721] hover:border-[#FB7185]/50 px-2.5 py-2 text-xs font-semibold text-[#FCE7F3] transition";
      els["desktop-mic-btn"].textContent = "Mic";
    }

    const waveLive = Boolean(state.isRecording || state.isVadSpeaking);
    [els["desktop-audio-wave"], els["sensor-audio-wave"]].forEach((w) => {
      if (!w) return;
      w.classList.toggle("is-active", waveLive);
      w.classList.toggle("is-listening", Boolean(state.vadEnabled && !waveLive));
    });

    const showInterim = recording && Boolean(interimText);
    els["sensor-interim-caption"].textContent = interimText;
    els["sensor-interim-caption"].classList.toggle("hidden", !showInterim);
    els["desktop-interim-caption"].textContent = interimText ? `Hearing: "${interimText}"` : "";
    els["desktop-interim-caption"].classList.toggle("hidden", !showInterim);
  }

  function isInstantInterruptPhrase(text) {
    const cleaned = String(text || "")
      .toLowerCase()
      .replace(/[^\w\s]/g, " ")
      .replace(/\s+/g, " ")
      .trim();
    if (!cleaned) return false;
    return /^(?:(?:hey teto|teto|hey parallax|parallax|ok|okay|please)\s+)?(stop|stop talking|stop speaking|stop it|stop that|hold on|hang on|wait|wait a sec|wait a second|pause|never mind|nevermind|be quiet|shut up|abort)$/.test(
      cleaned
    );
  }

  function triggerInterrupt(reason = "manual") {
    if (state.listeningResetTimer) {
      clearTimeout(state.listeningResetTimer);
      state.listeningResetTimer = null;
    }
    window.ParallaxMedia.stopSpeaking();
    state.streamingReplyText = "";
    state.statusState = "listening";
    renderStatus();
    renderTranscript();
    sendWsMessage({ type: "interrupt", reason });
    state.listeningResetTimer = setTimeout(() => {
      if (state.statusState === "listening") {
        state.statusState = "idle";
        renderStatus();
      }
    }, 4000);
  }

  function submitVoiceClip(clip) {
    if (!clip) {
      return;
    }
    const { frame_b64, frame_source } = captureFrameForQuery();
    if (clip.audio_b64) {
      const payload = {
        type: "audio_query",
        audio_b64: clip.audio_b64,
        mime_type: clip.mime_type,
        frame_source,
        vad: Boolean(clip.fromVad),
        during_tts: Boolean(clip.duringTts),
      };
      if (frame_b64) {
        payload.frame_b64 = frame_b64;
      }
      sendWsMessage(payload);
      return;
    }
    const transcript = (clip.transcript || "").trim();
    if (transcript) {
      const payload = { type: "query", text: transcript, frame_source };
      if (frame_b64) {
        payload.frame_b64 = frame_b64;
      }
      sendWsMessage(payload);
    }
  }

  async function toggleAudioRecording() {
    if (state.vadEnabled) {
      await toggleVad();
    }
    if (!state.recorder) {
      state.recorder = new window.ParallaxMedia.AudioRecorder({
        onInterimText: (text) => {
          if (state.isRecording) {
            updateMicUi(true, text);
          }
        },
      });
    }

    if (!state.isRecording) {
      try {
        await state.recorder.start();
        updateMicUi(true, "");
      } catch (err) {
        updateMicUi(false, "");
        showToast(err.message || "Microphone permission denied or unavailable.", "error");
      }
      return;
    }

    try {
      const clip = await state.recorder.stop();
      updateMicUi(false, "");
      submitVoiceClip(clip);
    } catch (err) {
      updateMicUi(false, "");
      showToast(err.message || "Failed to send audio query.", "error");
    }
  }

  function updateVadUi() {
    const label = state.vadEnabled ? "Auto Mic: ON" : "Auto Mic: OFF";
    if (els["sensor-vad-btn"]) {
      els["sensor-vad-btn"].textContent = label;
      els["sensor-vad-btn"].className =
        "shrink-0 rounded-xl border py-3 px-3 text-xs font-semibold transition " +
        (state.vadEnabled
          ? "border-emerald-500/60 bg-emerald-500/20 text-emerald-200"
          : "border-[#3A2536] bg-[#1A131A] hover:border-[#FB7185]/45 text-[#E2C9D6]");
    }
    if (els["desktop-vad-btn"]) {
      els["desktop-vad-btn"].textContent = label;
      els["desktop-vad-btn"].className =
        "shrink-0 rounded-lg border px-2.5 py-2 text-xs font-semibold transition " +
        (state.vadEnabled
          ? "border-emerald-500/60 bg-emerald-500/20 text-emerald-200"
          : "border-[#3A2536] bg-[#211721] hover:border-[#FB7185]/50 text-[#E2C9D6]");
    }
    const waveLive = Boolean(state.isRecording || state.isVadSpeaking);
    [els["desktop-audio-wave"], els["sensor-audio-wave"]].forEach((w) => {
      if (!w) return;
      w.classList.toggle("is-active", waveLive);
      w.classList.toggle("is-listening", Boolean(state.vadEnabled && !waveLive));
    });
  }

  async function toggleVad() {
    if (state.vadEnabled) {
      state.vadEnabled = false;
      if (state.vad) {
        state.vad.stop();
      }
      updateMicUi(false, "");
      updateVadUi();
      return;
    }

    if (state.isRecording && state.recorder) {
      state.recorder.cancel();
      updateMicUi(false, "");
    }

    if (!state.vad) {
      state.vad = new window.ParallaxMedia.VoiceActivityDetector({
        shouldPause: () => state.isRecording,
        isAgentSpeaking: () => window.ParallaxMedia.isSpeaking(),
        bargeInMode: state.prefs.vadBargeInMode || "safe",
        onStateChange: (vadState, rms = 0) => {
          if (!state.vadEnabled || state.isRecording || state.isVadSpeaking) return;
          const pct = Math.min(100, Math.round(rms * 1500));
          const caption =
            vadState === "calibrating"
              ? "Auto Mic: Calibrating room noise..."
              : vadState === "paused"
              ? "Auto Mic: Paused during manual recording"
              : vadState === "paused_tts"
              ? "Auto Mic: Paused while TetoHelps speaks"
              : vadState === "barge_in_listening" || state.statusState === "thinking"
              ? "Auto Mic: Echo-safe active (say 'stop' or 'btw')"
              : `Auto Mic: Listening (level ${pct}%)`;
          els["sensor-interim-caption"].textContent = caption;
          els["sensor-interim-caption"].classList.remove("hidden");
          els["desktop-interim-caption"].textContent = caption;
          els["desktop-interim-caption"].classList.remove("hidden");
        },
        onSpeechStart: () => {
          state.vadInterruptedUtterance = false;
          updateMicUi(true, "Listening to speech...", true);
        },
        onInterimText: (text) => {
          if (!state.vadEnabled) return;
          if (
            (state.statusState === "thinking" || window.ParallaxMedia.isSpeaking()) &&
            !state.vadInterruptedUtterance &&
            isInstantInterruptPhrase(text)
          ) {
            state.vadInterruptedUtterance = true;
            triggerInterrupt("voice_barge_in");
          }
          if (state.isVadSpeaking) {
            updateMicUi(true, text, true);
          }
        },
        onSpeechEnd: (clip) => {
          updateMicUi(false, "", true);
          if (clip) submitVoiceClip(clip);
        },
        onError: (err) => {
          showToast(err.message || "Auto speech detection error.", "error");
        },
      });
    }

    try {
      state.vad.setSensitivity(state.prefs.vadSensitivity);
      if (typeof state.vad.setBargeInMode === "function") {
        state.vad.setBargeInMode(state.prefs.vadBargeInMode || "safe");
      }
      await state.vad.start();
      state.vadEnabled = true;
      updateVadUi();
      if (els["pref-vad-enabled"]) els["pref-vad-enabled"].checked = true;
      showToast("Hands-free speech detection enabled.", "success");
    } catch (err) {
      state.vadEnabled = false;
      updateVadUi();
      if (els["pref-vad-enabled"]) els["pref-vad-enabled"].checked = false;
      showToast(err.message || "Microphone permission denied.", "error");
    }
  }

  function updateTtsUi() {
    const label = state.ttsEnabled ? "TTS: ON" : "TTS: OFF";
    els["sensor-tts-btn"].textContent = label;
    els["desktop-tts-btn"].textContent = label;

    const activeCls = "border-[#F43F5E]/45 bg-[#E11D48]/18 text-[#FDA4AF]";
    const offCls = "border-[#3A2536] bg-[#1A131A] text-[#8D6E84]";

    els["sensor-tts-btn"].className =
      "shrink-0 rounded-xl border py-3 px-3.5 text-xs font-semibold transition " +
      (state.ttsEnabled ? activeCls : offCls);
    els["desktop-tts-btn"].className =
      "shrink-0 rounded-lg border px-2.5 py-2 text-xs font-semibold transition " +
      (state.ttsEnabled ? activeCls : offCls);
  }

  function toggleTts() {
    state.ttsEnabled = !state.ttsEnabled;
    if (!state.ttsEnabled && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch (_) {
        // Ignore
      }
    }
    updateTtsUi();
    if (els["pref-tts-enabled"]) els["pref-tts-enabled"].checked = state.ttsEnabled;
  }

  // ---------------------------------------------------------------------------
  // Settings Modal, Appearance & Backend Preferences
  // ---------------------------------------------------------------------------

  const PREFS_STORAGE_KEY = "tetohelps_ui_prefs_v1";
  const LEGACY_PREFS_STORAGE_KEY = "parallax_ui_prefs_v1";

  function loadLocalPrefs() {
    try {
      const raw = localStorage.getItem(PREFS_STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === "object") {
          Object.assign(state.prefs, parsed);
          if (state.prefs.ttsVoicePreset === "teto") {
            state.prefs.ttsVoicePreset = "natural";
          }
        }
        return;
      }
      const legacy = localStorage.getItem(LEGACY_PREFS_STORAGE_KEY);
      if (legacy) {
        const parsed = JSON.parse(legacy);
        if (parsed && typeof parsed === "object") {
          Object.assign(state.prefs, parsed);
          state.prefs.accent = "rose";
        }
      }
    } catch (_) {}
  }

  function saveLocalPrefs() {
    try {
      localStorage.setItem(PREFS_STORAGE_KEY, JSON.stringify(state.prefs));
    } catch (_) {}
  }

  function applyTerminalHeightMode(expanded) {
    state.terminalExpanded = Boolean(expanded);
    state.prefs.terminalExpanded = state.terminalExpanded;
    const pane = els["desktop-terminal-pane"];
    if (pane) {
      pane.className = state.terminalExpanded
        ? "h-[58%] min-h-[250px] shrink-0 teto-panel rounded-xl flex flex-col overflow-hidden transition-all duration-200"
        : "h-[36%] min-h-[185px] shrink-0 teto-panel rounded-xl flex flex-col overflow-hidden transition-all duration-200";
    }
    if (els["terminal-toggle-btn"]) {
      els["terminal-toggle-btn"].textContent = state.terminalExpanded ? "Normal" : "Expand";
    }
    if (els["pref-terminal-expanded"]) {
      els["pref-terminal-expanded"].checked = state.terminalExpanded;
    }
  }

  function applyAppearanceSettings() {
    document.body.dataset.accent = state.prefs.accent || "rose";
    document.body.classList.toggle("density-compact", state.prefs.density === "compact");

    document.querySelectorAll("[data-accent-choice]").forEach((btn) => {
      const chosen = btn.getAttribute("data-accent-choice") === state.prefs.accent;
      btn.className = chosen
        ? "rounded-lg border border-[#F43F5E]/65 bg-[#E11D48]/20 px-3 py-2 text-xs font-semibold text-[#FDA4AF] flex items-center justify-center gap-2"
        : "rounded-lg border border-[#3A2536] bg-[#120D12] px-3 py-2 text-xs font-semibold text-[#B99AB0] hover:text-white flex items-center justify-center gap-2";
    });
    document.querySelectorAll("[data-density-choice]").forEach((btn) => {
      const chosen = btn.getAttribute("data-density-choice") === state.prefs.density;
      btn.className = chosen
        ? "rounded-lg border border-[#F43F5E]/65 bg-[#E11D48]/20 px-3 py-2 text-xs font-semibold text-[#FDA4AF]"
        : "rounded-lg border border-[#3A2536] bg-[#120D12] px-3 py-2 text-xs font-semibold text-[#B99AB0] hover:text-white";
    });
  }

  function populateVoiceChoices() {
    const sel = els["pref-tts-voice-uri"];
    if (!sel || typeof window.ParallaxMedia.getAvailableVoices !== "function") return;
    const voices = window.ParallaxMedia.getAvailableVoices();
    const prev = state.prefs.ttsVoiceUri || "";
    sel.innerHTML = '<option value="">Auto (Best Match for Profile)</option>';
    voices.forEach((v) => {
      const opt = document.createElement("option");
      opt.value = v.voiceURI || v.name;
      opt.textContent = `${v.name} (${v.lang || "?"})`;
      sel.appendChild(opt);
    });
    sel.value = prev;
  }

  function applyVoicePrefs() {
    const rate = window.ParallaxMedia.setTtsRate(state.prefs.ttsRate);
    if (typeof window.ParallaxMedia.setTtsVoicePreset === "function") {
      window.ParallaxMedia.setTtsVoicePreset(state.prefs.ttsVoicePreset || "natural");
    }
    if (typeof window.ParallaxMedia.setTtsVoiceUri === "function") {
      window.ParallaxMedia.setTtsVoiceUri(state.prefs.ttsVoiceUri || "");
    }
    if (els["pref-tts-rate"]) els["pref-tts-rate"].value = String(rate);
    if (els["pref-tts-rate-label"]) els["pref-tts-rate-label"].textContent = `${rate.toFixed(2)}x`;
    if (els["pref-tts-voice-preset"]) els["pref-tts-voice-preset"].value = state.prefs.ttsVoicePreset || "natural";
    populateVoiceChoices();
    if (els["pref-tts-enabled"]) els["pref-tts-enabled"].checked = state.ttsEnabled;
    if (els["pref-vad-enabled"]) els["pref-vad-enabled"].checked = state.vadEnabled;
    if (els["pref-vad-sensitivity"]) {
      els["pref-vad-sensitivity"].value = state.prefs.vadSensitivity || "balanced";
    }
    if (els["pref-vad-barge-mode"]) {
      els["pref-vad-barge-mode"].value = state.prefs.vadBargeInMode || "safe";
    }
    if (state.vad && typeof state.vad.setSensitivity === "function") {
      state.vad.setSensitivity(state.prefs.vadSensitivity || "balanced");
    }
    if (state.vad && typeof state.vad.setBargeInMode === "function") {
      state.vad.setBargeInMode(state.prefs.vadBargeInMode || "safe");
    }
  }

  async function clearProjectWarnings() {
    try {
      await apiRequest(`/api/projects/${encodeURIComponent(state.projectId)}/clear-warnings`, {
        method: "POST",
      });
      showToast("Warnings & Quirks cleared.", "success");
    } catch (err) {
      showToast(`Failed to clear warnings: ${err.message}`, "error");
    }
  }

  function applyAgentSettingsUpdate(backendUpdates, clientUpdates) {
    if (backendUpdates && typeof backendUpdates === "object") {
      if ("auto_approve_commands" in backendUpdates) {
        state.prefs.autoApproveCommands = Boolean(backendUpdates.auto_approve_commands);
      }
      if ("confirm_destructive_commands" in backendUpdates) {
        state.prefs.confirmDestructiveCommands = Boolean(backendUpdates.confirm_destructive_commands);
      }
      if ("auto_screen_snip" in backendUpdates) {
        state.prefs.autoScreenSnip = Boolean(backendUpdates.auto_screen_snip);
      }
      syncPermissionPrefInputs();
    }
    if (clientUpdates && typeof clientUpdates === "object") {
      if ("tts_enabled" in clientUpdates && Boolean(clientUpdates.tts_enabled) !== state.ttsEnabled) {
        toggleTts();
      }
      if ("tts_rate" in clientUpdates) {
        state.prefs.ttsRate = Number(clientUpdates.tts_rate) || 1.05;
      }
      if ("tts_voice_preset" in clientUpdates) {
        state.prefs.ttsVoicePreset = clientUpdates.tts_voice_preset;
      }
      if ("vad_sensitivity" in clientUpdates) {
        state.prefs.vadSensitivity = clientUpdates.vad_sensitivity;
      }
      if ("vad_barge_in_mode" in clientUpdates) {
        state.prefs.vadBargeInMode = clientUpdates.vad_barge_in_mode;
      }
      if ("vad_enabled" in clientUpdates && Boolean(clientUpdates.vad_enabled) !== state.vadEnabled) {
        toggleVad();
      }
      if ("accent" in clientUpdates) {
        state.prefs.accent = clientUpdates.accent;
      }
      if ("density" in clientUpdates) {
        state.prefs.density = clientUpdates.density;
      }
      if ("terminal_expanded" in clientUpdates) {
        applyTerminalHeightMode(Boolean(clientUpdates.terminal_expanded));
      }
      applyAppearanceSettings();
      applyVoicePrefs();
      saveLocalPrefs();
    }
    showToast("Settings updated by assistant.", "info");
  }

  function syncPermissionPrefInputs() {
    if (els["pref-auto-approve"]) {
      els["pref-auto-approve"].checked = Boolean(state.prefs.autoApproveCommands);
    }
    if (els["pref-confirm-destructive"]) {
      els["pref-confirm-destructive"].checked = Boolean(state.prefs.confirmDestructiveCommands);
    }
    if (els["pref-auto-snip"]) {
      els["pref-auto-snip"].checked = Boolean(state.prefs.autoScreenSnip);
    }
  }

  async function saveBackendPreferences(partial) {
    try {
      const updated = await apiRequest("/api/settings/preferences", {
        method: "POST",
        body: { ...partial, persist_env: true },
      });
      state.prefs.autoApproveCommands = Boolean(updated.auto_approve_commands);
      state.prefs.confirmDestructiveCommands = Boolean(updated.confirm_destructive_commands);
      state.prefs.autoScreenSnip = Boolean(updated.auto_screen_snip);
      syncPermissionPrefInputs();
      saveLocalPrefs();
      return updated;
    } catch (err) {
      showToast(`Failed to update preferences: ${err.message}`, "error");
      return null;
    }
  }

  function setSettingsTab(tab) {
    state.activeSettingsTab = tab;
    const tabs = ["permissions", "appearance", "voice", "apikeys"];
    tabs.forEach((key) => {
      const btn = els[`settings-tab-${key}`];
      const panel = els[`settings-panel-${key}`];
      if (btn) {
        btn.className =
          key === tab
            ? "px-3 py-2 text-xs font-semibold border-b-2 border-[#F43F5E] text-[#FDA4AF] whitespace-nowrap"
            : "px-3 py-2 text-xs font-semibold border-b-2 border-transparent text-[#B99AB0] hover:text-white whitespace-nowrap";
      }
      if (panel) {
        panel.classList.toggle("hidden", key !== tab);
      }
    });
  }

  async function refreshSettingsDiagnostics() {
    if (!els["settings-diagnostics-summary"]) return;
    try {
      const diag = await apiRequest("/api/diagnostics");
      const sttInfo = diag.stt && diag.stt.available
        ? `${diag.stt.model} (${diag.stt.loaded ? "loaded" : "idle"})`
        : "unavailable";
      els["settings-diagnostics-summary"].textContent =
        `Live: ${diag.live_model} | Reasoning/Memory: ${diag.memory_model} | Whisper STT: ${sttInfo}`;
    } catch (err) {
      els["settings-diagnostics-summary"].textContent = `Diagnostics error: ${err.message}`;
    }
  }

  async function openSettingsModal(initialTab = "permissions") {
    setSettingsTab(initialTab);
    openModal("settings-modal");
    applyAppearanceSettings();
    applyTerminalHeightMode(Boolean(state.prefs.terminalExpanded));
    applyVoicePrefs();
    syncPermissionPrefInputs();
    els["api-key-single"].value = "";
    els["api-key-fg"].value = "";
    els["api-key-bg"].value = "";
    els["api-key-backup"].value = "";
    try {
      const [keyStatus, prefs] = await Promise.all([
        apiRequest("/api/settings/api-keys").catch(() => null),
        apiRequest("/api/settings/preferences").catch(() => null),
      ]);
      if (keyStatus) renderApiKeyStatus(keyStatus);
      if (prefs) {
        state.prefs.autoApproveCommands = Boolean(prefs.auto_approve_commands);
        state.prefs.confirmDestructiveCommands = Boolean(prefs.confirm_destructive_commands);
        state.prefs.autoScreenSnip = Boolean(prefs.auto_screen_snip);
        syncPermissionPrefInputs();
      }
      refreshSettingsDiagnostics();
    } catch (_) {}
  }

  // ---------------------------------------------------------------------------
  // Project Management, Import/Export, Pin, Checkpoint, Reset, QR
  // ---------------------------------------------------------------------------

  function renderProjectDropdown() {
    const select = els["project-select"];
    select.innerHTML = "";
    state.projects.forEach((proj) => {
      const opt = document.createElement("option");
      opt.value = proj.id;
      opt.textContent = `Project: ${proj.title || proj.id}`;
      select.appendChild(opt);
    });
    select.value = state.projectId;
  }

  async function refreshProjects(preferredId = null) {
    const projects = await apiRequest("/api/projects");
    state.projects = Array.isArray(projects) ? projects : [];
    const targetId = preferredId || state.projectId;
    const exists = state.projects.some((p) => p.id === targetId);
    if (exists) {
      state.projectId = targetId;
    } else if (state.projects.length > 0) {
      state.projectId = state.projects[0].id;
    }
    renderProjectDropdown();
  }

  async function switchProject(projectId, options = {}) {
    state.projectId = projectId;
    state.transcript = [];
    state.latestReply = DEFAULT_READY_REPLY;
    state.statusState = "idle";
    state.pendingRemoteMarkdown = null;
    els["dirty-conflict-banner"].classList.add("hidden");
    clearFrameDisplays();
    renderStatus();
    renderTranscript();
    renderProjectDropdown();
    syncUrlParams();

    if (options.resumeBriefing) {
      state.pendingResumeProjectId = projectId;
    }

    try {
      const detail = await apiRequest(`/api/projects/${encodeURIComponent(projectId)}`);
      state.markdown = detail.markdown || "";
      if (state.activeMemoryTab === "edit") {
        els["markdown-editor"].value = state.markdown;
        updateEditorDirtyStatus();
      }
      renderMarkdownViews();
    } catch (err) {
      showToast(`Failed to load project: ${err.message}`, "error");
    }

    connectWebSocket(projectId);
  }

  async function importMarkdownFile(file) {
    if (!file) {
      return;
    }
    const lowerName = file.name.toLowerCase();
    if (!lowerName.endsWith(".md") && !lowerName.endsWith(".markdown")) {
      showToast("Please select a .md or .markdown file.", "warning");
      return;
    }
    try {
      const content = await file.text();
      if (!content.trim()) {
        showToast("Imported Markdown file is empty.", "warning");
        return;
      }
      const created = await apiRequest("/api/projects/import", {
        method: "POST",
        body: { filename: file.name, content },
      });
      await refreshProjects(created.id);
      await switchProject(created.id, { resumeBriefing: true });
      showToast(`Imported "${created.title || created.id}" — generating briefing...`, "success");
    } catch (err) {
      showToast(`Import failed: ${err.message}`, "error");
    }
  }

  function exportMarkdownFile() {
    const content = state.markdown || "";
    const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${state.projectId}.md`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function pinFrameRest(label) {
    const { frame_b64: frameB64 } = captureFrameForQuery();
    try {
      const res = await apiRequest(
        `/api/projects/${encodeURIComponent(state.projectId)}/pin-frame`,
        {
          method: "POST",
          body: {
            frame_b64: frameB64 || null,
            label: (label || "").trim() || "Workspace snapshot",
          },
        }
      );
      if (res && res.markdown) {
        applyIncomingMarkdown(res.markdown, "pin_frame");
      }
      showToast("Snapshot pinned to project memory.", "success");
    } catch (err) {
      showToast(err.message || "Failed to pin frame.", "error");
    }
  }

  function pinSensorFrame() {
    const frameB64 = captureCurrentFrame();
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(
        JSON.stringify({
          type: "pin_frame",
          frame_b64: frameB64 || undefined,
          label: "Sensor snapshot",
        })
      );
      showToast("Pinning sensor snapshot...", "info");
    } else {
      pinFrameRest("Sensor snapshot");
    }
  }

  async function saveCheckpoint() {
    try {
      const res = await apiRequest(
        `/api/projects/${encodeURIComponent(state.projectId)}/checkpoint`,
        { method: "POST" }
      );
      if (res && res.markdown) {
        applyIncomingMarkdown(res.markdown, res.updated ? "compiler" : "init");
      }
      showToast(
        res && res.updated ? "Checkpoint compiled to project memory." : "No new turns to compile.",
        res && res.updated ? "success" : "info"
      );
    } catch (err) {
      showToast(`Checkpoint failed: ${err.message}`, "error");
    }
  }

  function applySessionReset(markdown) {
    state.transcript = [];
    state.latestReply = DEFAULT_READY_REPLY;
    state.statusState = "idle";
    clearFrameDisplays();
    renderStatus();
    renderTranscript();
    if (markdown !== undefined) {
      applyIncomingMarkdown(markdown, "init");
    }
    showToast("Session cleared — project memory preserved", "info");
  }

  async function resetSession() {
    closeModal("reset-modal");
    try {
      const res = await apiRequest(`/api/projects/${encodeURIComponent(state.projectId)}/reset`, {
        method: "POST",
      });
      if (!state.ws || state.ws.readyState !== WebSocket.OPEN) {
        applySessionReset(res && res.markdown);
      }
    } catch (err) {
      showToast(`Reset failed: ${err.message}`, "error");
    }
  }

  function renderEnvPill(mode) {
    const modeLabel = String(mode || "dev").toUpperCase();
    els["env-pill"].textContent = modeLabel;
    els["env-pill"].className =
      modeLabel === "LIVE"
        ? "px-2 py-0.5 rounded-full font-mono text-[10px] font-semibold uppercase tracking-wider border border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
        : "px-2 py-0.5 rounded-full font-mono text-[10px] font-semibold uppercase tracking-wider border border-[#3A2536] bg-[#211721] text-[#FDA4AF]";
  }

  function renderApiKeyStatus(status) {
    if (!status) {
      return;
    }
    renderEnvPill(status.mode);
    const btn = els["open-api-keys-btn"];
    if (status.fg_configured) {
      btn.textContent = "API Keys: Ready";
      btn.className =
        "rounded-lg border border-[#F43F5E]/45 bg-[#E11D48]/18 hover:bg-[#E11D48]/28 px-2.5 py-1.5 text-xs sm:text-sm font-medium text-[#FDA4AF] transition";
    } else {
      btn.textContent = "API Keys: Not Set";
      btn.className =
        "rounded-lg border border-amber-500/40 bg-amber-500/10 hover:bg-amber-500/20 px-2.5 py-1.5 text-xs sm:text-sm font-medium text-amber-300 transition";
    }

    els["api-keys-mode"].value = status.mode === "live" ? "live" : "dev";
    els["api-keys-status-summary"].textContent =
      `Mode: ${status.mode} | Foreground: ${status.fg_configured ? "Set" : "Missing"} | Background: ${status.bg_configured ? "Set" : "Missing"} | Failover: ${status.failover_enabled ? "Enabled" : "Off"}`;
  }

  async function openApiKeysModal() {
    await openSettingsModal("apikeys");
  }

  async function openQrPairingModal() {
    openModal("qr-modal");
    const container = els["qr-code-container"];
    container.innerHTML = "Loading LAN info...";
    els["qr-url-text"].value = "";

    try {
      const info = await apiRequest("/api/network-info");
      const baseUrl = (info.base_url || `${info.scheme}://${info.lan_ip}:${info.port}`).replace(/\/+$/, "");
      const pairingUrl = `${baseUrl}/?project=${encodeURIComponent(state.projectId)}&mode=sensor`;
      els["qr-url-text"].value = pairingUrl;
      container.innerHTML = "";

      if (typeof QRCode !== "undefined") {
        new QRCode(container, {
          text: pairingUrl,
          width: 220,
          height: 220,
          colorDark: "#020617",
          colorLight: "#ffffff",
        });
      } else {
        container.textContent = "QRCode library unavailable.";
      }
    } catch (err) {
      container.textContent = `Error: ${err.message}`;
    }
  }

  // ---------------------------------------------------------------------------
  // Event Wiring
  // ---------------------------------------------------------------------------

  function bindEvents() {
    // Modal close buttons + backdrop click + Escape
    document.querySelectorAll("[data-close-modal]").forEach((btn) => {
      btn.addEventListener("click", () => closeModal(btn.getAttribute("data-close-modal")));
    });
    ["qr-modal", "new-project-modal", "pin-frame-modal", "gen-image-modal", "reset-modal", "settings-modal"].forEach((id) => {
      if (els[id]) {
        els[id].addEventListener("click", (e) => {
          if (e.target === els[id]) {
            closeModal(id);
          }
        });
      }
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        const openModals = Array.from(document.querySelectorAll(".fixed:not(.hidden)"));
        if (openModals.length > 0) {
          ["qr-modal", "new-project-modal", "pin-frame-modal", "gen-image-modal", "reset-modal", "settings-modal", "snapshot-lightbox-modal"].forEach(closeModal);
        } else if (state.statusState === "thinking" || window.ParallaxMedia.isSpeaking()) {
          triggerInterrupt("hotkey");
        }
      }
    });

    // Header actions & Settings modal tabs/controls
    els["open-api-keys-btn"].addEventListener("click", () => openSettingsModal("apikeys"));
    if (els["open-settings-btn"]) {
      els["open-settings-btn"].addEventListener("click", () => openSettingsModal("permissions"));
    }
    document.querySelectorAll("[data-settings-tab]").forEach((btn) => {
      btn.addEventListener("click", () => setSettingsTab(btn.getAttribute("data-settings-tab")));
    });
    if (els["refresh-diagnostics-btn"]) {
      els["refresh-diagnostics-btn"].addEventListener("click", refreshSettingsDiagnostics);
    }
    if (els["pref-auto-approve"]) {
      els["pref-auto-approve"].addEventListener("change", async (e) => {
        const checked = Boolean(e.target.checked);
        const res = await saveBackendPreferences({ auto_approve_commands: checked });
        if (res) {
          showToast(
            checked
              ? "Auto-approve enabled: commands run automatically (password still prompted)."
              : "Manual [Y/N] command approvals re-enabled.",
            "info"
          );
        }
      });
    }
    if (els["pref-confirm-destructive"]) {
      els["pref-confirm-destructive"].addEventListener("change", async (e) => {
        await saveBackendPreferences({ confirm_destructive_commands: Boolean(e.target.checked) });
      });
    }
    if (els["pref-auto-snip"]) {
      els["pref-auto-snip"].addEventListener("change", async (e) => {
        await saveBackendPreferences({ auto_screen_snip: Boolean(e.target.checked) });
      });
    }
    document.querySelectorAll("[data-accent-choice]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.prefs.accent = btn.getAttribute("data-accent-choice") || "cyan";
        applyAppearanceSettings();
        saveLocalPrefs();
      });
    });
    document.querySelectorAll("[data-density-choice]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.prefs.density = btn.getAttribute("data-density-choice") || "comfortable";
        applyAppearanceSettings();
        saveLocalPrefs();
      });
    });
    if (els["pref-terminal-expanded"]) {
      els["pref-terminal-expanded"].addEventListener("change", (e) => {
        applyTerminalHeightMode(Boolean(e.target.checked));
        saveLocalPrefs();
      });
    }
    if (els["pref-tts-enabled"]) {
      els["pref-tts-enabled"].addEventListener("change", (e) => {
        if (Boolean(e.target.checked) !== state.ttsEnabled) {
          toggleTts();
        }
      });
    }
    if (els["pref-tts-rate"]) {
      els["pref-tts-rate"].addEventListener("input", (e) => {
        state.prefs.ttsRate = Number(e.target.value) || 1.05;
        applyVoicePrefs();
        saveLocalPrefs();
      });
    }
    if (els["pref-vad-enabled"]) {
      els["pref-vad-enabled"].addEventListener("change", (e) => {
        if (Boolean(e.target.checked) !== state.vadEnabled) {
          toggleVad();
        }
      });
    }
    if (els["pref-vad-sensitivity"]) {
      els["pref-vad-sensitivity"].addEventListener("change", (e) => {
        state.prefs.vadSensitivity = e.target.value || "balanced";
        applyVoicePrefs();
        saveLocalPrefs();
      });
    }
    if (els["pref-vad-barge-mode"]) {
      els["pref-vad-barge-mode"].addEventListener("change", (e) => {
        state.prefs.vadBargeInMode = e.target.value || "safe";
        applyVoicePrefs();
        saveLocalPrefs();
      });
    }
    if (els["pref-tts-voice-preset"]) {
      els["pref-tts-voice-preset"].addEventListener("change", (e) => {
        state.prefs.ttsVoicePreset = e.target.value || "natural";
        applyVoicePrefs();
        saveLocalPrefs();
      });
    }
    if (els["pref-tts-voice-uri"]) {
      els["pref-tts-voice-uri"].addEventListener("change", (e) => {
        state.prefs.ttsVoiceUri = e.target.value || "";
        applyVoicePrefs();
        saveLocalPrefs();
      });
    }
    if (els["sensor-clear-warnings-btn"]) {
      els["sensor-clear-warnings-btn"].addEventListener("click", clearProjectWarnings);
    }

    els["api-keys-form"].addEventListener("submit", async (e) => {
      e.preventDefault();
      const payload = {
        mode: els["api-keys-mode"].value,
        persist_env: Boolean(els["api-keys-persist"].checked),
      };
      const single = els["api-key-single"].value.trim();
      const fg = els["api-key-fg"].value.trim();
      const bg = els["api-key-bg"].value.trim();
      const backup = els["api-key-backup"].value.trim();
      if (single) payload.api_key = single;
      if (fg) payload.fg_key = fg;
      if (bg) payload.bg_key = bg;
      if (backup) payload.backup_key = backup;

      try {
        const status = await apiRequest("/api/settings/api-keys", {
          method: "POST",
          body: payload,
        });
        renderApiKeyStatus(status);
        closeModal("settings-modal");
        showToast("Gemini API keys updated.", "success");
      } catch (err) {
        showToast(`Failed to save API keys: ${err.message}`, "error");
      }
    });
    els["mode-toggle-btn"].addEventListener("click", toggleViewMode);
    els["project-select"].addEventListener("change", (e) => {
      switchProject(e.target.value);
    });
    els["open-qr-btn"].addEventListener("click", openQrPairingModal);
    els["qr-copy-btn"].addEventListener("click", async () => {
      const val = els["qr-url-text"].value;
      if (!val) {
        return;
      }
      try {
        await navigator.clipboard.writeText(val);
        showToast("Pairing URL copied.", "success");
      } catch (_) {
        els["qr-url-text"].select();
        document.execCommand("copy");
        showToast("Pairing URL copied.", "success");
      }
    });

    els["open-new-project-btn"].addEventListener("click", () => {
      els["new-project-name"].value = "";
      els["new-project-template"].value = "hardware";
      openModal("new-project-modal");
      els["new-project-name"].focus();
    });

    els["new-project-form"].addEventListener("submit", async (e) => {
      e.preventDefault();
      const name = els["new-project-name"].value.trim();
      const template = els["new-project-template"].value;
      if (!name) {
        return;
      }
      try {
        const created = await apiRequest("/api/projects", {
          method: "POST",
          body: { name, template },
        });
        closeModal("new-project-modal");
        await refreshProjects(created.id);
        await switchProject(created.id);
        showToast(`Created project "${created.title || created.id}".`, "success");
      } catch (err) {
        showToast(`Could not create project: ${err.message}`, "error");
      }
    });

    els["import-md-btn"].addEventListener("click", () => els["import-md-input"].click());
    els["import-md-input"].addEventListener("change", async (e) => {
      const file = e.target.files && e.target.files[0];
      e.target.value = "";
      await importMarkdownFile(file);
    });

    // Sensor Mode controls
    els["sensor-retry-cam-btn"].addEventListener("click", startActiveCamera);
    els["sensor-flip-cam-btn"].addEventListener("click", () => {
      state.facingMode = state.facingMode === "environment" ? "user" : "environment";
      els["sensor-flip-cam-btn"].textContent =
        state.facingMode === "environment" ? "Cam: Rear" : "Cam: Front";
      startActiveCamera();
    });
    els["sensor-live-sync-btn"].addEventListener("click", () => {
      state.liveSyncEnabled = !state.liveSyncEnabled;
      updateLiveSyncButton();
      if (state.liveSyncEnabled) {
        startLiveSyncLoop();
      } else {
        stopLiveSyncLoop();
      }
    });
    els["sensor-native-snap-input"].addEventListener("change", (e) => {
      const file = e.target.files && e.target.files[0];
      e.target.value = "";
      handleNativeSnapFile(file);
    });
    els["sensor-pin-frame-btn"].addEventListener("click", pinSensorFrame);
    els["sensor-mic-btn"].addEventListener("click", toggleAudioRecording);
    els["sensor-vad-btn"].addEventListener("click", toggleVad);
    els["sensor-tts-btn"].addEventListener("click", toggleTts);
    if (els["sensor-interrupt-btn"]) {
      els["sensor-interrupt-btn"].addEventListener("click", () => triggerInterrupt("button"));
    }
    els["sensor-query-form"].addEventListener("submit", (e) => {
      e.preventDefault();
      sendTextQuery(els["sensor-query-input"]);
    });

    // Desktop Mode controls
    if (els["desktop-video-display"]) {
      els["desktop-video-display"].addEventListener("change", (e) => {
        state.videoDisplayMode = e.target.value || "auto";
        syncDesktopMonitorLayout();
      });
    }
    if (els["desktop-cam-fit-btn"]) {
      els["desktop-cam-fit-btn"].addEventListener("click", () => {
        state.videoFitMode = state.videoFitMode === "contain" ? "cover" : "contain";
        els["desktop-cam-fit-btn"].textContent = state.videoFitMode === "cover" ? "Fill" : "Fit";
        syncDesktopMonitorLayout();
      });
    }
    if (els["desktop-cam-rotate-btn"]) {
      els["desktop-cam-rotate-btn"].addEventListener("click", () => {
        state.videoRotateDeg = (Number(state.videoRotateDeg || 0) + 90) % 360;
        els["desktop-cam-rotate-btn"].textContent = `${state.videoRotateDeg}°`;
        syncDesktopMonitorLayout();
      });
    }
    ["desktop-remote-video", "desktop-local-video", "desktop-screen-video"].forEach((vidId) => {
      if (els[vidId]) {
        els[vidId].addEventListener("loadedmetadata", syncDesktopMonitorLayout);
        els[vidId].addEventListener("resize", syncDesktopMonitorLayout);
      }
    });
    if (els["desktop-feed-img"]) {
      els["desktop-feed-img"].addEventListener("load", syncDesktopMonitorLayout);
    }
    if (els["sensor-video"]) {
      els["sensor-video"].addEventListener("loadedmetadata", sendSensorOrientation);
      els["sensor-video"].addEventListener("resize", sendSensorOrientation);
    }
    if (window.screen && window.screen.orientation && window.screen.orientation.addEventListener) {
      window.screen.orientation.addEventListener("change", sendSensorOrientation);
    }
    window.addEventListener("orientationchange", sendSensorOrientation);
    window.addEventListener("resize", () => {
      if (state.viewMode === "sensor") sendSensorOrientation();
    });
    els["desktop-screen-btn"].addEventListener("click", toggleScreenShare);
    els["desktop-cam-source-btn"].addEventListener("click", () => {
      const order = ["auto", "sensor", "desktop"];
      const next = order[(order.indexOf(state.aiCamSource) + 1) % order.length];
      state.aiCamSource = next;
      updateAiCamSourceButton();
      if (state.cameraStream && state.liveSyncEnabled) {
        startLiveSyncLoop();
      }
    });
    els["desktop-webcam-btn"].addEventListener("click", () => {
      if (state.cameraStream) {
        stopActiveCamera(true);
      } else {
        startActiveCamera();
      }
    });
    els["desktop-pin-frame-btn"].addEventListener("click", () => {
      els["pin-frame-label"].value = "Workspace snapshot";
      openModal("pin-frame-modal");
      els["pin-frame-label"].select();
    });
    els["pin-frame-form"].addEventListener("submit", async (e) => {
      e.preventDefault();
      const label = els["pin-frame-label"].value;
      closeModal("pin-frame-modal");
      await pinFrameRest(label);
    });
    const openGenImageModal = () => {
      if (els["gen-image-prompt"]) els["gen-image-prompt"].value = "";
      if (els["gen-image-pin"]) els["gen-image-pin"].checked = false;
      openModal("gen-image-modal");
      if (els["gen-image-prompt"]) els["gen-image-prompt"].focus();
    };
    if (els["desktop-gen-image-btn"]) {
      els["desktop-gen-image-btn"].addEventListener("click", openGenImageModal);
    }
    if (els["sensor-gen-image-btn"]) {
      els["sensor-gen-image-btn"].addEventListener("click", openGenImageModal);
    }
    if (els["gen-image-form"]) {
      els["gen-image-form"].addEventListener("submit", async (e) => {
        e.preventDefault();
        const prompt = (els["gen-image-prompt"].value || "").trim();
        if (!prompt) return;
        const pinToMemory = Boolean(els["gen-image-pin"] && els["gen-image-pin"].checked);
        closeModal("gen-image-modal");
        showToast("Generating visual guide...", "info");
        try {
          await apiRequest(`/api/projects/${encodeURIComponent(state.projectId)}/generate-image`, {
            method: "POST",
            body: { prompt, pin_to_memory: pinToMemory },
          });
        } catch (err) {
          showToast(`Image generation failed: ${err.message}`, "error");
        }
      });
    }
    els["desktop-mic-btn"].addEventListener("click", toggleAudioRecording);
    els["desktop-vad-btn"].addEventListener("click", toggleVad);
    els["desktop-tts-btn"].addEventListener("click", toggleTts);
    if (els["desktop-interrupt-btn"]) {
      els["desktop-interrupt-btn"].addEventListener("click", () => triggerInterrupt("button"));
    }
    els["desktop-query-form"].addEventListener("submit", (e) => {
      e.preventDefault();
      sendTextQuery(els["desktop-query-input"]);
    });

    // Memory toolbar & editor & always-visible Terminal
    els["tab-rendered"].addEventListener("click", () => setMemoryTab("rendered"));
    els["tab-raw"].addEventListener("click", () => setMemoryTab("raw"));
    els["tab-edit"].addEventListener("click", () => setMemoryTab("edit"));
    if (els["md-collapse-all-btn"]) {
      els["md-collapse-all-btn"].addEventListener("click", () => {
        els["markdown-rendered"].querySelectorAll(".md-section").forEach((sec) => {
          sec.classList.add("is-collapsed");
          const key = sec.dataset.sectionKey;
          if (key) state.collapsedSections.add(key);
          const btn = sec.querySelector(".md-section-toggle");
          if (btn) btn.setAttribute("aria-expanded", "false");
        });
      });
    }
    if (els["md-expand-all-btn"]) {
      els["md-expand-all-btn"].addEventListener("click", () => {
        state.collapsedSections.clear();
        els["markdown-rendered"].querySelectorAll(".md-section").forEach((sec) => {
          sec.classList.remove("is-collapsed");
          const btn = sec.querySelector(".md-section-toggle");
          if (btn) btn.setAttribute("aria-expanded", "true");
        });
      });
    }
    if (els["snapshot-lightbox-modal"]) {
      els["snapshot-lightbox-modal"].addEventListener("click", (e) => {
        if (e.target === els["snapshot-lightbox-modal"]) {
          closeModal("snapshot-lightbox-modal");
        }
      });
    }
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && els["snapshot-lightbox-modal"] && !els["snapshot-lightbox-modal"].classList.contains("hidden")) {
        closeModal("snapshot-lightbox-modal");
        return;
      }
      if (state.pendingApprovals.length === 0) return;
      if (document.querySelector(".fixed:not(.hidden)")) return;
      const active = document.activeElement;
      const tag = active ? active.tagName.toLowerCase() : "";
      const isTextField = tag === "input" || tag === "textarea" || tag === "select";
      const allowFromTerminalInput =
        active === els["terminal-cmd-input"] &&
        !state.ptyWaitingPassword &&
        !(active.value || "").trim();
      if (isTextField && !allowFromTerminalInput) return;

      const k = (e.key || "").toLowerCase();
      if (k === "y" || k === "n") {
        e.preventDefault();
        const latest = state.pendingApprovals[state.pendingApprovals.length - 1];
        if (latest) {
          respondToCommandApproval(latest.id, k === "y");
        }
      }
    });
    els["terminal-ctrlc-btn"].addEventListener("click", () => {
      sendWsMessage({ type: "pty_signal", signal: "SIGINT" });
    });
    els["terminal-clear-btn"].addEventListener("click", () => {
      state.terminalEntries = [];
      renderTerminal();
    });
    els["terminal-toggle-btn"].addEventListener("click", () => {
      applyTerminalHeightMode(!state.terminalExpanded);
      saveLocalPrefs();
    });
    document.querySelectorAll("[data-terminal-tab]").forEach((btn) => {
      btn.addEventListener("click", () => setTerminalTab(btn.getAttribute("data-terminal-tab") || "pty"));
    });
    els["terminal-cmd-form"].addEventListener("submit", (e) => {
      e.preventDefault();
      const input = els["terminal-cmd-input"];
      const val = input.value;
      if (state.ptyRunning) {
        sendWsMessage({ type: "pty_input", data: val });
        input.value = "";
        clearTerminalPasswordFocus();
        input.placeholder = "Process running — type stdin (or y/n) and press Enter...";
        return;
      }
      const cmd = val.trim();
      if (!cmd) return;
      if (state.pendingApprovals.length > 0) {
        const low = cmd.toLowerCase();
        if (low === "y" || low === "yes" || low === "approve") {
          const latest = state.pendingApprovals[state.pendingApprovals.length - 1];
          input.value = "";
          respondToCommandApproval(latest.id, true);
          return;
        }
        if (low === "n" || low === "no" || low === "reject" || low === "cancel") {
          const latest = state.pendingApprovals[state.pendingApprovals.length - 1];
          input.value = "";
          respondToCommandApproval(latest.id, false);
          return;
        }
      }
      if (sendWsMessage({ type: "terminal_exec", command: cmd })) {
        input.value = "";
      }
    });
    els["export-md-btn"].addEventListener("click", exportMarkdownFile);
    els["checkpoint-btn"].addEventListener("click", saveCheckpoint);
    els["reset-session-btn"].addEventListener("click", () => openModal("reset-modal"));
    els["confirm-reset-btn"].addEventListener("click", resetSession);

    els["markdown-editor"].addEventListener("input", updateEditorDirtyStatus);
    els["save-md-btn"].addEventListener("click", saveMarkdownEdits);
    els["cancel-edit-btn"].addEventListener("click", () => {
      if (state.pendingRemoteMarkdown !== null) {
        state.markdown = state.pendingRemoteMarkdown;
        state.pendingRemoteMarkdown = null;
      }
      els["markdown-editor"].value = state.markdown;
      els["dirty-conflict-banner"].classList.add("hidden");
      updateEditorDirtyStatus();
      setMemoryTab("rendered");
      renderMarkdownViews();
    });

    els["conflict-load-latest-btn"].addEventListener("click", () => {
      if (state.pendingRemoteMarkdown !== null) {
        state.markdown = state.pendingRemoteMarkdown;
        state.pendingRemoteMarkdown = null;
      }
      els["markdown-editor"].value = state.markdown;
      els["dirty-conflict-banner"].classList.add("hidden");
      updateEditorDirtyStatus();
      renderMarkdownViews();
      showToast("Loaded latest background memory.", "info");
    });

    els["conflict-overwrite-btn"].addEventListener("click", saveMarkdownEdits);

    // Drag-and-drop .md import on Desktop right column
    const dropPane = els["desktop-memory-pane"];
    let dragDepth = 0;
    dropPane.addEventListener("dragenter", (e) => {
      e.preventDefault();
      dragDepth += 1;
      els["desktop-drop-overlay"].classList.remove("hidden");
      els["desktop-drop-overlay"].classList.add("flex");
    });
    dropPane.addEventListener("dragover", (e) => {
      e.preventDefault();
    });
    dropPane.addEventListener("dragleave", (e) => {
      e.preventDefault();
      dragDepth = Math.max(0, dragDepth - 1);
      if (dragDepth === 0) {
        els["desktop-drop-overlay"].classList.add("hidden");
        els["desktop-drop-overlay"].classList.remove("flex");
      }
    });
    dropPane.addEventListener("drop", async (e) => {
      e.preventDefault();
      dragDepth = 0;
      els["desktop-drop-overlay"].classList.add("hidden");
      els["desktop-drop-overlay"].classList.remove("flex");
      const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (file) {
        await importMarkdownFile(file);
      }
    });
  }

  // ---------------------------------------------------------------------------
  // Bootstrap
  // ---------------------------------------------------------------------------

  async function init() {
    cacheElements();
    loadLocalPrefs();
    applyAppearanceSettings();
    applyTerminalHeightMode(Boolean(state.prefs.terminalExpanded));
    applyVoicePrefs();
    if (typeof window.ParallaxMedia.setOnSpeakingChange === "function") {
      window.ParallaxMedia.setOnSpeakingChange(() => renderStatus());
    }
    if ("speechSynthesis" in window) {
      window.speechSynthesis.onvoiceschanged = populateVoiceChoices;
    }
    bindEvents();

    const params = new URLSearchParams(window.location.search);
    const paramProject = params.get("project");
    const paramMode = params.get("mode");

    state.viewMode =
      paramMode === "sensor" || paramMode === "desktop"
        ? paramMode
        : window.innerWidth < 768
        ? "sensor"
        : "desktop";

    updateLiveSyncButton();
    updateScreenShareButton();
    updateAiCamSourceButton();
    updateVadUi();
    updateTtsUi();
    setMemoryTab("rendered");
    applyViewMode(true);

    try {
      const [health, keyStatus, serverPrefs] = await Promise.all([
        apiRequest("/api/health").catch(() => null),
        apiRequest("/api/settings/api-keys").catch(() => null),
        apiRequest("/api/settings/preferences").catch(() => null),
        refreshProjects(paramProject),
      ]);

      if (health) {
        state.health = health;
        renderEnvPill(health.mode);
      }
      if (keyStatus) {
        renderApiKeyStatus(keyStatus);
      }
      if (serverPrefs) {
        state.prefs.autoApproveCommands = Boolean(serverPrefs.auto_approve_commands);
        state.prefs.confirmDestructiveCommands = Boolean(serverPrefs.confirm_destructive_commands);
        state.prefs.autoScreenSnip = Boolean(serverPrefs.auto_screen_snip);
        syncPermissionPrefInputs();
      }

      await switchProject(state.projectId);
    } catch (err) {
      showToast(`Initialization failed: ${err.message}`, "error");
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
