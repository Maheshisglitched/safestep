"use strict";
const $ = (id) => document.getElementById(id);
const all = (selector) => document.querySelectorAll(selector);
const icon = (name) =>
  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><use href="/static/icons.svg#' +
  name +
  '"/></svg>';
const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
const uid = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(20)), (b) => b.toString(16).padStart(2, "0")).join("");
const prefix = "ss2:";
function read(key, fallback) {
  try {
    return JSON.parse(localStorage.getItem(prefix + key)) ?? fallback;
  } catch {
    return fallback;
  }
}
function save(key, data) {
  try {
    localStorage.setItem(prefix + key, JSON.stringify(data));
    return true;
  } catch {
    return false;
  }
}
async function api(path, body, method = body ? "POST" : "GET") {
  const res = await fetch("/api/" + path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: JSON.stringify(body),
    cache: "no-store",
    signal: AbortSignal.timeout(method === "GET" ? 15000 : 12000),
  });
  if (!res.ok) throw Object.assign(new Error("Request failed"), { code: res.status });
  return res.json();
}
const params = new URLSearchParams(location.search);
let lang = read("lang", "en"),
  role = read("role", "resident"),
  city = params.get("location") || read("city", "mumbai");
if (!["en", "hi", "mr"].includes(lang)) lang = "en";
let t = UI_TEXT[lang];
if (!Object.hasOwn(t.roleLabels, role)) role = "resident";
let mode = params.get("mode") === "simulated" ? "simulated" : "live",
  places = [],
  plan = null,
  currentSheet = "",
  offline = false,
  version = 0,
  expiryTimer,
  toastTimer,
  selectedHelp,
  lastPlan,
  alerts;
const device = read("device", uid());
save("device", device);
const prefs = read("prefs", {});
const sky = new Atmosphere($("sky"));
const reduced = matchMedia("(prefers-reduced-motion:reduce)");
const place = () => places.find((l) => l.id === city);
const key = () => ["plan", city, mode, lang, role].join(":");
const demo = () => mode === "simulated";
const hm = (v) =>
  v
    ? new Date(v).toLocaleString("en-IN", {
        timeZone: "Asia/Kolkata",
        day: "numeric",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      }) + " IST"
    : "—";
const valid = (p) =>
  p && !p.stale && p.risk_level !== "Data unavailable" && Date.parse(p.expires_at) > Date.now();
const num = (n) => (Number.isFinite(n) ? Number(n.toFixed(1)) : "—");
function toast(msg) {
  $("toast").textContent = msg;
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").hidden = true), 4500);
}
function labels() {
  t = UI_TEXT[lang];
  document.documentElement.lang = lang;
  $("language").value = lang;
  if ($("rearm")) $("rearm").textContent = t.enable;
  all("[data-t]").forEach((e) => (e.textContent = t[e.dataset.t]));
  $("roleSelect").innerHTML = Object.entries(t.roleLabels)
    .map(([id, name]) => '<option value="' + id + '">' + name + "</option>")
    .join("");
  $("roleSelect").value = role;
  const reportDefs = [
    ["water_logging", "waves"],
    ["no_water", "droplet"],
    ["smoke", "cloud-fog"],
    ["extreme_heat", "thermometer-sun"],
    ["earthquake", "activity"],
    ["cyclone", "wind"],
    ["landslide", "triangle-alert"],
    ["wildfire", "triangle-alert"],
    ["tsunami", "waves"],
    ["lightning", "cloud-rain"],
    ["cold_wave", "wind"],
    ["dust_storm", "wind"],
  ];
  $("reports").innerHTML = reportDefs
    .filter(([id]) => t.repLabels[id])
    .map(
      ([id, ico]) =>
        '<button data-report="' + id + '">' + icon(ico) + t.repLabels[id] + "</button>",
    )
    .join("");
  const needDefs = [
    ["medical", "heart-pulse"],
    ["rescue", "waves"],
    ["earthquake", "activity"],
    ["cyclone", "wind"],
    ["landslide", "triangle-alert"],
    ["fire", "triangle-alert"],
    ["tsunami", "waves"],
    ["lightning", "cloud-rain"],
    ["heatwave", "thermometer-sun"],
    ["water", "droplet"],
    ["shelter", "house"],
    ["cold_wave", "wind"],
    ["smog", "cloud-fog"],
    ["dust_storm", "wind"],
    ["supplies", "life-buoy"],
    ["other", "messages-square"],
  ];
  $("needs").innerHTML = needDefs
    .map(
      ([id, ico]) =>
        '<button data-need="' + id + '">' + icon(ico) + (t[id] || id) + "</button>",
    )
    .join("");
  $("locationSelect").setAttribute("aria-label", t.location);
  $("roleSelect").setAttribute("aria-label", t.role);
  for (const b of all("[data-open]")) b.setAttribute("aria-label", t[b.dataset.open]);
}
function effects() {
  document.documentElement.classList.toggle("larger", !!prefs.larger);
  document.body.classList.toggle("contrast", !!prefs.contrast);
  const still = reduced.matches || !!prefs.motion;
  $("pause").innerHTML = icon(still ? "play" : "pause");
  $("pause").setAttribute("aria-label", still ? "Play weather effects" : t.motion);
  $("pause").hidden = reduced.matches;
  sky.update(valid(plan) ? plan.metrics : {}, city, still, place()?.state || "");
}
function display(data, loading = false) {
  clearTimeout(expiryTimer);
  const active = valid(data);
  plan = active ? data : null;
  const m = plan?.metrics || {},
    kind = conditions(m);
  const expired = data?.expires_at && Date.parse(data.expires_at) <= Date.now();
  const inactive = t[data?.status] || (expired ? t.expired : t.unknown);
  const source = demo()
    ? t.modeDemo
    : offline
      ? t.offline
      : data?.data_source === "cached"
        ? t.cached
        : active
          ? t.modeLive
          : t.unknown;
  const locName = place()?.name || city;
  const checkingMsg = t.checkingIn + " " + locName + "…";
  $("source").textContent = loading ? checkingMsg : source;
  $("temp").innerHTML = num(m.temperature_c) + "<sup>°C</sup>";
  $("condition").textContent = loading ? checkingMsg : t[kind];
  $("feels").textContent = active
    ? t.feels + " " + num(m.apparent_temperature_c) + "°C"
    : demo()
      ? t.sim
      : t.live;
  $("stamp").textContent = place()?.name + "  ·  " + hm(data?.observed_at);
  $("metrics").innerHTML = [
    ["cloud-rain", t.skyRain, m.rain_mm_next_6h, "mm"],
    ["droplets", t.humid, m.humidity_pct, "%"],
    ["wind", t.speed, m.wind_kmh, "km/h"],
    ["cloud-fog", "PM2.5 · 24h", m.pm2_5_24h_avg_ugm3, "µg/m³"],
    ["wind-arrow-down", t.gusts, m.wind_gust_kmh, "km/h"],
  ]
    .map(
      ([ico, label, value, unit]) =>
        '<div class="metric"><i class="tile">' +
        icon(ico) +
        "</i><div><span>" +
        label +
        "</span><strong>" +
        num(value) +
        "</strong> <small>" +
        unit +
        "</small></div></div>",
    )
    .join("");
  $("planCard").dataset.level = plan?.risk_level || "";
  $("riskIcon").innerHTML = icon(
    !active ? "circle-help" : plan.risk_level === "Low" ? "shield-check" : "triangle-alert",
  );
  $("risk").hidden = !active;
  $("risk").textContent = t[plan?.risk_level] || "";
  const label = plan?.headline.split(" — ").slice(1).join(" — ");
  $("riskHeadline").textContent = active
    ? plan.primary_hazard === "flash_flood"
      ? t.flood
      : plan.primary_hazard === "general"
        ? t.general
        : label || plan.headline
    : loading
      ? checkingMsg
      : inactive;
  $("verificationBanner").textContent = loading
    ? ""
    : active
      ? verification(plan)
      : demo()
        ? t.startDemo
        : t.refresh;
  if (!loading && !active && !demo()) {
    const retryBtn = document.createElement("button");
    retryBtn.type = "button";
    retryBtn.className = "link";
    retryBtn.style.marginLeft = "8px";
    retryBtn.textContent = t.retry;
    retryBtn.onclick = () => loadPlan(true);
    $("verificationBanner").append(retryBtn);
  }
  if (active && demo())
    $("verificationBanner").textContent = t.sim + " · " + $("verificationBanner").textContent;
  $("until").textContent = active ? t.until + " · " + hm(plan.expires_at) : t.unknown;
  document.querySelector("[data-open=why]").hidden = !active;
  $("actionBox").hidden = !active;
  $("checkinCard").hidden = !active || !["High", "Severe"].includes(plan.risk_level);
  if (lastPlan !== plan?.plan_id) $("checkinStatus").textContent = "";
  lastPlan = plan?.plan_id;
  const actionMarkup = (plan?.actions || [])
    .map(
      (a, i) =>
        '<div class="action"><b>0' +
        (i + 1) +
        "</b><div>" +
        esc(a.text) +
        '</div><button class="round" data-say="' +
        i +
        '" aria-label="' +
        t.listen +
        " " +
        (i + 1) +
        '">' +
        icon("volume-2") +
        "</button></div>",
    )
    .join("");
  if ($("actionsGrid").dataset.last !== actionMarkup) {
    $("actionsGrid").innerHTML = actionMarkup;
    $("actionsGrid").dataset.last = actionMarkup;
  }
  if (!active) window.speechSynthesis?.cancel();
  if (active) {
    expiryTimer = setTimeout(
      () => {
        alerts.reconcile(null);
        display({ ...data, stale: true, status: "expired" });
      },
      Math.max(0, Date.parse(plan.expires_at) - Date.now() + 100),
    );
  }
  $("offlineBanner").hidden = !offline;
  if (offline) {
    $("offlineBanner").innerHTML =
      "<span>" +
      esc(t.offline + " · " + hm(data?.timestamp)) +
      '</span> <button type="button" class="link" id="retryBannerBtn">' +
      esc(t.retry) +
      "</button>";
    const rb = $("retryBannerBtn");
    if (rb) rb.onclick = () => loadPlan(true);
  }
  effects();
  if ($("sheet").open && currentSheet === "why") showSheet("why");
}
function verification(p) {
  return p.verified ? t.verified : p.status === "published" ? t.automated : t.unverified;
}
let activePlanRequest = null;
async function loadPlan(refresh = false, background = false) {
  if (!place()) return;
  const reqKey = [city, mode, lang, role, refresh && !demo()].join(":");
  if (activePlanRequest && activePlanRequest.key === reqKey) return activePlanRequest.promise;
  if (background && $("refreshLiveBtn").disabled) return;
  const seq = ++version,
    cacheKey = key();
  const sameView = plan && plan.location === city && plan.is_simulated === demo();
  if (!background) {
    $("refreshLiveBtn").disabled = true;
    $("refreshLiveBtn").classList.add("busy");
    if (sameView) {
      $("source").textContent = t.loading;
    } else if (!refresh) {
      display(null, true);
    }
  }
  const q = new URLSearchParams({ mode, location: city, role, lang, refresh: String(refresh && !demo()) });
  const run = (async () => {
    let data;
    try {
      data = await api("citizen/plan?" + q);
      if (data.location !== city || data.lang !== lang || data.role !== role || data.is_simulated !== demo())
        throw new Error("Mismatched plan");
      if (seq !== version) return;
      offline = false;
      save(cacheKey, data);
      // Every language and role shares the same cancellation/expiry boundary.
      save("latest:" + city + ":" + mode, [data.plan_id, data.status, data.expires_at]);
    } catch (e) {
      if (seq !== version) return;
      offline = true;
      data = read(cacheKey, null);
      const recent = read("latest:" + city + ":" + mode, []);
      if (data && (data.plan_id !== recent[0] || data.status !== recent[1] || data.expires_at !== recent[2]))
        data = null;
    } finally {
      if (activePlanRequest?.key === reqKey) activePlanRequest = null;
      if (seq === version) {
        $("refreshLiveBtn").disabled = false;
        $("refreshLiveBtn").classList.remove("busy");
      }
    }
    if (seq !== version) return;
    alerts.reconcile(data);
    display(data);
    if (!offline && data?.plan_id) remember(data);
  })();
  activePlanRequest = { key: reqKey, promise: run };
  return run;
}
function change() {
  if (!place()) return;
  history.replaceState(null, "", "/?" + new URLSearchParams({ mode, location: city }));
  $("locationSelect").value = city;
  if ($("cityLabel")) $("cityLabel").textContent = place().name;
  $("region").textContent = place().state;
  for (const id of ["live", "simulated"]) $(id).setAttribute("aria-pressed", String(id === mode));
  $("call112Btn").hidden = demo();
  if (demo()) $("call112Btn").removeAttribute("href");
  else $("call112Btn").href = "tel:112";
  if ($("callNdrfBtn")) {
    $("callNdrfBtn").hidden = demo();
    if (demo()) $("callNdrfBtn").removeAttribute("href");
    else $("callNdrfBtn").href = "tel:01124363260";
  }
  $("gpsLabel").hidden = demo();
  $("reportStatus").textContent = $("checkinStatus").textContent = $("verifiedReportsList").textContent = "";
  window.speechSynthesis?.cancel();
  save("city", city);
  save("lang", lang);
  save("role", role);
  loadPlan();
  loadReports();
  tracker();
}
function remember(p) {
  const list = read("history", []),
    id = p.plan_id + "-" + p.status;
  if (!list.some((r) => r.id === id)) {
    list.unshift({
      id,
      headline: p.headline,
      place: p.location_name,
      mode,
      status: p.status,
      at: Date.now(),
      until: p.expires_at,
      ack: false,
    });
    save("history", list.slice(0, 40));
    alerts.approved(p);
  }
  $("bell").classList.toggle(
    "unread",
    list.some((r) => !r.ack),
  );
}
function showSheet(name) {
  currentSheet = name;
  $("title").textContent = t[name];
  const content = $("content");
  if (name === "prefs") {
    content.innerHTML =
      ["motion", "contrast", "larger", "sound"]
        .map(
          (k) =>
            '<label class="toggle"><input type="checkbox" data-pref="' +
            k +
            '" ' +
            (prefs[k] ? "checked" : "") +
            ">" +
            t[k] +
            "</label>",
        )
        .join("") +
      '<button id="test" class="full">' +
      icon("volume-2") +
      t.test +
      '</button><button id="clean" class="full">' +
      t.clean +
      "</button><p>" +
      t.demo +
      '</p><div class="row"><a class="link" href="/coordinator">Coordinator ↗</a><a class="link" href="/volunteer">Volunteer ↗</a></div>';
    all("[data-pref]").forEach(
      (e) =>
        (e.onchange = () => {
          prefs[e.dataset.pref] = e.checked;
          save("prefs", prefs);
          effects();
          if (e.dataset.pref === "sound" && e.checked) alerts.preview();
        }),
    );
    $("test").onclick = () => alerts.preview();
    $("clean").onclick = () => {
      for (const k of Object.keys(localStorage))
        if (["plan:", "latest:", "history"].some((p) => k.startsWith(prefix + p))) localStorage.removeItem(k);
      $("bell").classList.remove("unread");
      $("sheet").close();
    };
  }
  if (name === "inbox") {
    const list = read("history", []);
    content.innerHTML =
      "<p>" +
      t.prototype +
      " · " +
      t.inbox +
      "</p>" +
      (list
        .map(
          (r, i) =>
            '<div class="item"><strong>' +
            esc(r.headline) +
            "</strong><small>" +
            (r.mode === "simulated" ? t.sim : t.live) +
            " · " +
            esc(r.status) +
            " · " +
            hm(r.at) +
            "</small><small>" +
            t.until +
            " · " +
            hm(r.until) +
            '</small><button class="link" data-ack="' +
            i +
            '" ' +
            (r.ack ? "disabled" : "") +
            ">" +
            (r.ack ? t.read : t.ack) +
            "</button></div>",
        )
        .join("") || t.none);
    all("[data-ack]").forEach(
      (b) =>
        (b.onclick = () => {
          const latest = read("history", []);
          latest.forEach((r) => {
            if (r.id === list[b.dataset.ack].id) r.ack = true;
          });
          save("history", latest);
          $("bell").classList.toggle(
            "unread",
            latest.some((r) => !r.ack),
          );
          showSheet(name);
        }),
    );
  }
  if (name === "why") {
    content.innerHTML = !valid(plan)
      ? t.unknown
      : "<h3>" +
        esc(plan.headline) +
        "</h3><p>" +
        verification(plan) +
        '</p><div class="notice">' +
        esc($("source").textContent) +
        " · " +
        hm(plan.observed_at) +
        "</div>" +
        plan.reasons.map((r) => '<div class="item">' + esc(r) + "</div>").join("") +
        "<p>" +
        t.skyRain +
        " · " +
        num(plan.metrics.rain_mm_next_6h) +
        " mm<br>24h · " +
        num(plan.metrics.rain_mm_24h) +
        " mm<br>PM2.5 · " +
        num(plan.metrics.pm2_5_24h_avg_ugm3) +
        " µg/m³<br>JJAS " +
        esc(plan.metrics.monsoon_year) +
        " · " +
        num(plan.metrics.monsoon_current_mm) +
        " mm / 10y " +
        num(plan.metrics.monsoon_10yr_avg_mm) +
        " mm</p>" +
        (plan.verified && plan.reviewer_note ? "<p>" + esc(plan.reviewer_note) + "</p>" : "") +
        "<p>" +
        t.area +
        "</p><p>" +
        t.demo +
        "</p>";
  }
  if (name === "atlas") {
    if (!$("sheet").open) $("sheet").showModal();
    if (window.renderIndiaAtlas) {
      window.renderIndiaAtlas(content, $("sheet"), {
        currentCity: city,
        monitoredLocations: places,
        onSelectCity: (cityId) => {
          city = cityId;
          change();
          $("sheet").close();
        },
      });
    }
    return;
  }
  if (name === "disasters") {
    if (!$("sheet").open) $("sheet").showModal();
    if (window.renderDisasterGuide) {
      window.renderDisasterGuide(content, $("sheet"), {
        lang,
        onOpenHelp: openHelp,
      });
    }
    return;
  }
  if (name === "resources") {
    content.innerHTML =
      '<p class="notice">' +
      t.demo +
      "</p><h3>" +
      t.authorities +
      "</h3><p>" +
      t.noPlaces +
      "</p>" +
      document.querySelector("main>section.row .group").outerHTML +
      '<button class="full" id="viewCity">' +
      icon("map") +
      t.map +
      "</button>";
    if (demo()) {
      const el = document.createElement("section");
      content.append(el);
      el.textContent = t.loading;
      api("citizen/practice-resources?location=" + encodeURIComponent(city))
        .then((data) => {
          el.innerHTML =
            "<h3>" +
            t.sim +
            " · " +
            esc(place().name) +
            "</h3>" +
            data.resources
              .map(
                (r) =>
                  '<div class="item"><strong>' +
                  t.sim +
                  " · " +
                  esc(r.name) +
                  " · " +
                  esc(r.kind) +
                  "</strong><p>" +
                  esc(r.description) +
                  "</p><small>" +
                  t.until +
                  " · " +
                  hm(r.expires_at) +
                  "</small></div>",
              )
              .join("");
          if (!data.resources.length) el.remove();
        })
        .catch(() => (el.textContent = t.unknown));
    }
    $("viewCity").onclick = () => showSheet("atlas");
  }
  if (!$("sheet").open) $("sheet").showModal();
}
// Offline outbox holds identifiers and categories only. Personal follow-up fields
// and GPS are never queued. Keep each item separately so retries cannot erase new work.
const queueKey = (id) => "outbox:" + id;
const queue = () =>
  Object.keys(localStorage)
    .filter((k) => k.startsWith(prefix + "outbox:"))
    .map((k) => read(k.slice(prefix.length), null))
    .filter(Boolean);
const inFlight = new Set();
function addRequest(id, cityId, kind, serverId) {
  const list = read("requests", []).filter((x) => x.id !== id);
  list.unshift({ id, city: cityId, kind, serverId, state: "Sent", at: Date.now() });
  save("requests", list.slice(0, 25));
}
async function send(item) {
  const { id, path, body, at } = item;
  if (inFlight.has(id)) return;
  inFlight.add(id);
  try {
    if (Date.now() - at > 30 * 60000) {
      localStorage.removeItem(prefix + queueKey(id));
      save("unsent", true);
      toast(t.failed);
      return;
    }
    const result = await api(path, body);
    localStorage.removeItem(prefix + queueKey(id));
    if (path === "help-requests") {
      addRequest(id, body.location, body.need_type, result.id);
      if (selectedHelp === id) {
        $("helpResultBanner").textContent = t.Sent + " · #" + result.id;
        $("helpDetailsForm").hidden = false;
      }
    } else if (body.location === city) {
      $(path === "reports" ? "reportStatus" : "checkinStatus").textContent =
        path === "reports"
          ? t.reportSent
          : t.checkinSaved + " · " + (body.status === "safe" ? t.imSafe : t.needHelpShort);
    }
  } catch (e) {
    let msg = t.failed;
    if (!e.code || e.code >= 500) {
      if (save(queueKey(id), item))
        msg = path === "help-requests" ? t.notSent : path === "reports" ? t.reportQueued : t.checkinQueued;
    } else {
      localStorage.removeItem(prefix + queueKey(id));
      if (e.code === 429 && path === "reports") msg = t.reportLimit;
      if (Date.now() - at > 10000) save("unsent", true);
    }
    if (path === "help-requests") {
      if (selectedHelp === id) $("helpResultBanner").textContent = msg;
    } else if (body.location === city)
      $(path === "reports" ? "reportStatus" : "checkinStatus").textContent = msg;
  } finally {
    inFlight.delete(id);
    tracker();
  }
}
function submit(path, extra) {
  const id = uid(),
    at = Date.now(),
    body = { location: city, ...extra };
  if (path === "help-requests") {
    body.reported_at = new Date(at).toISOString();
    body.client_request_id = id;
    selectedHelp = id;
    $("chooseHelp").hidden = true;
    $("helpResultBanner").textContent = t.loading;
  } else {
    body.device_id = device;
    if (path === "reports") {
      body.client_report_id = id;
      body.is_simulated = demo();
    } else
      for (const q of queue())
        if (q.path === path && q.body.plan_id === body.plan_id)
          localStorage.removeItem(prefix + queueKey(q.id));
  }
  return send({ id, path, body, at });
}
function openHelp() {
  selectedHelp = null;
  $("helpDetailsForm").reset();
  $("helpDetailsForm").hidden = true;
  $("detailsStatus").textContent = $("helpResultBanner").textContent = "";
  $("requestPlace").textContent = place().name + " · " + t.prototype;
  $("chooseHelp").hidden = false;
  $("helpModal").showModal();
}
$("helpDetailsForm").onsubmit = async (e) => {
  e.preventDefault();
  const f = e.target,
    b = f.querySelector("button"),
    id = selectedHelp;
  const r = read("requests", []).find((x) => x.id === id);
  if (!r) return;
  const patch = { client_request_id: id, ...Object.fromEntries(new FormData(f)) };
  b.disabled = true;
  $("detailsStatus").textContent = t.loading;
  try {
    if ($("gps").checked && !demo()) {
      const pos = await new Promise((ok, no) =>
        navigator.geolocation.getCurrentPosition(ok, no, { timeout: 8000 }),
      );
      Object.assign(patch, {
        latitude: pos.coords.latitude,
        longitude: pos.coords.longitude,
        gps_accuracy_m: pos.coords.accuracy,
      });
    }
    if (selectedHelp !== id || !$("helpModal").open) return;
    await api("help-requests/" + r.serverId + "/details", patch, "PATCH");
    if (selectedHelp === id) {
      f.hidden = true;
      f.reset();
      $("detailsStatus").textContent = t.detailsSaved;
    }
  } catch {
    if (selectedHelp === id) $("detailsStatus").textContent = t.failed;
  } finally {
    b.disabled = false;
  }
};
function tracker() {
  const q = queue(),
    past = read("requests", []);
  const totalCount = q.length + past.slice(0, 8).length;
  $("tracker").hidden = !q.length && !past.length && !read("unsent", false);
  if ($("reqCount")) $("reqCount").textContent = String(totalCount);
  const list = $("requestList");
  list.replaceChildren();
  if (read("unsent", false)) {
    const notice = document.createElement("button");
    notice.textContent = t.failed + " · " + t.close;
    notice.onclick = () => {
      save("unsent", false);
      tracker();
    };
    list.append(notice);
  }
  function makeRow(label, state, fn) {
    const row = document.createElement("div");
    row.className = "item row";
    const text = document.createElement("span");
    text.textContent = label + " · " + state;
    row.append(text);
    if (fn) {
      const btn = document.createElement("button");
      btn.textContent = t.cancel;
      btn.onclick = async () => {
        btn.disabled = true;
        try {
          await fn();
        } catch {
          toast(t.failed);
        } finally {
          tracker();
        }
      };
      row.append(btn);
    }
    list.append(row);
  }
  for (const item of q)
    makeRow(item.body.location + " · " + item.path, t.notSent, () => {
      if (!inFlight.has(item.id)) localStorage.removeItem(prefix + queueKey(item.id));
    });
  for (const r of past.slice(0, 8)) {
    const cancel = async () => {
      await api("help-requests/" + encodeURIComponent(r.id) + "/cancel", {}, "POST");
      const latest = read("requests", []);
      const match = latest.find((v) => v.id === r.id);
      if (match) match.state = "Cancelled";
      save("requests", latest);
    };
    makeRow(
      "#" + r.serverId + " · " + r.city + " · " + t[r.kind],
      (t[r.state] || r.state) + (r.stale ? " · " + t.offline : ""),
      ["Cancelled", "Resolved"].includes(r.state) ? null : cancel,
    );
  }
}
let syncing = false;
async function sync() {
  if (syncing) return;
  syncing = true;
  try {
    for (const q of queue()) await send(q);
    for (const r of read("requests", []).slice(0, 8)) {
      if (["Cancelled", "Resolved"].includes(r.state)) continue;
      let state;
      try {
        state = (await api("help-requests/" + encodeURIComponent(r.id) + "/status")).status_label;
      } catch {}
      const list = read("requests", []),
        match = list.find((x) => x.id === r.id);
      if (!match || match.state === "Cancelled") continue;
      if (state) match.state = state;
      match.stale = !state;
      save("requests", list);
    }
    tracker();
  } finally {
    syncing = false;
  }
}
async function loadReports() {
  const c = city,
    simulated = demo();
  try {
    const data = await api(
      "citizen/reports?location=" + encodeURIComponent(c) + "&is_simulated=" + simulated,
    );
    if (c !== city || demo() !== simulated) return;
    $("verifiedReportsList").innerHTML =
      data.reports
        .map(
          (r) => '<div class="item">' + esc(t.repLabels[r.report_type]) + " · " + hm(r.created_at) + "</div>",
        )
        .join("") || t.noVerifiedReports;
  } catch {
    if (c === city) $("verifiedReportsList").textContent = t.unknown;
  }
}
async function init() {
  if ("serviceWorker" in navigator)
    navigator.serviceWorker.register("/sw.js").catch(() => toast("Offline mode unavailable"));
  all("[data-ico]").forEach((e) => (e.innerHTML = icon(e.dataset.ico)));
  labels();
  alerts = startLocalAlerts();
  watchIndicator();
  effects();
  all("[data-close]").forEach((b) => (b.onclick = () => b.closest("dialog").close()));
  all("[data-open]").forEach((b) => (b.onclick = () => showSheet(b.dataset.open)));
  $("sheet").onclose = () => {
    window.closeIndiaAtlas?.($("sheet"));
    $("content").replaceChildren();
    currentSheet = "";
  };
  $("helpModal").onclose = () => {
    $("helpDetailsForm").reset();
    selectedHelp = null;
  };
  $("pause").onclick = () => {
    prefs.motion = !prefs.motion;
    save("prefs", prefs);
    effects();
  };
  reduced.addEventListener("change", effects);
  $("openHelpBtn").disabled = true;
  try {
    places = (await api("locations")).locations;
    save("places", places);
  } catch {
    places = read("places", []);
  }
  if (!places.length) {
    offline = true;
    display(null);
    $("refreshLiveBtn").onclick = () => location.reload();
    return;
  }
  if (!place()) city = places[0].id;
  const groups = new Map();
  const monitoredGroup = document.createElement("optgroup");
  monitoredGroup.label = "Monitored SafeStep cities (8)";
  for (const loc of places) {
    monitoredGroup.append(new Option(loc.name + " · " + loc.state, loc.id));
  }
  $("locationSelect").append(monitoredGroup);

  // Append all 36 Indian States/UTs & 725 districts in the background so Home dropdown has every city/district.
  let activeDistrictMode = false;
  let districtAbort = null;
  let searchableCities = places.map((loc) => ({
    label: loc.name,
    sub: loc.state + " · Monitored",
    value: loc.id,
    isMonitored: true,
  }));

  function bindCitySearch() {
    const trigger = $("cityPickerBtn");
    const modal = $("cityPickerModal");
    const input = $("citySearch");
    const box = $("citySearchResults");
    if (!trigger || !modal || !input || !box) return;

    function pick(item) {
      input.value = "";
      modal.close();
      $("locationSelect").value = item.value;
      if (item.isMonitored) {
        if (districtAbort) districtAbort.abort();
        activeDistrictMode = false;
        city = item.value;
        change();
      } else {
        const [stName, dName] = item.value.slice(6).split("|");
        if ($("cityLabel")) $("cityLabel").textContent = dName;
        showDistrictWeather(stName, dName);
      }
    }

    function render(q) {
      const term = q.trim().toLowerCase();
      if (!term) {
        const mon = searchableCities.filter((c) => c.isMonitored);
        const popularNames = ["Agra", "Jaipur", "Kolkata", "Hyderabad", "Bengaluru", "Chennai", "Srinagar", "Kochi", "Varanasi", "Ahmedabad"];
        const popular = searchableCities.filter(
          (c) => !c.isMonitored && popularNames.includes(c.label),
        );
        const combined = [
          { header: "Monitored SafeStep cities (8)" },
          ...mon,
          ...(popular.length ? [{ header: "Popular Indian cities" }, ...popular] : []),
        ];
        let idx = 0;
        const clickList = [];
        box.innerHTML = combined
          .map((item) => {
            if (item.header) return '<div class="picker-group-label">' + esc(item.header) + "</div>";
            clickList.push(item);
            return (
              '<button type="button" role="option" data-cs-idx="' +
              idx++ +
              '"><span>' +
              esc(item.label) +
              "</span><small>" +
              esc(item.sub) +
              "</small></button>"
            );
          })
          .join("");
        box.querySelectorAll("[data-cs-idx]").forEach((btn) => {
          btn.onclick = () => pick(clickList[Number(btn.dataset.csIdx)]);
        });
        return;
      }
      const matches = searchableCities
        .filter((c) => c.label.toLowerCase().includes(term) || c.sub.toLowerCase().includes(term))
        .slice(0, 40);
      if (!matches.length) {
        box.innerHTML = '<div style="padding:14px;text-align:center;font-size:0.86rem;color:#475569">No matching city or district</div>';
        return;
      }
      box.innerHTML = matches
        .map(
          (m, idx) =>
            '<button type="button" role="option" data-cs-idx="' +
            idx +
            '"><span>' +
            esc(m.label) +
            "</span><small>" +
            esc(m.sub) +
            "</small></button>",
        )
        .join("");
      box.querySelectorAll("[data-cs-idx]").forEach((btn) => {
        btn.onclick = () => pick(matches[Number(btn.dataset.csIdx)]);
      });
    }

    function openPicker() {
      input.value = "";
      render("");
      if (!modal.open) modal.showModal();
      setTimeout(() => input.focus(), 40);
    }

    trigger.onclick = openPicker;
    trigger.onkeydown = (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openPicker();
      }
    };
    input.oninput = () => render(input.value);
    input.onkeydown = (e) => {
      if (e.key === "Enter") {
        const first = box.querySelector("[data-cs-idx]");
        if (first) {
          e.preventDefault();
          first.click();
        }
      }
    };
  }
  bindCitySearch();

  async function loadAllIndiaOptions() {
    try {
      const data = await api("india/regions");
      for (const st of data.regions || []) {
        const grp = document.createElement("optgroup");
        grp.label = st.name + " (" + st.district_count + ")";
        for (const d of st.districts || []) {
          const val = "india:" + st.name + "|" + d;
          grp.append(new Option(d, val));
          searchableCities.push({
            label: d,
            sub: st.name,
            value: val,
            isMonitored: false,
          });
        }
        $("locationSelect").append(grp);
      }
    } catch {}
  }

  async function showDistrictWeather(stateName, districtName) {
    activeDistrictMode = true;
    plan = null;
    if (districtAbort) districtAbort.abort();
    districtAbort = new AbortController();
    const seq = ++version;
    // Immediately invalidate previous city's weather, metrics, and scenery so Agra never shows Mumbai.
    $("region").textContent = stateName;
    if ($("cityLabel")) $("cityLabel").textContent = districtName;
    $("source").textContent = t.loading;
    $("temp").innerHTML = "—<sup>°C</sup>";
    $("condition").textContent = t.loading;
    $("feels").textContent = districtName + " · " + stateName;
    $("stamp").textContent = districtName + " · " + stateName;
    $("metrics").innerHTML = "";
    $("planCard").dataset.level = "";
    $("risk").hidden = true;
    $("riskIcon").innerHTML = icon("map-pin");
    $("riskHeadline").textContent = districtName + " · " + stateName;
    $("verificationBanner").textContent = t.loading;
    $("until").textContent = "";
    $("actionBox").hidden = true;
    $("checkinCard").hidden = true;
    $("verifiedReportsList").textContent = "";
    document.querySelector("[data-open=why]").hidden = true;
    $("refreshLiveBtn").disabled = true;
    $("refreshLiveBtn").classList.add("busy");
    sky.update({}, districtName, reduced.matches || !!prefs.motion, stateName);
    try {
      const q = new URLSearchParams({ name: districtName, state: stateName });
      const res = await fetch("/api/india/weather?" + q, {
        cache: "no-store",
        signal: AbortSignal.any
          ? AbortSignal.any([districtAbort.signal, AbortSignal.timeout(12000)])
          : districtAbort.signal,
      });
      if (!res.ok) throw new Error("Weather lookup failed");
      const data = await res.json();
      if (seq !== version || !activeDistrictMode) return;
      const m = data.metrics || {};
      const kind = conditions(m);
      $("source").textContent = data.data_source || "Open-Meteo · District lookup";
      $("temp").innerHTML = num(m.temperature_c) + "<sup>°C</sup>";
      $("condition").textContent = t[kind] || "Current weather";
      $("feels").textContent = t.feels + " " + num(m.apparent_temperature_c) + "°C";
      $("stamp").textContent =
        (data.name || districtName) + "  ·  " + (data.observed_at ? data.observed_at.replace("T", " ") + " IST" : "Live");
      $("metrics").innerHTML = [
        ["cloud-rain", t.rain, m.precipitation_mm, "mm"],
        ["droplets", t.humid, m.humidity_pct, "%"],
        ["wind", t.speed, m.wind_kmh, "km/h"],
        ["cloud-fog", "Cloud cover", m.cloud_cover, "%"],
        ["wind-arrow-down", t.gusts, m.wind_gust_kmh, "km/h"],
      ]
        .map(
          ([ico, label, value, unit]) =>
            '<div class="metric"><i class="tile">' +
            icon(ico) +
            "</i><div><span>" +
            label +
            "</span><strong>" +
            num(value) +
            "</strong> <small>" +
            unit +
            "</small></div></div>",
        )
        .join("");
      $("riskHeadline").textContent = (data.name || districtName) + " · " + stateName;
      $("verificationBanner").textContent = t.districtOnly;
      $("until").textContent = data.data_source || "Open-Meteo · District lookup";
      sky.update(m, districtName, reduced.matches || !!prefs.motion, stateName);
    } catch (err) {
      if (err?.name === "AbortError" || seq !== version) return;
      $("source").textContent = t.unknown;
      $("condition").textContent = t.unknown;
      $("verificationBanner").textContent = districtName + " · " + t.refresh;
      sky.update({}, districtName, reduced.matches || !!prefs.motion, stateName);
    } finally {
      if (seq === version) {
        $("refreshLiveBtn").disabled = false;
        $("refreshLiveBtn").classList.remove("busy");
      }
    }
  }

  $("locationSelect").onchange = (e) => {
    const val = e.target.value;
    if (val.startsWith("india:")) {
      const [stName, dName] = val.slice(6).split("|");
      showDistrictWeather(stName, dName);
      return;
    }
    if (districtAbort) districtAbort.abort();
    activeDistrictMode = false;
    city = val;
    change();
  };
  loadAllIndiaOptions();
  $("roleSelect").onchange = (e) => {
    role = e.target.value;
    change();
  };
  $("language").onchange = (e) => {
    lang = e.target.value;
    labels();
    change();
  };
  for (const id of ["live", "simulated"])
    $(id).onclick = () => {
      if (mode !== id) {
        mode = id;
        change();
      }
    };
  $("refreshLiveBtn").onclick = () => {
    const val = $("locationSelect").value;
    if (activeDistrictMode && val.startsWith("india:")) {
      const [stName, dName] = val.slice(6).split("|");
      showDistrictWeather(stName, dName);
      return;
    }
    loadPlan(true);
    loadReports();
    sync();
  };
  $("openHelpBtn").disabled = false;
  $("openHelpBtn").onclick = openHelp;
  $("btnImSafe").onclick = () => {
    if (valid(plan)) submit("checkins", { plan_id: plan.plan_id, status: "safe" });
  };
  $("btnCheckinHelp").onclick = () => {
    if (valid(plan)) submit("checkins", { plan_id: plan.plan_id, status: "need_help" });
    openHelp();
  };
  $("reports").onclick = (e) => {
    const b = e.target.closest("[data-report]");
    if (b) submit("reports", { report_type: b.dataset.report });
  };
  $("needs").onclick = (e) => {
    const b = e.target.closest("[data-need]");
    if (b) submit("help-requests", { need_type: b.dataset.need });
  };
  $("actionsGrid").onclick = (e) => {
    const b = e.target.closest("[data-say]");
    if (!b || !valid(plan)) return;
    if (!window.speechSynthesis) {
      toast(t.failed);
      return;
    }
    speechSynthesis.cancel();
    const msg = new SpeechSynthesisUtterance(plan.actions[b.dataset.say].text);
    msg.lang = lang + "-IN";
    msg.onerror = (e) => {
      if (e.error !== "interrupted" && e.error !== "canceled") toast(t.failed);
    };
    speechSynthesis.speak(msg);
  };
  change();
  sync();
  function update() {
    if (activeDistrictMode) return;
    loadPlan(false, true);
    loadReports();
  }
  window.addEventListener("online", () => {
    sync();
    update();
  });
  window.addEventListener("offline", () => {
    offline = true;
    $("offlineBanner").textContent = t.offline + " · " + hm(plan?.timestamp);
    $("offlineBanner").hidden = false;
  });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) {
      update();
      sync();
    }
  });
  setInterval(sync, 15000);
  setInterval(update, 30000);
}
init();
