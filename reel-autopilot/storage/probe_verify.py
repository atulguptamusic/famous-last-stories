"""Verify the single authorized harmless connector probe from one-line JSON stdin."""
import json
from pathlib import Path
import sys
import termios
import archive

if sys.stdin.isatty():
    attributes=termios.tcgetattr(sys.stdin)
    quiet=attributes.copy();quiet[3]&=~termios.ECHO
    termios.tcsetattr(sys.stdin,termios.TCSANOW,quiet)
    print('Ready for in-memory connector JSON.',flush=True)
try:
    payload=json.loads(sys.stdin.readline())
    p=Path(__file__).with_name('archive-integrity-probe.json');r=archive.read(p)
    part={'remote_id':r['remote_id'],'name':r['remote_name'],'hashes':{k:r[k]for k in ['size','sha256','md5']}}
    archive.check_metadata(payload['metadata'],part)
    fetched=payload['fetch']
    if fetched['id']!=r['remote_id']or fetched['parent_ids']!=[archive.FOLDER_ID]or fetched['file_size_bytes']!=r['size']:raise ValueError('Probe readback identity mismatch')
    actual=archive.digest(archive.streamed_chunks(fetched['file_uri']['download_url'],r['size']))
    if actual!=part['hashes']:raise ValueError('Probe readback byte mismatch')
    r.update(status='verified',verified_at=archive.now(),verification='Complete streamed size, SHA256 and MD5 match; private existing owner and exact archive folder verified',remote_retained=True)
    archive.save(p,r)
    readiness=Path(__file__).with_name('archive-personal-readiness.json');data=archive.read(readiness)
    data.update(checked_at_utc=archive.now(),mode='authorized_119_byte_write_readback_probe',upload_performed=True,cleanup_performed=False,probe_remote_id=r['remote_id'],probe_receipt=str(p))
    archive.save(readiness,data)
    print(json.dumps({'status':'verified','size':r['size'],'remote_id':r['remote_id'],'receipt':str(p)}))
except Exception as error:
    print(json.dumps({'status':'held','error_type':type(error).__name__}));sys.exit(1)
finally:
    if sys.stdin.isatty():termios.tcsetattr(sys.stdin,termios.TCSANOW,attributes)
