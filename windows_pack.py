    return titles

def browser_process_target(path):
    # Windows CI can lack a visible interactive desktop. As an alternative to
    # a matching window title, require the actual relocated HTML path in the
    # command line of a browser process. Then run the real offline browser test.
    command = r"[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); Get-CimInstance Win32_Process | Where-Object {$_.Name -match '^(msedge|chrome|firefox|brave|opera|iexplore)\.exe$'} | Select-Object Name,CommandLine | ConvertTo-Json -Compress"
    try:
        r=subprocess.run(['pwsh','-NoProfile','-NonInteractive','-Command',command],capture_output=True,encoding='utf-8',timeout=8,check=True)
        data=json.loads(r.stdout.strip() or '[]'); data=[data] if isinstance(data,dict) else data
        expected=str(path).replace('\\','/').casefold(); uri=path.as_uri().casefold()
        for row in data or []:
            cmd=unquote(row.get('CommandLine') or '').replace('\\','/').casefold()
            if expected in cmd or unquote(uri) in cmd: return True
    except (OSError,subprocess.SubprocessError,ValueError,AttributeError):
        pass
    return False

def verify_native_launch(folder, unrelated):
    # Move the actual, unmodified package into a directory with spaces and CJK.
    moved=folder.parent/'搬移測試 另一個位置'; shutil.copytree(folder,moved)
    assert sha(moved/'index.html')==sha(folder/'index.html')
    text=(moved/'index.html').read_text(encoding='utf-8')
    title=html.unescape(re.search(r'<title>(.*?)</title>',text,re.S|re.I).group(1)).strip()
    assert title and not any(title in t for t in window_titles()), 'Test browser already showing target title'
    p=subprocess.Popen([str(moved/EXE)],cwd=unrelated)
    try:
        code=p.wait(timeout=25)
    except subprocess.TimeoutExpired:
        p.kill();p.wait();raise RuntimeError('Launcher timed out (possibly Windows error dialog)')
    assert code==0, f'ShellExecuteExW failed: launcher exit code {code}'
    # Do not treat a successful ShellExecute return as proof on its own.
    # A CI browser may run without a visible window; accept a verified browser
    # process with the exact relocated path, and independently test the page.
    evidence=False
    for i in range(40):
        titles=window_titles()
        if any(title in t for t in titles): return moved, 'matching browser window title observed'
        if i in (0,5,15,30) and not evidence:
            evidence=browser_process_target(moved/'index.html')
        if evidence and i>=5: return moved, 'relocated HTML path observed in browser process'
        time.sleep(0.5)
    raise RuntimeError('Shell accepted launch, but no target window or browser process evidence was observed. Window titles: '+repr(window_titles())[:1500])

def verify_windows_pdf(folder):
    from playwright.sync_api import sync_playwright, expect
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject, DictionaryObject, DecodedStreamObject
    import io
    def make_pdf(sizes):
        w=PdfWriter(); out=io.BytesIO()
        for width,height in sizes:
            page=w.add_blank_page(width,height)
            page[NameObject('/Resources')]=DictionaryObject()
            stream=DecodedStreamObject();stream.set_data(b'0 0 0 rg 20 20 80 30 re f')
            page[NameObject('/Contents')]=w._add_object(stream)
        w.write(out);return out.getvalue()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True)
        ctx=browser.new_context(accept_downloads=True,viewport={'width':1160,'height':920},offline=True)
        page=ctx.new_page(); errors=[]; requests=[]; console=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('request',lambda r:requests.append(r.url) if r.url.startswith(('http:','https:','ws:','wss:')) else None)
        page.on('console',lambda m:console.append(m.text) if m.type in ('error','warning') else None)
        try:
            page.goto((folder/'index.html').resolve().as_uri());expect(page.locator('#status')).to_contain_text('處理引擎就緒。',timeout=15000)
            page.locator('#files').set_input_files([{'name':'a.pdf','mimeType':'application/pdf','buffer':make_pdf([(210,310),(220,320)])},{'name':'b.pdf','mimeType':'application/pdf','buffer':make_pdf([(230,330)])}])
            c=page.locator('.page canvas[data-rendered="true"]');expect(c).to_have_count(3,timeout=90000)
            assert c.first.evaluate("c=>{const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;return Array.from(d).some((x,i)=>i%4!==3&&x<180)}")
            page.locator('.paper').first.dblclick();expect(c).to_have_count(1,timeout=30000);assert c.evaluate('c=>Math.max(c.width,c.height)')>280
            page.locator('.paper').first.dblclick();expect(c).to_have_count(3,timeout=90000)
            page.locator('.page').first.get_by_role('button',name='旋轉 90 度：工作區第 1 頁').click();expect(c).to_have_count(3,timeout=90000)
            assert c.first.evaluate('c=>c.width>c.height')
            with page.expect_download() as d:page.locator('#merge').click()
            result=PdfReader(d.value.path());assert len(result.pages)==3 and result.pages[0].rotation==90
            expect(page.locator('#outputMemeTitle')).to_have_text('這不是來了嗎');expect(page.locator('#outputMeme')).to_be_visible();page.locator('#outputMemeClose').click()
            assert not errors,errors; assert not requests,requests
            assert not any('PDF PREVIEW FAILURE' in x or 'cross-origin redirects' in x for x in console),console
        except Exception:
            print('WINDOWS PDF DIAGNOSTIC:',repr(errors)[:3000],repr(console)[:5000],flush=True);raise
        finally:ctx.close();browser.close()

def main():
    if os.name!='nt' or not __debug__: raise RuntimeError('Final packaging requires a real Windows runner with assertions enabled')
    records=verify_hashes(RELEASE)
    assert 'index.html' in records and 'icon.ico' in records and 'TEST-RESULTS.txt' in records
    assert not any(n.lower().endswith(('.exe','.lnk','.cmd','.bat','.ps1')) for n in records)
    with tempfile.TemporaryDirectory(prefix='pdf-launcher-') as td:
        root=Path(td);work=root/'build';work.mkdir();folder=root/'tested-package';shutil.copytree(RELEASE,folder)
        expected=build_native(work,folder);validate_icon(folder/EXE,expected);print('PASS: Native x64 executable and all four embedded icon resources extracted by Windows Shell',flush=True)
        moved,evidence=verify_native_launch(folder,work);print('PASS: Actual moved-folder launcher, unrelated working directory: '+evidence,flush=True)
        verify_windows_pdf(moved);print('PASS: Real Windows offline file:// PDF import, thumbnail, zoom, rotation, export and success meme',flush=True)
        # Ensure Linux-tested HTML and documents were not replaced during Windows build.
        for n,digest in records.items():
            if sha(folder/n)!=digest or sha(moved/n)!=digest: raise RuntimeError('Artifact modified during Windows testing: '+n)
        assert sha(folder/EXE)==sha(moved/EXE)
        report=folder/'TEST-RESULTS.txt'
        report.write_text(report.read_text(encoding='utf-8')+'\n\nWindows package gate passed: '+dt.datetime.now(dt.timezone.utc).isoformat()+'\nPASS: Native x64 launcher and embedded 16/32/48/64 icons; Windows Shell extraction.\nPASS: Native launch after relocation, from unrelated working directory: '+evidence+'.\nPASS: Actual Windows offline Chromium file-mode PDF preview, rotation, export and meme.\nThis is not a security certification or an Authenticode signature.\n',encoding='utf-8')
        (folder/'Windows-啟動說明.txt').write_text('請完整解壓縮後，雙擊 PDF大殺器.exe。\n它是原生 Windows x64 啟動程式，使用自身資料夾的 index.html，並交由 Windows 預設瀏覽器開啟。\n彩虹貓圖示已內嵌在 EXE；不需要另外建立捷徑。\n請保留 index.html 與 EXE 在同一資料夾。可直接開啟 index.html 作為備用。\nEXE 未經 Authenticode 簽章。如機關或 Windows 安全政策禁止執行，請勿解除限制，應由資訊人員審核。\n原有資安審查與核准仍必要。\n',encoding='utf-8-sig')
        write_hashes(folder);verify_hashes(folder)
        shutil.rmtree(RELEASE);shutil.copytree(folder,RELEASE);verify_hashes(RELEASE)
        print('PASS: Final package hashes and inventory; only now eligible for upload.',flush=True)

def native_preflight():
    if os.name!='nt' or not __debug__: raise RuntimeError('Native preflight requires Windows and assertions')
    # Reuse exactly the embedded branding source used by build.cjs, not a test icon.
    template=(ROOT/'src'/'index.template.html').read_text(encoding='utf-8')
    match=re.search(r'<link rel="icon" type="image/png" sizes="64x64" href="data:image/png;base64,([A-Za-z0-9+/=]+)">', template)
    if not match: raise RuntimeError('Missing embedded branded PNG in template')
    png=base64.b64decode(match.group(1), validate=True)
    ico=struct.pack('<HHHBBBBHHII',0,1,1,64,64,0,0,1,32,len(png),22)+png
    with tempfile.TemporaryDirectory(prefix='pdf-native-preflight-') as td:
        root=Path(td); work=root/'build';work.mkdir();folder=root/'output';folder.mkdir()
        (folder/'icon.ico').write_bytes(ico)
        expected=build_native(work,folder)
        validate_icon(folder/EXE,expected)
        print('PASS: Native x64 compilation, PE hardening and Windows icon extraction. Preflight only; no release artifact.',flush=True)

if __name__=='__main__':
    if sys.argv[1:]==['--native-preflight']: native_preflight()
    elif not sys.argv[1:]: main()
    else: raise SystemExit('Usage: windows_pack.py [--native-preflight]')
