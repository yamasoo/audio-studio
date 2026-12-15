// Audio Studio 前端入口：對齊 Novel Studio 的 FE.shell 三欄外殼、麵包屑、頂列控制項與路由
(async function () {
  "use strict";

  const { h } = FE;
  const AS = (window.AS = window.AS || {});

  if (window.NSThemes && typeof window.NSThemes.init === "function") {
    window.NSThemes.init();
  }

  // 語言初始化（對齊 NS / CS，支援 ?lang= 與 FE.i18n.select）
  if (FE.i18n && typeof FE.i18n.init === "function") {
    const supported = ["zh-TW", "en", "ja"];
    const params = new URLSearchParams(window.location.search);
    const qLang = params.get("lang");
    if (qLang && supported.includes(qLang)) {
      FE.store.set("lang", qLang);
      params.delete("lang");
      const qs = params.toString();
      window.history.replaceState(null, "", window.location.pathname + (qs ? "?" + qs : "") + window.location.hash);
    }
    const stored = FE.store.get("lang", undefined);
    const metaLang = (document.querySelector('meta[name="fe-default-lang"]') || {}).content || "";
    const opts = { base: "/static/locales", langs: [["zh-TW", "繁體中文"], ["en", "English"], ["ja", "日本語"]] };
    if (stored === undefined && metaLang && supported.includes(metaLang)) opts.lang = metaLang;
    try { await FE.i18n.init(opts); } catch (_) {}
  }

  // 載入初始設定（提供頂列執行者選單與 t2x-suite 跳轉按鈕）
  let initCfg = { providers: [], default_provider: "basalt_qwen4" };
  let suite = {};
  try {
    const cr = await FE.api("/api/config");
    initCfg = cr.config || initCfg;
    suite = cr.suite || {};
  } catch (err) {
    AS.fail(err);
  }
  AS.config = initCfg;
  AS.suite = suite;

  // ── 頂列控制項（外觀與功能完全對齊 Novel Studio boot.js） ──
  const basaltPill = h("a", {
    class: "btn sm as-topbar-btn",
    href: "#/settings",
    title: "本機引擎與顯存狀態（點擊前往設定與切換模型）",
  }, "○ 本機待機");

  function pickBasaltProviderId() {
    const provs = (AS.config && AS.config.providers) || [];
    const cur = provs.find((p) => p.id === (provSel.value || AS.activeProvider));
    if (cur && cur.basalt_model_path) return cur.id;
    const first = provs.find((p) => p.basalt_model_path);
    return (first && first.id) || "basalt_qwen4";
  }

  const startBtn = h("button", {
    class: "btn sm as-topbar-btn",
    type: "button",
    title: "啟動目前選定的本機 Basalt 模型",
    onclick: async () => {
      const pid = pickBasaltProviderId();
      startBtn.disabled = true;
      startBtn.textContent = "⏳ 啟動中…";
      AS.toast("正在啟動本機 Basalt 模型（" + pid + "）…", "info");
      try {
        const st = await FE.api("/api/basalt/start", { method: "POST", body: { provider_id: pid } });
        AS.toast("Basalt 已啟動：" + (st.model_name || pid), "ok");
      } catch (err) {
        AS.fail(err);
      } finally {
        startBtn.disabled = false;
        startBtn.textContent = "▶ 啟動模型";
        refreshBasalt();
      }
    },
  }, "▶ 啟動模型");

  const stopBtn = h("button", {
    class: "btn sm as-topbar-btn",
    type: "button",
    hidden: true,
    title: "停止 Audio Studio 啟動的 Basalt，釋放 VRAM 給 ComfyUI 渲染",
    onclick: async () => {
      stopBtn.disabled = true;
      try {
        const st = await FE.api("/api/basalt/stop", { method: "POST" });
        AS.toast(st.alive ? "連接埠上的 Basalt 是外部開啟的，請手動關閉" : "已停止 Basalt，VRAM 已釋放", st.alive ? "warn" : "ok");
      } catch (err) {
        AS.fail(err);
      }
      refreshBasalt();
    },
  }, "⏹ 釋放 VRAM");

  const provSel = h("select", {
    id: "prov-sel",
    class: "as-topbar-sel",
    title: "全域預設 AI 執行者（隨時切換 Qwen4 / Gemma4 / 雲端）",
    onchange: async (ev) => {
      const pid = ev.target.value;
      AS.activeProvider = pid;
      FE.store.set("provider", pid);
      try {
        const latest = await FE.api("/api/config");
        const nextCfg = { ...latest.config, default_provider: pid };
        await FE.api("/api/config", { method: "PUT", body: nextCfg });
        AS.config = nextCfg;
        AS.toast("已切換預設模型：" + (ev.target.selectedOptions[0]?.textContent || pid), "ok");
      } catch (err) {
        AS.fail(err);
      }
    },
  });

  function renderProvSelect(cfg) {
    const provs = (cfg && cfg.providers) || [];
    const cur = (cfg && cfg.default_provider) || "";
    AS.activeProvider = cur;
    provSel.replaceChildren(
      ...provs.map((p) => {
        const lbl = (p.model || p.name || p.id) + (p.id === cur ? "（預設）" : "");
        return h("option", { value: p.id, selected: p.id === cur }, lbl);
      })
    );
  }
  renderProvSelect(initCfg);
  AS.renderProvSelect = renderProvSelect;

  async function refreshBasalt() {
    try {
      const st = await FE.api("/api/basalt/status");
      const g = st.gpu;
      const vram = g ? ` · ${g.used_gb}/${g.total_gb}G` : "";
      const name = st.alive ? (st.model_name || ":" + st.port) : "本機待機";
      const short = name.length > 20 ? name.slice(0, 18) + "…" : name;
      basaltPill.textContent = (st.alive ? "● " : "○ ") + short + vram + (st.external ? "（外部）" : "");
      basaltPill.title = (g ? `${g.name} ${g.used_gb}/${g.total_gb}G | ` : "") + (st.alive ? name : "本機 Basalt 待機中") + ` | :${st.port}`;
      startBtn.hidden = !!st.alive;
      stopBtn.hidden = !st.running_ours;
      stopBtn.disabled = !st.running_ours;
    } catch (_) {}
  }
  AS.refreshBasalt = refreshBasalt;

  function suiteLink(url, label, target) {
    return h("a", {
      class: "btn sm",
      href: url ? (url + "/") : "#",
      target,
      rel: "noopener",
      hidden: !url,
      "data-i18n-skip": "",
    }, label);
  }

  const topControls = h("div", { class: "row", style: "gap:6px;align-items:center" },
    basaltPill,
    startBtn,
    stopBtn,
    window.NSThemes && typeof window.NSThemes.button === "function" ? NSThemes.button("btn sm") : null,
    suiteLink(suite.suite_url, "Portal ↗", "t2x_portal"),
    suiteLink(suite.ns_url, "Novel Studio ↗", "novel_studio"),
    suiteLink(suite.ms_url, "Manga Studio ↗", "manga_studio"),
    suiteLink(suite.cs_url, "Chat Studio ↗", "chat_studio"),
    provSel
  );

  function navItems() {
    const items = [
      { group: "創作" },
      { label: "歌曲作品櫃", icon: "▤", href: "#/", page: ["home", "song/:id"] },
      { label: "風格與參考曲庫", icon: "🎴", href: "#/library", page: "library" },
      { group: "工作台" },
      { label: "設定與引擎", icon: "⚙", href: "#/settings", page: "settings" },
    ];
    return items;
  }

  // ── 掛載 FE.shell 三欄外殼（含頂列麵包屑、右欄 AI 任務面板） ──
  const shell = FE.shell.mount({
    root: "#app",
    brand: { label: "Audio Studio", mark: "樂", href: "#/" },
    nav: navItems,
    panel: (el, sh) => {
      AS.panel = FE.jobs.panel({
        root: el,
        onreveal: () => sh.toggle("panel", true),
        onchange: (job) => {
          if (!job) { sh.badge("panel", null); return; }
          if (job.status === "running" || job.status === "queued") sh.badge("panel", "busy");
          else if (job.status === "done") sh.badge("panel", "ok");
          else if (job.status === "error") sh.badge("panel", "err");
          else sh.badge("panel", "warn");
        },
      });
    },
    panel_label: "AI",
    sizes: { panel: { min: 340, max: 900, width: 420 } },
    slots: {
      top: topControls,
    },
    start: false,
  });
  AS.shell = shell;

  // ── 透過 FE.PAGES 註冊路由（讓 fekit 接管主視圖與麵包屑） ──
  FE.PAGES.home = async () => {
    if (window.ASAbcPlayer) window.ASAbcPlayer.stop();
    FE.crumbs([{ label: "歌曲作品櫃" }]);
    await AS.renderShelf(shell.view_el);
  };

  FE.PAGES["song/:id"] = async (ctx) => {
    const id = decodeURIComponent((ctx && ctx.params && ctx.params.id) || "");
    FE.crumbs([{ label: "歌曲作品櫃", href: "#/" }, { label: id }]);
    await AS.renderSong(shell.view_el, id);
  };

  FE.PAGES.library = async () => {
    if (window.ASAbcPlayer) window.ASAbcPlayer.stop();
    FE.crumbs([{ label: "風格與參考曲庫" }]);
    await AS.renderLibrary(shell.view_el);
  };

  FE.PAGES.settings = async () => {
    if (window.ASAbcPlayer) window.ASAbcPlayer.stop();
    FE.crumbs([{ label: "設定與引擎" }]);
    await AS.renderSettings(shell.view_el);
  };

  await FE.start({ root: shell.view_el, crumbs: shell.crumbs_el });
  if (AS.panel && typeof AS.panel.resume === "function") {
    AS.panel.resume().catch(() => {});
  }
  refreshBasalt();
  setInterval(refreshBasalt, 8000);
})().catch((err) => {
  console.error(err);
  if (window.FE && FE.fail) FE.fail(err);
});
