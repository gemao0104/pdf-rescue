import fs from 'node:fs';
import assert from 'node:assert/strict';
const read=name=>fs.readFileSync(name,'utf8');
const source=read('post.mjs').split('const WORKER_SOURCE=')[1].split(';\n')[0];
globalThis.self=globalThis;
let result;
self.postMessage=m=>result=m;
Function(JSON.parse(source))();
let req=0;
async function send(op,args={}){
 await self.onmessage({data:{op,req:++req,...args}});
 assert.equal(result.ok,true,result.error);return result.result;
}
await send('ping');
const bytes=new Uint8Array(fs.readFileSync('fixture.pdf'));
const info=await send('add',{id:1,bytes});
assert.equal(info.n,2);
const items=[0,1].map(index=>({doc:1,index,rot:0}));
fs.writeFileSync('probe.pdf',await send('build',{items}));
fs.writeFileSync('probe.zip',new Uint8Array(await (await send('split',{items,chunk:1})).arrayBuffer()));
globalThis.location=new URL('https://toolman.invalid/index.html');
globalThis.window=new EventTarget();
let link;
globalThis.document={createElement:()=>link={click(){},remove(){}},body:{append(){}}};
const save=Function(read(new URL('save.js',import.meta.url))+';return saveResult')();
for(const state of ['ok','cancel','error']){
 const promise=save(new Blob(['x']),'test.pdf');
 window.dispatchEvent(new CustomEvent('toolman-save',{detail:{state:'error',url:'unrelated'}}));
 window.dispatchEvent(new CustomEvent('toolman-save',{detail:{state,url:link.href}}));
 if(state==='error')await assert.rejects(promise);else assert.equal(await promise,state==='ok');
}
console.log('PASS save state, cancel, error and unrelated event');

// Exercise public input constraints with synthetic data only.
async function reject(op,args,pattern){
 await self.onmessage({data:{op,req:++req,...args}});
 assert.equal(result.req,req);
 assert.equal(result.ok,false);
 assert.match(result.error,pattern);
}
await reject('add',{id:2,bytes:new Uint8Array(10)},/格式/);
await reject('add',{id:1,bytes},/識別碼/);
await reject('build',{items:[]},/沒有可輸出/);
await reject('build',{items:[{doc:1,index:2,rot:0}]},/頁面資料/);
await reject('build',{items:[{doc:1,index:0,rot:45}]},/頁面資料/);
await reject('split',{items,chunk:0},/每份頁數/);
await reject('split',{items,chunk:301},/每份頁數/);
const big=await globalThis.PDFLib.PDFDocument.create();
for(let i=0;i<301;i++)big.addPage([100,100]);
await reject('add',{id:2,bytes:await big.save()},/頁數超限/);
const again=await send('build',{items});
assert.equal((await globalThis.PDFLib.PDFDocument.load(again)).getPageCount(),2);
console.log('PASS eight invalid inputs rejected, successful export after rejection');
