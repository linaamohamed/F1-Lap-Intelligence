/* F1 Lap Intelligence — intro ("lights out" + drift), synthesised sound and motion layer.
 * Runs inside the Streamlit page (injected once per page load by dashboard.py).
 * All sounds are generated live with the Web Audio API: no audio files.
 * Browsers only allow sound after a click, so the intro waits on a "START ENGINE" button.
 * Add ?intro=0 to the URL to skip the intro.
 */
(function () {
  "use strict";
  const W = window, D = document;
  if (W.__f1fx && W.__f1fx.destroy) W.__f1fx.destroy();

  const store = {
    get(k) { try { return W.localStorage.getItem(k); } catch (e) { return null; } },
    set(k, v) { try { W.localStorage.setItem(k, v); } catch (e) { /* private mode */ } }
  };
  const S = { sound: store.get("f1fx_sound") !== "0", ctx: null, comp: null, master: null, noise: null };
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const mk = (tag, cls, html) => { const e = D.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
  const cleanups = [];
  const on = (t, ev, fn, opt) => { t.addEventListener(ev, fn, opt); cleanups.push(() => t.removeEventListener(ev, fn, opt)); };

  /* =============================================================== audio */
  function audio() {
    if (!S.sound) return null;
    if (!S.ctx) {
      const C = W.AudioContext || W.webkitAudioContext;
      if (!C) return null;
      const c = new C();
      const comp = c.createDynamicsCompressor();
      comp.threshold.value = -16; comp.ratio.value = 4; comp.attack.value = 0.004; comp.release.value = 0.2;
      comp.connect(c.destination);
      const buf = c.createBuffer(1, c.sampleRate * 2, c.sampleRate);
      const d = buf.getChannelData(0);
      for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
      S.ctx = c; S.comp = comp; S.noise = buf;
      newMaster();
    }
    if (S.ctx.state === "suspended") S.ctx.resume();
    return S.ctx;
  }
  function newMaster() { const m = S.ctx.createGain(); m.gain.value = 0.9; m.connect(S.comp); S.master = m; }
  /* fade out everything that is playing (used by skip / mute) */
  function hush(fade) {
    const c = S.ctx; if (!c || !S.master) return;
    const old = S.master, t = c.currentTime;
    old.gain.cancelScheduledValues(t); old.gain.setValueAtTime(old.gain.value, t); old.gain.linearRampToValueAtTime(0, t + fade);
    setTimeout(() => { try { old.disconnect(); } catch (e) { /* gone */ } }, fade * 1000 + 120);
    newMaster();
  }
  function noise(c) { const s = c.createBufferSource(); s.buffer = S.noise; s.loop = true; s.loopStart = Math.random(); return s; }
  function filt(c, type, f, q) { const b = c.createBiquadFilter(); b.type = type; b.frequency.value = f; if (q) b.Q.value = q; return b; }
  function chain(...n) { for (let i = 0; i < n.length - 1; i++) n[i].connect(n[i + 1]); return n[n.length - 1]; }

  /* Turbo-hybrid-ish engine: stacked oscillators -> soft clip -> tracking low-pass */
  function engine(c, t0, tEnd) {
    const out = c.createGain(); out.gain.value = 0; out.gain.setValueAtTime(0, t0);
    const lp = filt(c, "lowpass", 400, 2.5);
    const ws = c.createWaveShaper(); const n = 1024, cur = new Float32Array(n);
    for (let i = 0; i < n; i++) { const x = i / (n - 1) * 2 - 1; cur[i] = Math.tanh(2.4 * x); }
    ws.curve = cur; ws.oversample = "2x";
    const mix = c.createGain(); mix.gain.value = 0.45;
    const parts = [["sawtooth", 1, 0.55], ["square", 2.004, 0.2], ["sawtooth", 0.5, 0.42], ["triangle", 3.995, 0.1], ["sawtooth", 1.498, 0.12]];
    const oscs = parts.map(([type, mult, g]) => {
      const o = c.createOscillator(); o.type = type;
      const gg = c.createGain(); gg.gain.value = g; o.connect(gg); gg.connect(mix);
      o.start(t0); o.stop(tEnd); return { o, mult };
    });
    // combustion rasp: noise amplitude-modulated near the firing frequency
    const rasp = noise(c); const rg = c.createGain(); rg.gain.value = 0.05;
    chain(rasp, filt(c, "bandpass", 900, 0.8), rg, mix); rasp.start(t0); rasp.stop(tEnd);
    chain(mix, ws, lp, out, S.master);
    const lpf = f => Math.min(f * 8 + 300, 9500);
    const api = {
      set(f, t) { oscs.forEach(({ o, mult }) => o.frequency.setValueAtTime(f * mult, t)); lp.frequency.setValueAtTime(lpf(f), t); return api; },
      to(f, t, exp) {
        oscs.forEach(({ o, mult }) => exp ? o.frequency.exponentialRampToValueAtTime(f * mult, t) : o.frequency.linearRampToValueAtTime(f * mult, t));
        lp.frequency.linearRampToValueAtTime(lpf(f), t); return api;
      },
      vol(v, t) { out.gain.linearRampToValueAtTime(v, t); return api; }
    };
    return api;
  }
  /* 1.6 L V6 turbo-hybrid: crank-order harmonic stack (firing order = 3rd crank harmonic dominates),
   * exhaust rasp amplitude-modulated at the firing frequency, saturation, throttle-tracking tone, turbo whistle. */
  function v6(c, dest) {
    const re = new Float32Array(26), im = new Float32Array(26);
    const amp = { 1: .16, 2: .2, 3: 1, 4: .14, 5: .1, 6: .58, 7: .07, 8: .09, 9: .38, 10: .05, 11: .04, 12: .26, 15: .15, 18: .1, 21: .06, 24: .04 };
    Object.keys(amp).forEach(k => { im[+k] = amp[k]; });
    const wave = c.createPeriodicWave(re, im);
    const mix = c.createGain(); mix.gain.value = 0.3;
    const oscs = [0, 9, -7].map(cents => { const o = c.createOscillator(); o.setPeriodicWave(wave); o.detune.value = cents; o.connect(mix); return o; });
    const sub = c.createOscillator(); sub.type = "sine"; const subG = c.createGain(); subG.gain.value = 0.3; chain(sub, subG, mix);
    const n = noise(c), bp = filt(c, "bandpass", 1700, 0.7), am = c.createGain(); am.gain.value = 0.5;
    const amOsc = c.createOscillator(); amOsc.type = "square"; const amD = c.createGain(); amD.gain.value = 0.5; amOsc.connect(amD); amD.connect(am.gain);
    const raspG = c.createGain(); raspG.gain.value = 0.24; chain(n, bp, am, raspG, mix);
    const ws = c.createWaveShaper(), cur = new Float32Array(2048);
    for (let i = 0; i < 2048; i++) cur[i] = Math.tanh(2.8 * (i / 2047 * 2 - 1));
    ws.curve = cur; ws.oversample = "4x";
    const body = filt(c, "peaking", 190, 1); body.gain.value = 5;
    const tone = filt(c, "lowpass", 2000, 0.9);
    const out = c.createGain(); out.gain.value = 0;
    chain(mix, ws, body, tone, out, dest);
    const turbo = c.createOscillator(); turbo.type = "sine"; const tg = c.createGain(); tg.gain.value = 0; chain(turbo, tg, dest);
    const all = [...oscs, sub, n, amOsc, turbo];
    const api = {
      start(t, tEnd) { all.forEach(o => { o.start(t); o.stop(tEnd); }); return api; },
      at(t, rpm, thr, vol, jump) {      // engine state at time t (linear ramp from the previous state unless jump)
        const f = Math.max(rpm, 1) / 60, R = jump ? "setValueAtTime" : "linearRampToValueAtTime";
        oscs.forEach(o => o.frequency[R](f, t)); sub.frequency[R](f * 0.5, t); amOsc.frequency[R](f * 3, t);
        bp.frequency[R](900 + rpm * 0.12, t);
        tone.frequency[R](Math.min(14000, (500 + rpm * 0.5) * (0.3 + 0.9 * thr)), t);
        turbo.frequency[R](1800 + rpm * 0.32, t); tg.gain[R](vol * (0.004 + 0.012 * thr * Math.min(1, rpm / 9000)), t);
        out.gain[R](vol * (0.45 + 0.55 * thr), t);
        return api;
      }
    };
    return api;
  }
  /* exhaust backfire on the overrun */
  function pop(c, t, dest, k) {
    const s = noise(c), g = c.createGain(); g.gain.setValueAtTime(0, t);
    g.gain.linearRampToValueAtTime(0.5 * k, t + 0.003); g.gain.exponentialRampToValueAtTime(0.001, t + 0.05);
    chain(s, filt(c, "bandpass", 900 + Math.random() * 900, 1.2), g, dest); s.start(t); s.stop(t + 0.06);
    const o = c.createOscillator(); o.frequency.setValueAtTime(95, t); o.frequency.exponentialRampToValueAtTime(40, t + 0.07);
    const og = c.createGain(); og.gain.setValueAtTime(0.35 * k, t); og.gain.exponentialRampToValueAtTime(0.001, t + 0.08);
    chain(o, og, dest); o.start(t); o.stop(t + 0.09);
  }
  const TOP = [0, 24, 32, 41, 52, 66];            // speed (m/s) at 12,000 rpm in each gear
  function speedAt(p, tau) {                       // same speed profile the 3D car drives
    const la = p.brake - p.out, br = p.d0 - p.brake;
    if (tau <= 0) return 0;
    if (tau < la) return p.vmax * tau / la;
    if (tau < la + br) return p.vmax + (p.vd - p.vmax) * (tau - la) / br;
    if (tau < la + br + p.dd) return p.vd;
    return p.vd + 30 * (tau - la - br - p.dd);
  }
  /* engine soundtrack for the whole intro: ignition, idle, a rev per start light, launch revs, launch with
   * gear changes (ignition cuts), braking with downshift blips and backfires, drift on the limiter, exit. */
  function driveSound(c, T, p) {
    const bus = c.createGain(), dlp = filt(c, "lowpass", 16000, 0.5); chain(bus, dlp, S.master);
    const end = p.exit + 1.2, dt = 0.025, e = v6(c, bus).start(T, T + end);
    const L4 = p.L[4], la = p.brake - p.out, br = p.d0 - p.brake;
    const pulse = x => x < 0 ? 0 : x < 0.12 ? x / 0.12 : Math.exp(-(x - 0.12) * 6);
    let gear = 1, prev = 0;
    for (let t = 0; t <= end + 1e-6; t += dt) {
      const tau = t - p.out; let rpm, thr, vol = 0.95;
      if (t < 0.28) { rpm = 280 + t * 2500; thr = 0.3; vol = 0.55; }                       // starter motor
      else if (t < 0.5) { rpm = 900 + (t - 0.28) / 0.22 * 7400; thr = 1; }                  // catch + flare
      else if (tau < 0) {
        let base = 4300 + Math.sin(t * 9) * 90 + (t < 1 ? (1 - t) * 6000 : 0);
        const k = clamp((t - L4 - 0.45) / 0.35, 0, 1);
        base = base + (10800 - base) * k + (k > 0.99 ? (Math.random() - 0.5) * 500 : 0);  // launch revs, anti-stall flutter
        let pk = 0; p.L.forEach((l, i) => { if (t > l - 0.01 && t < L4 + 0.45) pk = Math.max(pk, pulse(t - l) * (8200 + i * 550 - base)); });
        rpm = base + Math.max(0, pk); thr = k > 0 ? 0.7 : 0.15 + 0.85 * clamp(pk / 4000, 0, 1);
      } else {
        const v = speedAt(p, tau), off = tau >= la && tau < la + br;
        let r = 12000 * v / TOP[gear];
        if (!off) {
          while (r > 11900 && gear < 5) {                                                     // up-shift: ignition cut
            e.at(T + t - 0.004, prev, 0.05, vol); gear++; r = 12000 * v / TOP[gear];
            e.at(T + t + 0.014, r, 0.05, vol, true);
          }
        } else if (r < 8400 && gear > 1) {                                                    // down-shift: throttle blip
          gear--; r = 12000 * v / TOP[gear]; e.at(T + t + 0.012, r + 700, 0.75, vol);
        }
        if (tau < 0.6) r = Math.max(r, 10800 - tau * 1500);                                 // clutch slip off the line
        thr = off ? 0 : 1;
        if (tau >= la + br && tau < la + br + p.dd) { r += 1300 * (0.7 + 0.3 * Math.sin(t * 9)); thr = 0.85; }  // wheelspin in the drift
        if (r > 12000) r = 11650 + Math.random() * 450;                                     // limiter bounce
        rpm = r;
        if (off && Math.random() < 0.3) pop(c, T + t + Math.random() * dt, bus, 0.6 + Math.random() * 0.6);
        if (t > p.slam + 0.6) vol *= clamp(1 - (t - p.slam - 0.6) / 1.6, 0, 1);
      }
      e.at(T + t, rpm, thr, vol); prev = rpm;
    }
    // the camera pulls away from the car for the drift shot
    if (p.is3d) {
      bus.gain.setValueAtTime(1, T + p.brake); bus.gain.linearRampToValueAtTime(0.5, T + p.slam); bus.gain.linearRampToValueAtTime(0.35, T + end);
      dlp.frequency.setValueAtTime(16000, T + p.brake); dlp.frequency.exponentialRampToValueAtTime(3400, T + p.slam);
    }
    bus.gain.setValueAtTime(bus.gain.value, T + end - 0.4); bus.gain.linearRampToValueAtTime(0, T + end);
  }
  /* grandstand crowd: murmur bed, individual shouts, applause and whistles; level follows the race */
  function crowd(c, T, p) {
    const end = p.exit + 1.6;
    const lvl = t => {
      if (t < p.out) return t < p.L[0] ? 0.35 : 0.24;                                       // tense during the lights
      if (t < p.out + 0.3) return 0.24 + (t - p.out) / 0.3 * 0.76;                          // lights out roar
      if (t < p.slam) return Math.max(0.6, 1 - (t - p.out - 0.3) * 0.12);
      if (t < p.slam + 0.25) return 1;
      return Math.max(0, 1 - (t - p.slam - 0.25) / (end - p.slam - 0.25));
    };
    const out = c.createGain(); out.gain.value = 0.5; out.connect(S.master);
    const bed = c.createGain(); bed.gain.value = 0; bed.connect(out);
    const src = noise(c);
    [[480, 1, 0.7], [1050, 1.4, 0.5], [2400, 1.8, 0.22]].forEach(([f, q, g]) => { const gg = c.createGain(); gg.gain.value = g; chain(src, filt(c, "bandpass", f, q), gg, bed); });
    const surge = c.createOscillator(); surge.frequency.value = 0.6; const sd = c.createGain(); sd.gain.value = 0.12; chain(surge, sd); sd.connect(bed.gain);
    src.start(T); src.stop(T + end); surge.start(T); surge.stop(T + end);
    for (let t = 0; t <= end; t += 0.05) bed.gain.linearRampToValueAtTime(0.06 + 0.42 * lvl(t), T + t);
    // individual voices ("woo!", "yeah!")
    for (let v = 0; v < 14; v++) {
      const o = c.createOscillator(); o.type = "sawtooth";
      const base = 150 + Math.random() * 260; o.frequency.value = base;
      const vib = c.createOscillator(); vib.frequency.value = 4.5 + Math.random() * 2; const vd = c.createGain(); vd.gain.value = base * 0.025; chain(vib, vd); vd.connect(o.frequency);
      const g = c.createGain(); g.gain.value = 0;
      const f1 = filt(c, "bandpass", 650 + Math.random() * 250, 5), f2 = filt(c, "bandpass", 1100 + Math.random() * 300, 6);
      o.connect(f1); o.connect(f2); f1.connect(g); f2.connect(g); g.connect(out);
      [o, vib].forEach(x => { x.start(T); x.stop(T + end); });
      let t = Math.random() * 0.8;
      while (t < end - 0.6) {
        const k = lvl(t), len = 0.3 + Math.random() * 0.6, pk = 0.05 * k * (0.5 + Math.random());
        g.gain.setValueAtTime(0, T + t); g.gain.linearRampToValueAtTime(pk, T + t + 0.08); g.gain.linearRampToValueAtTime(pk * 0.7, T + t + len * 0.7); g.gain.linearRampToValueAtTime(0, T + t + len);
        o.frequency.setValueAtTime(base, T + t); o.frequency.linearRampToValueAtTime(base * (1.1 + Math.random() * 0.25), T + t + len * 0.4); o.frequency.linearRampToValueAtTime(base * 0.9, T + t + len);
        t += len + 0.15 + Math.random() / (0.35 + 3 * k);
      }
    }
    // applause
    for (let t = 0; t < end - 0.3; t += 0.02) {
      if (Math.random() > 0.02 * 30 * lvl(t)) continue;
      const s = noise(c), g = c.createGain(), tt = T + t + Math.random() * 0.02;
      g.gain.setValueAtTime(0.05 + Math.random() * 0.08, tt); g.gain.exponentialRampToValueAtTime(0.001, tt + 0.03);
      chain(s, filt(c, "bandpass", 1200 + Math.random() * 1800, 1.5), g, out); s.start(tt); s.stop(tt + 0.035);
    }
    // whistles at lights out and at the finish
    [p.out + 0.2, p.slam + 0.1].forEach(t0 => {
      for (let k = 0; k < 4; k++) {
        const t = T + t0 + Math.random() * 0.9, f = 2300 + Math.random() * 900;
        const o = c.createOscillator(); o.frequency.setValueAtTime(f, t); o.frequency.linearRampToValueAtTime(f * 1.12, t + 0.15); o.frequency.linearRampToValueAtTime(f * 0.95, t + 0.6);
        const g = c.createGain(); g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(0.025, t + 0.04); g.gain.linearRampToValueAtTime(0, t + 0.6);
        chain(o, g, out); o.start(t); o.stop(t + 0.65);
      }
    });
  }
  /* tyre squeal; env = 0..1 envelope sampled over the duration */
  function screech(c, t, dur, env) {
    const g = c.createGain(); g.gain.setValueAtTime(0, c.currentTime);
    const amp = new Float32Array(env.length); for (let i = 0; i < env.length; i++) amp[i] = 0.5 * env[i];
    amp[amp.length - 1] = 0; g.gain.setValueCurveAtTime(amp, t, dur);
    const src = noise(c);
    const b1 = filt(c, "bandpass", 3200, 7); b1.frequency.setValueAtTime(3300, t); b1.frequency.linearRampToValueAtTime(2500, t + dur);
    const b2 = filt(c, "bandpass", 1850, 16); b2.frequency.setValueAtTime(1900, t); b2.frequency.linearRampToValueAtTime(1450, t + dur);
    const g2 = c.createGain(); g2.gain.value = 1.6;
    src.connect(b1); b1.connect(g); chain(src, b2, g2, g);
    const o = c.createOscillator(); o.type = "sawtooth"; o.frequency.setValueAtTime(1750, t); o.frequency.linearRampToValueAtTime(1400, t + dur);
    const lfo = c.createOscillator(); lfo.frequency.value = 11; const lg = c.createGain(); lg.gain.value = 80; chain(lfo, lg); lg.connect(o.frequency);
    const og = c.createGain(); og.gain.value = 0.045; chain(o, filt(c, "lowpass", 2600), og, g);
    g.connect(S.master);
    [src, o, lfo].forEach(n => { n.start(t); n.stop(t + dur + 0.05); });
  }
  function thump(c, t) {
    const o = c.createOscillator(); o.type = "sine"; o.frequency.setValueAtTime(120, t); o.frequency.exponentialRampToValueAtTime(30, t + 0.6);
    const g = c.createGain(); g.gain.value = 0; g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(1, t + 0.012); g.gain.exponentialRampToValueAtTime(0.001, t + 0.8);
    chain(o, g, S.master); o.start(t); o.stop(t + 0.85);
  }
  function whoosh(c, t, len, peak) {
    const s = noise(c); const b = filt(c, "bandpass", 300, 1.1);
    b.frequency.setValueAtTime(300, t); b.frequency.exponentialRampToValueAtTime(2600, t + len * 0.45); b.frequency.exponentialRampToValueAtTime(500, t + len);
    const g = c.createGain(); g.gain.value = 0; g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(peak, t + len * 0.4); g.gain.linearRampToValueAtTime(0, t + len);
    chain(s, b, g, S.master); s.start(t); s.stop(t + len + 0.05);
  }
  function tick() {
    const c = audio(); if (!c) return; const t = c.currentTime + 0.005;
    const s = noise(c); const g = c.createGain(); g.gain.setValueAtTime(0.22, t); g.gain.exponentialRampToValueAtTime(0.001, t + 0.045);
    chain(s, filt(c, "highpass", 2600), g, S.master); s.start(t); s.stop(t + 0.06);
    const o = c.createOscillator(); o.frequency.value = 2300; const og = c.createGain(); og.gain.setValueAtTime(0.05, t); og.gain.exponentialRampToValueAtTime(0.001, t + 0.03);
    chain(o, og, S.master); o.start(t); o.stop(t + 0.04);
  }
  function rev() {   // short blip, used for the race-replay play button
    const c = audio(); if (!c) return; const t = c.currentTime + 0.02;
    const e = engine(c, t, t + 1.3);
    e.set(70, t).vol(0.45, t + 0.08).to(290, t + 0.55, true).to(210, t + 0.62).to(240, t + 0.9).vol(0.45, t + 0.75).vol(0, t + 1.25);
  }

  /* ================================================================ intro */
  /* 3D scene: ES modules shipped as text by dashboard.py; each becomes a blob: URL with its imports rewritten */
  function load3D() {
    if (W.__f1mod3d) return W.__f1mod3d;
    const src = W.__f1mods;
    if (!src || !src.f1fx3d || !src.three) return Promise.reject(new Error("3D sources not shipped"));
    const urls = {};
    const key = spec => { const m = /^__(\w+)__$/.exec(spec); if (m) return m[1] === "THREE" ? "three" : m[1]; return spec === "three" ? "three" : spec.split("/").pop().replace(/\.js$/, ""); };
    const url = name => {
      if (urls[name]) return urls[name];
      if (src[name] == null) throw new Error("missing module " + name);
      const code = name === "three" ? src[name] : src[name].replace(/(\bfrom\s*)(['"])([^'"]+)\2/g, (m, pre, q, spec) => pre + q + url(key(spec)) + q);
      return (urls[name] = URL.createObjectURL(new Blob([code], { type: "text/javascript" })));
    };
    try { W.__f1mod3d = import(url("f1fx3d")); } catch (e) { return Promise.reject(e); }
    W.__f1mod3d.catch(() => { W.__f1mod3d = null; });
    return W.__f1mod3d;
  }
  const ARC3D = Math.PI * 22;                      // length of the 3D hairpin (radius 22 m)
  let intro = null;

  function buildIntro(auto) {
    if (intro) intro.kill(true);
    const root = mk("div"); root.id = "f1-intro";
    root.innerHTML =
      '<canvas class="f1i-3d"></canvas><div class="f1i-vig"></div><div class="f1i-floor"></div><canvas class="f1i-skid"></canvas><canvas class="f1i-fx"></canvas>' +
      '<div class="f1i-gantry">' + '<div class="f1i-pod"><i></i><i></i></div>'.repeat(5) + '</div>' +
      '<div class="f1i-center"><div class="f1i-kicker">/// BIG DATA ANALYTICS · PYSPARK</div>' +
      '<div class="f1i-title">F1 Lap <span>Intelligence</span></div>' +
      '<div class="f1i-sub">Every timed lap of 2018 – 2026, decoded.</div>' +
      '<button class="f1i-start" type="button"><svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round">' +
      '<path d="M12 3v8"/><path d="M6.3 6.8a8 8 0 1 0 11.4 0"/></svg>START<br>ENGINE</button>' +
      '<div class="f1i-hint">' + (S.sound ? '🔊 <b>Turn your sound up</b> · Enter to start · Esc to skip' : '🔇 Sound is off (bottom-right button) · Enter to start') + '</div></div>' +
      '<div class="f1i-lo">LIGHTS OUT</div>' +
      '<div class="f1i-final"><div class="sl">///</div><div class="t">F1 Lap<br><span>Intelligence</span></div>' +
      '<div class="s">2018 – 2026 · every timed lap · powered by PySpark</div></div>' +
      '<div class="f1i-wipe"></div><button class="f1i-skip" type="button">Skip intro ›</button>';
    D.body.appendChild(root);

    const pods = [...root.querySelectorAll(".f1i-pod")];
    const skid = root.querySelector(".f1i-skid"), fx = root.querySelector(".f1i-fx");
    const sk = skid.getContext("2d"), cx = fx.getContext("2d");
    let Wd = 0, Ht = 0, dpr = 1;
    function size() {
      dpr = Math.min(W.devicePixelRatio || 1, 2); Wd = W.innerWidth; Ht = W.innerHeight;
      [skid, fx].forEach(cv => { cv.width = Wd * dpr; cv.height = Ht * dpr; });
      sk.setTransform(dpr, 0, 0, dpr, 0, 0); cx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    size();
    const onResize = () => size();
    W.addEventListener("resize", onResize);

    // smoke sprite
    const spr = D.createElement("canvas"); spr.width = spr.height = 128;
    const sg = spr.getContext("2d"), grd = sg.createRadialGradient(64, 64, 0, 64, 64, 64);
    grd.addColorStop(0, "rgba(235,235,242,1)"); grd.addColorStop(0.45, "rgba(200,200,212,.55)"); grd.addColorStop(1, "rgba(180,180,195,0)");
    sg.fillStyle = grd; sg.fillRect(0, 0, 128, 128);
    const glow = D.createElement("canvas"); glow.width = glow.height = 128;
    const gg = glow.getContext("2d"), g2 = gg.createRadialGradient(64, 64, 0, 64, 64, 64);
    g2.addColorStop(0, "rgba(255,40,20,.9)"); g2.addColorStop(1, "rgba(255,0,0,0)"); gg.fillStyle = g2; gg.fillRect(0, 0, 128, 128);

    let phase = "idle", raf = 0, start = 0, plan = null, dead = false;
    const timers = [];
    const later = (fn, ms) => timers.push(setTimeout(fn, ms));
    const parts = [];
    let lastWheels = null, lastPos = null;

    // real-time 3D scene (falls back to the 2D canvas intro if WebGL or the modules are unavailable)
    let s3d = null;
    const ready3d = load3D().then(m => {
      if (dead || !m.webglOK()) return;
      s3d = m.createIntro3D(root.querySelector(".f1i-3d"));
      root.classList.add("is3d");
    }).catch(e => console.warn("F1 3D intro unavailable, using 2D", e));

    function kill(instant) {
      if (dead) return; dead = true;
      cancelAnimationFrame(raf); timers.forEach(clearTimeout);
      if (s3d) { const s = s3d; s3d = null; setTimeout(() => s.dispose(), instant ? 0 : 400); }
      W.removeEventListener("resize", onResize); D.removeEventListener("keydown", onKey, true);
      if (instant) { root.remove(); } else { root.classList.add("fast"); setTimeout(() => root.remove(), 380); }
      intro = null;
    }
    function finish(skipped) {
      if (dead) return;
      if (skipped) { hush(0.35); kill(false); } else { kill(true); }
      reveal();
    }

    function go() {
      if (phase !== "idle") return;
      phase = "arm";
      const c = audio();                       // created inside the click, so the browser allows sound
      root.classList.add("go");
      // give the 3D scene up to 1.5 s to finish loading, then start the sequence
      Promise.race([ready3d, new Promise(r => setTimeout(r, 1500))]).then(() => { if (!dead) run(c); });
    }
    function run(c) {
      phase = "run";
      const is3d = !!s3d;
      // FIA procedure: five red lights come on one per second; after all five are lit there is a random
      // pause (here 0.8 - 2.2 s) and then all lights go out together = race start
      const L = [1, 2, 3, 4, 5];
      const out = L[4] + 0.8 + Math.random() * 1.4;
      const p = is3d
        ? { brake: out + 2.0, vmax: 64, dd: 2.7 }
        : { brake: out + 0.9, vmax: 42, dd: 2.9 };
      p.d0 = p.brake + (is3d ? 0.7 : 0.35);
      p.vd = is3d ? ARC3D / p.dd : 26;
      p.slam = is3d ? p.d0 + p.dd + 0.15 : p.d0 + p.dd - 0.35;
      p.exit = p.slam + (is3d ? 2.6 : 1.8);
      plan = Object.assign(p, { L, out, is3d, flags: {} });
      start = performance.now() + 60;
      if (s3d) s3d.go(plan, start);
      if (c) {
        const T = c.currentTime + 0.06;
        driveSound(c, T, plan);
        crowd(c, T, plan);
        // tyre squeal: wheelspin off the line, then the drift
        const spin = new Float32Array(32); for (let i = 0; i < 32; i++) spin[i] = 0.45 * (1 - i / 31);
        screech(c, T + out, 0.8, spin);
        const env = new Float32Array(96), u0 = is3d ? -0.08 : 0, span = is3d ? 1.16 : 1;
        for (let i = 0; i < env.length; i++) {
          const u = u0 + span * i / (env.length - 1);
          env[i] = Math.min(1, (is3d ? 0.82 * Math.pow(Math.sin(Math.PI * clamp((u + 0.08) / 1.12, 0, 1)), 0.65) : slip(u)) / 0.7);
        }
        screech(c, T + p.d0 + u0 * p.dd, span * p.dd, env);
        if (!is3d) whoosh(c, T + p.d0 - 0.1, 1.0, 0.25);
        thump(c, T + p.slam); whoosh(c, T + p.slam - 0.15, 0.9, 0.3);
        whoosh(c, T + p.exit, 0.9, 0.22);
      }
      loop();
    }

    function slip(u) { return 0.85 * Math.pow(Math.sin(Math.PI * clamp((u - 0.16) / 0.72, 0, 1)), 0.7); }
    function path(u) {
      const P = [[-0.16 * Wd, 0.80 * Ht], [0.62 * Wd, 0.99 * Ht], [0.93 * Wd, 0.52 * Ht], [0.55 * Wd, -0.25 * Ht]];
      const v = 1 - u;
      const x = v * v * v * P[0][0] + 3 * v * v * u * P[1][0] + 3 * v * u * u * P[2][0] + u * u * u * P[3][0];
      const y = v * v * v * P[0][1] + 3 * v * v * u * P[1][1] + 3 * v * u * u * P[2][1] + u * u * u * P[3][1];
      const dx = 3 * v * v * (P[1][0] - P[0][0]) + 6 * v * u * (P[2][0] - P[1][0]) + 3 * u * u * (P[3][0] - P[2][0]);
      const dy = 3 * v * v * (P[1][1] - P[0][1]) + 6 * v * u * (P[2][1] - P[1][1]) + 3 * u * u * (P[3][1] - P[2][1]);
      return { x, y, a: Math.atan2(dy, dx) };
    }

    function drawCar(g, x, y, ang, s, steer) {
      g.save(); g.translate(x, y); g.rotate(ang); g.scale(s, s);
      // shadow
      g.fillStyle = "rgba(0,0,0,.55)"; g.beginPath(); g.ellipse(4, 6, 96, 44, 0, 0, Math.PI * 2); g.fill();
      const tyre = (tx, ty, w, h, rot) => {
        g.save(); g.translate(tx, ty); g.rotate(rot || 0);
        g.fillStyle = "#0d0d0f"; g.fillRect(-w / 2, -h / 2, w, h);
        g.fillStyle = "#2b2b31"; for (let k = -w / 2 + 3; k < w / 2 - 2; k += 5) g.fillRect(k, -h / 2, 2, h);
        g.restore();
      };
      // suspension
      g.strokeStyle = "#3a3a44"; g.lineWidth = 3;
      g.beginPath(); g.moveTo(-40, -14); g.lineTo(-51, -31); g.moveTo(-40, 14); g.lineTo(-51, 31);
      g.moveTo(38, -6); g.lineTo(51, -30); g.moveTo(38, 6); g.lineTo(51, 30); g.stroke();
      tyre(-51, -32, 32, 19); tyre(-51, 32, 32, 19);
      tyre(51, -30, 26, 16, steer); tyre(51, 30, 26, 16, steer);
      // rear wing
      g.fillStyle = "#8f0400"; g.fillRect(-92, -36, 16, 72);
      g.fillStyle = "#E10600"; g.fillRect(-90, -36, 6, 72);
      g.fillStyle = "#111"; g.fillRect(-92, -38, 16, 5); g.fillRect(-92, 33, 16, 5);
      // floor + sidepods
      g.fillStyle = "#16161a"; g.beginPath();
      g.moveTo(-76, -24); g.lineTo(-30, -28); g.lineTo(18, -24); g.lineTo(40, -10); g.lineTo(40, 10); g.lineTo(18, 24); g.lineTo(-30, 28); g.lineTo(-76, 24); g.closePath(); g.fill();
      const body = g.createLinearGradient(0, -24, 0, 24);
      body.addColorStop(0, "#9e0400"); body.addColorStop(0.5, "#ff2a1a"); body.addColorStop(1, "#9e0400");
      g.fillStyle = body; g.beginPath();
      g.moveTo(-78, -9); g.lineTo(-44, -21); g.lineTo(4, -22); g.lineTo(26, -9); g.lineTo(26, 9); g.lineTo(4, 22); g.lineTo(-44, 21); g.lineTo(-78, 9); g.closePath(); g.fill();
      // nose
      g.beginPath(); g.moveTo(20, -8); g.lineTo(84, -4); g.lineTo(86, 0); g.lineTo(84, 4); g.lineTo(20, 8); g.closePath(); g.fill();
      // front wing
      g.fillStyle = "#1a1a1f"; g.beginPath(); g.moveTo(74, -42); g.lineTo(88, -40); g.lineTo(90, 40); g.lineTo(74, 42); g.lineTo(80, 0); g.closePath(); g.fill();
      g.fillStyle = "#E10600"; g.fillRect(84, -40, 5, 80);
      // livery stripe
      g.strokeStyle = "rgba(255,255,255,.9)"; g.lineWidth = 3; g.beginPath(); g.moveTo(-74, 0); g.lineTo(-20, 0); g.moveTo(22, 0); g.lineTo(82, 0); g.stroke();
      // cockpit, helmet, halo
      g.fillStyle = "#08080a"; g.beginPath(); g.ellipse(2, 0, 17, 10, 0, 0, Math.PI * 2); g.fill();
      g.fillStyle = "#FFD12E"; g.beginPath(); g.arc(-1, 0, 6.5, 0, Math.PI * 2); g.fill();
      g.strokeStyle = "#222"; g.lineWidth = 3.2; g.beginPath(); g.moveTo(-10, -9); g.quadraticCurveTo(18, -11, 20, 0); g.quadraticCurveTo(18, 11, -10, 9); g.stroke();
      // rain light
      g.fillStyle = "#ff3b30"; g.fillRect(-97, -3, 5, 6);
      g.restore();
    }

    function wheelPos(x, y, ang, s) {
      const ca = Math.cos(ang), sa = Math.sin(ang);
      return [-32, 32].map(ly => ({ x: x + (-51 * ca - ly * sa) * s, y: y + (-51 * sa + ly * ca) * s }));
    }

    function loop() {
      if (dead) return;
      raf = requestAnimationFrame(loop);
      const t = (performance.now() - start) / 1000, p = plan, F = p.flags;
      // lights
      p.L.forEach((l, i) => { if (t >= l && !F["l" + i]) { F["l" + i] = 1; pods[i].classList.add("on"); } });
      if (t >= p.out && !F.out) {
        F.out = 1; pods.forEach(e => e.classList.remove("on"));
        root.querySelector(".f1i-lo").classList.add("show");
        root.classList.add("shake"); later(() => root.classList.remove("shake"), 460);
      }
      if (t >= p.out + 0.3 && !F.race) { F.race = 1; root.classList.add("race"); }
      if (t >= p.slam && !F.slam) {
        F.slam = 1; root.querySelector(".f1i-final").classList.add("show");
        root.classList.add("shake"); later(() => root.classList.remove("shake"), 460);
      }
      if (t >= p.exit && !F.exit) { F.exit = 1; root.classList.add("exit"); later(() => finish(false), 950); }
      if (p.is3d) return;                         // the 3D scene draws itself

      // drift
      cx.clearRect(0, 0, Wd, Ht);
      const u = (t - p.d0) / p.dd;
      const s = clamp(Math.min(Wd, Ht) / 620, 0.55, 1.5);
      const dt = 1 / 60;
      if (u >= 0 && u <= 1.05) {
        const q = path(Math.min(u, 1)), b = slip(Math.min(u, 1));
        const body = q.a - b;
        const wh = wheelPos(q.x, q.y, body, s);
        const vel = lastPos ? { x: (q.x - lastPos.x) / dt, y: (q.y - lastPos.y) / dt } : { x: 0, y: 0 };
        if (b > 0.12 && lastWheels) {
          sk.lineCap = "round"; sk.lineWidth = 15 * s * (0.6 + b * 0.5);
          sk.strokeStyle = `rgba(4,4,6,${0.18 + 0.4 * b})`;
          wh.forEach((w, i) => { sk.beginPath(); sk.moveTo(lastWheels[i].x, lastWheels[i].y); sk.lineTo(w.x, w.y); sk.stroke(); });
          const n = Math.ceil(b * 2.6);
          wh.forEach(w => {
            for (let k = 0; k < n; k++) parts.push({
              x: w.x + (Math.random() - 0.5) * 10 * s, y: w.y + (Math.random() - 0.5) * 10 * s,
              vx: -vel.x * 0.06 + (Math.random() - 0.5) * 60 * s, vy: -vel.y * 0.06 + (Math.random() - 0.5) * 60 * s,
              r: (10 + Math.random() * 8) * s, gr: (55 + Math.random() * 45) * s, age: 0, life: 1.0 + Math.random() * 0.7
            });
          });
        }
        // red floor glow under the car
        cx.globalCompositeOperation = "lighter"; cx.globalAlpha = 0.45;
        cx.drawImage(glow, q.x - 150 * s, q.y - 150 * s, 300 * s, 300 * s);
        cx.globalCompositeOperation = "source-over"; cx.globalAlpha = 1;
        drawCar(cx, q.x, q.y, body, s, b * 0.75);
        lastWheels = wh; lastPos = q;
      }
      // smoke
      for (let i = parts.length - 1; i >= 0; i--) {
        const m = parts[i]; m.age += dt;
        if (m.age > m.life) { parts.splice(i, 1); continue; }
        m.x += m.vx * dt; m.y += m.vy * dt; m.vx *= 0.97; m.vy *= 0.97; m.r += m.gr * dt;
        cx.globalAlpha = 0.19 * Math.pow(1 - m.age / m.life, 1.4);
        cx.drawImage(spr, m.x - m.r, m.y - m.r, 2 * m.r, 2 * m.r);
      }
      if (parts.length > 900) parts.splice(0, parts.length - 900);
      cx.globalAlpha = 1;
    }

    function onKey(e) {
      if (e.key === "Escape") { e.preventDefault(); finish(true); }
      else if ((e.key === "Enter" || e.key === " ") && phase === "idle") { e.preventDefault(); go(); }    }
    D.addEventListener("keydown", onKey, true);
    root.querySelector(".f1i-start").addEventListener("click", go);
    root.querySelector(".f1i-skip").addEventListener("click", () => finish(true));

    intro = { kill };
    if (auto) go();
  }

  /* ======================================================= count-up numbers */
  const NUM_SEL = ".kpi .val, .hs b, .prof .pstats b, .hl b, .card .num";
  const RX = /^([^\d]*?)(\d[\d,]*(?:\.\d+)?)(.*)$/;
  function countUp(el, txt, force) {
    const m = RX.exec(txt.trim());
    if (!m || /\d|:/.test(m[3]) || /\d/.test(m[1])) { el.__f1final = txt; return; }
    const raw = m[2], comma = raw.includes(","), dec = (raw.split(".")[1] || "").length;
    const target = parseFloat(raw.replace(/,/g, ""));
    if (!isFinite(target) || (target === 0 && !force)) { el.__f1final = txt; return; }
    const fmt = v => comma ? v.toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec }) : v.toFixed(dec);
    const t0 = performance.now(), dur = 1100 + Math.min(600, String(Math.round(target)).length * 90);
    el.__f1anim = true; el.__f1final = txt;
    (function step(now) {
      if (!el.isConnected) { el.__f1anim = false; return; }
      const k = clamp((now - t0) / dur, 0, 1), e = 1 - Math.pow(1 - k, 3);
      el.textContent = k < 1 ? m[1] + fmt(target * e) + m[3] : txt;
      if (k < 1) requestAnimationFrame(step); else el.__f1anim = false;
    })(t0);
  }
  function scan(force) {
    D.querySelectorAll(NUM_SEL).forEach(el => {
      if (el.__f1anim) return;
      const txt = el.textContent;
      if (!force && el.__f1final === txt) return;
      countUp(el, txt, force);
    });
  }
  let scanQueued = false;
  const mo = new MutationObserver(() => {
    if (scanQueued || intro) return;            // numbers stay put under the intro; they count on reveal
    scanQueued = true; requestAnimationFrame(() => { scanQueued = false; scan(false); });
  });
  mo.observe(D.body, { childList: true, subtree: true, characterData: true });

  function reveal() {
    const b = D.body;
    b.classList.remove("f1-reveal"); void b.offsetWidth;
    let i = 0;
    D.querySelectorAll('.kpi, .hs, .cc, div[data-testid="stVerticalBlockBorderWrapper"]').forEach(e => {
      e.style.animationDelay = Math.min(i++ * 0.06, 1.2) + "s";
    });
    b.classList.add("f1-reveal");
    setTimeout(() => {
      b.classList.remove("f1-reveal");
      D.querySelectorAll('.kpi, .hs, .cc, div[data-testid="stVerticalBlockBorderWrapper"]').forEach(e => { e.style.animationDelay = ""; });
    }, 2600);
    D.querySelectorAll(NUM_SEL).forEach(el => { el.__f1final = null; });
    scan(true);
  }

  /* ================================================================== dock */
  const ICON_ON = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5L6 9H3v6h3l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/></svg>';
  const ICON_OFF = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5L6 9H3v6h3l5 4z"/><path d="M16 9l6 6M22 9l-6 6"/></svg>';
  const ICON_FLAG = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 21V4"/><path d="M5 4h13l-2.5 4L18 12H5"/></svg>';
  const dock = mk("div"); dock.id = "f1-dock";
  dock.innerHTML = '<span class="tip"></span><button type="button" data-a="intro" aria-label="Replay intro">' + ICON_FLAG +
    '</button><button type="button" data-a="sound" aria-label="Sound on or off"></button>';
  D.body.appendChild(dock);
  const tip = dock.querySelector(".tip"), sbtn = dock.querySelector('[data-a="sound"]');
  let tipT = 0;
  function say(msg) { tip.textContent = msg; tip.classList.add("show"); clearTimeout(tipT); tipT = setTimeout(() => tip.classList.remove("show"), 1600); }
  function paintSound() { sbtn.innerHTML = S.sound ? ICON_ON : ICON_OFF; sbtn.classList.toggle("off", !S.sound); sbtn.title = S.sound ? "Sound on" : "Sound off"; }
  paintSound();
  dock.addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.a === "sound") {
      S.sound = !S.sound; store.set("f1fx_sound", S.sound ? "1" : "0"); paintSound();
      if (S.sound) { tick(); say("Sound on"); } else { hush(0.15); say("Sound off"); }
    } else { buildIntro(true); }
  });
  dock.addEventListener("mouseover", e => { const b = e.target.closest("button"); if (b) say(b.dataset.a === "intro" ? "Replay the intro" : (S.sound ? "Mute sound" : "Turn sound on")); });

  /* ===================================================== interaction sounds */
  on(D, "click", e => {
    const t = e.target;
    if (!t || !t.closest) return;
    if (t.closest('section[data-testid="stSidebar"] div[role="radiogroup"] label')) tick();
    else if (t.closest('[data-testid="stTab"], button[role="tab"]')) tick();
    else {
      const btn = t.closest(".updatemenu-button");
      if (btn && /▶|play/i.test(btn.textContent || "")) rev();
    }
  }, true);

  /* ================================================================= start */
  const params = new URLSearchParams(W.location.search);
  const reduced = W.matchMedia && W.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (params.get("intro") !== "0" && !reduced) buildIntro(false); else scan(true);

  W.__f1fx = {
    intro: () => buildIntro(true),
    destroy() {
      if (intro) intro.kill(true);
      mo.disconnect(); cleanups.forEach(f => f()); dock.remove();
      if (S.ctx) { try { S.ctx.close(); } catch (e) { /* closed */ } }
      W.__f1fx = null;
    }
  };
})();
