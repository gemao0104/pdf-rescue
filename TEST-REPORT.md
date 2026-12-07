# 本次實測紀錄（2026-12-04）

環境：Linux、Node.js v22.16.0、npm 10.9.2、Chromium（受管理政策）、Playwright 1.57.0。全部測試只用人工生成或虛構資料。

## 已完成且可重現

1. `node --check`：所有前端 JS 與建置腳本語法檢查。
2. `npm run test:unit`：5/5 單元測試通過（頁碼範圍、Windows 檔名、PDF header、CRC32/ZIP 結構、雜湊 CSP 建置）。
3. `python tests/browser_offline_fixture.py`：7/7 Chromium 無連線替身測試通過（引擎缺失時停用、替身 Worker 啟動、觀察到 CSP 阻擋注入腳本及 Fetch 的事件、離線替身匯入與檔名純文字渲染、排序/選取/旋轉/刪除/復原、非 PDF header 拒絕、清空 Worker）。**測試替身不解析 PDF，也不代表 PDF 輸出功能已驗證。**
4. `node build.cjs`：缺少真實依賴時建置非零退出，未產生 dist。驗證故障即停止。
5. 以 Python 標準 zipfile 獨立讀取共用 ZIP 引擎產出的兩個虛構資料項目，CRC 及完整位元組比對通過；不代表真正 PDF 分割已通過。
6. 已由 Chromium 截取實際頁面：`interface-preview.png` 為缺少引擎的安全停用畫面，不是正式版工作畫面。

## 受阻、未通過或未執行

| 項目 | 結果 |
|---|---|
| 取得 pdf-lib 及遞移套件 | npm registry DNS 無法解析；離線快取缺少 tslib 1.14.1 等套件；npm ci --offline 報 ENOTCACHED |
| 真正引擎測試 | 未執行，因依賴缺失 |
| 真實瀏覽器 HTTP 測試 | 啟動 Chromium 後，localhost 導覽被 ERR_BLOCKED_BY_ADMINISTRATOR 阻擋；未修改政策 |
| 網路流量與 Blob Worker 網路限制 | 完整測試未完成；已驗證主頁 meta CSP 阻擋 Fetch 和 inline script，但尚未完成 HTTP header / Worker 獨立流量驗證 |
| 實際 PDF/ZIP 輸出、加密/惡意文件測試 | 未完成，發布門檻包含真實引擎與獨立 pypdf 檢查 |
| npm audit / 全部依賴漏洞掃描 | 未執行成功；公開資料初步查詢不等於 SCA |
| 實際安全伺服器、HTTPS、Windows/Edge、file:// | 未驗證 |
| 機關資安核准 | 未取得 |

## 依賴公開資訊初步查詢

2026-12-04 查閱 Snyk pdf-lib 與 pako 1.0.11 頁面，當時頁面未列出直接漏洞。這不保證無漏洞或所有間接依賴安全；pdf-lib 1.17.1 版本較舊，需評估維護狀態，並完成實際供應鏈掃描。參考：https://security.snyk.io/package/npm/pdf-lib 、https://security.snyk.io/package/npm/pako/1.0.11 。

## 結論

此交付為有安全發布門檻的原始碼候選版本，**尚未達正式發布條件**。沒有 release/index.html，也沒有公開網址。必須於核准建置環境完成 README 流程及 SECURITY 審查清單，才能提交正式使用申請。
