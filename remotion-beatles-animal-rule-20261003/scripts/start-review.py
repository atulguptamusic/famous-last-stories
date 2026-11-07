from pathlib import Path
import subprocess
r=Path(__file__).resolve().parents[1]
with (r/'output/review-server.log').open('a')as f:
 p=subprocess.Popen(['python3',str(r/'scripts/review-server.py')],cwd=r,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
(r/'output/review-server.pid').write_text(str(p.pid));print(p.pid)
