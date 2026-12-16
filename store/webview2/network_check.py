"""Windows CI checks. No packet contents, URL, file name, PID or address in report."""
import ctypes as C
from ctypes import wintypes as W
from collections import Counter
from pathlib import Path
import ipaddress,json,os,struct,subprocess,time

class Entry(C.Structure):
    _fields_=[('size',W.DWORD),('uses',W.DWORD),('pid',W.DWORD),
              ('heap',C.c_size_t),('module',W.DWORD),('threads',W.DWORD),
              ('parent',W.DWORD),('priority',W.LONG),('flags',W.DWORD),
              ('name',W.WCHAR*260)]

def tree(root,parents):
    result={root}
    while True:
        nxt=result|{pid for pid,parent in parents.items() if parent in result}
        if nxt==result:return result
        result=nxt

def rows(buf,family,pids):
    size,offset= (24,12) if family==2 else (56,24)
    count=struct.unpack_from('<I',buf)[0]
    if len(buf)<4+count*size:raise ValueError('Invalid TCP table')
    for i in range(count):
        start=4+i*size
        pid=struct.unpack_from('<I',buf,start+size-4)[0]
        if pid not in pids:continue
        state=struct.unpack_from('<I',buf,start+(0 if family==2 else 48))[0]
        if state in (1,2,12):continue # closed, listen, deleted
        a=start+offset
        ip=ipaddress.ip_address(buf[a:a+(4 if family==2 else 16)])
        ip=getattr(ip,'ipv4_mapped',None) or ip
        if not ip.is_unspecified:yield pid,ip.is_loopback

class TCP:
    def __init__(self):
        self.k=C.WinDLL('kernel32',use_last_error=True)
        self.k.CreateToolhelp32Snapshot.argtypes=[W.DWORD,W.DWORD]
        self.k.CreateToolhelp32Snapshot.restype=W.HANDLE
        self.k.CloseHandle.argtypes=[W.HANDLE]
        for fn in (self.k.Process32FirstW,self.k.Process32NextW):
            fn.argtypes=[W.HANDLE,C.POINTER(Entry)]
            fn.restype=W.BOOL
        self.table=C.WinDLL('iphlpapi').GetExtendedTcpTable
        self.table.argtypes=[C.c_void_p,C.POINTER(W.DWORD),W.BOOL,W.ULONG,C.c_int,W.ULONG]
        self.table.restype=W.DWORD
        self.samples=self.children_seen=0
        self.count=Counter()
    def snapshot(self,root):
        snap=self.k.CreateToolhelp32Snapshot(2,0)
        if snap==C.c_void_p(-1).value:raise C.WinError(C.get_last_error())
        try:
            p=Entry();p.size=C.sizeof(p);parents={}
            if not self.k.Process32FirstW(snap,C.byref(p)):raise C.WinError(C.get_last_error())
            while True:
                parents[p.pid]=p.parent
                if not self.k.Process32NextW(snap,C.byref(p)):break
            if C.get_last_error()!=18:raise C.WinError(C.get_last_error())
        finally:self.k.CloseHandle(snap)
        if root not in parents:return
        pids=tree(root,parents)
        self.children_seen+=int(len(pids)>1)
        seen=set()
        for af in (2,23):
            size=W.DWORD(65536)
            for attempt in range(4):
                buf=C.create_string_buffer(size.value)
                code=self.table(buf,C.byref(size),False,af,5,0)
                if code!=122:break
            if code:raise C.WinError(code)
            for pid,local in rows(buf.raw,af,pids):
                seen.add(('host' if pid==root else 'child')+('_loopback' if local else '_nonloopback'))
        self.count.update(seen);self.samples+=1
    def summary(self):
        return dict(samples=self.samples,samples_with_children=self.children_seen,
                    **{k:self.count[k] for k in ['host_loopback','child_loopback','host_nonloopback','child_nonloopback']})

def netlog(data):
    ids=data['constants']['logEventTypes']
    names={v:k for k,v in ids.items()}
    events=data['events']
    if not events or not {'TCP_CONNECT','SOCKET_BYTES_SENT','UDP_BYTES_SENT'}<=set(ids):
        return {'coverage':'inconclusive'}
    counts=Counter(names.get(e['type'],'other') for e in events)
    if counts['other']==len(events):return {'coverage':'inconclusive'}
    return dict(coverage='parsed',events=len(events),
                **{k:counts[k] for k in ['TCP_CONNECT','SOCKET_BYTES_SENT','UDP_BYTES_SENT','DNS_TRANSACTION','HOST_RESOLVER_MANAGER_REQUEST']})

def page_summary(log):
    counts=Counter(log.splitlines())
    return {k:counts['PAGE '+k] for k in ['document','blob','data','local_denied','external_denied','navigation_denied','popup_denied']}

def run(exe,work):
    raw=work/'netlog.json'
    tcp=TCP()
    env={**os.environ,'TOOLMAN_CI_PROBE':'1','WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS':f'--log-net-log="{raw}"'}
    try:
        start=time.monotonic()
        with subprocess.Popen([str(exe),'--smoke-test'],cwd=work,env=env) as proc:
            try:
                while proc.poll() is None:
                    tcp.snapshot(proc.pid)
                    if time.monotonic()-start>115:raise TimeoutError('Windows smoke test timed out')
                    time.sleep(0.1)
                if proc.returncode:raise RuntimeError('Windows smoke test failed: '+str(proc.returncode))
            finally:
                if proc.poll() is None:proc.kill()
        runtime={'coverage':'missing'}
        if raw.is_file():
            try:
                if raw.stat().st_size<64*1024*1024:
                    runtime=netlog(json.loads(raw.read_bytes()))
                else:runtime={'coverage':'oversize'}
            except (ValueError,KeyError,TypeError,AttributeError):runtime={'coverage':'unreadable'}
        return {'tcp_samples':tcp.summary(),'runtime_events':runtime,'seconds':round(time.monotonic()-start,2)}
    finally:
        raw.unlink(missing_ok=True)

def review(report,log):
    page=report['page_requests']=page_summary(log)
    tcp=report['tcp_samples'];rt=report['runtime_events']
    print('Network counters: '+json.dumps(report,sort_keys=True),flush=True)
    if not tcp['samples_with_children'] or not page['document']:raise RuntimeError('Network checks lack process or document evidence')
    if page['external_denied'] or page['navigation_denied'] or page['popup_denied']:
        raise RuntimeError('Unexpected page request, navigation or popup blocked')
    if tcp['host_nonloopback']:raise RuntimeError('Non-loopback TCP observed in native host')
    reasons=[]
    if tcp['child_nonloopback']:reasons.append('descendant TCP observed')
    if rt['coverage']!='parsed':reasons.append('NetLog inconclusive')
    if any(rt.get(k,0) for k in ['TCP_CONNECT','SOCKET_BYTES_SENT','UDP_BYTES_SENT','DNS_TRANSACTION']):
        reasons.append('runtime network events observed')
    if reasons:print('::warning::'+' / '.join(reasons))
    report['review']=reasons
    report['scope']='Synthetic test only. TCP values count snapshots, not connections. Runtime event counts may include background operations. No packet capture or proof of zero egress.'
