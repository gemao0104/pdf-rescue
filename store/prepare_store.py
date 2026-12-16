"""Store-only asset transformation. Run in an isolated CI checkout, not main."""
from pathlib import Path
import base64, re, argparse
HERE=Path(__file__).resolve().parent
ROCKET='''<template id="spaceCatTemplate"><div class="space-flight"><div class="space-rainbow"></div><svg class="space-cat" viewBox="0 0 43 27" xmlns="http://www.w3.org/2000/svg" focusable="false"><path fill="#f4ba61" d="M1 14L12 9V19Z"/><path fill="#f1f5fa" d="M10 5H29L42 13L29 22H10Z"/><path fill="#16a89b" d="M13 5L9 1H22L29 5M13 22L9 26H22L29 22"/><path fill="#122039" d="M23 9H30V17H23Z"/><path fill="#8eddd2" d="M24 10H29V15H24Z"/></svg></div></template>'''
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
    template=once(template,r'<template id="spaceCatTemplate">.*?</template>',ROCKET)
    template=once(template,r'<title>PDF 大殺器｜V3\.1</title>','<title>PDF Toolman｜PDF 大殺器｜Store Preview</title>')
    template=once(template,r'<div class="version">V3\.1','<div class="version">Store Preview')
    app=once(app,r'  const memeFrames=\{.*?\n  \};\n',FRAMES)
    app=once(app,r'      const rgb=atob\(frame\.pixels\).*?ctx\.putImageData\(im,0,0\);\n',DRAW)
    # Replace rainbow styling with a single-color propulsion trail, keeping animation geometry.
    if '.space-rainbow' not in css: raise ValueError('Missing space theme')
    css+='\n/* Store original rocket exhaust */\n.space-flight .space-rainbow{background:linear-gradient(90deg,transparent,#4a9b9e,#8eddd2);}\n'
    if 'pixels:' in app or 'based on the supplied reference' in template: raise ValueError('Old art marker remains')
    for p,s in [(t,template),(a,app),(c,css)]:p.write_text(s,encoding='utf-8',newline='\n')
    print('PASS: original Store logo, rocket, result cards; existing UI IDs preserved')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=HERE.parent);prepare(p.parse_args().root)
