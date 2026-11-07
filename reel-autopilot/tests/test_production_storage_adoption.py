"""Offline resource selection and exact incomplete-project adoption guards."""
import importlib.util
import json
import os
import tempfile
import types
import unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('storage_adoption_control',BASE/'scripts/control.py')
C=importlib.util.module_from_spec(spec);spec.loader.exec_module(C)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.work=Path(self.temp.name);self.root=self.work/'reel-autopilot'
        for name in ('runs','state','config','storage','production'):(self.root/name).mkdir(parents=True)
        self.clock=datetime(2026,10,7,20,30,tzinfo=timezone.utc)
        self.cfg={'timezone':'America/New_York','producerQueueTarget':2,'minFreeDiskMB':1500,
                  'maxDiskMBPerProject':350,'maximumProductionAttemptsPerDay':12,'maxProductionMinutes':95,
                  'maxReviewMinutes':20,'model':'offline','reasoningEffort':'high','enabled':True}
        self.calls=[]
        for p in (patch.object(C,'ROOT',self.root),patch.object(C,'WORK',self.work),patch.object(C,'NOW',lambda:self.clock),
                  patch.object(C,'assert_enabled',lambda:self.cfg),patch.object(C,'settings',lambda:self.cfg),
                  patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=4*1024**3)),
                  patch.object(C,'notify',lambda *a,**k:None),patch.object(C,'worker',side_effect=lambda *a,**k:self.calls.append(a))):
            p.start();self.addCleanup(p.stop)

    def save(self,path,data):
        C.write(path,data);Path(path).chmod(0o600)

    def library(self):
        p=self.root/'storage/library-config.json'
        self.save(p,{'schema_version':1,'authorized':True,'enabled':True,'workspace':str(self.work),'disk_reserve_bytes':2000*1024**2})
        return p


class ProductionDiskTests(Fixture):
    def test_library_reserve_and_project_budget_are_checked_before_allocating_run(self):
        self.library()
        with patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=2100*1024**2)):
            result=C.produce();readiness=C._production_readiness(self.cfg,[])
        self.assertEqual(result['status'],'LOW_DISK');self.assertEqual(readiness['status'],'LOW_DISK')
        self.assertEqual(result['minimumFreeBytes'],2350*1024**2)
        self.assertEqual(list((self.root/'runs').iterdir()),[]);self.assertEqual(self.calls,[])

    def test_malformed_active_library_configuration_consumes_no_attempt(self):
        p=self.library();d=C.read(p);d['disk_reserve_bytes']=True;self.save(p,d)
        self.assertEqual(C.produce()['status'],'PRODUCTION_STORAGE_CONFIG_HELD')
        self.assertEqual(list((self.root/'runs').iterdir()),[]);self.assertEqual(self.calls,[])

    def test_symlink_library_configuration_fails_closed(self):
        p=self.library();outside=self.work/'outside.json';p.rename(outside);p.symlink_to(outside)
        self.assertEqual(C.produce()['status'],'PRODUCTION_STORAGE_CONFIG_HELD')
        self.assertEqual(self.calls,[])

    def test_library_workspace_change_fails_closed(self):
        p=self.library();d=C.read(p);d['workspace']=str(self.work/'other');self.save(p,d)
        self.assertEqual(C.produce()['status'],'PRODUCTION_STORAGE_CONFIG_HELD')

    def test_configuration_minimum_can_raise_but_never_lower_effective_guard(self):
        self.library();self.cfg['minFreeDiskMB']=2500
        self.assertEqual(C._production_disk_budget(self.cfg)['minimumFreeBytes'],2500*1024**2)
        self.cfg['minFreeDiskMB']=1
        self.assertEqual(C._production_disk_budget(self.cfg)['minimumFreeBytes'],2350*1024**2)

    def test_unconfigured_library_keeps_original_disk_minimum(self):
        self.assertEqual(C._production_disk_budget(self.cfg)['minimumFreeBytes'],1500*1024**2)

    def test_existing_repair_reserves_only_remaining_owned_project_budget(self):
        p=self.library();d=C.read(p);d['disk_reserve_bytes']=10*1024**2;self.save(p,d)
        self.cfg.update(minFreeDiskMB=1,maxDiskMBPerProject=1)
        rid='20261007T010101Z';project=self.work/('remotion-auto-fixture-'+rid);project.mkdir()
        (project/'retained.mp4').write_bytes(b'x'*(700*1024))
        (project/'node_modules').mkdir();(project/'node_modules/dependency.bin').write_bytes(b'x'*1024**2)
        run={'id':rid,'status':'BLOCKED','createdAt':'2026-10-07T12:00:00+00:00','projectPath':str(project),'repairRequested':True}
        self.save(self.root/'runs'/rid/'run.json',run)
        allocated=C._production_project_allocated_bytes(project);self.assertEqual(allocated,700*1024)
        budget=C._production_disk_budget(self.cfg,project)
        self.assertEqual(budget['remainingProjectBudgetBytes'],1024**2-allocated)
        free=10*1024**2+400*1024
        with patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=free)):
            self.assertEqual(C._production_readiness(self.cfg,[run])['status'],'SAME_RUN_REPAIR_PENDING')
            self.assertEqual(C._require_production_disk(self.cfg,project)['freeBytes'],free)
            with self.assertRaises(AssertionError):C._require_production_disk(self.cfg)

    def test_new_explicit_request_does_not_borrow_pending_repairs_disk_budget(self):
        self.library();project=self.work/'remotion-auto-existing';project.mkdir()
        records=[{'status':'BLOCKED','repairRequested':True,'projectPath':str(project)}]
        self.save(self.root/'state/user-production-requests.json',{'schemaVersion':1,'requests':[{'id':'pending','status':'PENDING'}]})
        self.assertIsNone(C._pending_repair_project(records))

    def test_existing_project_cannot_count_external_symlink_bytes(self):
        self.library();project=self.work/'remotion-auto-existing';project.mkdir()
        outside=self.work/'outside.bin';outside.write_bytes(b'x'*4096);(project/'borrowed.mp4').symlink_to(outside)
        with self.assertRaisesRegex(AssertionError,'symlinks'):C._production_disk_budget(self.cfg,project)

    def process_fixture(self,argv,cwd=None):
        root=self.work/'fake-proc';process=root/'100101';process.mkdir(parents=True)
        (process/'cmdline').write_bytes(b'\0'.join(a.encode()for a in argv)+b'\0')
        if cwd is not None:(process/'cwd').symlink_to(cwd)
        return root

    def test_unrelated_protected_systemd_cwd_is_not_required(self):
        project=self.work/'remotion-auto-fixture';project.mkdir()
        proc=self.process_fixture(['/usr/lib/systemd/systemd','--user'])
        run={'id':'20261007T010101Z','producerPhase':{'serviceMainPID':333333}}
        result=C._blocked_project_process_snapshot(project,run,proc)
        self.assertTrue(result['stoppedProducerAndProjectProcesses'])

    def test_project_capable_process_unreadable_cwd_still_fails_closed(self):
        project=self.work/'remotion-auto-fixture';project.mkdir()
        proc=self.process_fixture(['/usr/bin/python3','worker.py'])
        run={'id':'20261007T010101Z','producerPhase':{'serviceMainPID':333333}}
        with self.assertRaisesRegex(AssertionError,'existing project process'):C._blocked_project_process_snapshot(project,run,proc)

    def test_node_with_exact_project_cwd_is_an_active_worker(self):
        project=self.work/'remotion-auto-fixture';project.mkdir()
        proc=self.process_fixture(['/usr/bin/node','render.js'],project)
        run={'id':'20261007T010101Z','producerPhase':{'serviceMainPID':333333}}
        with self.assertRaisesRegex(AssertionError,'worker remains active'):C._blocked_project_process_snapshot(project,run,proc)

    def test_other_mount_namespace_cwd_is_read_without_host_resolution(self):
        project=self.work/'remotion-auto-fixture';project.mkdir()
        proc=self.process_fixture(['/usr/bin/node','unrelated-service.js'],'/home/node-does-not-exist-in-host')
        run={'id':'20261007T010101Z','producerPhase':{'serviceMainPID':333333}}
        self.assertTrue(C._blocked_project_process_snapshot(project,run,proc)['stoppedProducerAndProjectProcesses'])

    def test_direct_repair_low_disk_does_not_consume_its_one_attempt(self):
        self.library();rid='20261007T010101Z';project=self.work/('remotion-auto-fixture-'+rid);project.mkdir()
        run={'id':rid,'status':'BLOCKED','createdAt':'2026-10-07T12:00:00+00:00','projectPath':str(project),'failure':'Fixture repair'}
        self.save(self.root/'runs'/rid/'run.json',run);before=(self.root/'runs'/rid/'run.json').read_bytes()
        with patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=2100*1024**2)),self.assertRaisesRegex(AssertionError,'headroom unavailable'):
            C.repair_existing(rid)
        self.assertEqual((self.root/'runs'/rid/'run.json').read_bytes(),before);self.assertEqual(self.calls,[])


class BlockedProjectAdoptionTests(Fixture):
    def setUp(self):
        super().setUp();self.rid=C.BLOCKED_PROJECT_ADOPTION_RUN
        self.folder=self.root/'runs'/self.rid;self.folder.mkdir()
        self.project=self.work/('remotion-auto-beatles-ringo-elvis-shake-'+self.rid)
        for name in ('output','qa','research','src','public/source'):(self.project/name).mkdir(parents=True)
        for name in ('output/reel.mp4','output/cover.jpg','qa/final-contact.jpg','qa/inspect-opening.jpg','qa/inspect-middle.jpg','qa/inspect-ending.jpg'):
            (self.project/name).write_bytes(name.encode());(self.project/name).chmod(0o600)
        self.video=self.project/'output/reel.mp4';self.cover=self.project/'output/cover.jpg'
        qa={'technical':'qa/export-verification.json','browser':'qa/browser-playback.json','source':'qa/source-audit.json',
            'audio':'qa/speech-verification.json','captionFit':'qa/caption-layout.json','style':'qa/style-validation.json','visual':'qa/visual-review.json'}
        for path in qa.values():self.save(self.project/path,{'status':'BLOCKED' if 'style' in path or 'source' in path else 'PASS'})
        for path in ('research/source-map.json','research/final-edit-plan.json','src/timeline.json','src/caption-pages.json','qa/production-provenance.json','output/post-draft.json'):
            self.save(self.project/path,{'fixture':'truthful incomplete producer evidence'})
        self.save(self.project/'research/autopilot-topic.json',{'artistTerms':['The Beatles']})
        source=self.project/'public/source/source.mp4';source.write_bytes(b'Exact retained source');source.chmod(0o600)
        self.save(self.project/'research/sources.json',{'sources':[{'file':str(source),'sha256':C.sha(source)}]})
        self.delivery={'status':'BLOCKED','published':False,'producerQAComplete':False,'projectPath':str(self.project),
                       'video':str(self.video),'sha256':C.sha(self.video),'bytes':self.video.stat().st_size,
                       'cover':str(self.cover),'coverSha256':C.sha(self.cover),'qa':qa,'sources':'research/sources.json',
                       'draftMetadata':'output/post-draft.json','title':'Exact Ringo retained reel','durationSeconds':26.4}
        self.save(self.project/'delivery.json',self.delivery)
        self.result={'status':'BLOCKED','projectPath':str(self.project),'videoPath':str(self.video),
                     'videoSha256':C.sha(self.video),'title':self.delivery['title'],'durationSeconds':26.4,
                     'blockedReasons':['ACTUAL_SHOT_ACCOUNTING_INCOMPLETE'],'reason':'Producer QA incomplete'}
        self.save(self.folder/'producer-result.json',self.result)
        os.utime(self.folder/'producer-result.json',(self.clock.timestamp()-1,self.clock.timestamp()-1))
        self.focus={'id':'beatles-only','artist':'The Beatles','focusSha256':'a'*64,'briefSha256':'b'*64}
        self.run={'id':self.rid,'status':'BLOCKED','createdAt':'2026-10-07T11:15:01+00:00','updatedAt':self.clock.isoformat(),
                  'productionAttempt':1,'productionWorkerGrantSeconds':5700,'producerModel':'offline','artistFocus':self.focus,
                  'producerPhase':{'runId':self.rid,'phase':'production_worker','serviceMainPID':123456},
                  'producerPhaseActive':False,'producerBlockedReasons':self.result['blockedReasons'],'failure':self.result['reason']}
        self.save(self.folder/'run.json',self.run)
        self.save(self.root/'config/authorization.json',{'fixture':'unchanged standing scope'})
        self.request_path=self.root/'state/blocked-project-adoptions'/f'{self.rid}.json'
        self.request={'schemaVersion':1,'kind':'owner_blocked_project_adoption','authorized':True,'runId':self.rid,
                      'projectPath':str(self.project),'exactUserInstruction':C.BLOCKED_PROJECT_ADOPTION_INSTRUCTION,
                      'requestedAt':(self.clock-timedelta(minutes=1)).isoformat(),'expiresAt':(self.clock+timedelta(hours=1)).isoformat(),
                      'runSha256':C.sha(self.folder/'run.json'),'producerResultSha256':C.sha(self.folder/'producer-result.json'),
                      'deliverySha256':C.sha(self.project/'delivery.json'),'videoSha256':C.sha(self.video),
                      'authorizationSha256':C.sha(self.root/'config/authorization.json'),'artistFocusSha256':self.focus['focusSha256'],
                      'evidenceSha256':C._blocked_project_evidence(self.project),'maximumAdoptions':1,'requestSameRunRepair':True,
                      'allowPublication':False,'qualityExceptionUsed':False}
        self.save(self.request_path,self.request)
        for p in (patch.object(C,'_owner_artist_focus',return_value=(self.focus,'unchanged owner brief')),
                  patch.object(C,'_blocked_project_process_snapshot',return_value={'activeProjectProcesses':[],'stoppedProducerAndProjectProcesses':True})):
            p.start();self.addCleanup(p.stop)

    def invoke(self):return C.adopt_blocked_project(self.rid,self.request_path)

    def assert_refused(self):
        before=(self.folder/'run.json').read_bytes()
        with self.assertRaises((AssertionError,KeyError,ValueError)):self.invoke()
        self.assertEqual((self.folder/'run.json').read_bytes(),before)
        self.assertFalse((self.folder/'blocked-project-adoption-audit.json').exists());self.assertEqual(self.calls,[])

    def change_run(self,**values):
        self.run.update(values);self.save(self.folder/'run.json',self.run)
        self.request['runSha256']=C.sha(self.folder/'run.json');self.save(self.request_path,self.request)

    def test_adoption_preserves_blocked_history_and_only_queues_one_existing_repair(self):
        ledger=[{'id':'other','at':'2026-10-07T18:14:00+00:00'}];self.save(self.root/'state/publications.json',ledger)
        before=(self.root/'state/publications.json').read_bytes();result=self.invoke();saved=C.read(self.folder/'run.json')
        self.assertEqual(saved['status'],'BLOCKED');self.assertTrue(saved['repairRequested']);self.assertEqual(saved['projectPath'],str(self.project))
        for k,v in self.run.items():self.assertEqual(saved[k],v)
        self.assertNotIn('repairAttempts',saved);self.assertNotIn('readyAt',saved);self.assertEqual(self.calls,[])
        self.assertFalse(result['workerStarted']);self.assertFalse(result['publicationAuthorized'])
        self.assertEqual((self.root/'state/publications.json').read_bytes(),before)
        audit=C.read(self.folder/'blocked-project-adoption-audit.json');self.assertEqual(audit['originalRun'],self.run)
        self.assertFalse(audit['producerQAComplete']);self.assertEqual(audit['networkActions'],0)
        self.assertEqual((self.folder/'blocked-project-adoption-audit.json').stat().st_mode&0o777,0o600)
        self.assertEqual(saved['adoptedBlockedProject']['auditSha256'],C.sha(self.folder/'blocked-project-adoption-audit.json'))

    def test_changed_result_is_refused(self):
        d=dict(self.result,reason='changed result');self.save(self.folder/'producer-result.json',d);self.assert_refused()

    def test_changed_video_is_refused(self):
        self.video.write_bytes(b'changed retained media');self.assert_refused()

    def test_changed_secondary_qa_is_refused(self):
        self.save(self.project/'qa/caption-layout.json',{'status':'changed evidence'});self.assert_refused()

    def test_changed_shared_source_is_refused(self):
        source=self.project/'public/source/source.mp4';source.write_bytes(b'changed source');self.assert_refused()

    def test_existing_active_worker_is_refused(self):
        self.change_run(producerPhaseActive=True);self.assert_refused()

    def test_other_active_worker_is_refused(self):
        self.save(self.root/'runs/20261007T123456Z/run.json',{'id':'20261007T123456Z','status':'PRODUCING'});self.assert_refused()

    def test_publication_receipt_is_refused(self):
        self.change_run(receipt={'facebook':'existing'});self.assert_refused()

    def test_ledger_reservation_is_refused(self):
        self.save(self.root/'state/publications.json',[{'id':self.rid,'projectPath':str(self.project)}]);self.assert_refused()

    def test_story_attempt_is_refused(self):
        self.save(self.folder/'facebook-stories/attempt.json',{'already':'attempted'});self.assert_refused()

    def test_archive_attempt_is_refused(self):
        self.save(self.root/'storage/archives'/self.project.name/'manifest.json',{'already':'attempted'});self.assert_refused()

    def test_project_process_hold_preserves_unbound_run(self):
        with patch.object(C,'_blocked_project_process_snapshot',side_effect=AssertionError('Project worker remains active')):self.assert_refused()

    def test_group_writable_retained_artifact_is_refused(self):
        (self.project/'qa/caption-layout.json').chmod(0o664);self.assert_refused()

    def test_previous_repair_is_refused(self):
        self.change_run(repairAttempts=1);self.assert_refused()

    def test_previous_resume_is_refused(self):
        self.change_run(produceResumeReservation={'already':'consumed'});self.assert_refused()

    def test_changed_owner_scope_is_refused(self):
        self.save(self.root/'config/authorization.json',{'changed':'scope'});self.assert_refused()

    def test_expired_request_is_refused(self):
        self.request['expiresAt']=self.clock.isoformat();self.save(self.request_path,self.request);self.assert_refused()

    def test_wrong_exact_owner_instruction_is_refused(self):
        self.request['exactUserInstruction']='unrelated old user message';self.save(self.request_path,self.request);self.assert_refused()

    def test_symlink_or_shared_request_is_refused(self):
        other=self.root/'state/copied-request.json';os.link(self.request_path,other);self.assert_refused()

    def test_low_disk_does_not_consume_adoption(self):
        self.library()
        with patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=2100*1024**2)):self.assert_refused()

    def test_repeated_adoption_is_refused_even_after_request_rebinding(self):
        self.invoke();before=(self.folder/'run.json').read_bytes()
        self.request['runSha256']=C.sha(self.folder/'run.json');self.save(self.request_path,self.request)
        with self.assertRaises(AssertionError):self.invoke()
        self.assertEqual((self.folder/'run.json').read_bytes(),before);self.assertEqual(self.calls,[])

    def test_crash_after_immutable_audit_cannot_replay_adoption(self):
        with patch.object(C,'put',side_effect=RuntimeError('Offline crash after audit')):
            with self.assertRaises(RuntimeError):self.invoke()
        self.assertTrue((self.folder/'blocked-project-adoption-audit.json').exists())
        with self.assertRaisesRegex(AssertionError,'already consumed'):self.invoke()
        self.assertNotIn('projectPath',C.read(self.folder/'run.json'))

    def test_audit_is_present_before_binding_the_run(self):
        original=C.put
        def checked(run):
            self.assertTrue((self.folder/'blocked-project-adoption-audit.json').is_file());original(run)
        with patch.object(C,'put',side_effect=checked):self.invoke()


if __name__=='__main__':unittest.main()
