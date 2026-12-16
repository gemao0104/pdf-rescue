(()=>{
 const el=id=>document.getElementById(id);
 const step=window.toolmanProbe||0;
 const msg=el('status')?.textContent||'';
 if(!step){
   if(!msg.includes('處理引擎就緒'))return step+10;
   if(location.origin!=='https://toolman.invalid'||document.querySelectorAll('#spaceCatTemplate').length!==1)return -1;
   const dt=new DataTransfer();
   const bytes=Uint8Array.from(atob('TEST_PDF'),c=>c.charCodeAt(0));
   dt.items.add(new File([bytes],'測試文件.pdf',{type:'application/pdf'}));
   window.toolmanProbe=1;
   el('files').files=dt.files;el('files').dispatchEvent(new Event('change'));return step+10;
 }
 if(step===1){
   if(document.querySelectorAll('.page canvas[data-rendered="true"]').length!==2||el('merge').disabled)return step+10;
   window.toolmanProbe=2;el('merge').click();return step+10;
 }
 if(!msg.includes('檔案已儲存')||el('split').disabled)return step+10;
 if(el('outputMemeNote').textContent!=='自己去下載找吧你')return -1;
 if(step===2){window.toolmanProbe=3;el('split').click();return step+10;}
 return 1;
})()
