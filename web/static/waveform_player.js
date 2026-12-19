/* Audio Studio — 零依賴 Canvas 波形播放器 + 一鍵標記時間點（支援拖曳定位與盲選 A/B 同步） */
(function () {
  "use strict";

  const PEAKS_CACHE = new Map(); // src -> Float32Array(bars)
  const BARS = 120;
  let sharedAudioCtx = null;

  function getAudioCtx() {
    if (!sharedAudioCtx) {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (Ctx) sharedAudioCtx = new Ctx();
    }
    return sharedAudioCtx;
  }

  function fmtTime(sec) {
    if (!Number.isFinite(sec) || sec < 0) return "0:00";
    const s = Math.floor(sec);
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${m}:${r < 10 ? "0" : ""}${r}`;
  }

  async function loadPeaks(src) {
    if (PEAKS_CACHE.has(src)) return PEAKS_CACHE.get(src);
    const ctx = getAudioCtx();
    if (!ctx) return null;
    try {
      const resp = await fetch(src);
      if (!resp.ok) return null;
      const buf = await resp.arrayBuffer();
      const decoded = await ctx.decodeAudioData(buf);
      const ch = decoded.getChannelData(0);
      const block = Math.max(1, Math.floor(ch.length / BARS));
      const peaks = new Float32Array(BARS);
      let maxVal = 0.001;
      for (let i = 0; i < BARS; i++) {
        let sum = 0;
        const start = i * block;
        const end = Math.min(ch.length, start + block);
        const step = Math.max(1, Math.floor((end - start) / 64));
        let cnt = 0;
        for (let j = start; j < end; j += step) {
          sum += Math.abs(ch[j]);
          cnt++;
        }
        const v = cnt ? sum / cnt : 0;
        peaks[i] = v;
        if (v > maxVal) maxVal = v;
      }
      for (let i = 0; i < BARS; i++) {
        peaks[i] = Math.max(0.08, peaks[i] / maxVal);
      }
      PEAKS_CACHE.set(src, peaks);
      return peaks;
    } catch (_) {
      return null;
    }
  }

  function getAccentColor(el) {
    try {
      const st = getComputedStyle(el);
      return st.getPropertyValue("--accent").trim() || "#3b82f6";
    } catch (_) {
      return "#3b82f6";
    }
  }

  function createWaveformPlayer(src, opts) {
    const h = FE.h;
    const options = opts || {};
    const audio = h("audio", { preload: "metadata", src, style: "display:none" });
    const canvas = h("canvas", {
      class: "as-wf-canvas",
      width: 600,
      height: 54,
      tabindex: "0",
      role: "slider",
      "aria-label": "音檔波形進度條",
    });

    const playBtn = h("button", { class: "btn btn-sm as-wf-play", type: "button", title: "播放／暫停" }, "▶");
    const timeLbl = h("span", { class: "small muted as-mono as-wf-time" }, "0:00 / 0:00");
    const hoverLbl = h("span", { class: "small muted as-mono as-wf-hover" }, "");
    const muteBtn = h("button", { class: "btn btn-sm btn-ghost", type: "button", title: "靜音切換" }, "🔊");

    let peaks = PEAKS_CACHE.get(src) || null;
    if (!peaks && Array.isArray(options.peaks) && options.peaks.length >= 16) {
      peaks = Float32Array.from(options.peaks.map((v) => Math.max(0.08, Math.min(1, Number(v) || 0.08))));
      PEAKS_CACHE.set(src, peaks);
    }
    let loadingPeaks = false;
    function ensurePeaksLazy() {
      if (peaks || loadingPeaks) return;
      loadingPeaks = true;
      loadPeaks(src).then((p) => {
        if (p) {
          peaks = p;
          draw();
        }
      });
    }
    let hoverRatio = -1;
    let dragging = false;
    let rafId = 0;

    function draw() {
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      const w = canvas.width;
      const ht = canvas.height;
      ctx.clearRect(0, 0, w, ht);

      const dur = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : 0;
      const prog = dur > 0 ? Math.max(0, Math.min(1, audio.currentTime / dur)) : 0;
      const accent = getAccentColor(canvas);
      const midY = ht / 2;
      const barW = w / BARS;
      const gap = Math.max(1, barW * 0.28);

      for (let i = 0; i < BARS; i++) {
        const amp = peaks ? peaks[i] : (0.22 + 0.16 * Math.sin(i * 0.35));
        const bh = Math.max(4, amp * (ht - 10));
        const x = i * barW;
        const r = (i + 0.5) / BARS;
        if (r <= prog) {
          ctx.fillStyle = accent;
        } else if (hoverRatio >= 0 && r <= hoverRatio) {
          ctx.fillStyle = "rgba(127, 127, 127, 0.52)";
        } else {
          ctx.fillStyle = "rgba(127, 127, 127, 0.28)";
        }
        ctx.fillRect(x + gap / 2, midY - bh / 2, Math.max(1.5, barW - gap), bh);
      }

      // 播放頭指示線
      if (prog > 0) {
        const px = Math.round(prog * w);
        ctx.fillStyle = accent;
        ctx.fillRect(px - 1, 0, 2, ht);
      }
    }

    function updateTimeText() {
      const dur = Number.isFinite(audio.duration) ? audio.duration : 0;
      timeLbl.textContent = `${fmtTime(audio.currentTime)} / ${fmtTime(dur)}`;
    }

    function tick() {
      draw();
      updateTimeText();
      if (!audio.paused && !audio.ended) {
        rafId = requestAnimationFrame(tick);
      }
    }

    function ratioFromEvent(e) {
      const rect = canvas.getBoundingClientRect();
      if (!rect.width) return 0;
      return Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    }

    function seekToRatio(r) {
      const dur = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : 0;
      if (dur > 0) {
        audio.currentTime = r * dur;
        draw();
        updateTimeText();
      }
    }

    canvas.addEventListener("pointerdown", (e) => {
      ensurePeaksLazy();
      dragging = true;
      canvas.setPointerCapture && canvas.setPointerCapture(e.pointerId);
      seekToRatio(ratioFromEvent(e));
    });
    canvas.addEventListener("pointermove", (e) => {
      const r = ratioFromEvent(e);
      hoverRatio = r;
      const dur = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : 0;
      hoverLbl.textContent = dur > 0 ? `@ ${fmtTime(r * dur)}` : "";
      if (dragging) seekToRatio(r);
      else draw();
    });
    canvas.addEventListener("pointerup", () => { dragging = false; });
    canvas.addEventListener("pointerleave", () => {
      dragging = false;
      hoverRatio = -1;
      hoverLbl.textContent = "";
      draw();
    });
    canvas.addEventListener("keydown", (e) => {
      const dur = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : 0;
      if (!dur) return;
      if (e.key === "ArrowRight") { e.preventDefault(); audio.currentTime = Math.min(dur, audio.currentTime + 5); draw(); updateTimeText(); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); audio.currentTime = Math.max(0, audio.currentTime - 5); draw(); updateTimeText(); }
      else if (e.key === " ") { e.preventDefault(); playBtn.click(); }
    });

    playBtn.onclick = () => {
      if (audio.paused) audio.play().catch(() => {});
      else audio.pause();
    };
    muteBtn.onclick = () => {
      audio.muted = !audio.muted;
      muteBtn.textContent = audio.muted ? "🔇" : "🔊";
    };

    audio.addEventListener("play", () => {
      ensurePeaksLazy();
      playBtn.textContent = "⏸";
      if (typeof options.onPlay === "function") options.onPlay(audio);
      cancelAnimationFrame(rafId);
      rafId = requestAnimationFrame(tick);
    });
    audio.addEventListener("pause", () => {
      playBtn.textContent = "▶";
      cancelAnimationFrame(rafId);
      draw();
      updateTimeText();
    });
    audio.addEventListener("ended", () => {
      playBtn.textContent = "▶";
      cancelAnimationFrame(rafId);
      draw();
      updateTimeText();
    });
    audio.addEventListener("loadedmetadata", () => { updateTimeText(); draw(); });
    audio.addEventListener("seeked", () => { updateTimeText(); draw(); });

    const pinBtn = typeof options.onPinTime === "function"
      ? h("button", {
          class: "btn btn-sm btn-ghost",
          type: "button",
          title: "把目前播放秒數標記進微調意見欄（例如 1:20）",
          onclick: () => options.onPinTime(fmtTime(audio.currentTime || 0)),
        }, "📍 標記此時段")
      : null;

    const root = h("div", { class: "as-wf-box" }, [
      audio,
      h("div", { class: "as-wf-ctrl" }, [
        playBtn,
        canvas,
        timeLbl,
        hoverLbl,
        pinBtn,
        muteBtn,
      ]),
    ]);

    draw();

    return { root, audio };
  }

  window.ASWaveform = { create: createWaveformPlayer, fmtTime };
})();
