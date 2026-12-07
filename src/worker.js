'use strict';
// PDF parsing is isolated from the UI. No network or persistent storage APIs.
const docs=new Map();let totalBytes=0,totalPages=0,working=false;
function publicError(message){const e=new Error(message);e.public=true;return e;}
function checkDocument(doc){
  const {PDFName,PDFDict,PDFArray}=PDFLib;const name=k=>PDFName.of(k);
  const forbidden=['AcroForm','OpenAction','AA','AF','Collection','Perms','DSS'];
  if(forbidden.some(k=>doc.catalog.has(name(k))))throw publicError('不支援含表單、簽章、附件或文件動作的 PDF');
  if(doc.catalog.has(name('Names'))){const d=doc.catalog.lookup(name('Names'));if(!(d instanceof PDFDict)||['JavaScript','EmbeddedFiles'].some(k=>d.has(name(k))))throw publicError('不支援含腳本或附件的 PDF');}
  for(const p of doc.getPages()){
    if(['AA','AF','PresSteps','Trans','Dur','B'].some(k=>p.node.has(name(k))))throw publicError('不支援含頁面動作或附件的 PDF');
    if(p.node.has(name('Annots'))){const a=p.node.lookup(name('Annots'));if(!(a instanceof PDFArray)||a.size()>0)throw publicError('不支援含註解、連結、表單或簽章的 PDF');}
    const angle=p.getRotation().angle;if(!Number.isFinite(angle)||angle%90!==0)throw publicError('頁面旋轉角度不支援');
  }
}
async function add(id,bytes){
  if(!Number.isSafeInteger(id)||id<1||docs.has(id)||docs.size>=LIMIT.files)throw publicError('檔案數量或識別碼超限');
  if(!(bytes instanceof Uint8Array)||bytes.length>LIMIT.file||bytes.length+totalBytes>LIMIT.total||!hasHeader(bytes))throw publicError('檔案格式或容量不符');
  let pdf;try{pdf=await PDFLib.PDFDocument.load(bytes,{ignoreEncryption:false,throwOnInvalidObject:true,updateMetadata:false});}catch{throw publicError('PDF 損毀、加密或格式不支援');}
  if(pdf.isEncrypted)throw publicError('加密 PDF 不支援');const n=pdf.getPageCount();if(n<1||n+totalPages>LIMIT.pages)throw publicError('頁數超限或文件沒有頁面');checkDocument(pdf);
  const rotations=pdf.getPages().map(p=>((p.getRotation().angle%360)+360)%360);docs.set(id,{pdf,size:bytes.length,n});totalBytes+=bytes.length;totalPages+=n;return {n,rotations};
}
function checkItems(items){if(!Array.isArray(items)||items.length<1||items.length>LIMIT.pages)throw publicError('沒有可輸出的頁面或頁數超限');for(const p of items){const d=docs.get(p.doc);if(!d||!Number.isInteger(p.index)||p.index<0||p.index>=d.n||![0,90,180,270].includes(p.rot))throw publicError('頁面資料錯誤');}}
async function build(items){
  checkItems(items);const out=await PDFLib.PDFDocument.create({updateMetadata:false});out.setCreator('PDF Rescue 3.0');out.setProducer('PDF Rescue 3.0');
  // Batch copy per source to preserve shared resource references and avoid excess memory.
  const groups=new Map(),copied=new Map();items.forEach((p,i)=>{if(!groups.has(p.doc))groups.set(p.doc,[]);groups.get(p.doc).push({p,i});});
  for(const [doc,group] of groups){const pp=await out.copyPages(docs.get(doc).pdf,Array.from(group, x => x.p.index));group.forEach((x,j)=>copied.set(x.i,pp[j]));}
  items.forEach((p,i)=>{const pg=copied.get(i);pg.setRotation(PDFLib.degrees((pg.getRotation().angle+p.rot+360)%360));for(const key of ['Annots','AA','AF','Metadata','PieceInfo','PresSteps','B','Trans','Dur'])pg.node.delete(PDFLib.PDFName.of(key));out.addPage(pg);});
  const result=await out.save({addDefaultPage:false,useObjectStreams:true,updateFieldAppearances:false});if(result.length>LIMIT.output)throw publicError('輸出容量超限');return result;
}
async function split(items,chunk){checkItems(items);if(!Number.isInteger(chunk)||chunk<1||chunk>LIMIT.pages)throw publicError('每份頁數不正確');let total=0;const entries=[];for(let i=0;i<items.length;i+=chunk){const bytes=await build(items.slice(i,i+chunk));total+=bytes.length;if(total>LIMIT.output)throw publicError('輸出容量超限');entries.push([`part_${String(entries.length+1).padStart(3,'0')}.pdf`,bytes]);}return zipStore(entries);}
self.onmessage=async ({data:m})=>{
  if(working||!m||!Number.isSafeInteger(m.req))return;working=true;try{let result;
    switch(m.op){case 'ping':if(!globalThis.PDFLib?.PDFDocument)throw publicError('PDF 引擎缺失');result=true;break;case 'add':result=await add(m.id,new Uint8Array(m.bytes));break;case 'build':result=await build(m.items);break;case 'split':result=await split(m.items,m.chunk);break;default:throw publicError('不支援的操作');}
    const message={req:m.req,ok:true,result};self.postMessage(message,result instanceof Uint8Array?[result.buffer]:[]);
  }catch(e){self.postMessage({req:m.req,ok:false,error:e?.public?e.message:'處理失敗：PDF 結構異常或資源不足'});}finally{working=false;}
};
