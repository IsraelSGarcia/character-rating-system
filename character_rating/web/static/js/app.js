/**
 * Character Preference Rating System - Frontend Single Page Application
 * Pure modern JavaScript with zero external dependencies.
 */

(function () {
  "use strict";

  // State Management
  const state = {
    currentPair: null,
    pairPresentedAt: null,
    blindMode: true,
    rankings: [],
    rankingsSort: { field: "rating", reverse: true },
    diagnostics: null,
    config: null,
    snapshots: [],
    seriesList: new Set(),
    filterMode: "series",
    poolStatus: null,
    activeSearches: new Set(),
    referenceRows: [],
    previewSpline: null,
    focusChar1Id: null,
    focusChar2Id: null,
  };

  const clientTabId = "tab_" + Math.random().toString(36).substring(2, 10);

  function sendHeartbeat(isClosing = false) {
    const payload = JSON.stringify({ tab_id: clientTabId, closing: isClosing });
    if (isClosing && navigator.sendBeacon) {
      const blob = new Blob([payload], { type: "application/json" });
      navigator.sendBeacon("/api/heartbeat", blob);
    } else {
      fetch("/api/heartbeat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: payload,
      }).catch(() => {});
    }
  }

  // DOM Elements
  const el = {
    tabBtns: document.querySelectorAll(".tab-btn"),
    tabPanes: document.querySelectorAll(".tab-pane"),
    statCharCount: document.getElementById("stat-char-count"),
    statQueuedChip: document.getElementById("stat-queued-chip"),
    statQueuedCount: document.getElementById("stat-queued-count"),
    headerAdmitBtn: document.getElementById("header-admit-btn"),
    statCompCount: document.getElementById("stat-comp-count"),
    statSnapshotVer: document.getElementById("stat-snapshot-ver"),

    // Compare
    comparePromptTitle: document.getElementById("compare-prompt-title"),
    focusChar1Select: document.getElementById("focus-char1-select"),
    focusVsLabel: document.getElementById("focus-vs-label"),
    focusChar2Select: document.getElementById("focus-char2-select"),
    toggleBlindMode: document.getElementById("toggle-blind-mode"),
    btnUndoComp: document.getElementById("btn-undo-comp"),
    acquisitionPill: document.getElementById("acquisition-pill"),
    repeatBadge: document.getElementById("repeat-badge"),
    duelWrapper: document.getElementById("duel-wrapper"),
    noMorePairsMsg: document.getElementById("no-more-pairs-msg"),
    comparisonStageBar: document.getElementById("comparison-stage-bar"),
    stageStep1: document.getElementById("stage-step-1"),
    stageStep2: document.getElementById("stage-step-2"),
    stageStep3: document.getElementById("stage-step-3"),
    stageStep4: document.getElementById("stage-step-4"),
    stageNameBadge: document.getElementById("stage-name-badge"),
    stageTargetText: document.getElementById("stage-target-text"),
    stageProgressFill: document.getElementById("stage-progress-fill"),
    stagePercentText: document.getElementById("stage-percent-text"),
    cardChar1: document.getElementById("card-char1"),
    cardChar2: document.getElementById("card-char2"),
    char1CompsBadge: document.getElementById("char1-comps-badge"),
    char2CompsBadge: document.getElementById("char2-comps-badge"),
    char1Image: document.getElementById("char1-image"),
    char2Image: document.getElementById("char2-image"),
    char1Placeholder: document.getElementById("char1-placeholder"),
    char2Placeholder: document.getElementById("char2-placeholder"),
    char1SearchBtn: document.getElementById("char1-search-btn"),
    char2SearchBtn: document.getElementById("char2-search-btn"),
    char1Name: document.getElementById("char1-name"),
    char2Name: document.getElementById("char2-name"),
    char1Attributes: document.getElementById("char1-attributes"),
    char2Attributes: document.getElementById("char2-attributes"),
    char1RatingBox: document.getElementById("char1-rating-box"),
    char2RatingBox: document.getElementById("char2-rating-box"),
    char1RatingVal: document.getElementById("char1-rating-val"),
    char2RatingVal: document.getElementById("char2-rating-val"),
    btnChoose1: document.getElementById("btn-choose-1"),
    btnChoose2: document.getElementById("btn-choose-2"),
    btnChooseTie: document.getElementById("btn-choose-tie"),
    btnChooseSkip: document.getElementById("btn-choose-skip"),

    // Analytics Stage Elements
    analyticsStagePill: document.getElementById("analytics-stage-pill"),
    analyticsStageDesc: document.getElementById("analytics-stage-desc"),
    analyticsStageTarget: document.getElementById("analytics-stage-target"),
    analyticsStageProg: document.getElementById("analytics-stage-prog"),
    analyticsStageBar: document.getElementById("analytics-stage-bar"),

    // Rankings
    rankingsSearch: document.getElementById("rankings-search"),
    rankingsSeriesFilter: document.getElementById("rankings-series-filter"),
    btnRefreshRankings: document.getElementById("btn-refresh-rankings"),
    btnBatchSearchImages: document.getElementById("btn-batch-search-images"),
    rankingsTable: document.getElementById("rankings-table"),
    rankingsTbody: document.getElementById("rankings-tbody"),
    backlogQueueCard: document.getElementById("backlog-queue-card"),
    backlogTotalCount: document.getElementById("backlog-total-count"),
    backlogAdmitCustom: document.getElementById("backlog-admit-custom"),
    btnAdmitCustom: document.getElementById("btn-admit-custom"),
    backlogTbody: document.getElementById("backlog-tbody"),
    admitPresetBtns: document.querySelectorAll(".admit-preset-btn"),

    // Analytics
    h2hChar1: document.getElementById("h2h-char1"),
    h2hChar2: document.getElementById("h2h-char2"),
    h2hP1: document.getElementById("h2h-p1"),
    h2hPt: document.getElementById("h2h-pt"),
    h2hP2: document.getElementById("h2h-p2"),
    h2hBar1: document.getElementById("h2h-bar1"),
    h2hBarT: document.getElementById("h2h-bart"),
    h2hBar2: document.getElementById("h2h-bar2"),
    h2hHistoryLine: document.getElementById("h2h-history-line"),
    histogramCanvas: document.getElementById("histogram-canvas"),
    diagCoverageVal: document.getElementById("diag-coverage-val"),
    diagPairsLine: document.getElementById("diag-pairs-line"),
    diagComponentsVal: document.getElementById("diag-components-val"),
    diagConnectivityLine: document.getElementById("diag-connectivity-line"),
    diagAicVal: document.getElementById("diag-aic-val"),
    diagBicLine: document.getElementById("diag-bic-line"),
    diagConvergedVal: document.getElementById("diag-converged-val"),
    diagGradLine: document.getElementById("diag-grad-line"),

    // Calibration
    calibMode: document.getElementById("calib-mode"),
    calibCurveTypeGroup: document.getElementById("calib-curve-type-group"),
    calibCurveType: document.getElementById("calib-curve-type"),
    calibParamsFields: document.getElementById("calib-params-fields"),
    calibRefcharsFields: document.getElementById("calib-refchars-fields"),
    calibInputA: document.getElementById("calib-input-a"),
    calibInputB: document.getElementById("calib-input-b"),
    valDispA: document.getElementById("val-disp-a"),
    valDispB: document.getElementById("val-disp-b"),
    calibRefList: document.getElementById("calib-ref-list"),
    btnAddRefChar: document.getElementById("btn-add-ref-char"),
    calibRefHint: document.getElementById("calib-ref-hint"),
    calibPrecision: document.getElementById("calib-precision"),
    btnApplyCalibration: document.getElementById("btn-apply-calibration"),
    calibrationCanvas: document.getElementById("calibration-canvas"),

    // History & Snapshots
    snapshotsTbody: document.getElementById("snapshots-tbody"),
    historyTbody: document.getElementById("history-tbody"),

    // Import / Export
    dropzoneCollection: document.getElementById("dropzone-collection"),
    inputFileCollection: document.getElementById("input-file-collection"),
    importCollectionFeedback: document.getElementById("import-collection-feedback"),
    importReplaceCheckbox: document.getElementById("import-replace-checkbox"),
    importInitialActive: document.getElementById("import-initial-active"),
    importStageJsonCheckbox: document.getElementById("import-stage-json-checkbox"),
    exportRatingActive: document.getElementById("export-rating-active"),
    btnExportCollection: document.getElementById("btn-export-collection"),
    btnRestoreArchiveTrigger: document.getElementById("btn-restore-archive-trigger"),
    inputFileArchive: document.getElementById("input-file-archive"),
    archiveFeedback: document.getElementById("archive-feedback"),
    btnResetData: document.getElementById("btn-reset-data"),

    // Sample Anime Collection Loader
    sampleCountSlider: document.getElementById("sample-count-slider"),
    sampleCountDisp: document.getElementById("sample-count-disp"),
    sampleBtnCount: document.getElementById("sample-btn-count"),
    btnLoadSample: document.getElementById("btn-load-sample"),
    sampleResetCheckbox: document.getElementById("sample-reset-checkbox"),
    sampleLoadFeedback: document.getElementById("sample-load-feedback"),
    samplePresetBtns: document.querySelectorAll(".sample-preset-btn"),
    sampleSeriesCheckboxes: document.querySelectorAll(".sample-series-checkbox"),
    quickLoadSampleBtns: document.querySelectorAll(".quick-load-sample-btn"),

    // Settings
    settingsForm: document.getElementById("settings-form"),
    settingPriorStd: document.getElementById("setting-prior-std"),
    settingTieParam: document.getElementById("setting-tie-param"),
    settingCiLevel: document.getElementById("setting-ci-level"),
    settingSelectionMethod: document.getElementById("setting-selection-method"),
    settingRepeatPolicy: document.getElementById("setting-repeat-policy"),
    settingMinComps: document.getElementById("setting-min-comps"),

    // Modal
    characterModal: document.getElementById("character-modal"),
    modalCloseBtn: document.getElementById("modal-close-btn"),
    modalBody: document.getElementById("modal-body"),

    // Toasts
    toastContainer: document.getElementById("toast-container"),
  };

  // Helper: Toast Notifications
  function showToast(message, type = "info") {
    const toast = document.createElement("div");
    toast.className = `toast ${type}`;
    toast.textContent = message;
    el.toastContainer.appendChild(toast);
    setTimeout(() => {
      toast.remove();
    }, 3500);
  }

  // Helper: Tab Switching
  function switchTab(tabId) {
    el.tabBtns.forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.tab === tabId);
    });
    el.tabPanes.forEach((pane) => {
      pane.classList.toggle("active", pane.id === tabId);
    });

    if (tabId === "tab-compare") {
      loadNextPair();
    } else if (tabId === "tab-rankings") {
      loadRankings();
    } else if (tabId === "tab-gallery") {
      loadGallery();
    } else if (tabId === "tab-analytics") {
      loadAnalytics();
    } else if (tabId === "tab-calibration") {
      populateReferenceCharacterDropdowns();
      drawCalibrationCurve();
    } else if (tabId === "tab-history") {
      loadHistoryAndSnapshots();
    } else if (tabId === "tab-settings") {
      loadSettings();
    }
  }

  // -------------------------------------------------------------------------
  // Image & Portrait Helpers
  // -------------------------------------------------------------------------

  function getCharacterImage(char) {
    if (!char) return null;
    if (char.image_url && typeof char.image_url === "string") {
      return char.image_url;
    }
    const attrs = char.attributes || {};
    const keys = ["Image", "ImageUrl", "image", "imageUrl", "Avatar", "avatar", "Photo", "photo", "Picture", "picture"];
    for (const k of keys) {
      if (attrs[k] && typeof attrs[k] === "string" && attrs[k].trim().length > 0) {
        const val = attrs[k].trim();
        if (val.startsWith("http://") || val.startsWith("https://")) {
          const ts = char.updated_at ? new Date(char.updated_at).getTime() : Date.now();
          return `/api/characters/${encodeURIComponent(char.id)}/image-file?v=${ts}`;
        }
        return val;
      }
    }
    if (char.extra_fields) {
      for (const k of keys) {
        if (char.extra_fields[k] && typeof char.extra_fields[k] === "string" && char.extra_fields[k].trim().length > 0) {
          const val = char.extra_fields[k].trim();
          if (val.startsWith("http://") || val.startsWith("https://")) {
            const ts = char.updated_at ? new Date(char.updated_at).getTime() : Date.now();
            return `/api/characters/${encodeURIComponent(char.id)}/image-file?v=${ts}`;
          }
          return val;
        }
      }
    }
    const ts = char.updated_at ? new Date(char.updated_at).getTime() : Date.now();
    return `/api/characters/${encodeURIComponent(char.id)}/image-file?v=${ts}`;
  }

  function getCharacterInitials(name) {
    if (!name) return "?";
    const parts = name.trim().split(/\s+/);
    if (parts.length >= 2) {
      return (parts[0][0] + parts[1][0]).toUpperCase();
    }
    return name.slice(0, 2).toUpperCase();
  }

  function getCharacterColor(name) {
    let hash = 0;
    for (let i = 0; i < (name || "").length; i++) {
      hash = name.charCodeAt(i) + ((hash << 5) - hash);
    }
    const gradients = [
      "linear-gradient(135deg, #6366f1, #a855f7)",
      "linear-gradient(135deg, #0ea5e9, #6366f1)",
      "linear-gradient(135deg, #10b981, #0ea5e9)",
      "linear-gradient(135deg, #f59e0b, #ef4444)",
      "linear-gradient(135deg, #ec4899, #8b5cf6)",
      "linear-gradient(135deg, #14b8a6, #3b82f6)",
    ];
    return gradients[Math.abs(hash) % gradients.length];
  }

  function renderCharacterPortrait(imgEl, placeholderEl, char, autoSearchIfMissing = true) {
    if (!imgEl || !placeholderEl) return;
    const imgUrl = getCharacterImage(char);

    if (imgUrl) {
      imgEl.src = imgUrl;
      imgEl.onload = () => {
        imgEl.style.display = "block";
        placeholderEl.style.display = "none";
      };
      imgEl.onerror = () => {
        imgEl.style.display = "none";
        if (autoSearchIfMissing && char && char.id && !state.activeSearches.has(char.id)) {
          renderPlaceholder(placeholderEl, char, true);
          searchAndApplyImage(char, imgEl, placeholderEl);
        } else {
          renderPlaceholder(placeholderEl, char, false);
        }
      };
    } else {
      imgEl.style.display = "none";
      if (autoSearchIfMissing && char && char.id) {
        renderPlaceholder(placeholderEl, char, true);
        searchAndApplyImage(char, imgEl, placeholderEl);
      } else {
        renderPlaceholder(placeholderEl, char, false);
      }
    }
  }

  function renderPlaceholder(placeholderEl, char, isSearching = false) {
    if (!placeholderEl || !char) return;
    const initials = getCharacterInitials(char.name);
    const grad = getCharacterColor(char.name);
    const series = char.attributes?.Series || char.attributes?.Type || "Item";

    placeholderEl.innerHTML = `
      <div class="placeholder-initials" style="background: ${grad};">${initials}</div>
      <div class="placeholder-series-label">${escapeHtml(series)}</div>
      ${isSearching ? '<div class="search-status-badge"><span>🔍 Searching web...</span></div>' : ""}
    `;
    placeholderEl.style.display = "flex";
  }

  async function searchAndApplyImage(char, imgEl, placeholderEl) {
    if (!char || !char.id) return;
    if (state.activeSearches.has(char.id)) return;
    state.activeSearches.add(char.id);

    try {
      const res = await fetch(`/api/characters/${encodeURIComponent(char.id)}/search-image`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ auto_apply: true }),
      });
      const data = await res.json();

      if (res.ok && data.status === "ok" && data.image_url) {
        char.attributes = char.attributes || {};
        char.attributes.Image = data.image_url;

        if (imgEl && placeholderEl) {
          imgEl.src = data.image_url;
          imgEl.onload = () => {
            imgEl.style.display = "block";
            placeholderEl.style.display = "none";
          };
          imgEl.onerror = () => {
            imgEl.style.display = "none";
            renderPlaceholder(placeholderEl, char, false);
          };
        }

        const rItem = state.rankings.find((r) => r.id === char.id);
        if (rItem) {
          rItem.attributes = rItem.attributes || {};
          rItem.attributes.Image = data.image_url;
        }
      } else {
        renderPlaceholder(placeholderEl, char, false);
      }
    } catch (err) {
      console.warn(`Image auto-search failed for ${char.name}:`, err);
      renderPlaceholder(placeholderEl, char, false);
    } finally {
      state.activeSearches.delete(char.id);
    }
  }

  // -------------------------------------------------------------------------
  // Compare Screen Logic & Comparison Stage Tracking
  // -------------------------------------------------------------------------

  let lastKnownStageNumber = null;
  let stagePopupTimer = null;

  function showStageTransitionPopup(stage) {
    if (!stage) return;
    let popup = document.getElementById("stage-transition-popup");
    if (!popup) {
      popup = document.createElement("div");
      popup.id = "stage-transition-popup";
      popup.className = "stage-transition-popup";
      popup.setAttribute("aria-live", "polite");
      document.body.appendChild(popup);
    }

    const stageNum = stage.stage_number || 1;
    popup.innerHTML = `
      <div class="stage-popup-kicker">Stage ${stageNum} Reached</div>
      <div class="stage-popup-title">${escapeHtml(stage.stage_name || "")}</div>
    `;

    popup.classList.remove("visible");
    // Force reflow so rapid stage transitions re-trigger the animation
    void popup.offsetWidth;
    popup.classList.add("visible");

    if (stagePopupTimer) {
      clearTimeout(stagePopupTimer);
    }
    stagePopupTimer = setTimeout(() => {
      popup.classList.remove("visible");
      stagePopupTimer = null;
    }, 2000);
  }

  function renderComparisonStage(stage) {
    if (!stage) return;
    const stageNum = stage.stage_number || 1;
    if (lastKnownStageNumber !== null && stageNum !== lastKnownStageNumber) {
      showStageTransitionPopup(stage);
    }
    lastKnownStageNumber = stageNum;
    const steps = [el.stageStep1, el.stageStep2, el.stageStep3, el.stageStep4];

    steps.forEach((stepEl, idx) => {
      if (!stepEl) return;
      const num = idx + 1;
      stepEl.classList.remove("active", "completed", "upcoming");
      const numEl = stepEl.querySelector(".step-num");
      if (num < stageNum) {
        stepEl.classList.add("completed");
        if (numEl) numEl.textContent = "✓";
      } else if (num === stageNum) {
        stepEl.classList.add("active");
        if (numEl) numEl.textContent = num;
      } else {
        stepEl.classList.add("upcoming");
        if (numEl) numEl.textContent = num;
      }
    });

    if (el.stageNameBadge) {
      el.stageNameBadge.textContent = `Stage ${stageNum}: ${stage.stage_name}`;
    }
    if (el.stageTargetText) {
      el.stageTargetText.textContent = stage.target_summary || stage.description || "";
      el.stageTargetText.title = stage.description || "";
    }
    if (el.stageProgressFill) {
      const pct = Math.min(100, Math.max(0, stage.progress_pct || 0));
      el.stageProgressFill.style.width = `${pct}%`;
    }
    if (el.stagePercentText) {
      el.stagePercentText.textContent = `${Math.round(stage.progress_pct || 0)}%`;
    }

    // Also update Analytics tab stage indicators if present
    if (el.analyticsStagePill) {
      el.analyticsStagePill.textContent = `Stage ${stageNum}: ${stage.stage_name}`;
    }
    if (el.analyticsStageDesc) {
      el.analyticsStageDesc.textContent = stage.description || "";
    }
    if (el.analyticsStageTarget) {
      el.analyticsStageTarget.textContent = stage.target_summary || "";
    }
    if (el.analyticsStageProg) {
      el.analyticsStageProg.textContent = `${Math.round(stage.progress_pct || 0)}%`;
    }
    if (el.analyticsStageBar) {
      el.analyticsStageBar.style.width = `${Math.min(100, Math.max(0, stage.progress_pct || 0))}%`;
    }
  }

  function renderCharacterCompsBadge(badgeEl, char) {
    if (!badgeEl || !char) return;
    const comps = char.comparisons_count || 0;
    const minNeeded = char.min_comparisons || 3;
    const isProvisional = char.is_provisional !== undefined ? char.is_provisional : comps < minNeeded;

    badgeEl.classList.remove("established", "provisional");
    if (isProvisional) {
      badgeEl.classList.add("provisional");
      const remaining = Math.max(1, minNeeded - comps);
      badgeEl.textContent = comps === 0 ? "0 comps · Unranked" : `${comps} ${comps === 1 ? "comp" : "comps"} · Needs ${remaining}`;
      badgeEl.title = `Provisional rating: requires at least ${minNeeded} comparisons to establish baseline confidence`;
    } else {
      badgeEl.classList.add("established");
      badgeEl.textContent = `${comps} comps · Established`;
      badgeEl.title = `Established rating: meets minimum threshold (${minNeeded}+ matchups)`;
    }
  }

  async function loadNextPair(customChar1, customChar2) {
    try {
      let url = "/api/next-pair";
      if (customChar1 && customChar2) {
        url = `/api/next-pair?char1_id=${encodeURIComponent(customChar1)}&char2_id=${encodeURIComponent(customChar2)}`;
      } else if (state.focusChar1Id && state.focusChar2Id) {
        url = `/api/next-pair?char1_id=${encodeURIComponent(state.focusChar1Id)}&char2_id=${encodeURIComponent(state.focusChar2Id)}`;
      } else if (state.focusChar1Id) {
        url = `/api/next-pair?focus_char_id=${encodeURIComponent(state.focusChar1Id)}`;
      }
      const res = await fetch(url);
      const data = await res.json();

      if (data.status === "empty" || !data.pair) {
        el.duelWrapper.style.display = "none";
        el.noMorePairsMsg.style.display = "block";
        state.currentPair = null;
        return;
      }

      el.duelWrapper.style.display = "block";
      el.noMorePairsMsg.style.display = "none";

      const pair = data.pair;
      state.currentPair = pair;
      state.pairPresentedAt = Date.now();

      if (el.comparePromptTitle) {
        const isAnime =
          (pair.char1.id && pair.char1.id.startsWith("mal_")) ||
          (pair.char2.id && pair.char2.id.startsWith("mal_")) ||
          pair.char1.attributes?.MAL_ID !== undefined ||
          pair.char2.attributes?.MAL_ID !== undefined;
        el.comparePromptTitle.textContent = isAnime
          ? "Which anime do you like more?"
          : "Which character do you like more?";
      }

      // Render Option A Image, Details and Comparison Status
      renderCharacterPortrait(el.char1Image, el.char1Placeholder, pair.char1);
      el.char1Name.textContent = pair.char1.name;
      renderAttributes(el.char1Attributes, pair.char1.attributes);
      renderCharacterCompsBadge(el.char1CompsBadge, pair.char1);
      const prec = state.config?.rating_precision ?? 1;
      if (pair.char1_rating !== null && !state.blindMode) {
        el.char1RatingBox.style.display = "flex";
        el.char1RatingVal.textContent = pair.char1_rating.toFixed(prec);
      } else {
        el.char1RatingBox.style.display = "none";
      }

      // Render Option B Image, Details and Comparison Status
      renderCharacterPortrait(el.char2Image, el.char2Placeholder, pair.char2);
      el.char2Name.textContent = pair.char2.name;
      renderAttributes(el.char2Attributes, pair.char2.attributes);
      renderCharacterCompsBadge(el.char2CompsBadge, pair.char2);
      if (pair.char2_rating !== null && !state.blindMode) {
        el.char2RatingBox.style.display = "flex";
        el.char2RatingVal.textContent = pair.char2_rating.toFixed(prec);
      } else {
        el.char2RatingBox.style.display = "none";
      }

      // Render Stage Progress
      renderComparisonStage(pair.stage);

      // Acquisition info
      if (pair.acquisition) {
        const role = pair.acquisition.matchup_role ? `<strong>${escapeHtml(pair.acquisition.matchup_role)}:</strong> ` : "";
        const reason = pair.acquisition.matchup_reason || pair.acquisition.explanation;
        el.acquisitionPill.innerHTML = `<span>⚡ ${role}${escapeHtml(reason)}</span>`;
        el.repeatBadge.style.display = pair.acquisition.is_repeated ? "inline-block" : "none";
      }

      updateHeaderStats();
    } catch (err) {
      console.error("Failed to load next pair:", err);
      showToast("Error loading comparison pair", "error");
    }
  }

  function renderAttributes(container, attrs) {
    container.innerHTML = "";
    if (!attrs) return;

    const ignoredKeys = new Set([
      "Rating", "Image", "ImageUrl", "image", "imageUrl",
      "Avatar", "avatar", "Photo", "photo", "Picture", "picture", "URL", "url"
    ]);

    for (const [key, val] of Object.entries(attrs)) {
      if (ignoredKeys.has(key)) continue; // Handled separately or rendered as portrait
      if (val === undefined || val === null) continue;
      const kLower = key.toLowerCase();
      const span = document.createElement("span");
      span.className = `attribute-tag ${kLower === "series" || kLower === "type" ? "series" : ""}`;
      const dispVal = kLower === "popularity" && !String(val).startsWith("#") ? `#${val}` : val;
      span.textContent = `${key}: ${dispVal}`;
      container.appendChild(span);
    }
  }

  async function submitComparison(result) {
    if (!state.currentPair) return;

    const char1_id = state.currentPair.char1.id;
    const char2_id = state.currentPair.char2.id;
    const responseTime = state.pairPresentedAt ? Date.now() - state.pairPresentedAt : null;

    try {
      const res = await fetch("/api/comparisons", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          char1_id: char1_id,
          char2_id: char2_id,
          result: result,
          response_time_ms: responseTime,
        }),
      });

      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.error || "Failed to record comparison");
      }

      // Smooth transition to next pair
      loadNextPair();
    } catch (err) {
      console.error("Comparison submission failed:", err);
      showToast(err.message, "error");
    }
  }

  async function undoLastComparison() {
    try {
      const res = await fetch("/api/comparisons/undo", { method: "POST" });
      const data = await res.json();

      if (data.status === "empty") {
        showToast("No comparisons to undo.", "info");
      } else {
        showToast("Previous comparison undone.", "success");
        loadNextPair();
      }
    } catch (err) {
      console.error("Undo failed:", err);
      showToast("Failed to undo comparison.", "error");
    }
  }

  // -------------------------------------------------------------------------
  // Rankings Screen Logic
  // -------------------------------------------------------------------------

  async function loadRankings() {
    try {
      const queryParams = new URLSearchParams({
        sort_by: state.rankingsSort.field,
        reverse: state.rankingsSort.reverse,
      });

      const searchVal = el.rankingsSearch.value.trim();
      if (searchVal) queryParams.set("q", searchVal);

      const filterVal = el.rankingsSeriesFilter.value;
      if (filterVal) {
        queryParams.set(state.filterMode === "type" ? "type" : "series", filterVal);
      }

      const res = await fetch(`/api/rankings?${queryParams.toString()}`);
      const data = await res.json();

      state.rankings = data.rankings || [];
      renderRankingsTable();
      if (!filterVal && !searchVal) {
        updateSeriesFilterDropdown();
      }
      populateFocusDropdowns(state.rankings);
      loadBacklogStatus();
    } catch (err) {
      console.error("Failed to load rankings:", err);
      showToast("Failed to load rankings", "error");
    }
  }

  function renderRankingsTable() {
    el.rankingsTbody.innerHTML = "";

    if (state.rankings.length === 0) {
      const tr = document.createElement("tr");
      tr.innerHTML = `<td colspan="8" style="text-align: center; padding: 2rem; color: var(--text-muted);">No characters found matching query.</td>`;
      el.rankingsTbody.appendChild(tr);
      return;
    }

    state.rankings.forEach((char) => {
      const tr = document.createElement("tr");
      tr.addEventListener("click", () => openCharacterModal(char.id));

      const prec = state.config?.rating_precision ?? 1;
      const ratingBadge = char.is_provisional
        ? `<span class="rating-badge provisional" title="Fewer than ${state.config?.min_comparisons_for_rating || 3} comparisons: rating withheld to prevent false precision">Provisional</span>`
        : `<span class="rating-badge">${char.display_rating.toFixed(prec)}</span>`;

      // CI Bar calculation: 0 to 10
      const ciLowPct = Math.max(0, Math.min(100, (char.rating_ci_lower / 10.0) * 100));
      const ciHighPct = Math.max(0, Math.min(100, (char.rating_ci_upper / 10.0) * 100));
      const dotPct = Math.max(0, Math.min(100, (char.rating / 10.0) * 100));

      const imgUrl = getCharacterImage(char);
      const initials = getCharacterInitials(char.name);
      const grad = getCharacterColor(char.name);
      const thumbHtml = imgUrl
        ? `<img src="${escapeHtml(imgUrl)}" class="ranking-thumb" alt="${escapeHtml(char.name)}" onerror="this.style.display='none'; this.nextElementSibling.style.display='flex';"><div class="ranking-thumb-placeholder" style="display: none; background: ${grad};">${initials}</div>`
        : `<div class="ranking-thumb-placeholder" style="background: ${grad};">${initials}</div>`;

      tr.innerHTML = `
        <td class="col-rank" style="font-weight: 700; color: var(--text-muted);">${char.rank}</td>
        <td class="col-char">
          <div class="ranking-char-cell">
            ${thumbHtml}
            <div style="min-width: 0; overflow: hidden;">
              <strong style="color: #fff; font-size: 0.95rem; display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;" title="${escapeHtml(char.name)}">${escapeHtml(char.name)}</strong>
              <div style="font-size: 0.75rem; color: var(--text-muted); font-family: monospace; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">${escapeHtml(char.id)}</div>
            </div>
          </div>
        </td>
        <td class="col-attrs">
          <div class="attributes-cell">
            ${renderAttributePills(char.attributes)}
          </div>
        </td>
        <td class="col-score" style="font-family: monospace;">${char.raw_score.toFixed(3)}</td>
        <td class="col-rating">${ratingBadge}</td>
        <td class="col-ci">
          <div class="ci-bar-wrapper" title="95% CI: [${char.rating_ci_lower.toFixed(prec)} – ${char.rating_ci_upper.toFixed(prec)}]">
            <div class="ci-bar-track">
              <div class="ci-bar-fill" style="left: ${ciLowPct}%; width: ${ciHighPct - ciLowPct}%;"></div>
              <div class="ci-dot" style="left: ${dotPct}%;"></div>
            </div>
            <span style="font-size: 0.8rem; font-family: monospace; color: var(--text-secondary); white-space: nowrap;">[${char.rating_ci_lower.toFixed(prec)} – ${char.rating_ci_upper.toFixed(prec)}]</span>
          </div>
        </td>
        <td class="col-comps">
          <span style="font-weight: 600;">${char.comparisons_count}</span>
          <span style="font-size: 0.75rem; color: var(--text-muted);">(${char.wins_count}W-${char.losses_count}L-${char.ties_count}T)</span>
        </td>
        <td class="col-actions">
          <div style="display: flex; gap: 0.35rem; justify-content: flex-end;">
            <button class="btn btn-sm btn-inspect-char">Inspect</button>
            <button class="btn btn-sm btn-secondary btn-reset-comps-char" title="Reset comparisons for this character">🔄</button>
            <button class="btn btn-sm btn-danger btn-remove-char" title="Remove character">🗑️</button>
          </div>
        </td>
      `;
      tr.querySelector(".btn-inspect-char").addEventListener("click", (e) => {
        e.stopPropagation();
        window.inspectCharacter(char.id);
      });
      tr.querySelector(".btn-reset-comps-char").addEventListener("click", (e) => {
        e.stopPropagation();
        window.resetCharacterComparisons(char.id, char.name);
      });
      tr.querySelector(".btn-remove-char").addEventListener("click", (e) => {
        e.stopPropagation();
        window.removeCharacter(char.id, char.name);
      });
      el.rankingsTbody.appendChild(tr);
    });
  }

  const EXCLUDED_ATTRIBUTE_KEYS = new Set([
    "rating", "image", "imageurl", "image_url", "avatar", "photo", "picture", "url", "malurl"
  ]);

  function renderAttributePills(attrs) {
    if (!attrs) return "";
    return Object.entries(attrs)
      .filter(([k, v]) => {
        if (!k || v === undefined || v === null) return false;
        const kLower = k.toLowerCase().trim();
        if (EXCLUDED_ATTRIBUTE_KEYS.has(kLower)) return false;
        const vStr = String(v).trim();
        if (vStr.startsWith("http://") || vStr.startsWith("https://") || vStr.startsWith("data:")) return false;
        return true;
      })
      .map(([k, v]) => {
        const kLower = k.toLowerCase();
        const isHighlight = kLower === "series" || kLower === "type";
        const valStr = kLower === "popularity" && !String(v).startsWith("#") ? `#${v}` : String(v);
        return `<span class="attribute-tag ${isHighlight ? "series" : ""}" title="${escapeHtml(k)}: ${escapeHtml(valStr)}">${escapeHtml(valStr)}</span>`;
      })
      .join("");
  }

  function updateSeriesFilterDropdown() {
    const currentVal = el.rankingsSeriesFilter.value;
    const seriesVals = new Set();
    const typeVals = new Set();

    state.rankings.forEach((c) => {
      if (c.attributes && c.attributes.Series) {
        seriesVals.add(c.attributes.Series);
      }
      if (c.attributes && c.attributes.Type) {
        typeVals.add(c.attributes.Type);
      }
    });

    if (seriesVals.size > 0 || typeVals.size === 0) {
      state.filterMode = "series";
      state.seriesList = seriesVals;
      el.rankingsSeriesFilter.innerHTML = '<option value="">All Series</option>';
    } else {
      state.filterMode = "type";
      state.seriesList = typeVals;
      el.rankingsSeriesFilter.innerHTML = '<option value="">All Types</option>';
    }

    Array.from(state.seriesList).sort().forEach((val) => {
      const opt = document.createElement("option");
      opt.value = val;
      opt.textContent = val;
      if (val === currentVal) opt.selected = true;
      el.rankingsSeriesFilter.appendChild(opt);
    });
  }

  async function loadBacklogStatus() {
    try {
      const res = await fetch("/api/pool/status?preview_limit=50");
      if (!res.ok) return;
      const data = await res.json();
      state.poolStatus = data;

      const queuedCount = data.queued_count || 0;
      if (el.statQueuedCount) el.statQueuedCount.textContent = queuedCount;
      if (el.statQueuedChip) el.statQueuedChip.style.display = queuedCount > 0 ? "flex" : "none";
      if (el.backlogTotalCount) el.backlogTotalCount.textContent = queuedCount;
      if (el.backlogQueueCard) el.backlogQueueCard.style.display = queuedCount > 0 ? "block" : "none";

      if (el.backlogTbody) {
        const items = data.next_up || [];
        if (items.length === 0) {
          el.backlogTbody.innerHTML = `<tr><td colspan="4" style="text-align: center; color: var(--text-muted); padding: 1.25rem;">Backlog is empty — all items are active.</td></tr>`;
        } else {
          el.backlogTbody.innerHTML = items
            .map((item, idx) => {
              const attrs = item.attributes || {};
              const imgUrl = getCharacterImage(item);
              const initials = getCharacterInitials(item.name);
              const grad = getCharacterColor(item.name);
              const thumbHtml = imgUrl
                ? `<img src="${escapeHtml(imgUrl)}" class="ranking-thumb" alt="${escapeHtml(item.name)}" loading="lazy" onerror="this.style.display='none'; this.nextElementSibling.style.display='flex';"><div class="ranking-thumb-placeholder" style="display: none; background: ${grad};">${initials}</div>`
                : `<div class="ranking-thumb-placeholder" style="background: ${grad};">${initials}</div>`;
              const popText = attrs.Popularity ? `Pop #${attrs.Popularity}` : "";
              const typeText = attrs.Type || "";
              const epText = attrs.Episodes ? `${attrs.Episodes} ep` : "";
              const metaParts = [typeText, popText, epText].filter(Boolean).join(" · ");
              return `
                <tr style="cursor: default;">
                  <td style="font-weight: 700; color: var(--text-muted);">#${idx + 1}</td>
                  <td>
                    <div class="ranking-char-cell">
                      ${thumbHtml}
                      <div style="min-width: 0; overflow: hidden;">
                        <strong style="color: #fff; font-size: 0.9rem; display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">${escapeHtml(item.name)}</strong>
                        ${attrs.Romaji ? `<div style="font-size: 0.74rem; color: var(--text-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">${escapeHtml(attrs.Romaji)}</div>` : ""}
                      </div>
                    </div>
                  </td>
                  <td style="font-size: 0.82rem; color: var(--text-secondary);">${escapeHtml(metaParts || "--")}</td>
                  <td style="text-align: right;">
                    <button type="button" class="btn btn-sm btn-primary" onclick="window.admitSingleItem('${escapeHtml(item.id)}')">+ Admit</button>
                  </td>
                </tr>
              `;
            })
            .join("");
        }
      }
    } catch (err) {
      console.debug("Failed to load pool status:", err);
    }
  }

  async function admitNextItems(count) {
    const n = parseInt(count, 10);
    if (!Number.isFinite(n) || n <= 0) {
      showToast("Enter a positive number of items to admit.", "error");
      return;
    }
    try {
      const res = await fetch("/api/pool/admit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ count: n }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to admit items");

      if (data.admitted_count === 0) {
        showToast("Backlog is already empty.", "info");
      } else {
        const previewNames = (data.admitted_items || []).slice(0, 3).map((x) => x.name).join(", ");
        const extra = data.admitted_count > 3 ? ` (+${data.admitted_count - 3} more)` : "";
        showToast(`Admitted ${data.admitted_count}: ${previewNames}${extra}`, "success");
      }
      await updateHeaderStats();
      await loadRankings();
      await loadNextPair();
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  window.admitSingleItem = async function (itemId) {
    try {
      const res = await fetch("/api/pool/admit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ item_id: itemId }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to admit item");
      showToast(`Admitted "${data.item?.name || itemId}" into active comparisons!`, "success");
      await updateHeaderStats();
      await loadRankings();
      await loadNextPair();
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  // -------------------------------------------------------------------------
  // Analytics Screen Logic
  // -------------------------------------------------------------------------

  async function loadAnalytics() {
    try {
      const [diagRes, charsRes] = await Promise.all([
        fetch("/api/diagnostics"),
        fetch("/api/rankings"),
      ]);

      const diag = await diagRes.json();
      state.diagnostics = diag;

      // Update comparison stage progress
      if (diag.stage) {
        renderComparisonStage(diag.stage);
      }

      // Update coverage metrics
      const coveragePct = (diag.pair_coverage_ratio * 100).toFixed(1);
      el.diagCoverageVal.textContent = `${coveragePct}%`;
      el.diagPairsLine.textContent = `${diag.unique_pairs_compared} / ${diag.possible_pairs} unique pairs compared`;

      el.diagComponentsVal.textContent = diag.connected_components_count;
      el.diagConnectivityLine.textContent = diag.is_fully_connected
        ? "Graph is fully connected"
        : `${diag.connected_components_count} components (regularized by Bayesian prior)`;

      el.diagAicVal.textContent = diag.aic ? diag.aic.toFixed(1) : "--";
      el.diagBicLine.textContent = `Log-Likelihood: ${diag.log_likelihood ? diag.log_likelihood.toFixed(1) : "--"}`;

      el.diagConvergedVal.textContent = diag.converged ? "Converged" : "Iterating";
      el.diagConvergedVal.style.color = diag.converged ? "var(--accent-success)" : "var(--accent-warning)";
      el.diagGradLine.textContent = `Gradient norm: ${diag.gradient_norm ? diag.gradient_norm.toExponential(2) : "0.0"}`;

      // Populate Head-to-Head dropdowns
      const charsData = await charsRes.json();
      populateH2HDropdowns(charsData.rankings || []);

      // Render distribution histogram
      renderHistogram(diag.distribution_histogram);
    } catch (err) {
      console.error("Failed to load analytics:", err);
      showToast("Failed to load diagnostics", "error");
    }
  }

  function populateFocusDropdowns(characters) {
    if (!el.focusChar1Select) return;
    const chars = characters || state.rankings || [];
    const prev1 = state.focusChar1Id || el.focusChar1Select.value;

    el.focusChar1Select.innerHTML = '<option value="">All (Adaptive)</option>';
    const sorted = chars.slice().sort((a, b) => a.name.localeCompare(b.name));
    sorted.forEach((c) => {
      const opt = document.createElement("option");
      opt.value = c.id;
      opt.textContent = c.name;
      el.focusChar1Select.appendChild(opt);
    });

    if (prev1 && sorted.some((c) => c.id === prev1)) {
      el.focusChar1Select.value = prev1;
      state.focusChar1Id = prev1;
    } else {
      el.focusChar1Select.value = "";
      state.focusChar1Id = null;
    }

    populateFocusChar2Options(chars);
  }

  function populateFocusChar2Options(characters) {
    if (!el.focusChar2Select || !el.focusVsLabel) return;
    const chars = characters || state.rankings || [];

    if (!state.focusChar1Id) {
      el.focusVsLabel.style.display = "none";
      el.focusChar2Select.style.display = "none";
      state.focusChar2Id = null;
      return;
    }

    el.focusVsLabel.style.display = "inline";
    el.focusChar2Select.style.display = "inline-block";

    const prev2 = state.focusChar2Id || el.focusChar2Select.value;
    el.focusChar2Select.innerHTML = '<option value="">Auto Opponent</option>';

    const sortedOpponents = chars
      .filter((c) => c.id !== state.focusChar1Id)
      .slice()
      .sort((a, b) => a.name.localeCompare(b.name));

    sortedOpponents.forEach((c) => {
      const opt = document.createElement("option");
      opt.value = c.id;
      opt.textContent = c.name;
      el.focusChar2Select.appendChild(opt);
    });

    if (prev2 && sortedOpponents.some((c) => c.id === prev2)) {
      el.focusChar2Select.value = prev2;
      state.focusChar2Id = prev2;
    } else {
      el.focusChar2Select.value = "";
      state.focusChar2Id = null;
    }
  }

  function populateH2HDropdowns(characters) {
    const prevC1 = el.h2hChar1.value;
    const prevC2 = el.h2hChar2.value;

    el.h2hChar1.innerHTML = "";
    el.h2hChar2.innerHTML = "";

    characters.forEach((c, idx) => {
      const opt1 = document.createElement("option");
      opt1.value = c.id;
      opt1.textContent = c.name;

      const opt2 = document.createElement("option");
      opt2.value = c.id;
      opt2.textContent = c.name;

      el.h2hChar1.appendChild(opt1);
      el.h2hChar2.appendChild(opt2);
    });

    if (prevC1) el.h2hChar1.value = prevC1;
    if (prevC2) el.h2hChar2.value = prevC2;
    else if (characters.length > 1) el.h2hChar2.selectedIndex = 1;

    updateHeadToHead();
  }

  async function updateHeadToHead() {
    const c1 = el.h2hChar1.value;
    const c2 = el.h2hChar2.value;
    if (!c1 || !c2) return;

    try {
      const res = await fetch(`/api/head-to-head?char1=${encodeURIComponent(c1)}&char2=${encodeURIComponent(c2)}`);
      const data = await res.json();

      const p1Pct = (data.prob_char1_wins * 100).toFixed(1);
      const ptPct = (data.prob_tie * 100).toFixed(1);
      const p2Pct = (data.prob_char2_wins * 100).toFixed(1);

      el.h2hP1.textContent = `${p1Pct}%`;
      el.h2hPt.textContent = `${ptPct}%`;
      el.h2hP2.textContent = `${p2Pct}%`;

      el.h2hBar1.style.width = `${p1Pct}%`;
      el.h2hBarT.style.width = `${ptPct}%`;
      el.h2hBar2.style.width = `${p2Pct}%`;

      el.h2hHistoryLine.textContent = `Historical direct matchups: ${data.total_matchups} (${data.char1_wins} wins, ${data.char2_wins} losses, ${data.ties} ties)`;
    } catch (err) {
      console.error("Failed to update H2H prediction:", err);
    }
  }

  function renderHistogram(histogram) {
    if (!histogram || !el.histogramCanvas) return;
    const canvas = el.histogramCanvas;
    const ctx = canvas.getContext("2d");
    const dpr = window.devicePixelRatio || 1;

    canvas.width = canvas.clientWidth * dpr;
    canvas.height = canvas.clientHeight * dpr;
    ctx.scale(dpr, dpr);

    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    ctx.clearRect(0, 0, w, h);

    const bins = Object.entries(histogram);
    const maxCount = Math.max(...bins.map(([, count]) => count), 1);

    const paddingLeft = 35;
    const paddingBottom = 25;
    const paddingTop = 15;
    const paddingRight = 15;

    const chartW = w - paddingLeft - paddingRight;
    const chartH = h - paddingTop - paddingBottom;
    const barW = chartW / bins.length;

    // Draw axes
    ctx.strokeStyle = "#334155";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(paddingLeft, paddingTop);
    ctx.lineTo(paddingLeft, h - paddingBottom);
    ctx.lineTo(w - paddingRight, h - paddingBottom);
    ctx.stroke();

    // Bars
    bins.forEach(([binLabel, count], idx) => {
      const barH = (count / maxCount) * chartH;
      const x = paddingLeft + idx * barW + 4;
      const y = h - paddingBottom - barH;
      const actualBarW = Math.max(2, barW - 8);

      // Gradient bar
      const grad = ctx.createLinearGradient(0, y, 0, h - paddingBottom);
      grad.addColorStop(0, "#6366f1");
      grad.addColorStop(1, "#3730a3");

      ctx.fillStyle = grad;
      ctx.fillRect(x, y, actualBarW, barH);

      // Label below bar
      ctx.fillStyle = "#94a3b8";
      ctx.font = "10px sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(binLabel.split("-")[0], x + actualBarW / 2, h - paddingBottom + 14);

      // Count above bar
      if (count > 0) {
        ctx.fillStyle = "#f8fafc";
        ctx.fillText(count.toString(), x + actualBarW / 2, y - 4);
      }
    });
  }

  // -------------------------------------------------------------------------
  // Calibration Screen Logic
  // -------------------------------------------------------------------------

  async function populateReferenceCharacterDropdowns() {
    if (state.rankings.length === 0) {
      try {
        const res = await fetch("/api/rankings");
        const data = await res.json();
        state.rankings = data.rankings || [];
      } catch (err) {
        console.error("Failed to load characters for calibration:", err);
      }
    }

    const chars = state.rankings;
    if (!el.calibRefList || !el.calibRefHint) return;

    if (chars.length === 0) {
      el.calibRefList.innerHTML = '<div style="color: var(--text-muted); font-size: 0.85rem;">No characters available</div>';
      el.calibRefHint.innerHTML = '<span style="color: var(--accent-warning);">⚠️ Please import a character collection first.</span>';
      return;
    }

    const sortedChars = chars.slice().sort((a, b) => a.raw_score - b.raw_score);

    // Initialize state.referenceRows from config if not yet set or too small
    if (!state.referenceRows || state.referenceRows.length < 2) {
      if (state.config && state.config.reference_characters && state.config.reference_characters.length >= 2) {
        state.referenceRows = state.config.reference_characters.map(rc => ({
          character_id: rc.character_id,
          target_rating: rc.target_rating,
        }));
      } else {
        state.referenceRows = [
          { character_id: sortedChars[0].id, target_rating: 4.0 },
          { character_id: sortedChars[sortedChars.length - 1].id, target_rating: 8.5 },
        ];
      }
    }

    renderReferenceCharacterRows();
    updateReferenceCharactersPreview();
  }

  function renderReferenceCharacterRows() {
    if (!el.calibRefList) return;
    el.calibRefList.innerHTML = "";

    const chars = state.rankings;
    const sortedChars = chars.slice().sort((a, b) => a.raw_score - b.raw_score);
    const canRemove = state.referenceRows.length > 2;

    state.referenceRows.forEach((row, idx) => {
      const rowDiv = document.createElement("div");
      rowDiv.className = "calib-ref-row";
      rowDiv.style.cssText = "display: flex; gap: 0.5rem; align-items: center; background: var(--bg-primary); padding: 0.5rem 0.65rem; border-radius: var(--radius-sm); border: 1px solid var(--border-color);";

      const badge = document.createElement("span");
      badge.style.cssText = "font-weight: 700; color: var(--text-muted); min-width: 1.6rem; font-size: 0.8rem;";
      badge.textContent = `#${idx + 1}`;
      rowDiv.appendChild(badge);

      const select = document.createElement("select");
      select.className = "form-control calib-ref-select";
      select.style.cssText = "flex: 2; font-size: 0.85rem;";
      if (idx === 0) select.id = "calib-ref1-id";
      else if (idx === 1) select.id = "calib-ref2-id";

      sortedChars.forEach(c => {
        const opt = document.createElement("option");
        opt.value = c.id;
        const thetaStr = (c.raw_score >= 0 ? "+" : "") + c.raw_score.toFixed(2);
        opt.textContent = `${c.name} (θ = ${thetaStr}, ${c.comparisons_count} comps)`;
        if (c.id === row.character_id) {
          opt.selected = true;
        }
        select.appendChild(opt);
      });

      select.addEventListener("change", (e) => {
        state.referenceRows[idx].character_id = e.target.value;
        updateReferenceCharactersPreview();
      });
      rowDiv.appendChild(select);

      const input = document.createElement("input");
      input.type = "number";
      input.className = "form-control calib-ref-rating";
      input.style.cssText = "flex: 1; max-width: 120px; font-size: 0.85rem;";
      input.placeholder = "Target (0-10)";
      input.min = "0";
      input.max = "10";
      input.step = "any";
      input.value = row.target_rating;
      if (idx === 0) input.id = "calib-ref1-rating";
      else if (idx === 1) input.id = "calib-ref2-rating";

      input.addEventListener("input", (e) => {
        state.referenceRows[idx].target_rating = parseFloat(e.target.value);
        updateReferenceCharactersPreview();
      });
      rowDiv.appendChild(input);

      const btnRemove = document.createElement("button");
      btnRemove.type = "button";
      btnRemove.className = "btn btn-sm btn-danger";
      btnRemove.innerHTML = "&times;";
      btnRemove.title = canRemove ? "Remove reference anchor" : "Minimum 2 reference anchors required";
      btnRemove.style.cssText = `padding: 0.2rem 0.5rem; font-size: 0.9rem; line-height: 1; ${canRemove ? '' : 'opacity: 0.3; cursor: not-allowed;'}`;
      if (!canRemove) {
        btnRemove.disabled = true;
      } else {
        btnRemove.addEventListener("click", () => {
          state.referenceRows.splice(idx, 1);
          renderReferenceCharacterRows();
          updateReferenceCharactersPreview();
        });
      }
      rowDiv.appendChild(btnRemove);

      el.calibRefList.appendChild(rowDiv);
    });
  }

  function addReferenceCharacterRow() {
    const chars = state.rankings;
    if (chars.length === 0) return;

    const usedIds = new Set(state.referenceRows.map(r => r.character_id));
    const sortedChars = chars.slice().sort((a, b) => a.raw_score - b.raw_score);
    const available = sortedChars.find(c => !usedIds.has(c.id));
    const chosen = available ? available : sortedChars[0];

    const currentA = parseFloat(el.calibInputA.value) || 1.0;
    const currentB = parseFloat(el.calibInputB.value) || 0.0;
    const z = -currentA * (chosen.raw_score - currentB);
    const approxR = 10.0 / (1.0 + Math.exp(Math.max(-10, Math.min(10, z))));

    state.referenceRows.push({
      character_id: chosen.id,
      target_rating: parseFloat(approxR.toFixed(1)),
    });

    renderReferenceCharacterRows();
    updateReferenceCharactersPreview();
  }

  function evalSpline(spline, theta) {
    if (!spline || !spline.anchors || spline.anchors.length < 2) return 5.0;
    const anchors = spline.anchors;
    const n = anchors.length;

    // Lower tail: theta <= theta_0
    if (theta <= anchors[0].theta) {
      const z = -spline.a_L * (theta - spline.b_L);
      if (z > 50) return 0.0;
      if (z < -50) return 10.0;
      return 10.0 / (1.0 + Math.exp(z));
    }

    // Upper tail: theta >= theta_{n-1}
    if (theta >= anchors[n - 1].theta) {
      const z = -spline.a_R * (theta - spline.b_R);
      if (z > 50) return 0.0;
      if (z < -50) return 10.0;
      return 10.0 / (1.0 + Math.exp(z));
    }

    // Internal spline segments: find interval i where anchors[i].theta <= theta <= anchors[i+1].theta
    let idx = 0;
    for (let i = 0; i < n - 1; i++) {
      if (anchors[i].theta <= theta && theta <= anchors[i + 1].theta) {
        idx = i;
        break;
      }
    }

    const x0 = anchors[idx].theta;
    const x1 = anchors[idx + 1].theta;
    const y0 = anchors[idx].rating;
    const y1 = anchors[idx + 1].rating;
    const d0 = spline.derivatives[idx];
    const d1 = spline.derivatives[idx + 1];
    const h = x1 - x0;

    const t = (theta - x0) / h;
    const h00 = (1.0 + 2.0 * t) * Math.pow(1.0 - t, 2);
    const h10 = t * Math.pow(1.0 - t, 2);
    const h01 = Math.pow(t, 2) * (3.0 - 2.0 * t);
    const h11 = Math.pow(t, 2) * (t - 1.0);

    const val = h00 * y0 + h10 * h * d0 + h01 * y1 + h11 * h * d1;
    return Math.max(0.0, Math.min(10.0, val));
  }

  function updateReferenceCharactersPreview() {
    if (!el.calibRefHint) return;

    if (!state.referenceRows || state.referenceRows.length < 2) {
      el.calibRefHint.innerHTML = '<span style="color: var(--text-muted);">Please configure at least two reference anchors above.</span>';
      return;
    }

    const seenIds = new Set();
    const rows = [];
    for (let i = 0; i < state.referenceRows.length; i++) {
      const r = state.referenceRows[i];
      if (!r.character_id) {
        el.calibRefHint.innerHTML = `<span style="color: var(--accent-warning);">⚠️ Please select a character for anchor #${i + 1}.</span>`;
        return;
      }
      if (seenIds.has(r.character_id)) {
        const c = state.rankings.find(x => x.id === r.character_id);
        const name = c ? c.name : r.character_id;
        el.calibRefHint.innerHTML = `<span style="color: var(--accent-warning);">⚠️ Duplicate character: <strong>${escapeHtml(name)}</strong> is selected multiple times. All reference anchors must be distinct.</span>`;
        return;
      }
      seenIds.add(r.character_id);

      if (isNaN(r.target_rating) || r.target_rating <= 0.0 || r.target_rating >= 10.0) {
        el.calibRefHint.innerHTML = `<span style="color: var(--accent-warning);">⚠️ Target rating for anchor #${i + 1} must be strictly between 0 and 10 (got ${r.target_rating}).</span>`;
        return;
      }

      const c = state.rankings.find(x => x.id === r.character_id);
      if (!c) {
        el.calibRefHint.innerHTML = `<span style="color: var(--accent-warning);">⚠️ Character ID ${escapeHtml(r.character_id)} not found.</span>`;
        return;
      }

      rows.push({
        id: r.character_id,
        name: c.name,
        theta: c.raw_score,
        target_rating: r.target_rating,
      });
    }

    const thetas = rows.map(r => r.theta);
    const minTh = Math.min(...thetas);
    const maxTh = Math.max(...thetas);
    if (Math.abs(maxTh - minTh) < 0.001) {
      el.calibRefHint.innerHTML = `
        <span style="color: var(--accent-warning);">
          ⚠️ <strong>Identical preference scores:</strong> Selected characters have identical θ = ${minTh.toFixed(2)}.<br>
          Reference characters must have distinct scores established through comparisons.
        </span>
      `;
      return;
    }

    const curveType = el.calibCurveType ? el.calibCurveType.value : "logistic";

    if (curveType === "monotone_spline") {
      const sortedRows = rows.slice().sort((a, b) => a.theta - b.theta);
      const n = sortedRows.length;
      const prec = state.config?.rating_precision ?? 1;

      // Verify strict monotonicity
      for (let i = 0; i < n - 1; i++) {
        if (sortedRows[i + 1].target_rating <= sortedRows[i].target_rating) {
          el.calibRefHint.innerHTML = `
            <span style="color: var(--accent-warning);">
              ⚠️ <strong>Target ratings contradict score ordering:</strong><br>
              Exact Monotone Spline requires higher preference scores to map to strictly higher ratings.<br>
              "${escapeHtml(sortedRows[i].name)}" (θ = ${sortedRows[i].theta.toFixed(2)}) has target ${sortedRows[i].target_rating.toFixed(prec)}, but higher "${escapeHtml(sortedRows[i + 1].name)}" (θ = ${sortedRows[i + 1].theta.toFixed(2)}) has target ${sortedRows[i + 1].target_rating.toFixed(prec)}.
            </span>
          `;
          state.previewSpline = null;
          drawCalibrationCurve();
          return;
        }
      }

      try {
        const h = [];
        const deltas = [];
        for (let i = 0; i < n - 1; i++) {
          const dh = sortedRows[i + 1].theta - sortedRows[i].theta;
          h.push(dh);
          deltas.push((sortedRows[i + 1].target_rating - sortedRows[i].target_rating) / dh);
        }

        const d = new Array(n).fill(0.0);
        if (n === 2) {
          d[0] = d[1] = deltas[0];
        } else {
          for (let i = 1; i < n - 1; i++) {
            d[i] = (3.0 * deltas[i - 1] * deltas[i]) / (Math.max(deltas[i - 1], deltas[i]) + 2.0 * Math.min(deltas[i - 1], deltas[i]));
          }
          const d0_raw = ((2.0 * h[0] + h[1]) * deltas[0] - h[0] * deltas[1]) / (h[0] + h[1]);
          d[0] = Math.max(1e-4, Math.min(3.0 * deltas[0], d0_raw > 0 ? d0_raw : deltas[0]));
          const dn_raw = ((2.0 * h[n - 2] + h[n - 3]) * deltas[n - 2] - h[n - 2] * deltas[n - 3]) / (h[n - 2] + h[n - 3]);
          d[n - 1] = Math.max(1e-4, Math.min(3.0 * deltas[n - 2], dn_raw > 0 ? dn_raw : deltas[n - 2]));
        }

        const r0 = sortedRows[0].target_rating;
        const rn = sortedRows[n - 1].target_rating;
        const logit = p => Math.log(p / (1.0 - p));

        const a_L = Math.max(1e-4, (10.0 * d[0]) / (r0 * (10.0 - r0)));
        const b_L = sortedRows[0].theta - (1.0 / a_L) * logit(r0 / 10.0);

        const a_R = Math.max(1e-4, (10.0 * d[n - 1]) / (rn * (10.0 - rn)));
        const b_R = sortedRows[n - 1].theta - (1.0 / a_R) * logit(rn / 10.0);

        state.previewSpline = {
          anchors: sortedRows.map(r => ({ theta: r.theta, rating: r.target_rating })),
          derivatives: d,
          a_L,
          b_L,
          a_R,
          b_R,
        };

        const effA = (a_L + a_R) / 2.0;
        const effB = (b_L + b_R) / 2.0;
        el.calibInputA.value = Math.max(0.1, Math.min(5.0, effA));
        el.calibInputB.value = Math.max(-5.0, Math.min(5.0, effB));
        el.valDispA.textContent = effA.toFixed(2);
        el.valDispB.textContent = effB.toFixed(2);

        let rowsSummary = sortedRows.map(r => `• <strong>${escapeHtml(r.name)}</strong> (θ = ${r.theta.toFixed(2)}) &rarr; <strong>Target ${r.target_rating.toFixed(prec)}</strong> (Exact Match)`).join("<br>");

        el.calibRefHint.innerHTML = `
          <div style="color: var(--accent-success);">
            ✓ <strong>Exact Monotone Spline (PCHIP, 100% anchor pass-through):</strong><br>
            ${rowsSummary}<br>
            • Tail slopes: a<sub>L</sub> = ${a_L.toFixed(2)}, a<sub>R</sub> = ${a_R.toFixed(2)}. Zero residual error across all ${n} anchors.
          </div>
        `;

        drawCalibrationCurve();
      } catch (err) {
        console.error("Spline preview solve error:", err);
      }
      return;
    }

    // Logistic Sigmoid (OLS) fitting
    state.previewSpline = null;
    try {
      const n = rows.length;
      const ys = rows.map(r => {
        const p = Math.min(Math.max(r.target_rating / 10.0, 1e-7), 1.0 - 1e-7);
        return Math.log(p / (1.0 - p));
      });

      const thetaBar = thetas.reduce((s, t) => s + t, 0) / n;
      const yBar = ys.reduce((s, y) => s + y, 0) / n;

      let sThetaTheta = 0;
      let sThetaY = 0;
      for (let i = 0; i < n; i++) {
        const dTh = thetas[i] - thetaBar;
        const dY = ys[i] - yBar;
        sThetaTheta += dTh * dTh;
        sThetaY += dTh * dY;
      }

      if (sThetaTheta < 1e-7) {
        el.calibRefHint.innerHTML = '<span style="color: var(--accent-warning);">⚠️ Reference character preference scores must not all be identical.</span>';
        return;
      }

      const a = sThetaY / sThetaTheta;
      if (a <= 0) {
        el.calibRefHint.innerHTML = `
          <span style="color: var(--accent-warning);">
            ⚠️ <strong>Target ratings contradict comparison preferences:</strong><br>
            Higher preference scores (θ) must generally map to higher target ratings so the slope parameter is positive.
          </span>
        `;
        return;
      }

      const c = yBar - a * thetaBar;
      const b = -c / a;

      let ssTot = 0;
      let ssRes = 0;
      for (let i = 0; i < n; i++) {
        ssTot += (ys[i] - yBar) * (ys[i] - yBar);
        const yPred = a * thetas[i] + c;
        ssRes += (ys[i] - yPred) * (ys[i] - yPred);
      }
      const rSquared = ssTot > 1e-9 ? Math.max(0, 1.0 - (ssRes / ssTot)) : 1.0;

      el.calibInputA.value = Math.max(0.1, Math.min(5.0, a));
      el.calibInputB.value = Math.max(-5.0, Math.min(5.0, b));
      el.valDispA.textContent = a.toFixed(2);
      el.valDispB.textContent = b.toFixed(2);

      const prec = state.config?.rating_precision ?? 1;
      let rowsSummary = rows.map(r => `• <strong>${escapeHtml(r.name)}</strong> (θ = ${r.theta.toFixed(2)}) &rarr; Target ${r.target_rating.toFixed(prec)}`).join("<br>");

      const fitTypeDesc = n === 2
        ? "Exact 2-point analytical solution"
        : `Ordinary Least Squares regression (R² = ${(rSquared * 100).toFixed(1)}% across ${n} anchors)`;

      el.calibRefHint.innerHTML = `
        <div style="color: var(--accent-success);">
          ✓ <strong>${fitTypeDesc}:</strong><br>
          ${rowsSummary}<br>
          • Fitted parameters: <strong>slope a = ${a.toFixed(2)}</strong>, <strong>midpoint b = ${b.toFixed(2)}</strong> (score for R = 5.0).
        </div>
      `;

      drawCalibrationCurve();
    } catch (err) {
      console.error("Preview solve error:", err);
    }
  }

  function drawCalibrationCurve() {
    const canvas = el.calibrationCanvas;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const dpr = window.devicePixelRatio || 1;

    canvas.width = canvas.clientWidth * dpr;
    canvas.height = canvas.clientHeight * dpr;
    ctx.scale(dpr, dpr);

    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    ctx.clearRect(0, 0, w, h);

    const a = parseFloat(el.calibInputA.value);
    const b = parseFloat(el.calibInputB.value);

    const padLeft = 40;
    const padRight = 20;
    const padTop = 20;
    const padBottom = 30;

    const chartW = w - padLeft - padRight;
    const chartH = h - padTop - padBottom;

    const minTheta = -4.0;
    const maxTheta = 4.0;

    // Grid lines
    ctx.strokeStyle = "#1e293b";
    ctx.lineWidth = 1;
    for (let r = 0; r <= 10; r += 2) {
      const y = padTop + chartH - (r / 10.0) * chartH;
      ctx.beginPath();
      ctx.moveTo(padLeft, y);
      ctx.lineTo(w - padRight, y);
      ctx.stroke();

      ctx.fillStyle = "#64748b";
      ctx.font = "10px sans-serif";
      ctx.textAlign = "right";
      ctx.fillText(r.toString(), padLeft - 6, y + 3);
    }

    // Axes
    ctx.strokeStyle = "#334155";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(padLeft, padTop);
    ctx.lineTo(padLeft, h - padBottom);
    ctx.lineTo(w - padRight, h - padBottom);
    ctx.stroke();

    // Theta axis labels
    for (let th = -4; th <= 4; th += 2) {
      const x = padLeft + ((th - minTheta) / (maxTheta - minTheta)) * chartW;
      ctx.fillStyle = "#64748b";
      ctx.font = "10px sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(th.toString(), x, h - padBottom + 15);
    }

    // Draw Sigmoid or Monotone Spline Curve
    ctx.strokeStyle = "#818cf8";
    ctx.lineWidth = 2.5;
    ctx.beginPath();

    const isSpline = el.calibMode.value === "reference_characters" &&
      el.calibCurveType && el.calibCurveType.value === "monotone_spline" &&
      state.previewSpline;

    const steps = 150;
    for (let i = 0; i <= steps; i++) {
      const th = minTheta + (i / steps) * (maxTheta - minTheta);
      let r;
      if (isSpline) {
        r = evalSpline(state.previewSpline, th);
      } else {
        const z = -a * (th - b);
        r = 10.0 / (1.0 + Math.exp(Math.max(-50, Math.min(50, z))));
      }

      const x = padLeft + ((th - minTheta) / (maxTheta - minTheta)) * chartW;
      const y = padTop + chartH - (r / 10.0) * chartH;

      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();

    // Mark midpoint (b, 5.0) for standard logistic curve
    if (!isSpline) {
      const midX = padLeft + ((b - minTheta) / (maxTheta - minTheta)) * chartW;
      const midY = padTop + chartH - (5.0 / 10.0) * chartH;
      ctx.fillStyle = "#f59e0b";
      ctx.beginPath();
      ctx.arc(midX, midY, 5, 0, Math.PI * 2);
      ctx.fill();
    }

    // If reference characters mode is active, mark all reference anchor points
    if (el.calibMode.value === "reference_characters" && state.referenceRows && state.referenceRows.length >= 2) {
      const prec = state.config?.rating_precision ?? 1;
      state.referenceRows.forEach(row => {
        const c = state.rankings.find(x => x.id === row.character_id);
        if (c && !isNaN(row.target_rating) && row.target_rating > 0 && row.target_rating < 10) {
          const ptX = padLeft + ((c.raw_score - minTheta) / (maxTheta - minTheta)) * chartW;
          const ptY = padTop + chartH - (row.target_rating / 10.0) * chartH;

          ctx.fillStyle = "#10b981";
          ctx.beginPath();
          ctx.arc(ptX, ptY, 5, 0, Math.PI * 2);
          ctx.fill();

          ctx.strokeStyle = "#fff";
          ctx.lineWidth = 1.5;
          ctx.stroke();

          ctx.fillStyle = "#f8fafc";
          ctx.font = "bold 9px sans-serif";
          ctx.textAlign = "center";
          ctx.fillText(`${c.name}: ${row.target_rating.toFixed(prec)}`, ptX, ptY - 8);
        }
      });
    }
  }

  async function applyCalibration() {
    const mode = el.calibMode.value;
    const precision = parseInt(el.calibPrecision.value, 10);
    const curveType = el.calibCurveType ? el.calibCurveType.value : "logistic";
    const payload = {
      mode: mode,
      rating_precision: precision,
      curve_type: curveType,
    };

    if (mode === "parameters") {
      payload.logistic_a = parseFloat(el.calibInputA.value);
      payload.logistic_b = parseFloat(el.calibInputB.value);
    } else if (mode === "reference_characters") {
      if (!state.referenceRows || state.referenceRows.length < 2) {
        showToast("Please provide at least 2 reference characters.", "error");
        return;
      }
      const seen = new Set();
      for (let i = 0; i < state.referenceRows.length; i++) {
        const r = state.referenceRows[i];
        if (!r.character_id) {
          showToast(`Please select a character for reference anchor #${i + 1}.`, "error");
          return;
        }
        if (seen.has(r.character_id)) {
          showToast("All reference characters must be unique.", "error");
          return;
        }
        seen.add(r.character_id);
        if (isNaN(r.target_rating) || r.target_rating <= 0.0 || r.target_rating >= 10.0) {
          showToast(`Target rating for anchor #${i + 1} must be strictly between 0 and 10.`, "error");
          return;
        }
      }

      payload.reference_characters = state.referenceRows.map(r => ({
        character_id: r.character_id,
        target_rating: r.target_rating,
      }));
    }

    try {
      const res = await fetch("/api/calibration", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to update calibration");

      if (data.calibration?.rating_precision !== undefined) {
        if (!state.config) state.config = {};
        state.config.rating_precision = data.calibration.rating_precision;
      }
      if (data.calibration?.curve_type && el.calibCurveType) {
        el.calibCurveType.value = data.calibration.curve_type;
      }

      const curveLabel = data.calibration?.curve_type === "monotone_spline" ? "Exact Monotone Spline" : "Logistic Sigmoid";
      showToast(`Calibration applied (${curveLabel})! Slope a = ${data.calibration.logistic_a.toFixed(2)}, Center b = ${data.calibration.logistic_b.toFixed(2)}. Snapshot v${data.snapshot_version} created.`, "success");
      updateHeaderStats();
      await loadRankings();
      drawCalibrationCurve();
    } catch (err) {
      console.error("Calibration error:", err);
      showToast(err.message, "error");
    }
  }

  // -------------------------------------------------------------------------
  // History & Snapshots Logic
  // -------------------------------------------------------------------------

  async function loadHistoryAndSnapshots() {
    try {
      const [snapsRes, histRes] = await Promise.all([
        fetch("/api/snapshots?summary=true&limit=200"),
        fetch("/api/comparisons/history?limit=100"),
      ]);

      const snapsData = await snapsRes.json();
      const histData = await histRes.json();

      state.snapshots = snapsData.snapshots || [];

      // Render Snapshots
      el.snapshotsTbody.innerHTML = "";
      state.snapshots.slice().reverse().forEach((snap) => {
        const tr = document.createElement("tr");
        tr.innerHTML = `
          <td><strong>v${snap.version}</strong></td>
          <td>${snap.comparison_count}</td>
          <td style="font-size: 0.75rem; color: var(--text-muted);">${formatDate(snap.timestamp)}</td>
          <td style="font-size: 0.75rem;">${escapeHtml(snap.model_name)}</td>
        `;
        el.snapshotsTbody.appendChild(tr);
      });

      // Render History Log
      el.historyTbody.innerHTML = "";
      (histData.history || []).forEach((c) => {
        const tr = document.createElement("tr");
        let outcomeBadge = "";
        if (c.result === "char1") {
          outcomeBadge = `<span style="color: var(--accent-success); font-weight: 600;">${escapeHtml(c.char1_name)} won</span>`;
        } else if (c.result === "char2") {
          outcomeBadge = `<span style="color: var(--accent-info); font-weight: 600;">${escapeHtml(c.char2_name)} won</span>`;
        } else if (c.is_tie) {
          outcomeBadge = `<span style="color: var(--accent-warning); font-weight: 600;">Tie</span>`;
        } else if (c.is_skip) {
          outcomeBadge = `<span style="color: var(--text-muted); font-style: italic;">Skipped</span>`;
        }

        tr.innerHTML = `
          <td style="color: var(--text-muted); font-size: 0.75rem;">${c.seq}</td>
          <td><strong>${escapeHtml(c.char1_name)}</strong></td>
          <td><strong>${escapeHtml(c.char2_name)}</strong></td>
          <td class="history-outcome-cell">${outcomeBadge}</td>
          <td style="font-size: 0.75rem; color: var(--text-muted);">${formatDate(c.timestamp)}</td>
          <td class="history-actions-cell">
            <button class="btn btn-sm btn-secondary btn-edit-comparison" title="Edit comparison outcome">✏️</button>
          </td>
        `;

        const outcomeCell = tr.querySelector(".history-outcome-cell");
        const actionsCell = tr.querySelector(".history-actions-cell");
        const editBtn = tr.querySelector(".btn-edit-comparison");

        editBtn.addEventListener("click", () => {
          const select = document.createElement("select");
          select.className = "form-control";
          select.style.cssText = "padding: 0.25rem 0.4rem; font-size: 0.8rem; min-width: 130px;";
          const options = [
            { value: "char1", label: `${c.char1_name} won` },
            { value: "char2", label: `${c.char2_name} won` },
            { value: "tie", label: "Tie" },
            { value: "skip", label: "Skipped" },
          ];
          options.forEach((opt) => {
            const o = document.createElement("option");
            o.value = opt.value;
            o.textContent = opt.label;
            if (opt.value === c.result) o.selected = true;
            select.appendChild(o);
          });

          outcomeCell.innerHTML = "";
          outcomeCell.appendChild(select);

          actionsCell.innerHTML = "";
          const saveBtn = document.createElement("button");
          saveBtn.className = "btn btn-sm btn-primary";
          saveBtn.textContent = "Save";
          saveBtn.style.marginRight = "0.25rem";

          const cancelBtn = document.createElement("button");
          cancelBtn.className = "btn btn-sm btn-secondary";
          cancelBtn.textContent = "Cancel";

          saveBtn.addEventListener("click", async () => {
            saveBtn.disabled = true;
            try {
              const res = await fetch(`/api/comparisons/${encodeURIComponent(c.id)}`, {
                method: "PATCH",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ result: select.value }),
              });
              const data = await res.json();
              if (!res.ok) throw new Error(data.error || "Failed to update comparison");
              showToast("Comparison updated and ratings recalculated.", "success");
              await loadHistoryAndSnapshots();
            } catch (err) {
              showToast(err.message || "Failed to update comparison", "error");
              saveBtn.disabled = false;
            }
          });

          cancelBtn.addEventListener("click", () => {
            outcomeCell.innerHTML = outcomeBadge;
            actionsCell.innerHTML = "";
            actionsCell.appendChild(editBtn);
          });

          actionsCell.appendChild(saveBtn);
          actionsCell.appendChild(cancelBtn);
        });

        el.historyTbody.appendChild(tr);
      });
    } catch (err) {
      console.error("Failed to load history:", err);
      showToast("Failed to load history", "error");
    }
  }

  // -------------------------------------------------------------------------
  // Import & Export Logic
  // -------------------------------------------------------------------------

  function setupImportExport() {
    // Collection drag & drop
    el.dropzoneCollection.addEventListener("click", () => el.inputFileCollection.click());
    el.dropzoneCollection.addEventListener("dragover", (e) => {
      e.preventDefault();
      el.dropzoneCollection.classList.add("dragover");
    });
    el.dropzoneCollection.addEventListener("dragleave", () => {
      el.dropzoneCollection.classList.remove("dragover");
    });
    el.dropzoneCollection.addEventListener("drop", (e) => {
      e.preventDefault();
      el.dropzoneCollection.classList.remove("dragover");
      if (e.dataTransfer.files.length) {
        handleCollectionUpload(e.dataTransfer.files[0]);
      }
    });
    el.inputFileCollection.addEventListener("change", () => {
      if (el.inputFileCollection.files.length) {
        handleCollectionUpload(el.inputFileCollection.files[0]);
      }
    });

    // Collection export rating active toggle
    if (el.exportRatingActive && el.btnExportCollection) {
      el.exportRatingActive.addEventListener("change", () => {
        el.btnExportCollection.href = `/api/export/collection?rating_active=${el.exportRatingActive.checked}`;
      });
    }

    // Archive restore
    el.btnRestoreArchiveTrigger.addEventListener("click", () => el.inputFileArchive.click());
    el.inputFileArchive.addEventListener("change", () => {
      if (el.inputFileArchive.files.length) {
        handleArchiveRestore(el.inputFileArchive.files[0]);
      }
    });

    // Curated Anime Sample Loader Controls
    if (el.sampleCountSlider) {
      el.sampleCountSlider.addEventListener("input", (e) => {
        const val = parseInt(e.target.value, 10);
        if (el.sampleCountDisp) el.sampleCountDisp.textContent = val;
        if (el.sampleBtnCount) el.sampleBtnCount.textContent = val;
        el.samplePresetBtns.forEach((btn) => {
          btn.classList.toggle("active", parseInt(btn.dataset.count, 10) === val);
        });
      });
    }

    el.samplePresetBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        const count = parseInt(btn.dataset.count, 10);
        if (el.sampleCountSlider) el.sampleCountSlider.value = count;
        if (el.sampleCountDisp) el.sampleCountDisp.textContent = count;
        if (el.sampleBtnCount) el.sampleBtnCount.textContent = count;
        el.samplePresetBtns.forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
      });
    });

    if (el.btnLoadSample) {
      el.btnLoadSample.addEventListener("click", () => {
        const count = el.sampleCountSlider ? parseInt(el.sampleCountSlider.value, 10) : 12;
        const series = Array.from(el.sampleSeriesCheckboxes || [])
          .filter((cb) => cb.checked)
          .map((cb) => cb.value);
        if (series.length === 0) {
          showToast("Please select at least one series.", "error");
          return;
        }
        const resetExisting = el.sampleResetCheckbox ? el.sampleResetCheckbox.checked : true;
        loadSampleCollection({ count, series, reset_existing: resetExisting });
      });
    }

    el.quickLoadSampleBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        const count = parseInt(btn.dataset.count, 10);
        loadSampleCollection({
          count,
          series: ["Attack on Titan", "Demon Slayer", "Jujutsu Kaisen"],
          reset_existing: true,
        });
      });
    });
  }

  async function loadSampleCollection(opts = {}) {
    const feedbackEl = el.sampleLoadFeedback;
    if (feedbackEl) {
      feedbackEl.style.display = "block";
      feedbackEl.style.backgroundColor = "rgba(99, 102, 241, 0.15)";
      feedbackEl.style.border = "1px solid var(--accent-primary)";
      feedbackEl.style.color = "#fff";
      feedbackEl.innerHTML = `<span>⏳ Loading ${opts.count || 12} anime characters and initializing model...</span>`;
    }

    try {
      const res = await fetch("/api/sample/load", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(opts),
      });

      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to load sample collection");

      if (feedbackEl) {
        feedbackEl.style.backgroundColor = "rgba(16, 185, 129, 0.15)";
        feedbackEl.style.border = "1px solid var(--accent-success)";
        feedbackEl.innerHTML = `
          <strong>Successfully Loaded!</strong> Loaded ${data.characters_loaded} characters from ${data.series.join(", ")}.
        `;
      }
      showToast(`Loaded ${data.characters_loaded} characters from Attack on Titan, Demon Slayer & JJK!`, "success");

      // Refresh app states
      await updateHeaderStats();
      await loadNextPair();
      if (typeof loadRankings === "function") loadRankings();
      if (typeof loadAnalytics === "function") loadAnalytics();

      // Switch to Compare tab so user can immediately begin comparisons
      const compareTabBtn = document.querySelector(".tab-btn[data-tab='tab-compare']");
      if (compareTabBtn) {
        compareTabBtn.click();
      }
    } catch (err) {
      console.error("Failed to load sample collection:", err);
      if (feedbackEl) {
        feedbackEl.style.backgroundColor = "rgba(239, 68, 68, 0.15)";
        feedbackEl.style.border = "1px solid var(--accent-danger)";
        feedbackEl.innerHTML = `<strong>Error:</strong> ${escapeHtml(err.message)}`;
      }
      showToast("Error loading sample: " + err.message, "error");
    }
  }

  async function handleCollectionUpload(file) {
    const isXml = file.name.toLowerCase().endsWith(".xml");
    el.importCollectionFeedback.innerHTML = `<span style="color: var(--accent-info);">${isXml ? "Parsing MyAnimeList XML, resolving covers & popularity..." : "Validating and importing collection..."}</span>`;
    const reader = new FileReader();
    reader.onload = async (e) => {
      try {
        const content = e.target.result;
        if (!isXml && !content.trim().startsWith("<")) {
          let parsed = null;
          try {
            parsed = JSON.parse(content);
          } catch (_) {
            // Let server return detailed JSON validation error
          }
          if (parsed && typeof parsed === "object" && "archive_format_version" in parsed && Array.isArray(parsed.snapshots) && !("items" in parsed)) {
            throw new Error("This file is a Complete System Archive, not a Collection JSON. Use 'Restore Database from System Archive' below to restore comparisons, snapshots, and calibration.");
          }
        }
        const replace = el.importReplaceCheckbox ? el.importReplaceCheckbox.checked : false;
        const rawBatch = el.importInitialActive ? parseInt(el.importInitialActive.value, 10) : NaN;
        const stageJson = el.importStageJsonCheckbox ? el.importStageJsonCheckbox.checked : false;
        const looksLikeXml = isXml || content.trim().startsWith("<");

        let endpoint;
        if (looksLikeXml) {
          const initActive = Number.isFinite(rawBatch) && rawBatch > 0 ? rawBatch : "all";
          endpoint = `/api/import/mal-xml?replace=${replace}&initial_active_count=${initActive}`;
        } else {
          endpoint = `/api/import/collection?replace=${replace}`;
          if (stageJson && Number.isFinite(rawBatch) && rawBatch > 0) {
            endpoint += `&initial_active_count=${rawBatch}`;
          }
        }

        const res = await fetch(endpoint, {
          method: "POST",
          headers: { "Content-Type": looksLikeXml ? "application/xml" : "application/json" },
          body: content,
        });

        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Import failed");

        const s = data.summary;
        const queuedLine = s.queued_characters ? `<br>Queued in backlog (popularity order): ${s.queued_characters}` : "";
        el.importCollectionFeedback.innerHTML = `
          <div style="background-color: rgba(16, 185, 129, 0.15); border: 1px solid var(--accent-success); padding: 0.75rem; border-radius: var(--radius-sm); color: #fff;">
            <strong>Import Successful!</strong><br>
            ${replace ? "Replaced previous collection with clean roster." : "Merged new items; existing comparisons and archive ratings preserved."}<br>
            Inserted: ${s.characters_inserted} new items<br>
            Updated: ${s.characters_updated} existing items<br>
            Active in comparison pool: ${s.total_active_characters}${queuedLine}
          </div>
        `;
        showToast("Collection imported successfully!", "success");
        await updateHeaderStats();
        await loadNextPair();
        if (typeof loadRankings === "function") loadRankings();
        if (typeof loadAnalytics === "function") loadAnalytics();
      } catch (err) {
        el.importCollectionFeedback.innerHTML = `
          <div style="background-color: rgba(239, 68, 68, 0.15); border: 1px solid var(--accent-danger); padding: 0.75rem; border-radius: var(--radius-sm); color: #fff;">
            <strong>Import Error:</strong> ${escapeHtml(err.message)}
          </div>
        `;
        showToast("Import failed: " + err.message, "error");
      } finally {
        el.inputFileCollection.value = "";
      }
    };
    reader.readAsText(file);
  }

  async function handleArchiveRestore(file) {
    if (!confirm("Restoring from an archive will replace the current database with the archive's records. Continue?")) {
      el.inputFileArchive.value = "";
      return;
    }

    el.archiveFeedback.innerHTML = `<span style="color: var(--accent-info);">Restoring system archive...</span>`;
    const reader = new FileReader();
    reader.onload = async (e) => {
      try {
        const content = e.target.result;
        const res = await fetch("/api/import/archive", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: content,
        });

        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Restore failed");

        const s = data.summary;
        el.archiveFeedback.innerHTML = `
          <div style="background-color: rgba(16, 185, 129, 0.15); border: 1px solid var(--accent-success); padding: 0.75rem; border-radius: var(--radius-sm); color: #fff;">
            <strong>Archive Restored!</strong><br>
            Restored ${s.characters_restored} characters, ${s.comparisons_restored} comparisons, and ${s.snapshots_restored} snapshots.
          </div>
        `;
        showToast("Archive restored successfully!", "success");
        state.referenceRows = [];
        state.previewSpline = null;
        await loadSettings();
        await updateHeaderStats();
        await loadRankings();
        await loadNextPair();
        if (typeof loadAnalytics === "function") await loadAnalytics();
        if (typeof loadHistoryAndSnapshots === "function") await loadHistoryAndSnapshots();
        if (typeof loadBacklogStatus === "function") await loadBacklogStatus();
        if (el.calibMode && el.calibMode.value === "reference_characters") {
          populateReferenceCharacterDropdowns();
        } else {
          drawCalibrationCurve();
        }
      } catch (err) {
        el.archiveFeedback.innerHTML = `
          <div style="background-color: rgba(239, 68, 68, 0.15); border: 1px solid var(--accent-danger); padding: 0.75rem; border-radius: var(--radius-sm); color: #fff;">
            <strong>Restore Error:</strong> ${escapeHtml(err.message)}
          </div>
        `;
        showToast("Restore failed: " + err.message, "error");
      } finally {
        el.inputFileArchive.value = "";
      }
    };
    reader.readAsText(file);
  }

  // -------------------------------------------------------------------------
  // Settings Logic
  // -------------------------------------------------------------------------

  function syncCalibrationModeUI(mode) {
    if (!el.calibMode) return;
    el.calibMode.value = mode;
    if (el.calibParamsFields) {
      el.calibParamsFields.style.display = mode === "parameters" ? "block" : "none";
    }
    if (el.calibRefcharsFields) {
      el.calibRefcharsFields.style.display = mode === "reference_characters" ? "block" : "none";
    }
    if (el.calibCurveTypeGroup) {
      el.calibCurveTypeGroup.style.display = mode === "parameters" ? "none" : "block";
    }
  }

  async function loadSettings() {
    try {
      const res = await fetch("/api/config");
      const cfg = await res.json();
      state.config = cfg;

      el.settingPriorStd.value = cfg.prior_std;
      el.settingTieParam.value = cfg.tie_parameter;
      el.settingCiLevel.value = cfg.credible_interval_level.toString();
      el.settingSelectionMethod.value = cfg.selection_method;
      el.settingRepeatPolicy.value = cfg.repeat_policy;
      el.settingMinComps.value = cfg.min_comparisons_for_rating;
      el.calibInputA.value = cfg.logistic_a;
      el.calibInputB.value = cfg.logistic_b;
      el.valDispA.textContent = cfg.logistic_a.toFixed(2);
      el.valDispB.textContent = cfg.logistic_b.toFixed(2);
      el.calibPrecision.value = cfg.rating_precision;
      if (el.calibCurveType && cfg.calibration_curve_type) {
        el.calibCurveType.value = cfg.calibration_curve_type;
      }
      if (cfg.reference_characters && cfg.reference_characters.length >= 2) {
        state.referenceRows = cfg.reference_characters.map(rc => ({
          character_id: rc.character_id,
          target_rating: rc.target_rating,
        }));
      } else {
        state.referenceRows = [];
      }
      state.previewSpline = null;
      syncCalibrationModeUI(cfg.calibration_mode || "parameters");
      if (state.rankings.length > 0) {
        if ((cfg.calibration_mode || "parameters") === "reference_characters") {
          populateReferenceCharacterDropdowns();
        } else {
          drawCalibrationCurve();
        }
      }
    } catch (err) {
      console.error("Failed to load settings:", err);
    }
  }

  async function saveSettings(e) {
    e.preventDefault();
    const updated = {
      prior_std: parseFloat(el.settingPriorStd.value),
      tie_parameter: parseFloat(el.settingTieParam.value),
      credible_interval_level: parseFloat(el.settingCiLevel.value),
      selection_method: el.settingSelectionMethod.value,
      repeat_policy: el.settingRepeatPolicy.value,
      min_comparisons_for_rating: parseInt(el.settingMinComps.value, 10),
      logistic_a: parseFloat(el.calibInputA.value),
      logistic_b: parseFloat(el.calibInputB.value),
      rating_precision: parseInt(el.calibPrecision.value, 10),
      calibration_curve_type: el.calibCurveType ? el.calibCurveType.value : "logistic",
    };

    try {
      const res = await fetch("/api/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(updated),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to save configuration");

      state.config = data.config;
      showToast("Configuration saved & model recalculated!", "success");
      updateHeaderStats();
    } catch (err) {
      console.error("Config save failed:", err);
      showToast(err.message, "error");
    }
  }

  // -------------------------------------------------------------------------
  // Character Inspection Modal
  // -------------------------------------------------------------------------

  window.inspectCharacter = async function (charId) {
    try {
      const [res, histRes] = await Promise.all([
        fetch(`/api/characters/${encodeURIComponent(charId)}`),
        fetch(`/api/comparisons/history?character_id=${encodeURIComponent(charId)}&limit=200`),
      ]);
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Character not found");
      const histData = histRes.ok ? await histRes.json() : { history: [] };
      const charComparisons = histData.history || [];

      const c = data.character;
      const est = data.estimate;
      const cal = data.calibrated;

      const prec = state.config?.rating_precision ?? 1;
      const ratingDisplay = cal && !cal.is_provisional
        ? cal.display_rating.toFixed(prec)
        : "Provisional (< " + (state.config?.min_comparisons_for_rating || 3) + " comps)";

      let matchupsHtml = "";
      (data.matchups || []).slice(0, 15).forEach((m) => {
        const h = m.head_to_head;
        matchupsHtml += `
          <tr>
            <td><strong>${escapeHtml(m.opponent_name)}</strong></td>
            <td>${m.opponent_rating !== null ? m.opponent_rating.toFixed(prec) : "--"}</td>
            <td>${h.total_matchups} (${h.char1_wins}W-${h.char2_wins}L-${h.ties}T)</td>
            <td><strong>${(h.prob_char1_wins * 100).toFixed(0)}%</strong></td>
          </tr>
        `;
      });

      const imgUrl = getCharacterImage(c);
      const rawWebUrl = (c.attributes && (c.attributes.Image || c.attributes.ImageUrl || c.attributes.image || c.attributes.imageUrl || c.attributes.Avatar || c.attributes.Photo || c.attributes.Picture)) || "";
      const openUrl = rawWebUrl || imgUrl;
      const initials = getCharacterInitials(c.name);
      const grad = getCharacterColor(c.name);

      const modalPortraitHtml = imgUrl
        ? `<img src="${escapeHtml(imgUrl)}" style="width: 100%; height: 100%; object-fit: cover; border-radius: var(--radius-md);" onerror="this.style.display='none'; this.nextElementSibling.style.display='flex';"><div style="display: none; width: 100%; height: 100%; border-radius: var(--radius-md); background: ${grad}; color: #fff; font-size: 2rem; font-weight: 800; align-items: center; justify-content: center;">${initials}</div>`
        : `<div style="width: 100%; height: 100%; border-radius: var(--radius-md); background: ${grad}; color: #fff; font-size: 2rem; font-weight: 800; display: flex; align-items: center; justify-content: center;">${initials}</div>`;

      el.modalBody.innerHTML = `
        <div style="display: flex; gap: 1.25rem; align-items: center; margin-bottom: 1.25rem;">
          <div style="width: 90px; height: 90px; border-radius: var(--radius-md); overflow: hidden; flex-shrink: 0; background-color: var(--bg-primary); border: 1px solid var(--border-color); display: flex; align-items: center; justify-content: center;">
            ${modalPortraitHtml}
          </div>
          <div style="flex: 1;">
            <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 0.5rem;">
              <div>
                <h2 style="font-size: 1.6rem; color: #fff; margin-bottom: 0.25rem;">${escapeHtml(c.name)}</h2>
                <div style="font-size: 0.8rem; color: var(--text-muted); font-family: monospace;">ID: ${escapeHtml(c.id)}</div>
              </div>
              <div style="display: flex; gap: 0.35rem; align-items: center;">
                <button id="modal-reset-comps-btn" class="btn btn-sm btn-secondary" style="white-space: nowrap;" title="Reset comparisons for this character">🔄 Reset Comparisons</button>
                <button id="modal-remove-char-btn" class="btn btn-sm btn-danger" style="white-space: nowrap;">🗑️ Remove Character</button>
              </div>
            </div>
            <div style="margin-top: 0.5rem;">${renderAttributePills(c.attributes)}</div>
          </div>
        </div>

        <!-- Quick Image URL Editor -->
        <div style="margin-bottom: 1.25rem; background-color: var(--bg-primary); padding: 0.6rem 0.85rem; border-radius: var(--radius-sm); border: 1px solid var(--border-color); display: flex; gap: 0.5rem; align-items: center; flex-wrap: wrap;">
          <label style="font-size: 0.8rem; color: var(--text-secondary); white-space: nowrap;">🖼️ Image URL:</label>
          <input type="text" id="modal-char-image-input" class="form-control" style="font-size: 0.8rem; padding: 0.35rem 0.6rem; flex: 1; min-width: 200px;" value="${escapeHtml(rawWebUrl)}" placeholder="Paste image URL (https://...) or path">
          ${openUrl ? `<a href="${escapeHtml(openUrl)}" target="_blank" rel="noopener noreferrer" class="btn btn-sm btn-secondary" style="text-decoration: none; white-space: nowrap;" title="${escapeHtml(openUrl)}">🔗 Open</a>` : ''}
          <button class="btn btn-sm btn-primary" onclick="window.saveCharacterImage('${c.id}')">Save</button>
          <button class="btn btn-sm btn-secondary" id="modal-search-web-btn" onclick="window.searchCharacterImages('${c.id}')">🔍 Search Web</button>
        </div>
        <div id="modal-candidates-box" style="display: none; margin-bottom: 1.25rem;"></div>

        <div class="form-row" style="margin-bottom: 1.5rem;">
          <div style="background-color: var(--bg-primary); padding: 0.75rem 1rem; border-radius: var(--radius-sm); border: 1px solid var(--border-color);">
            <div style="font-size: 0.75rem; color: var(--text-secondary); text-transform: uppercase;">Calibrated Rating</div>
            <div style="font-size: 1.5rem; font-weight: 700; color: var(--accent-light);">${ratingDisplay}</div>
            <div style="font-size: 0.8rem; font-family: monospace; color: var(--text-secondary); margin-top: 0.25rem;">95% CI: [${cal ? cal.ci_lower.toFixed(prec) : "--"} – ${cal ? cal.ci_upper.toFixed(prec) : "--"}]</div>
          </div>
          <div style="background-color: var(--bg-primary); padding: 0.75rem 1rem; border-radius: var(--radius-sm); border: 1px solid var(--border-color);">
            <div style="font-size: 0.75rem; color: var(--text-secondary); text-transform: uppercase;">Latent Score (&theta;)</div>
            <div style="font-size: 1.5rem; font-weight: 700;">${est ? est.theta.toFixed(3) : "0.000"}</div>
            <div style="font-size: 0.75rem; color: var(--text-muted);">Standard Error: &plusmn;${est ? est.standard_error.toFixed(3) : "1.000"}</div>
          </div>
          <div style="background-color: var(--bg-primary); padding: 0.75rem 1rem; border-radius: var(--radius-sm); border: 1px solid var(--border-color);">
            <div style="font-size: 0.75rem; color: var(--text-secondary); text-transform: uppercase;">Win / Loss Record</div>
            <div style="font-size: 1.5rem; font-weight: 700;">${est ? `${est.wins_count}-${est.losses_count}-${est.ties_count}` : "0-0-0"}</div>
            <div style="font-size: 0.75rem; color: var(--text-muted);">Total comparisons: ${est ? est.comparisons_count : 0}</div>
          </div>
        </div>

        <!-- Rating Evolution Chart -->
        <div style="margin-bottom: 1.5rem;">
          <h4 style="font-size: 0.85rem; color: var(--text-secondary); margin-bottom: 0.5rem; text-transform: uppercase;">Rating Evolution Across Snapshots</h4>
          <canvas id="evolution-canvas" width="650" height="180" style="width: 100%; height: 180px; background-color: var(--bg-primary); border-radius: var(--radius-sm); border: 1px solid var(--border-color);"></canvas>
        </div>

        <!-- Matchups -->
        <div style="margin-bottom: 1.5rem;">
          <h4 style="font-size: 0.85rem; color: var(--text-secondary); margin-bottom: 0.5rem; text-transform: uppercase;">Head-to-Head Opponents</h4>
          <div class="table-responsive" style="max-height: 220px; overflow-y: auto;">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Opponent</th>
                  <th>Opponent Rating</th>
                  <th>Direct Record</th>
                  <th>Predicted Win Prob</th>
                </tr>
              </thead>
              <tbody>
                ${matchupsHtml || '<tr><td colspan="4" style="text-align: center; color: var(--text-muted);">No comparisons yet.</td></tr>'}
              </tbody>
            </table>
          </div>
        </div>

        <!-- Searchable & Editable Comparisons -->
        <div>
          <div style="display: flex; justify-content: space-between; align-items: center; gap: 0.75rem; margin-bottom: 0.5rem; flex-wrap: wrap;">
            <h4 style="font-size: 0.85rem; color: var(--text-secondary); margin: 0; text-transform: uppercase;">Comparisons (${charComparisons.length})</h4>
            <input type="text" id="modal-comp-search" class="form-control" style="font-size: 0.8rem; padding: 0.3rem 0.6rem; max-width: 240px;" placeholder="Search opponent or outcome...">
          </div>
          <div class="table-responsive" style="max-height: 260px; overflow-y: auto;">
            <table class="data-table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>Opponent</th>
                  <th>Outcome (Click to Edit)</th>
                  <th>Date</th>
                </tr>
              </thead>
              <tbody id="modal-comps-tbody">
              </tbody>
            </table>
          </div>
        </div>
      `;

      const renderModalComparisons = (query = "") => {
        const tbody = document.getElementById("modal-comps-tbody");
        if (!tbody) return;
        const q = query.trim().toLowerCase();
        const filtered = charComparisons.filter((comp) => {
          const isChar1 = comp.char1_id === c.id;
          const oppName = (isChar1 ? comp.char2_name : comp.char1_name) || "";
          const outcomeText = comp.is_tie
            ? "tie"
            : comp.is_skip
              ? "skip skipped"
              : comp.winner_id === c.id
                ? "won win"
                : "lost loss";
          return !q || oppName.toLowerCase().includes(q) || outcomeText.includes(q);
        });

        tbody.innerHTML = "";
        if (filtered.length === 0) {
          tbody.innerHTML = `<tr><td colspan="4" style="text-align: center; color: var(--text-muted);">No matching comparisons.</td></tr>`;
          return;
        }

        filtered.forEach((comp) => {
          const isChar1 = comp.char1_id === c.id;
          const oppName = isChar1 ? comp.char2_name : comp.char1_name;
          const winResult = isChar1 ? "char1" : "char2";
          const loseResult = isChar1 ? "char2" : "char1";

          const currentOutcome = comp.is_tie
            ? "tie"
            : comp.is_skip
              ? "skip"
              : comp.winner_id === c.id
                ? winResult
                : loseResult;

          const tr = document.createElement("tr");
          tr.innerHTML = `
            <td style="color: var(--text-muted); font-size: 0.75rem;">${comp.seq}</td>
            <td><strong>${escapeHtml(oppName)}</strong></td>
            <td>
              <div style="display: flex; gap: 0.25rem; flex-wrap: wrap;">
                <button class="btn btn-sm ${currentOutcome === winResult ? "btn-primary" : "btn-secondary"}" data-res="${winResult}">Won</button>
                <button class="btn btn-sm ${currentOutcome === "tie" ? "btn-primary" : "btn-secondary"}" data-res="tie">Tie</button>
                <button class="btn btn-sm ${currentOutcome === loseResult ? "btn-primary" : "btn-secondary"}" data-res="${loseResult}">Lost</button>
                <button class="btn btn-sm ${currentOutcome === "skip" ? "btn-primary" : "btn-secondary"}" data-res="skip">Skip</button>
              </div>
            </td>
            <td style="font-size: 0.75rem; color: var(--text-muted);">${formatDate(comp.timestamp)}</td>
          `;

          tr.querySelectorAll("button[data-res]").forEach((btn) => {
            btn.addEventListener("click", async () => {
              const newResult = btn.dataset.res;
              if (newResult === comp.result) return;
              btn.disabled = true;
              try {
                const updRes = await fetch(`/api/comparisons/${encodeURIComponent(comp.id)}`, {
                  method: "PATCH",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({ result: newResult }),
                });
                const updData = await updRes.json();
                if (!updRes.ok) throw new Error(updData.error || "Failed to update comparison");
                showToast("Comparison updated and ratings recalculated.", "success");
                await window.inspectCharacter(c.id);
              } catch (err) {
                showToast(err.message || "Failed to update comparison", "error");
                btn.disabled = false;
              }
            });
          });

          tbody.appendChild(tr);
        });
      };

      renderModalComparisons();
      document.getElementById("modal-comp-search")?.addEventListener("input", (e) => {
        renderModalComparisons(e.target.value);
      });

      document.getElementById("modal-reset-comps-btn")?.addEventListener("click", () => {
        window.resetCharacterComparisons(c.id, c.name, true);
      });
      document.getElementById("modal-remove-char-btn")?.addEventListener("click", () => {
        window.removeCharacter(c.id, c.name, true);
      });

      el.characterModal.classList.add("active");
      drawEvolutionChart(data.evolution || []);
    } catch (err) {
      console.error("Inspect error:", err);
      showToast(err.message, "error");
    }
  };

  window.removeCharacter = async function (charId, charName, fromModal = false) {
    const displayName = charName || "this character";
    if (!confirm(`Are you sure you want to remove "${displayName}"? This will exclude it from rankings and comparisons.`)) {
      return;
    }

    try {
      const res = await fetch(`/api/characters/${encodeURIComponent(charId)}`, {
        method: "DELETE",
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to remove character");

      showToast(`Removed "${displayName}"`, "success");

      // Reset focus if removed character was focused
      if (state.focusChar1Id === charId) {
        state.focusChar1Id = null;
        state.focusChar2Id = null;
        if (el.focusChar1Select) el.focusChar1Select.value = "";
      }
      if (state.focusChar2Id === charId) {
        state.focusChar2Id = null;
        if (el.focusChar2Select) el.focusChar2Select.value = "";
      }

      if (fromModal && el.characterModal) {
        el.characterModal.classList.remove("active");
      }

      await updateHeaderStats();
      await loadRankings();
      loadNextPair();
    } catch (err) {
      console.error("Remove character error:", err);
      showToast(err.message, "error");
    }
  };

  window.resetCharacterComparisons = async function (charId, charName, fromModal = false) {
    const displayName = charName || "this character";
    if (!confirm(`Are you sure you want to reset all comparison records for "${displayName}"? This will clear its matchups and recalibrate ratings.`)) {
      return;
    }

    try {
      const res = await fetch(`/api/characters/${encodeURIComponent(charId)}/reset-comparisons`, {
        method: "POST",
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to reset comparisons");

      showToast(`Reset ${data.deleted_count || 0} comparison(s) for "${displayName}"`, "success");

      await updateHeaderStats();
      await loadRankings();
      loadNextPair();
      if (fromModal) {
        window.inspectCharacter(charId);
      }
    } catch (err) {
      console.error("Reset comparisons error:", err);
      showToast(err.message, "error");
    }
  };


  window.saveCharacterImage = async function (charId) {
    const input = document.getElementById("modal-char-image-input");
    if (!input) return;
    const url = input.value.trim();

    try {
      const res = await fetch(`/api/characters/${encodeURIComponent(charId)}/image`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ image_url: url }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to save image");

      showToast("Character image saved!", "success");
      await loadRankings();
      if (state.currentPair) {
        loadNextPair();
      }
      window.inspectCharacter(charId);
    } catch (err) {
      console.error("Save image error:", err);
      showToast(err.message, "error");
    }
  };

  window.searchCharacterImages = async function (charId) {
    const btn = document.getElementById("modal-search-web-btn");
    const container = document.getElementById("modal-candidates-box");
    if (!container) return;

    if (btn) {
      btn.disabled = true;
      btn.textContent = "⏳ Searching...";
    }

    container.style.display = "block";
    container.innerHTML = `
      <div class="candidates-container">
        <div class="candidates-header">
          <span>🔍 Searching authentic candidates (AniList & Franchise Wikis)...</span>
        </div>
      </div>
    `;

    try {
      const res = await fetch(`/api/characters/${encodeURIComponent(charId)}/search-image`, {
        method: "GET",
      });
      const data = await res.json();
      const candidates = data.candidates || [];

      if (candidates.length === 0) {
        container.innerHTML = `
          <div class="candidates-container">
            <div class="candidates-header">
              <span>No image candidates found</span>
              <button class="btn btn-sm" onclick="document.getElementById('modal-candidates-box').style.display='none'" style="padding: 2px 6px; font-size: 0.7rem;">&times; Close</button>
            </div>
            <p style="font-size: 0.75rem; color: var(--text-muted); margin: 0;">Try pasting a direct image URL above or uploading a file.</p>
          </div>
        `;
        return;
      }

      let gridHtml = "";
      candidates.forEach((cand) => {
        const scoreBadge = cand.score !== undefined ? `<span style="font-size: 0.7rem; color: var(--accent-success); font-weight: 600;">Match: ${(cand.score * 10).toFixed(1)}/10</span>` : "";
        gridHtml += `
          <div class="candidate-card" onclick="window.selectCandidateImage('${escapeHtml(charId)}', '${escapeHtml(cand.url)}')">
            <img src="${escapeHtml(cand.url)}" alt="${escapeHtml(cand.title)}" onerror="this.parentElement.style.display='none'">
            <div class="candidate-card-body">
              <div class="candidate-title" title="${escapeHtml(cand.title)}">${escapeHtml(cand.title)}</div>
              <div class="candidate-source" style="display: flex; justify-content: space-between; align-items: center;">
                <span>${escapeHtml(cand.source)}</span>
                ${scoreBadge}
              </div>
            </div>
          </div>
        `;
      });

      container.innerHTML = `
        <div class="candidates-container">
          <div class="candidates-header">
            <span>Found ${candidates.length} Candidate${candidates.length > 1 ? "s" : ""} (Click to apply)</span>
            <button class="btn btn-sm" onclick="document.getElementById('modal-candidates-box').style.display='none'" style="padding: 2px 6px; font-size: 0.7rem;">&times; Close</button>
          </div>
          <div class="candidates-grid">
            ${gridHtml}
          </div>
        </div>
      `;
    } catch (err) {
      console.error("Search candidates error:", err);
      container.innerHTML = `
        <div class="candidates-container">
          <p style="font-size: 0.75rem; color: var(--accent-danger); margin: 0;">Search failed: ${escapeHtml(err.message)}</p>
        </div>
      `;
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = "🔍 Search Web";
      }
    }
  };

  window.selectCandidateImage = async function (charId, url) {
    const input = document.getElementById("modal-char-image-input");
    if (input) input.value = url;
    await window.saveCharacterImage(charId);
    showToast("Character portrait selected and updated!", "success");
  };

  function drawEvolutionChart(evolution) {
    const canvas = document.getElementById("evolution-canvas");
    if (!canvas || evolution.length < 1) return;
    const ctx = canvas.getContext("2d");
    const dpr = window.devicePixelRatio || 1;

    canvas.width = canvas.clientWidth * dpr;
    canvas.height = canvas.clientHeight * dpr;
    ctx.scale(dpr, dpr);

    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    ctx.clearRect(0, 0, w, h);

    const padLeft = 35;
    const padRight = 20;
    const padTop = 15;
    const padBottom = 25;
    const chartW = w - padLeft - padRight;
    const chartH = h - padTop - padBottom;

    // Grid lines for Rating 0, 5, 10
    ctx.strokeStyle = "#1e293b";
    ctx.lineWidth = 1;
    [0, 5, 10].forEach((r) => {
      const y = padTop + chartH - (r / 10.0) * chartH;
      ctx.beginPath();
      ctx.moveTo(padLeft, y);
      ctx.lineTo(w - padRight, y);
      ctx.stroke();

      ctx.fillStyle = "#64748b";
      ctx.font = "10px sans-serif";
      ctx.textAlign = "right";
      ctx.fillText(r.toString(), padLeft - 6, y + 3);
    });

    if (evolution.length === 1) {
      const r = evolution[0].rating;
      const y = padTop + chartH - (r / 10.0) * chartH;
      ctx.fillStyle = "#818cf8";
      ctx.beginPath();
      ctx.arc(padLeft + chartW / 2, y, 5, 0, Math.PI * 2);
      ctx.fill();
      return;
    }

    // CI Envelope fill
    ctx.fillStyle = "rgba(99, 102, 241, 0.15)";
    ctx.beginPath();
    evolution.forEach((item, idx) => {
      const x = padLeft + (idx / (evolution.length - 1)) * chartW;
      const yHigh = padTop + chartH - (item.ci_upper / 10.0) * chartH;
      if (idx === 0) ctx.moveTo(x, yHigh);
      else ctx.lineTo(x, yHigh);
    });
    for (let idx = evolution.length - 1; idx >= 0; idx--) {
      const item = evolution[idx];
      const x = padLeft + (idx / (evolution.length - 1)) * chartW;
      const yLow = padTop + chartH - (item.ci_lower / 10.0) * chartH;
      ctx.lineTo(x, yLow);
    }
    ctx.closePath();
    ctx.fill();

    // Rating curve
    ctx.strokeStyle = "#818cf8";
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    evolution.forEach((item, idx) => {
      const x = padLeft + (idx / (evolution.length - 1)) * chartW;
      const y = padTop + chartH - (item.rating / 10.0) * chartH;
      if (idx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();

    // Data points
    evolution.forEach((item, idx) => {
      const x = padLeft + (idx / (evolution.length - 1)) * chartW;
      const y = padTop + chartH - (item.rating / 10.0) * chartH;
      ctx.fillStyle = "#fff";
      ctx.beginPath();
      ctx.arc(x, y, 3.5, 0, Math.PI * 2);
      ctx.fill();
    });
  }

  async function loadGallery() {
    const grid = document.getElementById("gallery-grid");
    const countEl = document.getElementById("gallery-count");
    if (!grid) return;

    grid.innerHTML = `<div style="color: var(--text-secondary);">Loading gallery...</div>`;
    try {
      const res = await fetch("/api/rankings");
      const data = await res.json();
      const chars = (data.rankings || []).filter((c) => c.is_active !== false);
      if (countEl) countEl.textContent = `${chars.length} characters`;

      if (chars.length === 0) {
        grid.innerHTML = `<div style="color: var(--text-secondary);">No characters found.</div>`;
        return;
      }

      grid.innerHTML = chars
        .map((c) => {
          const imgUrl = getCharacterImage(c);
          const initials = getCharacterInitials(c.name);
          const grad = getCharacterColor(c.name);
          const imgHtml = imgUrl
            ? `<img src="${escapeHtml(imgUrl)}" alt="${escapeHtml(c.name)}" loading="lazy" style="width: 100%; height: auto; max-height: 320px; object-fit: contain; display: block; border-radius: var(--radius-sm);" onerror="this.style.display='none'; this.nextElementSibling.style.display='flex';"><div style="display: none; width: 100%; height: 200px; border-radius: var(--radius-sm); background: ${grad}; color: #fff; font-size: 2rem; font-weight: 800; align-items: center; justify-content: center;">${initials}</div>`
            : `<div style="width: 100%; height: 200px; border-radius: var(--radius-sm); background: ${grad}; color: #fff; font-size: 2rem; font-weight: 800; display: flex; align-items: center; justify-content: center;">${initials}</div>`;

          return `
            <div onclick="window.inspectCharacter('${c.id}')" style="cursor: pointer; background-color: var(--bg-primary); border: 1px solid var(--border-color); border-radius: var(--radius-md); padding: 0.75rem; display: flex; flex-direction: column; align-items: center; gap: 0.6rem;">
              <div style="width: 100%; display: flex; align-items: center; justify-content: center; min-height: 160px;">
                ${imgHtml}
              </div>
              <div style="font-weight: 600; color: #fff; text-align: center; font-size: 0.95rem;">${escapeHtml(c.name)}</div>
            </div>
          `;
        })
        .join("");
    } catch (err) {
      grid.innerHTML = `<div style="color: var(--danger);">Failed to load gallery: ${escapeHtml(err.message)}</div>`;
    }
  }

  function openCharacterModal(charId) {
    window.inspectCharacter(charId);
  }

  // -------------------------------------------------------------------------
  // Header Stats & Utilities
  // -------------------------------------------------------------------------

  async function updateHeaderStats() {
    try {
      const res = await fetch("/api/diagnostics");
      const diag = await res.json();
      el.statCharCount.textContent = diag.character_count || 0;
      el.statCompCount.textContent = diag.total_comparisons || 0;
      const queuedCount = diag.pool_counts?.queued || 0;
      if (el.statQueuedCount) el.statQueuedCount.textContent = queuedCount;
      if (el.statQueuedChip) el.statQueuedChip.style.display = queuedCount > 0 ? "flex" : "none";

      const latestVer = diag.latest_snapshot_version ?? 0;
      el.statSnapshotVer.textContent = `v${latestVer}`;

      if (diag.collection_meta && Array.isArray(diag.collection_meta.group_configs) && el.exportRatingActive) {
        const ratingGc = diag.collection_meta.group_configs.find(
          (gc) => gc && gc.name && gc.name.toLowerCase() === "rating"
        );
        el.exportRatingActive.checked = ratingGc ? Boolean(ratingGc.active) : false;
        if (el.btnExportCollection) {
          el.btnExportCollection.href = `/api/export/collection?rating_active=${el.exportRatingActive.checked}`;
        }
      }
    } catch (err) {
      console.error("Stats update failed:", err);
    }
  }

  function escapeHtml(str) {
    if (!str) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }

  function formatDate(isoStr) {
    if (!isoStr) return "--";
    try {
      const d = new Date(isoStr);
      return d.toLocaleDateString() + " " + d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    } catch {
      return isoStr;
    }
  }

  // -------------------------------------------------------------------------
  // Event Listeners & Keyboard Shortcuts
  // -------------------------------------------------------------------------

  function setupEventListeners() {
    // Tab switching
    el.tabBtns.forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });

    // Comparison actions
    el.cardChar1.addEventListener("click", () => submitComparison("char1"));
    el.btnChoose1.addEventListener("click", (e) => {
      e.stopPropagation();
      submitComparison("char1");
    });

    el.cardChar2.addEventListener("click", () => submitComparison("char2"));
    el.btnChoose2.addEventListener("click", (e) => {
      e.stopPropagation();
      submitComparison("char2");
    });

    el.btnChooseTie.addEventListener("click", () => submitComparison("tie"));
    el.btnChooseSkip.addEventListener("click", () => submitComparison("skip"));
    el.btnUndoComp.addEventListener("click", undoLastComparison);

    // Blind mode toggle
    el.toggleBlindMode.addEventListener("change", (e) => {
      state.blindMode = e.target.checked;
      if (state.currentPair) {
        const prec = state.config?.rating_precision ?? 1;
        if (state.currentPair.char1_rating !== null && !state.blindMode) {
          el.char1RatingBox.style.display = "flex";
          el.char1RatingVal.textContent = state.currentPair.char1_rating.toFixed(prec);
        } else {
          el.char1RatingBox.style.display = "none";
        }

        if (state.currentPair.char2_rating !== null && !state.blindMode) {
          el.char2RatingBox.style.display = "flex";
          el.char2RatingVal.textContent = state.currentPair.char2_rating.toFixed(prec);
        } else {
          el.char2RatingBox.style.display = "none";
        }
      }
    });

    // Keyboard Shortcuts
    window.addEventListener("keydown", (e) => {
      // Ignore if user is typing in an input
      if (["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)) {
        return;
      }

      // Check active tab is compare
      const activeTab = document.querySelector(".tab-btn.active")?.dataset.tab;
      if (activeTab === "tab-compare") {
        if (e.key === "1" || e.key === "ArrowLeft") {
          e.preventDefault();
          submitComparison("char1");
        } else if (e.key === "2" || e.key === "ArrowRight") {
          e.preventDefault();
          submitComparison("char2");
        } else if (e.key === "3" || e.key.toLowerCase() === "t" || e.key === "ArrowDown") {
          e.preventDefault();
          submitComparison("tie");
        } else if (e.key.toLowerCase() === "s" || e.key === " " || e.key === "ArrowUp") {
          e.preventDefault();
          submitComparison("skip");
        } else if (e.key.toLowerCase() === "z") {
          e.preventDefault();
          undoLastComparison();
        }
      }
    });

    // Rankings Table Sorting & Filtering
    el.rankingsSearch.addEventListener("input", debounce(loadRankings, 250));
    el.rankingsSeriesFilter.addEventListener("change", loadRankings);
    el.btnRefreshRankings.addEventListener("click", loadRankings);

    if (el.char1SearchBtn) {
      el.char1SearchBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        if (state.currentPair?.char1) {
          openCharacterModal(state.currentPair.char1.id);
          window.searchCharacterImages(state.currentPair.char1.id);
        }
      });
    }

    if (el.char2SearchBtn) {
      el.char2SearchBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        if (state.currentPair?.char2) {
          openCharacterModal(state.currentPair.char2.id);
          window.searchCharacterImages(state.currentPair.char2.id);
        }
      });
    }

    if (el.btnBatchSearchImages) {
      el.btnBatchSearchImages.addEventListener("click", async () => {
        el.btnBatchSearchImages.disabled = true;
        el.btnBatchSearchImages.textContent = "⏳ Searching Best Candidates...";
        try {
          const res = await fetch("/api/characters/refresh-images", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
          });
          const data = await res.json();
          if (res.ok) {
            const count = data.summary?.updated_count || 0;
            showToast(`Search complete: found and updated ${count} authentic character portrait${count === 1 ? "" : "s"}!`, "success");
            await loadRankings();
            if (state.currentPair) {
              loadNextPair();
            }
          } else {
            showToast(data.error || "Batch image search failed", "error");
          }
        } catch (err) {
          showToast(err.message, "error");
        } finally {
          el.btnBatchSearchImages.disabled = false;
          el.btnBatchSearchImages.textContent = "🔍 Re-search Best Images";
        }
      });
    }

    if (el.btnResetData) {
      el.btnResetData.addEventListener("click", async () => {
        if (!confirm("Are you sure you want to completely wipe all characters, comparison records, snapshots, and images? This starts the system completely fresh.")) {
          return;
        }
        el.btnResetData.disabled = true;
        el.btnResetData.textContent = "⏳ Resetting...";
        try {
          const res = await fetch("/api/reset", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
          });
          const data = await res.json();
          if (res.ok) {
            showToast("System database and images wiped clean!", "success");
            await updateHeaderStats();
            await loadNextPair();
            if (typeof loadRankings === "function") loadRankings();
            if (typeof loadAnalytics === "function") loadAnalytics();
          } else {
            showToast(data.error || "Reset failed", "error");
          }
        } catch (err) {
          showToast(err.message, "error");
        } finally {
          el.btnResetData.disabled = false;
          el.btnResetData.textContent = "🗑️ Clear / Reset All Data";
        }
      });
    }

    el.rankingsTable.querySelectorAll("th[data-sort]").forEach((th) => {
      th.addEventListener("click", () => {
        const field = th.dataset.sort;
        if (state.rankingsSort.field === field) {
          state.rankingsSort.reverse = !state.rankingsSort.reverse;
        } else {
          state.rankingsSort.field = field;
          state.rankingsSort.reverse = true;
        }
        loadRankings();
      });
    });

    // Head-to-head change listeners
    el.h2hChar1.addEventListener("change", updateHeadToHead);
    el.h2hChar2.addEventListener("change", updateHeadToHead);

    if (el.focusChar1Select) {
      el.focusChar1Select.addEventListener("change", (e) => {
        state.focusChar1Id = e.target.value || null;
        state.focusChar2Id = null;
        populateFocusChar2Options();
        loadNextPair();
        if (state.focusChar1Id) {
          const char = state.rankings.find((c) => c.id === state.focusChar1Id);
          showToast(`🎯 Focusing comparisons on ${char ? char.name : "selected character"}`, "info");
        } else {
          showToast("Adaptive mode resumed (all characters)", "info");
        }
      });
    }

    if (el.focusChar2Select) {
      el.focusChar2Select.addEventListener("change", (e) => {
        state.focusChar2Id = e.target.value || null;
        loadNextPair();
        if (state.focusChar1Id && state.focusChar2Id) {
          const c1 = state.rankings.find((c) => c.id === state.focusChar1Id);
          const c2 = state.rankings.find((c) => c.id === state.focusChar2Id);
          showToast(`🎯 Head-to-head duel: ${c1 ? c1.name : "Option A"} vs ${c2 ? c2.name : "Option B"}`, "info");
        }
      });
    }

    // Calibration sliders
    el.calibInputA.addEventListener("input", (e) => {
      el.valDispA.textContent = parseFloat(e.target.value).toFixed(2);
      drawCalibrationCurve();
    });
    el.calibInputB.addEventListener("input", (e) => {
      el.valDispB.textContent = parseFloat(e.target.value).toFixed(2);
      drawCalibrationCurve();
    });
    el.calibMode.addEventListener("change", (e) => {
      const mode = e.target.value;
      syncCalibrationModeUI(mode);
      if (mode === "reference_characters") {
        populateReferenceCharacterDropdowns();
      } else {
        drawCalibrationCurve();
      }
    });

    if (el.calibCurveType) {
      el.calibCurveType.addEventListener("change", updateReferenceCharactersPreview);
    }

    if (el.btnAddRefChar) {
      el.btnAddRefChar.addEventListener("click", addReferenceCharacterRow);
    }
    el.btnApplyCalibration.addEventListener("click", applyCalibration);

    // Settings form
    el.settingsForm.addEventListener("submit", saveSettings);

    // Modal close
    el.modalCloseBtn.addEventListener("click", () => {
      el.characterModal.classList.remove("active");
    });
    el.characterModal.addEventListener("click", (e) => {
      if (e.target === el.characterModal) {
        el.characterModal.classList.remove("active");
      }
    });

    // Setup import/export
    setupImportExport();

    // Backlog admission controls
    if (el.headerAdmitBtn) {
      el.headerAdmitBtn.addEventListener("click", () => admitNextItems(10));
    }
    el.admitPresetBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        const count = parseInt(btn.dataset.count, 10);
        admitNextItems(count);
      });
    });
    if (el.btnAdmitCustom) {
      el.btnAdmitCustom.addEventListener("click", () => {
        const count = el.backlogAdmitCustom ? parseInt(el.backlogAdmitCustom.value, 10) : 10;
        admitNextItems(count);
      });
    }

    // Client Heartbeat: maintains server watchdog activity while tab is open
    sendHeartbeat(false);
    setInterval(() => sendHeartbeat(false), 2000);

    // Send closing beacon when browser tab or window is closed
    window.addEventListener("pagehide", () => sendHeartbeat(true));
    window.addEventListener("beforeunload", () => sendHeartbeat(true));
  }

  function debounce(fn, ms) {
    let timer;
    return function (...args) {
      clearTimeout(timer);
      timer = setTimeout(() => fn.apply(this, args), ms);
    };
  }

  // Initialization
  async function init() {
    setupEventListeners();
    await loadSettings();
    await updateHeaderStats();
    await loadRankings();
    await loadNextPair();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
