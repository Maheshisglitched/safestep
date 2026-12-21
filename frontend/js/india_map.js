"use strict";
// Interactive All-India Map with all 36 States/UTs and 725 districts.
// Uses the bundled local Leaflet library + live Open-Meteo lookup for non-monitored districts.
(function () {
  let indiaData = null;
  let indiaMap = null;
  let markerLayer = null;
  let focusMarker = null;
  let selectedStateId = "";
  let selectedDistrict = "";

  const MONITORED_ALIASES = {
    "new delhi": "delhi",
    delhi: "delhi",
    "mumbai city": "mumbai",
    "mumbai suburban": "mumbai",
    mumbai: "mumbai",
    pune: "pune",
    nashik: "nashik",
    dhule: "dhule",
    jalgaon: "jalgaon",
    nagpur: "nagpur",
    "chhatrapati sambhajinagar": "sambhajinagar",
    aurangabad: "sambhajinagar",
  };

  function matchMonitored(name, stateName, monitored) {
    const clean = String(name || "").trim().toLowerCase();
    const alias = MONITORED_ALIASES[clean];
    if (alias && monitored.some((m) => m.id === alias)) {
      if (alias === "delhi" || String(stateName || "").toLowerCase().includes("maharashtra") || !stateName) {
        return alias;
      }
    }
    const exact = monitored.find((m) => m.name.toLowerCase() === clean);
    return exact ? exact.id : null;
  }

  async function ensureRegions() {
    if (indiaData) return indiaData;
    const res = await fetch("/api/india/regions", { cache: "no-store", signal: AbortSignal.timeout(10000) });
    if (!res.ok) throw new Error("Could not load India states and districts");
    indiaData = await res.json();
    return indiaData;
  }

  function renderWeatherCard(box, title, subtitle, payload, monitoredId, onSelectCity) {
    if (!payload) {
      box.innerHTML =
        "<strong>" +
        esc(title) +
        "</strong>" +
        (subtitle ? "<small>" + esc(subtitle) + "</small>" : "") +
        '<p class="subtle">Select a district or state to view live Open-Meteo weather.</p>';
      return;
    }
    if (payload.error) {
      box.innerHTML =
        "<strong>" +
        esc(title) +
        "</strong><small>" +
        esc(subtitle) +
        '</small><p class="notice">' +
        esc(payload.error) +
        "</p>";
      return;
    }
    if (payload.loading) {
      box.innerHTML =
        "<strong>" +
        esc(title) +
        "</strong><small>" +
        esc(subtitle) +
        '</small><p class="subtle">Fetching live weather from Open-Meteo…</p>';
      return;
    }
    const m = payload.metrics || {};
    const tVal = Number.isFinite(m.temperature_c) ? Number(m.temperature_c).toFixed(1) + "°C" : "—";
    const fVal = Number.isFinite(m.apparent_temperature_c)
      ? Number(m.apparent_temperature_c).toFixed(1) + "°C"
      : "—";
    const hVal = Number.isFinite(m.humidity_pct) ? Math.round(m.humidity_pct) + "%" : "—";
    const wVal = Number.isFinite(m.wind_kmh) ? Number(m.wind_kmh).toFixed(1) + " km/h" : "—";
    const rVal = Number.isFinite(m.precipitation_mm) ? Number(m.precipitation_mm).toFixed(1) + " mm" : "—";
    box.innerHTML =
      '<div class="india-weather-head">' +
      "<div><strong>" +
      esc(payload.name || title) +
      "</strong><small>" +
      esc(payload.state || subtitle) +
      " · " +
      esc(payload.lat + "°N, " + payload.lon + "°E") +
      "</small></div>" +
      '<div class="india-temp">' +
      esc(tVal) +
      "</div></div>" +
      '<div class="india-stats">' +
      "<span>Feels " +
      esc(fVal) +
      "</span><span>Humidity " +
      esc(hVal) +
      "</span><span>Wind " +
      esc(wVal) +
      "</span><span>Rain " +
      esc(rVal) +
      "</span></div>" +
      '<div class="india-meta">' +
      esc(payload.data_source || "Open-Meteo") +
      (payload.cached ? " (cached)" : "") +
      (payload.observed_at ? " · " + esc(payload.observed_at.replace("T", " ")) + " IST" : "") +
      "</div>" +
      (monitoredId
        ? '<button type="button" class="primary full india-open-city" id="indiaOpenMonitored">Open full SafeStep risk dashboard</button>'
        : "");
    const openBtn = $("indiaOpenMonitored");
    if (openBtn && monitoredId) {
      openBtn.onclick = () => onSelectCity(monitoredId);
    }
  }

  function destroyMap() {
    if (indiaMap) {
      try {
        indiaMap.remove();
      } catch {}
      indiaMap = null;
      markerLayer = null;
      focusMarker = null;
    }
  }

  function initLeafletMap(container, data, onPickState, onPickMonitored) {
    if (!window.L) {
      container.innerHTML =
        '<div class="notice">Interactive map library unavailable. Use the State &amp; District selector on the right.</div>';
      return null;
    }
    const map = L.map(container, {
      zoomControl: true,
      minZoom: 4,
      maxZoom: 12,
      worldCopyJump: false,
    }).setView([22.35, 79.08], 5);

    L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
      {
        attribution: "Tiles &copy; Esri &mdash; Source: Esri, TomTom, Garmin, FAO, NOAA, USGS",
        maxZoom: 18,
      },
    ).addTo(map);

    const layer = L.layerGroup().addTo(map);

    // Plot all 36 States and Union Territories
    for (const st of data.regions) {
      const isUT = st.type === "Union Territory";
      const marker = L.circleMarker([st.lat, st.lon], {
        radius: isUT ? 6 : 7.5,
        color: "#0f2342",
        weight: 1.5,
        fillColor: isUT ? "#f59e0b" : "#0ea5a4",
        fillOpacity: 0.9,
      });
      marker.bindTooltip(
        "<strong>" + esc(st.name) + "</strong><br>" + st.district_count + " districts · " + esc(st.type),
        { direction: "top", offset: [0, -6] },
      );
      marker.on("click", () => onPickState(st.id, true));
      marker.addTo(layer);
    }

    // Highlight SafeStep's 8 monitored cities
    for (const loc of data.monitored_locations || []) {
      const m = L.circleMarker([loc.lat, loc.lon], {
        radius: 9,
        color: "#ffffff",
        weight: 2.2,
        fillColor: "#2258d4",
        fillOpacity: 1,
      });
      m.bindTooltip(
        "<strong>" + esc(loc.name) + "</strong><br>Monitored SafeStep city",
        { direction: "top", offset: [0, -7] },
      );
      m.on("click", () => onPickMonitored(loc.id));
      m.addTo(layer);
    }

    markerLayer = layer;
    indiaMap = map;
    setTimeout(() => map.invalidateSize(), 120);
    return map;
  }

  window.renderIndiaAtlas = async function renderIndiaAtlas(contentEl, sheetEl, opts) {
    const { currentCity, monitoredLocations, onSelectCity } = opts;
    sheetEl.classList.add("atlas-wide");
    contentEl.innerHTML = '<div class="india-loading">Loading all Indian states and districts…</div>';

    let data;
    try {
      data = await ensureRegions();
    } catch {
      contentEl.innerHTML =
        '<p class="notice">Could not load the India states &amp; districts dataset. Please retry.</p>';
      return;
    }

    const monitored = data.monitored_locations || monitoredLocations || [];
    const currentLoc = monitored.find((l) => l.id === currentCity) || monitored[0];
    if (!selectedStateId && currentLoc) {
      const match = data.regions.find(
        (r) =>
          r.name.toLowerCase() === currentLoc.state.toLowerCase() ||
          r.name.toLowerCase().includes(currentLoc.state.toLowerCase().replace(" (nct)", "")),
      );
      selectedStateId = match ? match.id : data.regions[0]?.id || "";
    }

    contentEl.innerHTML =
      '<div class="india-summary">' +
      "<span><strong>" +
      data.total_states_uts +
      "</strong> States &amp; UTs</span>" +
      "<span><strong>" +
      data.total_districts +
      "</strong> Districts</span>" +
      '<span class="india-legend"><i class="dot-state"></i>State</span>' +
      '<span class="india-legend"><i class="dot-ut"></i>UT</span>' +
      '<span class="india-legend"><i class="dot-mon"></i>Monitored city</span>' +
      "</div>" +
      '<div class="india-layout">' +
      '<div class="india-map-wrap">' +
      '<div id="indiaMapCanvas" class="india-map" role="region" aria-label="Interactive map of India"></div>' +
      '<div id="indiaWeatherBox" class="india-weather-card"></div>' +
      "</div>" +
      '<div class="india-side">' +
      '<label class="india-label" for="indiaSearch">Search any state or district</label>' +
      '<input id="indiaSearch" type="search" placeholder="e.g. Pune, Jaipur, Guwahati, Leh…" autocomplete="off" />' +
      '<label class="india-label" for="indiaStateSelect">State / Union Territory</label>' +
      '<select id="indiaStateSelect"></select>' +
      '<div id="indiaDistrictHeading" class="india-dist-head"></div>' +
      '<div id="indiaDistrictGrid" class="india-districts"></div>' +
      "</div>" +
      "</div>" +
      '<div class="india-monitored-bar">' +
      '<span class="subtle">Monitored SafeStep cities:</span>' +
      '<div class="india-quick-cities">' +
      monitored
        .map(
          (p) =>
            '<button type="button" class="' +
            (p.id === currentCity ? "primary" : "") +
            '" data-quick-city="' +
            esc(p.id) +
            '">' +
            esc(p.name) +
            "</button>",
        )
        .join("") +
      "</div>" +
      "</div>";

    const stateSelect = $("indiaStateSelect");
    const searchInput = $("indiaSearch");
    const distHead = $("indiaDistrictHeading");
    const distGrid = $("indiaDistrictGrid");
    const weatherBox = $("indiaWeatherBox");

    stateSelect.innerHTML = data.regions
      .map(
        (r) =>
          '<option value="' +
          esc(r.id) +
          '">' +
          esc(r.name) +
          " (" +
          r.district_count +
          ")</option>",
      )
      .join("");
    stateSelect.value = selectedStateId;

    async function lookupDistrict(districtName, st, coords) {
      selectedDistrict = districtName;
      const monId = matchMonitored(districtName, st.name, monitored);
      renderWeatherCard(weatherBox, districtName, st.name, { loading: true }, monId, onSelectCity);

      const q = new URLSearchParams({ name: districtName, state: st.name });
      if (coords && Number.isFinite(coords.lat) && Number.isFinite(coords.lon)) {
        q.set("lat", coords.lat);
        q.set("lon", coords.lon);
      }
      try {
        const res = await fetch("/api/india/weather?" + q, {
          cache: "no-store",
          signal: AbortSignal.timeout(10000),
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          throw new Error(err.detail || "Live weather unavailable.");
        }
        const payload = await res.json();
        if (selectedDistrict !== districtName) return;
        renderWeatherCard(weatherBox, districtName, st.name, payload, monId, onSelectCity);
        if (indiaMap && Number.isFinite(payload.lat) && Number.isFinite(payload.lon)) {
          if (focusMarker) focusMarker.remove();
          focusMarker = L.circleMarker([payload.lat, payload.lon], {
            radius: 10,
            color: "#ffffff",
            weight: 2.5,
            fillColor: "#e11d48",
            fillOpacity: 0.95,
          })
            .bindTooltip("<strong>" + esc(payload.name) + "</strong><br>" + esc(st.name))
            .addTo(indiaMap);
          indiaMap.flyTo([payload.lat, payload.lon], 7, { duration: 0.55 });
        }
      } catch (e) {
        if (selectedDistrict !== districtName) return;
        renderWeatherCard(
          weatherBox,
          districtName,
          st.name,
          { error: e.message || "Could not fetch live weather." },
          monId,
          onSelectCity,
        );
      }
    }

    function renderDistricts(query = "") {
      const q = query.trim().toLowerCase();
      if (q) {
        const hits = [];
        for (const st of data.regions) {
          if (st.name.toLowerCase().includes(q) || st.capital.toLowerCase().includes(q)) {
            hits.push({ label: st.name + " · Capital: " + st.capital, district: st.capital, state: st, isState: true });
          }
          for (const d of st.districts) {
            if (d.toLowerCase().includes(q)) {
              hits.push({ label: d, sub: st.name, district: d, state: st, isState: false });
            }
          }
        }
        distHead.textContent = hits.length + " matching result" + (hits.length === 1 ? "" : "s");
        distGrid.innerHTML =
          hits
            .slice(0, 80)
            .map((h, idx) => {
              const monId = matchMonitored(h.district, h.state.name, monitored);
              return (
                '<button type="button" class="india-dist-btn' +
                (monId ? " monitored" : "") +
                '" data-hit="' +
                idx +
                '"><span>' +
                esc(h.label) +
                "</span>" +
                (h.sub ? "<small>" + esc(h.sub) + "</small>" : "") +
                "</button>"
              );
            })
            .join("") || '<p class="subtle">No matching state or district found.</p>';
        distGrid.querySelectorAll("[data-hit]").forEach((btn) => {
          btn.onclick = () => {
            const h = hits[Number(btn.dataset.hit)];
            selectedStateId = h.state.id;
            stateSelect.value = h.state.id;
            lookupDistrict(
              h.district,
              h.state,
              h.isState ? { lat: h.state.lat, lon: h.state.lon } : null,
            );
          };
        });
        return;
      }

      const st = data.regions.find((r) => r.id === selectedStateId) || data.regions[0];
      if (!st) return;
      distHead.innerHTML =
        "<strong>" +
        esc(st.name) +
        "</strong> · " +
        st.district_count +
        " districts · Capital: " +
        esc(st.capital);
      distGrid.innerHTML = st.districts
        .map((d) => {
          const monId = matchMonitored(d, st.name, monitored);
          return (
            '<button type="button" class="india-dist-btn' +
            (monId ? " monitored" : "") +
            (selectedDistrict === d ? " active" : "") +
            '" data-district="' +
            esc(d) +
            '">' +
            esc(d) +
            (monId ? "<small>Monitored</small>" : "") +
            "</button>"
          );
        })
        .join("");
      distGrid.querySelectorAll("[data-district]").forEach((btn) => {
        btn.onclick = () => {
          distGrid.querySelectorAll(".active").forEach((el) => el.classList.remove("active"));
          btn.classList.add("active");
          lookupDistrict(btn.dataset.district, st, null);
        };
      });
    }

    function pickState(stateId, fetchCapital = true) {
      selectedStateId = stateId;
      stateSelect.value = stateId;
      searchInput.value = "";
      renderDistricts("");
      const st = data.regions.find((r) => r.id === stateId);
      if (st && indiaMap) {
        indiaMap.flyTo([st.lat, st.lon], 6, { duration: 0.45 });
      }
      if (st && fetchCapital) {
        lookupDistrict(st.capital, st, { lat: st.lat, lon: st.lon });
      }
    }

    stateSelect.onchange = () => pickState(stateSelect.value, true);
    searchInput.oninput = () => renderDistricts(searchInput.value);
    contentEl.querySelectorAll("[data-quick-city]").forEach((btn) => {
      btn.onclick = () => onSelectCity(btn.dataset.quickCity);
    });

    destroyMap();
    initLeafletMap($("indiaMapCanvas"), data, pickState, (id) => onSelectCity(id));
    renderDistricts("");

    const initialState = data.regions.find((r) => r.id === selectedStateId);
    if (initialState) {
      lookupDistrict(initialState.capital, initialState, {
        lat: initialState.lat,
        lon: initialState.lon,
      });
    }
  };

  window.closeIndiaAtlas = function closeIndiaAtlas(sheetEl) {
    destroyMap();
    sheetEl?.classList.remove("atlas-wide");
  };
})();
