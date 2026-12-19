# Audio Studio（AS）

> **讓音樂外行人當製作人，讓 AI 當你的樂團與樂理監製。**  
> 本機優先的 AI 詞曲創作、試聽打磨與音訊／封面渲染工作台（預設埠號 `:8030`，隸屬 `t2x-suite` 家族）。

你不需要懂五線譜、不需要會寫複雜的英文 Prompt，也不用自己調 ComfyUI 節點——只要用白話說出想寫的畫面、情緒或反差，挑幾張風格卡或參考曲，就能一步步把腦中的靈感變成帶有歌詞、ABC 旋律骨架與專輯封面的完整歌曲。

---

## 這個工具能做什麼？

### 五階段創作工作流
1. **① 創意簡報**：用白話描述情境與故事，搭配「即時混搭手氣抽卡」、風格卡槽（最多 2 張混搭）、情緒卡與參考曲庫鎖定方向，拒絕 AI 看歌名瞎猜。
2. **② 製作提案（A/B 方案）**：AI 音樂總監根據你的簡報產出多組企劃提案，附上白話聽感摘要、段落能量曲線與樂理護欄（BPM、調性、拍號、器樂配置）。
3. **③ 詞曲初稿與防雷體檢**：自動生成分段落歌詞與 ABC 旋律骨架（支援瀏覽器內直接試聽旋律），並進行字數／押韻／唱腔防雷體檢，可逐條勾選問題送修。
4. **④ 試聽打磨迴圈（LOOP）**：用 ACE-Step 極速出試聽稿，支援波形播放器、時間點標記、A/B 同步盲選，並用「說人話」反饋（例如「副歌不夠炸」、「前奏太長」）自動修詞曲再出下一輪，滿意後鎖定旋律進入正式錄製。
5. **⑤ 正式錄製與交付**：支援 YuE2（含繼承試聽旋律的 SheetSage2 模式）或 ACE-Step 1.5 產出正式母帶，並內建 **MOSS-Image 專輯封面工坊**，最後一鍵匯出含封面與歌詞的成品 ZIP（320k MP3 / FLAC）。

### 其他貼心設計
- **參考曲知識庫**：內建多組跨領域經典曲庫包，並支援 MusicBrainz／Wikipedia／AnimeThemes 查證、本機 MP3/FLAC 資料夾批次聲學掃描與 Spotify CSV 匯入。
- **顯存自動互斥控管**：支援本機 **Basalt** LLM 與 **ComfyUI** 自動切換——啟動本機 LLM 時自動卸載 ComfyUI 模型、開始音訊／封面渲染前自動釋放 Basalt 顯存；閒置超過設定時間也會自動卸載，關閉程式時自動收尾。
- **安全不誤刪**：歌曲、候選音檔與封面皆採用 7 天回收桶機制，設定與檔案寫入採用原子寫入與自動備份。

---

## 環境需求

- **作業系統**：Windows 10 / 11（推薦；亦支援 macOS / Linux 手動以 Python 啟動）
- **Python**：3.10 以上（請確認已加入系統 `PATH`）
- **文字生成 AI（擇一或混用）**：
  - 本機 LLM（如 Basalt 或其他 OpenAI 相容端點）
  - 或雲端 API（DeepSeek / Google Gemini / OpenAI / Anthropic / OpenRouter 等）
- **音訊與封面渲染（選配，產出實體音檔與封面時需要）**：
  - 本機 ComfyUI（安裝 YuE2、ACE-Step 1.5、SheetSage2 或 MOSS-Image 對應節點與模型）
- **轉檔工具（選配）**：系統安裝 `ffmpeg` 後可支援 MP3 轉檔、內嵌專輯封面與本地音檔聲學分析（未安裝時仍可正常匯出原始 FLAC）。

---

## 快速開始

### 1. 取得專案並建立設定檔
複製範例設定檔為 `config.json`：

```powershell
copy config.example.json config.json
```

打開 `config.json` 依你的電腦環境填入路徑（不需要的功能可留空）：
- `basalt.bin` / `basalt.workdir` 與各本機模型的 `basalt_model_path`：若要使用本機 Basalt 自動拉起。
- `comfy.dir` / `comfy.python` / `comfy.url`：若要連線或自動啟動本機 ComfyUI。
- 雲端 API Key **不需要**寫進 `config.json`：可設為系統環境變數（如 `DEEPSEEK_API_KEY`、`GEMINI_API_KEY`），或啟動後直接在網頁「系統設定 → 🔑 設定 Key」存入系統認證管理員（Keyring）。

### 2. 一鍵啟動（Windows）
直接雙擊專案根目錄的 **`start.bat`**，腳本會自動完成以下動作：
1. 偵測是否存在本專案獨立的 `.venv` 虛擬環境，若無則自動建立。
2. 自動安裝或同步 `requirements.txt` 套件依賴。
3. 啟動本機伺服器並自動開啟瀏覽器（預設 `http://127.0.0.1:8030/`）。

### 3. 命令列手動啟動
若想自訂埠號或關閉自動開瀏覽器：

```powershell
# 使用獨立虛擬環境啟動
.venv\Scripts\python.exe run.py --port 8030

# 常用參數
#   --port 8030    指定起始埠號（被占用時預設會自動往後找空埠）
#   --strict-port  埠號被占用時直接提示退出，不自動換埠
#   --no-open      啟動後不要自動開啟瀏覽器
```

按 `Ctrl+C` 即可停止服務，由 Audio Studio 啟動的本機 Basalt 與 ComfyUI 子程序也會自動關閉並釋放顯存。

---

## 本機安全與資料結構

- **純本機存取**：伺服器僅監聽 `127.0.0.1`，並搭配 `fekit` 本機 CSRF Token 保護與遠端 Provider 主機白名單。
- **執行檔路徑鎖定**：為了避免網頁介面被誤改本機執行指令，Basalt 與 ComfyUI 的執行檔路徑、目錄與啟動參數在網頁設定頁為**唯讀**，如需調整請直接編輯專案根目錄的 `config.json`。
- **個人資料隔離**：`config.json`、作品資料夾 `songs/`、虛擬環境 `.venv/` 與個人回收桶 `.studio/` 均已列入 `.gitignore`，不會隨程式碼外流。

---

## 執行單元測試

建立好獨立 `.venv` 後，可執行端對端煙霧測試驗證靜態資源、工作流與回收桶機制：

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v
```
