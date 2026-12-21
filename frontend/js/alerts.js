"use strict";
// A finite two-tone signal, synthesized locally. No media downloads or looping sirens.
class LocalSignal {
  constructor() {
    this.output = null;
    this.player = null;
  }
  unlock() {
    try {
      if (!this.output || this.output.state === "closed") this.output = new AudioContext();
      if (this.output.state !== "running") this.output.resume().catch(() => {});
      return true;
    } catch {
      return false;
    }
  }
  stop() {
    if (this.player) {
      this.player.disconnect();
      this.player = null;
    }
  }
  play(short = false) {
    this.stop();
    if (!this.unlock()) return false;
    const audio = this.output;
    if (short) {
      // Gentle two-tone chime for Settings preview only.
      const master = audio.createGain();
      master.connect(audio.destination);
      this.player = master;
      for (let i = 0; i < 2; i++) {
        const osc = audio.createOscillator(),
          env = audio.createGain();
        const start = audio.currentTime + 0.21 * i;
        osc.frequency.value = [520, 660][i];
        env.gain.setValueAtTime(0, start);
        env.gain.linearRampToValueAtTime(0.08, start + 0.04);
        env.gain.setValueAtTime(0.08, start + 0.18);
        env.gain.linearRampToValueAtTime(0, start + 0.3);
        osc.connect(env);
        env.connect(master);
        osc.start(start);
        osc.stop(start + 0.31);
        if (i === 1)
          osc.onended = () => {
            if (this.player === master) this.stop();
          };
      }
      return true;
    }

    // Loud military-base / air-raid klaxon siren with layered brass harmonics and compressor.
    const comp = audio.createDynamicsCompressor();
    comp.threshold.value = -16;
    comp.knee.value = 12;
    comp.ratio.value = 8;
    comp.attack.value = 0.005;
    comp.release.value = 0.12;
    const master = audio.createGain();
    master.gain.value = 0.85;
    master.connect(comp);
    comp.connect(audio.destination);
    this.player = comp;

    const filter = audio.createBiquadFilter();
    filter.type = "lowpass";
    filter.frequency.value = 1800;
    filter.Q.value = 3.2;
    filter.connect(master);

    const oscA = audio.createOscillator();
    const oscB = audio.createOscillator();
    const oscSub = audio.createOscillator();
    const gA = audio.createGain();
    const gB = audio.createGain();
    const gSub = audio.createGain();
    oscA.type = "sawtooth";
    oscB.type = "square";
    oscSub.type = "sawtooth";
    gA.gain.value = 0.48;
    gB.gain.value = 0.32;
    gSub.gain.value = 0.25;

    const t0 = audio.currentTime + 0.02;
    const env = audio.createGain();
    env.gain.setValueAtTime(0.001, t0);
    env.gain.linearRampToValueAtTime(1.0, t0 + 0.18);

    // 3 heavy air-raid wail sweeps followed by 4 urgent base klaxon blasts (~10.5s total)
    let cursor = t0;
    for (let w = 0; w < 3; w++) {
      oscA.frequency.setValueAtTime(280, cursor);
      oscB.frequency.setValueAtTime(282, cursor);
      oscSub.frequency.setValueAtTime(140, cursor);
      filter.frequency.setValueAtTime(750, cursor);

      oscA.frequency.exponentialRampToValueAtTime(920, cursor + 1.15);
      oscB.frequency.exponentialRampToValueAtTime(926, cursor + 1.15);
      oscSub.frequency.exponentialRampToValueAtTime(460, cursor + 1.15);
      filter.frequency.exponentialRampToValueAtTime(2400, cursor + 1.15);

      oscA.frequency.exponentialRampToValueAtTime(300, cursor + 2.35);
      oscB.frequency.exponentialRampToValueAtTime(302, cursor + 2.35);
      oscSub.frequency.exponentialRampToValueAtTime(150, cursor + 2.35);
      filter.frequency.exponentialRampToValueAtTime(820, cursor + 2.35);
      cursor += 2.4;
    }

    // 4 sharp military base klaxon horn blasts
    for (let k = 0; k < 4; k++) {
      env.gain.setValueAtTime(0.05, cursor);
      env.gain.linearRampToValueAtTime(1.0, cursor + 0.04);
      oscA.frequency.setValueAtTime(520, cursor);
      oscB.frequency.setValueAtTime(780, cursor);
      oscSub.frequency.setValueAtTime(260, cursor);
      filter.frequency.setValueAtTime(2200, cursor);
      cursor += 0.42;
      env.gain.setValueAtTime(1.0, cursor);
      env.gain.linearRampToValueAtTime(0.05, cursor + 0.06);
      cursor += 0.16;
    }

    env.gain.setValueAtTime(0.05, cursor);
    env.gain.exponentialRampToValueAtTime(0.001, cursor + 0.25);
    const stopAt = cursor + 0.3;

    oscA.connect(gA);
    oscB.connect(gB);
    oscSub.connect(gSub);
    gA.connect(env);
    gB.connect(env);
    gSub.connect(env);
    env.connect(filter);

    oscA.start(t0);
    oscB.start(t0);
    oscSub.start(t0);
    oscA.stop(stopAt);
    oscB.stop(stopAt);
    oscSub.stop(stopAt);
    oscA.onended = () => {
      if (this.player === comp) this.stop();
    };
    return true;
  }
}
function startLocalAlerts() {
  const signal = new LocalSignal();
  const timerKey = "offlineTimer";
  let repeating = null;
  let reg = null;
  let activeTag = null;
  const allowed = () => window.Notification?.permission === "granted";
  function notify(title, body, tag) {
    if (!prefs.deviceNotes) return;
    if (!allowed() || !navigator.serviceWorker) {
      $("ringStatus").textContent = t.noNotify;
      return;
    }
    navigator.serviceWorker
      ?.getRegistration()
      .then(async (r) => {
        if (activeTag !== tag) return;
        if (!r?.active) {
          $("ringStatus").textContent = t.noNotify;
          return;
        }
        reg = r;
        await r.showNotification(title, {
          body,
          tag,
          silent: true,
          data: { path: location.pathname + location.search },
        });
        if (activeTag !== tag) closeNotification(tag);
      })
      .catch(() => {
        $("ringStatus").textContent = t.noNotify;
      });
  }
  function closeNotification(tag) {
    if (reg && tag)
      reg
        .getNotifications({ tag })
        .then((list) => list.forEach((n) => n.close()))
        .catch(() => {});
  }
  function stop() {
    signal.stop();
    closeNotification(activeTag);
    activeTag = null;
  }
  function ring(title, body, tag, play = true) {
    stop();
    activeTag = tag;
    $("ringHeadline").textContent = title;
    $("ringBody").textContent = body;
    $("ringStatus").textContent = "";
    const replayBtn = $("playSirenNow");
    if (replayBtn) {
      replayBtn.hidden = true;
      replayBtn.onclick = () => {
        if (signal.play(false)) {
          $("ringStatus").textContent = "";
          replayBtn.hidden = true;
        }
      };
    }
    if (!$("ringing").open) $("ringing").showModal();
    $("silence").focus();
    if (play) {
      if (!signal.play()) {
        $("ringStatus").textContent = t.noSound;
        if (replayBtn) replayBtn.hidden = false;
      }
      setTimeout(() => {
        if (activeTag === tag && signal.output?.state !== "running") {
          signal.stop();
          $("ringStatus").textContent = "Tap 'Sound emergency siren' below to play the loud alert.";
          if (replayBtn) replayBtn.hidden = false;
        }
      }, 350);
    }
    notify(title, body, tag);
  }
  function toneReady() {
    if (!signal.unlock()) $("permissions").textContent = t.noSound;
    else if (repeating) tick();
  }
  function tick() {
    const job = read(timerKey, null);
    repeating = job;
    $("timerStrip").hidden = !job;
    if (!job) return;
    const seconds = Math.ceil((job.due - Date.now()) / 1000);
    if (seconds <= 0) {
      if (read(timerKey, null)?.id !== job.id) return;
      save(timerKey, null);
      $("timerStrip").hidden = true;
      repeating = null;
      ring(t.reminders, t.reminderBody, "timer-" + job.id);
      return;
    }
    $("timerCopy").textContent =
      t.reminders + " · " + Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
    $("rearm").hidden = signal.output?.state === "running";
  }
  const rearm = document.createElement("button");
  rearm.id = "rearm";
  rearm.onclick = toneReady;
  rearm.textContent = t.enable;
  $("timerStrip").insertBefore(rearm, $("cancelTimer"));
  $("alarms").onclick = () => {
    $("allowSound").checked = !!prefs.sound;
    $("allowNotes").checked = !!prefs.deviceNotes && allowed();
    $("permissions").textContent = "";
    $("alarmTools").showModal();
    toneReady();
  };
  $("allowNotes").onchange = async (e) => {
    const input = e.target;
    input.disabled = true;
    try {
      const yes =
        input.checked &&
        !!window.Notification &&
        "serviceWorker" in navigator &&
        (allowed() || (await Notification.requestPermission()) === "granted");
      $("permissions").textContent = input.checked && !yes ? t.noNotify : "";
      input.checked = !!yes;
      prefs.deviceNotes = !!yes;
    } catch {
      input.checked = false;
      prefs.deviceNotes = false;
      $("permissions").textContent = t.noNotify;
    } finally {
      input.disabled = false;
      save("prefs", prefs);
    }
  };
  $("allowSound").onchange = (e) => {
    prefs.sound = e.target.checked;
    save("prefs", prefs);
    if (prefs.sound) signal.play(true);
  };
  $("alarmNow").onclick = () => {
    $("alarmTools").close();
    ring(t.localTitle, t.alarmExplain, "manual-" + uid());
  };
  $("schedule").onclick = () => {
    toneReady();
    if (!save(timerKey, { due: Date.now() + 1000 * Number($("alarmDelay").value), id: uid() })) {
      $("permissions").textContent = t.failed;
      return;
    }
    $("alarmTools").close();
    tick();
  };
  $("cancelTimer").onclick = () => {
    save(timerKey, null);
    tick();
  };
  $("silence").onclick = () => {
    stop();
    $("ringing").close();
  };
  $("ringing").onclose = stop;
  window.addEventListener("pagehide", stop);
  window.addEventListener("storage", (e) => {
    if (e.key === prefix + timerKey) tick();
  });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) tick();
  });
  // A browser can suspend audio across a reload. Re-arm during the next explicit interaction.
  document.addEventListener(
    "pointerdown",
    () => {
      if (prefs.sound || repeating) toneReady();
    },
    { once: true },
  );
  setInterval(tick, 500);
  tick();

  // Poll location-based emergency broadcasts every 5s and sound loud siren for matching cities.
  const seenKey = "seenBroadcasts";
  async function checkBroadcasts() {
    if (!city || offline) return;
    try {
      const resp = await fetch(
        "/api/citizen/broadcasts?location=" + encodeURIComponent(city),
        { cache: "no-store", signal: AbortSignal.timeout(4000) },
      );
      if (!resp.ok) return;
      const data = await resp.json();
      const list = data.broadcasts || [];
      if (!list.length) return;
      const seen = read(seenKey, []);
      const fresh = list.find((b) => !seen.includes(b.id));
      if (!fresh) return;
      save(seenKey, [fresh.id, ...seen].slice(0, 50));
      const scope =
        fresh.location === "all"
          ? "All cities"
          : (places.find((p) => p.id === fresh.location)?.name || fresh.location.toUpperCase());
      ring(
        "[" + fresh.severity.toUpperCase() + "] " + fresh.title,
        scope + " · " + fresh.message,
        "broadcast-" + fresh.id,
        true,
      );
    } catch {}
  }
  setInterval(checkBroadcasts, 5000);
  setTimeout(checkBroadcasts, 1500);

  return {
    checkBroadcasts,
    preview() {
      if (!signal.play(true)) toast(t.noSound);
    },
    approved(p) {
      if (
        !valid(p) ||
        p.status !== "published" ||
        !p.verified ||
        p.is_simulated ||
        p.data_source !== "live" ||
        !["High", "Severe"].includes(p.risk_level)
      )
        return;
      if (prefs.sound || prefs.deviceNotes)
        ring(
          p.headline,
          t.verified + " · " + t.until + " " + hm(p.expires_at),
          "plan-" + p.plan_id,
          !!prefs.sound,
        );
    },
    reconcile(p) {
      if (activeTag?.startsWith("plan-") && (!valid(p) || "plan-" + p.plan_id !== activeTag || !p.verified)) {
        stop();
        $("ringing").close();
      }
    },
  };
}

function watchIndicator() {
  let status = null;
  const pill = $("watchClock");
  function paint() {
    if (!status) {
      pill.textContent = "—";
      pill.dataset.phase = "lost";
      pill.title = t.localStatus;
      return;
    }
    const secs = Math.max(0, Math.ceil((Date.parse(status.next_check_at) - Date.now()) / 1000));
    pill.dataset.phase = status.running ? "run" : status.enabled ? "on" : "off";
    pill.textContent = status.running
      ? status.checked + "/" + status.total
      : !status.enabled
        ? "Off"
        : Math.floor(secs / 60) + ":" + String(secs % 60).padStart(2, "0");
    pill.title = status.running
      ? "Checking cities"
      : status.enabled
        ? "Next automatic check · " + hm(status.next_check_at)
        : "Automatic monitoring is disabled";
  }
  async function get() {
    try {
      const resp = await fetch("/api/watch/status", { cache: "no-store", signal: AbortSignal.timeout(4000) });
      status = resp.ok ? await resp.json() : null;
    } catch {
      status = null;
    }
    paint();
  }
  get();
  setInterval(get, 5000);
  setInterval(paint, 1000);
  window.addEventListener("online", get);
  window.addEventListener("offline", () => {
    status = null;
    paint();
  });
}
