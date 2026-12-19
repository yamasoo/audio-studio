// Audio Studio 共用工具與靈感範本
(function () {
  "use strict";

  const AS = (window.AS = window.AS || {});

  AS.toast = function (msg, kind, ms) {
    if (FE && FE.toast) {
      const k = kind === "error" ? "err" : (kind || "info");
      const opts = ms ? { duration: ms } : (k === "err" ? { duration: 8500 } : undefined);
      FE.toast(msg, k, opts);
    } else {
      console.log("[AS]", msg);
    }
  };

  AS.fail = function (err) {
    const msg = (err && (err.detail || err.message)) || String(err || "發生錯誤");
    console.error("[AS]", err);
    AS.toast("⚠ " + msg, "err", 8500);
  };

  /** 統一確認對話框（以 FE.modal 取代瀏覽器原生 confirm） */
  AS.confirm = function (message, opts) {
    const o = opts || {};
    if (!window.FE || typeof FE.modal !== "function") {
      return Promise.resolve(window.confirm(message));
    }
    const h = FE.h;
    return new Promise((resolve) => {
      let settled = false;
      const done = (val, close) => {
        if (settled) return;
        settled = true;
        if (typeof close === "function") close();
        resolve(!!val);
      };
      FE.modal({
        title: o.title || "請確認",
        body: h("p", { style: "margin:0;line-height:1.6" }, String(message || "")),
        onClose: () => { if (!settled) { settled = true; resolve(false); } },
        foot: (close) => [
          h("button", { class: "btn", type: "button", onclick: () => done(false, close) }, o.cancelText || "取消"),
          h("button", {
            class: "btn " + (o.danger ? "btn-danger" : "btn-primary"),
            type: "button",
            onclick: () => done(true, close),
          }, o.okText || "確定"),
        ],
      });
    });
  };

  /** UX-04：統一載入失敗錯誤畫面（含重試與回首頁，不讓畫面永遠停在「載入中…」） */
  AS.renderLoadError = function (view, err, retryFn) {
    AS.fail(err);
    const h = FE.h;
    const msg = (err && (err.detail || err.message)) || String(err || "載入失敗");
    view.replaceChildren(
      h("div", { class: "as-wrap" }, [
        h("div", { class: "as-issue must" }, [
          h("strong", {}, "頁面載入失敗："),
          h("span", {}, msg),
        ]),
        h("div", { class: "as-row as-mt" }, [
          typeof retryFn === "function"
            ? h("button", { class: "btn btn-primary", type: "button", onclick: () => retryFn() }, "🔄 重新載入")
            : null,
          h("a", { class: "btn", href: "#/" }, "← 回作品櫃"),
        ]),
      ])
    );
  };

  AS.STAGE_LABEL = {
    brief: "① 創意簡報",
    plan: "② 製作提案",
    lyrics: "③ 詞曲初稿",
    draft: "④ 試聽打磨",
    render: "⑤ 正式錄製",
    final: "★ 已定稿",
  };

  AS.LANG_OPTIONS = [
    ["zh-TW", "繁體中文"],
    ["ja", "日文"],
    ["en", "英文"],
    ["instrumental", "純器樂（無人聲）"],
  ];

  /** 啟動背景任務並等待完成（同步顯示於右側 fekit 任務面板） */
  AS.watchJob = async function (jobSummary, onDone) {
    if (!jobSummary || !jobSummary.id) return;
    if (AS.panel && typeof AS.panel.attach === "function") {
      AS.panel.attach(jobSummary.id);
    }
    if (AS.shell && typeof AS.shell.toggle === "function") {
      AS.shell.toggle("panel", true);
    }
    const id = jobSummary.id;
    while (true) {
      await new Promise((r) => setTimeout(r, 900));
      let st;
      try {
        st = await FE.api("/api/jobs/" + encodeURIComponent(id));
      } catch (err) {
        AS.fail(err);
        return;
      }
      if (st.status === "done") {
        AS.toast((st.title || "任務") + " 完成", "ok");
        if (onDone) await onDone(st);
        return st;
      }
      if (st.status === "error" || st.status === "stopped") {
        AS.toast((st.title || "任務") + (st.status === "stopped" ? " 已停止" : " 失敗：" + (st.error || "")), "error");
        return st;
      }
    }
  };
})();
