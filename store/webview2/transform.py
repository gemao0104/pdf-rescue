"""Transform only built Store assets, after baseline tests and hash validation."""
from pathlib import Path
import hashlib,re,base64,json
HERE=Path(__file__).resolve().parent
def replace(s,a,b,n=1):
    if s.count(a)!=n: raise ValueError(f'Expected {n} occurrence(s) of {a[:50]!r}, got {s.count(a)}')
    return s.replace(a,b)
def digest(s):
    return base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()
def adapt(html):
    script,=re.findall(r'<script type="module">(.*?)</script>',html,re.S)
    new=replace(script,'PDF Rescue 3.1','PDF Toolman 4.0',2)
    anchor='  async function output(mode)'
    new=replace(new,anchor,(HERE/'save.js').read_text(encoding='utf8')+anchor)
    call="download(blob,name+(mode==='split'?'.zip':'.pdf'));showOutputMeme('success');"
    new=replace(new,call,"const saved=await saveResult(blob,name+(mode==='split'?'.zip':'.pdf'));if(token!==epoch)return;if(!saved){status('已取消儲存。');return;}showOutputMeme('success');")
    new=replace(new,'已建立下載檔案。','檔案已儲存。')
    html=replace(html,script,new)
    return replace(html,"script-src 'sha256-"+digest(script)+"'","script-src 'sha256-"+digest(new)+"'")
def prepare(stage,version,license_path,sdk):
    p=stage/'index.html'
    p.write_bytes(adapt(p.read_bytes().decode()).encode())
    p=stage/'SBOM.json'
    data=json.loads(p.read_bytes())
    data['store']={'name':'PDF Toolman','version':version,'architecture':'x64','webview2_sdk':sdk,'runtime':'Evergreen (external)'}
    p.write_bytes(json.dumps(data,ensure_ascii=False,indent=2).encode())
    with (stage/'THIRD-PARTY-NOTICES.txt').open('ab') as f:
        f.write(('\n\nMicrosoft.Web.WebView2 '+sdk+' (static loader)\n').encode()+license_path.read_bytes())
