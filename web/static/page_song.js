// 四階段歌曲工作台：① 創意簡報 → ② 製作提案 → ③ 詞曲與試聽 → ④ 渲染挑稿與說人話微調
(function () {
  "use strict";

  const { h } = FE;
  const AS = (window.AS = window.AS || {});

  const STEPS = [
    ["brief", "1", "創意簡報"],
    ["plan", "2", "製作提案"],
    ["lyrics", "3", "詞曲初稿"],
    ["draft", "4", "試聽打磨 (LOOP)"],
    ["render", "5", "正式錄製與交付"],
  ];

  const QUICK_FEEDBACK = [
    ["chorus_bigger", "🔥 副歌不夠炸／不夠燃"],
    ["less_rap", "🗣️ 太像唸經（字太多）"],
    ["shorter_intro", "⚡ 前奏太長想直接抓耳"],
    ["stronger_style", "🎸 目標曲風味道不夠重"],
    ["more_emotion", "🎭 情緒太平缺乏戲劇性"],
    ["more_contrast", "😂 混搭反差感再拉滿"],
  ];

  function buildProviderSelect(cfg, defaultVal, labelEmpty) {
    const provs = (cfg && cfg.providers) || [];
    const sel = h("select", { style: "max-width:280px" }, [
      h("option", { value: "" }, labelEmpty || "使用預設 AI 模型"),
      ...provs.map((p) => h("option", { value: p.id, selected: p.id === defaultVal }, p.name || p.id)),
    ]);
    return sel;
  }

  function renderEnergyBars(sections) {
    if (!sections || !sections.length) return null;
    return h("div", { class: "as-energy-bars" }, sections.map((s) => {
      const pct = Math.max(12, Math.min(100, (Number(s.energy || 5) / 10) * 100));
      const isChorus = /chorus/i.test(String(s.tag || ""));
      return h("div", { class: "as-ebar", title: `${s.tag} (${s.name})：能量 ${s.energy}/10｜${s.arrangement || ""}` }, [
        h("div", { class: "as-ebar-fill" + (isChorus ? " chorus" : ""), style: `height:${pct}%` }),
        h("div", { class: "as-ebar-lbl" }, String(s.tag || "").replace(/[\[\]]/g, "")),
      ]);
    }));
  }

  AS.renderSong = async function (view, songId, initialStep) {
    if (window.ASAbcPlayer) window.ASAbcPlayer.stop();
    view.replaceChildren(h("div", { class: "as-wrap" }, h("div", { class: "muted" }, "載入歌曲資料…")));

    let songData, cfgData, feedbackGroups, coverStylePresets, styleLib, refLib;
    try {
      const [sr, cr, stR, rfR] = await Promise.all([
        FE.api("/api/songs/" + encodeURIComponent(songId)),
        FE.api("/api/config"),
        FE.api("/api/styles").catch(() => ({ cards: [], moods: [] })),
        FE.api("/api/references").catch(() => ({ references: [] })),
      ]);
      songData = sr.song;
      cfgData = cr.config;
      feedbackGroups = cr.feedback_groups || [];
      coverStylePresets = cr.cover_style_presets || [];
      styleLib = stR || { cards: [], moods: [] };
      refLib = (rfR && rfR.references) || [];
    } catch (err) {
      AS.renderLoadError(view, err, () => AS.renderSong(view, songId, initialStep));
      return;
    }

    const meta = songData.meta || {};
    const specWrap = songData.spec || { proposals: [], active: null };
    const active = specWrap.active || null;
    let curStep = initialStep || (meta.stage === "final" ? "render" : (meta.stage || "brief"));
    if (!STEPS.some(([k]) => k === curStep)) curStep = "brief";

    // UX-05：未儲存變更保護（beforeunload + 步驟切換提醒）
    let isDirty = false;
    const setDirty = (v) => {
      isDirty = !!v;
      window.onbeforeunload = isDirty ? (e) => { e.preventDefault(); e.returnValue = ""; } : null;
    };
    setDirty(false);

    const reload = (nextStep) => {
      setDirty(false);
      return AS.renderSong(view, songId, nextStep || curStep);
    };

    // ── 步驟 ①：創意簡報 ──
    function renderBriefPane() {
      const titleIn = h("input", { type: "text", value: meta.title || "", oninput: () => setDirty(true) });
      const briefIn = h("textarea", { rows: "6", placeholder: "直接說人話：參考哪部作品、什麼風格混搭、想講什麼故事…", oninput: () => setDirty(true) }, songData.brief || "");
      const langSel = h("select", { onchange: () => setDirty(true) }, AS.LANG_OPTIONS.map(([v, l]) => h("option", { value: v, selected: meta.lang === v }, l)));
      const durSel = h("select", { onchange: () => setDirty(true) }, [
        h("option", { value: "full", selected: meta.duration_preset !== "short" }, "完整版（約 3–4 分鐘）"),
        h("option", { value: "short", selected: meta.duration_preset === "short" }, "精簡版（約 1.5–2 分鐘）"),
      ]);
      const engSel = h("select", { onchange: () => setDirty(true) }, [
        h("option", { value: "yue2", selected: meta.engine !== "acestep" }, "YuE2（長歌／詞曲與 ABC 樂譜）"),
        h("option", { value: "acestep", selected: meta.engine === "acestep" }, "ACE-Step 1.5（快速編曲抽卡）"),
      ]);
      const provSel = buildProviderSelect(cfgData, "", "預設模型（可在設定頁改）");

      // ── 卡片式風格卡槽 ＋ 情緒卡 ＋ 參考曲卡槽 ──
      let curStyleIds = [...(meta.style_ids || [])];
      let curMoodId = meta.mood_id || "";
      let curRefId = meta.reference_id || "";
      const deckHost = h("div", { class: "as-row" });

      function paintDeck() {
        const items = [];
        for (const sid of curStyleIds) {
          const card = (styleLib.cards || []).find((c) => c.id === sid);
          if (card) {
            items.push(h("span", { class: "badge b-ok as-tag-pill", title: card.summary || "" }, [
              `🎴 ${card.name} (${(card.bpm || [90, 130])[0]}–${(card.bpm || [90, 130])[1]} BPM)`,
              h("button", { type: "button", class: "as-x", "aria-label": `移除風格卡 ${card.name}`, onclick: () => { curStyleIds = curStyleIds.filter((x) => x !== sid); setDirty(true); paintDeck(); } }, "×"),
            ]));
          }
        }
        if (curMoodId) {
          const m = (styleLib.moods || []).find((x) => x.id === curMoodId);
          if (m) {
            items.push(h("span", { class: "badge as-tag-pill" }, [
              `🎭 情緒：${m.name}`,
              h("button", { type: "button", class: "as-x", "aria-label": `移除情緒卡 ${m.name}`, onclick: () => { curMoodId = ""; setDirty(true); paintDeck(); } }, "×"),
            ]));
          }
        }
        if (curRefId) {
          const r = refLib.find((x) => x.id === curRefId);
          if (r) {
            items.push(h("span", { class: "badge b-warn as-tag-pill", title: r.mood_summary || "" }, [
              `📀 參考曲：${r.title} (${r.role || ""} · ${r.bpm} BPM)`,
              h("button", { type: "button", class: "as-x", "aria-label": `移除參考曲 ${r.title}`, onclick: () => { curRefId = ""; setDirty(true); paintDeck(); } }, "×"),
            ]));
          }
        }
        if (!items.length) {
          items.push(h("span", { class: "small muted" }, "尚未裝備卡片（可點下方「挑選風格卡」、「混搭抽卡」或「挑選／查證參考曲」）"));
        }
        deckHost.replaceChildren(...items);
      }
      paintDeck();

      const doGacha = async (mode) => {
        try {
          const res = await FE.api("/api/styles/gacha", { method: "POST", body: { mode } });
          curStyleIds = (res.cards || []).map((c) => c.id);
          curMoodId = (res.mood && res.mood.id) || "";
          setDirty(true);
          paintDeck();
          AS.toast("🎲 抽中：" + (res.cards || []).map((c) => c.name).join(" × ") + (res.mood ? `（${res.mood.name}）` : ""), "ok");
        } catch (err) { AS.fail(err); }
      };

      const saveBrief = async () => {
        await FE.api("/api/songs/" + encodeURIComponent(songId) + "/brief", {
          method: "PUT",
          body: {
            title: titleIn.value.trim() || "未命名歌曲",
            brief: briefIn.value.trim(),
            lang: langSel.value,
            duration_preset: durSel.value,
            engine: engSel.value,
            style_ids: curStyleIds,
            mood_id: curMoodId,
            reference_id: curRefId,
          },
        });
      };

      // ── 進來先抽三組混搭手氣（取代固定寫死的 4 顆靈感） ──
      const chipsHost = h("div", { class: "as-chips" }, h("span", { class: "small muted" }, "正在抽卡靈感…"));
      async function rollQuickChips() {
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
                  const hasHistory = (songData.candidates && songData.candidates.length > 0) || !!meta.adopted_candidate;
                  if (hasHistory && AS.openCreateModal) {
                    if (confirm("這首歌已經有候選音檔／定稿紀錄！要為這組抽卡「另開一首新歌」（不覆蓋這首）嗎？")) {
                      AS.openCreateModal({ title: names, style_ids: (r.cards || []).map((c) => c.id), mood_id: (r.mood && r.mood.id) || "" });
                      return;
                    }
                  }
                  curStyleIds = (r.cards || []).map((c) => c.id);
                  curMoodId = (r.mood && r.mood.id) || "";
                  setDirty(true);
                  paintDeck();
                  AS.toast(`已裝備：【${names}】${mood}`, "ok");
                },
              }, `🎲 ${names}${mood}`);
            }),
            h("button", { type: "button", class: "as-chip", onclick: rollQuickChips }, "🔄 換一批抽卡")
          );
        } catch (_) {
          chipsHost.replaceChildren(h("span", { class: "small muted" }, "點下方「挑選風格卡」或「混搭雙抽」即可開始"));
        }
      }
      rollQuickChips();

      return FE.section("① 說出你的情境 ＋ 裝備風格卡／參考曲", { color: "accent", sub: "左邊寫故事與情境，下方用卡片鎖定風格或參考曲（拒絕 AI 看名字瞎猜）" }, [
        h("div", { class: "muted small" }, "即時手氣抽卡（點一下直接裝備，或按換一批）："),
        chipsHost,
        h("div", { class: "as-deck-box" }, [
          h("div", { class: "as-row as-mb" }, [
            h("strong", { class: "small" }, "已裝備的音樂卡片："),
            h("span", { class: "as-grow" }),
            h("button", {
              class: "btn btn-sm",
              type: "button",
              onclick: () => AS.openStylePickerModal && AS.openStylePickerModal(curStyleIds, curMoodId, (ids, mid) => {
                curStyleIds = ids;
                curMoodId = mid;
                setDirty(true);
                paintDeck();
              }),
            }, "🎴 挑選風格卡（最多 2 張）"),
            h("button", { class: "btn btn-sm", type: "button", onclick: () => doGacha("single") }, "🎲 單抽"),
            h("button", { class: "btn btn-sm", type: "button", onclick: () => doGacha("mashup") }, "🎲 混搭雙抽"),
            h("button", {
              class: "btn btn-sm",
              type: "button",
              onclick: () => AS.openRefPickerModal && AS.openRefPickerModal(curRefId, async (rid) => {
                const rfR = await FE.api("/api/references").catch(() => ({ references: refLib }));
                refLib = rfR.references || refLib;
                curRefId = rid;
                setDirty(true);
                paintDeck();
              }),
            }, "📀 挑選／查證參考曲"),
          ]),
          deckHost,
        ]),
        h("label", { class: "f" }, [h("span", {}, "歌曲名稱"), titleIn]),
        h("label", { class: "f" }, [h("span", {}, "情境與故事（想講什麼畫面、情緒或反差？）"), briefIn]),
        h("div", { class: "as-grid3" }, [
          h("label", { class: "f" }, [h("span", {}, "歌詞語言"), langSel]),
          h("label", { class: "f" }, [h("span", {}, "篇幅"), durSel]),
          h("label", { class: "f" }, [h("span", {}, "渲染引擎"), engSel]),
        ]),
        h("div", { class: "as-row as-mt" }, [
          h("button", {
            class: "btn",
            type: "button",
            onclick: async () => {
              try {
                await saveBrief();
                AS.toast("簡報已儲存", "ok");
              } catch (err) { AS.fail(err); }
            },
          }, "僅儲存簡報"),
          provSel,
          h("button", {
            class: "btn btn-primary",
            type: "button",
            onclick: async () => {
              try {
                await saveBrief();
                const job = await FE.api("/api/songs/" + encodeURIComponent(songId) + "/plan", {
                  method: "POST",
                  body: { count: 2, provider_id: provSel.value || null },
                });
                await AS.watchJob(job, () => reload("plan"));
              } catch (err) { AS.fail(err); }
            },
          }, "✨ 請 AI 音樂總監出 A / B 兩版提案 →"),
        ]),
      ]);
    }

    // ── 步驟 ②：製作提案（A/B 盲選 + 隱藏樂理明細） ──
    function renderPlanPane() {
      const proposals = specWrap.proposals || [];
      const provSel = buildProviderSelect(cfgData, "", "使用預設模型重出提案");

      if (!proposals.length && !active) {
        return FE.section("② AI 音樂總監提案", { color: "accent" }, [
          h("p", { class: "muted" }, "還沒有提案。先回步驟 ① 填寫點子，或直接點下方讓 AI 依目前的簡報出兩版方案。"),
          h("div", { class: "as-row" }, [
            provSel,
            h("button", {
              class: "btn btn-primary",
              type: "button",
              onclick: async () => {
                try {
                  const job = await FE.api("/api/songs/" + encodeURIComponent(songId) + "/plan", {
                    method: "POST",
                    body: { count: 2, provider_id: provSel.value || null },
                  });
                  await AS.watchJob(job, () => reload("plan"));
                } catch (err) { AS.fail(err); }
              },
            }, "✨ 產生 A / B 製作提案"),
          ]),
        ]);
      }

      const propCards = h("div", { class: "as-grid2 as-mb" }, proposals.map((p) => {
        const isSel = active && active.id === p.id;
        return h("div", { class: "as-card" + (isSel ? " selected" : "") }, [
          h("div", { class: "as-row" }, [
            h("div", { class: "as-card-title as-grow" }, p.label || ("方案 " + p.id)),
            isSel ? h("span", { class: "badge b-ok" }, "✓ 目前採用") : null,
          ]),
          p.title_suggestion ? h("div", { class: "small" }, "建議歌名：《" + p.title_suggestion + "》") : null,
          h("p", { style: "margin:4px 0" }, p.pitch_summary || ""),
          p.vibe_highlights && p.vibe_highlights.length
            ? h("ul", { style: "margin:4px 0;padding-left:18px;font-size:13px" },
                p.vibe_highlights.map((x) => h("li", {}, x)))
            : null,
          p.contrast_design ? h("div", { class: "small muted" }, "反差／情緒設計：" + p.contrast_design) : null,
          p.vocal_direction ? h("div", { class: "small muted" }, "人聲與唱腔：" + p.vocal_direction) : null,
          h("div", { class: "small muted" }, "能量曲線（綠色為副歌）："),
          renderEnergyBars(p.sections),
          h("div", { class: "as-row as-mt" }, [
            h("button", {
              class: "btn btn-sm " + (isSel ? "" : "btn-primary"),
              type: "button",
              disabled: isSel,
              onclick: async () => {
                try {
                  await FE.api("/api/songs/" + encodeURIComponent(songId) + "/spec", {
                    method: "PUT",
                    body: { select_id: p.id },
                  });
                  AS.toast("已切換至 " + (p.label || p.id), "ok");
                  reload("plan");
                } catch (err) { AS.fail(err); }
              },
            }, isSel ? "已選擇此方案" : "採用這個方向"),
            p.model_name ? h("span", { class: "small muted as-grow", style: "text-align:right" }, p.model_name) : null,
          ]),
        ]);
      }));

      // 可編輯英文 Style Prompt 與摺疊樂理明細
      const styleIn = h("textarea", { rows: "3", class: "as-mono" }, (active && active.style_prompt) || "");
      const th = (active && active.theory) || {};

      return h("div", {}, [
        FE.section("② 選擇你喜歡的製作方向（A / B 比較）", { color: "accent", sub: "看白話說明跟能量曲線挑一版，不用管專業術語" }, [
          propCards,
          h("div", { class: "as-row" }, [
            provSel,
            h("button", {
              class: "btn",
              type: "button",
              onclick: async () => {
                if (proposals.length && !confirm("確定要重新產出兩版提案？目前的提案列表將被覆蓋（既有檔案會先備份）。")) return;
                try {
                  const job = await FE.api("/api/songs/" + encodeURIComponent(songId) + "/plan", {
                    method: "POST",
                    body: { count: 2, provider_id: provSel.value || null },
                  });
                  await AS.watchJob(job, () => reload("plan"));
                } catch (err) { AS.fail(err); }
              },
            }, "重新產出兩版提案"),
            h("span", { class: "as-grow" }),
            h("button", {
              class: "btn btn-primary",
              type: "button",
              onclick: async () => {
                try {
                  if (active && styleIn.value.trim() !== (active.style_prompt || "").trim()) {
                    active.style_prompt = styleIn.value.trim();
                    await FE.api("/api/songs/" + encodeURIComponent(songId) + "/spec", { method: "PUT", body: { active } });
                  }
                  const job = await FE.api("/api/songs/" + encodeURIComponent(songId) + "/lyrics/generate", { method: "POST", body: {} });
                  await AS.watchJob(job, () => reload("lyrics"));
                } catch (err) { AS.fail(err); }
              },
            }, "核可此方案並開始寫詞 →"),
          ]),
        ]),
        FE.section("進階：英文編曲 Prompt 與後台樂理規格（可不看，AI 已自動填好）", { color: "ok", collapsed: true }, [
          h("div", { class: "as-row small muted as-mb" }, [
            h("span", { class: "badge" }, "BPM：" + (th.bpm || 120)),
            h("span", { class: "badge" }, "調性：" + (th.key || "C major")),
            h("span", { class: "badge" }, "拍號：" + (th.time_signature || "4/4")),
            th.chord_progression_core ? h("span", {}, "核心和弦：" + th.chord_progression_core) : null,
          ]),
          h("label", { class: "f" }, [h("span", {}, "送給 YuE2 / ACE-Step 的英文 Style Prompt"), styleIn]),
          h("button", {
            class: "btn btn-sm",
            type: "button",
            onclick: async () => {
              try {
                active.style_prompt = styleIn.value.trim();
                await FE.api("/api/songs/" + encodeURIComponent(songId) + "/spec", { method: "PUT", body: { active } });
                AS.toast("英文 Style Prompt 已儲存", "ok");
              } catch (err) { AS.fail(err); }
            },
          }, "儲存 Style Prompt"),
        ]),
      ]);
    }

    // ── 步驟 ③：詞曲工坊、防雷體檢與 ABC 即時試聽 ──
    function renderLyricsPane() {
      const lyricsArea = h("textarea", { rows: "18", placeholder: "[Intro]\n...\n\n[Verse 1]\n...\n\n[Chorus]\n...", oninput: () => setDirty(true) }, songData.lyrics || "");
      const abcArea = h("textarea", { rows: "8", class: "as-mono", placeholder: "X:1\nT:...\nM:4/4\nL:1/8\nQ:1/4=120\nK:C\n...", oninput: () => setDirty(true) }, songData.abc || "");
      const canvas = h("canvas", { class: "as-abc-canvas" });
      let playing = false;
      const playBtn = h("button", { class: "btn btn-sm btn-primary", type: "button" }, "▶ 0 秒試聽旋律起伏");

      const redraw = () => {
        if (!window.ASAbcPlayer) return;
        const parsed = window.ASAbcPlayer.parseABC(abcArea.value);
        window.ASAbcPlayer.drawContour(canvas, parsed, null);
      };
      setTimeout(redraw, 30);

      playBtn.onclick = () => {
        if (!window.ASAbcPlayer) return;
        if (playing) {
          window.ASAbcPlayer.stop();
          playing = false;
          playBtn.textContent = "▶ 0 秒試聽旋律起伏";
          redraw();
          return;
        }
        if (!abcArea.value.trim()) {
          AS.toast("還沒有 ABC 旋律，請先點「生成 ABC 旋律骨架」", "warn");
          return;
        }
        playing = true;
        playBtn.textContent = "⏹ 停止試聽";
        window.ASAbcPlayer.play(abcArea.value, canvas, () => {
          playing = false;
          playBtn.textContent = "▶ 0 秒試聽旋律起伏";
        });
      };

      const audit = songData.audit;
      const localAud = songData.local_audit || {};
      const stats = (audit && audit.stats) || localAud.stats || {};
      const issues = (audit && audit.issues) || localAud.issues || [];

      // 每條體檢問題加上勾選框，讓外行人自己挑「有道理的才修」（避免把刻意混搭修成平庸）
      const issueChecks = issues.map((it) => ({
        issue: it,
        checked: it.severity === "必須修" || it.severity === "建議修",
      }));

      const runSelectedAuditFix = async () => {
        const picked = issueChecks.filter((x) => x.checked).map((x) => x.issue);
        if (!picked.length) {
          AS.toast("請至少勾選一條要修改的建議", "warn");
          return;
        }
        const lines = picked.map((it, i) =>
          `${i + 1}. [${it.severity}] ${it.category}（${it.location}）：${it.message}` +
          (it.suggestion ? ` → 請照此修正：${it.suggestion}` : "")
        );
        const fbText = "請僅針對以下勾選項目修正英文 Style Prompt 與歌詞（未提及的混搭風格與特色請完整保留）：\n" + lines.join("\n");
        const shortTitle = `🔧 依體檢報告修正（${picked.length} 項：${picked.map((x) => x.category).slice(0, 2).join("、")}）`;
        try {
          await FE.api("/api/songs/" + encodeURIComponent(songId) + "/lyrics", { method: "PUT", body: { lyrics: lyricsArea.value } });
          const job = await FE.api("/api/songs/" + encodeURIComponent(songId) + "/revise", {
            method: "POST",
            body: { feedback: fbText, display_title: shortTitle },
          });
          await AS.watchJob(job, () => reload("lyrics"));
        } catch (err) { AS.fail(err); }
      };

      const auditActionBar = issues.length
        ? h("div", { class: "as-row as-mb" }, [
            h("button", { class: "btn btn-sm btn-primary", type: "button", onclick: runSelectedAuditFix }, "🔧 依勾選項目送修"),
            audit && audit.score >= 75
              ? h("span", { class: "small muted" }, "💡 分數已達標，建議最多修 1 輪就直接去試聽渲染，避免越修越平庸")
              : null,
          ])
        : null;

      const issueNodes = issues.length
        ? issueChecks.map((entry) => {
            const it = entry.issue;
            const cls = it.severity === "必須修" ? "must" : (it.severity === "提醒" ? "info" : "");
            const cb = h("input", {
              type: "checkbox",
              checked: entry.checked,
              onchange: () => { entry.checked = cb.checked; },
            });
            return h("div", { class: "as-issue " + cls }, [
              h("label", { class: "as-row", style: "font-weight:600;cursor:pointer" }, [
                cb,
                `[${it.severity || "建議"}] ${it.category || ""} · ${it.location || ""}`,
              ]),
              h("div", {}, it.message || ""),
              it.suggestion ? h("div", { class: "muted small" }, "建議：" + it.suggestion) : null,
            ]);
          })
        : [h("div", { class: "muted small" }, "沒有發現技術硬傷，可以直接送去試聽或渲染囉！")];

      return h("div", { class: "as-split" }, [
        // 左欄：歌詞與操作
        FE.section("③ 歌詞工坊", { color: "accent", sub: `段落 ${stats.section_count || 0}｜共 ${stats.lyric_line_count || 0} 行｜平均每行 ${stats.avg_line_units || 0} 音節` }, [
          lyricsArea,
          h("div", { class: "as-row as-mt" }, [
            h("button", {
              class: "btn btn-sm",
              type: "button",
              onclick: async () => {
                try {
                  await FE.api("/api/songs/" + encodeURIComponent(songId) + "/lyrics", { method: "PUT", body: { lyrics: lyricsArea.value } });
                  AS.toast("歌詞已儲存", "ok");
                  reload("lyrics");
                } catch (err) { AS.fail(err); }
              },
            }, "儲存歌詞"),
            h("button", {
              class: "btn btn-sm",
              type: "button",
              onclick: async () => {
                if (lyricsArea.value.trim() && !confirm("確定要重新生成歌詞？目前編輯區的歌詞會被覆蓋（舊檔會自動備份於 .studio/backup/）。")) return;
                try {
                  const job = await FE.api("/api/songs/" + encodeURIComponent(songId) + "/lyrics/generate", { method: "POST", body: {} });
                  await AS.watchJob(job, () => reload("lyrics"));
                } catch (err) { AS.fail(err); }
              },
            }, "重新生成歌詞"),
            h("button", {
              class: "btn btn-sm",
              type: "button",
              onclick: async () => {
                try {
                  await FE.api("/api/songs/" + encodeURIComponent(songId) + "/lyrics", { method: "PUT", body: { lyrics: lyricsArea.value } });
                  const job = await FE.api("/api/songs/" + encodeURIComponent(songId) + "/audit", { method: "POST", body: {} });
                  await AS.watchJob(job, () => reload("lyrics"));
                } catch (err) { AS.fail(err); }
              },
            }, "🩺 AI 防雷體檢"),
            h("span", { class: "as-grow" }),
            h("button", {
              class: "btn btn-sm btn-primary",
              type: "button",
              onclick: async () => {
                try {
                  await FE.api("/api/songs/" + encodeURIComponent(songId) + "/lyrics", { method: "PUT", body: { lyrics: lyricsArea.value } });
                  reload("draft");
                } catch (err) { AS.fail(err); }
              },
            }, "前往 ④ 試聽打磨 →"),
          ]),
        ]),

        // 右欄：ACE-Step 極速草稿試聽 + 防雷體檢報告 + 摺疊 ABC 進階區
        h("div", {}, [
          FE.section("⚡ 輪換試聽稿（ACE-Step 1.5 極速 3 版）", { color: "ok", sub: "先聽再修！保留完整段落結構、只降步數，一次出 3 版讓你用耳朵挑方向" }, [
            h("div", { class: "small muted as-mb" }, "挑中最對味的試聽稿後，可在步驟 ④ 用「說人話微調卡」修飾，或一鍵以該試聽稿為參考旋律（經 SheetSage2）送 YuE2 正式渲染。"),
            h("button", {
              class: "btn btn-sm btn-primary",
              type: "button",
              onclick: async () => {
                try {
                  await FE.api("/api/songs/" + encodeURIComponent(songId) + "/lyrics", { method: "PUT", body: { lyrics: lyricsArea.value } });
                  const job = await FE.api("/api/songs/" + encodeURIComponent(songId) + "/render", {
                    method: "POST",
                    body: { draft: true, count: 3 },
                  });
                  await AS.watchJob(job, () => reload("draft"));
                } catch (err) { AS.fail(err); }
              },
            }, "⚡ 一次產出 3 版 ACE-Step 試聽稿 →"),
          ]),
          FE.section("防雷體檢報告", { color: audit && audit.score < 70 ? "warn" : "accent", sub: audit ? `評分 ${audit.score}/100` : "本地即時字數檢查" }, [
            audit && audit.verdict ? h("p", { style: "margin:0 0 10px;font-weight:600" }, audit.verdict) : null,
            auditActionBar,
            ...issueNodes,
          ]),
          FE.section("進階：ABC 符號旋律骨架（可選）", { color: "ok", collapsed: true, sub: "僅在步驟 ④ 選「套用步驟 ③ 的 ABC」時才會餵進 YuE2" }, [
            canvas,
            h("div", { class: "as-row as-mt" }, [
              playBtn,
              h("button", {
                class: "btn btn-sm",
                type: "button",
                onclick: async () => {
                  try {
                    const job = await FE.api("/api/songs/" + encodeURIComponent(songId) + "/abc/generate", { method: "POST", body: {} });
                    await AS.watchJob(job, () => reload("lyrics"));
                  } catch (err) { AS.fail(err); }
                },
              }, "🎼 生成 ABC 旋律骨架"),
            ]),
            h("details", { class: "as-mt" }, [
              h("summary", { class: "small muted", style: "cursor:pointer" }, "展開／手動編輯 ABC 樂譜原始碼"),
              abcArea,
              h("button", {
                class: "btn btn-sm as-mt",
                type: "button",
                onclick: async () => {
                  try {
                    await FE.api("/api/songs/" + encodeURIComponent(songId) + "/abc", { method: "PUT", body: { abc: abcArea.value } });
                    AS.toast("ABC 樂譜已儲存", "ok");
                    redraw();
                  } catch (err) { AS.fail(err); }
                },
              }, "儲存 ABC"),
            ]),
          ]),
        ]),
      ]);
    }

    // ── 共用：A/B 同步時間點對比列（含真正的 🙈 盲選模式） ──
    function buildAbBar(list, audioEls, labelPrefix) {
      if (!list || list.length < 2) return null;
      const selA = h("select", { style: "max-width:170px" }, list.map((c, idx) =>
        h("option", { value: c.id, selected: idx === 0 }, `A：${labelPrefix} #${list.length - idx}`)
      ));
      const selB = h("select", { style: "max-width:170px" }, list.map((c, idx) =>
        h("option", { value: c.id, selected: idx === 1 }, `B：${labelPrefix} #${list.length - idx}`)
      ));
      let blindMode = false;
      let blindMap = { A: selA.value, B: selB.value };
      let activeSide = "A";
      const blindStatus = h("span", { class: "small muted" }, "");
      const switchBtn = h("button", {
        class: "btn btn-sm btn-primary",
        type: "button",
        onclick: () => {
          const curId = blindMode ? blindMap[activeSide] : (activeSide === "A" ? selA.value : selB.value);
          const nextSide = activeSide === "A" ? "B" : "A";
          const nextId = blindMode ? blindMap[nextSide] : (nextSide === "A" ? selA.value : selB.value);
          const curEl = audioEls[curId];
          const nextEl = audioEls[nextId];
          if (!nextEl) return;
          const t = curEl ? curEl.currentTime : 0;
          Object.values(audioEls).forEach((el) => { if (el !== nextEl) el.pause(); });
          if (Number.isFinite(t) && t > 0) {
            try { nextEl.currentTime = Math.min(t, nextEl.duration || t); } catch (_) {}
          }
          nextEl.play().catch(() => {});
          activeSide = nextSide;
          switchBtn.textContent = `⇄ 切換到 ${activeSide === "A" ? "B" : "A"}（目前播 ${activeSide}）`;
        },
      }, "⇄ 同步時間點切換 A / B");

      const blindBtn = h("button", {
        class: "btn btn-sm",
        type: "button",
        onclick: () => {
          if (!blindMode) {
            blindMode = true;
            const flip = Math.random() < 0.5;
            blindMap = flip ? { A: selB.value, B: selA.value } : { A: selA.value, B: selB.value };
            selA.hidden = true;
            selB.hidden = true;
            blindBtn.textContent = "👀 揭曉盲選答案";
            blindStatus.textContent = "🙈 盲選中：已隨機打亂 A/B 順序，純靠耳朵聽！";
          } else {
            blindMode = false;
            selA.hidden = false;
            selB.hidden = false;
            blindBtn.textContent = "🙈 開始真盲選";
            const nameOf = (id) => {
              const i = list.findIndex((c) => c.id === id);
              return i >= 0 ? `${labelPrefix} #${list.length - i}` : id;
            };
            blindStatus.textContent = `揭曉：神秘 A＝${nameOf(blindMap.A)}｜神秘 B＝${nameOf(blindMap.B)}`;
          }
        },
      }, "🙈 開始真盲選");

      return h("div", { class: "as-row as-mb", style: "padding:8px 10px;border-radius:8px;background:var(--bg-soft,rgba(127,127,127,0.08))" }, [
        h("strong", { class: "small" }, "🎧 A/B 同步對比："),
        selA, selB, switchBtn, blindBtn, blindStatus,
      ]);
    }

    // ── 共用：候選回收桶還原視窗（.studio/trash/） ──
    async function openCandidateTrashModal(stepName) {
      let items = [];
      try {
        const res = await FE.api(`/api/songs/${encodeURIComponent(songId)}/trash/candidates`);
        items = res.items || [];
      } catch (err) {
        AS.fail(err);
        return;
      }
      const listHost = h("div", {});
      function paint(close) {
        if (!items.length) {
          listHost.replaceChildren(h("div", { class: "muted" }, "候選回收桶目前是空的。"));
          return;
        }
        listHost.replaceChildren(
          ...items.map((it) =>
            h("div", { class: "as-issue info as-row" }, [
              h("div", { class: "as-grow" }, [
                h("strong", {}, `${it.is_draft ? "⚡ 試聽稿" : "正式母帶"} · ${String(it.engine || "yue2").toUpperCase()}`),
                h("div", { class: "small muted" }, `Seed ${it.seed || "-"} · ${it.bpm || ""} BPM · ${it.key || ""} · 移入時間 ${it.deleted_at || ""}`),
              ]),
              h("button", {
                class: "btn btn-sm btn-primary",
                type: "button",
                onclick: async () => {
                  try {
                    await FE.api(`/api/songs/${encodeURIComponent(songId)}/trash/candidates/${encodeURIComponent(it.id)}/restore`, { method: "POST" });
                    AS.toast("已從回收桶還原候選版本！", "ok");
                    close();
                    reload(stepName);
                  } catch (err) { AS.fail(err); }
                },
              }, "♻️ 還原"),
            ])
          )
        );
      }
      FE.modal({
        title: "候選版本回收桶（保留 7 天）",
        wide: true,
        body: listHost,
        foot: (close) => {
          paint(close);
          return [h("button", { class: "btn", type: "button", onclick: () => close() }, "關閉")];
        },
      });
    }

    // ── 共用：單一候選音檔卡（試聽階段與正式階段各自掛專屬動作按鈕，支援波形拖曳與時間點標記） ──
    function buildCandCard(c, titleText, audioEls, stepName, extraActionBtn, onPinTime) {
      const isAdopted = meta.adopted_candidate === c.id;
      const isLocked = meta.locked_draft_id === c.id;
      const noteIn = h("input", { type: "text", value: c.note || "", placeholder: "記一下聽感，例如：副歌最炸", class: "as-grow" });
      const rateSel = h("select", { style: "width:96px" }, [0, 1, 2, 3, 4, 5].map((r) =>
        h("option", { value: String(r), selected: Number(c.rating || 0) === r }, r === 0 ? "未評分" : "★".repeat(r))
      ));
      const audioSrc = `/api/songs/${encodeURIComponent(songId)}/candidates/${encodeURIComponent(c.id)}/audio`;
      let playerNode;
      if (window.ASWaveform && typeof window.ASWaveform.create === "function") {
        const wf = window.ASWaveform.create(audioSrc, {
          onPlay: () => { Object.entries(audioEls).forEach(([k, el]) => { if (k !== c.id) el.pause(); }); },
          onPinTime: typeof onPinTime === "function" ? onPinTime : null,
        });
        audioEls[c.id] = wf.audio;
        playerNode = wf.root;
      } else {
        const audioEl = h("audio", {
          controls: true,
          preload: "metadata",
          src: audioSrc,
          onplay: () => { Object.entries(audioEls).forEach(([k, el]) => { if (k !== c.id) el.pause(); }); },
        });
        audioEls[c.id] = audioEl;
        playerNode = audioEl;
      }

      return h("div", { class: "as-cand" + (isAdopted || isLocked ? " adopted" : "") }, [
        h("div", { class: "as-row" }, [
          h("strong", {}, titleText),
          c.is_draft ? h("span", { class: "badge b-warn" }, c.round ? `Round ${c.round} 試聽` : "⚡ 試聽稿") : h("span", { class: "badge b-ok" }, "正式母帶"),
          h("span", { class: "badge" }, String(c.engine || "yue2").toUpperCase()),
          h("span", { class: "small muted" }, `Seed ${c.seed || "-"} · ${c.bpm || ""} BPM · ${c.key || ""}`),
          c.abc_mode === "sheetsage2" ? h("span", { class: "badge" }, "繼承試聽旋律") : null,
          isLocked && stepName === "draft" ? h("span", { class: "badge b-ok" }, "🎯 已鎖定進 ⑤") : null,
          isAdopted ? h("span", { class: "badge b-ok" }, "★ 已採用定稿") : null,
          h("span", { class: "as-grow" }),
          extraActionBtn,
          !isAdopted
            ? h("button", {
                class: "btn btn-sm btn-ghost",
                type: "button",
                title: "移至 .studio/trash/ 回收桶",
                onclick: async () => {
                  if (!confirm(`確定將「${titleText}」移至回收桶？`)) return;
                  try {
                    await FE.api(`/api/songs/${encodeURIComponent(songId)}/candidates/${encodeURIComponent(c.id)}`, { method: "DELETE" });
                    AS.toast("已移至回收桶（可隨時還原）", "ok");
                    reload(stepName);
                  } catch (err) { AS.fail(err); }
                },
              }, "🗑 刪除")
            : null,
        ]),
        playerNode,
        h("div", { class: "as-row" }, [
          rateSel,
          noteIn,
          h("button", {
            class: "btn btn-sm",
            type: "button",
            onclick: async () => {
              try {
                await FE.api(`/api/songs/${encodeURIComponent(songId)}/candidates/${encodeURIComponent(c.id)}/rate`, {
                  method: "POST",
                  body: { rating: Number(rateSel.value), note: noteIn.value },
                });
                AS.toast("已儲存評分與筆記", "ok");
              } catch (err) { AS.fail(err); }
            },
          }, "存筆記"),
        ]),
      ]);
    }

    // ── 步驟 ④：試聽打磨迴圈（Round 1 / 2 / 3 自動摺疊 ＋ 一鍵修改並出下一輪試聽） ──
    function renderDraftPane() {
      const allCands = songData.candidates || [];
      const drafts = allCands.filter((c) => !!c.is_draft);
      const curRound = Number(meta.draft_round || 0);
      const nextRound = curRound + 1;
      const draftCntSel = h("select", { style: "max-width:130px" }, [1, 2, 3].map((n) =>
        h("option", { value: String(n), selected: n === 2 }, `每輪 ${n} 版`)
      ));

      // 依輪次分組（最新一輪自動展開，舊輪次摺疊成一行摘要，Loop 再多趟也不雜亂）
      const roundMap = new Map();
      for (const c of drafts) {
        const rno = Number(c.round || 1);
        if (!roundMap.has(rno)) roundMap.set(rno, []);
        roundMap.get(rno).push(c);
      }
      const roundNums = Array.from(roundMap.keys()).sort((a, b) => b - a);
      const audioEls = {};
      const fbInput = h("input", { type: "text", class: "as-grow", placeholder: "也可自由補充一句人話，例如：1:20 副歌那段太吵、老太婆罵人再兇一點…" });
      const pinTimestamp = (ts) => {
        const cur = fbInput.value.trim();
        fbInput.value = (cur ? cur + " " : "") + `[${ts}] `;
        fbInput.focus();
        AS.toast(`已標記時間點 [${ts}] 到下方微調意見欄`, "ok");
      };

      const roundNodes = roundNums.length
        ? roundNums.map((rno, rIdx) => {
            const items = roundMap.get(rno);
            const note = (items[0] && items[0].round_note) || (rno === 1 ? "初次試聽" : "");
            const isLatest = rIdx === 0;
            const cards = items.map((c, idx) => buildCandCard(
              c,
              `Round ${rno} · 第 ${items.length - idx} 版`,
              audioEls,
              "draft",
              h("button", {
                class: "btn btn-sm btn-primary",
                type: "button",
                onclick: async () => {
                  try {
                    await FE.api(`/api/songs/${encodeURIComponent(songId)}/lock-draft`, { method: "POST", body: { cand_id: c.id } });
                    AS.toast(`已鎖定 Round ${rno} 第 ${items.length - idx} 版 → 進入步驟 ⑤ 正式錄製！`, "ok");
                    reload("render");
                  } catch (err) { AS.fail(err); }
                },
              }, "🚀 鎖定這版 → 進 ⑤ 正式錄製"),
              pinTimestamp
            ));

            if (isLatest) {
              return h("div", { class: "as-mb" }, [
                h("div", { class: "as-row as-mb" }, [
                  h("strong", {}, `🔥 最新一輪：Round ${rno}（${items.length} 版）`),
                  note ? h("span", { class: "badge" }, note) : null,
                ]),
                buildAbBar(items, audioEls, `R${rno}`),
                ...cards,
              ]);
            }
            return h("details", { class: "as-issue info as-mb" }, [
              h("summary", { style: "cursor:pointer;font-weight:600" }, `Round ${rno}（${items.length} 版）` + (note ? ` ｜ ${note}` : "")),
              h("div", { class: "as-mt" }, cards),
            ]);
          })
        : [h("div", { class: "muted" }, "還沒有試聽稿。點上方「⚡ 產出 Round 1 試聽稿」先花十幾秒用耳朵確認方向！")];

      // ── 30 張分組可多選「說人話微調卡」＋ 一鍵「修改並出下一輪試聽」 ──
      const selPresets = new Set();
      const selCustom = new Map();
      let activeFbGroup = (feedbackGroups[0] && feedbackGroups[0].group) || "";
      const fbGroupBar = h("div", { class: "as-chips" });
      const fbCardsHost = h("div", { class: "as-chips" });
      const aiCardsHost = h("div", { class: "as-chips" });
      const selSummaryHost = h("div", { class: "as-row small muted as-mt" });

      function paintSelSummary() {
        const total = selPresets.size + selCustom.size;
        if (!total) {
          selSummaryHost.replaceChildren(h("span", {}, "點選上方卡片可多選疊加（例如「⚡ 再快一點」＋「🎶 副歌加厚大合唱」），按右下角直接改完生下一輪試聽！"));
          return;
        }
        selSummaryHost.replaceChildren(
          h("span", { class: "badge b-ok" }, `已選 ${total} 張微調卡`),
          h("button", { class: "btn btn-sm btn-ghost", type: "button", onclick: () => { selPresets.clear(); selCustom.clear(); paintFbCards(); paintSelSummary(); } }, "清空已選")
        );
      }

      function paintFbCards() {
        fbGroupBar.replaceChildren(...feedbackGroups.map((g) => h("button", {
          type: "button", class: "as-chip" + (g.group === activeFbGroup ? " active" : ""),
          onclick: () => { activeFbGroup = g.group; paintFbCards(); },
        }, g.group)));
        const curGrp = feedbackGroups.find((g) => g.group === activeFbGroup) || feedbackGroups[0];
        fbCardsHost.replaceChildren(...((curGrp && curGrp.cards) || []).map((card) => {
          const on = selPresets.has(card.id);
          return h("button", {
            type: "button", class: "as-chip" + (on ? " active" : ""), title: card.instruction,
            onclick: () => { if (on) selPresets.delete(card.id); else selPresets.add(card.id); paintFbCards(); paintSelSummary(); },
          }, (on ? "✓ " : "") + card.label);
        }));
      }
      paintFbCards();
      paintSelSummary();

      const genAiCardsBtn = h("button", {
        class: "btn btn-sm", type: "button",
        onclick: async () => {
          genAiCardsBtn.disabled = true; genAiCardsBtn.textContent = "生成中…";
          try {
            const res = await FE.api(`/api/songs/${encodeURIComponent(songId)}/feedback-cards`, { method: "POST", body: {} });
            aiCardsHost.replaceChildren(...(res.cards || []).map((c) => {
              const lbl = c.label || "客製建議";
              const btn = h("button", {
                type: "button", class: "as-chip", title: c.instruction || "",
                onclick: () => {
                  if (selCustom.has(lbl)) { selCustom.delete(lbl); btn.classList.remove("active"); btn.textContent = lbl; }
                  else { selCustom.set(lbl, c.instruction || lbl); btn.classList.add("active"); btn.textContent = "✓ " + lbl; }
                  paintSelSummary();
                },
              }, lbl);
              return btn;
            }));
          } catch (err) { AS.fail(err); }
          finally { genAiCardsBtn.disabled = false; genAiCardsBtn.textContent = "✨ 針對這首歌生 5 張客製卡"; }
        },
      }, "✨ 針對這首歌生 5 張客製卡");

      const runRevise = async (andDraft) => {
        const presetsArr = Array.from(selPresets);
        const customArr = Array.from(selCustom.values());
        const txt = fbInput.value.trim();
        if (!presetsArr.length && !customArr.length && !txt) {
          AS.toast("請至少點選一張微調卡片或輸入一句修改意見", "warn");
          return;
        }
        const labels = [];
        feedbackGroups.forEach((g) => (g.cards || []).forEach((c) => { if (selPresets.has(c.id)) labels.push(c.label); }));
        selCustom.forEach((_v, k) => labels.push(k));
        if (txt) labels.push(txt.slice(0, 20));
        try {
          const job = await FE.api(`/api/songs/${encodeURIComponent(songId)}/revise`, {
            method: "POST",
            body: {
              presets: presetsArr,
              custom_instructions: customArr,
              feedback: txt,
              display_title: labels.slice(0, 3).join(" ＋ ") + (labels.length > 3 ? ` 等 ${labels.length} 項` : ""),
              and_draft: !!andDraft,
              draft_count: Number(draftCntSel.value) || 2,
            },
          });
          await AS.watchJob(job, () => reload("draft"));
        } catch (err) { AS.fail(err); }
      };

      const fbHist = (songData.feedback_history || []).slice(-5).reverse();

      return h("div", {}, [
        FE.section(`④ 試聽打磨迴圈（目前 Round ${curRound}）`, { color: "accent", sub: "ACE-Step 快速輪換試聽 → 點微調卡 → 一鍵生下一輪；挑中滿意方向再推進步驟 ⑤" }, [
          h("div", { class: "as-row" }, [
            draftCntSel,
            h("button", {
              class: "btn btn-primary", type: "button",
              onclick: async () => {
                try {
                  const job = await FE.api(`/api/songs/${encodeURIComponent(songId)}/render`, {
                    method: "POST",
                    body: { draft: true, count: Number(draftCntSel.value) || 2 },
                  });
                  await AS.watchJob(job, () => reload("draft"));
                } catch (err) { AS.fail(err); }
              },
            }, `⚡ 產出 Round ${nextRound} 試聽稿`),
            h("span", { class: "as-grow" }),
            Number(songData.trashed_candidates_count || 0) > 0
              ? h("button", { class: "btn btn-sm btn-ghost", type: "button", onclick: () => openCandidateTrashModal("draft") }, `♻️ 候選回收桶（${songData.trashed_candidates_count}）`)
              : null,
            h("button", {
              class: "btn btn-sm", type: "button",
              onclick: async () => {
                try { await FE.api("/api/comfy/free", { method: "POST", body: {} }); AS.toast("已釋放 ComfyUI 顯存", "ok"); }
                catch (err) { AS.fail(err); }
              },
            }, "🧹 釋放 ComfyUI 顯存"),
            h("button", { class: "btn btn-sm", type: "button", onclick: () => showStep("render") }, "跳過試聽，直接去 ⑤ 正式錄製 →"),
          ]),
        ]),

        FE.section(`試聽稿（共 ${drafts.length} 版 · ${roundNums.length} 輪）`, { color: "ok" }, roundNodes),

        FE.section("說人話微調（不滿意？點多張卡一鍵出下一輪試聽）", { color: "warn", sub: "自動同步樂理、段落、Style Prompt 與歌詞" }, [
          h("div", { class: "as-row as-mb" }, [h("strong", { class: "small" }, "面向分類："), fbGroupBar, h("span", { class: "as-grow" }), genAiCardsBtn]),
          fbCardsHost,
          aiCardsHost,
          selSummaryHost,
          h("div", { class: "as-row as-mt" }, [
            fbInput,
            h("button", { class: "btn", type: "button", onclick: () => runRevise(false) }, "僅修改詞曲"),
            h("button", { class: "btn btn-primary", type: "button", onclick: () => runRevise(true) }, `⚡ 修改並出 Round ${nextRound} 試聽`),
          ]),
          fbHist.length
            ? h("div", { class: "as-mt" }, [
                h("div", { class: "small muted", style: "font-weight:600;margin-bottom:6px" }, "最近修改紀錄："),
                ...fbHist.map((x) => {
                  const title = x.title || (String(x.feedback || "").slice(0, 42) + (String(x.feedback || "").length > 42 ? "…" : ""));
                  const atShort = x.at ? String(x.at).slice(11, 16) : "";
                  return h("div", { class: "as-issue info" }, [
                    h("div", { class: "as-row" }, [h("strong", { class: "as-grow" }, title), atShort ? h("span", { class: "small muted" }, atShort) : null]),
                    h("div", { class: "small", style: "margin-top:3px" }, x.change_summary || ""),
                  ]);
                }),
              ])
            : null,
        ]),
      ]);
    }

    // ── 步驟 ⑤：正式錄製與交付（鎖定參考試聽稿 → 高品質正式渲染 → 真盲選定稿 → 一鍵匯出） ──
    function renderMasterPane() {
      const allCands = songData.candidates || [];
      const masters = allCands.filter((c) => !c.is_draft);
      const lockedDraft = allCands.find((c) => c.id === meta.locked_draft_id) || null;
      const audioEls = {};

      const engSel = h("select", { style: "max-width:220px" }, [
        h("option", { value: "yue2", selected: meta.engine !== "acestep" }, "YuE2（完整高品質詞曲）"),
        h("option", { value: "acestep", selected: meta.engine === "acestep" }, "ACE-Step 1.5（完整 30 步正式版）"),
      ]);
      const cntSel = h("select", { style: "max-width:120px" }, [1, 2, 3].map((n) =>
        h("option", { value: String(n), selected: n === Number((cfgData.defaults && cfgData.defaults.candidate_count) || 2) }, `一次 ${n} 版`)
      ));
      const abcModeSel = h("select", { style: "max-width:220px" }, [
        h("option", { value: "auto", selected: true }, "YuE2 自己規劃 ABC（推薦）"),
        h("option", { value: "custom" }, "套用步驟 ③ 的 ABC 樂譜"),
        h("option", { value: "off" }, "關閉 ABC 規劃"),
      ]);

      const lockedBox = lockedDraft
        ? FE.section("🎯 已鎖定的試聽參考稿（從步驟 ④ 推進）", { color: "ok", sub: `Round ${lockedDraft.round || 1} · ${lockedDraft.bpm} BPM · ${lockedDraft.key}` }, [
            (window.ASWaveform && typeof window.ASWaveform.create === "function"
              ? window.ASWaveform.create(`/api/songs/${encodeURIComponent(songId)}/candidates/${encodeURIComponent(lockedDraft.id)}/audio`).root
              : h("audio", { controls: true, preload: "metadata", style: "width:100%;margin-bottom:8px", src: `/api/songs/${encodeURIComponent(songId)}/candidates/${encodeURIComponent(lockedDraft.id)}/audio` })),
            h("div", { class: "as-row" }, [
              h("button", {
                class: "btn btn-primary", type: "button",
                onclick: async () => {
                  try {
                    const job = await FE.api(`/api/songs/${encodeURIComponent(songId)}/render`, {
                      method: "POST",
                      body: { ref_cand_id: lockedDraft.id, count: Number(cntSel.value) || 1 },
                    });
                    await AS.watchJob(job, () => reload("render"));
                  } catch (err) { AS.fail(err); }
                },
              }, "🎯 繼承這版試聽旋律 → 送 YuE2 正式渲染（經 SheetSage2）"),
              h("span", { class: "as-grow" }),
              h("button", {
                class: "btn btn-sm btn-ghost", type: "button",
                onclick: async () => {
                  try {
                    await FE.api(`/api/songs/${encodeURIComponent(songId)}/lock-draft`, { method: "POST", body: { cand_id: "" } });
                    reload("render");
                  } catch (err) { AS.fail(err); }
                },
              }, "解除鎖定"),
            ]),
          ])
        : null;

      const newestMasterId = masters[0] ? masters[0].id : "";
      const prunableCount = allCands.filter((c) => c.id !== meta.adopted_candidate && c.id !== newestMasterId && c.id !== meta.locked_draft_id && Number(c.rating || 0) === 0).length;
      const onlyDraftExport = !meta.adopted_candidate && !masters.length;
      const exportTargetLbl = meta.adopted_candidate ? "定稿" : (masters.length ? "最新正式版" : "試聽草稿（非母帶）");
      const draftQuery = onlyDraftExport ? "&allow_draft=true" : "";

      const masterToolbar = allCands.length
        ? h("div", { class: "as-row as-mb" }, [
            h("a", { class: "btn btn-sm " + (onlyDraftExport ? "" : "btn-primary"), href: `/api/songs/${encodeURIComponent(songId)}/export?format=mp3${draftQuery}`, download: "" }, `📦 匯出${exportTargetLbl}（320k MP3＋快照歌詞）`),
            h("a", { class: "btn btn-sm", href: `/api/songs/${encodeURIComponent(songId)}/export?format=flac${draftQuery}`, download: "" }, `📦 匯出${exportTargetLbl}（無損 FLAC＋快照歌詞）`),
            h("span", { class: "as-grow" }),
            prunableCount > 0
              ? h("button", {
                  class: "btn btn-sm btn-ghost", type: "button",
                  onclick: async () => {
                    if (!confirm(`將 ${prunableCount} 個「較舊、未評分且非定稿」的候選移至 .studio/trash/ 回收桶（保留 7 天）？`)) return;
                    try {
                      const res = await FE.api(`/api/songs/${encodeURIComponent(songId)}/candidates/prune`, { method: "POST" });
                      AS.toast(`已將 ${res.removed || 0} 個舊候選移至回收桶`, "ok");
                      reload("render");
                    } catch (err) { AS.fail(err); }
                  },
                }, `🧹 清理舊版進回收桶（${prunableCount}）`)
              : null,
            Number(songData.trashed_candidates_count || 0) > 0
              ? h("button", { class: "btn btn-sm btn-ghost", type: "button", onclick: () => openCandidateTrashModal("render") }, `♻️ 候選回收桶（${songData.trashed_candidates_count}）`)
              : null,
          ])
        : (Number(songData.trashed_candidates_count || 0) > 0
            ? h("div", { class: "as-row as-mb" }, [
                h("button", { class: "btn btn-sm btn-ghost", type: "button", onclick: () => openCandidateTrashModal("render") }, `♻️ 候選回收桶（${songData.trashed_candidates_count}）`),
              ])
            : null);

      const masterCards = masters.length
        ? masters.map((c, idx) => {
            const isAdopted = meta.adopted_candidate === c.id;
            return buildCandCard(
              c,
              `正式母帶 #${masters.length - idx}`,
              audioEls,
              "render",
              h("button", {
                class: "btn btn-sm " + (isAdopted ? "" : "btn-primary"),
                type: "button",
                onclick: async () => {
                  if (meta.adopted_candidate && !confirm("目前已有採用中的定稿，確定要覆寫定稿嗎？（舊定稿會自動備份於 .studio/backup/）")) return;
                  try {
                    await FE.api(`/api/songs/${encodeURIComponent(songId)}/candidates/${encodeURIComponent(c.id)}/adopt`, { method: "POST" });
                    AS.toast("已採用定稿並複製到 final/master", "ok");
                    reload("render");
                  } catch (err) { AS.fail(err); }
                },
              }, isAdopted ? "重新覆寫定稿" : "★ 採用為定稿")
            );
          })
        : [h("div", { class: "muted" }, "還沒有正式母帶。可用上方「🎯 繼承試聽旋律」或「🎵 獨立正式渲染」產出最終成品！")];

      return h("div", {}, [
        lockedBox,
        FE.section("⑤ 獨立正式渲染（依最新詞曲與規格自由發揮）", { color: "accent", sub: "若想回頭大幅調整方向，隨時可點左側「④ 試聽打磨」繼續下一輪" }, [
          h("div", { class: "as-row" }, [
            engSel, cntSel, abcModeSel,
            h("span", { class: "as-grow" }),
            Number(songData.trashed_candidates_count || 0) > 0
              ? h("button", { class: "btn btn-sm btn-ghost", type: "button", onclick: () => openCandidateTrashModal("draft") }, `♻️ 候選回收桶（${songData.trashed_candidates_count}）`)
              : null,
            h("button", {
              class: "btn btn-sm", type: "button",
              onclick: async () => {
                try { await FE.api("/api/comfy/free", { method: "POST", body: {} }); AS.toast("已釋放 ComfyUI 顯存", "ok"); }
                catch (err) { AS.fail(err); }
              },
            }, "🧹 釋放 ComfyUI 顯存"),
            h("button", {
              class: "btn btn-primary", type: "button",
              onclick: async () => {
                try {
                  const job = await FE.api(`/api/songs/${encodeURIComponent(songId)}/render`, {
                    method: "POST",
                    body: { engine: engSel.value, count: Number(cntSel.value), abc_mode: abcModeSel.value },
                  });
                  await AS.watchJob(job, () => reload("render"));
                } catch (err) { AS.fail(err); }
              },
            }, "🎵 開始正式渲染"),
          ]),
        ]),
        FE.section(`正式母帶與定稿匯出（共 ${masters.length} 版）`, { color: "ok" }, [
          masterToolbar,
          buildAbBar(masters, audioEls, "母帶"),
          ...masterCards,
        ]),
        buildCoverStudioSection(),
      ]);
    }

    // ── MOSS-Image 專輯封面工坊（整合於步驟 ⑤ 交付頁） ──
    function buildCoverStudioSection() {
      const covers = songData.covers || [];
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
                        if (!confirm("確定將這張候選封面移至回收桶？")) return;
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
        h("div", { class: "as-row as-mb" }, [extraNoteIn, genPromptBtn, renderCoverBtn]),
        h("details", { open: !covers.length }, [
          h("summary", { class: "small muted", style: "cursor:pointer" }, "展開／手動微調 MOSS 版面 JSON 提示詞"),
          h("div", { class: "as-mt" }, [coverPromptArea]),
        ]),
        gallery,
      ]);
    }

    const paneHost = h("div", {});
    const stepBtns = [];

    function showStep(stepKey) {
      if (isDirty && stepKey !== curStep) {
        if (!confirm("目前有尚未儲存的編輯內容，切換步驟將會遺失未儲存修改。確定要切換嗎？")) return;
        setDirty(false);
      }
      curStep = stepKey;
      stepBtns.forEach(([k, btn]) => btn.classList.toggle("active", k === curStep));
      const stepInfo = STEPS.find(([k]) => k === curStep);
      if (FE && typeof FE.crumbs === "function") {
        FE.crumbs([
          { label: "歌曲作品櫃", href: "#/" },
          { label: meta.title || songId, href: "#/song/" + encodeURIComponent(songId) },
          stepInfo ? { label: `${stepInfo[1]}. ${stepInfo[2]}` } : null,
        ].filter(Boolean));
      }
      if (curStep === "brief") paneHost.replaceChildren(renderBriefPane());
      else if (curStep === "plan") paneHost.replaceChildren(renderPlanPane());
      else if (curStep === "lyrics") paneHost.replaceChildren(renderLyricsPane());
      else if (curStep === "draft") paneHost.replaceChildren(renderDraftPane());
      else paneHost.replaceChildren(renderMasterPane());
    }

    const stepper = h("div", { class: "as-stepper" }, STEPS.map(([k, num, lbl]) => {
      const btn = h("button", { class: "as-step-btn", type: "button", onclick: () => showStep(k) }, [
        h("span", { class: "as-step-num" }, num),
        h("span", {}, lbl),
      ]);
      stepBtns.push([k, btn]);
      return btn;
    }));

    view.replaceChildren(
      h("div", { class: "as-wrap" }, [
        h("div", { class: "as-header" }, [
          h("div", { class: "as-row" }, [
            h("a", { class: "btn btn-sm btn-ghost", href: "#/" }, "← 作品櫃"),
            h("h1", {}, meta.title || songId),
            h("span", { class: "badge " + (meta.adopted_candidate ? "b-ok" : "") }, AS.STAGE_LABEL[meta.stage] || meta.stage || ""),
          ]),
          h("button", {
            class: "btn btn-sm btn-primary",
            type: "button",
            onclick: () => AS.openCreateModal && AS.openCreateModal(),
          }, "＋ 開一首新歌"),
        ]),
        stepper,
        paneHost,
      ])
    );

    showStep(curStep);
  };
})();
