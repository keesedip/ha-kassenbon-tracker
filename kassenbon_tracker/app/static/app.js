/* Kassenbon Tracker Frontend — Home Assistant Ingress compatible (relative paths only) */

const state = {
  datePreset: "all", // all | 30d | 90d | ytd | 12m | custom
  granularity: "monthly", // weekly | monthly | yearly
  chartMode: "total", // total | stacked
  startDate: "",
  endDate: "",
  merchant: "",
  category: "",
  analytics: null,
  receipts: [],
  categories: [],
  rules: [],
  status: null,
  activeReceiptId: null,
};

const fmtCurrency = (value, currency = "EUR") => {
  const num = Number(value || 0);
  try {
    return new Intl.NumberFormat("de-DE", {
      style: "currency",
      currency,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(num);
  } catch {
    return `${num.toFixed(2).replace(".", ",")} ${currency}`;
  }
};

const fmtDateDE = (iso) => {
  if (!iso) return "–";
  const parts = iso.slice(0, 10).split("-");
  return parts.length === 3 ? `${parts[2]}.${parts[1]}.${parts[0]}` : iso;
};

const escapeHtml = (str) =>
  String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");

function showToast(msg, duration = 3500) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add("hidden"), duration);
}

async function apiFetch(path, options = {}) {
  const resp = await fetch(path, options);
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const err = await resp.json();
      detail = err.detail || detail;
    } catch {}
    throw new Error(detail);
  }
  return resp.json();
}

function buildFilterQuery(extra = {}) {
  const params = new URLSearchParams();
  if (state.startDate) params.set("start_date", state.startDate);
  if (state.endDate) params.set("end_date", state.endDate);
  if (state.merchant) params.set("merchant", state.merchant);
  if (state.category) params.set("category", state.category);
  Object.entries(extra).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") params.set(k, v);
  });
  return params.toString();
}

function updateExportLink() {
  const qs = buildFilterQuery();
  document.getElementById("btnExportCsv").href = qs ? `api/export/csv?${qs}` : "api/export/csv";
  const hasFilters = Boolean(state.startDate || state.endDate || state.merchant || state.category);
  document.getElementById("btnResetFilters").classList.toggle("hidden", !hasFilters);
}

/* --- Data Loading --- */

async function refreshAll() {
  updateExportLink();
  try {
    const [catsData, analyticsData, receiptsData, rulesData, statusData] = await Promise.all([
      apiFetch("api/categories"),
      apiFetch(`api/analytics?${buildFilterQuery({ granularity: state.granularity })}`),
      apiFetch(`api/receipts?${buildFilterQuery({ search: document.getElementById("receiptSearch").value.trim() })}`),
      apiFetch("api/rules"),
      apiFetch("api/status"),
    ]);

    state.categories = catsData.categories || [];
    state.analytics = analyticsData;
    state.receipts = receiptsData.receipts || [];
    state.rules = rulesData.rules || [];
    state.status = statusData;

    populateFilterDropdowns();
    renderOverview();
    renderReceiptsTable();
    renderProductsTable();
    renderRulesTab();
    renderSyncTab();
  } catch (err) {
    showToast(`Fehler beim Laden: ${err.message}`, 5000);
  }
}

async function refreshReceiptsOnly() {
  try {
    const search = document.getElementById("receiptSearch").value.trim();
    const data = await apiFetch(`api/receipts?${buildFilterQuery({ search })}`);
    state.receipts = data.receipts || [];
    renderReceiptsTable();
  } catch (err) {
    showToast(`Suche fehlgeschlagen: ${err.message}`);
  }
}

function populateFilterDropdowns() {
  const catSelect = document.getElementById("filterCategory");
  const ruleCatSelect = document.getElementById("ruleCategory");
  const currCat = state.category;

  catSelect.innerHTML = `<option value="">Alle Kategorien</option>`;
  ruleCatSelect.innerHTML = "";
  for (const c of state.categories) {
    const opt1 = document.createElement("option");
    opt1.value = c.name;
    opt1.textContent = `${c.icon} ${c.name}`;
    catSelect.appendChild(opt1);

    const opt2 = document.createElement("option");
    opt2.value = c.name;
    opt2.textContent = `${c.icon} ${c.name}`;
    ruleCatSelect.appendChild(opt2);
  }
  catSelect.value = currCat;

  const merchSelect = document.getElementById("filterMerchant");
  const currMerch = state.merchant;
  const merchants = (state.analytics?.merchants || []).map((m) => m.merchant);
  if (currMerch && !merchants.includes(currMerch)) merchants.push(currMerch);
  merchSelect.innerHTML = `<option value="">Alle Händler</option>`;
  for (const m of merchants) {
    const opt = document.createElement("option");
    opt.value = m;
    opt.textContent = m;
    merchSelect.appendChild(opt);
  }
  merchSelect.value = currMerch;
}

/* --- Overview Rendering --- */

function renderOverview() {
  const data = state.analytics;
  if (!data) return;
  const cur = data.currency || "EUR";
  const k = data.kpis;
  const range = data.date_range;

  const isEmpty = k.receipt_count === 0 && !state.startDate && !state.merchant && !state.category;
  document.getElementById("emptyBanner").classList.toggle("hidden", !isEmpty);

  if (range.first_date && range.last_date) {
    document.getElementById("headerSubtitle").textContent =
      `Zeitraum: ${fmtDateDE(range.first_date)} – ${fmtDateDE(range.last_date)} (${k.receipt_count} Einkäufe, ${k.item_count} Artikel)`;
  } else {
    document.getElementById("headerSubtitle").textContent = "Automatische Ausgabenanalyse & Produktverlauf";
  }

  const momHtml =
    k.month_over_month_pct !== null && k.month_over_month_pct !== undefined
      ? `<span class="${k.month_over_month_pct > 0 ? "delta-up" : "delta-down"}">${k.month_over_month_pct > 0 ? "+" : ""}${k.month_over_month_pct}% vs. Vormonat</span>`
      : `Vormonat: ${fmtCurrency(k.previous_month_total, cur)}`;

  const latestSub = data.latest_receipt
    ? `${escapeHtml(data.latest_receipt.merchant)} · ${fmtDateDE(data.latest_receipt.receipt_date)}`
    : "Noch kein Einkauf";

  const kpis = [
    {
      label: "Gesamtausgaben",
      value: fmtCurrency(k.total_spend, cur),
      sub: `${k.receipt_count} Einkäufe · ${k.item_count} Artikel`,
    },
    {
      label: "Ø Woche",
      value: fmtCurrency(k.weekly_average, cur),
      sub: `Diese Woche: ${fmtCurrency(k.current_week_total, cur)}`,
    },
    {
      label: "Ø Monat",
      value: fmtCurrency(k.monthly_average, cur),
      sub: `Dieser Monat: ${fmtCurrency(k.current_month_total, cur)} · ${momHtml}`,
    },
    {
      label: k.yearly_is_projected ? "Ø Jahr (Hochrechnung)" : "Ø Jahr",
      value: fmtCurrency(k.yearly_average, cur),
      sub: `Dieses Jahr: ${fmtCurrency(k.current_year_total, cur)}`,
    },
    {
      label: "Ø pro Einkauf",
      value: fmtCurrency(k.avg_per_receipt, cur),
      sub: `${range.months_covered || 0} Monat(e) abgedeckt`,
    },
    {
      label: "Letzter Einkauf",
      value: data.latest_receipt ? fmtCurrency(data.latest_receipt.total_amount, cur) : "–",
      sub: latestSub,
    },
  ];

  document.getElementById("kpiGrid").innerHTML = kpis
    .map(
      (card) => `
      <div class="kpi-card">
        <div class="kpi-label">${card.label}</div>
        <div class="kpi-value">${card.value}</div>
        <div class="kpi-sub">${card.sub}</div>
      </div>`
    )
    .join("");

  renderTimelineChart(data);
  renderCategoryBreakdown(data);
  renderMerchantBreakdown(data);
}

/* --- SVG Interactive Timeline Chart --- */

function renderTimelineChart(data) {
  const container = document.getElementById("timelineChart");
  const tooltip = document.getElementById("chartTooltip");
  const cur = data.currency || "EUR";
  const points = data.timeline?.points || [];
  const avgVal = Number(data.timeline?.average || 0);

  const granNames = { weekly: "Woche", monthly: "Monat", yearly: "Jahr" };
  document.getElementById("timelineSubtitle").textContent =
    `Ausgaben pro ${granNames[state.granularity]} · Gestrichelte Linie = Ø ${fmtCurrency(avgVal, cur)}`;

  if (!points.length) {
    container.innerHTML = `<p class="muted" style="padding: 40px; text-align:center;">Keine Verlaufsdaten für den gewählten Filter vorhanden.</p>`;
    return;
  }

  const width = 960;
  const height = 290;
  const pad = { top: 24, right: 24, bottom: 44, left: 66 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  const catColorMap = Object.fromEntries((state.categories || []).map((c) => [c.name, c.color]));

  const maxVal = Math.max(
    avgVal * 1.15,
    ...points.map((p) => {
      if (state.chartMode === "stacked") {
        return Object.values(p.categories || {}).reduce((acc, v) => acc + Math.max(0, v), 0);
      }
      return Math.max(0, p.total);
    }),
    10
  );

  const yScale = (v) => pad.top + plotH - (Math.max(0, v) / maxVal) * plotH;
  const barSlot = plotW / points.length;
  const barW = Math.min(48, Math.max(8, barSlot * 0.64));

  // Gridlines
  const gridTicks = 4;
  let gridSvg = "";
  for (let i = 0; i <= gridTicks; i++) {
    const v = (maxVal / gridTicks) * i;
    const y = yScale(v);
    gridSvg += `
      <line x1="${pad.left}" y1="${y}" x2="${width - pad.right}" y2="${y}" stroke="rgba(148,163,184,0.18)" stroke-dasharray="3,4" />
      <text x="${pad.left - 10}" y="${y + 4}" text-anchor="end" fill="#94a3b8" font-size="11">${fmtCurrency(v, cur)}</text>
    `;
  }

  // Bars
  let barsSvg = "";
  const labelStep = points.length > 14 ? Math.ceil(points.length / 12) : 1;

  points.forEach((p, idx) => {
    const cx = pad.left + idx * barSlot + barSlot / 2;
    const x = cx - barW / 2;

    if (state.chartMode === "stacked" && p.categories && Object.keys(p.categories).length) {
      let acc = 0;
      const entries = Object.entries(p.categories).filter(([, v]) => v > 0);
      entries.forEach(([catName, val]) => {
        const yTop = yScale(acc + val);
        const yBot = yScale(acc);
        const h = Math.max(1, yBot - yTop);
        const fill = catColorMap[catName] || "#38bdf8";
        barsSvg += `<rect class="chart-bar" data-idx="${idx}" x="${x}" y="${yTop}" width="${barW}" height="${h}" fill="${fill}" opacity="0.92" />`;
        acc += val;
      });
      // Invisible hit target for clean hover
      barsSvg += `<rect class="chart-hit" data-idx="${idx}" x="${x - 3}" y="${pad.top}" width="${barW + 6}" height="${plotH}" fill="transparent" />`;
    } else {
      const y = yScale(p.total);
      const h = Math.max(2, pad.top + plotH - y);
      barsSvg += `
        <rect class="chart-bar" data-idx="${idx}" x="${x}" y="${y}" width="${barW}" height="${h}" rx="4" fill="url(#barGrad)" />
        <rect class="chart-hit" data-idx="${idx}" x="${x - 3}" y="${pad.top}" width="${barW + 6}" height="${plotH}" fill="transparent" />
      `;
    }

    if (idx % labelStep === 0 || idx === points.length - 1) {
      barsSvg += `<text x="${cx}" y="${height - 16}" text-anchor="middle" fill="#94a3b8" font-size="11">${escapeHtml(p.label)}</text>`;
    }
  });

  // Average horizontal line
  const avgY = yScale(avgVal);
  const avgLineSvg =
    avgVal > 0
      ? `
      <line x1="${pad.left}" y1="${avgY}" x2="${width - pad.right}" y2="${avgY}" stroke="#f59e0b" stroke-width="2" stroke-dasharray="6,5" />
      <rect x="${width - pad.right - 134}" y="${avgY - 22}" width="134" height="20" rx="5" fill="#f59e0b" />
      <text x="${width - pad.right - 67}" y="${avgY - 8}" text-anchor="middle" fill="#0f172a" font-size="11" font-weight="700">Ø ${fmtCurrency(avgVal, cur)}</text>
    `
      : "";

  container.innerHTML = `
    <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="Kostenverlauf">
      <defs>
        <linearGradient id="barGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#38bdf8" />
          <stop offset="100%" stop-color="#0284c7" />
        </linearGradient>
      </defs>
      ${gridSvg}
      ${barsSvg}
      ${avgLineSvg}
    </svg>
  `;

  // Hover tooltips
  const wrapRect = () => document.getElementById("timelineChartWrap").getBoundingClientRect();
  container.querySelectorAll(".chart-hit").forEach((el) => {
    el.addEventListener("mousemove", (ev) => {
      const idx = Number(el.dataset.idx);
      const p = points[idx];
      if (!p) return;
      const topCats = Object.entries(p.categories || {})
        .slice(0, 4)
        .map(
          ([cn, cv]) =>
            `<div style="display:flex;justify-content:space-between;gap:12px;"><span>${escapeHtml(cn)}</span><strong>${fmtCurrency(cv, cur)}</strong></div>`
        )
        .join("");

      tooltip.innerHTML = `
        <div style="font-weight:700;margin-bottom:4px;">${escapeHtml(p.label)}</div>
        <div style="font-size:1rem;font-weight:800;color:#38bdf8;margin-bottom:4px;">${fmtCurrency(p.total, cur)}</div>
        <div style="color:#94a3b8;font-size:0.78rem;margin-bottom:6px;">${p.receipt_count} Einkäufe · ${p.item_count} Artikel</div>
        ${topCats}
      `;
      const r = wrapRect();
      const left = Math.min(r.width - 210, Math.max(8, ev.clientX - r.left + 14));
      const top = Math.max(8, ev.clientY - r.top - 24);
      tooltip.style.left = `${left}px`;
      tooltip.style.top = `${top}px`;
      tooltip.classList.remove("hidden");
    });
    el.addEventListener("mouseleave", () => tooltip.classList.add("hidden"));
  });
}

/* --- Category Donut & List --- */

function renderCategoryBreakdown(data) {
  const cur = data.currency || "EUR";
  const cats = data.categories || [];
  const donutEl = document.getElementById("categoryDonut");
  const listEl = document.getElementById("categoryList");

  if (!cats.length) {
    donutEl.innerHTML = "";
    listEl.innerHTML = `<p class="muted">Keine Kategorien im ausgewählten Zeitraum.</p>`;
    return;
  }

  const positive = cats.filter((c) => c.total > 0);
  const sumPos = positive.reduce((a, c) => a + c.total, 0) || 1;
  const radius = 64;
  const circ = 2 * Math.PI * radius;
  let offset = 0;

  const slices = positive
    .map((c) => {
      const len = (c.total / sumPos) * circ;
      const svg = `<circle cx="84" cy="84" r="${radius}" fill="transparent" stroke="${c.color}" stroke-width="22" stroke-dasharray="${len} ${circ - len}" stroke-dashoffset="${-offset}" />`;
      offset += len;
      return svg;
    })
    .join("");

  donutEl.innerHTML = `
    <svg width="168" height="168" viewBox="0 0 168 168">
      <g transform="rotate(-90 84 84)">${slices}</g>
      <text x="84" y="80" text-anchor="middle" fill="currentColor" font-size="13" font-weight="800">${fmtCurrency(data.kpis.total_spend, cur)}</text>
      <text x="84" y="98" text-anchor="middle" fill="#94a3b8" font-size="10">${cats.length} Kategorien</text>
    </svg>
  `;

  listEl.innerHTML = cats
    .map(
      (c) => `
      <div class="breakdown-row" data-cat-filter="${escapeHtml(c.category)}">
        <div class="breakdown-top">
          <span><span class="dot" style="background:${c.color};margin-right:6px;"></span>${c.icon} ${escapeHtml(c.category)}</span>
          <span>${fmtCurrency(c.total, cur)}</span>
        </div>
        <div class="breakdown-meta">
          <span>${c.item_count} Artikel · Ø ${fmtCurrency(c.avg_per_month, cur)}/Monat</span>
          <span>${c.share_pct}%</span>
        </div>
        <div class="progress-track">
          <div class="progress-fill" style="width:${Math.min(100, Math.max(0, c.share_pct))}%;background:${c.color};"></div>
        </div>
      </div>`
    )
    .join("");

  listEl.querySelectorAll("[data-cat-filter]").forEach((row) => {
    row.addEventListener("click", () => {
      const clicked = row.dataset.catFilter;
      state.category = state.category === clicked ? "" : clicked;
      document.getElementById("filterCategory").value = state.category;
      refreshAll();
    });
  });
}

/* --- Merchant Breakdown --- */

function renderMerchantBreakdown(data) {
  const cur = data.currency || "EUR";
  const merchants = data.merchants || [];
  const el = document.getElementById("merchantList");
  if (!merchants.length) {
    el.innerHTML = `<p class="muted">Keine Händler im ausgewählten Zeitraum.</p>`;
    return;
  }

  el.innerHTML = merchants
    .map(
      (m) => `
      <div class="breakdown-row" data-merchant-filter="${escapeHtml(m.merchant)}">
        <div class="breakdown-top">
          <span>🏪 ${escapeHtml(m.merchant)}</span>
          <span>${fmtCurrency(m.total, cur)}</span>
        </div>
        <div class="breakdown-meta">
          <span>${m.receipt_count} Einkäufe · Ø ${fmtCurrency(m.avg_receipt, cur)}/Bon</span>
          <span>${m.share_pct}%</span>
        </div>
        <div class="progress-track">
          <div class="progress-fill" style="width:${Math.min(100, m.share_pct)}%;background:var(--accent);"></div>
        </div>
      </div>`
    )
    .join("");

  el.querySelectorAll("[data-merchant-filter]").forEach((row) => {
    row.addEventListener("click", () => {
      const clicked = row.dataset.merchantFilter;
      state.merchant = state.merchant === clicked ? "" : clicked;
      document.getElementById("filterMerchant").value = state.merchant;
      refreshAll();
    });
  });
}

/* --- Receipts Table & Detail Modal --- */

function renderReceiptsTable() {
  const tbody = document.getElementById("receiptsTableBody");
  const cur = state.analytics?.currency || "EUR";
  if (!state.receipts.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="muted" style="text-align:center;padding:24px;">Keine Kassenbons gefunden.</td></tr>`;
    return;
  }

  const sourceLabels = { imap: "📧 IMAP", folder: "📁 Ordner", upload: "⬆ Upload", demo: "🧪 Demo" };

  tbody.innerHTML = state.receipts
    .map((r) => {
      const confPct = Math.round((r.confidence || 0) * 100);
      const confClass = confPct >= 85 ? "pill-ok" : confPct >= 65 ? "pill-warn" : "pill-err";
      return `
        <tr class="clickable-row" data-receipt-id="${r.id}">
          <td>${fmtDateDE(r.receipt_date)} ${r.receipt_time ? `<span class="muted">${escapeHtml(r.receipt_time)}</span>` : ""}</td>
          <td><strong>${escapeHtml(r.merchant)}</strong><div class="muted">${escapeHtml(r.filename)}</div></td>
          <td>${r.item_count} Pos.</td>
          <td><span class="pill">${sourceLabels[r.source] || escapeHtml(r.source)}</span></td>
          <td><span class="pill ${confClass}">${confPct}% (${escapeHtml(r.parser_used)})</span></td>
          <td class="num"><strong>${fmtCurrency(r.total_amount, r.currency || cur)}</strong></td>
          <td class="num"><button class="btn btn-secondary btn-sm" type="button">Details</button></td>
        </tr>`;
    })
    .join("");

  tbody.querySelectorAll("[data-receipt-id]").forEach((row) => {
    row.addEventListener("click", () => openReceiptModal(Number(row.dataset.receiptId)));
  });
}

function parseDecimalInput(val, fallback = 0) {
  const num = parseFloat(String(val ?? "").replace(",", "."));
  return Number.isFinite(num) ? num : fallback;
}

function updateModalSaveButtonLabel() {
  const btn = document.getElementById("btnSaveReceiptMeta");
  if (!btn) return;
  const dirtyCount = document.querySelectorAll('#modalItemsBody tr[data-dirty="true"]').length;
  btn.textContent = dirtyCount > 0 ? `Alle speichern (${dirtyCount})` : "Speichern";
}

async function saveItemRow(row) {
  const itemId = Number(row.dataset.itemRow);
  const saveBtn = row.querySelector(".btn-save-item");
  const payload = {
    product_group: row.querySelector(".item-group").value.trim(),
    category: row.querySelector(".item-cat").value,
    quantity: parseDecimalInput(row.querySelector(".item-qty").value, 1),
    total_price: parseDecimalInput(row.querySelector(".item-price").value, 0),
    save_rule: row.querySelector(".item-save-rule").checked,
    apply_to_existing: true,
  };
  if (saveBtn) {
    saveBtn.disabled = true;
    saveBtn.textContent = "…";
  }
  try {
    const res = await apiFetch(`api/items/${itemId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    row.dataset.dirty = "false";
    row.classList.remove("row-dirty");
    row.querySelector(".item-save-rule").checked = false;
    if (saveBtn) {
      saveBtn.textContent = "✓";
      saveBtn.classList.add("btn-saved");
      setTimeout(() => saveBtn.classList.remove("btn-saved"), 1400);
    }
    updateModalSaveButtonLabel();
    return res;
  } finally {
    if (saveBtn) {
      saveBtn.disabled = false;
      if (saveBtn.textContent === "…") saveBtn.textContent = "✓";
    }
  }
}

async function openReceiptModal(receiptId) {
  try {
    const rec = await apiFetch(`api/receipts/${receiptId}`);
    state.activeReceiptId = receiptId;

    document.getElementById("modalReceiptTitle").textContent = `${rec.merchant} — ${fmtDateDE(rec.receipt_date)}`;
    document.getElementById("modalReceiptMeta").textContent =
      `Datei: ${rec.filename} · Quelle: ${rec.source} · Parser: ${rec.parser_used} (${Math.round(rec.confidence * 100)}%)`;

    document.getElementById("editReceiptMerchant").value = rec.merchant;
    document.getElementById("editReceiptDate").value = rec.receipt_date;
    document.getElementById("editReceiptTotal").value = Number(rec.total_amount).toFixed(2);

    const hasPdf = Boolean(rec.pdf_path);
    const pdfBtn = document.getElementById("btnOpenPdf");
    pdfBtn.href = `api/receipts/${receiptId}/pdf`;
    pdfBtn.classList.toggle("hidden", !hasPdf);
    document.getElementById("btnReparseReceipt").classList.toggle("hidden", !hasPdf);

    const warnBox = document.getElementById("modalReceiptWarnings");
    if (rec.warnings && rec.warnings.length) {
      warnBox.innerHTML = rec.warnings.map((w) => `<div>⚠ ${escapeHtml(w)}</div>`).join("");
      warnBox.classList.remove("hidden");
    } else {
      warnBox.classList.add("hidden");
    }

    const catOptions = state.categories
      .map((c) => `<option value="${escapeHtml(c.name)}">${c.icon} ${escapeHtml(c.name)}</option>`)
      .join("");

    const tbody = document.getElementById("modalItemsBody");
    tbody.innerHTML = (rec.items || [])
      .map(
        (it) => `
        <tr data-item-row="${it.id}" data-dirty="false">
          <td>
            <div style="font-weight:600;">${escapeHtml(it.raw_name)}</div>
            <label class="checkbox-label" style="font-size:0.75rem;color:var(--muted);margin-top:3px;">
              <input type="checkbox" class="item-save-rule" /> Als Regel merken
            </label>
          </td>
          <td><input type="text" class="item-group" value="${escapeHtml(it.product_group)}" style="width:140px;" /></td>
          <td><select class="item-cat">${catOptions}</select></td>
          <td class="num"><input type="number" step="0.01" class="item-qty" value="${it.quantity}" style="width:68px;" /></td>
          <td class="num"><input type="number" step="0.01" class="item-price" value="${Number(it.total_price).toFixed(2)}" style="width:82px;" /></td>
          <td class="num"><button class="btn btn-primary btn-sm btn-save-item" type="button" title="Diese Position speichern">✓</button></td>
        </tr>`
      )
      .join("");

    // Set selected categories, track dirty edits & wire per-row save buttons
    (rec.items || []).forEach((it) => {
      const row = tbody.querySelector(`[data-item-row="${it.id}"]`);
      if (!row) return;
      row.querySelector(".item-cat").value = it.category;

      const markDirty = () => {
        row.dataset.dirty = "true";
        row.classList.add("row-dirty");
        updateModalSaveButtonLabel();
      };
      row.querySelectorAll("input, select").forEach((ctrl) => {
        ctrl.addEventListener("change", markDirty);
        if (ctrl.tagName === "INPUT" && ctrl.type !== "checkbox") {
          ctrl.addEventListener("input", markDirty);
        }
      });

      row.querySelector(".btn-save-item").addEventListener("click", async () => {
        try {
          const res = await saveItemRow(row);
          const extra = res.rule_id ? ` (+ Regel gespeichert, ${res.reapplied_count} Artikel aktualisiert)` : "";
          showToast(`Artikel aktualisiert${extra}`);
          await refreshAll();
          if (res.rule_id && res.reapplied_count > 0) {
            await openReceiptModal(state.activeReceiptId);
          }
        } catch (err) {
          showToast(`Fehler: ${err.message}`, 5000);
        }
      });
    });

    updateModalSaveButtonLabel();
    document.getElementById("modalRawText").textContent = rec.raw_text || "(Kein Rohtext vorhanden)";
    document.getElementById("receiptModal").classList.remove("hidden");
  } catch (err) {
    showToast(`Konnte Einkauf nicht öffnen: ${err.message}`);
  }
}

/* --- Products Table & Price History Modal --- */

function renderProductsTable() {
  const tbody = document.getElementById("productsTableBody");
  const cur = state.analytics?.currency || "EUR";
  const query = document.getElementById("productSearch").value.trim().toLowerCase();
  const sortKey = document.getElementById("productSort").value;

  let products = [...(state.analytics?.products || [])];
  if (query) {
    products = products.filter(
      (p) =>
        p.product_group.toLowerCase().includes(query) ||
        p.category.toLowerCase().includes(query) ||
        (p.variants || []).some((v) => v.toLowerCase().includes(query))
    );
  }

  products.sort((a, b) => {
    if (sortKey === "count") return b.purchase_count - a.purchase_count;
    if (sortKey === "avg") return b.avg_unit_price - a.avg_unit_price;
    if (sortKey === "trend") return (b.price_trend_pct ?? -999) - (a.price_trend_pct ?? -999);
    return b.total - a.total;
  });

  if (!products.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="muted" style="text-align:center;padding:24px;">Keine Artikel gefunden.</td></tr>`;
    return;
  }

  tbody.innerHTML = products
    .map((p, idx) => {
      const trendHtml =
        p.price_trend_pct === null || p.price_trend_pct === undefined
          ? `<span class="muted">–</span>`
          : `<span class="${p.price_trend_pct > 0 ? "delta-up" : p.price_trend_pct < 0 ? "delta-down" : "muted"}">${p.price_trend_pct > 0 ? "+" : ""}${p.price_trend_pct}%</span>`;

      return `
        <tr class="clickable-row" data-product-idx="${idx}">
          <td>
            <strong>${escapeHtml(p.product_group)}</strong>
            <div class="muted">${escapeHtml((p.variants || []).slice(0, 2).join(" · "))}</div>
          </td>
          <td><span class="pill"><span class="dot" style="background:${p.category_color};"></span>${escapeHtml(p.category)}</span></td>
          <td class="num">${p.purchase_count}×</td>
          <td class="num">${fmtCurrency(p.avg_unit_price, cur)}</td>
          <td class="num muted">${fmtCurrency(p.min_unit_price, cur)} – ${fmtCurrency(p.max_unit_price, cur)}</td>
          <td class="num">${trendHtml}</td>
          <td class="num"><strong>${fmtCurrency(p.total, cur)}</strong></td>
        </tr>`;
    })
    .join("");

  tbody.querySelectorAll("[data-product-idx]").forEach((row) => {
    row.addEventListener("click", () => openProductModal(products[Number(row.dataset.productIdx)], cur));
  });
}

function openProductModal(product, cur) {
  document.getElementById("productModalTitle").textContent = `${product.product_group} — Preisverlauf`;
  document.getElementById("productModalSubtitle").textContent =
    `${product.category} · ${product.purchase_count} Käufe · Ø ${fmtCurrency(product.avg_unit_price, cur)} · Händler: ${product.merchants.join(", ")}`;

  const history = product.price_history || [];
  const chartEl = document.getElementById("productHistoryChart");

  if (history.length >= 2) {
    const w = 680;
    const h = 210;
    const pad = { top: 20, right: 24, bottom: 36, left: 60 };
    const pw = w - pad.left - pad.right;
    const ph = h - pad.top - pad.bottom;
    const vals = history.map((x) => x.unit_price);
    const minV = Math.min(...vals) * 0.9;
    const maxV = Math.max(...vals) * 1.1 || 1;
    const sx = (i) => pad.left + (i / (history.length - 1)) * pw;
    const sy = (v) => pad.top + ph - ((v - minV) / Math.max(0.01, maxV - minV)) * ph;

    const pts = history.map((x, i) => `${sx(i)},${sy(x.unit_price)}`).join(" ");
    const dots = history
      .map(
        (x, i) => `
        <circle cx="${sx(i)}" cy="${sy(x.unit_price)}" r="4.5" fill="#03a9f4" stroke="#0f172a" stroke-width="2">
          <title>${fmtDateDE(x.date)} (${x.merchant}): ${fmtCurrency(x.unit_price, cur)}</title>
        </circle>
        <text x="${sx(i)}" y="${h - 12}" text-anchor="middle" fill="#94a3b8" font-size="10">${fmtDateDE(x.date).slice(0, 5)}</text>`
      )
      .join("");

    chartEl.innerHTML = `
      <svg viewBox="0 0 ${w} ${h}">
        <line x1="${pad.left}" y1="${sy(maxV)}" x2="${w - pad.right}" y2="${sy(maxV)}" stroke="rgba(148,163,184,0.18)" />
        <line x1="${pad.left}" y1="${sy(minV)}" x2="${w - pad.right}" y2="${sy(minV)}" stroke="rgba(148,163,184,0.18)" />
        <text x="${pad.left - 8}" y="${sy(maxV) + 4}" text-anchor="end" fill="#94a3b8" font-size="10">${fmtCurrency(maxV, cur)}</text>
        <text x="${pad.left - 8}" y="${sy(minV) + 4}" text-anchor="end" fill="#94a3b8" font-size="10">${fmtCurrency(minV, cur)}</text>
        <polyline fill="none" stroke="#38bdf8" stroke-width="2.5" points="${pts}" />
        ${dots}
      </svg>`;
  } else {
    chartEl.innerHTML = `<p class="muted" style="text-align:center;padding:24px;">Mindestens 2 Käufe benötigt, um einen Preisverlauf als Kurve anzuzeigen.</p>`;
  }

  document.getElementById("productHistoryBody").innerHTML = [...history]
    .reverse()
    .map(
      (h) => `
      <tr>
        <td>${fmtDateDE(h.date)}</td>
        <td>${escapeHtml(h.merchant)}</td>
        <td>${escapeHtml(h.raw_name)}</td>
        <td class="num">${fmtCurrency(h.unit_price, cur)}</td>
        <td class="num"><strong>${fmtCurrency(h.total_price, cur)}</strong></td>
      </tr>`
    )
    .join("");

  document.getElementById("productModal").classList.remove("hidden");
}

/* --- Rules Tab --- */

function renderRulesTab() {
  const tbody = document.getElementById("rulesTableBody");
  if (!state.rules.length) {
    tbody.innerHTML = `<tr><td colspan="4" class="muted" style="text-align:center;padding:18px;">Noch keine eigenen Regeln angelegt.</td></tr>`;
  } else {
    tbody.innerHTML = state.rules
      .map(
        (r) => `
        <tr>
          <td><code>${escapeHtml(r.pattern)}</code> <span class="muted">(${escapeHtml(r.match_type)})</span></td>
          <td>${escapeHtml(r.category)}</td>
          <td>${escapeHtml(r.product_group || "–")}</td>
          <td class="num"><button class="btn btn-danger btn-sm" data-del-rule="${r.id}" type="button">Löschen</button></td>
        </tr>`
      )
      .join("");

    tbody.querySelectorAll("[data-del-rule]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await apiFetch(`api/rules/${btn.dataset.delRule}`, { method: "DELETE" });
          showToast("Regel gelöscht.");
          await refreshAll();
        } catch (err) {
          showToast(`Fehler: ${err.message}`);
        }
      });
    });
  }

  document.getElementById("categoryBadges").innerHTML = state.categories
    .map(
      (c) =>
        `<span class="pill"><span class="dot" style="background:${c.color};"></span>${c.icon} ${escapeHtml(c.name)}</span>`
    )
    .join("");
}

/* --- Sync & Sensors Tab --- */

function renderSyncTab() {
  const st = state.status;
  if (!st) return;
  const cfg = st.config;
  const cur = cfg.currency || "EUR";

  const schedLabel = {
    daily: `Täglich um ${cfg.schedule_time}`,
    weekly: `Wöchentlich (${cfg.schedule_weekday}) um ${cfg.schedule_time}`,
    interval_hours: `Alle ${cfg.schedule_interval_hours} Std.`,
    manual: "Nur manuell",
  }[cfg.schedule_mode] || cfg.schedule_mode;

  const nextRun = st.scheduler?.next_run ? new Date(st.scheduler.next_run).toLocaleString("de-DE") : "Nicht geplant";

  const tiles = [
    { label: "Zeitplan", value: schedLabel },
    { label: "Nächster Lauf", value: nextRun },
    {
      label: "IMAP E-Mail-Abruf",
      value: cfg.imap_enabled ? `Aktiv (${cfg.imap_host} / ${cfg.imap_folder})` : "Deaktiviert",
    },
    { label: "Lokaler Ordner", value: cfg.watch_folder || "Deaktiviert" },
    {
      label: "Hybrid-Parser / KI",
      value:
        cfg.ai_provider === "none"
          ? `100 % Lokal${cfg.ocr_enabled ? " + OCR" : ""}`
          : `Lokal + ${cfg.ai_provider.toUpperCase()} (${cfg.ai_mode})`,
    },
    {
      label: "HA-Sensoren",
      value: (() => {
        if (!cfg.ha_sensors_enabled) return "Deaktiviert";
        const pub = st.last_sensor_publish || {};
        const modeMap = {
          mqtt_discovery: "MQTT Auto-Discovery",
          supervisor_rest: "Supervisor REST API",
          standalone: "Standalone (kein HA-Token)",
          disabled: "Deaktiviert",
        };
        const label = modeMap[pub.mode] || cfg.ha_connected_mode;
        if (pub.published > 0) return `Aktiv · ${label} (${pub.published}/${pub.total || 8})`;
        if (pub.errors && pub.errors.length) return `Fehler (${label}): ${pub.errors[0]}`;
        return `Aktiv (${label})`;
      })(),
    },
  ];

  document.getElementById("statusCards").innerHTML = tiles
    .map((t) => `<div class="status-tile"><div class="label">${t.label}</div><div class="value">${escapeHtml(t.value)}</div></div>`)
    .join("");

  document.getElementById("sensorsTableBody").innerHTML = (st.sensors_preview || [])
    .map((s) => {
      const unit = s.attributes?.unit_of_measurement || "";
      const valStr = unit === cur ? fmtCurrency(s.state, cur) : `${s.state} ${unit}`;
      const attrSummary = Object.entries(s.attributes || {})
        .filter(([k]) => !["friendly_name", "unit_of_measurement", "device_class", "state_class", "icon", "kategorien_gesamt"].includes(k))
        .slice(0, 4)
        .map(([k, v]) => `${k}: ${typeof v === "object" && v !== null ? Object.keys(v).length + " Einträge" : v}`)
        .join(" · ");
      return `
        <tr>
          <td><code>${escapeHtml(s.entity_id)}</code></td>
          <td>${escapeHtml(s.attributes?.friendly_name || "")}</td>
          <td class="num"><strong>${escapeHtml(valStr)}</strong></td>
          <td class="muted">${escapeHtml(attrSummary || "–")}</td>
        </tr>`;
    })
    .join("");

  const logs = st.sync_logs || [];
  document.getElementById("syncLogsTableBody").innerHTML = logs.length
    ? logs
        .map(
          (l) => `
          <tr>
            <td>${escapeHtml(l.started_at)}</td>
            <td>${escapeHtml(l.trigger)}</td>
            <td><span class="pill ${l.status === "ok" ? "pill-ok" : "pill-err"}">${escapeHtml(l.status)}</span></td>
            <td class="num">${l.imported_count}</td>
            <td class="num">${l.skipped_duplicates}</td>
            <td class="muted">${escapeHtml(l.message)}</td>
          </tr>`
        )
        .join("")
    : `<tr><td colspan="6" class="muted" style="text-align:center;padding:18px;">Noch keine Sync-Durchläufe protokolliert.</td></tr>`;
}

/* --- Actions --- */

async function uploadFiles(fileList) {
  if (!fileList || !fileList.length) return;
  const fd = new FormData();
  for (const f of fileList) fd.append("files", f);
  showToast(`Lese ${fileList.length} PDF(s) aus…`);
  try {
    const res = await apiFetch("api/upload", { method: "POST", body: fd });
    showToast(`Importiert: ${res.imported} neu, ${res.duplicates} Duplikat(e), ${res.errors} Fehler`);
    await refreshAll();
  } catch (err) {
    showToast(`Upload-Fehler: ${err.message}`, 5000);
  }
}

async function triggerSync() {
  showToast("Synchronisiere IMAP & Ordner…");
  try {
    const res = await apiFetch("api/sync", { method: "POST" });
    showToast(`Sync abgeschlossen: ${res.sync.message}`);
    await refreshAll();
  } catch (err) {
    showToast(`Sync-Fehler: ${err.message}`, 5000);
  }
}

async function loadDemo() {
  try {
    const res = await apiFetch("api/demo-data", { method: "POST" });
    showToast(`${res.imported} Beispiel-Kassenbons geladen.`);
    await refreshAll();
  } catch (err) {
    showToast(`Fehler: ${err.message}`);
  }
}

const UI_PREFS_STORAGE_KEY = "kt_ui_prefs";

function saveUiPreferences() {
  const payload = {
    date_preset: state.datePreset || "all",
    start_date: state.datePreset === "custom" ? state.startDate || "" : "",
    end_date: state.datePreset === "custom" ? state.endDate || "" : "",
    granularity: state.granularity || "monthly",
    chart_mode: state.chartMode || "total",
  };
  try {
    localStorage.setItem(UI_PREFS_STORAGE_KEY, JSON.stringify(payload));
  } catch {}
  apiFetch("api/preferences", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }).catch(() => {});
}

function computePresetDates(preset) {
  const today = new Date();
  const iso = (d) => d.toISOString().slice(0, 10);
  if (preset === "30d") {
    const d = new Date(today);
    d.setDate(d.getDate() - 30);
    return { startDate: iso(d), endDate: "" };
  }
  if (preset === "90d") {
    const d = new Date(today);
    d.setDate(d.getDate() - 90);
    return { startDate: iso(d), endDate: "" };
  }
  if (preset === "ytd") {
    return { startDate: `${today.getFullYear()}-01-01`, endDate: "" };
  }
  if (preset === "12m") {
    const d = new Date(today);
    d.setFullYear(d.getFullYear() - 1);
    return { startDate: iso(d), endDate: "" };
  }
  return { startDate: "", endDate: "" };
}

function applyUiPreferencesToDom(prefs) {
  if (!prefs || typeof prefs !== "object") return;
  const validPresets = new Set(["all", "30d", "90d", "ytd", "12m", "custom"]);
  const preset = validPresets.has(prefs.date_preset) ? prefs.date_preset : "all";
  state.datePreset = preset;

  const presetEl = document.getElementById("filterPreset");
  const startEl = document.getElementById("filterStartDate");
  const endEl = document.getElementById("filterEndDate");
  presetEl.value = preset;

  const isCustom = preset === "custom";
  startEl.classList.toggle("hidden", !isCustom);
  endEl.classList.toggle("hidden", !isCustom);

  if (isCustom) {
    state.startDate = prefs.start_date || "";
    state.endDate = prefs.end_date || "";
    startEl.value = state.startDate;
    endEl.value = state.endDate;
  } else {
    const dates = computePresetDates(preset);
    state.startDate = dates.startDate;
    state.endDate = dates.endDate;
    startEl.value = "";
    endEl.value = "";
  }

  if (["weekly", "monthly", "yearly"].includes(prefs.granularity)) {
    state.granularity = prefs.granularity;
    document.querySelectorAll("#granularityControl button").forEach((b) => {
      b.classList.toggle("active", b.dataset.granularity === state.granularity);
    });
  }

  if (["total", "stacked"].includes(prefs.chart_mode)) {
    state.chartMode = prefs.chart_mode;
    document.querySelectorAll("#chartModeControl button").forEach((b) => {
      b.classList.toggle("active", b.dataset.mode === state.chartMode);
    });
  }
}

async function loadUiPreferences() {
  try {
    const cached = JSON.parse(localStorage.getItem(UI_PREFS_STORAGE_KEY) || "null");
    if (cached) applyUiPreferencesToDom(cached);
  } catch {}
  try {
    const serverPrefs = await apiFetch("api/preferences");
    applyUiPreferencesToDom(serverPrefs);
    try {
      localStorage.setItem(UI_PREFS_STORAGE_KEY, JSON.stringify(serverPrefs));
    } catch {}
  } catch {}
}

function applyDatePreset(preset) {
  state.datePreset = preset;
  const startEl = document.getElementById("filterStartDate");
  const endEl = document.getElementById("filterEndDate");

  const isCustom = preset === "custom";
  startEl.classList.toggle("hidden", !isCustom);
  endEl.classList.toggle("hidden", !isCustom);

  if (isCustom) {
    state.startDate = startEl.value || "";
    state.endDate = endEl.value || "";
    saveUiPreferences();
    refreshAll();
    return;
  }

  const dates = computePresetDates(preset);
  state.startDate = dates.startDate;
  state.endDate = dates.endDate;
  startEl.value = "";
  endEl.value = "";
  saveUiPreferences();
  refreshAll();
}

/* --- Event Wiring --- */

function initEvents() {
  // Tabs
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
    });
  });

  // Theme toggle
  const savedTheme = localStorage.getItem("kt_theme") || "dark";
  document.documentElement.setAttribute("data-theme", savedTheme);
  document.getElementById("btnThemeToggle").addEventListener("click", () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("kt_theme", next);
  });

  // Filters
  document.getElementById("filterPreset").addEventListener("change", (e) => applyDatePreset(e.target.value));
  document.getElementById("filterStartDate").addEventListener("change", (e) => {
    state.datePreset = "custom";
    state.startDate = e.target.value;
    saveUiPreferences();
    refreshAll();
  });
  document.getElementById("filterEndDate").addEventListener("change", (e) => {
    state.datePreset = "custom";
    state.endDate = e.target.value;
    saveUiPreferences();
    refreshAll();
  });
  document.getElementById("filterMerchant").addEventListener("change", (e) => {
    state.merchant = e.target.value;
    refreshAll();
  });
  document.getElementById("filterCategory").addEventListener("change", (e) => {
    state.category = e.target.value;
    refreshAll();
  });
  document.getElementById("btnResetFilters").addEventListener("click", () => {
    state.datePreset = "all";
    state.startDate = "";
    state.endDate = "";
    state.merchant = "";
    state.category = "";
    document.getElementById("filterPreset").value = "all";
    document.getElementById("filterStartDate").value = "";
    document.getElementById("filterEndDate").value = "";
    document.getElementById("filterStartDate").classList.add("hidden");
    document.getElementById("filterEndDate").classList.add("hidden");
    saveUiPreferences();
    refreshAll();
  });

  // Timeline controls
  document.querySelectorAll("#granularityControl button").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#granularityControl button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.granularity = btn.dataset.granularity;
      saveUiPreferences();
      refreshAll();
    });
  });

  document.querySelectorAll("#chartModeControl button").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#chartModeControl button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.chartMode = btn.dataset.mode;
      saveUiPreferences();
      if (state.analytics) renderTimelineChart(state.analytics);
    });
  });

  // Search & sort
  let searchTimer;
  document.getElementById("receiptSearch").addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(refreshReceiptsOnly, 250);
  });
  document.getElementById("productSearch").addEventListener("input", renderProductsTable);
  document.getElementById("productSort").addEventListener("change", renderProductsTable);

  // Upload & Dropzone
  const fileInput = document.getElementById("quickUploadInput");
  fileInput.addEventListener("change", (e) => {
    uploadFiles(e.target.files);
    e.target.value = "";
  });

  const dropZone = document.getElementById("dropZone");
  dropZone.addEventListener("click", () => fileInput.click());
  dropZone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropZone.classList.add("dragover");
  });
  dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));
  dropZone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropZone.classList.remove("dragover");
    uploadFiles(e.dataTransfer.files);
  });

  // Sync / Demo / Sensors
  document.getElementById("btnSyncNow").addEventListener("click", triggerSync);
  document.getElementById("btnSyncNow2").addEventListener("click", triggerSync);
  document.getElementById("btnLoadDemo").addEventListener("click", loadDemo);
  document.getElementById("btnLoadDemoSync").addEventListener("click", loadDemo);
  document.getElementById("btnPublishSensors").addEventListener("click", async () => {
    try {
      const res = await apiFetch("api/sensors/publish", { method: "POST" });
      showToast(`HA-Sensoren aktualisiert (Modus: ${res.mode}, gesendet: ${res.published}).`);
      await refreshAll();
    } catch (err) {
      showToast(`Fehler: ${err.message}`);
    }
  });

  // Rules form
  document.getElementById("ruleForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      pattern: document.getElementById("rulePattern").value.trim(),
      match_type: document.getElementById("ruleMatchType").value,
      category: document.getElementById("ruleCategory").value,
      product_group: document.getElementById("ruleGroup").value.trim(),
      apply_to_existing: document.getElementById("ruleApplyExisting").checked,
    };
    try {
      const res = await apiFetch("api/rules", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      document.getElementById("ruleForm").reset();
      showToast(`Regel gespeichert (${res.reapplied_count} Artikel aktualisiert).`);
      await refreshAll();
    } catch (err) {
      showToast(`Fehler: ${err.message}`);
    }
  });

  document.getElementById("btnReapplyRules").addEventListener("click", async () => {
    try {
      const res = await apiFetch("api/rules/reapply", { method: "POST" });
      showToast(`${res.updated_count} Artikel neu kategorisiert.`);
      await refreshAll();
    } catch (err) {
      showToast(`Fehler: ${err.message}`);
    }
  });

  // Receipt modal actions
  document.getElementById("btnSaveReceiptMeta").addEventListener("click", async () => {
    if (!state.activeReceiptId) return;
    const saveBtn = document.getElementById("btnSaveReceiptMeta");
    saveBtn.disabled = true;
    try {
      await apiFetch(`api/receipts/${state.activeReceiptId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          merchant: document.getElementById("editReceiptMerchant").value.trim(),
          receipt_date: document.getElementById("editReceiptDate").value,
          total_amount: parseDecimalInput(document.getElementById("editReceiptTotal").value, 0),
        }),
      });

      // Also persist every edited item row (or row with "Als Regel merken" checked)
      const rowsToSave = Array.from(document.querySelectorAll("#modalItemsBody tr")).filter(
        (row) => row.dataset.dirty === "true" || row.querySelector(".item-save-rule")?.checked
      );
      let savedItems = 0;
      let savedRules = 0;
      let reappliedTotal = 0;
      for (const row of rowsToSave) {
        const res = await saveItemRow(row);
        savedItems += 1;
        if (res.rule_id) savedRules += 1;
        reappliedTotal += res.reapplied_count || 0;
      }

      const parts = ["Einkauf gespeichert"];
      if (savedItems > 0) parts.push(`${savedItems} Position(en) aktualisiert`);
      if (savedRules > 0) parts.push(`${savedRules} Regel(n) gemerkt`);
      if (reappliedTotal > 0) parts.push(`${reappliedTotal} weitere Artikel angepasst`);
      showToast(`${parts.join(" · ")}.`);

      await refreshAll();
      await openReceiptModal(state.activeReceiptId);
    } catch (err) {
      showToast(`Fehler beim Speichern: ${err.message}`, 5000);
    } finally {
      saveBtn.disabled = false;
      updateModalSaveButtonLabel();
    }
  });

  document.getElementById("btnReparseReceipt").addEventListener("click", async () => {
    if (!state.activeReceiptId) return;
    showToast("Lese PDF neu aus…");
    try {
      await apiFetch(`api/receipts/${state.activeReceiptId}/reparse`, { method: "POST" });
      showToast("PDF neu ausgelesen.");
      await refreshAll();
      await openReceiptModal(state.activeReceiptId);
    } catch (err) {
      showToast(`Fehler: ${err.message}`);
    }
  });

  document.getElementById("btnDeleteReceipt").addEventListener("click", async () => {
    if (!state.activeReceiptId) return;
    if (!confirm("Diesen Kassenbon wirklich dauerhaft löschen?")) return;
    try {
      await apiFetch(`api/receipts/${state.activeReceiptId}`, { method: "DELETE" });
      document.getElementById("receiptModal").classList.add("hidden");
      showToast("Kassenbon gelöscht.");
      await refreshAll();
    } catch (err) {
      showToast(`Fehler: ${err.message}`);
    }
  });

  // Modal close handlers
  document.querySelectorAll("[data-close-modal]").forEach((el) => {
    el.addEventListener("click", () => {
      document.getElementById(el.dataset.closeModal).classList.add("hidden");
    });
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  initEvents();
  await loadUiPreferences();
  refreshAll();
});
