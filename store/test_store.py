import unittest, xml.etree.ElementTree as E, struct, base64, re, tempfile, zipfile
from pathlib import Path
import package_store as p
import native_helpers as n
from prepare_store import HERE
class StoreTests(unittest.TestCase):
    def test_identity_and_capabilities(self):
        root=E.fromstring(p.manifest('Example.PDFRescue','CN=Example','Example & Test','4.0.0.0'))
        self.assertEqual(root.find(f'{{{p.F}}}Identity').attrib['Publisher'],'CN=Example')
        self.assertEqual(root.find(f'.//{{{p.F}}}PublisherDisplayName').text,'Example & Test')
        self.assertEqual([x.attrib['Name'] for x in root.findall(f'.//{{{p.R}}}Capability')],['runFullTrust'])
        self.assertEqual(root.find(f'.//{{{p.F}}}Application').attrib['Executable'],n.EXE)
    def test_partner_center_identity(self):
        cfg=p.load_identity()
        self.assertEqual(cfg['name'],'GEMAO.PDF')
        self.assertEqual(cfg['publisher'],'CN=C5B8F473-0523-40D2-AA63-43F09EEAD5AC')
        self.assertEqual(cfg['publisher_display_name'],'GEMAO')
        self.assertEqual(cfg['package_family_name'],'GEMAO.PDF_ma6jagban61d6')
        root=E.fromstring(p.manifest(cfg['name'],cfg['publisher'],cfg['publisher_display_name'],'4.0.0.0'))
        self.assertEqual(root.find(f'{{{p.F}}}Identity').attrib,{'Name':cfg['name'],'Publisher':cfg['publisher'],'Version':'4.0.0.0','ProcessorArchitecture':'x64'})
        self.assertEqual(root.find(f'.//{{{p.F}}}PublisherDisplayName').text,'GEMAO')
    def test_ascii_executable_and_package_inventory(self):
        self.assertEqual(n.EXE,'PDFToolman.exe')
        cfg=p.load_identity()
        xml=p.manifest(cfg['name'],cfg['publisher'],cfg['publisher_display_name'],'4.0.0.0')
        root=E.fromstring(xml)
        self.assertEqual(root.find(f'.//{{{p.F}}}Application').get('Executable'),'PDFToolman.exe')
        self.assertEqual(root.find(f'.//{{{p.F}}}DisplayName').text,'PDF 大殺器')
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td); stage=folder/'stage';stage.mkdir()
            (stage/'Assets').mkdir()
            files={'AppxManifest.xml':xml,n.EXE:b'MZ fixture','index.html':b'<html>fixture</html>','Assets/StoreLogo.png':b'fixture'}
            for name,data in files.items():(stage/name).write_bytes(data)
            msix=folder/'fixture.msix'
            def make(changes=None,remove=None,extra=None):
                members=dict(files);members.update({'AppxBlockMap.xml':b'<BlockMap/>','[Content_Types].xml':b'<Types/>'})
                if changes:members.update(changes)
                if remove:members.pop(remove)
                if extra:members.update(extra)
                with zipfile.ZipFile(msix,'w') as z:
                    for name,data in members.items():z.writestr(name,data)
            make();p.verify_package_contents(msix,stage)
            for kwargs in ({'remove':n.EXE},{'changes':{n.EXE:b'MZ altered'}},{'extra':{'unexpected.exe':b'bad'}},{'extra':{'pdftoolman.exe':b'bad'}},{'remove':'AppxBlockMap.xml'},{'remove':n.EXE,'extra':{'PDF%E5%A4%A7.exe':b'MZ fixture'}}):
                with self.subTest(kwargs=kwargs):
                    make(**kwargs)
                    with self.assertRaises(RuntimeError):p.verify_package_contents(msix,stage)

    def test_reject_bad_identity(self):
        for args in [('bad/name','CN=A','A','4.0.0.0'),('Valid.Name','A','A','4.0.0.0'),('Valid.Name','CN=A','A','4.0.0.1'),('Valid.Name','CN=A','A','99999.0.0.0')]:
            with self.assertRaises(ValueError):p.manifest(*args)
    def test_logo_sizes_and_native_icon(self):
        for name,size in [('Square44x44Logo',(44,44)),('Square150x150Logo',(150,150)),('Wide310x150Logo',(310,150)),('StoreLogo',(50,50)),('favicon',(64,64))]:
            data=(HERE/'assets'/f'{name}.png').read_bytes();self.assertEqual(data[:8],b'\x89PNG\r\n\x1a\n');self.assertEqual(struct.unpack_from('>II',data,16),size)
        data=(HERE/'assets/favicon.png').read_bytes();ico=struct.pack('<HHHBBBBHHII',0,1,1,64,64,0,0,1,32,len(data),22)+data
        self.assertEqual(len(n.decode_icon(ico)),64);self.assertEqual(struct.unpack_from('<HHH',n.multi_ico(ico)),(0,1,4))
if __name__=='__main__':unittest.main()
