#!/usr/bin/env python3
"""One-time bridge for the bootstrap worker started before bounded repair was installed."""
import json, sys, time
import control as C

rid='20261003T095156Z'
deadline=time.monotonic()+125*60
with C.lock('initial-handoff') as acquired:
    if not acquired:sys.exit(0)
    while time.monotonic()<deadline:
        if not C.settings()['enabled']:break
        run=C.read(C.ROOT/'runs'/rid/'run.json')
        if run['status'] in {'PRODUCING','REVIEWING'}:
            time.sleep(10);continue
        if run['status']=='BLOCKED' and run.get('projectPath') and run.get('repairAttempts',0)<1 and not run.get('publishStartedAt'):
            try:
                result=C.repair_existing(rid)
                print(json.dumps(result));C.status(persist=True);break
            except AssertionError as e:
                if str(e)=='A producer is still running':time.sleep(10);continue
                raise
        print(json.dumps({'status':'HANDOFF_FINISHED','runStatus':run['status']}));break
    else:
        C.notify('bootstrap-handoff-timeout','attention','The first-run handoff exceeded its bound. Inspect its saved state; no duplicate upload was attempted.',reports=[str(C.ROOT/'runs'/rid/'run.json')])
