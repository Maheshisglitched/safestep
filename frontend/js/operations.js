// The coordinator and volunteer shells share only stateless display helpers.
const byId = (id) => document.getElementById(id);
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
      })[c],
  );
const time = (t) =>
  t
    ? new Date(t).toLocaleString("en-IN", {
        dateStyle: "medium",
        timeStyle: "short",
        timeZone: "Asia/Kolkata",
      }) + " IST"
    : "—";
const readable = (value) => esc(value).replaceAll("_", " ");
function mountIcons() {
  const icons = {
    brand: "M5 12l5 5 9-10",
    grid: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
    arrow: "M4 12h16m-7-7 7 7-7 7",
    map: "M2 6l7-3 6 3 7-3v15l-7 3-6-3-7 3z M9 3v15M15 6v15",
    pulse: "M2 12h5l3-9 4 18 3-9h5",
    bell: "M5 10a7 7 0 0 1 14 0l2 7H3z M10 20q2 3 4 0",
    users: "M3 20v-2a6 5 0 0 1 12 0v2M13 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0M17 4q6 3 0 7m1 3q4 1 3 6",
    flag: "M4 22V4C11 0 13 8 20 4v10c-7 4-9-4-16 0",
    eye: "M2 12Q12 -4 22 12Q12 28 2 12M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
    list: "M3 6h1m4 0h13M3 12h1m4 0h13M3 18h1m4 0h13",
    play: "M6 3l14 9-14 9Z",
    refresh: "M21 3v7h-7M20 9A9 9 0 1 0 20 16",
    exit: "M11 3H4v18h7M10 12h12l-5-5m5 5-5 5",
  };
  document.querySelectorAll("[data-icon]").forEach((node) => {
    node.innerHTML =
      '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8"><path d="' +
      icons[node.dataset.icon] +
      '"/></svg>';
  });
}
mountIcons();
if (window.mountSharedAmbientSky) window.mountSharedAmbientSky();

async function jsonRequest(url, init = {}) {
  const res = await fetch(url, {
    ...init,
    cache: "no-store",
    signal: init.signal || AbortSignal.timeout(15000),
  });
  const data = await res.json().catch(() => null);
  if (!res.ok || !data) {
    const message = Array.isArray(data?.detail)
      ? data.detail.map((item) => item.msg).join(". ")
      : data?.detail;
    const err = new Error(message || "Cannot reach SafeStep. Check the server and try again.");
    err.status = res.status;
    throw err;
  }
  return data;
}
function groupCities(node, cities, all = false) {
  node.replaceChildren();
  if (all) node.add(new Option("All cities", ""));
  for (const state of new Set(cities.map((city) => city.state))) {
    const group = document.createElement("optgroup");
    group.label = state;
    for (const city of cities.filter((c) => c.state === state)) group.append(new Option(city.name, city.id));
    node.append(group);
  }
}

// For authorized views only. A link is never launched automatically.
function contactActions(task) {
  const digits = String(task.contact || "").replace(/[\s().-]/g, "");
  const phone = /^\+?\d{7,15}$/.test(digits) && !/^0+$/.test(digits);
  const { latitude: lat, longitude: lon } = task;
  const gps = Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180;
  return (
    '<div class="contactActions">' +
    (phone
      ? '<a data-outbound="phone" href="tel:' + digits + '">Call contact ↗</a>'
      : "<small>Phone unavailable</small>") +
    (gps
      ? '<a data-outbound="map" target="_blank" rel="noopener noreferrer" href="https://www.openstreetmap.org/?mlat=' +
        lat +
        "&amp;mlon=" +
        lon +
        "#map=16/" +
        lat +
        "/" +
        lon +
        '">Open GPS in map ↗</a><small>' +
        lat.toFixed(5) +
        ", " +
        lon.toFixed(5) +
        "</small>"
      : "<small>GPS unavailable</small>") +
    "</div>"
  );
}
document.addEventListener("click", (e) => {
  const link = e.target.closest("[data-outbound]");
  if (
    link &&
    !confirm(
      link.dataset.outbound === "phone"
        ? "This opens the real phone dialer. Do not call sample numbers. Continue?"
        : "Opening the map sends the shared coordinates to OpenStreetMap. Continue?",
    )
  )
    e.preventDefault();
});
