/* A layered, local weather illustration. Weather codes describe current model
   conditions only; hazard levels never turn forecast rain into falling rain. */
function conditions(m) {
  const c = m.weather_code,
    night = m.is_day === 0;
  if (!Number.isFinite(c)) return "unknown";
  if (c >= 95) return "storm";
  if ([71, 73, 75, 77, 85, 86].includes(c)) return "snow";
  if (c >= 51 || m.precipitation_mm > 0) return "rain";
  if ([45, 48].includes(c)) return "mist";
  if (m.wind_kmh >= 40) return "wind";
  if (c >= 2) return "cloudy";
  if (night) return "clearNight";
  return m.temperature_c >= 40 ? "hot" : c === 1 ? "fair" : "sunny";
}
class Atmosphere {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.m = {};
    this.resize = new ResizeObserver(() => this.draw());
    this.resize.observe(canvas);
    this.visible = true;
    new IntersectionObserver(([e]) => {
      this.visible = e.isIntersecting;
      this.animate();
    }).observe(canvas);
    document.addEventListener("visibilitychange", () => this.animate());
  }
  update(m, city, still) {
    const key = JSON.stringify([m, city, still]);
    if (key === this.key) return;
    this.key = key;
    this.m = m;
    this.city = city;
    this.still = still;
    this.draw();
  }
  draw() {
    const { canvas, ctx: g, m } = this;
    const w = canvas.clientWidth,
      h = canvas.clientHeight;
    if (!w || !h) return;
    const ratio = Math.min(devicePixelRatio || 1, 2);
    canvas.width = w * ratio;
    canvas.height = h * ratio;
    g.scale(ratio, ratio);
    let seed = 127;
    function random() {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      return seed / 4294967296;
    }
    const kind = conditions(m),
      wet = ["rain", "storm"].includes(kind),
      night = m.is_day === 0;
    const haze = kind === "mist",
      unknown = kind === "unknown",
      hot = kind === "hot";
    const dry = kind === "fair" && m.monsoon_deficit_pct >= 40;
    const palette = night
      ? ["#080f32", "#293773", "#9183be", "#192453"]
      : unknown
        ? ["#293f60", "#688aa5", "#bdcfde", "#274466"]
        : wet
          ? ["#101e49", "#4566a0", "#e8b99c", "#193761"]
          : hot
            ? ["#b53d32", "#f99843", "#ffe595", "#9e4942"]
            : dry
              ? ["#945125", "#dc9852", "#ffebc0", "#9f613f"]
              : haze
                ? ["#575672", "#b99b87", "#ffe2ac", "#645c77"]
                : kind === "cloudy"
                  ? ["#234680", "#6c9bc6", "#fde2bf", "#2e5175"]
                  : ["#0751be", "#50b4ef", "#ffe4ae", "#167bb9"];
    const floor = h * 0.8,
      coast = this.city === "mumbai";
    function gradient(a, b, x, y, colors) {
      const fill = g.createLinearGradient(a, b, x, y);
      colors.forEach((c, i) => fill.addColorStop(i / (colors.length - 1), c));
      return fill;
    }
    function rect(x, y, a, b, c) {
      g.fillStyle = c;
      g.fillRect(x, y, a, b);
    }
    function line(x, y, a, b, c, t = 1) {
      g.beginPath();
      g.moveTo(x, y);
      g.lineTo(a, b);
      g.strokeStyle = c;
      g.lineWidth = t;
      g.stroke();
    }
    function dot(x, y, r, color) {
      g.fillStyle = color;
      g.beginPath();
      g.arc(x, y, r, 0, Math.PI * 2);
      g.fill();
    }
    rect(0, 0, w, h, gradient(0, 0, 0, floor, palette.slice(0, 3)));
    const sun = w * 0.815,
      sy = h * 0.31;
    if (night)
      for (let i = 0; i < w / 5; i++) dot(random() * w, random() * h * 0.6, random() * 1.1, "#ffffffaa");
    if (!unknown) {
      const glow = g.createRadialGradient(sun, sy, 0, sun, sy, h * 0.67);
      glow.addColorStop(0, night ? "#bfdcffaa" : "#fffadf");
      glow.addColorStop(0.27, night ? "#80b3ff4a" : "#ffdf9e72");
      glow.addColorStop(1, "#ffffff00");
      rect(0, 0, w, h, glow);
      if (!wet) dot(sun, sy, h * (night ? 0.069 : 0.102), night ? "#f1f8ff" : "#fffbea");
    }
    // Low-resolution fractal noise gives clouds a soft, textured edge.
    const sky = document.createElement("canvas");
    sky.width = Math.ceil(w * 0.55);
    sky.height = Math.ceil(h * 0.49);
    const c = sky.getContext("2d"),
      image = c.createImageData(sky.width, sky.height);
    const grid = Float32Array.from({ length: 65536 }, random);
    const noise = (x, y) => {
      const i = Math.floor(x),
        j = Math.floor(y),
        n = i + j * 256;
      let a = x - i,
        b = y - j;
      a = a * a * (3 - 2 * a);
      b = b * b * (3 - 2 * b);
      const at = (k) => grid[k & 65535];
      return (1 - b) * ((1 - a) * at(n) + a * at(n + 1)) + b * ((1 - a) * at(n + 256) + a * at(n + 257));
    };
    for (let y = 0; y < sky.height; y++)
      for (let x = 0; x < sky.width; x++) {
        const v = y / sky.height;
        let p = 0;
        for (let k = 1; k <= 32; k *= 2) p += noise((k * x) / 104, (k * y) / 44) / Math.pow(k, 0.82);
        const cover = wet ? 0.72 : haze ? 0.62 : kind === "cloudy" ? 0.52 : kind === "fair" ? 0.28 : 0.12;
        let alpha = (p * 0.52 + cover * 0.59 - 0.74 + Math.sin(v * 7) * 0.06) * 4;
        let value = wet ? 25 + v * 110 + 60 * (1.1 - p) : night ? 50 : 244;
        const i = (y * sky.width + x) * 4;
        image.data.set(
          [value, value + 12, value + 35, Math.min(1, Math.max(0, alpha)) * 215 * (1 - v ** 4)],
          i,
        );
      }
    c.putImageData(image, 0, 0);
    g.drawImage(sky, 0, 0, w, h * 0.81);
    // Hazy ridges and a city with several planes of atmospheric perspective.
    for (let j = 0; j < 3; j++) {
      g.beginPath();
      g.moveTo(0, h);
      for (let x = 0; x <= w + 3; x += 3)
        g.lineTo(x, floor - 18 + j * 11 - 52 * noise(x / 120, j * 7) - 12 * noise(x / 18, j * 4));
      g.lineTo(w, h);
      g.fillStyle = palette[3] + "40";
      g.fill();
    }
    for (let j = 0; j < 3; j++) {
      for (let x = 0; x < w;) {
        const a = 6 + Math.round(random() * (12 + j * 11));
        let top = floor - 10 - random() ** 2 * h * (0.19 + j * 0.048);
        if (coast && x > w * 0.51 && x < w * 0.9) top = floor - (floor - top) * 0.43;
        const color = ["#43567467", "#273d6295", "#122d51e7"][j];
        rect(x, top, a, floor - top + 3, color);
        rect(x + a * 0.69, top, a * 0.31, floor - top, "#0e153735");
        if (random() > 0.5) rect(x + a * 0.16, top - 5, a * 0.68, 5, color);
        if (random() > 0.65) line(x + a * 0.5, top, x + a * 0.5, top - 16, color);
        for (let u = x + 2; u < x + a - 2; u += 4)
          for (let y = top + 3; y < floor - 1; y += 5) {
            if (random() > 0.69) rect(u, y, 2, 1.3, random() > 0.48 ? "#ffd884cf" : "#cee6ff7c");
          }
        x += a + random() * 4;
      }
    }
    const scenery = document.createElement("canvas");
    const freeze = () => {
      scenery.width = canvas.width;
      scenery.height = canvas.height;
      scenery.getContext("2d").drawImage(canvas, 0, 0);
    };
    rect(0, floor, w, h - floor, gradient(0, floor, 0, h, [palette[3], "#0b2145"]));
    if (coast) {
      for (let i = 0; i < 2400; i++) {
        const x = random() * w,
          y = floor + random() * (h - floor);
        rect(x, y, random() * 14, 0.75, Math.abs(x - sun) < random() * 50 ? "#ffe9bd75" : "#a4dafe30");
      }
      const span = Math.min(w * 0.205, h * 0.78),
        deck = floor - 18;
      // Cable-stayed sea bridge with warm lights and water reflections.
      for (let i = 0; i < 2; i++) {
        const x = w * 0.716 + (i - 0.5) * span,
          high = deck - span * 0.57;
        for (const side of [-1, 1]) {
          for (let k = 1; k <= 18; k++)
            line(x, high + k * span * 0.009, x + (side * span * k) / 36, deck, "#ffe9cbaf", 0.85);
          line(x, high - 5, x + side * span * 0.046, deck + 14, "#162440", 5);
          line(x - 1, high - 5, x + side * span * 0.046 - 1, deck + 14, "#fff4cf", 1.25);
        }
        rect(x - 10, deck + 10, 20, 13, "#0c1a34");
        dot(x, high - 5, 1.6, "#ff7358");
      }
      for (let x = 0; x < w; x += 41) rect(x, deck, 4, 21, "#152141");
      rect(0, deck, w, 6, "#0d1d3b");
      rect(0, deck, w, 1.3, "#ffe1a4");
      for (let x = 0; x < w; x += 11) {
        dot(x, deck - 1, 1.2, "#fff1c9");
        for (let y = floor; y < h; y += 4) rect(x + random() * 6, y, random() * 4, 0.7, "#ffd78857");
      }
    } else {
      for (let i = 0; i < 380; i++)
        dot(
          random() * w,
          floor + random() * h * 0.19,
          random() * 1.5,
          random() > 0.5 ? "#77b8ff68" : "#ffc673ba",
        );
    }
    if (haze) rect(0, 0, w, h, gradient(0, 0, 0, h, ["#ebceac00", "#dab6879e"]));
    rect(
      0,
      0,
      w,
      h,
      gradient(0, 0, w * 0.81, 0, [
        hot ? "#402020b5" : "#101720ac",
        hot ? "#45251e63" : "#121b2a60",
        "#14244a00",
      ]),
    );
    rect(0, 0, w, h, gradient(0, h * 0.62, 0, h, ["#12284a00", "#0a193773"]));
    freeze();
    const breeze =
      -(Math.sin(((m.wind_direction ?? 90) * Math.PI) / 180) || 0.3) *
      Math.min(0.56, (m.wind_kmh ?? 14) / 75);
    const count = unknown
      ? 0
      : wet
        ? Math.round(w * 0.48)
        : kind === "snow"
          ? 125
          : kind === "wind"
            ? 36
            : 46;
    const drops = Array.from({ length: count }, () => [random() * w, random() * h, random()]);
    this.drawFrame = (s) => {
      g.drawImage(scenery, 0, 0, w, h);
      for (const [a, b, z] of drops) {
        const speed = (0.32 + z) * (wet ? 460 : kind === "wind" ? 174 : 21);
        const y = (b + s * speed * (wet || kind === "snow" ? 1 : 0.15)) % h;
        const x = (((a + s * speed * (wet ? breeze : 1)) % w) + w) % w;
        if (wet) {
          const len = 4 + z * z * 19;
          line(
            x,
            y,
            x + len * breeze,
            y + len,
            "rgba(222,241,255," + (0.07 + z * 0.32) + ")",
            0.55 + z * 0.76,
          );
          if (coast && y > floor && z > 0.7) line(x - 3, y, x + 3, y, "#cae9ff88");
        } else if (kind === "wind") line(x, y, x + 58, y - 3, "#ffffff54");
        else dot(x, y, z * (kind === "snow" ? 2.8 : 1.55), "#fffffd70");
      }
      if (kind === "storm")
        rect(0, 0, w, h, "rgba(214,223,255," + 0.16 * Math.pow(0.5 + 0.5 * Math.sin(s * 0.89), 9) + ")");
    };
    this.animate();
  }
  animate() {
    cancelAnimationFrame(this.id);
    if (!this.drawFrame) return;
    this.drawFrame(0);
    if (this.still || !this.visible || document.hidden || conditions(this.m) === "unknown") return;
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
