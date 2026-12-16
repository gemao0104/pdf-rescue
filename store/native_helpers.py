"""Build and validate the Windows-only portable launcher on the GitHub Windows runner.
The end-user does not run this script; the final artifact contains only the compiled launcher,
HTML, icon and review documents. No registry, policy or default-browser changes.
"""
from __future__ import annotations
import ctypes as C
import base64
import sys
import locale
import datetime as dt
import hashlib
import html
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import time
from urllib.parse import unquote
import zlib

ROOT = Path(__file__).resolve().parent
RELEASE = ROOT / 'release'
# ASCII-only internal MSIX executable name; Store display name is independent.
EXE = 'PDFToolman.exe'

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def write_hashes(folder):
    files = sorted(p for p in folder.iterdir() if p.name != 'SHA256SUMS')
    if any(not p.is_file() or p.is_symlink() for p in files):
        raise RuntimeError('Unexpected non-regular file in package')
    (folder / 'SHA256SUMS').write_bytes(('\n'.join(f'{sha(p)}  {p.name}' for p in files)+'\n').encode('utf-8'))

def verify_hashes(folder):
    records = {}
    for line in (folder / 'SHA256SUMS').read_text(encoding='utf-8').splitlines():
        digest, sep, name = line.partition('  ')
        if not sep or not re.fullmatch('[0-9a-f]{64}', digest) or name in records or not name or name in ('.','..','SHA256SUMS') or any(c in name for c in '/\\:'):
            raise RuntimeError('Invalid checksum record')
        records[name] = digest
    actual = {p.name for p in folder.iterdir() if p.name != 'SHA256SUMS'}
    if actual != records.keys():
        raise RuntimeError('Package inventory mismatch')
    for name, digest in records.items():
        p=folder/name
        if not p.is_file() or p.is_symlink() or sha(p) != digest:
            raise RuntimeError('Checksum mismatch: '+name)
    return records

# Decode the existing icon's small, noninterlaced 8-bit RGBA PNG, then create
# conventional uncompressed multi-size Windows icons. No new dependencies.
def decode_icon(ico):
    if len(ico)<22 or struct.unpack_from('<HHH',ico)!=(0,1,1):
        raise RuntimeError('Expected one branded PNG icon')
    size, offset=struct.unpack_from('<II',ico,14)
    png=ico[offset:offset+size]
    if offset!=22 or len(png)!=size or offset+size!=len(ico) or png[:8]!=b'\x89PNG\r\n\x1a\n':
        raise RuntimeError('Invalid icon PNG')
    pos=8; data=[]; dims=None; ended=False
    while pos+12<=len(png):
        n=struct.unpack_from('>I',png,pos)[0]; tag=png[pos+4:pos+8]; end=pos+8+n
        if end+4>len(png): raise RuntimeError('Truncated PNG')
        b=png[pos+8:end]
        if zlib.crc32(tag+b)!=struct.unpack_from('>I',png,end)[0]: raise RuntimeError('PNG CRC mismatch')
        pos=end+4
        if tag==b'IHDR':
            if dims is not None or len(b)!=13: raise RuntimeError('Bad IHDR')
            w,h,depth,typ,comp,filt,inter=struct.unpack('>IIBBBBB',b)
            if (w,h,depth,typ,comp,filt,inter)!=(64,64,8,6,0,0,0): raise RuntimeError('Unexpected icon encoding')
            dims=(w,h)
        elif tag==b'IDAT': data.append(b)
        elif tag==b'IEND': ended=True; break
    if not ended or dims is None or not data or pos!=len(png): raise RuntimeError('Incomplete PNG')
    w,h=dims; stride=w*4; expected=h*(stride+1)
    dec=zlib.decompressobj(); raw=dec.decompress(b''.join(data),expected+1)
    if len(raw)!=expected or not dec.eof or dec.unused_data or dec.unconsumed_tail: raise RuntimeError('Unexpected PNG data size')
    rows=[]; prev=bytearray(stride)
    for y in range(h):
        p=y*(stride+1); f=raw[p]; row=bytearray(raw[p+1:p+1+stride])
        if f>4: raise RuntimeError('PNG filter not supported')
        for x in range(stride):
            a=row[x-4] if x>=4 else 0; b=prev[x]; c=prev[x-4] if x>=4 else 0
            if f==1: k=a
            elif f==2: k=b
            elif f==3: k=(a+b)//2
            elif f==4:
                q=a+b-c; pa,pb,pc=abs(q-a),abs(q-b),abs(q-c); k=a if pa<=pb and pa<=pc else b if pb<=pc else c
            else: k=0
            row[x]=(row[x]+k)&255
        rows.append(bytes(row)); prev=row
    return rows

def multi_ico(original):
    rows=decode_icon(original); sizes=(16,32,48,64); entries=[]; blobs=[]
    offset=6+16*len(sizes)
    for n in sizes:
        pixels=bytearray(); mask=bytearray(); mask_stride=((n+31)//32)*4
        for y in reversed(range(n)):
            line=rows[(y*64)//n]; androw=bytearray(mask_stride)
            for x in range(n):
                i=((x*64)//n)*4; r,g,b,a=line[i:i+4]
                pixels.extend((b,g,r,a))
                if a==0: androw[x//8]|=1<<(7-x%8)
            mask.extend(androw)
        dib=struct.pack('<IiiHHIIiiII',40,n,n*2,1,32,0,len(pixels)+len(mask),0,0,0,0)+pixels+mask
        entries.append(struct.pack('<BBBBHHII',n,n,0,0,1,32,len(dib),offset)); blobs.append(dib); offset+=len(dib)
    return struct.pack('<HHH',0,1,len(sizes))+b''.join(entries)+b''.join(blobs)

def expected_html_header(path):
    data = path.read_bytes()
    if not data or len(data) > 64 * 1024 * 1024:
        raise RuntimeError('Unexpected HTML size')
    digest = hashlib.sha256(data).digest()
    return ('/* Generated from the tested HTML; do not edit. */\n'
            '#define EXPECTED_HTML_SIZE %dULL\n'
            'static const unsigned char EXPECTED_HTML_SHA256[32] = {%s};\n'
            % (len(data), ','.join('0x%02x' % b for b in digest)))


def verify_integrity_gate(folder):
    # Use a separate copy, so negative tests never modify release bytes.
    with tempfile.TemporaryDirectory(prefix='pdf-integrity-') as td:
        p = Path(td)
        shutil.copyfile(folder/EXE, p/EXE)
        original = (folder/'index.html').read_bytes()
        target = p/'index.html'
        def check(expected):
            result = subprocess.run([str(p/EXE), '--verify-only'], cwd=folder, timeout=15)
            if result.returncode != expected:
                raise RuntimeError(f'Integrity gate expected {expected}, got {result.returncode}')
        target.write_bytes(original); check(0)
        target.write_bytes(bytes([original[0]^1])+original[1:]); check(2)
        target.write_bytes(original+b'\n'); check(2)
        target.unlink(); check(2)
        target.write_bytes(original); check(0)
    print('PASS: Embedded HTML SHA-256 gate: original, same-size tamper, appended bytes, missing file, restored file',flush=True)

def build_native(work, folder):
    vswhere=Path(os.environ['ProgramFiles(x86)'])/'Microsoft Visual Studio/Installer/vswhere.exe'
    install=subprocess.check_output([str(vswhere),'-latest','-products','*','-requires','Microsoft.VisualStudio.Component.VC.Tools.x86.x64','-property','installationPath'],text=True).strip()
    if not install: raise RuntimeError('Visual Studio C++ tools not installed on runner')
    vcvars=Path(install)/'VC/Auxiliary/Build/vcvars64.bat'
    if not vcvars.is_file(): raise RuntimeError('vcvars64.bat missing')
    shutil.copyfile(ROOT/'launcher.c',work/'launcher.c')
    (work/'expected_html.h').write_text(expected_html_header(folder/'index.html'),encoding='ascii')
    (work/'launcher.ico').write_bytes(multi_ico((folder/'icon.ico').read_bytes()))
    (work/'launcher.rc').write_text('101 ICON "launcher.ico"\n1 24 "launcher.manifest"\n',encoding='ascii')
    (work/'launcher.manifest').write_text('''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
 <assemblyIdentity version="3.1.0.0" processorArchitecture="amd64" name="PDFRescue.PortableLauncher" type="win32"/>
 <description>PDF Rescue local HTML launcher</description>
 <trustInfo xmlns="urn:schemas-microsoft-com:asm.v3"><security><requestedPrivileges><requestedExecutionLevel level="asInvoker" uiAccess="false"/></requestedPrivileges></security></trustInfo>
</assembly>''',encoding='ascii')
    # Build-only batch script. Keep compiler and linker hardening explicit.
    # Each stage has its own marker, exit code, and full diagnostic output.
    steps = [
        ('Visual Studio environment', f'call "{vcvars}"'),
        ('Resource compiler', 'rc.exe /nologo /fo launcher.res launcher.rc'),
        ('C compiler', 'cl.exe /nologo /c /TC /std:c17 /W4 /WX /O2 /MT /utf-8 /DUNICODE /D_UNICODE /GS /guard:cf /Folauncher.obj launcher.c'),
        ('Linker', 'link.exe /nologo /MACHINE:X64 /SUBSYSTEM:WINDOWS /OUT:launcher.exe /MANIFEST:NO /DYNAMICBASE /NXCOMPAT /HIGHENTROPYVA /CETCOMPAT /GUARD:CF launcher.obj launcher.res shell32.lib user32.lib ole32.lib bcrypt.lib'),
    ]
    lines = ['@echo off', 'setlocal']
    for stage, command in steps:
        lines += [f'echo === {stage} ===', command,
                  'set "stage_rc=%errorlevel%"',
                  f'echo === {stage} exit=%stage_rc% ===',
                  'if not "%stage_rc%"=="0" exit /b %stage_rc%']
    lines += ['exit /b 0']
    (work/'compile.cmd').write_bytes(('\r\n'.join(lines)+'\r\n').encode('ascii'))
    result = subprocess.run(['cmd.exe','/d','/c','compile.cmd'], cwd=work,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            timeout=180)
    output = result.stdout.decode(locale.getpreferredencoding(False), errors='replace')
    print(output, flush=True)
    if result.returncode:
        raise RuntimeError(f'Native compiler pipeline failed ({result.returncode}); see the stage and compiler diagnostics above')
    for filename in ('launcher.res','launcher.obj','launcher.exe'):
        if not (work/filename).is_file() or not (work/filename).stat().st_size:
            raise RuntimeError('Missing compiler output: '+filename)
    shutil.copyfile(work/'launcher.exe',folder/EXE)
    return (work/'launcher.ico').read_bytes()

def verify_pe(exe):
    data=exe.read_bytes()
    if len(data)<64 or data[:2]!=b'MZ': raise RuntimeError('Invalid DOS header')
    offset=struct.unpack_from('<I',data,60)[0]
    if offset+24+72>len(data) or data[offset:offset+4]!=b'PE\0\0': raise RuntimeError('Invalid PE header')
    if struct.unpack_from('<H',data,offset+4)[0]!=0x8664: raise RuntimeError('Not a native x64 PE')
    opt=offset+24
    if struct.unpack_from('<H',data,opt)[0]!=0x20b or struct.unpack_from('<H',data,opt+68)[0]!=2:
        raise RuntimeError('Not a PE32+ Windows GUI executable')
    flags=struct.unpack_from('<H',data,opt+70)[0]
    # IMAGE_DLLCHARACTERISTICS_HIGH_ENTROPY_VA, DYNAMIC_BASE, NX_COMPAT, GUARD_CF
    if flags & 0x4160 != 0x4160: raise RuntimeError('Missing native hardening flags')

def validate_shell_icons(extract, destroy, path, last_error, clear_error):
    """Check the default icon group and both shell sizes independently.

    The combined call may count both returned handles. Never infer an icon
    failure from the combined count alone. Each single-size call must succeed.
    """
    clear_error(0)
    groups=extract(str(path),-1,None,None,0)
    err=last_error()
    print(f'ICON DIAGNOSTIC: group count={groups}; last_error={err}',flush=True)
    if groups!=1:
        raise RuntimeError(f'Expected exactly one shell icon group; got {groups}; last_error={err}')
    # Keep a diagnostic of the old combined call, but do not use its ambiguous
    # count to decide whether two handles were returned correctly.
    big=C.c_void_p(); small=C.c_void_p()
    try:
        clear_error(0)
        combined=extract(str(path),0,C.byref(big),C.byref(small),1)
        err=last_error()
        print(f'ICON DIAGNOSTIC: combined count={combined}; large={bool(big.value)}; small={bool(small.value)}; last_error={err}',flush=True)
    finally:
        for value in {big.value,small.value}-{None}:
            destroy(C.c_void_p(value))
    for kind in ('large','small'):
        handle=C.c_void_p()
        try:
            clear_error(0)
            count=extract(str(path),0,C.byref(handle) if kind=='large' else None,
                          C.byref(handle) if kind=='small' else None,1)
            err=last_error()
            print(f'ICON DIAGNOSTIC: {kind} count={count}; handle={bool(handle.value)}; last_error={err}',flush=True)
            if count!=1 or not handle.value:
                raise RuntimeError(f'Windows Shell {kind} icon extraction failed: count={count}; handle={bool(handle.value)}; last_error={err}')
        finally:
            if handle.value: destroy(handle)
    print('PASS: Windows Shell independently extracted the default large and small icons',flush=True)

def validate_icon(exe, expected):
    verify_pe(exe)
    from ctypes import wintypes as W
    k=C.WinDLL('kernel32',use_last_error=True); shell=C.WinDLL('shell32',use_last_error=True); user=C.WinDLL('user32',use_last_error=True)
    k.LoadLibraryExW.argtypes=[W.LPCWSTR,W.HANDLE,W.DWORD]; k.LoadLibraryExW.restype=W.HMODULE
    k.FreeLibrary.argtypes=[W.HMODULE]; k.FreeLibrary.restype=W.BOOL
    k.FindResourceW.argtypes=[W.HMODULE,C.c_void_p,C.c_void_p]; k.FindResourceW.restype=W.HANDLE
    k.SizeofResource.argtypes=[W.HMODULE,W.HANDLE]; k.SizeofResource.restype=W.DWORD
    k.LoadResource.argtypes=[W.HMODULE,W.HANDLE]; k.LoadResource.restype=W.HANDLE
    k.LockResource.argtypes=[W.HANDLE]; k.LockResource.restype=C.c_void_p
    mod=k.LoadLibraryExW(str(exe),None,0x2|0x20) # data/image resources only; no code execution
    if not mod: raise C.WinError(C.get_last_error())
    def resource(name,kind):
        r=k.FindResourceW(mod,C.c_void_p(name),C.c_void_p(kind))
        if not r: raise C.WinError(C.get_last_error())
        n=k.SizeofResource(mod,r); h=k.LoadResource(mod,r); ptr=k.LockResource(h)
        if not n or not ptr: raise RuntimeError('Invalid PE resource')
        return C.string_at(ptr,n)
    try:
        group=resource(101,14)
        assert struct.unpack_from('<HHH',group)==(0,1,4)
        assert len(group)==6+14*4
        for i in range(4):
            g=struct.unpack_from('<BBBBHHIH',group,6+i*14)
            e=struct.unpack_from('<BBBBHHII',expected,6+i*16)
            assert g[:7]==e[:7] and resource(g[7],3)==expected[e[7]:e[7]+e[6]], 'Embedded icon resource mismatch'
        assert b'asInvoker' in resource(1,24)
        print('PASS: PE icon group and all four embedded resource bytes match the source ICO; asInvoker manifest verified',flush=True)
    finally: k.FreeLibrary(mod)
    shell.ExtractIconExW.argtypes=[W.LPCWSTR,C.c_int,C.POINTER(W.HANDLE),C.POINTER(W.HANDLE),W.UINT];shell.ExtractIconExW.restype=W.UINT
    user.DestroyIcon.argtypes=[W.HANDLE];user.DestroyIcon.restype=W.BOOL
    validate_shell_icons(shell.ExtractIconExW,user.DestroyIcon,exe.resolve(),C.get_last_error,C.set_last_error)

def window_titles():
    from ctypes import wintypes as W
    user=C.WinDLL('user32',use_last_error=True)
    cbtype=C.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
    user.EnumWindows.argtypes=[cbtype,W.LPARAM]; user.EnumWindows.restype=W.BOOL
    user.GetWindowTextLengthW.argtypes=[W.HWND];user.GetWindowTextLengthW.restype=C.c_int
    user.GetWindowTextW.argtypes=[W.HWND,W.LPWSTR,C.c_int];user.GetWindowTextW.restype=C.c_int
    user.IsWindowVisible.argtypes=[W.HWND];user.IsWindowVisible.restype=W.BOOL
    titles=[]
    @cbtype
    def cb(hwnd,_):
        if user.IsWindowVisible(hwnd):
            n=user.GetWindowTextLengthW(hwnd)
            if n:
                b=C.create_unicode_buffer(n+1);user.GetWindowTextW(hwnd,b,n+1);titles.append(b.value)
        return True
    user.EnumWindows(cb,0)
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
        verify_integrity_gate(folder)
        moved,evidence=verify_native_launch(folder,work);print('PASS: Actual moved-folder launcher, unrelated working directory: '+evidence,flush=True)
        verify_windows_pdf(moved);print('PASS: Real Windows offline file:// PDF import, thumbnail, zoom, rotation, export and success meme',flush=True)
        # Ensure Linux-tested HTML and documents were not replaced during Windows build.
        for n,digest in records.items():
            if sha(folder/n)!=digest or sha(moved/n)!=digest: raise RuntimeError('Artifact modified during Windows testing: '+n)
        assert sha(folder/EXE)==sha(moved/EXE)
        report=folder/'TEST-RESULTS.txt'
        report.write_text(report.read_text(encoding='utf-8')+'\n\nWindows package gate passed: '+dt.datetime.now(dt.timezone.utc).isoformat()+'\nPASS: Native x64 launcher and embedded 16/32/48/64 icons; Windows Shell extraction.\nPASS: Native launch after relocation, from unrelated working directory: '+evidence+'.\nPASS: Actual Windows offline Chromium file-mode PDF preview, rotation, export and meme.\nPASS: Embedded HTML SHA-256 integrity gate rejected same-size changes, appended data and missing HTML.\nThis is not a security certification or an Authenticode signature.\n',encoding='utf-8')
        (folder/'Windows-啟動說明.txt').write_text('請完整解壓縮後，雙擊 PDF大殺器.exe。\n它是原生 Windows x64 啟動程式，使用自身資料夾的 index.html，並交由 Windows 預設瀏覽器開啟。\n彩虹貓圖示已內嵌在 EXE；不需要另外建立捷徑。\n請保留 index.html 與 EXE 在同一資料夾。EXE 會驗證建置時內嵌的 HTML SHA-256；直接開啟 index.html 不會經過此驗證。\nEXE 未經 Authenticode 簽章。如機關或 Windows 安全政策禁止執行，請勿解除限制，應由資訊人員審核。\n原有資安審查與核准仍必要。\n',encoding='utf-8-sig')
        (folder/'SIGNATURE-STATUS.json').write_text(json.dumps({'authenticode':'unsigned','html_sha256':sha(folder/'index.html'),'launcher_sha256':sha(folder/EXE)},indent=2)+'\n',encoding='utf-8')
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
        (folder/'index.html').write_bytes(b'<!doctype html><title>Integrity preflight</title>')
        expected=build_native(work,folder)
        validate_icon(folder/EXE,expected)
        verify_integrity_gate(folder)
        print('PASS: Native x64 compilation, PE hardening and Windows icon extraction. Preflight only; no release artifact.',flush=True)

if __name__=='__main__':
    if sys.argv[1:]==['--native-preflight']: native_preflight()
    elif not sys.argv[1:]: main()
    else: raise SystemExit('Usage: windows_pack.py [--native-preflight]')
