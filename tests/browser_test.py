

v31-file-build-fix.txt
文件

v31-file-app-fix.txt
文件

v31-file-browser-test.txt
文件

貼上的文字 (1)(20261207-162133).txt
文件

處理時間為 18s
這次的問題找到了，而且不用再修改 PDF 引擎。

你應該是不小心把 app.js 的 JavaScript 程式碼貼進了 browser_test.py。

小 G 剛才逐行比對了上一輪提供的修正檔，確認錯誤紀錄中的第 50 行，與 app.js 的第 50 行完全一致。

因此 Python 嘗試執行 JavaScript，才會出現：

SyntaxError: invalid decimal literal
這次只需要修正一個檔案
browser_test.py

已重新確認內容及 Python 語法，共 165 行
 語法檢查通過

下載正確的 browser_test.py⁠

下載後用記事本開啟，複製全部內容並覆蓋 GitHub 上的 tests/browser_test.py。

正確的程式碼開頭應該長這樣：

"""Actual Chromium tests. --fixture tests UI protocol only; default requires real dist."""
import argparse, contextlib, hashlib, http.server, io, json, os, pathlib, subprocess, tempfile, threading, zipfile
from playwright.sync_api import sync_playwright, expect
from pypdf import PdfReader, PdfWriter

確認無誤後，提交並重新執行 Actions。

目前的建置進度
相依套件安裝
通過
漏洞掃描（0 個已知漏洞）
通過
PDF 引擎及單元測試（8/8）
通過
HTML 網站封裝
通過
瀏覽器測試程式
語法錯誤
網站模式預覽測試
尚未執行
本機 HTML 預覽測試
尚未執行
其他檔案全部不要動。 這次只是測試檔案的內容放錯了，尚未真正執行新版預覽測試，所以也還不能判斷上一輪的 Worker 修正是否成功。


browser_test.py
程式碼




"""Actual Chromium tests. --fixture tests UI protocol only; default requires real dist."""
import argparse, contextlib, hashlib, http.server, io, json, os, pathlib, subprocess, tempfile, threading, zipfile
from playwright.sync_api import sync_playwright, expect
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, DictionaryObject, DecodedStreamObject
ROOT=pathlib.Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser(); p.add_argument('--fixture',action='store_true'); p.add_argument('--screenshot'); a=p.parse_args()
def pdf(sizes, encrypted=False):
    out=io.BytesIO(); w=PdfWriter()
    for width,height,rotation in sizes:
        page=w.add_blank_page(width,height)
        if rotation: page.rotate(rotation)
        page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})})})
        stream=DecodedStreamObject();stream.set_data(f'BT /F1 12 Tf 20 40 Td (TEST PAGE {width}) Tj ET 20 20 80 10 re S'.encode());page[NameObject('/Contents')]=w._add_object(stream)
    if encrypted: w.encrypt('test-password')
    w.write(out); return out.getvalue()
first=pdf([(210,310,0),(220,320,90)]); second=pdf([(230,330,0)]); locked=pdf([(210,310,0)],True)
if a.fixture:
    # This worker is deliberately NOT a PDF parser. It tests UI state and download plumbing only.
    fixture='''let n=0;onmessage=({data:m})=>{let result;switch(m.op){case 'ping':result=true;break;case 'add':n++;result=n===1?{n:2,rotations:[0,90]}:{n:1,rotations:[0]};break;case 'build':result=new Uint8Array([37,80,68,70,45,49,46,55]);break;case 'split':result=new Blob(['test-only'],{type:'application/zip'});break;}postMessage({req:m.req,ok:true,result});};'''
    code="const {makeHtml}=require('./build.cjs');console.log(JSON.stringify(makeHtml(process.argv[1])));"
    built=json.loads(subprocess.check_output(['node','-e',code,fixture],cwd=ROOT)); html=built['html'].encode(); headers={'Content-Security-Policy':built['csp']+"; frame-ancestors 'none'",'Cache-Control':'no-store','X-Frame-Options':'DENY','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer'}
    missing=json.loads(subprocess.check_output(['node','-e',"console.log(JSON.stringify(require('./build.cjs').makeHtml('')));"],cwd=ROOT))
else:
    html=(ROOT/'dist/index.html').read_bytes();headers=dict(line.split(': ',1) for line in (ROOT/'dist/security-headers.txt').read_text().splitlines());missing=None
requests=[]
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        requests.append(self.path)
        if self.path=='/': body=html; hs=headers
        elif self.path=='/missing' and missing: body=missing['html'].encode();hs={'Content-Security-Policy':missing['csp']}
        else: self.send_error(404);return
        self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8')
        for key,val in hs.items(): self.send_header(key,val)
        self.end_headers();self.wfile.write(body)
    def log_message(self,*args): pass
server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler);threading.Thread(target=server.serve_forever,daemon=True).start();url=f'http://127.0.0.1:{server.server_port}'
checks=[]
def ok(name): checks.append(name);print('PASS:',name,flush=True)
try:
  with sync_playwright() as pw:
    exe=os.getenv('CHROMIUM_PATH') or ('/usr/bin/chromium' if pathlib.Path('/usr/bin/chromium').exists() else None)
    browser=pw.chromium.launch(executable_path=exe,headless=True,args=['--no-sandbox'] if getattr(os,'getuid',lambda:1)()==0 else [])
    ctx=browser.new_context(accept_downloads=True,viewport={'width':1160,'height':920})
    page=ctx.new_page(); errors=[]
    # Diagnostic output is limited to synthetic test data and browser errors.
    def on_error(e):
        errors.append(str(e)); print('BROWSER PAGE ERROR:',str(e)[:2500],flush=True)
    def on_console(msg):
        if msg.type in ('error','warning'):
            print('BROWSER CONSOLE '+msg.type.upper()+':',msg.text[:2500],flush=True)
    page.on('pageerror',on_error); page.on('console',on_console)
    page.on('requestfailed',lambda r:print('BROWSER REQUEST FAILED:',r.url[:400],str(r.failure)[:300],flush=True))
    page.on('worker',lambda w:print('BROWSER WORKER CREATED:',w.url[:200],flush=True))
    page.add_init_script("""document.addEventListener('securitypolicyviolation', e => console.error('CSP VIOLATION: '+e.effectiveDirective+' blocked='+e.blockedURI+' line='+e.lineNumber));""")
    page.goto(url)
    try:
        expect(page.locator('#status')).to_contain_text('處理引擎就緒。',timeout=15000)
    except Exception:
        # Compare the parsed script text against the policy without logging the vendor code.
        import base64, re
        print('STARTUP DIAGNOSTIC: browser version:',browser.version,flush=True)
        print('STARTUP DIAGNOSTIC: status:',page.locator('#status').inner_text(),flush=True)
        policy=headers.get('Content-Security-Policy','')
        expected=set(re.findall(r"sha256-([A-Za-z0-9+/=]+)",policy))
        for i,script in enumerate(page.locator('script').all()):
            text=script.text_content() or ''
            digest=base64.b64encode(hashlib.sha256(text.encode('utf-8')).digest()).decode('ascii')
            print('SCRIPT',i,'type=',script.get_attribute('type'),'length=',len(text),'sha256=',digest,'matches CSP=',digest in expected,flush=True)
        print('STARTUP DIAGNOSTIC: page errors:',repr(errors)[:4000],flush=True)
        raise
    ok('Worker startup and UI initialization')
    # Verify CSP controls while networking is enabled. No request to these paths should reach server.
    result=page.evaluate('''async () => {const blocked=[];const violations=[];document.addEventListener('securitypolicyviolation',e=>violations.push(e.effectiveDirective));for(const u of ['/forbidden-fetch','https://example.invalid/forbidden-fetch']){try{await fetch(u);blocked.push(false);}catch{blocked.push(true);}}window.cspProbe=0;const s=document.createElement('script');s.textContent='window.cspProbe=1';document.body.append(s);s.remove();const wURL=URL.createObjectURL(new Blob([`let observed=false;self.addEventListener('securitypolicyviolation',e=>{if(e.effectiveDirective==='connect-src')observed=true});fetch(${JSON.stringify(location.origin+'/worker-forbidden')}).catch(()=>{}).finally(()=>setTimeout(()=>postMessage(observed),200))`],{type:'text/javascript'}));const worker=new Worker(wURL);const wb=await new Promise((r,j)=>{worker.onmessage=e=>r(e.data);worker.onerror=j;});worker.terminate();URL.revokeObjectURL(wURL);await new Promise(r=>setTimeout(r,150));return {blocked,inline:window.cspProbe===0,worker:wb,csp:violations.includes('connect-src')&&violations.includes('script-src-elem')};}''')
    assert result=={'blocked':[True,True],'inline':True,'worker':True,'csp':True},result;assert not any('forbidden' in x for x in requests),requests;ok('CSP blocks same-origin and cross-origin fetch, injected script and blob-worker fetch')
    ctx.set_offline(True)
    page.locator('#files').set_input_files([{'name':'測試A.pdf','mimeType':'application/pdf','buffer':first},{'name':'<img onerror=alert(1)>.pdf','mimeType':'application/pdf','buffer':second}]);expect(page.locator('.page')).to_have_count(3,timeout=15000);assert page.locator('.name').last.inner_text()=='<img onerror=alert(1)>.pdf';assert page.locator('.page img').count()==0;ok('Offline import flow and filename rendered as text')
    if not a.fixture:
        expect(page.locator('canvas[data-rendered="true"]')).to_have_count(3,timeout=90000)
        assert page.locator('.page canvas').first.evaluate("c=>{const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;return Array.from(d).some((x,i)=>i%4!==3&&x<180)}")
        page.locator('.paper').first.dblclick();expect(page.locator('.page')).to_have_count(1);expect(page.locator('canvas[data-rendered="true"]')).to_have_count(1,timeout=30000);assert page.locator('canvas').evaluate('c=>Math.max(c.width,c.height)')>280
        page.locator('.paper').first.dblclick();expect(page.locator('.page')).to_have_count(3);expect(page.locator('canvas[data-rendered="true"]')).to_have_count(3,timeout=90000)
        ok('Real offline PDF thumbnails and double-click high-resolution preview')
    if a.screenshot: page.screenshot(path=a.screenshot,full_page=True)
    page.locator('.page').nth(2).drag_to(page.locator('.page').first,target_position={'x':8,'y':50});assert page.locator('.name').first.inner_text().startswith('<img');page.locator('#range').fill('2');page.locator('#selectRange').click();page.locator('#rotate').click();assert page.locator('.page').nth(1).locator('.paper small').inner_text()=='90°';page.locator('#undo').click();assert page.locator('.page').nth(1).locator('.paper small').inner_text()=='0°';page.locator('#rotate').click();ok('Ordering, range selection, rotation, undo')
    # Use original rotation in the third page. Select page 3 and remove/undo to verify UI.
    page.locator('#range').fill('3');page.locator('#selectRange').click();page.locator('#remove').click();assert page.locator('.page').count()==2;page.locator('#undo').click();assert page.locator('.page').count()==3;ok('Delete and undo')
    page.locator('#filename').fill('CON.pdf')
    with page.expect_download() as d: page.locator('#merge').click()
    download=d.value;assert download.suggested_filename=='整理完成.pdf';merged=pathlib.Path(download.path()).read_bytes()
    if not a.fixture:
        rd=PdfReader(io.BytesIO(merged));assert [(int(x.mediabox.width),int(x.mediabox.height),x.rotation) for x in rd.pages]==[(230,330,0),(210,310,90),(220,320,90)];assert [x.extract_text().strip() for x in rd.pages]==['TEST PAGE 230','TEST PAGE 210','TEST PAGE 220']
    ok('Offline merge download'+(' (fixture only)' if a.fixture else ' and independent PDF verification'))
    page.locator('#range').fill('2-3');page.locator('#selectRange').click()
    with page.expect_download() as d: page.locator('#extract').click()
    if not a.fixture: assert len(PdfReader(d.value.path()).pages)==2
