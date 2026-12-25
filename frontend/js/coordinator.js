"use strict";
const entryPage =
  { watch: "watch", volunteers: "volunteers", requests: "requests" }[
    new URLSearchParams(location.search).get("tab")
  ] || "overview";
if (entryPage === "watch") byId("gateTitle").textContent = "Watch Agent · Coordinator sign-in";
if (entryPage === "volunteers") byId("gateTitle").textContent = "Volunteer desk · Coordinator sign-in";
function renderCountdown() {
  const w = state.data?.watch_status;
  if (!w) return;
  const remaining = Math.max(0, Math.ceil((Date.parse(w.next_check_at) - Date.now()) / 1000));
  const left = Math.floor(remaining / 60) + "m " + (remaining % 60) + "s";
  const pulse = w.running || w.enabled ? "active" : w.mode === "serverless-cron" ? "warn" : "";
  const modeLabel =
    w.mode === "serverless-cron"
      ? "Scheduled daily (Vercel Cron)"
      : w.mode === "manual-only"
        ? "Manual only (serverless — set CRON_SECRET for cron)"
        : "Automatic checks off";
  byId("agentCountdown").innerHTML =
    `<span class="pulse-dot ${pulse}"></span> ` +
    esc(
      byId("errors").textContent
        ? "Status unavailable"
        : w.running
          ? "Checking cities · " + w.checked + " / " + w.total
          : !w.enabled
            ? modeLabel
            : (w.last_error ? "Last run interrupted · " : "Watch Agent · ") + "Next in " + left,
    );
  const bgNote = w.enabled
    ? "Continues in background when browser is closed"
    : "Use Run now for manual check (no background loop on this host)";
  byId("agentLast").textContent =
    (w.last_check_at ? "Last completed " + time(w.last_check_at) : "First check pending") +
    " · " +
    w.fresh +
    " fresh weather results in " +
    w.checked +
    " checks · " +
    bgNote;
  byId("runWatchBtn").disabled = w.running;
}
const state = {
  pin: "",
  data: null,
  playbook: [],
  locations: [],
  editing: null,
  page: "overview",
  teamTab: "pending",
  seq: 0,
  street: true,
};
const tag = (s, css = "") => `<span class="tag ${css}">${readable(s)}</span>`;
const level = (value) =>
  tag(value, { Low: "green", Moderate: "amber", High: "orange", Severe: "red" }[value] || "");
const sim = (x) => (x.is_simulated ? tag("Simulated", "sim") : "");
const empty = (text) => `<p class="empty">${esc(text)}</p>`;
const cityName = (key) => state.locations.find((loc) => loc.id === key)?.name || key;
const preview = (plan) =>
  `<a target="_blank" rel="noopener noreferrer" href="/?mode=${plan.is_simulated ? "simulated" : "live"}&amp;location=${encodeURIComponent(plan.location)}">${plan.is_simulated ? "Open simulation" : "Citizen view"} ↗</a>`;
const act = (action, id, label, css = "outline") =>
  `<button data-do="${action}" data-id="${esc(id)}" class="btn-${css}">${esc(label)}</button>`;
const filter = byId("filterLocationSelect");
const tabs = [...document.querySelectorAll("[data-vtab]")];
tabs.forEach((tab) => {
  tab.dataset.title = tab.textContent;
});
let toastTimer;
function notify(message) {
  byId("toast").textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    byId("toast").textContent = "";
  }, 4500);
}
function showPage(page) {
  const item = document.querySelector(`#nav [data-page="${page}"]`);
  if (!item) return;
  state.page = page;
  document.querySelectorAll("#nav button").forEach((btn) => btn.setAttribute("aria-pressed", btn === item));
  document.querySelectorAll("[data-section]").forEach((el) => {
    el.hidden = !el.dataset.section.split(" ").includes(page);
  });
  byId("pageTitle").textContent = item.textContent;
  byId("pageTitle").focus({ preventScroll: true });
  item.scrollIntoView({ block: "nearest", inline: "center" });
  if (page === "map" || page === "overview") requestAnimationFrame(drawMap);
  window.scrollTo(0, 0);
}

const colors = { Low: "#51dfb3", Moderate: "#ffd166", High: "#ff9447", Severe: "#ff687a" };
let map,
  markers,
  lastBounds = "";
function drawMap() {
  if (!state.data || !["overview", "map"].includes(state.page)) return;
  const cities = state.data.location_summaries;
  byId("coordMap").hidden = !state.street;
  byId("mapFallback").hidden = state.street;
  byId("toggleMap").textContent = state.street ? "City plot" : "Street map";
  byId("legend").innerHTML = Object.entries({ ...colors, "No data": "#90a6c0" })
    .map(([k, c]) => `<span><i style="background:${c}"></i>${k}</span>`)
    .join("");
  // Separate Delhi inset keeps the seven closely spaced cities legible.
  const west = cities.filter((c) => c.id !== "delhi");
  const coords = (x, key, inverse = false) => {
    const series = (west.length ? west : cities).map((c) => c[key]);
    const low = Math.min(...series),
      range = Math.max(...series) - low;
    const pos = range ? (x - low) / range : 0.5;
    return inverse ? 1 - pos : pos;
  };
  byId("plot").innerHTML = cities
    .map((c) => {
      const inset = c.id === "delhi" && cities.length > 1;
      const x = inset ? 64 : 13 + coords(c.lon, "lon") * 72;
      const short = {
        delhi: "DEL",
        mumbai: "MUM",
        nashik: "NSK",
        dhule: "DHL",
        pune: "PUN",
        nagpur: "NGP",
        jalgaon: "JLG",
        sambhajinagar: "CSN",
      };
      const y = inset
        ? 15
        : 26 +
          coords(c.lat, "lat", true) * 58 +
          (west.length > 1 ? { dhule: 5, nashik: -3, sambhajinagar: 5, pune: 2 }[c.id] || 0 : 0);
      const label = c.id === "sambhajinagar" ? "Sambhajinagar" : c.name;
      return `<button data-city="${esc(c.id)}" class="point ${inset ? "inset" : ""} ${c.is_simulated ? "simulated" : ""}" style="--dot:${colors[c.risk_level] || "#90a6c0"};left:${x}%;top:${y}%" title="${esc(c.name)} · ${esc(c.risk_level)}"><i></i><span class="plot-text">${esc(label)}</span><span class="plot-key">${esc(short[c.id] || label)}</span></button>`;
    })
    .join("");
  if (!state.street) return;
  try {
    if (!window.L) throw Error();
    if (!map) {
      map = L.map("coordMap").setView([21.5, 75.5], 5);
      L.tileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
        {
          maxZoom: 18,
          attribution: "Tiles &copy; Esri",
        },
      )
        .on("tileerror", fallbackMap)
        .addTo(map);
      markers = L.layerGroup().addTo(map);
    }
    map.invalidateSize();
    markers.clearLayers();
    const bounds = [];
    for (const c of cities) {
      const coords = [c.lat, c.lon];
      const info = document.createElement("div");
      info.textContent = [c.name, c.risk_level, c.is_simulated ? "SIMULATED" : c.data_source].join(" · ");
      L.circleMarker(coords, {
        radius: 10,
        color: "#243952",
        weight: 2,
        fillColor: colors[c.risk_level] || "#90a6c0",
        fillOpacity: 1,
      })
        .bindPopup(info)
        .addTo(markers);
      bounds.push(coords);
    }
    for (const r of state.data.help_requests) {
      if (
        !Number.isFinite(r.latitude) ||
        !Number.isFinite(r.longitude) ||
        ["resolved", "cancelled"].includes(r.status)
      )
        continue;
      const info = document.createElement("div");
      info.textContent = `Demo request #${r.id} · ${r.need_type} · ${r.status}`;
      L.circleMarker([r.latitude, r.longitude], {
        radius: 6,
        color: "#ffffff",
        fillColor: "#1663fc",
        fillOpacity: 1,
      })
        .bindPopup(info)
        .addTo(markers);
    }
    if (lastBounds !== JSON.stringify(bounds) && bounds.length) {
      lastBounds = JSON.stringify(bounds);
      map.fitBounds(bounds, { padding: [24, 24], maxZoom: 10 });
    }
  } catch {
    fallbackMap();
  }
}
function fallbackMap() {
  if (!state.street) return;
  state.street = false;
  byId("mapStatus").textContent = "Street tiles unavailable. Use the local city plot or the list below.";
  drawMap();
}
function renderHome(d) {
  const open = d.help_requests.filter((r) => !["cancelled", "resolved"].includes(r.status));
  const available = d.volunteers.filter((v) => !v.is_demo && v.status === "available").length;
  const kpis = [
    ["alerts", "Published plans", d.active_plans.length, "Includes simulations", "blue"],
    ["alerts", "Awaiting review", d.pending_plans.length, "Pending plans", "amber"],
    [
      "requests",
      "Open requests",
      open.length,
      `${open.filter((r) => r.escalate).length} need escalation`,
      "red",
    ],
    ["volunteers", "Available volunteers", available, "Excludes demo roster", "green"],
  ];
  byId("metrics").innerHTML = kpis
    .map(
      ([page, name, count, note, tone]) =>
        `<button data-page="${page}" class="metric ${tone}"><span>${name}</span><strong>${count}</strong><small>${note}</small></button>`,
    )
    .join("");
  byId("queue").innerHTML = [
    ["alerts", "Plans to approve", d.pending_plans.length],
    ["requests", "Unassigned requests", open.filter((r) => !r.assigned_volunteer_id).length],
    ["volunteers", "New volunteers", d.volunteer_counts.pending],
    ["reports", "Unverified reports", d.community_reports.filter((r) => r.status === "unverified").length],
  ]
    .map(
      ([page, name, count]) =>
        `<button data-page="${page}"><span>${name}</span><strong>${count}</strong> →</button>`,
    )
    .join("");
  byId("cities").innerHTML = d.location_summaries
    .map(
      (c) =>
        `<button class="city" data-city="${esc(c.id)}"><b>${esc(c.name)}</b><span>${readable(c.primary_hazard || "—")}</span><span>${c.is_simulated ? sim(c) : readable(c.data_source)}</span>${level(c.risk_level)}</button>`,
    )
    .join("");
  drawMap();
}

function inspectPlan(p) {
  const messages = Object.entries(p.messages || {})
    .map(
      ([lang, m]) =>
        `<div class="message" lang="${esc(lang)}"><b>${esc(lang.toUpperCase())} · ${esc(m.headline)}</b><p>${esc(m.summary)}</p>
      <ol>${(m.actions || []).map((a) => `<li>${esc(a.text)}</li>`).join("")}</ol></div>`,
    )
    .join("");
  const roles = Object.entries(p.role_action_ids || {})
    .map(
      ([role, ids]) =>
        `<p><b>${esc(role)}</b> · ${ids.map((id) => esc(state.playbook.find((a) => a.id === id)?.text.en || id)).join(" / ")}</p>`,
    )
    .join("");
  const steps = (p.pipeline_steps || [])
    .map((s) => `<p><b>${esc(s.step)} · ${esc(s.status)}</b> ${esc(s.detail)}</p>`)
    .join("");
  return `<details id="plan${p.id}"><summary>Review languages, roles and pipeline</summary>
    ${messages}${roles}<h3>Processing steps</h3>${steps}</details>`;
}
function renderPlans(d) {
  const expanded = [...document.querySelectorAll("#pendingList details[open]")].map((el) => el.id);
  byId("pendingList").innerHTML =
    d.pending_plans
      .map(
        (p) =>
          `<article class="record">
      <div class="line"><h3>${esc(p.location_name)} · #${p.id}</h3><div>${level(p.risk_level)} ${sim(p)} ${tag(p.used_gemini ? "Gemini" : "Template")}</div></div>
      <h3>${esc(p.messages.en.headline)}</h3>
      <ul>${p.reasons.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>
      <p class="meta">${esc(p.planner_reason || p.fallback_reason)}</p>
      <p class="meta">${esc(p.data_source)} · Created ${time(p.created_at)} · Expires ${time(p.expires_at)}</p>
      ${inspectPlan(p)}
      <div class="btn-row">${act("approve", p.id, "Approve", "success")}${act("edit", p.id, "Edit actions")}${act("reject", p.id, "Reject", "danger")}${preview(p)}</div>
    </article>`,
      )
      .join("") || empty("No plans awaiting review for this selection.");
  expanded.forEach((id) => {
    if (byId(id)) byId(id).open = true;
  });
  byId("published").innerHTML =
    d.active_plans
      .map(
        (p) =>
          `<article class="record line"><div><b>${esc(cityName(p.location))} · #${p.id}</b> ${level(p.risk_level)} ${sim(p)}
    <div class="meta">Expires ${time(p.expires_at)}</div></div><div class="btn-row">${preview(p)}${act("cancel", p.id, "Cancel plan", "danger")}</div></article>`,
      )
      .join("") || empty("No published plans for this selection.");
}

function renderVolunteers() {
  const d = state.data;
  tabs.forEach((tab) => {
    tab.setAttribute("aria-pressed", tab.dataset.vtab === state.teamTab);
    tab.textContent = tab.dataset.title + " (" + d.volunteer_counts[tab.dataset.vtab] + ")";
  });
  byId("volunteersTableBody").innerHTML =
    d.volunteers
      .filter((v) => state.teamTab === "all" || state.teamTab === v.status)
      .map((v) => {
        let actions = "";
        if (!v.is_demo) {
          if (v.status === "pending")
            actions = act("verify", v.id, "Verify", "success") + act("deny", v.id, "Reject", "danger");
          else if (v.status === "revoked") actions = act("verify", v.id, "Re-verify");
          else {
            const link = privateLink(v);
            if (link)
              actions =
                `<a target="_blank" rel="noopener noreferrer" href="${esc(link)}">Open private link ↗</a>` +
                act("copy", v.id, "Copy link");
            actions += act("revoke", v.id, "Revoke", "danger");
          }
        }
        return `<article class="record line"><div><b>${esc(v.name)}</b> ${v.is_demo ? tag("Demo data", "sim") : ""} ${tag(v.status, v.status === "available" ? "green" : "")}
      <p>${esc(v.location_name)} · ${esc(v.skills.join(", "))}</p><div class="meta">${esc(v.phone)}</div></div>
      <div class="btn-row">${actions}</div></article>`;
      })
      .join("") || empty("No volunteers match this filter.");
}
function privateLink(v) {
  const token = v.access_token || new URLSearchParams(v.access_link?.split(/[?#]/)[1] || "").get("token");
  return token ? location.origin + "/volunteer#token=" + encodeURIComponent(token) : "";
}

function renderHelpRequests(rows) {
  const selected = new Map(
    [...document.querySelectorAll("#helpTableBody select")].map((s) => [s.id, s.value]),
  );
  byId("helpTableBody").innerHTML =
    rows
      .map((r) => {
        const urgent = ["medical", "rescue"].includes(r.need_type);
        const open = ["new", "open", "assigned", "dispatched"].includes(r.status);
        const eligible = (r.available_volunteers || []).filter(
          (v) => !urgent || v.skills.includes(r.need_type),
        );
        let assignment = "";
        if (open && r.assigned_volunteer_name) {
          assignment = `<p>Assigned to ${esc(r.assigned_volunteer_name)} · ${r.volunteer_response === "accepted" ? "Accepted" : "Awaiting acceptance until " + time(r.assignment_expires_at)}</p>`;
        } else if (open && eligible.length) {
          const id = "pick" + r.id;
          const target = selected.get(id) || r.suggested_volunteer?.volunteer_id;
          const options = eligible
            .map(
              (v) =>
                `<option value="${esc(v.id)}" ${v.id === target ? "selected" : ""}>${esc(v.name)} · ${v.is_demo ? "Demo roster" : "Registered"} (${esc(v.skills.join(", "))})</option>`,
            )
            .join("");
          assignment = `<p class="meta">${esc(r.suggested_volunteer?.reason)}</p>
      <div class="btn-row"><select id="${id}" aria-label="Volunteer for request ${r.id}">${options}</select>${act("assign", r.id, "Confirm assignment", "primary")}</div>`;
        } else if (open) assignment = tag("No suitable volunteer · Escalate", "red");
        return `<article class="record">
      <div class="line"><h3>${esc(r.location_name)} · #${r.id}</h3><div>${tag(r.need_type, urgent ? "red" : "blue")} ${tag(r.status)} ${r.escalate ? tag("Escalate", "red") : ""}</div></div>
      <p class="meta">${time(r.reported_at || r.created_at)} · ${esc(r.reporter_name || "Anonymous")} ${esc(r.contact || "")}</p>
      <p>${esc([r.landmark, r.notes].filter(Boolean).join(" · "))}</p>
      ${open ? contactActions(r) : ""}
      ${assignment}
      ${open ? act("resolve", r.id, "Mark resolved") : ""}
    </article>`;
      })
      .join("") || empty("No requests in this selection.");
}

function renderActivity(d) {
  byId("resourceRows").innerHTML =
    d.practice_resources
      .map(
        (r) =>
          `<article class="record"><strong>${esc(r.name)} · ${esc(cityName(r.location))}</strong> ${tag(r.kind)} ${tag("Demo", "sim")}<p>${esc(r.description)}</p><p>Expires ${time(r.expires_at)}</p>${act("withdraw", r.id, "Withdraw")}</article>`,
      )
      .join("") || empty("No practice sites in this selection.");
  byId("health").textContent =
    "SQLite · " +
    d.system.database +
    "  /  Watch Agent · " +
    (d.system.watch_enabled ? "Enabled" : "Off") +
    "  /  Gemini · " +
    (d.system.gemini_configured ? "Key configured" : "Template fallback") +
    "  /  External dispatch · Off";
  const c = d.checkin_counts;
  byId("checkinCountsRow").innerHTML =
    tag(c.safe + " safe", "green") + tag(c.need_help + " need help", "red") + tag(c.total + " check-ins");
  byId("reportsTableBody").innerHTML =
    d.community_reports
      .map(
        (r) =>
          `<article class="record line"><div><b>${esc(r.location_name)} · ${readable(r.report_type)}</b> ${sim(r)} ${tag(r.status)}<div class="meta">${time(r.created_at)}</div></div>
    ${r.status === "unverified" ? '<div class="btn-row">' + act("confirm", r.id, "Verify", "success") + act("dismiss", r.id, "Dismiss") + "</div>" : ""}</article>`,
      )
      .join("") || empty("No community reports in this selection.");
  const w = d.watch_status;
  renderCountdown();
  byId("watchMeta").textContent =
    `Last check · ${time(w.last_check_at)}    /    Next check · ${w.enabled ? time(w.next_check_at) : "Off"}    /    Interval · ${w.interval_minutes} min`;
  byId("watchTimeline").innerHTML =
    d.watch_events
      .map(
        (e) =>
          `<article class="record"><b>${esc(e.location_name || cityName(e.location))}</b> ${level(e.new_risk)} ${tag(e.trigger)}
    <div class="meta">${time(e.created_at)}</div><p>${esc(e.what_it_saw)}</p><p>${esc(e.what_it_decided)}</p>
    <p class="meta">${esc(e.why)}</p><strong>${esc(e.needs_human)}</strong></article>`,
      )
      .join("") || empty("No checks yet. Use Run now to check all cities.");
  byId("auditList").innerHTML =
    d.audit_log
      .map(
        (e) =>
          `<details class="record"><summary>${readable(e.action)} · ${readable(e.entity_type)} #${esc(e.entity_id)}<div class="meta">${time(e.created_at)} · ${esc(e.actor)}</div></summary>
      <pre>${esc(JSON.stringify(e.details, null, 2))}</pre></details>`,
      )
      .join("") || empty("No operations recorded yet.");
}

async function api(url, body, method = "POST") {
  const headers = { "X-Coordinator-Pin": state.pin };
  const init = { headers };
  if (method !== "GET") {
    init.method = method;
    if (body) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body);
    }
  }
  try {
    return await jsonRequest(url, init);
  } catch (err) {
    if (err.status === 401 && state.data) signOut();
    throw err;
  }
}

function signOut() {
  state.pin = "";
  state.data = null;
  byId("console").hidden = true;
  location.replace("/coordinator");
}
let lastRender = "";
async function loadOverview(force = false) {
  const seq = ++state.seq;
  const query = filter.value ? "?location=" + encodeURIComponent(filter.value) : "";
  const data = await api("/api/coordinator/overview" + query, null, "GET");
  if (seq !== state.seq) return;
  const signature = JSON.stringify(data);
  if (force || signature !== lastRender) {
    state.data = data;
    renderHome(data);
    renderPlans(data);
    renderHelpRequests(data.help_requests);
    renderVolunteers();
    renderActivity(data);
    lastRender = signature;
  }
  byId("lastSync").textContent =
    "Updated " + new Date().toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata" }) + " IST";
  byId("errors").textContent = "";
}
async function refreshOverview(force = false) {
  try {
    await loadOverview(force);
  } catch (err) {
    byId("lastSync").textContent = "Out of sync";
    byId("errors").textContent = "Previous data shown. " + err.message;
    filter.value = state.data?.filter_location || "";
  }
}

function editPlan(id) {
  const p = state.data.pending_plans.find((p) => String(p.id) === id);
  if (!p) throw Error("This plan is no longer awaiting review.");
  state.editing = id;
  byId("editTitle").textContent = `Edit ${p.location_name} · #${id}`;
  const eligible = state.playbook.filter((a) => a.hazard === p.primary_hazard);
  byId("actionSlots").innerHTML = p.action_ids
    .map(
      (aid, i) =>
        `<label for="actionSlot${i + 1}">Action ${i + 1}</label>
    <select id="actionSlot${i + 1}" required>
    ${eligible.map((a) => `<option value="${esc(a.id)}" ${a.id === aid ? "selected" : ""}>${esc(a.text.en)}</option>`).join("")}
    </select>`,
    )
    .join("");
  byId("editError").textContent = "";
  byId("editNote").value = p.reviewer_note || "";
  byId("editModal").showModal();
}

async function perform(action, id) {
  const path = "/api/coordinator/";
  if (action === "edit") return editPlan(id);
  if (action === "copy") {
    const v = state.data.volunteers.find((v) => v.id === id);
    if (!v || !privateLink(v)) throw Error("Private link unavailable.");
    if (!navigator.clipboard?.writeText) throw Error("Clipboard unavailable. Use Open private link.");
    await navigator.clipboard.writeText(privateLink(v));
    return notify("Private link copied. Share only with this volunteer.");
  }
  const decisions = {
    withdraw: ["Remove this practice listing?", `practice-resources/${id}/withdraw`],
    approve: [
      "Approve this plan for the local citizen view?",
      `plans/${id}/decision`,
      { decision: "approve" },
    ],
    reject: ["Reject this plan?", `plans/${id}/decision`, { decision: "reject" }],
    cancel: ["Withdraw this plan from the local citizen view?", `plans/${id}/cancel`],
    verify: ["Confirm that you reviewed this registration and its skills?", `volunteers/${id}/verify`],
    deny: ["Reject this volunteer registration?", `volunteers/${id}/reject`],
    revoke: ["Revoke this volunteer's private link?", `volunteers/${id}/revoke`],
    confirm: ["Display this report in the citizen view?", `reports/${id}/decision`, { decision: "verify" }],
    dismiss: ["Dismiss this report?", `reports/${id}/decision`, { decision: "dismiss" }],
    resolve: ["Mark this demo request as resolved?", `help-requests/${id}`, { status: "resolved" }, "PATCH"],
    assign: [
      "Assign this local demo task?",
      `help-requests/${id}/assign`,
      { volunteer_id: byId("pick" + id)?.value },
    ],
  };
  const [message, endpoint, payload, method] = decisions[action];
  if (!confirm(message)) return;
  await api(path + endpoint, payload, method);
  if (action === "verify") state.teamTab = "available";
  notify("Saved in SafeStep.");
  await refreshOverview(true);
}

byId("console").addEventListener("click", async (event) => {
  const btn = event.target.closest("button");
  if (!btn) return;
  if (btn.dataset.page) return showPage(btn.dataset.page);
  if (btn.dataset.city) {
    filter.value = byId("simLocationSelect").value = btn.dataset.city;
    return refreshOverview();
  }
  if (btn.dataset.vtab) {
    state.teamTab = btn.dataset.vtab;
    return renderVolunteers();
  }
  if (btn.dataset.do) {
    btn.disabled = true;
    try {
      await perform(btn.dataset.do, btn.dataset.id);
    } catch (err) {
      notify(err.message);
    } finally {
      btn.disabled = false;
    }
  }
});

byId("cancelEditBtn").onclick = () => byId("editModal").close();
byId("editForm").onsubmit = async (event) => {
  event.preventDefault();
  const ids = [...document.querySelectorAll("#actionSlots select")].map((s) => s.value);
  if (new Set(ids).size !== 3) {
    byId("editError").textContent = "Choose three different actions.";
    return;
  }
  if (!confirm("Publish this edited plan in SafeStep?")) return;
  try {
    await api(`/api/coordinator/plans/${state.editing}/decision`, {
      decision: "edit",
      action_ids: ids,
      note: byId("editNote").value.trim() || null,
    });
    byId("editModal").close();
    await refreshOverview(true);
  } catch (err) {
    byId("editError").textContent = err.message;
  }
};

byId("directory").onsubmit = async (event) => {
  event.preventDefault();
  const f = event.target,
    btn = f.querySelector("button");
  btn.disabled = true;
  try {
    const body = Object.fromEntries(new FormData(f));
    await api("/api/coordinator/practice-resources", body);
    filter.value = body.location;
    f.reset();
    byId("resourceCity").value = body.location;
    await refreshOverview(true);
    notify("Demo resource added.");
  } catch (err) {
    notify(err.message);
  } finally {
    btn.disabled = false;
  }
};
async function loadBroadcasts() {
  try {
    const data = await api("/api/coordinator/broadcasts", null, "GET");
    const box = byId("bcActiveList");
    if (!box) return;
    box.innerHTML =
      (data.broadcasts || [])
        .map(
          (b) =>
            `<article class="record line"><div><strong>${esc(b.title)}</strong> ${level(b.severity)} ${tag(b.location === "all" ? "All cities" : cityName(b.location))}<p>${esc(b.message)}</p><div class="meta">Expires ${time(b.expires_at)}</div></div><button type="button" class="btn-outline" data-bc-cancel="${b.id}">Cancel alert</button></article>`,
        )
        .join("") || empty("No active emergency broadcasts.");
    box.querySelectorAll("[data-bc-cancel]").forEach((btn) => {
      btn.onclick = async () => {
        btn.disabled = true;
        try {
          await api(`/api/coordinator/broadcasts/${btn.dataset.bcCancel}/cancel`, {});
          notify("Emergency broadcast cancelled.");
          await loadBroadcasts();
        } catch (err) {
          notify(err.message);
        } finally {
          btn.disabled = false;
        }
      };
    });
  } catch {}
}

let autoAssignEnabled = false;
async function syncAutoAssignStatus() {
  const btn = byId("autoAssignToggleBtn");
  if (!btn) return;
  try {
    const res = await api("/api/coordinator/auto-assign/status", null, "GET");
    autoAssignEnabled = !!res.enabled;
    btn.textContent = "Auto-assign new: " + (autoAssignEnabled ? "ON" : "OFF");
    btn.className = autoAssignEnabled ? "btn-success" : "btn-outline";
  } catch {}
}

if (byId("autoAssignToggleBtn")) {
  byId("autoAssignToggleBtn").onclick = async () => {
    const btn = byId("autoAssignToggleBtn");
    btn.disabled = true;
    try {
      const res = await api("/api/coordinator/auto-assign/toggle", { enabled: !autoAssignEnabled });
      autoAssignEnabled = !!res.enabled;
      btn.textContent = "Auto-assign new: " + (autoAssignEnabled ? "ON" : "OFF");
      btn.className = autoAssignEnabled ? "btn-success" : "btn-outline";
      byId("autoAssignStatus").textContent = autoAssignEnabled
        ? "Automatic volunteer allocation is ON. Incoming requests will be assigned to the nearest free matched volunteer."
        : "Automatic volunteer allocation is OFF.";
    } catch (err) {
      byId("autoAssignStatus").textContent = err.message;
    } finally {
      btn.disabled = false;
    }
  };
}

if (byId("autoAssignNowBtn")) {
  byId("autoAssignNowBtn").onclick = async () => {
    const btn = byId("autoAssignNowBtn");
    const status = byId("autoAssignStatus");
    btn.disabled = true;
    status.textContent = "Matching open requests to nearest available volunteers…";
    try {
      const res = await api("/api/coordinator/help-requests/auto-assign", {});
      if (!res.assigned_count && !res.skipped_count) {
        status.textContent = "No unassigned open requests right now.";
      } else {
        const lines = (res.assigned || []).map(
          (a) => `#${a.request_id} (${cityName(a.location)} · ${a.need_type}) → ${a.volunteer_name} (${a.reason})`,
        );
        status.textContent =
          `Auto-assigned ${res.assigned_count} request(s)` +
          (res.skipped_count ? `, ${res.skipped_count} skipped (no suitable free volunteer nearby)` : "") +
          (lines.length ? ": " + lines.join(" | ") : ".");
      }
      await refreshOverview(true);
    } catch (err) {
      status.textContent = err.message;
    } finally {
      btn.disabled = false;
    }
  };
}

if (byId("bcPreset")) {
  const presetMsgs = {
    "Flash Flood": "Severe waterlogging reported. Move to higher ground immediately and dial 112 if trapped.",
    Earthquake: "Strong tremors detected. DROP, COVER, and HOLD ON. Stay away from glass and avoid elevators.",
    Cyclone: "Severe cyclone approaching. Move indoors to a sturdy shelter and stay clear of coastal areas.",
    Landslide: "Landslide risk elevated. Evacuate steep slopes and hillside roads immediately.",
    Heatwave: "Extreme heat warning. Stay indoors 12–4 PM, hydrate with water/ORS, and check on elderly.",
    Thunderstorm: "Severe thunderstorm and lightning active. Stay indoors away from trees, poles, and water.",
    Wildfire: "Wildfire smoke and fire risk. Evacuate away from smoke direction and cover nose/mouth.",
    Tsunami: "Coastal wave alert. Move inland and uphill immediately — do not wait near beaches.",
    Drought: "Acute water scarcity alert. Conserve drinking water and use verified municipal supply points.",
    "Toxic Smog": "Hazardous PM2.5 air quality. Stay indoors with windows closed and wear an N95 mask outside.",
    "Cold Wave": "Extreme cold wave & dense fog. Layer warmly, avoid unsafe open indoor fires, drive cautiously.",
    "Dust Storm": "High-wind dust storm / hailstorm alert. Move indoors away from windows and loose roofs.",
  };
  byId("bcPreset").onchange = () => {
    const val = byId("bcPreset").value;
    if (!val) return;
    byId("bcTitle").value = val + " emergency alert";
    byId("bcMessage").value = presetMsgs[val] || "";
  };
}

if (byId("broadcastForm")) {
  byId("broadcastForm").onsubmit = async (event) => {
    event.preventDefault();
    const btn = byId("bcSendBtn");
    const status = byId("bcStatus");
    const location = byId("bcCity").value;
    const severity = byId("bcSeverity").value;
    const title = byId("bcTitle").value.trim();
    const message = byId("bcMessage").value.trim();
    if (!title || !message) return;
    if (!confirm(`Send a loud ${severity} emergency alert to ${location === "all" ? "ALL cities" : cityName(location)}?`)) return;
    btn.disabled = true;
    status.textContent = "Broadcasting emergency alert…";
    try {
      await api("/api/coordinator/broadcast", { location, severity, title, message });
      byId("bcTitle").value = "";
      byId("bcMessage").value = "";
      status.textContent = "Emergency alert broadcast live. All open citizen tabs in that location will sound the siren.";
      await loadBroadcasts();
      await refreshOverview(true);
    } catch (err) {
      status.textContent = err.message;
    } finally {
      btn.disabled = false;
    }
  };
}

byId("simulationForm").onsubmit = async (event) => {
  event.preventDefault();
  const btn = byId("runSimBtn");
  const result = byId("simStatus");
  btn.disabled = true;
  result.textContent = "Preparing a simulated plan…";
  try {
    const plan = await api("/api/pipeline/run", {
      location: byId("simLocationSelect").value,
      simulate_scenario: byId("simScenarioSelect").value,
    });
    result.innerHTML = `<div class="record">
      <strong>${esc(plan.location_name)} · ${readable(plan.primary_hazard)} · #${plan.id}</strong>
      ${level(plan.risk_level)} ${sim(plan)}
      <div class="btn-row"><button type="button" class="btn-outline" data-page="alerts">Review plans</button>${preview(plan)}</div>
    </div>`;
    filter.value = plan.location;
    await refreshOverview();
  } catch (err) {
    result.textContent = err.message;
  } finally {
    btn.disabled = false;
  }
};

byId("runWatchBtn").onclick = async () => {
  const status = byId("watchStatus");
  const btn = byId("runWatchBtn");
  btn.disabled = true;
  status.textContent = "Checking all cities. You can keep using the other tabs…";
  try {
    const result = await api("/api/coordinator/watch/run");
    status.textContent = `Checked ${result.checked} cities. Review the results below.`;
    await refreshOverview();
  } catch (err) {
    status.textContent = err.message;
  } finally {
    btn.disabled = false;
  }
};
byId("toggleMap").onclick = () => {
  state.street = !state.street;
  byId("mapStatus").textContent = state.street
    ? "Map tiles from OpenStreetMap · Blue markers indicate demo help locations, if provided."
    : "";
  drawMap();
};
filter.onchange = () => {
  if (filter.value) byId("simLocationSelect").value = filter.value;
  refreshOverview();
};
byId("refresh").onclick = () => refreshOverview(true);
byId("logout").onclick = signOut;
window.addEventListener("pageshow", (e) => {
  if (e.persisted) signOut();
});
byId("pinForm").onsubmit = async (event) => {
  event.preventDefault();
  const btn = byId("savePinBtn");
  btn.disabled = true;
  byId("pinError").textContent = "";
  state.pin = byId("pinInput").value.trim();
  try {
    const [locs, book] = await Promise.all([jsonRequest("/api/locations"), jsonRequest("/api/playbook")]);
    state.locations = locs.locations;
    state.playbook = book.actions;
    groupCities(byId("resourceCity"), state.locations);
    byId("resourceCity").value = "mumbai";
    groupCities(byId("bcCity"), state.locations);
    byId("bcCity").add(new Option("All cities (Nationwide)", "all"), 0);
    byId("bcCity").value = "mumbai";
    loadBroadcasts();
    syncAutoAssignStatus();
    groupCities(filter, state.locations, true);
    groupCities(byId("simLocationSelect"), state.locations);
    byId("simLocationSelect").value = "mumbai";
    await loadOverview(true);
    byId("pinInput").value = "";
    byId("pinCard").hidden = true;
    byId("console").hidden = false;
    showPage(["watch", "volunteers", "requests"].includes(entryPage) ? entryPage : "overview");
    setInterval(renderCountdown, 1000);
    setInterval(() => {
      if (
        !document.hidden &&
        !byId("editModal").open &&
        !document.querySelector("main select:focus, main details[open]")
      )
        refreshOverview();
    }, 5000);
  } catch (err) {
    state.pin = "";
    byId("pinError").textContent =
      err.status === 401
        ? "PIN not recognized. Check COORDINATOR_PIN in the project's .env file."
        : err.status === 503
          ? "COORDINATOR_PIN is not configured. Set it in .env and restart SafeStep."
          : err.status === 429
            ? "Too many incorrect attempts. Wait one minute and try again."
            : err.message;
    byId("pinInput").select();
  } finally {
    btn.disabled = false;
  }
};
