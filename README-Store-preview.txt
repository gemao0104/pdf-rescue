PDF Toolman / PDF 大殺器 / Store Preview 第一階段（尚非正式商店版本）

目的：保留原本免安裝版；另外建立 MSIX 打包管線，並替換公開散布權利不明的彩虹貓與影視迷因圖像。
本次商店預覽仍使用原生 EXE 開啟預設瀏覽器；WebView2 獨立視窗留待第二階段。不要提交此預覽套件，也不要用於敏感資料。

上傳：
1. 將 store/ 資料夾完整放在現有 GitHub 專案根目錄（含 assets 子資料夾）。
2. 將 .github/workflows/store-preview.yml 新增至現有預設分支的 .github/workflows/。不要覆蓋 main.yml 或原本任何檔案。
3. 正式 Partner Center 識別已寫入 store/identity.json，無需重填。保留中文顯示名稱；英文 PDF Toolman 仍須確認已保留，完整雙語 UI 留待後續。
4. Actions > PDF Toolman - Store preview (not submission) > Run workflow，只需保留預設版本 4.0.0.0。先確認原本 V3.1 可通過 CI。
5. 成功時只會有未簽章開發預覽 artifact：PDF-Toolman-Store-preview-unsigned-not-submitted。不是正式送審或可安裝散布的成品。

管線會在 CI 的暫時工作目錄替換素材，並不寫回 GitHub。既有 PDF 核心、CSP、輸出和測試不變；若來源版本與已知 V3.1 不同、lockfile 不一致或驗收失敗，應停止並修正，不能跳過驗收。

本機已檢查：三項 Python 測試（manifest identity/capabilities、錯誤輸入、圖示尺寸及 ICO 轉換）、使用先前 V3.1 原始碼實際替換素材、Node 語法、重複替換拒絕、YAML 結構。尚未有現行私有 repo checkout、Windows SDK 編譯、真實 MSIX 安裝、WebView2、WACK 或商店審查結果。

後續驗收：WebView2 獨立視窗與本機文件選擇及下載；封鎖外部導覽/資源與 WebView2 權限；在安裝後的套件位置驗證實際啟動；檢驗網路及資料留存；WACK；確認第三方授權、正式隱私權政策與支援網址；建立商店頁面並送審。runFullTrust 為受限制能力，必須說明且由微軟審查，不等於 AppContainer 或無網路權限。

本次設定更新：比對 Partner Center 三個欄位及由 Publisher 推算的 PFN，新增實際識別單元測試。未變更原版核心或 main.yml。
