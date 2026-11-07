#!/usr/bin/env python3
"""Install a clean kit into a NEW project. Never copy old PASS evidence."""
from pathlib import Path
import argparse,json,shutil,hashlib,datetime
p=argparse.ArgumentParser();p.add_argument('--project',required=True);a=p.parse_args()
kit=Path(__file__).resolve().parents[1];target=Path(a.project).resolve()
assert target.parent==kit.parent and target.name.startswith('remotion-'), 'Use a new sibling reel project'
assert not target.exists(), 'Existing project stays intact'
target.mkdir()
for folder in ['src','scripts','tests']:
    shutil.copytree(kit/folder,target/folder,ignore=shutil.ignore_patterns('__pycache__','edit.json','pages.json','timeline.json','caption-pages.json'))
(target/'public/fonts').mkdir(parents=True);shutil.copy2(kit/'public/fonts/NotoSans-Bold.ttf',target/'public/fonts/NotoSans-Bold.ttf')
for name in ['package.json','package-lock.json','tsconfig.json','README.md','profile.json']:shutil.copy2(kit/name,target/name)
for name in ['package.json','package-lock.json']:
    d=json.loads((target/name).read_text());d['name']=target.name
    if name=='package-lock.json':d.get('packages',{}).get('',{})['name']=target.name
    (target/name).write_text(json.dumps(d,indent=2)+'\n')
(target/'node_modules').symlink_to(kit.parent/'remotion-toolchain-4.0.540/node_modules',target_is_directory=True)
for folder in ['audit','research','qa','output']:(target/folder).mkdir()
manifest={str(q.relative_to(target)):hashlib.sha256(q.read_bytes()).hexdigest() for folder in ['src','scripts']for q in (target/folder).rglob('*')if q.is_file()}
for name in ['profile.json','public/fonts/NotoSans-Bold.ttf']:manifest[name]=hashlib.sha256((target/name).read_bytes()).hexdigest()
(target/'audit/edit-kit-origin.json').write_text(json.dumps({'version':json.loads((target/'profile.json').read_text())['version'],'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'kit':str(kit),'files':manifest,'copiedQAOrMedia':False},indent=2)+'\n')
print(target)
