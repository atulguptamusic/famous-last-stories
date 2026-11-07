"""One explicit transport correction; never retry the known successful upload.

The original helper, request, old worker result and log remain immutable. This
separate allocation reconciles one actual successful response and permits only
the two genuinely unattempted remaining uploads, through the existing worker.
"""
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
import argparse
import copy
import hashlib
import json
import os
import re
import sys

import private_working_history as W

KIND='owner_private_working_history_transport_repair_v1'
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


def folder(C):return C.ROOT/'state/private-working-history-transport-repair'/W.RUN_ID
def request_path(C):return folder(C)/'request.json'
def sha_value(value):return hashlib.sha256(W.canonical(value)).hexdigest()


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
    """Read-only intake while root retains both real canonical handoff locks."""
    with W.idle_guards(C,archive_lock_held=True,producer_lock_held=True):
        return _prepare_request(C,evidence_dir=evidence_dir)


def _prepare_request(C,*,evidence_dir=None):
    code=code_bindings(C);old=W.paths(C)[0];req,old_sha=W.request(C)
    W.require(old_sha==OLD_REQUEST_SHA,'Exact original working request is required')
    W._unchanged(C,req);m=W._manifest(C)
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
        'codeBindings':code,'knownPartOneId':KNOWN_ID,'newUploadPartIndices':[2,3]}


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
    old_req,_=W.request(C);W._unchanged(C,old_req)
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
    allocation(C)
    W.require(index in (2,3),'Part one was already successfully uploaded and can never be retried')
    W.require(not (folder(C)/('part-'+str(index)+'-response-normalization.json')).exists(),
        'Actual part response already preserved; never repeat upload')
    return W.begin_upload(C,index)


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
        proof=W.apply_offload(C,archive_lock_held=True,producer_lock_held=True)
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
