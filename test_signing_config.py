"""Portable checks only: no Windows API, private keys or simulated pass claims."""
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import tempfile
import unittest
from unittest.mock import patch
import windows_pack as pack
import sign_release as sign

class PortableSigningTests(unittest.TestCase):
    def test_header_matches_raw_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'index.html'; data='彩虹貓\r\n'.encode();p.write_bytes(data)
            h=pack.expected_html_header(p)
            self.assertIn(f'{len(data)}ULL',h)
            self.assertEqual(bytes(int(v,16) for v in re.findall(r'0x([0-9a-f]{2})',h)),hashlib.sha256(data).digest())
            p.write_bytes(data+b'!'); self.assertNotEqual(h,pack.expected_html_header(p))
            p.write_bytes(b''); self.assertRaises(RuntimeError,pack.expected_html_header,p)
    def test_manifest_tamper(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);(p/'index.html').write_bytes(b'original'); pack.write_hashes(p);pack.verify_hashes(p)
            (p/'index.html').write_bytes(b'Original'); self.assertRaises(RuntimeError,pack.verify_hashes,p)
    def test_configuration_fail_closed(self):
        good={'PDF_SIGN_CERT_SHA1':'a'*40,'PDF_SIGN_CERT_SHA256':'b'*64,'PDF_SIGN_TIMESTAMP_URL':'https://example.invalid/timestamp'}
        with patch.dict(os.environ,good,clear=True): self.assertEqual(sign.config(),('A'*40,'B'*64,good['PDF_SIGN_TIMESTAMP_URL']))
        for key,bad in [('PDF_SIGN_CERT_SHA1',''),('PDF_SIGN_CERT_SHA256','g'*64),('PDF_SIGN_TIMESTAMP_URL','http://example.invalid')]:
            with patch.dict(os.environ,{**good,key:bad},clear=True): self.assertRaises(RuntimeError,sign.config)
    def test_signature_policy(self):
        valid={'status':'Valid','type':'Authenticode','signer_sha1':'A'*40,'signer_sha256':'B'*64,'timestamp':True}
        sign.require_signature(valid,'A'*40,'B'*64)
        for key,bad in [('status','NotTrusted'),('type','Catalog'),('signer_sha1','C'*40),('signer_sha256','C'*64),('timestamp',False)]:
            self.assertRaises(RuntimeError,sign.require_signature,{**valid,key:bad},'A'*40,'B'*64)
    def test_code_section_mutation(self):
        p=bytearray(1024);struct.pack_into('<I',p,60,128);struct.pack_into('<H',p,134,1);struct.pack_into('<H',p,148,240)
        at=128+24+240;p[at:at+8]=b'.text\0\0\0';struct.pack_into('<II',p,at+16,64,512)
        out=sign.tampered_pe(bytes(p));self.assertEqual([i for i,(a,b) in enumerate(zip(p,out)) if a!=b],[512])
        p[at:at+8]=b'.data\0\0\0';self.assertRaises(RuntimeError,sign.tampered_pe,bytes(p))
if __name__=='__main__':unittest.main(verbosity=2)
