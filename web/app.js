/* global L */

const map = L.map("map", {
  zoomControl: false,
  worldCopyJump: true,
  minZoom: 2,
  maxZoom: 14,
}).setView([36, 22], 4);

L.control.zoom({ position: "bottomright" }).addTo(map);

L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  maxZoom: 19,
}).addTo(map);

const modalEl = document.getElementById("detail-modal");
const modalContentEl = document.getElementById("modal-content");
const modalCloseBtn = document.getElementById("modal-close");
const top3BarEl = document.getElementById("top3-bar");
const onlyTop3Btn = document.getElementById("only-top3-btn");
const fitAllBtn = document.getElementById("fit-all-btn");
const countEl = document.getElementById("country-count");

let allCountries = [];
let allBounds = null;
let top3Bounds = null;
const otherLayer = L.layerGroup().addTo(map);
let showingOnlyTop3 = false;

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatRichText(raw) {
  if (raw == null) return "—";
  if (Array.isArray(raw)) {
    return `<ul>${raw.map((item) => `<li>${formatRichText(item)}</li>`).join("")}</ul>`;
  }
  let text = esc(raw);
  // Markdown links [label](url)
  text = text.replace(
    /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
    '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>'
  );
  // Bold **text**
  text = text.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  // Inline code `text`
  text = text.replace(/`([^`]+)`/g, "<code>$1</code>");
  return text;
}

function getRentSummary(c) {
  const tcm = c.tax_calc_model?.rent_eur;
  const fb = c.fallback_budget?.rent_eur;
  if (tcm != null) return `€${tcm}/міс`;
  if (fb) return `€${String(fb).replace(/^[~€]+/, "")}/міс`;
  const numOut = c.numbeo?.rent_1br_outside_eur;
  const numCtr = c.numbeo?.rent_1br_center_eur;
  if (numOut != null && numCtr != null) return `€${Math.round(numOut)}–${Math.round(numCtr)}`;
  if (numCtr != null) return `€${Math.round(numCtr)}`;
  return "—";
}

function getVisaSummary(c) {
  const req = c.visa_ua?.requirement;
  if (!req) return "—";
  if (/^\d+$/.test(String(req))) return `${req} дн. безвіз`;
  return String(req);
}

function getWeatherSummary(c) {
  const w = c.weather || {};
  const ann = w.annual_mean_c != null ? `${w.annual_mean_c}°` : "—";
  const win = w.winter_djf_c?.mean != null ? `${w.winter_djf_c.mean}°` : "—";
  return `${ann} / зима ${win}`;
}

function renderTop3Marker(c) {
  const lat = c.weather.coordinates.lat;
  const lon = c.weather.coordinates.lon;
  const city = c.weather?.reference_city || "";

  const html = `
    <div class="top3-marker" data-code="${esc(c.code)}">
      <div class="top3-head">
        <div class="top3-title-wrap">
          <span class="top3-rank">#${c.final_rank}</span>
          <span class="top3-name">${esc(c.name)}</span>
        </div>
        <span class="top3-score">${c.auto_score}</span>
      </div>
      <div class="top3-params">
        <div class="top3-param">Місто: <strong>${esc(city)}</strong></div>
        <div class="top3-param">Оренда: <strong>${esc(getRentSummary(c))}</strong></div>
        <div class="top3-param">Віза UA: <strong>${esc(getVisaSummary(c))}</strong></div>
        <div class="top3-param">Клімат: <strong>${esc(getWeatherSummary(c))}</strong></div>
      </div>
      <div class="top3-cta">Клік — детальніше &rarr;</div>
    </div>
  `;

  const icon = L.divIcon({
    className: "top3-div-icon",
    html,
    iconSize: [0, 0],
    iconAnchor: [0, 0],
  });

  const marker = L.marker([lat, lon], { icon, zIndexOffset: 1000 - c.final_rank * 10 }).addTo(map);
  marker.on("click", () => openModal(c));
  return marker;
}

function renderScoreMarker(c) {
  const lat = c.weather.coordinates.lat;
  const lon = c.weather.coordinates.lon;
  const cls = c.eligible ? "eligible" : "ineligible";

  const icon = L.divIcon({
    className: "score-div-icon",
    html: `<div class="score-marker ${cls}" title="${esc(c.name)}: ${c.auto_score}">
      <span>${esc(c.code)}</span>
      <span class="m-score">${c.auto_score}</span>
    </div>`,
    iconSize: [0, 0],
    iconAnchor: [0, 0],
  });

  const marker = L.marker([lat, lon], { icon, zIndexOffset: c.eligible ? 200 : 100 }).addTo(otherLayer);

  const reasonsHtml = !c.eligible && c.ineligible_reasons?.length
    ? `<div class="popup-reasons">Не підходить: ${esc(c.ineligible_reasons.join(", "))}</div>`
    : "";

  const b = c.score_breakdown || {};
  const popupHtml = `
    <div class="popup-head">
      <span class="popup-title">#${c.final_rank} ${esc(c.name)} (${esc(c.code)})</span>
      <span class="popup-score">${c.auto_score} pts</span>
    </div>
    ${reasonsHtml}
    <div class="popup-meta">
      <div><strong>AI Rank:</strong> #${c.ai_rank ?? "—"} | <strong>Script Rank:</strong> #${c.auto_rank}</div>
      <div><strong>Breakdown (B/C/L/T/M):</strong> ${b.budget ?? 0}/${b.climate ?? 0}/${b.legal ?? 0}/${b.tax ?? 0}/${b.medicine ?? 0}</div>
      <div><strong>Оренда:</strong> ${esc(getRentSummary(c))} | <strong>Віза:</strong> ${esc(getVisaSummary(c))}</div>
      <div><strong>Клімат:</strong> ${esc(getWeatherSummary(c))}</div>
    </div>
    <button class="popup-btn" type="button" data-open-modal="${esc(c.code)}">Повні деталі</button>
  `;

  marker.bindPopup(popupHtml, { maxWidth: 290 });
  marker.on("popupopen", () => {
    const btn = document.querySelector(`[data-open-modal="${c.code}"]`);
    if (btn) {
      btn.addEventListener("click", () => {
        marker.closePopup();
        openModal(c);
      });
    }
  });

  return marker;
}

function renderObjectSection(title, obj) {
  if (!obj || typeof obj !== "object") return "";
  const entries = Object.entries(obj).filter(([, v]) => v !== "" && v != null);
  if (!entries.length) return "";

  const rows = entries
    .map(([k, v]) => {
      const label = k.replace(/_/g, " ");
      if (typeof v === "object" && !Array.isArray(v)) {
        return renderObjectSection(`${title} — ${label}`, v);
      }
      return `<div class="kv-item"><strong class="kv-key">${esc(label)}:</strong> ${formatRichText(v)}</div>`;
    })
    .join("");

  // Avoid double-wrapping if nested sections returned directly
  if (!rows.includes('class="kv-item"')) return rows;

  return `
    <div class="section-block">
      <h3>${esc(title)}</h3>
      <div class="kv-list">${rows}</div>
    </div>
  `;
}

function openModal(c) {
  const b = c.score_breakdown || {};
  const w = c.weather || {};
  const nom = c.nomads_com?.reference_city_match || c.nomads_com?.top_cities?.[0];
  const num = c.numbeo || {};

  const eligBadge = c.eligible
    ? `<span class="badge badge-green">Eligible</span>`
    : `<span class="badge badge-red">Ineligible: ${esc((c.ineligible_reasons || []).join(", "))}</span>`;

  const rentDetails = [
    `Локальна оцінка: ${getRentSummary(c)}`,
    num.rent_1br_outside_eur != null || num.rent_1br_center_eur != null
      ? `Numbeo 1BR: €${Math.round(num.rent_1br_outside_eur ?? 0)}–€${Math.round(num.rent_1br_center_eur ?? 0)}`
      : null,
    nom?.rent_1br_center_usd_per_month != null
      ? `Nomads (${nom.name}): $${nom.rent_1br_center_usd_per_month}`
      : null,
  ]
    .filter(Boolean)
    .join("<br/>");

  modalContentEl.innerHTML = `
    <div class="modal-header">
      <span class="badge badge-gold">Final #${c.final_rank}</span>
      <h2>${esc(c.name)} (${esc(c.code)})</h2>
      ${eligBadge}
      <span class="badge badge-blue">Script Score: ${c.auto_score}</span>
      <span class="badge badge-blue">AI Rank: #${c.ai_rank ?? "—"}</span>
    </div>

    <div class="breakdown-row">
      <div class="brk-box"><div class="brk-label">Budget</div><div class="brk-val">${b.budget ?? 0}</div></div>
      <div class="brk-box"><div class="brk-label">Climate</div><div class="brk-val">${b.climate ?? 0}</div></div>
      <div class="brk-box"><div class="brk-label">Legal</div><div class="brk-val">${b.legal ?? 0}</div></div>
      <div class="brk-box"><div class="brk-label">Tax</div><div class="brk-val">${b.tax ?? 0}</div></div>
      <div class="brk-box"><div class="brk-label">Medicine</div><div class="brk-val">${b.medicine ?? 0}</div></div>
      <div class="brk-box"><div class="brk-label">Low Budget</div><div class="brk-val">${c.low_budget_country ? "Yes" : "No"}</div></div>
    </div>

    <div class="param-grid">
      <div class="param-card">
        <h4>Робота та легалізація</h4>
        <p>${formatRichText(c.work_strategy)}</p>
      </div>
      <div class="param-card">
        <h4>Податки (UA ФОП + локальні)</h4>
        <p>${formatRichText(c.ua_fop_and_local_taxes)}</p>
      </div>
      <div class="param-card">
        <h4>Оренда 1BR</h4>
        <p>${rentDetails}<br/><span style="color:#94a3b8">${formatRichText(c.housing_rent)}</span></p>
      </div>
      <div class="param-card">
        <h4>Клімат (${esc(w.reference_city || "")})</h4>
        <p>
          Середня: <strong>${w.annual_mean_c ?? "—"}°C</strong> |
          Зима: <strong>${w.winter_djf_c?.mean ?? "—"}°C</strong> |
          Літо: <strong>${w.summer_jja_c?.mean ?? "—"}°C</strong><br/>
          Опалення (&lt;15°C): <strong>${w.heating_months_below_15c ?? "—"} міс.</strong> |
          Вологість: <strong>${w.humidity_annual_pct ?? "—"}%</strong>
        </p>
      </div>
      <div class="param-card">
        <h4>Віза для UA та статус</h4>
        <p>
          Віза UA: <strong>${esc(getVisaSummary(c))}</strong><br/>
          EU: <strong>${c.is_eu ? "Так" : "Ні"}</strong> |
          Тимчасовий захист: <strong>${c.has_temporary_protection ? "Так" : "Ні"}</strong><br/>
          Військовий облік: <strong>${c.requires_military_deregistration ? "Потрібне зняття" : "Не критично"}</strong>
        </p>
      </div>
      <div class="param-card">
        <h4>Середовище та побут</h4>
        <p>
          Англійська: ${formatRichText(c.english_level)}<br/>
          Природа: ${formatRichText(c.nature)}<br/>
          Релігія: <strong>${esc(c.main_religion ?? "—")}</strong> (${c.main_religion_pct ?? "—"}%)<br/>
          Доставка ліків: <strong>${esc(c.medicine_delivery_tier ?? "—")}</strong>
        </p>
      </div>
    </div>

    ${c.spiritual_teacher ? `<div class="section-block"><h3>Культурний / духовний контекст</h3><p style="margin:0;font-size:13px;line-height:1.5">${formatRichText(c.spiritual_teacher)}</p></div>` : ""}
    ${renderObjectSection("UA ФОП та бюджет 2026", c.ua_fop_tax_budget_2026)}
    ${renderObjectSection("Захист, побут та умови 2026", c.protection_and_aid_2026)}
    ${renderObjectSection("Базовий бюджет (Fallback)", c.fallback_budget)}
    ${renderObjectSection("Портали житла", c.housing_portals)}
    ${renderObjectSection("Нотатки з гайдів", c.telegram_guide_notes)}
  `;

  modalEl.classList.remove("hidden");
}

function closeModal() {
  modalEl.classList.add("hidden");
}

modalCloseBtn.addEventListener("click", closeModal);
modalEl.addEventListener("click", (e) => {
  if (e.target === modalEl) closeModal();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeModal();
});

function setViewMode(onlyTop3) {
  showingOnlyTop3 = onlyTop3;
  onlyTop3Btn.classList.toggle("active", onlyTop3);
  fitAllBtn.classList.toggle("active", !onlyTop3);

  if (onlyTop3) {
    if (map.hasLayer(otherLayer)) map.removeLayer(otherLayer);
    countEl.textContent = "Топ-3 країни";
    if (top3Bounds) {
      map.fitBounds(top3Bounds, { padding: [110, 110], maxZoom: 5 });
    }
  } else {
    if (!map.hasLayer(otherLayer)) otherLayer.addTo(map);
    countEl.textContent = `${allCountries.length} країн`;
    if (allBounds) {
      map.fitBounds(allBounds, { padding: [55, 55] });
    }
  }
}

onlyTop3Btn.addEventListener("click", () => setViewMode(true));
fitAllBtn.addEventListener("click", () => setViewMode(false));

async function init() {
  const res = await fetch("/api/countries");
  const data = await res.json();
  allCountries = data.countries || [];
  const top3Set = new Set(data.top3_codes || []);

  countEl.textContent = `${allCountries.length} країн`;

  const latLngs = [];
  allCountries.forEach((c) => {
    const coords = c.weather?.coordinates;
    if (!coords) return;
    latLngs.push([coords.lat, coords.lon]);

    if (top3Set.has(c.code)) {
      renderTop3Marker(c);
    } else {
      renderScoreMarker(c);
    }
  });

  if (latLngs.length) {
    allBounds = L.latLngBounds(latLngs);
    const top3Coords = allCountries
      .filter((c) => top3Set.has(c.code))
      .map((c) => [c.weather.coordinates.lat, c.weather.coordinates.lon]);
    if (top3Coords.length) {
      top3Bounds = L.latLngBounds(top3Coords);
      map.fitBounds(top3Bounds, { padding: [110, 110], maxZoom: 5 });
    } else {
      map.fitBounds(allBounds, { padding: [55, 55] });
    }
  }

  // Render Top-3 quick bar
  const top3 = allCountries.filter((c) => top3Set.has(c.code));
  top3BarEl.innerHTML = top3
    .map(
      (c) => `
      <button class="top3-pill" type="button" data-fly="${esc(c.code)}">
        <span class="rank-chip">#${c.final_rank}</span>
        <span>${esc(c.name)}</span>
        <span class="score-chip">${c.auto_score}</span>
      </button>
    `
    )
    .join("");

  top3BarEl.querySelectorAll("[data-fly]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const code = btn.getAttribute("data-fly");
      const country = allCountries.find((x) => x.code === code);
      if (!country) return;
      const { lat, lon } = country.weather.coordinates;
      map.flyTo([lat, lon], 6, { duration: 0.6 });
      openModal(country);
    });
  });
}

init().catch((err) => {
  console.error("Failed to load countries:", err);
});
