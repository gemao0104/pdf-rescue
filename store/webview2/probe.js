(()=>{
 const el=id=>document.getElementById(id);
 const step=window.toolmanProbe||0;
 const msg=el('status')?.textContent||'';
 if(!step){
   if(!msg.includes('處理引擎就緒'))return step+10;
   if(location.origin!=='https://toolman.invalid'||document.querySelectorAll('#spaceCatTemplate').length!==1)return -1;
   // A data URL stays local. Only an enforced connect-src violation counts.
   if(!window.tmCsp){
     window.tmCsp='waiting';
     document.addEventListener('securitypolicyviolation',e=>{
       if(e.effectiveDirective==='connect-src' && e.disposition==='enforce' &&
           e.blockedURI.startsWith('data'))window.tmCsp='denied';
     });
     fetch('data:text/plain,toolman-local-probe').then(()=>{window.tmCsp='allowed';},()=>{});
     return 10;
   }
   if(window.tmCsp==='allowed')return -1;
   if(window.tmCsp!=='denied')return 10;
   if(window.toolmanIdle){if(!window.idleSeen){window.idleSeen=true;return 14;}return performance.now()>=16000?1:14;}
   const dt=new DataTransfer();
   const bytes=Uint8Array.from(atob('TEST_PDF'),c=>c.charCodeAt(0));
   dt.items.add(new File([bytes],'測試文件.pdf',{type:'application/pdf'}));
   window.toolmanProbe=1;
   el('files').files=dt.files;el('files').dispatchEvent(new Event('change'));return step+10;
 }
 if(step===1){
   if(document.querySelectorAll('.page canvas[data-rendered="true"]').length!==2||el('merge').disabled)return step+10;
   if(window.tmMode==='preview'){
     if(!window.previewSeen){window.previewSeen=true;return 15;}
     return performance.now()>=16000?1:15;
   }
   const splitOnly=window.tmMode==='split';
   if(splitOnly && el('split').disabled)return 11;
   window.toolmanProbe=splitOnly?3:2;
   el(splitOnly?'split':'merge').click();return splitOnly?13:11;
 }
 if(!msg.includes('檔案已儲存')||el('split').disabled)return step+10;
 if(el('outputMemeNote').textContent!=='自己去下載找吧你')return -1;
 if(step===2 && window.tmMode!=='merge'){window.toolmanProbe=3;el('split').click();return step+10;}
 if(window.toolmanSettle===undefined)window.toolmanSettle=performance.now();
 if(performance.now()-window.toolmanSettle<3000||performance.now()<16000)return 13;
 return 1;
})()
