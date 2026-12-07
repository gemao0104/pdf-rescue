'use strict';
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),vm=require('node:vm');
const root=__dirname,read=f=>fs.readFileSync(path.join(root,f),'utf8');
const hash=s=>crypto.createHash('sha256').update(s).digest('base64');
const hex=b=>crypto.createHash('sha256').update(b).digest('hex');
function makeHtml(worker,style=read('src/style.css'),appCode=read('src/app.js')){
  // Embed worker source as a JS string, escaped so arbitrary library text cannot close the script tag.
  const app='const WORKER_SOURCE='+JSON.stringify(worker).replace(/</g,'\\u003c').replace(/\u2028/g,'\\u2028').replace(/\u2029/g,'\\u2029')+';\n'+read('src/common.js')+'\n'+appCode;
  if(/<\/script/i.test(app)||/<\/style/i.test(style))throw Error('Unsafe closing tag in source');new vm.Script(app);
  const csp=`default-src 'none'; script-src 'sha256-${hash(app)}'; script-src-attr 'none'; style-src 'sha256-${hash(style)}'; style-src-attr 'none'; connect-src 'none'; worker-src blob:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-src 'none'; img-src 'none'; font-src 'none'; media-src 'none'; manifest-src 'none'`;
  const html=read('src/index.template.html').replace('__CSP__',()=>csp).replace('__STYLE__',()=>style).replace('__APP__',()=>app);
  return {html,csp};
}
function main(){
  // Fail closed: remove old build and never make a release with a stub engine.
  const out=path.join(root,'dist');fs.rmSync(out,{recursive:true,force:true});
  const lock=JSON.parse(read('package-lock.json'));
  for(const [p,record] of Object.entries(lock.packages)){if(!p)continue;const installed=JSON.parse(read(p+'/package.json'));if(installed.version!==record.version||!record.integrity?.startsWith('sha512-'))throw Error('Dependency lock mismatch: '+p);}
  const vendor=read('node_modules/pdf-lib/dist/pdf-lib.min.js').replace(/\n?\/\/# sourceMappingURL=.*$/m,'');if(vendor.length<100000)throw Error('PDF library missing or invalid');
  const worker=vendor+'\n;\n'+read('src/common.js')+'\n'+read('src/worker.js');new vm.Script(worker);
  const {html,csp}=makeHtml(worker);fs.mkdirSync(out,{recursive:true});
  fs.writeFileSync(path.join(out,'index.html'),html);
  const notices=[];for(const [p,record] of Object.entries(lock.packages)){if(!p)continue;const names=fs.readdirSync(path.join(root,p)).filter(n=>/^licen[cs]e|^copying|^notice/i.test(n));if(!names.length)throw Error('License notice missing: '+p);notices.push(`${p} ${record.version}\n`+names.map(n=>read(p+'/'+n)).join('\n'));}
  fs.writeFileSync(path.join(out,'THIRD-PARTY-NOTICES.txt'),notices.join('\n\n--------------------\n\n'));
  const headers=`Content-Security-Policy: ${csp}; frame-ancestors 'none'\nReferrer-Policy: no-referrer\nX-Content-Type-Options: nosniff\nX-Frame-Options: DENY\nPermissions-Policy: camera=(), microphone=(), geolocation=(), usb=(), payment=()\nCross-Origin-Opener-Policy: same-origin\nCross-Origin-Resource-Policy: same-origin\nCache-Control: no-store\n`;
  fs.writeFileSync(path.join(out,'security-headers.txt'),headers);
  fs.writeFileSync(path.join(out,'nginx-headers.conf'),headers.trim().split('\n').map(line=>{const i=line.indexOf(': ');return `add_header ${line.slice(0,i)} "${line.slice(i+2)}" always;`;}).join('\n')+'\n');
  fs.writeFileSync(path.join(out,'SBOM.json'),JSON.stringify({name:'pdf-rescue-secure',version:'3.0.0',packages:Object.entries(lock.packages).filter(([p])=>p).map(([p,r])=>({name:p.replace(/^node_modules\//,''),version:r.version,integrity:r.integrity,license:r.license,resolved:r.resolved}))},null,2)+'\n');
  fs.writeFileSync(path.join(out,'SHA256SUMS'),fs.readdirSync(out).sort().map(f=>hex(fs.readFileSync(path.join(out,f)))+'  '+f).join('\n')+'\n');
  console.log('Build complete. Review dist/SHA256SUMS; browser acceptance and approval still required.');
}
if(require.main===module){try{main();}catch(e){fs.rmSync(path.join(root,'dist'),{recursive:true,force:true});console.error('Build stopped:',e.message);process.exitCode=1;}}
module.exports={makeHtml};
