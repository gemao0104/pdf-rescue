# 資安審查說明｜PDF 救難中心 v3.0 RC

## 1. 適用範圍與信任邊界

以 OWASP ASVS 5.0 的相關控制為設計參考，非 ASVS 完整合規認證，亦非對臺灣政府特定機關制度之法律合規判定。公務個資（包含敏感醫療、司法資料）是否得使用，須由主管及資安管理單位依機關實際資料分類、個資安全與資通安全規範判定。正式驗收前只可使用虛構測試文件。

正常流程：核准的靜態伺服器提供 HTML → 瀏覽器讀取本機檔案 → 隔離 Worker 記憶體解析 → 產生 Blob 下載到本機。伺服器不接收 PDF；仍可能留有訪客 IP、瀏覽器資訊及網址等伺服器連線紀錄。瀏覽器、作業系統、擴充套件、端點防護、網路管理員和網站管理員屬外部信任邊界。不得假設可信任網站一定不會被竄改。

## 2. 主要控制

| 威脅 | 本版控制 | 剩餘風險／必要驗收 |
|---|---|---|
| PDF 內容外傳 | 無上傳端點、無外部資源、CSP `connect-src 'none'`、`form-action 'none'`、無圖片/字型/框架/媒體請求 | CSP 非完整資料防洩漏機制；導航、瀏覽器功能、遭竄改 HTML、惡意擴充套件、端點感染仍可能外洩。搭配機關出口控制與獨立流量測試 |
| XSS / 腳本注入 | 雜湊限定 inline JS/CSS、無 unsafe-inline / unsafe-eval、以 textContent 呈現檔名、拒絕框架嵌入 | 需實測 CSP HTTP response、DOM 檢查、攻擊案例與程式碼審查；雜湊不是數位簽章 |
| PDF 惡意內容 | 解析在可終止 Blob Worker；不渲染頁面；保守拒絕檢出的表單、註解、腳本、附件、動作及加密 | Worker 非強安全隔離；解析器漏洞、隱藏嵌入物件、任意巢狀資源等未能完整偵測。不是防毒或內容淨化器 |
| DoS | 檔案、總大小、數量、頁數、輸出限制與逾時清除 | 壓縮炸彈及深度巢狀結構可能在限制前耗盡記憶體；需惡意 PDF 測試與受管端點資源限制 |
| 供應鏈 | 依賴版本與 SRI SHA-512 lock、npm ci --ignore-scripts、audit 門檻、第三方授權、依賴清單及 SHA-256 | npm advisory 缺漏、未修復漏洞、開源維護停滯、建置環境遭入侵均需額外管理。SHA256SUMS 應從可信獨立管道取得，不能只與同站的值比較 |
| 資料殘留 | 無應用持久資料庫/Cookie/service worker；清空時終止 Worker、釋放 Blob、清除頁面與復原紀錄 | 無法保證瀏覽器 GC、swap、crash dump、安全刪除或瀏覽器下載紀錄；下載檔案仍存在本機。需遵循機關磁碟加密、存取及保存政策 |
| 部署竄改 | 版本化發布、SHA-256、HTTPS、獨立 origin、人工批准、伺服器安全標頭、僅 GET/HEAD | 需依機關部署程序，簽章/雜湊由獨立可信管道交付；撤回有漏洞的版本與定期更新 |
| 文件完整性 | 原始檔不修改；新檔建立並檢查頁數順序；不接受檢出的互動註解 | 不保證數位簽章、書籤、無障礙標籤、PDF/A、結構或隱藏資訊完整。敏感文書保存需另有原件與人工核對 |

## 3. ASVS 5.0 相關控制對照（部分）

- V3.2.2：將非 HTML 文字安全渲染（使用 textContent；測試替身驗證）。
- V3.4：瀏覽器安全標頭（hash CSP、no-referrer、nosniff、frame-ancestors 由伺服器提供）。其中 V3.4.5 Referrer-Policy、V3.4.6 frame-ancestors 為直接對應；正式伺服器未驗證。
- V4.1：HTTP Content-Type 等正確性（部署範例，非已啟用設定）。
- 檔案處理、架構、依賴管理與測試：另有容量限制、拒絕特定 PDF、發布門檻；不得宣稱涵蓋完整 ASVS 要求或任何保證等級。

參考：OWASP ASVS https://asvs.owasp.org/ 、OWASP WSTG CSP https://wstg.owasp.org/latest/06-Configuration_and_Deployment_Management/10-Content_Security_Policy/ 、MDN CSP https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Security-Policy 。

## 4. 正式使用前簽核清單

- [ ] 核對資料分類、個資處理授權、資通安全維護規範、核准軟體清單；主管及資安單位同意。
- [ ] 在受控建置環境取得並驗證所有依賴，完成 SCA/SBOM、惡意套件與授權審查；測試工具同樣驗證。
- [ ] 執行 `npm run release` 並保留全部紀錄；禁止以測試替身替代真正引擎。
- [ ] 對實際伺服器做 HTTP header、TLS、存取控制、禁止 POST/PUT、frame-ancestors、網路出口等測試。
- [ ] 以 Windows/Edge/Chrome、跨頁面方向/大小、掃描件、字型、非 ASCII 檔名、破損/加密/有註解文件及惡意構造 PDF 做完整驗收。驗證輸出視覺與文字正確性，確認沒有原件被覆蓋。
- [ ] 用機關批准的網路監測手段驗證載入與所有操作，包含 DNS、HTTP(S)、WebSocket、服務工作者、擴充套件等；零新增文件外傳流量。不單靠 DevTools 的 Network 清單。
- [ ] 正式弱點掃描與人工滲透測試、第三方解析器安全評估、資源耗盡測試，修補後再測。
- [ ] 確認雜湊及發布簽章、來源檔封存、版本回退、漏洞回報/更新流程、端點安全與敏感資料保存政策。
- [ ] 正式上線後持續檢查依賴公告、瀏覽器安全更新及例行再驗收。

本版不附任何認證標章。正式營運須由有權責的機關資安管理人員核准。

## v3.1 預覽引擎變更（取代先前不渲染縮圖的設計）

新增 PDF.js 6.5.438，獨立預覽 Worker、Canvas 渲染，無連結/文字/註解互動層、無 XFA 或 PDF 腳本執行器；不使用 WASM、網路資源或持久儲存。CMap 與標準字型嵌入成品；CSP connect-src none 保留。一次渲染一頁、縮圖最大邊 280 px、放大 1500 px，切頁釋放未使用 Canvas，逾時中止預覽 Worker，保留編輯 Worker。上限不是硬性記憶體限制；Canvas 渲染仍在主執行緒，複雜文件仍可能卡頓或顯示不完整。PDF.js 新增解析攻擊面，須重新審查。首次 CI 生成新的鎖定檔，固定直接版本但傳遞依賴尚未獨立核對；請審查成品 BUILD-PACKAGE-LOCK.json 後提交作為基準。自動測試不等於資安認證。
