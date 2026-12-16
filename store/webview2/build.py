"""Phase 2, run on a clean x64 Windows runner from the repository root."""
from pathlib import Path
import base64, hashlib,io,os,shutil,sys,subprocess,tempfile,zipfile,argparse,json
from xml.etree import ElementTree as ET
from pypdf import PdfWriter,PdfReader
from transform import prepare
import network_check
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import package_store as pkg
import native_helpers as native
SDK='1.0.3650.58'

def probe():
    w=PdfWriter()
    for width in [216,320]:w.add_blank_page(width,height=420)
    stream=io.BytesIO();w.write(stream)
    s=(HERE/'probe.js').read_text(encoding='utf8').replace('TEST_PDF',base64.b64encode(stream.getvalue()).decode())
    return 'static constexpr wchar_t Probe[]=LR"probe('+s+')probe";\n'

def validate_dpi(raw):
    root=ET.fromstring(raw)
    ns={'v3':'urn:schemas-microsoft-com:asm.v3','old':'http://schemas.microsoft.com/SMI/2005/WindowsSettings','new':'http://schemas.microsoft.com/SMI/2016/WindowsSettings'}
    ws,=root.findall('v3:application/v3:windowsSettings',ns)
    if ws.findtext('old:dpiAware',namespaces=ns)!='true/pm' or ws.findtext('new:dpiAwareness',namespaces=ns)!='PerMonitorV2,PerMonitor':
        raise ValueError('Unexpected DPI policy')
    level,=root.findall('.//v3:requestedExecutionLevel',ns)
    if level.get('level')!='asInvoker' or level.get('uiAccess')!='false':
        raise ValueError('Unexpected execution policy')

def compile_host(work,stage,sdk):
    vs=Path(os.environ['ProgramFiles(x86)'])/'Microsoft Visual Studio/Installer/vswhere.exe'
    path=subprocess.check_output([str(vs),'-latest','-products','*','-requires','Microsoft.VisualStudio.Component.VC.Tools.x86.x64','-property','installationPath'],text=True).strip()
    vc=Path(path)/'VC/Auxiliary/Build/vcvars64.bat'
    if not vc.is_file():raise RuntimeError('VS x64 build tools missing')
    inc=sdk/'build/native/include'
    lib=sdk/'build/native/x64/WebView2LoaderStatic.lib'
    if not lib.exists() or not (inc/'WebView2.h').exists():raise RuntimeError('Missing WebView2 native SDK')
    for name in ['gate.c','window.cpp']:shutil.copyfile(HERE/name,work/name)
    (work/'probe.h').write_bytes(probe().encode())
    (work/'expected_html.h').write_text(native.expected_html_header(stage/'index.html'),encoding='ascii')
    icon=native.multi_ico((work/'icon.ico').read_bytes())
    (work/'launcher.ico').write_bytes(icon)
    (work/'launcher.rc').write_text('101 ICON "launcher.ico"\n1 24 "launcher.manifest"\n',encoding='ascii')
    (work/'launcher.manifest').write_text('''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
<assemblyIdentity version="4.0.0.0" processorArchitecture="amd64" name="GEMAO.PDFToolman" type="win32"/>
<trustInfo xmlns="urn:schemas-microsoft-com:asm.v3"><security><requestedPrivileges><requestedExecutionLevel level="asInvoker" uiAccess="false"/></requestedPrivileges></security></trustInfo>
<application xmlns="urn:schemas-microsoft-com:asm.v3">
  <windowsSettings>
    <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true/pm</dpiAware>
    <dpiAwareness xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">PerMonitorV2,PerMonitor</dpiAwareness>
  </windowsSettings>
</application>
</assembly>''',encoding='ascii')
    validate_dpi((work/'launcher.manifest').read_bytes())
    flags='/nologo /c /O2 /MT /utf-8 /DUNICODE /D_UNICODE /GS /guard:cf /D_WIN32_WINNT=0x0A00'
    commands=['@echo off',f'call "{vc}"','rc.exe /nologo /fo launcher.res launcher.rc',
      f'cl.exe {flags} /TC /std:c17 /W4 /WX gate.c',
      f'cl.exe {flags} /TP /EHsc /std:c++17 /W4 /I"{inc}" window.cpp',
      f'link.exe /nologo /MACHINE:X64 /SUBSYSTEM:WINDOWS /OUT:PDFToolman.exe /MANIFEST:NO /DYNAMICBASE /NXCOMPAT /HIGHENTROPYVA /CETCOMPAT /GUARD:CF gate.obj window.obj launcher.res "{lib}" shell32.lib user32.lib ole32.lib oleaut32.lib bcrypt.lib shlwapi.lib comdlg32.lib advapi32.lib version.lib uuid.lib gdi32.lib']
    (work/'compile.cmd').write_bytes((commands[0]+'\r\n'+'\r\nif errorlevel 1 exit /b 1\r\n'.join(commands[1:])+'\r\nexit /b %errorlevel%\r\n').encode('ascii'))
    subprocess.run(['cmd.exe','/d','/c','compile.cmd'],cwd=work,check=True,timeout=240)
    shutil.copyfile(work/native.EXE,stage/native.EXE)
    if (work/'launcher.manifest').read_bytes() not in (stage/native.EXE).read_bytes():
        raise RuntimeError('Missing embedded DPI manifest bytes')
    print('PASS embedded manifest matches PerMonitorV2 configuration')
    native.validate_icon(stage/native.EXE,icon)
    native.verify_integrity_gate(stage)

def check_output(folder):
    merged=PdfReader(folder/'probe.pdf')
    assert [int(p.mediabox.width) for p in merged.pages]==[216,320]
    assert merged.metadata.creator=='PDF Toolman 4.0'
    with zipfile.ZipFile(folder/'probe.zip') as z:
        assert z.testzip() is None and len(z.namelist())==2
        for i,name in enumerate(sorted(z.namelist())):
            part=PdfReader(io.BytesIO(z.read(name)))
            assert len(part.pages)==1 and int(part.pages[0].mediabox.width)==[216,320][i]
    print('PASS merge, split ZIP, metadata and saved bytes')

def check_map(target):
    with zipfile.ZipFile(target) as z:
        root=ET.fromstring(z.read('AppxBlockMap.xml'))
        assert root.get('HashMethod','').endswith('#sha256')
        names=set()
        for e in root.findall('{*}File'):
            name=e.get('Name').replace(chr(92),'/')
            assert name not in names
            names.add(name)
            data=z.read(name)
            blocks=e.findall('{*}Block')
            assert len(data)==int(e.get('Size')) and len(blocks)==(len(data)+65535)//65536
            for i,b in enumerate(blocks):
                assert hashlib.sha256(data[i*65536:i*65536+65536]).digest()==base64.b64decode(b.get('Hash'))
        assert names==set(z.namelist())-{'AppxBlockMap.xml','[Content_Types].xml'}

def compare_archives(m,u):
    expected={native.EXE,'index.html','THIRD-PARTY-NOTICES.txt','SBOM.json'}
    assert len(u.namelist())==4 and set(u.namelist())==expected and u.testzip() is None
    for name in expected:
        assert m.read(name)==u.read(name),name
    print('PASS all four shared files match the MSIX')

def verify_release(target,version):
    import re
    with zipfile.ZipFile(target) as m:
        h=m.read('index.html')
        assert hashlib.sha256(h).digest() in m.read(native.EXE)
        assert json.loads(m.read('SBOM.json'))['store']['version']==version
        html=h.decode('utf8')
        policy,=re.findall(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">',html)
        directives=[part.strip() for part in policy.split(';') if part.strip()]
        assert len(directives)==len(set(x.split()[0] for x in directives))
        rules={k:val for k,val in (part.split(' ',1) for part in directives)}
        for key in ('default-src','connect-src','base-uri','frame-src','object-src','form-action','script-src-attr','style-src-attr'):
            assert rules[key]=="'none'",key
        assert rules['worker-src']=='blob:' and rules['img-src']=='data:'
        for tag in ['script','style']:
            body,=re.findall('<'+tag+'[^>]*>(.*?)</'+tag+'>',html,re.S)
            digest=base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
            assert rules[tag+'-src']=="'sha256-"+digest+"'"
    print('PASS runtime HTML digest, SBOM and CSP checks')

def main(dist,out,version):
    if os.name!='nt' or not __debug__:raise RuntimeError('Windows x64 with assertions required')
    cfg=pkg.load_identity()
    xml=pkg.manifest(cfg['name'],cfg['publisher'],cfg['publisher_display_name'],version)
    native.verify_hashes(dist)
    sdk=Path(os.environ['WVSDK']).resolve()
    assert sdk.name.lower()=='microsoft.web.webview2.'+SDK
    license_file=next(p for p in sdk.iterdir() if p.name.lower() in ['license.txt','license','license.md'])
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);stage=root/'stage';work=root/'work';stage.mkdir();work.mkdir()
        for f in ['index.html','THIRD-PARTY-NOTICES.txt','SBOM.json']:shutil.copyfile(dist/f,stage/f)
        shutil.copyfile(dist/'PDF 大殺器.ico',work/'icon.ico')
        prepare(stage,version,license_file,SDK)
        tested=native.sha(stage/'index.html')
        compile_host(work,stage,sdk)
        native.verify_windows_pdf(stage)
        def control(label):
            folder=root/label
            folder.mkdir()
            print('Starting WebView2 idle control: '+label,flush=True)
            try:
                idle=network_check.run(stage/native.EXE,folder,idle=True)
            finally:
                record=folder/'probe.log'
                if record.exists():print(record.read_text(encoding='ascii'),flush=True)
            text=record.read_text(encoding='ascii')
            if 'Session profile removed' not in text or 'Idle control ready' not in text or 'DownloadStarting event' in text or (folder/'probe.pdf').exists() or (folder/'probe.zip').exists():
                raise RuntimeError('Invalid idle control')
            network_check.review(idle,text)
            idle['scope']='Idle control, no PDF import or export'
            return idle
        def stage_test(mode):
            folder=root/mode
            folder.mkdir()
            print('Isolated test: '+mode,flush=True)
            try:
                r=network_check.run(stage/native.EXE,folder,mode=mode)
            finally:
                log=folder/'probe.log'
                if log.exists():print(log.read_text(encoding='ascii'),flush=True)
            text=log.read_text(encoding='ascii')
            assert 'Session profile removed' in text
            network_check.review(r,text)
            r['scope']=mode+' only after synthetic import and thumbnail rendering'
            assert text.count('Save completed')==(0 if mode=='preview' else 1)
            pdf=folder/'probe.pdf';archive=folder/'probe.zip'
            assert pdf.exists()==(mode=='merge') and archive.exists()==(mode=='split')
            if mode=='preview':assert 'Preview only ready' in text and 'DownloadStarting event' not in text
            if mode=='merge':assert [int(pg.mediabox.width) for pg in PdfReader(pdf).pages]==[216,320]
            if mode=='split':
                with zipfile.ZipFile(archive) as z:
                    assert z.testzip() is None and len(z.namelist())==2
                    for i,name in enumerate(sorted(z.namelist())):
                        part=PdfReader(io.BytesIO(z.read(name)))
                        assert len(part.pages)==1 and int(part.pages[0].mediabox.width)==[216,320][i]
            return r
        before=control('idle-before')
        isolated={mode:stage_test(mode) for mode in ['preview','merge','split']}
        print('Starting WebView2 smoke test',flush=True)
        try:
            report=network_check.run(stage/native.EXE,work)
        finally:
            log=work/'probe.log'
            if log.exists():print(log.read_text(encoding='ascii'),flush=True)
        probe_log=log.read_text(encoding='ascii')
        if 'Session profile removed' not in probe_log or probe_log.count('Save completed')!=2:
            raise RuntimeError('Missing cleanup or completion evidence')
        network_check.review(report,probe_log)
        check_output(work)
        after=control('idle-after')
        report['comparison']=network_check.compare(before,report,after)
        report['isolated']=isolated
        report['method_matrix']=network_check.matrix({'idle_before':before,**isolated,'full':report,'idle_after':after})
        report['idle_before']=before
        report['idle_after']=after
        print('Idle comparison: '+json.dumps(report['comparison']),flush=True)
        print('PASS WebView2 connect-src data URL block and session profile removal')
        assert tested==native.sha(stage/'index.html')
        (stage/'AppxManifest.xml').write_bytes(xml)
        (stage/'Assets').mkdir()
        for n in ['Square44x44Logo','Square150x150Logo','Wide310x150Logo','StoreLogo']:
            shutil.copyfile(HERE.parent/'assets'/f'{n}.png',stage/'Assets'/f'{n}.png')
        target=root/'PDF-Toolman-WebView2-preview-x64.msix'
        subprocess.run([str(pkg.find_makeappx()),'pack','/d',str(stage),'/p',str(target),'/o'],check=True)
        pkg.verify_package_contents(target,stage);check_map(target)
        verify_release(target,version)
        out.mkdir(exist_ok=False)
        shutil.copyfile(target,out/target.name)
        (out/'SHA256SUMS.txt').write_text(native.sha(target)+'  '+target.name+'\n',encoding='ascii')
        (out/'PREVIEW.txt').write_text('Unsigned x64 WebView2 preview. Not installed, WACK-tested or submitted. No sensitive documents.\n',encoding='ascii')
        with zipfile.ZipFile(out/'PDF-Toolman-WebView2-unpacked-test.zip','w',zipfile.ZIP_DEFLATED) as z:
            for n in [native.EXE,'index.html','THIRD-PARTY-NOTICES.txt','SBOM.json']:z.write(stage/n,n)
        with zipfile.ZipFile(target) as m, zipfile.ZipFile(out/'PDF-Toolman-WebView2-unpacked-test.zip') as u:
            compare_archives(m,u)
        with (out/'SHA256SUMS.txt').open('a',encoding='ascii') as f:
            report.update(version=version,exe_sha256=native.sha(stage/native.EXE),msix_sha256=native.sha(target))
            summary=out/'NETWORK-REPORT.json'
            summary.write_text(json.dumps(report,indent=2),encoding='utf8')
            f.write(native.sha(summary)+'  '+summary.name+'\n')
            for p in out.glob('*.zip'):f.write(native.sha(p)+'  '+p.name+'\n')
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--version',required=True)
    main(Path('dist').resolve(),Path('webview-preview').resolve(),parser.parse_args().version)
