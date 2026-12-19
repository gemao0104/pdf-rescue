"""Apply reviewed rendering resources to a verified build before testing."""
import base64,hashlib,json,re,sys
from pathlib import Path
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent))
from native_helpers import verify_hashes

def sha(b):return hashlib.sha256(b).hexdigest()
def csp(s):return base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()
def require(ok,msg):
    if not ok:raise ValueError(msg)
FONTS={'LiberationSans-Bold.ttf': ('361c61b82d575c5c35fd9157fda8b0194bcfcd0d88ea8521a4fb5dd53d33dddc', '1b5f2da6f4cadce4c05b9ecebe3a6fcd374eb95ae443605e799f4c3287978939'), 'LiberationSans-BoldItalic.ttf': ('a224075ac17495ad0a3af3bc0a419ac0704a8b3fd1095456201fb9b095fc281d', '352e9dc2be89f210dbd3c0fd5dfaf97135de70e0beb5f22378601861462493a7'), 'LiberationSans-Italic.ttf': ('832b4406dbef23628800d3aaad21048534ac84d7e3ad955be83b8172ed8ef512', '93ff5260834141b6f9d8f2b846d427f3a5dc492dbdce8ebdad406e38a38f34bb'), 'LiberationSans-Regular.ttf': ('f8ace1f892b2bd9dc1792ba7f097fa7588f84fed48321480e04de5390828221f', 'bade59d822652f76e6941aa87b40a87c13d1cc70db98ededb5011127efafd1d3')}
def patch(d):
    records=verify_hashes(d)
    h=(d/'index.html').read_text(encoding='utf8')
    script,=re.findall('<script type="module">(.*?)</script>',h,re.S)
    new=script
    info=[]
    for name,(before,after) in FONTS.items():
        data=(here/name).read_bytes()
        require(sha(data)==after,'Wrong replacement '+name)
        key='"standardFontDataUrl/'+name+'":"'
        require(script.count(key)==1,'Missing or duplicate '+name)
        old=script.split(key)[1].split('"')[0]
        require(sha(base64.b64decode(old,validate=True))==before,'Unexpected input font '+name)
        new=new.replace(key+old,key+base64.b64encode(data).decode())
        info.append(dict(name=name,version='2.1.5',license='OFL-1.1',sha256=after))
    policy="script-src 'sha256-"+csp(script)+"'"
    require(h.count(policy)==1,'Wrong input script digest')
    updated="script-src 'sha256-"+csp(new)+"'"
    meta,=re.findall(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">',h)
    require(meta.count(policy)==1,'Unexpected HTML CSP')
    headers=[]
    for filename,prefix in [('security-headers.txt','Content-Security-Policy: '),
                            ('nginx-headers.conf','add_header Content-Security-Policy "')]:
        body=(d/filename).read_text(encoding='utf8')
        expected=prefix+meta+"; frame-ancestors 'none'"+('" always;' if filename.endswith('.conf') else '')
        require(body.count(policy)==1 and [v for v in body.splitlines() if v.startswith(prefix)]==[expected],
                'Header CSP disagrees with source HTML: '+filename)
        headers.append((filename,body.replace(policy,updated)))
    h=h.replace(script,new).replace(policy,updated)
    require(all(v.count(updated)==1 and policy not in v for v in [h]+[v for _,v in headers]),'CSP sync failed')
    sbom=json.loads((d/'SBOM.json').read_bytes())
    pako,=[x for x in sbom['packages'] if x['name']=='pako']
    require(pako['version']=='1.0.11' and pako['integrity']=='sha512-4hLB8Py4zZce5s4yd9XzopqwVv/yGNhV1Bl8NTmCq1763HeK2+EwVTv+leGeL13Dnh2wfbqowVPXCIO0z4taYw==','Review pako version')
    sbom['preview_fonts']=info
    notices=(d/'THIRD-PARTY-NOTICES.txt').read_text(encoding='utf8')
    label='pdfjs-dist/standard_fonts/LICENSE_LIBERATION'
    require(notices.count(label)==1 and 'node_modules/pako 1.0.11' in notices,'Unexpected license inventory')
    prefix,legacy=notices.split(label)
    require(sha(legacy.strip().encode())=='baaac5562d66bafe791dd71207447a721a6f2eddd44a8622f7eabdd3dbac864a','Review old font notice boundaries')
    notices=prefix.rstrip()+'\n\n'
    for n in ['OFL.txt','PAKO-ZLIB.txt']:
        content=(here/n).read_text(encoding='utf8')
        require(sha(content.encode())=={'OFL.txt': '51ab6bf04f138a1231f98ba14812b92b8642c9bc20fb153169cfcf0ac9e3b829', 'PAKO-ZLIB.txt': '741487ff56e4659b1562c831892c8ecbe9e3437a4905ce1295430f4e69965f39'}[n],'Notice changed '+n)
        notices+=content+'\n'
    for name,body in headers+[('index.html',h),('THIRD-PARTY-NOTICES.txt',notices),('SBOM.json',json.dumps(sbom,ensure_ascii=False,indent=2))]:
        require(name in records,'Missing checksum entry')
        (d/name).write_bytes(body.encode())
        records[name]=sha(body.encode())
    (d/'SHA256SUMS').write_bytes(''.join(f'{v}  {k}\n' for k,v in records.items()).encode())
    verify_hashes(d)
    print('PASS four Liberation Sans 2.1.5 replacements, OFL, pako Zlib, SBOM and synchronized HTML/HTTP/nginx CSP')
if __name__=='__main__':patch(Path('dist'))
