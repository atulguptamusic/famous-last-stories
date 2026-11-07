"""Offline capability holds preserve attempts, scopes and release boundaries."""
import importlib.util
import tempfile
import types
import unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import Mock,patch

BASE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('capability_control',BASE/'scripts/control.py')
C=importlib.util.module_from_spec(spec);spec.loader.exec_module(C)


class ProductionCapabilityGuardTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.work=Path(temp.name);self.root=self.work/'reel-autopilot'
        for part in ('state','runs','requests','production'):(self.root/part).mkdir(parents=True)
        (self.root/'production/worker-prompt.md').write_text('Offline worker contract')
        self.clock=datetime(2026,10,5,12,0,tzinfo=timezone.utc)
        self.cfg={'enabled':True,'timezone':'America/New_York','displayTimezone':'Asia/Kolkata',
                  'producerQueueTarget':2,'minimumGapMinutes':105,'minFreeDiskMB':1500,
                  'maximumProductionAttemptsPerDay':12,'maxProductionMinutes':95,'maxReviewMinutes':20,
                  'maxDiskMBPerProject':350,'model':'offline-model','reasoningEffort':'high',
                  'reviewModel':'offline-review','reviewReasoningEffort':'high','targetDailyReels':8,'slots':['13:00']}
        self.calls=[];self.notices=Mock()
        for p in (patch.object(C,'ROOT',self.root),patch.object(C,'WORK',self.work),
                  patch.object(C,'NOW',lambda:self.clock),patch.object(C,'settings',lambda:self.cfg),
                  patch.object(C,'assert_enabled',lambda:self.cfg),patch.object(C,'notify',self.notices),
                  patch.object(C,'_production_resource_preflight',return_value=None),
                  patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=3*1024**3)),
                  patch.object(C,'worker',side_effect=self.worker),patch.object(C,'review_project')):
            p.start();self.addCleanup(p.stop)
        self.brief=self.root/'requests/focus-original.md';self.brief.write_text('Exact scoped editorial contract.');self.brief.chmod(0o600)
        self.focus={'schemaVersion':1,'kind':'owner_daily_editorial_focus','authorized':True,
                    'id':'beatles-20261005','artist':'The Beatles','displayTimezone':'Asia/Kolkata',
                    'dateLocal':'2026-10-05','startsAt':'2026-10-04T18:30:00Z','expiresAt':'2026-10-05T18:30:00Z',
                    'requestedAt':'2026-10-05T06:50:00Z','exactUserInstruction':'Beatles today.',
                    'briefPath':str(self.brief),'briefSha256':C.sha(self.brief)}
        self.focus_path=self.root/'state/daily-editorial-focus.json';C.write(self.focus_path,self.focus)
        self.result={'status':'BLOCKED','projectPath':'','videoPath':'','title':'','durationSeconds':0,
                     'videoSha256':'','blockedReasons':['AUDIO_PERCEPTION_UNAVAILABLE: Mandatory listening check cannot run; audio content omitted.'],
                     'reason':'Required audio check unavailable; no render or upload.'}

    def worker(self,prompt,out,log,*args,**kwargs):
        self.calls.append(Path(out))
        result=dict(self.result,provenance={'runId':Path(out).parent.name})
        C.write(out,result)
        return result

    def historical(self,model='offline-model',result=None,recorded=False,rid='20261005T104500Z'):
        run={'id':rid,'createdAt':'2026-10-05T10:45:00+00:00','status':'BLOCKED',
             'editorialFocus':self.focus.copy(),'productionAttempt':1,'productionWorkerGrantSeconds':5700}
        if recorded:run['producerModel']=model
        C.put(run);folder=self.root/'runs'/rid
        C.write(folder/'producer-result.json',result or self.result)
        (folder/'producer.log').write_text('OpenAI Codex v0.160.0\n--------\nworkdir: '+str(self.work)+'\nmodel: '+model+'\nprovider: openai\n'+('body\n'*1000))
        (folder/'producer.log').chmod(0o600)
        return run,folder

    def request(self,brief=None):
        brief=brief or self.brief
        request={'id':'explicit-beatles','artist':'The Beatles','requestedAt':'2026-10-05T11:55:00Z',
                 'exactUserInstruction':'Make the requested Beatles story.','status':'PENDING',
                 'briefPath':str(brief),'briefSha256':C.sha(brief)}
        path=self.root/'state/user-production-requests.json';C.write(path,{'schemaVersion':1,'requests':[request]})
        return path

    def test_historical_explicit_capability_failure_holds_without_run_or_attempt(self):
        run,folder=self.historical();before=(folder/'run.json').read_bytes()
        for _ in range(2):
            held=C.produce();self.assertEqual(held['status'],'PRODUCTION_CAPABILITY_HELD')
            self.assertEqual(held['sourceRunId'],run['id']);self.assertEqual(held['producerModel'],self.cfg['model'])
            self.assertEqual(held['producerResultSha256'],C.sha(folder/'producer-result.json'))
        self.assertEqual(self.calls,[]);self.assertEqual(len(C.runs()),1)
        self.assertEqual((folder/'run.json').read_bytes(),before)

    def test_new_failure_preserves_reasons_and_hash_bound_hold_then_stops_retry(self):
        first=C.produce();self.assertEqual(first['status'],'BLOCKED')
        self.assertEqual(first['producerModel'],self.cfg['model']);self.assertEqual(first['producerBlockedReasons'],self.result['blockedReasons'])
        self.assertEqual(first['producerCapabilityHold']['briefSha256'],self.focus['briefSha256'])
        self.clock=datetime(2026,10,5,12,15,tzinfo=timezone.utc)
        self.assertEqual(C.produce()['status'],'PRODUCTION_CAPABILITY_HELD')
        self.assertEqual(len(self.calls),1);self.assertEqual(len(C.runs()),1)

    def test_corrected_versioned_brief_releases_scope_without_resetting_history(self):
        _,folder=self.historical();before=(folder/'run.json').read_bytes()
        revised=self.root/'requests/focus-revised.md';revised.write_text('Different objectively supported source-first editorial scope.');revised.chmod(0o600)
        self.focus.update(briefPath=str(revised),briefSha256=C.sha(revised));C.write(self.focus_path,self.focus)
        run=C.produce();self.assertEqual(run['status'],'BLOCKED');self.assertEqual(len(self.calls),1)
        self.assertEqual(run['editorialFocus']['briefSha256'],C.sha(revised));self.assertEqual(len(C.runs()),2)
        self.assertEqual((folder/'run.json').read_bytes(),before);self.assertEqual(self.brief.read_text(),'Exact scoped editorial contract.')

    def test_different_producer_model_is_not_the_same_capability_scope(self):
        self.historical(model='other-model')
        self.assertEqual(C.produce()['status'],'BLOCKED');self.assertEqual(len(self.calls),1)

    def test_generic_quality_failure_and_quoted_capability_text_do_not_hold(self):
        generic=dict(self.result,blockedReasons=['Music clarity unresolved. Earlier example: AUDIO_PERCEPTION_UNAVAILABLE: not this result.'])
        self.historical(result=generic)
        self.assertEqual(C.produce()['status'],'BLOCKED');self.assertEqual(len(self.calls),1)

    def test_arbitrary_log_body_model_does_not_prove_legacy_model(self):
        _,folder=self.historical();(folder/'producer.log').write_text('No CLI header.\nmodel: offline-model\n')
        self.assertEqual(C.produce()['status'],'BLOCKED');self.assertEqual(len(self.calls),1)

    def test_unprotected_or_symlinked_legacy_evidence_is_not_an_inferred_hold(self):
        _,folder=self.historical();log=folder/'producer.log';actual=log.with_suffix('.real');log.rename(actual);log.symlink_to(actual)
        self.assertEqual(C._production_capability_guard(C.runs(),self.focus,self.cfg),None)
        log.unlink();actual.rename(log);log.chmod(0o666)
        self.assertEqual(C._production_capability_guard(C.runs(),self.focus,self.cfg),None)

    def test_changed_or_symlinked_durable_hold_result_fails_closed(self):
        first=C.produce();folder=self.root/'runs'/first['id'];result=folder/'producer-result.json'
        result.write_text('{}')
        self.clock=datetime(2026,10,5,12,15,tzinfo=timezone.utc)
        self.assertEqual(C.produce()['status'],'PRODUCTION_CAPABILITY_EVIDENCE_HELD')
        C.write(result,self.result);real=result.with_name('real-result.json');result.rename(real);result.symlink_to(real)
        self.assertEqual(C.produce()['status'],'PRODUCTION_CAPABILITY_EVIDENCE_HELD')
        self.assertEqual(len(self.calls),1);self.assertEqual(len(C.runs()),1)

    def test_malformed_saved_hold_or_nonobject_result_reports_hold_without_throwing(self):
        first=C.produce();folder=self.root/'runs'/first['id'];result=folder/'producer-result.json'
        first['producerCapabilityHold']={};C.put(first)
        self.clock=datetime(2026,10,5,12,15,tzinfo=timezone.utc)
        self.assertEqual(C.produce()['status'],'PRODUCTION_CAPABILITY_EVIDENCE_HELD')
        result.write_text('[]')
        self.assertEqual(C.produce()['status'],'PRODUCTION_CAPABILITY_EVIDENCE_HELD')
        self.assertEqual(C.status()['productionReadiness']['status'],'PRODUCTION_CAPABILITY_EVIDENCE_HELD')
        self.assertEqual(len(self.calls),1);self.assertEqual(len(C.runs()),1)

    def test_missing_reserved_model_does_not_erase_a_bound_capability_hold(self):
        first=C.produce();first.pop('producerModel');C.put(first)
        self.clock=datetime(2026,10,5,12,15,tzinfo=timezone.utc)
        self.assertEqual(C.produce()['status'],'PRODUCTION_CAPABILITY_EVIDENCE_HELD')
        self.assertEqual(len(self.calls),1);self.assertEqual(len(C.runs()),1)

    def test_simultaneous_mandatory_briefs_are_bound_as_one_exact_scope(self):
        run,folder=self.historical(recorded=True)
        additional={'id':'artist-only','artist':'The Beatles','briefSha256':'a'*64}
        run['artistFocus']=additional;C.put(run)
        evidence=C._producer_capability_evidence(run)
        self.assertEqual(evidence['briefSha256s'],sorted([self.focus['briefSha256'],'a'*64]))
        run['producerCapabilityHold']=evidence;C.put(run)
        combined=C._selection_capability_scope(None,self.focus,additional)
        self.assertEqual(C._production_capability_guard(C.runs(),combined,self.cfg)['status'],'PRODUCTION_CAPABILITY_HELD')
        self.assertIsNone(C._production_capability_guard(C.runs(),self.focus,self.cfg))
        changed=C._selection_capability_scope(None,self.focus,dict(additional,briefSha256='b'*64))
        self.assertIsNone(C._production_capability_guard(C.runs(),changed,self.cfg))
        changed=C._selection_capability_scope(None,dict(self.focus,briefSha256='c'*64),additional)
        self.assertIsNone(C._production_capability_guard(C.runs(),changed,self.cfg))

    def test_bound_combined_scope_cannot_silently_drop_its_persistent_brief(self):
        run,_=self.historical(recorded=True);additional={'id':'artist-only','artist':'The Beatles','briefSha256':'a'*64};run['artistFocus']=additional
        C.put(run);run['producerCapabilityHold']=C._producer_capability_evidence(run);run.pop('artistFocus');C.put(run)
        result=C._production_capability_guard(C.runs(),self.focus,self.cfg)
        self.assertEqual(result['status'],'PRODUCTION_CAPABILITY_EVIDENCE_HELD')
        original=C._selection_capability_scope(None,self.focus,additional)
        self.assertEqual(C._production_capability_guard(C.runs(),original,self.cfg)['status'],'PRODUCTION_CAPABILITY_EVIDENCE_HELD')
        run.pop('editorialFocus');C.put(run)
        self.assertEqual(C._production_capability_guard(C.runs(),original,self.cfg)['status'],'PRODUCTION_CAPABILITY_EVIDENCE_HELD')

    def test_pending_same_scope_request_is_not_reserved_or_consumed(self):
        self.historical();path=self.request();before=path.read_bytes()
        self.assertEqual(C.produce()['status'],'PRODUCTION_CAPABILITY_HELD')
        self.assertEqual(path.read_bytes(),before);self.assertEqual(self.calls,[])

    def test_explicit_different_request_retains_priority_over_held_focus(self):
        self.historical();brief=self.root/'requests/explicit-other.md';brief.write_text('Different specific Beatles story.');brief.chmod(0o600);path=self.request(brief)
        run=C.produce();self.assertEqual(run['status'],'BLOCKED');self.assertEqual(len(self.calls),1)
        self.assertNotIn('editorialFocus',run);self.assertEqual(run['productionRequest']['briefSha256'],C.sha(brief))
        self.assertEqual(C.read(path)['requests'][0]['status'],'BLOCKED')

    def test_expired_focus_unscoped_production_queue_cap_and_saved_priority_are_unchanged(self):
        run,folder=self.historical();self.clock=datetime(2026,10,5,18,30,tzinfo=timezone.utc)
        self.brief.unlink();self.assertEqual(C.produce()['status'],'BLOCKED');self.assertEqual(len(self.calls),1)
        self.assertNotIn('editorialFocus',C.runs()[-1])
        self.clock=datetime(2026,10,5,12,0,tzinfo=timezone.utc);self.brief.write_text('Exact scoped editorial contract.');self.brief.chmod(0o600)
        for n in (1,2):C.put({'id':f'20261005T0{n}0000Z','status':'READY','createdAt':'2026-10-05T05:00:00+00:00'})
        self.assertEqual(C.produce()['status'],'QUEUE_SUFFICIENT')
        for p in (self.root/'runs').glob('20261005T0?0000Z/run.json'):p.unlink()
        run['produceResumeRequested']=True;C.put(run)
        with patch.object(C,'_resume_production_locked',return_value={'status':'OFFLINE_RESUME'}) as resume:
            self.assertEqual(C.produce()['status'],'OFFLINE_RESUME');resume.assert_called_once()

    def test_readiness_status_is_read_only_and_reports_active_hold_or_unknown(self):
        self.historical();before={p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        out=C.status();self.assertEqual(out['productionReadiness']['status'],'PRODUCTION_CAPABILITY_HELD')
        self.assertEqual(before,{p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()});self.notices.assert_not_called()
        self.focus_path.write_text('{malformed')
        self.assertEqual(C.status()['productionReadiness']['status'],'READINESS_UNKNOWN');self.notices.assert_not_called()

    def test_paused_and_active_readiness_preserve_next_selection_hold(self):
        self.historical();self.cfg['enabled']=False
        out=C._production_readiness(self.cfg,C.runs());self.assertEqual(out['status'],'PAUSED')
        self.assertEqual(out['capabilityHold']['status'],'PRODUCTION_CAPABILITY_HELD')
        self.cfg['enabled']=True
        C.put({'id':'20261005T115000Z','status':'PRODUCING','createdAt':'2026-10-05T11:50:00+00:00'})
        out=C._production_readiness(self.cfg,C.runs());self.assertEqual(out['status'],'ACTIVE_WORKER')
        self.assertEqual(out['capabilityHold']['status'],'PRODUCTION_CAPABILITY_HELD');self.notices.assert_not_called()


if __name__=='__main__':unittest.main()
