"""Build only the RC1 launcher. Never publish or sign the original package."""
import hashlib, json, os, re, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
WV=HERE.parent/'webview2'
sys.path.insert(0,str(WV))
from build import validate_dpi, native, pkg, SDK, check_map, verify_release
from transform import prepare, digest, replace
VERSION='4.1.0.0'
BLOCKED=('TOOLMAN_CI_', '--smoke-test','run-once.flag','probe.log','probe.zip','probe.pdf',
         'probe.h','toolmanProbe','toolmanIdle','window.tmMode','Installed package identity verified','Waiting for PDF worker')
def audit_bytes(data):
    for key in BLOCKED:
        for encoding in ('ascii','utf-16le'):
            if key.encode(encoding) in data:
                raise ValueError('Test marker detected: '+key)

def retag(html):
    old,=re.findall(r'<script type="module">(.*?)</script>',html,re.S)
    new=replace(old,'PDF Toolman 4.0','PDF Toolman 4.1',2)
    return replace(replace(html,old,new),"script-src 'sha256-"+digest(old)+"'","script-src 'sha256-"+digest(new)+"'")

def compile_host(work,stage,sdk):
    vs=Path(os.environ['ProgramFiles(x86)'])/'Microsoft Visual Studio/Installer/vswhere.exe'
    path=subprocess.check_output([str(vs),'-latest','-products','*','-requires','Microsoft.VisualStudio.Component.VC.Tools.x86.x64','-property','installationPath'],text=True).strip()
    vc=Path(path)/'VC/Auxiliary/Build/vcvars64.bat'
    if not vc.is_file():raise RuntimeError('VS x64 build tools missing')
    inc=sdk/'build/native/include'
    lib=sdk/'build/native/x64/WebView2LoaderStatic.lib'
    if not lib.exists() or not (inc/'WebView2.h').exists():raise RuntimeError('Missing WebView2 native SDK')
    for name in ['gate.c','window.cpp']:shutil.copyfile(HERE/name,work/name)
    (work/'expected_html.h').write_text(native.expected_html_header(stage/'index.html'),encoding='ascii')
    icon=native.multi_ico((work/'icon.ico').read_bytes())
    (work/'launcher.ico').write_bytes(icon)
    (work/'launcher.rc').write_text('101 ICON "launcher.ico"\n1 24 "launcher.manifest"\n',encoding='ascii')
    (work/'launcher.manifest').write_text('''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
<assemblyIdentity version="4.1.0.0" processorArchitecture="amd64" name="GEMAO.PDFToolman" type="win32"/>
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

def main(dist,out,version):
    if os.name!='nt' or not __debug__:raise RuntimeError('Windows x64 with assertions required')
    if version!=VERSION:raise ValueError('Unexpected RC1 version')
    for src in ('gate.c','window.cpp'):audit_bytes((HERE/src).read_bytes())
    lock=Path('audited-lock.sha256').read_text().strip()
    if not re.fullmatch('[0-9a-f]{64}',lock):raise ValueError('Invalid audited lock hash')
    if os.environ.get('REFRESHED','false').lower()!='true':
        committed=subprocess.check_output(['git','show','HEAD:package-lock.json'])
        if hashlib.sha256(committed).hexdigest()!=lock:raise ValueError('Audited lock differs from Git')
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
        html=stage/'index.html'
        html.write_bytes(retag(html.read_bytes().decode()).encode())
        tested=native.sha(html)
        with zipfile.ZipFile(next(Path('webview-preview').glob('*.msix'))) as companion:
            if retag(companion.read('index.html').decode()).encode()!=html.read_bytes():
                raise RuntimeError('Unexpected differences from tested HTML')
        compile_host(work,stage,sdk)
        native.verify_windows_pdf(stage)

        audit_bytes((stage/native.EXE).read_bytes())
        audit_bytes(html.read_bytes())
        assert tested==native.sha(stage/'index.html')
        (stage/'AppxManifest.xml').write_bytes(xml)
        (stage/'Assets').mkdir()
        for n in ['Square44x44Logo','Square150x150Logo','Wide310x150Logo','StoreLogo']:
            shutil.copyfile(HERE.parent/'assets'/f'{n}.png',stage/'Assets'/f'{n}.png')
        target=root/'PDF-Toolman-4.1.0-RC1-x64.msix'
        subprocess.run([str(pkg.find_makeappx()),'pack','/d',str(stage),'/p',str(target),'/o'],check=True)
        pkg.verify_package_contents(target,stage);check_map(target)
        verify_release(target,version)
        out.mkdir(exist_ok=False)
        shutil.copyfile(target,out/target.name)
        (out/'SHA256SUMS.txt').write_text(native.sha(target)+'  '+target.name+'\n',encoding='ascii')

        with zipfile.ZipFile(target) as z:
            assert 'AppxSignature.p7x' not in z.namelist()
            for name in [native.EXE,'index.html']:
                audit_bytes(z.read(name))
        details={'version':version,'channel':'internal-RC1','signed':False,'commit':os.environ.get('GITHUB_SHA'),
                 'lock_sha256':lock,
                 'html_sha256':tested,'exe_sha256':native.sha(stage/native.EXE),'msix_sha256':native.sha(target)}
        (out/'RC1.json').write_text(json.dumps(details,indent=2),encoding='utf8')
        print(json.dumps(details))

if __name__=='__main__':
    main(Path('dist').resolve(),Path('rc-candidate').resolve(),VERSION)
