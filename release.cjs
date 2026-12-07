'use strict';
// Only a successful dependency audit, actual engine tests and browser test can create release/.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),{spawnSync}=require('node:child_process');
const dir=__dirname,release=path.join(dir,'release'),dist=path.join(dir,'dist');
fs.rmSync(release,{recursive:true,force:true});
const npm=process.env.npm_execpath;if(!npm){console.error('Run npm run release');process.exit(1);}
const logs=[];
function run(label,cmd,args){console.log('\n=== '+label+' ===');const r=spawnSync(cmd,args,{cwd:dir,encoding:'utf8',timeout:300000,maxBuffer:16*1024*1024});const log=(r.stdout||'')+(r.stderr||'');console.log(log);logs.push(label+'\n'+log);if(r.error||r.status!==0)throw Error(label+' failed: '+(r.error?.message||r.status));}
try{
  run('Dependency audit (moderate or above blocks release)',process.execPath,[npm,'audit','--omit=dev','--omit=optional','--audit-level=moderate']);
  run('Actual PDF engine and unit tests',process.execPath,[npm,'test']);
  run('Single-file site build',process.execPath,[path.join(dir,'build.cjs')]);
  run('Actual Chromium PDF workflow and independent verification',process.env.PYTHON||'python',['tests/browser_test.py']);
  fs.cpSync(dist,release,{recursive:true});
  fs.writeFileSync(path.join(release,'TEST-RESULTS.txt'),`Automated release gate passed: ${new Date().toISOString()}\nNot an official security certification. Independent security review and deployment approval required.\n\n`+logs.join('\n\n'));
  fs.writeFileSync(path.join(release,'SHA256SUMS'),fs.readdirSync(release).filter(n=>n!=='SHA256SUMS').sort().map(n=>crypto.createHash('sha256').update(fs.readFileSync(path.join(release,n))).digest('hex')+'  '+n).join('\n')+'\n');
  console.log('Release gate passed. release/index.html is the deployment artifact.');
}catch(e){fs.rmSync(release,{recursive:true,force:true});console.error('RELEASE BLOCKED:',e.message);process.exitCode=1;}
