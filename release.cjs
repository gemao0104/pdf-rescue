'use strict';
// Only a successful dependency audit, actual engine tests and browser test can create release/.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),{spawnSync}=require('node:child_process');
const dir=__dirname,release=path.join(dir,'release'),dist=path.join(dir,'dist');
// MS-SHLLINK: Unicode relative document target + local icon hint.
// No executable, command arguments, network path, or absolute build-machine path.
function makeDocumentShortcut(){
  const header=Buffer.alloc(0x4c);
  header.writeUInt32LE(0x4c,0);
  Buffer.from('0114020000000000c000000000000046','hex').copy(header,4);
  header.writeUInt32LE(0xcc,20); // HasName | HasRelativePath | HasIconLocation | IsUnicode
  header.writeUInt32LE(0x20,24); // FILE_ATTRIBUTE_ARCHIVE
  header.writeUInt32LE(1,60); // SW_SHOWNORMAL
  function unicodeString(value){
    const bytes=Buffer.from(value,'utf16le'), count=Buffer.alloc(2);
    count.writeUInt16LE(bytes.length/2,0);
    return Buffer.concat([count,bytes]);
  }
  return Buffer.concat([header,unicodeString('PDF大殺器 — 開啟本機 HTML'),
    unicodeString('.\\index.html'),unicodeString('.\\icon.ico'),Buffer.alloc(4)]);
}
function addWindowsShortcut(folder){
  const html=fs.readFileSync(path.join(folder,'index.html'));
  const duplicate=path.join(folder,'PDF 大殺器.html');
  if(fs.existsSync(duplicate)&&!html.equals(fs.readFileSync(duplicate)))throw Error('Branded HTML mismatch');
  const originalIcon=path.join(folder,'PDF 大殺器.ico'), iconPath=path.join(folder,'icon.ico');
  const ico=fs.readFileSync(originalIcon);
  if(ico.length<22||ico.readUInt16LE(0)!==0||ico.readUInt16LE(2)!==1||ico.readUInt16LE(4)<1)throw Error('Invalid local icon');
  if(fs.existsSync(iconPath))throw Error('Unexpected existing icon.ico');
  fs.renameSync(originalIcon,iconPath);
  if(fs.existsSync(duplicate))fs.unlinkSync(duplicate);
  fs.writeFileSync(path.join(folder,'PDF大殺器.lnk'),makeDocumentShortcut());
  fs.writeFileSync(path.join(folder,'Windows-捷徑說明.txt'),[
    '請先完整解壓縮。PDF大殺器.lnk 指向同一資料夾的 index.html，沒有任何執行指令。',
    '捷徑與 index.html、icon.ico 請一起保留。若 Windows 無法解析相對路徑，直接雙擊 index.html 即可。',
    'Windows 不保證支援捷徑圖示的相對路徑；若顯示預設圖示，請在捷徑內容 > 變更圖示，選擇同資料夾的 icon.ico。',
    '本捷徑未經 Windows Explorer 實機驗證。若機關阻擋捷徑，請勿解除政策。'
  ].join('\r\n')+'\r\n','utf8');
}
function main(){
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
  addWindowsShortcut(release);
  fs.writeFileSync(path.join(release,'TEST-RESULTS.txt'),`Automated release gate passed: ${new Date().toISOString()}\nNot an official security certification. Independent security review and deployment approval required.\n\n`+logs.join('\n\n'));
  fs.writeFileSync(path.join(release,'SHA256SUMS'),fs.readdirSync(release).filter(n=>n!=='SHA256SUMS').sort().map(n=>crypto.createHash('sha256').update(fs.readFileSync(path.join(release,n))).digest('hex')+'  '+n).join('\n')+'\n');
  console.log('Release gate passed. release/index.html is the deployment artifact.');
}catch(e){fs.rmSync(release,{recursive:true,force:true});console.error('RELEASE BLOCKED:',e.message);process.exitCode=1;}

}
if(require.main===module)main();
module.exports={makeDocumentShortcut,addWindowsShortcut};
