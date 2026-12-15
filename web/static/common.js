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

  AS.INSPIRATIONS = [
    {
      label: "機戰動畫 OP（Muv-Luv 風）",
      title: "破曉蒼穹的誓言",
      lang: "ja",
      brief: "像 Muv-Luv OP 那種悲壯又極度熱血的日本機戰動畫主題曲。開頭用急促史詩弦樂切入失真電吉他，主歌壓抑帶著絕望與宿命感，導歌急升堆疊，副歌女聲高亢爆發唱出明知會犧牲仍要出擊的決心。",
    },
    {
      label: "北韓進行曲 × 菜市場罵街",
      title: "蔥價保衛戰進行曲",
      lang: "zh-TW",
      brief: "北韓莊嚴閱兵進行曲風格（銅管號角、軍鼓、手風琴、氣勢磅礴的男女大合唱），但歌詞一本正經地講一個菜市場老太婆發現青蔥漲價五塊錢，當場氣到指著菜販罵街、號召全市場婆婆媽媽抵制的荒謬故事，反差感拉滿！",
    },
    {
      label: "賽博龐克深夜孤獨感",
      title: "雨夜霓虹末班車",
      lang: "zh-TW",
      brief: "下著雨的深夜賽博龐克都市，復古合成器波（Synthwave）搭配低沉貝斯與微沙啞人聲，副歌帶點迷幻與釋懷，寫下班搭末班車看著車窗霓虹倒影的心情。",
    },
    {
      label: "史詩奇幻 Boss 戰配樂",
      title: "灰燼王座的審判",
      lang: "instrumental",
      brief: "魂系奇幻遊戲最終 Boss 戰配樂，純器樂搭配無字拉丁語風格莊嚴合唱，前段詭譎壓迫、中段管風琴與定音鼓推進、後段交響銅管全面爆發。",
    },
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
