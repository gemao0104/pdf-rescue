'use strict';
// Linux acceptance produces a staging artifact, not the final Windows package.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),{spawnSync}=require('node:child_process');
const dir=__dirname,release=path.join(dir,'release'),dist=path.join(dir,'dist');
function hash(b){return crypto.createHash('sha256').update(b).digest('hex');}
function normalize(folder){
  const entry=path.join(folder,'index.html'),duplicate=path.join(folder,'PDF 大殺器.html');
  const html=fs.readFileSync(entry);
  if(fs.existsSync(duplicate)){if(!html.equals(fs.readFileSync(duplicate)))throw Error('Branded HTML mismatch');fs.unlinkSync(duplicate);}
  const old=path.join(folder,'PDF 大殺器.ico'),icon=path.join(folder,'icon.ico');
  if(fs.existsSync(old)){if(fs.existsSync(icon))throw Error('Duplicate icon');fs.renameSync(old,icon);}
  const ico=fs.readFileSync(icon);
  if(ico.length<22||ico.readUInt16LE(0)!==0||ico.readUInt16LE(2)!==1||ico.readUInt16LE(4)<1)throw Error('Invalid icon');
  for(const n of fs.readdirSync(folder))if(/\.(lnk|exe|cmd|bat|ps1)$/i.test(n))throw Error('Unexpected executable in HTML stage: '+n);
  for(const n of ['Windows-捷徑說明.txt','Windows-啟動說明.txt'])fs.rmSync(path.join(folder,n),{force:true});
}
function writeHashes(folder){
  const names=fs.readdirSync(folder).filter(n=>n!=='SHA256SUMS').sort();
  fs.writeFileSync(path.join(folder,'SHA256SUMS'),names.map(n=>{const p=path.join(folder,n);if(!fs.lstatSync(p).isFile())throw Error('Unexpected non-file '+n);return hash(fs.readFileSync(p))+'  '+n;}).join('\n')+'\n','utf8');
}
function main(){
  fs.rmSync(release,{recursive:true,force:true});
  const npm=process.env.npm_execpath;if(!npm){console.error('Run npm run release');process.exitCode=1;return;}
  const logs=[];
  function run(label,cmd,args){console.log('\n=== '+label+' ===');const r=spawnSync(cmd,args,{cwd:dir,encoding:'utf8',timeout:300000,maxBuffer:16*1024*1024});const log=(r.stdout||'')+(r.stderr||'');console.log(log);logs.push(label+'\n'+log);if(r.error||r.status!==0)throw Error(label+' failed: '+(r.error?.message||r.status));}
  try{
    run('Dependency audit (moderate or above blocks release)',process.execPath,[npm,'audit','--omit=dev','--omit=optional','--audit-level=moderate']);
    run('Actual PDF engine and unit tests',process.execPath,[npm,'test']);
    run('Single-file site build',process.execPath,[path.join(dir,'build.cjs')]);
    run('Actual Chromium PDF workflow and independent verification',process.env.PYTHON||'python',['tests/browser_test.py']);
    fs.cpSync(dist,release,{recursive:true});normalize(release);
    fs.writeFileSync(path.join(release,'TEST-RESULTS.txt'),`Linux web and PDF gates passed: ${new Date().toISOString()}\nWindows launcher gate still required; this staging artifact is not final.\nNot an official security certification. Independent review and deployment approval required.\n\n`+logs.join('\n\n'));
    writeHashes(release);console.log('Linux staging gate passed. Windows build and acceptance still required.');
  }catch(e){fs.rmSync(release,{recursive:true,force:true});console.error('RELEASE BLOCKED:',e.message);process.exitCode=1;}
}
if(require.main===module)main();
module.exports={normalize,writeHashes};
