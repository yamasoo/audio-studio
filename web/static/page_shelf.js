// 歌曲作品櫃（首頁）
(function () {
  "use strict";

  const { h } = FE;
  const AS = (window.AS = window.AS || {});

  function openCreateModal(prefill) {
    let pickedStyleIds = [...((prefill && prefill.style_ids) || [])];
    let pickedMoodId = (prefill && prefill.mood_id) || "";
    const pickedRefId = (prefill && prefill.reference_id) || "";

    const titleIn = h("input", { type: "text", value: (prefill && prefill.title) || "", placeholder: "例如：雨夜車站的最後一班車（可先留白，AI 會給建議）" });
    const briefIn = h("textarea", { rows: "4", placeholder: "寫下你想講的情境、畫面或荒謬故事，上方抽到的風格卡會自動決定曲風骨架…" }, (prefill && prefill.brief) || "");
    const langSel = h("select", {}, AS.LANG_OPTIONS.map(([v, l]) => h("option", { value: v, selected: prefill && prefill.lang === v }, l)));
    const durSel = h("select", {}, [
      h("option", { value: "full", selected: true }, "完整版（約 3–4 分鐘）"),
      h("option", { value: "short" }, "精簡版（約 1.5–2 分鐘）"),
    ]);
    const engSel = h("select", {}, [
      h("option", { value: "yue2", selected: true }, "YuE2（長歌／中文日文歌詞與樂譜強）"),
      h("option", { value: "acestep" }, "ACE-Step 1.5（快速抽卡／編曲實驗）"),
    ]);

    const chipsHost = h("div", { class: "as-chips" }, h("span", { class: "small muted" }, "正在抽卡靈感…"));
    const pickedInfo = h("div", { class: "small muted as-mb" }, pickedStyleIds.length ? `已預選 ${pickedStyleIds.length} 張風格卡` : "");

    async function rollStarters() {
      chipsHost.replaceChildren(h("span", { class: "small muted" }, "抽卡中…"));
      try {
        const rolls = await Promise.all([
          FE.api("/api/styles/gacha", { method: "POST", body: { mode: "mashup" } }),
          FE.api("/api/styles/gacha", { method: "POST", body: { mode: "mashup" } }),
          FE.api("/api/styles/gacha", { method: "POST", body: { mode: "single" } }),
        ]);
        chipsHost.replaceChildren(
          ...rolls.map((r) => {
            const names = (r.cards || []).map((c) => c.name).join(" × ");
            const mood = r.mood ? ` · ${r.mood.name}` : "";
            return h("button", {
              type: "button",
              class: "as-chip",
              onclick: () => {
                pickedStyleIds = (r.cards || []).map((c) => c.id);
                pickedMoodId = (r.mood && r.mood.id) || "";
                if (!titleIn.value.trim()) titleIn.value = names;
                pickedInfo.textContent = `✓ 已裝備抽卡組合：【${names}】${mood}`;
              },
            }, `🎲 ${names}${mood}`);
          }),
          h("button", { type: "button", class: "as-chip", onclick: rollStarters }, "🔄 換一批抽卡")
        );
      } catch (_) {
        chipsHost.replaceChildren(h("span", { class: "small muted" }, "（點「建立」後可在步驟 ① 挑選或抽風格卡）"));
      }
    }
    rollStarters();

    const body = h("div", {}, [
      h("div", { class: "muted small" }, "進來先抽三組手氣（點一下就裝備對應風格卡，不滿意按換一批）："),
      chipsHost,
      pickedInfo,
      h("label", { class: "f" }, [h("span", {}, "暫定歌名"), titleIn]),
      h("label", { class: "f" }, [h("span", {}, "情境／一句話點子／故事方向"), briefIn]),
      h("div", { class: "as-grid3" }, [
        h("label", { class: "f" }, [h("span", {}, "歌詞語言"), langSel]),
        h("label", { class: "f" }, [h("span", {}, "篇幅"), durSel]),
        h("label", { class: "f" }, [h("span", {}, "預設渲染引擎"), engSel]),
      ]),
    ]);

    FE.modal({
      title: "建立新歌曲專案",
      wide: true,
      body,
      foot: (close) => [
        h("button", { class: "btn", type: "button", onclick: () => close() }, "取消"),
        h("button", {
          class: "btn btn-primary",
          type: "button",
          onclick: async (ev) => {
            const btn = ev.currentTarget;
            btn.disabled = true;
            btn.textContent = "建立中…";
            try {
              const res = await FE.api("/api/songs", {
                method: "POST",
                body: {
                  title: titleIn.value.trim() || "未命名歌曲",
                  brief: briefIn.value.trim(),
                  lang: langSel.value,
                  duration_preset: durSel.value,
                  engine: engSel.value,
                  style_ids: pickedStyleIds,
                  mood_id: pickedMoodId,
                  reference_id: pickedRefId,
                },
              });
              close();
              const id = res.song && res.song.meta && res.song.meta.id;
              if (id) location.hash = "#/song/" + encodeURIComponent(id);
            } catch (err) {
              btn.disabled = false;
              btn.textContent = "建立並開始創作";
              AS.fail(err);
            }
          },
        }, "建立並開始創作"),
      ],
    });
  }

  AS.openCreateModal = openCreateModal;

  function openTrashModal(view) {
    const listHost = h("div", {}, h("div", { class: "muted" }, "載入回收桶…"));

    async function refresh(close) {
      let items = [];
      try {
        const res = await FE.api("/api/trash/songs");
        items = res.items || [];
      } catch (err) {
        AS.fail(err);
        return;
      }
      if (!items.length) {
        listHost.replaceChildren(h("div", { class: "muted" }, "回收桶目前是空的。"));
        return;
      }
      listHost.replaceChildren(
        ...items.map((it) =>
          h("div", { class: "as-issue info as-row" }, [
            h("div", { class: "as-grow" }, [
              h("strong", {}, it.title || it.song_id),
              h("div", { class: "small muted" }, `候選 ${it.candidate_count || 0} 版 · 移入時間 ${it.deleted_at || ""}`),
            ]),
            h("button", {
              class: "btn btn-sm btn-primary",
              type: "button",
              onclick: async () => {
                try {
                  await FE.api(`/api/trash/songs/${encodeURIComponent(it.trash_id)}/restore`, { method: "POST" });
                  AS.toast(`已還原《${it.title || it.song_id}》`, "ok");
                  close();
                  AS.renderShelf(view);
                } catch (err) { AS.fail(err); }
              },
            }, "♻️ 還原"),
            h("button", {
              class: "btn btn-sm btn-ghost",
              type: "button",
              onclick: async () => {
                if (!(await AS.confirm(`確定要「永久刪除」《${it.title || it.song_id}》？此動作無法復原。`, { title: "永久刪除歌曲", okText: "永久刪除", danger: true }))) return;
                try {
                  await FE.api(`/api/trash/songs/${encodeURIComponent(it.trash_id)}`, { method: "DELETE" });
                  AS.toast("已永久刪除", "ok");
                  refresh(close);
                  AS.renderShelf(view);
                } catch (err) { AS.fail(err); }
              },
            }, "永久刪除"),
          ])
        )
      );
    }

    FE.modal({
      title: "歌曲回收桶（軟刪除保護）",
      wide: true,
      body: listHost,
      foot: (close) => {
        refresh(close);
        return [h("button", { class: "btn", type: "button", onclick: () => close() }, "關閉")];
      },
    });
  }

  AS.renderShelf = async function (view) {
    view.replaceChildren(h("div", { class: "as-wrap" }, h("div", { class: "muted" }, "載入作品櫃…")));
    let data, trashData;
    try {
      [data, trashData] = await Promise.all([
        FE.api("/api/songs"),
        FE.api("/api/trash/songs").catch(() => ({ items: [] })),
      ]);
    } catch (err) {
      AS.renderLoadError(view, err, () => AS.renderShelf(view));
      return;
    }
    const songs = data.songs || [];
    const trashedCount = (trashData && trashData.items && trashData.items.length) || 0;

    // 書架頁共用定稿試聽播放器（一次僅播一首）
    if (AS._shelfAudio) {
      try { AS._shelfAudio.pause(); } catch (_) {}
    }
    const shelfAudio = new Audio();
    AS._shelfAudio = shelfAudio;
    let playingSongId = "";
    const playBtns = new Map();

    function syncPlayBtns() {
      playBtns.forEach((btn, sid) => {
        const active = sid === playingSongId && !shelfAudio.paused && !shelfAudio.ended;
        btn.textContent = active ? "⏸ 暫停" : "▶ 試聽定稿";
      });
    }
    shelfAudio.addEventListener("pause", syncPlayBtns);
    shelfAudio.addEventListener("ended", () => { playingSongId = ""; syncPlayBtns(); });
    shelfAudio.addEventListener("play", syncPlayBtns);

    let filterQuery = "";
    let filterStage = "all";
    let sortBy = "updated";
    const gridHost = h("div", {});

    function paintSongs() {
      playBtns.clear();
      if (!songs.length) {
        gridHost.replaceChildren(
          FE.section("歡迎來到 Audio Studio（AS）", { color: "accent" }, [
            h("p", {}, "你不需要懂樂理或五線譜！只要出點子、定方向、玩風格混搭，剩下的交給 AI 音樂總監、防雷體檢與本機 ComfyUI（YuE2 / ACE-Step 1.5）幫你完成。"),
            h("button", { class: "btn btn-primary", type: "button", onclick: openCreateModal }, "＋ 建立第一首歌"),
          ])
        );
        return;
      }
      const q = filterQuery.trim().toLowerCase();
      const list = songs.filter((s) => {
        if (filterStage === "final" && !s.has_final) return false;
        if (filterStage === "draft" && s.stage !== "draft") return false;
        if (filterStage === "wip" && s.has_final) return false;
        if (q) {
          const hay = `${s.title || ""} ${s.id || ""} ${s.summary || ""} ${s.lang || ""} ${s.engine || ""}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });
      list.sort((a, b) => {
        if (sortBy === "title") return String(a.title || a.id).localeCompare(String(b.title || b.id), "zh-Hant");
        if (sortBy === "cands") return (Number(b.candidate_count || 0) - Number(a.candidate_count || 0));
        return String(b.updated_at || "").localeCompare(String(a.updated_at || ""));
      });
      if (!list.length) {
        gridHost.replaceChildren(h("div", { class: "muted as-mt" }, "沒有符合搜尋或篩選條件的歌曲。"));
        return;
      }
      gridHost.replaceChildren(
        h("div", { class: "as-grid" }, list.map((s) => {
          const stLabel = AS.STAGE_LABEL[s.stage] || s.stage || "① 創意簡報";
          const coverThumb = s.has_cover
            ? h("img", {
                class: "as-shelf-cover",
                src: `/api/songs/${encodeURIComponent(s.id)}/final/cover?v=${encodeURIComponent(s.updated_at || "")}`,
                alt: `${s.title || s.id} 專輯封面`,
              })
            : h("div", { class: "as-shelf-disc", "aria-hidden": "true" }, "🎵");
          let playBtn = null;
          if (s.has_final) {
            playBtn = h("button", {
              class: "btn btn-sm",
              type: "button",
              onclick: () => {
                if (playingSongId === s.id && !shelfAudio.paused) {
                  shelfAudio.pause();
                  return;
                }
                const url = `/api/songs/${encodeURIComponent(s.id)}/final/audio`;
                if (playingSongId !== s.id) {
                  playingSongId = s.id;
                  shelfAudio.src = url;
                }
                shelfAudio.play().catch((err) => AS.fail(err));
              },
            }, playingSongId === s.id && !shelfAudio.paused ? "⏸ 暫停" : "▶ 試聽定稿");
            playBtns.set(s.id, playBtn);
          }
          return h("div", { class: "as-card" }, [
            h("div", { class: "as-shelf-card-body" }, [
              coverThumb,
              h("div", { class: "as-grow", style: "min-width:0" }, [
                h("div", { class: "as-row" }, [
                  h("div", { class: "as-card-title as-grow as-ellip" }, s.title || s.id),
                  h("span", { class: "badge " + (s.has_final ? "b-ok" : "") }, stLabel),
                ]),
                h("div", { class: "muted small", style: "margin-top:4px" }, s.summary || "尚未產出音樂總監提案"),
                h("div", { class: "as-row small muted", style: "margin-top:6px" }, [
                  h("span", {}, "語言：" + (s.lang || "zh-TW")),
                  h("span", {}, "· 引擎：" + String(s.engine || "yue2").toUpperCase()),
                  h("span", {}, "· 候選：" + (s.candidate_count || 0) + " 版"),
                ]),
              ]),
            ]),
            h("div", { class: "as-row as-mt" }, [
              h("a", { class: "btn btn-sm btn-primary", href: "#/song/" + encodeURIComponent(s.id) }, "開啟工作台"),
              playBtn,
              h("span", { class: "as-grow" }),
              h("button", {
                class: "btn btn-sm btn-ghost",
                type: "button",
                title: "複製簡報、提案與歌詞成新分支",
                onclick: async () => {
                  try {
                    const r = await FE.api(`/api/songs/${encodeURIComponent(s.id)}/duplicate`, { method: "POST", body: {} });
                    AS.toast(`已建立分支《${(r.song && r.song.meta && r.song.meta.title) || "新分支"}》`, "ok");
                    AS.renderShelf(view);
                  } catch (err) { AS.fail(err); }
                },
              }, "📋 分支"),
              h("button", {
                class: "btn btn-sm btn-ghost",
                type: "button",
                onclick: async () => {
                  if (!(await AS.confirm("確定將《" + (s.title || s.id) + "》移至回收桶？（可隨時從右上角回收桶還原）", { title: "移至回收桶", okText: "移至回收桶" }))) return;
                  try {
                    await FE.api("/api/songs/" + encodeURIComponent(s.id), { method: "DELETE" });
                    AS.toast("已移至回收桶，可隨時還原", "ok");
                    AS.renderShelf(view);
                  } catch (err) {
                    AS.fail(err);
                  }
                },
              }, "刪除"),
            ]),
          ]);
        }))
      );
    }
    paintSongs();

    const filterBar = songs.length
      ? h("div", { class: "as-row as-mb" }, [
          h("input", {
            type: "search",
            class: "as-grow",
            placeholder: "🔍 搜尋歌名、提案摘要、語言或引擎…",
            oninput: (e) => { filterQuery = e.target.value; paintSongs(); },
          }),
          h("select", {
            style: "max-width:150px",
            onchange: (e) => { filterStage = e.target.value; paintSongs(); },
          }, [
            h("option", { value: "all" }, `全部（${songs.length}）`),
            h("option", { value: "final" }, "★ 已定稿"),
            h("option", { value: "draft" }, "④ 試聽打磨"),
            h("option", { value: "wip" }, "創作中（未定稿）"),
          ]),
          h("select", {
            style: "max-width:140px",
            onchange: (e) => { sortBy = e.target.value; paintSongs(); },
          }, [
            h("option", { value: "updated" }, "最近更新"),
            h("option", { value: "title" }, "歌名 A–Z"),
            h("option", { value: "cands" }, "候選最多"),
          ]),
        ])
      : null;

    view.replaceChildren(
      h("div", { class: "as-wrap" }, [
        h("div", { class: "as-header" }, [
          h("h1", {}, "歌曲作品櫃"),
          h("div", { class: "as-row" }, [
            trashedCount > 0
              ? h("button", { class: "btn btn-sm btn-ghost", type: "button", onclick: () => openTrashModal(view) }, `🗑 回收桶（${trashedCount}）`)
              : null,
            h("button", { class: "btn btn-primary", type: "button", onclick: openCreateModal }, "＋ 建立新歌"),
          ]),
        ]),
        filterBar,
        gridHost,
      ])
    );
  };
})();
