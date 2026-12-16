import tempfile,base64,subprocess,re,sys
from pathlib import Path
from build import HERE,probe,check_output
from transform import adapt,digest
html=Path(sys.argv[1]).read_bytes().decode()
new=adapt(html)
script,=re.findall(r'<script type="module">(.*?)</script>',new,re.S)
assert digest(script) in new[:550]
assert 'PDF Rescue 3.1' not in script and script.count('PDF Toolman 4.0')>=2
assert '自己去下載找吧你' in script and '你問我為什麼我也不知道' in script
assert new.count('data-cat-id=')==5
for token in ['rgb8:', 'data-cat-id=']:
    assert re.findall(token+'[\'"]([^\'"]+)',html)==re.findall(token+'[\'"]([^\'"]+)',new)
try:adapt(html.replace('PDF Rescue 3.1','wrong'))
except ValueError:pass
else:raise AssertionError('changed input accepted')
with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    (p/'post.mjs').write_bytes(script.encode())
    (p/'fixture.pdf').write_bytes(base64.b64decode(re.search("atob\\('([^']+)'",probe())[1]))
    subprocess.run(['node','--check','post.mjs'],cwd=p,check=True)
    subprocess.run(['node',str(HERE/'test.mjs')],cwd=p,check=True)
    check_output(p)
