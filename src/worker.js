'use strict';
// PDF parsing is isolated from the UI. No network or persistent storage APIs.
const docs=new Map();let totalBytes=0,totalPages=0,working=false;
function publicError(message){const e=new Error(message);e.public=true;return e;}
// Compatibility policy: admit passive markup and ordinary links. Never copy link
// destinations/actions into outputs. Check before mutating the parsed input.
function checkDocument(doc,output=false){
  const {PDFName,PDFDict,PDFArray,PDFStream,PDFString,PDFHexString}=PDFLib;
  const name=k=>PDFName.of(k), lookup=(d,k)=>doc.context.lookup(d.get(name(k))), kind=(d,k)=>{const v=lookup(d,k);return v instanceof PDFName?v.decodeText():null;};
  const denyKeys=['AA','JS','JavaScript','EmbeddedFiles','EF','AF','XFA','RichMediaContent','RichMediaSettings','3DD','3DA','Collection','Perms','DSS','OpenAction'];
  const denyActions=new Set(['Launch','JavaScript','GoToR','GoToE','SubmitForm','ResetForm','ImportData','Rendition','Movie','Sound','Hide','Named','SetOCGState','Thread','Trans','GoTo3DView','RichMediaExecute','SetState','NoOp']);
  const denySubtypes=new Set(['Widget','FileAttachment','RichMedia','Screen','Movie','Sound','3D','Projection']);
  const passive=new Set(['Text','Highlight','Underline','StrikeOut','Squiggly','FreeText','Ink','Square','Circle','Line','Polygon','PolyLine','Stamp','Caret','Popup']);
  const unsafe=()=>publicError('不支援含腳本、危險動作、附件或不明互動內容的 PDF');
  const validAction=a=>{
    if(!(a instanceof PDFDict)||a.has(name('Next')))throw unsafe();
    const k=kind(a,'S');
    if(k==='URI'){
      const uri=lookup(a,'URI');if(!(uri instanceof PDFString||uri instanceof PDFHexString))throw unsafe();
      if(!/^(?:https?:\/\/|mailto:)/i.test(uri.decodeText())||/[\x00-\x20\x7f]/.test(uri.decodeText()))throw unsafe();
    }else if(k==='GoTo'){
      const dest=lookup(a,'D');if(!(dest instanceof PDFArray||dest instanceof PDFName||dest instanceof PDFString||dest instanceof PDFHexString))throw unsafe();
    }else throw unsafe();
  };
  if(doc.catalog.has(name('AcroForm')))throw publicError('暫不支援互動式表單或數位簽章；請以核准的 PDF 工具處理');
  // Traverse every parsed object, including direct dictionaries in streams/arrays.
  // References are covered by enumerating the indirect object table; do not recurse
  // into references (cycles). This is a conservative structural screen, not AV.
  const pending=doc.context.enumerateIndirectObjects().map(([,o])=>o),seen=new Set();
  while(pending.length){
    const o=pending.pop();if(seen.has(o))continue;seen.add(o);if(seen.size>500000)throw publicError('PDF 結構過於複雜');
    if(o instanceof PDFStream){pending.push(o.dict);continue;}
    if(o instanceof PDFArray){for(let i=0;i<o.size();i++)pending.push(o.get(i));continue;}
    if(!(o instanceof PDFDict))continue;
    if(denyKeys.some(k=>o.has(name(k))))throw unsafe();
    const t=kind(o,'Type'),sub=kind(o,'Subtype'),action=kind(o,'S');
    if(['Filespec','EmbeddedFile','Sig'].includes(t)||denySubtypes.has(sub)||denyActions.has(action))throw unsafe();
    if(t==='Action'||action==='URI'||action==='GoTo'){if(output)throw unsafe();validAction(o);}
    for(const [,v] of o.entries())pending.push(v);
  }
  const pageAnnots=[],owners=new Map();let links=0,notes=0;
  for(const p of doc.getPages()){
    if(['AA','AF','PresSteps','Trans','Dur','B'].some(k=>p.node.has(name(k))))throw publicError('不支援含頁面動作或附件的 PDF');
    const angle=p.getRotation().angle;if(!Number.isFinite(angle)||angle%90!==0)throw publicError('頁面旋轉角度不支援');
    if(!p.node.has(name('Annots')))continue;
    const a=lookup(p.node,'Annots');if(!(a instanceof PDFArray)||a.size()>10000)throw unsafe();
    const ann=[];
    for(let i=0;i<a.size();i++){
      const d=doc.context.lookup(a.get(i));if(!(d instanceof PDFDict)||owners.has(d))throw unsafe();
      const sub=kind(d,'Subtype');if(sub!=='Link'&&!passive.has(sub))throw unsafe();
      if(d.has(name('A'))){if(sub!=='Link')throw unsafe();validAction(lookup(d,'A'));}
      if(d.has(name('PA'))){if(sub!=='Link')throw unsafe();validAction(lookup(d,'PA'));}
      if(sub!=='Link'&&d.has(name('Dest')))throw unsafe();
      if(d.has(name('P'))&&lookup(d,'P')!==p.node)throw unsafe();
      owners.set(d,p.node);ann.push({d,sub});if(sub==='Link')links++;else notes++;
    }
    pageAnnots.push({p,ann});
  }
  // Keep popup/reply relations within the copied page only. Never follow a link
  // to another source page or embed an unrelated page via an annotation backref.
  for(const {p,ann} of pageAnnots)for(const {d,sub} of ann){
    for(const key of ['Popup','Parent','IRT'])if(d.has(name(key))){
      const target=lookup(d,key);if(owners.get(target)!==p.node||kind(target,'Subtype')==='Link'||sub==='Link')throw unsafe();
    }
  }
  if(!output)for(const {ann} of pageAnnots)for(const {d,sub} of ann){
    d.delete(name('P'));
    if(sub==='Link'){d.delete(name('A'));d.delete(name('Dest'));d.delete(name('PA'));}
  }
  return {links,notes};
}
async function add(id,bytes){
  if(!Number.isSafeInteger(id)||id<1||docs.has(id)||docs.size>=LIMIT.files)throw publicError('檔案數量或識別碼超限');
  if(!(bytes instanceof Uint8Array)||bytes.length>LIMIT.file||bytes.length+totalBytes>LIMIT.total||!hasHeader(bytes))throw publicError('檔案格式或容量不符');
  let pdf;try{pdf=await PDFLib.PDFDocument.load(bytes,{ignoreEncryption:false,throwOnInvalidObject:true,updateMetadata:false});}catch{throw publicError('PDF 損毀、加密或格式不支援');}
  if(pdf.isEncrypted)throw publicError('加密 PDF 不支援');const n=pdf.getPageCount();if(n<1||n+totalPages>LIMIT.pages)throw publicError('頁數超限或文件沒有頁面');const compatibility=checkDocument(pdf);
  const rotations=pdf.getPages().map(p=>((p.getRotation().angle%360)+360)%360);docs.set(id,{pdf,size:bytes.length,n});totalBytes+=bytes.length;totalPages+=n;return {n,rotations,compatibility};
}
function checkItems(items){if(!Array.isArray(items)||items.length<1||items.length>LIMIT.pages)throw publicError('沒有可輸出的頁面或頁數超限');for(const p of items){const d=docs.get(p.doc);if(!d||!Number.isInteger(p.index)||p.index<0||p.index>=d.n||![0,90,180,270].includes(p.rot))throw publicError('頁面資料錯誤');}}
async function build(items){
  checkItems(items);const out=await PDFLib.PDFDocument.create({updateMetadata:false});out.setCreator('PDF Rescue 3.1');out.setProducer('PDF Rescue 3.1');
  // Batch copy per source to preserve shared resource references and avoid excess memory.
  const groups=new Map(),copied=new Map();items.forEach((p,i)=>{if(!groups.has(p.doc))groups.set(p.doc,[]);groups.get(p.doc).push({p,i});});
  for(const [doc,group] of groups){const pp=await out.copyPages(docs.get(doc).pdf,Array.from(group, x => x.p.index));group.forEach((x,j)=>copied.set(x.i,pp[j]));}
  items.forEach((p,i)=>{const pg=copied.get(i);pg.setRotation(PDFLib.degrees((pg.getRotation().angle+p.rot+360)%360));for(const key of ['AA','AF','Metadata','PieceInfo','PresSteps','B','Trans','Dur'])pg.node.delete(PDFLib.PDFName.of(key));out.addPage(pg);const N=k=>PDFLib.PDFName.of(k);const ann=pg.node.lookup(N('Annots'));if(ann instanceof PDFLib.PDFArray)for(let j=0;j<ann.size();j++){const d=out.context.lookup(ann.get(j));d.set(N('P'),pg.ref);}});
  // Fail rather than release a PDF containing copied but unselected page objects.
  const actual=new Set(out.getPages().map(p=>p.node));for(const [,o] of out.context.enumerateIndirectObjects()){if(o instanceof PDFLib.PDFDict&&o.lookup(PDFLib.PDFName.of('Type'))===PDFLib.PDFName.of('Page')&&!actual.has(o))throw publicError('註解或資源引用了未選取的頁面，已停止輸出');}
  checkDocument(out,true);
  const result=await out.save({addDefaultPage:false,useObjectStreams:true,updateFieldAppearances:false});if(result.length>LIMIT.output)throw publicError('輸出容量超限');return result;
}
async function split(items,chunk){checkItems(items);if(!Number.isInteger(chunk)||chunk<1||chunk>LIMIT.pages)throw publicError('每份頁數不正確');let total=0;const entries=[];for(let i=0;i<items.length;i+=chunk){const bytes=await build(items.slice(i,i+chunk));total+=bytes.length;if(total>LIMIT.output)throw publicError('輸出容量超限');entries.push([`part_${String(entries.length+1).padStart(3,'0')}.pdf`,bytes]);}return zipStore(entries);}
self.onmessage=async ({data:m})=>{
  if(working||!m||!Number.isSafeInteger(m.req))return;working=true;try{let result;
    switch(m.op){case 'ping':if(!globalThis.PDFLib?.PDFDocument)throw publicError('PDF 引擎缺失');result=true;break;case 'add':result=await add(m.id,new Uint8Array(m.bytes));break;case 'build':result=await build(m.items);break;case 'split':result=await split(m.items,m.chunk);break;default:throw publicError('不支援的操作');}
    const message={req:m.req,ok:true,result};self.postMessage(message,result instanceof Uint8Array?[result.buffer]:[]);
  }catch(e){self.postMessage({req:m.req,ok:false,error:e?.public?e.message:'處理失敗：PDF 結構異常或資源不足'});}finally{working=false;}
};
