// 風格積木卡庫（Style Cards）＋ 抽卡 ＋ CS 分包式參考曲知識庫（Reference Packs）
(function () {
  "use strict";

  const { h } = FE;
  const AS = (window.AS = window.AS || {});

  const ERA_OPTS = [["", "全部年代"], ["古典", "古典"], ["70-80s", "70–80s"], ["90s", "90s"], ["00s", "00s"], ["10s", "10s"], ["20s", "20s"], ["其他", "其他"]];
  const ROLE_OPTS = [["", "全部定位"], ["OP", "OP"], ["ED", "ED"], ["BGM", "BGM"], ["單曲", "單曲"]];
  const TEMPO_OPTS = [["", "全部速度"], ["slow", "慢板 (<90)"], ["mid", "中板 (90–125)"], ["fast", "快板 (125–155)"], ["extreme", "極速 (155+)"]];

  function miniEnergyBars(curve) {
    if (!curve || !curve.length) return null;
    return h("div", { class: "as-mini-bars" }, curve.map((v) =>
      h("div", { class: "as-mini-bar", style: `height:${Math.max(15, Math.min(100, Number(v) * 10))}%` })
    ));
  }

  function filterTracks(all, f) {
    const ql = (f.q || "").trim().toLowerCase();
    return all.filter((r) => {
      if (f.pack_id && r.pack_id !== f.pack_id) return false;
      if (f.only_fav && !r.favorite) return false;
      if (f.era && (r.era || "") !== f.era) return false;
      if (f.role && (r.role || "") !== f.role) return false;
      const bpm = Number(r.bpm || 100);
      if (f.tempo === "slow" && bpm >= 90) return false;
      if (f.tempo === "mid" && !(bpm >= 90 && bpm < 125)) return false;
      if (f.tempo === "fast" && !(bpm >= 125 && bpm < 155)) return false;
      if (f.tempo === "extreme" && bpm < 155) return false;
      if (ql) {
        const hay = `${r.title || ""} ${r.work || ""} ${r.artist || ""} ${r.mood_summary || ""} ${r.style_traits || ""} ${r.pack_name || ""}`.toLowerCase();
        if (!hay.includes(ql)) return false;
      }
      return true;
    });
  }

  /** 確認／編輯參考曲草稿卡並入庫的彈窗 */
  function openRefDraftModal(draft, onSaved) {
    const titleIn = h("input", { type: "text", value: draft.title || "" });
    const workIn = h("input", { type: "text", value: draft.work || "" });
    const artistIn = h("input", { type: "text", value: draft.artist || "" });
    const eraSel = h("select", {}, ERA_OPTS.slice(1).map(([v, l]) => h("option", { value: v, selected: (draft.era || "其他") === v }, l)));
    const roleSel = h("select", {}, ["OP", "ED", "BGM", "單曲"].map((r) => h("option", { value: r, selected: (draft.role || "單曲") === r }, r)));
    const bpmIn = h("input", { type: "number", value: String(draft.bpm || 100) });
    const keyIn = h("input", { type: "text", value: draft.key || "C major" });
    const moodIn = h("textarea", { rows: "2" }, draft.mood_summary || "");
    const traitsIn = h("textarea", { rows: "3", class: "as-mono" }, draft.style_traits || "");
    const avoidIn = h("input", { type: "text", value: (draft.avoid || []).join(", "), placeholder: "用逗號分隔要避開的錯誤風格" });

    const body = h("div", {}, [
      draft.sources && draft.sources.length
        ? h("div", { class: "as-issue info as-mb" }, [
            h("strong", {}, "查證／分析來源："),
            h("div", { class: "small" }, draft.sources.join(" ｜ ")),
          ])
        : null,
      h("div", { class: "as-grid2" }, [
        h("label", { class: "f" }, [h("span", {}, "曲名"), titleIn]),
        h("label", { class: "f" }, [h("span", {}, "所屬作品（例：銀河英雄傳說 OVA ED）"), workIn]),
      ]),
      h("div", { class: "as-grid3" }, [
        h("label", { class: "f" }, [h("span", {}, "演唱／作曲"), artistIn]),
        h("label", { class: "f" }, [h("span", {}, "年代"), eraSel]),
        h("label", { class: "f" }, [h("span", {}, "定位（OP/ED/BGM）"), roleSel]),
      ]),
      h("div", { class: "as-grid2" }, [
        h("label", { class: "f" }, [h("span", {}, "真實／推估 BPM"), bpmIn]),
        h("label", { class: "f" }, [h("span", {}, "調性（例：D minor）"), keyIn]),
      ]),
      h("label", { class: "f" }, [h("span", {}, "白話聽感摘要（確認這是你要的感覺）"), moodIn]),
      h("label", { class: "f" }, [h("span", {}, "英文編曲特徵（送給 AI 總監用）"), traitsIn]),
      h("label", { class: "f" }, [h("span", {}, "避雷禁忌（英文逗號分隔）"), avoidIn]),
    ]);

    FE.modal({
      title: "確認參考曲卡片並存入「我的查證與收藏包」",
      wide: true,
      body,
      foot: (close) => [
        h("button", { class: "btn", type: "button", onclick: () => close() }, "取消"),
        h("button", {
          class: "btn btn-primary",
          type: "button",
          onclick: async () => {
            try {
              const res = await FE.api("/api/references", {
                method: "POST",
                body: {
                  ...draft,
                  title: titleIn.value.trim() || "未命名參考曲",
                  work: workIn.value.trim(),
                  artist: artistIn.value.trim(),
                  era: eraSel.value,
                  role: roleSel.value,
                  bpm: Number(bpmIn.value) || 100,
                  key: keyIn.value.trim() || "C major",
                  mood_summary: moodIn.value.trim(),
                  style_traits: traitsIn.value.trim(),
                  avoid: avoidIn.value.split(",").map((x) => x.trim()).filter(Boolean),
                  favorite: true,
                },
              });
              close();
              AS.toast("已入庫：《" + res.reference.title + "》", "ok");
              if (onSaved) onSaved(res.reference);
            } catch (err) { AS.fail(err); }
          },
        }, "✓ 確認入庫"),
      ],
    });
  }

  /** 彈窗：批次掃描本機音樂資料夾建包 */
  function openFolderScanModal(onDone) {
    const dirIn = h("input", { type: "text", placeholder: "例如：E:\\Music\\AnimeOST 或 I:\\ComfyUI\\input" });
    const nameIn = h("input", { type: "text", placeholder: "留白則自動以資料夾名稱命名" });
    const maxIn = h("input", { type: "number", min: "1", max: "200", value: "50" });

    FE.modal({
      title: "📂 掃描本機音樂資料夾建參考曲包（100% 離線）",
      body: h("div", {}, [
        h("p", { class: "small muted" }, "系統會用本機 ffmpeg 批次分析資料夾內所有 MP3 / FLAC / WAV / OGG / M4A，自動算出真實 BPM、長度與 8 段能量曲線並建為獨立曲庫包。"),
        h("label", { class: "f" }, [h("span", {}, "本機音樂資料夾路徑"), dirIn]),
        h("div", { class: "as-grid2" }, [
          h("label", { class: "f" }, [h("span", {}, "曲庫包名稱（選填）"), nameIn]),
          h("label", { class: "f" }, [h("span", {}, "最多掃描首數"), maxIn]),
        ]),
      ]),
      foot: (close) => [
        h("button", { class: "btn", type: "button", onclick: () => close() }, "取消"),
        h("button", {
          class: "btn btn-primary",
          type: "button",
          onclick: async () => {
            const folder = dirIn.value.trim();
            if (!folder) { AS.toast("請輸入資料夾路徑", "warn"); return; }
            try {
              const job = await FE.api("/api/ref-packs/scan-folder", {
                method: "POST",
                body: { folder, pack_name: nameIn.value.trim(), max_files: Number(maxIn.value) || 50 },
              });
              close();
              await AS.watchJob(job, () => onDone && onDone());
            } catch (err) { AS.fail(err); }
          },
        }, "開始批次掃描"),
      ],
    });
  }

  /** 彈窗：匯入公開 CSV 總音樂庫建包（支援 Kaggle / Spotify 聲學 CSV） */
  function openCsvImportModal(onDone) {
    const fileIn = h("input", { type: "file", accept: ".csv,text/csv" });
    const nameIn = h("input", { type: "text", placeholder: "例如：📄 Spotify 爵士與搖滾精選" });
    const genreIn = h("input", { type: "text", placeholder: "選填關鍵字篩選（例如：anime / jazz / j-rock / classical）" });
    const maxIn = h("input", { type: "number", min: "10", max: "500", value: "80" });

    FE.modal({
      title: "📄 匯入公開音樂 CSV 建立參考曲包",
      body: h("div", {}, [
        h("p", { class: "small muted" }, "支援常見的 Spotify 聲學資料集 CSV（欄位含 track_name / artists / track_genre / tempo / key / mode / energy / valence），自動轉為含真實 BPM 與能量曲線的參考曲卡。"),
        h("label", { class: "f" }, [h("span", {}, "選擇 CSV 檔案"), fileIn]),
        h("label", { class: "f" }, [h("span", {}, "曲庫包名稱"), nameIn]),
        h("div", { class: "as-grid2" }, [
          h("label", { class: "f" }, [h("span", {}, "曲風／關鍵字篩選（留白＝不限）"), genreIn]),
          h("label", { class: "f" }, [h("span", {}, "最多匯入首數"), maxIn]),
        ]),
      ]),
      foot: (close) => [
        h("button", { class: "btn", type: "button", onclick: () => close() }, "取消"),
        h("button", {
          class: "btn btn-primary",
          type: "button",
          onclick: async (ev) => {
            const f = fileIn.files && fileIn.files[0];
            if (!f) { AS.toast("請先選擇一個 CSV 檔", "warn"); return; }
            const btn = ev.currentTarget;
            btn.disabled = true;
            btn.textContent = "匯入中…";
            try {
              const token = (document.querySelector('meta[name="fe-token"]') || {}).content || "";
              const headers = {
                "X-Pack-Name": encodeURIComponent(nameIn.value.trim() || ("📄 " + f.name.replace(/\.csv$/i, ""))),
                "X-Genre-Filter": encodeURIComponent(genreIn.value.trim()),
                "X-Max-Rows": String(Number(maxIn.value) || 80),
              };
              if (token) headers["X-FE-Token"] = token;
              const resp = await fetch("/api/ref-packs/import-csv", { method: "POST", headers, body: f });
              const data = await resp.json();
              if (!resp.ok) throw new Error(data.detail || "匯入失敗");
              close();
              AS.toast(`已建立曲庫包「${data.pack.name}」（共 ${data.pack.count} 首）`, "ok");
              if (onDone) onDone();
            } catch (err) {
              btn.disabled = false;
              btn.textContent = "開始匯入";
              AS.fail(err);
            }
          },
        }, "開始匯入"),
      ],
    });
  }

  /** 共用彈窗：卡片式挑選風格卡（最多 2 張混搭）＋ 情緒卡 ＋ 現場抽卡 */
  AS.openStylePickerModal = async function (selectedIds, selectedMoodId, onApply) {
    let data;
    try { data = await FE.api("/api/styles"); } catch (err) { AS.fail(err); return; }
    const cards = data.cards || [];
    const moods = data.moods || [];
    const cats = ["全部", ...(data.categories || [])];

    let curIds = [...(selectedIds || [])];
    let curMood = selectedMoodId || "";
    let curCat = "全部";
    let query = "";

    const gridHost = h("div", { class: "as-pick-grid" });
    const selBar = h("div", { class: "as-row as-mb" });
    const moodSel = h("select", { style: "max-width:220px" }, [
      h("option", { value: "" }, "不指定情緒卡（由故事決定）"),
      ...moods.map((m) => h("option", { value: m.id, selected: m.id === curMood }, `${m.name} (${m.en_name})`)),
    ]);
    moodSel.onchange = () => { curMood = moodSel.value; };

    const searchIn = h("input", { type: "search", placeholder: "搜尋風格（例：進行曲、動漫、Jazz、Lo-Fi）…", style: "max-width:260px" });
    searchIn.oninput = () => { query = searchIn.value.trim().toLowerCase(); paintGrid(); };

    function paintSelBar() {
      const chosen = curIds.map((id) => cards.find((c) => c.id === id)).filter(Boolean);
      selBar.replaceChildren(
        h("span", { class: "small muted" }, `已裝備風格卡（${chosen.length}/2）：`),
        ...(chosen.length
          ? chosen.map((c) => h("span", { class: "badge b-ok as-tag-pill" }, [
              c.name,
              h("button", { type: "button", class: "as-x", "aria-label": `移除風格卡 ${c.name}`, onclick: () => { curIds = curIds.filter((x) => x !== c.id); paintSelBar(); paintGrid(); } }, "×"),
            ]))
          : [h("span", { class: "small muted" }, "尚未選取（點擊下方卡片裝備，或按抽卡）")])
      );
    }

    function paintGrid() {
      const list = cards.filter((c) => {
        if (curCat !== "全部" && c.category !== curCat) return false;
        if (query && !`${c.name} ${c.en_name} ${c.category} ${c.summary} ${(c.instruments || []).join(" ")}`.toLowerCase().includes(query)) return false;
        return true;
      });
      gridHost.replaceChildren(
        ...list.map((c) => {
          const isSel = curIds.includes(c.id);
          const toggle = () => {
            if (isSel) curIds = curIds.filter((x) => x !== c.id);
            else { if (curIds.length >= 2) curIds.shift(); curIds.push(c.id); }
            paintSelBar();
            paintGrid();
          };
          return h("div", {
            class: "as-pick-card" + (isSel ? " selected" : "") + (c.featured ? " featured" : ""),
            tabindex: "0",
            role: "button",
            "aria-pressed": isSel ? "true" : "false",
            onclick: toggle,
            onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } },
          }, [
            h("div", { class: "as-row" }, [
              h("strong", { class: "as-grow" }, c.name),
              h("span", { class: "badge" }, `${(c.bpm || [90, 130])[0]}–${(c.bpm || [90, 130])[1]} BPM`),
            ]),
            h("div", { class: "small muted" }, `${c.category} · ${c.en_name}`),
            h("div", { class: "small", style: "margin-top:4px;line-height:1.4" }, c.summary || ""),
          ]);
        })
      );
    }

    const catChips = cats.map((cat) => {
      const btn = h("button", {
        type: "button",
        class: "as-chip" + (cat === curCat ? " active" : ""),
        onclick: () => {
          curCat = cat;
          catChips.forEach(([k, b]) => b.classList.toggle("active", k === curCat));
          paintGrid();
        },
      }, cat);
      return [cat, btn];
    });

    const doRoll = async (mode) => {
      try {
        const res = await FE.api("/api/styles/gacha", { method: "POST", body: { mode, category: curCat === "全部" ? "" : curCat } });
        curIds = (res.cards || []).map((c) => c.id);
        curMood = (res.mood && res.mood.id) || "";
        moodSel.value = curMood;
        paintSelBar();
        paintGrid();
        AS.toast("🎲 抽中：" + (res.cards || []).map((c) => c.name).join(" × ") + (res.mood ? `（${res.mood.name}）` : ""), "ok");
      } catch (err) { AS.fail(err); }
    };

    paintSelBar();
    paintGrid();

    FE.modal({
      title: "🎴 風格積木卡挑選器（可選 1–2 張混搭，或直接抽卡）",
      wide: true,
      body: h("div", {}, [
        selBar,
        h("div", { class: "as-row as-mb" }, [
          searchIn, moodSel, h("span", { class: "as-grow" }),
          h("button", { class: "btn btn-sm", type: "button", onclick: () => doRoll("single") }, "🎲 單抽"),
          h("button", { class: "btn btn-sm btn-primary", type: "button", onclick: () => doRoll("mashup") }, "🎲 混搭雙抽"),
        ]),
        h("div", { class: "as-chips as-mb" }, catChips.map(([, b]) => b)),
        gridHost,
      ]),
      foot: (close) => [
        h("button", { class: "btn", type: "button", onclick: () => close() }, "取消"),
        h("button", { class: "btn btn-primary", type: "button", onclick: () => { close(); if (onApply) onApply(curIds, curMood); } }, "套用選取的卡片"),
      ],
    });
  };

  /** 共用彈窗：參考曲挑選器（支援分包＋四維篩選＋緊湊列表＋條件抽卡＋現場查證／MP3 分析） */
  AS.openRefPickerModal = async function (selectedRefId, onSelect) {
    let refs = [];
    let packs = [];
    const loadRefs = async () => {
      const res = await FE.api("/api/references");
      refs = res.references || [];
      packs = res.packs || [];
    };
    try { await loadRefs(); } catch (err) { AS.fail(err); return; }

    let curId = selectedRefId || "";
    let confirmBtn = null;
    let closeModal = null;
    const flt = { pack_id: "", q: "", era: "", role: "", tempo: "", only_fav: false };

    const listHost = h("div", { class: "as-ref-list", style: "max-height:330px;overflow-y:auto" });
    const countLbl = h("span", { class: "small muted" }, "");

    function updateConfirmBtn() {
      if (!confirmBtn) return;
      const found = refs.find((r) => r.id === curId);
      confirmBtn.textContent = found ? `✓ 套用《${found.title}》` : "不指定參考曲";
    }

    const packSel = h("select", { style: "max-width:190px", onchange: (e) => { flt.pack_id = e.target.value; paintList(); } }, [
      h("option", { value: "" }, "全部啟用的曲庫包"),
      ...packs.map((p) => h("option", { value: p.id }, `${p.name} (${p.count})`)),
    ]);
    const eraSel = h("select", { style: "max-width:110px", onchange: (e) => { flt.era = e.target.value; paintList(); } },
      ERA_OPTS.map(([v, l]) => h("option", { value: v }, l)));
    const roleSel = h("select", { style: "max-width:105px", onchange: (e) => { flt.role = e.target.value; paintList(); } },
      ROLE_OPTS.map(([v, l]) => h("option", { value: v }, l)));
    const tempoSel = h("select", { style: "max-width:125px", onchange: (e) => { flt.tempo = e.target.value; paintList(); } },
      TEMPO_OPTS.map(([v, l]) => h("option", { value: v }, l)));
    const searchIn = h("input", { type: "search", placeholder: "搜歌名／作品／樂器…", style: "max-width:180px", oninput: (e) => { flt.q = e.target.value; paintList(); } });

    const lookupIn = h("input", { type: "text", class: "as-grow", placeholder: "本地找不到？輸入歌名／作品名從全球總庫查證（例：Persona 5 Beneath the Mask）" });
    const lookupBtn = h("button", {
      class: "btn btn-sm btn-primary",
      type: "button",
      onclick: async () => {
        const q = lookupIn.value.trim();
        if (!q) return;
        lookupBtn.disabled = true; lookupBtn.textContent = "查證中…";
        try {
          const res = await FE.api("/api/references/lookup", { method: "POST", body: { query: q } });
          openRefDraftModal(res.draft, async (saved) => { await loadRefs(); curId = saved.id; paintList(); });
        } catch (err) { AS.fail(err); }
        finally { lookupBtn.disabled = false; lookupBtn.textContent = "🔍 總庫查證建卡"; }
      },
    }, "🔍 總庫查證建卡");

    const fileIn = h("input", { type: "file", accept: "audio/*,.mp3,.flac,.wav,.ogg,.m4a", style: "display:none" });
    const analyzeBtn = h("button", { class: "btn btn-sm", type: "button", onclick: () => fileIn.click() }, "📂 MP3 分析");
    fileIn.onchange = async () => {
      const f = fileIn.files && fileIn.files[0];
      if (!f) return;
      analyzeBtn.disabled = true; analyzeBtn.textContent = "分析中…";
      try {
        const token = (document.querySelector('meta[name="fe-token"]') || {}).content || "";
        const headers = { "X-Filename": encodeURIComponent(f.name || "reference.mp3") };
        if (token) headers["X-FE-Token"] = token;
        const resp = await fetch("/api/references/analyze", { method: "POST", headers, body: f });
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.detail || "分析失敗");
        openRefDraftModal(data.draft, async (saved) => { await loadRefs(); curId = saved.id; paintList(); });
      } catch (err) { AS.fail(err); }
      finally { fileIn.value = ""; analyzeBtn.disabled = false; analyzeBtn.textContent = "📂 MP3 分析"; }
    };

    function paintList() {
      const list = filterTracks(refs, flt);
      countLbl.textContent = `符合 ${list.length} / ${refs.length} 首`;
      if (!list.length) {
        listHost.replaceChildren(h("div", { class: "small muted", style: "padding:16px;text-align:center" }, "找不到符合條件的曲目，可試著放寬篩選或直接用上方「🔍 總庫查證建卡」！"));
        updateConfirmBtn();
        return;
      }
      listHost.replaceChildren(
        ...list.map((r) => {
          const isSel = curId === r.id;
          const toggle = () => { curId = isSel ? "" : r.id; paintList(); };
          return h("div", {
            class: "as-ref-row" + (isSel ? " selected" : ""),
            tabindex: "0",
            role: "button",
            "aria-pressed": isSel ? "true" : "false",
            onclick: toggle,
            onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } },
            ondblclick: () => { curId = r.id; if (closeModal) closeModal(); if (onSelect) onSelect(curId); },
          }, [
            h("span", {}, isSel ? "✓" : (r.favorite ? "★" : "")),
            h("div", { class: "as-ellip" }, [h("strong", {}, r.title), h("div", { class: "small muted as-ellip" }, r.work || r.artist || "")]),
            h("span", { class: "small muted as-ref-hide-sm" }, r.era || ""),
            h("span", { class: "badge as-ref-hide-sm" }, r.role || "單曲"),
            h("span", { class: "small" }, `${r.bpm} BPM`),
            h("div", { class: "as-ref-hide-sm" }, miniEnergyBars(r.energy_curve)),
            h("div", { class: "small muted as-ellip as-ref-hide-sm", title: r.mood_summary || "" }, r.mood_summary || ""),
            isSel ? h("span", { class: "badge b-ok" }, "已選") : h("span", {}),
          ]);
        })
      );
      updateConfirmBtn();
    }
    paintList();

    FE.modal({
      title: "📀 參考曲知識庫（點一下選取、雙擊直接套用）",
      wide: true,
      body: h("div", {}, [
        h("div", { class: "as-row as-mb" }, [lookupIn, lookupBtn, fileIn, analyzeBtn]),
        h("div", { class: "as-row as-mb" }, [
          packSel, searchIn, eraSel, roleSel, tempoSel,
          h("button", {
            class: "btn btn-sm",
            type: "button",
            onclick: () => {
              const pool = filterTracks(refs, flt);
              if (!pool.length) { AS.toast("目前篩選下沒有曲目可抽", "warn"); return; }
              const pick = pool[Math.floor(Math.random() * pool.length)];
              curId = pick.id;
              paintList();
              AS.toast(`🎲 抽中參考曲：《${pick.title}》(${pick.bpm} BPM)`, "ok");
            },
          }, "🎲 抽一首"),
          countLbl,
        ]),
        listHost,
      ]),
      foot: (close) => {
        closeModal = close;
        confirmBtn = h("button", { class: "btn btn-primary", type: "button", onclick: () => { close(); if (onSelect) onSelect(curId); } }, "");
        updateConfirmBtn();
        return [h("button", { class: "btn", type: "button", onclick: () => close() }, "取消"), confirmBtn];
      },
    });
  };

  /** 獨立管理頁：#/library（風格積木卡庫 + CS 分包式參考曲知識庫） */
  AS.renderLibrary = async function (view) {
    view.replaceChildren(h("div", { class: "as-wrap" }, h("div", { class: "muted" }, "載入風格與參考曲知識庫…")));
    let stData, refData;
    try {
      [stData, refData] = await Promise.all([FE.api("/api/styles"), FE.api("/api/references")]);
    } catch (err) { AS.renderLoadError(view, err, () => AS.renderLibrary(view)); return; }

    let curTab = FE.store.get("library.tab", "refs");
    let curCat = "全部";
    let styleQuery = "";

    const cards = stData.cards || [];
    const cats = ["全部", ...(stData.categories || [])];
    let packs = refData.packs || [];
    let refs = refData.references || [];

    // ── 分頁 1：風格積木卡 ──
    const styleGrid = h("div", { class: "as-grid" });
    const sSearchIn = h("input", { type: "search", placeholder: "搜尋風格卡…", style: "max-width:240px" });
    sSearchIn.oninput = () => { styleQuery = sSearchIn.value.trim().toLowerCase(); paintStyles(); };

    function openCreateStyleModal() {
      const nameIn = h("input", { type: "text", placeholder: "例如：深夜昭和爵士搖滾" });
      const enIn = h("input", { type: "text", placeholder: "例如：Late-Night Showa Jazz Rock" });
      const catIn = h("input", { type: "text", value: "自訂風格", placeholder: "分類名稱" });
      const bpmMinIn = h("input", { type: "number", value: "100", min: "40", max: "240" });
      const bpmMaxIn = h("input", { type: "number", value: "130", min: "40", max: "240" });
      const instIn = h("input", { type: "text", placeholder: "用逗號分隔樂器（英文佳，例：upright bass, brushed drums, warm brass）" });
      const vibeIn = h("input", { type: "text", placeholder: "用逗號分隔氛圍關鍵字（例：smoky, nostalgic, melancholic）" });
      const avoidIn = h("input", { type: "text", placeholder: "用逗號分隔要避開的元素（選填）" });
      const sumIn = h("textarea", { rows: "2", placeholder: "一句白話說明這張風格卡的聽感…" });

      FE.modal({
        title: "＋ 新增自訂風格積木卡",
        wide: true,
        body: h("div", {}, [
          h("div", { class: "as-grid2" }, [
            h("label", { class: "f" }, [h("span", {}, "風格卡名稱"), nameIn]),
            h("label", { class: "f" }, [h("span", {}, "英文名稱（給 AI 參考）"), enIn]),
          ]),
          h("div", { class: "as-grid3" }, [
            h("label", { class: "f" }, [h("span", {}, "分類"), catIn]),
            h("label", { class: "f" }, [h("span", {}, "BPM 下限"), bpmMinIn]),
            h("label", { class: "f" }, [h("span", {}, "BPM 上限"), bpmMaxIn]),
          ]),
          h("label", { class: "f" }, [h("span", {}, "主要樂器（逗號分隔）"), instIn]),
          h("label", { class: "f" }, [h("span", {}, "情緒／氛圍關鍵字（逗號分隔）"), vibeIn]),
          h("label", { class: "f" }, [h("span", {}, "避開元素（逗號分隔，選填）"), avoidIn]),
          h("label", { class: "f" }, [h("span", {}, "白話聽感摘要"), sumIn]),
        ]),
        foot: (close) => [
          h("button", { class: "btn", type: "button", onclick: () => close() }, "取消"),
          h("button", {
            class: "btn btn-primary",
            type: "button",
            onclick: async () => {
              const nm = nameIn.value.trim();
              if (!nm) { AS.toast("請輸入風格卡名稱", "warn"); return; }
              const splitCsv = (s) => s.split(/[,，]/).map((x) => x.trim()).filter(Boolean);
              try {
                await FE.api("/api/styles", {
                  method: "POST",
                  body: {
                    name: nm,
                    en_name: enIn.value.trim() || nm,
                    category: catIn.value.trim() || "自訂風格",
                    bpm: [Number(bpmMinIn.value) || 100, Number(bpmMaxIn.value) || 130],
                    instruments: splitCsv(instIn.value),
                    vibes: splitCsv(vibeIn.value),
                    avoid: splitCsv(avoidIn.value),
                    summary: sumIn.value.trim(),
                  },
                });
                close();
                AS.toast(`已新增自訂風格卡「${nm}」`, "ok");
                AS.renderLibrary(view);
              } catch (err) { AS.fail(err); }
            },
          }, "建立風格卡"),
        ],
      });
    }

    function paintStyles() {
      const list = cards.filter((c) => {
        if (curCat !== "全部" && c.category !== curCat) return false;
        if (styleQuery && !`${c.name} ${c.en_name} ${c.summary} ${(c.instruments || []).join(" ")}`.toLowerCase().includes(styleQuery)) return false;
        return true;
      });
      styleGrid.replaceChildren(
        ...list.map((c) => h("div", { class: "as-card" }, [
          h("div", { class: "as-row" }, [
            h("strong", { class: "as-grow" }, c.name),
            c.source === "custom" ? h("span", { class: "badge b-ok" }, "自訂") : null,
            h("span", { class: "badge" }, `${(c.bpm || [90, 130])[0]}–${(c.bpm || [90, 130])[1]} BPM`),
          ]),
          h("div", { class: "small muted" }, `${c.category} · ${c.en_name}`),
          h("div", { class: "small" }, c.summary || ""),
          h("div", { class: "as-row as-mt" }, [
            h("button", { class: "btn btn-sm btn-primary", type: "button", onclick: () => AS.openCreateModal && AS.openCreateModal({ title: c.name + " 原創曲", style_ids: [c.id] }) }, "用這張卡開新歌"),
            h("span", { class: "as-grow" }),
            c.source === "custom"
              ? h("button", {
                  class: "btn btn-sm btn-ghost",
                  type: "button",
                  onclick: async () => {
                    if (!(await AS.confirm(`確定刪除自訂風格卡「${c.name}」？`, { title: "刪除風格卡", okText: "刪除", danger: true }))) return;
                    try {
                      await FE.api(`/api/styles/${encodeURIComponent(c.id)}`, { method: "DELETE" });
                      AS.toast(`已刪除風格卡「${c.name}」`, "ok");
                      AS.renderLibrary(view);
                    } catch (err) { AS.fail(err); }
                  },
                }, "🗑 刪除")
              : null,
          ]),
        ]))
      );
    }

    const catBtns = cats.map((cat) => {
      const b = h("button", {
        type: "button", class: "as-chip" + (cat === curCat ? " active" : ""),
        onclick: () => { curCat = cat; catBtns.forEach(([k, el]) => el.classList.toggle("active", k === curCat)); paintStyles(); },
      }, cat);
      return [cat, b];
    });
    paintStyles();

    const gachaResultBox = h("div", { class: "as-mt" });
    const tabStyles = h("div", {}, [
      FE.section(`風格積木卡庫（共 ${cards.length} 張，含 ComfyUI 詞庫）`, { color: "accent" }, [
        h("div", { class: "as-row as-mb" }, [
          sSearchIn,
          h("button", { class: "btn btn-sm btn-primary", type: "button", onclick: openCreateStyleModal }, "＋ 新增自訂風格卡"),
          h("button", {
            class: "btn btn-sm", type: "button",
            onclick: async () => {
              try {
                const res = await FE.api("/api/styles/gacha", { method: "POST", body: { mode: "mashup" } });
                const names = (res.cards || []).map((c) => c.name).join(" × ");
                gachaResultBox.replaceChildren(h("div", { class: "as-issue info as-row" }, [
                  h("span", { class: "as-grow" }, `🎲 抽卡結果：【${names}】` + (res.mood ? ` ＋ ${res.mood.name}` : "")),
                  h("button", { class: "btn btn-sm btn-primary", type: "button", onclick: () => AS.openCreateModal && AS.openCreateModal({ title: names, style_ids: (res.cards || []).map((c) => c.id), mood_id: (res.mood && res.mood.id) || "" }) }, "用這組開新歌 →"),
                ]));
              } catch (err) { AS.fail(err); }
            },
          }, "🎲 混搭抽卡試手氣"),
          h("button", {
            class: "btn btn-sm", type: "button",
            onclick: async () => {
              try {
                const r = await FE.api("/api/styles/reimport", { method: "POST" });
                AS.toast(`已同步 ComfyUI 詞庫（${r.count} 張）`, "ok");
                AS.renderLibrary(view);
              } catch (err) { AS.fail(err); }
            },
          }, "🔄 同步 ComfyUI 詞庫"),
        ]),
        gachaResultBox,
        h("div", { class: "as-chips as-mb" }, catBtns.map(([, b]) => b)),
        styleGrid,
      ]),
    ]);

    // ── 分頁 2：CS 分包式參考曲知識庫（左側曲庫包 ＋ 右側四維篩選與緊湊列表） ──
    const flt = { pack_id: "", q: "", era: "", role: "", tempo: "", only_fav: false };
    let viewMode = FE.store.get("library.refView", "list"); // "list" | "cards"
    let focusedId = "";

    const packListHost = h("div", {});
    const refContentHost = h("div", {});
    const detailHost = h("div", { class: "as-mt" });
    const statLbl = h("span", { class: "small muted" }, "");

    const reloadRefs = async () => {
      const url = "/api/references" + (flt.pack_id ? ("?pack_id=" + encodeURIComponent(flt.pack_id)) : "");
      const res = await FE.api(url);
      refs = res.references || [];
      packs = res.packs || [];
      paintPacks();
      paintRefs();
    };

    function paintDetail(r) {
      if (!r) { detailHost.replaceChildren(); return; }
      detailHost.replaceChildren(
        FE.section(`曲目詳情：${r.title}`, { color: "ok", sub: `${r.pack_name || ""} · ${r.era || ""} · ${r.role || ""} · ${r.bpm} BPM · ${r.key || ""}` }, [
          h("div", { class: "small as-mb" }, [h("strong", {}, "白話聽感："), r.mood_summary || ""]),
          h("div", { class: "small as-mono muted as-mb" }, "英文編曲特徵：" + (r.style_traits || "")),
          r.avoid && r.avoid.length ? h("div", { class: "small muted as-mb" }, "避雷禁忌：" + r.avoid.join(", ")) : null,
          h("div", { class: "as-row" }, [
            h("button", { class: "btn btn-sm btn-primary", type: "button", onclick: () => AS.openCreateModal && AS.openCreateModal({ title: r.title + " 風格新作", reference_id: r.id }) }, "🎵 參考這首開新歌"),
            h("span", { class: "as-grow" }),
            h("button", {
              class: "btn btn-sm btn-ghost", type: "button",
              onclick: async () => {
                if (!(await AS.confirm(`確定刪除《${r.title}》？`, { title: "刪除參考曲", okText: "刪除", danger: true }))) return;
                try {
                  await FE.api("/api/references/" + encodeURIComponent(r.id), { method: "DELETE" });
                  focusedId = "";
                  await reloadRefs();
                } catch (err) { AS.fail(err); }
              },
            }, "刪除這首"),
          ]),
        ])
      );
    }

    function paintPacks() {
      const totalEnabled = packs.filter((p) => p.enabled).reduce((s, p) => s + (p.count || 0), 0);
      const selectAllPack = () => { flt.pack_id = ""; reloadRefs(); };
      const allItem = h("div", {
        class: "as-pack-item" + (!flt.pack_id ? " active" : ""),
        tabindex: "0",
        role: "button",
        "aria-pressed": String(!flt.pack_id),
        onclick: selectAllPack,
        onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectAllPack(); } },
      }, [h("span", { class: "as-grow" }, "📚 全部已啟用曲庫"), h("span", { class: "badge" }, String(totalEnabled))]);

      packListHost.replaceChildren(
        allItem,
        ...packs.map((p) => {
          const cb = h("input", {
            type: "checkbox",
            checked: p.enabled,
            title: "啟用／停用此曲庫包",
            "aria-label": `啟用或停用 ${p.name}`,
            onclick: (e) => e.stopPropagation(),
            onchange: async () => {
              try {
                await FE.api(`/api/ref-packs/${encodeURIComponent(p.id)}/toggle`, { method: "POST", body: { enabled: cb.checked } });
                await reloadRefs();
              } catch (err) {
                cb.checked = !cb.checked;
                AS.fail(err);
              }
            },
          });
          const selectPack = () => { flt.pack_id = p.id; reloadRefs(); };
          return h("div", {
            class: "as-pack-item" + (flt.pack_id === p.id ? " active" : ""),
            tabindex: "0",
            role: "button",
            "aria-pressed": String(flt.pack_id === p.id),
            onclick: selectPack,
            onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectPack(); } },
          }, [
            cb,
            h("span", { class: "as-grow as-ellip", title: p.description || p.name }, p.name),
            h("span", { class: "badge" }, String(p.count || 0)),
            !p.builtin
              ? h("button", {
                  class: "as-x", type: "button", title: "刪除自建包", "aria-label": `刪除曲庫包 ${p.name}`,
                  onclick: async (e) => {
                    e.stopPropagation();
                    if (!(await AS.confirm(`確定刪除整個曲庫包「${p.name}」？`, { title: "刪除曲庫包", okText: "刪除", danger: true }))) return;
                    try {
                      await FE.api(`/api/ref-packs/${encodeURIComponent(p.id)}`, { method: "DELETE" });
                      if (flt.pack_id === p.id) flt.pack_id = "";
                      await reloadRefs();
                    } catch (err) { AS.fail(err); }
                  },
                }, "×")
              : null,
          ]);
        })
      );
    }

    function paintRefs() {
      const list = filterTracks(refs, { ...flt, pack_id: "" }); // pack_id 已由 API 過濾
      statLbl.textContent = `顯示 ${list.length} 首`;
      if (!list.length) {
        refContentHost.replaceChildren(h("div", { class: "small muted", style: "padding:20px;text-align:center" }, "目前篩選條件下沒有曲目。"));
        paintDetail(null);
        return;
      }

      if (viewMode === "cards") {
        refContentHost.replaceChildren(h("div", { class: "as-grid" }, list.map((r) => {
          const focusCard = () => { focusedId = r.id; paintRefs(); };
          return h("div", {
            class: "as-card" + (focusedId === r.id ? " selected" : ""),
            tabindex: "0",
            role: "button",
            "aria-pressed": String(focusedId === r.id),
            onclick: focusCard,
            onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); focusCard(); } },
          }, [
            h("div", { class: "as-row" }, [
              h("strong", { class: "as-grow" }, r.title),
              h("span", { class: "badge" }, r.role || "單曲"),
              h("span", { class: "badge" }, `${r.bpm} BPM`),
            ]),
            h("div", { class: "small muted" }, [r.work, r.era].filter(Boolean).join(" · ")),
            h("div", { class: "small" }, r.mood_summary || ""),
            miniEnergyBars(r.energy_curve),
          ]);
        })));
      } else {
        refContentHost.replaceChildren(h("div", { class: "as-ref-list" }, list.map((r) => {
          const star = h("button", {
            type: "button", class: "as-star" + (r.favorite ? " on" : ""), title: "加入／取消常用收藏", "aria-label": `切換收藏 ${r.title}`,
            onclick: async (e) => {
              e.stopPropagation();
              try {
                const res = await FE.api(`/api/references/${encodeURIComponent(r.id)}/favorite`, { method: "POST" });
                r.favorite = res.favorite;
                paintRefs();
              } catch (err) { AS.fail(err); }
            },
          }, r.favorite ? "★" : "☆");
          const focusRow = () => { focusedId = r.id; paintRefs(); };
          return h("div", {
            class: "as-ref-row" + (focusedId === r.id ? " selected" : ""),
            tabindex: "0",
            role: "button",
            "aria-pressed": String(focusedId === r.id),
            onclick: focusRow,
            onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); focusRow(); } },
          }, [
            star,
            h("div", { class: "as-ellip" }, [h("strong", {}, r.title), h("div", { class: "small muted as-ellip" }, r.work || r.artist || "")]),
            h("span", { class: "small muted as-ref-hide-sm" }, r.era || ""),
            h("span", { class: "badge as-ref-hide-sm" }, r.role || "單曲"),
            h("span", { class: "small" }, `${r.bpm} BPM`),
            h("div", { class: "as-ref-hide-sm" }, miniEnergyBars(r.energy_curve)),
            h("div", { class: "small muted as-ellip as-ref-hide-sm", title: r.mood_summary || "" }, r.mood_summary || ""),
            h("button", {
              class: "btn btn-sm btn-primary", type: "button",
              onclick: (e) => { e.stopPropagation(); AS.openCreateModal && AS.openCreateModal({ title: r.title + " 風格新作", reference_id: r.id }); },
            }, "開新歌"),
          ]);
        })));
      }
      paintDetail(list.find((x) => x.id === focusedId) || null);
    }

    const lookupIn = h("input", { type: "text", class: "as-grow", placeholder: "查不到想參考的歌？輸入作品名或歌名（動漫／遊戲／爵士／日韓／歐美皆可）" });
    const lookupBtn = h("button", {
      class: "btn btn-sm btn-primary", type: "button",
      onclick: async () => {
        const q = lookupIn.value.trim();
        if (!q) return;
        lookupBtn.disabled = true; lookupBtn.textContent = "查證中…";
        try {
          const res = await FE.api("/api/references/lookup", { method: "POST", body: { query: q } });
          openRefDraftModal(res.draft, reloadRefs);
        } catch (err) { AS.fail(err); }
        finally { lookupBtn.disabled = false; lookupBtn.textContent = "🔍 總庫查證建卡"; }
      },
    }, "🔍 總庫查證建卡");

    const fileIn = h("input", { type: "file", accept: "audio/*,.mp3,.flac,.wav,.ogg,.m4a", style: "display:none" });
    const upBtn = h("button", { class: "btn btn-sm", type: "button", onclick: () => fileIn.click() }, "📂 單首 MP3 分析");
    fileIn.onchange = async () => {
      const f = fileIn.files && fileIn.files[0];
      if (!f) return;
      upBtn.disabled = true; upBtn.textContent = "分析中…";
      try {
        const token = (document.querySelector('meta[name="fe-token"]') || {}).content || "";
        const headers = { "X-Filename": encodeURIComponent(f.name || "reference.mp3") };
        if (token) headers["X-FE-Token"] = token;
        const resp = await fetch("/api/references/analyze", { method: "POST", headers, body: f });
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.detail || "分析失敗");
        openRefDraftModal(data.draft, reloadRefs);
      } catch (err) { AS.fail(err); }
      finally { fileIn.value = ""; upBtn.disabled = false; upBtn.textContent = "📂 單首 MP3 分析"; }
    };

    const qIn = h("input", { type: "search", placeholder: "篩選關鍵字…", style: "max-width:170px", oninput: (e) => { flt.q = e.target.value; paintRefs(); } });
    const eraSel = h("select", { style: "max-width:105px", onchange: (e) => { flt.era = e.target.value; paintRefs(); } }, ERA_OPTS.map(([v, l]) => h("option", { value: v }, l)));
    const roleSel = h("select", { style: "max-width:105px", onchange: (e) => { flt.role = e.target.value; paintRefs(); } }, ROLE_OPTS.map(([v, l]) => h("option", { value: v }, l)));
    const tempoSel = h("select", { style: "max-width:125px", onchange: (e) => { flt.tempo = e.target.value; paintRefs(); } }, TEMPO_OPTS.map(([v, l]) => h("option", { value: v }, l)));
    const favBtn = h("button", {
      class: "btn btn-sm", type: "button",
      onclick: () => { flt.only_fav = !flt.only_fav; favBtn.classList.toggle("btn-primary", flt.only_fav); paintRefs(); },
    }, "★ 收藏");
    const modeBtn = h("button", {
      class: "btn btn-sm", type: "button",
      onclick: () => {
        viewMode = viewMode === "list" ? "cards" : "list";
        FE.store.set("library.refView", viewMode);
        modeBtn.textContent = viewMode === "list" ? "▦ 切卡片" : "☰ 切列表";
        paintRefs();
      },
    }, viewMode === "list" ? "▦ 切卡片" : "☰ 切列表");

    paintPacks();
    paintRefs();

    const tabRefs = h("div", { class: "as-kb-layout" }, [
      // 左欄：曲庫包管理（CS 風格）
      FE.section("曲庫包（開關／匯入）", { color: "accent" }, [
        packListHost,
        h("div", { class: "as-mt", style: "display:flex;flex-direction:column;gap:6px" }, [
          h("button", { class: "btn btn-sm", type: "button", onclick: () => openFolderScanModal(reloadRefs) }, "📂 掃描本機資料夾建包"),
          h("button", { class: "btn btn-sm", type: "button", onclick: () => openCsvImportModal(reloadRefs) }, "📄 匯入公開 CSV 建包"),
        ]),
      ]),
      // 右欄：查證入口 ＋ 四維篩選 ＋ 緊湊列表 ＋ 詳情卡
      h("div", {}, [
        FE.section("從全球總音樂庫查證或分析單首", { color: "ok" }, [
          h("div", { class: "as-row" }, [lookupIn, lookupBtn, fileIn, upBtn]),
        ]),
        FE.section("參考曲清單", { color: "accent" }, [
          h("div", { class: "as-row as-mb" }, [
            qIn, eraSel, roleSel, tempoSel, favBtn,
            h("button", {
              class: "btn btn-sm", type: "button",
              onclick: () => {
                const pool = filterTracks(refs, { ...flt, pack_id: "" });
                if (!pool.length) { AS.toast("目前篩選下沒有曲目可抽", "warn"); return; }
                const pick = pool[Math.floor(Math.random() * pool.length)];
                focusedId = pick.id;
                paintRefs();
                AS.toast(`🎲 抽中：《${pick.title}》(${pick.bpm} BPM)`, "ok");
              },
            }, "🎲 條件抽一首"),
            modeBtn,
            h("span", { class: "as-grow" }),
            statLbl,
          ]),
          refContentHost,
        ]),
        detailHost,
      ]),
    ]);

    const panes = { refs: tabRefs, styles: tabStyles };
    const tabBtns = [];
    function switchTab(id) {
      curTab = id;
      FE.store.set("library.tab", id);
      tabBtns.forEach(([k, b]) => b.classList.toggle("active", k === id));
      Object.entries(panes).forEach(([k, el]) => el.classList.toggle("as-hidden", k !== id));
    }

    const tabBar = h("div", { class: "as-tabs" }, [
      ["refs", `📀 參考曲知識庫（${packs.length} 包 / ${refs.length} 首）`],
      ["styles", `🎴 風格積木卡（${cards.length}）`],
    ].map(([id, lbl]) => {
      const b = h("button", { class: "as-tab", type: "button", onclick: () => switchTab(id) }, lbl);
      tabBtns.push([id, b]);
      return b;
    }));

    view.replaceChildren(
      h("div", { class: "as-wrap" }, [
        h("div", { class: "as-header" }, [h("h1", {}, "風格積木與參考曲知識庫")]),
        tabBar,
        tabRefs,
        tabStyles,
      ])
    );
    switchTab(curTab);
  };
})();
