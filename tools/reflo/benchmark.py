#!/usr/bin/env python3
"""Isolated, sequential, actual-VM memory validation; no host limits/settings modified."""
import argparse, fcntl, hashlib, json, os, pathlib, platform, re, resource, shutil, signal, subprocess, time
P=pathlib.Path
ROOT=P(__file__).resolve().parent
OUT=ROOT/'results'
BIN=ROOT/'reflo-test'
BINSHA=(ROOT/'binary.sha256').read_text().strip()
REFSHA={'ref_A.rgb':'4e76f046a3526417516dd8eb30d55cbc9ee18cd844a74542f6b718d58dd776e1','ref_B.rgb':'a840fc8e18e79b2318421c0ec4a9bc730e1d3bfd49d0d7a415cb76711aae4581'}
PROMPT='masterpiece, best quality, safe, a small cat in a garden, blue sky, anime coloring'
MEM_KEYS=['MemTotal','MemAvailable','SwapTotal','SwapFree']
PROC_KEYS=['VmRSS','RssAnon','RssFile','VmHWM','VmSwap']
TAGS=['A','B','A_repeat']
resource.setrlimit(resource.RLIMIT_CORE,(0,0))
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def read(p):
    try:return p.read_text()
    except (OSError,UnicodeError):return ''
def kb(p,keys):
    s=read(p)
    return {k:int(m[1]) if (m:=re.search(r'^'+re.escape(k)+r':\s+(\d+)',s,re.M)) else None for k in keys}
def pairs(path):
    return {k:int(v) for k,v in re.findall(r'^(\w+)[ :]+(\d+)\s*$',read(path),re.M)}
def cgroup_dir():
    for row in read(P('/proc/self/cgroup')).splitlines():
        if row.startswith('0::'):
            rel=row[3:].lstrip('/')
            if '..' in P(rel).parts: return None
            candidate=P('/sys/fs/cgroup')/rel
            if (candidate/'memory.events').is_file():return candidate
    return None
CG=cgroup_dir()
def cg():
    if CG is None:return None
    vals={k:read(CG/k).strip() or None for k in ('memory.current','memory.max','memory.swap.current','memory.swap.max')}
    vals['events']=pairs(CG/'memory.events')
    return vals
def host():
    return {'memory_kib':kb(P('/proc/meminfo'),MEM_KEYS),'loadavg':read(P('/proc/loadavg')).strip(),
            'pressure':read(P('/proc/pressure/memory')).strip() or None,'cgroup':cg(),
            'paging':{k:v for k,v in pairs(P('/proc/vmstat')).items() if k in ('pswpin','pswpout','oom_kill')}}
def identity(p):
    p=p.resolve(strict=True);s=p.stat()
    return {'path':str(p),'size':s.st_size,'mtime_ns':s.st_mtime_ns,'inode':s.st_ino,'dev':s.st_dev}
def save(p,v):p.write_text(json.dumps(v,indent=2,ensure_ascii=False)+'\n')
def verify_assets():
    if platform.machine()!='x86_64' or platform.system()!='Linux':raise RuntimeError('Linux x86_64 only')
    if sha(BIN)!=BINSHA:raise RuntimeError('binary SHA mismatch')
    for name,h in REFSHA.items():
        if sha(ROOT/name)!=h:raise RuntimeError(name+' SHA mismatch')
    smoke=subprocess.run([str(BIN)],capture_output=True,text=True,timeout=15)
    if smoke.returncode!=2 or 'usage:' not in smoke.stderr:raise RuntimeError('binary smoke failed: '+smoke.stderr[:400])
def manifest():
    return [m for m in json.loads((ROOT/'models.json').read_text()) if m['name']!='steppe-wan21.safetensors']
def preflight(model_dir):
    verify_assets()
    files={}
    for m in manifest():
        p=model_dir/m['name']; before=identity(p)
        if before['size']!=m['bytes'] or sha(p)!=m['sha256'] or identity(p)!=before:raise RuntimeError('model mismatch '+m['name'])
        files[m['name']]={'identity':before,'sha256':m['sha256']}
        print('verified',m['name'],flush=True)
    fstype=subprocess.check_output(['stat','-f','-c','%T',str(OUT)],text=True).strip()
    if fstype in ('tmpfs','ramfs'):raise RuntimeError('cache must use disk-backed filesystem, not '+fstype)
    if shutil.disk_usage(OUT).free < 2*1024**3:raise RuntimeError('need 2 GiB free disk for isolated cache/results')
    cpu=next((l.split(':',1)[1].strip() for l in read(P('/proc/cpuinfo')).splitlines() if l.startswith('model name')),platform.processor())
    save(OUT/'preflight.json',{'model_dir':str(model_dir.resolve()),'files':files,'binary_sha256':BINSHA,
        'cpu':cpu,'visible_cpus':len(os.sched_getaffinity(0)),'kernel':platform.release(),'fstype':fstype,'initial':host()})
    print('PRE-FLIGHT OK',flush=True)
def stop(child):
    if child.poll() is None:
        try:os.killpg(child.pid,signal.SIGTERM)
        except ProcessLookupError:pass
        try:child.wait(10)
        except subprocess.TimeoutExpired:
            try:os.killpg(child.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            child.wait()
def snapshot(p):
    s=read(p)
    if 'ROLLUP' not in s:return None
    a,b=s.split('ROLLUP',1)
    def total(k, scratch=False):
        blocks=re.split(r'(?=^[0-9a-f]+-[0-9a-f]+\s)',a,flags=re.M)
        selected=[v for v in blocks if (('/cache/#' in v.splitlines()[0]) if v.splitlines() else False) == scratch]
        return sum(map(int,re.findall(r'^'+k+r':\s+(\d+)',''.join(selected),re.M)))/1024
    return {'mapped_mib':total('Size'),'ref_rss_mib':total('Rss'),
      'scratch_mapped_mib':total('Size',True),'scratch_rss_mib':total('Rss',True),
      'scratch_clean_mib':total('Shared_Clean',True)+total('Private_Clean',True),
      'scratch_dirty_mib':total('Shared_Dirty',True)+total('Private_Dirty',True),
      **{k+'_mib':int(m[1])/1024 if (m:=re.search(r'^'+k+r':\s+(\d+)',b,re.M)) else None
         for k in ['Rss','Anonymous','Pss','Pss_Anon','Pss_File','Swap']}}
def io_delta(out,tag):
    before=pairs(out/(tag+'.before.smaps.io')); after=pairs(out/(tag+'.after.smaps.io'))
    return {k:after[k]-before[k] for k in before.keys()&after.keys()}
def fault_delta(out,tag):
    def parse(p):
        s=read(p)
        if not s:return {}
        fields=s.rsplit(')',1)[1].strip().split()
        return {'minor_faults':int(fields[7]),'major_faults':int(fields[9])}
    b,a=parse(out/(tag+'.before.smaps.stat')),parse(out/(tag+'.after.smaps.stat'))
    return {k:a[k]-b[k] for k in b.keys()&a.keys()}
def summarize(out,logpath):
    log=read(logpath); result={}
    for tag,body in re.findall(r'^--- ([a-zA-Z0-9_]+) ---\n(.*?)(?=^--- [a-zA-Z0-9_]+ ---\n|\Z)',log,re.M|re.S):
        raw=out/(tag+'.rgb')
        tsv=read(out/'results.tsv'); line=next((l.split('\t') for l in tsv.splitlines() if l.startswith(tag+'\t')),None)
        result[tag]={'sha256':sha(raw) if raw.is_file() else None,'size':raw.stat().st_size if raw.is_file() else None,
          'status':int(line[1]) if line else None,'seconds':float(line[2]) if line else None,
          'before':snapshot(out/(tag+'.before.smaps')),'after':snapshot(out/(tag+'.after.smaps')),
          'io_delta':io_delta(out,tag),'fault_delta':fault_delta(out,tag),
          'direct_capture':body.count('SnapRef: directly recorded'),'direct_fallback':body.count('SnapRef: direct capture incomplete'),
          'remap':body.count('reference 0 loaded from'),
          'streamed_blocks':re.findall(r'Anima low memory: .*?, (\d+) of (\d+) blocks streamed',body),
          'cfg_values':re.findall(r'cfg_scale = ([\d.]+)',body),'cfg_branches':body.count('guided = cfg(pos, neg, scale = cfg_scale)'),
          'auto_split':body.count('VAE decode: host memory is short, decoding in 2 parts'),
          'decode_tiles':re.findall(r'VAE decode tile size: ([^\n]+)', body),
          'reflo_disk':body.count('SnapRef: reference LoRA disk-backed'),
          'reflo_reuse':body.count('SnapRef: reference LoRA reused from unnamed scratch'),
          'policy_drop':body.count('SnapRef: reference LoRA page policy drop'),
          'policy_retain':body.count('SnapRef: reference LoRA page policy retain'),
          'auto_policy':re.findall(r'SnapRef: reference LoRA auto (capture|recheck) (drop|retain) available=(-?\d+) MiB min=(-?\d+) MiB scope=([^ ]+)',body),
          'drop_failed':body.count('could not drop resident reference LoRA pages'),
          'reflo_fallback':body.count('reference LoRA disk backing unavailable')+body.count('reference LoRA disk tensor allocation failed')+body.count('reference LoRA disk write failed')}
    cache={f.name:{'bytes':f.stat().st_size,'sha256':sha(f)} for f in sorted((out/'cache').glob('*.snapref')) if f.is_file()}
    return result,cache
def run(a):
    verify_assets()
    pre=json.loads((OUT/'preflight.json').read_text())
    model_dir=P(pre['model_dir'])
    for name,v in pre['files'].items():
        if identity(model_dir/name)!=v['identity']:raise RuntimeError('model changed since preflight: '+name)
    if not re.fullmatch(r'[A-Za-z0-9_-]+',a.name):raise RuntimeError('invalid result name')
    out=OUT/a.name
    if out.exists() or (OUT/(a.name+'.log')).exists():raise RuntimeError('result already exists: choose unique name')
    if shutil.disk_usage(OUT).free < 1024**3:raise RuntimeError('need 1 GiB free disk')
    env={k:v for k,v in os.environ.items() if not k.startswith(('SD_','TEST_')) and k not in ('LD_PRELOAD','LD_AUDIT')}
    env.update(TEST_CFG=str(a.cfg),TEST_SEED='1234',TEST_CFG_CONTROL='1' if a.pilot else '0',TEST_PROMPT=PROMPT,
      TEST_REF_A=str(ROOT/'ref_A.rgb'),TEST_REF_B=str(ROOT/'ref_B.rgb'),SD_SNAPREF_REF_LORA_MMAP=str(a.mode),SD_FA_BF16='0')
    if a.budget is not None:env['SD_ANIMA_RAM_MB']=str(a.budget)
    if a.adaptive_switch:
        if a.mode!=4 or a.pilot:raise RuntimeError('test threshold switching requires mode4 normal sequence')
        env['TEST_ADAPTIVE_SWITCH']='1'
    cmd=[str(BIN),str(model_dir),str(out),'512','512','2']
    start=time.monotonic();initial=host();low=initial['memory_kib']['MemAvailable']
    peak={k:0 for k in PROC_KEYS};phase_peaks={};samples={};swap_max=0;reason=None
    logpath=OUT/(a.name+'.log')
    with logpath.open('xb') as log, (OUT/(a.name+'.samples.jsonl')).open('x') as trace:
        child=subprocess.Popen(cmd,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        try:
            while child.poll() is None:
                phase=read(out/'phase').strip() or 'startup'
                current=kb(P(f'/proc/{child.pid}/status'),PROC_KEYS); h=host()
                for k,v in current.items():
                    if v is None:continue
                    peak[k]=max(peak[k],v)
                    if phase!='idle':
                        pp=phase_peaks.setdefault(phase,{x:0 for x in PROC_KEYS})
                        pp[k]=max(pp[k],v)
                if phase!='idle':samples[phase]=samples.get(phase,0)+1
                avail=h['memory_kib']['MemAvailable']
                if avail is not None:low=avail if low is None else min(low,avail)
                sm=h['memory_kib']
                if sm['SwapTotal'] is not None and sm['SwapFree'] is not None:swap_max=max(swap_max,sm['SwapTotal']-sm['SwapFree'])
                trace.write(json.dumps({'elapsed_s':time.monotonic()-start,'phase':phase,'proc_kib':current,'host':h})+'\n');trace.flush()
                # Same emergency rule as previous Muse testing. No artificial RAM/ulimit/cgroup cap.
                if avail is not None and avail<128*1024:reason='MemAvailable below emergency 128 MiB'
                if h['cgroup'] and initial['cgroup']:
                    ev=h['cgroup']['events'];base=initial['cgroup']['events']
                    if ev.get('oom_kill',0)>base.get('oom_kill',0):reason='cgroup oom_kill increment (cgroup-wide)'
                if time.monotonic()-start>a.timeout_min*60:reason='per-process timeout'
                if reason:stop(child);break
                time.sleep(.25)
        except KeyboardInterrupt:
            reason='operator interruption';stop(child)
        finally:
            stop(child); code=child.wait()
    end=host();results,caches=summarize(out,logpath)
    expected=['plain_first'] if a.pilot else TAGS
    complete=code==0 and not reason and list(results)==expected and all(v['status']==0 and v['sha256'] and v['size']==(384 if k=='plain_small' else 512)**2*3 for k,v in results.items())
    data={'name':a.name,'mode':a.mode,'cfg':a.cfg,'pilot':a.pilot,'budget':a.budget if a.budget is not None else 'auto-unset',
       'adaptive_switch':a.adaptive_switch,'exit':code,'stop_reason':reason,'complete':bool(complete),'elapsed_s':time.monotonic()-start,
       'initial':initial,'end':end,'min_available_mib':None if low is None else low/1024,'max_host_swap_used_mib':swap_max/1024,
       'peak_mib':{k:v/1024 for k,v in peak.items()},'phase_peaks_mib':{p:{k:v/1024 for k,v in vmap.items()} for p,vmap in phase_peaks.items()},
       'phase_samples':samples,'results':results,'caches':caches}
    save(OUT/(a.name+'.json'),data)
    print(json.dumps(data,indent=2),flush=True)
    return 0 if complete else 1
def compare(a,b):
    x,y=[json.loads((OUT/(n+'.json')).read_text()) for n in (a,b)]
    if (x['mode'],y['mode']) not in ((0,1),(0,2),(0,4),(1,2),(2,3),(4,4)) or x['cfg']!=y['cfg'] or x['budget']!=y['budget'] or x['pilot'] or y['pilot']:raise RuntimeError('not comparable')
    common=set(x['results']) & set(y['results']);rows={}
    for k in TAGS:
        if k not in common:continue
        l,r=x['results'][k],y['results'][k]; row={'pixel_equal':bool(l['sha256'] and l['sha256']==r['sha256']),
          'decode_route_equal':(l['auto_split'],l['decode_tiles'])==(r['auto_split'],r['decode_tiles']),
          'auto_split':[l['auto_split'],r['auto_split']],
          'peak_rss_mib':[x['phase_peaks_mib'].get(k,{}).get('VmRSS'),y['phase_peaks_mib'].get(k,{}).get('VmRSS')],
          'completion_rss_mib':[l['after']['Rss_mib'] if l['after'] else None,r['after']['Rss_mib'] if r['after'] else None],
          'reference_mapped_mib':[l['after']['mapped_mib'] if l['after'] else None,r['after']['mapped_mib'] if r['after'] else None],
          'time_s':[l['seconds'],r['seconds']],
          'process_read_bytes':[l['io_delta'].get('read_bytes'),r['io_delta'].get('read_bytes')],
          'process_write_bytes':[l['io_delta'].get('write_bytes'),r['io_delta'].get('write_bytes')],
          'peak_anon_mib':[x['phase_peaks_mib'].get(k,{}).get('RssAnon'),y['phase_peaks_mib'].get(k,{}).get('RssAnon')]}
        rows[k]=row
    equal_cache=len(x['caches'])==len(y['caches'])==2 and sorted((v['bytes'],v['sha256']) for v in x['caches'].values())==sorted((v['bytes'],v['sha256']) for v in y['caches'].values())
    complete=x['complete'] and y['complete']
    correctness=complete and len(rows)==len(TAGS) and all(v['pixel_equal'] and v['decode_route_equal'] for v in rows.values()) and equal_cache
    for d in [x,y]:
        correctness=correctness and all(d['results'][t]['sha256']==d['results']['A']['sha256'] for t in ['A_repeat'] if t in d['results'])
    cfg_verified=complete and all(all(v['cfg_values'] and float(v['cfg_values'][0])==d['cfg'] and v['cfg_branches']>0 for v in d['results'].values()) for d in [x,y])
    correctness=correctness and cfg_verified
    def expected(d):
        disk=sum(v['reflo_disk'] for v in d['results'].values())
        reuse=sum(v['reflo_reuse'] for v in d['results'].values())
        fallback=sum(v['reflo_fallback'] for v in d['results'].values())
        if d['mode']==4:
            if (disk,reuse,fallback)!=(1,1,0) or any(v['drop_failed'] for v in d['results'].values()):return False
            for tag,v in d['results'].items():
                phase='recheck' if tag=='A_repeat' else 'capture'
                decisions=[dec for p,dec,*_ in v['auto_policy'] if p==phase]
                if tag!='A_repeat' and not decisions:return False
                if d['adaptive_switch']:
                    target='retain' if tag=='B' else 'drop'
                    if target not in decisions:return False
                if not v['after'] or v['after']['scratch_mapped_mib']<=0:return False
                if v['after']['scratch_dirty_mib']!=0:return False
                if decisions and decisions[-1]=='drop' and v['after']['scratch_rss_mib']!=0:return False
            return True
        return (disk,reuse,fallback)=={0:(0,0,0),1:(2,0,0),2:(1,1,0),3:(1,1,0)}[d['mode']] and (sum(v['policy_drop'] for v in d['results'].values()),sum(v['policy_retain'] for v in d['results'].values()))=={0:(0,0),1:(0,0),2:(2,0),3:(0,2)}[d['mode']]
    maps_released=complete and expected(x) and expected(y)
    report={'arms':[a,b],'cfg':x['cfg'],'budget':x['budget'],'both_complete':complete,'paired_pixel_and_cache_equal':correctness,'reflo_disk_verified':maps_released,
            'cache_equal':equal_cache,'cfg_logged':cfg_verified,'rows':rows,'peak_total_mib':[x['peak_mib'],y['peak_mib']],'wall_s':[x['elapsed_s'],y['elapsed_s']],
            'stop_reasons':[x['stop_reason'],y['stop_reason']]}
    p=OUT/(a+'--'+b+'-compare.json');save(p,report);print(json.dumps(report,indent=2))
    return 0 if correctness and maps_released else 1
def main():
    p=argparse.ArgumentParser(description=__doc__);sp=p.add_subparsers(dest='cmd',required=True)
    prep=sp.add_parser('preflight');prep.add_argument('model_dir',type=P)
    r=sp.add_parser('run');r.add_argument('name');r.add_argument('--mode',type=int,choices=[0,1,2,3,4],required=True);r.add_argument('--cfg',type=int,choices=[1,3],default=1);r.add_argument('--pilot',action='store_true');r.add_argument('--adaptive-switch',action='store_true')
    r.add_argument('--budget',type=int,choices=[700,1200],help='Optional separate fixed internal weight budget test. Default unset (auto).');r.add_argument('--timeout-min',type=int,default=60,choices=range(10,121),metavar='10..120')
    c=sp.add_parser('compare');c.add_argument('keep');c.add_argument('release')
    a=p.parse_args();OUT.mkdir(exist_ok=True)
    with (OUT/'.run.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise SystemExit('Another test in this package is active; no parallel tests.')
        if a.cmd=='preflight':preflight(a.model_dir);return 0
        if a.cmd=='run':return run(a)
        return compare(a.keep,a.release)
if __name__=='__main__':raise SystemExit(main())
