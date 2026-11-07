#!/usr/bin/env python3
"""Read-only, local, allowlisted status for Jordan. No writes or network requests."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
import socket
import stat
import subprocess
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parent.parent
WORK=ROOT.parent
UTC=timezone.utc
NOW=datetime.now(UTC)
UNITS=['fls-autopilot-produce.timer','fls-autopilot-publish.timer','fls-autopilot-maintain.timer','fls-autopilot-archive.timer','chatgpt-dot-desktop.service']


def read_json(path):
    try:
        if path.resolve()!=path or not stat.S_ISREG(path.stat().st_mode) or path.stat().st_size>2*1024**2:return {}
        value=json.loads(path.read_text())
        return value if isinstance(value,dict) else {}
    except (OSError,ValueError):return {}


def freshness(value,maximum):
    try:
        stamp=datetime.fromisoformat(value.replace('Z','+00:00'))
        if stamp.tzinfo is None:raise ValueError()
        age=round((NOW-stamp).total_seconds())
        return {'at':stamp.isoformat(),'ageSeconds':age,'stale':age>maximum,'futureTimestamp':age < -120}
    except (ValueError,TypeError,AttributeError):return {'at':None,'ageSeconds':None,'stale':True}


def local_report(value):
    if not isinstance(value,str):return None
    p=Path(value)
    if not p.is_absolute() or p.resolve()!=p or not p.is_relative_to(ROOT/'analytics') or p.suffix not in {'.json','.md'}:return None
    return {'path':str(p),'exists':p.is_file()}


def public_url(value,platform):
    if not isinstance(value,str):return None
    u=urlsplit(value)
    expected={'facebook':('www.facebook.com','/reel/'),'youtube':('www.youtube.com','/shorts/')}[platform]
    if u.scheme=='https' and u.netloc==expected[0] and u.path.startswith(expected[1]) and not u.query and not u.fragment and re.fullmatch(r'[A-Za-z0-9_/-]+',u.path):return value
    return None


def safe_event_summary(value):
    if not isinstance(value,str):return None
    if re.search(r'(?i)Bearer\s+\S+|(?:access_token|refresh_token|client_secret|password)\s*[:=]',value):return 'Details omitted; inspect the approved local report.'
    def replace(match):
        url=match.group(0)
        return url if public_url(url,'facebook') or public_url(url,'youtube') else '[private link omitted]'
    return re.sub(r'https?://\S+',replace,value[:6000])


def safe_event_reports(values):
    result=[]
    for value in values if isinstance(values,list) else []:
        if not isinstance(value,str):continue
        p=Path(value)
        if p.is_absolute() and p.resolve()==p and p.is_relative_to(ROOT) and p.suffix in {'.json','.md'} and not any(x in {'raw','.secrets','prompts'} for x in p.parts) and not re.search(r'(?i)secret|token|credential|password|prompt',p.name):result.append(str(p))
    return result


def reporting_channel(gate,enabled):
    """Mirror the bridge's verified-gate routing without changing it."""
    verified=bool(gate.get('confirmedScheduleIds')) and bool(gate.get('verifiedAt'))
    jordan=gate.get('primary')=='jordan' and gate.get('jordanDeliveryEnabled')is True and verified
    effective='disabled' if not enabled else 'jordan' if jordan else 'codex'
    label={'disabled':'Notification bridge disabled','jordan':'Jordan reporting tasks','codex':'Codex chat bridge'}[effective]
    return effective,label,jordan,verified


def private_media_library():
    try:
        spec=importlib.util.spec_from_file_location('fls_jordan_library_status',ROOT/'storage/library_status.py')
        helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
        value=helper.summary(ROOT)
        return value,helper.meaningful(value)
    except Exception:
        value={'status':'LOCAL_STATUS_UNAVAILABLE','evidence':'Read-only local summary unavailable; no cloud verification performed'}
        return value,{'status':'LOCAL_STATUS_UNAVAILABLE'}


def timer_state():
    try:
        result=subprocess.run(['/usr/bin/systemctl','--user','show',*UNITS,'--property=Id,ActiveState,SubState,UnitFileState,LastTriggerUSec,NextElapseUSecRealtime'],capture_output=True,text=True,timeout=6,check=False)
        if result.returncode:return {'available':False,'reason':'systemctl_read_failed'}
        units=[]
        for block in result.stdout.strip().split('\n\n'):
            row=dict(line.split('=',1) for line in block.splitlines() if '=' in line)
            if row.get('Id') in UNITS:units.append(row)
        return {'available':True,'units':units}
    except (OSError,subprocess.TimeoutExpired):return {'available':False,'reason':'systemctl_read_unavailable'}


def run_summary(path):
    run=read_json(path)
    if not run:return {'id':path.parent.name,'status':'UNREADABLE','statusFile':str(path)}
    out={k:run.get(k) for k in ['id','status','createdAt','updatedAt']}
    out.update(statusFile=str(path),freshness=freshness(run.get('updatedAt'),7200),hasRecordedFailure=bool(run.get('failure')),publicLinks={},publicationEvidence='not_verified')
    project=Path(run.get('projectPath',''))
    if project.is_absolute() and project.parent==WORK and re.fullmatch(r'remotion-auto-[A-Za-z0-9-]+',project.name) and project.resolve()==project:
        out['projectPath']=str(project)
        receipt_path=project/'publish/final-receipt.json'
        receipt=read_json(receipt_path)
        check=read_json(project/'publish/verification.json')
        metadata=read_json(project/'publish/metadata-verification.json')
        if str(run.get('status','')).startswith('PUBLISHED_VERIFIED') and str(receipt.get('status','')).startswith('PUBLISHED_VERIFIED') and receipt.get('runId')==run.get('id') and check.get('both_published')is True and metadata.get('status')=='PASS':
            links={k:public_url(receipt.get(k),k) for k in ['facebook','youtube']}
            if all(links.values()):
                out.update(publicationEvidence='verified_local_receipts_not_fresh_network_check',publicLinks=links,verifiedAt=receipt.get('verifiedAt'),receiptPath=str(receipt_path),facebookSchedulingUsed=receipt.get('facebookSchedulingUsed'))
    archive=run.get('archive',{})
    if isinstance(archive,dict):out['archive']={k:archive.get(k) for k in ['status','finishedAt','releasedLocalBytes','finalOffloaded'] if k in archive}
    return out


def main():
    settings=read_json(ROOT/'config/settings.json')
    last_status=read_json(ROOT/'state/status.json')
    analytics=read_json(ROOT/'analytics/latest.json')
    notification_config=read_json(ROOT/'notifications/config.json')
    gate=read_json(ROOT/'notifications/reporting-channel.json')
    effective_primary,primary_label,jordan_routing,gate_verified=reporting_channel(gate,notification_config.get('enabled')is True)
    reporting_gate={'primary':gate.get('primary','codex'),'jordanDeliveryEnabled':jordan_routing,'verificationEvidencePresent':gate_verified,'confirmedScheduleIds':gate.get('confirmedScheduleIds',[]),'verifiedAt':gate.get('verifiedAt'),'gateFile':str(ROOT/'notifications/reporting-channel.json'),'gateFileExists':(ROOT/'notifications/reporting-channel.json').is_file()}
    reporting_gate.update({k:gate[k] for k in ('deliveryCutoverAt','cutoverEvidencePath','handoffState','currentRemoteScheduleStateVerified') if k in gate})
    paths=sorted((ROOT/'runs').glob('*/run.json'))
    runs=[run_summary(p) for p in paths[-1000:]]
    receipts=sorted((ROOT/'notifications/state').glob('*.json'))
    events=[]
    historical_pending_excluded=0
    try:
        cutover=datetime.fromisoformat(gate['deliveryCutoverAt'].replace('Z','+00:00'))
        if cutover.tzinfo is None:cutover=None
    except (KeyError,ValueError,TypeError,AttributeError):cutover=None
    for path in receipts[-1000:]:
        record=read_json(path);event=record.get('event',{})
        if not isinstance(event,dict):continue
        event_id=event.get('event_id');kind=event.get('kind')
        if isinstance(event_id,str) and len(event_id)<=160 and re.fullmatch(r'[A-Za-z0-9_.:-]+',event_id):
            if record.get('status')=='pending_jordan' and cutover is not None:
                try:
                    created=datetime.fromisoformat(record.get('created_at_utc','').replace('Z','+00:00'))
                    if created.tzinfo is None or created<cutover:
                        historical_pending_excluded+=1
                        continue
                except (ValueError,TypeError,AttributeError):
                    historical_pending_excluded+=1
                    continue
            row={'eventId':event_id,'kind':kind,'status':record.get('status'),'at':record.get('updated_at_utc',record.get('created_at_utc')),'deliveryConfirmed':record.get('delivery_confirmed')is True,'receiptPath':str(path)}
            if record.get('status')=='pending_jordan':
                links=event.get('links',[])
                row.update(summary=safe_event_summary(event.get('summary')),publicLinks=[u for u in links if public_url(u,'facebook') or public_url(u,'youtube')],reports=safe_event_reports(event.get('reports',[])))
            events.append(row)
    events.sort(key=lambda e:e.get('at') or '')
    timers=timer_state()
    out={'readOnly':True,'generatedAtUtc':NOW.isoformat(),'generatedAtIst':NOW.astimezone(ZoneInfo('Asia/Kolkata')).isoformat(),'hostname':socket.gethostname(),'projectRoot':str(ROOT),'freeDiskGiB':round(shutil.disk_usage(WORK).free/1024**3,3),
         'settings':{k:settings.get(k) for k in ['enabled','timezone','displayTimezone','targetDailyReels','slots','minimumGapMinutes','analyticsEveryHours','dailyDigestTime','producerQueueTarget','minFreeDiskMB']},
         'publicationMode':'Existing local worker posts immediately when a slot is due; Facebook scheduling prohibited',
         'timers':timers,'lastCoordinatorSnapshot':{'path':str(ROOT/'state/status.json'),'freshness':freshness(last_status.get('at'),7200)},
         'runs':runs[-50:],'knownRunCount':len(paths),'runStatusCounts':dict(Counter(r.get('status') for r in runs)),
         'verifiedDualPlatformRuns':sum(r.get('publicationEvidence')=='verified_local_receipts_not_fresh_network_check' for r in runs),'runsTruncated':len(paths)>50,
         'analytics':{'latestFile':str(ROOT/'analytics/latest.json'),'freshness':freshness(analytics.get('capturedAt'),max(1,settings.get('analyticsEveryHours',72))*3600),'validationAllPassed':analytics.get('validationAllPassed')is True,'collectionsComplete':analytics.get('collectionsComplete')is True,'report':local_report(analytics.get('report')),'summary':local_report(analytics.get('summary'))},
         'notifications':{'codexBridgeEnabled':notification_config.get('enabled')is True,'codexQueueActive':effective_primary=='codex','effectivePrimary':effective_primary,'primaryLabel':primary_label,'jordanScheduleFlag':notification_config.get('jordan_schedule_enabled')is True,'primaryUntilVerifiedHandover':primary_label,'reportingGate':reporting_gate,'events':events[-100:],'eventsTruncated':len(receipts)>100,'queuedMeans':'Accepted for Codex chat; not proof of user read or mobile push'},
         'jordanRequestedReporting':{'timezone':'Asia/Kolkata','dailyTime':'08:00','checkEveryHours':1,'unchangedChecks':'silent','activationEvidence':'Requires actual saved task IDs and states; this command cannot confirm a Jordan schedule'},
         'scope':'Sanitized local receipts only. No network publication recheck, no worker/publisher start, no configuration/state writes, no secrets or worker prompts read.'}
    out['notifications']['historicalPendingJordanExcluded']=historical_pending_excluded
    out['notifications']['historicalPendingMeaning']='Retained before the current delivery cutover; not replayed and not marked delivered.'
    stable={'settings':out['settings'],'reportingGate':reporting_gate,'runs':[{k:v for k,v in run.items()if k!='freshness'}for run in runs],'analytics':analytics.get('capturedAt'),'events':events,'timers':[{k:x.get(k) for k in ['Id','ActiveState']}for x in timers.get('units',[])]}
    out['privateMediaLibrary'],stable['privateMediaLibrary']=private_media_library()
    # Exclude clock-derived age to keep unchanged polling quiet.
    out['meaningfulStateFingerprint']=hashlib.sha256(json.dumps(stable,sort_keys=True).encode()).hexdigest()
    print(json.dumps(out,indent=2,ensure_ascii=False))


if __name__=='__main__':main()
