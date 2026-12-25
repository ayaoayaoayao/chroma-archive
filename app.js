(() => {
  const data = window.ART_ARCHIVE || { meta: { color_families: [], museums: {}, boards: [] }, items: [] };
  const allItems = data.items || [];
  const meta = data.meta || {};
  const boards = meta.boards || [];

  const STORAGE_PINS = "pd_art_archive_pins_v1";
  const STORAGE_NOTES = "pd_art_archive_notes_v1";
  const STORAGE_THEME = "pd_art_archive_theme_v1";

  const cfg = window.ARCHIVE_CONFIG || {};
  const state = {
    color: "all",
    tone: "all",
    motif: "all",
    era: "all",
    museum: "all",
    orient: "all",
    sort: "spectrum",
    view: "catalogue",
    query: "",
    boardOnly: false,
    plateBoard: null,
    similarTo: null,
    prevContext: null, // remembers where the user came from before opening 相似色
    shuffleSeed: Math.floor(Math.random() * 100000) + 1,
    filtered: [...allItems],
    detailList: [...allItems], // dedicated list for detail dialog prev/next so filtered is NEVER mutated!
    currentIdx: -1,
    headerPinnedOpen: false,
    pins: new Set(JSON.parse(localStorage.getItem(STORAGE_PINS) || "[]")),
    notes: JSON.parse(localStorage.getItem(STORAGE_NOTES) || "{}"),
  };

  const els = {
    masthead: document.getElementById("masthead"),
    collapseToggle: document.getElementById("collapseToggle"),
    collapseLabel: document.getElementById("collapseLabel"),
    floatingReturn: document.getElementById("floatingReturn"),
    archiveSummary: document.getElementById("archiveSummary"),
    footerMeta: document.getElementById("footerMeta"),
    colorRail: document.getElementById("colorRail"),
    filterControls: document.getElementById("filterControls"),
    searchInput: document.getElementById("searchInput"),
    searchClear: document.getElementById("searchClear"),
    sheetLink: document.getElementById("sheetLink"),
    boardToggle: document.getElementById("boardToggle"),
    boardCount: document.getElementById("boardCount"),
    themeToggle: document.getElementById("themeToggle"),
    clearFilters: document.getElementById("clearFilters"),
    resultCount: document.getElementById("resultCount"),
    shuffleStage: document.getElementById("shuffleStage"),
    shuffleTriptych: document.getElementById("shuffleTriptych"),
    reshuffleBtn: document.getElementById("reshuffleBtn"),
    platesSection: document.getElementById("platesSection"),
    gallery: document.getElementById("gallery"),
    emptyState: document.getElementById("emptyState"),
    emptyMessage: document.getElementById("emptyMessage"),
    emptyResetBtn: document.getElementById("emptyResetBtn"),
    activeBanner: document.getElementById("activeBanner"),
    activeBannerText: document.getElementById("activeBannerText"),
    exportBoardBtn: document.getElementById("exportBoardBtn"),
    exitBannerBtn: document.getElementById("exitBannerBtn"),
    brandReset: document.getElementById("brandReset"),
    dialog: document.getElementById("detailDialog"),
    dialogClose: document.getElementById("dialogClose"),
    navPrev: document.getElementById("navPrev"),
    navNext: document.getElementById("navNext"),
    detailImage: document.getElementById("detailImage"),
    detailRelated: document.getElementById("detailRelated"),
    detailMetaTop: document.getElementById("detailMetaTop"),
    detailTitleZh: document.getElementById("detailTitleZh"),
    detailTitleEn: document.getElementById("detailTitleEn"),
    detailColorFamily: document.getElementById("detailColorFamily"),
    detailPalette: document.getElementById("detailPalette"),
    detailSpecs: document.getElementById("detailSpecs"),
    detailHighRes: document.getElementById("detailHighRes"),
    detailMuseumPage: document.getElementById("detailMuseumPage"),
    detailPinBtn: document.getElementById("detailPinBtn"),
    detailSimilarBtn: document.getElementById("detailSimilarBtn"),
    detailNote: document.getElementById("detailNote"),
    posterDialog: document.getElementById("posterDialog"),
    posterTitle: document.getElementById("posterTitle"),
    posterDesc: document.getElementById("posterDesc"),
    posterDownload: document.getElementById("posterDownload"),
    posterFilterBtn: document.getElementById("posterFilterBtn"),
    posterClose: document.getElementById("posterClose"),
    posterImg: document.getElementById("posterImg"),
    toast: document.getElementById("toast"),
  };

  let toastTimer = null;
  let activePosterBoard = null;
  const customSelects = new Map();

  const CHECK_GLYPH = "✓";
  const CHEV_SVG = `<svg class="cselect-chevron" width="11" height="11" viewBox="0 0 12 12" aria-hidden="true"><path d="M2.5 4.5L6 8L9.5 4.5" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></svg>`;

  function showToast(msg) {
    els.toast.textContent = msg;
    els.toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { els.toast.hidden = true; }, 1800);
  }

  function escapeHtml(s) {
    return String(s || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function contrastText(hex) {
    const h = String(hex || "#000000").replace("#", "");
    const r = parseInt(h.slice(0, 2), 16) || 0;
    const g = parseInt(h.slice(2, 4), 16) || 0;
    const b = parseInt(h.slice(4, 6), 16) || 0;
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255 > 0.56 ? "#171A20" : "#FAF9F6";
  }

  function savePins() {
    localStorage.setItem(STORAGE_PINS, JSON.stringify([...state.pins]));
    els.boardCount.textContent = String(state.pins.size);
  }

  function saveNotes() {
    localStorage.setItem(STORAGE_NOTES, JSON.stringify(state.notes));
  }

  function colorDistance(a, b) {
    const ar = a[0] - b[0];
    const ag = a[1] - b[1];
    const ab = a[2] - b[2];
    return Math.sqrt(ar * ar * 0.30 + ag * ag * 0.59 + ab * ab * 0.11);
  }

  function seededShuffle(list, seed) {
    const out = [...list];
    let s = seed >>> 0;
    for (let i = out.length - 1; i > 0; i--) {
      s = (s * 1664525 + 1013904223) >>> 0;
      const j = s % (i + 1);
      [out[i], out[j]] = [out[j], out[i]];
    }
    return out;
  }

  function initTheme() {
    if (localStorage.getItem(STORAGE_THEME) === "dark") {
      document.documentElement.dataset.theme = "dark";
      els.themeToggle.setAttribute("aria-pressed", "true");
    }
  }

  /* ==================== CUSTOM MUSEUM DROPDOWN COMPONENT ==================== */
  function closeAllSelects(exceptKey = null) {
    customSelects.forEach((ctrl, key) => {
      if (key !== exceptKey) {
        ctrl.root.classList.remove("is-open");
        ctrl.menu.hidden = true;
        ctrl.btn.setAttribute("aria-expanded", "false");
      }
    });
  }

  function buildCustomSelect(root, options, onSelect) {
    const key = root.dataset.key;
    const defaultLabel = root.dataset.default;
    const noAll = root.dataset.noAll === "true";

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "cselect-btn";
    btn.setAttribute("aria-haspopup", "listbox");
    btn.setAttribute("aria-expanded", "false");
    const labelSpan = document.createElement("span");
    labelSpan.textContent = defaultLabel;
    btn.appendChild(labelSpan);
    btn.insertAdjacentHTML("beforeend", CHEV_SVG);

    const menu = document.createElement("div");
    menu.className = "cselect-menu";
    menu.setAttribute("role", "listbox");
    menu.hidden = true;

    const fullOpts = noAll ? options : [{ value: "all", label: defaultLabel, count: null }, ...options];
    fullOpts.forEach((opt) => {
      const ob = document.createElement("button");
      ob.type = "button";
      ob.className = "cselect-option";
      ob.setAttribute("role", "option");
      ob.dataset.value = opt.value;
      ob.setAttribute("aria-selected", String(opt.value === state[key]));
      ob.innerHTML = `<span class="cselect-check" aria-hidden="true">${CHECK_GLYPH}</span><span>${escapeHtml(opt.label)}</span><span class="cselect-count">${opt.count !== null && opt.count !== undefined ? opt.count : ""}</span>`;
      ob.addEventListener("click", (e) => {
        e.stopPropagation();
        onSelect(opt.value);
        syncCustomSelects();
        closeAllSelects();
      });
      menu.appendChild(ob);
    });

    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = menu.hidden;
      closeAllSelects(key);
      menu.hidden = !willOpen;
      root.classList.toggle("is-open", willOpen);
      btn.setAttribute("aria-expanded", String(willOpen));
    });

    root.appendChild(btn);
    root.appendChild(menu);

    customSelects.set(key, { root, btn, labelSpan, menu, defaultLabel, noAll, options: fullOpts });
  }

  function syncCustomSelects() {
    customSelects.forEach((ctrl, key) => {
      const val = state[key];
      const match = ctrl.options.find((o) => o.value === val) || ctrl.options[0];
      ctrl.labelSpan.textContent = match ? match.label : ctrl.defaultLabel;
      ctrl.root.classList.toggle("is-filtered", !ctrl.noAll && val !== "all");
      ctrl.menu.querySelectorAll(".cselect-option").forEach((ob) => {
        ob.setAttribute("aria-selected", String(ob.dataset.value === val));
      });
    });
  }

  function buildMetaControls() {
    if (cfg.googleSheetUrl && els.sheetLink) {
      els.sheetLink.href = cfg.googleSheetUrl;
      els.sheetLink.hidden = false;
    }
    els.archiveSummary.textContent = `${meta.count || allItems.length} 件馆藏 · 缩略图 ${meta.total_thumb_mb || 0} MB`;
    const audit = meta.audit || {};
    els.footerMeta.textContent = `重复核查：精确重复 ${audit.exact_duplicates || 0} 件 · 更新时间：${meta.generated_at || ""}`;
    els.boardCount.textContent = String(state.pins.size);

    const allTab = document.createElement("button");
    allTab.type = "button";
    allTab.className = "color-tab is-active";
    allTab.dataset.color = "all";
    allTab.setAttribute("role", "tab");
    allTab.setAttribute("aria-selected", "true");
    allTab.innerHTML = `<span class="color-dot color-dot--all"></span><span>全部</span><span class="color-count">${allItems.length}</span>`;
    els.colorRail.appendChild(allTab);

    (meta.color_families || []).forEach((cf) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "color-tab";
      btn.dataset.color = cf.name;
      btn.setAttribute("role", "tab");
      btn.setAttribute("aria-selected", "false");
      btn.innerHTML = `<span class="color-dot" style="background:${cf.swatch}"></span><span>${escapeHtml(cf.name)}</span><span class="color-count">${cf.count}</span>`;
      els.colorRail.appendChild(btn);
    });

    const eraOrder = ["1600 年前", "1600–1799", "1800–1899", "1900 年后", "年代不详"];
    const optionMap = {
      tone: Object.entries(meta.color_tones || {}).sort((a, b) => b[1] - a[1]).map(([v, c]) => ({ value: v, label: v, count: c })),
      motif: Object.entries(meta.motifs || {}).sort((a, b) => b[1] - a[1]).map(([v, c]) => ({ value: v, label: v, count: c })),
      era: eraOrder.filter((e) => (meta.eras || {})[e]).map((e) => ({ value: e, label: e, count: meta.eras[e] })),
      museum: Object.entries(meta.museums || {}).map(([v, c]) => ({ value: v, label: v.replace("艺术博物馆", "博物馆"), count: c })),
      orient: ["横构图", "竖构图", "方构图"].map((v) => ({ value: v, label: v, count: allItems.filter((x) => x.orientation === v).length })),
      sort: [
        { value: "spectrum", label: "按色谱排列", count: null },
        { value: "lightness", label: "按明暗排列", count: null },
        { value: "saturation", label: "按鲜艳度排列", count: null },
        { value: "museum", label: "按博物馆排列", count: null },
      ],
    };

    els.filterControls.querySelectorAll(".cselect").forEach((el) => {
      const k = el.dataset.key;
      buildCustomSelect(el, optionMap[k] || [], (val) => {
        if (k === "sort") {
          state.sort = val;
          if (state.view === "plates" || state.view === "shuffle") state.view = "catalogue";
        } else {
          state.similarTo = null;
          state.plateBoard = null;
          if (state.view === "plates") state.view = "catalogue";
          state[k] = val;
        }
        applyFilters();
      });
    });
    syncCustomSelects();
  }

  function renderShuffleTriptych() {
    els.shuffleTriptych.innerHTML = "";
    const pool = state.filtered.length >= 3 ? state.filtered : allItems;
    const trio = seededShuffle(pool, state.shuffleSeed).slice(0, 3);
    trio.forEach((item) => {
      const card = document.createElement("article");
      card.className = "shuffle-card";
      card.tabIndex = 0;
      const idx = state.filtered.findIndex((x) => x.uid === item.uid);
      card.innerHTML = `
        <div class="shuffle-mat">
          <img src="${escapeHtml(item.thumb_path)}" alt="${escapeHtml(item.title_zh || item.title)}">
        </div>
        <div class="shuffle-caption">
          <div class="art-title-zh">${escapeHtml(item.title_zh || item.title)}</div>
          <div class="art-title-en">${escapeHtml(item.title)}</div>
          <div class="art-meta">${escapeHtml(item.artist_zh || item.artist)} · ${escapeHtml(item.date_zh || item.date)}</div>
        </div>
      `;
      card.addEventListener("click", () => {
        openDetail(trio.indexOf(item), trio);
      });
      els.shuffleTriptych.appendChild(card);
    });
  }

  function renderPlates() {
    els.platesSection.innerHTML = "";
    const frag = document.createDocumentFragment();
    boards.forEach((b) => {
      const card = document.createElement("article");
      card.className = "plate-card";
      card.innerHTML = `
        <button type="button" class="plate-poster-btn" aria-label="放大查看 ${escapeHtml(b.title_main)}">
          <img src="${escapeHtml(b.file)}" alt="${escapeHtml(b.title_main)} ${escapeHtml(b.title_accent)}" loading="lazy">
        </button>
        <div class="plate-meta">
          <div>
            <div class="plate-title">${escapeHtml(b.title_main)} <em>${escapeHtml(b.title_accent)}</em></div>
            <div class="plate-desc">${escapeHtml(b.desc)} · ${b.count} 件</div>
          </div>
          <div class="plate-actions">
            <span class="plate-swatch-label">
              <span class="art-mini-swatch" style="background:${b.accent_hex}"></span>
              ${escapeHtml(b.accent_hex)}
            </span>
            <button type="button" class="plain-btn js-open-wall">浏览色墙 →</button>
          </div>
        </div>
      `;
      card.querySelector(".plate-poster-btn").addEventListener("click", () => openPoster(b));
      card.querySelector(".js-open-wall").addEventListener("click", () => {
        // Stay inside 展板 tab so navigation matches user's mental model!
        state.plateBoard = b;
        state.boardOnly = false;
        state.similarTo = null;
        state.prevContext = null;
        state.view = "plates";
        applyFilters();
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
      frag.appendChild(card);
    });
    els.platesSection.appendChild(frag);
  }

  function openPoster(b) {
    activePosterBoard = b;
    els.posterTitle.textContent = `${b.title_main} ${b.title_accent}`;
    els.posterDesc.textContent = `${b.desc} · ${b.accent_hex}`;
    els.posterImg.src = b.file;
    els.posterDownload.href = b.file;
    els.posterDownload.download = `${b.id}_${b.accent_hex.replace("#", "")}.jpg`;
    if (!els.posterDialog.open) els.posterDialog.showModal();
  }

  function applyFilters() {
    document.body.classList.toggle("is-infinite", state.view === "infinite" && !state.plateBoard);
    els.floatingReturn.hidden = !(state.view === "infinite" && !state.plateBoard);

    if (state.view === "plates" && !state.plateBoard) {
      els.platesSection.hidden = false;
      els.shuffleStage.hidden = true;
      els.gallery.hidden = true;
      els.emptyState.hidden = true;
      els.activeBanner.hidden = true;
      renderPlates();
      els.resultCount.textContent = `${boards.length} 张展板`;
      updateActiveControls();
      return;
    }

    let list = [...allItems];
    if (state.plateBoard) {
      list = (state.plateBoard.uids || []).map((u) => allItems.find((x) => x.uid === u)).filter(Boolean);
    } else if (state.similarTo) {
      const base = state.similarTo;
      list = allItems
        .filter((it) => it.uid !== base.uid)
        .map((it) => ({ item: it, dist: colorDistance(it.dominant_rgb, base.dominant_rgb) }))
        .sort((a, b) => a.dist - b.dist)
        .slice(0, 12)
        .map((x) => x.item);
      list.unshift(base);
    } else {
      if (state.boardOnly) list = list.filter((it) => state.pins.has(it.uid));
      if (state.color !== "all") list = list.filter((it) => it.color_family === state.color);
      if (state.tone !== "all") list = list.filter((it) => it.color_tone === state.tone);
      if (state.motif !== "all") list = list.filter((it) => it.motif === state.motif);
      if (state.era !== "all") list = list.filter((it) => it.era === state.era);
      if (state.museum !== "all") list = list.filter((it) => it.museum === state.museum);
      if (state.orient !== "all") list = list.filter((it) => it.orientation === state.orient);
      if (state.query.trim()) {
        const q = state.query.trim().toLowerCase();
        list = list.filter((it) =>
          [
            it.archive_id, it.title, it.title_zh, it.artist, it.artist_zh,
            it.date, it.date_zh, it.medium, it.medium_zh, it.museum,
            it.type_zh, it.motif, it.era, it.color_tone, it.color_family,
            it.color_subfamily, it.dominant_hex, ...(it.palette || []),
          ].join(" ").toLowerCase().includes(q)
        );
      }

      if (state.sort === "lightness") list.sort((a, b) => a.lightness - b.lightness);
      else if (state.sort === "saturation") list.sort((a, b) => b.saturation - a.saturation);
      else if (state.sort === "museum") list.sort((a, b) => a.museum.localeCompare(b.museum, "zh") || a.archive_id.localeCompare(b.archive_id));
      else list.sort((a, b) => a.archive_id.localeCompare(b.archive_id));
    }

    state.filtered = list;
    els.platesSection.hidden = true;

    if (state.view === "shuffle" && !state.plateBoard) {
      els.gallery.hidden = true;
      els.emptyState.hidden = true;
      els.shuffleStage.hidden = false;
      renderShuffleTriptych();
    } else {
      els.shuffleStage.hidden = true;
      els.gallery.hidden = false;
      renderGallery();
    }

    updateActiveControls();
  }

  function updateActiveControls() {
    els.searchClear.hidden = state.query.length === 0;
    if (state.view !== "plates" || state.plateBoard) {
      els.resultCount.textContent = `${state.filtered.length} 件`;
    }
    const hasFilters =
      state.color !== "all" || state.tone !== "all" || state.motif !== "all" ||
      state.era !== "all" || state.museum !== "all" || state.orient !== "all" ||
      state.query.trim() !== "" || state.boardOnly || state.similarTo !== null || state.plateBoard !== null;
    els.clearFilters.hidden = !hasFilters;

    els.colorRail.querySelectorAll(".color-tab").forEach((btn) => {
      const active = btn.dataset.color === state.color && !state.similarTo && !state.plateBoard && state.view !== "plates";
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", String(active));
    });

    els.boardToggle.setAttribute("aria-pressed", String(state.boardOnly));

    document.querySelectorAll(".seg-btn").forEach((btn) => {
      const active = btn.dataset.view === state.view;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", String(active));
    });

    if (state.plateBoard) {
      els.gallery.className = "gallery gallery--wall";
      els.gallery.style.setProperty("--wall-bg", state.plateBoard.bg_hex);
    } else {
      els.gallery.style.removeProperty("--wall-bg");
      els.gallery.className = state.view === "infinite" ? "gallery gallery--infinite" : "gallery gallery--catalogue";
    }

    if (state.plateBoard) {
      els.activeBanner.hidden = false;
      els.activeBannerText.textContent = `展板色墙：${state.plateBoard.title_main} ${state.plateBoard.title_accent}（${state.plateBoard.accent_hex} · ${state.filtered.length} 件）`;
      els.exportBoardBtn.hidden = true;
      els.exitBannerBtn.textContent = "← 返回展板";
    } else if (state.similarTo) {
      els.activeBanner.hidden = false;
      els.activeBannerText.textContent = `与「${state.similarTo.title_zh || state.similarTo.title}」主色 ${state.similarTo.dominant_hex} 最接近的 12 件参考`;
      els.exportBoardBtn.hidden = true;
      els.exitBannerBtn.textContent = state.prevContext && state.prevContext.plateBoard ? "← 返回色墙" : "← 返回原列表";
    } else if (state.boardOnly) {
      els.activeBanner.hidden = false;
      els.activeBannerText.textContent = `我的灵感看板：已收藏 ${state.pins.size} 件作品（保存在本地浏览器）`;
      els.exportBoardBtn.hidden = state.pins.size === 0;
      els.exitBannerBtn.textContent = "返回全部作品";
    } else {
      els.activeBanner.hidden = true;
    }
    syncCustomSelects();
    syncHeaderCollapse();
  }

  function renderGallery() {
    els.gallery.innerHTML = "";
    if (state.filtered.length === 0) {
      els.emptyState.hidden = false;
      els.emptyMessage.textContent = state.boardOnly
        ? "看板还是空的。悬停任意作品或打开详情页，点击「收藏」即可收集灵感。"
        : "当前筛选条件下没有找到匹配的作品。";
      return;
    }
    els.emptyState.hidden = true;

    const frag = document.createDocumentFragment();
    state.filtered.forEach((item, idx) => {
      const card = document.createElement("article");
      card.className = "art-card";
      card.tabIndex = 0;
      const isPinned = state.pins.has(item.uid);
      const stripHtml = (item.palette || []).map((hex) => `<span style="background:${hex}" title="${hex}"></span>`).join("");

      const tZh = item.title_zh || item.title;
      const aZh = item.artist_zh || item.artist;
      const dZh = item.date_zh || item.date;

      card.innerHTML = `
        <div class="art-mat">
          <img
            src="${escapeHtml(item.thumb_path)}"
            alt="${escapeHtml(tZh)}"
            width="${item.thumb_width}"
            height="${item.thumb_height}"
            loading="lazy"
            decoding="async"
          >
          <button
            type="button"
            class="pin-btn ${isPinned ? "is-pinned" : ""}"
            data-uid="${escapeHtml(item.uid)}"
          >${isPinned ? "已收藏" : "收藏"}</button>
        </div>
        <div class="swatch-strip" aria-hidden="true">${stripHtml}</div>
        <div class="art-gloss">
          <div class="art-title-zh">${escapeHtml(tZh)}</div>
          <div class="art-title-en">${escapeHtml(item.title)}</div>
          <div class="art-meta">${escapeHtml(aZh)} · ${escapeHtml(dZh)}</div>
          <div class="art-sub-row">
            <span class="art-hex-label">
              <span class="art-mini-swatch" style="background:${item.dominant_hex}"></span>
              ${escapeHtml(item.color_subfamily || item.dominant_hex)}
            </span>
            <span>${escapeHtml(item.motif || item.color_family)}</span>
          </div>
        </div>
      `;

      const pinBtn = card.querySelector(".pin-btn");
      pinBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        togglePin(item.uid);
        const nowPinned = state.pins.has(item.uid);
        pinBtn.classList.toggle("is-pinned", nowPinned);
        pinBtn.textContent = nowPinned ? "已收藏" : "收藏";
        if (state.boardOnly && !nowPinned) applyFilters();
      });

      card.addEventListener("click", () => openDetail(idx));
      card.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          openDetail(idx);
        }
      });

      frag.appendChild(card);
    });
    els.gallery.appendChild(frag);
  }

  function togglePin(uid) {
    if (state.pins.has(uid)) {
      state.pins.delete(uid);
      showToast("已从我的看板移除");
    } else {
      state.pins.add(uid);
      showToast("已加入我的看板");
    }
    savePins();
  }

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(
        () => showToast(`已复制色值 ${text}`),
        () => fallbackCopy(text)
      );
    } else fallbackCopy(text);
  }

  function fallbackCopy(text) {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    document.body.removeChild(ta);
    showToast(`已复制色值 ${text}`);
  }

  function openDetail(idx, listOverride = null) {
    const activeList = listOverride || state.filtered;
    if (!activeList || idx < 0 || idx >= activeList.length) return;
    state.detailList = activeList;
    state.currentIdx = idx;
    const item = activeList[idx];

    els.detailImage.src = item.thumb_path;
    els.detailImage.alt = item.title_zh || item.title;
    els.detailMetaTop.textContent = `${item.archive_id} · ${item.museum} · ${item.license}`;
    els.detailTitleZh.textContent = item.title_zh || item.title;
    els.detailTitleEn.textContent = item.title;
    els.detailColorFamily.textContent = `${item.color_tone || ""} · ${item.color_subfamily || item.color_family}`;

    els.detailPalette.innerHTML = "";
    (item.palette || []).forEach((hex) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "palette-chip";
      btn.innerHTML = `<span class="palette-chip-box" style="background:${hex};color:${contrastText(hex)}">${hex}</span>`;
      btn.addEventListener("click", () => copyText(hex));
      els.detailPalette.appendChild(btn);
    });

    const specs = [
      ["作者来源", `${escapeHtml(item.artist_zh || item.artist)}${item.artist ? `<span class="meta-en-sub">${escapeHtml(item.artist)}</span>` : ""}`],
      ["年代", `${escapeHtml(item.date_zh || item.date)}<span class="meta-en-sub">${escapeHtml(item.era || "")} · ${escapeHtml(item.date)}</span>`],
      ["材质工艺", `${escapeHtml(item.medium_zh || item.medium || "见博物馆页面")}${item.medium ? `<span class="meta-en-sub">${escapeHtml(item.medium)}</span>` : ""}`],
      ["主题类型", `${escapeHtml(item.motif || "器饰综合")} · ${escapeHtml(item.type_zh)}`],
      ["色系归类", `${escapeHtml(item.color_family)} / ${escapeHtml(item.color_subfamily || "")}`],
      ["构图与预览", `${escapeHtml(item.orientation)} · ${item.thumb_width}×${item.thumb_height} px（${item.thumb_kb} KB）`],
    ];
    els.detailSpecs.innerHTML = specs.map(([k, v]) => `<dt>${escapeHtml(k)}</dt><dd>${v}</dd>`).join("");

    els.detailHighRes.href = item.high_res_url;
    els.detailMuseumPage.href = item.museum_page_url;

    const pinned = state.pins.has(item.uid);
    els.detailPinBtn.textContent = pinned ? "已收藏 · 移除" : "加入我的看板";
    els.detailPinBtn.classList.toggle("is-active", pinned);
    els.detailNote.value = state.notes[item.uid] || "";

    const related = allItems
      .filter((x) => x.uid !== item.uid)
      .map((x) => ({ x, d: colorDistance(x.dominant_rgb, item.dominant_rgb) }))
      .sort((a, b) => a.d - b.d)
      .slice(0, 6)
      .map((p) => p.x);

    els.detailRelated.innerHTML = "";
    related.forEach((rel) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "related-thumb";
      btn.title = `${rel.title_zh || rel.title} (${rel.dominant_hex})`;
      btn.innerHTML = `<img src="${escapeHtml(rel.thumb_path)}" alt="${escapeHtml(rel.title_zh || rel.title)}">`;
      btn.addEventListener("click", () => {
        const fi = state.filtered.findIndex((x) => x.uid === rel.uid);
        if (fi >= 0) openDetail(fi, state.filtered);
        else openDetail(related.indexOf(rel) + 1, [item, ...related]);
      });
      els.detailRelated.appendChild(btn);
    });

    if (!els.dialog.open) els.dialog.showModal();
  }

  function exportBoardCsv() {
    const pinnedItems = allItems.filter((it) => state.pins.has(it.uid));
    if (!pinnedItems.length) return;
    const header = ["编号", "冷暖调", "色系", "细色名", "主色HEX", "五色色板", "主题", "年代", "中文标题", "英文原名", "作者/来源", "博物馆", "高清原图链接", "博物馆页面", "灵感笔记"];
    const q = (v) => `"${String(v || "").replace(/"/g, '""')}"`;
    const rows = pinnedItems.map((it) => [
      it.archive_id, it.color_tone, it.color_family, it.color_subfamily,
      it.dominant_hex, (it.palette || []).join(" "), it.motif, it.era,
      it.title_zh || it.title, it.title, it.artist_zh || it.artist, it.museum,
      it.high_res_url, it.museum_page_url, state.notes[it.uid] || "",
    ].map(q).join(","));
    const csv = "\ufeff" + [header.map(q).join(","), ...rows].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "我的灵感看板.csv";
    a.click();
    URL.revokeObjectURL(url);
    showToast(`已导出 ${pinnedItems.length} 件收藏作品`);
  }

  function resetAll() {
    state.color = "all";
    state.tone = "all";
    state.motif = "all";
    state.era = "all";
    state.museum = "all";
    state.orient = "all";
    state.sort = "spectrum";
    state.query = "";
    state.boardOnly = false;
    state.plateBoard = null;
    state.similarTo = null;
    state.prevContext = null;
    state.view = "catalogue";
    els.searchInput.value = "";
    closeAllSelects();
    applyFilters();
  }

  function syncHeaderCollapse() {
    if (state.view === "infinite" && !state.plateBoard) return;
    const scrolled = window.scrollY > 150;
    const shouldCollapse = scrolled && !state.headerPinnedOpen;
    els.masthead.classList.toggle("is-collapsed", shouldCollapse);
    els.collapseToggle.hidden = !scrolled;
    els.collapseLabel.textContent = shouldCollapse ? "展开筛选" : "收起筛选";
    els.collapseToggle.setAttribute("aria-expanded", String(!shouldCollapse));
    if (shouldCollapse) closeAllSelects();
  }

  function bindEvents() {
    window.addEventListener("scroll", syncHeaderCollapse, { passive: true });
    els.collapseToggle.addEventListener("click", () => {
      state.headerPinnedOpen = !state.headerPinnedOpen;
      syncHeaderCollapse();
    });

    document.addEventListener("click", () => closeAllSelects());
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeAllSelects();
      if (!els.dialog.open) return;
      if (document.activeElement === els.detailNote) {
        if (e.key === "Escape") els.dialog.close();
        return;
      }
      if (e.key === "ArrowLeft") els.navPrev.click();
      else if (e.key === "ArrowRight") els.navNext.click();
      else if (e.key === "Escape") els.dialog.close();
    });

    els.colorRail.addEventListener("click", (e) => {
      const btn = e.target.closest(".color-tab");
      if (!btn) return;
      state.similarTo = null;
      state.plateBoard = null;
      if (state.view === "plates") state.view = "catalogue";
      state.color = btn.dataset.color;
      applyFilters();
    });

    els.searchInput.addEventListener("input", (e) => {
      state.similarTo = null;
      state.plateBoard = null;
      if (state.view === "plates") state.view = "catalogue";
      state.query = e.target.value;
      applyFilters();
    });

    els.searchClear.addEventListener("click", () => {
      els.searchInput.value = "";
      state.query = "";
      els.searchInput.focus();
      applyFilters();
    });

    els.boardToggle.addEventListener("click", () => {
      state.similarTo = null;
      state.plateBoard = null;
      if (state.view === "plates" || state.view === "infinite") state.view = "catalogue";
      state.boardOnly = !state.boardOnly;
      applyFilters();
    });

    els.themeToggle.addEventListener("click", () => {
      const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      els.themeToggle.setAttribute("aria-pressed", String(next === "dark"));
      localStorage.setItem(STORAGE_THEME, next);
    });

    document.querySelectorAll(".seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextView = btn.dataset.view;
        state.plateBoard = null;
        state.similarTo = null;
        state.prevContext = null;
        // Leaving to 展板 or 漫游 clears 看板 filter so returning later never hides all works silently
        if (nextView === "plates" || nextView === "shuffle") state.boardOnly = false;
        if (nextView === "shuffle") state.shuffleSeed = Math.floor(Math.random() * 100000) + 1;
        state.view = nextView;
        applyFilters();
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
    });

    els.reshuffleBtn.addEventListener("click", () => {
      state.shuffleSeed = (state.shuffleSeed * 31 + 17) >>> 0;
      renderShuffleTriptych();
    });

    els.floatingReturn.addEventListener("click", () => {
      state.view = "catalogue";
      applyFilters();
      window.scrollTo({ top: 0, behavior: "smooth" });
    });

    els.clearFilters.addEventListener("click", resetAll);
    els.emptyResetBtn.addEventListener("click", resetAll);
    els.brandReset.addEventListener("click", (e) => {
      e.preventDefault();
      resetAll();
      window.scrollTo({ top: 0, behavior: "smooth" });
    });

    els.exitBannerBtn.addEventListener("click", () => {
      if (state.similarTo && state.prevContext) {
        const ctx = state.prevContext;
        state.similarTo = null;
        state.prevContext = null;
        state.view = ctx.view;
        state.plateBoard = ctx.plateBoard;
        state.boardOnly = ctx.boardOnly;
      } else if (state.plateBoard) {
        // Stay on 展板 tab and return to the 7 curated boards!
        state.plateBoard = null;
        state.view = "plates";
      } else {
        state.boardOnly = false;
        state.similarTo = null;
      }
      applyFilters();
      window.scrollTo({ top: 0, behavior: "smooth" });
    });

    els.exportBoardBtn.addEventListener("click", exportBoardCsv);
    els.dialogClose.addEventListener("click", () => els.dialog.close());
    els.dialog.addEventListener("click", (e) => { if (e.target === els.dialog) els.dialog.close(); });
    els.posterClose.addEventListener("click", () => els.posterDialog.close());
    els.posterDialog.addEventListener("click", (e) => { if (e.target === els.posterDialog) els.posterDialog.close(); });
    els.posterFilterBtn.addEventListener("click", () => {
      if (!activePosterBoard) return;
      state.plateBoard = activePosterBoard;
      state.boardOnly = false;
      state.similarTo = null;
      state.prevContext = null;
      state.view = "plates";
      els.posterDialog.close();
      applyFilters();
      window.scrollTo({ top: 0, behavior: "smooth" });
    });

    els.navPrev.addEventListener("click", () => {
      const list = state.detailList;
      if (!list || !list.length) return;
      openDetail((state.currentIdx - 1 + list.length) % list.length, list);
    });
    els.navNext.addEventListener("click", () => {
      const list = state.detailList;
      if (!list || !list.length) return;
      openDetail((state.currentIdx + 1) % list.length, list);
    });

    els.detailPinBtn.addEventListener("click", () => {
      const item = state.detailList[state.currentIdx];
      if (!item) return;
      togglePin(item.uid);
      const pinned = state.pins.has(item.uid);
      els.detailPinBtn.textContent = pinned ? "已收藏 · 移除" : "加入我的看板";
      els.detailPinBtn.classList.toggle("is-active", pinned);
      if (state.view !== "shuffle") renderGallery();
      updateActiveControls();
    });

    els.detailSimilarBtn.addEventListener("click", () => {
      const item = state.detailList[state.currentIdx];
      if (!item) return;
      state.prevContext = {
        view: state.view,
        plateBoard: state.plateBoard,
        boardOnly: state.boardOnly,
      };
      state.similarTo = item;
      state.plateBoard = null;
      state.boardOnly = false;
      state.view = "catalogue";
      els.dialog.close();
      applyFilters();
      window.scrollTo({ top: 0, behavior: "smooth" });
    });

    els.detailNote.addEventListener("input", (e) => {
      const item = state.detailList[state.currentIdx];
      if (!item) return;
      state.notes[item.uid] = e.target.value;
      saveNotes();
    });
  }

  initTheme();
  buildMetaControls();
  bindEvents();
  applyFilters();
})();
