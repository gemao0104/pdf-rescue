"""Optional Authenticode release gate. Runs only on an authorized Windows signing host.
No PFX import, no private-key export, no policy changes, no certificate creation.
"""
from __future__ import annotations
import datetime as dt
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import struct
import sys
import tempfile
from urllib.parse import urlsplit
from windows_pack import EXE, sha, verify_hashes, write_hashes, verify_pe


def config():
    sha1 = os.environ.get('PDF_SIGN_CERT_SHA1', '').strip().upper()
    sha256 = os.environ.get('PDF_SIGN_CERT_SHA256', '').strip().upper()
    timestamp = os.environ.get('PDF_SIGN_TIMESTAMP_URL', '').strip()
    u = urlsplit(timestamp)
    if not re.fullmatch(r'[A-F0-9]{40}', sha1) or not re.fullmatch(r'[A-F0-9]{64}', sha256):
        raise RuntimeError('Configure both certificate thumbprints (hex SHA-1 selector and SHA-256 pin)')
    if u.scheme != 'https' or not u.hostname or u.username or u.password or u.fragment or any(c.isspace() for c in timestamp):
        raise RuntimeError('Configure an authorized HTTPS RFC3161 timestamp endpoint')
    return sha1, sha256, timestamp


def signtool_path():
    root = Path(os.environ['ProgramFiles(x86)']) / 'Windows Kits/10/bin'
    candidates = []
    for p in root.glob('*/x64/signtool.exe'):
        version = p.parent.parent.name
        if re.fullmatch(r'\d+(\.\d+)+', version) and p.is_file():
            candidates.append((tuple(map(int, version.split('.'))), p))
    if not candidates:
        raise RuntimeError('Install Windows SDK SignTool on the authorized signing host')
    return str(max(candidates)[1])


def auth_status(exe):
    # Literal path via environment, never interpolate a filename into PowerShell code.
    env = dict(os.environ, PDF_VERIFY_EXE=str(exe.resolve()))
    command = r'''$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); $s=Get-AuthenticodeSignature -LiteralPath $env:PDF_VERIFY_EXE; $h=''; $t=''; $n=''; if($s.SignerCertificate){$a=[Security.Cryptography.SHA256]::Create(); try {$h=([BitConverter]::ToString($a.ComputeHash($s.SignerCertificate.RawData))).Replace('-','')} finally {$a.Dispose()}; $t=$s.SignerCertificate.Thumbprint; $n=$s.SignerCertificate.Subject}; [pscustomobject]@{status=$s.Status.ToString(); type=$s.SignatureType.ToString(); signer_sha1=$t; signer_sha256=$h; subject=$n; timestamp=($null -ne $s.TimeStamperCertificate)} | ConvertTo-Json -Compress'''
    output = subprocess.check_output(['powershell.exe','-NoProfile','-NonInteractive','-Command',command],env=env,encoding='utf-8',timeout=60)
    return json.loads(output)


def require_signature(status, sha1, sha256):
    if (status.get('status') != 'Valid' or status.get('type') != 'Authenticode'
            or status.get('signer_sha1','').upper() != sha1
            or status.get('signer_sha256','').upper() != sha256
            or status.get('timestamp') is not True):
        raise RuntimeError('Signature trust, pinned certificate or timestamp verification failed: '+repr(status))


def tampered_pe(data):
    """Change one code-section byte, not an excluded checksum or certificate area."""
    result=bytearray(data)
    pe=struct.unpack_from('<I',result,60)[0]
    n=struct.unpack_from('<H',result,pe+6)[0]
    opt_size=struct.unpack_from('<H',result,pe+20)[0]
    table=pe+24+opt_size
    for i in range(n):
        at=table+40*i
        if at+40>len(result): break
        if result[at:at+8].rstrip(b'\x00')!=b'.text': continue
        size,off=struct.unpack_from('<II',result,at+16)
        if size and off and off+size<=len(result):
            result[off]^=1
            return bytes(result)
    raise RuntimeError('No valid code section for signature tamper test')


def verify_rejects_tamper(tool,exe):
    with tempfile.TemporaryDirectory(prefix='pdf-sign-negative-') as td:
        bad=Path(td)/'tampered.exe'
        bad.write_bytes(tampered_pe(exe.read_bytes()))
        result=subprocess.run([tool,'verify','/pa','/all','/tw',str(bad)],capture_output=True,timeout=120)
        if result.returncode==0 or auth_status(bad).get('status')=='Valid':
            raise RuntimeError('Modified executable incorrectly accepted by signature verification')
    print('PASS: Tampered PE code byte rejected by Authenticode verification',flush=True)


def sign_package(source, output):
    if os.name != 'nt' or not __debug__:
        raise RuntimeError('Signing requires authorized Windows host; assertions enabled')
    source, output = source.resolve(), output.resolve()
    if output.exists() or source == output or source in output.parents:
        raise RuntimeError('Output must be a new directory outside source')
    cert1, cert256, timestamp = config()
    records = verify_hashes(source)
    status = json.loads((source/'SIGNATURE-STATUS.json').read_text(encoding='utf-8'))
    if status != {'authenticode':'unsigned','html_sha256':records['index.html'],'launcher_sha256':records[EXE]}:
        raise RuntimeError('Expected an intact, unsigned, tested package')
    verify_pe(source/EXE)
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='pdf-sign-',dir=output.parent) as td:
        stage=Path(td)/'package'; shutil.copytree(source,stage)
        verify_hashes(stage)
        exe=stage/EXE
        if auth_status(exe).get('status') != 'NotSigned':
            raise RuntimeError('Refusing to sign an already-signed or unrecognized launcher')
        tool=signtool_path()
        # SHA1 identifies the certificate, NOT the file digest algorithm.
        subprocess.run([tool,'sign','/v','/s','My','/sha1',cert1,'/fd','SHA256','/tr',timestamp,'/td','SHA256',str(exe)],check=True,timeout=180)
        subprocess.run([tool,'verify','/pa','/all','/tw','/v',str(exe)],check=True,timeout=120)
        info=auth_status(exe); require_signature(info,cert1,cert256)
        verify_pe(exe)
        verify_rejects_tamper(tool,exe)
        if sha(exe)==records[EXE]: raise RuntimeError('No signature bytes added')
        for name,digest in records.items():
            if name!=EXE and sha(stage/name)!=digest: raise RuntimeError('Unexpected modification during signing: '+name)
        # Do not execute a downloaded binary on the private-key host. The exact
        # unsigned input already passed the native gate on the hosted runner.
        now=dt.datetime.now(dt.timezone.utc).isoformat()
        (stage/'SIGNATURE-STATUS.json').write_text(json.dumps({'authenticode':'signed-and-verified-on-signing-host','html_sha256':records['index.html'],'launcher_sha256':sha(exe),'unsigned_launcher_sha256':records[EXE],'verified_at_utc':now,'signer':info},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        report=stage/'TEST-RESULTS.txt'
        report.write_text(report.read_text(encoding='utf-8')+'\n\nAuthenticode signing stage: '+now+'\nPASS: SignTool /pa /all /tw and pinned certificate identity; RFC3161 timestamp present.\nPASS: Authenticode rejects a modified executable code byte.\nHTML and all other payload bytes preserved before report updates. Trust on another computer depends on its own certificate policy. This is not a security certification.\n',encoding='utf-8')
        notes=stage/'Windows-啟動說明.txt'
        text=notes.read_text(encoding='utf-8-sig')
        text=text.replace('EXE 未經 Authenticode 簽章。如機關或 Windows 安全政策禁止執行，請勿解除限制，應由資訊人員審核。','EXE 已在簽章主機通過 Authenticode 與時間戳驗證。其他電腦是否信任憑證，仍依其憑證及機關政策決定。若遭封鎖，請勿解除限制。')
        notes.write_text(text,encoding='utf-8-sig')
        write_hashes(stage);verify_hashes(stage)
        stage.rename(output)
    print('PASS: Authenticode, timestamp, signer identity and final package hashes verified.',flush=True)

if __name__=='__main__':
    if len(sys.argv)!=3: raise SystemExit('Usage: python sign_release.py UNSIGNED_DIRECTORY NEW_SIGNED_DIRECTORY')
    sign_package(Path(sys.argv[1]),Path(sys.argv[2]))
