/* SafeStep India Location Scene Registry & Procedural Foreground Renderers.
   - 25 recognisable landmark scenes (Mumbai Sea Link stays in sky.js for full fidelity).
   - 10 verified regional landscape families covering all 36 States & Union Territories.
   - ALL renderers draw ONLY on an alpha-transparent foreground canvas (zero opaque sky fills,
     zero duplicate clouds/sun, zero rectangular edges). Scenery is illustrative only. */
(function () {
  "use strict";

  const LANDMARK_KEYS = [
    "mumbai",
    "agra",
    "delhi",
    "jaipur",
    "kolkata",
    "hyderabad",
    "bengaluru",
    "chennai",
    "pune",
    "ahmedabad",
    "varanasi",
    "srinagar",
    "amritsar",
    "lucknow",
    "udaipur",
    "jodhpur",
    "jaisalmer",
    "mysuru",
    "kochi",
    "guwahati",
    "shimla",
    "gangtok",
    "panaji",
    "bhubaneswar",
    "kanyakumari",
  ];

  const ALIASES = {
    "new delhi": "delhi",
    "delhi": "delhi",
    "mumbai city": "mumbai",
    "mumbai suburban": "mumbai",
    "bangalore": "bengaluru",
    "bengaluru urban": "bengaluru",
    "mysore": "mysuru",
    "calcutta": "kolkata",
    "madras": "chennai",
    "cochin": "kochi",
    "ernakulam": "kochi",
    "benares": "varanasi",
    "banaras": "varanasi",
    "north goa": "panaji",
    "goa": "panaji",
    "east sikkim": "gangtok",
    "kamrup metropolitan": "guwahati",
    "khordha": "bhubaneswar",
    "kanniyakumari": "kanyakumari",
  };

  const STATE_TO_REGION = {
    "jammu and kashmir": "himalayan_peaks",
    "ladakh": "himalayan_peaks",
    "himachal pradesh": "himalayan_peaks",
    "uttarakhand": "himalayan_peaks",
    "sikkim": "himalayan_peaks",
    "arunachal pradesh": "himalayan_peaks",
    "assam": "northeast_hills",
    "meghalaya": "northeast_hills",
    "nagaland": "northeast_hills",
    "manipur": "northeast_hills",
    "mizoram": "northeast_hills",
    "tripura": "northeast_hills",
    "uttar pradesh": "gangetic_plains",
    "bihar": "gangetic_plains",
    "punjab": "gangetic_plains",
    "haryana": "gangetic_plains",
    "chandigarh": "gangetic_plains",
    "delhi": "gangetic_plains",
    "west bengal": "gangetic_plains",
    "rajasthan": "desert_dunes",
    "goa": "western_coast",
    "dadra and nagar haveli and daman and diu": "western_coast",
    "kerala": "backwaters_tropics",
    "lakshadweep": "backwaters_tropics",
    "andaman and nicobar islands": "islands",
    "puducherry": "eastern_coast",
    "tamil nadu": "eastern_coast",
    "andhra pradesh": "eastern_coast",
    "odisha": "eastern_coast",
    "maharashtra": "deccan_plateau",
    "telangana": "deccan_plateau",
    "karnataka": "deccan_plateau",
    "madhya pradesh": "deccan_plateau",
    "gujarat": "western_coast",
    "chhattisgarh": "central_forests",
    "jharkhand": "central_forests",
  };

  const COASTAL_DISTRICTS = new Set([
    "mumbai", "thane", "raigad", "ratnagiri", "sindhudurg", "palghar",
    "surat", "navsari", "valsad", "bharuch", "bhavnagar", "amreli", "jamnagar", "porbandar", "junagadh", "gir somnath",
    "udupi", "dakshina kannada", "uttara kannada",
    "visakhapatnam", "kakinada", "east godavari", "west godavari", "krishna", "guntur", "prakasam", "nellore", "srikakulam",
    "puri", "ganjam", "bhadrak", "balasore", "jagatsinghpur", "kendrapara",
    "chennai", "cuddalore", "nagapattinam", "ramanathapuram", "thoothukudi", "tiruvallur", "chengalpattu", "kanyakumari",
    "south 24 parganas", "purba medinipur",
  ]);

  function normalize(s) {
    return String(s || "")
      .toLowerCase()
      .replace(/\(ut\)|\(nct\)/g, "")
      .replace(/[^a-z0-9\s]/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function resolveScene(cityOrDistrict, stateName) {
    const cityKey = normalize(cityOrDistrict);
    const stateKey = normalize(stateName);
    const canonical = ALIASES[cityKey] || cityKey;
    if (LANDMARK_KEYS.includes(canonical)) {
      return { id: canonical, type: "landmark", region: STATE_TO_REGION[stateKey] || "neutral" };
    }
    if (COASTAL_DISTRICTS.has(cityKey)) {
      const coast = ["west bengal", "odisha", "andhra pradesh", "tamil nadu", "puducherry"].includes(stateKey)
        ? "eastern_coast"
        : "western_coast";
      return { id: coast, type: "regional", region: coast };
    }
    const region = STATE_TO_REGION[stateKey] || "deccan_plateau";
    return { id: region, type: "regional", region };
  }

  // Shared drawing helpers for crisp alpha-transparent architectural & terrain rendering.
  function makeHelpers(g, w, h, floor) {
    const rect = (x, y, a, b, c) => {
      g.fillStyle = c;
      g.fillRect(x, y, a, b);
    };
    const line = (x, y, a, b, c, t = 1) => {
      g.beginPath();
      g.moveTo(x, y);
      g.lineTo(a, b);
      g.strokeStyle = c;
      g.lineWidth = t;
      g.stroke();
    };
    const dot = (x, y, r, c) => {
      g.fillStyle = c;
      g.beginPath();
      g.arc(x, y, r, 0, Math.PI * 2);
      g.fill();
    };
    const fadeFill = (a0 = 0.42, a1 = 0.62) => {
      const gr = g.createLinearGradient(0, 0, w, 0);
      gr.addColorStop(0, "rgba(18,34,62,0)");
      gr.addColorStop(0.14, `rgba(18,34,62,${a0})`);
      gr.addColorStop(0.5, `rgba(14,28,54,${a1})`);
      gr.addColorStop(0.86, `rgba(18,34,62,${a0})`);
      gr.addColorStop(1, "rgba(18,34,62,0)");
      return gr;
    };
    const waterFade = (topAlpha = 0.34, warmDots = true, rand) => {
      const wf = g.createLinearGradient(0, floor, 0, h);
      wf.addColorStop(0, `rgba(14,30,58,${topAlpha})`);
      wf.addColorStop(0.55, `rgba(14,30,58,${(topAlpha * 0.35).toFixed(2)})`);
      wf.addColorStop(1, "rgba(14,30,58,0)");
      rect(0, floor, w, h - floor, wf);
      if (rand) {
        for (let i = 0; i < 360; i++) {
          const rx = w * 0.1 + rand() * (w * 0.8);
          const ry = floor + rand() * (h - floor) * 0.88;
          const fade = (1 - (ry - floor) / (h - floor)) * Math.sin(((rx - w * 0.1) / (w * 0.8)) * Math.PI);
          if (fade > 0.08) {
            rect(
              rx,
              ry,
              4 + rand() * 14,
              0.85,
              warmDots && rand() > 0.45
                ? `rgba(255,215,136,${(0.32 * fade).toFixed(2)})`
                : `rgba(186,222,255,${(0.24 * fade).toFixed(2)})`,
            );
          }
        }
      }
    };
    const palm = (x, y, height, color) => {
      line(x, y, x - 3, y - height, color, 2.2);
      for (const ang of [-2.6, -2.0, -1.2, -0.5, 0.2]) {
        const fx = x - 3 + Math.cos(ang) * 18;
        const fy = y - height + Math.sin(ang) * 10 + 4;
        line(x - 3, y - height, fx, fy, color, 1.5);
      }
    };
    const pine = (x, y, height, color) => {
      g.fillStyle = color;
      for (let i = 0; i < 3; i++) {
        const bw = (14 - i * 3);
        const by = y - i * (height * 0.3);
        g.beginPath();
        g.moveTo(x - bw, by);
        g.lineTo(x + bw, by);
        g.lineTo(x, by - height * 0.55);
        g.closePath();
        g.fill();
      }
    };
    const dome = (cx, base, r, color) => {
      g.fillStyle = color;
      g.beginPath();
      g.arc(cx, base - r * 0.25, r, Math.PI, 0);
      g.lineTo(cx + r, base);
      g.lineTo(cx - r, base);
      g.closePath();
      g.fill();
    };
    const minaret = (x, base, height, width, color) => {
      rect(x - width / 2, base - height, width, height, color);
      rect(x - width * 0.72, base - height * 0.65, width * 1.44, 2.5, color);
      rect(x - width * 0.72, base - height * 0.32, width * 1.44, 2.5, color);
      dome(x, base - height, width * 0.75, color);
      line(x, base - height - width * 0.9, x, base - height - width * 1.6, color, 1.4);
    };
    const drawRidges = (amp, layers = 2, alpha0 = 0.32, alpha1 = 0.52, noise) => {
      for (let j = 0; j < layers; j++) {
        g.beginPath();
        g.moveTo(0, floor);
        for (let x = 0; x <= w + 4; x += 6) {
          const edge = Math.sin((x / w) * Math.PI);
          const off = (amp * noise(x / 130, j * 6 + 1) + 9 * noise(x / 24, j * 4 + 2)) * Math.pow(edge, 0.5);
          g.lineTo(x, floor - 6 - j * 9 - off);
        }
        g.lineTo(w, floor);
        g.closePath();
        g.fillStyle = fadeFill(alpha0, alpha1);
        g.fill();
      }
    };
    const drawCityBlocks = (xStart, xEnd, maxH, density, night, rand) => {
      for (let x = xStart; x < xEnd; ) {
        const bw = 9 + Math.round(rand() * 18);
        const env = Math.sin(Math.max(0, Math.min(1, (x - xStart) / (xEnd - xStart))) * Math.PI);
        const bh = (8 + rand() ** 1.6 * maxH) * Math.pow(env, 0.55);
        rect(x, floor - bh, bw, bh, `rgba(14,29,54,${(0.68 * env + 0.12).toFixed(2)})`);
        for (let u = x + 3; u < x + bw - 3; u += 5) {
          for (let y = floor - bh + 5; y < floor - 3; y += 6) {
            if (rand() > (night ? 0.58 : 0.78)) {
              rect(u, y, 2, 1.5, "rgba(255,216,132,0.78)");
            }
          }
        }
        x += bw + density + rand() * 8;
      }
    };
    return { rect, line, dot, fadeFill, waterFade, palm, pine, dome, minaret, drawRidges, drawCityBlocks };
  }

  function renderLandmark(sceneId, g, w, h, floor, night, noise, rand) {
    const H = makeHelpers(g, w, h, floor);
    const ink = night ? "rgba(18,32,58,0.92)" : "rgba(18,34,62,0.82)";
    const inkSoft = night ? "rgba(24,42,74,0.68)" : "rgba(24,42,74,0.52)";

    switch (sceneId) {
      case "agra": {
        // Taj Mahal silhouette + subtle Yamuna reflection
        const cx = w * 0.68;
        const base = floor - 14;
        H.drawRidges(14, 1, 0.18, 0.28, noise);
        H.rect(cx - 132, base, 264, 14, ink);
        // Main mausoleum body
        H.rect(cx - 56, base - 58, 112, 58, ink);
        // Central arched iwan cutout tint
        H.rect(cx - 18, base - 44, 36, 44, "rgba(220,235,255,0.22)");
        H.dome(cx, base - 58, 34, ink);
        H.line(cx, base - 98, cx, base - 114, ink, 2);
        // Side chhatri domes
        H.dome(cx - 38, base - 58, 11, ink);
        H.dome(cx + 38, base - 58, 11, ink);
        // Four iconic corner minarets
        H.minaret(cx - 118, base, 96, 8, ink);
        H.minaret(cx - 82, base, 76, 6.5, inkSoft);
        H.minaret(cx + 82, base, 76, 6.5, inkSoft);
        H.minaret(cx + 118, base, 96, 8, ink);
        H.waterFade(0.32, true, rand);
        return true;
      }
      case "delhi": {
        const cx = w * 0.69;
        H.drawCityBlocks(w * 0.12, w * 0.9, h * 0.16, 4, night, rand);
        // India Gate triumphal arch
        H.rect(cx - 38, floor - 94, 76, 94, ink);
        H.rect(cx - 16, floor - 64, 32, 64, "rgba(220,235,255,0.16)");
        H.rect(cx - 46, floor - 102, 92, 10, ink);
        H.rect(cx - 34, floor - 110, 68, 8, ink);
        // Subtle distant dome
        H.dome(cx - 110, floor - 34, 24, inkSoft);
        H.rect(cx - 148, floor - 34, 76, 34, inkSoft);
        return true;
      }
      case "jaipur": {
        H.drawRidges(28, 2, 0.22, 0.36, noise);
        const cx = w * 0.68;
        // Hawa Mahal–inspired tiered jharokha pyramid facade
        for (let tier = 0; tier < 5; tier++) {
          const tw = 128 - tier * 20;
          const ty = floor - 18 - tier * 17;
          H.rect(cx - tw / 2, ty, tw, 18, "rgba(116,44,44,0.82)");
          for (let wx = cx - tw / 2 + 8; wx < cx + tw / 2 - 8; wx += 14) {
            H.rect(wx, ty + 4, 6, 9, "rgba(255,222,168,0.68)");
          }
        }
        H.dome(cx, floor - 103, 14, "rgba(116,44,44,0.86)");
        return true;
      }
      case "kolkata": {
        // Howrah Bridge steel cantilever truss + Hooghly river
        const x1 = w * 0.36, x2 = w * 0.88, deck = floor - 18;
        H.drawCityBlocks(w * 0.08, w * 0.42, h * 0.14, 5, night, rand);
        H.line(x1, deck, x2, deck, ink, 5);
        H.line(x1 + 42, deck, x1 + 42, deck - 92, ink, 5);
        H.line(x2 - 42, deck, x2 - 42, deck - 92, ink, 5);
        H.line(x1, deck, x1 + 42, deck - 92, ink, 2.5);
        H.line(x2, deck, x2 - 42, deck - 92, ink, 2.5);
        H.line(x1 + 42, deck - 92, x2 - 42, deck - 92, ink, 2);
        for (let x = x1 + 42; x < x2 - 42; x += 26) {
          const midDist = Math.abs(x - (x1 + x2) / 2) / ((x2 - x1) / 2);
          const topY = deck - 48 - midDist * 44;
          H.line(x, deck, x, topY, ink, 1.4);
          H.line(x, topY, Math.min(x + 26, x2 - 42), deck, ink, 1.2);
          H.dot(x, deck - 2, 1.4, "rgba(255,232,175,0.85)");
        }
        H.waterFade(0.36, true, rand);
        return true;
      }
      case "hyderabad": {
        const cx = w * 0.69;
        H.drawCityBlocks(w * 0.14, w * 0.9, h * 0.14, 6, night, rand);
        H.rect(cx - 46, floor - 64, 92, 64, ink);
        H.rect(cx - 18, floor - 44, 36, 44, "rgba(220,235,255,0.18)");
        H.minaret(cx - 46, floor, 108, 9, ink);
        H.minaret(cx + 46, floor, 108, 9, ink);
        H.minaret(cx - 26, floor, 92, 7, inkSoft);
        H.minaret(cx + 26, floor, 92, 7, inkSoft);
        return true;
      }
      case "bengaluru": {
        const cx = w * 0.69;
        H.drawCityBlocks(w * 0.12, w * 0.88, h * 0.24, 5, night, rand);
        H.rect(cx - 72, floor - 48, 144, 48, ink);
        H.dome(cx, floor - 48, 22, ink);
        H.dome(cx - 48, floor - 48, 12, inkSoft);
        H.dome(cx + 48, floor - 48, 12, inkSoft);
        for (let tx = w * 0.2; tx < w * 0.86; tx += 46) {
          H.dot(tx, floor - 10, 11, "rgba(18,52,44,0.72)");
        }
        return true;
      }
      case "chennai":
      case "panaji": {
        H.drawCityBlocks(w * 0.12, w * 0.66, h * 0.14, 7, night, rand);
        const lx = w * 0.78;
        H.rect(lx - 7, floor - 82, 14, 82, ink);
        H.dot(lx, floor - 86, 4.5, "rgba(255,225,140,0.92)");
        H.palm(w * 0.62, floor, 44, ink);
        H.palm(w * 0.66, floor, 34, inkSoft);
        H.palm(w * 0.85, floor, 40, ink);
        H.waterFade(0.32, true, rand);
        return true;
      }
      case "kochi": {
        // Iconic Chinese fishing nets cantilevered over backwaters
        const nx = w * 0.66;
        H.line(nx - 20, floor, nx + 24, floor - 62, ink, 2.5);
        H.line(nx + 24, floor - 62, nx + 92, floor - 44, ink, 2);
        H.line(nx + 24, floor - 62, nx + 62, floor - 14, ink, 1.5);
        H.line(nx + 92, floor - 44, nx + 74, floor - 4, ink, 1.2);
        H.palm(w * 0.44, floor, 48, ink);
        H.palm(w * 0.49, floor, 38, inkSoft);
        H.palm(w * 0.86, floor, 46, ink);
        H.waterFade(0.36, true, rand);
        return true;
      }
      case "varanasi": {
        // Stepped Ganga ghats + temple shikharas
        for (let s = 0; s < 4; s++) {
          H.rect(w * 0.14, floor - 4 - s * 4, w * 0.72, 4, inkSoft);
        }
        for (const tx of [w * 0.56, w * 0.64, w * 0.72, w * 0.8]) {
          const sh = 42 + rand() * 34;
          g.fillStyle = ink;
          g.beginPath();
          g.moveTo(tx - 16, floor - 18);
          g.quadraticCurveTo(tx - 10, floor - 18 - sh, tx, floor - 24 - sh);
          g.quadraticCurveTo(tx + 10, floor - 18 - sh, tx + 16, floor - 18);
          g.closePath();
          g.fill();
        }
        H.waterFade(0.36, true, rand);
        return true;
      }
      case "srinagar": {
        H.drawRidges(78, 3, 0.28, 0.58, noise);
        // Subtle houseboat silhouette on Dal Lake
        const bx = w * 0.64;
        H.rect(bx - 36, floor - 14, 72, 12, ink);
        H.rect(bx - 24, floor - 26, 48, 12, ink);
        H.dot(bx - 12, floor - 20, 1.8, "rgba(255,216,132,0.9)");
        H.dot(bx + 12, floor - 20, 1.8, "rgba(255,216,132,0.9)");
        H.waterFade(0.34, true, rand);
        return true;
      }
      case "amritsar": {
        const cx = w * 0.68;
        H.rect(cx - 48, floor - 36, 96, 36, "rgba(180,136,42,0.88)");
        H.dome(cx, floor - 36, 22, "rgba(218,172,62,0.92)");
        H.dome(cx - 32, floor - 36, 9, "rgba(218,172,62,0.9)");
        H.dome(cx + 32, floor - 36, 9, "rgba(218,172,62,0.9)");
        H.waterFade(0.36, true, rand);
        return true;
      }
      case "lucknow": {
        const cx = w * 0.68;
        H.rect(cx - 98, floor - 44, 196, 44, ink);
        for (let ax = cx - 78; ax <= cx + 78; ax += 26) {
          H.rect(ax - 7, floor - 28, 14, 28, "rgba(220,235,255,0.2)");
        }
        H.minaret(cx - 96, floor, 92, 8, ink);
        H.minaret(cx + 96, floor, 92, 8, ink);
        H.dome(cx, floor - 44, 20, ink);
        return true;
      }
      case "udaipur": {
        H.drawRidges(38, 2, 0.24, 0.44, noise);
        const cx = w * 0.68;
        H.rect(cx - 64, floor - 42, 128, 42, ink);
        H.dome(cx - 36, floor - 42, 14, ink);
        H.dome(cx, floor - 42, 18, ink);
        H.dome(cx + 36, floor - 42, 14, ink);
        H.waterFade(0.34, true, rand);
        return true;
      }
      case "jodhpur": {
        H.drawRidges(48, 2, 0.24, 0.48, noise);
        H.rect(w * 0.56, floor - 86, 124, 52, ink);
        H.drawCityBlocks(w * 0.16, w * 0.88, h * 0.09, 3, night, rand);
        return true;
      }
      case "jaisalmer": {
        // Rolling desert dunes + sandstone fort
        H.drawRidges(34, 2, 0.24, 0.4, noise);
        H.rect(w * 0.6, floor - 62, 108, 40, "rgba(130,90,46,0.82)");
        H.dome(w * 0.63, floor - 62, 11, "rgba(130,90,46,0.86)");
        H.dome(w * 0.69, floor - 62, 11, "rgba(130,90,46,0.86)");
        return true;
      }
      case "mysuru": {
        const cx = w * 0.68;
        H.rect(cx - 88, floor - 44, 176, 44, ink);
        H.dome(cx, floor - 44, 24, ink);
        H.dome(cx - 56, floor - 44, 12, inkSoft);
        H.dome(cx + 56, floor - 44, 12, inkSoft);
        H.rect(cx - 72, floor - 30, 144, 2, "rgba(255,216,132,0.82)");
        return true;
      }
      case "ahmedabad": {
        H.drawCityBlocks(w * 0.14, w * 0.88, h * 0.15, 5, night, rand);
        H.waterFade(0.32, true, rand);
        return true;
      }
      case "guwahati": {
        H.drawRidges(52, 2, 0.26, 0.48, noise);
        H.dome(w * 0.72, floor - 38, 14, ink);
        H.waterFade(0.34, true, rand);
        return true;
      }
      case "shimla":
      case "gangtok": {
        H.drawRidges(76, 3, 0.28, 0.56, noise);
        for (let tx = w * 0.18; tx < w * 0.86; tx += 36) {
          H.pine(tx, floor - 4, 28 + rand() * 14, inkSoft);
        }
        return true;
      }
      case "bhubaneswar": {
        const cx = w * 0.69;
        for (const [dx, sh] of [[-50, 44], [0, 86], [46, 38]]) {
          g.fillStyle = ink;
          g.beginPath();
          g.moveTo(cx + dx - 18, floor);
          g.quadraticCurveTo(cx + dx - 14, floor - sh, cx + dx, floor - sh - 8);
          g.quadraticCurveTo(cx + dx + 14, floor - sh, cx + dx + 18, floor);
          g.closePath();
          g.fill();
        }
        return true;
      }
      case "kanyakumari": {
        H.dome(w * 0.72, floor - 18, 18, ink);
        H.rect(w * 0.66, floor - 18, 56, 18, ink);
        H.waterFade(0.38, true, rand);
        return true;
      }
      case "pune": {
        H.drawRidges(56, 2, 0.28, 0.5, noise);
        H.drawCityBlocks(w * 0.14, w * 0.86, h * 0.12, 6, night, rand);
        return true;
      }
      default:
        return false;
    }
  }

  function renderRegional(regionId, g, w, h, floor, night, noise, rand) {
    const H = makeHelpers(g, w, h, floor);
    const ink = night ? "rgba(18,32,58,0.8)" : "rgba(18,34,62,0.68)";
    switch (regionId) {
      case "himalayan_peaks":
        H.drawRidges(78, 3, 0.28, 0.56, noise);
        for (let tx = w * 0.2; tx < w * 0.84; tx += 44) H.pine(tx, floor - 2, 26, ink);
        return;
      case "northeast_hills":
        H.drawRidges(58, 3, 0.26, 0.52, noise);
        H.waterFade(0.24, false, rand);
        return;
      case "desert_dunes":
        H.drawRidges(32, 2, 0.22, 0.36, noise);
        return;
      case "western_coast":
      case "eastern_coast":
      case "backwaters_tropics":
      case "islands":
        H.palm(w * 0.58, floor, 44, ink);
        H.palm(w * 0.76, floor, 38, ink);
        H.waterFade(0.34, true, rand);
        return;
      case "central_forests":
        H.drawRidges(24, 2, 0.2, 0.36, noise);
        for (let tx = w * 0.18; tx < w * 0.84; tx += 30) H.dot(tx, floor - 8, 9 + rand() * 5, "rgba(18,52,44,0.62)");
        return;
      case "gangetic_plains":
        H.drawCityBlocks(w * 0.16, w * 0.84, h * 0.08, 12, night, rand);
        H.waterFade(0.2, true, rand);
        return;
      default:
        H.drawRidges(30, 2, 0.22, 0.4, noise);
        H.drawCityBlocks(w * 0.2, w * 0.8, h * 0.08, 10, night, rand);
    }
  }

  window.SafeStepScenes = {
    LANDMARK_COUNT: LANDMARK_KEYS.length,
    REGION_COUNT: new Set(Object.values(STATE_TO_REGION)).size,
    resolveScene,
    renderLandmark,
    renderRegional,
  };
})();
