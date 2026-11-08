"""Adapt the proven single-upload publisher; never platform-schedule or blindly retry."""
from pathlib import Path
from datetime import datetime,timezone,timedelta
import hashlib,importlib,importlib.util,inspect,json,re,shutil,subprocess,sys,os,signal,math,time
import requests
import numpy as np
from PIL import Image

_timing_spec=importlib.util.spec_from_file_location('fls_publisher_timing_authorization',Path(__file__).with_name('timing_authorization.py'))
TIMING_AUTHORIZATION=importlib.util.module_from_spec(_timing_spec)
_timing_spec.loader.exec_module(TIMING_AUTHORIZATION)
_review_activation_spec=importlib.util.spec_from_file_location('fls_publisher_review_policy_activation',Path(__file__).with_name('review_policy_activation.py'))
REVIEW_ACTIVATION=importlib.util.module_from_spec(_review_activation_spec)
_review_activation_spec.loader.exec_module(REVIEW_ACTIVATION)
REVIEW_INSTRUCTION=REVIEW_ACTIVATION.INSTRUCTION
ROOT=Path(__file__).resolve().parents[1];WORK=ROOT.parent
def direct_route_module():
 """Load protected future normal routing with immutable legacy delegation."""
 path=Path(__file__).with_name('normal_route_policy.py')
 spec=importlib.util.spec_from_file_location('fls_owner_normal_route',path)
 helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
 return helper
def route_binding_key(binding):
 return binding.get('bindingKey','oneRunDirectRoute')
def route_helper_path(binding):
 return Path(__file__).with_name('normal_route_policy.py' if route_binding_key(binding)=='normalRoutePolicy' else 'one_run_direct_route.py')
TEMPLATE=WORK/'remotion-beatles-animal-rule-20261003'
# YouTube's processing helper alone can poll for 15 minutes. Reserve a bounded
# 25-minute action budget for upload, those polls and final availability checks;
# the previous 10-minute wrapper could kill a healthy in-progress upload.
ACTION_TIMEOUT_SECONDS={'youtube':25*60,'finish_youtube':25*60}
DEFAULT_ACTION_TIMEOUT_SECONDS=10*60
FACEBOOK_INVENTORY_REPAIR_VERSION='complete_ids_then_metadata_100_v2'
PUBLISHER_SCRIPT_NAMES=('publish.py','publish-job.py','us-route.py','reconcile_before_publish.py','verify-metadata.py','verify-covers.py')
RUNTIME_HELPERS=('remotion-queen-we-will-rock-you-audience-20260906/scripts/publish.py',
                 'remotion-elvis-way-down/scripts/upload_youtube_once.py',
                 'remotion-queen-freddie-hologram-20260825/scripts/reconcile_before_publish.py',
                 'youtube-uploader/upload.py','facebook-uploader/upload_reels.py','upload-network/us_proxy.py')
RUNTIME_IMPORTS=('numpy','PIL.Image','requests','httplib2','googleapiclient.discovery',
                 'googleapiclient.http','google.oauth2.credentials','google.auth.transport.requests')
def read(p):return json.loads(Path(p).read_text())
def write(p,d):Path(p).write_text(json.dumps(d,indent=2,ensure_ascii=False)+'\n')
def sha(p):
 with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def _owner_local_day_prepare(run):
 if not run.get('ownerLocalDayReleasePlan'):return None
 import types
 path=ROOT/'scripts/owner_local_day_release_v1.py'
 spec=importlib.util.spec_from_file_location('fls_publisher_owner_local_day',path)
 helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
 control=types.SimpleNamespace(ROOT=ROOT,NOW=lambda:datetime.now(timezone.utc),
   _owned_request_bytes=TIMING_AUTHORIZATION._owned_bytes,
   publications=lambda:read(ROOT/'state/publications.json'),
   runs=lambda:[read(p)for p in sorted((ROOT/'runs').glob('*/run.json'))])
 return helper.validate_reserved(control,read(ROOT/'config/settings.json'),run)
def asset_path(project,value,label):
 """Use the same project-relative artifact contract as the release validator."""
 assert isinstance(value,str) and value.strip(),label+' path is missing or invalid'
 root=Path(project).resolve();path=(root/Path(value)).resolve()
 assert path.is_relative_to(root),label+' escapes the reviewed project: '+value
 assert path.is_file(),label+' is missing or is not a regular file: '+value
 return path
def _route_migrated_authorization(recorded_sha,standing_sha):
 """7 Nov 2026 US-proxy migration: the only change to authorization.json is the exit IP.
 Self-contained: its source is also embedded in the generated publish.py."""
 import hashlib as _h,importlib.util as _u
 from pathlib import Path as _P
 root=_P('/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot')
 try:
  raw=(root/'config/authorization.json').read_bytes()
  if _h.sha256(raw).hexdigest()!=standing_sha:return False
  spec=_u.spec_from_file_location('fls_publisher_route_migration',root/'scripts/route_migration.py')
  mod=_u.module_from_spec(spec);spec.loader.exec_module(mod)
  return mod.accepts('authorization',recorded_sha,raw,root)
 except Exception:return False
def attempt_authorization(approval,approval_sha):
 """Describe the sealed authorization without inventing preview approval."""
 instruction=approval.get('instruction')
 common={'schemaVersion':1,'runId':approval['runId'],'videoSha256':approval['approvedSha256'],
         'authorizationSha256':approval_sha,'standingAuthorizationSha256':approval['standingAuthorizationSha256'],
         'userInstruction':approval['originalInstruction']}
 if approval.get('oneRunDirectRoute'):
  common.update(oneRunDirectRoute=approval['oneRunDirectRoute'],routeMode='direct',ownerRouteInstruction='try one')
 if approval.get('normalRoutePolicy'):
  assert not approval.get('oneRunDirectRoute'),'Conflicting normal-route approvals'
  common.update(normalRoutePolicy=approval['normalRoutePolicy'],routeMode='direct',ownerRouteInstruction=approval['ownerRouteInstruction'])
 if approval.get('independentReviewActivation'):
  activation=approval['independentReviewActivation']
  assert activation.get('mode')=='independent' and (activation.get('authorizationSha256')==approval['standingAuthorizationSha256'] or _route_migrated_authorization(activation.get('authorizationSha256'),approval['standingAuthorizationSha256'])) and not approval.get('releaseReviewPolicy') and not approval.get('ownerApproval'),'Conflicting independent review activation provenance'
  common.update(independentReviewActivation=activation,ownerReviewInstruction=REVIEW_INSTRUCTION)
 if instruction=='autonomous_post':
  assert not approval.get('ownerApproval') and not approval.get('immediateRequest'),'Conflicting autonomous authorization'
  if approval.get('releaseReviewPolicy'):
   policy=approval['releaseReviewPolicy']
   assert not approval.get('independentReviewStatus') and approval.get('independentReviewPerformed')is not True and approval.get('qualityExceptionUsed')is not True,'Conflicting independent review or quality exception claim'
   assert policy.get('mode')=='producer_objective' and policy.get('independentReviewPerformed')is False and policy.get('producerVisualInspectionRequired')is True and policy.get('authorizationSha256')==approval['standingAuthorizationSha256'] and policy.get('runPolicyPath') and len(policy.get('runPolicySha256',''))==64,'Invalid producer objective release provenance'
   return dict(common,mode='standing_producer_objective',summary='Owner-authorized producer QA and objective release checks; no independent model review',releaseReviewPolicy=policy,independentReviewPerformed=False)
  return dict(common,mode='standing_autonomous',summary='Standing owner authorization for autonomous publication')
 if instruction=='owner_timing_post':
  if approval.get('releaseReviewPolicy'):
   policy=approval['releaseReviewPolicy']
   assert approval.get('independentReviewPerformed')is not True and approval.get('qualityExceptionUsed')is False and policy.get('runPolicyPath') and isinstance(policy.get('runPolicySha256'),str) and len(policy['runPolicySha256'])==64,'Conflicting independent timing review claim or missing run policy'
   assert approval.get('immediateRequest') and approval.get('immediateRequestSha256') and not approval.get('ownerApproval') and not approval.get('independentReviewStatus') and policy.get('mode')=='producer_objective' and policy.get('independentReviewPerformed')is False and policy.get('producerVisualInspectionRequired')is True and policy.get('authorizationSha256')==approval['standingAuthorizationSha256'],'Invalid producer objective timing provenance'
   return dict(common,mode='explicit_owner_timing_producer_objective',summary='Explicit owner timing request after producer QA and objective release checks',requestPath=approval['immediateRequest'],requestSha256=approval['immediateRequestSha256'],releaseReviewPolicy=policy,independentReviewPerformed=False)
  assert approval.get('immediateRequest') and approval.get('immediateRequestSha256') and approval.get('independentReviewStatus')=='PASS' and approval.get('qualityExceptionUsed')is False and not approval.get('ownerApproval'),'Invalid owner timing provenance'
  return dict(common,mode='explicit_owner_timing',summary='Explicit owner timing request for an independently reviewed reel',
              requestPath=approval['immediateRequest'],requestSha256=approval['immediateRequestSha256'],
              independentReviewStatus='PASS',qualityExceptionUsed=False)
 if instruction=='owner_review_bypass_post':
  assert approval.get('ownerApproval') and approval.get('ownerApprovalSha256') and approval.get('runId')=='20261011T085734Z' and approval.get('approvedSha256')=='63fb04453a3f7ca3c074d3cef94a3bd0a85d89567c5094234afe1585646efc4e' and approval.get('originalInstruction')=='Fuck the review post it' and approval.get('exceptionCode')=='OWNER_REQUESTED_REVIEW_BYPASS' and approval.get('independentReviewStatus')=='CANCELLED_BY_OWNER' and approval.get('historicalBlockedReviewStatus')=='BLOCKED' and approval.get('independentApprovalClaimed') is False and approval.get('perceptualListeningClaimed') is False and not approval.get('immediateRequest'),'Invalid exact owner cancelled-review provenance'
  return dict(common,mode='explicit_owner_review_bypass',summary='Owner explicitly cancelled review and requested this exact cut with the review concern accepted',approvalPath=approval['ownerApproval'],approvalSha256=approval['ownerApprovalSha256'],exceptionCode=approval['exceptionCode'],independentReviewStatus='CANCELLED_BY_OWNER',historicalBlockedReviewStatus='BLOCKED',independentApprovalClaimed=False,perceptualListeningClaimed=False)
 if instruction=='owner_approved_post':
  assert approval.get('ownerApproval') and approval.get('ownerApprovalSha256') and approval.get('independentReviewStatus')=='BLOCKED' and approval.get('perceptualListeningClaimed')is False and not approval.get('immediateRequest'),'Invalid owner quality-exception provenance'
  return dict(common,mode='explicit_owner_quality_exception',summary='Explicit owner publication request with a recorded quality exception',
              approvalPath=approval['ownerApproval'],approvalSha256=approval['ownerApprovalSha256'],
              independentReviewStatus='BLOCKED',perceptualListeningClaimed=False)
 raise AssertionError('Unsupported publication authorization provenance')
def facebook_copyright_state(status):
 """Missing API evidence is unknown, never a completed clean check."""
 check=status.get('copyright_check_status') if isinstance(status,dict) else None
 check=check if isinstance(check,dict) else {}
 phase=check.get('status') if isinstance(check.get('status'),str) else 'unknown'
 matches=check.get('matches_found') if type(check.get('matches_found'))is bool else None
 result='MATCHES_REPORTED' if matches is True else 'NO_MATCHES_REPORTED' if phase=='complete' and matches is False else 'UNKNOWN'
 return {'status':phase,'matchesFound':matches,'result':result}
def facebook_inspect_after_visibility(helper,original_inspect,client,video_id,*args,**kwargs):
 """Retry only the transient GET visibility error for this existing object."""
 for attempt in range(8):
  try:return original_inspect(client,video_id,*args,**kwargs)
  except helper.UploadError as error:
   prefix='Meta returned HTTP 400: ';message=str(error)
   try:detail=json.loads(message[len(prefix):])if message.startswith(prefix)else None
   except (ValueError,TypeError):detail=None
   transient=(isinstance(detail,dict) and type(detail.get('code'))is int and detail['code']==100 and type(detail.get('error_subcode'))is int and detail['error_subcode']==33 and detail.get('type')=='GraphMethodException' and isinstance(detail.get('message'),str) and "Object with ID '"+str(video_id)+"'"in detail['message'])
   if not transient or attempt==7:raise
   time.sleep(5)
def pre_reservation_runtime(project):
 """Read-only local checks; never opens credentials or starts an API helper."""
 project=Path(project).resolve()
 try:
  assert project.is_relative_to(WORK.resolve()) and project.is_dir(),'Project is outside the canonical workspace or missing'
  delivery=read(project/'delivery.json');draft=read(project/'output/post-draft.json')
  read(project/'qa/cover-selection.json')
  video=asset_path(project,delivery.get('video'),'Video');asset_path(project,delivery.get('cover'),'Cover')
  scripts=project/'scripts';assert scripts.is_dir() and not scripts.is_symlink(),'Project scripts directory is missing or unsafe'
  for directory in (project,scripts):assert os.access(directory,os.W_OK),'Publication directory is not writable'
  publish=project/'publish'
  assert not publish.is_symlink() and (not publish.exists() or publish.is_dir() and publish.stat().st_uid==os.getuid()),'Unsafe publication directory'
  if publish.exists():
   assert os.access(publish,os.W_OK),'Publication directory is not writable'
   assert not list(publish.glob('*-upload-attempt.json')) and not list(publish.glob('*-upload-receipt.json')),'Existing upload requires reconciliation'
  generated=_publisher_scripts(project,delivery,draft,video,read(project/'research/autopilot-topic.json'),'0'*64)
  for name,source in generated.items():compile(source,str(scripts/name),'exec')
  helpers=[WORK/relative for relative in RUNTIME_HELPERS]
  for path in helpers:
   assert path.is_file(),'Publisher runtime helper is missing: '+str(path)
   compile(path.read_text(),str(path),'exec')
  for binary in ('ffprobe','ffmpeg'):assert shutil.which(binary),'Publisher runtime executable is missing: '+binary
  previous=sys.dont_write_bytecode;sys.dont_write_bytecode=True
  try:
   for name in RUNTIME_IMPORTS:importlib.import_module(name)
  finally:sys.dont_write_bytecode=previous
 except Exception as error:
  # Do not include dependency exception text, which can contain environment or
  # transport details. Local assertion messages contain only fixed paths.
  detail=str(error) if isinstance(error,AssertionError) else type(error).__name__
  raise RuntimeError('Publisher runtime preflight failed: '+detail[:500]) from None
 return {'status':'PASS','projectPath':str(project),'checkedAt':datetime.now(timezone.utc).isoformat(),
         'checks':{'compiledScripts':len(generated)+len(helpers),'importModules':list(RUNTIME_IMPORTS),
                   'binaries':['ffprobe','ffmpeg'],'publicationDirectoryAbsentOrSafe':True}}
def prepare(project,run):
 project=Path(project).resolve()
 day_timing=_owner_local_day_prepare(run)
 d=read(project/'delivery.json');draft=read(project/'output/post-draft.json')
 video=asset_path(project,d.get('video'),'Video');cover=asset_path(project,d.get('cover'),'Cover')
 owner=run.get('ownerPublication')
 gate_path=project/'qa/owner-release-gate.json' if owner else project/'qa/autopilot-gate.json'
 gate=read(gate_path)
 assert gate['status']=='READY_TO_PUBLISH','Release gate is not ready to publish'
 assert gate['videoSha256']==sha(video)==d['sha256'],'Release gate, delivery and video hashes differ'
 a=read(ROOT/'config/authorization.json');assert gate['authorizationSha256']==sha(ROOT/'config/authorization.json'),'Standing authorization changed after review'
 independent_activation=REVIEW_ACTIVATION.validate_run(ROOT,read(ROOT/'config/settings.json'),run,datetime.now(timezone.utc)) if run.get('independentReviewActivation') else None
 if independent_activation:
  review_path=project/'qa/production-review.json';review=read(review_path)
  reviewer=review.get('reviewer',{});expected=run['id']+'-independent-review';review_id=reviewer.get('runId','')
  assert review.get('status')=='PASS' and review.get('videoSha256')==d['sha256'] and reviewer.get('role')=='independent_codex_reviewer' and isinstance(review_id,str) and (review_id==expected or review_id.startswith(expected+'-')),'Independent activation requires actual current reviewer PASS'
  assert gate['evidenceSha256'].get(str(review_path))==sha(review_path),'Independent review changed after release gate'
 release_policy=None
 if run.get('releaseReviewPolicy'):
  binding=run['releaseReviewPolicy'];path=ROOT/'runs'/run['id']/'release-policy.json';policy=gate.get('reviewPolicy',{})
  settings=read(ROOT/'config/settings.json')
  assert settings.get('releaseReviewMode')=='producer_objective' and settings.get('independentReviewEnabled')is False and settings.get('targetDailyReels')==a.get('targetDailyReels')==a.get('maximumDailyReels')==6,'Live producer review mode or daily ceiling changed'
  checks=run.get('releaseChecks',{})
  assert checks.get('mode')=='producer_objective' and checks.get('status')=='READY_TO_PUBLISH' and checks.get('independentReviewPerformed')is False and checks.get('gateSha256')==sha(gate_path),'Coordinator release gate changed after readiness'
  assert path==path.resolve() and not path.is_symlink() and path.is_file() and path.stat().st_uid==os.getuid() and path.stat().st_mode&0o777==0o600,'Release policy must be a protected owned file'
  record=read(path)
  assert binding=={'mode':'producer_objective','path':str(path),'sha256':sha(path)} and record.get('runId')==run['id'] and record.get('policy')==a.get('reviewPolicy') and record.get('authorizationSha256')==sha(ROOT/'config/authorization.json'),'Run review policy changed'
  assert policy.get('mode')=='producer_objective' and policy.get('independentReviewPerformed')is False and policy.get('producerVisualInspectionRequired')is True and policy.get('runPolicyPath')==str(path) and policy.get('runPolicySha256')==sha(path) and gate['evidenceSha256'].get(str(path))==sha(path),'Gate does not seal the run review policy'
  assert a['reviewPolicy'].get('independentReviewEnabled')is False and a['reviewPolicy'].get('exactUserInstruction')=='bro remove these long independent review we have to post 5-6 daily' and a['reviewPolicy'].get('authorizedBy')==a.get('authorizedBy'),'Owner review policy is absent'
  assert datetime.fromisoformat(run['createdAt'].replace('Z','+00:00'))>=datetime.fromisoformat(a['reviewPolicy']['effectiveAt'].replace('Z','+00:00')),'Historical cut cannot inherit new policy'
  release_policy=policy
 else:assert gate.get('reviewPolicy',{}).get('mode','independent')=='independent','Unbound producer review gate'
 owner_record=None
 if owner:
  approval_path=ROOT/'state/owner-publication-approvals'/f"{run['id']}.json"
  assert owner['gatePath']==str(gate_path) and owner['gateSha256']==sha(gate_path),'Owner release gate changed'
  assert owner['approvalPath']==str(approval_path) and owner['approvalSha256']==sha(approval_path),'Owner approval changed'
  bound=gate['ownerApproval']
  assert bound['path']==str(approval_path) and bound['sha256']==owner['approvalSha256'] and bound['runId']==run['id']
  bypass=bound.get('exceptionCode')=='OWNER_REQUESTED_REVIEW_BYPASS'
  if bypass:
   assert run['id']=='20261011T085734Z' and d['sha256']=='63fb04453a3f7ca3c074d3cef94a3bd0a85d89567c5094234afe1585646efc4e' and bound['independentReviewStatus']=='CANCELLED_BY_OWNER' and bound['historicalBlockedReviewStatus']=='BLOCKED' and bound['independentApprovalClaimed'] is False and run['ownerExportAdoption']['priorVideoSha256']=='d9223f1bfa51dc2c4d55cd327fdf9eddd6656e08abee88917a3e4d2e6ba997bb','Exact owner cut adoption differs'
  else:assert bound['independentReviewStatus']=='BLOCKED'
  assert bound['perceptualListeningClaimed']is False
  assert gate['evidenceSha256'].get(str(approval_path))==owner['approvalSha256'],'Owner evidence is not sealed'
  owner_record=read(approval_path)
  assert owner_record['videoSha256']==d['sha256'] and owner_record['postDraftSha256']==sha(project/'output/post-draft.json')
  assert owner_record['independentReviewSha256']==sha(project/'qa/production-review.json')
  assert read(project/'qa/production-review.json')['status']=='BLOCKED','Owner exception must preserve the blocked review'
  assert owner_record['authorized']is True and owner_record['publishNow']is True
 p=project/'publish'
 assert not p.is_symlink() and (not p.exists() or p.is_dir() and p.stat().st_uid==os.getuid()),'Unsafe publication directory'
 p.mkdir(exist_ok=True)
 assert not list(p.glob('*-upload-attempt.json')) and not list(p.glob('*-upload-receipt.json')),'Existing attempt must be reconciled; no duplicate upload'
 yt=dict(title=draft['youtubeTitle'],description=draft['youtubeDescription'],tags=draft.get('tags',[]),video=os.path.relpath(video,p),thumbnail=os.path.relpath(cover,p),category_id='10',default_language='en',privacy_status='private',notify_subscribers=True,made_for_kids=False,contains_synthetic_media=False)
 write(p/'youtube-upload.json',yt)
 write(p/'facebook-upload.json',dict(video=yt['video'],thumbnail=yt['thumbnail'],facebook_thumbnail=yt['thumbnail'],title=draft['title'],description_file='facebook-description.txt'))
 (p/'facebook-description.txt').write_text(draft['facebookDescription']+'\n')
 write(p/'facebook-batch.json',dict(page_id=a['facebookPageId'],reels=['facebook-upload.json']))
 shutil.copy2(project/'qa/cover-selection.json',p/'cover-selection.json')
 files=['youtube-upload.json','facebook-upload.json','facebook-batch.json','facebook-description.txt']
 approval=dict(instruction='autonomous_post',originalInstruction=a['userInstruction'],authorizedAt=datetime.now(timezone.utc).isoformat(),standingAuthorization=str(ROOT/'config/authorization.json'),standingAuthorizationSha256=sha(ROOT/'config/authorization.json'),approvedComposition=d['compositionId'],approvedSha256=d['sha256'],approvedCoverSha256=sha(cover),platforms=['youtube','facebook'],publishNow=True,maximumNewUploadsPerPlatform=1,modifyExistingUploads=False,requiredUploadCountry='US',directFallbackAllowed=False,youtubeChannelId=a['youtubeChannelId'],facebookPageId=a['facebookPageId'],approvedMetadata={f:sha(p/f)for f in files},runId=run['id'])
 if release_policy:approval['releaseReviewPolicy']=release_policy
 if independent_activation:approval['independentReviewActivation']=independent_activation
 evidence=dict(gate['evidenceSha256'])
 if day_timing:
  approval['ownerLocalDayReleasePlan']=day_timing['binding']
  evidence.update(day_timing['evidenceSha256'])
 if independent_activation:
  # A fresh normal validator may omit activation extras. Revalidate and seal
  # the original run profile again without rewriting the completed review.
  evidence.update(REVIEW_ACTIVATION.evidence(independent_activation));evidence[str(gate_path)]=sha(gate_path)
 if release_policy:evidence[str(gate_path)]=sha(gate_path)
 if owner_record:
  approval.update(instruction='owner_approved_post',originalInstruction=owner_record['userInstruction'],standingUserInstruction=a['userInstruction'],ownerApproval=str(approval_path),ownerApprovalSha256=owner['approvalSha256'],independentReviewStatus='BLOCKED',perceptualListeningClaimed=False)
  if owner_record.get('acceptedExceptionCode')=='OWNER_REQUESTED_REVIEW_BYPASS':
   approval.update(instruction='owner_review_bypass_post',exceptionCode='OWNER_REQUESTED_REVIEW_BYPASS',independentReviewStatus='CANCELLED_BY_OWNER',historicalBlockedReviewStatus='BLOCKED',independentApprovalClaimed=False,acceptedReviewContext=owner_record['acceptedReviewContext'])
  evidence[str(gate_path)]=sha(gate_path)
 timing=run.get('immediatePublicationRequest')
 if timing:
  request_path=ROOT/'state/immediate-publication-requests'/f"{run['id']}.json"
  assert timing['path']==str(request_path) and request_path.resolve()==request_path and request_path.is_file() and not request_path.is_symlink() and request_path.stat().st_uid==os.getuid() and request_path.stat().st_mode&0o777==0o600,'Immediate request is not a protected registered file'
  assert sha(request_path)==timing['sha256'],'Immediate timing request changed after reservation'
  request=read(request_path)
  assert request['runId']==run['id'] and request['projectPath']==str(project) and request['userInstruction']==timing['userInstruction'] and request['authorized']is True and request['publishNow']is True,'Immediate timing approval identifies another release'
  production_timing=TIMING_AUTHORIZATION.validate(ROOT,run,request,datetime.now(timezone.utc))
  if production_timing:
   assert all(timing.get(key)==value for key,value in production_timing.items()),'Production timing provenance changed after reservation'
   approval['productionRequest']=production_timing['productionRequest']
   evidence.update(production_timing['evidenceSha256'])
  spacing_override=request.get('overrideMinimumGapForThisRun',False)
  assert type(spacing_override)is bool and type(timing.get('overrideMinimumGapForThisRun',False))is bool and timing.get('overrideMinimumGapForThisRun',False)==spacing_override,'Immediate spacing approval changed after reservation'
  spacing_audit=run.get('immediateSpacingOverride')
  if spacing_audit:
   assert spacing_override and spacing_audit.get('requestSha256')==timing['sha256'] and spacing_audit.get('userInstruction')==request['userInstruction'] and request['userInstruction'] in {'post now','Post one now'},'Unapproved spacing override'
  assert request['videoSha256']==d['sha256'] and request['coverSha256']==sha(cover) and request['deliverySha256']==sha(project/'delivery.json') and request['postDraftSha256']==sha(project/'output/post-draft.json'),'Immediate approved artifacts changed'
  if release_policy:
   assert request.get('releaseGateSha256')==sha(gate_path) and request.get('runReleasePolicySha256')==release_policy['runPolicySha256'] and timing.get('releaseReviewMode')=='producer_objective','Immediate producer policy or gate changed'
  else:
   assert request['independentReviewSha256']==sha(project/'qa/production-review.json') and read(project/'qa/production-review.json')['status']=='PASS','Immediate timing approval never waives independent review'
   approval['independentReviewStatus']='PASS'
  approval.update(instruction='owner_timing_post',originalInstruction=request['userInstruction'],standingUserInstruction=a['userInstruction'],immediateRequest=str(request_path),immediateRequestSha256=timing['sha256'],qualityExceptionUsed=False,overrideMinimumGapForThisRun=spacing_override)
  if spacing_audit:approval['spacingOverride']=spacing_audit
  evidence[str(request_path)]=timing['sha256']
  if request.get('intentPath') is not None:
   intent_path=ROOT/'state/asap-release-intents'/f"{run['id']}.json"
   assert request['userInstruction']=='Post one now' and request['intentPath']==str(intent_path) and intent_path==intent_path.resolve() and intent_path.is_file() and not intent_path.is_symlink() and intent_path.stat().st_uid==os.getuid() and intent_path.stat().st_nlink==1 and intent_path.stat().st_mode&0o777==0o600,'ASAP intent is not a protected exact-run file'
   assert sha(intent_path)==request.get('intentSha256'),'ASAP owner intent changed after timing registration'
   evidence[str(intent_path)]=request['intentSha256']
 direct=direct_route_module().exception_for(project)
 if direct:
  approval[route_binding_key(direct)]={key:direct[key] for key in ('path','sha256')}
  if route_binding_key(direct)=='normalRoutePolicy':approval['ownerRouteInstruction']=direct['record']['exactUserInstruction']
  approval.update(requiredUploadCountry=direct['record']['expectedExitCountry'],requiredExitIp=direct['record']['expectedExitIp'],routeMode='direct',directFallbackAllowed=False)
  evidence[direct['path']]=direct['sha256']
  helper_path=route_helper_path(direct);evidence[str(helper_path)]=sha(helper_path)
  if route_binding_key(direct)=='normalRoutePolicy':
   legacy_path=Path(__file__).with_name('one_run_direct_route.py');evidence[str(legacy_path)]=sha(legacy_path)
 write(p/'authorization.json',approval)
 if direct:(p/'authorization.json').chmod(0o600)
 write(p/'gate-inputs.json',evidence)
 topic=read(project/'research/autopilot-topic.json')
 for file,source in _publisher_scripts(project,d,draft,video,topic,sha(p/'authorization.json')).items():
  (project/'scripts'/file).write_text(source)
 return p

def facebook_inventory_page(session,url,params,page_number):
 """Bounded retries of the same read-only cursor; never skip a failed page."""
 def detail(response):
  result='HTTP '+str(response.status_code)
  try:error=response.json().get('error',{})
  except (ValueError,AttributeError):error={}
  if isinstance(error,dict):
   for key in ('code','error_subcode'):
    if type(error.get(key)) is int:result+=' '+key+'='+str(error[key])
  return result
 last='unknown'
 limits=(100,10,5,1) if params.get('fields') in ('id','id,created_time') else (10,5,1)
 for limit in limits:
  query=dict(params,limit=str(limit))
  for attempt in range(1,4):
   try:response=session.get(url,params=query,timeout=60)
   except (requests.exceptions.Timeout,requests.exceptions.ConnectionError) as error:
    last='transport='+type(error).__name__
   except requests.exceptions.RequestException as error:
    raise RuntimeError('Facebook inventory read rejected on page '+str(page_number)+': transport='+type(error).__name__) from None
   else:
    last=detail(response)
    if response.status_code==200:
     try:data=response.json()
     except ValueError:raise RuntimeError('Facebook inventory returned invalid JSON on page '+str(page_number)) from None
     if not isinstance(data,dict) or 'error' in data or not isinstance(data.get('data'),list) or any(not isinstance(item,dict) or not item.get('id') for item in data['data']):
      raise RuntimeError('Facebook inventory returned incomplete rows on page '+str(page_number))
     if not isinstance(data.get('paging',{}),dict) or (data.get('paging',{}).get('next') is not None and (not isinstance(data['paging']['next'],str) or not data['paging']['next'].strip())):
      raise RuntimeError('Facebook inventory returned invalid pagination on page '+str(page_number))
     return data
    if response.status_code not in (500,502,503,504):
     raise RuntimeError('Facebook inventory read rejected on page '+str(page_number)+': '+last)
   if attempt<3:time.sleep(attempt)
 raise RuntimeError('Facebook inventory page '+str(page_number)+' failed after bounded read-only retries: '+last)

def facebook_metadata_batch(session,ids):
 """Read every enumerated ID; incomplete or error objects never count."""
 last='unknown'
 for attempt in range(1,4):
  try:response=session.get('https://graph.facebook.com/v24.0/',params={'ids':','.join(ids),'fields':'id,title,description'},timeout=60)
  except (requests.exceptions.Timeout,requests.exceptions.ConnectionError) as error:
   last='transport='+type(error).__name__
  except requests.exceptions.RequestException as error:
   raise RuntimeError('Facebook metadata read rejected: transport='+type(error).__name__) from None
  else:
   last='HTTP '+str(response.status_code)
   try:data=response.json()
   except ValueError:data=None
   if isinstance(data,dict) and isinstance(data.get('error'),dict) and type(data['error'].get('code')) is int:last+=' code='+str(data['error']['code'])
   if response.status_code==200:
    if not isinstance(data,dict) or set(data)!=set(ids) or any(not isinstance(data[item],dict) or data[item].get('id')!=item or 'error' in data[item] or any(key in data[item] and data[item][key] is not None and not isinstance(data[item][key],str) for key in ('title','description')) for item in ids):
     raise RuntimeError('Facebook metadata is incomplete for an enumerated ID batch')
    return data
   if response.status_code not in (500,502,503,504):raise RuntimeError('Facebook metadata read rejected: '+last)
  if attempt<3:time.sleep(attempt)
 if len(ids)>1:
  split=len(ids)//2
  return dict(facebook_metadata_batch(session,ids[:split]),**facebook_metadata_batch(session,ids[split:]))
 raise RuntimeError('Facebook metadata failed after bounded read-only retries: '+last)

def facebook_scan(title):
 """Enumerate the whole account, then resolve metadata without edge expansion."""
 from urllib.parse import urlsplit,parse_qsl
 title=json.loads((PROJECT/'publish/facebook-upload.json').read_text())['title']
 session=requests.Session()
 session.mount('https://',HTTPAdapter(max_retries=Retry(total=0,backoff_factor=0)))
 session.headers.update({'Authorization':'Bearer '+FACEBOOK_TOKEN.read_text(encoding='utf-8').strip()})
 profile=session.get('https://graph.facebook.com/v24.0/'+PAGE_ID,params={'fields':'id,name,username'},timeout=60)
 profile.raise_for_status();account=profile.json()
 if not isinstance(account,dict) or 'error' in account or account.get('id')!=PAGE_ID:raise RuntimeError('Facebook inventory account differs from the authorized page')
 from datetime import datetime,timezone
 edge='/v24.0/'+PAGE_ID+'/videos';url='https://graph.facebook.com'+edge
 ids=[];seen_ids=set();seen_times={};page_number=0;upper=int(time.time())+1;pages=[]
 captured_at=datetime.now(timezone.utc).isoformat()
 while True:
  page_number+=1
  if page_number>100:raise RuntimeError('Facebook complete time enumeration exceeded page bound')
  data=facebook_inventory_page(session,url,{'fields':'id,created_time','until':str(upper)},page_number)
  stamps=[];page_ids=set()
  for item in data['data']:
   identity=item['id']
   if not isinstance(identity,str) or not identity.isdecimal() or identity in page_ids:raise RuntimeError('Facebook inventory returned an invalid or repeated page ID')
   page_ids.add(identity)
   try:
    stamp=datetime.fromisoformat(item['created_time']);assert stamp.tzinfo
    timestamp=int(stamp.timestamp())
   except (ValueError,KeyError,TypeError,AssertionError):raise RuntimeError('Facebook inventory creation time is missing or invalid') from None
   if timestamp>upper:raise RuntimeError('Facebook time inventory ignored its upper boundary')
   if identity in seen_times and seen_times[identity]!=timestamp:raise RuntimeError('Facebook time inventory changed a video creation time')
   stamps.append(timestamp);seen_times[identity]=timestamp
   if identity not in seen_ids:ids.append(identity);seen_ids.add(identity)
  if stamps!=sorted(stamps,reverse=True):raise RuntimeError('Facebook time inventory is not in descending order')
  nxt=data.get('paging',{}).get('next')
  if nxt:
   parts=urlsplit(nxt)
   if parts.scheme!='https' or parts.netloc!='graph.facebook.com' or parts.path!=edge or parts.fragment:raise RuntimeError('Facebook inventory returned an unexpected pagination endpoint')
  pages.append({'page':page_number,'until':upper,'count':len(stamps),'hasNext':bool(nxt),'oldest':min(stamps)if stamps else None})
  if not nxt:break
  if not stamps:raise RuntimeError('Facebook time inventory returned an empty intermediate page')
  # Re-read the entire oldest second; never skip timestamp ties or a failed cursor.
  next_upper=min(stamps)+1
  if next_upper>=upper:raise RuntimeError('Facebook time inventory cannot prove progress across a timestamp boundary')
  upper=next_upper
 baseline_path=PROJECT/'research/facebook-inventory.json'
 # Producers have also saved the same complete baseline as inventory-facebook.json (8 Nov 2026).
 if not baseline_path.exists() and (PROJECT/'research/inventory-facebook.json').is_file():baseline_path=PROJECT/'research/inventory-facebook.json'
 if not baseline_path.exists():
  # No baseline saved by this producer: use the newest complete same-page baseline from
  # another project. The fresh live enumeration below must still cover every known ID.
  candidates=[]
  for other in PROJECT.parent.glob('remotion-auto-*/research/*.json'):
   if other.name not in ('facebook-inventory.json','inventory-facebook.json') or other.is_symlink():continue
   try:other_data=json.loads(other.read_text())
   except Exception:continue
   if other_data.get('complete') is True and str(other_data.get('pageId'))==str(PAGE_ID) and other_data.get('rows'):candidates.append((str(other_data.get('completedAt','')),str(other)))
  if candidates:baseline_path=Path(max(candidates)[1])
 baseline=json.loads(baseline_path.read_text())
 if not baseline.get('complete') or baseline.get('pageId')!=PAGE_ID:raise RuntimeError('Known inventory baseline is not complete for the authorized account')
 known={str(row['id'])for row in baseline['rows']}
 if not known.issubset(seen_ids):raise RuntimeError('Fresh time inventory does not cover every previously known video')
 (PROJECT/'publish/facebook-enumeration-proof.json').write_text(json.dumps({'capturedAt':captured_at,'completedAt':datetime.now(timezone.utc).isoformat(),'complete':True,'method':'live_overlapping_time_windows','terminalNoNext':True,'pageId':PAGE_ID,'pages':pages,'knownIds':len(known),'enumeratedIds':len(ids),'missingKnownIds':[],'oldMetadataUsed':False},indent=2))
 metadata={}
 for start in range(0,len(ids),50):metadata.update(facebook_metadata_batch(session,ids[start:start+50]))
 if set(metadata)!=seen_ids:raise RuntimeError('Facebook inventory metadata does not cover every enumerated ID')
 videos=[{'video_id':identity,'title':str(metadata[identity].get('title','')).strip(),'description':str(metadata[identity].get('description','')),'permalink_url':''} for identity in ids]
 (PROJECT/'publish/facebook-inventory.json').write_text(json.dumps(videos,indent=2))
 return {'page':account,'scanned':len(videos),'enumeratedIds':len(ids),'complete':True,'method':'complete_live_time_id_enumeration_and_metadata_by_id',
         'exact_title_matches':[item for item in videos if normalized(item['title'])==normalized(title)],
         'topic_matches':[item for item in videos if related(item['title']+'\n'+item.get('description',''))]}

def _publisher_scripts(project,d,draft,video,topic,authorization_sha):
 """Compile the future clone in memory before any preparation writes."""
 terms=topic['duplicateTerms'];artists=topic['artistTerms']
 assert len(terms)>=2 and all(isinstance(t,str) and len(t.strip())>=8 for t in terms),'At least two specific duplicate phrases required'
 assert artists and all(isinstance(t,str) and len(t)>=3 for t in artists)
 related='def related(title):\n    t=title.casefold()\n    return any(a in t for a in '+repr([a.casefold() for a in artists])+') and any(k in t for k in '+repr([t.casefold() for t in terms])+')\n'
 generic='''def check_assets():
    route=os.environ.get('HTTPS_PROXY')
    assert route and all(os.environ.get(k)==route for k in ['HTTP_PROXY','http_proxy','https_proxy'])
    assert os.environ.get('NO_PROXY')==os.environ.get('no_proxy')==''
    root=PROJECT.parent/'reel-autopilot'
    standing=p.read(root/'config/authorization.json');settings=p.read(root/'config/settings.json')
    assert settings['enabled'] and standing['authorized'] and standing['autonomousPublishing']
    assert standing['requiredUploadCountry']=='US' and not standing['directFallbackAllowed'] and not standing['facebookSchedulingAllowed']
    assert sha(p.PUBLISH/'authorization.json')==AUTHORIZATION_SHA256, 'Publication authorization changed'
    approval=p.read(p.PUBLISH/'authorization.json')
    assert sha(root/'config/authorization.json')==approval['standingAuthorizationSha256']
    if approval.get('releaseReviewPolicy'):
        assert settings.get('releaseReviewMode')=='producer_objective' and settings.get('independentReviewEnabled')is False and settings.get('targetDailyReels')==standing.get('targetDailyReels')==standing.get('maximumDailyReels')==6, 'Live producer review policy changed'
    config=p.yt.load_config(p.MANIFEST);digest=sha(config.video)
    assert digest==DIGEST==approval['approvedSha256'] and config.video==VIDEO
    assert config.title==TITLE and config.privacy_status=='private' and config.publish_at is None
    assert sha(config.thumbnail)==approval['approvedCoverSha256']
    assert approval['maximumNewUploadsPerPlatform']==1 and not approval['modifyExistingUploads']
    for file,h in approval['approvedMetadata'].items():assert sha(p.PUBLISH/file)==h
    for file,h in p.read(p.PUBLISH/'gate-inputs.json').items():assert sha(Path(file))==h, 'Reviewed evidence changed: '+file
    assert approval['youtubeChannelId']==p.CHANNEL and approval['facebookPageId']==p.PAGE
    return config,digest

'''
 direct=direct_route_module().exception_for(project)
 if direct:
  old="""    route=os.environ.get('HTTPS_PROXY')
    assert route and all(os.environ.get(k)==route for k in ['HTTP_PROXY','http_proxy','https_proxy'])
    assert os.environ.get('NO_PROXY')==os.environ.get('no_proxy')==''
"""
  replacement="""    import importlib.util
    route_helper=PROJECT.parent/'reel-autopilot/scripts/ROUTE_HELPER_FILENAME'
    route_spec=importlib.util.spec_from_file_location('fls_exact_direct_environment',route_helper)
    direct_route=importlib.util.module_from_spec(route_spec);route_spec.loader.exec_module(direct_route)
    direct_route.assert_environment(PROJECT)
"""
  assert generic.count(old)==1,'Direct exception cannot identify the unchanged proxy-environment gate'
  replacement=replacement.replace('ROUTE_HELPER_FILENAME',route_helper_path(direct).name)
  generic=generic.replace(old,replacement,1)
 result={}
 for file in PUBLISHER_SCRIPT_NAMES:
  s=(TEMPLATE/'scripts'/file).read_text()
  if file=='us-route.py' and direct:
   helper_path=route_helper_path(direct)
   s='from pathlib import Path\nimport importlib.util,sys\np=Path('+repr(str(helper_path))+')\ns=importlib.util.spec_from_file_location("fls_exact_direct_launcher",p)\nm=importlib.util.module_from_spec(s);s.loader.exec_module(m)\nif __name__=="__main__":raise SystemExit(m.main(["--project",'+repr(str(project))+',*sys.argv[1:]]))\n'
  s=s.replace('BeatlesAnimalRule',d['compositionId']).replace('The Beatles animal-sounds rule',d['title']).replace('209eaf509d954f185b4135017f7269d04b3c259db5342b5c83c5357f86ab81cb',d['sha256']).replace('28.2',str(d['durationSeconds']))
  s=re.sub(r'^TITLE = .*$',lambda m:'TITLE = '+repr(draft['youtubeTitle']),s,flags=re.M)
  s=re.sub(r'^VIDEO = .*$',lambda m:'VIDEO = Path('+repr(str(video))+')',s,flags=re.M)
  s=re.sub(r'def related\(title\):\n.*?(?=\n\ndef )',lambda m:related,s,flags=re.S)
  if file=='reconcile_before_publish.py':
   marker='def facebook_scan(title: str) -> dict[str, Any]:'
   assert marker in s,'Inventory scanner template changed'
   s=s.replace('import requests\n','import requests\nimport time\n',1)
   start=s.index(marker);end=s.index('\n\ndef main()',start)
   s=s[:start]+'\n\n'.join(inspect.getsource(helper) for helper in (facebook_inventory_page,facebook_metadata_batch,facebook_scan))+s[end:]
  if file=='publish.py':
   start=s.index('def check_assets():');end=s.index('base_facebook_client = ',start)
   provenance=inspect.getsource(_route_migrated_authorization)+'\n'+inspect.getsource(attempt_authorization)+'\n'+inspect.getsource(facebook_copyright_state)+'\n'+inspect.getsource(facebook_inspect_after_visibility)+'''
def start_attempt(platform,digest):
    _,checked_digest=check_assets()
    assert digest==checked_digest
    approval=p.read(p.PUBLISH/'authorization.json')
    provenance=attempt_authorization(approval,AUTHORIZATION_SHA256)
    data=dict(state='starting',sha256=digest,started_at=p.now(),authorization=provenance['summary'],authorizationProvenance=provenance)
    with (p.PUBLISH/f'{platform}-upload-attempt.json').open('x') as file:json.dump(data,file,indent=2)
    return data

p.start_attempt=start_attempt

'''
   s=s[:start]+'AUTHORIZATION_SHA256 = '+repr(authorization_sha)+'\nREVIEW_INSTRUCTION = '+repr(REVIEW_INSTRUCTION)+'\n\n'+generic+provenance+s[end:]
   visibility_call='        result = original_inspect(client, video_id, *args, **kwargs)'
   assert s.count(visibility_call)==1,'Facebook GET inspection template changed'
   s=s.replace(visibility_call,'        result = facebook_inspect_after_visibility(helper, original_inspect, client, video_id, *args, **kwargs)',1)
   # A newly inserted private video may exist before YouTube can accept its
   # thumbnail. Wait for the existing ID to finish processing, then confirm
   # its owner and exact processed identity before this first metadata write.
   old_youtube_processing='''    if not receipt['thumbnail_uploaded']:
        p.yt.upload_thumbnail(s,video_id,config.thumbnail)
        receipt['thumbnail_uploaded']=True;p.save('youtube-upload-receipt.json',receipt)
    helper=p.module('ed_tour_fallout_yt_processing','remotion-elvis-way-down/scripts/upload_youtube_once.py')
    helper.wait_until_processed(s,video_id)
    current=yt_inspect(s,video_id)
'''
   processed_youtube_thumbnail='''    helper=p.module('ed_tour_fallout_yt_processing','remotion-elvis-way-down/scripts/upload_youtube_once.py')
    helper.wait_until_processed(s,video_id)
    current=yt_inspect(s,video_id)
    assert current.get('id')==video_id and current.get('status',{}).get('uploadStatus')=='processed' and current.get('processingDetails',{}).get('processingStatus')=='succeeded', 'YouTube has not confirmed this owned video is processed; keep the existing upload unchanged'
    if not receipt['thumbnail_uploaded']:
        p.yt.upload_thumbnail(s,video_id,config.thumbnail)
        receipt['thumbnail_uploaded']=True;p.save('youtube-upload-receipt.json',receipt)
'''
   assert s.count(old_youtube_processing)==1,'YouTube thumbnail/processing template changed'
   s=s.replace(old_youtube_processing,processed_youtube_thumbnail,1)
   # Only these read-only requests may retry transport failures. Never add an
   # execute retry to an insert, visibility update or thumbnail mutation.
   youtube_reads=(
    "items=s.videos().list(part='snippet,status,processingDetails,contentDetails',id=video_id).execute().get('items',[])",
    "def membership():return s.playlistItems().list(part='contentDetails',playlistId=p.PLAYLIST,videoId=video_id,maxResults=50).execute().get('items',[])")
   for read_request in youtube_reads:
    assert s.count(read_request)==1,'YouTube read-only inspection template changed'
    s=s.replace(read_request,read_request.replace('.execute()', '.execute(num_retries=2)'),1)
   old_finish_retry='''    for i in range(8):
        try:
            inspection=helper.inspect_until_ready(client,receipt['video_id'])
            break
        except helper.UploadError as error:
            if '"error_subcode": 33' not in str(error) or i==7:raise
            time.sleep(5)
'''
   assert s.count(old_finish_retry)==1,'Facebook existing-object retry template changed'
   s=s.replace(old_finish_retry,"    inspection=helper.inspect_until_ready(client,receipt['video_id'])\n",1)
   marker="    result['both_processed_and_public_setting'] = result['both_published']"
   assert marker in s,'Publisher verification template changed'
   copyright_check="""
    result['facebook']['copyrightCheck'] = facebook_copyright_state(result['facebook'].get('status', {}))
    if result['facebook']['copyrightCheck']['result']=='MATCHES_REPORTED':
        result['both_published']=False
        result['status']='PUBLICATION_INCOMPLETE'
        p.save('verification.json',result)
        raise RuntimeError('Facebook copyright match observed in verification; reconcile the existing upload, never create another copy')
"""
   s=s.replace(marker,marker+copyright_check,1)
  if file=='verify-metadata.py':
   title_check="assert data['title']==manifest['title'] and data['description'].strip()==description"
   assert s.count(title_check)==1,'Facebook exact metadata verification template changed'
   s=s.replace(title_check,"expected_title=helper.load_reel(p.PUBLISH/'facebook-batch.json','facebook-upload.json').title\nassert data['title']==expected_title and data['description'].strip()==description",1)
   marker="p.save('metadata-verification.json',result)"
   assert marker in s,'Metadata verification template changed'
   s=s.replace(marker,"result['facebook']['copyrightCheck']=m.facebook_copyright_state(status)\n"+marker,1)
  compile(s,str(project/'scripts'/file),'exec')
  result[file]=s
 return result
def action(project,name,timeout=None):
 timeout=ACTION_TIMEOUT_SECONDS.get(name,DEFAULT_ACTION_TIMEOUT_SECONDS) if timeout is None else timeout
 if not isinstance(timeout,(int,float)) or isinstance(timeout,bool) or not math.isfinite(timeout) or timeout<=0:
  raise ValueError('Action timeout must be a positive number of seconds')
 p=project/'publish';cmd=[sys.executable,str(project/'scripts/us-route.py'),'--',sys.executable,str(project/'scripts'/('verify-'+name+'.py' if name in ['metadata','covers'] else 'publish.py'))]
 if name not in ['metadata','covers']:cmd.append(name)
 log=p/(name+'-run.log')
 with log.open('ab') as f:
  result=subprocess.Popen(cmd,stdout=f,stderr=subprocess.STDOUT,cwd=project,start_new_session=True)
  try:result.wait(timeout=timeout)
  except subprocess.TimeoutExpired:
   try:os.killpg(result.pid,signal.SIGTERM)
   except ProcessLookupError:pass
   try:result.wait(timeout=20)
   except subprocess.TimeoutExpired:pass
   finally:
    try:os.killpg(result.pid,signal.SIGKILL)
    except ProcessLookupError:pass
   result.wait()
   raise RuntimeError(f'{name} timed out; entire upload process group stopped. Reconcile receipt, never repeat the upload.')
 assert result.returncode==0,f'{name} failed; reconcile existing receipt, see {log}'
def check_remote_covers(project):
 p=project/'publish';r=read(p/'remote-cover-check.json');d=read(project/'delivery.json')
 source=Image.open(asset_path(project,d.get('cover'),'Cover')).convert('RGB');scores={}
 for platform in ['facebook','youtube']:
  target=Image.open(project/r[platform]['file']).convert('RGB');w,h=target.size
  if w/h>source.width/source.height:
   cw=round(h*source.width/source.height);target=target.crop(((w-cw)//2,0,(w+cw)//2,h))
  a=np.asarray(source.resize((180,320)),dtype=float);b=np.asarray(target.resize((180,320)),dtype=float)
  mae=float(np.mean(np.abs(a-b)));cor=float(np.corrcoef(a.ravel(),b.ravel())[0,1])
  scores[platform]={'meanAbsolutePixelError':mae,'correlation':cor,'matched':mae<16 and cor>.96}
 assert all(x['matched']for x in scores.values()),'Remote cover differs; inspect actual fetched covers before completion'
 r.update(status='VERIFIED_AGAINST_REVIEWED_COVER',method='Compare approved portrait with remote center crop; MAE<16, correlation>0.96',scores=scores)
 write(p/'remote-cover-check.json',r)
def cleanup_story_ram(run_id):
 """Release only the API helper's hash-bound successful Story RAM assets."""
 try:
  path=ROOT/'scripts/facebook_stories.py'
  if not path.is_file():return {'status':'DEFERRED','reason':'Story RAM cleanup helper is unavailable'}
  spec=importlib.util.spec_from_file_location('fls_story_ram_cleanup',path)
  helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
  cleanup=getattr(helper,'cleanup_success_assets',None)
  if not callable(cleanup):return {'status':'DEFERRED','reason':'Story RAM cleanup helper is unavailable'}
  result=cleanup(ROOT,run_id)
  if not isinstance(result,dict):raise ValueError('Invalid Story cleanup result')
  return result
 except Exception as error:
  return {'status':'HELD','errorType':type(error).__name__,'reason':'Story RAM cleanup needs attention; published Story unchanged'}
def share_facebook_story(project,run):
 """Run the separate one-container Story state machine through the verified route.

 Core Reel receipts and sealed project inputs are never modified. The caller
 owns the coordinator publisher and archive locks; the API helper reconciles an
 existing attempt read-only rather than repeating a mutation.
 """
 folder=ROOT/'runs'/run['id']/'facebook-stories';folder.mkdir(parents=True,exist_ok=True)
 log=folder/'route-run.log'
 command=[sys.executable,str(project/'scripts/us-route.py'),'--',sys.executable,
          str(ROOT/'scripts/facebook_stories.py'),'--project',str(project),'--run-id',run['id']]
 with log.open('ab') as output:
  process=subprocess.Popen(command,stdout=output,stderr=subprocess.STDOUT,cwd=project,start_new_session=True)
  try:process.wait(timeout=600)
  except subprocess.TimeoutExpired:
   try:os.killpg(process.pid,signal.SIGTERM)
   except ProcessLookupError:pass
   try:process.wait(timeout=20)
   except subprocess.TimeoutExpired:pass
   finally:
    try:os.killpg(process.pid,signal.SIGKILL)
    except ProcessLookupError:pass
   process.wait()
   raise RuntimeError('Story worker timed out; reconcile its existing attempt only. The verified Reel remains published.')
 receipt_path=folder/'receipt.json'
 if not receipt_path.is_file():
  raise RuntimeError('Story route or helper stopped before a receipt; preserve any attempt and reconcile only.')
 receipt=read(receipt_path)
 assert receipt.get('runId')==run['id'] and receipt.get('sha256')==run['receipt']['sha256'],'Story receipt identity differs from the verified Reel'
 if receipt.get('success') is True:
  assert process.returncode==0 and receipt.get('status')=='PUBLISHED_VERIFIED','Successful Story receipt requires a successful verified helper exit'
  checks=[]
  for line in log.read_text().splitlines():
   if not line.startswith('{'):continue
   try:data=json.loads(line)
   except ValueError:continue
   if isinstance(data,dict) and isinstance(data.get('exit_check'),dict):checks.append(data['exit_check'])
  assert checks,'Story route proof is missing'
  route=checks[-1];authorization=read(ROOT/'config/facebook-stories-authorization.json')
  direct=direct_route_module().exception_for(project)
  if direct:assert direct_route_module().route_ok(project,route),'Story exact-run normal route was not verified'
  else:assert route.get('country')=='US' and route.get('expected_ip_matched')is True and route.get('ip')==authorization['requiredExitIp'],'Story US route was not verified'
  receipt['uploadRoute']=route;write(receipt_path,receipt)
  # Publication is durable before optional cleanup. Cleanup failures have their
  # own result and cannot downgrade the verified Story or its source Reel.
  receipt['ramCleanup']=cleanup_story_ram(run['id'])
  try:write(receipt_path,receipt)
  except OSError:pass
 return receipt
def publish_project(project,run):
 prepare(project,run)
 return publish_prepared(project,run)
def publish_prepared(project,run):
 """Continue a sealed preparation under the coordinator's publisher lock."""
 p=project/'publish'
 action(project,'preflight')
 action(project,'facebook')
 try:action(project,'youtube')
 except Exception:
  ep=p/'youtube-error.json'
  if ep.exists() and 'uploadLimitExceeded' in read(ep).get('message',''):
   from zoneinfo import ZoneInfo
   local=datetime.now(ZoneInfo('America/Los_Angeles'));reset=(local+timedelta(days=1)).replace(hour=1,minute=0,second=0,microsecond=0)
   write(ROOT/'state/platform-hold.json',{'reason':'YouTube uploadLimitExceeded; no immediate retry','until':reset.astimezone(timezone.utc).isoformat(),'runId':run['id']})
  raise
 return finalize_prepared(project,run)
def finalize_prepared(project,run):
 """Verify and record the already-created platform uploads, without new upload."""
 p=project/'publish'
 for name in ['verify','metadata','covers']:action(project,name)
 check_remote_covers(project)
 v=read(p/'verification.json');m=read(p/'metadata-verification.json');a=read(p/'authorization.json')
 for observation in (v.get('facebook',{}),m.get('facebook',{})):
  assert facebook_copyright_state(observation.get('status',{}))['result']!='MATCHES_REPORTED' and observation.get('copyrightCheck',{}).get('result')!='MATCHES_REPORTED','Facebook copyright match was reported; reconcile the existing upload, never create another copy'
 assert v['both_published'] and v['covers_and_playlist_verified'] and m['status']=='PASS'
 routes={}
 for platform in ['facebook','youtube']:
  receipt=read(p/f'{platform}-upload-receipt.json');assert receipt['success'] and receipt['sha256']==a['approvedSha256']
  route=next(json.loads(line)['exit_check'] for line in(p/f'{platform}-run.log').read_text().splitlines() if line.startswith('{') and 'exit_check'in line)
  direct=direct_route_module().exception_for(project)
  if direct:assert direct_route_module().route_ok(project,route),'Exact-run normal upload route was not verified'
  else:assert route['country']=='US' and route['expected_ip_matched']
  routes[platform]=route
 final={'status':v['status'],'runId':run['id'],'title':run['title'],'facebook':v['facebook']['url'],'youtube':v['youtube']['url'],'sha256':a['approvedSha256'],'verifiedAt':datetime.now(timezone.utc).isoformat(),'uploadRoutes':routes,'facebookSchedulingUsed':False,'newUploadsPerPlatform':1,'youtubeRegionRestrictions':v['youtube'].get('region_restriction'),'remoteCoversVerified':True,'shortsPlaylistMembershipCount':m['youtube']['shortsPlaylistMembershipCount']}
 if direct:final[route_binding_key(direct)]={key:direct[key] for key in ('path','sha256')}
 final['facebookCopyrightCheck']=facebook_copyright_state(v['facebook'].get('status',{}))
 if a.get('releaseReviewPolicy'):
  provenance=attempt_authorization(a,sha(p/'authorization.json'))
  final['releaseApproval']={'mode':provenance['mode'],'reviewPolicy':a['releaseReviewPolicy'],'independentReviewPerformed':False,'userInstruction':a['originalInstruction']}
 elif a.get('independentReviewActivation'):
  final['releaseApproval']={'mode':'standing_independent','independentReviewPerformed':True,'independentReviewActivation':a['independentReviewActivation'],'userInstruction':REVIEW_ACTIVATION.INSTRUCTION}
 if run.get('ownerPublication'):
  final['releaseApproval']={'mode':'explicit_owner_approval','userInstruction':run['ownerPublication']['userInstruction'],
                            'approvalPath':run['ownerPublication']['approvalPath'],'approvalSha256':run['ownerPublication']['approvalSha256'],
                            'independentReviewStatus':run['ownerPublication']['independentReviewStatus'],'perceptualListeningClaimed':False}
  if run['ownerPublication'].get('exceptionCode')=='OWNER_REQUESTED_REVIEW_BYPASS':
   final['releaseApproval'].update(mode='explicit_owner_review_bypass',exceptionCode='OWNER_REQUESTED_REVIEW_BYPASS',currentReviewStatus='CANCELLED_BY_OWNER',historicalBlockedReviewStatus='BLOCKED',independentApprovalClaimed=False,acceptedReviewContext=run['ownerPublication']['acceptedReviewContext'])
 elif run.get('immediatePublicationRequest'):
  timing=run['immediatePublicationRequest']
  final['releaseApproval']={'mode':'explicit_owner_timing','userInstruction':timing['userInstruction'],'requestPath':timing['path'],'requestSha256':timing['sha256'],'qualityExceptionUsed':False}
  if a.get('releaseReviewPolicy'):final['releaseApproval'].update(mode='explicit_owner_timing_producer_objective',reviewPolicy=a['releaseReviewPolicy'],independentReviewPerformed=False)
  else:final['releaseApproval']['independentReviewStatus']='PASS'
  final['releaseApproval']['overrideMinimumGapForThisRun']=timing.get('overrideMinimumGapForThisRun',False)
  if run.get('immediateSpacingOverride'):final['releaseApproval']['spacingOverride']=run['immediateSpacingOverride']
 if a.get('independentReviewActivation'):
  final['releaseApproval'].update(independentReviewPerformed=True,independentReviewActivation=a['independentReviewActivation'],ownerReviewInstruction=REVIEW_ACTIVATION.INSTRUCTION)
 if a.get('ownerLocalDayReleasePlan'):
  final['ownerLocalDayReleasePlan']=a['ownerLocalDayReleasePlan']
 write(p/'final-receipt.json',final)
 d=read(project/'delivery.json');d.update(status=final['status'],published=True,publishedAt=final['verifiedAt'],facebookUrl=final['facebook'],youtubeUrl=final['youtube'],publicationReceipt=str(p/'final-receipt.json'));write(project/'delivery.json',d)
 draft=read(project/'output/post-draft.json');draft.update(status=final['status'],published=True,publicationAuthorized=True,facebookUrl=final['facebook'],youtubeUrl=final['youtube']);write(project/'output/post-draft.json',draft)
 return final
