#!/usr/bin/env python3
"""Prepare a fresh benchmark directory with synthetic, deterministic references."""
import argparse, hashlib, pathlib, shutil
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('binary', type=pathlib.Path)
p.add_argument('new_directory',type=pathlib.Path)
a=p.parse_args()
root=a.new_directory
root.mkdir(parents=True,exist_ok=False)
here=pathlib.Path(__file__).resolve().parent
for name in ('benchmark.py','models.json'):
    shutil.copyfile(here/name,root/name)
shutil.copy2(a.binary,root/'reflo-test')
with (root/'reflo-test').open('rb') as f:
    (root/'binary.sha256').write_text(hashlib.file_digest(f,'sha256').hexdigest()+'\n')
for k in range(2):
    data=bytearray()
    for y in range(512):
        for x in range(512):
            data.extend(((x*3+y*5+k*73)%256,(x*7-y*3+k*131)&255,((x//16+y//16+k)%2)*180+30))
    (root/f'ref_{chr(65+k)}.rgb').write_bytes(data)
print(root.resolve())
