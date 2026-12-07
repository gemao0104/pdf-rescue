'use strict';
(()=>{
  const $=id=>document.getElementById(id), status=(msg,fatal=false)=>{$('status').textContent=msg;$('status').classList.toggle('fatal',fatal);};
  let pages=[],history=[],sources=[],worker=null,ready=false,busy=false,serial=0,seq=0,pending=null,drag=null,epoch=0;
  const downloads=new Set();
  const canEdit=()=>ready&&!busy;
  function clearDownloads(){for(const u of downloads)URL.revokeObjectURL(u);downloads.clear();}
  function render(){
    const s=pages.filter(p=>p.sel).length;$('count').textContent=`${sources.length} 份來源 · ${pages.length} 頁 · 已選 ${s} 頁`;
    const r=$('pages');r.replaceChildren();if(!pages.length){const empty=document.createElement('div');empty.className='empty';empty.textContent='文件加入後，頁面將出現在這裡。';r.append(empty);}
    pages.forEach((p,i)=>{const el=document.createElement('article');el.className='page'+(p.sel?' selected':'');el.draggable=canEdit();el.dataset.pageId=String(p.id);
      el.addEventListener('dragstart',e=>{if(!canEdit()){e.preventDefault();return;}drag=p.id;e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',String(p.id));});
      el.addEventListener('dragend',()=>{drag=null;});el.addEventListener('dragover',e=>{if(drag!==null&&canEdit())e.preventDefault();});el.addEventListener('drop',e=>{if(drag===null||!canEdit())return;e.preventDefault();const from=pages.findIndex(q=>q.id===drag);drag=null;if(from>=0&&from!==i)edit(()=>pages.splice(i,0,pages.splice(from,1)[0]));});
      const label=document.createElement('label'),cb=document.createElement('input');cb.type='checkbox';cb.checked=p.sel;cb.disabled=!canEdit();cb.addEventListener('change',()=>{if(canEdit()){p.sel=cb.checked;render();}});label.append(cb,` 第 ${i+1} 頁`);
      const paper=document.createElement('div');paper.className='paper';const no=document.createElement('b'),rot=document.createElement('small');no.textContent=`P. ${p.index+1}`;rot.textContent=`${(p.base+p.rot)%360}°`;paper.append(no,rot);
      const name=document.createElement('div');name.className='name';name.textContent=p.name;name.title=p.name;const row=document.createElement('div');row.className='actions';
      for(const [text,title,disabled,fn] of [['←','向前移動',i===0,()=>{[pages[i-1],pages[i]]=[pages[i],pages[i-1]];}],['→','向後移動',i===pages.length-1,()=>{[pages[i+1],pages[i]]=[pages[i],pages[i+1]];}],['↻','旋轉 90 度',false,()=>{p.rot=(p.rot+90)%360;}],['×','刪除此頁',false,()=>pages.splice(i,1)]]){const b=document.createElement('button');b.type='button';b.textContent=text;b.title=title;b.setAttribute('aria-label',`${title}：工作區第 ${i+1} 頁`);b.disabled=disabled||!canEdit();b.addEventListener('click',()=>edit(fn));row.append(b);}
      el.append(label,paper,name,row);r.append(el);
    });
    for(const id of ['pick','files','filename','chunk'])$(id).disabled=!canEdit();
    for(const id of ['all','none','reverse','range','selectRange','merge','split'])$(id).disabled=!canEdit()||!pages.length;
    for(const id of ['rotate','remove','extract'])$(id).disabled=!canEdit()||!s;
    $('undo').disabled=!canEdit()||!history.length;$('reset').disabled=!worker&&!sources.length;
  }
  function edit(fn){if(!canEdit())return;history.push(pages.map(p=>({...p})));if(history.length>30)history.shift();fn();render();}
  function stop(reason){epoch++;ready=false;busy=false;drag=null;if(worker)worker.terminate();worker=null;if(pending){clearTimeout(pending.timer);pending.reject(Error('處理已中止'));pending=null;}pages=[];history=[];sources=[];clearDownloads();$('files').value='';$('range').value='';$('filename').value='整理完成';$('chunk').value='1';render();if(reason)status(reason,true);}
  function call(op,args={},timeout=20000,transfer=[]){return new Promise((resolve,reject)=>{if(!worker||pending){reject(Error('處理引擎未就緒'));return;}const req=++serial;const timer=setTimeout(()=>stop('處理逾時，已終止 Worker 並清空所有文件。請重新整理網頁後重試。'),timeout);pending={req,resolve,reject,timer};try{worker.postMessage({req,op,...args},transfer);}catch{clearTimeout(timer);pending=null;reject(Error('無法啟動處理'));}});}
  async function start(){
    if(window.top!==window.self){status('此工具不得在嵌入式頁框中執行。',true);return;}if(!WORKER_SOURCE){status('PDF 引擎尚未建置。此預覽版不能匯入或輸出文件。',true);return;}
    const token=epoch;let url;try{url=URL.createObjectURL(new Blob([WORKER_SOURCE],{type:'text/javascript'}));worker=new Worker(url,{name:'pdf-rescue-engine'});worker.onmessage=({data})=>{if(token!==epoch||!pending||data.req!==pending.req)return;const p=pending;pending=null;clearTimeout(p.timer);if(data.ok)p.resolve(data.result);else p.reject(Error(data.error||'處理失敗'));};worker.onerror=e=>{e.preventDefault();if(token===epoch)stop('PDF 引擎異常，工作區已清空。請重新整理網頁。');};await call('ping',{},10000);if(token!==epoch)return;ready=true;status('處理引擎就緒。請先使用非敏感測試文件。');}catch{if(token===epoch)stop('處理引擎無法啟動，已停止匯入。');}finally{if(url)URL.revokeObjectURL(url);if(token===epoch)render();}
  }
  async function add(files){if(!canEdit()||!files.length)return;const token=epoch;busy=true;render();let count=0,errors=[];try{if(files.length>LIMIT.files){status('單次最多選取 50 份文件。');return;}
    for(const f of files){if(token!==epoch)return;const label=f.name.slice(0,160);status(`正在檢查第 ${count+errors.length+1} 份文件…`);try{if(f.size>LIMIT.file||sources.length>=LIMIT.files||sources.reduce((a,b)=>a+b.size,0)+f.size>LIMIT.total)throw Error('檔案數量或容量超限');const bytes=await f.arrayBuffer();if(token!==epoch)return;if(!hasHeader(new Uint8Array(bytes)))throw Error('檔案不是支援的 PDF');const id=++seq;const result=await call('add',{id,bytes},20000,[bytes]);if(token!==epoch)return;sources.push({id,size:f.size});history=[];for(let i=0;i<result.n;i++)pages.push({id:++seq,doc:id,index:i,name:label,base:result.rotations[i],rot:0,sel:false});count++;}catch(e){if(token!==epoch)return;errors.push(`${label}：${e.message}`);}}
    status(`成功加入 ${count} 份文件。${errors.length?'\n未加入：\n'+errors.join('\n'):''}`);
    }finally{if(token===epoch){busy=false;render();}}
  }
  function download(blob,name){const u=URL.createObjectURL(blob);downloads.add(u);const a=document.createElement('a');a.href=u;a.download=name;a.rel='noopener noreferrer';document.body.append(a);a.click();a.remove();setTimeout(()=>{URL.revokeObjectURL(u);downloads.delete(u);},60000);}
  async function output(mode){if(!canEdit())return;const selected=pages.filter(p=>p.sel),items=(mode==='merge'?pages:mode==='extract'?selected:selected.length?selected:pages).map(({doc,index,rot})=>({doc,index,rot}));if(!items.length)return;const chunk=Number($('chunk').value);if(mode==='split'&&(!Number.isInteger(chunk)||chunk<1||chunk>LIMIT.pages)){status('每份頁數必須是 1 至 300 的整數。');return;}const token=epoch,name=safeName($('filename').value);busy=true;render();status('正在本機處理文件…');try{const result=await call(mode==='split'?'split':'build',{items,chunk},60000);if(token!==epoch)return;const blob=mode==='split'?result:new Blob([result],{type:'application/pdf'});if(!(blob instanceof Blob)||blob.size>LIMIT.output)throw Error('輸出資料超限或格式異常');download(blob,name+(mode==='split'?'.zip':'.pdf'));status('已建立下載檔案。請確認頁數、順序、版面及內容。');}catch(e){if(token===epoch)status(e.message,true);}finally{if(token===epoch){busy=false;render();}}}
  $('pick').addEventListener('click',()=>$('files').click());$('files').addEventListener('change',e=>{const f=[...e.target.files];e.target.value='';void add(f);});
  // Cancel browser navigation for file drops outside the import zone as well.
  window.addEventListener('dragover',e=>{if(Array.from(e.dataTransfer?.types||[]).includes('Files'))e.preventDefault();});window.addEventListener('drop',e=>{if(Array.from(e.dataTransfer?.types||[]).includes('Files'))e.preventDefault();});
  $('drop').addEventListener('dragover',e=>{e.preventDefault();if(canEdit())$('drop').classList.add('over');});$('drop').addEventListener('dragleave',()=>$('drop').classList.remove('over'));$('drop').addEventListener('drop',e=>{e.preventDefault();$('drop').classList.remove('over');void add([...e.dataTransfer.files]);});
  $('all').onclick=()=>{if(canEdit()){pages.forEach(p=>p.sel=true);render();}};$('none').onclick=()=>{if(canEdit()){pages.forEach(p=>p.sel=false);render();}};
  $('selectRange').onclick=()=>{if(!canEdit())return;try{const set=parseRange($('range').value,pages.length);pages.forEach((p,i)=>p.sel=set.has(i));render();status(`已選取 ${set.size} 頁。`);}catch(e){status(e.message);}};
  $('reverse').onclick=()=>edit(()=>pages.reverse());$('rotate').onclick=()=>edit(()=>pages.filter(p=>p.sel).forEach(p=>{p.rot=(p.rot+90)%360;}));$('remove').onclick=()=>edit(()=>{pages=pages.filter(p=>!p.sel);});$('undo').onclick=()=>{if(canEdit()&&history.length){pages=history.pop();render();}};
  $('reset').onclick=()=>{if(!confirm('清空所有文件、頁面及復原紀錄？已下載的檔案不會刪除。'))return;stop();status('工作區已清空。');void start();};for(const mode of ['merge','extract','split'])$(mode).onclick=()=>void output(mode);
  window.addEventListener('pagehide',()=>stop());window.addEventListener('pageshow',e=>{if(e.persisted){stop();void start();}});
  render();void start();
})();
