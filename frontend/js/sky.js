/* SafeStep Unified 4-Layer Atmospheric Renderer
   Layer 1: Global sky gradient (continuous across the full viewport, zero horizontal bands).
   Layer 2: Global atmospheric effects (sun/moon, stars, drifting clouds, rain, snow, fog, heat haze, storm glow).
   Layer 3: GENUINELY TRANSPARENT scenic foreground (#sky) — skyline, Sea Link bridge, monument, ridges,
            and alpha-faded water reflections ONLY. Zero opaque sky fill, zero dark vignette, zero CSS blur mask.
   Layer 4: Interactive HTML interface.

   Dev-only URL flag: ?skyDebug=global | atmosphere | scenic | all (no production UI shown). */
function conditions(m) {
  const c = m?.weather_code,
    night = m?.is_day === 0;
  if (!Number.isFinite(c)) return "unknown";
  if (c >= 95) return "storm";
  if ([71, 73, 75, 77, 85, 86].includes(c)) return "snow";
  if (c >= 51 || (Number.isFinite(m?.precipitation_mm) && m.precipitation_mm > 0)) return "rain";
  if ([45, 48].includes(c)) return "mist";
  if (Number.isFinite(m?.wind_kmh) && m.wind_kmh >= 40) return "wind";
  if (c >= 2) return "cloudy";
  if (night) return "clearNight";
  return Number.isFinite(m?.temperature_c) && m.temperature_c >= 40 ? "hot" : c === 1 ? "fair" : "sunny";
}

function getAmbientSkyState() {
  try {
    return JSON.parse(localStorage.getItem("ss2:lastAmbientSky") || "null");
  } catch {
    return null;
  }
}

function saveAmbientSkyState(metrics, city) {
  if (!metrics || !Number.isFinite(metrics.weather_code)) return;
  try {
    localStorage.setItem("ss2:lastAmbientSky", JSON.stringify({ metrics, city, at: Date.now() }));
  } catch {}
}

class Atmosphere {
  constructor(heroCanvas, globalCanvas) {
    this.heroCanvas = heroCanvas || null;
    this.globalCanvas = globalCanvas || document.getElementById("globalSky") || null;
    this.hctx = this.heroCanvas ? this.heroCanvas.getContext("2d", { alpha: true }) : null;
    this.gctx = this.globalCanvas ? this.globalCanvas.getContext("2d") : null;
    this.m = {};
    this.city = "mumbai";
    this.still = false;
    this.id = 0;
    this.drawFrame = null;
    this.debugMode = new URLSearchParams(location.search).get("skyDebug") || "all";
    this.resize = new ResizeObserver(() => this.draw());
    if (this.heroCanvas) this.resize.observe(this.heroCanvas);
    if (this.globalCanvas) this.resize.observe(this.globalCanvas);
    document.addEventListener("visibilitychange", () => this.animate());
  }

  applyTheme(kind, night) {
    const root = document.documentElement;
    root.dataset.weather = kind;
    root.dataset.night = String(!!night);
    root.dataset.glassMode = "dark";
  }

  update(m, city, still, stateName = "") {
    const metrics = m || {};
    const c = city || "mumbai";
    const sName = stateName || "";
    const key = JSON.stringify([
      metrics.weather_code,
      metrics.is_day,
      metrics.precipitation_mm,
      metrics.rain_mm_next_6h,
      metrics.wind_kmh,
      metrics.wind_direction,
      metrics.temperature_c,
      metrics.monsoon_deficit_pct,
      c,
      sName,
      !!still,
      this.debugMode,
    ]);
    if (key === this.key) return;
    this.key = key;
    this.m = metrics;
    this.city = c;
    this.stateName = sName;
    this.still = !!still;
    const kind = conditions(metrics);
    this.applyTheme(kind, metrics.is_day === 0);
    if (Number.isFinite(metrics.weather_code)) saveAmbientSkyState(metrics, c);
    this.draw();
  }

  _palette(kind, night, heavyRain, hot, dry, haze, unknown) {
    // Refined natural palettes — heatwave uses pale sky + warm sand + muted amber (never neon orange).
    if (hot && night) return ["#141930", "#292c49", "#4f4345", "#1c1f33"];
    if (night) return ["#060c26", "#162450", "#3a4576", "#0d1736"];
    if (unknown) return ["#1e3554", "#3b5b7e", "#7c9ab8", "#1b3350"];
    if (kind === "storm") return ["#091124", "#213254", "#455a7a", "#101c34"];
    if (kind === "rain")
      return heavyRain
        ? ["#0e1b38", "#2b456e", "#5e7899", "#132645"]
        : ["#142952", "#3a5d90", "#8ea7c2", "#1a355c"];
    if (hot) return ["#4a6d8c", "#9e9887", "#dfc096", "#6b5946"];
    if (dry) return ["#4d6e8f", "#a69c84", "#dec59d", "#6e5d47"];
    if (haze) return ["#42495e", "#7b7f8c", "#c8c2b6", "#454c61"];
    if (kind === "cloudy") return ["#23426d", "#527aa6", "#adc3d6", "#264469"];
    return ["#0c4fa8", "#3592dc", "#a8d8fa", "#145d9c"];
  }

  _makeCloudTexture(seedFn, wet, heavyRain, haze, kind, night) {
    const cw = 360,
      ch = 180;
    const cloud = document.createElement("canvas");
    cloud.width = cw;
    cloud.height = ch;
    const ctx = cloud.getContext("2d");
    const img = ctx.createImageData(cw, ch);
    const grid = Float32Array.from({ length: 16384 }, seedFn);
    const noise = (x, y) => {
      const i = Math.floor(x),
        j = Math.floor(y),
        n = i + j * 128;
      let a = x - i,
        b = y - j;
      a = a * a * (3 - 2 * a);
      b = b * b * (3 - 2 * b);
      const at = (k) => grid[k & 16383];
      return (1 - b) * ((1 - a) * at(n) + a * at(n + 1)) + b * ((1 - a) * at(n + 128) + a * at(n + 129));
    };
    const cover = wet ? (heavyRain ? 0.78 : 0.68) : haze ? 0.6 : kind === "cloudy" ? 0.56 : kind === "fair" ? 0.28 : 0.16;
    for (let y = 0; y < ch; y++) {
      const v = y / ch;
      for (let x = 0; x < cw; x++) {
        let p = 0;
        for (let k = 1; k <= 16; k *= 2) p += noise((k * x) / 72, (k * y) / 34) / Math.pow(k, 0.85);
        const alpha = (p * 0.54 + cover * 0.6 - 0.74 + Math.sin(v * 6) * 0.05) * 3.4;
        const val = wet ? 36 + v * 72 + 40 * (1.1 - p) : night ? 62 : 246;
        const idx = (y * cw + x) * 4;
        img.data.set(
          [val, val + 10, val + 26, Math.min(1, Math.max(0, alpha)) * (wet ? 195 : 160) * (1 - v ** 3)],
          idx,
        );
      }
    }
    ctx.putImageData(img, 0, 0);
    return { cloud, noise };
  }

  /* Layer 3: GENUINELY ALPHA-TRANSPARENT scenic foreground (NO sky fill, NO sun, NO clouds, NO vignette). */
  _drawScenicForeground(w, h, ratio, palette, night, noise, rand) {
    const g = this.hctx;
    if (!g || !w || !h) return null;
    this.heroCanvas.width = Math.round(w * ratio);
    this.heroCanvas.height = Math.round(h * ratio);
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    g.clearRect(0, 0, w, h); // Strictly transparent canvas!

    const floor = h * 0.79;
    const cityId = String(this.city || "").toLowerCase();
    const isMumbai = cityId === "mumbai" || cityId === "mumbai city" || cityId === "mumbai suburban";

    // Delegate all non-Mumbai locations to SafeStepScenes registry (24 landmarks + 10 regional families)
    if (!isMumbai && window.SafeStepScenes) {
      const resolved = window.SafeStepScenes.resolveScene(this.city, this.stateName);
      let drawn = false;
      if (resolved.type === "landmark") {
        drawn = window.SafeStepScenes.renderLandmark(resolved.id, g, w, h, floor, night, noise, rand);
      }
      if (!drawn) {
        window.SafeStepScenes.renderRegional(resolved.region, g, w, h, floor, night, noise, rand);
      }
      const freeze = document.createElement("canvas");
      freeze.width = this.heroCanvas.width;
      freeze.height = this.heroCanvas.height;
      freeze.getContext("2d").drawImage(this.heroCanvas, 0, 0);
      return { freeze, floor, isMumbai: false, scene: resolved };
    }

    const isDelhi = cityId === "delhi";
    const isPune = cityId === "pune";
    const isNashik = cityId === "nashik";
    const isNagpur = cityId === "nagpur";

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

    // Subtle soft horizontal fade factor so outer ends of ridges & water taper naturally (zero rectangle!).
    const ridgeFade = g.createLinearGradient(0, 0, w, 0);
    ridgeFade.addColorStop(0, "rgba(18,34,62,0)");
    ridgeFade.addColorStop(0.14, "rgba(18,34,62,0.34)");
    ridgeFade.addColorStop(0.5, "rgba(14,28,54,0.46)");
    ridgeFade.addColorStop(0.86, "rgba(18,34,62,0.34)");
    ridgeFade.addColorStop(1, "rgba(18,34,62,0)");

    // Distant ridges (alpha-transparent silhouette)
    const ridgeAmp = isPune || isNashik ? 56 : isNagpur ? 28 : isDelhi ? 20 : 42;
    for (let j = 0; j < 2; j++) {
      g.beginPath();
      g.moveTo(0, floor);
      for (let x = 0; x <= w + 4; x += 5) {
        const edge = Math.sin((x / w) * Math.PI);
        const yOff = (ridgeAmp * noise(x / 125, j * 7) + 9 * noise(x / 20, j * 3)) * Math.pow(edge, 0.55);
        g.lineTo(x, floor - 8 - j * 8 - yOff);
      }
      g.lineTo(w, floor);
      g.closePath();
      g.fillStyle = ridgeFade;
      g.fill();
    }

    // Location-specific sharp architectural foreground (opaque buildings/bridge on alpha-0 sky)
    if (isDelhi) {
      const mx = w * 0.68;
      rect(mx - 88, floor - 12, 176, 12, "rgba(14,28,52,0.72)");
      g.fillStyle = "rgba(12,24,48,0.86)";
      g.beginPath();
      g.arc(mx, floor - 44, 34, Math.PI, 0);
      g.lineTo(mx + 34, floor);
      g.lineTo(mx - 34, floor);
      g.closePath();
      g.fill();
      line(mx, floor - 78, mx, floor - 96, "rgba(12,24,48,0.92)", 2.5);
      rect(mx - 70, floor - 62, 12, 62, "rgba(14,28,52,0.82)");
      rect(mx + 58, floor - 62, 12, 62, "rgba(14,28,52,0.82)");
    }

    if (isMumbai) {
      // Sharp Mumbai towers concentrated naturally from centre-left to centre-right (edges taper to alpha 0)
      for (let j = 0; j < 2; j++) {
        for (let x = w * 0.08; x < w * 0.94; ) {
          const bw = 7 + Math.round(rand() * (13 + j * 10));
          const centerEnv = Math.sin(Math.max(0, Math.min(1, (x - w * 0.06) / (w * 0.88))) * Math.PI);
          let top = floor - (10 + rand() ** 2 * h * (0.2 + j * 0.05)) * Math.pow(centerEnv, 0.55);
          if (x > w * 0.5 && x < w * 0.89) top = floor - (floor - top) * 0.44;
          const alpha = (j === 0 ? 0.44 : 0.78) * Math.min(1, centerEnv * 1.4);
          rect(x, top, bw, floor - top, `rgba(14, 29, 54, ${alpha.toFixed(2)})`);
          rect(x + bw * 0.68, top, bw * 0.32, floor - top, `rgba(8, 16, 34, ${(alpha * 0.35).toFixed(2)})`);
          if (rand() > 0.66 && centerEnv > 0.35) {
            line(x + bw * 0.5, top, x + bw * 0.5, top - 15, `rgba(14, 29, 54, ${alpha.toFixed(2)})`, 1.2);
          }
          for (let u = x + 2; u < x + bw - 2; u += 4) {
            for (let y = top + 4; y < floor - 2; y += 6) {
              if (rand() > (night ? 0.62 : 0.78)) {
                rect(u, y, 2, 1.4, rand() > 0.45 ? "rgba(255,216,132,0.82)" : "rgba(206,230,255,0.48)");
              }
            }
          }
          x += bw + rand() * 5;
        }
      }

      // Sharp cable-stayed Bandra-Worli Sea Link bridge (centre-right)
      const span = Math.min(w * 0.21, h * 0.76),
        deck = floor - 16;
      for (let i = 0; i < 2; i++) {
        const px = w * 0.71 + (i - 0.5) * span,
          high = deck - span * 0.56;
        for (const side of [-1, 1]) {
          for (let k = 1; k <= 18; k++) {
            line(px, high + k * span * 0.009, px + (side * span * k) / 36, deck, "rgba(255,233,203,0.68)", 0.85);
          }
          line(px, high - 5, px + side * span * 0.044, deck + 12, "#14223d", 4.6);
          line(px - 1, high - 5, px + side * span * 0.044 - 1, deck + 12, "rgba(255,244,207,0.75)", 1.15);
        }
        rect(px - 9, deck + 8, 18, 12, "#0d1a33");
        dot(px, high - 5, 1.7, "#ff7358");
      }
      // Tapered bridge deck fading gently at extreme edges
      const deckGrad = g.createLinearGradient(0, 0, w, 0);
      deckGrad.addColorStop(0, "rgba(13,27,54,0)");
      deckGrad.addColorStop(0.12, "rgba(13,27,54,0.88)");
      deckGrad.addColorStop(0.88, "rgba(13,27,54,0.88)");
      deckGrad.addColorStop(1, "rgba(13,27,54,0)");
      rect(0, deck, w, 5.5, deckGrad);
      const railGrad = g.createLinearGradient(0, 0, w, 0);
      railGrad.addColorStop(0, "rgba(255,225,164,0)");
      railGrad.addColorStop(0.15, "rgba(255,225,164,0.82)");
      railGrad.addColorStop(0.85, "rgba(255,225,164,0.82)");
      railGrad.addColorStop(1, "rgba(255,225,164,0)");
      rect(0, deck, w, 1.2, railGrad);
      for (let x = w * 0.14; x < w * 0.86; x += 12) dot(x, deck - 1, 1.1, "rgba(255,241,201,0.85)");

      // Translucent, bottom-fading water reflections (NO opaque dark water rectangle!)
      const reflFade = g.createLinearGradient(0, floor, 0, h);
      reflFade.addColorStop(0, "rgba(14, 30, 58, 0.34)");
      reflFade.addColorStop(0.55, "rgba(14, 30, 58, 0.12)");
      reflFade.addColorStop(1, "rgba(14, 30, 58, 0)");
      rect(0, floor, w, h - floor, reflFade);
      for (let i = 0; i < 620; i++) {
        const rx = w * 0.08 + rand() * (w * 0.84);
        const ry = floor + rand() * (h - floor) * 0.92;
        const depthFade = 1 - (ry - floor) / (h - floor);
        const edgeFade = Math.sin(((rx - w * 0.08) / (w * 0.84)) * Math.PI);
        const a = Math.max(0, depthFade * edgeFade);
        if (a > 0.06) {
          rect(
            rx,
            ry,
            4 + rand() * 14,
            0.85,
            rand() > 0.42
              ? `rgba(255,215,136,${(0.32 * a).toFixed(2)})`
              : `rgba(176,216,255,${(0.22 * a).toFixed(2)})`,
          );
        }
      }
    } else if (isPune || isNashik || isNagpur) {
      for (let x = w * 0.12; x < w * 0.88; ) {
        const bw = 11 + Math.round(rand() * 20);
        const centerEnv = Math.sin(((x - w * 0.1) / (w * 0.8)) * Math.PI);
        const top = floor - (8 + rand() * h * 0.11) * Math.pow(centerEnv, 0.6);
        rect(x, top, bw, floor - top, `rgba(14, 28, 52, ${(0.62 * centerEnv).toFixed(2)})`);
        for (let u = x + 3; u < x + bw - 2; u += 5) {
          if (rand() > 0.58) rect(u, top + 5, 2, 1.4, "rgba(255,216,132,0.68)");
        }
        x += bw + 5 + rand() * 12;
      }
      // Gentle ground reflection shimmer
      for (let i = 0; i < 160; i++) {
        const rx = w * 0.14 + rand() * (w * 0.72);
        const ry = floor + rand() * (h - floor) * 0.65;
        const a = (1 - (ry - floor) / (h - floor)) * 0.28;
        rect(rx, ry, 5 + rand() * 12, 0.8, `rgba(255,215,136,${a.toFixed(2)})`);
      }
    }

    const freeze = document.createElement("canvas");
    freeze.width = this.heroCanvas.width;
    freeze.height = this.heroCanvas.height;
    freeze.getContext("2d").drawImage(this.heroCanvas, 0, 0);
    return { freeze, floor, isMumbai };
  }

  /* Layer 1: ONE continuous smooth global sky gradient across the full viewport (no abrupt bands). */
  _drawGlobalSky(w, h, ratio, palette, night, heavyRain, haze, hot, unknown, rand) {
    const g = this.gctx;
    if (!g || !w || !h) return null;
    this.globalCanvas.width = Math.round(w * ratio);
    this.globalCanvas.height = Math.round(h * ratio);
    g.setTransform(ratio, 0, 0, ratio, 0, 0);

    const grad = g.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, palette[0]);
    grad.addColorStop(0.38, palette[1]);
    grad.addColorStop(0.76, palette[2]);
    grad.addColorStop(1, palette[3]);
    g.fillStyle = grad;
    g.fillRect(0, 0, w, h);

    if (night && !heavyRain) {
      const n = Math.min(150, Math.round((w * h) / 9000));
      for (let i = 0; i < n; i++) {
        g.fillStyle = "rgba(255,255,255," + (0.2 + rand() * 0.5).toFixed(2) + ")";
        g.beginPath();
        g.arc(rand() * w, rand() * h * 0.68, 0.5 + rand() * 1.15, 0, Math.PI * 2);
        g.fill();
      }
    }
    if (!unknown && !heavyRain) {
      const glow = g.createRadialGradient(w * 0.78, h * 0.16, 0, w * 0.78, h * 0.16, Math.max(w, h) * 0.48);
      glow.addColorStop(0, night ? "rgba(186,216,255,0.28)" : hot ? "rgba(255,226,184,0.34)" : "rgba(255,250,224,0.38)");
      glow.addColorStop(0.45, hot ? "rgba(222,174,120,0.14)" : "rgba(255,235,190,0.1)");
      glow.addColorStop(1, "rgba(255,255,255,0)");
      g.fillStyle = glow;
      g.fillRect(0, 0, w, h);
    }
    if (haze) {
      const mist = g.createLinearGradient(0, 0, 0, h);
      mist.addColorStop(0, "rgba(226,220,208,0.06)");
      mist.addColorStop(0.5, "rgba(210,204,194,0.26)");
      mist.addColorStop(1, "rgba(226,220,208,0.06)");
      g.fillStyle = mist;
      g.fillRect(0, 0, w, h);
    }

    const freeze = document.createElement("canvas");
    freeze.width = this.globalCanvas.width;
    freeze.height = this.globalCanvas.height;
    freeze.getContext("2d").drawImage(this.globalCanvas, 0, 0);
    return { freeze };
  }

  draw() {
    const mode = this.debugMode;
    const showGlobalSky = mode === "all" || mode === "global";
    const showAtmo = mode === "all" || mode === "atmosphere";
    const showScenic = mode === "all" || mode === "scenic";

    const kind = conditions(this.m);
    const wet = ["rain", "storm"].includes(kind);
    const heavyRain =
      kind === "storm" ||
      (Number.isFinite(this.m.precipitation_mm) && this.m.precipitation_mm >= 4) ||
      (Number.isFinite(this.m.rain_mm_next_6h) && this.m.rain_mm_next_6h >= 35);
    const night = this.m.is_day === 0;
    const haze = kind === "mist";
    const unknown = kind === "unknown";
    const hot = kind === "hot";
    const dry = kind === "fair" && Number.isFinite(this.m.monsoon_deficit_pct) && this.m.monsoon_deficit_pct >= 40;
    const palette = this._palette(kind, night, heavyRain, hot, dry, haze, unknown);

    let seed = 127;
    const rand = () => {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      return seed / 4294967296;
    };
    const { cloud, noise } = this._makeCloudTexture(rand, wet, heavyRain, haze, kind, night);

    const hw = this.heroCanvas?.clientWidth || 0;
    const hh = this.heroCanvas?.clientHeight || 0;
    const hRatio = Math.min(devicePixelRatio || 1, hw < 720 ? 1.5 : 2);
    const heroSnap =
      showScenic && this.heroCanvas
        ? this._drawScenicForeground(hw, hh, hRatio, palette, night, noise, rand)
        : null;
    if (!showScenic && this.hctx) {
      this.hctx.setTransform(hRatio, 0, 0, hRatio, 0, 0);
      this.hctx.clearRect(0, 0, hw, hh);
    }

    const gw = this.globalCanvas?.clientWidth || 0;
    const gh = this.globalCanvas?.clientHeight || 0;
    const gRatio = Math.min(devicePixelRatio || 1, gw < 720 ? 1.25 : 1.5);
    const globalSnap =
      showGlobalSky && this.globalCanvas
        ? this._drawGlobalSky(gw, gh, gRatio, palette, night, heavyRain, haze, hot, unknown, rand)
        : null;

    const breeze =
      -(Math.sin(((this.m.wind_direction ?? 100) * Math.PI) / 180) || 0.3) *
      Math.min(0.58, (this.m.wind_kmh ?? 14) / 72);

    const globalDrops = Array.from(
      { length: unknown ? 0 : wet ? Math.min(gw < 720 ? 140 : 280, Math.round(gw * 0.2)) : kind === "snow" ? 80 : 22 },
      () => [rand() * gw, rand() * gh, rand()],
    );

    this.drawFrame = (s) => {
      // Layer 3: Sharp transparent scenic foreground (static frozen snapshot, zero sky box!)
      if (heroSnap && this.hctx) {
        this.hctx.setTransform(hRatio, 0, 0, hRatio, 0, 0);
        this.hctx.clearRect(0, 0, hw, hh);
        this.hctx.drawImage(heroSnap.freeze, 0, 0, hw, hh);
      }

      // Layer 1 + Layer 2: Continuous global sky + unified atmospheric weather particles
      if (this.gctx && gw && gh) {
        const g = this.gctx;
        g.setTransform(gRatio, 0, 0, gRatio, 0, 0);
        if (globalSnap) g.drawImage(globalSnap.freeze, 0, 0, gw, gh);
        else g.clearRect(0, 0, gw, gh);

        if (showAtmo) {
          if (!unknown) {
            const drift = ((s * (kind === "storm" ? 16 : 6)) % gw) - gw;
            g.save();
            g.globalAlpha = wet ? 0.14 : haze ? 0.2 : 0.1;
            g.drawImage(cloud, drift, gh * 0.02, gw, gh * 0.44);
            g.drawImage(cloud, drift + gw, gh * 0.02, gw, gh * 0.44);
            g.restore();
          }
          for (const [a, b, z] of globalDrops) {
            const speed = (0.34 + z) * (wet ? (heavyRain ? 540 : 420) : kind === "snow" ? 46 : 16);
            const y = (b + s * speed) % gh;
            const x = (((a + s * speed * (wet ? breeze : 0.35)) % gw) + gw) % gw;
            if (wet) {
              const len = 8 + z * 20;
              g.beginPath();
              g.moveTo(x, y);
              g.lineTo(x + len * breeze, y + len);
              g.strokeStyle = "rgba(220,240,255," + (0.07 + z * (heavyRain ? 0.28 : 0.19)) + ")";
              g.lineWidth = 0.6 + z * 0.65;
              g.stroke();
            } else {
              g.fillStyle = "rgba(255,255,255," + (kind === "snow" ? 0.38 : 0.14) + ")";
              g.beginPath();
              g.arc(x, y, z * (kind === "snow" ? 2.4 : 1.3), 0, Math.PI * 2);
              g.fill();
            }
          }
          if (kind === "storm") {
            const flash = 0.1 * Math.pow(0.5 + 0.5 * Math.sin(s * 0.72), 16);
            if (flash > 0.01) {
              g.fillStyle = "rgba(205,222,255," + flash.toFixed(3) + ")";
              g.fillRect(0, 0, gw, gh);
            }
          }
        }
      }
    };
    this.animate();
  }

  animate() {
    cancelAnimationFrame(this.id);
    if (!this.drawFrame) return;
    this.drawFrame(0);
    if (this.still || document.hidden || conditions(this.m) === "unknown") return;
    let last = 0;
    const tick = (t) => {
      if (t - last >= 32) {
        this.drawFrame(t / 1000);
        last = t;
      }
      this.id = requestAnimationFrame(tick);
    };
    this.id = requestAnimationFrame(tick);
  }
}

window.mountSharedAmbientSky = function mountSharedAmbientSky() {
  const globalCanvas = document.getElementById("globalSky");
  if (!globalCanvas || typeof Atmosphere === "undefined") return null;
  const reduced = window.matchMedia("(prefers-reduced-motion:reduce)").matches;
  const saved = getAmbientSkyState();
  const engine = new Atmosphere(null, globalCanvas);
  engine.update(saved?.metrics || {}, saved?.city || "mumbai", reduced);
  return engine;
};
