#!/usr/bin/env python3
"""Run optional fault scenarios on synthetic 256x256 reference inputs only."""
import argparse, hashlib, os, pathlib, re, subprocess
P=pathlib.Path
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('binary',type=P);p.add_argument('models',type=P)
p.add_argument('fault_library',type=P);p.add_argument('new_dir',type=P)
a=p.parse_args();root=a.new_dir.resolve();root.mkdir(parents=True,exist_ok=False)
binary=a.binary.resolve(strict=True);models=a.models.resolve(strict=True)
fault=a.fault_library.resolve(strict=True)
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def result(out):
    rgb=[sha(out/(name+'.rgb')) for name in ('A','B','A_repeat')]
    cache=sorted((x.stat().st_size,sha(x)) for x in (out/'cache').glob('*.snapref'))
    if len(cache)!=2 or rgb[0]!=rgb[2]:raise RuntimeError('wrong cache/revisit output')
    return rgb,cache
def run(name,mode,direct_off=False,fail=None,one_ref=False,switch=False):
    env={k:v for k,v in os.environ.items() if not k.startswith(('SD_','TEST_','REFLO_TEST_','LD_'))}
    env.update(SD_SNAPREF_REF_LORA_MMAP=str(mode),SD_FA_BF16='0',TEST_CFG='1',TEST_SEED='1234')
    if direct_off:env['SD_SNAPREF_DIRECT_CAPTURE']='0'
    if one_ref:env['TEST_ONLY_FIRST']='1'
    if switch:env['TEST_ADAPTIVE_SWITCH']='1'
    if fail:env.update(LD_PRELOAD=str(fault),REFLO_TEST_FAULT=fail)
    out=root/name
    with (root/(name+'.log')).open('xb') as log:
        subprocess.run([str(binary),str(models),str(out),'256','256','2'],env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=600)
    text=(root/(name+'.log')).read_text(errors='replace')
    if mode==4:
        if fail=='canonical-alloc':
            assert 'REFLO_TEST_FAULT canonical allocation ENOSPC' in text and 'canonical cache reservation unavailable' in text
            assert 'reference LoRA disk-backed' not in text
        elif fail=='scratch-alloc':
            assert 'REFLO_TEST_FAULT scratch allocation ENOSPC' in text and 'reference LoRA disk backing unavailable' in text
            assert 'reference LoRA disk-backed' not in text
        elif fail=='direct-commit':
            assert 'REFLO_TEST_FAULT direct commit EIO' in text and 'direct capture incomplete' in text and 'reference LoRA disk-backed' in text
            for tag in ('A','B'):
                assert '/cache/#' not in (out/(tag+'.after.smaps')).read_text(), 'scratch leaked on fallback'
        elif fail=='canonical-retained':
            assert 'REFLO_TEST_FAULT canonical allocation ENOSPC with retained scratch' in text
            assert text.count('reference LoRA disk-backed')==2 and text.count('directly recorded')==2
            assert 'canonical cache reservation unavailable' not in text
        elif direct_off:
            assert 'reference LoRA disk-backed' not in text and 'directly recorded' not in text
    if switch:
        assert re.search(r'auto capture drop available=\d+ MiB min=1048576 MiB',text)
        assert re.search(r'auto capture retain available=\d+ MiB min=2048 MiB',text)
        assert re.search(r'auto recheck drop available=\d+ MiB min=1048576 MiB',text)
        def rss(tag):
            data=(out/(tag+'.after.smaps')).read_text().split('ROLLUP',1)[0]
            blocks=re.split(r'(?=^[0-9a-f]+-[0-9a-f]+\s)',data,flags=re.M)
            return sum(int(m) for v in blocks if v.splitlines() and '/cache/#' in v.splitlines()[0] for m in re.findall(r'^Rss:\s+(\d+)',v,re.M))
        assert rss('A')==rss('A_repeat')==0 and rss('B')>0
    if one_ref:
        if mode==4: assert 'reference LoRA disk-backed' in text and 'direct capture incomplete' in text
        assert 'REFLO_TEST_FAULT canonical save EIO' in text and 'cannot save the reference' in text
        assert not list((out/'cache').glob('*.snapref'))
        assert '/cache/#' not in (out/'A.after.smaps').read_text()
        return sha(out/'A.rgb')
    return result(out)
base=run('heap',0)
for name,direct_off,fail in [('direct-off',True,None),('canonical-alloc',False,'canonical-alloc'),('scratch-alloc',False,'scratch-alloc'),('direct-commit',False,'direct-commit'),('canonical-retained',False,'canonical-retained')]:
    assert run(name,4,direct_off,fail)==base,name+' mismatch'
    print('PASS',name,'all RGB and canonical cache hashes exact',flush=True)

# Save of the only in-memory K/V is forced to fail. On multiple historical
# references upstream has an independent known bug, deliberately not changed
# here, so use only the first reference to isolate this regression.
assert run('save-fail-heap',0,False,'save-fail',True)==run('save-fail-auto',4,False,'save-fail',True)
print('PASS single-reference failed save: exact output and no leaked scratch',flush=True)

assert run('auto-switch',4,switch=True)==base
print('PASS adaptive threshold switch: exact output/cache and mapped residency drop/retain/drop',flush=True)
