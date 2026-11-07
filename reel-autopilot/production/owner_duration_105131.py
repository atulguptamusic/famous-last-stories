"""Exact owner-approved 20.5-second cut. No general duration override."""
from pathlib import Path
import json,hashlib,stat
APPROVAL_SHA='66295dce0aed78d52a9ba2d292d7bfbac2aa81ea1c6436cf3cc43c88f5755ee2'
VIDEO_SHA='12fab0495fadf75679944f0e2512dfa009d5d391dd206d3ecddbac59cc7bbd22'
def approved(project,workspace,delivery):
 p=Path(project);w=Path(workspace);f=w/'reel-autopilot/state/owner-duration-approvals/20261030T105131Z.json'
 if p!=w/'remotion-auto-beatles-film-interview-v3-20261030T105131Z':return None
 if f.is_symlink() or f.resolve()!=f or not f.is_file():return None
 if stat.S_IMODE(f.stat().st_mode)!=0o600:return None
 raw=f.read_bytes()
 if hashlib.sha256(raw).hexdigest()!=APPROVAL_SHA:return None
 a=json.loads(raw)
 if a.get('authorized')is not True or a.get('exactUserInstruction')!='Post pls' or a.get('projectPath')!=str(p):return None
 if delivery.get('sha256')!=VIDEO_SHA or delivery.get('durationSeconds')!=20.5:return None
 return {'path':str(f),'sha256':APPROVAL_SHA,'scope':'Owner-approved exact20.5-second cut only; all other gates unchanged.'}
