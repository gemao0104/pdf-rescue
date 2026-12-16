"""Store-only asset transformation. Run in an isolated CI checkout, not main."""
from pathlib import Path
import base64, re, argparse
HERE=Path(__file__).resolve().parent
def flight_template():
    images=[]
    for i in range(1,6):
        data=(HERE/'assets'/'flight'/f'cat-{i}.png').read_bytes()
        if data[:8]!=b'\x89PNG\r\n\x1a\n':raise ValueError('Invalid flight PNG')
        w=int.from_bytes(data[16:20],'big');h=int.from_bytes(data[20:24],'big')
        if not (0<w<=512 and 0<h<=512):raise ValueError('Invalid flight image dimensions')
        encoded=base64.b64encode(data).decode('ascii')
        images.append(f'<img class="space-cat" data-cat-id="{i}" width="{w}" height="{h}" src="data:image/png;base64,{encoded}" alt="" draggable="false">')
    return '<template id="spaceCatTemplate"><div class="space-flight"><div class="space-rainbow"></div>'+''.join(images)+'</div></template>'

FLIGHT_ADD="""  // Choose every supplied sprite once per shuffled cycle; avoid immediate repeats.
  let catBag=[],lastCat=-1;
  function nextCat(){
    if(!catBag.length){catBag=[0,1,2,3,4];for(let i=catBag.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[catBag[i],catBag[j]]=[catBag[j],catBag[i]];}if(catBag[0]===lastCat)[catBag[0],catBag[1]]=[catBag[1],catBag[0]];}
    lastCat=catBag.shift();return lastCat;
  }
  function add(template){const node=document.getElementById(template).content.firstElementChild.cloneNode(true);if(template==='spaceCatTemplate'){const sprites=[...node.querySelectorAll('.space-cat')],pick=nextCat();sprites.forEach((sprite,i)=>{if(i!==pick)sprite.remove();});}scene.append(node);live.add(node);return node;}"""
FRAMES="""  const memeFrames={
    success:{width:484,height:268,alt:'原創完成圖示',title:'這不是來了嗎',note:'檔案已建立，已觸發下載。'},
    failure:{width:520,height:281,alt:'原創失敗圖示',title:'失敗',note:'這麼挫屎的嗎？'}
  };
"""
DRAW="""      const ctx=canvas.getContext('2d',{alpha:false});if(!ctx)return;
      const w=canvas.width,h=canvas.height;ctx.fillStyle='#122039';ctx.fillRect(0,0,w,h);
      ctx.fillStyle='#f1f5fa';ctx.fillRect(w/2-54,h/2-79,108,158);
      ctx.fillStyle='#8eddd2';ctx.fillRect(w/2-34,h/2-52,68,12);ctx.fillRect(w/2-34,h/2-29,68,12);
      ctx.strokeStyle=kind==='success'?'#16a89b':'#d35655';ctx.lineWidth=13;ctx.lineCap='round';ctx.lineJoin='round';ctx.beginPath();
      if(kind==='success'){ctx.moveTo(w/2-27,h/2+22);ctx.lineTo(w/2-5,h/2+43);ctx.lineTo(w/2+31,h/2+1);}else{ctx.moveTo(w/2-24,h/2+5);ctx.lineTo(w/2+24,h/2+53);ctx.moveTo(w/2+24,h/2+5);ctx.lineTo(w/2-24,h/2+53);}ctx.stroke();
"""
def once(s,pattern,repl):
    result,n=re.subn(pattern,lambda _:repl,s,flags=re.S)
    if n!=1: raise ValueError(f'Expected one source marker, got {n}: {pattern[:90]}')
    return result

def prepare(root):
    t=root/'src/index.template.html'; a=root/'src/app.js'; c=root/'src/style.css'
    template=t.read_text(encoding='utf-8'); app=a.read_text(encoding='utf-8'); css=c.read_text(encoding='utf-8')
    icon=base64.b64encode((HERE/'assets/favicon.png').read_bytes()).decode('ascii')
    template=once(template,r'<link rel="icon" type="image/png" sizes="64x64" href="data:image/png;base64,[A-Za-z0-9+/=]+">',f'<link rel="icon" type="image/png" sizes="64x64" href="data:image/png;base64,{icon}">')
    template=once(template,r'<template id="spaceCatTemplate">.*?</template>',flight_template())
    template=once(template,r'<title>PDF 大殺器｜V3\.1</title>','<title>PDF Toolman｜PDF 大殺器｜Store Preview</title>')
    template=once(template,r'<div class="version">V3\.1','<div class="version">Store Preview')
    app=once(app,r'  const memeFrames=\{.*?\n  \};\n',FRAMES)
    app=once(app,r'      const rgb=atob\(frame\.pixels\).*?ctx\.putImageData\(im,0,0\);\n',DRAW)
    # Preserve original six-color rainbow; only adjust sprite dimensions and tail overlap.
    if '.space-rainbow' not in css: raise ValueError('Missing space theme')
    app=once(app,r'  function add\(template\)\{const node=document\.getElementById\(template\)\.content\.firstElementChild\.cloneNode\(true\);scene\.append\(node\);live\.add\(node\);return node;\}',FLIGHT_ADD)
    css+='\n/* Store flight sprites: outlined PNGs, rainbow overlaps behind sprite. */\n.space-flight{height:90px;isolation:isolate;}\n.space-flight .space-cat{width:auto;height:81px;max-width:129px;object-fit:contain;image-rendering:pixelated;pointer-events:none;position:relative;z-index:1;}\n.space-flight .space-rainbow{margin-right:-42px;position:relative;z-index:0;}\n@media(max-width:680px){.space-flight{height:72px;}.space-flight .space-cat{height:66px;max-width:103.5px;}.space-flight .space-rainbow{margin-right:-34px;}}\n' 
    app=once(app,'const\\ MAX_CATS=6,MIN_GAP=76;','const MAX_CATS=6;')
    app=once(app,'const\\ lo=10,hi=Math\\.floor\\(innerHeight\\-70\\);if\\(hi<lo\\)return\\ null;',"const compact=matchMedia('(max-width:680px)').matches,MIN_GAP=compact?88:106;\n    const lo=10,hi=Math.floor(innerHeight-(compact?82:100));if(hi<lo)return null;")
    if 'pixels:' in app or 'based on the supplied reference' in template: raise ValueError('Old art marker remains')
    for p,s in [(t,template),(a,app),(c,css)]:p.write_text(s,encoding='utf-8',newline='\n')
    print('PASS: Store logo, five local flight sprites, result cards; existing UI IDs preserved')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=HERE.parent);prepare(p.parse_args().root)
