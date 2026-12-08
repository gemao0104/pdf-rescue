'use strict';
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),vm=require('node:vm');
const root=__dirname,read=f=>fs.readFileSync(path.join(root,f),'utf8');
const hash=s=>crypto.createHash('sha256').update(s).digest('base64');
const hex=b=>crypto.createHash('sha256').update(b).digest('hex');
const jsString=v=>JSON.stringify(v).replace(/</g,'\\u003c').replace(/\u2028/g,'\\u2028').replace(/\u2029/g,'\\u2029');
// PDF.js ships one self-contained ESM worker. Convert only its module wrapper
// for the classic Blob Worker path (file: documents can have opaque origins).
// Any unexpected module syntax fails the build; do not widen CSP or use eval.
function classicPreviewWorker(source){
  const tail=source.match(/\bexport\s*\{([^{}]+)\}\s*;?\s*$/);
  if(!tail||!tail[1].includes('WorkerMessageHandler'))throw Error('Unrecognized PDF.js worker export; review pinned vendor source');
  const body=source.slice(0,tail.index).replace(/\bimport\.meta\.url\b/g,'self.location.href');
  const classic="'use strict';\n"+body;
  try{new vm.Script(classic);}catch(e){throw Error('PDF.js classic worker syntax check failed: '+e.message);}
  return classic;
}
function makeHtml(worker,style=read('src/style.css'),appCode=read('src/app.js'),preview=null){
  // Embed worker source as a JS string, escaped so arbitrary library text cannot close the script tag.
  if(preview){
    if(!appCode.includes('PDF_RESCUE_PREVIEW_V31_FILE_FIX')||!appCode.includes('queuePreviews')||!appCode.includes("document.createElement('canvas')"))throw Error('Preview UI mismatch: replace src/app.js with v3.1 file-mode fix');
    if(!style.includes('PDF_RESCUE_PREVIEW_V31_FIX2')||!style.includes('.paper canvas'))throw Error('Preview CSS mismatch: replace src/style.css with v3.1 preview fix 2');
  }
  const prefix=preview?preview.main+'\n;\n':'';
  const app=prefix+'(()=>{\nconst WORKER_SOURCE='+jsString(worker)+';\nconst PDF_PREVIEW_API='+(preview?preview.api:'null')+';\nconst PDF_PREVIEW_WORKER='+jsString(preview?.worker||'')+';\nconst PDF_PREVIEW_ASSETS='+jsString(preview?.assets||{})+';\n'+read('src/common.js')+'\n'+appCode+'\n})();';
  if(/<\/script/i.test(app)||/<\/style/i.test(style))throw Error('Unsafe closing tag in source');
  if(preview){const check=require('node:child_process').spawnSync(process.execPath,['--check','--input-type=module'],{input:app,encoding:'utf8',maxBuffer:8*1024*1024});if(check.status!==0)throw Error('Module syntax validation failed: '+check.stderr);}else new vm.Script(app);
  const csp=`default-src 'none'; script-src 'sha256-${hash(app)}'; script-src-attr 'none'; style-src 'sha256-${hash(style)}'; style-src-attr 'none'; connect-src 'none'; worker-src blob:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-src 'none'; img-src data:; font-src 'none'; media-src 'none'; manifest-src 'none'`;
  const template=read('src/index.template.html');
  // Fail closed on a mixed v3.0/v3.1 upload. The old template had a plain <script>
  // and lacked preview controls; its replacement silently ignored __MODULE__.
  const marker='<script__MODULE__>__APP__</script>';
  for(const token of [marker,'__CSP__','__STYLE__']){
    if(template.split(token).length!==2)throw Error('HTML template mismatch: replace src/index.template.html with the v3.1 fix (missing or repeated '+token+')');
  }
  for(const id of ['pageSize','viewPrev','viewNext','viewCount','viewBack','retryPreview','crossDrop','dropPrev','dropNext']){
    if(!template.includes('id="'+id+'"'))throw Error('HTML template missing v3.1 preview control: '+id);
  }
  const scriptTag=preview?'<script type="module">':'<script>';
  const html=template.replace('__CSP__',()=>csp).replace('__STYLE__',()=>style).replace(marker,()=>scriptTag+app+'</script>');
  // Verify the exact emitted script type and content, not only JS syntax.
  const scripts=[...html.matchAll(/<script([^>]*)>([\s\S]*?)<\/script>/gi)];
  if(scripts.length!==1||scripts[0][1]!== (preview?' type="module"':'')||scripts[0][2]!==app||!csp.includes("'sha256-"+hash(scripts[0][2])+"'"))throw Error('Generated script type/content/CSP hash mismatch');
  return {html,csp};
}
function writeBrandedEntry(out,html){
  // Keep the web entry point unchanged; the desktop-friendly file is byte-identical.
  const entry=Buffer.from(html,'utf8');
  fs.writeFileSync(path.join(out,'index.html'),entry);
  fs.writeFileSync(path.join(out,'PDF 大殺器.html'),entry);
  // The tab icon is a local embedded PNG. Also export an ICO for Windows shortcuts.
  const iconMatch=html.match(/<link rel="icon" type="image\/png" sizes="64x64" href="data:image\/png;base64,([A-Za-z0-9+/=]+)">/);
  if(!iconMatch)throw Error('Missing embedded PDF 大殺器 favicon: replace src/index.template.html');
  const icon=Buffer.from(iconMatch[1],'base64');
  if(icon.length<33||!icon.subarray(0,8).equals(Buffer.from([137,80,78,71,13,10,26,10]))||icon.readUInt32BE(16)!==64||icon.readUInt32BE(20)!==64)throw Error('Invalid embedded favicon');
  const ico=Buffer.alloc(22);ico.writeUInt16LE(1,2);ico.writeUInt16LE(1,4);ico[6]=64;ico[7]=64;ico.writeUInt16LE(1,10);ico.writeUInt16LE(32,12);ico.writeUInt32LE(icon.length,14);ico.writeUInt32LE(22,18);
  fs.writeFileSync(path.join(out,'PDF 大殺器.ico'),Buffer.concat([ico,icon]));
}
function main(){
  // Fail closed: remove old build and never make a release with a stub engine.
  const out=path.join(root,'dist');fs.rmSync(out,{recursive:true,force:true});
  const lock=JSON.parse(read('package-lock.json'));
  for(const [p,record] of Object.entries(lock.packages)){if(!p)continue;if(record.optional&&!fs.existsSync(path.join(root,p,'package.json')))continue;const installed=JSON.parse(read(p+'/package.json'));if(installed.version!==record.version||!record.integrity?.startsWith('sha512-'))throw Error('Dependency lock mismatch: '+p);}
  const vendor=read('node_modules/pdf-lib/dist/pdf-lib.min.js').replace(/\n?\/\/# sourceMappingURL=.*$/m,'');if(vendor.length<100000)throw Error('PDF library missing or invalid');
  const worker=vendor+'\n;\n'+read('src/common.js')+'\n'+read('src/worker.js');new vm.Script(worker);
  const lib='node_modules/pdfjs-dist/';
  const version=JSON.parse(read(lib+'package.json')).version;if(version!=='6.5.438')throw Error('Unexpected preview engine version');
  const clean=s=>s.replace(/\n?\/\/# sourceMappingURL=.*$/m,'').trim();
  const main=clean(read(lib+'legacy/build/pdf.mjs')),previewWorker=clean(read(lib+'legacy/build/pdf.worker.mjs'));
  if(main.length<100000||previewWorker.length<100000)throw Error('Preview engine missing');
  // Resolve actual local bindings from the ESM export list; do not use dynamic imports or external scripts.
  const exports=main.match(/\bexport\s*\{([^{}]+)\}\s*;?\s*$/);if(!exports)throw Error('Unrecognized PDF.js exports');const bindings={};
  for(const entry of exports[1].split(',')){const m=entry.trim().match(/^([\w$]+)(?:\s+as\s+([\w$]+))?$/);if(m)bindings[m[2]||m[1]]=m[1];}
  const names=['getDocument','PDFWorker','AnnotationMode'];if(names.some(n=>!bindings[n]))throw Error('PDF.js export missing');
  const assets={};for(const [folder,kind,pattern] of [['cmaps','cMapUrl',/\.bcmap$/i],['standard_fonts','standardFontDataUrl',/\.(pfb|ttf|otf)$/i]]){for(const name of fs.readdirSync(path.join(root,lib,folder))){if(pattern.test(name))assets[kind+'/'+name]=fs.readFileSync(path.join(root,lib,folder,name)).toString('base64');}}
  if(Object.keys(assets).length<100)throw Error('Preview font/CMap resources missing');
  const {html,csp}=makeHtml(worker,undefined,undefined,{main,worker:classicPreviewWorker(previewWorker),api:'{'+names.map(n=>n+':'+bindings[n]).join(',')+'}',assets});fs.mkdirSync(out,{recursive:true});
  writeBrandedEntry(out,html);
  const notices=[];for(const [p,record] of Object.entries(lock.packages)){if(!p||record.optional&&!fs.existsSync(path.join(root,p,'package.json')))continue;const names=fs.readdirSync(path.join(root,p)).filter(n=>/^licen[cs]e|^copying|^notice/i.test(n));if(!names.length)throw Error('License notice missing: '+p);notices.push(`${p} ${record.version}\n`+names.map(n=>read(p+'/'+n)).join('\n'));}
  for(const folder of ['cmaps','standard_fonts'])for(const n of fs.readdirSync(path.join(root,lib,folder)).filter(n=>/^licen[cs]e|^copying|^notice/i.test(n)))notices.push('pdfjs-dist/'+folder+'/'+n+'\n'+read(lib+folder+'/'+n));
  fs.writeFileSync(path.join(out,'THIRD-PARTY-NOTICES.txt'),notices.join('\n\n--------------------\n\n'));
  const headers=`Content-Security-Policy: ${csp}; frame-ancestors 'none'\nReferrer-Policy: no-referrer\nX-Content-Type-Options: nosniff\nX-Frame-Options: DENY\nPermissions-Policy: camera=(), microphone=(), geolocation=(), usb=(), payment=()\nCross-Origin-Opener-Policy: same-origin\nCross-Origin-Resource-Policy: same-origin\nCache-Control: no-store\n`;
  fs.writeFileSync(path.join(out,'security-headers.txt'),headers);
  fs.writeFileSync(path.join(out,'nginx-headers.conf'),headers.trim().split('\n').map(line=>{const i=line.indexOf(': ');return `add_header ${line.slice(0,i)} "${line.slice(i+2)}" always;`;}).join('\n')+'\n');
  fs.writeFileSync(path.join(out,'SBOM.json'),JSON.stringify({name:'pdf-rescue-secure',version:'3.1.0',packages:Object.entries(lock.packages).filter(([p])=>p).map(([p,r])=>({name:p.replace(/^node_modules\//,''),version:r.version,integrity:r.integrity,license:r.license,resolved:r.resolved}))},null,2)+'\n');
  fs.copyFileSync(path.join(root,'package-lock.json'),path.join(out,'BUILD-PACKAGE-LOCK.json'));
  fs.writeFileSync(path.join(out,'SHA256SUMS'),fs.readdirSync(out).sort().map(f=>hex(fs.readFileSync(path.join(out,f)))+'  '+f).join('\n')+'\n');
  console.log('Build complete. Review dist/SHA256SUMS; browser acceptance and approval still required.');
}
if(require.main===module){try{main();}catch(e){fs.rmSync(path.join(root,'dist'),{recursive:true,force:true});console.error('Build stopped:',e.message);process.exitCode=1;}}
module.exports={makeHtml,classicPreviewWorker,writeBrandedEntry};
