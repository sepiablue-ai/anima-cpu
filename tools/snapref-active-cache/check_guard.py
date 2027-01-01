#!/usr/bin/env python3
import argparse, csv, hashlib, json, os, pathlib, re, resource, subprocess, time
P=pathlib.Path
root=P(__file__).resolve().parent
resource.setrlimit(resource.RLIMIT_CORE,(0,0))
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def keys(path):
 try: content=path.read_text()
 except OSError:return {}
 return {k:int(v) for k,v in re.findall(r'^([A-Za-z]+):\s+(\d+)\s+kB',content,re.M)}
def smaps(p):
 if not p.is_file():return {}
 t=p.read_text().split('ROLLUP',1)
 if len(t)!=2:return {}
 a,b=t
 result={k+'_mapped_mib':sum(int(v) for v in re.findall(r'^'+k+r':\s+(\d+)\s+kB',a,re.M))/1024 for k in ['Size','Rss']}
 result.update({k+'_mib':int(v)/1024 for k,v in re.findall(r'^(Rss|Anonymous|Swap):\s+(\d+)\s+kB',b,re.M)})
 return result
def run(name,kind,scenario,size=256,cfg=1,direct=True,prune=False,expected_failure=False,budget=None):
 out=root/'results'/name
 if out.exists():raise RuntimeError('existing result '+str(out))
 log=out.with_suffix('.log')
 env={k:v for k,v in os.environ.items() if not k.startswith(('SD_','TEST_','SNAPREF_TEST_','LD_'))}
 env.update(TEST_CFG=str(cfg),SD_FA_BF16='0',SD_SNAPREF_DIRECT_CAPTURE='1' if direct else '0',SD_SNAPREF_PRUNE_MAPPINGS='1' if prune else '0')
 if scenario=='reopen':env['LD_PRELOAD']=str(root/'build/reopen_fault.so')
 if budget is not None:env['SD_ANIMA_RAM_MB']=str(budget)
 args=[str(root/'build'/kind/'test'),str(root/'models'),str(out),scenario,str(size),str(size),'2']
 peak={k:0 for k in ('VmRSS','VmHWM','RssAnon','RssFile','VmSwap')}; minimum=10**12
 t=time.monotonic();stop=None
 with log.open('wb') as f:
  p=subprocess.Popen(args,env=env,stdout=f,stderr=subprocess.STDOUT)
  while p.poll() is None:
   for k,v in keys(P(f'/proc/{p.pid}/status')).items():
    if k in peak:peak[k]=max(v,peak[k])
   available=keys(P('/proc/meminfo')).get('MemAvailable',10**12)
   minimum=min(available,minimum)
   if available < 128*1024 or time.monotonic()-t>900:
    stop='memory threshold or timeout';p.terminate()
    try:p.wait(10)
    except subprocess.TimeoutExpired:p.kill()
    break
   time.sleep(.25)
  code=p.wait()
 rows=[]
 if (out/'results.tsv').exists():
  with (out/'results.tsv').open() as f:
   for row in csv.DictReader(f,delimiter='\t'):
    tag=row['tag'];img=out/(tag+'.rgb');rows.append({**row,'status':int(row['status']),'seconds':float(row['seconds']),'pixel':sha(img) if img.is_file() else None,'memory':smaps(out/(tag+'.after.smaps'))})
 cache={p.name:{'bytes':p.stat().st_size,'sha256':sha(p)} for p in (out/'cache').glob('*.snapref')} if (out/'cache').is_dir() else {}
 logtext=log.read_text(errors='replace')
 report={'name':name,'kind':kind,'scenario':scenario,'size':size,'cfg':cfg,'direct':direct,'prune':prune,'budget':budget,'exit':code,'stop':stop,'peak_mib':{k:v/1024 for k,v in peak.items()},'min_available_mib':minimum/1024,'wall_s':time.monotonic()-t,'rows':rows,'cache':cache,'assertion':re.findall(r'[^\n]*GGML_ASSERT\([^\n]*',logtext),'prune_logs':re.findall(r'SnapRef: released [^\n]*',logtext),'streaming_logs':re.findall(r'Anima low memory: [^\n]*',logtext)}
 out.with_suffix('.json').write_text(json.dumps(report,indent=2)+'\n')
 if expected_failure:
  assert code!=0 and 'rk != nullptr && rv != nullptr' in logtext and not stop,report
  assert [x['tag'] for x in rows]==(['A','C'] if scenario=='mixed' else ['A']),report
 else:
  assert code==0 and not stop and all(x['status']==0 and x['pixel'] for x in rows),report
  assert len(rows)=={'failure':4,'reopen':4,'mixed':6,'switch':4}[scenario],report
  by={x['tag']:x for x in rows}
  assert by['A']['pixel']==by['A_repeat']['pixel']
  if scenario=='failure':assert 'cannot save the reference' in logtext and by['B_blocked']['pixel']==by['B']['pixel']
  if scenario=='reopen':assert 'SNAPREF_TEST_FAIL_OPEN canonical read-only reopen' in logtext and by['B_reopen_blocked']['pixel']==by['B']['pixel']
  if scenario=='mixed':assert by['AB_blocked']['pixel']==by['AB']['pixel']
  if scenario in ('failure','reopen','switch'):assert len(cache)==(3 if scenario=='switch' else 2),report
  if scenario=='switch' and kind=='guard-prune':
   mapped=[x['memory']['Size_mapped_mib'] for x in rows]; s0=mapped[0]
   assert s0>0
   if prune:assert len(report['prune_logs'])==3 and all(abs(x-s0)<0.01 for x in mapped),report
   else:assert not report['prune_logs'] and all(abs(x-y)<0.01 for x,y in zip(mapped,[s0,2*s0,3*s0,3*s0])),report
  if scenario=='mixed' and prune:assert report['prune_logs'],report
 if scenario=='reopen':
  block=logtext.split('--- B_reopen_blocked ---',1)[1].split('--- B ---',1)[0]
  assert block.count('SNAPREF_TEST_FAIL_OPEN canonical read-only reopen')>=2 and ' saved to ' in block,report
 print(name,'PASS',code,[(x['tag'],x['memory'].get('Size_mapped_mib')) for x in rows],flush=True)
 return report
def compare(a,b):
 p=[json.loads((root/'results'/(n+'.json')).read_text()) for n in [a,b]]
 assert p[0]['cfg']==p[1]['cfg'] and p[0]['size']==p[1]['size'] and p[0]['scenario']==p[1]['scenario'] and p[0]['direct']==p[1]['direct'] and p[0].get('budget')==p[1].get('budget')
 assert all(x['exit']==0 and not x['stop'] for x in p)
 assert [x['pixel'] for x in p[0]['rows']]==[x['pixel'] for x in p[1]['rows']] and p[0]['cache']==p[1]['cache']
 print(a,b,'PIXEL AND CACHE EXACT',flush=True)
def preflight():
 for m in json.loads((root/'models.json').read_text()):
  p=root/'models'/m['name']
  if p.stat().st_size!=m['bytes'] or sha(p)!=m['sha256']:raise RuntimeError("model mismatch: "+m['name'])

if __name__=='__main__':
 preflight()
 (root/'results').mkdir(exist_ok=True)
 run('base-failure','official','failure',expected_failure=True)
 run('fixed-failure','guard-only','failure')
 run('base-reopen','official','reopen',direct=False,expected_failure=True)
 run('fixed-reopen','guard-only','reopen',direct=False)
 run('base-mixed','official','mixed',cfg=2,expected_failure=True)
 run('fixed-mixed','guard-only','mixed',cfg=2)
 run('base-switch','official','switch')
 run('fixed-switch','guard-only','switch')
 compare('base-switch','fixed-switch')
