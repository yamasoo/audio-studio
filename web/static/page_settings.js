// 對標 Novel Studio 的分頁設定頁：一般與作品庫 / 雲端與 AI 連線 / 本機引擎 Basalt / ComfyUI 渲染後端 / 創作與防雷預設
(function () {
  "use strict";

  const { h } = FE;
  const AS = (window.AS = window.AS || {});

  const TABS = [
    ["general", "一般與作品庫"],
    ["ai", "雲端與 AI 連線"],
    ["basalt", "本機引擎（Basalt）"],
    ["comfy", "渲染後端（ComfyUI）"],
    ["defaults", "創作與防雷預設"],
  ];

  AS.renderSettings = async function (view) {
    view.replaceChildren(h("div", { class: "as-wrap" }, h("div", { class: "muted" }, "載入設定…")));

    let r, bst;
    try {
      [r, bst] = await Promise.all([
        FE.api("/api/config"),
        FE.api("/api/basalt/status").catch(() => ({})),
      ]);
    } catch (err) {
      AS.renderLoadError(view, err, () => AS.renderSettings(view));
      return;
    }

    const c = r.config;
    const keys = r.key_status || {};
    const stageLabels = r.stage_labels || [];
    let curTab = FE.store.get("settings.tab", "general");
    if (!TABS.some(([id]) => id === curTab)) curTab = "general";

    // ── 一般與作品庫 ──
    const portIn = h("input", { type: "number", value: String(c.port || 8030), min: "1024", max: "65535" });
    const libIn = h("input", { type: "text", value: c.library || "" });

    // ── AI 連線與分階段指派 ──
    const defProvSel = h("select", {}, (c.providers || []).map((p) =>
      h("option", { value: p.id, selected: p.id === c.default_provider }, p.name || p.id)
    ));
    const stageSels = {};
    const stageGrid = h("div", { class: "as-grid3" }, stageLabels.map(([k, lbl]) => {
      const sel = h("select", {}, [
        h("option", { value: "" }, "跟隨預設執行者"),
        ...(c.providers || []).map((p) =>
          h("option", { value: p.id, selected: (c.stage_providers || {})[k] === p.id }, p.name || p.id)
        ),
      ]);
      stageSels[k] = sel;
      return h("label", { class: "f" }, [h("span", {}, lbl), sel]);
    }));

    const provCards = (c.providers || []).map((p) => {
      const urlIn = h("input", { type: "text", value: p.base_url || "" });
      const modelIn = h("input", { type: "text", value: p.model || "" });
      const tempIn = h("input", { type: "number", step: "0.05", value: String(p.temperature ?? 0.8) });
      const testOut = h("span", { class: "small muted" }, "");
      p._ui = { urlIn, modelIn, tempIn };

      const ks = keys[p.id];
      const keyBadge = p.key_env
        ? h("span", { class: "badge " + (ks && ks.ok ? "b-ok" : "b-warn") },
            ks && ks.ok ? `✓ 已就緒 (${ks.source})` : `✗ 缺少 ${p.key_env}`)
        : h("span", { class: "badge b-ok" }, "本機免 Key");

      const keyBtn = p.key_env
        ? h("button", {
            class: "btn btn-sm",
            type: "button",
            onclick: () => {
              const kIn = h("input", { type: "password", placeholder: `輸入 ${p.key_env}（留空代表清除 AS 內的 Keyring 紀錄）` });
              FE.modal({
                title: `設定 ${p.name || p.id} API Key（存入系統 Keyring）`,
                body: h("div", {}, [
                  h("p", { class: "small muted" }, "Audio Studio 會依序讀取白名單環境變數與本程式在 Windows 認證管理員（Keyring / audio-studio）儲存的金鑰；這裡可另行儲存或覆寫。"),
                  h("label", { class: "f" }, [h("span", {}, p.key_env), kIn]),
                ]),
                foot: (close) => [
                  h("button", { class: "btn", type: "button", onclick: () => close() }, "取消"),
                  h("button", {
                    class: "btn btn-primary",
                    type: "button",
                    onclick: async () => {
                      try {
                        await FE.api("/api/keys", { method: "POST", body: { provider_id: p.id, key: kIn.value } });
                        close();
                        AS.toast("Keyring 金鑰已更新", "ok");
                        AS.renderSettings(view);
                      } catch (err) { AS.fail(err); }
                    },
                  }, "存入 Keyring"),
                ],
              });
            },
          }, "🔑 設定 Key")
        : null;

      return h("div", { class: "as-card as-mb" }, [
        h("div", { class: "as-row" }, [
          h("strong", {}, p.name || p.id),
          h("code", { class: "small" }, p.id),
          keyBadge,
          h("span", { class: "as-grow" }),
          keyBtn,
          h("button", {
            class: "btn btn-sm",
            type: "button",
            onclick: async () => {
              testOut.textContent = "測試中…";
              try {
                const tr = await FE.api("/api/providers/test", { method: "POST", body: { provider_id: p.id } });
                testOut.textContent = "✓ 連線成功：" + (tr.reply || "OK");
              } catch (err) {
                testOut.textContent = "✗ " + (err.detail || err.message || err);
              }
            },
          }, "測試連線"),
        ]),
        h("div", { class: "as-grid3" }, [
          h("label", { class: "f" }, [h("span", {}, "端點 URL"), urlIn]),
          h("label", { class: "f" }, [h("span", {}, "模型名稱"), modelIn]),
          h("label", { class: "f" }, [h("span", {}, "Temperature"), tempIn]),
        ]),
        testOut,
      ]);
    });

    // ── 本機 Basalt 引擎 ──
    const bCfg = c.basalt || {};
    const lockedTip = "基於安全限制，此欄位不可透過網頁修改，請直接編輯本機 config.json";
    const bBinIn = h("input", { type: "text", value: bCfg.bin || "", readOnly: true, disabled: true, title: lockedTip });
    const bPortIn = h("input", { type: "number", value: String(bCfg.port || 8080), readOnly: true, disabled: true, title: lockedTip });
    const bArgsIn = h("input", { type: "text", value: bCfg.args || "", readOnly: true, disabled: true, title: lockedTip });
    const bIdleIn = h("input", { type: "number", min: "0", max: "120", value: String(bCfg.idle_unload_minutes ?? 10) });
    const bFreeComfyBox = h("input", { type: "checkbox", checked: bCfg.auto_free_comfy_on_start !== false });
    const bStopOnRenderBox = h("input", { type: "checkbox", checked: bCfg.auto_stop_on_comfy_render !== false });
    const basaltStatusBox = h("div", { class: "as-row as-mb" });

    function paintBasalt(st) {
      basaltStatusBox.replaceChildren(
        h("span", { class: "badge " + (st.alive ? "b-ok" : "") }, st.alive ? "● 執行中" : "○ 未啟動"),
        h("span", { class: "small" }, st.alive ? `模型：${st.model_name || st.base_url}` : `端點：${st.base_url || "http://127.0.0.1:8080/v1"}`),
        st.external ? h("span", { class: "badge b-warn" }, "外部啟動（非 AS 開啟）") : null
      );
      if (AS.refreshBasalt) AS.refreshBasalt();
    }
    paintBasalt(bst);

    const basaltProvs = (c.providers || []).filter((p) => p.basalt_model_path);
    const basaltCards = basaltProvs.map((p) => {
      const mIn = h("input", { type: "text", value: p.basalt_model_path || "" });
      p._uiBasalt = mIn;
      return h("div", { class: "as-card as-mb" }, [
        h("div", { class: "as-row" }, [
          h("strong", {}, p.name || p.id),
          h("span", { class: "as-grow" }),
          h("button", {
            class: "btn btn-sm btn-primary",
            type: "button",
            onclick: async () => {
              AS.toast("正在啟動 " + (p.model || p.id) + "…", "info");
              try {
                const st = await FE.api("/api/basalt/start", { method: "POST", body: { provider_id: p.id } });
                paintBasalt(st);
                AS.toast("Basalt 已啟動：" + (st.model_name || p.id), "ok");
              } catch (err) { AS.fail(err); }
            },
          }, "▶ 切換並啟動這顆模型"),
        ]),
        h("label", { class: "f" }, [h("span", {}, ".basalt 模型路徑"), mIn]),
      ]);
    });

    // ── ComfyUI 渲染後端 ──
    const cmf = c.comfy || {};
    const y2 = cmf.yue2 || {};
    const ace = cmf.acestep || {};
    const moss = cmf.moss || {};
    const dlUnetId = "as-moss-unets";
    const dlClipId = "as-moss-clips";
    const dlVaeId = "as-moss-vaes";
    const dlLoraId = "as-moss-loras";
    const dlSamplerId = "as-moss-samplers";
    const dlSchedId = "as-moss-schedulers";
    const dlUnet = h("datalist", { id: dlUnetId });
    const dlClip = h("datalist", { id: dlClipId });
    const dlVae = h("datalist", { id: dlVaeId });
    const dlLora = h("datalist", { id: dlLoraId });
    const dlSampler = h("datalist", { id: dlSamplerId });
    const dlSched = h("datalist", { id: dlSchedId });

    function fillDatalist(dl, items) {
      dl.replaceChildren(...(items || []).map((v) => h("option", { value: v })));
    }
    fillDatalist(dlSampler, ["euler", "er_sde", "dpmpp_2m", "uni_pc"]);
    fillDatalist(dlSched, ["simple", "sgm_uniform", "normal", "beta"]);

    const mossUnetIn = h("input", { type: "text", list: dlUnetId, value: moss.unet_name || "", placeholder: "點上方「讀取清單」挑選 UNET 模型…" });
    const mossClipIn = h("input", { type: "text", list: dlClipId, value: moss.clip_name || "", placeholder: "點上方「讀取清單」挑選 Qwen3.5 9B CLIP…" });
    const mossVaeIn = h("input", { type: "text", list: dlVaeId, value: moss.vae_name || "", placeholder: "點上方「讀取清單」挑選 Flux2 VAE…" });
    const mossStepsIn = h("input", { type: "number", value: String(moss.steps || 6), min: "1", max: "60" });
    const mossCfgIn = h("input", { type: "number", step: "0.1", value: String(moss.cfg || 1.5), min: "1.0", max: "10.0" });
    const mossSamplerIn = h("input", { type: "text", list: dlSamplerId, value: moss.sampler || "euler" });
    const mossSchedIn = h("input", { type: "text", list: dlSchedId, value: moss.scheduler || "simple" });
    const mossOut = h("div", { class: "small muted as-mt" }, "");

    // 多組 LoRA 管理（完全對齊 Novel Studio MOSS-ALT 的 loras 結構）
    const mossLoras = (Array.isArray(moss.loras) ? moss.loras : []).map((x) => ({
      name: String((x && x.name) || ""),
      strength: Number((x && x.strength) != null ? x.strength : 1.0),
      on: x && x.on !== undefined ? !!x.on : true,
      trigger: String((x && x.trigger) || ""),
    }));
    const loraRowsHost = h("div", { class: "as-mt" });

    function paintMossLoras() {
      if (!mossLoras.length) {
        loraRowsHost.replaceChildren(h("div", { class: "small muted" }, "目前未掛載任何 LoRA（可點「＋ 新增 LoRA」掛載 4-step 加速或畫風 LoRA）。"));
        return;
      }
      loraRowsHost.replaceChildren(
        ...mossLoras.map((lo, idx) => {
          const onBox = h("input", { type: "checkbox", checked: !!lo.on, title: "啟用／停用此 LoRA", "aria-label": "啟用此 LoRA", onchange: () => { lo.on = onBox.checked; } });
          const nameIn = h("input", { type: "text", list: dlLoraId, class: "as-grow", value: lo.name, placeholder: "選擇或輸入 LoRA 檔名（例：moss_image_sft_4step_v2.0.safetensors）", oninput: () => { lo.name = nameIn.value.trim(); } });
          const strIn = h("input", { type: "number", step: "0.05", min: "-2", max: "2", value: String(lo.strength), style: "width:82px", title: "強度（strength）", oninput: () => { lo.strength = Number(strIn.value) || 1.0; } });
          const trigIn = h("input", { type: "text", value: lo.trigger, placeholder: "觸發詞（選填）", style: "max-width:190px", oninput: () => { lo.trigger = trigIn.value; } });
          const delBtn = h("button", {
            class: "btn btn-sm btn-ghost", type: "button", "aria-label": "移除此 LoRA",
            onclick: () => { mossLoras.splice(idx, 1); paintMossLoras(); },
          }, "×");
          return h("div", { class: "as-row as-mb" }, [onBox, nameIn, strIn, trigIn, delBtn]);
        })
      );
    }
    paintMossLoras();
    const cmfUrlIn = h("input", { type: "text", value: cmf.url || "http://127.0.0.1:8188" });
    const cmfEngSel = h("select", {}, [
      h("option", { value: "yue2", selected: cmf.default_engine !== "acestep" }, "YuE2（預設）"),
      h("option", { value: "acestep", selected: cmf.default_engine === "acestep" }, "ACE-Step 1.5"),
    ]);
    const cmfAutoBox = h("input", { type: "checkbox", checked: cmf.auto_start !== false });
    const cmfDirIn = h("input", { type: "text", value: cmf.dir || "", readOnly: true, disabled: true, title: lockedTip });
    const cmfPyIn = h("input", { type: "text", value: cmf.python || "", readOnly: true, disabled: true, title: lockedTip });
    const cmfArgsIn = h("input", { type: "text", value: cmf.launch_args || "", readOnly: true, disabled: true, title: lockedTip });
    const cmfOut = h("div", { class: "small muted as-mt" }, "");

    const dlY2Ckpt = h("datalist", { id: "as-y2-ckpt-list" });
    const dlAceUnet = h("datalist", { id: "as-ace-unet-list" });
    const audioDetectOut = h("div", { class: "small muted" }, "");
    const y2CkptIn = h("input", { type: "text", list: "as-y2-ckpt-list", value: y2.ckpt_name || "", placeholder: "點上方偵測可下拉選擇" });
    const y2StepsIn = h("input", { type: "number", value: String(y2.steps || 32) });
    const y2DurIn = h("input", { type: "number", value: String(y2.max_duration || 240) });
    const y2AbcBox = h("input", { type: "checkbox", checked: y2.abc_planning !== false });

    const aceUnetIn = h("input", { type: "text", list: "as-ace-unet-list", value: ace.unet_name || "", placeholder: "點上方偵測可下拉選擇" });
    const aceStepsIn = h("input", { type: "number", value: String(ace.steps || 30) });
    const aceDurIn = h("input", { type: "number", value: String(ace.duration || 180) });

    // ── 創作與防雷預設 ──
    const defs = c.defaults || {};
    const candCntIn = h("input", { type: "number", min: "1", max: "4", value: String(defs.candidate_count || 2) });
    const maxSylIn = h("input", { type: "number", min: "8", max: "32", value: String(defs.max_syllables_per_line || 18) });
    const defLangSel = h("select", {}, AS.LANG_OPTIONS.map(([v, l]) =>
      h("option", { value: v, selected: (defs.default_song_lang || "zh-TW") === v }, l)
    ));
    const autoAuditBox = h("input", { type: "checkbox", checked: defs.auto_audit !== false });

    // ── 組裝五個分頁 ──
    const panes = {
      general: h("div", {}, [
        FE.section("服務", { color: "ok", sub: location.origin }, [
          h("label", { class: "f", style: "max-width:180px" }, [h("span", {}, "預設連接埠（重啟後生效）"), portIn]),
        ]),
        FE.section("歌曲作品庫", { color: "accent", sub: c.library || "" }, [
          h("label", { class: "f" }, [h("span", {}, "作品庫資料夾（每首歌是一個獨立子資料夾）"), libIn]),
          h("div", { class: "small muted" }, r.library_exists ? "✓ 資料夾存在" : "✗ 儲存時將自動建立"),
        ]),
      ]),
      ai: h("div", {}, [
        FE.section("預設 AI 執行者", { color: "accent" }, [
          h("label", { class: "f", style: "max-width:360px" }, [h("span", {}, "全站預設模型"), defProvSel]),
        ]),
        FE.section("分階段模型指派（進階）", { color: "ok", sub: "例如：企劃用 Basalt Qwen4、體檢改用 DeepSeek" }, [stageGrid]),
        FE.section("供應商清單與連線測試", { color: "accent" }, provCards),
      ]),
      basalt: h("div", {}, [
        FE.section("Basalt 本機伺服器狀態", { color: "ok" }, [
          basaltStatusBox,
          h("div", { class: "as-row" }, [
            h("button", {
              class: "btn btn-sm",
              type: "button",
              onclick: async () => {
                try {
                  const st = await FE.api("/api/basalt/status");
                  paintBasalt(st);
                } catch (err) { AS.fail(err); }
              },
            }, "重新偵測"),
            h("button", {
              class: "btn btn-sm",
              type: "button",
              onclick: async () => {
                try {
                  const st = await FE.api("/api/basalt/stop", { method: "POST" });
                  paintBasalt(st);
                  AS.toast(st.alive ? "連接埠上的程序是外部開的，請手動關閉" : "已停止 Basalt 並釋放 VRAM", st.alive ? "warn" : "ok");
                } catch (err) { AS.fail(err); }
              },
            }, "⏹ 停止 AS 開啟的 Basalt（釋放 VRAM）"),
          ]),
          h("div", { class: "as-grid3 as-mt" }, [
            h("label", { class: "f" }, [h("span", {}, "basalt.exe 路徑（唯讀）"), bBinIn]),
            h("label", { class: "f" }, [h("span", {}, "連接埠（唯讀）"), bPortIn]),
            h("label", { class: "f" }, [h("span", {}, "啟動參數（唯讀）"), bArgsIn]),
          ]),
          h("div", { class: "small muted" }, "🔒 基於本機安全限制，執行檔路徑、連接埠與啟動參數請直接編輯 config.json 修改。"),
          h("div", { class: "as-grid3 as-mt" }, [
            h("label", { class: "f" }, [h("span", {}, "閒置自動釋放 VRAM（分鐘，0=關閉）"), bIdleIn]),
            h("label", { class: "as-row small", style: "align-self:end;padding-bottom:8px" }, [bFreeComfyBox, "啟動 Basalt 前自動卸載 ComfyUI 模型"]),
            h("label", { class: "as-row small", style: "align-self:end;padding-bottom:8px" }, [bStopOnRenderBox, "ComfyUI 渲染前自動停止 Basalt"]),
          ]),
        ]),
        FE.section("一鍵切換你的兩顆 Basalt 模型（實測哪顆寫歌更強）", { color: "accent" }, basaltCards),
      ]),
      comfy: h("div", {}, [
        FE.section("ComfyUI 連線與節點檢查", { color: "accent" }, [
          h("div", { class: "as-row" }, [
            h("label", { class: "f as-grow", style: "margin:0" }, [h("span", {}, "ComfyUI 網址"), cmfUrlIn]),
            h("label", { class: "f", style: "margin:0;min-width:180px" }, [h("span", {}, "預設音訊引擎"), cmfEngSel]),
            h("button", {
              class: "btn",
              type: "button",
              onclick: async () => {
                cmfOut.textContent = "檢查中…";
                try {
                  const res = await FE.api("/api/comfy/check", { method: "POST", body: { url: cmfUrlIn.value.trim() } });
                  cmfOut.textContent =
                    `✓ 連線成功 (${res.device || "GPU"} ${res.vram_free_gb}/${res.vram_total_gb}G)｜` +
                    `YuE2: ${res.has_yue2 ? "✓" : "✗"}｜YuE2-ABC: ${res.has_yue2_abc ? "✓" : "✗"}｜ACE-Step 1.5: ${res.has_acestep ? "✓" : "✗"}`;
                } catch (err) {
                  cmfOut.textContent = "✗ " + (err.detail || err.message || err);
                }
              },
            }, "測試連線與節點"),
          ]),
          cmfOut,
          h("div", { class: "as-row as-mt" }, [
            h("label", { class: "as-row small" }, [cmfAutoBox, "渲染時若 ComfyUI 未啟動則自動開啟"]),
            h("span", { class: "as-grow" }),
            h("button", {
              class: "btn btn-sm btn-primary",
              type: "button",
              onclick: async () => {
                cmfOut.textContent = "正在啟動 ComfyUI（約 15–40 秒）…";
                try {
                  await FE.api("/api/comfy/start", { method: "POST" });
                  cmfOut.textContent = "✓ ComfyUI 已啟動並就緒！";
                } catch (err) { cmfOut.textContent = "✗ " + (err.detail || err.message || err); }
              },
            }, "▶ 手動啟動 ComfyUI"),
            h("button", {
              class: "btn btn-sm",
              type: "button",
              onclick: async () => {
                try {
                  await FE.api("/api/comfy/stop", { method: "POST" });
                  cmfOut.textContent = "已停止 Audio Studio 開啟的 ComfyUI";
                } catch (err) { AS.fail(err); }
              },
            }, "⏹ 停止 ComfyUI"),
          ]),
          h("div", { class: "as-grid3 as-mt" }, [
            h("label", { class: "f" }, [h("span", {}, "ComfyUI 目錄（唯讀）"), cmfDirIn]),
            h("label", { class: "f" }, [h("span", {}, "ComfyUI Python 路徑（唯讀）"), cmfPyIn]),
            h("label", { class: "f" }, [h("span", {}, "啟動參數（唯讀）"), cmfArgsIn]),
          ]),
          h("div", { class: "small muted" }, "🔒 基於本機安全限制，ComfyUI 目錄、Python 與啟動參數請直接編輯 config.json 修改。"),
        ]),
        FE.section("YuE2 與 ACE-Step 1.5 音訊引擎參數", { color: "ok", sub: "可先點「🔍 讀取 ComfyUI 音訊模型清單」從下拉選單挑選 Checkpoint 與 UNET" }, [
          dlY2Ckpt, dlAceUnet,
          h("div", { class: "as-row as-mb" }, [
            h("button", {
              class: "btn btn-sm btn-primary",
              type: "button",
              onclick: async () => {
                audioDetectOut.textContent = "正在從 ComfyUI 讀取 Checkpoint / UNET 清單…";
                try {
                  const res = await FE.api("/api/comfy/audio/detect", { method: "POST", body: { url: cmfUrlIn.value.trim() } });
                  const av = res.available || {};
                  fillDatalist(dlY2Ckpt, av.ckpts);
                  fillDatalist(dlAceUnet, av.unets);
                  if (!y2CkptIn.value.trim() && res.yue2_ckpt) y2CkptIn.value = res.yue2_ckpt;
                  if (!aceUnetIn.value.trim() && res.acestep_unet) aceUnetIn.value = res.acestep_unet;
                  audioDetectOut.textContent = `✓ 已載入音訊清單：Checkpoint ${(av.ckpts || []).length} 個、UNET ${(av.unets || []).length} 個（點下方輸入框即可下拉選擇）`;
                } catch (err) {
                  audioDetectOut.textContent = "✗ " + (err.detail || err.message || err);
                }
              },
            }, "🔍 讀取 ComfyUI 音訊模型清單"),
          ]),
          audioDetectOut,
          h("div", { class: "as-grid3 as-mt" }, [
            h("label", { class: "f" }, [h("span", {}, "YuE2 Checkpoint 檔名"), y2CkptIn]),
            h("label", { class: "f" }, [h("span", {}, "YuE2 Steps"), y2StepsIn]),
            h("label", { class: "f" }, [h("span", {}, "YuE2 最長秒數"), y2DurIn]),
          ]),
          h("label", { class: "as-row small as-mb" }, [y2AbcBox, "預設開啟 ABC 樂譜規劃（強烈建議開啟，旋律更有結構）"]),
          h("div", { class: "as-grid3" }, [
            h("label", { class: "f" }, [h("span", {}, "ACE-Step 1.5 UNET 檔名"), aceUnetIn]),
            h("label", { class: "f" }, [h("span", {}, "ACE-Step Steps"), aceStepsIn]),
            h("label", { class: "f" }, [h("span", {}, "ACE-Step 長度（秒）"), aceDurIn]),
          ]),
        ]),
        FE.section("MOSS-Image / MOSS-ALT 專輯封面模型與 LoRA（對齊 Novel Studio）", { color: "accent", sub: "先點「讀取 ComfyUI 清單」即可從下拉選單自由挑選 UNET、CLIP、VAE 與任意多個 LoRA" }, [
          dlUnet, dlClip, dlVae, dlLora, dlSampler, dlSched,
          h("div", { class: "as-row as-mb" }, [
            h("button", {
              class: "btn btn-sm btn-primary",
              type: "button",
              onclick: async () => {
                mossOut.textContent = "正在從 ComfyUI 讀取全部 UNET / CLIP / VAE / LoRA 清單…";
                try {
                  const res = await FE.api("/api/comfy/moss/detect", { method: "POST", body: { url: cmfUrlIn.value.trim() } });
                  const av = res.available || {};
                  fillDatalist(dlUnet, av.unets);
                  fillDatalist(dlClip, av.clips);
                  fillDatalist(dlVae, av.vaes);
                  fillDatalist(dlLora, av.loras);
                  fillDatalist(dlSampler, av.samplers);
                  fillDatalist(dlSched, av.schedulers);
                  if (!mossUnetIn.value.trim() && res.unet_name) mossUnetIn.value = res.unet_name;
                  if (!mossClipIn.value.trim() && res.clip_name) mossClipIn.value = res.clip_name;
                  if (!mossVaeIn.value.trim() && res.vae_name) mossVaeIn.value = res.vae_name;
                  mossOut.textContent = `✓ 已載入清單：UNET ${(av.unets || []).length} 個、CLIP ${(av.clips || []).length} 個、VAE ${(av.vaes || []).length} 個、LoRA ${(av.loras || []).length} 個（點輸入框即可下拉選擇）`;
                } catch (err) {
                  mossOut.textContent = "✗ " + (err.detail || err.message || err);
                }
              },
            }, "🔍 讀取 ComfyUI 模型與 LoRA 清單"),
            h("button", {
              class: "btn btn-sm",
              type: "button",
              onclick: () => {
                mossUnetIn.value = "hassakuMoss2_int8_convrot.safetensors";
                mossClipIn.value = "qwen3.5_9b_w4a8_gptq.safetensors";
                mossVaeIn.value = "flux2-vae_small.safetensors";
                mossStepsIn.value = "6";
                mossCfgIn.value = "1.5";
                mossSamplerIn.value = "euler";
                mossSchedIn.value = "simple";
                mossLoras.length = 0;
                mossLoras.push({ name: "moss_image_sft_4step_v2.0.safetensors", strength: 1.0, on: true, trigger: "" });
                paintMossLoras();
                mossOut.textContent = "✓ 已套用 MOSS-ALT 6 步加速預設（hassakuMoss2 + 4step LoRA），記得按右上角「儲存所有設定」！";
              },
            }, "⚡ 套用 MOSS-ALT 預設（6 步加速）"),
            h("span", { class: "as-grow" }),
            h("button", {
              class: "btn btn-sm",
              type: "button",
              onclick: () => {
                mossLoras.push({ name: "", strength: 1.0, on: true, trigger: "" });
                paintMossLoras();
              },
            }, "＋ 新增 LoRA"),
          ]),
          h("div", { class: "as-grid3" }, [
            h("label", { class: "f" }, [h("span", {}, "MOSS UNET 模型（可下拉選擇）"), mossUnetIn]),
            h("label", { class: "f" }, [h("span", {}, "Qwen3.5 9B CLIP（可下拉選擇）"), mossClipIn]),
            h("label", { class: "f" }, [h("span", {}, "Flux2 VAE（可下拉選擇）"), mossVaeIn]),
          ]),
          h("div", { class: "as-grid2" }, [
            h("div", { class: "as-grid2" }, [
              h("label", { class: "f" }, [h("span", {}, "Steps（MOSS-ALT 建議 6）"), mossStepsIn]),
              h("label", { class: "f" }, [h("span", {}, "CFG（MOSS-ALT 建議 1.5）"), mossCfgIn]),
            ]),
            h("div", { class: "as-grid2" }, [
              h("label", { class: "f" }, [h("span", {}, "Sampler"), mossSamplerIn]),
              h("label", { class: "f" }, [h("span", {}, "Scheduler"), mossSchedIn]),
            ]),
          ]),
          h("div", { class: "small", style: "font-weight:600;margin-top:6px" }, "掛載 LoRA（LoraLoaderModelOnly，依序串接）："),
          loraRowsHost,
          mossOut,
        ]),
      ]),
      defaults: h("div", {}, [
        FE.section("創作與防雷規則", { color: "accent" }, [
          h("div", { class: "as-grid3" }, [
            h("label", { class: "f" }, [h("span", {}, "預設一次渲染幾版候選"), candCntIn]),
            h("label", { class: "f" }, [h("span", {}, "防唸經單行音節上限"), maxSylIn]),
            h("label", { class: "f" }, [h("span", {}, "預設歌曲語言"), defLangSel]),
          ]),
          h("label", { class: "as-row small as-mt" }, [autoAuditBox, "寫完歌詞後提醒做防雷體檢"]),
        ]),
      ]),
    };

    const tabBtns = [];
    function switchTab(id) {
      curTab = id;
      FE.store.set("settings.tab", id);
      tabBtns.forEach(([k, b]) => b.classList.toggle("active", k === id));
      Object.entries(panes).forEach(([k, el]) => el.classList.toggle("as-hidden", k !== id));
    }

    const tabBar = h("div", { class: "as-tabs" }, TABS.map(([id, lbl]) => {
      const b = h("button", { class: "as-tab", type: "button", onclick: () => switchTab(id) }, lbl);
      tabBtns.push([id, b]);
      return b;
    }));

    const saveBtn = h("button", {
      class: "btn btn-primary",
      type: "button",
      onclick: async () => {
        const nextProvs = (c.providers || []).map((p) => {
          const cp = { ...p };
          delete cp._ui;
          delete cp._uiBasalt;
          if (p._ui) {
            cp.base_url = p._ui.urlIn.value.trim();
            cp.model = p._ui.modelIn.value.trim();
            cp.temperature = Number(p._ui.tempIn.value) || 0.8;
          }
          if (p._uiBasalt) cp.basalt_model_path = p._uiBasalt.value.trim();
          return cp;
        });
        const nextStages = {};
        Object.entries(stageSels).forEach(([k, sel]) => { nextStages[k] = sel.value; });

        const payload = {
          ...c,
          port: Number(portIn.value) || 8030,
          library: libIn.value.trim(),
          default_provider: defProvSel.value,
          providers: nextProvs,
          stage_providers: nextStages,
          basalt: {
            ...bCfg,
            idle_unload_minutes: Math.max(0, Number(bIdleIn.value) || 0),
            auto_free_comfy_on_start: bFreeComfyBox.checked,
            auto_stop_on_comfy_render: bStopOnRenderBox.checked,
          },
          comfy: {
            ...cmf,
            url: cmfUrlIn.value.trim(),
            default_engine: cmfEngSel.value,
            auto_start: cmfAutoBox.checked,
            yue2: {
              ...y2,
              ckpt_name: y2CkptIn.value.trim(),
              steps: Number(y2StepsIn.value) || 32,
              max_duration: Number(y2DurIn.value) || 240,
              abc_planning: y2AbcBox.checked,
            },
            acestep: {
              ...ace,
              unet_name: aceUnetIn.value.trim(),
              steps: Number(aceStepsIn.value) || 30,
              duration: Number(aceDurIn.value) || 180,
            },
            moss: {
              ...moss,
              unet_name: mossUnetIn.value.trim(),
              clip_name: mossClipIn.value.trim(),
              vae_name: mossVaeIn.value.trim(),
              steps: Number(mossStepsIn.value) || 6,
              cfg: Number(mossCfgIn.value) || 1.5,
              sampler: mossSamplerIn.value.trim() || "euler",
              scheduler: mossSchedIn.value.trim() || "simple",
              loras: mossLoras.filter((x) => x.name.trim()).map((x) => ({
                name: x.name.trim(),
                strength: Number(x.strength) || 1.0,
                on: !!x.on,
                trigger: String(x.trigger || "").trim(),
              })),
            },
          },
          defaults: {
            ...defs,
            candidate_count: Number(candCntIn.value) || 2,
            max_syllables_per_line: Number(maxSylIn.value) || 18,
            default_song_lang: defLangSel.value,
            auto_audit: autoAuditBox.checked,
          },
        };
        try {
          await FE.api("/api/config", { method: "PUT", body: payload });
          if (AS.renderProvSelect) AS.renderProvSelect(payload);
          AS.toast("設定已儲存", "ok");
        } catch (err) {
          AS.fail(err);
        }
      },
    }, "💾 儲存設定");

    view.replaceChildren(
      h("div", { class: "as-wrap" }, [
        h("div", { class: "as-header" }, [
          h("h1", {}, "系統設定"),
          saveBtn,
        ]),
        tabBar,
        ...Object.values(panes),
      ])
    );

    switchTab(curTab);
  };
})();
