"""Build an unsigned x64 MSIX preview on Windows, not a Store submission."""
from pathlib import Path
import os, re, shutil, subprocess, tempfile, zipfile, argparse, hashlib, json
import xml.etree.ElementTree as E
import native_helpers as native
HERE=Path(__file__).resolve().parent
F='http://schemas.microsoft.com/appx/manifest/foundation/windows10'; U='http://schemas.microsoft.com/appx/manifest/uap/windows10'; R='http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities'
E.register_namespace('',F);E.register_namespace('uap',U);E.register_namespace('rescap',R)
def load_identity():
    cfg=json.loads((HERE/'identity.json').read_text(encoding='utf-8'))
    # Cross-check the publisher-derived package family against Partner Center.
    alphabet='0123456789abcdefghjkmnpqrstvwxyz'
    bits=int.from_bytes(hashlib.sha256(cfg['publisher'].encode('utf-16le')).digest()[:8],'big') << 1
    publisher_id=''.join(alphabet[(bits >> shift)&31] for shift in range(60,-1,-5))
    if cfg['name']+'_'+publisher_id != cfg['package_family_name']:
        raise ValueError('Partner Center package family does not match publisher and name')
    return cfg

def manifest(name,publisher,display,version):
    if not re.fullmatch(r'[A-Za-z0-9.-]{3,50}',name):raise ValueError('Invalid package Identity Name')
    if not publisher.startswith('CN=') or not display.strip():raise ValueError('Provide exact Publisher and PublisherDisplayName from Partner Center')
    if not re.fullmatch(r'\d+\.\d+\.\d+\.0',version) or any(int(x)>65535 for x in version.split('.')) or int(version.split('.')[0])==0:raise ValueError('Version must be four integers, last=0 and major>0')
    def add(parent,tag,attrs=None,text=None,ns=F):
        e=E.SubElement(parent,f'{{{ns}}}{tag}',attrs or {});e.text=text;return e
    root=E.Element(f'{{{F}}}Package',{'IgnorableNamespaces':'uap rescap'})
    add(root,'Identity',{'Name':name,'Publisher':publisher,'Version':version,'ProcessorArchitecture':'x64'})
    p=add(root,'Properties');add(p,'DisplayName',text='PDF 大殺器');add(p,'PublisherDisplayName',text=display);add(p,'Logo',text='Assets\\StoreLogo.png')
    d=add(root,'Dependencies');add(d,'TargetDeviceFamily',{'Name':'Windows.Desktop','MinVersion':'10.0.19041.0','MaxVersionTested':'10.0.26100.0'})
    resources=add(root,'Resources');add(resources,'Resource',{'Language':'zh-TW'})
    app=add(add(root,'Applications'),'Application',{'Id':'PDFRescue','Executable':native.EXE,'EntryPoint':'Windows.FullTrustApplication'})
    vis=add(app,'VisualElements',{'DisplayName':'PDF 大殺器','Description':'本機 PDF 合併、分割、頁面整理工具','BackgroundColor':'#122039','Square150x150Logo':'Assets\\Square150x150Logo.png','Square44x44Logo':'Assets\\Square44x44Logo.png'},ns=U)
    add(vis,'DefaultTile',{'Wide310x150Logo':'Assets\\Wide310x150Logo.png'},ns=U)
    add(add(root,'Capabilities'),'Capability',{'Name':'runFullTrust'},ns=R)
    return E.tostring(root,encoding='utf-8',xml_declaration=True)
def find_makeappx():
    root=Path(os.environ['ProgramFiles(x86)'])/'Windows Kits/10/bin'
    choices=sorted(root.glob('*/x64/makeappx.exe'),key=lambda p:tuple(map(int,p.parents[1].name.split('.'))),reverse=True)
    if not choices:raise RuntimeError('Windows SDK MakeAppx missing')
    return choices[0]
def package(dist,out,identity,publisher,display,version):
    if os.name!='nt' or not __debug__:raise RuntimeError('Windows runner and assertions required')
    xml=manifest(identity,publisher,display,version)
    native.ROOT=HERE
    native.verify_hashes(dist)
    for n in ['index.html','PDF 大殺器.ico','THIRD-PARTY-NOTICES.txt','SBOM.json']:
        if not (dist/n).is_file():raise RuntimeError('Missing tested build file '+n)
    out.mkdir(parents=True,exist_ok=True); target=out/'PDF-Toolman-Store-preview-x64.msix'
    if target.exists():raise RuntimeError('Refusing to replace previous package')
    with tempfile.TemporaryDirectory() as td:
        work=Path(td)/'work';work.mkdir();stage=Path(td)/'stage';stage.mkdir()
        for n in ['index.html','THIRD-PARTY-NOTICES.txt','SBOM.json']:shutil.copyfile(dist/n,stage/n)
        shutil.copyfile(dist/'PDF 大殺器.ico',stage/'icon.ico')
        icon=native.build_native(work,stage);native.validate_icon(stage/native.EXE,icon);native.verify_integrity_gate(stage)
        native.verify_windows_pdf(stage)
        if (stage/'index.html').read_bytes()!=(dist/'index.html').read_bytes():raise RuntimeError('HTML changed')
        (stage/'icon.ico').unlink();(stage/'AppxManifest.xml').write_bytes(xml)
        assets=stage/'Assets';assets.mkdir()
        for n in ['Square44x44Logo','Square150x150Logo','Wide310x150Logo','StoreLogo']:shutil.copyfile(HERE/'assets'/f'{n}.png',assets/f'{n}.png')
        sdk=find_makeappx(); temp_package=Path(td)/'preview.msix'
        subprocess.run([str(sdk),'pack','/d',str(stage),'/p',str(temp_package),'/o'],check=True)
        with zipfile.ZipFile(temp_package) as z:
            if z.testzip():raise RuntimeError('Corrupt MSIX')
            for p in stage.rglob('*'):
                if p.is_file() and z.read(p.relative_to(stage).as_posix())!=p.read_bytes():raise RuntimeError('Package content mismatch '+str(p))
            if 'AppxBlockMap.xml' not in z.namelist():raise RuntimeError('Missing block map')
        shutil.copyfile(temp_package,target)
    (out/'SHA256SUMS.txt').write_text(hashlib.sha256(target.read_bytes()).hexdigest()+'  '+target.name+'\n',encoding='ascii')
    (out/'PREVIEW-NOT-SUBMITTED.txt').write_text('Unsigned development package. Not installed, WACK-tested, certified or submitted. Uses default browser, not WebView2. Do not deploy to sensitive systems.\n',encoding='utf-8')
    print('PASS: native build, icon, HTML gate, Windows Chromium PDF and MSIX content checks. Preview only.')
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--dist',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--version',default='4.0.0.0')
    p.add_argument('--manifest-only',action='store_true',help='Validate identity and write XML without packaging')
    a=p.parse_args();cfg=load_identity()
    args=(cfg['name'],cfg['publisher'],cfg['publisher_display_name'],a.version)
    if a.manifest_only:
        a.out.mkdir(parents=True,exist_ok=True)
        (a.out/'AppxManifest.xml').write_bytes(manifest(*args))
        print('PASS: Partner Center identity and manifest generation (XML only)')
    else:
        package(a.dist.resolve(),a.out.resolve(),*args)
