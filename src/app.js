'use strict';
// PDF_RESCUE_PREVIEW_V31_FILE_FIX
(()=>{
  const $=id=>document.getElementById(id), status=(msg,fatal=false)=>{$('status').textContent=msg;$('status').classList.toggle('fatal',fatal);};
  let pages=[],history=[],sources=[],worker=null,ready=false,busy=false,serial=0,seq=0,pending=null,drag=null,epoch=0;
  const downloads=new Set();
  let pageSize=10,viewPage=0,focusId=null;
  let previewSession=makePreviewSession();
  function makePreviewSession(){return {gen:0,chain:Promise.resolve(),port:null,workerFailure:null,pdfWorker:null,url:null,doc:null,docId:null,task:null,renderTask:null,closed:false};}
  function cancelPreview(){const ps=previewSession;ps.gen++;try{ps.renderTask?.cancel();}catch{}return ps.gen;}
  function disposePreview(){const ps=previewSession;ps.closed=true;cancelPreview();try{ps.port?.terminate();}catch{}try{ps.pdfWorker?.destroy();}catch{}if(ps.url)URL.revokeObjectURL(ps.url);previewSession=makePreviewSession();}
  function deadline(promise,ms){let t;return Promise.race([promise,new Promise((_,reject)=>{t=setTimeout(()=>reject(Error('預覽逾時')),ms);})]).finally(()=>clearTimeout(t));}
  class OfflineBinaryFactory{async fetch({kind,filename}){const key=kind+'/'+filename;const data=Object.hasOwn(PDF_PREVIEW_ASSETS,key)?PDF_PREVIEW_ASSETS[key]:null;if(!data)throw Error('內建字型或 CMap 資源缺失');return Uint8Array.from(atob(data),c=>c.charCodeAt(0));}}
  async function getPreviewDoc(ps,source){
    if(ps.docId===source.id&&ps.doc)return ps.doc;
    if(ps.task){await deadline(ps.task.destroy(),5000);ps.task=null;ps.doc=null;ps.docId=null;}
    if(ps.closed)throw Error('預覽已取消');
    if(!ps.port){
      ps.url=URL.createObjectURL(new Blob([PDF_PREVIEW_WORKER],{type:'text/javascript'}));
      // Keep the renderer isolated; use a classic worker for both HTTP and file:.
      ps.port=new Worker(ps.url,{type:'classic',name:'pdf-rescue-preview'});
      ps.workerFailure=new Promise((_,reject)=>{
        ps.port.addEventListener('error',event=>{event.preventDefault();reject(Error('預覽 Worker 啟動失敗'));},{once:true});
        ps.port.addEventListener('messageerror',()=>reject(Error('預覽 Worker 訊息失敗')),{once:true});
      });
      ps.workerFailure.catch(()=>{}); // The document/page/render awaits observe the rejection.
      ps.pdfWorker=PDF_PREVIEW_API.PDFWorker.create({port:ps.port});
    }
    const data=new Uint8Array(await source.file.arrayBuffer());if(ps.closed)throw Error('預覽已取消');
    ps.task=PDF_PREVIEW_API.getDocument({data,worker:ps.pdfWorker,enableXfa:false,isEvalSupported:false,useWasm:false,useWorkerFetch:false,disableWorkerRendering:true,disableFontFace:true,useSystemFonts:true,isOffscreenCanvasSupported:false,isImageDecoderSupported:false,enableHWA:false,enableWebGPU:false,maxImageSize:16000000,canvasMaxAreaInBytes:64000000,stopAtErrors:true,cMapUrl:'embedded/',standardFontDataUrl:'embedded/',BinaryDataFactory:OfflineBinaryFactory,verbosity:0});
    ps.doc=await deadline(Promise.race([ps.task.promise,ps.workerFailure]),15000);ps.docId=source.id;return ps.doc;
  }
  function queuePreviews(jobs,gen){
    const ps=previewSession;if(!jobs.length)return;
    if(!PDF_PREVIEW_API||!PDF_PREVIEW_WORKER){console.warn('PDF PREVIEW FAILURE: engine not embedded');for(const j of jobs)j.message.textContent='預覽引擎未載入';return;}
    ps.chain=ps.chain.catch(()=>{}).then(async()=>{
      for(const {p,canvas,message,large} of jobs){
        if(ps.closed||gen!==ps.gen)return;
        let page,stage='source';try{
          const source=sources.find(x=>x.id===p.doc);if(!source)throw Error('找不到來源');
          stage='document';const doc=await getPreviewDoc(ps,source);if(ps.closed||gen!==ps.gen)return;
          stage='page';page=await deadline(Promise.race([doc.getPage(p.index+1),ps.workerFailure]),10000);if(ps.closed||gen!==ps.gen)return;
          const angle=(p.base+p.rot)%360,v0=page.getViewport({scale:1,rotation:angle});
          if(!Number.isFinite(v0.width)||!Number.isFinite(v0.height)||v0.width<=0||v0.height<=0)throw Error('頁面大小異常');
          const bound=large?1500:280,scale=Math.min(bound/v0.width,bound/v0.height,large?4:2);
          const viewport=page.getViewport({scale,rotation:angle});canvas.width=Math.max(1,Math.ceil(viewport.width));canvas.height=Math.max(1,Math.ceil(viewport.height));
          stage='render';const task=page.render({canvas,canvasContext:canvas.getContext('2d',{alpha:false}),viewport,annotationMode:PDF_PREVIEW_API.AnnotationMode.ENABLE,background:'#ffffff'});ps.renderTask=task;
          await deadline(Promise.race([task.promise,ps.workerFailure]),12000);if(ps.closed||gen!==ps.gen)return;
          canvas.hidden=false;canvas.dataset.rendered='true';message.hidden=true;
        }catch(e){if(ps.closed||gen!==ps.gen)return;const type=String(e?.name||'Error').replace(/[^a-zA-Z0-9_]/g,'').slice(0,60);const code=e?.message==='預覽逾時'?'TIMEOUT':e?.message==='內建字型或 CMap 資源缺失'?'ASSET_MISSING':e?.message==='預覽 Worker 啟動失敗'?'WORKER_START_FAILED':e?.message==='預覽 Worker 訊息失敗'?'WORKER_MESSAGE_FAILED':type;console.warn('PDF PREVIEW FAILURE: stage='+stage+' code='+code);message.textContent='無法完整預覽此頁（'+stage+'/'+code+'）；請用核准的 PDF 閱讀器核對';message.classList.add('preview-error');canvas.width=0;canvas.height=0;if(e?.message==='預覽逾時'||code==='WORKER_START_FAILED'||code==='WORKER_MESSAGE_FAILED'||!ps.doc){for(const j of jobs)if(j.canvas.dataset.rendered!=='true'){j.message.textContent='預覽已中止（'+code+'），可按重新預覽重試';j.message.classList.add('preview-error');}disposePreview();return;}}
        finally{ps.renderTask=null;try{page?.cleanup();}catch{}}
      }
    });
  }
  function movePage(id,insert){const from=pages.findIndex(p=>p.id===id);if(from<0)return;const dest=Math.max(0,Math.min(pages.length-1,insert-(from<insert?1:0)));if(dest===from)return;edit(()=>{const [p]=pages.splice(from,1);pages.splice(dest,0,p);viewPage=Math.floor(dest/pageSize);});}
  function changeView(delta){if(!canEdit())return;if(focusId!==null){const i=pages.findIndex(p=>p.id===focusId)+delta;if(i>=0&&i<pages.length){focusId=pages[i].id;viewPage=Math.floor(i/pageSize);}}else viewPage+=delta;render();}
  function toggleFocus(id){if(!canEdit())return;focusId=focusId===id?null:id;viewPage=Math.floor(Math.max(0,pages.findIndex(p=>p.id===id))/pageSize);render();}

  const canEdit=()=>ready&&!busy;
  function clearDownloads(){for(const u of downloads)URL.revokeObjectURL(u);downloads.clear();}
  function render(){
    const s=pages.filter(p=>p.sel).length;$('count').textContent=`${sources.length} 份來源 · ${pages.length} 頁 · 已選 ${s} 頁`;
    const gen=cancelPreview(),jobs=[];const totalGroups=Math.max(1,Math.ceil(pages.length/pageSize));viewPage=Math.max(0,Math.min(viewPage,totalGroups-1));if(!pages.some(p=>p.id===focusId))focusId=null;const focused=focusId!==null;const fi=focused?pages.findIndex(p=>p.id===focusId):-1;
    const start=focused?fi:viewPage*pageSize,end=focused?fi+1:Math.min(pages.length,start+pageSize);
    $('viewCount').textContent=pages.length?(focused?`第 ${fi+1} / ${pages.length} 頁`:`${start+1}–${end} / ${pages.length} 頁`):'0 頁';
    $('pageSize').disabled=!canEdit()||focused;$('viewBack').hidden=!focused;$('viewBack').disabled=!canEdit();$('retryPreview').disabled=!canEdit()||!pages.length;
    $('viewPrev').textContent=focused?'‹ 上一頁':'‹ 上一組';$('viewNext').textContent=focused?'下一頁 ›':'下一組 ›';$('viewPrev').disabled=!canEdit()||(focused?fi===0:viewPage===0);$('viewNext').disabled=!canEdit()||(focused?fi===pages.length-1:viewPage===totalGroups-1);
    $('crossDrop').hidden=focused||totalGroups<2;$('dropPrev').classList.toggle('unavailable',viewPage===0);$('dropNext').classList.toggle('unavailable',viewPage===totalGroups-1);
    const r=$('pages'),reusable=new Map();for(const card of r.querySelectorAll('.page')){const cv=card.querySelector('canvas');if(cv?.dataset.rendered==='true')reusable.set(card.dataset.pageId,cv);else if(cv){cv.width=0;cv.height=0;}}r.classList.toggle('focus',focused);r.replaceChildren();if(!pages.length){const empty=document.createElement('div');empty.className='empty';empty.textContent='文件加入後，頁面將出現在這裡。';r.append(empty);}
    pages.slice(start,end).forEach((p,local)=>{const i=start+local;const el=document.createElement('article');el.className='page'+(p.sel?' selected':'');el.draggable=canEdit()&&!focused;el.dataset.pageId=String(p.id);
      el.addEventListener('dragstart',e=>{if(!canEdit()||focused){e.preventDefault();return;}drag=p.id;el.classList.add('dragging');e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',String(p.id));});
      const after=e=>e.clientX>el.getBoundingClientRect().left+el.getBoundingClientRect().width/2;
      const clear=()=>el.classList.remove('drop-before','drop-after','dragging');el.addEventListener('dragend',()=>{drag=null;clear();for(const x of document.querySelectorAll('.drop-before,.drop-after,.dropgroup.over'))x.classList.remove('drop-before','drop-after','over');});el.addEventListener('dragleave',e=>{if(!el.contains(e.relatedTarget))clear();});el.addEventListener('dragover',e=>{if(drag!==null&&drag!==p.id&&canEdit()){e.preventDefault();e.dataTransfer.dropEffect='move';el.classList.toggle('drop-after',after(e));el.classList.toggle('drop-before',!after(e));}});el.addEventListener('drop',e=>{if(drag===null||!canEdit())return;e.preventDefault();const id=drag;drag=null;clear();if(id!==p.id)movePage(id,i+(after(e)?1:0));});
      const label=document.createElement('label'),cb=document.createElement('input');cb.type='checkbox';cb.checked=p.sel;cb.disabled=!canEdit();cb.addEventListener('change',()=>{if(canEdit()){p.sel=cb.checked;render();}});label.append(cb,` 第 ${i+1} 頁`);
      const paper=document.createElement('div');paper.className='paper';paper.title=focused?'雙擊返回縮圖':'雙擊放大檢視';paper.tabIndex=0;paper.setAttribute('role','button');paper.setAttribute('aria-label',focused?'返回縮圖':`放大檢視第 ${i+1} 頁`);paper.addEventListener('dblclick',()=>toggleFocus(p.id));paper.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();toggleFocus(p.id);}});
      const key=`${p.base+p.rot}:${focused}`;let canvas=reusable.get(String(p.id));if(canvas?.dataset.previewKey===key){reusable.delete(String(p.id));}else{canvas=document.createElement('canvas');canvas.hidden=true;canvas.width=0;canvas.height=0;canvas.dataset.previewKey=key;}canvas.setAttribute('aria-label',`工作區第 ${i+1} 頁預覽`);const message=document.createElement('span');message.className='preview-message';message.textContent=busy?'處理中…':'載入預覽中…';const rot=document.createElement('small');rot.textContent=`${(p.base+p.rot)%360}°`;if(canvas.dataset.rendered==='true')message.hidden=true;paper.append(canvas,message,rot);if(!busy&&canvas.dataset.rendered!=='true')jobs.push({p,canvas,message,large:focused});
      const name=document.createElement('div');name.className='name';name.textContent=p.name;name.title=p.name;const row=document.createElement('div');row.className='actions';
      for(const [text,title,disabled,fn] of [['←','向前移動',i===0,()=>{[pages[i-1],pages[i]]=[pages[i],pages[i-1]];}],['→','向後移動',i===pages.length-1,()=>{[pages[i+1],pages[i]]=[pages[i],pages[i+1]];}],['↻','旋轉 90 度',false,()=>{p.rot=(p.rot+90)%360;}],['×','刪除此頁',false,()=>pages.splice(i,1)]]){const b=document.createElement('button');b.type='button';b.textContent=text;b.title=title;b.setAttribute('aria-label',`${title}：工作區第 ${i+1} 頁`);b.disabled=disabled||!canEdit();b.addEventListener('click',()=>edit(fn));row.append(b);}
      el.append(label,paper,name,row);r.append(el);
    });
    for(const id of ['pick','files','filename','chunk'])$(id).disabled=!canEdit();
    for(const id of ['all','none','reverse','range','selectRange','merge','split'])$(id).disabled=!canEdit()||!pages.length;
    for(const id of ['rotate','remove','extract'])$(id).disabled=!canEdit()||!s;
    $('undo').disabled=!canEdit()||!history.length;$('reset').disabled=!worker&&!sources.length;for(const cv of reusable.values()){cv.width=0;cv.height=0;}queuePreviews(jobs,gen);
  }
  function edit(fn){if(!canEdit())return;history.push(pages.map(p=>({...p})));if(history.length>30)history.shift();fn();render();}
  function stop(reason){disposePreview();viewPage=0;focusId=null;epoch++;ready=false;busy=false;drag=null;if(worker)worker.terminate();worker=null;if(pending){clearTimeout(pending.timer);pending.reject(Error('處理已中止'));pending=null;}pages=[];history=[];sources=[];clearDownloads();$('files').value='';$('range').value='';$('filename').value='整理完成';$('chunk').value='1';render();if(reason)status(reason,true);}
  function call(op,args={},timeout=20000,transfer=[]){return new Promise((resolve,reject)=>{if(!worker||pending){reject(Error('處理引擎未就緒'));return;}const req=++serial;const timer=setTimeout(()=>stop('處理逾時，已終止 Worker 並清空所有文件。請重新整理網頁後重試。'),timeout);pending={req,resolve,reject,timer};try{worker.postMessage({req,op,...args},transfer);}catch{clearTimeout(timer);pending=null;reject(Error('無法啟動處理'));}});}
  async function start(){
    if(window.top!==window.self){status('此工具不得在嵌入式頁框中執行。',true);return;}if(!WORKER_SOURCE){status('PDF 引擎尚未建置。此預覽版不能匯入或輸出文件。',true);return;}
    const token=epoch;let url;try{url=URL.createObjectURL(new Blob([WORKER_SOURCE],{type:'text/javascript'}));worker=new Worker(url,{name:'pdf-rescue-engine'});worker.onmessage=({data})=>{if(token!==epoch||!pending||data.req!==pending.req)return;const p=pending;pending=null;clearTimeout(p.timer);if(data.ok)p.resolve(data.result);else p.reject(Error(data.error||'處理失敗'));};worker.onerror=e=>{e.preventDefault();if(token===epoch)stop('PDF 引擎異常，工作區已清空。請重新整理網頁。');};await call('ping',{},10000);if(token!==epoch)return;ready=true;status('處理引擎就緒。請先使用非敏感測試文件。');}catch{if(token===epoch)stop('處理引擎無法啟動，已停止匯入。');}finally{if(url)URL.revokeObjectURL(url);if(token===epoch)render();}
  }
  async function add(files){if(!canEdit()||!files.length)return;const token=epoch;busy=true;render();let count=0,errors=[],notices=[];try{if(files.length>LIMIT.files){status('單次最多選取 50 份文件。');return;}
    for(const f of files){if(token!==epoch)return;const label=f.name.slice(0,160);status(`正在檢查第 ${count+errors.length+1} 份文件…`);try{if(f.size>LIMIT.file||sources.length>=LIMIT.files||sources.reduce((a,b)=>a+b.size,0)+f.size>LIMIT.total)throw Error('檔案數量或容量超限');const bytes=await f.arrayBuffer();if(token!==epoch)return;if(!hasHeader(new Uint8Array(bytes)))throw Error('檔案不是支援的 PDF');const id=++seq;const result=await call('add',{id,bytes},20000,[bytes]);if(token!==epoch)return;const compatibility=result.compatibility||{links:0,notes:0};sources.push({id,size:f.size,file:f,compatibility});if(compatibility.links||compatibility.notes)notices.push(`${label}：${compatibility.links} 個連結、${compatibility.notes} 個註解；輸出時停用連結動作，保留一般註解，請核對版面。`);history=[];for(let i=0;i<result.n;i++)pages.push({id:++seq,doc:id,index:i,name:label,base:result.rotations[i],rot:0,sel:false});count++;}catch(e){if(token!==epoch)return;errors.push(`${label}：${e.message}`);}}
    status(`成功加入 ${count} 份文件。${errors.length?'\n未加入：\n'+errors.join('\n'):''}${notices.length?'\n相容性提醒：\n'+notices.join('\n'):''}`);
    }finally{if(token===epoch){busy=false;render();}}
  }
  function download(blob,name){const u=URL.createObjectURL(blob);downloads.add(u);const a=document.createElement('a');a.href=u;a.download=name;a.rel='noopener noreferrer';document.body.append(a);a.click();a.remove();setTimeout(()=>{URL.revokeObjectURL(u);downloads.delete(u);},60000);}
  async function output(mode){if(!canEdit())return;const selected=pages.filter(p=>p.sel),items=(mode==='merge'?pages:mode==='extract'?selected:selected.length?selected:pages).map(({doc,index,rot})=>({doc,index,rot}));if(!items.length)return;const chunk=Number($('chunk').value);if(mode==='split'&&(!Number.isInteger(chunk)||chunk<1||chunk>LIMIT.pages)){status('每份頁數必須是 1 至 300 的整數。');return;}const token=epoch,name=safeName($('filename').value);busy=true;render();status('正在本機處理文件…');try{const result=await call(mode==='split'?'split':'build',{items,chunk},60000);if(token!==epoch)return;const blob=mode==='split'?result:new Blob([result],{type:'application/pdf'});if(!(blob instanceof Blob)||blob.size>LIMIT.output)throw Error('輸出資料超限或格式異常');download(blob,name+(mode==='split'?'.zip':'.pdf'));status('已建立下載檔案。請確認頁數、順序、版面及內容。'+(sources.some(s=>s.compatibility?.links||s.compatibility?.notes)?'\n相容性提醒：輸出已停用連結動作；一般註解仍需核對。書籤及其他文件層級資料可能不保留。':''));}catch(e){if(token===epoch)status(e.message,true);}finally{if(token===epoch){busy=false;render();}}}
  $('pick').addEventListener('click',()=>$('files').click());$('files').addEventListener('change',e=>{const f=[...e.target.files];e.target.value='';void add(f);});
  // Cancel browser navigation for file drops outside the import zone as well.
  window.addEventListener('dragover',e=>{if(Array.from(e.dataTransfer?.types||[]).includes('Files'))e.preventDefault();});window.addEventListener('drop',e=>{if(Array.from(e.dataTransfer?.types||[]).includes('Files'))e.preventDefault();});
  $('drop').addEventListener('dragover',e=>{e.preventDefault();if(canEdit())$('drop').classList.add('over');});$('drop').addEventListener('dragleave',()=>$('drop').classList.remove('over'));$('drop').addEventListener('drop',e=>{e.preventDefault();$('drop').classList.remove('over');void add([...e.dataTransfer.files]);});
  $('pageSize').onchange=()=>{const old=viewPage*pageSize;const n=Number($('pageSize').value);if([10,20,30,50].includes(n)){pageSize=n;viewPage=Math.floor(old/n);render();}};
  $('viewPrev').onclick=()=>changeView(-1);$('viewNext').onclick=()=>changeView(1);$('viewBack').onclick=()=>{focusId=null;render();};$('retryPreview').onclick=()=>{disposePreview();render();};
  for(const [id,delta] of [['dropPrev',-1],['dropNext',1]]){const el=$(id);el.addEventListener('dragover',e=>{if(drag!==null&&canEdit()&&!el.classList.contains('unavailable')){e.preventDefault();el.classList.add('over');}});el.addEventListener('dragleave',()=>el.classList.remove('over'));el.addEventListener('drop',e=>{el.classList.remove('over');if(drag===null||!canEdit()||el.classList.contains('unavailable'))return;e.preventDefault();const d=drag;drag=null;movePage(d,delta<0?viewPage*pageSize-1:(viewPage+1)*pageSize+1);});}
  $('all').onclick=()=>{if(canEdit()){pages.forEach(p=>p.sel=true);render();}};$('none').onclick=()=>{if(canEdit()){pages.forEach(p=>p.sel=false);render();}};
  $('selectRange').onclick=()=>{if(!canEdit())return;try{const set=parseRange($('range').value,pages.length);pages.forEach((p,i)=>p.sel=set.has(i));render();status(`已選取 ${set.size} 頁。`);}catch(e){status(e.message);}};
  $('reverse').onclick=()=>edit(()=>pages.reverse());$('rotate').onclick=()=>edit(()=>pages.filter(p=>p.sel).forEach(p=>{p.rot=(p.rot+90)%360;}));$('remove').onclick=()=>edit(()=>{pages=pages.filter(p=>!p.sel);});$('undo').onclick=()=>{if(canEdit()&&history.length){pages=history.pop();render();}};
  $('reset').onclick=()=>{if(!confirm('清空所有文件、頁面及復原紀錄？已下載的檔案不會刪除。'))return;stop();status('工作區已清空。');void start();};for(const mode of ['merge','extract','split'])$(mode).onclick=()=>void output(mode);
  window.addEventListener('pagehide',()=>stop());window.addEventListener('pageshow',e=>{if(e.persisted){stop();void start();}});
  render();void start();
})();

// NYAN SPACE THEME — independent decorative layer, no PDF data or network access.
(()=>{
  const scene=document.getElementById('spaceScene'),toggle=document.getElementById('spaceToggle');
  if(!scene||!toggle||!Element.prototype.animate)return;
  const motion=matchMedia('(prefers-reduced-motion: reduce)');
  let enabled=!motion.matches,catTimer=0,burstTimer=0,running=false,firstFlight=true;
  const live=new Set(),rand=(a,b)=>a+Math.random()*(b-a);
  function remove(node){for(const animation of node.getAnimations({subtree:true}))animation.cancel();node.remove();live.delete(node);}
  function add(template){const node=document.getElementById(template).content.firstElementChild.cloneNode(true);scene.append(node);live.add(node);return node;}
  function finish(node,animation){animation.finished.then(()=>remove(node),()=>remove(node));}
  function cat(){
    if(!running)return;
    const node=add('spaceCatTemplate'),w=node.getBoundingClientRect().width;
    const height=Math.max(10,innerHeight-70),headerBand=scrollY<100&&(firstFlight||Math.random()<.45);
    const y=Math.round(headerBand?rand(Math.min(55,height),Math.min(143,height)):rand(10,height));firstFlight=false;
    const duration=Math.max(6000,Math.min(12000,(innerWidth+w)/.17));
    const animation=node.animate([{transform:`translate3d(${-w-12}px,${y}px,0)`},{transform:`translate3d(${innerWidth+12}px,${y}px,0)`}],{duration,easing:'linear',fill:'both'});
    finish(node,animation);catTimer=setTimeout(cat,duration+rand(3000,11000));
  }
  function burst(){
    if(!running)return;
    const node=add('spaceBurstTemplate'),x=Math.round(rand(0,Math.max(1,innerWidth-35))),y=Math.round(rand(0,Math.max(1,innerHeight-35))),scale=rand(.45,1.1);
    const pose=s=>`translate3d(${x}px,${y}px,0) scale(${s*scale})`;
    finish(node,node.animate([{transform:pose(.15),opacity:0},{transform:pose(.52),opacity:.95,offset:.25},{transform:pose(1.15),opacity:0}],{duration:rand(750,1450),fill:'both',easing:'ease-out'}));
    burstTimer=setTimeout(burst,rand(650,2100));
  }
  function stop(){running=false;clearTimeout(catTimer);clearTimeout(burstTimer);for(const node of [...live])remove(node);}
  function sync(){toggle.setAttribute('aria-pressed',String(enabled));toggle.textContent=enabled?'暫停星空動畫':'開啟星空動畫';if(!enabled||document.hidden){stop();return;}if(running)return;running=true;catTimer=setTimeout(cat,rand(150,850));burstTimer=setTimeout(burst,rand(100,650));}
  toggle.addEventListener('click',()=>{enabled=!enabled;sync();});
  motion.addEventListener('change',event=>{enabled=!event.matches;sync();});
  document.addEventListener('visibilitychange',sync);window.addEventListener('pagehide',stop);window.addEventListener('pageshow',sync);sync();
})();
