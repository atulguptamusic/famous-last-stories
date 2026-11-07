"""Persistent artist constraints through offline canonical production/publication."""
import importlib.util
import json
import sys
import types
import unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import Mock,patch

BASE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('artist_focus_daily_fixture',BASE/'tests/test_daily_editorial_focus.py')
F=importlib.util.module_from_spec(spec);spec.loader.exec_module(F)
C=F.C


class OwnerArtistFocusTests(unittest.TestCase):
    setUp=F.DailyEditorialFocusTests.setUp
    worker=F.DailyEditorialFocusTests.worker
    ready=F.DailyEditorialFocusTests.ready
    explicit_request=F.DailyEditorialFocusTests.explicit_request
    focus=F.DailyEditorialFocusTests.focus

    def persistent(self,**changes):
        self.artist_override='The Beatles'
        brief=self.root/'requests/beatles-only.md';brief.write_text('Beatles only. Research, professional scripts and source-supported hook through payoff.');brief.chmod(0o600)
        focus={'schemaVersion':1,'kind':'owner_artist_focus','authorized':True,'id':'beatles-only',
               'artist':'The Beatles','requestedAt':'2026-10-05T06:40:00Z','exactUserInstruction':'Focus on Beatles only; professional storytelling.',
               'briefPath':str(brief),'briefSha256':C.sha(brief)}
        focus.update(changes);self.path=self.root/'state/owner-artist-focus.json';C.write(self.path,focus)
        return focus

    def project_run(self,rid,artist,status='READY'):
        project=self.work/('remotion-auto-fixture-'+rid);(project/'research').mkdir(parents=True)
        C.write(project/'research/autopilot-topic.json',{'artistTerms':[artist]})
        run={'id':rid,'status':status,'createdAt':'2026-10-05T05:00:00+00:00','projectPath':str(project),'videoSha256':'fixture'}
        C.put(run);return run,project

    def test_persistent_focus_survives_midnight_and_binds_full_worker_context(self):
        focus=self.persistent();before=self.path.read_bytes();self.clock=datetime(2026,10,6,6,50,tzinfo=timezone.utc)
        run=C.produce();self.assertEqual(run['status'],'READY');self.assertEqual(run['artistFocus']['artist'],'The Beatles')
        context,minutes=self.calls[0];self.assertEqual(minutes,95)
        self.assertEqual(context['artistFocus'],run['artistFocus']);self.assertEqual(context['approvedProductionBrief'],Path(focus['briefPath']).read_text())
        self.assertEqual(context['approvedArtistFocusBrief'],context['approvedProductionBrief']);self.assertEqual(self.path.read_bytes(),before)
        self.assertNotIn('editorialFocus',run)

    def test_matching_explicit_request_keeps_priority_and_only_existing_extra_queue_path(self):
        self.persistent();queue=self.explicit_request();data=C.read(queue);data['requests'][0]['artist']='The Beatles';C.write(queue,data)
        self.ready();self.ready('20261005T053000Z');run=C.produce()
        self.assertEqual(run['status'],'READY');self.assertIn('productionRequest',run);self.assertIn('artistFocus',run)
        self.assertEqual(self.calls[0][0]['approvedProductionBrief'],'Explicit Prince story.')
        self.assertIn('Beatles only',self.calls[0][0]['approvedArtistFocusBrief']);self.assertEqual(len(C.runs()),3)

    def test_other_artist_explicit_request_is_held_without_consumption(self):
        self.persistent();queue=self.explicit_request();before=queue.read_bytes()
        self.assertEqual(C.produce()['status'],'ARTIST_FOCUS_HELD');self.assertEqual(queue.read_bytes(),before)
        self.assertEqual(C.runs(),[]);self.assertEqual(self.calls,[])

    def test_conflicting_daily_artist_cannot_override_persistent_scope(self):
        self.persistent();persistent_path=self.path
        F.DailyEditorialFocusTests.focus(self,artist='Prince');self.path=persistent_path
        self.assertEqual(C.produce()['status'],'ARTIST_FOCUS_HELD');self.assertEqual(self.calls,[])

    def test_missing_hash_changed_brief_and_future_or_expiring_focus_fail_closed(self):
        for changes in ({'schemaVersion':True},{'authorized':False},{'kind':'daily'}, {'artist':''},
                        {'requestedAt':'2026-10-05T07:00:00Z'},{'requestedAt':'2026-10-05T06:40:00'},
                        {'expiresAt':'2026-10-06T18:30:00Z'},{'briefSha256':'bad'}):
            self.persistent(**changes);self.assertEqual(C.produce()['status'],'ARTIST_FOCUS_HELD')
        focus=self.persistent();Path(focus['briefPath']).write_text('Changed')
        self.assertEqual(C.produce()['status'],'ARTIST_FOCUS_HELD');self.assertEqual(self.calls,[])

    def test_symlink_or_group_writable_focus_and_brief_are_held(self):
        focus=self.persistent();real=self.path.with_name('real-focus.json');self.path.rename(real);self.path.symlink_to(real)
        self.assertEqual(C.produce()['status'],'ARTIST_FOCUS_HELD');self.path.unlink();self.persistent();self.path.chmod(0o666)
        self.assertEqual(C.produce()['status'],'ARTIST_FOCUS_HELD');self.path.chmod(0o600)
        brief=Path(focus['briefPath']);real_brief=brief.with_name('real-brief.md');brief.rename(real_brief);brief.symlink_to(real_brief)
        self.assertEqual(C.produce()['status'],'ARTIST_FOCUS_HELD');self.assertEqual(self.calls,[])

    def test_persistent_focus_does_not_expand_queue_or_reset_attempt_cap(self):
        self.persistent();self.ready();self.ready('20261005T053000Z')
        self.assertEqual(C.produce()['status'],'QUEUE_SUFFICIENT');self.cfg['maximumProductionAttemptsPerDay']=1
        self.assertEqual(C.produce()['status'],'QUEUE_SUFFICIENT');self.assertEqual(self.calls,[])
        (self.root/'runs/20261005T053000Z/run.json').unlink()
        self.assertEqual(C.produce()['status'],'DAILY_PRODUCTION_BOUND')

    def test_wrong_artist_blocks_before_independent_review(self):
        self.persistent();self.artist_override='Queen';run=C.produce()
        self.assertEqual(run['status'],'BLOCKED');self.assertIn('exact requested artist',run['failure']);self.assertEqual(self.reviews,[])

    def test_bound_review_keeps_original_brief_after_current_focus_changes(self):
        focus=self.persistent()
        def delayed_review(run,c):
            self.path.write_text('Current selection may change; original reserved brief stays bound.')
            return F.REAL_REVIEW(run,c)
        validation=types.SimpleNamespace(validate=lambda *args:{'status':'READY_TO_PUBLISH','blockedReasons':[]})
        real_module=C.module
        def review_module(name,path):
            self.assertEqual(C.ROOT,self.root)
            if name=='fls_validation':
                self.assertEqual(Path(path),self.root/'production/validate.py')
                return validation
            return real_module(name,path)
        with patch.object(C,'review_project',side_effect=delayed_review),patch.object(C,'module',side_effect=review_module):run=C.produce()
        self.assertEqual(run['status'],'READY');context=self.review_contexts[0]
        self.assertEqual(context['artistFocus'],run['artistFocus']);self.assertEqual(context['approvedProductionBrief'],Path(focus['briefPath']).read_text())

    def test_bound_review_rejects_original_brief_tampering(self):
        focus=self.persistent()
        def changed_review(run,c):
            Path(focus['briefPath']).write_text('Changed original brief');return F.REAL_REVIEW(run,c)
        with patch.object(C,'review_project',side_effect=changed_review):run=C.produce()
        self.assertEqual(run['status'],'BLOCKED');self.assertIn('changed before review',run['failure']);self.assertEqual(self.review_contexts,[])

    def test_unstarted_wrong_artist_publication_preserves_ready_and_ledger(self):
        self.persistent();run,_=self.project_run('20261005T050000Z','Sting');before=(self.root/'runs'/run['id']/'run.json').read_bytes()
        C.write(self.root/'state/publications.json',[]);ledger=(self.root/'state/publications.json').read_bytes()
        with patch.object(C,'_queued_owner_publication',return_value=None),patch.object(C,'_pending_story',return_value=None),patch.object(C,'due_slot',return_value='offline-slot'),patch.object(C,'module') as module:
            result=C.publish();self.assertEqual(result['status'],'ARTIST_FOCUS_HELD');module.assert_not_called()
        self.assertEqual((self.root/'runs'/run['id']/'run.json').read_bytes(),before)
        self.assertEqual((self.root/'state/publications.json').read_bytes(),ledger)

    def test_later_matching_ready_item_can_publish_without_changing_wrong_artist(self):
        self.persistent();first,_=self.project_run('20261005T050000Z','Sting');second,_=self.project_run('20261005T053000Z','The Beatles')
        before=(self.root/'runs'/first['id']/'run.json').read_bytes()
        publish=Mock(return_value={'status':'PUBLISHED_VERIFIED','facebook':'https://example.test/fb','youtube':'https://example.test/yt'})
        pub=types.SimpleNamespace(pre_reservation_runtime=lambda project:{'status':'PASS'},publish_project=publish)
        with patch.object(C,'_queued_owner_publication',return_value=None),patch.object(C,'_pending_story',return_value=None),patch.object(C,'due_slot',return_value='offline-slot'),patch.object(C,'module',return_value=pub):result=C.publish()
        self.assertEqual(result['id'],second['id']);self.assertEqual(result['status'],'PUBLISHED_VERIFIED')
        self.assertEqual((self.root/'runs'/first['id']/'run.json').read_bytes(),before)
        self.assertEqual([r['id'] for r in C.publications()],[second['id']]);publish.assert_called_once()

    def test_saved_other_artist_repair_is_held_before_worker(self):
        self.persistent();run,_=self.project_run('20261005T050000Z','Sting',status='BLOCKED')
        with self.assertRaisesRegex(AssertionError,'exact requested artist'):C._unpublished_repair_run(run['id'])
        self.assertEqual(self.calls,[])

    def test_immediate_owner_and_queued_owner_routes_cannot_override_artist_focus(self):
        def load(name,file):
            s=importlib.util.spec_from_file_location(name,BASE/'tests'/file);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
        owner=load('artist_owner_fixture','test_owner_post.py')
        immediate=load('artist_immediate_fixture','test_immediate_publication.py')
        def activate(fixture,control,project):
            brief=fixture.root/'requests/beatles-only.md';brief.parent.mkdir(exist_ok=True);brief.write_text('Beatles only, professional source-supported story.');brief.chmod(0o600)
            control.write(fixture.root/'state/owner-artist-focus.json',{'schemaVersion':1,'kind':'owner_artist_focus','authorized':True,'id':'beatles-only','artist':'The Beatles','requestedAt':fixture.clock.isoformat(),'exactUserInstruction':'Beatles only.','briefPath':str(brief),'briefSha256':control.sha(brief)})
            control.write(project/'research/autopilot-topic.json',{'artistTerms':['Sting']})
        for route in ('immediate','owner','queued'):
            with self.subTest(route=route):
                fixture=(immediate.ImmediatePublicationTests if route=='immediate' else owner.OwnerPostTests)('runTest');fixture.setUp()
                try:
                    control=immediate.C if route=='immediate' else owner.C
                    if route=='immediate':run=fixture.saved();project=fixture.project;request=None
                    elif route=='owner':run,project,approval=fixture.record();request=None
                    else:run,project,approval,request=fixture.queued_record()
                    activate(fixture,control,project);path=fixture.root/'runs'/run['id']/'run.json';before=path.read_bytes();ledger=control.publications()
                    request_before=request.read_bytes() if request else None
                    result=fixture.post() if route=='immediate' else control.owner_post(run['id'],str(approval)) if route=='owner' else control.publish()
                    self.assertEqual(result['status'],'ARTIST_FOCUS_HELD');self.assertEqual(path.read_bytes(),before);self.assertEqual(control.publications(),ledger)
                    if request:self.assertEqual(request.read_bytes(),request_before)
                    (fixture.publish_project if route=='immediate' else fixture.publisher).assert_not_called()
                finally:fixture.doCleanups()

    def test_already_started_and_public_runs_ignore_new_constraint(self):
        self.persistent();run,_=self.project_run('20261005T050000Z','Sting',status='PUBLISHING')
        self.assertIsNone(C._artist_focus_publication_hold(run));run['status']='PUBLISHED_VERIFIED'
        self.path.write_text('{malformed');self.assertIsNone(C._artist_focus_publication_hold(run))

    def test_missing_topic_or_malformed_active_input_prevents_publication(self):
        self.persistent();run,project=self.project_run('20261005T050000Z','Sting')
        (project/'research/autopilot-topic.json').unlink()
        self.assertEqual(C._artist_focus_publication_hold(run)['status'],'ARTIST_FOCUS_HELD')
        self.path.write_text('{malformed');self.assertEqual(C._artist_focus_publication_hold(run)['status'],'ARTIST_FOCUS_HELD')

    def test_readonly_status_exposes_constraint_eligible_queue_and_deferred_count(self):
        self.persistent();self.project_run('20261005T050000Z','The Beatles');self.project_run('20261005T053000Z','Sting')
        self.project_run('20261005T054000Z','Mark Knopfler',status='EDITORIAL_DEFERRED')
        before={p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.cfg.update(enabled=True,slots=['07:00'],targetDailyReels=8)
        with patch.object(C,'settings',return_value=self.cfg):out=C.status()
        self.assertEqual(out['productionReadiness']['artistFocus']['artist'],'The Beatles')
        self.assertEqual(out['productionReadiness']['eligibleReadyCount'],1);self.assertEqual(out['editorialDeferredCount'],1)
        self.assertEqual(before,{p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()});self.assertEqual(self.notices,[])


if __name__=='__main__':unittest.main()
