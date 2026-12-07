'use strict';
const LIMIT=Object.freeze({file:50*1024**2,total:100*1024**2,pages:300,output:150*1024**2,files:50});
function parseRange(value,n){
  if(typeof value!=='string'||value.length>1600||!Number.isInteger(n)||n<1||n>LIMIT.pages)throw Error('頁碼格式錯誤');
  const out=new Set();for(const token of value.replaceAll('，',',').split(',')){
    const m=token.trim().match(/^(\d{1,3})(?:\s*[-–]\s*(\d{1,3}))?$/);if(!m)throw Error('請使用 1,3,5-8 格式');
    const a=Number(m[1]),b=Number(m[2]||m[1]);if(a<1||b>n||a>b)throw Error('頁碼超出範圍或順序錯誤');for(let i=a;i<=b;i++)out.add(i-1);
  }return out;
}
function safeName(value){let s=String(value).normalize('NFC').replace(/[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069\\/:*?"<>|]/g,'_').trim().replace(/\.(pdf|zip)$/i,'').replace(/^[. ]+|[. ]+$/g,'');s=Array.from(s).slice(0,80).join('').replace(/[. ]+$/g,'');if(!s||/^(con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\.|$)/i.test(s))return '整理完成';return s;}
function hasHeader(bytes){return bytes instanceof Uint8Array&&bytes.length>=8&&/^%PDF-[12]\.[0-9]$/.test(String.fromCharCode(...bytes.subarray(0,8)));}
const crcTable=Uint32Array.from({length:256},(_,i)=>{for(let k=0;k<8;k++)i=(i>>>1)^((i&1)?0xedb88320:0);return i>>>0;});
function crc32(bytes){let n=0xffffffff;for(const b of bytes)n=(n>>>8)^crcTable[(n^b)&255];return (n^0xffffffff)>>>0;}
function zipStore(entries){
  if(!entries.length||entries.length>LIMIT.pages)throw Error('ZIP 項目數錯誤');
  const parts=[],central=[];let offset=0,centralSize=0;const enc=new TextEncoder();
  for(const [name,data] of entries){if(!/^part_\d{3}\.pdf$/.test(name)||!(data instanceof Uint8Array))throw Error('ZIP 項目錯誤');const n=enc.encode(name),crc=crc32(data);const h=new Uint8Array(30+n.length),v=new DataView(h.buffer);v.setUint32(0,0x04034b50,true);v.setUint16(4,20,true);v.setUint16(12,33,true);v.setUint32(14,crc,true);v.setUint32(18,data.length,true);v.setUint32(22,data.length,true);v.setUint16(26,n.length,true);h.set(n,30);const c=new Uint8Array(46+n.length),w=new DataView(c.buffer);w.setUint32(0,0x02014b50,true);w.setUint16(4,20,true);w.setUint16(6,20,true);w.setUint16(14,33,true);w.setUint32(16,crc,true);w.setUint32(20,data.length,true);w.setUint32(24,data.length,true);w.setUint16(28,n.length,true);w.setUint32(42,offset,true);c.set(n,46);parts.push(h,data);central.push(c);offset+=h.length+data.length;centralSize+=c.length;if(offset+centralSize+22>LIMIT.output)throw Error('輸出容量超限');}
  const end=new Uint8Array(22),v=new DataView(end.buffer);v.setUint32(0,0x06054b50,true);v.setUint16(8,entries.length,true);v.setUint16(10,entries.length,true);v.setUint32(12,centralSize,true);v.setUint32(16,offset,true);return new Blob([...parts,...central,end],{type:'application/zip'});
}
