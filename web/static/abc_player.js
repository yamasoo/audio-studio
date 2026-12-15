// 零依賴本地 ABC 樂譜解析 + WebAudio 合成器試聽 + 旋律高低起伏視覺化（給外行人直接用耳朵和眼睛看副歌有沒有衝上去）
(function () {
  "use strict";

  const BASE_SEMI = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };

  // MD-02 修正：依 ABC K: 調號自動套用各音級升降記號
  const SHARP_ORDER = ["F", "C", "G", "D", "A", "E", "B"];
  const FLAT_ORDER = ["B", "E", "A", "D", "G", "C", "F"];
  const KEY_SIG_ACC = {
    C: 0, Am: 0, G: 1, Em: 1, D: 2, Bm: 2, A: 3, "F#m": 3, E: 4, "C#m": 4, B: 5, "G#m": 5, "F#": 6, "D#m": 6, "C#": 7, "A#m": 7,
    F: -1, Dm: -1, Bb: -2, Gm: -2, Eb: -3, Cm: -3, Ab: -4, Fm: -4, Db: -5, Bbm: -5, Gb: -6, Ebm: -6, Cb: -7, Abm: -7,
  };

  function buildKeyMap(keyVal) {
    const map = { C: 0, D: 0, E: 0, F: 0, G: 0, A: 0, B: 0 };
    const m = /^([A-G])([#b]?)\s*(major|maj|minor|min|m)?/i.exec((keyVal || "C").trim());
    if (!m) return map;
    const root = m[1].toUpperCase() + (m[2] || "");
    const q = (m[3] || "").toLowerCase();
    const lookup = root + (q === "m" || q === "min" || q === "minor" ? "m" : "");
    const count = KEY_SIG_ACC[lookup] || 0;
    if (count > 0) {
      for (let i = 0; i < count; i++) map[SHARP_ORDER[i]] = 1;
    } else if (count < 0) {
      for (let i = 0; i < -count; i++) map[FLAT_ORDER[i]] = -1;
    }
    return map;
  }

  function midiToFreq(midi) {
    return 440 * Math.pow(2, (midi - 69) / 12);
  }

  function chordToMidis(sym) {
    // MD-03 修正：最長匹配（maj7 / min7 / m7 / dim / aug 優先於單字元 m）
    const m = /^([A-G])([#b]?)(maj7|min7|m7|dim|aug|min|maj|m|7)?/i.exec((sym || "").trim());
    if (!m) return [];
    let root = BASE_SEMI[m[1].toUpperCase()];
    if (root == null) return [];
    if (m[2] === "#") root += 1;
    if (m[2] === "b") root -= 1;
    const base = 48 + root; // C3 區間做溫暖伴奏
    const q = (m[3] || "").toLowerCase();
    if (q === "m" || q === "min") return [base, base + 3, base + 7];
    if (q === "m7" || q === "min7") return [base, base + 3, base + 7, base + 10];
    if (q === "dim") return [base, base + 3, base + 6];
    if (q === "aug") return [base, base + 4, base + 8];
    if (q === "7") return [base, base + 4, base + 7, base + 10];
    if (q === "maj7") return [base, base + 4, base + 7, base + 11];
    return [base, base + 4, base + 7];
  }

  function parseABC(text) {
    let bpm = 120;
    let unit = 0.5; // 預設 L:1/8 = 半拍（以四分音符為 1 拍）
    let keyMap = buildKeyMap("C");
    const events = [];
    let t = 0;
    let curSection = "";

    const lines = String(text || "").split(/\r?\n/);
    for (const raw of lines) {
      const line = raw.trim();
      if (!line) continue;
      if (line.startsWith("%")) {
        const sm = /\[([^\]]+)\]/.exec(line);
        if (sm) curSection = sm[1];
        continue;
      }
      if (/^[A-Za-z]:/.test(line)) {
        const key = line[0].toUpperCase();
        const val = line.slice(2).trim();
        if (key === "Q") {
          const qm = /(\d+)\s*$/.exec(val);
          if (qm) bpm = Math.max(55, Math.min(210, parseInt(qm[1], 10)));
        } else if (key === "L") {
          const lm = /^(\d+)\/(\d+)$/.exec(val);
          if (lm) unit = (parseInt(lm[1], 10) / parseInt(lm[2], 10)) * 4;
        } else if (key === "K") {
          keyMap = buildKeyMap(val);
        }
        continue;
      }

      // 掃描樂譜行內的和弦與音符
      const body = line.replace(/%.*$/, "");
      const re = /"([^"]+)"|(\^{1,2}|_{1,2}|=)?([A-Ga-gz])([,']*)(\d+)?(\/\d*)?/g;
      let match;
      let pendingChord = null;
      while ((match = re.exec(body)) !== null) {
        if (match[1]) {
          pendingChord = match[1];
          continue;
        }
        const acc = match[2] || "";
        const letter = match[3];
        const oct = match[4] || "";
        const num = match[5] ? parseInt(match[5], 10) : 1;
        let den = 1;
        if (match[6]) {
          den = match[6] === "/" ? 2 : Math.max(1, parseInt(match[6].slice(1), 10) || 2);
        }
        const beats = unit * (num / den);
        let midi = null;
        if (letter !== "z") {
          const upper = letter.toUpperCase();
          const isLower = letter === letter.toLowerCase();
          let m = (isLower ? 72 : 60) + BASE_SEMI[upper];
          if (acc === "=") {
            // 還原記號：不套用調號
          } else if (acc.includes("^")) {
            m += acc.length;
          } else if (acc.includes("_")) {
            m -= acc.length;
          } else {
            m += keyMap[upper] || 0;
          }
          for (const ch of oct) {
            if (ch === "'") m += 12;
            if (ch === ",") m -= 12;
          }
          midi = Math.max(36, Math.min(96, m));
        }
        events.push({
          t,
          beats,
          midi,
          chord: pendingChord,
          section: curSection,
        });
        pendingChord = null;
        t += beats;
      }
    }
    return { bpm, totalBeats: t, events };
  }

  function drawContour(canvas, parsed, progressRatio) {
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const dpr = window.devicePixelRatio || 1;
    const w = canvas.clientWidth || 420;
    const h = canvas.clientHeight || 110;
    canvas.width = Math.floor(w * dpr);
    canvas.height = Math.floor(h * dpr);
    ctx.scale(dpr, dpr);

    ctx.clearRect(0, 0, w, h);
    const notes = parsed.events.filter((e) => e.midi != null);
    if (!notes.length || parsed.totalBeats <= 0) {
      ctx.fillStyle = "rgba(150,150,150,0.7)";
      ctx.font = "12px sans-serif";
      ctx.fillText("尚無 ABC 旋律（點「生成 ABC 旋律骨架」即可即時試聽）", 12, h / 2 + 4);
      return;
    }

    const minM = Math.min(...notes.map((n) => n.midi)) - 2;
    const maxM = Math.max(...notes.map((n) => n.midi)) + 2;
    const span = Math.max(12, maxM - minM);

    // 淡灰基準線
    ctx.strokeStyle = "rgba(150,150,150,0.18)";
    ctx.lineWidth = 1;
    for (let i = 1; i <= 3; i++) {
      const y = (h * i) / 4;
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(w, y);
      ctx.stroke();
    }

    // 畫音符條（副歌標成綠色，一般標成藍色）
    for (const ev of notes) {
      const x = (ev.t / parsed.totalBeats) * w;
      const bw = Math.max(3, (ev.beats / parsed.totalBeats) * w - 1);
      const y = h - ((ev.midi - minM) / span) * (h - 18) - 9;
      const isChorus = /chorus/i.test(ev.section || "");
      ctx.fillStyle = isChorus ? "#10b981" : "#60a5fa";
      ctx.fillRect(x, y - 3, bw, 6);
    }

    // 播放進度紅線
    if (progressRatio != null && progressRatio >= 0 && progressRatio <= 1) {
      const px = progressRatio * w;
      ctx.strokeStyle = "#f59e0b";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(px, 0);
      ctx.lineTo(px, h);
      ctx.stroke();
    }
  }

  let activeCtx = null;
  let activeTimer = null;

  function stop() {
    if (activeTimer) {
      cancelAnimationFrame(activeTimer);
      activeTimer = null;
    }
    if (activeCtx) {
      try { activeCtx.close(); } catch (_) {}
      activeCtx = null;
    }
  }

  function play(abcText, canvas, onEnd) {
    stop();
    const parsed = parseABC(abcText);
    if (!parsed.events.length) {
      if (onEnd) onEnd();
      return;
    }
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    const ctx = new AudioCtx();
    activeCtx = ctx;
    const secPerBeat = 60 / parsed.bpm;
    const startAt = ctx.currentTime + 0.05;
    const totalSec = parsed.totalBeats * secPerBeat;

    for (const ev of parsed.events) {
      const when = startAt + ev.t * secPerBeat;
      const dur = Math.max(0.08, ev.beats * secPerBeat * 0.92);

      // 柔和和弦伴奏
      if (ev.chord) {
        const chordNotes = chordToMidis(ev.chord);
        for (const cm of chordNotes) {
          const osc = ctx.createOscillator();
          const gain = ctx.createGain();
          osc.type = "triangle";
          osc.frequency.setValueAtTime(midiToFreq(cm), when);
          gain.gain.setValueAtTime(0.001, when);
          gain.gain.linearRampToValueAtTime(0.045, when + 0.02);
          gain.gain.exponentialRampToValueAtTime(0.0008, when + Math.min(1.2, secPerBeat * 2));
          osc.connect(gain);
          gain.connect(ctx.destination);
          osc.start(when);
          osc.stop(when + Math.min(1.25, secPerBeat * 2 + 0.05));
        }
      }

      // 主旋律
      if (ev.midi != null) {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(midiToFreq(ev.midi), when);
        gain.gain.setValueAtTime(0.001, when);
        gain.gain.linearRampToValueAtTime(0.16, when + 0.015);
        gain.gain.exponentialRampToValueAtTime(0.001, when + dur);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(when);
        osc.stop(when + dur + 0.03);
      }
    }

    function tick() {
      if (activeCtx !== ctx) return;
      const elapsed = ctx.currentTime - startAt;
      const ratio = totalSec > 0 ? Math.min(1, Math.max(0, elapsed / totalSec)) : 1;
      drawContour(canvas, parsed, ratio);
      if (elapsed < totalSec + 0.1) {
        activeTimer = requestAnimationFrame(tick);
      } else {
        stop();
        drawContour(canvas, parsed, null);
        if (onEnd) onEnd();
      }
    }
    activeTimer = requestAnimationFrame(tick);
  }

  window.ASAbcPlayer = { parseABC, drawContour, play, stop };
})();
