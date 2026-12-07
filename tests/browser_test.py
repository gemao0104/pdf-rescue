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
    ctx=browser.new_context(accept_downloads=True,viewport={'width':1160,'height':920});page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.goto(url);expect(page.locator('#status')).to_contain_text('處理引擎就緒。',timeout=15000);ok('Worker startup and UI initialization')
    # Verify CSP controls while networking is enabled. No request to these paths should reach server.
    result=page.evaluate('''async () => {const blocked=[];const violations=[];document.addEventListener('securitypolicyviolation',e=>violations.push(e.effectiveDirective));for(const u of ['/forbidden-fetch','https://example.invalid/forbidden-fetch']){try{await fetch(u);blocked.push(false);}catch{blocked.push(true);}}window.cspProbe=0;const s=document.createElement('script');s.textContent='window.cspProbe=1';document.body.append(s);s.remove();const wURL=URL.createObjectURL(new Blob([`let observed=false;self.addEventListener('securitypolicyviolation',e=>{if(e.effectiveDirective==='connect-src')observed=true});fetch(${JSON.stringify(location.origin+'/worker-forbidden')}).catch(()=>{}).finally(()=>setTimeout(()=>postMessage(observed),200))`],{type:'text/javascript'}));const worker=new Worker(wURL);const wb=await new Promise((r,j)=>{worker.onmessage=e=>r(e.data);worker.onerror=j;});worker.terminate();URL.revokeObjectURL(wURL);await new Promise(r=>setTimeout(r,150));return {blocked,inline:window.cspProbe===0,worker:wb,csp:violations.includes('connect-src')&&violations.includes('script-src-elem')};}''')
    assert result=={'blocked':[True,True],'inline':True,'worker':True,'csp':True},result;assert not any('forbidden' in x for x in requests),requests;ok('CSP blocks same-origin and cross-origin fetch, injected script and blob-worker fetch')
    ctx.set_offline(True)
    page.locator('#files').set_input_files([{'name':'測試A.pdf','mimeType':'application/pdf','buffer':first},{'name':'<img onerror=alert(1)>.pdf','mimeType':'application/pdf','buffer':second}]);expect(page.locator('.page')).to_have_count(3,timeout=15000);assert page.locator('.name').last.inner_text()=='<img onerror=alert(1)>.pdf';assert page.locator('.page img').count()==0;ok('Offline import flow and filename rendered as text')
    if a.screenshot: page.screenshot(path=a.screenshot,full_page=True)
    page.locator('.page').nth(2).get_by_role('button',name='向前移動：工作區第 3 頁').click();page.locator('.page').nth(1).get_by_role('button',name='向前移動：工作區第 2 頁').click();page.locator('#range').fill('2');page.locator('#selectRange').click();page.locator('#rotate').click();assert page.locator('.page').nth(1).locator('.paper small').inner_text()=='90°';page.locator('#undo').click();assert page.locator('.page').nth(1).locator('.paper small').inner_text()=='0°';page.locator('#rotate').click();ok('Ordering, range selection, rotation, undo')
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
    page.locator('#none').click();page.locator('#chunk').fill('2')
    with page.expect_download() as d: page.locator('#split').click()
    if not a.fixture:
        with zipfile.ZipFile(d.value.path()) as z: assert z.testzip() is None and [len(PdfReader(io.BytesIO(z.read(n))).pages) for n in z.namelist()]==[2,1]
    ok('Offline extract and split downloads'+(' (fixture only)' if a.fixture else ' with independent PDF/ZIP verification'))
    page.locator('#files').set_input_files({'name':'bad.pdf','mimeType':'application/pdf','buffer':b'not a PDF'});expect(page.locator('#status')).to_contain_text('未加入',timeout=15000);assert page.locator('.page').count()==3;ok('Non-PDF rejected without changing workspace')
    if not a.fixture:
        page.locator('#files').set_input_files({'name':'locked.pdf','mimeType':'application/pdf','buffer':locked});expect(page.locator('#status')).to_contain_text('未加入',timeout=15000);assert page.locator('.page').count()==3;ok('Encrypted PDF rejected')
    assert page.evaluate('''async()=>({local:localStorage.length,session:sessionStorage.length,db:(await indexedDB.databases()).length,cache:(await caches.keys()).length,sw:(await navigator.serviceWorker.getRegistrations()).length})''')=={'local':0,'session':0,'db':0,'cache':0,'sw':0};ok('No application storage, cache, or service-worker registrations')
    page.once('dialog',lambda dialog:dialog.accept());page.locator('#reset').click();expect(page.locator('#status')).to_contain_text('處理引擎就緒',timeout=15000);assert page.locator('.page').count()==0;ok('Reset terminates worker and clears workspace')
    assert not errors,errors;assert all(x in ['/','/favicon.ico'] for x in requests),requests;ok('No additional network requests to test server during operations')
    ctx.set_offline(False)
    if missing:
        page.goto(url+'/missing');expect(page.locator('#status')).to_contain_text('引擎尚未建置',timeout=15000);assert page.locator('#pick').is_disabled() and page.locator('#merge').is_disabled();ok('Missing-engine failure closes all import and export controls')
    browser.close()
finally:server.shutdown()
print(f'{len(checks)} checks passed; mode={"UI TEST FIXTURE (not PDF engine)" if a.fixture else "REAL ENGINE"}.')
