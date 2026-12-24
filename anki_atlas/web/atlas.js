/* Anki Atlas — Mastery Grid + Calm 2D/3D Topic Map */

(function () {
  "use strict";

  const canvas = document.getElementById("atlas-canvas");
  const ctx = canvas.getContext("2d");
  const elGridView = document.getElementById("grid-view");

  const elDeckSelect = document.getElementById("deck-select");
  const elExamPills = document.getElementById("exam-pills");
  const elExamBtns = Array.from(document.querySelectorAll("[data-exam]"));
  const elSearch = document.getElementById("search-input");
  const elSearchResults = document.getElementById("search-results");
  const elViewBtns = Array.from(document.querySelectorAll("[data-view]"));
  const elSpotlightSelect = document.getElementById("spotlight-select");
  const elOverlayWrap = document.getElementById("overlay-wrap");
  const elOverlayBtn = document.getElementById("btn-overlay-menu");
  const elOverlayPanel = document.getElementById("overlay-panel");

  const elMoreWrap = document.getElementById("more-wrap");
  const elMenuTrigger = document.getElementById("btn-menu-trigger");
  const elMenuPanel = document.getElementById("view-menu-panel");
  const elThemeOpts = Array.from(document.querySelectorAll(".theme-opt"));
  const elPalOpts = Array.from(document.querySelectorAll(".pal-opt"));
  const elFitBtn = document.getElementById("btn-fit");
  const elRefreshBtn = document.getElementById("btn-refresh");
  const elMoreBtn = document.getElementById("btn-more");

  const elSubjectDock = document.getElementById("subject-dock");
  const elTabSubjects = document.getElementById("tab-subjects");
  const elTabPriority = document.getElementById("tab-priority");
  const elDockList = document.getElementById("dock-list");
  const elDockToggle = document.getElementById("btn-dock-toggle");
  const elDockOpen = document.getElementById("btn-dock-open");

  const elFocusBanner = document.getElementById("focus-banner");
  const elFocusLabel = document.getElementById("focus-label");
  const elHopPills = document.getElementById("hop-pills");
  const elHop1Btn = document.getElementById("btn-hop-1");
  const elHop2Btn = document.getElementById("btn-hop-2");
  const elExitFocus = document.getElementById("btn-exit-focus");

  const elHoverTip = document.getElementById("hover-tip");
  const elUiTip = document.getElementById("ui-tip");
  const elHudStats = document.getElementById("hud-stats");
  const elStateChips = Array.from(document.querySelectorAll(".state-chip"));
  const elInspector = document.getElementById("inspector");
  const elInsCrumb = document.getElementById("ins-crumb");
  const elInsTitle = document.getElementById("ins-title");
  const elInsBody = document.getElementById("ins-body");
  const elInsClose = document.getElementById("ins-close");
  const elToast = document.getElementById("atlas-toast");
  const elLoading = document.getElementById("loading-overlay");
  const elLoadingText = document.getElementById("loading-text");
  const elLoadingRetry = document.getElementById("loading-retry");
  const elDeckBar = document.getElementById("deck-bar");
  const elStage = canvas.parentElement;

  const FOV = 780;

  const state = {
    graph: null,
    nodesById: new Map(),
    allEdges: [],
    allNodeEdges: new Map(),
    overlaysById: new Map(),
    overlayCountsById: new Map(),
    overlayBitById: new Map(),

    // Focus & navigation
    focusNodeId: null,     // Leaf 1/2-hop neighborhood focus
    localHops: 1,          // 1 | 2
    isolatedRootId: null,  // Parent subtree focus
    pathway: null,         // { fromId, toId, nodeIds: Set, edgeIds: Set, steps: [] }
    pathPickerOpen: false,

    viewMode: "grid",      // "grid" | "2d" | "3d"
    zMorph: 0.0,
    spotlight: "all",      // all | due | gaps | weak | recent_7d | recent_30d
    gridSort: "smart",     // smart | total | suspended | mastery_asc | weak | due
    activeOverlayIds: new Set(),
    overlayMenuOpen: false,
    viewMenuOpen: false,
    theme: "auto",         // "auto" | "light" | "dark"
    systemDark: true,
    dark: true,
    palette: "anki",       // "anki" | "minimal" | "pastel" | "colorblind"
    stateFilter: null,     // null | "mature" | "progress" | "new" | "suspended"
    dockTab: "subjects",   // "subjects" | "priority"
    inspectorTab: null,    // null (auto) | "inside" | "connections"
    gridRootId: null,
    searchHighlightIds: null,
    searchTimer: null,
    searchToken: 0,
    panelOpenedTs: 0,
    searchActiveIdx: -1,
    lastRemoteSearch: null,
    nodeDetailsCache: new Map(),
    nodeDetailsPending: new Set(),
    dockOpen: true,

    // Study / Practice
    deckMode: "practice",      // "study" | "practice" (remembered)
    deckTarget: null,          // topic or pathway the button acts on
    deckMenu: null,            // choices for that target; blank again for the next one
    deckCounts: new Map(),     // query -> numbers from Anki
    openDeck: null,            // the one Atlas deck currently in Anki

    sceneNodes: [],
    sceneEdges: [],
    sceneById: new Map(),
    drawnBridgePills: [],
    lastInspectorKey: null,
    lastGridRootKey: "__init__",

    selectedNodeId: null,
    selectedEdgeId: null,
    hoveredNodeId: null,
    hoveredEdgeId: null,

    cam: { yaw: 0.24, pitch: 0.16, dist: 1200, tx: 0, ty: 0, tz: 0 },
    targetCam: null,
    velYaw: 0,
    velPitch: 0,

    pointerDown: false,
    dragMode: "orbit",
    dragNode: null,
    dragMoved: false,
    lastMouse: { x: 0, y: 0 },
    downMouse: { x: 0, y: 0 },
    lastInputTs: 0,
    dpr: window.devicePixelRatio || 1,
    width: 960,
    height: 680,
  };

  // --- Async-safe pycmd bridge queue ---
  const pendingCmds = [];
  let flushTimer = null;

  function flushCmds() {
    flushTimer = null;
    if (typeof pycmd === "function") {
      while (pendingCmds.length > 0) {
        pycmd(pendingCmds.shift());
      }
      return;
    }
    if (pendingCmds.length > 0) {
      flushTimer = setTimeout(flushCmds, 25);
    }
  }

  function sendCmd(cmd) {
    if (typeof pycmd === "function" && pendingCmds.length === 0) {
      pycmd(cmd);
      return;
    }
    pendingCmds.push(cmd);
    if (!flushTimer) {
      flushTimer = setTimeout(flushCmds, 25);
    }
  }

  function savePrefs() {
    sendCmd(
      "atlas:prefs:" +
        JSON.stringify({
          view_mode: state.viewMode,
          theme: state.theme,
          palette: state.palette,
          deck_mode: state.deckMode,
        })
    );
  }

  let toastTimer = null;
  function showToast(msg, durationMs = 2800) {
    if (!msg) return;
    elToast.textContent = msg;
    elToast.classList.remove("hidden");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      elToast.classList.add("hidden");
    }, durationMs);
  }

  function hideToast() {
    if (toastTimer) {
      clearTimeout(toastTimer);
      toastTimer = null;
    }
    elToast.classList.add("hidden");
  }

  function plural(n, one, many) {
    return n === 1 ? one : (many || `${one}s`);
  }

  function escHtml(s) {
    return String(s || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function trunc(s, maxLen) {
    const str = String(s || "");
    return str.length > maxLen ? str.slice(0, maxLen - 1) + "…" : str;
  }

  function fmtPct(v) {
    return Math.round((v || 0) * 100) + "%";
  }

  // --- Palette & Theme Engine (Anki Classic, Minimal, Pastel, Colorblind x Light/Dark) ---
  function getPaletteSpec() {
    const pal = state.palette;
    const dark = state.dark;

    if (pal === "colorblind") {
      if (dark) {
        return {
          bg: "#09090b",
          surface: "#16161a",
          border: "#3f3f46",
          text: "#fafafa",
          textMuted: "#a1a1aa",
          haloStroke: "rgba(9, 9, 11, 0.92)",
          treeEdge: "rgba(161, 161, 170, 0.22)",
          treeEdgeHi: "rgba(250, 250, 250, 0.72)",
          sharedEdgeHi: "#7dd3fc",
          pathEdge: "#38bdf8",
          selectedRing: "#fafafa",
          weakColor: "#fb923c",
          dueColor: "#fbbf24",
          recentColor: "#2dd4bf",
          overlayColor: "#e879f9",
          suspFill: "#272210",
          suspStroke: "#fde047",
          suspDot: "#fde047",
          ramp: [
            { bg: "#0f2c27", fg: "#5eead4", bd: "#1d544a", dot: "#2dd4bf" },
            { bg: "#102336", fg: "#93c5fd", bd: "#1c3d5c", dot: "#60a5fa" },
            { bg: "#163b5c", fg: "#bae6fd", bd: "#235887", dot: "#38bdf8" },
            { bg: "#1f5c8f", fg: "#eff8ff", bd: "#2e7bb8", dot: "#2b80c7" },
            { bg: "#2b80c7", fg: "#ffffff", bd: "#4c9ee3", dot: "#3b82f6" },
          ],
        };
      }
      return {
        bg: "#fafafa",
        surface: "#ffffff",
        border: "#d4d4d8",
        text: "#09090b",
        textMuted: "#52525b",
        haloStroke: "rgba(250, 250, 250, 0.96)",
        treeEdge: "rgba(82, 82, 91, 0.18)",
        treeEdgeHi: "rgba(9, 9, 11, 0.65)",
        sharedEdgeHi: "#0072b2",
        pathEdge: "#0072b2",
        selectedRing: "#09090b",
        weakColor: "#d55e00",
        dueColor: "#e69f00",
        recentColor: "#009e73",
        overlayColor: "#cc79a7",
        suspFill: "#f6f1dc",
        suspStroke: "#c79a00",
        suspDot: "#c79a00",
        ramp: [
          { bg: "#e6f7f2", fg: "#006b4e", bd: "#a7e6d5", dot: "#009e73" },
          { bg: "#e6f4fe", fg: "#0c4a6e", bd: "#bae0fd", dot: "#7cc4fa" },
          { bg: "#b9dffc", fg: "#083857", bd: "#85c5f7", dot: "#56b4e9" },
          { bg: "#61aef0", fg: "#052238", bd: "#3993e3", dot: "#2d8fd9" },
          { bg: "#0072b2", fg: "#ffffff", bd: "#005a8d", dot: "#0072b2" },
        ],
      };
    }

    if (pal === "pastel") {
      if (dark) {
        return {
          bg: "#1e1e2e",
          surface: "#2a2a40",
          border: "#585b70",
          text: "#cdd6f4",
          textMuted: "#a6adc8",
          haloStroke: "rgba(30, 30, 46, 0.94)",
          treeEdge: "rgba(166, 173, 200, 0.22)",
          treeEdgeHi: "rgba(205, 214, 244, 0.78)",
          sharedEdgeHi: "#89b4fa",
          pathEdge: "#89b4fa",
          selectedRing: "#cdd6f4",
          weakColor: "#f38ba8",
          dueColor: "#fab387",
          recentColor: "#74c7ec",
          overlayColor: "#cba6f7",
          suspFill: "#352f24",
          suspStroke: "#f9e2af",
          suspDot: "#f9e2af",
          ramp: [
            { bg: "#24304c", fg: "#b4d0fb", bd: "#394d78", dot: "#89b4fa" },
            { bg: "#263638", fg: "#b8e8b8", bd: "#354e4b", dot: "#7fb896" },
            { bg: "#2d4c42", fg: "#d1f4cf", bd: "#3f6c5c", dot: "#8fd1a6" },
            { bg: "#3b6d54", fg: "#effcef", bd: "#518f70", dot: "#9be0a8" },
            { bg: "#549669", fg: "#11111b", bd: "#73b888", dot: "#a6e3a1" },
          ],
        };
      }
      return {
        bg: "#eff1f5",
        surface: "#ffffff",
        border: "#bcc0cc",
        text: "#4c4f69",
        textMuted: "#5c5f77",
        haloStroke: "rgba(239, 241, 245, 0.96)",
        treeEdge: "rgba(92, 95, 119, 0.18)",
        treeEdgeHi: "rgba(76, 79, 105, 0.72)",
        sharedEdgeHi: "#1e66f5",
        pathEdge: "#1e66f5",
        selectedRing: "#4c4f69",
        weakColor: "#d20f39",
        dueColor: "#fe640b",
        recentColor: "#209fb5",
        overlayColor: "#8839ef",
        suspFill: "#f8f0d8",
        suspStroke: "#df8e1d",
        suspDot: "#df8e1d",
        ramp: [
          { bg: "#e1ecfc", fg: "#1e4b99", bd: "#b8d0f7", dot: "#1e66f5" },
          { bg: "#e3f3e6", fg: "#2b5e2e", bd: "#c2e3c8", dot: "#96d1a4" },
          { bg: "#c1e7ca", fg: "#1f4f22", bd: "#9cd4a9", dot: "#74c287" },
          { bg: "#88cf98", fg: "#163b18", bd: "#62b876", dot: "#54ad68" },
          { bg: "#40a02b", fg: "#ffffff", bd: "#348422", dot: "#40a02b" },
        ],
      };
    }

    if (pal === "minimal") {
      if (dark) {
        return {
          bg: "#09090b",
          surface: "#16161a",
          border: "#3f3f46",
          text: "#fafafa",
          textMuted: "#a1a1aa",
          haloStroke: "rgba(9, 9, 11, 0.94)",
          treeEdge: "rgba(161, 161, 170, 0.22)",
          treeEdgeHi: "rgba(250, 250, 250, 0.76)",
          sharedEdgeHi: "#60a5fa",
          pathEdge: "#3b82f6",
          selectedRing: "#fafafa",
          weakColor: "#f87171",
          dueColor: "#fb923c",
          recentColor: "#60a5fa",
          overlayColor: "#f59e0b",
          suspFill: "#1c1c21",
          suspStroke: "#6b7280",
          suspDot: "#6b7280",
          ramp: [
            { bg: "#1c1c20", fg: "#d4d4d8", bd: "#2e2e34", dot: "#71717a" },
            { bg: "#112319", fg: "#9ce0b2", bd: "#1d3e2b", dot: "#4e9d6c" },
            { bg: "#173a25", fg: "#c2f0cf", bd: "#255a3b", dot: "#48b071" },
            { bg: "#205c39", fg: "#eafbf0", bd: "#2e7d4f", dot: "#3ec174" },
            { bg: "#2b8250", fg: "#ffffff", bd: "#3da367", dot: "#34a862" },
          ],
        };
      }
      return {
        bg: "#fafafa",
        surface: "#ffffff",
        border: "#d4d4d8",
        text: "#09090b",
        textMuted: "#52525b",
        haloStroke: "rgba(250, 250, 250, 0.96)",
        treeEdge: "rgba(82, 82, 91, 0.18)",
        treeEdgeHi: "rgba(9, 9, 11, 0.7)",
        sharedEdgeHi: "#2563eb",
        pathEdge: "#2563eb",
        selectedRing: "#09090b",
        weakColor: "#dc2626",
        dueColor: "#ea580c",
        recentColor: "#2563eb",
        overlayColor: "#d97706",
        suspFill: "#ededef",
        suspStroke: "#9ca3af",
        suspDot: "#9ca3af",
        ramp: [
          { bg: "#f4f4f5", fg: "#3f3f46", bd: "#e4e4e7", dot: "#a1a1aa" },
          { bg: "#ebf7ee", fg: "#18512f", bd: "#c4e8cd", dot: "#8bd1a1" },
          { bg: "#c6ebd0", fg: "#124326", bd: "#97d5a8", dot: "#66bd83" },
          { bg: "#79c793", fg: "#0a2d18", bd: "#56b175", dot: "#43a368" },
          { bg: "#278051", fg: "#ffffff", bd: "#1d643e", dot: "#278051" },
        ],
      };
    }

    // Default: Refined Anki Classic (Blue New, Smooth Green Young->Mature, Warm Yellow Suspended, Red Weak, Violet Highlights)
    if (dark) {
      return {
        bg: "#09090b",
        surface: "#16161a",
        border: "#3f3f46",
        text: "#fafafa",
        textMuted: "#a1a1aa",
        haloStroke: "rgba(9, 9, 11, 0.94)",
        treeEdge: "rgba(161, 161, 170, 0.22)",
        treeEdgeHi: "rgba(250, 250, 250, 0.76)",
        sharedEdgeHi: "#60a5fa",
        pathEdge: "#3b82f6",
        selectedRing: "#fafafa",
        weakColor: "#f87171",
        dueColor: "#fb923c",
        recentColor: "#38bdf8",
        overlayColor: "#a78bfa",
        suspFill: "#27200c",
        suspStroke: "#facc15",
        suspDot: "#facc15",
        ramp: [
          { bg: "#152b4d", fg: "#93c5fd", bd: "#2a5596", dot: "#60a5fa" },
          { bg: "#0f2618", fg: "#86efac", bd: "#1a452b", dot: "#4ade80" },
          { bg: "#143b24", fg: "#bbf7d0", bd: "#22603c", dot: "#34d399" },
          { bg: "#1b5e38", fg: "#ecfdf5", bd: "#298250", dot: "#22c55e" },
          { bg: "#24824d", fg: "#ffffff", bd: "#34a867", dot: "#16a34a" },
        ],
      };
    }
    return {
      bg: "#fafafa",
      surface: "#ffffff",
      border: "#d4d4d8",
      text: "#09090b",
      textMuted: "#52525b",
      haloStroke: "rgba(250, 250, 250, 0.96)",
      treeEdge: "rgba(82, 82, 91, 0.18)",
      treeEdgeHi: "rgba(9, 9, 11, 0.7)",
      sharedEdgeHi: "#2563eb",
      pathEdge: "#2563eb",
      selectedRing: "#09090b",
      weakColor: "#dc2626",
      dueColor: "#ea580c",
      recentColor: "#0284c7",
      overlayColor: "#7c3aed",
      suspFill: "#fef9c3",
      suspStroke: "#eab308",
      suspDot: "#eab308",
      ramp: [
        { bg: "#e8f2ff", fg: "#1e40af", bd: "#bfdbfe", dot: "#2563eb" },
        { bg: "#e6f7ec", fg: "#166534", bd: "#bbf7d0", dot: "#4ade80" },
        { bg: "#c2efd2", fg: "#14532d", bd: "#86efac", dot: "#22c55e" },
        { bg: "#72d095", fg: "#063219", bd: "#42b870", dot: "#16a34a" },
        { bg: "#1f7a47", fg: "#ffffff", bd: "#166534", dot: "#15803d" },
      ],
    };
  }

  function isNodePredominantlySuspended(node) {
    if (!node || !node.total) return false;
    return node.state === "suspended" || (node.suspended / node.total) >= 0.70;
  }

  function nodeMasteryStep(node) {
    if (!node || !node.total) return 0;
    const score = typeof node.mastery_score === "number" ? node.mastery_score : (node.learned_pct || 0);
    if (score <= 0.01) return 0;
    if ((node.mature_pct || 0) >= 0.70 || score >= 0.75) return 4;
    if (score < 0.30) return 1;
    if (score < 0.55) return 2;
    return 3;
  }

  function nodeTileStyle(node, p) {
    if (isNodePredominantlySuspended(node)) {
      return {
        bg: "var(--susp-bg)",
        fg: "var(--susp-fg)",
        bd: "var(--susp-bd)",
        subFg: "var(--susp-fg)",
        isSuspended: true,
      };
    }
    const step = nodeMasteryStep(node);
    const r = p.ramp[step] || p.ramp[0];
    return {
      bg: r.bg,
      fg: r.fg,
      bd: r.bd,
      subFg: r.fg,
      isSuspended: false,
    };
  }

  function nodeHasWeak(node) {
    return (node.weak_cards || 0) > 0 || (node.leech_count || 0) > 0;
  }

  function nodeDotColor(node, p) {
    if (hasActiveOverlays() && getOverlayCount(node.id) > 0) return p.overlayColor;
    if (state.spotlight === "due" && (node.due_cards || 0) > 0) return p.dueColor;
    if (state.spotlight === "weak" && nodeHasWeak(node)) return p.weakColor;
    if (state.spotlight === "recent_7d" && (node.rev_7d || 0) > 0) return p.recentColor;
    if (state.spotlight === "recent_30d" && (node.rev_30d || 0) > 0) return p.recentColor;
    if (isNodePredominantlySuspended(node)) return p.suspDot;
    return (p.ramp[nodeMasteryStep(node)] || p.ramp[0]).dot;
  }

  function resolveEffectiveDark() {
    if (state.theme === "dark") return true;
    if (state.theme === "light") return false;
    return state.systemDark;
  }

  function applyAppearanceClasses() {
    state.dark = resolveEffectiveDark();
    document.documentElement.classList.toggle("night-mode", state.dark);
    document.documentElement.classList.toggle("night_mode", state.dark);
    document.documentElement.classList.toggle("atlas-dark", state.dark);
    document.documentElement.classList.toggle("atlas-light", !state.dark);
    document.body.classList.toggle("nightMode", state.dark);
    document.body.classList.toggle("night_mode", state.dark);
    document.body.classList.toggle("atlas-dark", state.dark);
    document.body.classList.toggle("atlas-light", !state.dark);

    const pal = state.palette;
    const isMin = pal === "minimal";
    const isPastel = pal === "pastel";
    const isCb = pal === "colorblind";
    for (const el of [document.documentElement, document.body]) {
      el.classList.toggle("atlas-pal-minimal", isMin);
      el.classList.toggle("atlas-pal-pastel", isPastel);
      el.classList.toggle("atlas-pal-colorblind", isCb);
      el.classList.toggle("atlas-cb", isCb);
    }

    for (const btn of elThemeOpts) {
      const active = btn.dataset.theme === state.theme;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-checked", active ? "true" : "false");
    }
    for (const btn of elPalOpts) {
      const active = btn.dataset.palette === pal;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-checked", active ? "true" : "false");
    }
  }

  function setTheme(thm, persist = true) {
    state.theme = thm === "light" || thm === "dark" ? thm : "auto";
    applyAppearanceClasses();
    if (persist) savePrefs();
    updateChrome();
    renderInspector();
    if (state.viewMode !== "grid") requestDraw();
  }

  function setPalette(pal, persist = true) {
    const norm = pal === "default" ? "anki" : pal;
    state.palette = norm === "minimal" || norm === "pastel" || norm === "colorblind" ? norm : "anki";
    applyAppearanceClasses();
    if (persist) savePrefs();
    updateChrome();
    renderInspector();
    if (state.viewMode !== "grid") requestDraw();
  }

  // --- Rich Hover Cards & UI Tooltips ---
  let uiTipTimer = null;
  let uiTipAnchor = null;

  function hideUiTip() {
    if (uiTipTimer) {
      clearTimeout(uiTipTimer);
      uiTipTimer = null;
    }
    uiTipAnchor = null;
    elUiTip.classList.add("hidden");
  }

  function positionPopover(el, anchorRect, prefX, prefY) {
    el.classList.remove("hidden");
    const w = el.offsetWidth || 250;
    const h = el.offsetHeight || 60;
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    let left = prefX !== undefined ? prefX : anchorRect.left + anchorRect.width / 2 - w / 2;
    let top = prefY !== undefined ? prefY : anchorRect.bottom + 8;
    if (top + h > vh - 10) {
      top = anchorRect ? anchorRect.top - h - 8 : Math.max(10, vh - h - 10);
    }
    if (top < 8) top = 8;
    if (left + w > vw - 10) left = vw - w - 10;
    if (left < 10) left = 10;
    el.style.left = Math.round(left) + "px";
    el.style.top = Math.round(top) + "px";
  }

  function showNodeHoverCard(node, clientX, clientY, actionHint) {
    hideUiTip();
    const tot = Math.max(1, node.total || 0);
    const wMat = ((node.mature || 0) / tot) * 100;
    const wYng = ((node.young || 0) / tot) * 100;
    const wNew = ((node.new || 0) / tot) * 100;
    const wSusp = ((node.suspended || 0) / tot) * 100;
    const trail = (node.path || []).slice(0, -1).join(" › ");
    const ovCnt = hasActiveOverlays() ? getOverlayCount(node.id) : 0;
    const weakCnt = node.weak_cards || 0;
    const dueCnt = node.due_cards || 0;
    const extraLines = [];
    if (dueCnt > 0) extraLines.push(`<span style="color:var(--c-due)"><b>${dueCnt.toLocaleString()}</b> due today</span>`);
    if (weakCnt > 0) extraLines.push(`<span style="color:var(--c-weak)"><b>${weakCnt.toLocaleString()}</b> weak / lapsed</span>`);
    if (ovCnt > 0) extraLines.push(`<span style="color:var(--c-overlay)"><b>${ovCnt.toLocaleString()}</b> ${escHtml(getActiveOverlayLabel())}</span>`);
    if ((state.spotlight === "recent_7d" && node.rev_7d) || (state.spotlight === "recent_30d" && node.rev_30d)) {
      const rv = state.spotlight === "recent_7d" ? node.rev_7d : node.rev_30d;
      const days = state.spotlight === "recent_7d" ? "7d" : "30d";
      extraLines.push(`<span style="color:var(--c-recent)"><b>${rv.toLocaleString()}</b> reviewed (${days})</span>`);
    }

    elHoverTip.innerHTML = `
      <div class="ht-title">${escHtml(node.label)}</div>
      <div class="ht-path">${escHtml(trail || (node.query_kind === "deck" ? "Top Deck" : "Subject"))} &middot; ${fmtPct(node.learned_pct)} learned (${(node.total || 0).toLocaleString()} ${plural(node.total || 0, "card")})</div>
      <div class="ht-bar">
        <div class="seg-mature" style="width:${wMat.toFixed(1)}%"></div>
        <div class="seg-young" style="width:${wYng.toFixed(1)}%"></div>
        <div class="seg-new" style="width:${wNew.toFixed(1)}%"></div>
        <div class="seg-susp" style="width:${wSusp.toFixed(1)}%"></div>
      </div>
      <div class="ht-grid">
        <span><b>${(node.mature || 0).toLocaleString()}</b> mature</span>
        <span><b>${(node.young || 0).toLocaleString()}</b> young</span>
        <span><b>${(node.new || 0).toLocaleString()}</b> new</span>
        <span><b>${(node.suspended || 0).toLocaleString()}</b> suspended</span>
        ${extraLines.join("")}
      </div>
      <div class="ht-hint">${escHtml(actionHint)}</div>
    `;
    positionPopover(elHoverTip, null, clientX + 16, clientY + 16);
  }

  function showEdgeHoverCard(edge, clientX, clientY) {
    hideUiTip();
    const a = state.nodesById.get(edge.source);
    const b = state.nodesById.get(edge.target);
    if (!a || !b) return;
    elHoverTip.innerHTML = `
      <div class="ht-title">${escHtml(a.label)} &harr; ${escHtml(b.label)}</div>
      <div class="ht-path">Shared-Card Bridge</div>
      <div style="font-size:12px;color:var(--text-muted)">
        <b style="color:var(--text)">${(edge.shared || 0).toLocaleString()}</b> ${plural(edge.shared || 0, "card")} tagged under both topics.
      </div>
      <div class="ht-hint">Click this bridge to inspect or open these exact cards in Anki Browser.</div>
    `;
    positionPopover(elHoverTip, null, clientX + 16, clientY + 16);
  }

  function hideHoverCard() {
    elHoverTip.classList.add("hidden");
  }

  document.addEventListener("mouseover", (e) => {
    const target = e.target && e.target.closest ? e.target.closest("[data-tip]") : null;
    if (!target) {
      if (uiTipAnchor) hideUiTip();
      return;
    }
    if (target === uiTipAnchor) return;
    hideUiTip();
    const text = target.getAttribute("data-tip");
    if (!text) return;
    uiTipAnchor = target;
    uiTipTimer = setTimeout(() => {
      if (!uiTipAnchor || !document.body.contains(uiTipAnchor)) return;
      elUiTip.textContent = text;
      const box = uiTipAnchor.getBoundingClientRect();
      const menu = uiTipAnchor.closest("#deck-menu"); // beside the menu, so it never hides the next choice
      elUiTip.classList.remove("hidden");
      if (menu) positionPopover(elUiTip, box, menu.getBoundingClientRect().left - elUiTip.offsetWidth - 8, box.top);
      else positionPopover(elUiTip, box);
    }, 220);
  });

  document.addEventListener("mouseout", (e) => {
    if (!uiTipAnchor) return;
    const rel = e.relatedTarget;
    if (!rel || !uiTipAnchor.contains(rel)) {
      hideUiTip();
    }
  });

  document.addEventListener("mousedown", (e) => {
    hideUiTip();
    hideHoverCard();
    if (state.viewMenuOpen && elMoreWrap && !elMoreWrap.contains(e.target)) {
      closeViewMenu();
    }
    if (state.overlayMenuOpen && elOverlayWrap && !elOverlayWrap.contains(e.target)) {
      state.overlayMenuOpen = false;
      elOverlayPanel?.classList.add("hidden");
    }
    closeDeckMenuOnOutside(e.target);
    if (elSearchResults && !elSearchResults.classList.contains("hidden") && !elSearch.contains(e.target) && !elSearchResults.contains(e.target)) {
      elSearchResults.classList.add("hidden");
      state.searchActiveIdx = -1;
    }
  });

  document.addEventListener(
    "scroll",
    () => {
      hideUiTip();
      hideHoverCard();
    },
    { capture: true, passive: true }
  );

  document.addEventListener("mouseleave", () => {
    hideUiTip();
    hideHoverCard();
    if (state.hoveredNodeId || state.hoveredEdgeId) {
      state.hoveredNodeId = null;
      state.hoveredEdgeId = null;
      requestDraw();
    }
  });

  window.addEventListener("blur", () => {
    hideUiTip();
    hideHoverCard();
    if (state.pointerDown) {
      state.pointerDown = false;
      state.dragNode = null;
      canvas.classList.remove("dragging");
    }
    if (state.hoveredNodeId || state.hoveredEdgeId) {
      state.hoveredNodeId = null;
      state.hoveredEdgeId = null;
      requestDraw();
    }
  });

  // --- Exact Union Overlay Helpers ---
  function getActiveOverlays() {
    const list = [];
    for (const id of state.activeOverlayIds) {
      const ov = state.overlaysById.get(id);
      if (ov) list.push(ov);
    }
    return list;
  }

  function hasActiveOverlays() {
    return state.activeOverlayIds.size > 0;
  }

  function getActiveOverlayMask() {
    let mask = 0;
    for (const id of state.activeOverlayIds) {
      const bit = state.overlayBitById.get(id);
      if (typeof bit === "number" && bit >= 0 && bit < 30) {
        mask |= 1 << bit;
      }
    }
    return mask;
  }

  function getOverlayCount(nodeId) {
    if (!state.activeOverlayIds.size) return 0;
    const node = state.nodesById.get(nodeId);
    if (node && Array.isArray(node.ov_buckets)) {
      const selMask = getActiveOverlayMask();
      if (selMask === 0) return 0;
      let total = 0;
      const b = node.ov_buckets;
      for (let i = 0; i < b.length; i += 2) {
        if ((b[i] & selMask) !== 0) total += b[i + 1];
      }
      return total;
    }
    let sum = 0;
    for (const id of state.activeOverlayIds) {
      const m = state.overlayCountsById.get(id);
      if (m) sum += m.get(nodeId) || 0;
    }
    return node ? Math.min(node.total || sum, sum) : sum;
  }

  function getActiveOverlayQuery(baseQuery) {
    const ovs = getActiveOverlays();
    if (!ovs.length) return baseQuery;
    if (ovs.length === 1) return `${baseQuery} ${ovs[0].query_term}`;
    return `${baseQuery} (${ovs.map((ov) => ov.query_term).join(" OR ")})`;
  }

  function getActiveOverlayLabel() {
    const ovs = getActiveOverlays();
    if (!ovs.length) return "";
    if (ovs.length === 1) return ovs[0].label;
    if (ovs.length === 2) return `${ovs[0].label} + ${ovs[1].label}`;
    return `${ovs.length} tags`;
  }

  function baseRadius(node) {
    if (node.level === 1) return 10.0;
    if (node.level === 2) return 5.8 + Math.min(2.6, Math.log1p(node.total || 0) * 0.42);
    return 3.1 + Math.min(2.6, Math.log1p(node.total || 0) * 0.48);
  }

  // --- Scene Graph (Tree + Shared-Card Bridges ONLY on canvas) ---
  function buildScene() {
    if (!state.graph) {
      state.sceneNodes = [];
      state.sceneEdges = [];
      state.sceneById = new Map();
      return;
    }

    const sceneNodes = [];
    const byId = new Map();

    if (state.focusNodeId && state.nodesById.has(state.focusNodeId)) {
      const center = state.nodesById.get(state.focusNodeId);
      const centerItem = {
        node: center,
        x: 0,
        y: 0,
        z: 0,
        baseR: Math.max(9.0, baseRadius(center) * 1.45),
        hop: 0,
      };
      sceneNodes.push(centerItem);
      byId.set(center.id, centerItem);

      function collectHop(sourceIds, seenSet, limit) {
        const list = [];
        for (const sid of sourceIds) {
          for (const edge of state.allNodeEdges.get(sid) || []) {
            if (edge.kind === "concept") continue;
            const otherId = edge.source === sid ? edge.target : edge.source;
            if (seenSet.has(otherId)) continue;
            const other = state.nodesById.get(otherId);
            if (!other) continue;
            list.push({ node: other, edge });
          }
        }
        list.sort((a, b) => {
          const ka = a.edge.kind === "shared" ? 0 : 1;
          const kb = b.edge.kind === "shared" ? 0 : 1;
          if (ka !== kb) return ka - kb;
          return (b.edge.shared || 0) - (a.edge.shared || 0) || b.edge.strength - a.edge.strength;
        });
        const picked = [];
        for (const entry of list) {
          if (seenSet.has(entry.node.id)) continue;
          seenSet.add(entry.node.id);
          picked.push(entry.node);
          if (picked.length >= limit) break;
        }
        return picked;
      }

      const seen = new Set([center.id]);
      const hop1 = collectHop([center.id], seen, 26);
      const hop2 = state.localHops >= 2 ? collectHop(hop1.map((n) => n.id), seen, 28) : [];

      function placeRing(nodesList, ringR, hopNum) {
        const k = nodesList.length;
        const golden = Math.PI * (3 - Math.sqrt(5));
        for (let i = 0; i < k; i++) {
          const nb = nodesList[i];
          const ang = (2 * Math.PI * i) / Math.max(1, k) - Math.PI / 2;
          const yOff = k >= 6 ? Math.sin(ang + i * golden * 0.16) * (ringR * 0.72) : ringR * Math.sin(ang);
          const zOff = k >= 6 ? Math.cos(i * golden) * (ringR * 0.42) : 0;
          const xOff = k >= 6 ? Math.cos(ang) * (ringR * 0.92) : ringR * Math.cos(ang);
          const item = {
            node: nb,
            x: xOff,
            y: yOff,
            z: zOff,
            baseR: Math.max(hopNum === 1 ? 5.8 : 4.4, baseRadius(nb) * (hopNum === 1 ? 1.15 : 0.92)),
            hop: hopNum,
          };
          sceneNodes.push(item);
          byId.set(nb.id, item);
        }
      }

      const r1 = Math.max(175, Math.min(310, 125 + hop1.length * 9));
      placeRing(hop1, r1, 1);
      if (hop2.length > 0) placeRing(hop2, r1 + 150, 2);

      const sceneEdges = [];
      for (const edge of state.allEdges) {
        if (edge.kind === "concept") continue;
        const a = byId.get(edge.source);
        const b = byId.get(edge.target);
        if (a && b) sceneEdges.push({ edge, a, b });
      }

      state.sceneNodes = sceneNodes;
      state.sceneEdges = sceneEdges;
      state.sceneById = byId;
      updateChrome();
      return;
    }

    if (state.isolatedRootId && state.nodesById.has(state.isolatedRootId)) {
      const coreIds = new Set();
      function collectDescendants(id) {
        if (coreIds.has(id)) return;
        const n = state.nodesById.get(id);
        if (!n) return;
        coreIds.add(id);
        for (const cid of n.children || []) collectDescendants(cid);
      }
      collectDescendants(state.isolatedRootId);

      let rx = 0, ry = 0, rz = 0;
      for (const id of coreIds) {
        const n = state.nodesById.get(id);
        rx += n.x;
        ry += n.y;
        rz += n.z || 0;
      }
      const coreCount = Math.max(1, coreIds.size);
      rx /= coreCount;
      ry /= coreCount;
      rz /= coreCount;

      let coreMaxR = 160;
      for (const id of coreIds) {
        const n = state.nodesById.get(id);
        const cx = n.x - rx;
        const cy = n.y - ry;
        const cz = (n.z || 0) - rz;
        coreMaxR = Math.max(coreMaxR, Math.hypot(cx, cy, cz));
        const item = { node: n, x: cx, y: cy, z: cz, baseR: baseRadius(n), hop: 0, isExternal: false };
        sceneNodes.push(item);
        byId.set(n.id, item);
      }

      const extRanked = [];
      for (const id of coreIds) {
        for (const edge of state.allNodeEdges.get(id) || []) {
          if (edge.kind !== "shared") continue;
          const otherId = edge.source === id ? edge.target : edge.source;
          if (!coreIds.has(otherId) && state.nodesById.has(otherId)) {
            extRanked.push({ id: otherId, score: (edge.shared || 1) * edge.strength });
          }
        }
      }
      extRanked.sort((a, b) => b.score - a.score);
      const extIds = [];
      const seenExt = new Set();
      for (const ext of extRanked) {
        if (seenExt.has(ext.id)) continue;
        seenExt.add(ext.id);
        extIds.push(ext.id);
        if (extIds.length >= 16) break;
      }

      const haloR = coreMaxR * 1.24 + 56;
      for (let i = 0; i < extIds.length; i++) {
        const n = state.nodesById.get(extIds[i]);
        let dx = n.x - rx;
        let dy = n.y - ry;
        let dz = (n.z || 0) - rz;
        let norm = Math.hypot(dx, dy, dz);
        if (norm < 1e-3) {
          const ang = (i / Math.max(1, extIds.length)) * Math.PI * 2;
          dx = Math.cos(ang);
          dy = Math.sin(ang);
          dz = 0.2 * Math.sin(ang * 2);
          norm = Math.hypot(dx, dy, dz);
        }
        const item = {
          node: n,
          x: (dx / norm) * haloR,
          y: (dy / norm) * haloR,
          z: (dz / norm) * haloR * 0.65,
          baseR: Math.max(baseRadius(n) * 0.92, 5.4),
          hop: 1,
          isExternal: true,
        };
        sceneNodes.push(item);
        byId.set(n.id, item);
      }

      const sceneEdges = [];
      for (const edge of state.allEdges) {
        if (edge.kind === "concept") continue;
        const a = byId.get(edge.source);
        const b = byId.get(edge.target);
        if (a && b) sceneEdges.push({ edge, a, b });
      }
      state.sceneNodes = sceneNodes;
      state.sceneEdges = sceneEdges;
      state.sceneById = byId;
      updateChrome();
      return;
    }

    for (const n of state.graph.nodes) {
      const item = {
        node: n,
        x: n.x,
        y: n.y,
        z: n.z || 0,
        baseR: baseRadius(n),
        hop: 0,
      };
      sceneNodes.push(item);
      byId.set(n.id, item);
    }

    const sceneEdges = [];
    for (const edge of state.allEdges) {
      if (edge.kind === "concept") continue;
      const a = byId.get(edge.source);
      const b = byId.get(edge.target);
      if (a && b) sceneEdges.push({ edge, a, b });
    }

    state.sceneNodes = sceneNodes;
    state.sceneEdges = sceneEdges;
    state.sceneById = byId;
    updateChrome();
  }

  // --- Filtering (exact 1-to-1 partition matching visual mastery ramp & chips) ---
  function nodeMatchesStateChip(node) {
    if (!state.stateFilter) return true;
    const isSusp = isNodePredominantlySuspended(node);
    if (state.stateFilter === "suspended") return isSusp;
    if (isSusp) return false;
    const step = nodeMasteryStep(node);
    if (state.stateFilter === "new") return step === 0;
    if (state.stateFilter === "mature") return step === 4;
    if (state.stateFilter === "progress") return step >= 1 && step <= 3;
    return true;
  }

  function nodeMatchesSpotlight(node) {
    if (state.spotlight === "due") return (node.due_cards || 0) > 0;
    if (state.spotlight === "gaps") return node.suspended > 0;
    if (state.spotlight === "weak") return nodeHasWeak(node);
    if (state.spotlight === "recent_7d") return (node.rev_7d || 0) > 0;
    if (state.spotlight === "recent_30d") return (node.rev_30d || 0) > 0;
    return true;
  }

  function nodeMatchesFilter(node) {
    if (!nodeMatchesStateChip(node)) return false;
    if (state.searchHighlightIds && !state.searchHighlightIds.has(node.id)) return false;
    if (hasActiveOverlays() && getOverlayCount(node.id) === 0) return false;
    return nodeMatchesSpotlight(node);
  }

  function gridMatches(node, memo) {
    if (memo.has(node.id)) return memo.get(node.id);
    let inside = 0;
    let topics = 0; // the smallest topics only, so a group and its topic are not counted twice
    for (const id of node.children || []) {
      const ch = state.nodesById.get(id);
      if (!ch) continue;
      const got = gridMatches(ch, memo);
      inside += got.inside + (got.self ? 1 : 0);
      topics += (ch.children || []).length ? got.topics : got.self ? 1 : 0;
    }
    const out = { self: nodeMatchesFilter(node), inside, topics };
    memo.set(node.id, out);
    return out;
  }

  function stateFilterLabel() {
    return { mature: "mastered", progress: "in progress", new: "new", suspended: "suspended" }[state.stateFilter] || "";
  }

  function hasAnyActiveFilter() {
    return (
      state.spotlight !== "all" ||
      Boolean(state.stateFilter) ||
      hasActiveOverlays() ||
      Boolean(state.searchHighlightIds)
    );
  }

  function clearAllFilters() {
    state.spotlight = "all";
    elSpotlightSelect.value = "all";
    state.stateFilter = null;
    state.searchHighlightIds = null;
    state.activeOverlayIds.clear();
    state.overlayMenuOpen = false;
    elOverlayPanel?.classList.add("hidden");
    renderOverlayPanel();
    updateChrome();
    renderInspector();
    if (state.viewMode !== "grid") requestDraw();
  }

  function spotlightLabelText() {
    if (state.spotlight === "due") return "Due Today";
    if (state.spotlight === "gaps") return "Has Gaps";
    if (state.spotlight === "weak") return "Weak / Lapsed";
    if (state.spotlight === "recent_7d") return "Reviewed 7d";
    if (state.spotlight === "recent_30d") return "Reviewed 30d";
    return "";
  }

  // --- Left Sidebar Dock ---
  function renderDock() {
    if (!state.graph) {
      elDockList.innerHTML = "";
      return;
    }
    const p = getPaletteSpec();
    const taxMode = (state.graph.summary || {}).taxonomy_mode || "step_subjects";
    elTabSubjects.textContent = taxMode === "step_subjects" ? "Subjects" : "Topics";
    if (hasActiveOverlays()) elTabPriority.textContent = "Tagged";
    else if (state.spotlight === "due") elTabPriority.textContent = "Due";
    else if (state.spotlight === "weak") elTabPriority.textContent = "Weak";
    else if (state.spotlight === "recent_7d" || state.spotlight === "recent_30d") elTabPriority.textContent = "Recent";
    else elTabPriority.textContent = "Study Next";

    elTabSubjects.classList.toggle("active", state.dockTab === "subjects");
    elTabPriority.classList.toggle("active", state.dockTab === "priority");

    if (state.dockTab === "subjects") {
      const l1s = state.graph.nodes
        .filter((n) => n.level === 1)
        .sort((a, b) => b.total - a.total);
      if (!l1s.length) {
        elDockList.innerHTML = `<div style="padding:12px;color:var(--text-soft);font-size:12px;">No mapped topics in this deck.</div>`;
        return;
      }
      elDockList.innerHTML = l1s
        .map((n) => {
          const col = nodeDotColor(n, p);
          let metric = fmtPct(n.learned_pct);
          if (hasActiveOverlays()) metric = String(getOverlayCount(n.id));
          else if (state.spotlight === "due") metric = String(n.due_cards || 0);
          else if (state.spotlight === "gaps") metric = String(n.suspended);
          else if (state.spotlight === "weak") metric = String(n.weak_cards || 0);
          else if (state.spotlight === "recent_7d") metric = String(n.rev_7d || 0);
          else if (state.spotlight === "recent_30d") metric = String(n.rev_30d || 0);

          const active = state.selectedNodeId === n.id || state.focusNodeId === n.id;
          const isIso = state.isolatedRootId === n.id;
          const duePart = (n.due_cards || 0) > 0 ? `, ${n.due_cards} due today` : "";
          const tip = `${n.label}: ${n.total.toLocaleString()} cards (${fmtPct(n.learned_pct)} learned, ${n.suspended.toLocaleString()} suspended${duePart}). Click to inspect.`;
          return `
            <div class="subj-row ${active ? "active" : ""}">
              <button class="subj-item" data-jump="${escHtml(n.id)}" data-tip="${escHtml(tip)}">
                <span class="subj-left">
                  <i class="lg-dot" style="background:${col}"></i>
                  <span class="subj-name">${escHtml(n.label)}</span>
                </span>
                <span class="subj-pct">${escHtml(metric)}</span>
              </button>
              <button class="dock-mini-btn ${isIso ? "active" : ""}" data-isolate="${escHtml(n.id)}" data-tip="Focus exclusively on ${escHtml(n.label)} and its direct bridges.">&#9678;</button>
            </div>
          `;
        })
        .join("");
    } else {
      const finLvl = state.graph.summary.l3_count > 0 ? 3 : (state.graph.summary.l2_count > 0 ? 2 : 1);
      let rows = [];
      let emptyMsg = "No matching topics in this filter.";

      if (hasActiveOverlays()) {
        rows = state.graph.nodes
          .filter((n) => n.level === finLvl && getOverlayCount(n.id) > 0 && nodeMatchesSpotlight(n))
          .sort((a, b) => getOverlayCount(b.id) - getOverlayCount(a.id) || b.total - a.total)
          .slice(0, 45)
          .map((n) => {
            const ovCnt = getOverlayCount(n.id);
            let q = getActiveOverlayQuery(n.queries.all);
            let m = `${ovCnt}`;
            if (state.spotlight === "due" && (n.due_cards || 0) > 0) {
              q = getActiveOverlayQuery(n.queries.due || `${n.queries.all} is:due`);
              m = `${ovCnt} · ${n.due_cards} due`;
            } else if (state.spotlight === "weak" && nodeHasWeak(n)) {
              q = getActiveOverlayQuery(n.queries.weak);
              m = `${ovCnt} · ${n.weak_cards} weak`;
            } else if (state.spotlight === "gaps" && n.suspended > 0) {
              q = getActiveOverlayQuery(n.queries.suspended);
              m = `${ovCnt} · ${n.suspended} susp`;
            }
            return { node: n, metric: m, query: q };
          });
      } else if (state.spotlight === "due") {
        emptyMsg = "All caught up — 0 cards due today in this view.";
        rows = state.graph.nodes
          .filter((n) => n.level === finLvl && (n.due_cards || 0) > 0)
          .sort((a, b) => (b.due_cards || 0) - (a.due_cards || 0) || b.total - a.total)
          .slice(0, 45)
          .map((n) => ({
            node: n,
            metric: `${n.due_cards} due`,
            query: n.queries.due || `${n.queries.all} is:due`,
          }));
      } else if (state.spotlight === "weak") {
        rows = state.graph.nodes
          .filter((n) => n.level === finLvl && nodeHasWeak(n))
          .sort((a, b) => (b.weak_cards || 0) - (a.weak_cards || 0) || b.weak_score - a.weak_score)
          .slice(0, 45)
          .map((n) => ({
            node: n,
            metric: `${n.weak_cards} weak`,
            query: n.queries.weak,
          }));
      } else if (state.spotlight === "recent_7d" || state.spotlight === "recent_30d") {
        const key = state.spotlight === "recent_7d" ? "rev_7d" : "rev_30d";
        rows = state.graph.nodes
          .filter((n) => n.level === finLvl && (n[key] || 0) > 0)
          .sort((a, b) => (b[key] || 0) - (a[key] || 0))
          .slice(0, 45)
          .map((n) => ({
            node: n,
            metric: `${n[key]} rev`,
            query: n.queries.all,
          }));
      } else {
        const ids = state.graph.next_gaps || [];
        rows = ids
          .map((id) => state.nodesById.get(id))
          .filter(Boolean)
          .slice(0, 45)
          .map((n) => ({
            node: n,
            metric: `${n.suspended} susp`,
            query: n.queries.suspended,
          }));
      }

      if (!rows.length) {
        elDockList.innerHTML = `<div style="padding:12px;color:var(--text-soft);font-size:12px;">${escHtml(emptyMsg)}</div>`;
      } else {
        elDockList.innerHTML = rows
          .map(({ node, metric, query }) => {
            const col = nodeDotColor(node, p);
            const parent = (node.path || [])[0] || "";
            const active = state.selectedNodeId === node.id;
            return `
              <div class="subj-row wrap-name ${active ? "active" : ""}">
                <button class="subj-item" data-jump="${escHtml(node.id)}" data-tip="${escHtml(node.label)} (${escHtml(parent)}) — ${fmtPct(node.learned_pct)} learned, ${node.suspended} suspended. Click to open in Atlas.">
                  <span class="subj-left" style="flex-direction:column;align-items:flex-start;gap:1px;">
                    <span style="display:flex;align-items:center;gap:6px;width:100%;">
                      <i class="lg-dot" style="background:${col}"></i>
                      <span class="subj-name">${escHtml(node.label)}</span>
                    </span>
                    <span class="subj-sub" style="padding-left:15px">${escHtml([parent, metric].filter(Boolean).join(" · "))}</span>
                  </span>
                </button>
                <button class="dock-mini-btn" data-browser="${escHtml(query)}" data-tip="Open these exact cards directly in Anki Browser.">&#8599;</button>
              </div>
            `;
          })
          .join("");
      }
    }

    for (const btn of elDockList.querySelectorAll("[data-jump]")) {
      btn.addEventListener("click", () => flyToNode(btn.getAttribute("data-jump")));
    }
    for (const btn of elDockList.querySelectorAll("[data-isolate]")) {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const id = btn.getAttribute("data-isolate");
        if (state.isolatedRootId === id) clearFocusAll();
        else focusTopic(id);
      });
    }
    for (const btn of elDockList.querySelectorAll("[data-browser]")) {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        sendCmd("atlas:browser:" + btn.getAttribute("data-browser"));
      });
    }
  }

  // --- Mastery Grid View with Explicit Sort ---
  function sortNodesForStudy(list) {
    const mode = state.gridSort;
    return [...list].sort((a, b) => {
      if (mode === "total") return b.total - a.total || a.label.localeCompare(b.label);
      if (mode === "suspended") return (b.suspended - a.suspended) || b.total - a.total;
      if (mode === "mastery_asc") {
        const ma = typeof a.mastery_score === "number" ? a.mastery_score : a.learned_pct;
        const mb = typeof b.mastery_score === "number" ? b.mastery_score : b.learned_pct;
        return ma - mb || b.total - a.total;
      }
      if (mode === "weak") return ((b.weak_cards || 0) - (a.weak_cards || 0)) || b.total - a.total;
      if (mode === "due") return ((b.due_cards || 0) - (a.due_cards || 0)) || b.total - a.total;

      // Smart default follows active Filter / Tag Highlight
      if (hasActiveOverlays()) return getOverlayCount(b.id) - getOverlayCount(a.id) || b.total - a.total;
      if (state.spotlight === "due") return ((b.due_cards || 0) - (a.due_cards || 0)) || b.total - a.total;
      if (state.spotlight === "gaps") return (b.suspended - a.suspended) || b.total - a.total;
      if (state.spotlight === "weak") return ((b.weak_cards || 0) - (a.weak_cards || 0)) || b.total - a.total;
      if (state.spotlight === "recent_7d") return ((b.rev_7d || 0) - (a.rev_7d || 0)) || b.total - a.total;
      if (state.spotlight === "recent_30d") return ((b.rev_30d || 0) - (a.rev_30d || 0)) || b.total - a.total;
      return b.total - a.total;
    });
  }

  function gridBadgeInfo(node) {
    if (hasActiveOverlays()) {
      const ov = getOverlayCount(node.id);
      return ov > 0 ? { text: `${ov} tagged`, cls: "pill-overlay" } : null;
    }
    if (state.spotlight === "due") {
      return (node.due_cards || 0) > 0 ? { text: `${node.due_cards} due`, cls: "pill-due" } : null;
    }
    if (state.spotlight === "weak") {
      return node.weak_cards > 0 ? { text: `${node.weak_cards} weak`, cls: "pill-weak" } : null;
    }
    if (state.spotlight === "recent_7d") {
      return node.rev_7d > 0 ? { text: `${node.rev_7d} rev`, cls: "pill-recent" } : null;
    }
    if (state.spotlight === "recent_30d") {
      return node.rev_30d > 0 ? { text: `${node.rev_30d} rev`, cls: "pill-recent" } : null;
    }
    if (node.suspended > 0) return { text: `${node.suspended} susp`, cls: "pill-susp" };
    return null;
  }

  function gridSortSelectHtml() {
    const opts = [
      ["smart", "Sort: Smart"],
      ["total", "Sort: Most Cards"],
      ["suspended", "Sort: Most Suspended"],
      ["mastery_asc", "Sort: Lowest Mastery"],
      ["weak", "Sort: Most Weak"],
      ["due", "Sort: Most Due"],
    ];
    return `<select id="grid-sort" class="grid-sort-select" aria-label="Sort grid topics" data-tip="Reorder cards and subtopics by size, biggest suspended gaps, lowest mastery, weakest cards, or due today.">${opts
      .map(([v, lbl]) => `<option value="${v}" ${state.gridSort === v ? "selected" : ""}>${lbl}</option>`)
      .join("")}</select>`;
  }

  function renderGridView() {
    if (!elGridView) return;
    const isGrid = state.viewMode === "grid";
    canvas.classList.toggle("hidden", isGrid);
    elGridView.classList.toggle("hidden", !isGrid);
    elGridView.classList.toggle("has-dock", state.dockOpen);
    elGridView.classList.toggle("has-inspector", !elInspector.classList.contains("hidden"));
    elGridView.classList.toggle("has-focus-banner", !elFocusBanner.classList.contains("hidden"));
    if (!isGrid || !state.graph) {
      if (!isGrid) elGridView.innerHTML = "";
      return;
    }

    const p = getPaletteSpec();
    const filterActive = hasAnyActiveFilter();
    const matchMemo = new Map();
    const isFaded = (n) => {
      if (!filterActive) return false;
      const got = gridMatches(n, matchMemo);
      return !got.self && got.inside === 0;
    };
    const badgeFor = (n) => {
      if (!state.stateFilter) return gridBadgeInfo(n);
      const { topics } = gridMatches(n, matchMemo);
      return topics > 0 ? { text: `${topics} ${stateFilterLabel()} ${plural(topics, "topic")}`, cls: "pill-recent" } : null;
    };
    const searchHits = state.searchHighlightIds;
    const rootId = state.gridRootId || state.isolatedRootId || null;
    const rootNode = rootId && state.nodesById.has(rootId) ? state.nodesById.get(rootId) : null;
    const rootKey = rootNode ? rootNode.id : "";
    const shouldResetScroll = state.lastGridRootKey !== rootKey;
    state.lastGridRootKey = rootKey;

    if (!rootNode) {
      const l1s = sortNodesForStudy(state.graph.nodes.filter((n) => n.level === 1));
      const taxMode = (state.graph.summary || {}).taxonomy_mode || "step_subjects";
      const heading = taxMode === "step_subjects" ? "All Subjects" : "All Topics";
      let html = `
        <div class="grid-crumb-bar">
          <div class="grid-crumbs">
            <span>${heading} (${l1s.length})</span>
            ${searchHits ? `<span class="grid-tile-pill pill-recent">Search Highlight Active</span>` : ""}
          </div>
          <div class="grid-bar-actions">
            ${filterActive ? `<button class="neighbor-pill" id="grid-clear-filters" data-tip="Clear all active filters, tag highlights, legend filters, and search highlights.">Clear Filters</button>` : ""}
            ${l1s.length > 1 ? gridSortSelectHtml() : ""}
          </div>
        </div>
      `;

      if (!l1s.length) {
        const sum = state.graph.summary || {};
        html += `<div class="grid-empty">No mapped topics found in this deck.${sum.unmapped_cards ? ` (${sum.unmapped_cards.toLocaleString()} untagged cards exist — click the footer link to inspect them in Anki Browser.)` : ""}</div>`;
        elGridView.innerHTML = html;
        return;
      }

      html += `<div class="grid-subjects">`;
      for (const n of l1s) {
        const tot = Math.max(1, n.total);
        const wMat = (n.mature / tot) * 100;
        const wYng = (n.young / tot) * 100;
        const wNew = (n.new / tot) * 100;
        const wSusp = (n.suspended / tot) * 100;
        const badge = badgeFor(n);
        const dimCard = isFaded(n);
        const hitCard = searchHits && searchHits.has(n.id);
        const ovHitCard = hasActiveOverlays() && getOverlayCount(n.id) > 0;
        const activeCard = state.selectedNodeId === n.id;

        const children = sortNodesForStudy((n.children || []).map((id) => state.nodesById.get(id)).filter(Boolean)).slice(0, 12);
        let tilesHtml = "";
        for (const ch of children) {
          const ts = nodeTileStyle(ch, p);
          const grow = Math.max(1, Math.round(Math.sqrt(ch.total || 1)));
          const dimTile = !dimCard && isFaded(ch);
          const hitTile = searchHits && searchHits.has(ch.id);
          const ovHit = hasActiveOverlays() && getOverlayCount(ch.id) > 0;
          const weakDot = state.spotlight === "weak" && nodeHasWeak(ch);
          const dueDot = state.spotlight === "due" && (ch.due_cards || 0) > 0;
          tilesHtml += `<button class="grid-mini-tile ${ts.isSuspended ? "is-suspended" : ""} ${weakDot ? "has-weak-dot" : ""} ${dueDot ? "has-due-dot" : ""} ${ovHit ? "ov-hit" : ""} ${dimTile ? "dimmed" : ""} ${hitTile ? "search-hit" : ""}" data-grid-jump="${escHtml(ch.id)}" data-hover-node="${escHtml(ch.id)}" style="background-color:${ts.bg};color:${ts.fg};border-color:${ts.bd};flex-grow:${grow}">${escHtml(ch.label)}</button>`;
        }

        html += `
          <div class="grid-subj-card ${ovHitCard ? "ov-hit" : ""} ${dimCard ? "dimmed" : ""} ${hitCard ? "search-hit" : ""} ${activeCard ? "active" : ""}">
            <button class="grid-subj-head" data-grid-drill="${escHtml(n.id)}" data-hover-node="${escHtml(n.id)}">
              <div class="grid-subj-title-row">
                <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${escHtml(n.label)}</span>
                ${badge ? `<span class="grid-tile-pill ${badge.cls}">${escHtml(badge.text)}</span>` : `<span class="grid-subj-pct">${fmtPct(n.learned_pct)}</span>`}
              </div>
              <div class="compact-counts" style="margin:0">${n.total.toLocaleString()} ${plural(n.total, "card")} &middot; ${fmtPct(n.learned_pct)} learned</div>
              <div class="drill-bar" style="margin-top:2px">
                <div class="seg-mature" style="width:${wMat.toFixed(1)}%"></div>
                <div class="seg-young" style="width:${wYng.toFixed(1)}%"></div>
                <div class="seg-new" style="width:${wNew.toFixed(1)}%"></div>
                <div class="seg-susp" style="width:${wSusp.toFixed(1)}%"></div>
              </div>
            </button>
            ${tilesHtml ? `<div class="grid-mini-tiles">${tilesHtml}</div>` : ""}
          </div>
        `;
      }
      html += `</div>`;
      elGridView.innerHTML = html;
    } else {
      const ancestors = [];
      let curP = rootNode.parent_id;
      let s = 0;
      while (curP && state.nodesById.has(curP) && s++ < 6) {
        const anc = state.nodesById.get(curP);
        ancestors.unshift(anc);
        curP = anc.parent_id;
      }
      let crumbHtml = `<button class="crumb-btn" data-grid-drill="">All</button>`;
      for (const anc of ancestors) {
        crumbHtml += `<span class="crumb-sep">&rsaquo;</span><button class="crumb-btn" data-grid-drill="${escHtml(anc.id)}">${escHtml(anc.label)}</button>`;
      }
      crumbHtml += `<span class="crumb-sep">&rsaquo;</span><span>${escHtml(rootNode.label)}</span>`;

      const children = sortNodesForStudy((rootNode.children || []).map((id) => state.nodesById.get(id)).filter(Boolean));
      let tilesHtml = "";
      for (const ch of children) {
        const ts = nodeTileStyle(ch, p);
        const basis = Math.max(158, Math.min(340, 134 + Math.round(Math.sqrt(ch.total || 1) * 7.5)));
        const badge = badgeFor(ch);
        const dimTile = isFaded(ch);
        const hitTile = searchHits && searchHits.has(ch.id);
        const ovHit = hasActiveOverlays() && getOverlayCount(ch.id) > 0;
        const activeTile = state.selectedNodeId === ch.id;
        const hasKids = (ch.children || []).length > 0;
        const pillHtml = badge
          ? `<span class="grid-tile-pill ${badge.cls}">${escHtml(badge.text)}</span>`
          : "";
        tilesHtml += `
          <button class="grid-tile ${ts.isSuspended ? "is-suspended" : ""} ${ovHit ? "ov-hit" : ""} ${dimTile ? "dimmed" : ""} ${hitTile ? "search-hit" : ""} ${activeTile ? "active" : ""}" data-grid-jump="${escHtml(ch.id)}" data-hover-node="${escHtml(ch.id)}" style="background-color:${ts.bg};color:${ts.fg};border-color:${ts.bd};flex-basis:${basis}px">
            <div class="grid-tile-title">${escHtml(ch.label)}${hasKids ? " &rsaquo;" : ""}</div>
            <div class="grid-tile-meta" style="color:${ts.subFg};opacity:0.9">
              <span>${fmtPct(ch.learned_pct)} &middot; ${ch.total.toLocaleString()} ${plural(ch.total, "card")}</span>
              ${pillHtml}
            </div>
          </button>
        `;
      }

      elGridView.innerHTML = `
        <div class="grid-crumb-bar">
          <div class="grid-crumbs">${crumbHtml}</div>
          <div class="grid-bar-actions">
            ${filterActive ? `<button class="neighbor-pill" id="grid-clear-filters" data-tip="Clear all active filters, tag highlights, legend filters, and search highlights.">Clear Filters</button>` : ""}
            ${children.length > 1 ? gridSortSelectHtml() : ""}
            <button class="neighbor-pill" id="grid-open-2d" data-tip="Switch to the 2D Topic Map centered on ${escHtml(rootNode.label)} to inspect its Shared-Card Bridges.">View in 2D Map</button>
          </div>
        </div>
        <div class="grid-tiles">${tilesHtml || `<div class="grid-empty">No deeper subtopics inside this topic. Check the right panel for Level 4+ tags and sample cards.</div>`}</div>
      `;
    }

    if (shouldResetScroll) elGridView.scrollTop = 0;

    elGridView.querySelector("#grid-sort")?.addEventListener("change", (e) => {
      state.gridSort = e.target.value || "smart";
      e.target.blur();
      renderGridView();
    });
    elGridView.querySelector("#grid-clear-filters")?.addEventListener("click", clearAllFilters);
    elGridView.querySelector("#grid-open-2d")?.addEventListener("click", () => {
      setViewMode("2d");
      flyToNode(rootNode.id);
    });
    for (const btn of elGridView.querySelectorAll("[data-grid-drill]")) {
      btn.addEventListener("click", () => {
        const tid = btn.getAttribute("data-grid-drill") || null;
        hideToast();
        hideHoverCard();
        state.gridRootId = tid;
        // Clear subject focus if stepping out to All or an ancestor outside isolatedRootId
        if (state.isolatedRootId && tid !== state.isolatedRootId) {
          state.isolatedRootId = null;
          buildScene();
        }
        if (tid) {
          leavePathway();
          state.selectedNodeId = tid;
          state.selectedEdgeId = null;
          state.pathPickerOpen = false;
          state.inspectorTab = null;
          renderInspector();
        }
        renderDock();
        renderGridView();
      });
    }
    for (const btn of elGridView.querySelectorAll("[data-grid-jump]")) {
      btn.addEventListener("click", () => {
        hideHoverCard();
        const tid = btn.getAttribute("data-grid-jump");
        const targetNode = state.nodesById.get(tid);
        if (targetNode && (targetNode.children || []).length > 0) {
          state.gridRootId = tid;
        }
        flyToNode(tid);
      });
    }
    for (const el of elGridView.querySelectorAll("[data-hover-node]")) {
      el.addEventListener("mousemove", (ev) => {
        const nid = el.getAttribute("data-hover-node");
        const n = state.nodesById.get(nid);
        if (!n) return;
        const kidCount = (n.children || []).length;
        const hint = kidCount > 0
          ? `Click to drill into ${kidCount} ${plural(kidCount, "subtopic")} and inspect cards.`
          : "Click to inspect cards, deeper tags, and cross-topic connections.";
        showNodeHoverCard(n, ev.clientX, ev.clientY, hint);
      });
      el.addEventListener("mouseleave", hideHoverCard);
    }
  }

  // --- Chrome & HUD Status ---
  function updateChrome() {
    if (state.pathway) {
      const a = state.nodesById.get(state.pathway.fromId);
      const b = state.nodesById.get(state.pathway.toId);
      const hops = Math.max(0, state.pathway.steps.length - 1);
      elFocusLabel.textContent = `Pathway: ${a?.label || ""} → ${b?.label || ""} (${hops} ${plural(hops, "hop")})`;
      elHopPills.classList.add("hidden");
      elExitFocus.textContent = "Clear Path (Esc)";
      elFocusBanner.classList.remove("hidden");
    } else if (state.focusNodeId && state.nodesById.has(state.focusNodeId)) {
      const fn = state.nodesById.get(state.focusNodeId);
      const links = Math.max(0, state.sceneNodes.length - 1);
      elFocusLabel.textContent = `Focused: ${fn.label} (${state.localHops} ${plural(state.localHops, "hop")} · ${links} ${plural(links, "connected topic")})`;
      elHopPills.classList.remove("hidden");
      elHop1Btn.classList.toggle("active", state.localHops === 1);
      elHop2Btn.classList.toggle("active", state.localHops === 2);
      elExitFocus.textContent = "Exit Focus (Esc)";
      elFocusBanner.classList.remove("hidden");
    } else if (state.isolatedRootId && state.nodesById.has(state.isolatedRootId)) {
      const iso = state.nodesById.get(state.isolatedRootId);
      const totVis = state.sceneNodes.length;
      elFocusLabel.textContent = `Focused: ${iso.label} · ${totVis} ${plural(totVis, "topic")}`;
      elHopPills.classList.add("hidden");
      elExitFocus.textContent = "Exit Focus (Esc)";
      elFocusBanner.classList.remove("hidden");
    } else {
      elFocusBanner.classList.add("hidden");
    }

    for (const chip of elStateChips) {
      const s = chip.dataset.state;
      chip.classList.toggle("active", state.stateFilter === s);
      chip.classList.toggle("dimmed", Boolean(state.stateFilter && state.stateFilter !== s));
    }

    for (const btn of elViewBtns) {
      btn.classList.toggle("active", btn.dataset.view === state.viewMode);
    }
    if (elFitBtn) elFitBtn.classList.toggle("hidden", state.viewMode === "grid");
    elSpotlightSelect.classList.toggle("active-filter", state.spotlight !== "all");

    if (elOverlayBtn) {
      const ovCnt = state.activeOverlayIds.size;
      const ovLbl =
        ovCnt === 0
          ? "Tags"
          : ovCnt === 1
          ? trunc(getActiveOverlayLabel(), 18)
          : `Tags (${ovCnt})`;
      elOverlayBtn.textContent = ovLbl;
      elOverlayBtn.classList.toggle("active-filter", ovCnt > 0);
    }

    if (state.graph) {
      const sum = state.graph.summary;
      const topicCount = state.graph.nodes.length;
      const hint =
        state.viewMode === "grid"
          ? "Click to drill down · Esc steps back · Hatched = suspended"
          : state.viewMode === "3d"
          ? "Hover any topic to reveal bridges · Drag to orbit · Scroll to zoom"
          : "Hover any topic to reveal bridges · Drag to pan · Scroll to zoom";
      let statusPrefix = `${topicCount.toLocaleString()} ${plural(topicCount, "topic")} · ${sum.total_cards.toLocaleString()} ${plural(sum.total_cards, "card")} · ${fmtPct(sum.learned_pct)} learned`;

      const ovs = getActiveOverlays();
      const spLbl = spotlightLabelText();
      if (ovs.length === 1) {
        const ov = ovs[0];
        statusPrefix = spLbl
          ? `${ov.label} + ${spLbl}`
          : `${ov.label}: ${ov.total_cards.toLocaleString()} ${plural(ov.total_cards, "card")} highlighted`;
      } else if (ovs.length > 1) {
        statusPrefix = spLbl
          ? `${ovs.length} tags + ${spLbl}`
          : `${ovs.length} tags selected (${ovs.map((o) => o.label).join(", ")})`;
      } else if (state.spotlight === "due") {
        const dc = sum.due_cards || 0;
        statusPrefix = `${dc.toLocaleString()} ${plural(dc, "card")} due today across ${topicCount.toLocaleString()} ${plural(topicCount, "topic")}`;
      } else if (state.spotlight === "gaps") {
        statusPrefix = `${topicCount.toLocaleString()} ${plural(topicCount, "topic")} · ${sum.suspended.toLocaleString()} suspended`;
      } else if (state.spotlight === "weak") {
        const wc = sum.weak_cards || 0;
        statusPrefix = `${topicCount.toLocaleString()} ${plural(topicCount, "topic")} · ${wc.toLocaleString()} weak/lapsed ${plural(wc, "card")}`;
      } else if (state.spotlight === "recent_7d") {
        const r7 = sum.rev_7d || 0;
        statusPrefix = `${r7.toLocaleString()} ${plural(r7, "card")} reviewed in last 7 days`;
      } else if (state.spotlight === "recent_30d") {
        const r30 = sum.rev_30d || 0;
        statusPrefix = `${r30.toLocaleString()} ${plural(r30, "card")} reviewed in last 30 days`;
      }

      const clearHtml = (hasAnyActiveFilter() && state.viewMode !== "grid")
        ? ` <button type="button" class="hud-clear-filters" id="hud-clear-filters" data-tip="Clear all active filters and highlights.">Clear Filters</button>`
        : "";
      let unmappedHtml = "";
      if ((sum.unmapped_cards || 0) > 0 && sum.unmapped_query) {
        const uCnt = sum.unmapped_cards;
        unmappedHtml = ` <span>&middot;</span> <button type="button" class="hud-unmapped-link" id="hud-unmapped-btn" data-tip="Cards in this deck that don't carry a matching topic tag. Click to inspect them in Anki Browser.">${uCnt.toLocaleString()} untagged ${plural(uCnt, "card")} &#8599;</button>`;
      }

      elHudStats.innerHTML = `<span>${escHtml(statusPrefix)}</span>${clearHtml}${unmappedHtml}<span class="hud-hint-text"> &middot; ${escHtml(hint)}</span>`;
      elHudStats.querySelector("#hud-clear-filters")?.addEventListener("click", clearAllFilters);
      elHudStats.querySelector("#hud-unmapped-btn")?.addEventListener("click", () => {
        sendCmd("atlas:browser:" + sum.unmapped_query);
      });
      renderDock();
      renderGridView();
    }
  }

  // --- Camera & Navigation ---
  function fitCamera(immediate) {
    if (!state.sceneNodes.length) {
      state.cam = { yaw: 0.24, pitch: 0.16, dist: 900, tx: 0, ty: 0, tz: 0 };
      requestDraw();
      return;
    }
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity, minZ = Infinity, maxZ = -Infinity;
    for (const item of state.sceneNodes) {
      const pad = item.node.level === 1 && !state.focusNodeId ? 95 : 38;
      minX = Math.min(minX, item.x - pad);
      maxX = Math.max(maxX, item.x + pad);
      minY = Math.min(minY, item.y - pad);
      maxY = Math.max(maxY, item.y + pad);
      minZ = Math.min(minZ, item.z - pad);
      maxZ = Math.max(maxZ, item.z + pad);
    }
    const cx = (minX + maxX) / 2;
    const cy = (minY + maxY) / 2;
    const cz = (minZ + maxZ) / 2;
    const spanW = Math.max(220, maxX - minX);
    const spanH = Math.max(220, maxY - minY);

    const { left: dockPad, right: insPad } = panelPads(24);
    const usableW = Math.max(260, state.width - dockPad - insPad);
    const usableH = Math.max(240, state.height - 86);
    const distW = ((spanW * 0.52) * FOV) / (usableW * 0.44);
    const distH = ((spanH * 0.52) * FOV) / (usableH * 0.45);
    const dist = Math.max(360, distW, distH);

    const dest = {
      yaw: state.viewMode === "3d" ? (state.focusNodeId ? 0.18 : 0.24) : 0,
      pitch: state.viewMode === "3d" ? (state.focusNodeId ? 0.14 : 0.16) : 0,
      dist,
      tx: cx,
      ty: cy,
      tz: cz,
    };
    state.velYaw = 0;
    state.velPitch = 0;
    if (immediate) {
      state.cam = dest;
      state.targetCam = null;
      requestDraw();
    } else {
      state.targetCam = dest;
      requestDraw();
    }
  }

  function leavePathway() {
    if (!state.pathway) return;
    state.pathway = null;
    updateChrome();
  }

  function flyToNode(nodeId) {
    const node = state.nodesById.get(nodeId);
    if (!node) return;
    leavePathway();
    if (state.focusNodeId && !state.sceneById.has(nodeId)) {
      state.focusNodeId = null;
      buildScene();
    }
    if (state.isolatedRootId && !state.sceneById.has(nodeId)) {
      state.isolatedRootId = null;
      buildScene();
    }

    state.selectedNodeId = nodeId;
    state.selectedEdgeId = null;
    state.pathPickerOpen = false;
    state.inspectorTab = null;
    if ((node.children || []).length > 0) {
      state.gridRootId = nodeId;
    } else if (node.parent_id) {
      state.gridRootId = node.parent_id;
    } else {
      state.gridRootId = null;
    }
    keepMapStill(renderInspector);
    renderDock();
    if (state.viewMode === "grid") {
      renderGridView();
      return;
    }

    const item = state.sceneById.get(nodeId);
    if (!item) return;

    const targetDist =
      node.level === 1 ? Math.max(380, (node.lobe_r || 180) * 2.55) :
      node.level === 2 ? 420 :
      380;

    let yaw = state.cam.yaw;
    let pitch = state.cam.pitch;
    if (state.viewMode === "3d" && (Math.abs(item.x) + Math.abs(item.z) > 10)) {
      yaw = Math.atan2(item.x, item.z) * 0.45;
      pitch = Math.max(-0.45, Math.min(0.45, -item.y / 900));
    }

    state.velYaw = 0;
    state.velPitch = 0;
    state.targetCam = {
      yaw: state.viewMode === "3d" ? yaw : 0,
      pitch: state.viewMode === "3d" ? pitch : 0,
      dist: Math.min(state.cam.dist, targetDist),
      tx: item.x,
      ty: item.y,
      tz: item.z,
    };
    requestDraw();
  }

  function focusTopic(nodeId) {
    const node = state.nodesById.get(nodeId);
    if (!node) return;
    hideToast();
    state.pathway = null;
    state.selectedNodeId = nodeId;
    state.selectedEdgeId = null;
    state.pathPickerOpen = false;
    if ((node.children || []).length > 0) {
      state.focusNodeId = null;
      state.isolatedRootId = nodeId;
      state.gridRootId = nodeId;
    } else {
      state.isolatedRootId = null;
      state.focusNodeId = nodeId;
      if (state.viewMode === "grid") {
        state.viewMode = "2d";
        state.zMorph = 0.0;
        savePrefs();
      }
    }
    buildScene();
    renderInspector();
    if (state.viewMode !== "grid") fitCamera(false);
  }

  function isInside(id, rootId) {
    for (let n = state.nodesById.get(id); n; n = state.nodesById.get(n.parent_id)) if (n.id === rootId) return true;
    return false;
  }

  function clearFocusAll() {
    hideToast();
    const hadAny = Boolean(state.pathway || state.focusNodeId || state.isolatedRootId);
    state.pathway = null;
    state.focusNodeId = null;
    state.isolatedRootId = null;
    if (!hadAny) return;
    buildScene();
    renderInspector();
    if (state.viewMode !== "grid") fitCamera(false);
  }

  // --- Shortest Bridge Pathway Finder ---
  function findShortestPath(fromId, toId) {
    if (fromId === toId || !state.nodesById.has(fromId) || !state.nodesById.has(toId)) return null;
    const dist = new Map([[fromId, 0]]);
    const prev = new Map();
    const visited = new Set();
    const queue = [{ id: fromId, d: 0 }];

    while (queue.length > 0) {
      queue.sort((a, b) => a.d - b.d);
      const cur = queue.shift();
      if (visited.has(cur.id)) continue;
      visited.add(cur.id);
      if (cur.id === toId) break;

      for (const edge of state.allNodeEdges.get(cur.id) || []) {
        if (edge.kind === "concept") continue;
        const nb = edge.source === cur.id ? edge.target : edge.source;
        if (visited.has(nb)) continue;
        const cost = edge.kind === "shared" ? 1.0 - 0.35 * Math.min(1, edge.strength || 0) : 2.2;
        const nd = cur.d + cost;
        if (nd < (dist.get(nb) ?? Infinity)) {
          dist.set(nb, nd);
          prev.set(nb, { prevId: cur.id, edge });
          queue.push({ id: nb, d: nd });
        }
      }
    }

    if (!prev.has(toId)) return null;
    const steps = [];
    const nodeIds = new Set();
    const edgeIds = new Set();
    let cur = toId;
    let nextEdge = null;
    while (cur) {
      nodeIds.add(cur);
      steps.unshift({ node: state.nodesById.get(cur), edgeToNext: nextEdge });
      const pr = prev.get(cur);
      if (!pr) break;
      edgeIds.add(pr.edge.id);
      nextEdge = pr.edge;
      cur = pr.prevId;
    }
    return { fromId, toId, nodeIds, edgeIds, steps };
  }

  function tracePathway(fromId, toId) {
    const res = findShortestPath(fromId, toId);
    if (!res) {
      showToast("No shared-card or hierarchy pathway connects those two topics.");
      return false;
    }
    hideToast();
    state.focusNodeId = null;
    state.isolatedRootId = null;
    state.pathway = res;
    state.pathPickerOpen = false;
    state.selectedNodeId = fromId;
    state.selectedEdgeId = null;
    if (state.viewMode === "grid") setViewMode("2d");
    buildScene();
    renderInspector();

    const items = Array.from(res.nodeIds).map((id) => state.sceneById.get(id)).filter(Boolean);
    if (items.length > 0) {
      let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity, minZ = Infinity, maxZ = -Infinity;
      for (const it of items) {
        minX = Math.min(minX, it.x - 60); maxX = Math.max(maxX, it.x + 60);
        minY = Math.min(minY, it.y - 60); maxY = Math.max(maxY, it.y + 60);
        minZ = Math.min(minZ, it.z - 60); maxZ = Math.max(maxZ, it.z + 60);
      }
      const { left: dockPad, right: insPad } = panelPads(24);
      const usableW = Math.max(260, state.width - dockPad - insPad);
      const usableH = Math.max(240, state.height - 86);
      const distW = ((Math.max(240, maxX - minX) * 0.55) * FOV) / (usableW * 0.44);
      const distH = ((Math.max(240, maxY - minY) * 0.55) * FOV) / (usableH * 0.45);
      state.targetCam = {
        yaw: state.viewMode === "3d" ? state.cam.yaw : 0,
        pitch: state.viewMode === "3d" ? state.cam.pitch : 0,
        dist: Math.max(380, distW, distH),
        tx: (minX + maxX) / 2,
        ty: (minY + maxY) / 2,
        tz: (minZ + maxZ) / 2,
      };
    }
    requestDraw();
    return true;
  }

  // --- Calm 2D / 3D Canvas Renderer (Cluster Rings + Local-First Bridges + Bridge Count Pills) ---
  function panelPads(closed) {
    return {
      left: state.dockOpen ? elSubjectDock.offsetLeft + elSubjectDock.offsetWidth : closed,
      right: !elInspector.classList.contains("hidden") ? state.width - elInspector.offsetLeft : closed,
    };
  }

  // Opening or closing a side panel moves the free area's center. Shift the camera by the same amount so the
  // map stays put under the pointer, and glide only if the chosen dot would end up behind the panel.
  function keepMapStill(change, dotId) {
    const before = getScreenCenter().cx;
    change();
    if (state.viewMode === "grid") return;
    const dot = dotId ? state.sceneById.get(dotId) : null;
    const slide = (cam, px) => {
      const world = (px * ((dot && dot.camZ) || cam.dist)) / FOV; // dots nearer than the center move more
      return { ...cam, tx: cam.tx + world * Math.cos(cam.yaw), tz: cam.tz - world * Math.sin(cam.yaw) };
    };
    const moved = getScreenCenter().cx - before;
    if (moved) {
      state.cam = slide(state.cam, moved);
      if (state.targetCam) state.targetCam = slide(state.targetCam, moved);
    }
    if (dot && !elInspector.classList.contains("hidden") && !state.targetCam) {
      const hiddenBy = dot.sx - (elInspector.offsetLeft - 48);
      if (hiddenBy > 0) state.targetCam = slide(state.cam, hiddenBy);
    }
    requestDraw();
  }

  function getScreenCenter() {
    const { left: leftPad, right: rightPad } = panelPads(12);
    return {
      cx: leftPad + (state.width - leftPad - rightPad) / 2,
      cy: state.height / 2,
    };
  }

  function projectScene() {
    const cosY = Math.cos(state.cam.yaw);
    const sinY = Math.sin(state.cam.yaw);
    const cosP = Math.cos(state.cam.pitch);
    const sinP = Math.sin(state.cam.pitch);
    const { cx, cy } = getScreenCenter();
    const zm = state.zMorph;

    for (const item of state.sceneNodes) {
      const dx = item.x - state.cam.tx;
      const dy = item.y - state.cam.ty;
      const dz = (item.z - state.cam.tz) * zm;

      const x1 = dx * cosY - dz * sinY;
      const z1 = dx * sinY + dz * cosY;
      const y2 = dy * cosP - z1 * sinP;
      const z2 = dy * sinP + z1 * cosP;

      const camZ = state.cam.dist + z2;
      if (camZ < 50) {
        item.visible = false;
        item.camZ = camZ;
        continue;
      }
      const scale = FOV / camZ;
      item.visible = true;
      item.camZ = camZ;
      item.scale = scale;
      item.sx = cx + x1 * scale;
      item.sy = cy + y2 * scale;
      item.drawR = Math.max(2.0, item.baseR * Math.pow(scale, 0.74));
    }
  }

  let drawQueued = false;
  function requestDraw() {
    if (!drawQueued) {
      drawQueued = true;
      requestAnimationFrame(drawFrame);
    }
  }

  function stepAnimation() {
    let keep = false;
    const wantMorph = state.viewMode === "3d" ? 1.0 : 0.0;
    if (Math.abs(state.zMorph - wantMorph) > 0.005) {
      state.zMorph += (wantMorph - state.zMorph) * 0.2;
      keep = true;
    } else {
      state.zMorph = wantMorph;
    }

    if (state.targetCam) {
      const t = state.targetCam;
      const k = 0.22;
      state.cam.yaw += (t.yaw - state.cam.yaw) * k;
      state.cam.pitch += (t.pitch - state.cam.pitch) * k;
      state.cam.dist += (t.dist - state.cam.dist) * k;
      state.cam.tx += (t.tx - state.cam.tx) * k;
      state.cam.ty += (t.ty - state.cam.ty) * k;
      state.cam.tz += (t.tz - state.cam.tz) * k;
      if (
        Math.abs(t.yaw - state.cam.yaw) < 0.003 &&
        Math.abs(t.pitch - state.cam.pitch) < 0.003 &&
        Math.abs(t.dist - state.cam.dist) < 1.5 &&
        Math.abs(t.tx - state.cam.tx) < 0.8 &&
        Math.abs(t.ty - state.cam.ty) < 0.8 &&
        Math.abs(t.tz - state.cam.tz) < 0.8
      ) {
        state.cam = t;
        state.targetCam = null;
      } else {
        keep = true;
      }
    } else if (!state.pointerDown && (Math.abs(state.velYaw) > 0.0004 || Math.abs(state.velPitch) > 0.0004)) {
      state.cam.yaw += state.velYaw;
      state.cam.pitch = Math.max(-1.35, Math.min(1.35, state.cam.pitch + state.velPitch));
      state.velYaw *= 0.88;
      state.velPitch *= 0.88;
      keep = true;
    }

    return keep;
  }

  function drawFrame() {
    drawQueued = false;
    if (state.viewMode === "grid") return;
    const keepAnimating = stepAnimation();
    const p = getPaletteSpec();
    const w = state.width;
    const h = state.height;

    projectScene();

    ctx.save();
    ctx.setTransform(state.dpr, 0, 0, state.dpr, 0, 0);
    ctx.fillStyle = p.bg;
    ctx.fillRect(0, 0, w, h);

    if (!state.sceneNodes.length) {
      ctx.fillStyle = p.textMuted;
      ctx.font = '500 13px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';
      ctx.textAlign = "center";
      ctx.fillText("No mapped topics in this deck.", w / 2, h / 2);
      ctx.restore();
      return;
    }

    const activeFocusId = state.hoveredNodeId || state.selectedNodeId;
    const isScopedFocus = Boolean(state.focusNodeId || state.isolatedRootId);
    const connectedIds = new Set();
    if (state.pathway) {
      for (const id of state.pathway.nodeIds) connectedIds.add(id);
    } else if (activeFocusId) {
      connectedIds.add(activeFocusId);
      for (const se of state.sceneEdges) {
        if (se.a.node.id === activeFocusId) connectedIds.add(se.b.node.id);
        if (se.b.node.id === activeFocusId) connectedIds.add(se.a.node.id);
      }
    }

    const nearZ = Math.max(80, state.cam.dist - 540);
    const zSpan = 1080;
    function depthFade(camZ) {
      if (state.zMorph < 0.05) return 1.0;
      const t = Math.max(0, Math.min(1, (camZ - nearZ) / zSpan));
      return 1.0 - t * 0.55;
    }

    const filterActive = hasAnyActiveFilter();
    state.drawnBridgePills = [];

    // 1. Calm Edges: Hierarchy lines always subtle; Shared-Card Bridges light up on hover/select/Focus/Pathway
    const labeledBridges = [];
    for (const se of state.sceneEdges) {
      const { edge, a, b } = se;
      if (!a.visible || !b.visible) continue;

      const isPathEdge = Boolean(state.pathway && state.pathway.edgeIds.has(edge.id));
      const isSel = state.selectedEdgeId === edge.id || state.hoveredEdgeId === edge.id;
      const touchesActive = !state.pathway && activeFocusId && (a.node.id === activeFocusId || b.node.id === activeFocusId);

      if (edge.kind === "shared" && !isPathEdge && !touchesActive && !isSel && !isScopedFocus) {
        se.cx = undefined;
        continue;
      }

      let alpha = 1.0;
      if (state.pathway) {
        alpha = isPathEdge ? 0.95 : 0.03;
      } else if (activeFocusId) {
        alpha = touchesActive || isSel ? 0.88 : 0.05;
      } else if (filterActive) {
        alpha = nodeMatchesFilter(a.node) && nodeMatchesFilter(b.node) ? 0.55 : 0.04;
      } else {
        alpha = depthFade((a.camZ + b.camZ) * 0.5) * (edge.kind === "shared" ? 0.45 : 0.85);
      }

      if (alpha <= 0.015) {
        se.cx = undefined;
        continue;
      }

      if (edge.kind === "tree" && !isPathEdge) {
        se.cx = undefined;
        ctx.save();
        ctx.globalAlpha = alpha;
        ctx.beginPath();
        ctx.moveTo(a.sx, a.sy);
        ctx.lineTo(b.sx, b.sy);
        ctx.strokeStyle = touchesActive ? p.treeEdgeHi : p.treeEdge;
        ctx.lineWidth = touchesActive ? 1.3 : 0.85;
        ctx.stroke();
        ctx.restore();
      } else {
        const mx = (a.sx + b.sx) / 2;
        const my = (a.sy + b.sy) / 2;
        const dx = b.sx - a.sx;
        const dy = b.sy - a.sy;
        const dist = Math.hypot(dx, dy) || 1;
        const bend = Math.min(34, dist * 0.075);
        const cx = mx - (dy / dist) * bend;
        const cy = my + (dx / dist) * bend;
        se.cx = cx;
        se.cy = cy;

        ctx.save();
        ctx.globalAlpha = alpha;
        ctx.beginPath();
        ctx.moveTo(a.sx, a.sy);
        ctx.quadraticCurveTo(cx, cy, b.sx, b.sy);
        ctx.strokeStyle = isPathEdge ? p.pathEdge : p.sharedEdgeHi;
        ctx.lineWidth = isPathEdge ? 2.4 : touchesActive || isSel ? 1.5 + edge.strength * 1.0 : 1.0;
        ctx.stroke();
        ctx.restore();

        if (edge.kind === "shared" && edge.shared > 0 && (isSel || touchesActive || isPathEdge) && dist >= 72) {
          labeledBridges.push({
            se,
            priority: isSel ? 1e6 : (isPathEdge ? 1e5 : edge.shared),
            ax: a.sx,
            ay: a.sy,
            cx,
            cy,
            bx: b.sx,
            by: b.sy,
            label: `${edge.shared} ${plural(edge.shared, "card")}`,
            highlight: isSel || isPathEdge,
          });
        }
      }
    }

    // 2. Depth-Sorted Crisp Nodes (zero neon halos)
    const visibleItems = state.sceneNodes.filter(
      (it) => it.visible && it.sx > -60 && it.sx < w + 60 && it.sy > -60 && it.sy < h + 60
    );
    visibleItems.sort((a, b) => b.camZ - a.camZ);

    for (const item of visibleItems) {
      const { node, sx, sy, drawR, camZ } = item;
      const isSel = state.selectedNodeId === node.id;
      const isHov = state.hoveredNodeId === node.id;
      const isConn = (state.pathway || activeFocusId) && connectedIds.has(node.id);

      let alpha = depthFade(camZ);
      if (state.pathway) {
        alpha = connectedIds.has(node.id) ? 1.0 : 0.10;
      } else if (activeFocusId) {
        alpha = isConn ? 1.0 : 0.12;
      } else if (filterActive) {
        alpha = nodeMatchesFilter(node) ? Math.max(0.88, alpha) : 0.12;
      }

      const isSusp = isNodePredominantlySuspended(node);
      const fillCol = isSusp ? p.suspFill : nodeDotColor(node, p);

      ctx.save();
      ctx.globalAlpha = alpha;

      const showOverlayRing = hasActiveOverlays() && getOverlayCount(node.id) > 0;
      if (showOverlayRing && alpha > 0.45) {
        ctx.beginPath();
        ctx.arc(sx, sy, drawR + 3.2, 0, Math.PI * 2);
        ctx.strokeStyle = p.overlayColor;
        ctx.lineWidth = 1.8;
        ctx.stroke();
      } else if (isSusp && alpha > 0.4) {
        ctx.beginPath();
        ctx.arc(sx, sy, drawR + 2.2, 0, Math.PI * 2);
        ctx.setLineDash([3, 2.5]);
        ctx.strokeStyle = p.suspStroke;
        ctx.lineWidth = 1.35;
        ctx.stroke();
        ctx.setLineDash([]);
      }

      ctx.beginPath();
      ctx.arc(sx, sy, drawR, 0, Math.PI * 2);
      ctx.fillStyle = fillCol;
      ctx.fill();

      ctx.strokeStyle = isSel || isHov || (state.pathway && connectedIds.has(node.id))
        ? p.selectedRing
        : (isSusp ? p.suspStroke : "rgba(0,0,0,0.18)");
      ctx.lineWidth = isSel ? 2.2 : isHov ? 1.6 : 0.9;
      ctx.stroke();

      // Corner indicator pip for Weak / Due filters
      if (state.spotlight === "weak" && nodeHasWeak(node) && alpha > 0.5) {
        ctx.beginPath();
        ctx.arc(sx + drawR * 0.72, sy - drawR * 0.72, Math.max(2.2, drawR * 0.28), 0, Math.PI * 2);
        ctx.fillStyle = p.weakColor;
        ctx.fill();
      } else if (state.spotlight === "due" && (node.due_cards || 0) > 0 && alpha > 0.5) {
        ctx.beginPath();
        ctx.arc(sx + drawR * 0.72, sy - drawR * 0.72, Math.max(2.2, drawR * 0.28), 0, Math.PI * 2);
        ctx.fillStyle = p.dueColor;
        ctx.fill();
      }

      ctx.restore();
    }

    // 3. Collision-Culled Labels + Bridge Count Pills on Active Bridges
    const placedBoxes = drawCleanLabels(p, activeFocusId, connectedIds, depthFade);
    drawBridgePills(p, labeledBridges, placedBoxes);

    ctx.restore();
    if (keepAnimating) requestDraw();
  }

  function roundedRectPath(x, y, w, h, r) {
    const rad = Math.min(r, w / 2, h / 2);
    if (typeof ctx.roundRect === "function") {
      ctx.roundRect(x, y, w, h, rad);
      return;
    }
    ctx.moveTo(x + rad, y);
    ctx.lineTo(x + w - rad, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + rad);
    ctx.lineTo(x + w, y + h - rad);
    ctx.quadraticCurveTo(x + w, y + h, x + w - rad, y + h);
    ctx.lineTo(x + rad, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - rad);
    ctx.lineTo(x, y + rad);
    ctx.quadraticCurveTo(x, y, x + rad, y);
    ctx.closePath();
  }

  function drawBridgePills(p, bridges, placedBoxes) {
    if (!bridges.length) return;
    bridges.sort((a, b) => b.priority - a.priority);
    const pads = panelPads(8);
    const minX = pads.left + 42;
    const maxX = state.width - pads.right - 42;
    const minY = 26;
    const maxY = state.height - 26;
    if (maxX <= minX) return;

    ctx.save();
    ctx.font = '600 10px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    const tSamples = [0.5, 0.36, 0.64, 0.24, 0.76, 0.15, 0.85];
    let drawn = 0;
    for (const b of bridges) {
      if (drawn >= 6) break;
      const tw = ctx.measureText(b.label).width;
      const pw = tw + 12;
      const ph = 17;
      let chosen = null;
      for (const t of tSamples) {
        const u = 1 - t;
        const px = u * u * b.ax + 2 * u * t * b.cx + t * t * b.bx;
        const py = u * u * b.ay + 2 * u * t * b.cy + t * t * b.by;
        if (px < minX || px > maxX || py < minY || py > maxY) continue;
        const box = { x1: px - pw / 2 - 3, y1: py - ph / 2 - 3, x2: px + pw / 2 + 3, y2: py + ph / 2 + 3 };
        let hit = false;
        for (const pb of placedBoxes) {
          if (box.x1 < pb.x2 && box.x2 > pb.x1 && box.y1 < pb.y2 && box.y2 > pb.y1) {
            hit = true;
            break;
          }
        }
        if (!hit) {
          chosen = { px, py, box };
          break;
        }
      }
      if (!chosen) continue;
      placedBoxes.push(chosen.box);
      drawn++;

      const x = chosen.px - pw / 2;
      const y = chosen.py - ph / 2;
      state.drawnBridgePills.push({ se: b.se, x1: x - 2, y1: y - 2, x2: x + pw + 2, y2: y + ph + 2 });
      const r = 8.5;
      ctx.beginPath();
      roundedRectPath(x, y, pw, ph, r);
      ctx.fillStyle = p.surface;
      ctx.fill();
      ctx.strokeStyle = b.highlight ? p.sharedEdgeHi : p.border;
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.fillStyle = b.highlight ? p.sharedEdgeHi : p.textMuted;
      ctx.fillText(b.label, chosen.px, chosen.py + 0.5);
    }
    ctx.restore();
  }

  function drawCleanLabels(p, activeFocusId, connectedIds, depthFade) {
    const placedBoxes = [];

    function intersectsAny(box) {
      for (const b of placedBoxes) {
        if (box.x1 < b.x2 && box.x2 > b.x1 && box.y1 < b.y2 && box.y2 > b.y1) return true;
      }
      return false;
    }

    function tryDrawText(item, opts) {
      if (!item.visible) return false;
      const sx = item.sx;
      const sy = item.sy;
      if (sx < 30 || sx > state.width - 30 || sy < 20 || sy > state.height - 20) return false;

      const text = opts.text;
      const sub = opts.sub || "";
      const fontSize = opts.fontSize;
      const fontWeight = opts.fontWeight || 600;
      ctx.font = `${fontWeight} ${fontSize}px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif`;
      const tw = ctx.measureText(text).width;
      let subW = 0;
      if (sub) {
        ctx.font = `500 ${Math.max(9.5, fontSize - 2)}px -apple-system, sans-serif`;
        subW = ctx.measureText(sub).width;
      }
      const boxW = Math.max(tw, subW) + 8;
      const boxH = fontSize + (sub ? fontSize : 2);
      const topY = opts.above ? sy - item.drawR - boxH - 4 : sy + item.drawR + 5;
      const pad = 7;

      const box = { x1: sx - boxW / 2 - pad, y1: topY - pad, x2: sx + boxW / 2 + pad, y2: topY + boxH + pad };
      if (!opts.force && intersectsAny(box)) return false;
      placedBoxes.push(box);

      ctx.save();
      ctx.globalAlpha = opts.alpha ?? 1.0;
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.lineJoin = "round";

      ctx.font = `${fontWeight} ${fontSize}px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif`;
      ctx.strokeStyle = p.haloStroke;
      ctx.lineWidth = 4;
      ctx.strokeText(text, sx, topY);
      ctx.fillStyle = opts.color || p.text;
      ctx.fillText(text, sx, topY);

      if (sub) {
        ctx.font = `500 ${Math.max(9.5, fontSize - 2)}px -apple-system, sans-serif`;
        ctx.lineWidth = 3.5;
        ctx.strokeText(sub, sx, topY + fontSize + 2);
        ctx.fillStyle = p.textMuted;
        ctx.fillText(sub, sx, topY + fontSize + 2);
      }
      ctx.restore();
      return true;
    }

    if (state.pathway) {
      for (let i = 0; i < state.pathway.steps.length; i++) {
        const st = state.pathway.steps[i];
        const item = state.sceneById.get(st.node.id);
        if (!item) continue;
        tryDrawText(item, {
          text: `${i + 1}. ${trunc(st.node.label, 28)}`,
          fontSize: 11.5,
          fontWeight: 700,
          above: true,
          force: i === 0 || i === state.pathway.steps.length - 1,
        });
      }
      return placedBoxes;
    }

    if (activeFocusId || state.focusNodeId) {
      const centerId = state.hoveredNodeId || state.selectedNodeId || state.focusNodeId;
      const centerItem = state.sceneById.get(centerId);
      if (centerItem) {
        const ovCnt = getOverlayCount(centerItem.node.id);
        const sub = hasActiveOverlays()
          ? `${ovCnt} tagged · ${centerItem.node.total} cards`
          : `${fmtPct(centerItem.node.learned_pct)} learned · ${centerItem.node.total} cards`;
        tryDrawText(centerItem, {
          text: trunc(centerItem.node.label, 34),
          sub,
          fontSize: 12.5,
          fontWeight: 700,
          above: true,
          force: true,
        });
      }
      const nbItems = state.sceneNodes
        .filter((it) => it.visible && it.node.id !== centerId && connectedIds.has(it.node.id))
        .sort((a, b) => a.camZ - b.camZ || b.node.total - a.node.total);
      let count = 0;
      for (const item of nbItems) {
        if (tryDrawText(item, { text: trunc(item.node.label, 28), fontSize: 11, fontWeight: 600 })) {
          count++;
          if (count >= 16 && !state.focusNodeId) break;
        }
      }
      return placedBoxes;
    }

    const dist = state.cam.dist;
    if (dist > 760 && !state.isolatedRootId) {
      const l1Items = state.sceneNodes
        .filter((it) => it.visible && it.node.level === 1)
        .sort((a, b) => a.camZ - b.camZ);
      for (const item of l1Items) {
        const n = item.node;
        const baseAlpha = Math.max(0.48, depthFade(item.camZ));
        let sub = fmtPct(n.learned_pct);
        let hasMatch = true;
        if (hasActiveOverlays()) {
          const ovCnt = getOverlayCount(n.id);
          sub = ovCnt > 0 ? `${ovCnt} tagged` : "";
          hasMatch = ovCnt > 0;
        } else if (state.spotlight === "due") {
          const dc = n.due_cards || 0;
          sub = dc > 0 ? `${dc} due` : "";
          hasMatch = dc > 0;
        } else if (state.spotlight === "gaps") {
          sub = n.suspended > 0 ? `${n.suspended} susp` : "";
          hasMatch = n.suspended > 0;
        } else if (state.spotlight === "weak") {
          const wc = n.weak_cards || 0;
          sub = wc > 0 ? `${wc} weak` : "";
          hasMatch = wc > 0;
        } else if (state.spotlight === "recent_7d") {
          const r7 = n.rev_7d || 0;
          sub = r7 > 0 ? `${r7} rev` : "";
          hasMatch = r7 > 0;
        } else if (state.spotlight === "recent_30d") {
          const r30 = n.rev_30d || 0;
          sub = r30 > 0 ? `${r30} rev` : "";
          hasMatch = r30 > 0;
        }
        tryDrawText(item, {
          text: trunc(n.label, 28),
          sub,
          fontSize: 12,
          fontWeight: 650,
          above: true,
          alpha: hasMatch ? baseAlpha : Math.min(baseAlpha, 0.3),
        });
      }
    } else if (dist > 410 || state.isolatedRootId) {
      const l1Items = state.sceneNodes
        .filter((it) => it.visible && (it.node.level === 1 || it.isExternal))
        .sort((a, b) => a.camZ - b.camZ);
      for (const item of l1Items) {
        tryDrawText(item, {
          text: item.isExternal ? trunc(item.node.label, 24) : item.node.label,
          fontSize: item.isExternal ? 10.5 : 11.5,
          fontWeight: item.isExternal ? 600 : 700,
          above: true,
          alpha: Math.max(item.isExternal ? 0.68 : 0.55, depthFade(item.camZ) * 0.9),
        });
      }
      const l2Items = state.sceneNodes
        .filter((it) => it.visible && !it.isExternal && it.node.level === 2 && it.camZ < state.cam.dist + 180)
        .sort((a, b) => a.camZ - b.camZ || b.node.total - a.node.total);
      for (const item of l2Items) {
        tryDrawText(item, {
          text: trunc(item.node.label, 26),
          fontSize: 11,
          fontWeight: 600,
          alpha: Math.max(0.42, depthFade(item.camZ)),
        });
      }
    } else {
      const l1Items = state.sceneNodes
        .filter((it) => it.visible && it.node.level === 1)
        .sort((a, b) => a.camZ - b.camZ);
      for (const item of l1Items) {
        tryDrawText(item, {
          text: trunc(item.node.label, 28),
          fontSize: 12,
          fontWeight: 700,
          above: true,
          alpha: Math.max(0.6, depthFade(item.camZ)),
        });
      }
      const l2Items = state.sceneNodes
        .filter((it) => it.visible && it.node.level === 2 && it.camZ < state.cam.dist + 160)
        .sort((a, b) => a.camZ - b.camZ);
      for (const item of l2Items) {
        tryDrawText(item, {
          text: trunc(item.node.label, 26),
          fontSize: 11.5,
          fontWeight: 650,
          above: true,
          alpha: Math.max(0.48, depthFade(item.camZ)),
        });
      }
      const l3Items = state.sceneNodes
        .filter((it) => it.visible && it.node.level === 3 && it.camZ < state.cam.dist + 110)
        .sort((a, b) => a.camZ - b.camZ || b.node.total - a.node.total);
      for (const item of l3Items) {
        tryDrawText(item, {
          text: trunc(item.node.label, 26),
          fontSize: 10.5,
          fontWeight: 500,
          alpha: Math.max(0.42, depthFade(item.camZ)),
        });
      }
    }
    return placedBoxes;
  }

  // --- Hit Testing ---
  function hitNodeScreen(sx, sy) {
    let best = null;
    let bestD = Infinity;
    for (const item of state.sceneNodes) {
      if (!item.visible) continue;
      const r = Math.max(6, (item.drawR || 4) + 5);
      const d = Math.hypot(sx - item.sx, sy - item.sy);
      if (d > r) continue;
      // The closest center wins; when two are practically on top of each other, the one in front
      if (d < bestD - 0.75 || (d < bestD + 0.75 && best && item.camZ < best.camZ)) {
        best = item;
        bestD = d;
      }
    }
    return best;
  }

  function distToQuadBezier(px, py, ax, ay, cx, cy, bx, by) {
    let minD2 = Infinity;
    for (let t = 0; t <= 1; t += 0.1) {
      const u = 1 - t;
      const qx = u * u * ax + 2 * u * t * cx + t * t * bx;
      const qy = u * u * ay + 2 * u * t * cy + t * t * by;
      const d2 = (px - qx) * (px - qx) + (py - qy) * (py - qy);
      if (d2 < minD2) minD2 = d2;
    }
    return Math.sqrt(minD2);
  }

  function hitEdgeScreen(sx, sy) {
    for (const pill of state.drawnBridgePills) {
      if (sx >= pill.x1 && sx <= pill.x2 && sy >= pill.y1 && sy <= pill.y2) {
        return pill.se;
      }
    }
    let best = null;
    let bestDist = 10;
    for (const se of state.sceneEdges) {
      if (se.edge.kind !== "shared" || se.cx === undefined) continue;
      if (!se.a.visible || !se.b.visible) continue;
      const d = distToQuadBezier(sx, sy, se.a.sx, se.a.sy, se.cx, se.cy, se.b.sx, se.b.sy);
      if (d < bestDist) {
        bestDist = d;
        best = se;
      }
    }
    return best;
  }

  // --- Inspector ---

  function renderInspector() {
    const wasHidden = elInspector.classList.contains("hidden");
    let nextKey = null;
    if (state.pathway) {
      nextKey = `pw:${state.pathway.fromId}->${state.pathway.toId}`;
      renderPathwayInspector();
    } else if (state.selectedEdgeId) {
      const se = state.sceneEdges.find((x) => x.edge.id === state.selectedEdgeId);
      if (se) {
        nextKey = `edge:${se.edge.id}`;
        renderEdgeInspector(se.edge);
      } else {
        elInspector.classList.add("hidden");
      }
    } else if (state.selectedNodeId && state.nodesById.has(state.selectedNodeId)) {
      nextKey = `node:${state.selectedNodeId}`;
      renderNodeInspector(state.nodesById.get(state.selectedNodeId));
    } else {
      elInspector.classList.add("hidden");
    }
    if (nextKey !== state.lastInspectorKey) {
      elInsBody.scrollTop = 0;
      state.lastInspectorKey = nextKey;
    }
    if (elGridView) {
      elGridView.classList.toggle("has-inspector", !elInspector.classList.contains("hidden"));
    }
    if (wasHidden && !elInspector.classList.contains("hidden")) state.panelOpenedTs = Date.now();
  }

  // --- Study / Practice (one button, one small menu) ---
  const DECK_WORDS = {
    study: { name: "Study", line: "Real reviews. Your answers count and set each card's next due date." },
    practice: { name: "Practice", line: "Extra practice. Your answers don't change any due dates." },
  };

  function deckSum(kinds, slots) {
    const c = state.deckCounts.get(state.deckTarget?.query);
    if (!c) return 0;
    let n = 0;
    for (const k of kinds) for (const i of slots) n += (c[k] || [])[i] || 0;
    return n;
  }

  function deckScopeCount(scope) {
    const m = state.deckMenu;
    const kinds = scope === "all" ? ["due", "new", "later"] : [scope];
    return deckSum(kinds, m.hy ? (m.susp ? [1, 3] : [1]) : m.susp ? [0, 2] : [0]);
  }

  function deckTotal() {
    const t = state.deckTarget;
    const m = state.deckMenu;
    if (!t || !m) return 0;
    const n = state.deckCounts.has(t.query) ? deckScopeCount(m.scope) : t.guess;
    const lim = parseInt(m.limit, 10);
    return lim > 0 ? Math.min(lim, n) : n;
  }

  function setDeckTarget(target) {
    state.deckTarget = target;
    if (!state.deckMenu || state.deckMenu.key !== target.key) {
      state.deckMenu = { key: target.key, open: false, scope: target.scope || "all", susp: Boolean(target.allSuspended), suspSet: false, hy: false, limit: "" };
    }
    if (state.deckCounts.has(target.query)) tickSuspendedIfOnlyChoice();
    else sendCmd("atlas:deck_counts:" + JSON.stringify({ key: target.query, query: target.query }));
  }

  function tickSuspendedIfOnlyChoice() {
    const m = state.deckMenu;
    const every = ["due", "new", "later"];
    const c = state.deckCounts.get(state.deckTarget?.query);
    if (m && c && !m.suspSet && !c.buried && !c.held && deckSum(every, [0]) === 0 && deckSum(every, [2]) > 0) m.susp = true;
  }

  function deckButtonHtml(second) {
    return `
      <div class="action-row deck-row-anchor">
        <div class="split-btn-wrap" id="deck-split">
          <button class="act-btn primary split-main" id="deck-go"></button>
          <button class="act-btn primary split-caret" id="deck-caret" aria-haspopup="true" aria-expanded="false" aria-label="Study and Practice choices" data-tip="Choose Study or Practice, which cards, and how many.">&#9662;</button>
        </div>
        ${second}
        <div class="deck-menu hidden" id="deck-menu" role="dialog" aria-label="Study and Practice choices">
          <div class="segmented deck-modes" role="radiogroup" aria-label="Do answers count?">
            <button type="button" class="seg-btn" role="radio" data-deck-mode="study" data-tip="${escHtml(DECK_WORDS.study.line)}">Study</button>
            <button type="button" class="seg-btn" role="radio" data-deck-mode="practice" data-tip="${escHtml(DECK_WORDS.practice.line)}">Practice</button>
          </div>
          <div class="deck-line" id="deck-line"></div>
          <div role="radiogroup" aria-label="Which cards">
            <button type="button" class="deck-opt" role="radio" data-deck-scope="all" data-tip="All of these cards, with due cards first."><i class="opt-mark"></i><span>${escHtml(state.deckTarget.allWord || "All cards")}</span><b></b></button>
            <button type="button" class="deck-opt" role="radio" data-deck-scope="due" data-tip="Only cards that are due today or overdue."><i class="opt-mark"></i><span>Due only</span><b></b></button>
            <button type="button" class="deck-opt" role="radio" data-deck-scope="new" data-tip="Only cards you have never studied."><i class="opt-mark"></i><span>New only</span><b></b></button>
          </div>
          <div class="menu-divider"></div>
          <button type="button" class="deck-opt" role="checkbox" data-deck-check="hy" data-tip="Only cards tagged high yield."><i class="opt-mark box"></i><span>High yield only</span><b></b></button>
          <button type="button" class="deck-opt" role="checkbox" data-deck-check="susp" data-tip="Borrow this topic's suspended cards for this deck."><i class="opt-mark box"></i><span>Include suspended<small id="deck-susp-note"></small></span><b></b></button>
          <label class="deck-opt deck-limit" data-tip="Low on energy? Type a number to do only that many. Leave it empty for all of them."><span>How many</span><input id="deck-limit" type="text" inputmode="numeric" maxlength="4" placeholder="All" autocomplete="off" /></label>
          <div class="deck-line hidden" id="deck-left-out"></div>
          <button type="button" class="act-btn primary deck-start" id="deck-start"></button>
        </div>
      </div>`;
  }

  function syncDeckUi() {
    const menu = document.getElementById("deck-menu");
    const m = state.deckMenu;
    if (!menu || !m) return;
    const words = DECK_WORDS[state.deckMode];
    const n = deckTotal();
    const go = document.getElementById("deck-go");
    const start = document.getElementById("deck-start");
    const caret = document.getElementById("deck-caret");
    go.textContent = `${words.name} ${n.toLocaleString()}`;
    go.setAttribute("data-tip", `${words.name}: ${words.line}`);
    start.textContent = n ? `${words.name} ${n.toLocaleString()} ${plural(n, "card")}` : "No cards to use";
    start.disabled = n === 0;
    menu.classList.toggle("hidden", !m.open);
    caret.setAttribute("aria-expanded", String(m.open));
    document.getElementById("deck-line").textContent = words.line;

    const mark = (el, on) => {
      el.classList.toggle("active", on);
      el.setAttribute("aria-checked", String(on));
    };
    for (const el of menu.querySelectorAll("[data-deck-mode]")) mark(el, el.dataset.deckMode === state.deckMode);
    for (const el of menu.querySelectorAll("[data-deck-scope]")) {
      mark(el, el.dataset.deckScope === m.scope);
      el.querySelector("b").textContent = deckScopeCount(el.dataset.deckScope).toLocaleString();
    }
    const every = ["due", "new", "later"];
    const kinds = m.scope === "all" ? every : [m.scope];
    const hy = menu.querySelector('[data-deck-check="hy"]');
    hy.classList.toggle("hidden", deckSum(every, [1, 3]) === 0);
    mark(hy, m.hy);
    hy.querySelector("b").textContent = deckSum(kinds, m.susp ? [1, 3] : [1]).toLocaleString();
    const susp = menu.querySelector('[data-deck-check="susp"]');
    susp.classList.toggle("hidden", deckSum(every, [2]) === 0);
    mark(susp, m.susp);
    susp.querySelector("b").textContent = deckSum(kinds, m.hy ? [3] : [2]).toLocaleString();
    document.getElementById("deck-susp-note").textContent =
      state.deckMode === "study" ? "Ones you answer stay active. The rest get suspended again." : "They all get suspended again afterwards.";

    const note = document.getElementById("deck-all-susp");
    if (note) {
      const after = state.deckMode === "study"
        ? "Study borrows them: ones you answer stay active, the rest get suspended again."
        : "Practice borrows them, then suspends them all again.";
      note.textContent = `All ${note.dataset.count} cards here are currently suspended. ${after}`;
    }

    const c = state.deckCounts.get(state.deckTarget.query) || {};
    const out = [];
    if (c.buried) out.push(`${c.buried} buried until tomorrow`);
    if (c.held) out.push(`${c.held} in another filtered deck`);
    const left = document.getElementById("deck-left-out");
    left.classList.toggle("hidden", out.length === 0);
    left.textContent = out.length ? `Not included: ${out.join(", ")}.` : "";
  }

  function setDeckMenuOpen(open) {
    if (!state.deckMenu) return;
    state.deckMenu.open = open;
    syncDeckUi();
    if (open) document.getElementById("deck-menu")?.scrollIntoView({ block: "nearest" });
  }

  function closeDeckMenuOnOutside(target) {
    if (!state.deckMenu?.open) return;
    const menu = document.getElementById("deck-menu");
    const split = document.getElementById("deck-split");
    if (menu && !menu.contains(target) && !(split && split.contains(target))) setDeckMenuOpen(false);
  }

  // The second click of a double click must not send the same deck command again: Anki would end up on a blank page.
  let lastDeckCmd = "";
  let lastDeckAt = 0;
  function sendDeckCmd(cmd) {
    const now = performance.now();
    if (cmd === lastDeckCmd && now - lastDeckAt < 1000) return;
    lastDeckCmd = cmd;
    lastDeckAt = now;
    sendCmd(cmd);
  }

  function startDeck() {
    const t = state.deckTarget;
    const m = state.deckMenu;
    if (!t || !m) return;
    if (deckTotal() === 0) {
      setDeckMenuOpen(true);
      return;
    }
    hideUiTip();
    setDeckMenuOpen(false);
    sendDeckCmd(
      "atlas:deck_start:" +
        JSON.stringify({
          title: t.title,
          query: t.query,
          node_id: t.nodeId || "",
          mode: state.deckMode,
          scope: m.scope,
          suspended: m.susp,
          high_yield: m.hy,
          limit: parseInt(m.limit, 10) || 0,
        })
    );
  }

  function wireDeckButton() {
    const menu = elInsBody.querySelector("#deck-menu");
    const m = state.deckMenu;
    if (!menu || !m) return;
    const limit = menu.querySelector("#deck-limit");
    limit.value = m.limit;
    elInsBody.querySelector("#deck-go").addEventListener("click", startDeck);
    elInsBody.querySelector("#deck-start").addEventListener("click", startDeck);
    elInsBody.querySelector("#deck-caret").addEventListener("click", () => setDeckMenuOpen(!state.deckMenu.open));
    menu.addEventListener("click", (e) => {
      const el = e.target.closest("[data-deck-mode], [data-deck-scope], [data-deck-check]");
      if (!el) return;
      const { deckMode, deckScope, deckCheck } = el.dataset;
      if (deckMode && deckMode !== state.deckMode) {
        state.deckMode = deckMode;
        savePrefs();
      }
      if (deckScope) state.deckMenu.scope = deckScope;
      if (deckCheck) state.deckMenu[deckCheck] = !state.deckMenu[deckCheck];
      if (deckCheck === "susp") state.deckMenu.suspSet = true;
      syncDeckUi();
    });
    limit.addEventListener("input", () => {
      const clean = limit.value.replace(/\D/g, "").replace(/^0+/, "");
      if (clean !== limit.value) limit.value = clean;
      state.deckMenu.limit = clean;
      syncDeckUi();
    });
    limit.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        startDeck();
      }
    });
    syncDeckUi();
  }

  function renderDeckBar() {
    const d = state.openDeck;
    const wasHidden = elDeckBar.classList.contains("hidden");
    elDeckBar.classList.toggle("hidden", !d);
    if (d) {
      elDeckBar.innerHTML = `
        <span class="deck-bar-text"><b>${escHtml(DECK_WORDS[d.mode]?.name || "Practice")}</b> ${escHtml(d.title)} &middot; ${d.left.toLocaleString()} left</span>
        <button type="button" class="deck-bar-btn" id="deck-continue" data-tip="Go back to this deck in Anki.">Continue</button>
        <button type="button" class="deck-bar-btn" id="deck-end" data-tip="Put the cards back in their own decks. Suspended cards you borrowed ${d.mode === "study" ? "and didn't answer " : ""}get suspended again.">End</button>`;
      elDeckBar.querySelector("#deck-continue").addEventListener("click", () => sendDeckCmd("atlas:deck_continue"));
      elDeckBar.querySelector("#deck-end").addEventListener("click", () => sendDeckCmd("atlas:deck_end"));
    }
    if (wasHidden !== elDeckBar.classList.contains("hidden")) handleResize();
  }

  window.atlasSetDeck = function (deck) {
    state.openDeck = deck && deck.left > 0 ? deck : null;
    renderDeckBar();
  };

  window.atlasReceiveDeckCounts = function (key, counts) {
    if (!key || !counts) return;
    state.deckCounts.set(key, counts);
    if (state.deckTarget && state.deckTarget.query === key) {
      tickSuspendedIfOnlyChoice();
      syncDeckUi();
    }
  };

  function renderPathwayInspector() {
    const pw = state.pathway;
    const a = state.nodesById.get(pw.fromId);
    const b = state.nodesById.get(pw.toId);
    if (!a || !b) return;
    elInspector.classList.remove("hidden");
    elInsCrumb.textContent = "Shortest Connection Pathway";
    elInsTitle.textContent = `${a.label} → ${b.label}`;

    const hops = Math.max(0, pw.steps.length - 1);
    const pathQuery = pw.steps.map((s) => `(${s.node.queries.all})`).join(" OR ");
    setDeckTarget({
      key: `path|${pw.fromId}|${pw.toId}`,
      query: pathQuery,
      title: `${a.label} to ${b.label}`,
      nodeId: a.id,
      guess: 0,
    });

    let html = `
      <div class="headline-row">
        <span class="headline-pct">${hops} ${plural(hops, "hop")}</span>
        <span class="headline-sub">${pw.steps.length} connected topics</span>
      </div>
      <div class="action-stack">
        ${deckButtonHtml(`<button class="act-btn" id="pw-browser" data-tip="Open all cards across every topic in this pathway in Anki Browser.">Open in Browser</button>`)}
        <button class="act-btn" id="pw-clear">Clear Pathway (Esc)</button>
      </div>
      <div class="section-hdr">Step-by-Step Chain</div>
      <div class="neighbor-list">
    `;

    for (let i = 0; i < pw.steps.length; i++) {
      const { node, edgeToNext } = pw.steps[i];
      const trail = (node.path || []).slice(0, -1).join(" › ");
      html += `
        <div class="neighbor-row">
          <button class="neighbor-jump" data-jump="${escHtml(node.id)}">
            <div class="neighbor-name">${i + 1}. ${escHtml(node.label)}</div>
            <div class="neighbor-meta">${escHtml(trail || "Subject")} · ${fmtPct(node.learned_pct)} learned</div>
          </button>
          <button class="neighbor-pill" data-browser="${escHtml(node.queries.all)}" data-tip="Open cards in ${escHtml(node.label)} in Anki Browser.">Open &#8599;</button>
        </div>
      `;
      if (edgeToNext) {
        const desc = edgeToNext.kind === "shared"
          ? `${edgeToNext.shared} shared ${plural(edgeToNext.shared, "card")}`
          : "Topic hierarchy";
        html += `<div class="path-step-hop"><span>↓ ${escHtml(desc)}</span>`;
        if (edgeToNext.query) {
          html += `<button class="neighbor-pill" data-browser="${escHtml(edgeToNext.query)}" data-tip="Open the exact cards connecting these two topics.">Bridge &#8599;</button>`;
        }
        html += `</div>`;
      }
    }
    html += `</div>`;
    elInsBody.innerHTML = html;

    elInsBody.querySelector("#pw-clear")?.addEventListener("click", clearFocusAll);
    elInsBody.querySelector("#pw-browser")?.addEventListener("click", () => sendCmd("atlas:browser:" + pathQuery));
    wireDeckButton();
    for (const btn of elInsBody.querySelectorAll("[data-jump]")) {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-jump");
        state.selectedNodeId = id;
        if (state.viewMode === "grid") setViewMode("2d");
        const it = state.sceneById.get(id);
        if (it) {
          state.targetCam = { ...state.cam, tx: it.x, ty: it.y, tz: it.z, dist: Math.min(state.cam.dist, 420) };
          requestDraw();
        }
      });
    }
    for (const btn of elInsBody.querySelectorAll("[data-browser]")) {
      btn.addEventListener("click", () => sendCmd("atlas:browser:" + btn.getAttribute("data-browser")));
    }
  }

  function renderNodeInspector(node) {
    const p = getPaletteSpec();
    elInspector.classList.remove("hidden");
    elInsTitle.textContent = node.label;

    const ancestors = [];
    let curParentId = node.parent_id;
    let safety = 0;
    while (curParentId && state.nodesById.has(curParentId) && safety++ < 6) {
      const anc = state.nodesById.get(curParentId);
      ancestors.unshift(anc);
      curParentId = anc.parent_id;
    }
    if (ancestors.length > 0) {
      elInsCrumb.innerHTML =
        ancestors
          .map((anc) => `<button class="crumb-btn" data-jump="${escHtml(anc.id)}">${escHtml(anc.label)}</button>`)
          .join(`<span class="crumb-sep">&rsaquo;</span>`) +
        `<span class="crumb-sep">&rsaquo;</span><span>${escHtml(node.label)}</span>`;
      for (const btn of elInsCrumb.querySelectorAll("[data-jump]")) {
        btn.addEventListener("click", () => flyToNode(btn.getAttribute("data-jump")));
      }
    } else {
      const taxMode = (state.graph?.summary || {}).taxonomy_mode || "step_subjects";
      elInsCrumb.textContent = taxMode === "step_subjects" ? "Subject" : "Top Topic";
    }

    const tot = Math.max(1, node.total);
    const pMat = (node.mature / tot) * 100;
    const pYng = (node.young / tot) * 100;
    const pNew = (node.new / tot) * 100;
    const pSusp = (node.suspended / tot) * 100;

    let html = `
      <div class="headline-row">
        <span class="headline-pct">${fmtPct(node.learned_pct)} learned</span>
        <span class="headline-sub">${node.total.toLocaleString()} ${plural(node.total, "card")}</span>
      </div>
      <div class="stack-bar" data-tip="Card breakdown: ${node.mature} mature, ${node.young} young, ${node.new} new, ${node.suspended} suspended.">
        <div class="seg-mature" style="width:${pMat.toFixed(1)}%"></div>
        <div class="seg-young" style="width:${pYng.toFixed(1)}%"></div>
        <div class="seg-new" style="width:${pNew.toFixed(1)}%"></div>
        <div class="seg-susp" style="width:${pSusp.toFixed(1)}%"></div>
      </div>
      <div class="compact-counts">
        ${node.mature.toLocaleString()} mature &middot; ${node.young.toLocaleString()} young &middot; ${node.new.toLocaleString()} new &middot; ${node.suspended.toLocaleString()} suspended
      </div>
    `;

    const cachedDetails = state.nodeDetailsCache.get(node.id) || null;
    if (!cachedDetails && !state.nodeDetailsPending.has(node.id)) {
      state.nodeDetailsPending.clear(); // Anki only answers the newest request
      state.nodeDetailsPending.add(node.id);
      sendCmd(
        "atlas:inspect_node:" +
          JSON.stringify({
            id: node.id,
            query: node.queries.all,
            raw: node.raw || "",
            query_kind: node.query_kind || "tag",
          })
      );
    }

    const children = (node.children || []).map((id) => state.nodesById.get(id)).filter(Boolean);
    const hasChildren = children.length > 0;
    const isFocused = state.focusNodeId === node.id || state.isolatedRootId === node.id;
    const ovCnt = hasActiveOverlays() ? getOverlayCount(node.id) : 0;
    const wCount = node.weak_cards || 0;
    const dueCount = node.due_cards || 0;

    // The deck button follows the active filter: due cards, weak cards, or highlighted tags of this topic
    const nonSuspCards = Math.max(0, (node.total || 0) - (node.suspended || 0));
    const parentLabel = (node.path || []).slice(-2, -1)[0] || "";
    let deckQuery = node.queries.all;
    let deckTitle = parentLabel ? `${node.label} (${parentLabel})` : node.label;
    const allSuspended = nonSuspCards === 0 && node.suspended > 0;
    let deckGuess = allSuspended ? node.suspended : nonSuspCards;
    const wantDue = state.spotlight === "due" && dueCount > 0;
    if (state.spotlight === "weak" && wCount > 0) {
      deckQuery = node.queries.weak;
      deckTitle += ", weak";
      deckGuess = wCount;
    }
    if (hasActiveOverlays() && ovCnt > 0) {
      deckQuery = getActiveOverlayQuery(deckQuery);
      deckTitle += `, ${getActiveOverlayLabel()}`;
      deckGuess = Math.min(deckGuess, ovCnt);
    }
    setDeckTarget({
      key: `${node.id}|${deckQuery}|${wantDue}`,
      query: deckQuery,
      title: deckTitle,
      nodeId: node.id,
      allSuspended,
      allWord: deckQuery === node.queries.weak ? "All weak cards" : "",
      scope: wantDue ? "due" : "all",
      guess: wantDue ? dueCount : deckGuess,
    });

    const secondBtn =
      node.suspended > 0
        ? `<button class="act-btn" id="act-susp" data-tip="Open the ${node.suspended.toLocaleString()} suspended cards under this topic in Anki Browser so you can review or unsuspend them.">Open Gaps (${node.suspended.toLocaleString()})</button>`
        : `<button class="act-btn" id="act-all" data-tip="Open all ${node.total.toLocaleString()} cards under this topic in Anki Browser.">Open Cards (${node.total.toLocaleString()})</button>`;
    html += `<div class="action-stack">${deckButtonHtml(secondBtn)}</div>`;
    if (allSuspended) html += `<div class="ins-note-box" id="deck-all-susp" data-count="${node.suspended.toLocaleString()}"></div>`;

    // Quiet secondary inline links
    const qLinks = [];
    if (node.suspended > 0) {
      qLinks.push(`<button type="button" class="ins-link" id="act-all" data-tip="Open all ${node.total.toLocaleString()} cards (active and suspended) under this topic in Anki Browser.">Browse all (${node.total.toLocaleString()}) &#8599;</button>`);
    }
    if (dueCount > 0) {
      qLinks.push(`<button type="button" class="ins-link" id="act-due" style="color:var(--c-due)" data-tip="Open the ${dueCount.toLocaleString()} cards due today or overdue in Anki Browser.">Due (${dueCount.toLocaleString()}) &#8599;</button>`);
    }
    if (wCount > 0) {
      qLinks.push(`<button type="button" class="ins-link" id="act-weak" style="color:var(--c-weak)" data-tip="Open active cards with 2+ lapses or tagged leech in Anki Browser.">Weak (${wCount.toLocaleString()}) &#8599;</button>`);
    }
    if (node.hy_suspended > 0) {
      qLinks.push(`<button type="button" class="ins-link" id="act-hy" data-tip="Open high-yield suspended cards under this topic in Anki Browser.">High-yield gaps (${node.hy_suspended.toLocaleString()}) &#8599;</button>`);
    }
    if (ovCnt > 0) {
      qLinks.push(`<button type="button" class="ins-link active" id="act-ov-open" style="color:var(--c-overlay)" data-tip="Open cards matching your selected tag highlights inside this topic.">${escHtml(getActiveOverlayLabel())} (${ovCnt.toLocaleString()}) &#8599;</button>`);
    }
    if (state.viewMode !== "grid") {
      qLinks.push(
        `<button type="button" class="ins-link" id="act-focus-topic" data-tip="Focus the 2D/3D map on just this topic and its direct Shared-Card Bridges (shortcut: F).">${isFocused ? "Exit Focus" : "Focus Topic"}</button>`
      );
    }
    if (qLinks.length > 0) {
      html += `<div class="ins-quick-links">${qLinks.join("")}</div>`;
    }

    // Immediate Resource Gaps strip (no hidden fold, zero async delay!)
    const instantResGaps = Array.isArray(node.resource_gaps) ? node.resource_gaps : [];
    if (instantResGaps.length > 0) {
      html += `
        <div class="res-gaps-box">
          <div class="res-gaps-hdr">Suspended Cards by Resource</div>
          <div class="stat-pills">
            ${instantResGaps
              .map(
                (rg) =>
                  `<button class="stat-pill susp" data-browser="${escHtml(rg.query)}" data-tip="${rg.count.toLocaleString()} suspended ${plural(rg.count, "card")} in ${escHtml(node.label)} come from ${escHtml(rg.label)}. Click to view &amp; unsuspend in Anki Browser.">${escHtml(rg.label)} (${rg.count}) &#8599;</button>`
              )
              .join("")}
          </div>
        </div>
      `;
    }

    // Gather connections: Shared-Card Bridges + Inspector-only Related Topics
    const rawEdges = state.allNodeEdges.get(node.id) || [];
    const sharedNb = [];
    const conceptNb = [];
    for (const edge of rawEdges) {
      if (edge.kind === "tree") continue;
      const otherId = edge.source === node.id ? edge.target : edge.source;
      const other = state.nodesById.get(otherId);
      if (!other) continue;
      if (edge.kind === "shared") sharedNb.push({ edge, other });
      else conceptNb.push({ edge, other });
    }
    sharedNb.sort((a, b) => b.edge.shared - a.edge.shared || b.edge.strength - a.edge.strength);
    conceptNb.sort((a, b) => b.edge.strength - a.edge.strength);
    const connCount = sharedNb.length + conceptNb.length;

    const activeTab = hasChildren
      ? (state.inspectorTab === "connections" ? "connections" : "inside")
      : "connections";

    if (hasChildren) {
      html += `
        <div class="ins-tabs">
          <button class="ins-tab ${activeTab === "inside" ? "active" : ""}" id="ins-tab-inside">Subtopics (${children.length})</button>
          <button class="ins-tab ${activeTab === "connections" ? "active" : ""}" id="ins-tab-conn">Connections (${connCount})</button>
        </div>
      `;
    }

    const renderDrillRow = (ch, subLabel, browserQuery) => {
      const chCol = nodeDotColor(ch, p);
      const cTot = Math.max(1, ch.total);
      const wMat = (ch.mature / cTot) * 100;
      const wYng = (ch.young / cTot) * 100;
      const wNew = (ch.new / cTot) * 100;
      const wSusp = (ch.suspended / cTot) * 100;
      let badgeCls = "drill-badge ok";
      let badgeTxt = `${fmtPct(ch.learned_pct)}`;
      const chOv = hasActiveOverlays() ? getOverlayCount(ch.id) : 0;
      if (hasActiveOverlays() && chOv > 0) {
        badgeCls = "drill-badge";
        badgeTxt = `${chOv} tagged`;
      } else if (state.spotlight === "due" && (ch.due_cards || 0) > 0) {
        badgeCls = "drill-badge due";
        badgeTxt = `${ch.due_cards} due`;
      } else if (state.spotlight === "weak" && (ch.weak_cards || 0) > 0) {
        badgeCls = "drill-badge weak";
        badgeTxt = `${ch.weak_cards} weak`;
      } else if (state.spotlight === "recent_7d" && (ch.rev_7d || 0) > 0) {
        badgeCls = "drill-badge ok";
        badgeTxt = `${ch.rev_7d} rev`;
      } else if (state.spotlight === "recent_30d" && (ch.rev_30d || 0) > 0) {
        badgeCls = "drill-badge ok";
        badgeTxt = `${ch.rev_30d} rev`;
      } else if (ch.suspended > 0) {
        badgeCls = "drill-badge";
        badgeTxt = `${ch.suspended} susp`;
      } else if (ch.weak_cards > 0) {
        badgeCls = "drill-badge weak";
        badgeTxt = `${ch.weak_cards} weak`;
      }
      const qOpen = browserQuery || (ch.suspended > 0 ? ch.queries.suspended : ch.queries.all);
      const qTip = `Open matching cards from ${ch.label} in Anki Browser.`;
      return `
        <div class="drill-row">
          <button class="neighbor-jump" data-drill="${escHtml(ch.id)}">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:6px">
              <span class="neighbor-name" style="display:flex;align-items:center;gap:6px;min-width:0">
                <i class="lg-dot" style="background:${chCol};flex-shrink:0"></i>
                <span style="overflow:hidden;text-overflow:ellipsis">${escHtml(ch.label)}</span>
              </span>
              <span class="${badgeCls}">${escHtml(badgeTxt)}</span>
            </div>
            ${subLabel ? `<div class="neighbor-meta">${escHtml(subLabel)}</div>` : ""}
            <div class="drill-bar">
              <div class="seg-mature" style="width:${wMat.toFixed(1)}%"></div>
              <div class="seg-young" style="width:${wYng.toFixed(1)}%"></div>
              <div class="seg-new" style="width:${wNew.toFixed(1)}%"></div>
              <div class="seg-susp" style="width:${wSusp.toFixed(1)}%"></div>
            </div>
          </button>
          <button class="neighbor-pill" data-browser="${escHtml(qOpen)}" data-tip="${escHtml(qTip)}">&#8599;</button>
        </div>
      `;
    };

    if (activeTab === "inside") {
      const sortedChildren = [...children].sort(
        (a, b) =>
          (hasActiveOverlays() ? getOverlayCount(b.id) - getOverlayCount(a.id) : 0) ||
          (state.spotlight === "due" ? ((b.due_cards || 0) - (a.due_cards || 0)) : 0) ||
          (state.spotlight === "weak" ? ((b.weak_cards || 0) - (a.weak_cards || 0)) : 0) ||
          (b.suspended - a.suspended) ||
          ((b.weak_cards || 0) - (a.weak_cards || 0)) ||
          a.learned_pct - b.learned_pct ||
          b.total - a.total
      );
      html += `<div class="neighbor-list">`;
      for (const ch of sortedChildren) {
        const kidCount = (ch.children || []).length;
        const metaParts = [`${ch.total.toLocaleString()} ${plural(ch.total, "card")}`, `${fmtPct(ch.learned_pct)} learned`];
        if (kidCount > 0) metaParts.push(`${kidCount} ${plural(kidCount, "topic")}`);
        let rowQ = ch.suspended > 0 ? ch.queries.suspended : ch.queries.all;
        if (hasActiveOverlays() && getOverlayCount(ch.id) > 0) {
          rowQ = getActiveOverlayQuery(ch.queries.all);
        } else if (state.spotlight === "due" && (ch.due_cards || 0) > 0) {
          rowQ = ch.queries.due || `${ch.queries.all} is:due`;
        } else if (state.spotlight === "weak" && (ch.weak_cards || 0) > 0) {
          rowQ = ch.queries.weak;
        }
        html += renderDrillRow(ch, metaParts.join(" · "), rowQ);
      }
      html += `</div>`;
    } else {
      html += `<div class="action-stack" style="margin-top:8px">
        <button class="act-btn" id="act-trace" data-tip="${state.pathPickerOpen ? "" : "Find the shortest chain of Shared-Card Bridges linking " + escHtml(node.label) + " to any other topic on the map."}">Trace Pathway To…</button>
      </div>`;

      if (state.pathPickerOpen) {
        html += `
          <div class="path-picker">
            <input id="path-dest-input" type="search" placeholder="Trace pathway from ${escHtml(node.label)} to…" autocomplete="off" />
            <div id="path-hits" class="path-hits"></div>
          </div>
        `;
      }

      if (!hasChildren) html += `<div id="ins-details"></div>`;

      if (sharedNb.length > 0) {
        html += `<div class="section-hdr" data-tip="Topics that share exact Anki cards tagged in both places.">Shared-Card Bridges (${sharedNb.length})</div><div class="neighbor-list">`;
        for (const { edge, other } of sharedNb.slice(0, 18)) {
          const parentTrail = (other.path || []).slice(0, -1).join(" › ");
          html += `
            <div class="neighbor-row">
              <button class="neighbor-jump" data-jump="${escHtml(other.id)}">
                <div class="neighbor-name">${escHtml(other.label)}</div>
                <div class="neighbor-meta">${escHtml(parentTrail || "Top Topic")} · ${fmtPct(other.learned_pct)} learned</div>
              </button>
              <button class="neighbor-pill" data-browser="${escHtml(edge.query)}" data-tip="Open the ${edge.shared} exact cards shared between ${escHtml(node.label)} and ${escHtml(other.label)} in Anki Browser.">${edge.shared} ${plural(edge.shared, "card")} &#8599;</button>
            </div>
          `;
        }
        html += `</div>`;
      }

      if (conceptNb.length > 0) {
        html += `<div class="section-hdr" data-tip="Topics whose card text shares distinctive medical terms (shown only here so the map stays clean).">Related Topics (${conceptNb.length})</div><div class="neighbor-list">`;
        for (const { edge, other } of conceptNb.slice(0, 10)) {
          const parentTrail = (other.path || []).slice(0, -1).join(" › ");
          const terms = (edge.terms || []).join(" · ");
          const metaLine = [parentTrail || "Top Topic", `${fmtPct(other.learned_pct)} learned`].filter(Boolean).join(" · ");
          html += `
            <div class="neighbor-row">
              <button class="neighbor-jump" data-jump="${escHtml(other.id)}">
                <div class="neighbor-name">${escHtml(other.label)}</div>
                <div class="neighbor-meta">${escHtml(metaLine)}</div>
                ${terms ? `<div class="neighbor-terms">Shared terms: ${escHtml(terms)}</div>` : ""}
              </button>
              ${edge.query
                ? `<button class="neighbor-pill" data-browser="${escHtml(edge.query)}" data-tip="Browse cards in ${escHtml(node.label)} or ${escHtml(other.label)} mentioning: ${escHtml(terms)}.">Cards &#8599;</button>`
                : `<span class="neighbor-pill" style="cursor:default">${Math.round(edge.strength * 100)}%</span>`}
            </div>
          `;
        }
        html += `</div>`;
      }

      if (connCount === 0 && !state.pathPickerOpen) {
        html += `<div class="headline-sub" style="margin-top:8px">No cross-topic bridges connected to this topic yet.</div>`;
      }
    }

    if (instantResGaps.length === 0) html += `<div id="ins-gap-sources"></div>`;
    elInsBody.innerHTML = html;
    fillNodeDetails(node);

    elInsBody.querySelector("#ins-tab-inside")?.addEventListener("click", () => {
      state.inspectorTab = "inside";
      state.pathPickerOpen = false;
      renderNodeInspector(node);
    });
    elInsBody.querySelector("#ins-tab-conn")?.addEventListener("click", () => {
      state.inspectorTab = "connections";
      renderNodeInspector(node);
    });
    elInsBody.querySelector("#act-focus-topic")?.addEventListener("click", () => {
      if (isFocused) clearFocusAll();
      else focusTopic(node.id);
    });
    elInsBody.querySelector("#act-trace")?.addEventListener("click", () => {
      state.pathPickerOpen = !state.pathPickerOpen;
      state.inspectorTab = "connections";
      renderInspector();
      elInsBody.querySelector("#path-dest-input")?.focus();
    });
    elInsBody.querySelector("#act-all")?.addEventListener("click", () => sendCmd("atlas:browser:" + node.queries.all));
    elInsBody.querySelector("#act-susp")?.addEventListener("click", () => sendCmd("atlas:browser:" + node.queries.suspended));
    elInsBody.querySelector("#act-due")?.addEventListener("click", () => sendCmd("atlas:browser:" + (node.queries.due || `${node.queries.all} is:due`)));
    elInsBody.querySelector("#act-hy")?.addEventListener("click", () => sendCmd("atlas:browser:" + node.queries.hy_suspended));
    elInsBody.querySelector("#act-weak")?.addEventListener("click", () => sendCmd("atlas:browser:" + node.queries.weak));
    elInsBody.querySelector("#act-ov-open")?.addEventListener("click", () => {
      if (hasActiveOverlays()) sendCmd("atlas:browser:" + getActiveOverlayQuery(node.queries.all));
    });

    wireDeckButton();

    const pathInput = elInsBody.querySelector("#path-dest-input");
    const pathHits = elInsBody.querySelector("#path-hits");
    if (pathInput && pathHits && state.graph) {
      const renderHits = (qStr) => {
        const q = qStr.trim().toLowerCase();
        const cands = [];
        for (const n of state.graph.nodes) {
          if (n.id === node.id) continue;
          const haystack = `${n.label} ${(n.path || []).join(" ")}`.toLowerCase();
          if (!q || haystack.includes(q)) cands.push(n);
        }
        cands.sort((a, b) => b.level - a.level || b.total - a.total);
        const top = cands.slice(0, 10);
        pathHits.innerHTML = top
          .map(
            (n) => `
            <button class="search-item" data-path-to="${escHtml(n.id)}">
              <div class="search-item-main">
                <div class="search-item-title">${escHtml(n.label)}</div>
                <div class="search-item-path">${escHtml((n.path || []).slice(0, -1).join(" › ") || "Top Topic")}</div>
              </div>
            </button>
          `
          )
          .join("");
        for (const btn of pathHits.querySelectorAll("[data-path-to]")) {
          btn.addEventListener("click", () => tracePathway(node.id, btn.getAttribute("data-path-to")));
        }
      };
      pathInput.addEventListener("input", () => renderHits(pathInput.value));
      pathInput.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && pathInput.value.trim()) pathHits.querySelector("[data-path-to]")?.click();
      });
      renderHits("");
    }

    for (const btn of elInsBody.querySelectorAll("[data-drill], [data-jump]")) {
      const tid = btn.getAttribute("data-drill") || btn.getAttribute("data-jump");
      btn.addEventListener("click", () => flyToNode(tid));
    }
    for (const btn of elInsBody.querySelectorAll("[data-browser]")) {
      btn.addEventListener("click", () => sendCmd("atlas:browser:" + btn.getAttribute("data-browser")));
    }
  }

  // Deeper tags, sample cards and weak/suspended sources come from Anki a moment after the panel opens
  function fillNodeDetails(node, wire) {
    const p = getPaletteSpec();
    const cachedDetails = state.nodeDetailsCache.get(node.id) || null;
    const box = elInsBody.querySelector("#ins-details");
    const gapBox = elInsBody.querySelector("#ins-gap-sources");
    if (box) {
      let html = "";
      if (!cachedDetails && state.nodeDetailsPending.has(node.id)) {
        html = `<div class="headline-sub" style="margin:6px 0 8px">Loading deeper tags &amp; sample cards…</div>`;
      } else if (cachedDetails) {
        html = nodeDetailsHtml(cachedDetails, p);
      }
      const wasOpen = box.querySelector("details")?.open;
      const top = elInsBody.scrollTop;
      box.innerHTML = html;
      if (wasOpen && box.querySelector("details")) box.querySelector("details").open = true;
      if (wire) elInsBody.scrollTop = top;
    }
    if (gapBox) {
      const sources = (cachedDetails && cachedDetails.gap_sources) || [];
      const weak = cachedDetails && cachedDetails.gap_mode === "weak";
      gapBox.innerHTML = sources.length
        ? `<div class="res-gaps-box" style="margin-top:10px">
            <div class="res-gaps-hdr">${weak ? "Weak Cards by Resource" : "Suspended Cards by Resource"}</div>
            <div class="stat-pills">${sources
              .slice(0, 6)
              .map(
                (gs) =>
                  `<button class="stat-pill ${weak ? "weak" : "susp"}" data-browser="${escHtml(gs.query)}" data-tip="Open these ${gs.count} cards from ${escHtml(gs.label)} in Anki Browser.">${escHtml(gs.label)} (${gs.count}) &#8599;</button>`
              )
              .join("")}</div>
          </div>`
        : "";
    }
    if (!wire) return;
    for (const part of [box, gapBox]) {
      for (const btn of part ? part.querySelectorAll("[data-browser]") : []) {
        btn.addEventListener("click", () => sendCmd("atlas:browser:" + btn.getAttribute("data-browser")));
      }
    }
  }

  function nodeDetailsHtml(cachedDetails, p) {
    let html = "";
    if (cachedDetails.subtags && cachedDetails.subtags.length > 0) {
      html += `<div class="section-hdr">Specific Tags Inside (${cachedDetails.subtags.length})</div><div class="neighbor-list">`;
      for (const st of cachedDetails.subtags) {
        const stCol = nodeDotColor(st, p);
        const badge = st.suspended > 0 ? `${st.suspended} susp` : `${fmtPct(st.learned_pct)}`;
        html += `
          <div class="drill-row">
            <div style="min-width:0;flex:1">
              <div style="display:flex;align-items:center;justify-content:space-between;gap:6px">
                <span class="neighbor-name" style="display:flex;align-items:center;gap:6px;min-width:0">
                  <i class="lg-dot" style="background:${stCol};flex-shrink:0"></i>
                  <span style="overflow:hidden;text-overflow:ellipsis">${escHtml(st.label)}</span>
                </span>
                <span class="drill-badge ${st.suspended > 0 ? "" : "ok"}">${escHtml(badge)}</span>
              </div>
              <div class="neighbor-meta">${st.total.toLocaleString()} ${plural(st.total, "card")} &middot; ${fmtPct(st.learned_pct)} learned</div>
            </div>
            <button class="neighbor-pill" data-browser="${escHtml(st.query)}" data-tip="Open cards tagged ${escHtml(st.label)} in Anki Browser.">&#8599;</button>
          </div>
        `;
      }
      html += `</div>`;
    }
    if (cachedDetails.cards && cachedDetails.cards.length > 0) {
      html += `
        <details class="ins-fold" style="margin-top:10px">
          <summary>Sample Cards (${cachedDetails.cards.length}${cachedDetails.total_notes > cachedDetails.cards.length ? ` of ${cachedDetails.total_notes.toLocaleString()} notes` : ""})</summary>
          <div class="ins-fold-body">
            <div class="neighbor-list">
              ${cachedDetails.cards.slice(0, 8).map((crd) => {
                const cCol = crd.state === "suspended" ? p.suspDot : (crd.state === "mature" ? p.ramp[4].dot : (crd.state === "young" ? p.ramp[2].dot : p.ramp[0].dot));
                return `
                  <div class="card-preview-row">
                    <span class="lg-dot" style="background:${cCol}"></span>
                    <span class="card-snippet">${escHtml(crd.text)}</span>
                    <span class="card-state-tag">${escHtml(crd.state)}</span>
                    <button class="neighbor-pill" data-browser="${escHtml(crd.query)}" data-tip="Open this exact card in Anki Browser.">&#8599;</button>
                  </div>
                `;
              }).join("")}
            </div>
          </div>
        </details>
      `;
    }
    return html;
  }

  function renderEdgeInspector(edge) {
    const a = state.nodesById.get(edge.source);
    const b = state.nodesById.get(edge.target);
    if (!a || !b) return;
    elInspector.classList.remove("hidden");
    elInsCrumb.textContent = "Shared-Card Bridge";
    elInsTitle.textContent = `${a.label} ↔ ${b.label}`;

    let html = `
      <div class="headline-row">
        <span class="headline-pct">${edge.shared.toLocaleString()} ${plural(edge.shared, "card")}</span>
        <span class="headline-sub">tagged in both topics</span>
      </div>
    `;
    if (edge.query) {
      html += `<div class="action-stack">
        <button class="act-btn primary" id="edge-open-cards" data-tip="Open these exact bridging cards in Anki Browser.">Open Bridging Cards in Browser</button>
      </div>`;
    }

    html += `<div class="section-hdr">Connected Topics</div><div class="neighbor-list">`;
    for (const n of [a, b]) {
      html += `
        <div class="neighbor-row">
          <button class="neighbor-jump" data-jump="${escHtml(n.id)}">
            <div class="neighbor-name">${escHtml(n.label)}</div>
            <div class="neighbor-meta">${escHtml((n.path || []).join(" › "))} · ${fmtPct(n.learned_pct)} learned</div>
          </button>
          <button class="neighbor-pill" data-browser="${escHtml(n.queries.all)}">Open &#8599;</button>
        </div>
      `;
    }
    html += `</div>`;

    elInsBody.innerHTML = html;
    elInsBody.querySelector("#edge-open-cards")?.addEventListener("click", () => {
      sendCmd("atlas:browser:" + edge.query);
    });
    for (const btn of elInsBody.querySelectorAll("[data-jump]")) {
      btn.addEventListener("click", () => flyToNode(btn.getAttribute("data-jump")));
    }
    for (const btn of elInsBody.querySelectorAll("[data-browser]")) {
      btn.addEventListener("click", () => sendCmd("atlas:browser:" + btn.getAttribute("data-browser")));
    }
  }

  // --- Mouse / Wheel / Keyboard ---
  canvas.addEventListener("contextmenu", (e) => e.preventDefault());

  canvas.addEventListener("mousedown", (e) => {
    state.lastInputTs = Date.now();
    const rect = canvas.getBoundingClientRect();
    const sx = e.clientX - rect.left;
    const sy = e.clientY - rect.top;
    state.pointerDown = true;
    state.dragMoved = false;
    state.lastMouse = { x: sx, y: sy };
    state.downMouse = { x: sx, y: sy };
    state.targetCam = null;
    state.velYaw = 0;
    state.velPitch = 0;

    const hit = hitNodeScreen(sx, sy);
    if (hit && e.button === 0 && !e.shiftKey) {
      state.dragNode = hit;
      state.dragMode = "node";
    } else {
      state.dragNode = null;
      state.dragMode = state.viewMode === "2d" || e.button === 2 || e.shiftKey ? "pan" : "orbit";
      canvas.classList.add("dragging");
    }
  });

  window.addEventListener("mousemove", (e) => {
    const rect = canvas.getBoundingClientRect();
    const sx = e.clientX - rect.left;
    const sy = e.clientY - rect.top;

    if (state.pointerDown) {
      if (e.buttons === 0) {
        state.pointerDown = false;
        state.dragNode = null;
        canvas.classList.remove("dragging");
        return;
      }
      state.lastInputTs = Date.now();
      const dx = sx - state.lastMouse.x;
      const dy = sy - state.lastMouse.y;
      if (Math.hypot(sx - state.downMouse.x, sy - state.downMouse.y) > 4) state.dragMoved = true;

      if (state.dragMode === "node" && state.dragNode) {
        const s = state.dragNode.scale || 1;
        const cosY = Math.cos(state.cam.yaw);
        const sinY = Math.sin(state.cam.yaw);
        const cosP = Math.cos(state.cam.pitch);
        const sinP = Math.sin(state.cam.pitch);
        const wdx = dx / s;
        const wdy = dy / s;
        state.dragNode.x += wdx * cosY;
        state.dragNode.z -= wdx * sinY + wdy * sinP * state.zMorph;
        state.dragNode.y += wdy * cosP;
      } else if (state.dragMode === "pan") {
        const panScale = state.cam.dist / FOV;
        const cosY = Math.cos(state.cam.yaw);
        const sinY = Math.sin(state.cam.yaw);
        const wdx = dx * panScale;
        const wdy = dy * panScale;
        state.cam.tx -= wdx * cosY;
        state.cam.tz += wdx * sinY;
        state.cam.ty -= wdy;
      } else {
        const dYaw = dx * 0.0055;
        const dPitch = dy * 0.0055;
        state.cam.yaw += dYaw;
        state.cam.pitch = Math.max(-1.35, Math.min(1.35, state.cam.pitch + dPitch));
        state.velYaw = dYaw * 0.65;
        state.velPitch = dPitch * 0.65;
      }
      state.lastMouse = { x: sx, y: sy };
      hideHoverCard();
      requestDraw();
      return;
    }

    if (e.target !== canvas) {
      if (state.hoveredNodeId || state.hoveredEdgeId) {
        state.hoveredNodeId = null;
        state.hoveredEdgeId = null;
        hideHoverCard();
        requestDraw();
      }
      return;
    }

    const hn = hitNodeScreen(sx, sy);
    const he = hn ? null : hitEdgeScreen(sx, sy);
    const newHovNode = hn ? hn.node.id : null;
    const newHovEdge = he ? he.edge.id : null;
    canvas.classList.toggle("pointer", Boolean(hn || he));

    if (newHovNode !== state.hoveredNodeId || newHovEdge !== state.hoveredEdgeId) {
      state.hoveredNodeId = newHovNode;
      state.hoveredEdgeId = newHovEdge;
      requestDraw();
    }

    if (hn) {
      const n = hn.node;
      const hint = "Click to inspect cards & bridges · Double-click to zoom in.";
      showNodeHoverCard(n, e.clientX, e.clientY, hint);
    } else if (he) {
      showEdgeHoverCard(he.edge, e.clientX, e.clientY);
    } else {
      hideHoverCard();
    }
  });

  const justPicked = () => (state.lastClick && Date.now() - state.lastClick.ts < 700 ? state.lastClick.id : null);
  const zoomToTopic = (id) => (state.focusNodeId ? focusTopic(id) : flyToNode(id));

  window.addEventListener("mouseup", (e) => {
    if (!state.pointerDown) return;
    const wasMoved = state.dragMoved;
    state.pointerDown = false;
    state.dragNode = null;
    canvas.classList.remove("dragging");

    if (wasMoved || e.target !== canvas) return;
    if (e.detail > 1 && justPicked()) return; // second half of a double-click: dblclick handles it
    const rect = canvas.getBoundingClientRect();
    const sx = e.clientX - rect.left;
    const sy = e.clientY - rect.top;
    const hn = hitNodeScreen(sx, sy);
    if (hn) {
      leavePathway();
      state.selectedNodeId = hn.node.id;
      state.selectedEdgeId = null;
      state.pathPickerOpen = false;
      state.inspectorTab = null;
      state.lastClick = { id: hn.node.id, ts: Date.now() };
      keepMapStill(renderInspector, hn.node.id);
      renderDock();
      requestDraw();
      return;
    }
    const he = hitEdgeScreen(sx, sy);
    if (he) {
      leavePathway();
      state.selectedEdgeId = he.edge.id;
      state.selectedNodeId = null;
      keepMapStill(renderInspector);
      requestDraw();
      return;
    }
    if (!state.pathway) {
      state.selectedNodeId = null;
      state.selectedEdgeId = null;
      keepMapStill(renderInspector);
      renderDock();
      requestDraw();
    }
  });

  canvas.addEventListener("dblclick", (e) => {
    const rect = canvas.getBoundingClientRect();
    const hn = hitNodeScreen(e.clientX - rect.left, e.clientY - rect.top);
    // The first click may already have slid the map, so trust the topic it picked
    const id = justPicked() || (hn ? hn.node.id : null);
    if (id) zoomToTopic(id);
  });

  // The first click can open this panel under the pointer: the second must not press what is there now
  elInspector.addEventListener("click", (e) => {
    if (e.detail < 2 || Date.now() - state.panelOpenedTs > 700) return;
    e.preventDefault();
    e.stopPropagation();
    const id = justPicked();
    if (id && state.viewMode !== "grid") zoomToTopic(id);
  }, true);

  canvas.addEventListener("mouseleave", () => {
    if (state.hoveredNodeId || state.hoveredEdgeId) {
      state.hoveredNodeId = null;
      state.hoveredEdgeId = null;
      canvas.classList.remove("pointer");
      hideHoverCard();
      requestDraw();
    }
  });

  canvas.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      hideHoverCard();
      hideUiTip();
      state.lastInputTs = Date.now();
      state.targetCam = null;
      const factor = Math.exp(e.deltaY * 0.0014);
      state.cam.dist = Math.max(120, Math.min(3600, state.cam.dist * factor));
      requestDraw();
    },
    { passive: false }
  );

  // --- Topbar & Menu Controls ---
  elDeckSelect.addEventListener("change", () => {
    const activeExam = elExamBtns.find((b) => b.classList.contains("active"))?.dataset.exam || "all";
    elDeckSelect.blur();
    sendCmd("atlas:filter:" + JSON.stringify({ deck_filter: elDeckSelect.value, exam_scope: activeExam }));
  });

  for (const btn of elExamBtns) {
    btn.addEventListener("click", () => {
      for (const b of elExamBtns) b.classList.remove("active");
      btn.classList.add("active");
      sendCmd("atlas:filter:" + JSON.stringify({ deck_filter: elDeckSelect.value, exam_scope: btn.dataset.exam }));
    });
  }

  function setViewMode(mode) {
    const prevMode = state.viewMode;
    state.viewMode = mode === "grid" || mode === "2d" || mode === "3d" ? mode : "grid";
    savePrefs();
    updateChrome();
    renderInspector();
    if (state.viewMode !== "grid") {
      if (prevMode === "grid") {
        fitCamera(true);
        if (state.selectedNodeId && state.sceneById.has(state.selectedNodeId) && !state.isolatedRootId && !state.focusNodeId) {
          const it = state.sceneById.get(state.selectedNodeId);
          state.targetCam = {
            yaw: state.viewMode === "3d" ? 0.24 : 0,
            pitch: state.viewMode === "3d" ? 0.16 : 0,
            dist: Math.min(state.cam.dist, it.node.level === 1 ? Math.max(460, (it.node.lobe_r || 180) * 2.8) : 440),
            tx: it.x,
            ty: it.y,
            tz: it.z,
          };
          requestDraw();
        }
      } else {
        state.targetCam = {
          yaw: state.viewMode === "3d" ? (state.cam.yaw || 0.24) : 0,
          pitch: state.viewMode === "3d" ? (state.cam.pitch || 0.16) : 0,
          dist: state.cam.dist,
          tx: state.cam.tx,
          ty: state.cam.ty,
          tz: state.cam.tz,
        };
        requestDraw();
      }
    }
  }

  for (const btn of elViewBtns) {
    btn.addEventListener("click", () => setViewMode(btn.dataset.view));
  }

  function closeViewMenu() {
    state.viewMenuOpen = false;
    elMenuPanel?.classList.add("hidden");
    elMenuTrigger?.setAttribute("aria-expanded", "false");
  }

  elMenuTrigger?.addEventListener("click", (e) => {
    e.stopPropagation();
    state.overlayMenuOpen = false;
    elOverlayPanel?.classList.add("hidden");
    state.viewMenuOpen = !state.viewMenuOpen;
    elMenuPanel?.classList.toggle("hidden", !state.viewMenuOpen);
    elMenuTrigger.setAttribute("aria-expanded", state.viewMenuOpen ? "true" : "false");
  });

  for (const btn of elThemeOpts) {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      setTheme(btn.dataset.theme || "auto", true);
    });
  }

  for (const btn of elPalOpts) {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      setPalette(btn.dataset.palette || "anki", true);
    });
  }

  elSpotlightSelect.addEventListener("change", () => {
    state.spotlight = elSpotlightSelect.value || "all";
    if (state.spotlight !== "all") state.dockTab = "priority";
    elSpotlightSelect.blur();
    updateChrome();
    renderInspector();
    requestDraw();
  });

  function renderOverlayPanel() {
    if (!elOverlayPanel || !elOverlayWrap) return;
    const overlays = Array.from(state.overlaysById.values());
    elOverlayWrap.classList.toggle("hidden", overlays.length === 0);
    if (!overlays.length) {
      state.overlayMenuOpen = false;
      elOverlayPanel.classList.add("hidden");
      elOverlayPanel.innerHTML = "";
      return;
    }

    const subOpts = [];
    const resOpts = [];
    for (const ov of overlays) {
      const checked = state.activeOverlayIds.has(ov.id);
      const rowHtml = `
        <label class="ov-check-row">
          <span class="ov-check-left">
            <input type="checkbox" class="ov-checkbox" data-ov-id="${escHtml(ov.id)}" ${checked ? "checked" : ""} />
            <span class="ov-check-lbl">${escHtml(ov.label)}</span>
          </span>
          <span class="ov-cnt">${ov.total_cards.toLocaleString()}</span>
        </label>
      `;
      if (ov.group === "subdeck") subOpts.push(rowHtml);
      else resOpts.push(rowHtml);
    }

    let html = `
      <div class="ov-panel-head">
        <span>Highlight Tags &amp; Subdecks</span>
        <button type="button" class="ins-link ${state.activeOverlayIds.size > 0 ? "" : "hidden"}" id="btn-overlay-clear">Clear</button>
      </div>
    `;
    if (subOpts.length) html += `<div class="ov-group-hdr">Subdecks</div>${subOpts.join("")}`;
    if (resOpts.length) html += `<div class="ov-group-hdr">Tags &amp; Resources</div>${resOpts.join("")}`;
    elOverlayPanel.innerHTML = html;

    const clearBtn = elOverlayPanel.querySelector("#btn-overlay-clear");
    clearBtn?.addEventListener("click", (e) => {
      e.stopPropagation();
      state.activeOverlayIds.clear();
      for (const cb of elOverlayPanel.querySelectorAll(".ov-checkbox")) cb.checked = false;
      clearBtn.classList.add("hidden");
      updateChrome();
      renderInspector();
      requestDraw();
    });

    for (const cb of elOverlayPanel.querySelectorAll(".ov-checkbox")) {
      cb.addEventListener("change", () => {
        const oid = cb.getAttribute("data-ov-id");
        if (!oid) return;
        if (cb.checked) state.activeOverlayIds.add(oid);
        else state.activeOverlayIds.delete(oid);
        if (state.activeOverlayIds.size > 0) state.dockTab = "priority";
        if (clearBtn) clearBtn.classList.toggle("hidden", state.activeOverlayIds.size === 0);
        updateChrome();
        renderInspector();
        requestDraw();
      });
    }
  }

  if (elOverlayBtn && elOverlayPanel) {
    elOverlayBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      closeViewMenu();
      state.overlayMenuOpen = !state.overlayMenuOpen;
      if (state.overlayMenuOpen) renderOverlayPanel();
      elOverlayPanel.classList.toggle("hidden", !state.overlayMenuOpen);
    });
  }

  elTabSubjects.addEventListener("click", () => {
    state.dockTab = "subjects";
    renderDock();
  });

  elTabPriority.addEventListener("click", () => {
    state.dockTab = "priority";
    renderDock();
  });

  elHop1Btn.addEventListener("click", () => {
    state.localHops = 1;
    buildScene();
    fitCamera(false);
  });

  elHop2Btn.addEventListener("click", () => {
    state.localHops = 2;
    buildScene();
    fitCamera(false);
  });

  elExitFocus.addEventListener("click", clearFocusAll);

  for (const chip of elStateChips) {
    chip.addEventListener("click", () => {
      const s = chip.dataset.state;
      state.stateFilter = state.stateFilter === s ? null : s;
      updateChrome();
      requestDraw();
    });
  }

  elDockToggle.addEventListener("click", () => {
    keepMapStill(() => {
      state.dockOpen = false;
      elSubjectDock.classList.add("hidden");
    });
    elDockOpen.classList.remove("hidden");
    if (elGridView) elGridView.classList.remove("has-dock");
    requestDraw();
  });

  elDockOpen.addEventListener("click", () => {
    keepMapStill(() => {
      state.dockOpen = true;
      elSubjectDock.classList.remove("hidden");
    });
    elDockOpen.classList.add("hidden");
    if (elGridView) elGridView.classList.add("has-dock");
    requestDraw();
  });

  elFitBtn?.addEventListener("click", () => {
    closeViewMenu();
    fitCamera(false);
  });
  elRefreshBtn?.addEventListener("click", () => {
    closeViewMenu();
    sendCmd("atlas:refresh");
  });
  elMoreBtn?.addEventListener("click", () => {
    closeViewMenu();
    sendCmd("atlas:more");
  });

  elInsClose.addEventListener("click", () => {
    if (state.pathway) state.pathway = null;
    state.selectedNodeId = null;
    state.selectedEdgeId = null;
    state.pathPickerOpen = false;
    keepMapStill(renderInspector);
    updateChrome();
    requestDraw();
  });

  // --- Ranked Live Search Popup + Full Arrow/Enter Keyboard Navigation ---
  function getSearchSelectableRows() {
    return Array.from(elSearchResults.querySelectorAll(".search-item[data-kb-row]"));
  }

  function updateSearchKbHighlight() {
    const rows = getSearchSelectableRows();
    if (!rows.length) {
      state.searchActiveIdx = -1;
      return;
    }
    if (state.searchActiveIdx >= rows.length) state.searchActiveIdx = 0;
    if (state.searchActiveIdx < -1) state.searchActiveIdx = rows.length - 1;
    rows.forEach((row, idx) => {
      const active = idx === state.searchActiveIdx;
      row.classList.toggle("kb-active", active);
      if (active) row.scrollIntoView({ block: "nearest" });
    });
  }

  function renderSearchPopup() {
    const rawQ = elSearch.value.trim();
    const q = rawQ.toLowerCase();
    if (!q || !state.graph) {
      elSearchResults.classList.add("hidden");
      state.searchActiveIdx = -1;
      return;
    }
    const p = getPaletteSpec();

    const localMatches = [];
    for (const n of state.graph.nodes) {
      const labelLow = n.label.toLowerCase();
      const pathLow = (n.path || []).join(" ").toLowerCase();
      if (labelLow.includes(q) || pathLow.includes(q)) {
        const fit = labelLow === q ? 4 : labelLow.startsWith(q) ? 3 : labelLow.includes(q) ? 2 : 1;
        localMatches.push({ score: fit * 10 - n.level, node: n });
      }
    }
    localMatches.sort((a, b) => b.score - a.score || b.node.total - a.node.total);
    const localTop = localMatches.slice(0, 8);

    const remote =
      state.lastRemoteSearch && state.lastRemoteSearch.query.toLowerCase() === q
        ? state.lastRemoteSearch
        : null;

    let html = "";
    const allHitIds = new Set(localTop.map((m) => m.node.id));
    if (remote && remote.topics) {
      for (const tp of remote.topics) allHitIds.add(tp.id);
    }

    if (remote) {
      const totalLabel = `${remote.total_notes.toLocaleString()} matching ${plural(remote.total_notes, "note")}`;
      html += `
        <div class="search-top-bar">
          <span>${totalLabel}</span>
          <div style="display:flex;gap:5px">
            ${allHitIds.size > 0 ? `<button class="neighbor-pill" id="sr-highlight" data-tip="Dim non-matching topics so you can see where these results live across your deck.">Highlight on Map</button>` : ""}
            ${remote.total_notes > 0 ? `<button class="neighbor-pill" data-browser="${escHtml(remote.browser_query)}" data-tip="Open all ${remote.total_notes.toLocaleString()} matching notes in Anki Browser.">Browser &#8599;</button>` : ""}
          </div>
        </div>
      `;
    } else if (q.length >= 2) {
      html += `<div class="search-top-bar"><span>Searching all cards, synonyms &amp; tags…</span></div>`;
    }

    const topicRows = [];
    const seenTopicIds = new Set();
    const maxTopics = remote && (remote.subtags?.length || remote.cards?.length) ? 6 : 12;
    for (const m of localTop.slice(0, maxTopics)) {
      seenTopicIds.add(m.node.id);
      topicRows.push({ node: m.node, sub: `${m.node.total} cards (${fmtPct(m.node.learned_pct)})` });
    }
    if (remote && remote.topics) {
      for (const tp of remote.topics) {
        if (topicRows.length >= maxTopics) break;
        if (seenTopicIds.has(tp.id)) continue;
        const node = state.nodesById.get(tp.id);
        if (!node) continue;
        seenTopicIds.add(tp.id);
        topicRows.push({
          node,
          sub: `${tp.hits} matching ${plural(tp.hits, "note")}${tp.suspended ? ` · ${tp.suspended} susp` : ""}`,
        });
      }
    }

    if (topicRows.length > 0) {
      html += `<div class="search-section-hdr">Topics (${topicRows.length})</div>`;
      for (const { node, sub } of topicRows) {
        const path = (node.path || []).slice(0, -1).join(" › ") || "Top Topic";
        const dotCol = nodeDotColor(node, p);
        html += `
          <button class="search-item" data-kb-row="t:${escHtml(node.id)}" data-jump="${escHtml(node.id)}">
            <div class="search-item-main">
              <div class="search-item-title">${escHtml(node.label)}</div>
              <div class="search-item-path">${escHtml(path)} · ${escHtml(sub)}</div>
            </div>
            <span class="search-dot" style="background:${dotCol}"></span>
          </button>
        `;
      }
    }

    if (remote && remote.subtags && remote.subtags.length > 0) {
      html += `<div class="search-section-hdr">Deep Tags (${remote.subtags.length})</div>`;
      for (const st of remote.subtags.slice(0, 6)) {
        const stCol = st.suspended > 0 ? p.suspDot : "var(--text-soft)";
        html += `
          <div class="search-item" data-kb-row="g:${escHtml(st.query)}" style="padding:5px 7px">
            <button class="neighbor-jump" ${st.node_id ? `data-jump="${escHtml(st.node_id)}"` : `data-browser="${escHtml(st.query)}"`}>
              <div class="search-item-title">${escHtml(st.label)}</div>
              <div class="search-item-path">${escHtml(st.trail || "Tag")} &middot; ${st.hits} ${plural(st.hits, "note")}${st.suspended ? ` (${st.suspended} susp)` : ""}</div>
            </button>
            <button class="neighbor-pill" data-browser="${escHtml(st.query)}" data-tip="Open this tag in Anki Browser.">&#8599;</button>
            <span class="search-dot" style="background:${stCol}"></span>
          </div>
        `;
      }
    }

    if (remote && remote.cards && remote.cards.length > 0) {
      html += `<div class="search-section-hdr">Top Matching Cards (${remote.cards.length})</div>`;
      for (const crd of remote.cards.slice(0, 5)) {
        const cCol = crd.state === "suspended" ? p.suspDot : (crd.state === "mature" ? p.ramp[4].dot : (crd.state === "young" ? p.ramp[2].dot : p.ramp[0].dot));
        html += `
          <div class="search-item" data-kb-row="c:${escHtml(crd.query)}" style="padding:5px 7px">
            <button class="neighbor-jump" ${crd.node_id ? `data-jump="${escHtml(crd.node_id)}"` : `data-browser="${escHtml(crd.query)}"`}>
              <div class="search-item-path" style="color:var(--text);white-space:normal">${escHtml(crd.text)}</div>
            </button>
            <button class="neighbor-pill" data-browser="${escHtml(crd.query)}" data-tip="Open this exact card in Anki Browser.">&#8599;</button>
            <span class="search-dot" style="background:${cCol}"></span>
          </div>
        `;
      }
    }

    if (!html || (topicRows.length === 0 && (!remote || (!remote.subtags.length && !remote.cards.length)))) {
      if (remote || q.length < 2) {
        html = `<div class="search-item" style="color:var(--text-soft)">No matching topics, tags, or cards found.</div>`;
      }
    }

    const chosenRow = getSearchSelectableRows()[state.searchActiveIdx]?.dataset.kbRow || null;
    elSearchResults.innerHTML = html;
    elSearchResults.classList.remove("hidden");
    // Late results must not move the user's pick to another row
    state.searchActiveIdx = chosenRow ? getSearchSelectableRows().findIndex((r) => r.dataset.kbRow === chosenRow) : -1;
    updateSearchKbHighlight();

    elSearchResults.querySelector("#sr-highlight")?.addEventListener("click", () => {
      state.searchHighlightIds = new Set(allHitIds);
      elSearchResults.classList.add("hidden");
      if (state.viewMode !== "grid") {
        // An open topic, bridge or pathway decides what is lit on the map, so close it first
        clearFocusAll();
        elInsClose.click();
        renderDock();
      } else if (state.gridRootId && ![...allHitIds].some((id) => isInside(id, state.gridRootId))) {
        state.gridRootId = state.selectedNodeId = null;
        renderInspector();
        renderDock();
        renderGridView();
      }
      updateChrome();
      showToast(`Highlighted ${allHitIds.size} matching ${plural(allHitIds.size, "topic")}`);
    });
    for (const btn of elSearchResults.querySelectorAll("[data-jump]")) {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-jump");
        elSearchResults.classList.add("hidden");
        elSearch.blur();
        flyToNode(id);
      });
    }
    for (const btn of elSearchResults.querySelectorAll("[data-browser]")) {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        sendCmd("atlas:browser:" + btn.getAttribute("data-browser"));
      });
    }
    const kbRows = getSearchSelectableRows();
    kbRows.forEach((row, idx) => {
      row.addEventListener("mouseenter", () => {
        if (state.searchActiveIdx !== idx) {
          state.searchActiveIdx = idx;
          kbRows.forEach((r, i) => r.classList.toggle("kb-active", i === idx));
        }
      });
    });
  }

  elSearch.addEventListener("focus", () => {
    const q = elSearch.value.trim();
    if (!q) return;
    renderSearchPopup();
    // A refresh or another deck drops the earlier results, so ask again
    if (q.length >= 2 && state.lastRemoteSearch?.query.toLowerCase() !== q.toLowerCase()) {
      clearTimeout(state.searchTimer);
      sendCmd("atlas:search:" + JSON.stringify({ query: q, token: ++state.searchToken }));
    }
  });

  elSearch.addEventListener("input", () => {
    const rawQ = elSearch.value.trim();
    state.searchActiveIdx = -1;
    if (state.searchTimer) {
      clearTimeout(state.searchTimer);
      state.searchTimer = null;
    }
    if (!rawQ || !state.graph) {
      state.searchToken++;
      state.searchHighlightIds = null;
      state.lastRemoteSearch = null;
      elSearchResults.classList.add("hidden");
      updateChrome();
      if (state.viewMode !== "grid") requestDraw();
      return;
    }
    renderSearchPopup();
    if (rawQ.length >= 2) {
      const tok = ++state.searchToken;
      state.searchTimer = setTimeout(() => {
        sendCmd("atlas:search:" + JSON.stringify({ query: rawQ, token: tok }));
      }, 170);
    }
  });

  document.addEventListener("click", (e) => {
    if (!elSearch.contains(e.target) && !elSearchResults.contains(e.target)) {
      elSearchResults.classList.add("hidden");
      state.searchActiveIdx = -1;
    }
    if (state.overlayMenuOpen && elOverlayWrap && !elOverlayWrap.contains(e.target)) {
      state.overlayMenuOpen = false;
      elOverlayPanel?.classList.add("hidden");
    }
    if (state.viewMenuOpen && elMoreWrap && !elMoreWrap.contains(e.target)) {
      closeViewMenu();
    }
  });

  // Runs before Anki's own Esc handler, which would close the whole window. Esc is only passed on when there
  // is nothing left to step back from.
  window.addEventListener("keydown", (e) => {
    const took = () => {
      e.preventDefault();
      e.stopPropagation();
    };
    if ((e.metaKey || e.ctrlKey) && !e.altKey && (e.key === "f" || e.key === "F")) {
      took();
      elSearch.focus();
      elSearch.select();
      return;
    }
    if (document.activeElement === elSearch) {
      if (e.key === "Escape") {
        took();
        elSearchResults.classList.add("hidden");
        state.searchActiveIdx = -1;
        elSearch.blur();
      } else if (e.key === "ArrowDown") {
        const rows = getSearchSelectableRows();
        if (rows.length > 0 && !elSearchResults.classList.contains("hidden")) {
          e.preventDefault();
          state.searchActiveIdx = (state.searchActiveIdx + 1) % rows.length;
          updateSearchKbHighlight();
        }
      } else if (e.key === "ArrowUp") {
        const rows = getSearchSelectableRows();
        if (rows.length > 0 && !elSearchResults.classList.contains("hidden")) {
          e.preventDefault();
          state.searchActiveIdx = state.searchActiveIdx <= 0 ? rows.length - 1 : state.searchActiveIdx - 1;
          updateSearchKbHighlight();
        }
      } else if (e.key === "Enter") {
        const rows = getSearchSelectableRows();
        if (rows.length > 0 && !elSearchResults.classList.contains("hidden")) {
          e.preventDefault();
          const chosen = rows[state.searchActiveIdx >= 0 ? state.searchActiveIdx : 0];
          const actionBtn = chosen.matches("[data-jump], [data-browser]")
            ? chosen
            : chosen.querySelector("[data-jump], [data-browser]");
          if (actionBtn) actionBtn.click();
        } else if (state.searchTimer) {
          e.preventDefault();
          clearTimeout(state.searchTimer);
          state.searchTimer = null;
          const rawQ = elSearch.value.trim();
          if (rawQ.length >= 2) {
            sendCmd("atlas:search:" + JSON.stringify({ query: rawQ, token: state.searchToken }));
          }
        }
      }
      return;
    }

    const typing = document.activeElement && document.activeElement.matches("input, select, textarea");
    if (typing && document.activeElement.id !== "deck-limit") {
      if (e.key === "Escape") {
        took();
        document.activeElement.blur();
      }
      return;
    }
    if (e.key !== "Escape" && (typing || e.metaKey || e.ctrlKey || e.altKey)) return;

    if (e.key === "/") {
      e.preventDefault();
      elSearch.focus();
    } else if (e.key === "0") {
      fitCamera(false);
    } else if (e.key === "v" || e.key === "V") {
      const nextMode = state.viewMode === "grid" ? "2d" : (state.viewMode === "2d" ? "3d" : "grid");
      setViewMode(nextMode);
    } else if ((e.key === "f" || e.key === "F") && state.selectedNodeId) {
      if (state.focusNodeId === state.selectedNodeId || state.isolatedRootId === state.selectedNodeId) clearFocusAll();
      else focusTopic(state.selectedNodeId);
    } else if (e.key === "Escape") {
      hideUiTip();
      hideHoverCard();
      const canStepBack =
        state.deckMenu?.open || state.viewMenuOpen || state.overlayMenuOpen || state.pathway || state.focusNodeId ||
        state.isolatedRootId || (state.viewMode === "grid" && state.gridRootId) || state.selectedNodeId ||
        state.selectedEdgeId || hasAnyActiveFilter();
      if (!canStepBack) return;
      took();
      if (state.deckMenu?.open) {
        setDeckMenuOpen(false);
        document.getElementById("deck-caret")?.focus();
      } else if (state.viewMenuOpen) {
        closeViewMenu();
      } else if (state.overlayMenuOpen) {
        state.overlayMenuOpen = false;
        elOverlayPanel?.classList.add("hidden");
      } else if (state.pathway || state.focusNodeId || state.isolatedRootId) {
        clearFocusAll();
      } else if (state.viewMode === "grid" && state.gridRootId) {
        // Step up one level in Grid drilldown (L2 -> L1 -> All Subjects)
        const curRoot = state.nodesById.get(state.gridRootId);
        const inside = state.selectedNodeId && state.selectedNodeId !== state.gridRootId; // a small topic opened from here
        const parentId = inside
          ? state.gridRootId
          : curRoot && curRoot.parent_id && state.nodesById.has(curRoot.parent_id)
          ? curRoot.parent_id
          : null;
        state.gridRootId = parentId;
        if (state.selectedNodeId) state.selectedNodeId = parentId;
        state.selectedEdgeId = null;
        state.pathPickerOpen = false;
        renderInspector();
        renderDock();
        renderGridView();
      } else if (state.selectedNodeId || state.selectedEdgeId) {
        state.selectedNodeId = null;
        state.selectedEdgeId = null;
        state.pathPickerOpen = false;
        keepMapStill(renderInspector);
        renderDock();
        if (state.viewMode === "grid") renderGridView();
        requestDraw();
      } else {
        clearAllFilters();
      }
    }
  }, true);

  function handleResize() {
    hideUiTip();
    hideHoverCard();
    const rect = canvas.parentElement.getBoundingClientRect();
    state.dpr = window.devicePixelRatio || 1;
    state.width = Math.max(200, rect.width);
    state.height = Math.max(200, rect.height);
    canvas.width = Math.floor(state.width * state.dpr);
    canvas.height = Math.floor(state.height * state.dpr);
    requestDraw();
  }

  window.addEventListener("resize", () => {
    handleResize();
    // Keep the user's place as long as the chosen topic is still in view
    const dot = state.pathway || state.focusNodeId || state.isolatedRootId ? null : state.sceneById.get(state.selectedNodeId);
    if (dot && state.viewMode !== "grid") {
      projectScene();
      const { left, right } = panelPads(12);
      if (dot.sx > left && dot.sx < state.width - right && dot.sy > 0 && dot.sy < state.height) return;
    }
    fitCamera(true);
  });

  // --- Python Bridge Entrypoints ---
  window.atlasInitPrefs = function (prefs) {
    if (!prefs) return;
    state.systemDark = prefs.night_mode !== false;
    if (typeof prefs.theme === "string" && (prefs.theme === "auto" || prefs.theme === "light" || prefs.theme === "dark")) {
      state.theme = prefs.theme;
    } else {
      state.theme = "auto";
    }
    if (typeof prefs.palette === "string") {
      const p = prefs.palette === "default" ? "anki" : prefs.palette;
      state.palette = p === "minimal" || p === "pastel" || p === "colorblind" ? p : "anki";
    } else if (typeof prefs.colorblind_mode === "boolean") {
      state.palette = prefs.colorblind_mode ? "colorblind" : "anki";
    }
    if (prefs.deck_mode === "study" || prefs.deck_mode === "practice") state.deckMode = prefs.deck_mode;
    syncDeckUi();
    const prevMode = state.viewMode;
    state.viewMode =
      prefs.view_mode === "grid" || prefs.view_mode === "2d" || prefs.view_mode === "3d"
        ? prefs.view_mode
        : "grid";
    state.zMorph = state.viewMode === "3d" ? 1.0 : 0.0;
    applyAppearanceClasses();
    elSpotlightSelect.value = state.spotlight;
    updateChrome();
    if (state.viewMode !== "grid" && prevMode !== state.viewMode && state.sceneNodes.length > 0 && !state.selectedNodeId) {
      fitCamera(true);
    }
  };

  window.atlasReceiveNodeDetails = function (details) {
    if (!details || !details.id) return;
    state.nodeDetailsPending.delete(details.id);
    state.nodeDetailsCache.set(details.id, details);
    if (state.selectedNodeId === details.id && !state.pathway && !state.selectedEdgeId) {
      const node = state.nodesById.get(details.id);
      if (node) fillNodeDetails(node, true);
    }
  };

  window.atlasReceiveSearchResults = function (res) {
    if (!res) return;
    if (state.searchToken > 0 && typeof res.token === "number" && res.token > 0 && res.token !== state.searchToken) {
      return;
    }
    state.lastRemoteSearch = res;
    if (!elSearchResults.classList.contains("hidden") || document.activeElement === elSearch) {
      renderSearchPopup();
    }
  };

  window.atlasSetLoading = function (on) {
    elLoading.classList.toggle("hidden", !on);
    elLoading.classList.remove("failed");
    if (on) elLoadingText.textContent = "Loading your Anki Atlas…";
  };

  window.atlasShowError = function (msg) {
    elLoading.classList.remove("hidden");
    elLoading.classList.add("failed");
    elLoadingText.textContent = msg || "Unable to load Anki Atlas.";
    elHudStats.textContent = "";
  };
  elLoadingRetry.addEventListener("click", () => {
    window.atlasSetLoading(true);
    sendCmd("atlas:refresh");
  });

  window.atlasToast = function (msg) {
    showToast(msg, 3400);
  };

  window.atlasLocateNode = function (nodeId) {
    if (!nodeId || !state.nodesById.has(nodeId)) {
      showToast("Topic not found in current Atlas view.");
      return;
    }
    state.pathway = null;
    state.focusNodeId = null;
    state.isolatedRootId = null;
    if (state.spotlight !== "all") {
      state.spotlight = "all";
      elSpotlightSelect.value = "all";
    }
    state.stateFilter = null;
    state.searchHighlightIds = null;
    state.activeOverlayIds.clear();
    state.overlayMenuOpen = false;
    elOverlayPanel?.classList.add("hidden");
    renderOverlayPanel();
    buildScene();
    flyToNode(nodeId);
    const n = state.nodesById.get(nodeId);
    showToast(`Located: ${n.label}`);
  };

  window.atlasReceiveGraph = function (payload) {
    elLoading.classList.add("hidden");
    elLoading.classList.remove("failed");
    // Same deck and exam: this is a refresh, so the user stays exactly where they were
    const was = state.graph;
    const place =
      was && was.deck_filter === payload.deck_filter && was.exam_scope === payload.exam_scope
        ? {
            focus: state.focusNodeId, isolated: state.isolatedRootId, pathway: state.pathway, picker: state.pathPickerOpen,
            tab: state.inspectorTab, dock: state.dockTab, gridRoot: state.gridRootId, node: state.selectedNodeId,
            edge: state.selectedEdgeId, filter: state.stateFilter, hits: state.searchHighlightIds, cam: state.cam,
            details: state.nodeDetailsCache.get(state.selectedNodeId),
            fold: Boolean(elInsBody.querySelector("#ins-details details")?.open),
            typing: elInsBody.querySelector("#deck-limit:focus, #path-dest-input:focus"),
            target: state.targetCam, gridTop: elGridView.scrollTop, insTop: elInsBody.scrollTop, dockTop: elDockList.scrollTop,
          }
        : null;
    state.deckCounts.clear();
    state.graph = payload;
    state.nodesById = new Map();
    state.allEdges = payload.edges || [];
    state.allNodeEdges = new Map();
    state.overlaysById = new Map();
    state.overlayCountsById = new Map();
    state.overlayBitById = new Map();

    const nodesArr = payload.nodes || [];
    for (const n of nodesArr) {
      state.nodesById.set(n.id, n);
      state.allNodeEdges.set(n.id, []);
    }
    for (const e of state.allEdges) {
      if (state.allNodeEdges.has(e.source)) state.allNodeEdges.get(e.source).push(e);
      if (state.allNodeEdges.has(e.target)) state.allNodeEdges.get(e.target).push(e);
    }

    const overlays = payload.overlays || [];
    for (let ovIdx = 0; ovIdx < overlays.length; ovIdx++) {
      const ov = overlays[ovIdx];
      state.overlaysById.set(ov.id, ov);
      state.overlayBitById.set(ov.id, typeof ov.bit === "number" ? ov.bit : ovIdx);
      const cmap = new Map();
      const pairs = ov.pairs || [];
      for (let i = 0; i < pairs.length; i += 2) {
        const nodeObj = nodesArr[pairs[i]];
        if (nodeObj) cmap.set(nodeObj.id, pairs[i + 1]);
      }
      state.overlayCountsById.set(ov.id, cmap);
    }

    for (const oid of Array.from(state.activeOverlayIds)) {
      if (!state.overlaysById.has(oid)) state.activeOverlayIds.delete(oid);
    }
    state.overlayMenuOpen = Boolean(place && state.overlayMenuOpen);
    elOverlayPanel?.classList.toggle("hidden", !state.overlayMenuOpen);
    renderOverlayPanel();

    const decks = payload.decks || [];
    elDeckSelect.innerHTML = decks
      .map((d) => `<option value="${escHtml(d.id)}" title="${d.count.toLocaleString()} cards">${escHtml(d.label)}</option>`)
      .join("");
    elDeckSelect.value = payload.deck_filter;

    const sum = payload.summary || {};
    const showExam = Boolean(sum.use_step_subjects && (sum.has_step1 || sum.has_step2));
    elExamPills.classList.toggle("hidden", !showExam);
    for (const btn of elExamBtns) {
      btn.classList.toggle("active", btn.dataset.exam === payload.exam_scope);
      if (btn.dataset.exam === "step1") btn.disabled = !sum.has_step1;
      if (btn.dataset.exam === "step2") btn.disabled = !sum.has_step2;
    }

    const optR7 = elSpotlightSelect.querySelector('[value="recent_7d"]');
    const optR30 = elSpotlightSelect.querySelector('[value="recent_30d"]');
    if (optR7) optR7.classList.toggle("hidden", !sum.has_revlog);
    if (optR30) optR30.classList.toggle("hidden", !sum.has_revlog);
    if ((state.spotlight === "recent_7d" || state.spotlight === "recent_30d") && !sum.has_revlog) state.spotlight = "all";
    elSpotlightSelect.value = state.spotlight;

    state.focusNodeId = null;
    state.isolatedRootId = null;
    state.pathway = null;
    state.pathPickerOpen = false;
    state.inspectorTab = null;
    state.dockTab = "subjects";
    state.gridRootId = null;
    state.searchHighlightIds = null;
    if (!place) state.searchActiveIdx = -1;
    state.lastRemoteSearch = null;
    state.nodeDetailsCache.clear();
    state.nodeDetailsPending.clear();
    state.selectedNodeId = null;
    state.selectedEdgeId = null;
    state.stateFilter = null;
    state.lastInspectorKey = null;
    state.lastGridRootKey = "__init__";
    state.lastInputTs = Date.now();
    if (!place) hideToast();
    hideHoverCard();
    hideUiTip();
    if (place) {
      const known = (id) => (id && state.nodesById.has(id) ? id : null);
      state.focusNodeId = known(place.focus);
      state.isolatedRootId = known(place.isolated);
      state.gridRootId = known(place.gridRoot);
      state.selectedNodeId = known(place.node);
      state.selectedEdgeId = place.edge;
      state.inspectorTab = place.tab;
      state.dockTab = place.dock;
      state.stateFilter = place.filter;
      state.searchHighlightIds = place.hits;
      if (place.pathway) state.pathway = findShortestPath(place.pathway.fromId, place.pathway.toId);
      state.pathPickerOpen = place.picker && Boolean(state.selectedNodeId);
      state.lastGridRootKey = state.gridRootId || state.isolatedRootId || "";
      handleResize();
      buildScene();
      if (state.selectedEdgeId && !state.sceneEdges.some((x) => x.edge.id === state.selectedEdgeId)) state.selectedEdgeId = null;
      renderInspector();
      if (place.details && state.selectedNodeId === place.node && elInsBody.querySelector("#ins-details")) {
        // The old deeper tags stay on screen until the fresh ones arrive
        state.nodeDetailsCache.set(place.node, place.details);
        fillNodeDetails(state.nodesById.get(place.node), true);
        state.nodeDetailsCache.delete(place.node);
        const fold = elInsBody.querySelector("#ins-details details");
        if (fold) fold.open = place.fold;
      }
      const box = place.typing && document.getElementById(place.typing.id);
      if (box) {
        box.value = place.typing.value;
        box.dispatchEvent(new Event("input"));
        box.focus({ preventScroll: true });
      }
      state.cam = place.cam;
      state.targetCam = place.target;
      elGridView.scrollTop = place.gridTop;
      elInsBody.scrollTop = place.insTop;
      elDockList.scrollTop = place.dockTop;
      requestDraw();
      return;
    }
    renderInspector();
    handleResize();
    buildScene();
    fitCamera(true);
  };

  handleResize();
  sendCmd("atlas:ready");
})();
