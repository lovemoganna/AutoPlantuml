(() => {
  const CATEGORIES = [
    { key: "all", label: "全部" },
    { key: "models", label: "知识模型" },
    { key: "wbs", label: "WBS" },
    { key: "sequences", label: "时序图" },
    { key: "activity", label: "活动图" },
    { key: "mindmap", label: "思维导图" },
    { key: "json", label: "JSON" },
  ];

  const DIR_KEYS = ["models", "sequences", "wbs", "activity", "mindmap", "json"];
  const DIR_LABELS = {
    models: "知识模型",
    sequences: "时序图",
    wbs: "WBS 分解",
    activity: "活动图",
    mindmap: "思维导图",
    json: "JSON 图表",
  };

  const MODALITY_LABELS = {
    COMPONENT: "组件拓扑",
    SEQUENCE: "交互时序",
    ACTIVITY: "流程活动",
    CLASS: "领域类图",
    STATE: "状态机",
    WBS: "WBS 分解",
    MINDMAP: "思维导图",
    EBNF: "语法图 EBNF",
    GANTT: "甘特路线",
    NWDIAG: "网络拓扑",
    TIMING: "时序波形",
    CHART: "指标图表",
    JSON: "JSON 拓扑",
  };

  const DRAFT_STORAGE_KEY = "autoplant_drafts_v1";
  const TAB_ID = Math.random().toString(36).slice(2, 10);
  const touchedDraftUids = new Set();

  const state = {
    appearance: localStorage.getItem("autoplant_appearance") || "light",
    mode: "library", // "library" | "studio"
    libraryLayout: "grid", // "grid" (spacious 2-col readable gallery, default) | "table" (clean full-width index)
    curtainPct: 50,
    items: [],
    stats: {},
    starterTemplates: {},
    activeCategory: "all",
    activeModality: "all",
    filterDualOnly: false,
    filterDraftOnly: false,
    sortBy: "default",
    searchQuery: "",
    selectedLibUid: null,
    selectedDirs: new Set(DIR_KEYS),
    dualSync: true,
    useBuildCache: true,
    autoValidate: false,
    plateThemeOverrides: {}, // uid -> "light" | "dark"
    pinnedUid: null,
    activeUid: null,
    diskSource: {
      primary_kind: "yaml",
      yaml_label: "YAML 模型",
      yaml_readonly: false,
      has_yaml_tab: true,
      yaml_content: "",
      puml_content: "",
      source_path: "",
      puml_path: "",
    },
    activeSource: {
      primary_kind: "yaml",
      yaml_label: "YAML 模型",
      yaml_readonly: false,
      has_yaml_tab: true,
      yaml_content: "",
      puml_content: "",
      source_path: "",
      puml_path: "",
    },
    drafts: {},
    editTarget: "yaml",
    editorViewState: {
      yaml: { selStart: 0, selEnd: 0, scrollTop: 0, scrollLeft: 0 },
      puml: { selStart: 0, selEnd: 0, scrollTop: 0, scrollLeft: 0 },
    },
    isDirty: false,
    conflict: null,
    diffOpen: false,
    errorLoc: null,
    studioBoardMode: "single", // "single" (readable default) | "dual" | "stack"
    zoom: 1,
    panX: 0,
    panY: 0,
    qlZoom: 1,
    qlPanX: 0,
    qlPanY: 0,
    qlDark: false,
    qlUid: null,
    sourceReqSeq: 0,
    isRunning: false,
    isStaticHost: document.documentElement.getAttribute("data-static-host") === "true",
    cmdIdx: 0,
    cmdActions: [],
    lastFocusEl: null,
    libraryScrollTop: 0,
  };

  const $ = (id) => document.getElementById(id);

  function escapeHtml(s) {
    return String(s || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function shortTitle(t) {
    return String(t || "").replace(/^DiagramLoop[｜|]\s*/, "");
  }

  function modalityLabel(mod) {
    const key = String(mod || "").toUpperCase();
    return MODALITY_LABELS[key] || mod || "图表";
  }

  function resolveAssetUrl(u) {
    if (!u || typeof u !== "string") return "";
    if (u.startsWith("/diagrams/") || u.startsWith("/api/") || u.startsWith("/static/")) {
      return "." + u;
    }
    return u;
  }

  function guardStaticHost(actionName = "实时编译") {
    if (!state.isStaticHost) return false;
    const msg = `GitHub Pages 静态在线版不支持后端 JVM ${actionName}；本地运行 python app.py 可使用完整编译能力`;
    toast(msg);
    if (state.mode === "studio") {
      setDiag("checking", `● ${msg}`, "STATIC");
    }
    return true;
  }

  function toast(msg) {
    const el = $("toast");
    if (!el) return;
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.remove("show"), 2500);
  }

  function logLine(text) {
    const body = $("termBody");
    if (!body) return;
    const div = document.createElement("div");
    const ts = new Date().toTimeString().slice(0, 8);
    div.textContent = `[${ts}] ${text}`;
    body.appendChild(div);
    body.scrollTop = body.scrollHeight;
  }

  /* ==================== Accessible Dialog & Popover Focus Management ==================== */
  function getFocusableIn(container) {
    if (!container) return [];
    return Array.from(
      container.querySelectorAll(
        'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
      )
    ).filter((el) => !el.closest(".hidden") && el.offsetParent !== null);
  }

  function openDialog(modalId, initialFocusEl = null) {
    closeTransientMenus();
    const modal = $(modalId);
    if (!modal) return;
    if (!modal.classList.contains("open")) {
      state.lastFocusEl = document.activeElement;
    }
    modal.classList.add("open");
    const target = initialFocusEl || getFocusableIn(modal)[0];
    if (target && typeof target.focus === "function") {
      try {
        target.focus({ preventScroll: true });
      } catch (_) {
        target.focus();
      }
    }
    requestAnimationFrame(() => {
      if (!modal.classList.contains("open")) return;
      if (!modal.contains(document.activeElement)) {
        const fallback = initialFocusEl || getFocusableIn(modal)[0];
        if (fallback && typeof fallback.focus === "function") fallback.focus();
      }
    });
  }

  function closeDialog(modalId) {
    if (modalId === "qlModal") setQlMoreOpen(false);
    const modal = $(modalId);
    if (!modal || !modal.classList.contains("open")) return;
    modal.classList.remove("open");
    if (state.lastFocusEl && typeof state.lastFocusEl.focus === "function") {
      const toRestore = state.lastFocusEl;
      state.lastFocusEl = null;
      try {
        toRestore.focus({ preventScroll: true });
      } catch (_) {
        toRestore.focus();
      }
    }
  }

  function closeAllDialogs() {
    ["cmdModal", "qlModal", "createModal", "compareModal"].forEach((id) => {
      if ($(id)?.classList.contains("open")) closeDialog(id);
    });
  }

  function setStudioSwitcherOpen(open, restoreFocus = false) {
    const pop = $("studioSwitcherPopover");
    const btn = $("btnStudioSwitcher");
    if (!pop || !btn) return;
    const wasOpen = pop.classList.contains("open");
    pop.classList.toggle("open", open);
    btn.setAttribute("aria-expanded", String(open));
    if (open) {
      requestAnimationFrame(() => {
        const activeBtn = pop.querySelector(".strip-thumb.active") || pop.querySelector(".strip-thumb");
        activeBtn?.scrollIntoView({ block: "nearest" });
        activeBtn?.focus({ preventScroll: true });
      });
    } else if (wasOpen && restoreFocus) {
      btn.focus({ preventScroll: true });
    }
  }

  function setQlMoreOpen(open) {
    const menu = $("qlMoreMenu");
    const btn = $("btnQlMore");
    if (!menu || !btn) return;
    menu.classList.toggle("open", open);
    btn.setAttribute("aria-expanded", String(open));
  }

  function closeTransientMenus(restoreFocus = false) {
    if ($("studioSwitcherPopover")?.classList.contains("open")) {
      setStudioSwitcherOpen(false, restoreFocus);
    }
    if ($("qlMoreMenu")?.classList.contains("open")) {
      setQlMoreOpen(false);
    }
  }

  /* ==================== Instant Deterministic Theme Toggle ==================== */
  function setAppearance(mode) {
    state.appearance = mode;
    state.plateThemeOverrides = {};
    const root = document.documentElement;
    root.setAttribute("data-appearance", mode);
    root.style.colorScheme = mode;
    if (document.body) {
      document.body.setAttribute("data-appearance", mode);
    }
    localStorage.setItem("autoplant_appearance", mode);
    const icon = $("themeIcon");
    if (icon) {
      icon.innerHTML =
        mode === "dark"
          ? '<circle cx="12" cy="12" r="4.5"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41"/>'
          : '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>';
    }
    if (state.items && state.items.length > 0) {
      renderOverviewList();
      renderStudioFilmstrip();
      if (state.mode === "studio") renderStudioBoards();
    }
  }

  const THEME_SHORT_NAMES = {
    nord_light: "极地白",
    tech_slate: "岩板黑",
    linear_indigo: "星云靛蓝",
    emerald_mint: "翡翠森林",
    amethyst_dark: "暗夜紫晶",
    classic_ivory: "暖纸象牙",
  };
  const DARK_THEME_KEYS = new Set(["tech_slate", "amethyst_dark"]);

  /* ==================== Appearance-Matched Preview Resolver ==================== */
  function getPreviewVisual(it, respectPlateOverride = false, preferModelNativeTheme = false) {
    if (!it) return { url: "", isDark: false, isIvory: false, themeKey: "nord_light" };
    const overrideMode = respectPlateOverride ? state.plateThemeOverrides[it.uid] : null;
    const isCustomBoutique =
      it.theme && it.theme !== "nord_light" && it.theme !== "tech_slate" && it.category === "models";
    const targetMode = overrideMode || state.appearance;

    if (isCustomBoutique && !overrideMode) {
      const nativeIsDark = DARK_THEME_KEYS.has(it.theme);
      if (preferModelNativeTheme || nativeIsDark === (targetMode === "dark")) {
        return {
          url: it.svg_url || "",
          isDark: nativeIsDark,
          isIvory: it.theme === "classic_ivory",
          themeKey: it.theme,
        };
      }
    }
    if (isCustomBoutique && overrideMode) {
      if (DARK_THEME_KEYS.has(it.theme) && targetMode === "dark") {
        return { url: it.svg_url || "", isDark: true, isIvory: false, themeKey: it.theme };
      }
      if (!DARK_THEME_KEYS.has(it.theme) && targetMode === "light") {
        return {
          url: it.svg_url || "",
          isDark: false,
          isIvory: it.theme === "classic_ivory",
          themeKey: it.theme,
        };
      }
    }

    if (targetMode === "light" && it.dual_svg_urls && it.dual_svg_urls.nord_light) {
      return { url: it.dual_svg_urls.nord_light, isDark: false, isIvory: false, themeKey: "nord_light" };
    }
    if (targetMode === "dark" && it.dual_svg_urls && it.dual_svg_urls.tech_slate) {
      return { url: it.dual_svg_urls.tech_slate, isDark: true, isIvory: false, themeKey: "tech_slate" };
    }
    return {
      url: it.svg_url || "",
      isDark: DARK_THEME_KEYS.has(it.theme),
      isIvory: it.theme === "classic_ivory",
      themeKey: it.theme || "nord_light",
    };
  }

  /* ==================== Single-Pass Collision-Free Syntax Highlighter ==================== */
  function tokenizeSinglePass(line, re, mapper) {
    let out = "";
    let last = 0;
    re.lastIndex = 0;
    let m;
    while ((m = re.exec(line)) !== null) {
      if (m.index > last) {
        out += escapeHtml(line.slice(last, m.index));
      }
      out += mapper(m);
      last = m.index + m[0].length;
      if (m[0].length === 0) re.lastIndex++;
    }
    if (last < line.length) {
      out += escapeHtml(line.slice(last));
    }
    return out;
  }

  const JSON_TOK_RE = /("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false|null)\b|(-?\d+(?:\.\d+)?)/g;
  const PUML_TOK_RE =
    /("[^"]*")|(\$[a-zA-Z_]\w*)|\b(state|participant|actor|boundary|control|entity|database|collections|queue|package|node|folder|frame|cloud|component|class|interface|abstract|enum|title|header|endheader|footer|endfooter|legend|endlegend|note|end|nwdiag|network|alt|else|opt|loop|par|group|start|stop|if|then|elseif|endif|while|endwhile|repeat|fork|skinparam|clock|robust|concise|highlight|projectscale|as|autonumber|activate|deactivate|return)\b/g;

  function highlightSyntax(raw, kind, errLine = null, curLine = null) {
    if (!raw) return "\n";
    const lines = raw.split("\n");
    const out = lines.map((line, idx) => {
      let htmlLine = "";
      if (kind === "yaml") {
        if (/^\s*#/.test(line)) {
          htmlLine = `<span class="tok-c">${escapeHtml(line)}</span>`;
        } else {
          const m = line.match(/^(\s*(?:-\s+)?)([^:#\r\n]+?)(:\s*)(.*)$/);
          if (m) {
            const indent = escapeHtml(m[1]);
            const key = `<span class="tok-k">${escapeHtml(m[2])}</span>`;
            const sep = escapeHtml(m[3]);
            const valRaw = m[4];
            const trimmed = valRaw.trim();
            let valHtml = escapeHtml(valRaw);
            if (!trimmed) {
              valHtml = escapeHtml(valRaw);
            } else if (/^#/.test(trimmed)) {
              valHtml = `<span class="tok-c">${escapeHtml(valRaw)}</span>`;
            } else if (/^(true|false|null|-?\d+(\.\d+)?)$/i.test(trimmed)) {
              valHtml = `<span class="tok-n">${escapeHtml(valRaw)}</span>`;
            } else if (!trimmed.startsWith("[") && !trimmed.startsWith("{")) {
              valHtml = `<span class="tok-s">${escapeHtml(valRaw)}</span>`;
            }
            htmlLine = `${indent}${key}${sep}${valHtml}`;
          } else {
            const listMatch = line.match(/^(\s*-\s+)(.+)$/);
            if (listMatch) {
              htmlLine = `${escapeHtml(listMatch[1])}<span class="tok-s">${escapeHtml(listMatch[2])}</span>`;
            } else {
              htmlLine = escapeHtml(line);
            }
          }
        }
      } else if (kind === "jsonl") {
        htmlLine = tokenizeSinglePass(line, JSON_TOK_RE, (m) => {
          if (m[1] !== undefined) {
            if (m[2] !== undefined) {
              return `<span class="tok-k">${escapeHtml(m[1])}</span>${escapeHtml(m[2])}`;
            }
            return `<span class="tok-s">${escapeHtml(m[1])}</span>`;
          }
          if (m[3] !== undefined || m[4] !== undefined) {
            return `<span class="tok-n">${escapeHtml(m[0])}</span>`;
          }
          return escapeHtml(m[0]);
        });
      } else {
        if (/^\s*'/.test(line)) {
          htmlLine = `<span class="tok-c">${escapeHtml(line)}</span>`;
        } else if (/^\s*(?:@start\w+|@end\w+|!\w+)\b/.test(line)) {
          htmlLine = `<span class="tok-w">${escapeHtml(line)}</span>`;
        } else {
          htmlLine = tokenizeSinglePass(line, PUML_TOK_RE, (m) => {
            if (m[1] !== undefined) return `<span class="tok-s">${escapeHtml(m[1])}</span>`;
            if (m[2] !== undefined) return `<span class="tok-w">${escapeHtml(m[2])}</span>`;
            if (m[3] !== undefined) return `<span class="tok-k">${escapeHtml(m[3])}</span>`;
            return escapeHtml(m[0]);
          });
        }
      }

      if (errLine && idx + 1 === errLine) {
        return `<mark class="line-err-mark">${htmlLine || " "}</mark>`;
      }
      if (curLine && idx + 1 === curLine) {
        return `<span class="line-cur-bg">${htmlLine || " "}</span>`;
      }
      return htmlLine;
    });
    return out.join("\n") + "\n";
  }

  function getEditorSyntaxKind() {
    if (state.editTarget === "puml") return "puml";
    const pk = state.activeSource.primary_kind;
    if (pk === "yaml" || pk === "json_yaml") return "yaml";
    return "jsonl";
  }

  function syncEditorOverlay() {
    const ta = $("codeRawTextarea");
    const pre = $("codeHighlightPre");
    const gutter = $("codeGutter");
    if (!ta || !pre || !gutter) return;

    const val = ta.value || "";
    const before = val.slice(0, ta.selectionStart || 0).split("\n");
    const ln = before.length;
    const col = before[before.length - 1].length + 1;

    const activeErrLn =
      state.errorLoc && state.errorLoc.target === state.editTarget ? state.errorLoc.line : null;
    const isFocused = document.activeElement === ta;

    pre.innerHTML = highlightSyntax(val, getEditorSyntaxKind(), activeErrLn, isFocused ? ln : null);

    const lineCount = Math.max(1, val.split("\n").length);
    const gutterRows = [];
    for (let i = 1; i <= lineCount; i++) {
      const isErr = activeErrLn === i;
      const isCur = !isErr && isFocused && ln === i;
      gutterRows.push(
        `<div class="gutter-ln${isErr ? " err" : isCur ? " cur" : ""}" data-ln="${i}"${isErr ? ' title="点击定位报错行"' : ""}>${i}</div>`
      );
    }
    gutter.innerHTML = gutterRows.join("");

    pre.scrollTop = ta.scrollTop;
    pre.scrollLeft = ta.scrollLeft;
    gutter.scrollTop = ta.scrollTop;

    $("edCursorText").textContent = `Ln ${ln}, Col ${col}`;

    const isReadonly = ta.readOnly;
    $("edReadonlyBadge").classList.toggle("hidden", !isReadonly);
    $("btnRevertCode").classList.toggle("hidden", !state.isDirty);
    $("btnToggleDiff").classList.toggle("hidden", !state.isDirty || isReadonly);
    $("btnToggleDiff").textContent = state.diffOpen ? "编辑源码" : "查看变更";

    if (!state.isDirty && state.diffOpen) {
      setDiffOpen(false);
    } else if (state.diffOpen) {
      renderDiffStage();
    }

    const saveBtn = $("btnSaveRender");
    const staticCopyBtn = $("btnStaticCopySource");
    if (state.isStaticHost) {
      saveBtn.classList.add("hidden");
      staticCopyBtn?.classList.remove("hidden");
      $("dirtyHint").textContent = state.isDirty
        ? "● 本地草稿已暂存（可点击「查看变更」对比差异）"
        : isReadonly
        ? "切换至 PlantUML 标签可尝试本地草稿编辑"
        : "可编辑本地草稿并对比差异（实时编译需本地运行）";
    } else if (isReadonly) {
      staticCopyBtn?.classList.add("hidden");
      saveBtn.classList.remove("hidden");
      saveBtn.disabled = true;
      saveBtn.textContent = "只读视图";
      $("dirtyHint").textContent = "切换至 PlantUML 标签可编辑源码";
    } else {
      staticCopyBtn?.classList.add("hidden");
      saveBtn.classList.remove("hidden");
      if (!saveBtn.dataset.saving) {
        saveBtn.disabled = false;
        saveBtn.textContent = "保存并渲染";
      }
      $("dirtyHint").textContent = state.isDirty
        ? "● 未保存草稿 · Ctrl+S"
        : "Ctrl+S 保存并更新图表";
    }
  }

  /* ==================== Cross-Session Draft Persistence, LCS Diff & Revert ==================== */
  function loadDraftsFromStorage() {
    try {
      const raw = localStorage.getItem(DRAFT_STORAGE_KEY);
      if (!raw) return;
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === "object") {
        state.drafts = parsed;
      }
    } catch (_) {
      state.drafts = {};
    }
  }

  function saveDraftsToStorage() {
    try {
      let stored = {};
      try {
        stored = JSON.parse(localStorage.getItem(DRAFT_STORAGE_KEY) || "{}") || {};
      } catch (_) {
        stored = {};
      }
      touchedDraftUids.forEach((uid) => {
        if (state.drafts[uid]) {
          stored[uid] = { ...state.drafts[uid], ts: Date.now(), tab: TAB_ID };
        } else {
          delete stored[uid];
        }
      });
      touchedDraftUids.clear();
      if (Object.keys(stored).length === 0) {
        localStorage.removeItem(DRAFT_STORAGE_KEY);
      } else {
        localStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify(stored));
      }
    } catch (_) {}
  }

  function handleExternalDraftChange() {
    let stored = {};
    try {
      stored = JSON.parse(localStorage.getItem(DRAFT_STORAGE_KEY) || "{}") || {};
    } catch (_) {
      return;
    }
    const uid = state.activeUid;

    Object.keys(state.drafts).forEach((k) => {
      if (k !== uid && !stored[k]) delete state.drafts[k];
    });
    Object.keys(stored).forEach((k) => {
      if (k !== uid) state.drafts[k] = stored[k];
    });

    if (state.mode === "studio" && uid) {
      const theirs = stored[uid];
      const ta = $("codeRawTextarea");
      const mine = state.drafts[uid];
      const theirsDiffers =
        theirs &&
        theirs.tab !== TAB_ID &&
        (!mine || theirs.yaml_content !== mine.yaml_content || theirs.puml_content !== mine.puml_content);
      const theirsCleared = !theirs && mine && state.isDirty;
      if (theirsDiffers) {
        state.conflict = { kind: "modified", draft: theirs };
        showConflictBar("另一个标签页修改了此图表的草稿");
      } else if (theirsCleared) {
        state.conflict = { kind: "cleared" };
        showConflictBar("另一个标签页已保存或放弃了此图表的草稿");
      }
      if (ta && !theirsDiffers && !theirsCleared) hideConflictBar();
    }
    if (state.mode === "library") {
      renderOverviewList();
    } else {
      syncStudioFilmstripBadges();
    }
    updateBreadcrumbs();
  }

  function showConflictBar(text) {
    setDiag("checking", `${text}。可采用对方版本，或保留当前内容。`, "CONFLICT");
    $("conflictActions").classList.remove("hidden");
  }

  function hideConflictBar() {
    state.conflict = null;
    $("conflictActions").classList.add("hidden");
  }

  function resolveConflict(useTheirs) {
    const c = state.conflict;
    if (!c) return;
    if (useTheirs) {
      if (c.kind === "modified") {
        state.activeSource = {
          ...state.activeSource,
          yaml_content: c.draft.yaml_content,
          puml_content: c.draft.puml_content,
        };
        state.drafts[state.activeUid] = c.draft;
        state.isDirty = true;
      } else {
        state.activeSource = JSON.parse(JSON.stringify(state.diskSource));
        delete state.drafts[state.activeUid];
        state.isDirty = false;
        loadSource(state.activeUid);
      }
      syncEditorTabState();
      setDiag("ok", "✓ 已采用另一标签页的版本", "");
    } else {
      touchedDraftUids.add(state.activeUid);
      snapshotCurrentDraft();
      setDiag("checking", "● 已保留当前标签页内容", "");
    }
    hideConflictBar();
    renderOverviewList();
    renderStudioFilmstrip();
  }

  function computeLineDiff(oldText, newText) {
    const a = String(oldText || "").split("\n");
    const b = String(newText || "").split("\n");
    let start = 0;
    while (start < a.length && start < b.length && a[start] === b[start]) start++;
    let endA = a.length - 1;
    let endB = b.length - 1;
    while (endA >= start && endB >= start && a[endA] === b[endB]) {
      endA--;
      endB--;
    }

    const rows = [];
    for (let i = 0; i < start; i++) {
      rows.push({ type: "ctx", oldLn: i + 1, newLn: i + 1, text: a[i] });
    }

    const midA = a.slice(start, endA + 1);
    const midB = b.slice(start, endB + 1);
    const n = midA.length;
    const m = midB.length;

    if (n * m <= 250000) {
      const dp = Array.from({ length: n + 1 }, () => new Int32Array(m + 1));
      for (let i = n - 1; i >= 0; i--) {
        for (let j = m - 1; j >= 0; j--) {
          dp[i][j] = midA[i] === midB[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
        }
      }
      let i = 0;
      let j = 0;
      while (i < n || j < m) {
        if (i < n && j < m && midA[i] === midB[j]) {
          rows.push({ type: "ctx", oldLn: start + i + 1, newLn: start + j + 1, text: midA[i] });
          i++;
          j++;
        } else if (j < m && (i === n || dp[i][j + 1] >= dp[i + 1][j])) {
          rows.push({ type: "add", oldLn: "", newLn: start + j + 1, text: midB[j] });
          j++;
        } else {
          rows.push({ type: "del", oldLn: start + i + 1, newLn: "", text: midA[i] });
          i++;
        }
      }
    } else {
      midA.forEach((ln, idx) => rows.push({ type: "del", oldLn: start + idx + 1, newLn: "", text: ln }));
      midB.forEach((ln, idx) => rows.push({ type: "add", oldLn: "", newLn: start + idx + 1, text: ln }));
    }

    const suffixLen = a.length - 1 - endA;
    for (let k = 0; k < suffixLen; k++) {
      rows.push({
        type: "ctx",
        oldLn: endA + 2 + k,
        newLn: endB + 2 + k,
        text: a[endA + 1 + k],
      });
    }
    return rows;
  }

  function renderDiffStage() {
    const isYaml = state.editTarget === "yaml";
    const diskText = isYaml ? state.diskSource.yaml_content : state.diskSource.puml_content;
    const draftText =
      $("codeRawTextarea")?.value ?? (isYaml ? state.activeSource.yaml_content : state.activeSource.puml_content);
    const rows = computeLineDiff(diskText, draftText);

    let hunkCount = 0;
    let inHunk = false;
    rows.forEach((r) => {
      if (r.type === "ctx") {
        inHunk = false;
        r.hunk = -1;
      } else {
        if (!inHunk) {
          hunkCount++;
          inHunk = true;
        }
        r.hunk = hunkCount - 1;
      }
    });

    let added = 0;
    let deleted = 0;
    let prevHunk = -1;
    const hunkStats = {};
    rows.forEach((r) => {
      if (r.hunk >= 0) {
        const h = (hunkStats[r.hunk] = hunkStats[r.hunk] || { add: 0, del: 0 });
        if (r.type === "add") h.add++;
        else h.del++;
      }
    });

    const html = rows
      .map((r) => {
        let bar = "";
        if (r.hunk >= 0 && r.hunk !== prevHunk) {
          const h = hunkStats[r.hunk];
          bar = `<div class="diff-hunk-bar"><span class="mono tabular">+${h.add} / -${h.del}</span><button type="button" class="btn-outline diff-hunk-revert" data-hunk="${r.hunk}">还原此处</button></div>`;
        }
        prevHunk = r.hunk;
        if (r.type === "add") added++;
        else if (r.type === "del") deleted++;
        const sign = r.type === "add" ? "+" : r.type === "del" ? "-" : " ";
        return `${bar}<div class="diff-row ${r.type}"><span class="diff-gutter-sticky"><span class="diff-ln">${r.oldLn}</span><span class="diff-ln">${r.newLn}</span><span class="diff-sign">${sign}</span></span><span class="diff-code">${escapeHtml(r.text)}</span></div>`;
      })
      .join("");

    state.diffRows = rows;
    $("diffSummaryStats").textContent = `+${added} 新增 / -${deleted} 删除 · ${hunkCount} 处变更`;
    $("diffBody").innerHTML =
      added === 0 && deleted === 0
        ? '<div style="padding:20px; text-align:center; color:var(--fg-muted);">当前标签页内容与磁盘源文件一致</div>'
        : html;
  }

  function revertHunk(hunkId) {
    const rows = state.diffRows || [];
    const out = [];
    rows.forEach((r) => {
      if (r.type === "ctx") out.push(r.text);
      else if (r.type === "add") {
        if (r.hunk !== hunkId) out.push(r.text);
      } else if (r.type === "del") {
        if (r.hunk === hunkId) out.push(r.text);
      }
    });
    const ta = $("codeRawTextarea");
    ta.value = out.join("\n");
    snapshotCurrentDraft();
    syncEditorOverlay();
    renderOverviewList();
    renderStudioFilmstrip();
    updateBreadcrumbs();
    if (state.isDirty) renderDiffStage();
    toast("已还原该处变更");
  }

  function setDiffOpen(open) {
    state.diffOpen = Boolean(open);
    $("codeStage").classList.toggle("hidden", state.diffOpen);
    $("diffStage").classList.toggle("hidden", !state.diffOpen);
    $("btnToggleDiff").textContent = state.diffOpen ? "编辑源码" : "查看变更";
    if (state.diffOpen) {
      renderDiffStage();
    }
  }

  function jumpToLine(lineNum, colNum = 1, targetTab = null) {
    if (!lineNum || lineNum < 1) return;
    if (state.diffOpen) setDiffOpen(false);
    if (targetTab && targetTab !== state.editTarget) {
      snapshotCurrentDraft();
      state.editTarget = targetTab;
      syncEditorTabState();
    }
    const ta = $("codeRawTextarea");
    if (!ta) return;
    const lines = (ta.value || "").split("\n");
    const clampedLn = Math.min(Math.max(1, lineNum), lines.length);
    let offset = 0;
    for (let i = 0; i < clampedLn - 1; i++) {
      offset += lines[i].length + 1;
    }
    const maxCol = lines[clampedLn - 1].length + 1;
    const clampedCol = Math.min(Math.max(1, colNum || 1), maxCol);
    const pos = offset + (clampedCol - 1);

    ta.focus();
    ta.setSelectionRange(pos, pos);
    ta.scrollTop = Math.max(0, (clampedLn - 4) * 20);
    syncEditorOverlay();
  }

  function jumpToErrorLine() {
    if (!state.errorLoc || !state.errorLoc.line) return;
    jumpToLine(state.errorLoc.line, state.errorLoc.col || 1, state.errorLoc.target || state.editTarget);
  }

  function snapshotCurrentDraft() {
    const uid = state.activeUid;
    const ta = $("codeRawTextarea");
    if (!uid || !ta) return;

    state.editorViewState[state.editTarget] = {
      selStart: ta.selectionStart || 0,
      selEnd: ta.selectionEnd || 0,
      scrollTop: ta.scrollTop || 0,
      scrollLeft: ta.scrollLeft || 0,
    };

    if (!ta.readOnly) {
      if (state.editTarget === "yaml") state.activeSource.yaml_content = ta.value;
      else state.activeSource.puml_content = ta.value;
    }

    const changed =
      state.activeSource.yaml_content !== state.diskSource.yaml_content ||
      state.activeSource.puml_content !== state.diskSource.puml_content;

    state.isDirty = changed;
    touchedDraftUids.add(uid);
    if (changed) {
      state.drafts[uid] = {
        editTarget: state.editTarget,
        yaml_content: state.activeSource.yaml_content,
        puml_content: state.activeSource.puml_content,
        viewState: JSON.parse(JSON.stringify(state.editorViewState)),
      };
    } else {
      delete state.drafts[uid];
    }
    saveDraftsToStorage();
  }

  function revertActiveDraft() {
    const uid = state.activeUid;
    if (!uid) return;
    delete state.drafts[uid];
    touchedDraftUids.add(uid);
    saveDraftsToStorage();
    state.activeSource = JSON.parse(JSON.stringify(state.diskSource));
    state.isDirty = false;
    state.errorLoc = null;
    if (state.diffOpen) setDiffOpen(false);
    syncEditorTabState();
    renderOverviewList();
    renderStudioFilmstrip();
    updateBreadcrumbs();
    setDiag("ok", "✓ 已还原为磁盘源文件", "");
    toast("已还原为磁盘源文件");
  }

  /* ==================== Catalog & Mode/Layout Switching ==================== */
  function getItem(uid) {
    return state.items.find((x) => x.uid === uid) || null;
  }

  function getSearchTokens() {
    const q = state.searchQuery.trim().toLowerCase();
    return q ? q.split(/\s+/).filter(Boolean) : [];
  }

  function highlightQueryHtml(rawText) {
    const text = String(rawText || "");
    const tokens = getSearchTokens();
    if (!tokens.length || !text) return escapeHtml(text);
    const uniq = Array.from(new Set(tokens))
      .sort((a, b) => b.length - a.length)
      .map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    if (!uniq.length) return escapeHtml(text);
    const re = new RegExp(`(${uniq.join("|")})`, "gi");
    return tokenizeSinglePass(text, re, (m) => `<mark class="kw-hit">${escapeHtml(m[0])}</mark>`);
  }

  function itemMatchesSearch(it, tokens) {
    if (!tokens.length) return true;
    const haystack = [
      it.id,
      it.title,
      it.modality,
      modalityLabel(it.modality),
      it.category,
      it.category_label,
      it.theme,
      it.metadata?.source || "",
      it.metadata?.unit || "",
      it.has_dual_themes ? "双色 dual nord_light tech_slate" : "",
      state.drafts[it.uid] ? "草稿 draft" : "",
    ]
      .join(" ")
      .toLowerCase();
    return tokens.every((tok) => haystack.includes(tok));
  }

  function getCategoryScopedItems() {
    const tokens = getSearchTokens();
    return state.items.filter((it) => {
      if (state.activeCategory !== "all" && it.category !== state.activeCategory) return false;
      if (state.filterDualOnly && !it.has_dual_themes) return false;
      if (state.filterDraftOnly && !state.drafts[it.uid]) return false;
      return itemMatchesSearch(it, tokens);
    });
  }

  function getFilteredItems() {
    const tokens = getSearchTokens();
    const base = getCategoryScopedItems().filter(
      (it) => state.activeModality === "all" || it.modality === state.activeModality
    );
    const list = base.slice();
    if (state.sortBy === "title") {
      list.sort((a, b) => shortTitle(a.title).localeCompare(shortTitle(b.title), "zh-CN"));
    } else if (state.sortBy === "modality") {
      list.sort(
        (a, b) =>
          a.modality.localeCompare(b.modality) ||
          shortTitle(a.title).localeCompare(shortTitle(b.title), "zh-CN")
      );
    } else if (state.sortBy === "size") {
      list.sort((a, b) => (b.size_bytes || 0) - (a.size_bytes || 0));
    } else if (tokens.length > 0) {
      const firstTok = tokens[0];
      const score = (x) => {
        const idL = x.id.toLowerCase();
        const tL = shortTitle(x.title).toLowerCase();
        if (idL === firstTok || x.modality.toLowerCase() === firstTok) return 3;
        if (tL.startsWith(firstTok) || idL.includes(firstTok)) return 2;
        if (tL.includes(firstTok)) return 1;
        return 0;
      };
      list.sort((a, b) => score(b) - score(a));
    }
    return list;
  }

  function getDualItems() {
    return state.items.filter((it) => it.supports_dual_theme);
  }

  function syncStaticHostChrome() {
    const isStatic = Boolean(state.isStaticHost);
    document.body?.toggleAttribute("data-static-host", isStatic);
    $("mastheadBuildWrap")?.classList.toggle("hidden", isStatic);
    $("btnOpenCreate")?.classList.toggle("hidden", isStatic);
    $("staticEditionBadge")?.classList.toggle("hidden", !isStatic);
    $("btnStaticExportZip")?.classList.toggle("hidden", !isStatic);
    $("btnOptimizeLayout")?.classList.toggle("hidden", isStatic);
    $("btnAutoValidate")?.classList.toggle("hidden", isStatic);
    $("btnValidateCode")?.classList.toggle("hidden", isStatic);
    $("btnSaveRender")?.classList.toggle("hidden", isStatic);
    $("btnStaticCopySource")?.classList.toggle("hidden", !isStatic);
  }

  async function loadCatalog(keepSelection = true) {
    if (!state.isStaticHost) {
      try {
        const resp = await fetch("./api/catalog");
        const ctype = resp.headers.get("content-type") || "";
        if (resp.ok && ctype.includes("application/json")) {
          state.isStaticHost = false;
          syncStaticHostChrome();
          const data = await resp.json();
          applyCatalog(data, keepSelection);
          return;
        }
      } catch (_) {}
    }
    const staticResp = await fetch("./api/catalog.json");
    if (!staticResp.ok) throw new Error(`加载图库目录失败 (${staticResp.status})`);
    state.isStaticHost = true;
    syncStaticHostChrome();
    const data = await staticResp.json();
    applyCatalog(data, keepSelection);
  }

  function parseRouteHash() {
    const raw = (window.location.hash || "").replace(/^#\/?/, "").trim();
    if (!raw) return null;
    if (raw.startsWith("studio/")) {
      const uid = decodeURIComponent(raw.slice("studio/".length));
      return uid ? { mode: "studio", uid } : null;
    }
    if (raw.startsWith("library/")) {
      const parts = raw.slice("library/".length).split("/");
      const cat = parts[0] || "all";
      const layout = parts[1] === "table" ? "table" : "grid";
      return { mode: "library", category: cat, layout };
    }
    return null;
  }

  let suppressHashEvent = false;

  function syncRouteHash(pushHistory = false) {
    let targetHash = "";
    if (state.mode === "studio" && state.activeUid) {
      targetHash = `#studio/${encodeURIComponent(state.activeUid)}`;
    } else if (state.activeCategory !== "all" || state.libraryLayout !== "grid") {
      targetHash = `#library/${state.activeCategory}/${state.libraryLayout}`;
    }
    const curHash = window.location.hash || "";
    if (curHash === targetHash) return;
    suppressHashEvent = true;
    const nextUrl = `${window.location.pathname}${window.location.search}${targetHash}`;
    if (pushHistory) {
      window.history.pushState(null, "", nextUrl);
    } else {
      window.history.replaceState(null, "", nextUrl);
    }
    setTimeout(() => {
      suppressHashEvent = false;
    }, 0);
  }

  function applyCatalog(data, keepSelection = true) {
    state.items = (data.items || []).map((it) => {
      const dual = {};
      if (it.dual_svg_urls && typeof it.dual_svg_urls === "object") {
        Object.entries(it.dual_svg_urls).forEach(([k, v]) => {
          dual[k] = v ? resolveAssetUrl(v) : v;
        });
      }
      return {
        ...it,
        svg_url: it.svg_url ? resolveAssetUrl(it.svg_url) : it.svg_url,
        dual_svg_urls: dual,
      };
    });
    state.stats = data.stats || {};
    state.starterTemplates = data.starter_templates || {};

    const initialRoute = !keepSelection ? parseRouteHash() : null;
    if (initialRoute && initialRoute.mode === "library") {
      if (CATEGORIES.some((c) => c.key === initialRoute.category)) {
        state.activeCategory = initialRoute.category;
      }
      state.libraryLayout = initialRoute.layout;
    }

    const currentPinned = getItem(state.pinnedUid);
    if (!keepSelection || !currentPinned || !currentPinned.supports_dual_theme) {
      const def =
        state.items.find((x) => x.id === "km_zerotrust_rag" && x.supports_dual_theme) ||
        state.items.find((x) => x.supports_dual_theme) ||
        state.items[0];
      state.pinnedUid = def ? def.uid : null;
    }
    if (!keepSelection || !getItem(state.activeUid)) {
      if (initialRoute && initialRoute.mode === "studio" && getItem(initialRoute.uid)) {
        state.activeUid = initialRoute.uid;
      } else {
        state.activeUid = state.pinnedUid || (state.items[0] && state.items[0].uid) || null;
      }
    }

    if (!keepSelection || !getItem(state.selectedLibUid)) {
      state.selectedLibUid = state.activeUid || (state.items[0] && state.items[0].uid) || null;
    }

    const total = state.stats.total_count || 0;
    const rendered = state.stats.rendered_count || 0;
    const dualReady = state.stats.dual_ready_count || 0;
    const modalitiesCount = (state.stats.modalities || []).length || 0;
    $("sbCountAll").textContent = String(total);
    if ($("statTotalPlates")) $("statTotalPlates").textContent = String(total);
    if ($("statDualPlates")) $("statDualPlates").textContent = String(dualReady);
    if ($("statModalities")) $("statModalities").textContent = String(modalitiesCount);

    if (!state.isRunning) {
      $("buildStatusText").textContent = state.isStaticHost
        ? `静态在线版 · ${rendered}/${total}`
        : `${rendered}/${total} 已就绪`;
      $("buildDot").className = "dot";
      $("mastheadBuildLed")?.classList?.remove("running");
    }

    renderSidebarDirs();
    renderCatTabs();
    renderCompareWorkbench();
    renderOverviewList();
    renderStudioFilmstrip();
    populateStarterTemplates();

    if (initialRoute && initialRoute.mode === "studio" && getItem(initialRoute.uid)) {
      switchMode("studio", initialRoute.uid, false);
      return;
    }

    syncLibraryLayoutUI();
    if (state.activeUid) {
      renderStudioBoards();
      loadSource(state.activeUid);
    }
    updateBreadcrumbs();
  }

  function switchMode(mode, targetUid = null, pushHistory = true) {
    disarmDeleteModelBtn();
    closeTransientMenus();
    const prevMode = state.mode;
    const prevUid = state.activeUid;
    if (state.mode === "library" && mode !== "library" && $("libResultsPane")) {
      state.libraryScrollTop = $("libResultsPane").scrollTop || 0;
    }
    if (state.mode === "studio" && state.activeUid) {
      snapshotCurrentDraft();
    }
    state.mode = mode;
    if (targetUid) {
      state.activeUid = targetUid;
      const targetItem = getItem(targetUid);
      if (targetItem && targetItem.supports_dual_theme) {
        state.pinnedUid = targetUid;
      }
    }

    const isStudio = mode === "studio";
    $("navModeLibrary").classList.toggle("active", !isStudio);
    $("navViewStudio").classList.toggle("active", isStudio);
    if (!isStudio) {
      $("navModeLibrary").setAttribute("aria-current", "page");
      $("navViewStudio").removeAttribute("aria-current");
    } else {
      $("navViewStudio").setAttribute("aria-current", "page");
      $("navModeLibrary").removeAttribute("aria-current");
    }

    $("paneOverview").classList.toggle("hidden", isStudio);
    $("paneStudio").classList.toggle("hidden", !isStudio);

    if (!isStudio) {
      if (state.activeUid && getItem(state.activeUid)) {
        state.selectedLibUid = state.activeUid;
      }
      syncLibraryLayoutUI();
      renderCompareWorkbench();
      renderOverviewList();
      if ($("libResultsPane")) {
        $("libResultsPane").scrollTop = state.libraryScrollTop || 0;
      }
    } else {
      resetZoom();
      const activeIt = getItem(state.activeUid);
      if (activeIt && $("edPathText")) {
        $("edPathText").textContent = activeIt.source_rel_path;
      }
      renderStudioFilmstrip();
      renderStudioBoards();
      if (state.activeUid) loadSource(state.activeUid);
    }

    updateBreadcrumbs();
    syncRouteHash(pushHistory && (prevMode !== mode || prevUid !== state.activeUid));
  }

  function setLibraryLayout(layout) {
    state.libraryLayout = layout;
    if (state.mode !== "library") {
      switchMode("library");
      return;
    }
    syncLibraryLayoutUI();
    renderOverviewList();
    updateBreadcrumbs();
    syncRouteHash(false);
  }

  function syncLibraryLayoutUI() {
    const isTable = state.libraryLayout === "table";
    $("optLayoutGrid").classList.toggle("active", !isTable);
    $("optLayoutGrid").setAttribute("aria-pressed", String(!isTable));
    $("optLayoutTable").classList.toggle("active", isTable);
    $("optLayoutTable").setAttribute("aria-pressed", String(isTable));
  }

  function updateBreadcrumbs() {
    const it = getItem(state.activeUid);
    const dirtyMark = it && state.drafts[it.uid] ? " ●" : "";
    const studioEl = $("studioCrumb");
    if (studioEl) {
      studioEl.textContent = it ? `${shortTitle(it.title)}${dirtyMark}` : "未选择";
    }
    if ($("studioModBadge") && it) {
      $("studioModBadge").textContent = modalityLabel(it.modality);
    }
    if ($("studioArtifactMeta") && it) {
      $("studioArtifactMeta").textContent = it.size;
    }
    if ($("studioModelOps")) {
      const isModel = Boolean(it && it.category === "models" && !state.isStaticHost);
      $("studioModelOps").classList.toggle("hidden", !isModel);
      if (isModel && $("studioThemeSelect") && it.theme) {
        $("studioThemeSelect").value = it.theme;
      }
      if (isModel && $("studioLayoutSelect")) {
        const graphModalities = new Set(["COMPONENT", "CLASS", "STATE", "ACTIVITY"]);
        const canTuneLayout = graphModalities.has(String(it.modality || "").toUpperCase());
        $("studioLayoutSelect").classList.toggle("hidden", !canTuneLayout);
        $("studioLayoutSelect").value = it.layout_preset || "auto";
      }
    }

    const list = getFilteredItems();
    const studioPool = list.length > 0 ? list : state.items;
    const activeIdx = studioPool.findIndex((x) => x.uid === state.activeUid);
    if ($("studioIndexReadout") && studioPool.length > 0) {
      const shownIdx = activeIdx >= 0 ? activeIdx + 1 : 1;
      $("studioIndexReadout").textContent = `${String(shownIdx).padStart(2, "0")}/${String(studioPool.length).padStart(2, "0")}`;
    }

    const total = state.items.length || list.length;
    const hasActiveFilter =
      Boolean(state.searchQuery.trim()) ||
      state.activeCategory !== "all" ||
      state.activeModality !== "all" ||
      state.filterDualOnly ||
      state.filterDraftOnly;
    if ($("crumbCount")) {
      $("crumbCount").textContent = hasActiveFilter ? `${list.length}/${total}` : String(list.length);
      $("crumbCount").closest(".result-count-pill")?.classList.toggle("is-filtered", hasActiveFilter);
    }
    $("modalitySelect")?.classList.toggle("is-active", state.activeModality !== "all");
    $("sortSelect")?.classList.toggle("is-active", state.sortBy !== "default");
    $("btnQuickResetFacets")?.classList.toggle("hidden", !hasActiveFilter);

    const draftCnt = Object.keys(state.drafts || {}).length;
    if ($("statDraftPlates")) $("statDraftPlates").textContent = String(draftCnt);
    $("fltDraftOnly")?.classList.toggle("hidden", draftCnt === 0 && !state.filterDraftOnly);
    $("fltDualOnly")?.setAttribute("aria-pressed", String(state.filterDualOnly));
    $("fltDraftOnly")?.setAttribute("aria-pressed", String(state.filterDraftOnly));
  }

  /* ==================== Build Scope & Category Tabs ==================== */
  function renderSidebarDirs(restoreFocusKey = null) {
    const wrap = $("sidebarDirList");
    const counts = state.stats.category_counts || {};
    wrap.innerHTML = "";

    let batchTotal = 0;
    DIR_KEYS.forEach((k) => {
      const checked = state.selectedDirs.has(k);
      if (checked) batchTotal += counts[k] || 0;

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "dir-row" + (checked ? " is-checked" : "");
      btn.setAttribute("data-dir", k);
      btn.setAttribute("role", "checkbox");
      btn.setAttribute("aria-checked", String(checked));
      btn.setAttribute("aria-label", `纳入批量构建与导出 data/${k}`);
      btn.innerHTML = `
        <span class="sq-check ${checked ? "checked" : ""}" aria-hidden="true">${checked ? "✓" : ""}</span>
        <span class="dir-label-btn">${escapeHtml(DIR_LABELS[k] || k)}</span>
        <span class="sb-count">${counts[k] || 0}</span>
      `;
      btn.addEventListener("click", () => {
        if (state.selectedDirs.has(k) && state.selectedDirs.size > 1) {
          state.selectedDirs.delete(k);
        } else {
          state.selectedDirs.add(k);
        }
        renderSidebarDirs(k);
      });
      wrap.appendChild(btn);
    });

    if (restoreFocusKey) {
      const targetBtn = wrap.querySelector(`.dir-row[data-dir="${restoreFocusKey}"]`);
      if (targetBtn) {
        try {
          targetBtn.focus({ preventScroll: true });
        } catch (_) {
          targetBtn.focus();
        }
      }
    }

    $("btnRunBatchLabel").textContent =
      state.selectedDirs.size === DIR_KEYS.length ? `批量构建 (${batchTotal})` : `构建所选 (${batchTotal})`;
    $("btnToggleAllDirs").textContent = state.selectedDirs.size === DIR_KEYS.length ? "仅选模型" : "全选";
  }

  function renderCatTabs() {
    const wrap = $("catTabs");
    const counts = state.stats.category_counts || {};
    wrap.innerHTML = "";
    CATEGORIES.forEach((c) => {
      const cnt = c.key === "all" ? state.items.length : counts[c.key] || 0;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "cat-tab" + (state.activeCategory === c.key ? " active" : "");
      btn.setAttribute("role", "tab");
      btn.setAttribute("aria-selected", String(state.activeCategory === c.key));
      btn.innerHTML = `${c.label} <span>${cnt}</span>`;
      btn.addEventListener("click", () => {
        state.activeCategory = c.key;
        state.activeModality = "all";
        renderCatTabs();
        renderCompareWorkbench();
        renderOverviewList();
        renderStudioFilmstrip();
        updateBreadcrumbs();
        syncRouteHash(false);
      });
      wrap.appendChild(btn);
    });
  }

  function renderModalitySelect() {
    const sel = $("modalitySelect");
    if (!sel) return;
    const scoped = getCategoryScopedItems();
    const counts = {};
    scoped.forEach((it) => {
      counts[it.modality] = (counts[it.modality] || 0) + 1;
    });
    if (state.activeModality !== "all" && !counts[state.activeModality]) {
      state.activeModality = "all";
    }
    const entries = Object.entries(counts).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
    sel.innerHTML = "";

    const allOpt = document.createElement("option");
    allOpt.value = "all";
    allOpt.textContent = "全部类型";
    sel.appendChild(allOpt);

    entries.forEach(([mod, cnt]) => {
      const opt = document.createElement("option");
      opt.value = mod;
      opt.textContent = `${modalityLabel(mod)} (${cnt})`;
      sel.appendChild(opt);
    });
    sel.value = state.activeModality;
  }

  /* ==================== Split-Curtain Compare Workbench ==================== */
  function setCurtain(pct) {
    const v = Math.max(6, Math.min(94, pct));
    state.curtainPct = v;
    const rounded = Math.round(v);
    $("cwLightLayer").style.clipPath = `inset(0 ${100 - v}% 0 0)`;
    $("cwDivider").style.left = `${v}%`;
    $("cwStage").setAttribute("aria-valuenow", String(rounded));
    if ($("cwReadout")) $("cwReadout").textContent = `${rounded}%`;
    document.querySelectorAll("[data-curtain-preset]").forEach((btn) => {
      const target = parseInt(btn.getAttribute("data-curtain-preset") || "50", 10);
      const isAct = Math.abs(rounded - target) <= 3;
      btn.classList.toggle("active", isAct);
      btn.setAttribute("aria-pressed", String(isAct));
    });
  }

  function bindCurtainEvents() {
    const stage = $("cwStage");
    let dragging = false;
    const updateX = (clientX) => {
      const r = stage.getBoundingClientRect();
      if (!r.width) return;
      setCurtain(((clientX - r.left) / r.width) * 100);
    };
    stage.addEventListener("mousedown", (e) => {
      dragging = true;
      updateX(e.clientX);
    });
    window.addEventListener("mousemove", (e) => {
      if (dragging) updateX(e.clientX);
    });
    window.addEventListener("mouseup", () => {
      dragging = false;
    });
    stage.addEventListener("touchstart", (e) => e.touches[0] && updateX(e.touches[0].clientX), { passive: true });
    stage.addEventListener("touchmove", (e) => e.touches[0] && updateX(e.touches[0].clientX), { passive: true });
    stage.addEventListener("keydown", (e) => {
      const step = e.shiftKey ? 15 : 5;
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        setCurtain(state.curtainPct - step);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        setCurtain(state.curtainPct + step);
      } else if (e.key === "Home") {
        e.preventDefault();
        setCurtain(18);
      } else if (e.key === "End") {
        e.preventDefault();
        setCurtain(82);
      } else if (e.key === "0") {
        e.preventDefault();
        setCurtain(50);
      }
    });
    document.querySelectorAll("[data-curtain-preset]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const pct = parseInt(btn.getAttribute("data-curtain-preset") || "50", 10);
        setCurtain(pct);
      });
    });
  }

  function renderCompareWorkbench() {
    const dualItems = getDualItems();
    let item = getItem(state.pinnedUid);
    if (!item || !item.supports_dual_theme) {
      item = dualItems[0];
      if (item) state.pinnedUid = item.uid;
    }
    if (!item) return;

    const idx = dualItems.findIndex((x) => x.uid === item.uid);
    if ($("cwIndexText") && dualItems.length > 0) {
      $("cwIndexText").textContent = `${String((idx >= 0 ? idx : 0) + 1).padStart(2, "0")}/${String(dualItems.length).padStart(2, "0")}`;
    }

    $("cwTitle").textContent = shortTitle(item.title);
    const prov = item.metadata?.source ? ` · ${item.metadata.source}` : "";
    $("cwTitle").title = `${item.id}.svg · ${item.size}${prov}`;
    if ($("cwPath")) $("cwPath").textContent = `${item.id}.svg · ${item.size}${prov}`;
    $("btnCwDualRender")?.classList.toggle("hidden", Boolean(item.has_dual_themes));

    const nord = (item.dual_svg_urls && item.dual_svg_urls.nord_light) || item.svg_url || "";
    const slate = (item.dual_svg_urls && item.dual_svg_urls.tech_slate) || item.svg_url || "";

    $("cwImgLight").src = nord;
    $("cwImgDark").src = slate;
    setCurtain(state.curtainPct);
  }

  async function stepCompare(delta) {
    const dualItems = getDualItems();
    if (!dualItems.length) return;
    const curIdx = Math.max(0, dualItems.findIndex((x) => x.uid === state.pinnedUid));
    const next = dualItems[(curIdx + delta + dualItems.length) % dualItems.length];
    state.pinnedUid = next.uid;
    if (!next.has_dual_themes) await triggerDualRender(next.uid);
    renderCompareWorkbench();
  }

  async function openCompare(uid) {
    const it = getItem(uid);
    if (!it || !it.supports_dual_theme) {
      toast("仅知识模型支持双主题对比");
      return;
    }
    state.pinnedUid = uid;
    if (!it.has_dual_themes) await triggerDualRender(uid);
    renderCompareWorkbench();
    openDialog("compareModal", $("cwStage"));
  }

  /* ==================== Gallery Grid, Index Table & Empty State ==================== */
  function syncSearchClearButton() {
    const hasText = Boolean(($("searchInput")?.value || "").length > 0);
    $("btnClearSearch")?.classList.toggle("hidden", !hasText);
    $("searchHintKey")?.classList.toggle("hidden", hasText);
  }

  function clearFilters() {
    state.searchQuery = "";
    state.activeCategory = "all";
    state.activeModality = "all";
    state.filterDualOnly = false;
    state.filterDraftOnly = false;
    state.sortBy = "default";
    $("searchInput").value = "";
    if ($("sortSelect")) $("sortSelect").value = "default";
    if ($("modalitySelect")) $("modalitySelect").value = "all";
    syncSearchClearButton();
    renderCatTabs();
    renderCompareWorkbench();
    renderOverviewList();
    renderStudioFilmstrip();
    updateBreadcrumbs();
    syncRouteHash(false);
    $("searchInput").focus();
  }

  function selectLibraryItem(uid, scrollIntoView = false) {
    if (!getItem(uid)) return;
    state.selectedLibUid = uid;
    document.querySelectorAll("#assetTableBody tr[data-uid], #assetGrid .asset-card[data-uid]").forEach((el) => {
      const isSel = el.getAttribute("data-uid") === uid;
      el.classList.toggle("is-selected", isSel);
      if (isSel && scrollIntoView) {
        el.scrollIntoView({ block: "nearest" });
      }
    });
  }

  function stepLibrarySelection(delta) {
    const list = getFilteredItems();
    if (!list.length) return;
    const curIdx = list.findIndex((x) => x.uid === state.selectedLibUid);
    const nextIdx = curIdx < 0 ? 0 : (curIdx + delta + list.length) % list.length;
    selectLibraryItem(list[nextIdx].uid, true);
  }

  async function copySvgMarkupToClipboard(svgUrl, label = "SVG") {
    if (!svgUrl) {
      toast("当前图表尚未生成 SVG 产物");
      return;
    }
    try {
      const resp = await fetch(svgUrl);
      if (!resp.ok) throw new Error(`读取 SVG 失败 (${resp.status})`);
      const svgText = await resp.text();
      await navigator.clipboard.writeText(svgText);
      toast(`已复制 ${label} 矢量代码`);
    } catch (e) {
      toast(`复制 SVG 失败: ${e.message}`);
    }
  }

  async function copyAssetSourceToClipboard(uid) {
    const it = getItem(uid);
    if (!it) return;
    try {
      const draft = state.drafts[uid];
      if (draft) {
        const text = draft.editTarget === "puml" ? draft.puml_content : draft.yaml_content || draft.puml_content;
        await navigator.clipboard.writeText(text);
        toast(`已复制 ${it.id} 草稿源码`);
        return;
      }
      const srcUrl = state.isStaticHost
        ? `./api/source/${encodeURIComponent(it.category)}__${encodeURIComponent(it.id)}.json`
        : `./api/source?category=${encodeURIComponent(it.category)}&id=${encodeURIComponent(it.id)}`;
      const resp = await fetch(srcUrl);
      if (!resp.ok) throw new Error(`读取源码失败 (${resp.status})`);
      const data = await resp.json();
      const text =
        data.primary_kind === "yaml" || data.primary_kind === "json_yaml"
          ? data.yaml_content
          : data.puml_content;
      await navigator.clipboard.writeText(text || "");
      toast(`已复制 ${it.id} 源码`);
    } catch (e) {
      toast(`复制源码失败: ${e.message}`);
    }
  }

  function renderOverviewList() {
    renderModalitySelect();
    const list = getFilteredItems();
    const isTable = state.libraryLayout === "table";
    const isEmpty = list.length === 0;

    $("emptyState").classList.toggle("hidden", !isEmpty);
    $("libWorkspace")?.classList.toggle("hidden", isEmpty);
    $("assetGrid").classList.toggle("hidden", isEmpty || isTable);
    $("assetTableWrap").classList.toggle("hidden", isEmpty || !isTable);

    if (isEmpty) {
      const cat = CATEGORIES.find((c) => c.key === state.activeCategory)?.label || "全部";
      const kw = state.searchQuery.trim();
      const modPart = state.activeModality !== "all" ? ` · ${modalityLabel(state.activeModality)}` : "";
      $("emptyStateDesc").textContent = kw
        ? `在「${cat}${modPart}」下未找到匹配 "${kw}" 的图表。`
        : `当前筛选条件（${cat}${modPart}）下暂无匹配的图表。`;
      return;
    }

    if (!state.selectedLibUid || !list.some((x) => x.uid === state.selectedLibUid)) {
      state.selectedLibUid = list[0].uid;
    }

    // 1. High-Density 4-Column Architectural Contact-Sheet Gallery (Default)
    const grid = $("assetGrid");
    grid.innerHTML = "";
    list.forEach((it, idx) => {
      const vis = getPreviewVisual(it, true);
      const isDark = vis.isDark;
      const isIvory = vis.isIvory;
      const hasDraft = Boolean(state.drafts[it.uid]);
      const isSel = it.uid === state.selectedLibUid;
      const modName = modalityLabel(it.modality);
      const plateNo = String(idx + 1).padStart(2, "0");
      const cleanTitle = shortTitle(it.title);

      const card = document.createElement("article");
      card.className = "asset-card" + (isSel ? " is-selected" : "");
      card.setAttribute("data-uid", it.uid);
      card.innerHTML = `
        <div class="ac-canvas ${isDark ? "dark" : isIvory ? "ivory" : ""}" title="点击全屏放大阅读图表细节">
          ${vis.url ? `<img src="${vis.url}" alt="${escapeHtml(it.title)}" loading="lazy" onerror="this.classList.add('hidden');this.nextElementSibling?.classList.remove('hidden');" /><span class="mono ac-img-fallback hidden">SVG 预览暂不可用</span>` : `<span class="mono ac-img-fallback">未渲染</span>`}
          <div class="ac-quick-bar">
            ${it.has_dual_themes ? `<button type="button" class="card-act-btn" data-flip-plate="${it.uid}" title="切换浅色 / 深色预览">${isDark ? "浅色" : "深色"}</button>` : ""}
            ${it.supports_dual_theme ? `<button type="button" class="card-act-btn" data-pin="${it.uid}" title="打开双色分屏对比">对比</button>` : ""}
            <button type="button" class="card-act-btn" data-cpng="${it.uid}" title="复制高清 PNG 到剪贴板">PNG</button>
          </div>
        </div>
        <div class="ac-foot">
          <h2 class="ac-title" title="${escapeHtml(cleanTitle)}">${hasDraft ? '<span class="draft-dot" title="含未保存草稿"></span>' : ""}${highlightQueryHtml(cleanTitle)}</h2>
          <div class="ac-sub-row">
            <div class="ac-sub">
              <span class="ac-plate-no mono tabular">${plateNo}</span>
              ${it.has_dual_themes ? '<span class="dual-dot-icon" title="支持浅色/深色双主题"></span>' : ""}
              <span class="ac-mod-name">${highlightQueryHtml(modName)}</span>
              <span aria-hidden="true">·</span>
              <span class="ac-sub-id" title="${escapeHtml(it.id)}">${highlightQueryHtml(it.id)}</span>
            </div>
            <button type="button" class="card-act-btn accent ac-edit-btn" data-edit="${it.uid}" title="进入编辑台检视与修改源码">编辑</button>
          </div>
        </div>
      `;

      card.addEventListener("click", (e) => {
        if (e.target.closest("button")) return;
        selectLibraryItem(it.uid, false);
        const curVis = getPreviewVisual(it, true);
        openQuickLook(it.uid, curVis.isDark);
      });
      card.querySelector("[data-flip-plate]")?.addEventListener("click", (e) => {
        e.stopPropagation();
        const curVis = getPreviewVisual(it, true);
        state.plateThemeOverrides[it.uid] = curVis.isDark ? "light" : "dark";
        renderOverviewList();
      });
      card.querySelector("[data-pin]")?.addEventListener("click", (e) => {
        e.stopPropagation();
        openCompare(it.uid);
      });
      card.querySelector("[data-cpng]").addEventListener("click", (e) => {
        e.stopPropagation();
        const curVis = getPreviewVisual(it, true);
        const suffix = it.has_dual_themes ? (curVis.isDark ? ".tech_slate" : ".nord_light") : "";
        exportSvgToPng(curVis.url || it.svg_url, `${it.id}${suffix}`, curVis.isDark ? "dark" : curVis.isIvory ? "ivory" : "light", true);
      });
      card.querySelector("[data-edit]").addEventListener("click", (e) => {
        e.stopPropagation();
        switchMode("studio", it.uid);
      });
      grid.appendChild(card);
    });

    // 2. Clean Full-Width Editorial Index
    const tbody = $("assetTableBody");
    tbody.innerHTML = "";
    list.forEach((it, idx) => {
      const hasDraft = Boolean(state.drafts[it.uid]);
      const isSel = it.uid === state.selectedLibUid;
      const tr = document.createElement("tr");
      tr.className = "asset-row" + (isSel ? " is-selected" : "");
      tr.setAttribute("data-uid", it.uid);
      const no = String(idx + 1).padStart(2, "0");
      const modName = modalityLabel(it.modality);
      const sourceKindLabel =
        it.category === "models" ? "YAML 模型" : it.category === "json" ? "YAML 树" : "原生 PUML";
      tr.innerHTML = `
        <td class="col-no tabular">${no}</td>
        <td class="col-asset">
          <div class="row-asset-line">
            <span class="tbl-title">${hasDraft ? '<span class="draft-dot" title="含未保存草稿"></span>' : ""}${highlightQueryHtml(shortTitle(it.title))}</span>
            <span class="tbl-slug">${highlightQueryHtml(it.id)}</span>
          </div>
        </td>
        <td class="col-mod">
          <span class="row-mod-text">
            ${it.has_dual_themes ? `<span class="dual-dot-icon" title="支持浅色 / 深色双主题"></span>` : ""}
            <span>${highlightQueryHtml(modName)}</span>
          </span>
        </td>
        <td class="col-act">
          <div class="row-act-slot">
            <span class="row-resting-meta tabular hide-sm">${escapeHtml(sourceKindLabel)} · ${escapeHtml(it.size)}</span>
            <span class="row-hover-ops">
              <button type="button" class="card-act-btn" data-tql="${it.uid}">查看</button>
              ${it.supports_dual_theme ? `<button type="button" class="card-act-btn hide-md" data-tcmp="${it.uid}">对比</button>` : ""}
              <button type="button" class="card-act-btn hide-md" data-tcpng="${it.uid}">PNG</button>
              <button type="button" class="card-act-btn accent" data-tedit="${it.uid}">编辑</button>
            </span>
          </div>
        </td>
      `;
      tr.addEventListener("click", (e) => {
        if (e.target.closest("button")) return;
        selectLibraryItem(it.uid, false);
        const curVis = getPreviewVisual(it, true);
        openQuickLook(it.uid, curVis.isDark);
      });
      tr.querySelector("[data-tql]").addEventListener("click", (e) => {
        e.stopPropagation();
        selectLibraryItem(it.uid, false);
        const curVis = getPreviewVisual(it, true);
        openQuickLook(it.uid, curVis.isDark);
      });
      tr.querySelector("[data-tcmp]")?.addEventListener("click", (e) => {
        e.stopPropagation();
        openCompare(it.uid);
      });
      tr.querySelector("[data-tcpng]")?.addEventListener("click", (e) => {
        e.stopPropagation();
        const curVis = getPreviewVisual(it, true);
        const suffix = it.has_dual_themes ? (curVis.isDark ? ".tech_slate" : ".nord_light") : "";
        exportSvgToPng(curVis.url || it.svg_url, `${it.id}${suffix}`, curVis.isDark ? "dark" : curVis.isIvory ? "ivory" : "light", true);
      });
      tr.querySelector("[data-tedit]").addEventListener("click", (e) => {
        e.stopPropagation();
        switchMode("studio", it.uid);
      });
      tbody.appendChild(tr);
    });
  }

  /* ==================== Resizable Split Studio & Source Actions ==================== */
  function bindSplitResizer() {
    const sash = $("splitSash");
    const split = $("studioSplit");
    let dragging = false;

    const clampWidth = (rawW) => {
      const rect = split.getBoundingClientRect();
      return Math.max(320, Math.min(rect.width - 340, rawW));
    };

    sash.addEventListener("mousedown", (e) => {
      e.preventDefault();
      dragging = true;
      sash.classList.add("dragging");
    });
    window.addEventListener("mousemove", (e) => {
      if (!dragging) return;
      const rect = split.getBoundingClientRect();
      split.style.setProperty("--editor-width", `${clampWidth(e.clientX - rect.left)}px`);
    });
    window.addEventListener("mouseup", () => {
      if (dragging) {
        dragging = false;
        sash.classList.remove("dragging");
      }
    });
    sash.addEventListener("dblclick", () => {
      split.style.setProperty("--editor-width", "480px");
    });
    sash.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      const cur = parseFloat(getComputedStyle(split).getPropertyValue("--editor-width")) || 480;
      const delta = e.key === "ArrowLeft" ? -28 : 28;
      split.style.setProperty("--editor-width", `${clampWidth(cur + delta)}px`);
    });
  }

  function stepStudioAsset(delta) {
    const filtered = getFilteredItems();
    const pool = filtered.length > 0 ? filtered : state.items;
    if (!pool.length) return;
    const curIdx = Math.max(0, pool.findIndex((x) => x.uid === state.activeUid));
    const next = pool[(curIdx + delta + pool.length) % pool.length];
    selectStudioAsset(next.uid);
  }

  function selectStudioAsset(uid) {
    disarmDeleteModelBtn();
    setStudioSwitcherOpen(false);
    if (state.activeUid && state.activeUid !== uid) {
      snapshotCurrentDraft();
    }
    state.activeUid = uid;
    state.errorLoc = null;
    if (state.diffOpen) setDiffOpen(false);
    const it = getItem(uid);
    if (it && it.supports_dual_theme) state.pinnedUid = uid;
    if (it && $("edPathText")) {
      $("edPathText").textContent = it.source_rel_path;
    }
    resetZoom();
    renderStudioFilmstrip();
    renderStudioBoards();
    loadSource(uid);
    updateBreadcrumbs();
    syncRouteHash(false);
  }

  function syncStudioFilmstripBadges() {
    const strip = $("studioFilmstrip");
    if (!strip) return;
    const buttons = strip.querySelectorAll(".strip-thumb[data-uid]");
    const filtered = getFilteredItems();
    const list = filtered.length > 0 ? filtered : state.items;
    if (buttons.length !== list.length) {
      renderStudioFilmstrip();
      return;
    }
    buttons.forEach((btn) => {
      const uid = btn.getAttribute("data-uid");
      const it = getItem(uid);
      if (!it) return;
      const act = it.uid === state.activeUid;
      const hasDraft = Boolean(state.drafts[it.uid]);
      btn.classList.toggle("active", act);
      btn.setAttribute("aria-selected", String(act));
      btn.setAttribute("aria-label", `${shortTitle(it.title)} (${it.id})${hasDraft ? " 含未保存草稿" : ""}`);
      const nameEl = btn.querySelector(".strip-name");
      if (nameEl) nameEl.textContent = shortTitle(it.title);
      let dotEl = btn.querySelector(".strip-dirty-dot");
      if (hasDraft && !dotEl) {
        dotEl = document.createElement("span");
        dotEl.className = "strip-dirty-dot";
        dotEl.title = "含未保存本地草稿";
        btn.insertBefore(dotEl, btn.firstChild);
      } else if (!hasDraft && dotEl) {
        dotEl.remove();
      }
    });
  }

  function renderStudioFilmstrip() {
    const strip = $("studioFilmstrip");
    if (!strip) return;
    const filtered = getFilteredItems();
    const list = filtered.length > 0 ? filtered : state.items;
    strip.innerHTML = "";
    list.forEach((it, index) => {
      const act = it.uid === state.activeUid;
      const hasDraft = Boolean(state.drafts[it.uid]);
      const no = String(index + 1).padStart(2, "0");

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `strip-thumb ${act ? "active" : ""}`;
      btn.setAttribute("data-uid", it.uid);
      btn.setAttribute("role", "option");
      btn.setAttribute("aria-selected", String(act));
      btn.setAttribute("aria-label", `${shortTitle(it.title)} (${it.id})${hasDraft ? " 含未保存草稿" : ""}`);
      btn.innerHTML = `
        ${hasDraft ? `<span class="strip-dirty-dot" title="含未保存本地草稿"></span>` : ""}
        <span class="strip-no tabular">${no}</span>
        <span class="strip-name">${escapeHtml(shortTitle(it.title))}</span>
        <span class="strip-mod">${escapeHtml(modalityLabel(it.modality))}</span>
      `;
      btn.addEventListener("click", () => selectStudioAsset(it.uid));
      btn.addEventListener("keydown", (e) => {
        const buttons = Array.from(strip.querySelectorAll(".strip-thumb"));
        if (e.key === "ArrowDown") {
          e.preventDefault();
          buttons[(index + 1) % buttons.length]?.focus();
        } else if (e.key === "ArrowUp") {
          e.preventDefault();
          buttons[(index - 1 + buttons.length) % buttons.length]?.focus();
        }
      });
      strip.appendChild(btn);
    });
  }

  function renderStudioBoards() {
    const it = getItem(state.activeUid) || state.items[0];
    if (!it) return;

    const canDual = Boolean(it.supports_dual_theme);
    $("stOpenCompare")?.classList.toggle("hidden", !canDual);

    const dualBtn = $("stModeDual");
    const stackBtn = $("stModeStack");
    const singleBtn = $("stModeSingle");
    dualBtn.disabled = !canDual;
    if (stackBtn) stackBtn.disabled = !canDual;

    const isDualLayout = canDual && (state.studioBoardMode === "dual" || state.studioBoardMode === "stack");
    const layoutClass = !isDualLayout ? "single" : state.studioBoardMode === "stack" ? "stack" : "dual";
    singleBtn.classList.toggle("active", layoutClass === "single");
    singleBtn.setAttribute("aria-pressed", String(layoutClass === "single"));
    dualBtn.classList.toggle("active", layoutClass === "dual");
    dualBtn.setAttribute("aria-pressed", String(layoutClass === "dual"));
    if (stackBtn) {
      stackBtn.classList.toggle("active", layoutClass === "stack");
      stackBtn.setAttribute("aria-pressed", String(layoutClass === "stack"));
    }

    $("stDualGen").classList.toggle("hidden", !canDual || it.has_dual_themes);

    const singleFlipBtn = $("stSingleFlipTheme");
    const primarySwatch = $("swBoardPrimary");
    const dl = $("stDownloadSvg");
    if (it.svg_url) {
      dl.href = it.svg_url.split("?")[0];
      dl.setAttribute("download", `${it.id}.svg`);
    }

    $("stageBoards").className = "stage-boards " + layoutClass;
    $("paneBoardSecondary").classList.toggle("hidden", !isDualLayout);

    if (isDualLayout) {
      singleFlipBtn?.classList.add("hidden");
      if (primarySwatch) primarySwatch.className = "board-swatch light";
      const nord =
        (it.dual_svg_urls && it.dual_svg_urls.nord_light) ||
        (it.theme !== "tech_slate" ? it.svg_url : null);
      const slate =
        (it.dual_svg_urls && it.dual_svg_urls.tech_slate) ||
        (it.theme === "tech_slate" ? it.svg_url : null);

      const imgP = $("imgBoardPrimary");
      const imgS = $("imgBoardSecondary");
      const prompt = $("emptyDualPrompt");
      $("paneBoardPrimary").classList.remove("ivory");

      if (nord && slate) {
        $("paneBoardPrimary").classList.remove("dark");
        $("lblBoardPrimary").textContent = "极地白";
        $("paneBoardSecondary").classList.add("dark");
        $("lblBoardSecondary").textContent = "岩板黑";
        setVectorImgSrc(imgP, nord);
        imgP.classList.remove("hidden");
        setVectorImgSrc(imgS, slate);
        imgS.classList.remove("hidden");
        prompt.classList.add("hidden");
      } else if (nord) {
        $("paneBoardPrimary").classList.remove("dark");
        $("lblBoardPrimary").textContent = "极地白";
        $("paneBoardSecondary").classList.add("dark");
        $("lblBoardSecondary").textContent = "岩板黑";
        setVectorImgSrc(imgP, nord);
        imgP.classList.remove("hidden");
        imgS.classList.add("hidden");
        prompt.classList.remove("hidden");
      } else if (slate) {
        $("paneBoardPrimary").classList.add("dark");
        $("lblBoardPrimary").textContent = "岩板黑";
        $("paneBoardSecondary").classList.remove("dark");
        $("lblBoardSecondary").textContent = "极地白";
        setVectorImgSrc(imgP, slate);
        imgP.classList.remove("hidden");
        imgS.classList.add("hidden");
        prompt.classList.remove("hidden");
      }
    } else {
      const vis = getPreviewVisual(it, true, true);
      const isDark = vis.isDark;
      const isIvory = vis.isIvory;
      const activeThemeName = vis.themeKey || (it.has_dual_themes ? (isDark ? "tech_slate" : "nord_light") : it.theme);
      const humanTheme = THEME_SHORT_NAMES[activeThemeName] || (isDark ? "岩板黑" : "极地白");
      $("paneBoardPrimary").classList.toggle("dark", isDark);
      $("paneBoardPrimary").classList.toggle("ivory", isIvory);
      if (primarySwatch) primarySwatch.className = "board-swatch " + (isDark ? "dark" : "light");
      $("lblBoardPrimary").textContent = humanTheme;
      setVectorImgSrc($("imgBoardPrimary"), vis.url || it.svg_url || "");
      $("imgBoardPrimary").classList.remove("hidden");
      if (singleFlipBtn) {
        singleFlipBtn.classList.toggle("hidden", !it.has_dual_themes);
        singleFlipBtn.textContent = `${humanTheme} ⇄`;
      }
      if (vis.url) {
        dl.href = vis.url.split("?")[0];
        dl.setAttribute("download", `${it.id}${it.has_dual_themes ? `.${activeThemeName}` : ""}.svg`);
      }
    }
    applyZoomTransform();
  }

  function loadSource(uid) {
    const p = (async () => {
      const it = getItem(uid);
      if (!it) return;
      const reqSeq = ++state.sourceReqSeq;
      const srcUrl = state.isStaticHost
        ? `./api/source/${encodeURIComponent(it.category)}__${encodeURIComponent(it.id)}.json`
        : `./api/source?category=${encodeURIComponent(it.category)}&id=${encodeURIComponent(it.id)}`;
      const resp = await fetch(srcUrl);
      if (!resp.ok) return;
      const data = await resp.json();
      if (reqSeq !== state.sourceReqSeq || state.activeUid !== uid) return;
      state.diskSource = JSON.parse(JSON.stringify(data));
      state.errorLoc = null;
      if (state.diffOpen) setDiffOpen(false);

      const savedDraft = state.drafts[uid];
      if (savedDraft) {
        state.activeSource = {
          ...data,
          yaml_content: savedDraft.yaml_content,
          puml_content: savedDraft.puml_content,
        };
        state.editTarget = savedDraft.editTarget;
        state.editorViewState = JSON.parse(
          JSON.stringify(
            savedDraft.viewState || {
              yaml: { selStart: 0, selEnd: 0, scrollTop: 0, scrollLeft: 0 },
              puml: { selStart: 0, selEnd: 0, scrollTop: 0, scrollLeft: 0 },
            }
          )
        );
        state.isDirty = true;
        syncEditorTabState();
        setDiag("checking", "● 已恢复本地未保存草稿", "");
      } else {
        state.activeSource = JSON.parse(JSON.stringify(data));
        state.editTarget = data.primary_kind === "yaml" || data.primary_kind === "json_yaml" ? "yaml" : "puml";
        state.isDirty = false;
        state.editorViewState = {
          yaml: { selStart: 0, selEnd: 0, scrollTop: 0, scrollLeft: 0 },
          puml: { selStart: 0, selEnd: 0, scrollTop: 0, scrollLeft: 0 },
        };
        syncEditorTabState();
        setDiag(
          "ok",
          state.isStaticHost
            ? "✓ 在线静态图库（支持源码检视、本地草稿编辑与变更对比）"
            : "✓ 语法预检通过",
          state.isStaticHost ? "PAGES" : ""
        );
      }
      state.loadedSourceUid = uid;
      updateBreadcrumbs();
    })();
    state.activeSourcePromise = p;
    return p;
  }

  function syncEditorTabState() {
    const tabY = $("tabYaml");
    const tabP = $("tabPuml");
    const hasYamlTab = state.activeSource.has_yaml_tab !== false;
    tabY.classList.toggle("hidden", !hasYamlTab);
    if (!hasYamlTab && state.editTarget === "yaml") {
      state.editTarget = "puml";
    }

    const isYaml = state.editTarget === "yaml";
    tabY.textContent = state.activeSource.yaml_label || "YAML 模型";
    tabY.classList.toggle("active", isYaml);
    tabY.setAttribute("aria-selected", String(isYaml));
    tabP.classList.toggle("active", !isYaml);
    tabP.setAttribute("aria-selected", String(!isYaml));

    const isDerivedModelPuml = state.activeSource.primary_kind === "yaml" && !isYaml;
    $("derivedPumlNotice")?.classList.toggle("hidden", !isDerivedModelPuml);

    const ta = $("codeRawTextarea");
    ta.value = isYaml ? state.activeSource.yaml_content : state.activeSource.puml_content;
    ta.readOnly = Boolean(isYaml && state.activeSource.yaml_readonly);
    $("edPathText").textContent = isYaml ? state.activeSource.source_path : state.activeSource.puml_path;

    const st = state.editorViewState[state.editTarget] || { selStart: 0, selEnd: 0, scrollTop: 0, scrollLeft: 0 };
    try {
      ta.setSelectionRange(st.selStart, st.selEnd);
    } catch (_) {}
    ta.scrollTop = st.scrollTop;
    ta.scrollLeft = st.scrollLeft;
    syncEditorOverlay();
  }

  function setDiag(kind, text, meta, errLoc = null) {
    const bar = $("diagBar");
    const jumpBtn = $("btnDiagJump");
    state.errorLoc = kind === "error" && errLoc && errLoc.line ? errLoc : null;
    const hasJump = Boolean(state.errorLoc);

    bar.className =
      "diag-bar" +
      (kind === "error" ? " error" : kind === "checking" ? " checking" : "") +
      (hasJump ? " clickable" : "");
    $("diagText").textContent = text;
    $("diagMeta").textContent = meta || "";
    if (meta !== "CONFLICT") {
      $("conflictActions")?.classList.add("hidden");
      state.conflict = null;
    }

    if (jumpBtn) {
      jumpBtn.classList.toggle("hidden", !hasJump);
      if (hasJump) {
        const prefix =
          state.errorLoc.target && state.errorLoc.target !== state.editTarget
            ? `${state.errorLoc.target.toUpperCase()} `
            : "";
        jumpBtn.textContent = `定位 ${prefix}第 ${state.errorLoc.line} 行 →`;
      }
    }
    syncEditorOverlay();
  }

  function parseErrorLocFromRes(res) {
    const valObj = (res && res.validation) || res || {};
    let line = valObj.error_line || null;
    let col = valObj.error_col || 1;
    let target = valObj.error_target || state.editTarget;
    if (!line) {
      const m = String(valObj.message || res?.error || "").match(/\bline\s+(\d+)\b/i);
      if (m) line = parseInt(m[1], 10);
    }
    return line ? { line, col, target } : null;
  }

  function getValidationKindForCurrentTab() {
    if (state.editTarget === "puml") return "puml";
    if (state.activeSource.primary_kind === "json_yaml") return "json_yaml";
    if (state.activeSource.primary_kind === "yaml") return "yaml";
    return "json";
  }

  let validateAbortCtrl = null;
  let autoValidateTimer = null;

  async function validateCode(silentToast = false) {
    if (state.isStaticHost) {
      if (!silentToast) guardStaticHost("语法预检");
      return { valid: true, skipped: true };
    }
    const ta = $("codeRawTextarea");
    if (ta.readOnly) {
      setDiag("ok", "当前为只读派生视图，切换至 PlantUML 标签可编辑与预检", "");
      return { valid: true };
    }
    if (silentToast && state.conflict) return { skipped: true };
    if (validateAbortCtrl) validateAbortCtrl.abort();
    const ctrl = new AbortController();
    validateAbortCtrl = ctrl;

    const content = ta.value;
    const kind = getValidationKindForCurrentTab();
    if (!silentToast) {
      setDiag("checking", "正在执行语法预检...", "");
    }
    let resp;
    try {
      resp = await fetch("/api/validate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ content, kind }),
        signal: ctrl.signal,
      });
    } catch (err) {
      if (err && err.name === "AbortError") return { aborted: true };
      throw err;
    }
    const res = await resp.json();
    if (silentToast && state.conflict) return res;
    if ((kind === "yaml" || kind === "json_yaml") && res.compiled_puml) {
      state.activeSource.puml_content = res.compiled_puml;
    }
    if (res.valid) {
      setDiag("ok", `✓ ${res.message}`, `${res.elapsed_ms}ms`);
      if (!silentToast) toast("语法预检通过");
    } else {
      const loc = parseErrorLocFromRes(res);
      setDiag("error", `✗ ${res.message}`, res.security_ok ? "" : "拦截", loc);
    }
    return res;
  }

  function setCanvasBusy(busy) {
    $("stageBoards")?.classList.toggle("is-loading", Boolean(busy));
    if ($("studioThemeSelect")) $("studioThemeSelect").disabled = Boolean(busy);
    if ($("studioLayoutSelect")) $("studioLayoutSelect").disabled = Boolean(busy);
  }

  async function saveAndRender() {
    if (guardStaticHost("保存并渲染")) return;
    const it = getItem(state.activeUid);
    const ta = $("codeRawTextarea");
    if (!it || !ta) return;
    if (ta.readOnly) {
      toast("当前标签为只读视图，请切换至 PlantUML 编辑");
      return;
    }

    const btn = $("btnSaveRender");
    btn.disabled = true;
    btn.dataset.saving = "1";
    btn.textContent = "渲染中...";
    setCanvasBusy(true);
    setDiag("checking", "正在校验源码并渲染 SVG...", "");

    try {
      const resp = await fetch("/api/save", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          category: it.category,
          id: it.id,
          content: ta.value,
          edit_target: state.editTarget,
          dual_theme: state.dualSync && it.supports_dual_theme,
        }),
      });
      const res = await resp.json();
      if (!res.ok) {
        if (res.validation && res.validation.compiled_puml && state.editTarget === "yaml") {
          state.activeSource.puml_content = res.validation.compiled_puml;
        }
        const loc = parseErrorLocFromRes(res);
        setDiag("error", `✗ ${res.error || "校验未通过"}`, "", loc);
        logLine(`ERROR [${it.id}] ${res.error}`);
        return;
      }
      if (res.validation && res.validation.compiled_puml && state.editTarget === "yaml") {
        state.activeSource.puml_content = res.validation.compiled_puml;
        state.diskSource.yaml_content = ta.value;
        state.diskSource.puml_content = res.validation.compiled_puml;
      } else if (state.editTarget === "puml") {
        state.diskSource.puml_content = ta.value;
      }
      delete state.drafts[it.uid];
      touchedDraftUids.add(it.uid);
      saveDraftsToStorage();
      state.isDirty = false;
      state.errorLoc = null;
      if (state.diffOpen) setDiffOpen(false);
      setDiag("ok", "✓ 已保存并完成 SVG 渲染", `${res.elapsed_ms}ms`);
      logLine(`PASS  [${it.id}] rendered SVG in ${res.elapsed_ms}ms`);
      toast(`已更新 ${it.id}.svg`);
      const sb = $("stageBoards");
      if (sb) {
        sb.classList.remove("just-rendered");
        void sb.offsetWidth;
        sb.classList.add("just-rendered");
      }
      if (res.catalog) applyCatalog(res.catalog, true);
      else await loadCatalog(true);
    } finally {
      setCanvasBusy(false);
      delete btn.dataset.saving;
      syncEditorOverlay();
    }
  }

  /* ==================== Dual-Theme & SSE Batch Stream ==================== */
  async function triggerDualRender(uid) {
    if (guardStaticHost("双主题渲染")) return;
    const it = getItem(uid);
    if (!it || !it.supports_dual_theme) {
      toast("仅知识模型支持双主题生成");
      return;
    }
    $("buildStatusText").textContent = `正在渲染 ${it.id}...`;
    $("buildDot").className = "dot running";
    setCanvasBusy(true);
    try {
      const resp = await fetch(`/api/models/${encodeURIComponent(it.id)}/dual-render`, { method: "POST" });
      const res = await resp.json();
      if (!resp.ok || !res.ok) throw new Error(res.detail || "双主题渲染失败");
      logLine(`DUAL  [${it.id}] nord_light + tech_slate (${res.elapsed_ms}ms)`);
      applyCatalog(res.catalog, true);
      toast(`已生成 ${it.id} 双主题图版`);
    } catch (e) {
      toast(`失败: ${e.message}`);
    } finally {
      setCanvasBusy(false);
      $("buildDot").className = "dot";
      $("buildStatusText").textContent = `${state.stats.rendered_count || 0}/${state.stats.total_count || 0} 已就绪`;
    }
  }

  function runBatch() {
    if (guardStaticHost("批量构建")) return;
    if (state.isRunning) {
      $("terminalDrawer").classList.remove("hidden");
      return;
    }
    const cats = Array.from(state.selectedDirs).join(",");
    const url = `/api/batch/stream?categories=${encodeURIComponent(cats)}&dual_theme=${state.dualSync}&force=${!state.useBuildCache}`;

    state.isRunning = true;
    $("btnRunBatch").disabled = true;
    $("btnToggleTerminal")?.classList?.add("running");
    $("mastheadBuildLed")?.classList?.add("running");
    $("buildStatusText").textContent = "0% 正在启动...";
    $("buildDot").className = "dot running";
    $("terminalDrawer").classList.remove("hidden");

    const es = new EventSource(url);
    es.onmessage = async (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.type === "start") {
        logLine(`开始批量构建: 共 ${msg.total} 项`);
      } else if (msg.type === "progress") {
        $("buildStatusText").textContent = `${msg.percent}% (${msg.current}/${msg.total})`;
        logLine(msg.log);
      } else if (msg.type === "complete") {
        es.close();
        state.isRunning = false;
        $("btnRunBatch").disabled = false;
        $("btnToggleTerminal")?.classList?.remove("running");
        $("mastheadBuildLed")?.classList?.remove("running");
        $("buildDot").className = "dot";
        $("buildStatusText").textContent = `${msg.success_count}/${msg.total} 完成 (${msg.elapsed}s)`;
        logLine(msg.log);
        toast(`批量构建完成: ${msg.success_count}/${msg.total} (${msg.elapsed}s)`);
        await loadCatalog(true);
      }
    };
    es.onerror = () => {
      es.close();
      state.isRunning = false;
      $("btnRunBatch").disabled = false;
      $("btnToggleTerminal")?.classList?.remove("running");
      $("mastheadBuildLed")?.classList?.remove("running");
      $("buildDot").className = "dot";
      loadCatalog(true);
    };
  }

  function exportZip() {
    if (state.isStaticHost) {
      toast("正在下载预打包 SVG 归档 (.zip)...");
      window.location.href = "./api/export/autoplant_svgs.zip";
      return;
    }
    const cats = Array.from(state.selectedDirs).join(",");
    toast("正在打包导出 SVG 归档 (.zip)...");
    window.location.href = `./api/export/zip?categories=${encodeURIComponent(cats)}&include_dual=true`;
  }

  /* ==================== Model Clone / Safe Delete & High-DPI PNG Export ==================== */
  let deleteDisarmTimer = null;

  function disarmDeleteModelBtn() {
    const btn = $("btnStudioDelete");
    if (!btn) return;
    delete btn.dataset.armed;
    btn.classList.remove("danger-armed");
    btn.textContent = "删除";
    if (deleteDisarmTimer) {
      clearTimeout(deleteDisarmTimer);
      deleteDisarmTimer = null;
    }
  }

  async function cloneActiveModel() {
    if (guardStaticHost("模型克隆")) return;
    const it = getItem(state.activeUid);
    if (!it || it.category !== "models") {
      toast("仅知识模型支持克隆");
      return;
    }
    const btn = $("btnStudioClone");
    if (btn) {
      btn.disabled = true;
      btn.textContent = "克隆中...";
    }
    try {
      const resp = await fetch(`/api/models/${encodeURIComponent(it.id)}/clone`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ dual_theme: state.dualSync }),
      });
      const res = await resp.json();
      if (!resp.ok || !res.ok) throw new Error(res.detail || "克隆失败");
      const newUid = `models:${res.id}`;
      if (res.catalog && res.catalog.items) state.items = res.catalog.items;
      state.activeUid = newUid;
      await loadSource(newUid);
      applyCatalog(res.catalog, true);
      switchMode("studio", newUid);
      toast(`已克隆副本: ${res.id}`);
    } catch (e) {
      toast(`克隆失败: ${e.message}`);
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = "克隆副本";
      }
    }
  }

  async function deleteActiveModel() {
    if (guardStaticHost("模型删除")) return;
    const it = getItem(state.activeUid);
    if (!it || it.category !== "models") return;
    const btn = $("btnStudioDelete");
    if (!btn) return;

    if (btn.dataset.armed !== "1") {
      btn.dataset.armed = "1";
      btn.classList.add("danger-armed");
      btn.textContent = "确认删除?";
      clearTimeout(deleteDisarmTimer);
      deleteDisarmTimer = setTimeout(disarmDeleteModelBtn, 3800);
      return;
    }

    disarmDeleteModelBtn();
    btn.disabled = true;
    btn.textContent = "删除中...";
    try {
      const deletingUid = it.uid;
      const curIdx = state.items.findIndex((x) => x.uid === deletingUid);
      const fallbackNext = state.items[curIdx + 1] || state.items[curIdx - 1] || null;

      const resp = await fetch(`/api/models/${encodeURIComponent(it.id)}`, {
        method: "DELETE",
      });
      const res = await resp.json();
      if (!resp.ok || !res.ok) throw new Error(res.detail || "删除失败");

      if (state.drafts[deletingUid]) {
        delete state.drafts[deletingUid];
        touchedDraftUids.add(deletingUid);
        saveDraftsToStorage();
      }
      state.activeUid = fallbackNext ? fallbackNext.uid : null;
      applyCatalog(res.catalog, true);
      if (state.mode === "studio" && state.activeUid) {
        selectStudioAsset(state.activeUid);
      } else {
        syncRouteHash(false);
      }
      toast(`已删除模型 ${res.deleted_id}`);
    } catch (e) {
      toast(`删除失败: ${e.message}`);
    } finally {
      btn.disabled = false;
      btn.textContent = "删除";
    }
  }

  async function exportSvgToPng(svgUrl, baseFilename, bgMode = "light", copyToClipboard = false) {
    if (!svgUrl) {
      toast("当前图表尚未生成 SVG");
      return;
    }
    try {
      const resp = await fetch(svgUrl);
      if (!resp.ok) throw new Error(`读取 SVG 失败 (${resp.status})`);
      const svgText = await resp.text();
      const parser = new DOMParser();
      const doc = parser.parseFromString(svgText, "image/svg+xml");
      const svgEl = doc.documentElement;

      let natW = parseFloat(svgEl.getAttribute("width") || "0");
      let natH = parseFloat(svgEl.getAttribute("height") || "0");
      const vb = (svgEl.getAttribute("viewBox") || "").trim().split(/[\s,]+/).map(Number);
      if ((!natW || !natH) && vb.length === 4 && vb[2] > 0 && vb[3] > 0) {
        natW = vb[2];
        natH = vb[3];
      }
      if (!natW || !natH) {
        natW = 1600;
        natH = 1000;
      }

      const maxDim = Math.max(natW, natH);
      const scale = maxDim < 1600 ? Math.min(2.5, 3200 / maxDim) : Math.min(1.25, 3800 / maxDim);
      const outW = Math.max(1, Math.round(natW * scale));
      const outH = Math.max(1, Math.round(natH * scale));

      const svgBlob = new Blob([svgText], { type: "image/svg+xml;charset=utf-8" });
      const blobUrl = URL.createObjectURL(svgBlob);
      const img = await new Promise((resolve, reject) => {
        const image = new Image();
        image.onload = () => resolve(image);
        image.onerror = () => reject(new Error("SVG 图像解码失败"));
        image.src = blobUrl;
      });
      URL.revokeObjectURL(blobUrl);

      const canvas = document.createElement("canvas");
      canvas.width = outW;
      canvas.height = outH;
      const ctx = canvas.getContext("2d");
      const svgBgMatch = svgText.slice(0, 800).match(/background:(#[0-9a-fA-F]{6})/);
      ctx.fillStyle = svgBgMatch
        ? svgBgMatch[1]
        : bgMode === "dark"
        ? "#0D1117"
        : bgMode === "ivory"
        ? "#FAF8F5"
        : "#FFFFFF";
      ctx.fillRect(0, 0, outW, outH);
      ctx.drawImage(img, 0, 0, outW, outH);

      const pngBlob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
      if (!pngBlob) throw new Error("PNG 编码失败");

      if (copyToClipboard && navigator.clipboard && window.ClipboardItem) {
        await navigator.clipboard.write([new ClipboardItem({ "image/png": pngBlob })]);
        toast(`已复制高清 PNG (${outW}×${outH})`);
      } else {
        const dlUrl = URL.createObjectURL(pngBlob);
        const a = document.createElement("a");
        a.href = dlUrl;
        a.download = `${baseFilename}.png`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(dlUrl), 1500);
        toast(`已导出高清 PNG (${outW}×${outH})`);
      }
    } catch (e) {
      toast(`PNG 导出失败: ${e.message}`);
    }
  }

  /* ==================== Pan/Zoom, Quick Look, Command Menu & Create ==================== */
  let pzAnimTimer = null;
  let qlAnimTimer = null;

  function setPanZoomSmooth(isQl, enabled) {
    if (isQl) {
      const s = $("qlSurface");
      if (!s) return;
      clearTimeout(qlAnimTimer);
      if (enabled) {
        s.classList.add("pz-animating");
        qlAnimTimer = setTimeout(() => s.classList.remove("pz-animating"), 220);
      } else {
        s.classList.remove("pz-animating");
      }
    } else {
      const p1 = $("pzPrimary");
      const p2 = $("pzSecondary");
      clearTimeout(pzAnimTimer);
      if (enabled) {
        p1?.classList.add("pz-animating");
        p2?.classList.add("pz-animating");
        pzAnimTimer = setTimeout(() => {
          p1?.classList.remove("pz-animating");
          p2?.classList.remove("pz-animating");
        }, 220);
      } else {
        p1?.classList.remove("pz-animating");
        p2?.classList.remove("pz-animating");
      }
    }
  }

  function setVectorImgSrc(img, url) {
    if (!img) return;
    const nextUrl = url || "";
    if (img.getAttribute("src") === nextUrl) return;
    img.dataset.loadedSrc = "";
    img.classList.remove("vector-sized");
    img.style.width = "";
    img.style.height = "";
    img.style.left = "";
    img.style.top = "";
    img.style.transform = "";
    img.src = nextUrl;
    if (img.complete && img.naturalWidth > 0) {
      img.dataset.loadedSrc = nextUrl;
    }
  }

  function layoutVectorImg(surface, img, zoom, panX, panY) {
    if (!surface || !img || img.classList.contains("hidden")) return;
    const curSrc = img.getAttribute("src") || "";
    const isReady = img.complete && img.naturalWidth > 0 && img.naturalHeight > 0 && (!curSrc || img.dataset.loadedSrc === curSrc);
    const sw = surface.clientWidth;
    const sh = surface.clientHeight;
    if (!isReady || !sw || !sh) {
      img.classList.remove("vector-sized");
      img.style.width = "";
      img.style.height = "";
      img.style.left = "";
      img.style.top = "";
      img.style.transform = "";
      return;
    }
    const nw = img.naturalWidth;
    const nh = img.naturalHeight;
    const fitScale = Math.min(1, (sw * 0.94) / nw, (sh * 0.94) / nh);
    const w = Math.max(1, Math.round(nw * fitScale * zoom));
    const h = Math.max(1, Math.round(nh * fitScale * zoom));
    const left = Math.round((sw - w) / 2 + panX);
    const top = Math.round((sh - h) / 2 + panY);

    img.classList.add("vector-sized");
    img.style.width = `${w}px`;
    img.style.height = `${h}px`;
    img.style.left = `${left}px`;
    img.style.top = `${top}px`;
    img.style.transform = "none";
  }

  function resetZoom(animate = false) {
    if (animate) setPanZoomSmooth(false, true);
    state.zoom = 1;
    state.panX = 0;
    state.panY = 0;
    applyZoomTransform();
  }

  function applyZoomTransform() {
    $("stZoomPct").textContent = `${Math.round(state.zoom * 100)}%`;
    layoutVectorImg($("pzPrimary"), $("imgBoardPrimary"), state.zoom, state.panX, state.panY);
    layoutVectorImg($("pzSecondary"), $("imgBoardSecondary"), state.zoom, state.panX, state.panY);
  }

  function bindPanZoom(el, isQl = false) {
    if (!el) return;
    let drag = false;
    let sx = 0;
    let sy = 0;
    const pointers = new Map();
    let pinchStartDist = 0;
    let pinchStartZoom = 1;

    const getCurState = () =>
      isQl
        ? { z: state.qlZoom, x: state.qlPanX, y: state.qlPanY }
        : { z: state.zoom, x: state.panX, y: state.panY };

    const setCurState = (z, x, y) => {
      if (isQl) {
        state.qlZoom = z;
        state.qlPanX = x;
        state.qlPanY = y;
        applyQlTransform();
      } else {
        state.zoom = z;
        state.panX = x;
        state.panY = y;
        applyZoomTransform();
      }
    };

    el.addEventListener(
      "wheel",
      (e) => {
        e.preventDefault();
        if (isQl) $("qlPanHint")?.classList.add("faded");
        setPanZoomSmooth(isQl, false);
        const cur = getCurState();
        if (!e.ctrlKey && !e.metaKey && (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY))) {
          const dx = e.shiftKey && e.deltaX === 0 ? -e.deltaY : -e.deltaX;
          const dy = e.shiftKey && e.deltaX === 0 ? 0 : -e.deltaY;
          setCurState(cur.z, cur.x + dx, cur.y + dy);
          return;
        }
        const rect = el.getBoundingClientRect();
        const cx = e.clientX - (rect.left + rect.width / 2);
        const cy = e.clientY - (rect.top + rect.height / 2);
        const factor = e.deltaY < 0 ? 1.13 : 1 / 1.13;
        const nextZ = Math.min(6, Math.max(0.35, +(cur.z * factor).toFixed(3)));
        const ratio = nextZ / (cur.z || 1);
        setCurState(nextZ, cx - (cx - cur.x) * ratio, cy - (cy - cur.y) * ratio);
      },
      { passive: false }
    );
    el.addEventListener("dblclick", (e) => {
      if (e.target.closest("button")) return;
      if (isQl) {
        setPanZoomSmooth(true, true);
        setCurState(1, 0, 0);
      } else {
        resetZoom(true);
      }
    });
    el.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || e.target.closest("button")) return;
      setPanZoomSmooth(isQl, false);
      pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      el.classList.add("dragging");
      try {
        el.setPointerCapture(e.pointerId);
      } catch (_) {}

      const cur = getCurState();
      if (pointers.size === 2) {
        drag = false;
        const pts = Array.from(pointers.values());
        pinchStartDist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1;
        pinchStartZoom = cur.z;
      } else if (pointers.size === 1) {
        drag = true;
        sx = e.clientX - cur.x;
        sy = e.clientY - cur.y;
      }
    });
    el.addEventListener("pointermove", (e) => {
      if (!pointers.has(e.pointerId)) return;
      pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });

      if (pointers.size === 2) {
        const pts = Array.from(pointers.values());
        const dist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1;
        const rect = el.getBoundingClientRect();
        const midX = (pts[0].x + pts[1].x) / 2 - (rect.left + rect.width / 2);
        const midY = (pts[0].y + pts[1].y) / 2 - (rect.top + rect.height / 2);
        const nextZ = Math.min(6, Math.max(0.35, +(pinchStartZoom * (dist / pinchStartDist)).toFixed(3)));
        const cur = getCurState();
        const ratio = nextZ / (cur.z || 1);
        setCurState(nextZ, midX - (midX - cur.x) * ratio, midY - (midY - cur.y) * ratio);
        return;
      }

      if (!drag) return;
      const cur = getCurState();
      setCurState(cur.z, e.clientX - sx, e.clientY - sy);
    });
    const endDrag = (e) => {
      pointers.delete(e.pointerId);
      if (pointers.size === 0) {
        drag = false;
        el.classList.remove("dragging");
      } else if (pointers.size === 1) {
        const rem = Array.from(pointers.values())[0];
        const cur = getCurState();
        drag = true;
        sx = rem.x - cur.x;
        sy = rem.y - cur.y;
      }
    };
    el.addEventListener("pointerup", endDrag);
    el.addEventListener("pointercancel", endDrag);
  }

  function syncQuickLookAsset(uid, preferredDark = null) {
    const it = getItem(uid);
    if (!it) return;
    const vis = getPreviewVisual(it, true);
    state.qlUid = uid;
    state.qlZoom = 1;
    state.qlPanX = 0;
    state.qlPanY = 0;
    state.qlDark = preferredDark !== null ? preferredDark : vis.isDark;

    $("qlTitle").textContent = shortTitle(it.title);
    $("qlMeta").textContent = `${modalityLabel(it.modality)} · ${it.id} · ${it.size}`;
    $("qlOpenCompare")?.classList.toggle("hidden", !it.supports_dual_theme);

    const pool = getFilteredItems();
    const list = pool.length > 0 ? pool : state.items;
    const idx = list.findIndex((x) => x.uid === uid);
    if ($("qlIndexText") && list.length > 0) {
      $("qlIndexText").textContent = `${String((idx >= 0 ? idx : 0) + 1).padStart(2, "0")}/${String(list.length).padStart(2, "0")}`;
    }
    if ($("qlProvenance")) {
      const src = it.metadata?.source ? ` · ${it.metadata.source}` : "";
      $("qlProvenance").textContent = `${it.source_rel_path} → ${it.svg_rel_path}${src}`;
    }

    updateQuickLookVisual();
    applyQlTransform();
  }

  function updateQuickLookVisual() {
    const it = getItem(state.qlUid);
    if (!it) return;
    let imgUrl = it.svg_url || "";
    if (it.has_dual_themes && it.dual_svg_urls) {
      imgUrl = state.qlDark
        ? it.dual_svg_urls.tech_slate || imgUrl
        : it.dual_svg_urls.nord_light || imgUrl;
    }
    setVectorImgSrc($("qlImg"), imgUrl);
    applyQlTransform();
    if ($("qlDownloadSvg") && imgUrl) {
      $("qlDownloadSvg").href = imgUrl.split("?")[0];
      $("qlDownloadSvg").setAttribute(
        "download",
        `${it.id}${it.has_dual_themes ? (state.qlDark ? ".tech_slate" : ".nord_light") : ""}.svg`
      );
    }
    if ($("qlFlipBg")) {
      $("qlFlipBg").classList.toggle("hidden", !it.has_dual_themes);
      $("qlFlipBg").textContent = state.qlDark ? "岩板黑 ⇄" : "极地白 ⇄";
    }
    const s = $("qlSurface");
    s.classList.toggle("dark", state.qlDark);
    s.classList.toggle("ivory", !state.qlDark && it.theme === "classic_ivory");
  }

  function openQuickLook(uid, dark = null) {
    if (!getItem(uid)) return;
    $("qlPanHint")?.classList.remove("faded");
    syncQuickLookAsset(uid, dark);
    openDialog("qlModal", $("qlClose"));
    requestAnimationFrame(() => applyQlTransform());
  }

  function stepQuickLook(delta) {
    const pool = getFilteredItems();
    const list = pool.length > 0 ? pool : state.items;
    if (!list.length) return;
    const curIdx = Math.max(0, list.findIndex((x) => x.uid === state.qlUid));
    const next = list[(curIdx + delta + list.length) % list.length];
    syncQuickLookAsset(next.uid, null);
  }

  function applyQlTransform() {
    $("qlZoomText").textContent = `${Math.round(state.qlZoom * 100)}%`;
    layoutVectorImg($("qlSurface"), $("qlImg"), state.qlZoom, state.qlPanX, state.qlPanY);
  }

  /* ==================== Command Menu ==================== */
  function openCmd() {
    $("cmdInput").value = "";
    state.cmdIdx = 0;
    renderCmdList("");
    openDialog("cmdModal", $("cmdInput"));
  }

  function renderCmdList(query) {
    const q = query.trim().toLowerCase();
    const ops = [
      { title: "执行批量构建", sub: "构建管线", jvmOnly: true, fn: runBatch },
      {
        title: "双主题分屏对比当前模型",
        sub: "浅色 / 深色",
        fn: () =>
          openCompare(
            state.activeUid && getItem(state.activeUid)?.supports_dual_theme ? state.activeUid : state.pinnedUid
          ),
      },
      {
        title: "重新生成当前模型双主题图版",
        sub: "同步渲染",
        jvmOnly: true,
        fn: () => triggerDualRender(state.activeUid || state.pinnedUid),
      },
      { title: "新建结构化知识模型", sub: "YAML 模板", jvmOnly: true, fn: openCreateModal },
      { title: "克隆当前知识模型为独立副本", sub: "复制模型", jvmOnly: true, fn: cloneActiveModel },
      {
        title: "导出当前图表高清 PNG 图片",
        sub: "图片下载",
        fn: () => {
          const it = getItem(state.activeUid || state.selectedLibUid || state.pinnedUid);
          if (!it) return;
          const vis = getPreviewVisual(it, true);
          exportSvgToPng(vis.url || it.svg_url, it.id, vis.isDark ? "dark" : vis.isIvory ? "ivory" : "light", false);
        },
      },
      {
        title: "切换工作区：图库 / 编辑台",
        sub: "视图切换",
        fn: () => switchMode(state.mode === "studio" ? "library" : "studio"),
      },
      {
        title: `切换全局外观（当前为${state.appearance === "dark" ? "深色" : "浅色"}）`,
        sub: "外观主题",
        fn: () => setAppearance(state.appearance === "dark" ? "light" : "dark"),
      },
      { title: "打包下载全部 SVG 矢量包 (.zip)", sub: "导出归档", fn: exportZip },
    ].filter(
      (o) =>
        (!state.isStaticHost || !o.jvmOnly) &&
        (!q || o.title.toLowerCase().includes(q) || o.sub.toLowerCase().includes(q))
    );

    const assets = state.items
      .filter(
        (it) =>
          !q ||
          it.id.toLowerCase().includes(q) ||
          it.title.toLowerCase().includes(q) ||
          it.modality.toLowerCase().includes(q) ||
          modalityLabel(it.modality).toLowerCase().includes(q) ||
          it.category_label.toLowerCase().includes(q)
      )
      .map((it) => ({
        title: shortTitle(it.title),
        sub: `${it.category_label} · ${modalityLabel(it.modality)}`,
        fn: () => switchMode("studio", it.uid),
      }));

    state.cmdActions = [...ops, ...assets];
    if (state.cmdIdx >= state.cmdActions.length) state.cmdIdx = 0;

    const list = $("cmdList");
    list.innerHTML = "";
    let idx = 0;
    if (ops.length) {
      const g = document.createElement("div");
      g.className = "cmd-group-title";
      g.textContent = `常用操作 (${ops.length})`;
      list.appendChild(g);
      ops.forEach((op) => list.appendChild(makeCmdRow(op, idx++)));
    }
    if (assets.length) {
      const g = document.createElement("div");
      g.className = "cmd-group-title";
      g.textContent = `图表 (${assets.length}/${state.items.length})`;
      list.appendChild(g);
      assets.forEach((a) => list.appendChild(makeCmdRow(a, idx++)));
    }
    if (!ops.length && !assets.length) {
      const empty = document.createElement("div");
      empty.style.padding = "20px 10px";
      empty.style.textAlign = "center";
      empty.style.color = "var(--fg-muted)";
      empty.textContent = "未找到匹配的指令或图表";
      list.appendChild(empty);
    } else {
      list.querySelector(".cmd-item.active")?.scrollIntoView({ block: "nearest" });
    }
  }

  function makeCmdRow(act, idx) {
    const isAct = idx === state.cmdIdx;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "cmd-item" + (isAct ? " active" : "");
    btn.setAttribute("role", "option");
    btn.setAttribute("aria-selected", String(isAct));
    btn.innerHTML = `<span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(act.title)}</span><span class="cmd-item-sub">${escapeHtml(act.sub)}</span>`;
    btn.addEventListener("click", () => {
      closeDialog("cmdModal");
      act.fn();
    });
    return btn;
  }

  /* ==================== Create Model Modal ==================== */
  function setCreateError(msg, isOk = false) {
    const box = $("createErrorBox");
    if (!box) return;
    if (!msg) {
      box.classList.add("hidden");
      box.textContent = "";
      return;
    }
    box.classList.remove("hidden");
    box.style.borderColor = isOk ? "var(--status-ok-border)" : "var(--status-err-border)";
    box.style.background = isOk ? "var(--status-ok-bg)" : "var(--status-err-bg)";
    box.style.color = isOk ? "var(--fg-primary)" : "var(--status-err-fg)";
    box.textContent = msg;
  }

  function openCreateModal() {
    populateStarterTemplates();
    $("newSlug").value = "";
    $("newTitle").value = "";
    applyNewTypeTemplate();
    setCreateError("");
    openDialog("createModal", $("newSlug"));
  }

  function populateStarterTemplates() {
    const sel = $("newType");
    const prevVal = sel.value;
    const entries = Object.entries(state.starterTemplates);
    if (!entries.length) return;
    if (sel.options.length === entries.length) return;
    sel.innerHTML = "";
    entries.forEach(([k, v]) => {
      const o = document.createElement("option");
      o.value = k;
      o.textContent = v.label;
      sel.appendChild(o);
    });
    if (prevVal && state.starterTemplates[prevVal]) sel.value = prevVal;
    applyNewTypeTemplate();
  }

  function extractYamlHeaderMeta(yamlText) {
    const idMatch = String(yamlText || "").match(/^id:\s*(.+)$/m);
    const titleMatch = String(yamlText || "").match(/^title:\s*(.+)$/m);
    const themeMatch = String(yamlText || "").match(/^theme:\s*(.+)$/m);
    return {
      id: idMatch ? idMatch[1].trim().replace(/^["']|["']$/g, "") : "",
      title: titleMatch ? titleMatch[1].trim().replace(/^["']|["']$/g, "") : "",
      theme: themeMatch ? themeMatch[1].trim().replace(/^["']|["']$/g, "") : "",
    };
  }

  function applyNewTypeTemplate() {
    const tpl = state.starterTemplates[$("newType").value || "component"];
    if (!tpl) return;
    const tplMeta = extractYamlHeaderMeta(tpl.yaml);
    if (tplMeta.theme && !$("newSlug").value.trim() && !$("newTitle").value.trim()) {
      $("newTheme").value = tplMeta.theme;
    }
    if (tplMeta.id) {
      $("newSlug").placeholder = tplMeta.id.replace(/^km_/, "");
    }
    if (tplMeta.title) {
      $("newTitle").placeholder = shortTitle(tplMeta.title);
    }
    $("newYaml").value = tpl.yaml;
    patchNewYamlHeaderFields();
  }

  function patchNewYamlHeaderFields() {
    const tpl = state.starterTemplates[$("newType").value || "component"];
    const tplMeta = tpl ? extractYamlHeaderMeta(tpl.yaml) : { id: "km_custom_model", title: "新建模型" };
    let y = $("newYaml").value || (tpl ? tpl.yaml : "");
    const slug = $("newSlug").value.trim();
    const title = $("newTitle").value.trim();
    const th = $("newTheme").value;

    const targetId = slug ? (slug.startsWith("km_") ? slug : `km_${slug}`) : tplMeta.id || "km_custom_model";
    if (/^id:\s*.+$/m.test(y)) {
      y = y.replace(/^id:\s*.+$/m, () => `id: ${targetId}`);
    }
    if (title) {
      if (/^title:\s*.+$/m.test(y)) {
        y = y.replace(/^title:\s*.+$/m, () => `title: ${title}`);
      }
      $("newTitle").dataset.hadInput = "1";
    } else if (tplMeta.title && /^title:\s*.+$/m.test(y) && $("newTitle").dataset.hadInput === "1") {
      y = y.replace(/^title:\s*.+$/m, () => `title: ${tplMeta.title}`);
      delete $("newTitle").dataset.hadInput;
    }
    if (th && /^theme:\s*.+$/m.test(y)) {
      y = y.replace(/^theme:\s*.+$/m, () => `theme: ${th}`);
    }
    $("newYaml").value = y;
    setCreateError("");
  }

  let createValidateAbortCtrl = null;

  async function validateCreateYaml() {
    if (state.isStaticHost) {
      setCreateError("当前为 GitHub Pages 静态在线版，新建与 JVM 实时预检需在本地运行 python app.py", false);
      return { valid: false };
    }
    if (createValidateAbortCtrl) createValidateAbortCtrl.abort();
    const ctrl = new AbortController();
    createValidateAbortCtrl = ctrl;
    setCreateError("正在预检 YAML 与 PlantUML 语法...", true);
    let resp;
    try {
      resp = await fetch("/api/validate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ content: $("newYaml").value, kind: "yaml" }),
        signal: ctrl.signal,
      });
    } catch (err) {
      if (err && err.name === "AbortError") return { aborted: true };
      throw err;
    }
    const res = await resp.json();
    if (res.valid) {
      setCreateError(`✓ ${res.message} (${res.elapsed_ms}ms)`, true);
    } else {
      setCreateError(`✗ ${res.message}`, false);
    }
    return res;
  }

  async function createModel() {
    if (state.isStaticHost) {
      setCreateError("当前为 GitHub Pages 静态在线版，创建模型并渲染 SVG 需在本地运行 python app.py", false);
      return;
    }
    const yamlMeta = extractYamlHeaderMeta($("newYaml").value);
    const rawSlugInput = $("newSlug").value.trim();
    const slug =
      rawSlugInput ||
      (yamlMeta.id && !yamlMeta.id.startsWith("km_custom_")
        ? yamlMeta.id
        : `custom_${Date.now().toString().slice(-4)}`);
    const title = $("newTitle").value.trim();
    const btn = $("btnSubmitCreate");
    btn.disabled = true;
    btn.textContent = "创建中...";
    setCreateError("");
    try {
      const resp = await fetch("/api/models/create", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          slug,
          title,
          diagram_type: $("newType").value,
          theme: $("newTheme").value,
          yaml_content: $("newYaml").value,
          dual_theme: $("newDualChk").checked,
        }),
      });
      const res = await resp.json();
      if (!resp.ok || !res.ok) {
        throw new Error(res.detail || res.error || "创建失败");
      }
      closeDialog("createModal");
      const uid = `models:${res.id}`;
      state.activeUid = uid;
      applyCatalog(res.catalog, true);
      switchMode("studio", uid);
      toast(`已创建 ${res.id}.svg`);
    } catch (e) {
      setCreateError(`✗ 创建未通过：${e.message}`, false);
    } finally {
      btn.disabled = false;
      btn.textContent = "创建并渲染";
    }
  }

  /* ==================== Event Bindings ==================== */
  function init() {
    const isMac = /Mac|iPod|iPhone|iPad/i.test(navigator.platform || navigator.userAgent || "");
    if ($("cmdKeycap")) $("cmdKeycap").textContent = isMac ? "⌘K" : "Ctrl K";

    loadDraftsFromStorage();
    setAppearance(state.appearance);
    bindCurtainEvents();
    bindSplitResizer();
    bindPanZoom($("pzPrimary"), false);
    bindPanZoom($("pzSecondary"), false);
    bindPanZoom($("qlSurface"), true);

    [$("imgBoardPrimary"), $("imgBoardSecondary")].forEach((imgEl) => {
      imgEl?.addEventListener("load", () => {
        imgEl.dataset.loadedSrc = imgEl.getAttribute("src") || "";
        imgEl.classList.remove("hidden");
        if (imgEl.id === "imgBoardPrimary") $("errBoardPrimary")?.classList.add("hidden");
        applyZoomTransform();
      });
      imgEl?.addEventListener("error", () => {
        if (imgEl.getAttribute("src")) {
          imgEl.classList.add("hidden");
          if (imgEl.id === "imgBoardPrimary") $("errBoardPrimary")?.classList.remove("hidden");
        }
      });
    });
    $("qlImg")?.addEventListener("load", () => {
      const qlImg = $("qlImg");
      if (qlImg) qlImg.dataset.loadedSrc = qlImg.getAttribute("src") || "";
      applyQlTransform();
    });
    if (typeof ResizeObserver !== "undefined") {
      const roStudio = new ResizeObserver(() => {
        if (state.mode === "studio") applyZoomTransform();
      });
      if ($("pzPrimary")) roStudio.observe($("pzPrimary"));
      if ($("pzSecondary")) roStudio.observe($("pzSecondary"));

      const roQl = new ResizeObserver(() => {
        if ($("qlModal")?.classList.contains("open")) applyQlTransform();
      });
      if ($("qlSurface")) roQl.observe($("qlSurface"));
    }

    $("libResultsPane")?.addEventListener(
      "scroll",
      (e) => {
        if (state.mode === "library") {
          state.libraryScrollTop = e.target.scrollTop || 0;
        }
      },
      { passive: true }
    );

    $("brandHomeBtn").addEventListener("click", () => switchMode("library"));
    $("navModeLibrary").addEventListener("click", () => switchMode("library"));
    $("navViewStudio").addEventListener("click", () => switchMode("studio"));

    $("optLayoutGrid").addEventListener("click", () => setLibraryLayout("grid"));
    $("optLayoutTable").addEventListener("click", () => setLibraryLayout("table"));
    $("btnClearFilters").addEventListener("click", clearFilters);
    $("btnQuickResetFacets")?.addEventListener("click", clearFilters);

    $("modalitySelect")?.addEventListener("change", (e) => {
      state.activeModality = e.target.value || "all";
      renderOverviewList();
      updateBreadcrumbs();
    });
    $("fltDualOnly")?.addEventListener("click", () => {
      state.filterDualOnly = !state.filterDualOnly;
      renderOverviewList();
      updateBreadcrumbs();
    });
    $("fltDraftOnly")?.addEventListener("click", () => {
      state.filterDraftOnly = !state.filterDraftOnly;
      renderOverviewList();
      updateBreadcrumbs();
    });
    $("sortSelect")?.addEventListener("change", (e) => {
      state.sortBy = e.target.value || "default";
      renderOverviewList();
      updateBreadcrumbs();
    });

    // Studio Switcher Popover
    const switcherWrap = $("studioSwitcherWrap");
    $("btnStudioSwitcher")?.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = !$("studioSwitcherPopover").classList.contains("open");
      setStudioSwitcherOpen(open);
    });

    // Lightbox More Menu
    const qlMoreWrap = $("qlMoreWrap");
    $("btnQlMore")?.addEventListener("click", (e) => {
      e.stopPropagation();
      setQlMoreOpen(!$("qlMoreMenu").classList.contains("open"));
    });

    // Build Popover
    const buildWrap = document.querySelector(".build-wrap");
    const setBuildPanel = (open, restoreFocus = false) => {
      const wasOpen = $("buildPanel").classList.contains("open");
      $("buildPanel").classList.toggle("open", open);
      $("btnOpenBuild").setAttribute("aria-expanded", String(open));
      if (!open && wasOpen && restoreFocus) {
        try {
          $("btnOpenBuild").focus({ preventScroll: true });
        } catch (_) {
          $("btnOpenBuild").focus();
        }
      }
    };
    $("btnOpenBuild").addEventListener("click", (e) => {
      e.stopPropagation();
      closeTransientMenus();
      setBuildPanel(!$("buildPanel").classList.contains("open"));
    });
    document.addEventListener("click", (e) => {
      const path = e.composedPath();
      if ($("buildPanel").classList.contains("open") && buildWrap && !path.includes(buildWrap)) {
        setBuildPanel(false);
      }
      if ($("studioSwitcherPopover")?.classList.contains("open") && switcherWrap && !path.includes(switcherWrap)) {
        setStudioSwitcherOpen(false);
      }
      if ($("qlMoreMenu")?.classList.contains("open") && qlMoreWrap && !path.includes(qlMoreWrap)) {
        setQlMoreOpen(false);
      }
    });
    buildWrap?.addEventListener("focusout", (e) => {
      const nextTarget = e.relatedTarget;
      if ($("buildPanel").classList.contains("open") && nextTarget && buildWrap && !buildWrap.contains(nextTarget)) {
        setBuildPanel(false);
      }
    });
    state.closeBuildPanel = (restoreFocus = false) => setBuildPanel(false, restoreFocus);

    $("btnStudioBack").addEventListener("click", () => switchMode("library"));
    $("btnStudioPrev")?.addEventListener("click", () => stepStudioAsset(-1));
    $("btnStudioNext")?.addEventListener("click", () => stepStudioAsset(1));
    $("btnStudioClone")?.addEventListener("click", cloneActiveModel);
    $("btnStudioDelete")?.addEventListener("click", deleteActiveModel);
    $("studioThemeSelect")?.addEventListener("change", async (e) => {
      if (state.isStaticHost) {
        const curIt = getItem(state.activeUid);
        if (curIt && curIt.theme) e.target.value = curIt.theme;
        guardStaticHost("主题实时重编译");
        return;
      }
      const nextTheme = e.target.value;
      if (state.loadedSourceUid !== state.activeUid && state.activeSourcePromise) {
        await state.activeSourcePromise;
      }
      const it = getItem(state.activeUid);
      if (!it || it.category !== "models" || !nextTheme) return;
      if (state.editTarget !== "yaml") {
        snapshotCurrentDraft();
        if (state.diffOpen) setDiffOpen(false);
        state.editTarget = "yaml";
        syncEditorTabState();
      }
      const taEl = $("codeRawTextarea");
      let yamlText = taEl.value || state.activeSource.yaml_content || "";
      if (/^theme:\s*.+$/m.test(yamlText)) {
        yamlText = yamlText.replace(/^theme:\s*.+$/m, `theme: ${nextTheme}`);
      } else {
        yamlText = yamlText.replace(/^(diagram_type:\s*.+)$/m, `$1\ntheme: ${nextTheme}`);
      }
      taEl.value = yamlText;
      state.activeSource.yaml_content = yamlText;
      delete state.plateThemeOverrides[it.uid];
      syncEditorOverlay();
      await saveAndRender();
    });

    $("studioLayoutSelect")?.addEventListener("change", async (e) => {
      if (state.isStaticHost) {
        const curIt = getItem(state.activeUid);
        e.target.value = (curIt && curIt.layout_preset) || "auto";
        guardStaticHost("排版重编译");
        return;
      }
      const nextPreset = e.target.value || "auto";
      const it = getItem(state.activeUid);
      if (!it || it.category !== "models") return;
      if (state.editTarget !== "yaml") {
        snapshotCurrentDraft();
        if (state.diffOpen) setDiffOpen(false);
        state.editTarget = "yaml";
        syncEditorTabState();
      }
      const taEl = $("codeRawTextarea");
      const curYaml = taEl.value || state.activeSource.yaml_content || "";
      try {
        const res = await fetch("/api/optimize-layout", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ content: curYaml, kind: "yaml", preset: nextPreset }),
        });
        const data = await res.json();
        if (data.ok && data.optimized) {
          taEl.value = data.optimized;
          state.activeSource.yaml_content = data.optimized;
          it.layout_preset = nextPreset;
          syncEditorOverlay();
          await saveAndRender();
        }
      } catch (err) {
        toast(`排版策略切换失败: ${err.message}`);
      }
    });

    window.addEventListener("hashchange", () => {
      if (suppressHashEvent || !state.items.length) return;
      const route = parseRouteHash();
      if (!route) {
        state.activeCategory = "all";
        state.libraryLayout = "grid";
        renderCatTabs();
        if (state.mode !== "library") {
          switchMode("library", null, false);
        } else {
          syncLibraryLayoutUI();
          renderCompareWorkbench();
          renderOverviewList();
          updateBreadcrumbs();
        }
        return;
      }
      if (route.mode === "studio" && getItem(route.uid)) {
        if (state.mode !== "studio" || state.activeUid !== route.uid) {
          switchMode("studio", route.uid, false);
        }
      } else if (route.mode === "library") {
        if (CATEGORIES.some((c) => c.key === route.category)) {
          state.activeCategory = route.category;
        }
        state.libraryLayout = route.layout;
        renderCatTabs();
        if (state.mode !== "library") {
          switchMode("library", null, false);
        } else {
          syncLibraryLayoutUI();
          renderCompareWorkbench();
          renderOverviewList();
          updateBreadcrumbs();
        }
      }
    });

    $("btnCwClose").addEventListener("click", () => closeDialog("compareModal"));
    $("compareModal").addEventListener("click", (e) => e.target === $("compareModal") && closeDialog("compareModal"));
    $("cwPrev")?.addEventListener("click", () => stepCompare(-1));
    $("cwNext")?.addEventListener("click", () => stepCompare(1));

    $("btnToggleTheme").addEventListener("click", () => {
      setAppearance(state.appearance === "dark" ? "light" : "dark");
    });

    $("btnToggleTerminal").addEventListener("click", () => {
      const willOpen = $("terminalDrawer").classList.contains("hidden");
      $("terminalDrawer").classList.toggle("hidden");
      if (willOpen && $("buildPanel").classList.contains("open")) {
        setBuildPanel(false);
      }
    });
    $("btnCloseTerm").addEventListener("click", () => $("terminalDrawer").classList.add("hidden"));
    $("btnClearTerm").addEventListener("click", () => {
      $("termBody").innerHTML = "<div>[已清空]</div>";
    });

    $("btnToggleAllDirs").addEventListener("click", () => {
      state.selectedDirs = state.selectedDirs.size === DIR_KEYS.length ? new Set(["models"]) : new Set(DIR_KEYS);
      renderSidebarDirs();
    });

    $("swDualSync").addEventListener("click", () => {
      state.dualSync = !state.dualSync;
      $("swDualSync").classList.toggle("on", state.dualSync);
      $("swDualSync").setAttribute("aria-checked", String(state.dualSync));
    });
    $("swBuildCache")?.addEventListener("click", () => {
      state.useBuildCache = !state.useBuildCache;
      $("swBuildCache").classList.toggle("on", state.useBuildCache);
      $("swBuildCache").setAttribute("aria-checked", String(state.useBuildCache));
    });

    $("btnRunBatch").addEventListener("click", () => {
      if (state.closeBuildPanel) state.closeBuildPanel();
      runBatch();
    });
    $("btnExportZip").addEventListener("click", exportZip);
    $("btnStaticExportZip")?.addEventListener("click", exportZip);
    $("btnStaticCopySource")?.addEventListener("click", async () => {
      await navigator.clipboard.writeText($("codeRawTextarea")?.value || "");
      toast("已复制当前源码");
    });

    $("searchInput").addEventListener("input", (e) => {
      state.searchQuery = e.target.value;
      syncSearchClearButton();
      renderCompareWorkbench();
      renderOverviewList();
      updateBreadcrumbs();
    });
    $("searchInput").addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        stepLibrarySelection(1);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        stepLibrarySelection(-1);
      } else if (e.key === "Enter") {
        const list = getFilteredItems();
        const targetIt = (list.some((x) => x.uid === state.selectedLibUid) && getItem(state.selectedLibUid)) || list[0];
        if (!targetIt) return;
        e.preventDefault();
        if (e.ctrlKey || e.metaKey) {
          switchMode("studio", targetIt.uid);
        } else {
          openQuickLook(targetIt.uid, getPreviewVisual(targetIt, true).isDark);
        }
      } else if (e.key === "Escape") {
        if (state.searchQuery) {
          e.preventDefault();
          e.stopPropagation();
          state.searchQuery = "";
          $("searchInput").value = "";
          syncSearchClearButton();
          renderCompareWorkbench();
          renderOverviewList();
          updateBreadcrumbs();
        } else {
          $("searchInput").blur();
        }
      }
    });
    $("btnClearSearch")?.addEventListener("click", () => {
      state.searchQuery = "";
      $("searchInput").value = "";
      syncSearchClearButton();
      renderCompareWorkbench();
      renderOverviewList();
      updateBreadcrumbs();
      $("searchInput").focus();
    });

    $("btnCwDualRender").addEventListener("click", () => triggerDualRender(state.pinnedUid));
    $("btnCwQuickLook").addEventListener("click", () => {
      closeDialog("compareModal");
      openQuickLook(state.pinnedUid);
    });
    $("btnCwEdit").addEventListener("click", () => {
      closeDialog("compareModal");
      switchMode("studio", state.pinnedUid);
    });

    // Studio Editor & Tabs
    const ta = $("codeRawTextarea");
    $("tabYaml").addEventListener("click", () => {
      snapshotCurrentDraft();
      if (state.diffOpen) setDiffOpen(false);
      state.editTarget = "yaml";
      syncEditorTabState();
    });
    $("tabPuml").addEventListener("click", () => {
      snapshotCurrentDraft();
      if (state.diffOpen) setDiffOpen(false);
      state.editTarget = "puml";
      syncEditorTabState();
    });
    $("btnSwitchToYaml")?.addEventListener("click", () => {
      snapshotCurrentDraft();
      if (state.diffOpen) setDiffOpen(false);
      state.editTarget = "yaml";
      syncEditorTabState();
    });

    ta.addEventListener("input", () => {
      if (state.errorLoc && state.errorLoc.target === state.editTarget) {
        state.errorLoc = null;
      }
      snapshotCurrentDraft();
      syncEditorOverlay();
      syncStudioFilmstripBadges();
      updateBreadcrumbs();
      if (state.autoValidate && !ta.readOnly && !state.conflict) {
        clearTimeout(autoValidateTimer);
        autoValidateTimer = setTimeout(() => validateCode(true), 420);
      }
    });
    ta.addEventListener("scroll", () => {
      $("codeHighlightPre").scrollTop = ta.scrollTop;
      $("codeHighlightPre").scrollLeft = ta.scrollLeft;
      $("codeGutter").scrollTop = ta.scrollTop;
    });
    ta.addEventListener("click", syncEditorOverlay);
    ta.addEventListener("keyup", syncEditorOverlay);
    ta.addEventListener("focus", syncEditorOverlay);
    ta.addEventListener("blur", syncEditorOverlay);
    ta.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        saveAndRender();
      } else if (e.key === "Tab" && !ta.readOnly) {
        e.preventDefault();
        const s = ta.selectionStart;
        const end = ta.selectionEnd;
        ta.value = ta.value.substring(0, s) + "  " + ta.value.substring(end);
        ta.selectionStart = ta.selectionEnd = s + 2;
        snapshotCurrentDraft();
        syncEditorOverlay();
        syncStudioFilmstripBadges();
        updateBreadcrumbs();
      }
    });

    $("btnOptimizeLayout")?.addEventListener("click", async () => {
      if (guardStaticHost("智能排版注入")) return;
      if (ta.readOnly) {
        toast("当前只读视图不支持改写，请切换到可编辑源码标签");
        return;
      }
      const kind = state.editTarget === "yaml" ? "yaml" : "puml";
      const preset = $("studioLayoutSelect")?.value || "auto";
      try {
        const res = await fetch("/api/optimize-layout", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ content: ta.value, kind, preset }),
        });
        const data = await res.json();
        if (data.ok && data.changed) {
          ta.value = data.optimized;
          snapshotCurrentDraft();
          syncEditorOverlay();
          syncStudioFilmstripBadges();
          updateBreadcrumbs();
          toast("已注入智能正交排版指令（可按 Ctrl+S 渲染或点击「查看变更」对比）");
        } else {
          toast("当前源码已包含最优排版指令");
        }
      } catch (err) {
        toast(`智能排版失败: ${err.message}`);
      }
    });

    $("btnAutoValidate")?.addEventListener("click", () => {
      state.autoValidate = !state.autoValidate;
      $("btnAutoValidate").setAttribute("aria-pressed", String(state.autoValidate));
      toast(state.autoValidate ? "已开启实时语法预检" : "已切换为手动语法预检");
      if (state.autoValidate) validateCode(true);
    });
    $("btnCopyCode").addEventListener("click", async () => {
      await navigator.clipboard.writeText(ta.value);
      const copyBtn = $("btnCopyCode");
      if (copyBtn) {
        copyBtn.textContent = "已复制";
        clearTimeout(copyBtn._t);
        copyBtn._t = setTimeout(() => {
          copyBtn.textContent = "复制";
        }, 1200);
      }
      toast("已复制源码");
    });
    $("btnValidateCode").addEventListener("click", () => validateCode(false));
    $("btnToggleDiff").addEventListener("click", () => setDiffOpen(!state.diffOpen));
    $("btnCloseDiff").addEventListener("click", () => setDiffOpen(false));
    $("diffBody").addEventListener("click", (e) => {
      const b = e.target.closest(".diff-hunk-revert");
      if (b) revertHunk(parseInt(b.dataset.hunk, 10));
    });
    $("btnConflictTheirs").addEventListener("click", () => resolveConflict(true));
    $("btnConflictMine").addEventListener("click", () => resolveConflict(false));
    window.addEventListener("storage", (e) => {
      if (e.key === DRAFT_STORAGE_KEY || e.key === null) handleExternalDraftChange();
    });
    $("btnRevertCode").addEventListener("click", revertActiveDraft);
    $("btnSaveRender").addEventListener("click", saveAndRender);

    $("diagBar").addEventListener("click", (e) => {
      if (state.errorLoc && state.errorLoc.line) {
        e.stopPropagation();
        jumpToErrorLine();
      }
    });
    $("btnDiagJump").addEventListener("click", (e) => {
      e.stopPropagation();
      jumpToErrorLine();
    });
    $("codeGutter").addEventListener("click", (e) => {
      const lnEl = e.target.closest(".gutter-ln");
      if (lnEl && lnEl.dataset.ln) {
        jumpToLine(parseInt(lnEl.dataset.ln, 10), 1, state.editTarget);
      }
    });

    // Studio Canvas Controls
    $("stModeSingle").addEventListener("click", () => {
      state.studioBoardMode = "single";
      renderStudioBoards();
    });
    $("stModeDual").addEventListener("click", () => {
      if ($("stModeDual").disabled) return;
      state.studioBoardMode = "dual";
      renderStudioBoards();
    });
    $("stModeStack")?.addEventListener("click", () => {
      if ($("stModeStack").disabled) return;
      state.studioBoardMode = "stack";
      renderStudioBoards();
    });
    $("stOpenCompare")?.addEventListener("click", () => {
      openCompare(state.activeUid);
    });
    $("stZoomIn").addEventListener("click", () => {
      setPanZoomSmooth(false, true);
      state.zoom = Math.min(6, +(state.zoom + 0.25).toFixed(2));
      applyZoomTransform();
    });
    $("stZoomOut").addEventListener("click", () => {
      setPanZoomSmooth(false, true);
      state.zoom = Math.max(0.4, +(state.zoom - 0.25).toFixed(2));
      applyZoomTransform();
    });
    $("stZoomFit").addEventListener("click", () => resetZoom(true));
    $("stDualGen").addEventListener("click", () => triggerDualRender(state.activeUid));
    $("btnGenDualInline").addEventListener("click", () => triggerDualRender(state.activeUid));
    $("stExportPng")?.addEventListener("click", () => {
      const it = getItem(state.activeUid);
      if (!it) return;
      const vis = getPreviewVisual(it, true);
      const themeSuffix = it.has_dual_themes ? (vis.isDark ? ".tech_slate" : ".nord_light") : "";
      exportSvgToPng(
        vis.url || it.svg_url,
        `${it.id}${themeSuffix}`,
        vis.isDark ? "dark" : vis.isIvory ? "ivory" : "light",
        false
      );
    });
    $("stSingleFlipTheme")?.addEventListener("click", () => {
      const it = getItem(state.activeUid);
      if (!it || !it.has_dual_themes) return;
      const curVis = getPreviewVisual(it, true);
      state.plateThemeOverrides[it.uid] = curVis.isDark ? "light" : "dark";
      renderStudioBoards();
    });

    // Mobile Studio Switch
    $("mobTabCanvas").addEventListener("click", () => {
      $("paneStudio").setAttribute("data-mob-tab", "canvas");
      $("mobTabCanvas").classList.add("active");
      $("mobTabCanvas").setAttribute("aria-selected", "true");
      $("mobTabCode").classList.remove("active");
      $("mobTabCode").setAttribute("aria-selected", "false");
    });
    $("mobTabCode").addEventListener("click", () => {
      $("paneStudio").setAttribute("data-mob-tab", "code");
      $("mobTabCode").classList.add("active");
      $("mobTabCode").setAttribute("aria-selected", "true");
      $("mobTabCanvas").classList.remove("active");
      $("mobTabCanvas").setAttribute("aria-selected", "false");
    });

    // Quick Look Lightbox
    $("qlClose").addEventListener("click", () => closeDialog("qlModal"));
    $("qlModal").addEventListener("click", (e) => e.target === $("qlModal") && closeDialog("qlModal"));
    $("qlPrev")?.addEventListener("click", () => stepQuickLook(-1));
    $("qlNext")?.addEventListener("click", () => stepQuickLook(1));
    $("qlZoomIn").addEventListener("click", () => {
      setPanZoomSmooth(true, true);
      state.qlZoom = Math.min(6, +(state.qlZoom + 0.25).toFixed(2));
      applyQlTransform();
    });
    $("qlZoomOut").addEventListener("click", () => {
      setPanZoomSmooth(true, true);
      state.qlZoom = Math.max(0.4, +(state.qlZoom - 0.25).toFixed(2));
      applyQlTransform();
    });
    $("qlZoomReset").addEventListener("click", () => {
      setPanZoomSmooth(true, true);
      state.qlZoom = 1;
      state.qlPanX = 0;
      state.qlPanY = 0;
      applyQlTransform();
    });
    $("qlZoomReadable")?.addEventListener("click", () => {
      $("qlPanHint")?.classList.add("faded");
      setPanZoomSmooth(true, true);
      if (state.qlZoom >= 1.7) {
        state.qlZoom = 1;
        state.qlPanX = 0;
        state.qlPanY = 0;
      } else {
        state.qlZoom = 1.85;
        state.qlPanX = 0;
        const surf = $("qlSurface");
        const im = $("qlImg");
        if (surf && im && im.naturalWidth > 0 && im.naturalHeight > 0) {
          const sw = surf.clientWidth;
          const sh = surf.clientHeight;
          const fitScale = Math.min(1, (sw * 0.94) / im.naturalWidth, (sh * 0.94) / im.naturalHeight);
          const targetH = Math.round(im.naturalHeight * fitScale * 1.85);
          if (targetH > sh + 24) {
            state.qlPanY = Math.round((targetH - sh) / 2 - 20);
          } else {
            state.qlPanY = 0;
          }
        }
      }
      applyQlTransform();
    });
    $("qlFlipBg").addEventListener("click", () => {
      state.qlDark = !state.qlDark;
      updateQuickLookVisual();
    });
    $("qlOpenCompare")?.addEventListener("click", () => {
      const uid = state.qlUid;
      closeDialog("qlModal");
      openCompare(uid);
    });
    $("qlDownloadPng")?.addEventListener("click", () => {
      setQlMoreOpen(false);
      const it = getItem(state.qlUid);
      if (!it) return;
      const svgUrl = $("qlImg")?.getAttribute("src") || it.svg_url;
      const suffix = it.has_dual_themes ? (state.qlDark ? ".tech_slate" : ".nord_light") : "";
      exportSvgToPng(
        svgUrl,
        `${it.id}${suffix}`,
        state.qlDark ? "dark" : it.theme === "classic_ivory" ? "ivory" : "light",
        false
      );
    });
    $("qlCopyPng")?.addEventListener("click", () => {
      const it = getItem(state.qlUid);
      if (!it) return;
      const svgUrl = $("qlImg")?.getAttribute("src") || it.svg_url;
      const suffix = it.has_dual_themes ? (state.qlDark ? ".tech_slate" : ".nord_light") : "";
      exportSvgToPng(
        svgUrl,
        `${it.id}${suffix}`,
        state.qlDark ? "dark" : it.theme === "classic_ivory" ? "ivory" : "light",
        true
      );
    });
    $("qlCopySvg")?.addEventListener("click", () => {
      setQlMoreOpen(false);
      const it = getItem(state.qlUid);
      if (!it) return;
      const svgUrl = $("qlImg")?.getAttribute("src") || it.svg_url;
      copySvgMarkupToClipboard(svgUrl, it.id);
    });
    $("qlCopySource")?.addEventListener("click", () => {
      setQlMoreOpen(false);
      if (state.qlUid) copyAssetSourceToClipboard(state.qlUid);
    });
    $("qlEditStudio").addEventListener("click", () => {
      const uid = state.qlUid;
      closeDialog("qlModal");
      switchMode("studio", uid);
    });

    // Command Menu
    $("btnOpenCmd").addEventListener("click", openCmd);
    $("btnCmdClose")?.addEventListener("click", () => closeDialog("cmdModal"));
    $("cmdModal").addEventListener("click", (e) => e.target === $("cmdModal") && closeDialog("cmdModal"));
    $("cmdInput").addEventListener("input", (e) => {
      state.cmdIdx = 0;
      renderCmdList(e.target.value);
    });
    $("cmdInput").addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        state.cmdIdx = (state.cmdIdx + 1) % Math.max(1, state.cmdActions.length);
        renderCmdList(e.target.value);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        state.cmdIdx = (state.cmdIdx - 1 + state.cmdActions.length) % Math.max(1, state.cmdActions.length);
        renderCmdList(e.target.value);
      } else if (e.key === "Enter" && state.cmdActions[state.cmdIdx]) {
        e.preventDefault();
        const act = state.cmdActions[state.cmdIdx];
        closeDialog("cmdModal");
        act.fn();
      }
    });

    // Create Model
    $("btnOpenCreate").addEventListener("click", openCreateModal);
    $("btnCancelCreate").addEventListener("click", () => {
      if (createValidateAbortCtrl) createValidateAbortCtrl.abort();
      closeDialog("createModal");
    });
    $("createModal").addEventListener("click", (e) => e.target === $("createModal") && closeDialog("createModal"));
    $("newType").addEventListener("change", applyNewTypeTemplate);
    $("newTheme").addEventListener("change", patchNewYamlHeaderFields);
    $("newSlug").addEventListener("input", patchNewYamlHeaderFields);
    $("newTitle").addEventListener("input", patchNewYamlHeaderFields);
    $("newYaml").addEventListener("input", () => {
      const meta = extractYamlHeaderMeta($("newYaml").value);
      if (meta.theme && ["nord_light", "tech_slate", "classic_ivory"].includes(meta.theme)) {
        $("newTheme").value = meta.theme;
      }
      setCreateError("");
    });
    $("btnValidateCreate").addEventListener("click", validateCreateYaml);
    $("btnSubmitCreate").addEventListener("click", createModel);

    // Unsaved-Draft Browser Tab Close Guard
    window.addEventListener("beforeunload", (e) => {
      if (state.mode === "studio" && state.activeUid) snapshotCurrentDraft();
      if (Object.keys(state.drafts).length > 0) {
        e.preventDefault();
        e.returnValue = "";
      }
    });

    // Global Keyboard Shortcuts & Modal Focus Trap
    window.addEventListener("keydown", (e) => {
      const openModal = document.querySelector(".dialog-backdrop.open");
      if (openModal && e.key === "Tab") {
        const focusables = getFocusableIn(openModal);
        if (focusables.length > 0) {
          const first = focusables[0];
          const last = focusables[focusables.length - 1];
          if (!openModal.contains(document.activeElement)) {
            e.preventDefault();
            (e.shiftKey ? last : first).focus();
          } else if (e.shiftKey && document.activeElement === first) {
            e.preventDefault();
            last.focus();
          } else if (!e.shiftKey && document.activeElement === last) {
            e.preventDefault();
            first.focus();
          }
        }
        return;
      }

      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if ($("cmdModal").classList.contains("open")) closeDialog("cmdModal");
        else openCmd();
        return;
      }

      if (e.key === "Escape") {
        if ($("qlMoreMenu")?.classList.contains("open")) {
          e.preventDefault();
          setQlMoreOpen(false);
          $("btnQlMore")?.focus();
          return;
        }
        if ($("studioSwitcherPopover")?.classList.contains("open")) {
          e.preventDefault();
          setStudioSwitcherOpen(false, true);
          return;
        }
        const focusInBuild = Boolean(buildWrap && buildWrap.contains(document.activeElement));
        closeAllDialogs();
        if (state.closeBuildPanel) state.closeBuildPanel(focusInBuild);
        return;
      }

      if (openModal && openModal.id === "qlModal") {
        if (e.key === "ArrowLeft") {
          e.preventDefault();
          stepQuickLook(-1);
        } else if (e.key === "ArrowRight") {
          e.preventDefault();
          stepQuickLook(1);
        } else if (e.key === "ArrowUp" || e.key === "ArrowDown") {
          e.preventDefault();
          $("qlPanHint")?.classList.add("faded");
          setPanZoomSmooth(true, true);
          state.qlPanY += e.key === "ArrowUp" ? 96 : -96;
          applyQlTransform();
        } else if (e.key === "+" || e.key === "=") {
          e.preventDefault();
          $("qlPanHint")?.classList.add("faded");
          setPanZoomSmooth(true, true);
          state.qlZoom = Math.min(6, +(state.qlZoom + 0.25).toFixed(2));
          applyQlTransform();
        } else if (e.key === "-") {
          e.preventDefault();
          $("qlPanHint")?.classList.add("faded");
          setPanZoomSmooth(true, true);
          state.qlZoom = Math.max(0.4, +(state.qlZoom - 0.25).toFixed(2));
          applyQlTransform();
        } else if (e.key === "0") {
          e.preventDefault();
          setPanZoomSmooth(true, true);
          state.qlZoom = 1;
          state.qlPanX = 0;
          state.qlPanY = 0;
          applyQlTransform();
        }
        return;
      }
      if (openModal) return;

      if (state.mode === "studio" && e.altKey && (e.key === "ArrowLeft" || e.key === "ArrowRight")) {
        e.preventDefault();
        stepStudioAsset(e.key === "ArrowLeft" ? -1 : 1);
        return;
      }

      const tag = document.activeElement?.tagName || "";
      if (
        ["INPUT", "TEXTAREA", "SELECT"].includes(tag) ||
        document.activeElement?.id === "cwStage" ||
        document.activeElement?.id === "splitSash"
      ) {
        return;
      }

      if (e.key === "/" && state.mode === "library") {
        e.preventDefault();
        $("searchInput")?.focus();
        return;
      }

      if (state.mode === "library" && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
        e.preventDefault();
        stepLibrarySelection(e.key === "ArrowDown" ? 1 : -1);
        return;
      }

      if (tag === "BUTTON") return;

      if (e.code === "Space") {
        e.preventDefault();
        const uid = state.mode === "studio" ? state.activeUid : state.selectedLibUid || state.pinnedUid;
        openQuickLook(uid);
      }
    });

    loadCatalog(false);
  }

  init();
})();
