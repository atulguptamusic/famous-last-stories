"""Owner daily focus through the existing coordinator, with offline workers."""
import importlib.util
import json
import tempfile
import types
import unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('daily_focus_control',BASE/'scripts/control.py')
C=importlib.util.module_from_spec(spec);spec.loader.exec_module(C)
REAL_REVIEW=C.review_project


class DailyEditorialFocusTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.work=Path(self.temp.name);self.root=self.work/'reel-autopilot'
        for name in ('runs','state','requests','production'):(self.root/name).mkdir(parents=True)
        (self.root/'production/worker-prompt.md').write_text('Offline production contract')
        (self.root/'production/reviewer-prompt.md').write_text('Offline independent review contract')
        self.path=self.root/'state/daily-editorial-focus.json'
        self.clock=datetime(2026,10,5,6,50,tzinfo=timezone.utc)
        self.cfg={'timezone':'America/New_York','producerQueueTarget':2,'minFreeDiskMB':1500,
                  'maximumProductionAttemptsPerDay':12,'maxProductionMinutes':95,'maxReviewMinutes':20,
                  'maxDiskMBPerProject':350,'model':'offline','reasoningEffort':'high',
                  'reviewModel':'offline-review','reviewReasoningEffort':'high'}
        self.calls=[];self.review_contexts=[];self.reviews=[];self.notices=[];self.artist_override=None
        for p in (patch.object(C,'ROOT',self.root),patch.object(C,'WORK',self.work),
                  patch.object(C,'NOW',lambda:self.clock),patch.object(C,'assert_enabled',lambda:self.cfg),
                  patch.object(C,'_production_resource_preflight',return_value=None),
                  patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=2*1024**3)),
                  patch.object(C,'notify',lambda *a,**k:self.notices.append((a,k))),
                  patch.object(C,'worker',side_effect=self.worker),
                  patch.object(C,'review_project',side_effect=lambda run,c:self.reviews.append(run['id']))):
            p.start();self.addCleanup(p.stop)

    def focus(self,**changes):
        brief=self.root/'requests/daily-focus-20261005.md';brief.write_text('Fresh Beatles story, exact real footage, polished approved captions.');brief.chmod(0o600)
        d={'schemaVersion':1,'kind':'owner_daily_editorial_focus','authorized':True,
           'id':'beatles-focus-20261005','artist':'The Beatles','displayTimezone':'Asia/Kolkata',
           'dateLocal':'2026-10-05','startsAt':'2026-10-04T18:30:00Z','expiresAt':'2026-10-05T18:30:00Z',
           'requestedAt':'2026-10-05T06:40:00Z','exactUserInstruction':'Focus on Beatles today with exact footage and professional captions.',
           'briefPath':str(brief),'briefSha256':C.sha(brief)}
        d.update(changes);C.write(self.path,d);self.path.chmod(0o600);return d

    def ready(self,rid='20261005T050000Z'):
        run={'id':rid,'status':'READY','createdAt':'2026-10-05T05:00:00+00:00'}
        C.put(run);p=self.root/'runs'/rid/'run.json';return p,p.read_bytes()

    def explicit_request(self):
        brief=self.root/'requests/prince-specific.md';brief.write_text('Explicit Prince story.');brief.chmod(0o600)
        request={'id':'explicit-prince','artist':'Prince','briefPath':str(brief),'briefSha256':C.sha(brief),
                 'requestedAt':'2026-10-05T06:45:00Z','exactUserInstruction':'Make this Prince story.','status':'PENDING'}
        path=self.root/'state/user-production-requests.json';C.write(path,{'schemaVersion':1,'requests':[request]})
        return path

    def worker(self,prompt,out,log,model,effort,minutes,schema=None,images=(),readonly=False):
        run=C.read(Path(out).parent/'run.json')
        if readonly:
            context=json.loads(prompt.split('\n\n',1)[1]);self.review_contexts.append(context)
            return {'status':'PASS','unresolvedIssues':[]}
        context=json.loads(prompt.split('RUN CONTEXT:\n',1)[1]) if 'RUN CONTEXT:\n' in prompt else {'repair':True}
        self.calls.append((context,minutes))
        self.assertEqual(run['productionAttempt'],1);self.assertEqual(run['productionWorkerGrantSeconds'],5700)
        with C.lock('producer') as held:self.assertFalse(held)
        binding=run.get('productionRequest') or run.get('editorialFocus')
        artist=self.artist_override or (binding['artist'] if binding else 'Queen')
        project=self.work/('remotion-auto-fixture-'+run['id']);(project/'research').mkdir(parents=True,exist_ok=True)
        C.write(project/'research/autopilot-topic.json',{'artistTerms':[artist]})
        C.write(project/'delivery.json',{'title':'Offline '+artist+' reel','sha256':'offline-export-sha'})
        for relative in C.REVIEW_ROLES.values():
            p=project/relative;p.parent.mkdir(exist_ok=True);p.write_bytes(b'offline image')
        return {'status':'READY_FOR_REVIEW','projectPath':str(project),'provenance':{'runId':run['id']}}

    def test_active_focus_binds_exact_scope_without_consuming_or_editing_input(self):
        focus=self.focus();before=self.path.read_bytes();result=C.produce()
        self.assertEqual(result['status'],'READY');binding=result['editorialFocus']
        self.assertEqual(binding['artist'],'The Beatles');self.assertEqual(binding['focusSha256'],C.sha(self.path))
        self.assertEqual(binding['focusPath'],str(self.path));self.assertEqual(binding['expiresAt'],focus['expiresAt'])
        context,minutes=self.calls[0];self.assertEqual(minutes,95)
        self.assertEqual(context['requestedArtist'],'The Beatles');self.assertEqual(context['editorialFocus'],binding)
        self.assertEqual(context['approvedProductionBrief'],Path(focus['briefPath']).read_text())
        self.assertEqual(self.path.read_bytes(),before);self.assertNotIn('productionRequest',result)

    def test_exact_ist_day_accepts_local_offset_and_is_independent_of_scheduler_day(self):
        self.clock=datetime(2026,10,4,18,30,tzinfo=timezone.utc)
        self.focus(startsAt='2026-10-05T00:00:00+05:30',expiresAt='2026-10-06T00:00:00+05:30',requestedAt='2026-10-05T00:00:00+05:30')
        binding,_=C._daily_editorial_focus();self.assertEqual(binding['dateLocal'],'2026-10-05')
        self.assertEqual(C.date_local(self.clock,self.cfg),'2026-10-04')

    def test_expired_valid_focus_is_ignored_without_delete_or_date_carryover(self):
        self.focus();before=self.path.read_bytes();self.clock=datetime(2026,10,5,18,30,tzinfo=timezone.utc)
        self.assertEqual(C._daily_editorial_focus(),(None,None))
        result=C.produce();self.assertEqual(result['status'],'READY');self.assertNotIn('editorialFocus',result)
        self.assertNotIn('requestedArtist',self.calls[0][0]);self.assertEqual(self.path.read_bytes(),before)

    def test_expired_selection_does_not_open_missing_or_changed_historical_brief(self):
        focus=self.focus();self.clock=datetime(2026,10,5,18,30,tzinfo=timezone.utc)
        brief=Path(focus['briefPath']);brief.write_text('Changed historical brief')
        self.assertEqual(C._daily_editorial_focus(),(None,None));brief.unlink()
        self.assertEqual(C._daily_editorial_focus(),(None,None))
        result=C.produce();self.assertEqual(result['status'],'READY');self.assertNotIn('editorialFocus',result)

    def test_focus_that_expires_before_reservation_is_not_bound_to_new_run(self):
        self.focus();original=C._daily_editorial_focus
        def crossing_midnight():
            value=original();self.clock=datetime(2026,10,5,18,30,tzinfo=timezone.utc);return value
        with patch.object(C,'_daily_editorial_focus',side_effect=crossing_midnight):result=C.produce()
        self.assertNotIn('editorialFocus',result);self.assertNotIn('requestedArtist',self.calls[0][0])

    def test_malformed_active_focus_fails_closed_before_allocating_or_request_reservation(self):
        request=self.explicit_request();before=request.read_bytes()
        for changes in ({'schemaVersion':True},{'kind':'wrong'},{'authorized':False},
                        {'artist':' '},{'displayTimezone':'America/New_York'},
                        {'dateLocal':'2026-10-05T00:00:00'},
                        {'startsAt':'2026-10-05T00:00:00Z'},{'expiresAt':'2026-10-06T00:00:00Z'},
                        {'requestedAt':'2026-10-04T18:29:59Z'},{'requestedAt':'2026-10-05T18:30:00Z'},
                        {'requestedAt':'2026-10-05T06:50:01Z'},{'requestedAt':'2026-10-05T06:40:00'},
                        {'exactUserInstruction':''}):
            with self.subTest(changes=changes):
                self.focus(**changes);self.assertEqual(C.produce()['status'],'FOCUS_HELD')
                self.assertEqual(request.read_bytes(),before);self.assertEqual(C.runs(),[])
        self.assertEqual(self.calls,[])

    def test_changed_brief_hash_missing_and_oversize_focus_are_held(self):
        focus=self.focus();Path(focus['briefPath']).write_text('Changed brief')
        self.assertEqual(C.produce()['status'],'FOCUS_HELD')
        self.focus();self.path.write_bytes(b'{'*32769);self.assertEqual(C.produce()['status'],'FOCUS_HELD')
        self.focus();Path(focus['briefPath']).unlink();self.assertEqual(C.produce()['status'],'FOCUS_HELD')
        self.assertEqual(self.calls,[]);self.assertEqual(C.runs(),[])

    def test_symlink_unprotected_focus_and_unsafe_brief_are_held(self):
        focus=self.focus();real=self.path.with_name('real-focus.json');self.path.rename(real);self.path.symlink_to(real)
        self.assertEqual(C.produce()['status'],'FOCUS_HELD');self.path.unlink();self.focus();self.path.chmod(0o666)
        self.assertEqual(C.produce()['status'],'FOCUS_HELD');self.path.chmod(0o600)
        brief=Path(focus['briefPath']);real_brief=brief.with_name('real.md');brief.rename(real_brief);brief.symlink_to(real_brief)
        self.assertEqual(C.produce()['status'],'FOCUS_HELD');self.assertEqual(self.calls,[])

    def test_focus_alone_never_expands_full_queue_or_changes_ready_reels(self):
        self.focus();saved=[self.ready(),self.ready('20261005T053000Z')]
        self.assertEqual(C.produce()['status'],'QUEUE_SUFFICIENT');self.assertEqual(self.calls,[])
        for path,before in saved:self.assertEqual(path.read_bytes(),before)
        self.assertEqual(len(C.runs()),2)

    def test_focus_keeps_disk_lock_and_existing_daily_attempt_cap(self):
        self.focus();self.cfg['maximumProductionAttemptsPerDay']=1;self.ready()
        self.assertEqual(C.produce()['status'],'DAILY_PRODUCTION_BOUND')
        with patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=1)):
            self.assertEqual(C.produce()['status'],'LOW_DISK')
        with C.lock('producer') as held:
            self.assertTrue(held);self.assertEqual(C.produce()['status'],'ALREADY_RUNNING')
        self.assertEqual(self.calls,[])

    def test_explicit_request_wins_and_retains_its_existing_target_plus_one_path(self):
        self.focus();queue=self.explicit_request();saved=[self.ready(),self.ready('20261005T053000Z')]
        result=C.produce();self.assertEqual(result['status'],'READY')
        self.assertEqual(result['productionRequest']['artist'],'Prince');self.assertNotIn('editorialFocus',result)
        self.assertEqual(self.calls[0][0]['requestedArtist'],'Prince');self.assertNotIn('editorialFocus',self.calls[0][0])
        self.assertEqual(C.read(queue)['requests'][0]['status'],'COMPLETED_READY');self.assertEqual(len(C.runs()),3)
        for path,before in saved:self.assertEqual(path.read_bytes(),before)

    def test_wrong_artist_blocks_before_review_without_reset_or_replacement(self):
        self.focus();self.artist_override='Queen';result=C.produce()
        self.assertEqual(result['status'],'BLOCKED');self.assertIn('exact requested artist',result['failure'])
        self.assertEqual(self.reviews,[]);self.assertEqual(len(self.calls),1)
        self.assertEqual(result['productionAttempt'],1);self.assertNotIn('repairAttempts',result)

    def test_reserved_run_uses_bound_brief_for_review_after_expiry_and_focus_replacement(self):
        focus=self.focus()
        def delayed_review(run,c):
            self.clock=datetime(2026,10,5,18,31,tzinfo=timezone.utc)
            self.path.write_text('Next focus file may change; original run binding remains authoritative.')
            return REAL_REVIEW(run,c)
        fake_validation=types.SimpleNamespace(validate=lambda *a:{'status':'READY_TO_PUBLISH','blockedReasons':[]})
        real_module=C.module
        def review_module(name,path):
            self.assertEqual(C.ROOT,self.root)
            if name=='fls_validation':
                self.assertEqual(Path(path),self.root/'production/validate.py')
                return fake_validation
            return real_module(name,path)
        with patch.object(C,'review_project',side_effect=delayed_review),patch.object(C,'module',side_effect=review_module):
            result=C.produce()
        self.assertEqual(result['status'],'READY');context=self.review_contexts[0]
        self.assertEqual(context['editorialFocus'],result['editorialFocus'])
        self.assertEqual(context['approvedProductionBrief'],Path(focus['briefPath']).read_text())

    def test_review_brief_tampering_is_held_by_existing_review_and_repair_bounds(self):
        focus=self.focus()
        def changed_review(run,c):
            Path(focus['briefPath']).write_text('Changed after production reservation');return REAL_REVIEW(run,c)
        with patch.object(C,'review_project',side_effect=changed_review):result=C.produce()
        self.assertEqual(result['status'],'BLOCKED');self.assertIn('changed before review',result['failure'])
        self.assertEqual(result['repairAttempts'],1);self.assertEqual(len(self.calls),2)
        self.assertEqual(self.review_contexts,[])


if __name__=='__main__':unittest.main()
