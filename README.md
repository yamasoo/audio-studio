# Audio Studio（AS）

> 專為「音樂外行人當製作人、AI 當樂團與樂理監製」設計的本機 AI 詞曲創作與音訊渲染工作台，隸屬 `t2x-suite` 家族（預設埠號 `:8030`）。

## 核心功能
- **四階段創作工作流**：① 創意簡報（即時混搭抽卡／風格卡／參考曲庫） → ② AI 音樂總監 A/B 提案（白話摘要＋樂理護欄） → ③ 詞曲工坊（ACE-Step 極速草稿試聽＋防雷體檢逐條勾選送修） → ④ ComfyUI 渲染（YuE2 / ACE-Step 1.5）、A/B 同步對比、候選管理與一鍵匯出成品 ZIP（320k MP3 / FLAC＋歌詞）。
- **CS 分包式參考曲知識庫**：內建 7 大跨領域經典曲庫包（42 首），支援 MusicBrainz＋Wikipedia＋AnimeThemes 全球總庫查證、本機 MP3/FLAC 資料夾批次聲學掃描與公開 Spotify CSV 匯入。
- **顯存與本機安全**：本機 Basalt 雙模型切換與閒置自動釋放、Basalt ↔ ComfyUI 顯存互斥控管、自動啟動 ComfyUI、原子寫入與 30 份自動備份、`fekit` LocalGuard 本機保護。

## 快速啟動
```powershell
# 直接雙擊 start.bat，或執行：
python run.py --port 8030
```

## 執行單元測試
```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```
