#!/usr/bin/env python3
"""Bounded archive worker for this user's verified autopilot publications only."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib, json, os, re, shutil, stat, subprocess, sys
import control as C
import library_runner as L
import archive_storage_continuity_v1 as STORAGE_CONTINUITY


GUARD_BUSY_REASON='CANONICAL_GUARD_BUSY'
DERIVED_PRESSURE_MAX_BYTES=200*1024**2
DERIVED_PRESSURE_MIN_BYTES=256*1024
DERIVED_PRESSURE_OWNER_INSTRUCTION='fix space issue properly make space continue automation try to post more im sleeping complete'
DRIVE_STORAGE_OWNER_INSTRUCTION='yes do it man so vps has storage use files from there maybe do something'


def _storage_continuity_enabled(c):
    # Keep the reviewed extension inactive until an explicit live activation.
    # Existing timers must not apply a newly staged class during code review.
    if c.get('archiveStorageContinuityV1Enabled') is not True:return False
    path=C.ROOT/'config/settings.json'
    live=json.loads(C._owned_request_bytes(path,path.parent,32*1024,'Storage continuity live settings'))
    if live.get('archiveStorageContinuityV1Enabled') is not True:
        raise ValueError('Storage continuity extension is not enabled in the live configuration')
    return True


def _derived_pressure_authority(c):
    """Opt-in to the owner's existing Drive/storage authority, never inferred QA."""
    if c.get('archiveDerivedPressureOffloadEnabled') is not True:return None
    settings_path=C.ROOT/'config/settings.json';library_path=C.ROOT/'storage/library-config.json'
    live=json.loads(C._owned_request_bytes(settings_path,settings_path.parent,32*1024,'Derived offload live settings'))
    if live.get('archiveDerivedPressureOffloadEnabled') is not True or live.get('enabled') is not True:
        raise ValueError('Derived pressure offload is not enabled in the live configuration')
    library=json.loads(C._owned_request_bytes(library_path,library_path.parent,32*1024,'Derived offload Drive authority'))
    if (library.get('authorized') is not True or library.get('enabled') is not True
            or library.get('workspace')!=str(C.WORK)
            or library.get('user_instruction')!=DRIVE_STORAGE_OWNER_INSTRUCTION):
        raise ValueError('Existing owner-authorized private Drive storage is required')
    helper=C.module('fls_derived_pressure_archive',C.ROOT/'storage/archive.py')
    policy,evidence=helper.cleanup_policy({'cleanup':{'policy':C.read(C.ROOT/'storage/policy.json')}})
    if not evidence or evidence.get('ownerInstruction')!=DERIVED_PRESSURE_OWNER_INSTRUCTION:
        raise ValueError('Existing owner-authorized live storage pressure policy is required')
    return helper,policy,{'settingsPath':str(settings_path),'settingsSha256':C.sha(settings_path),
        'libraryAuthorizationPath':str(library_path),'libraryAuthorizationSha256':C.sha(library_path),
        'driveOwnerInstruction':DRIVE_STORAGE_OWNER_INSTRUCTION,'storageOwnerInstruction':DERIVED_PRESSURE_OWNER_INSTRUCTION,
        'pressurePolicy':evidence,'maximumAdditionalBytes':DERIVED_PRESSURE_MAX_BYTES}


def _derived_light_evidence(project,m,helper):
    """Retain the cover and every image actually inspected for the final export."""
    keep={m['publication']['cover']}
    visual=project/'qa/visual-review.json';cover=project/'qa/cover-selection.json'
    for path in (visual,cover):
        if not path.is_file() or path.resolve()!=path:raise ValueError('Final lightweight producer evidence is required')
    value=C.read(visual)
    if value.get('status')!='PASS' or value.get('videoSha256')!=m['publication']['video_sha256']:
        raise ValueError('Final visual evidence differs from the published export')
    inspected=value.get('inspectedFullSize')
    if inspected is None:inspected=[]
    artifacts=value.get('artifactReviews',[])
    if (not isinstance(inspected,list) or not isinstance(artifacts,list)
            or len(inspected)>128 or len(artifacts)>128):raise ValueError('Final visual image evidence is malformed')
    required={'contact_sheet','opening','middle','ending','cover'}
    actual_roles=set();legacy_review=None
    for row in artifacts:
        if not isinstance(row,dict):raise ValueError('Final producer image record is malformed')
        relative=row.get('file')
        p=helper.safe_member(project,relative)
        if (row.get('videoSha256') not in (None,m['publication']['video_sha256'])
                or C.sha(p)!=row.get('sha256')):
            raise ValueError('Final inspected image binding changed')
        # Preserve every declared producer image, including legacy records. An
        # absent old flag never becomes a new assertion that an image was seen.
        keep.add(relative)
        if row.get('actuallyOpened') is True and row.get('videoSha256')==m['publication']['video_sha256']:
            actual_roles.add(row.get('role'))
    selected_cover = C.read(cover)
    needs_legacy_cover = selected_cover.get('file') is None or selected_cover.get('videoSha256') is None
    if not required.issubset(actual_roles) or needs_legacy_cover:
        # Already published cuts can have older producer schemas. Their genuine
        # historical independent review supplies retention paths only. This is
        # not a new release approval, a fabricated PASS or a fresh image view.
        prior=project/'qa/production-review.json'
        if not prior.is_file() or prior.resolve()!=prior:raise ValueError('Final cover/contact/opening/middle/ending evidence is incomplete')
        legacy_review=C.read(prior)
        if (legacy_review.get('schemaVersion')!=1 or legacy_review.get('status')!='PASS'
                or legacy_review.get('videoSha256')!=m['publication']['video_sha256']
                or legacy_review.get('reviewer',{}).get('role')!='independent_codex_reviewer'
                or legacy_review.get('unresolvedIssues')!=[]):
            raise ValueError('A genuine existing current historical review is required for legacy image retention')
        prior_artifacts=legacy_review.get('artifactReviews')
        if not isinstance(prior_artifacts,list) or not 5<=len(prior_artifacts)<=128:
            raise ValueError('Historical image retention evidence is malformed')
        legacy_roles=set()
        for row in prior_artifacts:
            if (not isinstance(row,dict) or not isinstance(row.get('observations'),str)
                    or not row['observations'].strip()):raise ValueError('Historical image observations are required')
            relative=row.get('file');p=helper.safe_member(project,relative)
            if C.sha(p)!=row.get('sha256'):raise ValueError('Historical inspected image binding changed')
            keep.add(relative);legacy_roles.add(row.get('role'))
        if not required.issubset(legacy_roles):raise ValueError('Historical cover/contact/opening/middle/ending retention is incomplete')
    for declared in inspected:
        # Older producer schemas stored the same retained paths as image
        # records rather than strings. Verify any declared binding without
        # treating historical observations as a new actual-view assertion.
        if isinstance(declared,dict):
            relative=declared.get('file')
            if not isinstance(relative,str):raise ValueError('Final inspected image path is malformed')
            p=helper.safe_member(project,relative)
            if (declared.get('videoSha256') not in (None,m['publication']['video_sha256'])
                    or C.sha(p)!=declared.get('sha256')):
                raise ValueError('Final inspected image binding changed')
        elif isinstance(declared,str):
            relative=declared;helper.safe_member(project,relative)
        else:raise ValueError('Final inspected image record is malformed')
        keep.add(relative)
    contact=value.get('contactSheet')
    if not isinstance(contact,str):raise ValueError('Final contact sheet path is required')
    helper.safe_member(project,contact);keep.add(contact)
    selected=C.read(cover)
    if (selected.get('videoSha256') not in (None,m['publication']['video_sha256']) or selected.get('file') not in (None,m['publication']['cover'])
            or selected.get('visuallyReviewed') is not True or C.sha(project/m['publication']['cover'])!=selected.get('sha256')):
        raise ValueError('Final cover selection changed')
    if selected.get('file') is None or selected.get('videoSha256') is None:
        if not legacy_review or not any(row.get('role')=='cover' and row.get('file')==m['publication']['cover']
                and row.get('sha256')==selected.get('sha256') for row in legacy_review['artifactReviews']):
            raise ValueError('Legacy selected cover needs an existing current review binding')
    return keep


def _preserved_image_reference(project, members, helper, relative):
    """Resolve only a sealed historical rename, adding retention protection.

    No missing/unbacked file becomes an offload candidate. The existing history
    eligibility checks still validate their full owner request before selection.
    """
    original = project / relative
    if original.exists() or original.is_symlink():
        raise ValueError('Unarchived current image is not a historical rename')
    matches = set()
    for directory in sorted(STORAGE_CONTINUITY.HISTORY_DIRECTORIES):
        audit_relative = directory + '/audit.json'
        member = members.get(audit_relative)
        if member is None:continue
        audit_path = helper.safe_member(project, audit_relative)
        info = audit_path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o600
                or info.st_size > 8 * 1024**2):
            raise ValueError('Unsafe preserved image audit')
        raw = audit_path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != member['hashes']['sha256']:
            raise ValueError('Preserved image audit is not archive sealed')
        audit = json.loads(raw)
        if audit.get('status') != 'PRESERVED':raise ValueError('Image history is not preserved')
        entries = (audit.get('originalSnapshot', {}).get('preserve')
                   if directory == STORAGE_CONTINUITY.HISTORY_DIRECTORY else audit.get('entries'))
        if not isinstance(entries, dict) or not 1 <= len(entries) <= 1024:
            raise ValueError('Unbounded preserved image map')
        row = entries.get(str(original))
        if row is None:continue
        if (row.get('state') != 'PRESERVED_VERIFIED'
                or row.get('operation', row.get('preservation')) not in {'rename', 'same_filesystem_rename'}):
            raise ValueError('Image history is not an exact rename')
        target = Path(row.get('preservedPath', ''))
        if (target.parent != project / directory
                or not re.fullmatch(r'artifact-\d+', target.name)):
            raise ValueError('Unsafe preserved image target')
        target_relative = str(target.relative_to(project)); archived = members.get(target_relative)
        if (archived is None or archived.get('offloaded_at')
                or archived['hashes']['sha256'] != row.get('sha256')
                or archived['hashes']['size'] != row.get('bytes')
                or helper.hashes(target) != archived['hashes']):
            raise ValueError('Preserved image bytes are not locally archive covered')
        matches.add(target_relative)
    if len(matches) != 1:raise ValueError('Current derived image reference is not archive covered')
    return matches.pop()


def _derived_keep_paths(project,m,helper):
    """Add protection for images in current sealed gate/report evidence only.

    This never adds an offload class or edits evidence. Historical JSON is not
    traversed: inspect the current release gate's direct JSON bindings and the
    current delivery's declared QA reports, retaining their local image paths.
    """
    keep=_derived_light_evidence(project,m,helper)
    members={row['path']:row for row in m['files']};reports={};decoded={}
    total_bytes=0;nodes=0

    def sealed_json(relative):
        nonlocal total_bytes
        if relative in decoded:return decoded[relative]
        if len(decoded)>=64:raise ValueError('Unbounded current derived evidence report set')
        path=helper.safe_member(project,relative);row=members.get(relative)
        if not row or path.suffix.lower()!='.json':raise ValueError('Current derived report must be a sealed JSON member')
        expected=helper.expected_local(row);before=helper.signature(path)
        if (before!=expected['signature'] or not 0<before['size']<=4*1024**2
                or total_bytes+before['size']>16*1024**2):raise ValueError('Current derived evidence report changed or exceeds its bound')
        with path.open('rb') as handle:raw=handle.read(4*1024**2+1)
        if len(raw)!=before['size'] or helper.signature(path)!=before or hashlib.sha256(raw).hexdigest()!=expected['hashes']['sha256']:
            raise ValueError('Current derived evidence report differs from its archive seal')
        value=json.loads(raw);total_bytes+=len(raw);decoded[relative]=value
        return value

    def local_path(value):
        if not isinstance(value,str) or '://' in value:return None
        if len(value)>4096:raise ValueError('Unbounded local derived evidence path')
        path=Path(value)
        if path.is_absolute():
            if not path.is_relative_to(project):return None
            relative=str(path.relative_to(project))
        else:
            if '..' in path.parts:raise ValueError('Unsafe local derived evidence reference')
            if not path.parts or path.parts[0] not in {'qa','review','research','output','public','source','sources','render','repair','src'} | STORAGE_CONTINUITY.HISTORY_DIRECTORIES:return None
            relative=str(path)
        helper.safe_member(project,relative)
        return relative

    def image_references(value):
        nonlocal nodes
        stack=[(value,0)]
        while stack:
            value,depth=stack.pop();nodes+=1
            if depth>32 or nodes>250000:raise ValueError('Unbounded current derived evidence JSON')
            if isinstance(value,dict):
                stack.extend((x,depth+1) for x in value.keys());stack.extend((x,depth+1) for x in value.values())
            elif isinstance(value,list):stack.extend((x,depth+1) for x in value)
            elif isinstance(value,str):
                if len(value)>65536 or value.count(';')>128:raise ValueError('Unbounded current derived evidence string')
                # Existing source maps sometimes store a short semicolon
                # separated evidence bundle in one string rather than a list.
                for declared in value.split(';'):
                    declared=declared.strip()
                    historical=(STORAGE_CONTINUITY.HISTORY_DIRECTORIES.intersection(Path(declared).parts)
                                and re.fullmatch(r'artifact-\d+',Path(declared).name))
                    if Path(declared).suffix.lower() not in {'.png','.jpg','.jpeg','.webp'} and not historical:continue
                    relative=local_path(declared)
                    if relative:
                        if relative not in members:
                            relative=_preserved_image_reference(project,members,helper,relative)
                        keep.add(relative)

    for gate_name in ('qa/autopilot-gate.json','qa/owner-release-gate.json'):
        if not (project/gate_name).exists():continue
        gate=sealed_json(gate_name)
        if (not isinstance(gate,dict) or gate.get('status')!='READY_TO_PUBLISH'
                or gate.get('projectPath')!=str(project) or gate.get('videoSha256')!=m['publication']['video_sha256']):
            raise ValueError('Current derived retention gate differs from the published export')
        bindings=gate.get('evidenceSha256')
        if not isinstance(bindings,dict) or not 1<=len(bindings)<=512:raise ValueError('Current derived retention gate bindings are malformed')
        for value,digest in bindings.items():
            relative=local_path(value)
            if relative is None:continue
            if not isinstance(digest,str) or not re.fullmatch(r'[0-9a-f]{64}',digest):raise ValueError('Current derived gate hash is malformed')
            if Path(relative).suffix.lower()=='.json':reports[relative]=digest
            elif (Path(relative).suffix.lower() in {'.png','.jpg','.jpeg','.webp'}
                    or Path(relative).parts[0] in STORAGE_CONTINUITY.HISTORY_DIRECTORIES):keep.add(relative)
    for relative,digest in list(reports.items()):
        value=sealed_json(relative)
        # Publication truthfully changes these two files after their release
        # gate. Their current bytes must still match the complete archive seal.
        if relative not in {'delivery.json','output/post-draft.json'} and helper.expected_local(members[relative])['hashes']['sha256']!=digest:
            raise ValueError('Current derived report no longer matches its release gate binding')
        image_references(value)
        if relative=='delivery.json':
            qa=value.get('qa',{})
            if not isinstance(qa,dict) or len(qa)>64:raise ValueError('Current delivery QA retention references are malformed')
            for declared in qa.values():
                child=local_path(declared)
                if child is None or Path(child).suffix.lower()!='.json':raise ValueError('Current delivery QA report reference is malformed')
                image_references(sealed_json(child))
    return keep


def derived_pressure_plan(run,project,m,c,*,free_bytes=None):
    """Read-only, bounded selection from the exact already protected TAR members."""
    authority=_derived_pressure_authority(c)
    if authority is None:return {'status':'DISABLED','files':[],'bytes':0}
    helper,policy,provenance=authority
    project=Path(project)
    if (project.resolve()!=project or project.parent!=C.WORK or not project.name.startswith('remotion-auto-')
            or run.get('projectPath')!=str(project) or run.get('id')!=m.get('publication',{}).get('run_id')
            or not str(run.get('status','')).startswith('PUBLISHED_VERIFIED') or run.get('producerPhaseActive')):
        raise ValueError('Derived offload requires the exact inactive verified published run')
    if m.get('project')!=str(project):raise ValueError('Derived offload identifies another archive')
    helper._verified_archive(m,fresh=False)
    if helper.publication(project,allow_offloaded=True)!=m['publication']:
        raise ValueError('Verified main publication evidence changed')
    story_path=C.ROOT/'runs'/run['id']/'facebook-stories/receipt.json'
    story=json.loads(C._owned_request_bytes(story_path,story_path.parent,512*1024,'Derived offload verified Story'))
    if (story.get('status')!='PUBLISHED_VERIFIED' or story.get('success') is not True
            or story.get('completeCoverage') is not True or story.get('runId')!=run['id']
            or story.get('sha256')!=m['publication']['video_sha256']):
        raise ValueError('Complete verified Story coverage is required before derived offload')
    continuity=_storage_continuity_enabled(c)
    if continuity:
        story_route=STORAGE_CONTINUITY.verified_story_route(C,run,project,m,story)
    else:
        route=story.get('uploadRoute',{});story_auth=C.read(C.ROOT/'config/facebook-stories-authorization.json')
        if (route.get('country')!='US' or route.get('expected_ip_matched') is not True
                or route.get('ip')!=story_auth.get('requiredExitIp')):
            raise ValueError('Complete verified US Story coverage is required before derived offload')
        story_route={'mode':'legacy_verified_us'}
    provenance.update(storyReceiptPath=str(story_path),storyReceiptSha256=C.sha(story_path),storyRoute=story_route)
    free_bytes=shutil.disk_usage(C.WORK).free if free_bytes is None else free_bytes
    if policy.get('pressure_offload_enabled') is not True or free_bytes>=policy['pressure_below_free_bytes']:
        return {'status':'NO_PRESSURE','files':[],'bytes':0}
    keep=_derived_keep_paths(project,m,helper)
    pins=C.ROOT/'state/retained-production-inputs.json'
    if pins.exists() or pins.is_symlink():
        value=json.loads(C._owned_request_bytes(pins,pins.parent,32768,'Derived offload retained inputs'))
        if value.get('schemaVersion')!=1 or value.get('authorized') is not True or not isinstance(value.get('sources'),list):
            raise ValueError('Retained production input registry is malformed')
        for row in value['sources']:
            path=Path(row['path'])
            if not path.is_absolute() or path.resolve()!=path or not path.is_relative_to(C.WORK) or C.sha(path)!=row.get('sha256'):
                raise ValueError('Retained production source changed')
            if path.is_relative_to(project):keep.add(str(path.relative_to(project)))
    history_paths,history_evidence=(STORAGE_CONTINUITY.continuation_media_paths(C,helper,run,project,m,keep)
        if continuity else (set(),None))
    if history_evidence:provenance['historicalContinuation']=history_evidence
    technical_paths,technical_evidence=(STORAGE_CONTINUITY.technical_completion_media_paths(C,helper,run,project,m,keep)
        if continuity else (set(),None))
    if technical_evidence:provenance['historicalTechnicalCompletion']=technical_evidence
    history_paths |= technical_paths
    rows=[];seen=set()
    for row in m['files']:
        relative=row['path'];path=Path(relative)
        if relative in seen:raise ValueError('Duplicate archive member')
        seen.add(relative);helper.safe_member(project,relative)
        if row.get('offload_started_at') and not row.get('offloaded_at'):
            raise ValueError('Interrupted offload requires canonical reconciliation')
        if (relative in keep or row.get('offloaded_at') or row['signature']['nlink']!=1
                or row['hashes']['size']<DERIVED_PRESSURE_MIN_BYTES):continue
        # No JSON/code/receipt or original source class is added here. Originals
        # retain their existing library/archive gates. Lossless history packages
        # remain byte-for-byte preserved inside this already verified archive.
        image=path.suffix.lower() in {'.png','.jpg','.jpeg','.webp'} and path.parts[0] in {'qa','review','research'}
        old_output=path.parts[0]=='output' and path.suffix.lower() in {'.mp4','.mov','.mkv','.webm','.wav','.mp3','.m4a','.flac'} and relative!=m['publication']['video']
        lossless_history=path.parts[0]=='qa' and any(x.startswith('history-') for x in path.parts[1:-1]) and path.name.endswith('.tar.zst')
        if image or old_output or lossless_history or relative in history_paths:rows.append(row)
    rows.sort(key=lambda row:(-row['hashes']['size'],row['path']))
    bounded=[];total=0
    for row in rows:
        if total+row['hashes']['size']>DERIVED_PRESSURE_MAX_BYTES:continue
        bounded.append(row);total+=row['hashes']['size']
    return {'status':'DERIVED_PRESSURE_PLAN' if bounded else 'NO_DERIVED_OFFLOAD_DUE',
        'files':bounded,'bytes':total,'freeBeforeBytes':free_bytes,'retainedImagePaths':sorted(keep),'authority':provenance}


def release_derived_pressure(run,project,c,*,apply=False,archive_lock_held=False):
    """No uploads. Fresh full private readback and idle/writer guards precede unlink."""
    authority=_derived_pressure_authority(c)
    if authority is None:return {'status':'DISABLED','files':[],'releasedLocalBytes':0}
    helper,_,_=authority;project=helper.project_path(project);mp=helper.manifest_path(project)
    with helper.canonical_idle_guards(archive_lock_held=archive_lock_held):
        m=C.read(mp);helper._verified_archive(m,fresh=True);helper.unchanged(project,m,allow_removed=True)
        plan=derived_pressure_plan(run,project,m,c)
        if not apply or not plan['files']:
            return {'status':plan['status'],'files':[row['path'] for row in plan['files']],
                'bytes':plan['bytes'],'releasedLocalBytes':0,'freeBeforeBytes':plan.get('freeBeforeBytes')}
        rows=plan['files'];paths=[helper.safe_member(project,row['path']) for row in rows]
        before_sha=C.sha(mp)
        folder=mp.parent/'derived-pressure-offloads';folder.mkdir(mode=0o700,exist_ok=True)
        if folder.resolve()!=folder or folder.stat().st_uid!=os.geteuid() or folder.stat().st_mode&0o022:
            raise ValueError('Unsafe derived offload evidence directory')
        stamp=C.NOW().strftime('%Y%m%dT%H%M%S%fZ');audit=folder/(stamp+'-audit.json');preserved=folder/(stamp+'-manifest-before.json')
        with helper.guarded_files(paths) as guard:
            guard.check();helper._verified_archive(m,fresh=True);helper.unchanged(project,m,allow_removed=True)
            current=derived_pressure_plan(run,project,m,c,free_bytes=plan['freeBeforeBytes'])
            if current!=plan or C.sha(mp)!=before_sha:raise ValueError('Derived offload plan or archive changed')
            for row,path in zip(rows,paths):
                guard.check(path);expected=helper.expected_local(row)
                if helper.signature(path)!=expected['signature'] or helper.hashes(path)!=expected['hashes']:
                    raise ValueError('Derived archive member changed')
            report={'schemaVersion':1,'kind':'owner_authorized_verified_derived_pressure_offload',
                'createdAt':C.NOW().isoformat(),'runId':run['id'],'projectPath':str(project),'publication':m['publication'],
                'archiveManifestPath':str(mp),'priorManifestSha256':before_sha,'priorManifestPath':str(preserved),
                'authority':plan['authority'],'freeBeforeBytes':plan['freeBeforeBytes'],'maximumAdditionalBytes':DERIVED_PRESSURE_MAX_BYTES,
                'files':[{'path':row['path'],'signature':helper.expected_local(row)['signature'],'hashes':row['hashes']} for row in rows],
                'retainedImagePaths':plan['retainedImagePaths'],'freshPrivateParts':[{k:p[k] for k in ('index','remote_id','hashes','verified_at','verification')} for p in m['parts']],
                'remoteUploadsStarted':0,'socialApiMutations':0,'newProductionAttempts':0,'independentReviewClaimed':False,
                'restoration':m['format']}
            raw=(json.dumps(report,indent=2)+'\n').encode()
            guard.check();helper._exclusive_bytes(preserved,mp.read_bytes());helper._exclusive_bytes(audit,raw)
            audit_sha=hashlib.sha256(raw).hexdigest()
            pointer={'status':'VERIFIED_PRIVATE_ARCHIVE','manifest':str(mp),'project':project.name,'published':m['publication'],
                'parts':[{k:p[k]for k in ('index','name','remote_id','remote_url','hashes')}for p in m['parts']],
                'restoration':m['format'],'verified_at':m['verified_at']}
            guard.check();helper.save(project/'ARCHIVE.json',pointer)
            removed=[]
            for row,path in zip(rows,paths):
                guard.check(path);expected=helper.expected_local(row)
                if helper.signature(path)!=expected['signature'] or helper.hashes(path)!=expected['hashes']:
                    raise ValueError('Derived member changed before removal')
                row.update(offload_started_at=helper.now(),derived_pressure_audit_path=str(audit),derived_pressure_audit_sha256=audit_sha)
                helper.save(mp,m);guard.check(path);path.unlink()
                row['offloaded_at']=helper.now();removed.append(row['path']);helper.save(mp,m)
            finished={'schemaVersion':1,'status':'VERIFIED_DERIVED_PRESSURE_OFFLOADED','finishedAt':C.NOW().isoformat(),
                'auditPath':str(audit),'auditSha256':audit_sha,'files':removed,'releasedLocalBytes':plan['bytes'],
                'freeBeforeBytes':plan['freeBeforeBytes'],'freeAfterBytes':shutil.disk_usage(C.WORK).free,
                'remoteUploadsStarted':0,'socialApiMutations':0}
            receipt=folder/(stamp+'-receipt.json');receipt_raw=(json.dumps(finished,indent=2)+'\n').encode()
            guard.check();helper._exclusive_bytes(receipt,receipt_raw)
            m.setdefault('derived_pressure_offload_history',[]).append({'auditPath':str(audit),'auditSha256':audit_sha,
                'receiptPath':str(receipt),'receiptSha256':hashlib.sha256(receipt_raw).hexdigest(),'releasedLocalBytes':plan['bytes']})
            helper.save(mp,m)
            return dict(finished,receiptPath=str(receipt),receiptSha256=hashlib.sha256(receipt_raw).hexdigest())


def offload_footprint(m, project):
    """Distinguish historical completed cleanup from a new/unfinished removal."""
    if not isinstance(m,dict) or not isinstance(m.get('cleanup',{}),dict):
        raise ValueError('Archive cleanup object is required')
    files=m.get('files')
    if not isinstance(files,list) or any(not isinstance(row,dict) for row in files):
        raise ValueError('Archive member objects are required')
    footprint={};seen=set()
    for row in files:
        path=row.get('path')
        if not isinstance(path,str) or path in seen:raise ValueError('Unique archive paths are required')
        seen.add(path)
        started,done=row.get('offload_started_at'),row.get('offloaded_at')
        if started and not done:raise ValueError('An unfinished cleanup remains held')
        if started or done:
            for stamp in [x for x in (started,done) if x]:
                if not isinstance(stamp,str) or datetime.fromisoformat(stamp).tzinfo is None:
                    raise ValueError('Invalid completed cleanup evidence')
            helper=C.module('fls_archive_completed_offload_proof',C.ROOT/'storage/archive.py')
            member=helper.safe_member(project,path)
            if member.exists() or member.is_symlink():
                raise ValueError('Completed historical removal must already be absent')
            footprint[path]={k:row[k] for k in ('offload_started_at','offloaded_at') if k in row}
            footprint[path]['localAbsent']=True
    return {'performed':m.get('cleanup',{}).get('performed') is True,'files':footprint}


def verified_local_archive(project, m, *, fresh=False):
    """Prove a complete known backup; a worker's status is never evidence."""
    if not isinstance(m,dict):raise ValueError('Archive object is required')
    parts=m.get('parts',[])
    if not isinstance(parts,list) or not parts or any(not isinstance(p,dict) for p in parts):
        raise ValueError('Bounded archive part objects are required')
    ids=[p.get('remote_id') for p in parts]
    if (not parts or len(set(ids))!=len(parts) or not all(isinstance(x,str) and x for x in ids)
            or any(type(p.get('index')) is not int for p in parts)
            or [p.get('index') for p in parts]!=list(range(1,len(parts)+1))
            or any(p.get('status')!='verified' for p in parts)
            or not parts[-1].get('manifest_sidecar')):
        raise ValueError('Complete unique known archive parts and sidecar are required')
    helper=C.module('fls_archive_cleanup_defer_proof',C.ROOT/'storage/archive.py')
    proof=helper.ctime_reconciliation_plan(project,m,require_fresh=fresh)
    if proof['status'] not in {'UNCHANGED','CTIME_ONLY_DRIFT'}:
        raise ValueError('Local archive identity differs')
    return proof


def cleanup_deferred_eligible(run, project, mp, m):
    """Only this coordinator's exact guard-busy outcome may be retried."""
    record=run.get('archive',{})
    if not isinstance(record,dict):return False
    evidence=record.get('cleanupDeferred',{})
    if not isinstance(evidence,dict):return False
    if (evidence.get('schemaVersion')!=1 or evidence.get('reasonCode')!=GUARD_BUSY_REASON
            or evidence.get('guardBusyMeasured') is not True
            or evidence.get('manifestSha256')!=C.sha(mp)
            or evidence.get('preWorkerOffloadFootprint')!=offload_footprint(m,project)
            or evidence.get('postWorkerOffloadFootprint')!=evidence.get('preWorkerOffloadFootprint')):
        return False
    receipt=Path(evidence.get('receiptPath',''))
    if (receipt.resolve()!=receipt or receipt.name!='cleanup-defer.json'
            or receipt.parent.parent!=C.ROOT/'runs'/run['id']
            or not re.fullmatch(r'archive-\d{8}T\d{6}Z',receipt.parent.name)):
        return False
    info=receipt.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_nlink!=1
            or info.st_mode&0o077 or info.st_size>128*1024):
        return False
    raw=receipt.read_bytes()
    if len(raw)!=info.st_size or hashlib.sha256(raw).hexdigest()!=evidence.get('receiptSha256'):return False
    immutable=json.loads(raw)
    if immutable!={'runId':run['id'],'projectPath':str(project),'manifestPath':str(mp),
                   'evidence':{k:v for k,v in evidence.items() if k not in {'receiptPath','receiptSha256'}}}:
        return False
    at=datetime.fromisoformat(evidence['observedAt'])
    if at.tzinfo is None or (C.NOW()-at).total_seconds()<0:
        return False
    verified_local_archive(project,m,fresh=False)
    return True


def direct_drive_worker(project,mode,folder):
    """Owner's own Google sign-in, no LLM; archive.py still makes every safety decision."""
    out=folder/'result.json'
    with (folder/'worker.log').open('ab') as log:
        os.fchmod(log.fileno(),0o600)
        done=subprocess.run([sys.executable,'-B',str(C.ROOT/'storage/drive_direct.py'),str(project),'--mode',mode,'--result',str(out)],stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,timeout=30*60)
    if done.returncode!=0 or not out.is_file():
        tail=(folder/'worker.log').read_text(errors='replace').strip().splitlines()
        raise ValueError('Direct Drive archive held: '+(tail[-1][:400] if tail else 'no output'))
    os.chmod(out,0o600)
    return C.read(out)


def record_cleanup_defer(run, project, mp, result, *, pre_worker_footprint=None, pre_worker_manifest_sha=None):
    """An explicit worker defer also needs current independent busy/proof checks."""
    if (not isinstance(result,dict) or result.get('status')!='held'
            or result.get('reason')!=GUARD_BUSY_REASON
            or type(result.get('releasedLocalBytes')) is not int or result['releasedLocalBytes']!=0
            or Path(result.get('projectPath','')).resolve()!=project
            or Path(result.get('manifestPath','')).resolve()!=mp):
        return None
    m=C.read(mp)
    if not isinstance(m,dict) or not isinstance(m.get('parts'),list) or any(not isinstance(p,dict) for p in m['parts']):
        return None
    parts=m['parts']
    if (type(result.get('verifiedParts')) is not int or result['verifiedParts']!=len(parts)
            or not isinstance(result.get('remoteIds'),list)
            or len(result['remoteIds'])!=len(parts)
            or set(result['remoteIds'])!={p.get('remote_id') for p in parts}):
        return None
    prior=pre_worker_footprint if pre_worker_footprint is not None else {'performed':False,'files':{}}
    current=offload_footprint(m,project)
    if current!=prior:return None
    sealed_sha=C.sha(mp)
    proof=verified_local_archive(project,m,fresh=True)
    if L.cleanup_available() or C.sha(mp)!=sealed_sha:
        return None
    return {'schemaVersion':1,'reasonCode':GUARD_BUSY_REASON,
            'guardBusyMeasured':True,'observedAt':C.NOW().isoformat(),'manifestSha256':sealed_sha,
            'remoteIds':[p['remote_id'] for p in parts],'verifiedParts':len(parts),
            'localProofStatus':proof['status'],'releasedLocalBytes':0,
            'preWorkerOffloadFootprint':prior,'postWorkerOffloadFootprint':current,
            'preWorkerManifestSha256':pre_worker_manifest_sha}


def persist_cleanup_defer(run, project, mp, evidence, folder):
    """Exclusive private immutable proof; a mutable run marker alone is insufficient."""
    if (folder.resolve()!=folder or folder.parent!=C.ROOT/'runs'/run['id']
            or not re.fullmatch(r'archive-\d{8}T\d{6}Z',folder.name)):
        raise ValueError('Unsafe canonical archive evidence folder')
    info=folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o022:
        raise ValueError('Unsafe canonical archive evidence ownership')
    receipt=folder/'cleanup-defer.json'
    raw=(json.dumps({'runId':run['id'],'projectPath':str(project),'manifestPath':str(mp),
                     'evidence':evidence},sort_keys=True,indent=2)+'\n').encode()
    fd=os.open(receipt,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as handle:handle.write(raw);handle.flush();os.fsync(handle.fileno())
    return dict(evidence,receiptPath=str(receipt),receiptSha256=hashlib.sha256(raw).hexdigest())


def intake_while_cleanup_busy(candidates,c):
    """At most one bounded intake worker, through each later project's own gate."""
    examined=0
    for candidate in candidates:
        project=Path(candidate['projectPath']).resolve()
        mp=C.ROOT/'storage/archives'/project.name/'manifest.json'
        if mp.exists() and C.read(mp).get('status')=='verified':continue
        if examined>=32:break
        examined+=1
        result=L.guarded_call(L.prearchive,project,c)
        if (result.get('status')=='HELD' and result.get('reason')==
                'An unchanged or ambiguous incomplete transfer needs reconciliation; no worker or upload replay'):
            continue
        if result.get('status') not in {'DISABLED','PREARCHIVE_READY'}:return result
    return None


def _derived_pressure_due(run,project,m,c):
    if c.get('archiveDerivedPressureOffloadEnabled') is not True:return False
    try:return bool(derived_pressure_plan(run,project,m,c)['files'])
    except (OSError,ValueError,KeyError,TypeError) as error:
        # A completed archive may need the existing readback + ctime-only
        # reconciliation before its immutable current reports can be read.
        # This admits maintenance, never cleanup or a new upload. The worker
        # still verifies every known part and the ordinary release gates.
        if str(error) != 'Current derived evidence report changed or exceeds its bound':
            return False
        try:
            authority = _derived_pressure_authority(c)
            if authority is None:return False
            helper,policy,_ = authority
            if (policy.get('pressure_offload_enabled') is not True or
                    shutil.disk_usage(C.WORK).free >= policy['pressure_below_free_bytes']):return False
            proof = helper.ctime_reconciliation_plan(project,m,require_fresh=False)
            if proof.get('status') != 'CTIME_ONLY_DRIFT':return False
            # Ignore the common post-publication receipt drift: only a current
            # QA/report identity that actually blocks this plan warrants work.
            return any(row.get('path','').startswith('qa/') for row in proof['changes'])
        except (OSError,ValueError,KeyError,TypeError):return False


def _anothergirl_preconnector_continuation(project,m):
    path=C.ROOT/'storage/archive_preconnector_141503_v1.py'
    if not path.is_file():return False
    try:
        helper=C.module('fls_exact_preconnector_141503_eligibility',path)
        archive=C.module('fls_exact_preconnector_141503_archive',C.ROOT/'storage/archive.py')
        return helper.eligible(archive,project,m)
    except (OSError,ValueError,KeyError,TypeError,AssertionError):return False


def _upload_ctime_continuation(project,m):
    path=C.ROOT/'storage/archive_upload_ctime_v1.py'
    if not path.is_file():return False
    try:
        helper=C.module('fls_exact_archive_upload_ctime',path)
        archive=C.module('fls_exact_archive_upload_ctime_core',C.ROOT/'storage/archive.py')
        return helper.eligible(archive,project,m)
    except (OSError,ValueError,KeyError,TypeError):return False


def _puddle_upload_continuation(project,m):
    # Separate exact no-drift scope; preserve all prior helper dispatch intact.
    if project.name!='remotion-auto-beatles-ringo-puddle-coat-20261018T111503Z' or project.parent!=C.WORK or project!=project.resolve():return False
    path=C.ROOT/'storage/archive_upload_puddle_continuation_v1.py'
    if not path.is_file() or path.is_symlink():return False
    try:
        helper=C.module('fls_exact_puddle_upload_continuation',path)
        archive=C.module('fls_puddle_unchanged_archive_core',C.ROOT/'storage/archive.py')
        return helper.eligible(archive,project,m)
    except (OSError,ValueError,KeyError,TypeError):return False


def eligible(run, policy, c=None):
    if not str(run.get('status','')).startswith('PUBLISHED_VERIFIED'):
        return False
    archive_record=run.get('archive',{})
    if not isinstance(archive_record,dict):return False
    archive_status=archive_record.get('status')
    if archive_status=='complete':
        try:
            config=c if c is not None else C.settings()
            project=Path(run['projectPath']).resolve()
            mp=C.ROOT/'storage/archives'/project.name/'manifest.json'
            return mp.is_file() and _derived_pressure_due(run,project,C.read(mp),config)
        except (OSError,ValueError,KeyError,TypeError):return False
    project=Path(run['projectPath']).resolve()
    if project.parent!=C.WORK or not project.name.startswith('remotion-auto-'):
        return False
    mp=C.ROOT/'storage/archives'/project.name/'manifest.json'
    if not mp.exists():
        if archive_record.get('budgetAuthorization'):return False
        if archive_status=='held':
            try:
                helper=C.module('fls_archive_budget_eligibility',C.ROOT/'storage/archive.py')
                return helper.project_archive_budget_authorization(project,run=run) is not None
            except (OSError,ValueError,KeyError,TypeError,AttributeError,AssertionError):return False
        return True
    m=C.read(mp)
    if not isinstance(m,dict):return False
    if archive_status=='cleanup_deferred':
        try:
            if not cleanup_deferred_eligible(run,project,mp,m):return False
        except (OSError,ValueError,KeyError,TypeError):
            return False
    if archive_status=='held' and _puddle_upload_continuation(project,m):return True
    if archive_status=='held' and _anothergirl_preconnector_continuation(project,m):return True
    if archive_status=='held' and _upload_ctime_continuation(project,m):return True
    if archive_status=='held':
        # Do not erase a hold or retry an unknown upload. Only complete known
        # archives with newly measured ctime-only local drift can return to
        # readback/reconciliation; every other failure remains held.
        try:
            helper=C.module('fls_archive_ctime_eligibility',C.ROOT/'storage/archive.py')
            if helper.ctime_reconciliation_plan(project,m,require_fresh=False)['status']!='CTIME_ONLY_DRIFT':
                return False
        except (OSError,ValueError,KeyError,TypeError):
            return False
    if m.get('status')!='verified':
        return True
    final=next((x for x in m['files'] if x['path']==m['publication']['video']),None)
    if final and final.get('offloaded_at'):
        try:return _derived_pressure_due(run,project,m,c if c is not None else C.settings())
        except (OSError,ValueError,KeyError,TypeError):return False
    published=datetime.fromisoformat(m['publication']['published_at'])
    mature=(C.NOW()-published).total_seconds()>=policy['retain_final_hours']*3600
    pressure=policy['pressure_offload_enabled'] and shutil.disk_usage(C.WORK).free<policy['pressure_below_free_bytes']
    return mature or pressure or not m.get('cleanup',{}).get('performed')


def pressure_prioritized_candidates(candidates,policy,c):
    """Order already eligible work; confer no archive/cleanup authorization.

    Only the owner's enabled low-space policy promotes fully known private
    archives with positive bounded derivative plans. This finite backlog can
    recover space before a new archive needs uploads. All other eligible work
    keeps its relative historical order, including initial/source-intake work;
    normal order resumes once pressure ends or the positive backlog is drained.
    A held or malformed plan is never promoted, changed, or treated as proof.
    """
    if (c.get('archiveDerivedPressureOffloadEnabled') is not True
            or policy.get('pressure_offload_enabled') is not True
            or shutil.disk_usage(C.WORK).free>=policy['pressure_below_free_bytes']):return candidates
    try:
        if _derived_pressure_authority(c) is None:return candidates
    except (OSError,ValueError,KeyError,TypeError):return candidates
    ranked=[];remaining=[]
    for index,run in enumerate(candidates):
        try:
            project=Path(run['projectPath']);mp=C.ROOT/'storage/archives'/project.name/'manifest.json'
            if not mp.is_file():remaining.append(run);continue
            m=C.read(mp)
            if m.get('status')!='verified':remaining.append(run);continue
            plan=derived_pressure_plan(run,project,m,c)
            if (plan.get('status')=='DERIVED_PRESSURE_PLAN' and plan.get('files')
                    and type(plan.get('bytes')) is int and plan['bytes']>0):
                ranked.append((-plan['bytes'],index,run));continue
        except (OSError,ValueError,KeyError,TypeError):
            # Existing eligibility is independent of this optional ordering.
            # Keep its original state/order; normal worker gates still apply.
            pass
        remaining.append(run)
    return [row[2]for row in sorted(ranked,key=lambda row:row[:2])]+remaining


def run_archive():
    c=C.assert_enabled()
    with C.lock('archive') as acquired:
        if not acquired:return {'status':'ALREADY_RUNNING'}
        blocked_media_request=C.ROOT/'state/private-blocked-project-media/blocked-output-through-20261018-01/request.json'
        if blocked_media_request.exists() and not (blocked_media_request.parent/'offload-receipt.json').exists():
            blocked_media=C.module('fls_blocked_project_media_v2',C.ROOT/'scripts/blocked_project_media_v2.py')
            try:
                result=blocked_media.coordinator(C,c,archive_lock_held=True)
            except (OSError,ValueError,KeyError,TypeError,AssertionError) as error:
                return {'status':'PRIVATE_BLOCKED_MEDIA_HELD','reason':C.failure_text(error),'releasedLocalBytes':0}
            if result is not None:return result
        terminal_request=C.ROOT/'state/private-terminal-run-history/published-through-20261018-01/request.json'
        if terminal_request.exists() and not (terminal_request.parent/'offload-receipt.json').exists():
            terminal=C.module('fls_terminal_run_history_v1',C.ROOT/'scripts/terminal_run_history_v1.py')
            try:
                result=terminal.coordinator(C,c,archive_lock_held=True)
            except (OSError,ValueError,KeyError,TypeError,AssertionError) as error:
                return {'status':'PRIVATE_TERMINAL_HISTORY_HELD','reason':type(error).__name__,'releasedLocalBytes':0}
            if result is not None:return result
        working_request=C.ROOT/'state/private-working-history/20261019T161506Z/request.json'
        working_receipt=working_request.parent/'offload-receipt.json'
        if working_request.exists() and not working_receipt.exists():
            working=C.module('fls_exact_private_working_history',C.ROOT/'scripts/private_working_history.py')
            try:
                result=working.coordinator(C,c,archive_lock_held=True)
            except (OSError,ValueError,KeyError,TypeError,AssertionError) as error:
                return {'status':'PRIVATE_WORKING_HISTORY_HELD','runId':'20261019T161506Z',
                        'reason':type(error).__name__,'releasedLocalBytes':0}
            if result is not None:return result
        policy=C.read(C.ROOT/'storage/policy.json')
        candidates=[r for r in C.runs() if eligible(r,policy,c)]
        candidates=pressure_prioritized_candidates(candidates,policy,c)
        if not candidates:
            if c.get('terminalSourceRetentionEnabled') is True:
                try:
                    terminal=C.module('fls_terminal_source_retention',C.ROOT/'scripts/terminal_source_retention.py')
                    retained=terminal.maintenance(C,L,c,archive_lock_held=True)
                except (OSError,ValueError,KeyError,TypeError) as error:
                    if isinstance(error,ValueError) and str(error).startswith('Canonical ') and str(error).endswith(' lock is busy'):
                        return {'status':'DEFERRED','reason':'Source retention waits until production/publication is idle','reclaimedBytes':0}
                    return {'status':'TERMINAL_SOURCE_RETENTION_HELD','reason':type(error).__name__+': '+str(error)[:200],'reclaimedBytes':0}
                if retained.get('status') not in {'DISABLED','NO_TERMINAL_SOURCE_DUE'}:return retained
            library=L.guarded_call(L.maintenance,c)
            return {'status':'NO_ARCHIVE_DUE'} if library['status']=='DISABLED' else library
        held_prearchive=[]
        for run in candidates:
            project=Path(run['projectPath']).resolve()
            mp=C.ROOT/'storage/archives'/project.name/'manifest.json'
            mode='anothergirl_preconnector_continuation' if mp.exists() and _anothergirl_preconnector_continuation(project,C.read(mp)) else 'puddle_upload_continuation' if mp.exists() and _puddle_upload_continuation(project,C.read(mp)) else 'upload_ctime_continuation' if mp.exists() and _upload_ctime_continuation(project,C.read(mp)) else 'retention_review' if mp.exists() and C.read(mp).get('status')=='verified' else 'initial_archive'
            if mode!='initial_archive':break
            # Capture individually reusable raw bytes first; leave their local
            # paths intact so the independent project archive remains complete.
            # One bounded library worker consumes this tick; archive on a later
            # existing timer tick, never a parallel worker or new scheduler.
            library=L.guarded_call(L.prearchive,project,c)
            if (library.get('status')=='HELD' and library.get('reason')==
                    'An unchanged or ambiguous incomplete transfer needs reconciliation; no worker or upload replay'):
                # This project keeps its own raw-intake requirement and hold.
                # Another independent project may proceed through its own
                # prearchive gate; no held object is retried or treated safe.
                held_prearchive.append(run['id']);continue
            if library['status'] not in {'DISABLED','PREARCHIVE_READY'}:
                return library
            break
        else:
            return {'status':'HELD_PREARCHIVE','runIds':held_prearchive,
                    'reason':'All eligible projects retain their own incomplete footage-library hold; no transfer replay or archive omission'}
        # Intake can continue while rendering, but do not launch a cleanup worker
        # into an already busy canonical guard. Leave the run/manifest untouched.
        if not L.cleanup_available():
            intake=intake_while_cleanup_busy(candidates,c)
            if intake is not None:return intake
            return {'status':'DEFERRED','scope':'archive_cleanup','runId':run['id'],
                    'reasonCode':GUARD_BUSY_REASON,'reason':'Canonical production/publication is busy; private source intake may continue on the next existing tick'}
        folder=C.ROOT/'runs'/run['id']/('archive-'+C.NOW().strftime('%Y%m%dT%H%M%SZ'))
        budget_marker=None
        if mode=='initial_archive' and run.get('archive',{}).get('status')=='held':
            helper=C.module('fls_archive_budget_reservation',C.ROOT/'storage/archive.py')
            budget_marker=helper.reserve_project_archive_budget(project,run,folder)
        if mode=='puddle_upload_continuation':
            helper=C.module('fls_puddle_continuation_reservation',C.ROOT/'storage/archive_upload_puddle_continuation_v1.py')
            archive=C.module('fls_puddle_reservation_archive_core',C.ROOT/'storage/archive.py')
            helper.reserve(archive,project,folder,archive_lock_held=True)
        folder.mkdir(parents=True,mode=0o700)
        prior=run.get('archive')
        if prior is not None:run.setdefault('archiveHistory',[]).append(dict(prior))
        run['archive']={'status':'running','startedAt':C.NOW().isoformat(),'mode':mode,'manifestPath':str(mp)}
        if budget_marker:run['archive']['budgetAuthorization']=budget_marker
        C.put(run)
        result=None
        before_footprint=None;before_manifest_sha=None
        try:
            if mp.exists():
                before_manifest_sha=C.sha(mp);before=C.read(mp)
                before_footprint=offload_footprint(before,project)
                if before.get('status')=='verified':verified_local_archive(project,before,fresh=False)
                if C.sha(mp)!=before_manifest_sha:raise ValueError('Archive changed before worker launch')
            prompt=(C.ROOT/'storage/archive-worker-prompt.md').read_text()+'\n\nPARENT CONTEXT:\n'+json.dumps({'projectPath':str(project),'allowLocalCleanup':True,'mode':mode,'canonicalArchiveLockHeld':True,'projectArchiveBudgetAuthorization':budget_marker},indent=2)
            if mode=='puddle_upload_continuation':
                prompt+='\n\nEXACT OWNER PUDDLE UPLOAD CONTINUATION: Read protected state/archive-upload-puddle-requests/20261018T111503Z.json and its immutable reservation. This is the existing sealed archive, not a new archive; NEVER run prepare or repack. Part1 is already accepted under exact known ID1-v5cnq1H5_6IdLjDR6AlB_8F43-wv52i: refresh that ID through actual private complete SHA256/MD5 readback, never upload it again. Continue only never-attempted staged parts2/3/4/5 using the UNCHANGED archive.py begin-upload, single upload, immediate durable record-upload and full private readback. An accepted ID is refreshed only; an attempted/no-ID outcome is held without retry. The helper granted exactly one coordinator worker, at most four new part uploads, and no ctime or cleanup exception. After all five parts INCLUDING the original restore sidecar pass fresh full private readback, use the unchanged canonical reconcile-ctime and release --archive-lock-held protocol. All original signatures, held history and guards remain intact. Do not call the separate092251 ctime helper or finish-upload-ctime. Do not clear holds, modify requests or start another worker.'
            if mode=='upload_ctime_continuation':
                prompt+='\n\nEXACT OWNER UPLOAD-ONLY CTIME CONTINUATION: Read protected state/archive-upload-ctime-requests/20261020T092251Z.json. Existing parts1/2 are accepted, never upload again. Refresh their known IDs and any later known ID through actual private full readback. Continue only never-attempted staged parts3/4/5 through archive.py begin-upload with --archive-lock-held, then the unchanged single upload/record/full-readback protocol. Unknown attempted/no-ID outcomes remain held. Do not repack or edit manifest/member signatures. After ALL five parts INCLUDING original restore sidecar have fresh complete private readback, invoke archive.py finish-upload-ctime <project> --archive-lock-held --apply ONCE. This calls unchanged canonical reconcile_ctime and release sequentially within one Python process, each retaining its own four guards/leases and complete verification checks. No separate tool gap or relaxed cleanup. A busy guard defers; no new producer/publisher/scheduler. Return the ordinary archive output schema truthfully.'
            if mode=='anothergirl_preconnector_continuation':
                prompt+='\n\n'+'EXACT OWNER ANOTHER GIRL 141503 PRE-CONNECTOR RECONCILIATION: Read protected state/archive-preconnector-requests/20261015T141503Z.json and installed storage/archive_preconnector_141503_v1.py. Use only this run. The original part1 upload_attempt_at is an undispatched preflight reservation proven by the complete closed original worker transport; preserve it and every immutable seal/history record. Do not erase/reset attempts, rename remote objects, create another archive, use direct credentials, or claim an upload from an admission. If no reconstruction audit directory exists, run archive.py reconstruct-exact-preconnector-141503 <project> --archive-lock-held ONCE; it must reconstruct all original TAR/sidecar bytes exactly under actual service/four-guard/kernel-lease checks. Existing partial/failed reconstruction holds; never overwrite it. A complete existing reconstruction receipt means reuse its exact stages rather than reconstruct again. For each known remote ID use metadata and full private readback, never another upload. For each next eligible part, archive.py begin-upload <project> --part N --archive-lock-held performs the exact one-use admission. Part1 gets a separate first-actual-dispatch audit while retaining its original timestamp. Parts2–5 must remain genuinely unattempted. Parse the complete returned JSON, make exactly one connected Drive upload, immediately persist its actual returned ID with unchanged record-upload, and full verify it before advancing. Any admitted/no-ID or unknown actual transport outcome is held without replay. After every original TAR part AND original restore sidecar has actual fresh full private readback, run archive.py finish-exact-preconnector-141503 <project> --archive-lock-held --apply. That uses only unchanged canonical fresh verification, ctime reconciliation, and ordinary cleanup authority; this request itself grants no cleanup/resource/publication exception. Return the ordinary schema truthfully.'
            if c.get('archiveDriveDirectEnabled') is True and mode in {'initial_archive','retention_review'}:
                result=direct_drive_worker(project,mode,folder)
            else:
                result=C.worker(prompt,folder/'result.json',folder/'worker.log',c['model'],'high',30,C.ROOT/'storage/archive-worker-output.schema.json')
            assert result['status'] in {'verified','offloaded'},result.get('reason','Archive held')
            assert Path(result['projectPath']).resolve()==project and Path(result['manifestPath']).resolve()==mp
            m=C.read(mp)
            assert m['status']=='verified' and m['parts'] and all(p['status']=='verified' and p.get('remote_id') and p.get('verified_at') for p in m['parts'])
            assert set(result['remoteIds'])=={p['remote_id']for p in m['parts']}
            assert result['verifiedParts']==len(m['parts']) and result['releasedLocalBytes']>=0
            final=next(x for x in m['files'] if x['path']==m['publication']['video'])
            complete=bool(final.get('offloaded_at')) and not (project/final['path']).exists()
            if result['status']=='offloaded':assert m['cleanup']['performed']
            run['archive'].update(status='complete' if complete else 'verified',finishedAt=C.NOW().isoformat(),workerResult=str(folder/'result.json'),releasedLocalBytes=result['releasedLocalBytes'],finalOffloaded=complete,freeDiskGiB=round(shutil.disk_usage(C.WORK).free/1024**3,2));C.put(run)
            if c.get('archiveDerivedPressureOffloadEnabled') is True:
                try:
                    extra=release_derived_pressure(run,project,c,apply=True,archive_lock_held=True)
                    run['archive']['derivedPressureOffload']=extra
                    run['archive']['releasedLocalBytes']+=extra.get('releasedLocalBytes',0)
                    run['archive']['freeDiskGiB']=round(shutil.disk_usage(C.WORK).free/1024**3,2)
                    C.put(run)
                except (OSError,ValueError,KeyError,TypeError) as error:
                    # The normal archive remains completed. An additional hold
                    # is factual and never authorizes an upload retry/removal.
                    run['archive']['derivedPressureOffload']={'status':'HELD','reason':str(error)[:1500]}
                    C.put(run)
            return run['archive']
        except Exception as e:
            try:defer=record_cleanup_defer(run,project,mp,result,pre_worker_footprint=before_footprint,
                                         pre_worker_manifest_sha=before_manifest_sha)
            except (OSError,ValueError,KeyError,TypeError):defer=None
            if defer:
                try:defer=persist_cleanup_defer(run,project,mp,defer,folder)
                except (OSError,ValueError,KeyError,TypeError):defer=None
            if defer:
                run['archive'].update(status='cleanup_deferred',finishedAt=C.NOW().isoformat(),
                                      cleanupDeferred=defer,releasedLocalBytes=0,
                                      reason='Complete private archive verified; canonical guard was busy. Cleanup awaits the existing archive timer.')
                C.put(run)
                return run['archive']
            # Original files stay unless already fully verified; never re-upload unknown attempts.
            run['archive'].update(status='held',finishedAt=C.NOW().isoformat(),reason=str(e)[:1500]);C.put(run)
            C.notify('archive-'+run['id'],'attention','Verified storage maintenance needs attention. No duplicate archive upload will be attempted and unverified originals are retained.',reports=[str(C.ROOT/'runs'/run['id']/'run.json')])
            return run['archive']

if __name__=='__main__':
    try:result=run_archive()
    finally:C.status(persist=True)
    print(json.dumps(result,indent=2))
