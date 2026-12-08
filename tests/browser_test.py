"""Actual Chromium tests. --fixture tests UI protocol only; default requires real dist."""
import argparse, contextlib, hashlib, http.server, io, json, os, pathlib, subprocess, tempfile, threading, zipfile
from playwright.sync_api import sync_playwright, expect
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, DictionaryObject, DecodedStreamObject, ArrayObject, NumberObject, TextStringObject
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
def check_favicon(page):
    icon=page.locator('link[rel="icon"]')
    expect(icon).to_have_count(1)
    assert icon.get_attribute('href').startswith('data:image/png;base64,')
    size=icon.evaluate("""async link=>{const img=new Image();img.src=link.href;await img.decode();return [img.naturalWidth,img.naturalHeight]}""")
    assert size==[64,64],size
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
    check_favicon(page);ok('Embedded PNG favicon decodes under production CSP')
    # Verify CSP controls while networking is enabled. No request to these paths should reach server.
    result=page.evaluate('''async () => {const blocked=[];const violations=[];document.addEventListener('securitypolicyviolation',e=>violations.push(e.effectiveDirective));for(const u of ['/forbidden-fetch','https://example.invalid/forbidden-fetch']){try{await fetch(u);blocked.push(false);}catch{blocked.push(true);}}window.cspProbe=0;const s=document.createElement('script');s.textContent='window.cspProbe=1';document.body.append(s);s.remove();const wURL=URL.createObjectURL(new Blob([`let observed=false;self.addEventListener('securitypolicyviolation',e=>{if(e.effectiveDirective==='connect-src')observed=true});fetch(${JSON.stringify(location.origin+'/worker-forbidden')}).catch(()=>{}).finally(()=>setTimeout(()=>postMessage(observed),200))`],{type:'text/javascript'}));const worker=new Worker(wURL);const wb=await new Promise((r,j)=>{worker.onmessage=e=>r(e.data);worker.onerror=j;});worker.terminate();URL.revokeObjectURL(wURL);await new Promise(r=>setTimeout(r,150));return {blocked,inline:window.cspProbe===0,worker:wb,csp:violations.includes('connect-src')&&violations.includes('script-src-elem')};}''')
    assert result=={'blocked':[True,True],'inline':True,'worker':True,'csp':True},result;assert not any('forbidden' in x for x in requests),requests;ok('CSP blocks same-origin and cross-origin fetch, injected script and blob-worker fetch')
    image_probe=page.evaluate("""async()=>{const denied=[];const seen=[];const listener=e=>{if(e.effectiveDirective==='img-src')seen.push(e.blockedURI)};document.addEventListener('securitypolicyviolation',listener);try{for(const u of [location.origin+'/forbidden-image','https://example.invalid/forbidden-image']){const image=new Image();image.src=u;try{await image.decode();denied.push(false)}catch{denied.push(true)}}await new Promise(r=>setTimeout(r,150));return {denied,seen}}finally{document.removeEventListener('securitypolicyviolation',listener)}}""")
    assert image_probe['denied']==[True,True] and len(image_probe['seen'])>=2,image_probe
    assert not any('forbidden-image' in x for x in requests),requests
    ok('CSP still blocks same-origin and cross-origin network images')
    ctx.set_offline(True)
    page.locator('#files').set_input_files([{'name':'測試A.pdf','mimeType':'application/pdf','buffer':first},{'name':'<img onerror=alert(1)>.pdf','mimeType':'application/pdf','buffer':second}]);expect(page.locator('.page')).to_have_count(3,timeout=15000);assert page.locator('.name').last.inner_text()=='<img onerror=alert(1)>.pdf';assert page.locator('.page img').count()==0;ok('Offline import flow and filename rendered as text')
    if not a.fixture:
        expect(page.locator('.page canvas[data-rendered="true"]')).to_have_count(3,timeout=90000)
        assert page.locator('.page canvas').first.evaluate("c=>{const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;return Array.from(d).some((x,i)=>i%4!==3&&x<180)}")
        page.locator('.paper').first.dblclick();expect(page.locator('.page')).to_have_count(1);expect(page.locator('.page canvas[data-rendered="true"]')).to_have_count(1,timeout=30000);assert page.locator('.page canvas[data-rendered="true"]').evaluate('c=>Math.max(c.width,c.height)')>280
        page.locator('.paper').first.dblclick();expect(page.locator('.page')).to_have_count(3);expect(page.locator('.page canvas[data-rendered="true"]')).to_have_count(3,timeout=90000)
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
    expect(page.locator('#outputMeme')).to_be_visible()
    expect(page.locator('#outputMemeTitle')).to_have_text('這不是來了嗎')
    page.locator('#outputMemeClose').click();expect(page.locator('#outputMeme')).to_be_hidden()
    ok('Successful output meme and manual dismissal')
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
    if not a.fixture:
        # Real annotation compatibility and independent output inspection.
        writer=PdfWriter()
        for src_page in PdfReader(io.BytesIO(first)).pages:writer.add_page(src_page)
        target=writer.pages[0];N=NameObject
        def annotation(sub,extra):
            d=DictionaryObject({N('/Type'):N('/Annot'),N('/Subtype'):N(sub),N('/Rect'):ArrayObject([NumberObject(v) for v in (10,10,90,30)]),**extra})
            return writer._add_object(d)
        target[N('/Annots')]=ArrayObject([annotation('/Link',{N('/A'):DictionaryObject({N('/S'):N('/URI'),N('/URI'):TextStringObject('https://example.invalid/test')})}),annotation('/Text',{N('/Contents'):TextStringObject('TEST NOTE')})])
        buf=io.BytesIO();writer.write(buf)
        page.locator('#files').set_input_files({'name':'annotations.pdf','mimeType':'application/pdf','buffer':buf.getvalue()})
        expect(page.locator('#count')).to_contain_text('2 頁',timeout=20000)
        expect(page.locator('#status')).to_contain_text('相容性提醒')
        expect(page.locator('.page canvas[data-rendered="true"]')).to_have_count(2,timeout=90000)
        page.locator('#range').fill('1');page.locator('#selectRange').click()
        with page.expect_download() as d:page.locator('#extract').click()
        extracted=PdfReader(d.value.path());assert len(extracted.pages)==1
        anns=[x.get_object() for x in extracted.pages[0]['/Annots']]
        assert len(anns)==2 and '/A' not in anns[0] and '/Dest' not in anns[0] and anns[1]['/Contents']=='TEST NOTE'
        page.once('dialog',lambda dialog:dialog.accept());page.locator('#reset').click();expect(page.locator('#status')).to_contain_text('處理引擎就緒',timeout=15000);assert page.locator('.page').count()==0
        ok('Real ordinary annotated PDF import, render, export and inactive links verified independently')
        bulk=pdf([(210+i,310,0) for i in range(55)])
        page.locator('#files').set_input_files({'name':'bulk.pdf','mimeType':'application/pdf','buffer':bulk});expect(page.locator('#count')).to_contain_text('55 頁',timeout=20000);expect(page.locator('.page')).to_have_count(10)
        for n in [20,30,50,10]:
            page.locator('#pageSize').select_option(str(n));expect(page.locator('.page')).to_have_count(n)
        page.locator('.page').first.drag_to(page.locator('#dropNext'));expect(page.locator('#viewCount')).to_contain_text('11–20 / 55');assert page.locator('.page').first.locator('.paper small').inner_text()=='0°'
        page.locator('#range').fill('11');page.locator('#selectRange').click()
        with page.expect_download() as d:page.locator('#extract').click()
        assert int(PdfReader(d.value.path()).pages[0].mediabox.width)==210
        page.locator('#viewPrev').click();expect(page.locator('#viewCount')).to_contain_text('1–10 / 55');page.locator('#all').click();expect(page.locator('#count')).to_contain_text('已選 55 頁')
        page.once('dialog',lambda dialog:dialog.accept());page.locator('#reset').click();expect(page.locator('#status')).to_contain_text('處理引擎就緒',timeout=15000);assert page.locator('.page').count()==0
        ok('10/20/30/50 page limits, cross-group drag and actual output order, global selection')
    assert not errors,errors;assert all(x in ['/','/favicon.ico'] for x in requests),requests;ok('No additional network requests to test server during operations')
    ctx.set_offline(False)
    if missing:
        page.goto(url+'/missing');expect(page.locator('#status')).to_contain_text('引擎尚未建置',timeout=15000);assert page.locator('#pick').is_disabled() and page.locator('#merge').is_disabled();ok('Missing-engine failure closes all import and export controls')
    if not a.fixture:
        # Regression gate: the actual downloaded HTML must work when double-clicked.
        # Use a fresh context with network offline and no security-bypass switches.
        local=browser.new_context(accept_downloads=True,viewport={'width':1160,'height':920})
        local.set_offline(True)
        lp=local.new_page(); local_errors=[]; local_warnings=[]; external=[]
        lp.on('pageerror',lambda e:local_errors.append(str(e)))
        lp.on('console',lambda m:local_warnings.append(m.text) if m.type in ('error','warning') else None)
        lp.on('request',lambda r:external.append(r.url) if r.url.startswith(('http://','https://','ws://','wss://')) else None)
        try:
            lp.goto((ROOT/'dist/index.html').resolve().as_uri())
            assert lp.url.startswith('file:'),lp.url
            expect(lp.locator('#status')).to_contain_text('處理引擎就緒。',timeout=15000)
            check_favicon(lp);ok('Embedded PNG favicon decodes in offline file:// mode')
            lp.locator('#files').set_input_files([{'name':'local-a.pdf','mimeType':'application/pdf','buffer':first},{'name':'local-b.pdf','mimeType':'application/pdf','buffer':second}])
            expect(lp.locator('.page')).to_have_count(3,timeout=15000)
            expect(lp.locator('.page canvas[data-rendered="true"]')).to_have_count(3,timeout=90000)
            assert lp.locator('.page canvas').first.evaluate("c=>{const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;return Array.from(d).some((x,i)=>i%4!==3&&x<180)}")
            lp.locator('.paper').first.dblclick()
            expect(lp.locator('.page')).to_have_count(1)
            expect(lp.locator('.page canvas[data-rendered="true"]')).to_have_count(1,timeout=30000)
            assert lp.locator('.page canvas[data-rendered="true"]').evaluate('c=>Math.max(c.width,c.height)')>280
            lp.locator('.paper').first.dblclick()
            expect(lp.locator('.page canvas[data-rendered="true"]')).to_have_count(3,timeout=90000)
            lp.locator('.page').first.get_by_role('button',name='旋轉 90 度：工作區第 1 頁').click()
            expect(lp.locator('.page').first.locator('canvas[data-rendered="true"]')).to_have_count(1,timeout=30000)
            assert lp.locator('.page').first.locator('canvas').evaluate('c=>c.width>c.height')
            with lp.expect_download() as d: lp.locator('#merge').click()
            result=PdfReader(d.value.path())
            assert len(result.pages)==3 and result.pages[0].rotation==90
            lp.once('dialog',lambda dialog:dialog.accept());lp.locator('#reset').click();expect(lp.locator('#status')).to_contain_text('處理引擎就緒',timeout=15000)
            lp.locator('#files').set_input_files({'name':'local-annotations.pdf','mimeType':'application/pdf','buffer':buf.getvalue()})
            expect(lp.locator('#status')).to_contain_text('相容性提醒',timeout=20000)
            expect(lp.locator('.page canvas[data-rendered="true"]')).to_have_count(2,timeout=90000)
            with lp.expect_download() as d:lp.locator('#merge').click()
            local_anns=[x.get_object() for x in PdfReader(d.value.path()).pages[0]['/Annots']]
            assert len(local_anns)==2 and '/A' not in local_anns[0] and local_anns[1]['/Contents']=='TEST NOTE'
            assert not local_errors,local_errors
            assert not external,external
            assert not any('cross-origin redirects' in x or 'PDF PREVIEW FAILURE' in x for x in local_warnings),local_warnings
            ok('Actual file:// HTML, offline thumbnails, double-click, rotation, PDF download and no external requests')
        except Exception:
            print('FILE MODE DIAGNOSTIC:',browser.version,lp.url,flush=True)
            print('FILE MODE PAGE ERRORS:',repr(local_errors)[:4000],flush=True)
            print('FILE MODE CONSOLE:',repr(local_warnings)[:8000],flush=True)
            raise
        finally:
            local.close()
    browser.close()
finally:server.shutdown()
print(f'{len(checks)} checks passed; mode={"UI TEST FIXTURE (not PDF engine)" if a.fixture else "REAL ENGINE"}.')
