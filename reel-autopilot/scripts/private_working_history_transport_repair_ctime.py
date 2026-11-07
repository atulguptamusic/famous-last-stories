"""One explicit transport correction; never retry the known successful upload.

The original helper, request, old worker result and log remain immutable. This
separate allocation reconciles one actual successful response and permits only
the two genuinely unattempted remaining uploads, through the existing worker.
"""
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from contextlib import contextmanager
import argparse
import copy
import hashlib
import json
import os
import re
import resource
import shutil
import sys

import private_working_history as W

KIND='owner_private_working_history_transport_repair_ctime_v1'
W_SHA='c2ad9b95fdb84be15f61ca7feb0f0a3da0eabbb53dfbfd3c6ad9999ff95d7bde'
OLD_REQUEST_SHA='0508b69b979db6c1e56ab26f250ebce89596475d247fa75282453d539c54a4ab'
KNOWN_ID='1RhUbpU_MWPevLzTevDa5IQwWsyKirebd'
EVIDENCE_DIR='state/private-working-history-recovery-20261019'
EVIDENCE={
    'actual-part1-upload-response.json':'f37c57f4e84973ab51615b546c9283cef9ac9e7ae30cb439db56dfbb0064231a',
    'known-part1-metadata.json':'d4bd105a922546382a6d179aaf76eef2074ad61e7f6aa31650e5416ca457302d',
    'owner-profile.json':'2c062bc8be240ab76b3189be1c2f72fc1cfc0aa31344bc8477d39716770d9a61'}
ROLLOUT=Path('/home/codexmobile/.codex/sessions/2026/10/19/rollout-2026-10-19T18-48-42-01a1557e-92e8-7b00-bb98-551421a61ffe.jsonl')
ROLLOUT_SHA='90acca016a481a70b05edd100f6dd786555df419cdfc3cd274c0292b73b4e9d0'
MAX_SECONDS=600
AUTHORIZATION='Owner requested private Drive footage/history storage, storage repair and continued posting'
CTIME_OBSERVATION_SHA='1c6f0eddb61f5a6e50aacac55eaddfd800d9a2e8b84e98eae1f864933091beaf'


def folder(C):return C.ROOT/'state/private-working-history-transport-repair'/W.RUN_ID
def request_path(C):return folder(C)/'request.json'
def sha_value(value):return hashlib.sha256(W.canonical(value)).hexdigest()


@contextmanager
def bounded_descriptors(count):
    """Only this process, only while all sealed files have actual read leases."""
    W.require(0<count<=1500,'Sealed working inventory exceeds descriptor bound')
    old=resource.getrlimit(resource.RLIMIT_NOFILE)
    wanted=max(old[0],count+128)
    W.require(wanted<=2048 and (old[1]==resource.RLIM_INFINITY or wanted<=old[1]),
        'Insufficient bounded descriptor allowance for complete sealed input leases')
    try:
        if wanted!=old[0]:resource.setrlimit(resource.RLIMIT_NOFILE,(wanted,old[1]))
        yield
    finally:
        if wanted!=old[0]:resource.setrlimit(resource.RLIMIT_NOFILE,old)


def ctime_audit_path(C):return folder(C)/'effective-local-signatures.json'


def make_ctime_audit(C,req):
    """Seal exact old/current identity, never rewrite the historical snapshot."""
    H=W.helper(C);project=W.paths(C)[1]
    observation_path=C.ROOT/EVIDENCE_DIR/'ctime-only-observation.json'
    observation,observed_sha=W.private_json(C,observation_path)
    W.require(observed_sha==CTIME_OBSERVATION_SHA and observation.get('kind')=='read_only_actual_working_history_ctime_observation'
        and observation.get('originalRequestSha256')==OLD_REQUEST_SHA
        and observation.get('nonCtimeChanges')==[] and observation.get('sourceFilesMutatedByThisObservation') is False,
        'Exact truthful ctime-only observation is required')
    rows=req['snapshot']['files']+req['snapshot']['protected']
    W.require(len(rows)==observation.get('totalFiles') and len({row['path']for row in rows})==len(rows),
        'Original sealed local inventory differs')
    changes={row['path']:row for row in observation['changes']}
    W.require(len(changes)==len(observation['changes']) and set(changes)<={row['path']for row in rows},
        'Observed ctime paths are duplicated or outside the sealed inventory')
    result=[]
    with bounded_descriptors(len(rows)):
        with H.guarded_files(H.safe_member(project,row['path'])for row in rows)as guard:
            guard.check()
            for row in rows:
                path=H.safe_member(project,row['path']);guard.check(path)
                current=H.signature(path);hashes=H.hashes(path);guard.check(path)
                W.require(current==H.signature(path) and hashes==row['hashes']
                    and set(current)==set(row['signature'])
                    and all(current[key]==value for key,value in row['signature'].items()if key!='ctime_ns'),
                    'Sealed input has a content or non-ctime identity change')
                delta=[key for key in current if current[key]!=row['signature'][key]]
                W.require(delta in ([],['ctime_ns']),'Only an explicit ctime-only reconciliation is allowed')
                if delta:
                    observed=changes.get(row['path'],{})
                    W.require(observed.get('beforeSignature')==row['signature']
                        and observed.get('afterSignature')==current and observed.get('hashes')==hashes
                        and observed.get('contentMatchesOriginal') is True
                        and observed.get('changedSignatureFields')==['ctime_ns'],
                        'Current ctime differs from the exact observed drift; new audit required')
                else:W.require(row['path']not in changes,'An observed ctime change unexpectedly reverted')
                result.append({'path':row['path'],'originalSignature':row['signature'],
                    'effectiveSignature':current,'hashes':hashes,'changedSignatureFields':delta})
            guard.check()
    value={'schemaVersion':1,'kind':KIND,'purpose':'Explicit current-local ctime reconciliation only; historical TAR signatures remain original',
        'runId':W.RUN_ID,'projectPath':str(project),'originalRequestSha256':OLD_REQUEST_SHA,
        'observationPath':str(observation_path),'observationSha256':observed_sha,'checkedAt':C.NOW().isoformat(),
        'fullLocalSHA256MD5Verified':True,'allInputsReadLeased':True,'sourceFilesMutated':False,
        'publicationClaimed':False,'files':result}
    W.require(len(W.canonical(value))<=2*1024**2,'Effective local signature audit exceeds bounded private reader')
    path=ctime_audit_path(C)
    if path.exists():
        old,_=W.private_json(C,path)
        W.require(old['files']==value['files'] and old['observationSha256']==observed_sha,
            'Existing exact ctime reconciliation cannot be rewritten')
        return {'path':str(path),'sha256':C.sha(path)}
    W.save(C,path,value,exclusive=True)
    return {'path':str(path),'sha256':C.sha(path)}


def effective_map(C,req,*,binding=None):
    binding=binding or req['ctimeReconciliation']
    W.require(binding.get('path')==str(ctime_audit_path(C)),'Exact effective signature audit path is required')
    audit,digest=W.private_json(C,ctime_audit_path(C))
    W.require(digest==binding.get('sha256') and audit.get('kind')==KIND and audit.get('schemaVersion')==1
        and audit.get('runId')==W.RUN_ID and audit.get('projectPath')==str(W.paths(C)[1])
        and audit.get('originalRequestSha256')==OLD_REQUEST_SHA
        and audit.get('observationSha256')==CTIME_OBSERVATION_SHA
        and audit.get('fullLocalSHA256MD5Verified') is True and audit.get('allInputsReadLeased') is True
        and audit.get('sourceFilesMutated') is False and audit.get('publicationClaimed') is False,
        'Current-local reconciliation proof differs')
    original,_=W.request(C);rows=original['snapshot']['files']+original['snapshot']['protected']
    W.require(len(audit['files'])==len(rows) and len({row['path']for row in audit['files']})==len(rows),
        'Current-local reconciliation inventory differs')
    actual={row['path']:row for row in audit['files']}
    for row in rows:
        entry=actual.get(row['path'],{});signature=entry.get('effectiveSignature',{})
        W.require(entry.get('originalSignature')==row['signature'] and entry.get('hashes')==row['hashes']
            and set(signature)==set(row['signature'])
            and all(signature[key]==value for key,value in row['signature'].items()if key!='ctime_ns')
            and entry.get('changedSignatureFields') in ([],['ctime_ns']),
            'Effective signature weakens original non-ctime identity or bytes')
    return {path:row['effectiveSignature']for path,row in actual.items()}


def effective_unchanged(C,original,*,binding,allow_offloaded=False,manifest=None):
    run,digest,project=W._scope(C,current=True)
    W.require(digest==original['snapshot']['runSha256'],'Original working run changed')
    signatures=effective_map(C,original,binding=binding);H=W.helper(C)
    absent={row['path']for row in (manifest or {}).get('files',[])if row.get('offloadedAt')or row.get('offloadStartedAt')}
    for row in original['snapshot']['files']+original['snapshot']['protected']:
        path=H.safe_member(project,row['path'])
        if allow_offloaded and row['path']in absent and not path.exists():continue
        before=H.signature(path)
        W.require(before==signatures[row['path']] and H.hashes(path)==row['hashes']
            and H.signature(path)==before,'Current-local reconciled input changed; fresh explicit audit required')
    for item in original['snapshot']['auditBindings']:
        W.require(C.sha(Path(item['auditPath']))==item['auditSha256']
            and C.sha(Path(item['requestPath']))==item['requestSha256'],'Original history journal changed')


def normalize_response(response,part,folder_id,*,known_id=None):
    """Keep raw identity fields unchanged; only one literal harmless query goes."""
    W.require(isinstance(response,dict),'Structured upload response is required')
    remote=response.get('id')
    W.require(response.get('success') is True and isinstance(remote,str)
        and re.fullmatch(r'[A-Za-z0-9_-]{10,200}',remote)
        and (known_id is None or remote==known_id)
        and response.get('title',response.get('name'))==part['name']
        and response.get('file_name',part['name'])==part['name']
        and response.get('parent_id',response.get('parent_folder_id'))==folder_id,
        'Actual upload response identity differs')
    raw_url=response.get('url');W.require(isinstance(raw_url,str),'Actual upload URL is missing')
    url=urlsplit(raw_url)
    W.require(url.scheme=='https' and url.netloc=='drive.google.com'
        and url.path=='/file/d/'+remote+'/view' and url.query in ('','usp=drivesdk')
        and not url.fragment,'Upload URL has an unsupported identity or query')
    normalized=copy.deepcopy(response)
    normalized['url']='https://drive.google.com/file/d/'+remote+'/view'
    return normalized


def evidence(C,evidence_dir):
    """Verify preserved actual native tool output, not an invented response."""
    expected=C.ROOT/EVIDENCE_DIR
    W.require(Path(evidence_dir)==expected and expected.resolve()==expected,'Exact recovery evidence directory is required')
    values={};bindings={}
    for name,digest in EVIDENCE.items():
        value,actual=W.private_json(C,expected/name)
        W.require(actual==digest,'Preserved recovery evidence changed')
        values[name]=value;bindings[name]={'path':str(expected/name),'sha256':actual}
    extraction,extraction_sha=W.private_json(C,expected/'actual-part1-response-extraction.json')
    W.require(extraction.get('rolloutPath')==str(ROLLOUT) and extraction.get('rolloutSha256')==ROLLOUT_SHA
        and extraction.get('lineNumber')==57 and extraction.get('responsePath')==str(expected/'actual-part1-upload-response.json')
        and extraction.get('responseSha256')==EVIDENCE['actual-part1-upload-response.json']
        and extraction.get('sourceModified') is False and extraction.get('normalizationPerformed') is False
        and extraction.get('uploadRepeated') is False,'Actual tool response extraction proof differs')
    raw=C._owned_request_bytes(ROLLOUT,ROLLOUT.parent,2*1024**2,'Original completed storage worker rollout')
    W.require(hashlib.sha256(raw).hexdigest()==ROLLOUT_SHA and len(raw)==extraction['rolloutBytes'],
        'Original completed worker rollout changed')
    item=json.loads(raw.splitlines()[56])['payload']['item']
    W.require(item.get('type')=='McpToolCall' and item.get('status')=='completed'
        and item.get('server')=='codex_apps' and item.get('tool')=='google_drive.upload_file'
        and item['result'].get('isError') is False
        and item['result']['structuredContent']==values['actual-part1-upload-response.json'],
        'Preserved upload response is not the exact original completed tool result')
    m=W._manifest(C);part=W._part(m,1);args=item['arguments']
    W.require(args.get('file_uri')==part['stagingPath'] and args.get('file_name')==part['name']
        and args.get('mime_type')=='application/octet-stream'
        and args.get('parent_folder_id')==m['folderId'],'Original actual upload arguments differ')
    response=values['actual-part1-upload-response.json']
    normalize_response(response,part,m['folderId'],known_id=KNOWN_ID)
    checked=copy.deepcopy(part);checked['remote_id']=KNOWN_ID
    W.helper(C).check_metadata(values['known-part1-metadata.json'],checked)
    W.require(values['owner-profile.json'].get('email')==W.helper(C).OWNER,
        'Connected owner profile differs')
    bindings['actual-part1-response-extraction.json']={'path':str(expected/'actual-part1-response-extraction.json'),'sha256':extraction_sha}
    return values,bindings


def code_bindings(C):
    W.require(C.sha(Path(W.__file__))==W_SHA,'Frozen original working helper changed')
    return {str(path):C.sha(path)for path in (Path(__file__),Path(W.__file__),
        C.ROOT/'storage/private-working-history-transport-repair-worker-prompt.md',
        C.ROOT/'storage/private-working-history-worker-output.schema.json')}


def prepare_request(C,*,evidence_dir=None):
    """Locked intake persists a separate immutable local audit, no media mutation."""
    with W.idle_guards(C,archive_lock_held=True,producer_lock_held=True):
        return _prepare_request(C,evidence_dir=evidence_dir)


def _prepare_request(C,*,evidence_dir=None):
    code=code_bindings(C);old=W.paths(C)[0];req,old_sha=W.request(C)
    W.require(old_sha==OLD_REQUEST_SHA,'Exact original working request is required')
    reconciliation=make_ctime_audit(C,req)
    effective_unchanged(C,req,binding=reconciliation);m=W._manifest(C)
    W.require(m.get('status')=='STAGED' and len(m.get('parts',[]))==3 and m.get('producerLockHandoff') is True
        and m['parts'][0].get('status')=='UPLOAD_ATTEMPTED' and m['parts'][0].get('uploadAttemptAt')
        and not m['parts'][0].get('remote_id') and all(part.get('status')=='STAGED'
        and not part.get('uploadAttemptAt') and not part.get('remote_id') for part in m['parts'][1:]),
        'Only the exact one-successful/two-unattempted transport hold is eligible')
    W.require(not request_path(C).exists() and not (old/'offload-receipt.json').exists(),
        'Transport repair already reserved or history already offloaded')
    result,result_sha=W.private_json(C,old/'worker-result.json')
    W.require(result.get('status')=='held' and result.get('verifiedParts')==0
        and result.get('remoteIds')==[KNOWN_ID] and result.get('releasedLocalBytes')==0,
        'Original worker did not report the exact preserved hold')
    values,bindings=evidence(C,evidence_dir or C.ROOT/EVIDENCE_DIR)
    for name in ('known-part1-metadata.json','owner-profile.json'):
        age=C.NOW().timestamp()-(C.ROOT/EVIDENCE_DIR/name).stat().st_mtime
        W.require(0<=age<=1800,'Fresh saved known-ID/owner observation is required')
    for part in m['parts']:W._stage_path(C,m,part)
    now=C.NOW()
    return {'schemaVersion':1,'kind':KIND,'runId':W.RUN_ID,'projectPath':str(W.paths(C)[1]),
        'authorized':True,'authorizationBasis':AUTHORIZATION,
        'requestedAt':now.isoformat(),'expiresAt':(now+timedelta(minutes=30)).isoformat(),
        'maximumWorkerSeconds':MAX_SECONDS,'maximumNewWorkers':1,'allowPublication':False,
        'qualityExceptionUsed':False,'newExplicitCorrectionAllocation':True,'oldWorkerReset':False,
        'oldRequestPath':str(old/'request.json'),'oldRequestSha256':old_sha,
        'originalManifest':m,'originalManifestSha256':C.sha(old/'manifest.json'),
        'oldWorkerResultSha256':result_sha,'oldWorkerLogSha256':C.sha(old/'worker.log'),
        'evidence':bindings,'rolloutPath':str(ROLLOUT),'rolloutSha256':ROLLOUT_SHA,
        'codeBindings':code,'knownPartOneId':KNOWN_ID,'newUploadPartIndices':[2,3],
        'ctimeReconciliation':reconciliation}


def request(C):
    req,digest=W.private_json(C,request_path(C))
    W.require(type(req.get('schemaVersion')) is int and req.get('schemaVersion')==1
        and req.get('kind')==KIND and req.get('authorized') is True and req.get('authorizationBasis')==AUTHORIZATION
        and req.get('runId')==W.RUN_ID and req.get('projectPath')==str(W.paths(C)[1])
        and type(req.get('maximumWorkerSeconds')) is int and req.get('maximumWorkerSeconds')==MAX_SECONDS
        and type(req.get('maximumNewWorkers')) is int and req.get('maximumNewWorkers')==1
        and req.get('allowPublication') is False and req.get('qualityExceptionUsed') is False
        and req.get('newExplicitCorrectionAllocation') is True and req.get('oldWorkerReset') is False
        and req.get('knownPartOneId')==KNOWN_ID and req.get('newUploadPartIndices')==[2,3]
        and req.get('oldRequestSha256')==OLD_REQUEST_SHA
        and req.get('oldRequestPath')==str(W.paths(C)[0]/'request.json')
        and req.get('rolloutPath')==str(ROLLOUT) and req.get('rolloutSha256')==ROLLOUT_SHA
        and all(type(index)is int for index in req['newUploadPartIndices']), 'Transport correction scope differs')
    start=datetime.fromisoformat(req['requestedAt']);end=datetime.fromisoformat(req['expiresAt'])
    W.require(start.tzinfo is not None and start<=C.NOW()<end<=start+timedelta(minutes=30),
        'Transport correction allocation expired or future')
    W.require(req['codeBindings']==code_bindings(C),'Transport correction code changed')
    old=W.paths(C)[0];W.require(C.sha(old/'request.json')==req['oldRequestSha256']
        and C.sha(old/'worker-result.json')==req['oldWorkerResultSha256']
        and C.sha(old/'worker.log')==req['oldWorkerLogSha256'],'Original held worker history changed')
    expected_names=set(EVIDENCE)|{'actual-part1-response-extraction.json'}
    W.require(isinstance(req.get('evidence'),dict) and set(req['evidence'])==expected_names,
        'Exact immutable recovery evidence set is required')
    for name,binding in req['evidence'].items():
        W.require(binding.get('path')==str(C.ROOT/EVIDENCE_DIR/name)
            and (name not in EVIDENCE or binding.get('sha256')==EVIDENCE[name]),'Recovery evidence binding differs')
        _,actual=W.private_json(C,Path(binding['path']))
        W.require(actual==binding['sha256'],'Preserved transport evidence changed')
    old_req,_=W.request(C);effective_unchanged(C,old_req,binding=req['ctimeReconciliation'])
    m=W._manifest(C);original=req['originalManifest']
    W.require(len(original['parts'])==3 and sha_value(original)==req['originalManifestSha256']
        and len(m['parts'])==3 and m.get('producerLockHandoff') is True
        and all({key:part[key]for key in ('index','name','stagingPath','hashes')}==
            {key:sealed[key]for key in ('index','name','stagingPath','hashes')}
            for part,sealed in zip(m['parts'],original['parts'])),'Sealed RAM part inventory changed')
    return req,digest


def allocation(C):
    req,digest=request(C);value,_=W.private_json(C,folder(C)/'reservation.json')
    W.require(value.get('kind')==KIND and value.get('requestSha256')==digest
        and value.get('maximumWorkerSeconds')==MAX_SECONDS and value.get('maximumNewWorkers')==1,
        'Exact new transport reservation is required')
    started=datetime.fromisoformat(value['startedAt'])
    W.require(0<=(C.NOW()-started).total_seconds()<=MAX_SECONDS,'New transport allocation elapsed')
    return req,digest


def worker_minutes(C):
    """Existing allocation deadline includes intake and parent proof handoff."""
    allocation(C)
    value,_=W.private_json(C,folder(C)/'reservation.json')
    elapsed=(C.NOW()-datetime.fromisoformat(value['startedAt'])).total_seconds()
    remaining=MAX_SECONDS-elapsed-60
    W.require(remaining>=60,'Too little correction allocation remains for bounded transport')
    return remaining/60


def record_response(C,index,response,*,known=False):
    req,digest=allocation(C);m=W._manifest(C);part=W._part(m,index)
    W.require((known and index==1)or(not known and index in (2,3)), 'Only scoped actual response correction is allowed')
    if known:
        actual,_=W.private_json(C,C.ROOT/EVIDENCE_DIR/'actual-part1-upload-response.json')
        W.require(response==actual,'Known upload response changed')
    W.require(part.get('uploadAttemptAt') and not part.get('remote_id'),
        'Response correction requires an attempted upload without a durable ID')
    normalized=normalize_response(response,part,m['folderId'],known_id=KNOWN_ID if known else None)
    audit={'kind':KIND,'partIndex':index,'requestSha256':digest,'originalWorkingRequestSha256':req['oldRequestSha256'],
        'manifestBeforeSha256':C.sha(W.paths(C)[0]/'manifest.json'),'actualStructuredResponse':response,
        'actualResponseSha256':sha_value(response),'normalizedResponse':normalized,
        'normalizedResponseSha256':sha_value(normalized),'rule':'Only literal usp=drivesdk query removed from the top-level Drive view URL; all other structured fields preserved',
        'knownIdReconciledWithoutUpload':known,'recordedAt':C.NOW().isoformat()}
    target=folder(C)/('part-'+str(index)+'-response-normalization.json')
    W.save(C,target,audit,exclusive=True)  # Durable raw response before mutable ID record.
    return W.record_upload(C,index,normalized)


def begin_upload(C,index):
    req,_=allocation(C)
    W.require(index in (2,3),'Part one was already successfully uploaded and can never be retried')
    W.require(not (folder(C)/('part-'+str(index)+'-response-normalization.json')).exists(),
        'Actual part response already preserved; never repeat upload')
    original,_=W.request(C);effective_unchanged(C,original,binding=req['ctimeReconciliation'])
    old,_=W.paths(C);m=W._manifest(C);part=W._part(m,index)
    W.require(not part.get('uploadAttemptAt')and not part.get('remote_id'),
        'Working upload already attempted; known-ID reconciliation only')
    path=W._stage_path(C,m,part)
    part.update(status='UPLOAD_ATTEMPTED',uploadAttemptAt=C.NOW().isoformat())
    W.save(C,old/'manifest.json',m)
    return {'file_uri':str(path),'file_name':part['name'],
        'mime_type':'application/json'if part.get('sidecar')else'application/octet-stream',
        'parent_folder_id':m['folderId']}


def apply_offload(C,*,archive_lock_held=False,producer_lock_held=False):
    """Same original backup identity, with separately sealed current-local guards.

    No historical signature is replaced in the original manifest, TAR, index or
    request. Only the local verification expectation is reconciled explicitly.
    """
    H=W.helper(C)
    with W.idle_guards(C,archive_lock_held=archive_lock_held,producer_lock_held=producer_lock_held):
        repair,_=allocation(C);old,project=W.paths(C);original,_=W.request(C);m=W._manifest(C)
        W.require(m.get('producerLockHandoff') is producer_lock_held
            and not(old/'offload-receipt.json').exists(),'Working offload mode or receipt differs')
        binding=repair['ctimeReconciliation'];signatures=effective_map(C,original,binding=binding)
        W._restored_proof(C,m,fresh=True)
        effective_unchanged(C,original,binding=binding,allow_offloaded=True,manifest=m)
        identity=W._backup_identity(m);identity_sha=sha_value(identity)
        pointer_path=project/'PRIVATE-WORKING-HISTORY-BACKUP.json'
        pointer={'kind':W.KIND,'status':'VERIFIED_PRIVATE_WORKING_BACKUP_ONLY','runId':W.RUN_ID,
            'backupManifestPath':str(old/'manifest.json'),'backupIdentitySha256':identity_sha,
            'backup':identity,'publicationClaimed':False,
            'restoration':'Concatenate raw TAR parts in index order; use the verified restore index; verify each original member size, SHA256 and MD5.'}
        if pointer_path.exists():
            previous,_=W.private_json(C,pointer_path);W.require(previous==pointer,'Existing working restore pointer differs')
        else:H._exclusive_bytes(pointer_path,W.canonical(pointer))
        pending=[row for row in m['files']if not row.get('offloadedAt')and(project/row['path']).exists()]
        free_before=shutil.disk_usage(C.WORK).free
        # Exactly the selected old media get leases, never nested with intake.
        with H.guarded_files(project/row['path']for row in pending)as guard:
            guard.check();W._restored_proof(C,m,fresh=True)
            effective_unchanged(C,original,binding=binding,allow_offloaded=True,manifest=m)
            m.update(status='OFFLOADING',offloadStartedAt=m.get('offloadStartedAt',C.NOW().isoformat()),
                backupIdentitySha256=identity_sha,freeBeforeBytes=m.get('freeBeforeBytes',free_before),
                localSignatureReconciliation=binding)
            W.save(C,old/'manifest.json',m)
            for row in m['files']:
                path=project/row['path']
                if row.get('offloadedAt'):
                    W.require(not path.exists(),'Previously offloaded working media unexpectedly exists');continue
                if not path.exists():
                    W.require(row.get('offloadStartedAt'),'Missing working media was never reserved for offload')
                    row['recoveredAbsentAfterDurableOffloadStart']=True
                else:
                    guard.check(path)
                    W.require(H.signature(path)==signatures[row['path']] and H.hashes(path)==row['hashes']
                        and H.signature(path)==signatures[row['path']] and path.stat().st_nlink==1,
                        'Exact reconciled working media changed before guarded offload')
                    row['offloadStartedAt']=C.NOW().isoformat();W.save(C,old/'manifest.json',m)
                    guard.check(path);path.unlink()
                    fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
                    try:os.fsync(fd)
                    finally:os.close(fd)
                row['offloadedAt']=C.NOW().isoformat();W.save(C,old/'manifest.json',m)
            guard.check()
        effective_unchanged(C,original,binding=binding,allow_offloaded=True,manifest=m)
        try:
            for part in m['parts']:W._stage_path(C,m,part).unlink()
            Path(m['stageDirectory']).rmdir()
            stage_cleanup={'status':'REMOVED_OWNED_VERIFIED_RAM_STAGE'}
        except(OSError,ValueError):stage_cleanup={'status':'RETAINED_NEEDS_ATTENTION'}
        m.update(status='OFFLOADED',offloadFinishedAt=C.NOW().isoformat(),stageCleanup=stage_cleanup)
        W.save(C,old/'manifest.json',m)
        receipt={'schemaVersion':1,'kind':W.KIND,'status':'VERIFIED_PRIVATE_HISTORY_OFFLOADED',
            'runId':W.RUN_ID,'projectPath':str(project),'requestPath':str(old/'request.json'),
            'requestSha256':m['requestSha256'],'manifestPath':str(old/'manifest.json'),
            'backupIdentitySha256':identity_sha,'restorePointerPath':str(pointer_path),
            'restorePointerSha256':C.sha(pointer_path),'finishedAt':m['offloadFinishedAt'],
            'files':[{'path':str(project/row['path']),'backupMember':row['path'],
                'sha256':row['hashes']['sha256'],'bytes':row['hashes']['size'],
                'allocatedBytes':row['allocatedBytes']}for row in m['files']],
            'releasedAllocatedBytes':sum(row['allocatedBytes']for row in m['files']),
            'freeBeforeBytes':m['freeBeforeBytes'],'freeAfterBytes':shutil.disk_usage(C.WORK).free,
            'auditBindings':original['snapshot']['auditBindings'],'publicationClaimed':False,
            'socialApiMutations':0,'sourceLibraryClaimed':False,'localSignatureReconciliation':binding,
            'transportRepairRequestPath':str(request_path(C)),'transportRepairRequestSha256':C.sha(request_path(C))}
        W.save(C,old/'offload-receipt.json',receipt,exclusive=True)
        return W.verify_offload_evidence(C,original['snapshot']['run'],require_fresh=True)


def coordinator(C,c,*,archive_lock_held=False,producer_lock_held=False):
    W.require(archive_lock_held and producer_lock_held,'Exact existing archive and producer handoff locks are required')
    try:
        with W.idle_guards(C,archive_lock_held=True,producer_lock_held=True):
            req,digest=request(C)
            W.require(not (folder(C)/'reservation.json').exists(),'This distinct correction worker was already allocated; never replay')
            W.require(C.sha(W.paths(C)[0]/'manifest.json')==req['originalManifestSha256'],
                'Working manifest changed before one-time repair reservation')
            W.save(C,folder(C)/'reservation.json',{'kind':KIND,'requestSha256':digest,
                'startedAt':C.NOW().isoformat(),'maximumWorkerSeconds':MAX_SECONDS,'maximumNewWorkers':1,
                'originalWorkerReset':False},exclusive=True)
            values,_=evidence(C,C.ROOT/EVIDENCE_DIR)
            record_response(C,1,values['actual-part1-upload-response.json'],known=True)
        prompt=(C.ROOT/'storage/private-working-history-transport-repair-worker-prompt.md').read_text()
        prompt+='\n\nEXACT REPAIR CONTEXT:\n'+json.dumps({'kind':KIND,'runId':W.RUN_ID,
            'projectPath':str(W.paths(C)[1]),'manifestPath':str(W.paths(C)[0]/'manifest.json'),
            'repairHelperPath':str(Path(__file__)),'originalHelperPath':str(Path(W.__file__)),
            'repairRequestPath':str(request_path(C)),'knownPartOneId':KNOWN_ID,
            'newUploadPartIndices':[2,3],'maximumNewWorkers':1,'maximumWorkerSeconds':MAX_SECONDS,
            'canonicalArchiveLockHeld':True,'producerLockHandoff':True},indent=2)
        result=C.worker(prompt,folder(C)/'worker-result.json',folder(C)/'worker.log',c['model'],'high',worker_minutes(C),
            C.ROOT/'storage/private-working-history-worker-output.schema.json')
        current,current_digest=allocation(C)
        W.require(current==req and current_digest==digest,'Transport worker changed its exact request')
        m=W._manifest(C)
        W.require(result.get('status')=='verified' and result.get('manifestPath')==str(W.paths(C)[0]/'manifest.json')
            and result.get('verifiedParts')==3 and set(result.get('remoteIds',[]))=={p['remote_id']for p in m['parts']}
            and result.get('releasedLocalBytes')==0,'Transport repair did not finish exact full backup')
        W._restored_proof(C,m,fresh=True)
        proof=apply_offload(C,archive_lock_held=True,producer_lock_held=True)
        outcome={'status':'PRIVATE_WORKING_HISTORY_OFFLOADED','runId':W.RUN_ID,
            'releasedLocalBytes':sum(row['allocatedBytes']for row in proof['files']),
            'receiptPath':proof['receiptPath'],'receiptSha256':proof['receiptSha256'],
            'repairRequestPath':str(request_path(C)),'repairRequestSha256':digest}
    except Exception as error:
        outcome={'status':'PRIVATE_WORKING_HISTORY_HELD','runId':W.RUN_ID,
            'reason':type(error).__name__,'releasedLocalBytes':0,'originalWorkerReset':False}
    W.save(C,folder(C)/'coordinator-result.json',outcome,exclusive=True)
    return outcome


def main():
    import control as C
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['status','begin-upload','record-upload','verify','restore-test'])
    parser.add_argument('--part',type=int);args=parser.parse_args();os.umask(0o077)
    for key in ('HTTP_PROXY','HTTPS_PROXY','http_proxy','https_proxy','ALL_PROXY','all_proxy','NO_PROXY','no_proxy'):
        os.environ.pop(key,None)  # Owned readback child only; never global settings.
    import fcntl
    fd=os.open(folder(C)/'transport.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'a+')as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);allocation(C)
        if args.command=='status':
            m=W._manifest(C);out={key:m.get(key)for key in ('status','parts','projectPath','runId')}
        elif args.command=='begin-upload':out=begin_upload(C,args.part)
        elif args.command=='record-upload':out=record_response(C,args.part,W.helper(C).read_payload())
        elif args.command=='verify':out=W.verify_part(C,args.part,W.helper(C).read_payload())
        else:out=W.restore_test(C)
        print(json.dumps(out))


if __name__=='__main__':
    try:main()
    except Exception as error:
        print(json.dumps({'status':'HELD','errorType':type(error).__name__,'originalWorkerReset':False}));sys.exit(1)
