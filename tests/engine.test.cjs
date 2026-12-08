'use strict';
// Requires the actual locked PDF engine. No fixture/mock engine is allowed in this suite.
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const lib=require('pdf-lib');
function harness(){const messages=[];const sandbox={PDFLib:lib,Uint8Array,DataView,TextEncoder,Blob,Map,Set,Array,Number,Error,Object,String,console,self:{postMessage:m=>messages.push(m)}};vm.createContext(sandbox);vm.runInContext(fs.readFileSync(__dirname+'/../src/common.js','utf8')+'\n'+fs.readFileSync(__dirname+'/../src/worker.js','utf8'),sandbox);let req=0;return async(op,args={})=>{await sandbox.self.onmessage({data:{op,req:++req,...args}});return messages.pop();};}
async function fixture(sizes,modify){const d=await lib.PDFDocument.create();for(const [w,h,rot] of sizes){const p=d.addPage([w,h]);if(rot)p.setRotation(lib.degrees(rot));p.drawText('TEST ONLY',{x:25,y:25});}if(modify)modify(d);return d.save({useObjectStreams:true});}
const item=(doc,index,rot=0)=>({doc,index,rot});
test('real engine: load, multi-source merge, reorder, existing rotation, extraction',async()=>{const run=harness();assert.equal((await run('ping')).ok,true);const a=await fixture([[210,310,0],[220,320,90]]),b=await fixture([[230,330,0]]);assert.equal((await run('add',{id:1,bytes:a})).ok,true);assert.equal((await run('add',{id:2,bytes:b})).ok,true);const result=await run('build',{items:[item(2,0),item(1,1,90),item(1,0)]});assert.equal(result.ok,true,result.error);const pdf=await lib.PDFDocument.load(result.result);assert.deepEqual(pdf.getPages().map(p=>[p.getWidth(),p.getHeight(),p.getRotation().angle]),[[230,330,0],[220,320,180],[210,310,0]]);const extract=await run('build',{items:[item(1,1)]});assert.equal((await lib.PDFDocument.load(extract.result)).getPageCount(),1);});
test('real engine: ZIP split independently read local file headers and reload PDFs',async()=>{const run=harness();const a=await fixture([[210,310],[220,320],[230,330]]);assert.equal((await run('add',{id:1,bytes:a})).ok,true);const r=await run('split',{items:[item(1,0),item(1,1),item(1,2)],chunk:2});assert.equal(r.ok,true,r.error);const bytes=new Uint8Array(await r.result.arrayBuffer()),view=new DataView(bytes.buffer);let offset=0;const counts=[];while(view.getUint32(offset,true)===0x04034b50){const len=view.getUint32(offset+18,true),start=offset+30+view.getUint16(offset+26,true)+view.getUint16(offset+28,true);counts.push((await lib.PDFDocument.load(bytes.subarray(start,start+len))).getPageCount());offset=start+len;}assert.deepEqual(counts,[2,1]);});
test('real engine: reject malformed, form/action PDFs and invalid output',async()=>{const run=harness();assert.equal((await run('add',{id:1,bytes:new TextEncoder().encode('%PDF-1.7\ninvalid')})).ok,false);const d=await fixture([[200,300]],doc=>{doc.catalog.set(lib.PDFName.of('OpenAction'),doc.context.obj({S:'JavaScript',JS:lib.PDFString.of('void(0)')}));});assert.equal((await run('add',{id:2,bytes:d})).ok,false);const form=await fixture([[200,300]],doc=>{doc.getForm().createTextField('test');});assert.equal((await run('add',{id:4,bytes:form})).ok,false);assert.equal((await run('build',{items:[item(999,0)]})).ok,false);assert.equal((await run('split',{items:[],chunk:0})).ok,false);});

const N=k=>lib.PDFName.of(k);
function annotate(doc,dicts){const page=doc.getPage(0);const refs=dicts.map(d=>doc.context.register(doc.context.obj({Type:'Annot',Rect:[10,10,90,30],P:page.ref,...d})));page.node.set(N('Annots'),doc.context.obj(refs));return refs;}
const uri=u=>({S:'URI',URI:lib.PDFString.of(u)});
test('compatibility: ordinary URI/internal links, notes and highlights import; export disables link actions and keeps notes, no hidden source pages',async()=>{
  const run=harness();const bytes=await fixture([[200,300],[230,330]],doc=>annotate(doc,[
    {Subtype:'Link',A:uri('https://example.invalid/test')},
    {Subtype:'Link',Dest:[doc.getPage(1).ref,'Fit']},
    {Subtype:'Text',Contents:lib.PDFString.of('TEST NOTE')},
    {Subtype:'Highlight',QuadPoints:[10,30,90,30,10,10,90,10],C:[1,1,0]}
  ]));
  const added=await run('add',{id:1,bytes});assert.equal(added.ok,true,added.error);assert.equal(added.result.compatibility.links,2);assert.equal(added.result.compatibility.notes,2);
  const r=await run('build',{items:[item(1,0,90)]});assert.equal(r.ok,true,r.error);const out=await lib.PDFDocument.load(r.result);assert.equal(out.getPageCount(),1);const page=out.getPage(0);assert.equal(page.getRotation().angle,90);
  const a=page.node.lookup(N('Annots'),lib.PDFArray);assert.equal(a.size(),4);for(let i=0;i<a.size();i++){const d=out.context.lookup(a.get(i));assert.equal(d.has(N('A')),false);assert.equal(d.has(N('Dest')),false);assert.equal(d.get(N('P')),page.ref);}
  assert.equal(out.context.lookup(a.get(2)).lookup(N('Contents')).decodeText(),'TEST NOTE');assert.equal(out.context.lookup(a.get(3)).lookup(N('Subtype')).decodeText(),'Highlight');assert.equal(out.context.enumerateIndirectObjects().filter(([,o])=>o instanceof lib.PDFDict&&o.lookup(N('Type'))===N('Page')).length,1);
  const z=await run('split',{items:[item(1,0),item(1,1)],chunk:1});assert.equal(z.ok,true,z.error);const raw=new Uint8Array(await z.result.arrayBuffer()),v=new DataView(raw.buffer);const start=30+v.getUint16(26,true)+v.getUint16(28,true);const part=await lib.PDFDocument.load(raw.subarray(start,start+v.getUint32(18,true)));assert.equal(part.getPage(0).node.lookup(N('Annots'),lib.PDFArray).size(),4);
});
test('compatibility: reject dangerous, chained, indirect and unknown annotation actions',async()=>{
  const run=harness();let id=0;
  const cases=[
    {Subtype:'Link',A:{S:'JavaScript',JS:lib.PDFString.of('void(0)')}},
    {Subtype:'Link',A:{S:'Launch',F:lib.PDFString.of('test')}},
    {Subtype:'Link',A:uri('javascript:void(0)')},
    {Subtype:'Link',A:uri('file:///tmp/test')},
    {Subtype:'Link',A:{...uri('https://example.invalid'),Next:{S:'GoTo',D:lib.PDFString.of('test')}}},
    {Subtype:'Text',AA:{E:{S:'JavaScript',JS:lib.PDFString.of('void(0)')}}},
    {Subtype:'FileAttachment'}, {Subtype:'Widget'}, {Subtype:'UnknownSubtype'},
    {Subtype:'Link',A:{S:'UnknownAction'}}
  ];
  for(const d of cases){const bytes=await fixture([[200,300]],doc=>annotate(doc,[d]));const r=await run('add',{id:++id,bytes});assert.equal(r.ok,false,JSON.stringify(d));}
  const indirect=await fixture([[200,300]],doc=>{const a=doc.context.register(doc.context.obj({S:'JavaScript',JS:lib.PDFString.of('void(0)')}));annotate(doc,[{Subtype:'Link',A:a}]);});assert.equal((await run('add',{id:++id,bytes:indirect})).ok,false);
  const cross=await fixture([[200,300],[230,330]],doc=>annotate(doc,[{Subtype:'Text',P:doc.getPage(1).ref}]));assert.equal((await run('add',{id:++id,bytes:cross})).ok,false);
});
