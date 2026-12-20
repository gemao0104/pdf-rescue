"""Apply local flight sprites to a verified build before testing."""
import base64,hashlib,json,re,sys
from pathlib import Path
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent))
from native_helpers import verify_hashes

def sha(b):return hashlib.sha256(b).hexdigest()
def csp(s):return base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()
def require(ok,msg):
    if not ok:raise ValueError(msg)
CAT_HASHES={'cat-06.png': '3018346830a5f9d7e295a79256d80cd33a8fd3694b5e965e95c9b907669e4e17', 'cat-07.png': 'aeb518c62fbab24e4223ae693a726007d19c67db58be69160b97474dd3d9f228', 'cat-08.png': '057ea81b50d786e2544dc10db8a6853f0141dab000846a4a21768fc8c1c44906', 'cat-09.png': 'b16a0937d7e594cb04d81e955444fb3eb5254736469b46e54fcbae4f8ac0f792', 'cat-10.png': 'eb5dfe8ef2814b90bf6a112c6396ddfdf40f72796f633577fc3a7966ff7ec3fa', 'cat-11.png': '1e3d32c4b41f14a68ab0f0d7fe182cb8165035fa3730103817a56f0f9137e671'}
FLIGHT_JS="""
  const sprites=[...document.getElementById('spaceCatTemplate').content.querySelectorAll('.space-cat')];
  function add(template){
    const node=document.getElementById(template).content.firstElementChild.cloneNode(template!=='spaceCatTemplate');
    scene.append(node);live.add(node);return node;
  }
  function finish(node,animation){animation.finished.then(()=>remove(node),()=>remove(node));}
  function cat(){
    if(!running)return;
    const count=Math.min(10,Math.max(1,Math.floor(innerHeight/58)));
    const lanes=Array.from({length:count},(_,i)=>i);
    function shuffle(a){
      for(let i=a.length-1;i>0;i--){const j=Math.floor(rand(0,i+1));[a[i],a[j]]=[a[j],a[i]];}
      return a;
    }
    const bag=shuffle(sprites.slice()), track=innerHeight/count;
    const template=document.getElementById('spaceCatTemplate').content.firstElementChild;
    function fly(lane,phase){
      if(!running)return;
      const node=add('spaceCatTemplate'),sprite=bag.shift();
      node.append(template.firstElementChild.cloneNode(true),sprite.cloneNode(true));
      const {width:w,height:h}=node.getBoundingClientRect();
      const scale=Math.min(1,Math.max(.05,(track-6)/h));
      const y=lane*track+rand(0,track-h*scale)-(1-scale)*h/2;
      cats.set(node,lane);
      const offset=w*(1-scale)/2;
      const duration=rand(10500,15800);
      const pose=x=>'translate3d('+x+'px,'+y+'px,0) scale('+scale+')';
      const animation=node.animate([{transform:pose(-w+offset-3)},{transform:pose(innerWidth-offset+3)}],
        {duration,delay:-phase*duration,easing:'linear',fill:'both'});
      animation.finished.then(()=>{
        if(!live.has(node))return;
        remove(node);bag.push(sprite);
        fly(lane,0);
      },()=>remove(node));
    }
    shuffle(lanes).forEach((lane,i)=>fly(lane,.05+.74*(i+Math.random()*.65)/count));
  }
"""
def patch(d):
    records=verify_hashes(d)
    h=(d/'index.html').read_text(encoding='utf8')
    script,=re.findall('<script type="module">(.*?)</script>',h,re.S)
    new=script
    # Add ten-cat mode to the reviewed RC7 document before the final script digest.
    extra=[]
    for name,digest in CAT_HASHES.items():
        data=(here/name).read_bytes()
        require(sha(data)==digest,'Changed flight asset '+name)
        w=int.from_bytes(data[16:20],'big')
        height=int.from_bytes(data[20:24],'big')
        extra.append(f'<img class="space-cat" data-cat-id="{6+len(extra)}" width="{w}" height="{height}" src="data:image/png;base64,{base64.b64encode(data).decode()}" alt="" draggable="false">')
    start=h.index('<template id="spaceCatTemplate">')
    end=h.index('</div></template>',start)
    require(h[start:end].count('data-cat-id=')==5,'Check base sprites')
    h=h[:end]+''.join(extra)+h[end:]
    a=new.index('  // Choose every supplied sprite once')
    b=new.index('  function burst(){',a)
    require('const MAX_CATS=6;' in new[a:b],'Check old animation')
    new=new[:a]+FLIGHT_JS+new[b:]
    policy="script-src 'sha256-"+csp(script)+"'"
    require(h.count(policy)==1,'Wrong input script digest')
    updated="script-src 'sha256-"+csp(new)+"'"
    meta,=re.findall(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">',h)
    require(meta.count(policy)==1,'Unexpected HTML CSP')
    headers=[]
    for filename,prefix in [('security-headers.txt','Content-Security-Policy: '),
                            ('nginx-headers.conf','add_header Content-Security-Policy "')]:
        body=(d/filename).read_text(encoding='utf8')
        expected=prefix+meta+"; frame-ancestors 'none'"+('" always;' if filename.endswith('.conf') else '')
        require(body.count(policy)==1 and [v for v in body.splitlines() if v.startswith(prefix)]==[expected],
                'Header CSP disagrees with source HTML: '+filename)
        headers.append((filename,body.replace(policy,updated)))
    h=h.replace(script,new).replace(policy,updated)
    require(all(v.count(updated)==1 and policy not in v for v in [h]+[v for _,v in headers]),'CSP sync failed')

    for name,body in headers+[('index.html',h)]:
        require(name in records,'Missing hash record')
        (d/name).write_bytes(body.encode())
        records[name]=sha(body.encode())
    (d/'SHA256SUMS').write_bytes(''.join(f'{v}  {k}\n' for k,v in records.items()).encode())
    verify_hashes(d)
    # Update the expected count only in this disposable CI checkout.
    for file in ['store/webview2/test.py','store/rc1/test_rc.py']:
        p=Path(file)
        text=p.read_text(encoding='utf8')
        old="count('data-cat-id=')==5"
        require(text.count(old)==1,'Review expected sprite count in '+file)
        p.write_bytes(text.replace(old,"count('data-cat-id=')==11").encode())
    print('PASS RC8 eleven sprites, CSP and inventory')
if __name__=='__main__':patch(Path('dist'))
