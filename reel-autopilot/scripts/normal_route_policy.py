"""Protected future normal-connection policy; legacy experiments stay immutable.

Only the existing coordinator may publish. This policy changes network routing,
not timing, QA, upload counts, account scope or reconciliation requirements.
"""
from __future__ import annotations
import argparse, hashlib, importlib.util, ipaddress, json, os, re, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT.parent
OWNER='User in Codex thread 01a08a03-13bf-79f3-bcc8-3b311d3759f4'
INSTRUCTION='post another in same way make somehting prince related and then keep posting in same way'
PROXY_KEYS=('HTTP_PROXY','HTTPS_PROXY','http_proxy','https_proxy','ALL_PROXY','all_proxy')
MARKER_RUN='FLS_NORMAL_ROUTE_RUN'
MARKER_SHA='FLS_NORMAL_ROUTE_POLICY_SHA'
LOCATION_URL='https://ipinfo.io/json'
FIELDS={'schemaVersion','kind','authorized','authorizedBy','exactUserInstruction','effectiveAt',
        'requiredMode','expectedExitIp','expectedExitCountry','facebookStories','qualityExceptionUsed',
        'overrideMinimumGapForThisRun','modifyExistingUploads','authorizationSha256','storiesAuthorizationSha256'}


def _route_migration():
    import importlib.util as _u
    _s=_u.spec_from_file_location('fls_route_migration_us_20261107',Path(__file__).with_name('route_migration.py'))
    _m=_u.module_from_spec(_s);_s.loader.exec_module(_m);return _m


def legacy():
    spec=importlib.util.spec_from_file_location('fls_frozen_one_run_route',Path(__file__).with_name('one_run_direct_route.py'))
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value)
    return value


def _json(path,maximum=1024*1024,private=False):
    return legacy()._json(path,maximum,private)


def _time(value):
    return legacy()._time(value)


def _sha(path):
    return legacy()._sha(path)


def policy(historical=False):
    path=ROOT/'state/normal-route-policy/activation.json'
    if not path.exists() and not path.is_symlink():return None
    record,digest=_json(path,32768,private=True)
    assert isinstance(record,dict) and set(record)==FIELDS,'Unsupported normal-route policy schema'
    assert type(record['schemaVersion']) is int and record['schemaVersion']==1 and record['kind']=='owner_future_normal_route_policy','Unsupported normal-route policy kind'
    assert record['authorized'] is True and record['authorizedBy']==OWNER and record['exactUserInstruction']==INSTRUCTION,'Missing exact future owner route instruction'
    assert record['requiredMode']=='direct' and record['facebookStories'] is True and record['qualityExceptionUsed'] is False and record['overrideMinimumGapForThisRun'] is False and record['modifyExistingUploads'] is False,'Network policy cannot expand review, timing or mutation scope'
    _time(record['effectiveAt'])
    ip=ipaddress.ip_address(record['expectedExitIp'])
    assert ip.is_global and str(ip)==record['expectedExitIp'] and re.fullmatch('[A-Z]{2}',record['expectedExitCountry']),'Invalid observed normal-route exit'
    for key in ('authorizationSha256','storiesAuthorizationSha256'):
        assert isinstance(record[key],str) and re.fullmatch('[a-f0-9]{64}',record[key]),'Invalid original authorization binding'
    if not historical:
        for key,relative in (('authorizationSha256','config/authorization.json'),('storiesAuthorizationSha256','config/facebook-stories-authorization.json')):
            assert _sha(ROOT/relative)==record[key] or _route_migration().accepts({'authorizationSha256':'authorization','storiesAuthorizationSha256':'stories'}[key],record[key],(ROOT/relative).read_bytes(),ROOT),'Base route authorization changed'
        standing,_=_json(ROOT/'config/authorization.json',private=True)
        settings,_=_json(ROOT/'config/settings.json',private=True)
        stories,_=_json(ROOT/'config/facebook-stories-authorization.json',private=True)
        assert standing.get('authorized') is True and standing.get('autonomousPublishing') is True and standing.get('authorizedBy')==OWNER and standing.get('requiredUploadCountry')=='US' and standing.get('directFallbackAllowed') is False and standing.get('facebookSchedulingAllowed') is False and settings.get('enabled') is True,'Standing authorization must remain enabled'
        assert stories.get('authorized') is True and stories.get('enabled') is True and stories.get('schedulingAllowed') is False,'Standing Stories authorization must remain enabled'
    return {'path':str(path),'sha256':digest,'record':record,'bindingKey':'normalRoutePolicy'}


def policy_for_new_run(created_at):
    value=policy()
    if not value:return None
    assert _time(created_at)>=_time(value['record']['effectiveAt']),'Run predates future route policy'
    assert _time(created_at)<=datetime.now(timezone.utc),'Run creation is in future'
    return {key:value[key] for key in ('path','sha256')}


def binding_key(binding):
    return binding.get('bindingKey','oneRunDirectRoute')


def _run_for_project(project):
    project=Path(project)
    assert project==project.resolve() and project.parent==WORK and project.is_dir(),'Unsafe normal-route project'
    candidates=[]
    for path in (ROOT/'runs').glob('*/run.json'):
        # The coordinator records one owned run per project; duplicate mappings hold.
        raw,_=_json(path,private=True)
        if raw.get('projectPath')==str(project):candidates.append(raw)
    assert len(candidates)<=1,'Multiple runs identify the normal-route project'
    return candidates[0] if candidates else None


def _future_run(run,historical=False):
    raw=run.get('normalRoutePolicy')
    if raw is None:return None
    value=policy(historical)
    assert value and raw=={key:value[key] for key in ('path','sha256')},'Run route policy binding changed'
    assert _time(run['createdAt'])>=_time(value['record']['effectiveAt']),'Route policy cannot authorize an old run'
    assert isinstance(run.get('id'),str) and re.fullmatch(r'\d{8}T\d{6}Z',run['id']),'Invalid normal-route run identity'
    return dict(value,runId=run['id'])


def exception_for(project,new=False,now=None):
    # Exact historical test always delegates to its unchanged validator.
    old=legacy().exception_for(project,new=new,now=now)
    if old:return old
    if Path(project).parent!=WORK:return None
    run=_run_for_project(project)
    if not run:return None
    # Owner 7 Nov 2026: "use US proxy for everything even freddie". Uploads of finished reels use the
    # standing US proxy route; source downloads during production keep this direct route.
    if _route_migration().us_uploads_active(ROOT) and run.get('status') not in {'PRODUCING','REPAIRING'}:return None
    value=_future_run(run)
    if not value:return None
    assert not run.get('oneRunDirectRoute'),'Conflicting legacy and future route bindings'
    if new:
        assert run.get('status')=='READY' and not run.get('publishStartedAt') and not run.get('receipt') and run.get('producerPhaseActive') is not True,'Normal-route reservation requires an untouched READY reel'
        folder=Path(project)/'publish'
        assert not folder.is_symlink() and not list(folder.glob('*-upload-attempt.json')) and not list(folder.glob('*-upload-receipt.json')),'Existing upload requires reconciliation'
        ledger=ROOT/'state/publications.json'
        if ledger.exists():
            entries,_=_json(ledger)
            assert not any(item.get('id')==run['id'] or item.get('projectPath')==str(project) for item in entries),'Existing reservation cannot be repeated'
    prepared=Path(project)/'publish/authorization.json'
    if prepared.exists() or prepared.is_symlink():
        approval,_=_json(prepared,private=True)
        assert approval.get('normalRoutePolicy')=={key:value[key] for key in ('path','sha256')} and approval.get('runId')==run['id'] and approval.get('approvedSha256')==run.get('videoSha256'),'Prepared normal-route approval changed'
    return value


def assert_environment(project):
    value=exception_for(project)
    assert value,'Missing normal-route authorization'
    if binding_key(value)=='oneRunDirectRoute':return legacy().assert_environment(project)
    assert not any(key in os.environ for key in PROXY_KEYS),'Normal-route child proxy contamination'
    assert os.environ.get('NO_PROXY','')==os.environ.get('no_proxy','')=='','Normal-route bypass contamination'
    assert os.environ.get(MARKER_RUN)==value['runId'] and os.environ.get(MARKER_SHA)==value['sha256'],'Missing exact normal-route process binding'
    return value


def _proof_ok(value,proof):
    record=value['record']
    return (isinstance(proof,dict) and proof.get('mode')=='direct' and proof.get('proxyUsed') is False
            and proof.get('country')==record['expectedExitCountry'] and proof.get('ip')==record['expectedExitIp']
            and proof.get('expected_ip_matched') is True and proof.get('transports')=='requests + httplib2'
            and proof.get('normalRoutePolicySha256')==value['sha256'])


def route_ok(project,proof):
    try:
        value=exception_for(project)
        if not value:return False
        if binding_key(value)=='oneRunDirectRoute':return legacy().route_ok(project,proof)
        return _proof_ok(value,proof)
    except Exception:return False


def recorded_route_ok(project,proof,binding):
    if legacy().recorded_route_ok(project,proof,binding):return True
    try:
        run=_run_for_project(project);value=_future_run(run,historical=True) if run else None
        return bool(value and binding=={key:value[key] for key in ('path','sha256')} and _proof_ok(value,proof))
    except Exception:return False


def _check_value(value,revalidate):
    try:
        assert value,'Missing normal-route authorization'
        import requests,httplib2
        record=value['record']
        with requests.Session() as session:
            session.trust_env=False
            response=session.get(LOCATION_URL,proxies={},timeout=(10,15),verify=True,allow_redirects=False)
            try:
                assert response.status_code==200,'Normal route requests check failed'
                first=legacy()._location(response.text,record)
            finally:response.close()
        transport=httplib2.Http(proxy_info=None,timeout=15,disable_ssl_certificate_validation=False)
        transport.follow_redirects=False
        try:
            response,body=transport.request(LOCATION_URL,'GET')
            assert int(response.status)==200,'Normal route httplib2 check failed'
            second=legacy()._location(body.decode('utf-8'),record)
        finally:transport.close()
        assert first==second and revalidate()['sha256']==value['sha256'],'Normal route changed during check'
        proof=dict(mode='direct',proxyUsed=False,country=first[1],ip=first[0],expected_ip_matched=True,
                   transports='requests + httplib2',location_service=LOCATION_URL,normalRoutePolicySha256=value['sha256'])
        return dict(status='PASS',checkOnly=True,publicationReserved=False,newUploads=0,exit_check=proof)
    except Exception as error:
        return dict(status='ROUTE_NOT_READY',checkOnly=True,publicationReserved=False,newUploads=0,errorType=type(error).__name__,reason='Owner-authorized normal route failed its read-only dual-transport check.')


def check(project):
    try:
        value=exception_for(project)
        if value and binding_key(value)=='oneRunDirectRoute':return legacy().check(project)
        return _check_value(value,lambda:exception_for(project))
    except Exception as error:
        return dict(status='ROUTE_NOT_READY',checkOnly=True,publicationReserved=False,newUploads=0,errorType=type(error).__name__)

def production_binding(run_id):
    assert isinstance(run_id,str) and re.fullmatch(r'\d{8}T\d{6}Z',run_id),'Invalid production run ID'
    run,_=_json(ROOT/'runs'/run_id/'run.json',private=True)
    assert run.get('id')==run_id and run.get('status') in {'PRODUCING','REPAIRING'},'Production route is not attached to an active producer'
    value=_future_run(run);assert value,'Production run has no future normal-route binding'
    return value

def production_command(run_id,command):
    value=production_binding(run_id)
    assert command and isinstance(command,list),'Explicit production command required'
    executable=Path(command[0]).resolve()
    if executable==Path(sys.executable).resolve():
        assert len(command)>=2 and not command[1].startswith('-'),'Explicit production Python helper required'
        script=Path(command[1]);assert script==script.resolve() and script.is_relative_to(WORK) and script.is_file(),'Production Python helper is outside workspace'
        forbidden={'publish.py','publish-job.py','facebook_stories.py','upload.py','upload_reels.py','upload_youtube_once.py','verify-metadata.py','verify-covers.py'}
        assert script.name not in forbidden and script.parent!=ROOT/'scripts','Production worker cannot invoke publisher scripts'
    else:
        import shutil
        assert any(shutil.which(name) and executable==Path(shutil.which(name)).resolve() for name in ('edge-tts','yt-dlp','ffmpeg','ffprobe')),'Unsupported producer executable'
    result=_check_value(value,lambda:production_binding(run_id))
    assert result['status']=='PASS','Production normal-route check failed'
    environment=dict(os.environ)
    for key in PROXY_KEYS+('NO_PROXY','no_proxy'):environment.pop(key,None)
    environment.update({MARKER_RUN:run_id,MARKER_SHA:value['sha256']})
    print(json.dumps(dict(exit_check=result['exit_check'],productionOnly=True)),flush=True)
    return subprocess.run(command,env=environment).returncode

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project',type=Path)
    parser.add_argument('--production',action='store_true')
    parser.add_argument('--run-id')
    parser.add_argument('command',nargs=argparse.REMAINDER)
    args=parser.parse_args(argv)
    command=args.command[1:] if args.command[:1]==['--'] else args.command
    try:
        if args.production:
            assert args.run_id and command,'Bound production run and explicit command required'
            return production_command(args.run_id,command)
        assert args.project is not None and args.run_id is None,'Canonical publisher requires exact project'
        value=exception_for(args.project);assert value,'Missing normal-route authorization'
        if binding_key(value)=='oneRunDirectRoute':return legacy().main(argv)
        if command:
            assert len(command)>=2 and Path(command[0]).resolve()==Path(sys.executable).resolve(),'Explicit canonical Python command required'
            script=Path(command[1]);allowed={args.project/'scripts'/name for name in ('publish.py','verify-metadata.py','verify-covers.py')}
            allowed.add(ROOT/'scripts/facebook_stories.py')
            assert script in allowed and script==script.resolve() and script.is_file(),'Command outside canonical publisher scope'
            if script==ROOT/'scripts/facebook_stories.py':
                assert '--run-id' in command and command[command.index('--run-id')+1]==value['runId'] and '--project' in command and command[command.index('--project')+1]==str(args.project),'Story command identity changed'
        result=check(args.project);assert result['status']=='PASS','Normal route check failed'
        print(json.dumps(dict(exit_check=result['exit_check'],command_requested=bool(command))),flush=True)
        if not command:return 0
        environment=dict(os.environ)
        for key in PROXY_KEYS+('NO_PROXY','no_proxy'):environment.pop(key,None)
        environment.update({MARKER_RUN:value['runId'],MARKER_SHA:value['sha256']})
        return subprocess.run(command,env=environment).returncode
    except Exception as error:
        print(json.dumps(dict(status='NORMAL_ROUTE_HELD',errorType=type(error).__name__,reason='Authorized normal-route command was not started or could not complete.')),file=sys.stderr)
        return 2


if __name__=='__main__':raise SystemExit(main())
