"use strict";
// Offline-ready guide covering 12 major natural disasters with immediate life-safety steps and India helplines.
(function () {
  const DISASTERS = [
    {
      id: "flood",
      icon: "waves",
      color: "#0369a1",
      bg: "#e0f2fe",
      name: { en: "Flood / Flash Flood", hi: "बाढ़ / अचानक बाढ़", mr: "पूर / अचानक पूर" },
      during: [
        "Move immediately to higher floors or elevated ground away from rivers, drains, and basements.",
        "Never walk, swim, or drive through moving floodwater — 15 cm can knock you down.",
        "Switch off main electricity, gas, and water valves if it is safe to do so.",
        "Keep emergency kit, dry food, drinking water, medicines, and torch with you.",
      ],
      after: [
        "Avoid downed power lines and standing water that may be electrically charged.",
        "Boil or purify drinking water before use and watch for snakes or sharp debris.",
        "Wait for official clearance before re-entering flood-damaged buildings.",
      ],
      helpline: "Call 112 · NDRF 011-24363260 · NDMA 1078",
    },
    {
      id: "earthquake",
      icon: "activity",
      color: "#b45309",
      bg: "#fef3c7",
      name: { en: "Earthquake", hi: "भूकंप", mr: "भूकंप" },
      during: [
        "DROP to your hands and knees, COVER your head and neck under a sturdy table, and HOLD ON.",
        "Stay away from glass windows, mirrors, ceiling fans, shelves, and exterior walls.",
        "Do NOT use elevators. If outdoors, move to an open area clear of buildings and power lines.",
        "If driving, pull over safely away from bridges, overpasses, and trees.",
      ],
      after: [
        "Expect aftershocks — repeat Drop, Cover, Hold On whenever shaking resumes.",
        "Check for gas leaks (smell/hiss); leave immediately and do not light matches.",
        "Use SMS or short calls to free up emergency phone lines.",
      ],
      helpline: "Call 112 · NDRF 011-24363260 · Fire 101",
    },
    {
      id: "cyclone",
      icon: "wind",
      color: "#4338ca",
      bg: "#e0e7ff",
      name: { en: "Cyclone / Severe Storm", hi: "चक्रवात / तेज़ तूफ़ान", mr: "चक्रीवादळ / तीव्र वादळ" },
      during: [
        "Stay indoors in an interior windowless room or designated cyclone shelter.",
        "Board up or stay far back from glass doors and windows; keep battery radio/phone charged.",
        "Do NOT go outside during the calm 'eye' of the cyclone — violent winds return suddenly.",
        "Evacuate low-lying coastal areas immediately when authorities issue warnings.",
      ],
      after: [
        "Watch for fallen trees, broken glass, flooded roads, and live electric wires.",
        "Do not touch wet electrical appliances or damaged walls.",
        "Follow IMD and NDMA Sachet bulletins for all-clear announcements.",
      ],
      helpline: "Call 112 · NDRF 011-24363260 · Coast Guard 1554",
    },
    {
      id: "landslide",
      icon: "triangle-alert",
      color: "#7c2d12",
      bg: "#ffedd5",
      name: { en: "Landslide / Mudslide", hi: "भूस्खलन / कीचड़ धंसना", mr: "भूस्खलन / दरड कोसळणे" },
      during: [
        "Leave the path of the slide immediately; move perpendicular to higher, stable ground.",
        "Listen for unusual rumbling, cracking trees, or knocking boulders during heavy rain.",
        "If escape is impossible, curl into a tight ball and protect your head.",
        "Avoid steep slopes, riverbanks, and hillside roads during prolonged rainfall.",
      ],
      after: [
        "Stay away from the slide area — secondary slides often follow the first.",
        "Check for injured or trapped people without entering unstable debris.",
        "Report broken water pipes, roads, or power lines to local authorities.",
      ],
      helpline: "Call 112 · NDRF 011-24363260 · State 1070",
    },
    {
      id: "heatwave",
      icon: "thermometer-sun",
      color: "#c2410c",
      bg: "#ffedd5",
      name: { en: "Heatwave", hi: "लू / भीषण गर्मी", mr: "उष्णतेची लाट" },
      during: [
        "Stay indoors between 12:00 PM and 4:00 PM; keep curtains drawn and rooms ventilated.",
        "Drink plenty of water, ORS, lemon water, or buttermilk even if not thirsty.",
        "Wear loose, light-coloured cotton clothes and cover your head outdoors.",
        "Check on elderly relatives, children, pregnant women, and outdoor workers.",
      ],
      after: [
        "If someone shows dizziness, confusion, hot dry skin, or fainting (heat stroke), call 108/112 immediately.",
        "Move the person to shade, cool with wet cloths, and fan continuously.",
        "Never leave children or pets inside parked vehicles.",
      ],
      helpline: "Ambulance 108 · Call 112 · NDMA 1078",
    },
    {
      id: "thunderstorm",
      icon: "cloud-rain",
      color: "#334155",
      bg: "#e2e8f0",
      name: { en: "Thunderstorm / Lightning", hi: "आंधी-तूफ़ान / बिजली", mr: "वादळी पाऊस / वीज कोसळणे" },
      during: [
        "Go inside a sturdy enclosed building immediately when you hear thunder.",
        "Stay away from open fields, tall trees, metal poles, fences, and water bodies.",
        "Unplug TVs, chargers, and appliances; avoid using corded phones or running tap water.",
        "If caught in the open with no shelter, crouch low on the balls of your feet — do not lie flat.",
      ],
      after: [
        "Wait at least 30 minutes after the last thunderclap before going back outside.",
        "Avoid fallen power lines and report outages immediately.",
        "For lightning-strike victims, call 108/112 and begin CPR if trained and safe.",
      ],
      helpline: "Call 112 · Ambulance 108 · IMD",
    },
    {
      id: "wildfire",
      icon: "flame",
      color: "#b91c1c",
      bg: "#fee2e2",
      name: { en: "Wildfire / Forest Fire", hi: "जंगल की आग / दावानल", mr: "वणवा / जंगलातील आग" },
      during: [
        "Evacuate immediately along cleared roads away from smoke and wind direction.",
        "Close all doors, windows, and vents; cover your nose and mouth with a wet cloth or N95 mask.",
        "Wear long cotton clothing and sturdy shoes; avoid synthetic fabrics.",
        "Keep low to the ground if trapped in heavy smoke where air is cooler and cleaner.",
      ],
      after: [
        "Do not return until fire officials declare the zone safe from re-ignition.",
        "Watch out for hot ash pits, weakened trees, and damaged utility poles.",
        "Seek medical help for breathing difficulty or burns immediately.",
      ],
      helpline: "Fire 101 · Call 112 · Ambulance 108",
    },
    {
      id: "tsunami",
      icon: "waves",
      color: "#0f766e",
      bg: "#ccfbf1",
      name: { en: "Tsunami / Coastal Wave", hi: "सुनामी / समुद्री लहरें", mr: "त्सुनामी / समुद्राच्या लाटा" },
      during: [
        "If you feel a strong coastal earthquake or see the sea suddenly recede, move inland and uphill immediately.",
        "Do NOT wait for an official siren or stop to collect belongings.",
        "Reach ground at least 30 m above sea level or 3 km inland if possible.",
        "Never go to the beach to watch incoming waves.",
      ],
      after: [
        "Multiple waves can arrive over several hours — stay on high ground until officially cleared.",
        "Avoid flooded coastal roads, damaged bridges, and debris.",
        "Listen to official INCOIS / NDMA updates.",
      ],
      helpline: "Call 112 · NDRF 011-24363260 · Coast Guard 1554",
    },
    {
      id: "drought",
      icon: "droplets",
      color: "#a16207",
      bg: "#fef9c3",
      name: { en: "Drought / Water Scarcity", hi: "सूखा / जल संकट", mr: "दुष्काळ / पाणीटंचाई" },
      during: [
        "Prioritise safe drinking and cooking water; store water in clean covered containers.",
        "Reuse greywater for cleaning floors, flushing, or watering hardy plants.",
        "Report leaking public pipes, broken taps, and handpumps immediately.",
        "Use municipal tankers or verified distribution points and avoid water-borne contamination.",
      ],
      after: [
        "Maintain rainwater harvesting systems and keep storage tanks disinfected.",
        "Follow district advisories on crop irrigation and livestock hydration.",
        "Monitor local water quality before drinking.",
      ],
      helpline: "State Helpline 1070 · NDMA 1078 · Call 112",
    },
    {
      id: "smog",
      icon: "cloud-fog",
      color: "#5b21b6",
      bg: "#ede9fe",
      name: { en: "Air Pollution / Toxic Smog", hi: "वायु प्रदूषण / ज़हरीला धुंध", mr: "वायू प्रदूषण / धुरके" },
      during: [
        "Stay indoors with windows shut during peak PM2.5 / smog hours (early morning & late night).",
        "Wear a properly fitted N95 / N99 mask when stepping outside; cloth masks do not block PM2.5.",
        "Avoid strenuous outdoor exercise, running, or prolonged exposure for children & elderly.",
        "Run air purifiers if available and avoid burning waste, wood, or incense indoors.",
      ],
      after: [
        "Keep asthma inhalers and prescribed respiratory medications within reach.",
        "Seek medical help immediately for chest tightness, wheezing, or shortness of breath.",
        "Hydrate well and rinse eyes/throat after outdoor exposure.",
      ],
      helpline: "Ambulance 108 · Call 112 · Health 104",
    },
    {
      id: "cold_wave",
      icon: "wind",
      color: "#1d4ed8",
      bg: "#dbeafe",
      name: { en: "Cold Wave / Dense Fog", hi: "शीत लहर / घना कोहरा", mr: "थंडीची लाट / दाट धुके" },
      during: [
        "Wear multiple warm layers, woollen cap, socks, and gloves; cover your ears and neck.",
        "Keep rooms safely ventilated if using heaters — never sleep with open coal/wood fires indoors (CO poisoning).",
        "Avoid non-essential driving in dense fog; use low-beam/fog lights and keep extra distance.",
        "Check on elderly neighbours, infants, and homeless individuals; direct them to night shelters.",
      ],
      after: [
        "Watch for hypothermia symptoms: shivering, slurred speech, drowsiness — seek urgent help.",
        "Warm affected hands/feet gently with lukewarm water, not direct fire.",
        "Drink warm fluids and nutritious meals.",
      ],
      helpline: "Call 112 · Ambulance 108 · State 1070",
    },
    {
      id: "dust_storm",
      icon: "wind",
      color: "#9a3412",
      bg: "#ffedd5",
      name: { en: "Dust Storm / Hailstorm", hi: "धूल भरी आंधी / ओलावृष्टि", mr: "धूळवादळ / गारपीट" },
      during: [
        "Move indoors immediately away from glass windows, skylights, and loose tin roofs.",
        "Cover eyes, nose, and mouth with goggles/glasses and a damp cloth or mask.",
        "If driving in a dust storm, pull completely off the road, turn off headlights, and set parking brake.",
        "Protect livestock and parked vehicles under sturdy cover away from large trees.",
      ],
      after: [
        "Rinse eyes gently with clean water if irritated by dust.",
        "Check roofs, solar panels, and overhead wires for hail or wind damage.",
        "Clear fallen debris carefully wearing gloves and shoes.",
      ],
      helpline: "Call 112 · Ambulance 108 · NDMA 1078",
    },
  ];

  let selectedId = DISASTERS[0].id;

  function renderDisasters(contentEl, sheetEl, opts) {
    const langCode = ["en", "hi", "mr"].includes(opts.lang) ? opts.lang : "en";
    sheetEl.classList.add("atlas-wide");

    function paint(filterText = "") {
      const q = filterText.trim().toLowerCase();
      const visible = DISASTERS.filter(
        (d) =>
          !q ||
          d.name.en.toLowerCase().includes(q) ||
          d.name.hi.includes(q) ||
          d.name.mr.includes(q) ||
          d.during.some((s) => s.toLowerCase().includes(q)),
      );
      const active = visible.find((d) => d.id === selectedId) || visible[0] || DISASTERS[0];
      selectedId = active.id;

      const listEl = $("disasterGrid");
      const detailEl = $("disasterDetail");
      if (listEl) {
        listEl.innerHTML =
          visible
            .map(
              (d) =>
                '<button type="button" class="disaster-card' +
                (d.id === active.id ? " active" : "") +
                '" data-dis="' +
                esc(d.id) +
                '"><span class="dis-ico" style="background:' +
                d.bg +
                ";color:" +
                d.color +
                '">' +
                icon(d.icon === "flame" ? "triangle-alert" : d.icon) +
                "</span><span>" +
                esc(d.name[langCode] || d.name.en) +
                "</span></button>",
            )
            .join("") || '<p class="subtle">No matching disaster found.</p>';
        listEl.querySelectorAll("[data-dis]").forEach((btn) => {
          btn.onclick = () => {
            selectedId = btn.dataset.dis;
            paint($("disasterSearch")?.value || "");
          };
        });
      }
      if (detailEl) {
        detailEl.innerHTML =
          '<div class="dis-head" style="background:' +
          active.bg +
          ";border-color:" +
          active.color +
          '44">' +
          '<div class="dis-ico big" style="background:#fff;color:' +
          active.color +
          '">' +
          icon(active.icon === "flame" ? "triangle-alert" : active.icon) +
          "</div><div><h3>" +
          esc(active.name[langCode] || active.name.en) +
          "</h3><small>" +
          esc(active.helpline) +
          "</small></div></div>" +
          '<div class="dis-section"><h4>During the disaster — Act now</h4><ul>' +
          active.during.map((s) => "<li>" + esc(s) + "</li>").join("") +
          "</ul></div>" +
          '<div class="dis-section"><h4>After the disaster — Stay safe</h4><ul>' +
          active.after.map((s) => "<li>" + esc(s) + "</li>").join("") +
          "</ul></div>" +
          '<div class="dis-actions">' +
          '<button type="button" class="danger" id="disNeedHelp">' +
          icon("life-buoy") +
          "Request emergency help</button>" +
          '<button type="button" class="primary" id="disAlarm">' +
          icon("siren") +
          "Sound alarm siren</button>" +
          "</div>";
        const helpBtn = $("disNeedHelp");
        if (helpBtn) {
          helpBtn.onclick = () => {
            sheetEl.close();
            opts.onOpenHelp?.();
          };
        }
        const alarmBtn = $("disAlarm");
        if (alarmBtn) {
          alarmBtn.onclick = () => {
            sheetEl.close();
            $("alarms")?.click();
          };
        }
      }
    }

    contentEl.innerHTML =
      '<div class="dis-top"><input id="disasterSearch" type="search" placeholder="Search disaster (e.g. Earthquake, Cyclone, Flood, Wildfire, Heatwave…)" autocomplete="off" /></div>' +
      '<div class="dis-layout">' +
      '<div id="disasterGrid" class="dis-grid"></div>' +
      '<div id="disasterDetail" class="dis-detail"></div>' +
      "</div>";
    $("disasterSearch").oninput = (e) => paint(e.target.value);
    paint("");
  }

  window.renderDisasterGuide = renderDisasters;
  window.DISASTER_PRESETS = DISASTERS;
})();
