// MOSS-Image 專輯封面工坊模組（由步驟 ⑤ 交付頁掛載）
(function () {
  "use strict";

  const { h } = FE;
  const AS = (window.AS = window.AS || {});

  AS.buildCoverStudioSection = function ({ songId, songData, meta, coverStylePresets, reload }) {
    function openCoverTrashModal() {
      const listHost = h("div", {}, h("div", { class: "muted" }, "載入封面回收桶…"));
      async function paint(close) {
        let items = [];
        try {
          const r = await FE.api(`/api/songs/${encodeURIComponent(songId)}/trash/covers`);
          items = r.items || [];
        } catch (err) { AS.fail(err); return; }
        if (!items.length) {
          listHost.replaceChildren(h("div", { class: "muted" }, "封面回收桶目前是空的。"));
          return;
        }
        listHost.replaceChildren(
          ...items.map((it) =>
            h("div", { class: "as-issue info as-row" }, [
              h("div", { class: "as-grow" }, [
                h("strong", {}, `🎨 封面 ${it.aspect || "1:1"} · ${it.style_preset || "MOSS-Image"}`),
                h("div", { class: "small muted" }, `ID ${it.id || "-"} · 移入時間 ${it.deleted_at || ""}`),
              ]),
              h("button", {
                class: "btn btn-sm btn-primary",
                type: "button",
                onclick: async () => {
                  try {
                    await FE.api(`/api/songs/${encodeURIComponent(songId)}/trash/covers/${encodeURIComponent(it.id)}/restore`, { method: "POST" });
                    AS.toast("已從回收桶還原封面版本！", "ok");
                    close();
                    reload("render");
                  } catch (err) { AS.fail(err); }
                },
              }, "♻️ 還原"),
            ])
          )
        );
      }
      FE.modal({
        title: "封面版本回收桶（保留 7 天）",
        wide: true,
        body: listHost,
        foot: (close) => {
          paint(close);
          return [h("button", { class: "btn", type: "button", onclick: () => close() }, "關閉")];
        },
      });
    }

    const covers = songData.covers || [];
    const trashedCovCnt = Number(songData.trashed_covers_count || 0);
    let curStylePreset = (coverStylePresets[0] && coverStylePresets[0].id) || "anime_poster";
    const aspectSel = h("select", { style: "max-width:210px" }, [
      h("option", { value: "1:1", selected: true }, "1:1 專輯封面（1024×1024）"),
      h("option", { value: "16:9" }, "16:9 MV 橫幅（1280×720）"),
      h("option", { value: "9:16" }, "9:16 直式歌詞卡（768×1344）"),
    ]);
    const covCntSel = h("select", { style: "max-width:110px" }, [
      h("option", { value: "1", selected: true }, "一次 1 張"),
      h("option", { value: "2" }, "一次 2 張"),
    ]);
    const incTitleBox = h("input", { type: "checkbox", checked: true });
    const subtitleIn = h("input", { type: "text", placeholder: "選填副標／演出者名（例：Original Soundtrack）", style: "max-width:280px" });
    const extraNoteIn = h("input", { type: "text", class: "as-grow", placeholder: "補充畫面構想（選填，例如：雨夜車站、紅旗與青蔥、機甲背影…）" });
    const coverPromptArea = h("textarea", {
      rows: "4",
      class: "as-mono",
      placeholder: "點「✨ AI 視覺總監寫 MOSS 構圖」自動產生 MOSS 原生版面 JSON（也可手動微調）…",
    }, songData.cover_prompt || "");

    const styleChipHost = h("div", { class: "as-chips" });
    function paintStyleChips() {
      styleChipHost.replaceChildren(
        ...(coverStylePresets || []).map((p) =>
          h("button", {
            type: "button",
            class: "as-chip" + (curStylePreset === p.id ? " active" : ""),
            onclick: () => { curStylePreset = p.id; paintStyleChips(); },
          }, p.label)
        )
      );
    }
    paintStyleChips();

    const genPromptBtn = h("button", {
      class: "btn btn-sm",
      type: "button",
      onclick: async () => {
        genPromptBtn.disabled = true;
        genPromptBtn.textContent = "✨ 構圖中…";
        try {
          const res = await FE.api(`/api/songs/${encodeURIComponent(songId)}/cover/prompt`, {
            method: "POST",
            body: {
              title: meta.title || songId,
              subtitle: subtitleIn.value.trim(),
              style_preset: curStylePreset,
              include_title: incTitleBox.checked,
              aspect: aspectSel.value,
              extra_note: extraNoteIn.value.trim(),
            },
          });
          coverPromptArea.value = res.prompt || "";
          AS.toast("已產生 MOSS-Image 原生版面 JSON！可直接按「用 MOSS-Image 出封面」", "ok");
        } catch (err) {
          AS.fail(err);
        } finally {
          genPromptBtn.disabled = false;
          genPromptBtn.textContent = "✨ AI 視覺總監寫 MOSS 構圖";
        }
      },
    }, "✨ AI 視覺總監寫 MOSS 構圖");

    const renderCoverBtn = h("button", {
      class: "btn btn-sm btn-primary",
      type: "button",
      onclick: async () => {
        const pText = coverPromptArea.value.trim();
        if (!pText) {
          AS.toast("請先按「✨ AI 視覺總監寫 MOSS 構圖」產生提示詞", "warn");
          return;
        }
        try {
          const job = await FE.api(`/api/songs/${encodeURIComponent(songId)}/cover/render`, {
            method: "POST",
            body: {
              prompt: pText,
              aspect: aspectSel.value,
              count: Number(covCntSel.value) || 1,
              style_preset: curStylePreset,
            },
          });
          await AS.watchJob(job, () => reload("render"));
        } catch (err) { AS.fail(err); }
      },
    }, "🎨 用 MOSS-Image 出封面");

    const gallery = covers.length
      ? h("div", { class: "as-cover-grid as-mt" }, covers.map((cv) => {
          const isAdopted = meta.adopted_cover === cv.id;
          const imgUrl = `/api/songs/${encodeURIComponent(songId)}/covers/${encodeURIComponent(cv.id)}/image`;
          return h("div", { class: "as-cover-card" + (isAdopted ? " adopted" : "") }, [
            h("a", { href: imgUrl, target: "_blank", rel: "noopener", title: "點開看原圖" }, [
              h("img", { class: "as-cover-img", src: imgUrl, alt: `${meta.title || songId} 封面` }),
            ]),
            h("div", { class: "as-row small muted" }, [
              h("span", { class: "badge" }, cv.aspect || "1:1"),
              isAdopted ? h("span", { class: "badge b-ok" }, "★ 正式封面") : null,
              h("span", { class: "as-grow" }),
              !isAdopted
                ? h("button", {
                    class: "btn btn-sm btn-primary", type: "button",
                    onclick: async () => {
                      try {
                        await FE.api(`/api/songs/${encodeURIComponent(songId)}/covers/${encodeURIComponent(cv.id)}/adopt`, { method: "POST" });
                        AS.toast("已設為正式封面（作品櫃與 MP3/ZIP 匯出將自動內嵌）", "ok");
                        reload("render");
                      } catch (err) { AS.fail(err); }
                    },
                  }, "★ 設為封面")
                : null,
              !isAdopted
                ? h("button", {
                    class: "btn btn-sm btn-ghost", type: "button", "aria-label": "刪除此封面",
                    onclick: async () => {
                      if (!(await AS.confirm("確定將這張候選封面移至回收桶？", { title: "移至回收桶", okText: "移至回收桶" }))) return;
                      try {
                        await FE.api(`/api/songs/${encodeURIComponent(songId)}/covers/${encodeURIComponent(cv.id)}`, { method: "DELETE" });
                        AS.toast("已移至回收桶", "ok");
                        reload("render");
                      } catch (err) { AS.fail(err); }
                    },
                  }, "🗑")
                : null,
            ]),
          ]);
        }))
      : h("div", { class: "small muted as-mt" }, "還沒有專輯封面。挑一個畫風按「✨ AI 視覺總監寫 MOSS 構圖」→「🎨 用 MOSS-Image 出封面」，設為正式封面後會自動內嵌進匯出的 MP3 與 ZIP，並顯示於作品櫃專輯牆！");

    return FE.section(`🎨 專輯封面工坊（MOSS-Image · 共 ${covers.length} 張）`, { color: "accent", sub: "Qwen3.5 9B 原生多語歌名排版；設為正式封面後自動內嵌 MP3/ZIP 並更新作品櫃專輯牆" }, [
      styleChipHost,
      h("div", { class: "as-row as-mb" }, [
        aspectSel,
        covCntSel,
        h("label", { class: "as-row small" }, [incTitleBox, "封面上印出歌名（中／日／英原字）"]),
        subtitleIn,
      ]),
      h("div", { class: "as-row as-mb" }, [
        extraNoteIn,
        genPromptBtn,
        renderCoverBtn,
        trashedCovCnt > 0
          ? h("button", { class: "btn btn-sm btn-ghost", type: "button", onclick: openCoverTrashModal }, `♻️ 封面回收桶（${trashedCovCnt}）`)
          : null,
      ]),
      h("details", { open: !covers.length }, [
        h("summary", { class: "small muted", style: "cursor:pointer" }, "展開／手動微調 MOSS 版面 JSON 提示詞"),
        h("div", { class: "as-mt" }, [coverPromptArea]),
      ]),
      gallery,
    ]);
  };
})();
