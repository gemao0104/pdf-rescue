"""Cross-platform tests for the exact HTML and release sources."""
from candidate import HERE,WV,audit_bytes,retag,validate_dpi
from transform import adapt,digest
from build import probe
from pathlib import Path
import sys,re,io,base64,tempfile,subprocess,zipfile,ast
from pypdf import PdfReader
if not __debug__:raise RuntimeError('Assertions disabled')
for src in ['gate.c','window.cpp']:
    audit_bytes((HERE/src).read_bytes())
for encoding in ['utf-16le','ascii']:
    for marker in ['--smoke-test','TOOLMAN_CI_PROBE','probe.pdf','run-once.flag']:
        try:audit_bytes(marker.encode(encoding))
        except ValueError:pass
        else:raise AssertionError(marker)
source=(HERE/'candidate.py').read_text(encoding='utf8')
manifest,=[x.value for x in ast.walk(ast.parse(source)) if isinstance(x,ast.Constant) and isinstance(x.value,str) and x.value.startswith('<?xml')]
validate_dpi(manifest)
html=retag(adapt(Path(sys.argv[1]).read_bytes().decode()))
audit_bytes(html.encode())
script,=re.findall(r'<script type="module">(.*?)</script>',html,re.S)
assert digest(script) in html[:800] and script.count('PDF Toolman 4.1')==2
assert html.count('data-cat-id=')==5 and '自己去下載找吧你' in script
with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    (p/'post.mjs').write_bytes(script.encode())
    (p/'fixture.pdf').write_bytes(base64.b64decode(re.search(r"atob\('([^']+)'",probe())[1]))
    subprocess.run(['node','--check','post.mjs'],cwd=p,check=True)
    subprocess.run(['node',str(WV/'test.mjs')],cwd=p,check=True)
    out=PdfReader(p/'probe.pdf')
    assert out.metadata.creator=='PDF Toolman 4.1'
    assert [int(x.mediabox.width) for x in out.pages]==[216,320]
    with zipfile.ZipFile(p/'probe.zip') as z:
        assert not z.testzip() and len(set(z.namelist()))==len(z.namelist())==2
        for n,width in zip(sorted(z.namelist()),[216,320]):
            part=PdfReader(io.BytesIO(z.read(n)))
            assert len(part.pages)==1 and int(part.pages[0].mediabox.width)==width
print('PASS RC1 source, CSP, metadata, merge, split and marker rejection')
