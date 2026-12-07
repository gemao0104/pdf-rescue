# PDF 救難中心 v3.1 — 正式發布候選原始碼（RC）

**交付狀態：不是已上線網站，也不是已通過資安驗收的正式版。** 本次環境無法取得新增的 npm 預覽套件，因此真正 PDF 預覽引擎的發布門檻尚未通過。未提供含假引擎的可執行版本。

## 設計與功能

- 純前端、單一 HTML；建置後所有 CSS、JavaScript、PDF 引擎都嵌入其中。沒有後端、上傳 API、CDN、帳號、分析或 PWA 快取。使用者端僅需經核准的新版 Edge/Chrome，無須 Python、Node.js 或安裝軟體。
- 多文件合併、依頁碼擷取、固定頁數分割 ZIP、拖曳與按鍵排序、旋轉、刪除、復原、清空／中止。
- 保守限制：單檔 50 MiB、總共 100 MiB、50 個來源檔、300 頁、輸出 150 MiB；解析單檔逾時 20 秒，輸出逾時 60 秒。逾時清空所有工作區。限制是工程預設值，不是法定門檻，也不是實際記憶體上限。
- 預設拒絕檢出的加密、表單、簽章、註解、附件、互動動作文件；預覽使用 PDF.js Canvas（不啟用互動內容）；可能拒絕正常但有超連結/註解的文件。輸出只複製頁面，不保留書籤、文件結構、簽章、完整原始中繼資料。必須人工核對，非消毒、去識別或 PDF/A 保存工具。

## 給資訊室／建置管理員：在核准的建置電腦執行一次

1. 先審查 `SECURITY.md`、原始碼、依賴鎖定（首次需更新鎖定檔，成品內保存 BUILD-PACKAGE-LOCK.json，後續應審查並提交該鎖定檔）與 `TEST-REPORT.md`。準備經核准的 Node.js 22+、Python 3.11+（僅自動化測試用）、可執行的 Chromium/Chrome 瀏覽器，以及核准的 npm 套件來源。禁止為此修改機關使用者端的資安政策。
2. 於解壓後目錄執行（PowerShell、命令提示字元或 shell）：

```sh
npm install --package-lock-only --ignore-scripts --omit=optional --no-audit --no-fund
npm ci --ignore-scripts --omit=optional --no-audit --no-fund
python -m pip install -r tests/requirements.txt
python -m playwright install chromium
npm run release
```

若已核准的瀏覽器不在 Playwright 預設位置，設定環境變數 `CHROMIUM_PATH` 為其路徑；若 Python 命令名稱不同，設定 `PYTHON`。網路只在建置、依賴審核與測試工具安裝階段使用，終端使用者不需這些環境。測試只使用自產虛構 PDF。測試套件與瀏覽器亦應經資訊室的供應鏈驗證，requirements.txt 的版本固定並不等於完整性已獨立驗證。

`npm run release` 會依序執行 npm audit（moderate 以上阻止發布）、真正 PDF 引擎測試、單檔建置、Chromium 端到端測試（以獨立 pypdf 與 ZIP 解析驗證輸出）。任一失敗，**不產生 `release/`**。成功才建立 `release/index.html`、`TEST-RESULTS.txt`、`SHA256SUMS`、安全標頭設定、依賴清單和第三方授權聲明。自動測試通過仍不等於機關核准或安全認證。

`npm run build` 僅產生 `dist/` 測試建置品，**不可視為正式發布**。`npm run test:unit` 不需要第三方套件，可獨立執行。`python tests/browser_offline_fixture.py` 為測試專用替身（非 PDF 引擎），不屬於發布程序。

## 部署到機關內網（推薦）

將 `release/` 交資訊室保存與驗證 SHA-256，使用獨立受管 HTTPS origin（不要與其他應用共享 origin）。在網頁伺服器套用 `release/nginx-headers.conf` 或 `security-headers.txt`；`deploy/nginx.example.conf` 是需替換網域和憑證的範例。只提供 GET/HEAD 的靜態 `index.html`，限制管理權、出口網路與機關存取範圍。最終使用網址由資訊室提供。

不建議以公開 GitHub Pages 處理敏感公務文件：無法直接保證機關要求的 HTTP 安全標頭、帳號管控及網路隔離。不要將任何真實 PDF 放進原始碼、網站目錄或測試資料。

## 離線使用候選方案

建置完成後單一 `release/index.html` 不依賴外部資源，可由資訊室核准後嘗試以 `file://` 開啟；本次未完成 Windows/Edge 本機檔案模式相容性測試。若瀏覽器封鎖本機腳本或 Worker，不要繞過政策，改用核准的內網網站。網站載入後可斷網處理，但未加入 PWA 或離線持久快取，重新載入網址需要重新連線。

## 專案結構

- `src/index.template.html` / `style.css`：繁中介面。
- `src/app.js`：UI、頁面資料、Worker 生命週期、下載。
- `src/worker.js`：真正 PDF 處理邏輯（須有 pdf-lib）。
- `src/common.js`：界線驗證、頁碼、檔名、ZIP CRC。
- `build.cjs` / `release.cjs`：建置與發布門檻。
- `tests/`：單元、實際引擎、真實瀏覽器、測試替身。
- `deploy/`：內網部署範例。
- `SECURITY.md` / `TEST-REPORT.md`：資安威脅與待驗收事項、實際測試紀錄。

## 不在自己電腦安裝建置工具：GitHub Actions 選用流程

若機關允許使用外部 CI，或只在個人環境做非敏感的開發測試，可建立私人 GitHub repository，將本 ZIP 中所有原始碼連同 `.github/workflows/build-review.yml` 提交，開啟 Actions → Build PDF Rescue for review → Run workflow。此流程僅使用合成測試資料，所有發布門檻通過後才在該次執行的 Artifacts 提供 `pdf-rescue-3.1-review`；下載解壓後的 `index.html` 是部署候選成品。**不會自動公開網站，也不會上傳任何公務 PDF。** GitHub runner、Actions 固定 commit SHA 和建置工具仍需由資訊室確認供應鏈風險；此 workflow 在本次環境未實際執行。若機關不允許外部 CI，使用前述核准建置電腦流程。

## v3.1 視覺化操作

預設 10 頁，可選 10、20、30、50 頁；上下組切換不改變輸出範圍，雙擊縮圖放大／返回，單頁模式可切換上一／下一頁。拖到卡片前半或後半可排序；跨組拖放區移到上一組末尾或下一組開頭。保留原本方向鍵、批次選取、旋轉、刪除、復原及輸出。預覽一次只處理一頁，可見縮圖才保留 Canvas；縮圖最長邊 280 px，放大最長邊 1500 px。超大、特殊字型、特殊影像或受限 PDF 可能顯示不完整；務必以核准閱讀器核對輸出。

PDF.js 6.5.438 固定直接依賴，內嵌 CMap 與標準字型資料，不透過網路取得。首次 CI 重新解鎖新增套件的 integrity，原有鎖定檔作基礎；需人工審查產出的 BUILD-PACKAGE-LOCK.json。保留 CSP、漏洞掃描和真實瀏覽器發布門檻。
