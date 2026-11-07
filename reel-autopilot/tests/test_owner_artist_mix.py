"""Offline safety and scheduling coverage for a persistent owner artist mix."""
import importlib.util
import json
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('artist_mix_owner_fixture',BASE/'tests/test_owner_artist_focus.py')
F=importlib.util.module_from_spec(spec);spec.loader.exec_module(F)
C=F.C


class OwnerArtistMixTests(unittest.TestCase):
    setUp=F.OwnerArtistFocusTests.setUp
    ready=F.OwnerArtistFocusTests.ready
    explicit_request=F.OwnerArtistFocusTests.explicit_request
    project_run=F.OwnerArtistFocusTests.project_run

    def worker(self,prompt,*args,**kwargs):
        if 'RUN CONTEXT:\n' in prompt:
            context=json.loads(prompt.split('RUN CONTEXT:\n',1)[1])
            self.artist_override=getattr(self,'wrong_artist',None) or context['requestedArtist']
            self.last_prompt=prompt
            if context['artistFocus']['artist'] in getattr(self,'audio_blocks',set()):
                run=C.read(Path(args[0]).parent/'run.json');self.calls.append((context,args[4]))
                result={'status':'BLOCKED','provenance':{'runId':run['id']},'projectPath':'','videoPath':'',
                        'title':'','durationSeconds':0,'videoSha256':'',
                        'reason':'The exact native audio payoff requires an unavailable perception capability.',
                        'blockedReasons':['AUDIO_PERCEPTION_UNAVAILABLE: Exact selected artist audio cannot be assessed.']}
                C.write(args[0],result);return result
        return F.OwnerArtistFocusTests.worker(self,prompt,*args,**kwargs)

    def mixed(self,**changes):
        brief=self.root/'requests/queen-beatles.md'
        brief.write_text('Freddie Mercury / Queen and Beatles rotation. One selected artist per reel; preserve every normal gate.')
        brief.chmod(0o600)
        focus={'schemaVersion':2,'kind':'owner_artist_focus','authorized':True,'id':'queen-beatles',
               'artists':[{'artist':'Freddie Mercury','aliases':['Queen','Freddie Mercury / Queen']},
                          {'artist':'The Beatles','aliases':['Beatles']}],
               'selectionPolicy':'round_robin','startingArtist':'Freddie Mercury',
               'requestedAt':'2026-10-05T06:40:00Z','exactUserInstruction':'Focus on Freddie Mercury and Beatles.',
               'briefPath':str(brief),'briefSha256':C.sha(brief)}
        focus.update(changes);self.path=self.root/'state/owner-artist-focus.json';C.write(self.path,focus)
        return focus

    def test_first_run_freddie_then_beatles_without_mutating_focus_or_old_run(self):
        old,_=self.project_run('20261005T050000Z','The Beatles',status='BLOCKED')
        old['artistFocus']={'artist':'The Beatles','focusSha256':'a'*64};C.put(old)
        old_path=self.root/'runs'/old['id']/'run.json';old_bytes=old_path.read_bytes()
        self.mixed();focus_bytes=self.path.read_bytes()
        first=C.produce();self.assertEqual(first['status'],'READY')
        self.assertEqual(first['artistFocus']['artist'],'Freddie Mercury')
        self.assertEqual(first['artistFocus']['selectionReason'],'round_robin')
        self.assertIn('other artist entries describe future rotation',self.last_prompt)
        self.clock+=timedelta(seconds=1)
        second=C.produce();self.assertEqual(second['status'],'READY')
        self.assertEqual(second['artistFocus']['artist'],'The Beatles')
        self.assertEqual(second['artistFocus']['previousSelectionRunId'],first['id'])
        self.assertEqual(self.path.read_bytes(),focus_bytes);self.assertEqual(old_path.read_bytes(),old_bytes)

    def test_blocked_attempt_rotates_without_repair_reset_or_another_allowance(self):
        self.mixed();self.wrong_artist='Prince'
        first=C.produce();self.assertEqual(first['status'],'BLOCKED')
        original=(self.root/'runs'/first['id']/'run.json').read_bytes()
        self.wrong_artist=None;self.clock+=timedelta(seconds=1)
        second=C.produce();self.assertEqual(second['artistFocus']['artist'],'The Beatles')
        self.assertEqual(first['productionAttempt'],1);self.assertNotIn('repairAttempts',first)
        self.assertEqual((self.root/'runs'/first['id']/'run.json').read_bytes(),original)

    def test_queen_request_alias_binds_canonical_freddie_then_rotates_to_beatles(self):
        self.mixed();path=self.explicit_request();queue=C.read(path)
        queue['requests'][0]['artist']='Queen';C.write(path,queue)
        first=C.produce();self.assertEqual(first['status'],'READY')
        self.assertEqual(first['artistFocus']['artist'],'Freddie Mercury')
        self.assertEqual(first['artistFocus']['selectionReason'],'owner_request')
        self.assertEqual(self.calls[0][0]['requestedArtist'],'Queen')
        self.assertEqual(C.read(path)['requests'][0]['status'],'COMPLETED_READY')
        self.clock+=timedelta(seconds=1)
        second=C.produce();self.assertEqual(second['artistFocus']['artist'],'The Beatles')

    def test_request_outside_mix_held_unconsumed_and_other_allowed_artist_cannot_substitute(self):
        self.mixed();path=self.explicit_request();before=path.read_bytes()
        self.assertEqual(C.produce()['status'],'ARTIST_FOCUS_HELD')
        self.assertEqual(path.read_bytes(),before);self.assertEqual(C.runs(),[])
        path.unlink();self.wrong_artist='The Beatles'
        result=C.produce();self.assertEqual(result['status'],'BLOCKED')
        self.assertIn('exact requested artist',result['failure']);self.assertEqual(self.reviews,[])

    def test_live_scope_allows_old_bound_beatles_and_queen_without_rewriting_bindings(self):
        self.mixed()
        for number,artist in enumerate(('The Beatles','Beatles','Freddie Mercury','Queen')):
            run,_=self.project_run('20261005T05000'+str(number)+'Z',artist)
            run['artistFocus']={'artist':'The Beatles','focusSha256':'a'*64}
            saved=dict(run);self.assertIsNone(C._artist_focus_publication_hold(run));self.assertEqual(run,saved)
        run,_=self.project_run('20261005T050009Z','Prince')
        with patch.object(C,'notify'):
            self.assertEqual(C._artist_focus_publication_hold(run)['status'],'ARTIST_FOCUS_HELD')

    def test_schema_rejects_ambiguous_aliases_and_unsupported_selection_without_writes(self):
        malformed=({'artist':'Queen'}, {'startingArtist':'Prince'}, {'selectionPolicy':'random'},
                   {'schemaVersion':True}, {'artists':[]},
                   {'artists':[{'artist':'Freddie Mercury','aliases':['Queen']},{'artist':'The Beatles','aliases':['queen']}]},
                   {'artists':[{'artist':'Freddie Mercury','aliases':['Freddie Mercury']},{'artist':'The Beatles','aliases':[]}]},
                   {'artists':[{'artist':'Freddie Mercury','aliases':'Queen'},{'artist':'The Beatles','aliases':[]}]},
                   {'selectionSequence':[]}, {'selectionSequence':['Freddie Mercury','Freddie Mercury']},
                   {'selectionSequence':['Queen','The Beatles']}, {'selectionSequence':['Freddie Mercury','Prince']})
        for changes in malformed:
            with self.subTest(changes=changes):
                self.mixed(**changes);before=self.path.read_bytes()
                self.assertEqual(C.produce()['status'],'ARTIST_FOCUS_HELD');self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(C.runs(),[]);self.assertEqual(self.calls,[])

    def test_mix_keeps_producer_lock_queue_and_daily_attempt_caps(self):
        self.mixed()
        with C.lock('producer') as acquired:
            self.assertTrue(acquired);self.assertEqual(C.produce()['status'],'ALREADY_RUNNING')
        self.ready();self.ready('20261005T053000Z')
        self.assertEqual(C.produce()['status'],'QUEUE_SUFFICIENT')
        (self.root/'runs/20261005T053000Z/run.json').unlink()
        self.cfg['maximumProductionAttemptsPerDay']=1
        self.assertEqual(C.produce()['status'],'DAILY_PRODUCTION_BOUND');self.assertEqual(self.calls,[])

    def test_capability_hold_is_per_selected_artist_and_preserves_legacy_scope(self):
        self.mixed();focus,_=C._owner_artist_focus()
        freddie=C._select_owner_artist_focus(focus,None,None,[])
        beatles=C._select_owner_artist_focus(focus,{'artist':'Beatles'},None,[])
        freddie_scope=C._capability_brief_scope({'artistFocus':freddie})
        beatles_scope=C._capability_brief_scope({'artistFocus':beatles})
        self.assertNotEqual(freddie_scope['scopeSha256'],beatles_scope['scopeSha256'])
        self.assertEqual(freddie_scope['briefSha256s'],beatles_scope['briefSha256s'])
        import hashlib
        hashes=[focus['briefSha256']]
        self.assertEqual(C._capability_brief_scope({'artistFocus':{'artist':'The Beatles','briefSha256':hashes[0]}})['scopeSha256'],
                         hashlib.sha256(json.dumps(hashes,separators=(',',':')).encode()).hexdigest())
        held={'id':'20261005T050000Z','status':'BLOCKED','producerModel':self.cfg['model'],'artistFocus':freddie}
        C.write(self.root/'runs'/held['id']/'producer-result.json',{'status':'BLOCKED','blockedReasons':['AUDIO_PERCEPTION_UNAVAILABLE: Exact artist native payoff cannot be assessed.']})
        self.assertEqual(C._production_capability_guard([held],{'artistFocus':freddie},self.cfg,emit_notification=False)['status'],'PRODUCTION_CAPABILITY_HELD')
        self.assertIsNone(C._production_capability_guard([held],{'artistFocus':beatles},self.cfg,emit_notification=False))

    def test_new_reader_prefers_protected_v2_sidecar_preserving_legacy_bytes(self):
        self.mixed();candidate=self.path.read_bytes();legacy=self.path
        F.OwnerArtistFocusTests.persistent(self)
        original=legacy.read_bytes();sidecar=legacy.with_name('owner-artist-focus-v2.json')
        sidecar.write_bytes(candidate);sidecar.chmod(0o600)
        binding,_=C._owner_artist_focus()
        self.assertEqual(binding['schemaVersion'],2);self.assertEqual(binding['focusPath'],str(sidecar))
        self.assertEqual(legacy.read_bytes(),original)
        sidecar.unlink();binding,_=C._owner_artist_focus()
        self.assertEqual(binding['artist'],'The Beatles');self.assertNotIn('schemaVersion',binding)

    def test_present_invalid_or_unsafe_v2_sidecar_never_falls_back_to_legacy(self):
        F.OwnerArtistFocusTests.persistent(self)
        legacy=self.path;before=legacy.read_bytes();sidecar=legacy.with_name('owner-artist-focus-v2.json')
        for content in (b'{malformed',before):
            sidecar.write_bytes(content);sidecar.chmod(0o600)
            self.assertEqual(C.produce()['status'],'ARTIST_FOCUS_HELD')
        sidecar.unlink();sidecar.symlink_to(legacy)
        self.assertEqual(C.produce()['status'],'ARTIST_FOCUS_HELD')
        sidecar.unlink();self.mixed();sidecar.write_bytes(self.path.read_bytes());sidecar.chmod(0o666)
        self.assertEqual(C.produce()['status'],'ARTIST_FOCUS_HELD')
        self.assertEqual(C.runs(),[]);self.assertEqual(self.calls,[])

    def test_readiness_is_readonly_and_reports_next_artist_and_eligible_ready(self):
        self.mixed();self.project_run('20261005T050000Z','The Beatles')
        self.project_run('20261005T053000Z','Queen');self.project_run('20261005T054000Z','Prince')
        self.cfg.update(enabled=True,slots=['07:00'],targetDailyReels=6)
        before={p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        with patch.object(C,'settings',return_value=self.cfg):out=C.status()
        self.assertEqual(out['productionReadiness']['nextArtist'],'Freddie Mercury')
        self.assertEqual(out['productionReadiness']['eligibleReadyCount'],2)
        self.assertEqual(before,{p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_audio_held_freddie_never_stalls_subsequent_supported_beatles_cycles(self):
        self.mixed();self.audio_blocks={'Freddie Mercury'};self.cfg['producerQueueTarget']=6
        blocked=C.produce();self.assertEqual(blocked['status'],'BLOCKED')
        held_path=self.root/'runs'/blocked['id']/'run.json';held_bytes=held_path.read_bytes()
        self.assertEqual(blocked['producerCapabilityHold']['code'],'AUDIO_PERCEPTION_UNAVAILABLE')
        for turn in range(4):
            self.clock+=timedelta(seconds=1);run=C.produce()
            self.assertEqual(run['status'],'READY');self.assertEqual(run['artistFocus']['artist'],'The Beatles')
            self.assertEqual(run['productionAttempt'],1)
            if turn:
                skipped=run['artistFocus']['skippedArtists']
                self.assertEqual(skipped[0]['artist'],'Freddie Mercury')
                self.assertEqual(skipped[0]['hold']['sourceRunId'],blocked['id'])
                self.assertEqual(skipped[0]['hold']['scopeSha256'],blocked['producerCapabilityHold']['scopeSha256'])
        self.assertEqual(len(C.runs()),5);self.assertEqual(len(self.calls),5)
        self.assertEqual(held_path.read_bytes(),held_bytes)
        before={p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        out=C._production_readiness(dict(self.cfg,enabled=True),C.runs())
        self.assertEqual(out['nextArtist'],'The Beatles');self.assertEqual(out['skippedArtists'][0]['artist'],'Freddie Mercury')
        self.assertEqual(before,{p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_explicit_request_hold_never_substitutes_supported_artist(self):
        self.mixed();self.audio_blocks={'Freddie Mercury'}
        path=self.explicit_request();queue=C.read(path);queue['requests'][0]['artist']='Queen';C.write(path,queue)
        template=dict(queue['requests'][0]);blocked=C.produce();self.assertEqual(blocked['status'],'BLOCKED')
        self.clock+=timedelta(seconds=1)
        queue=C.read(path);queue['requests'].append(dict(template,id='second-explicit-queen'));C.write(path,queue)
        before=path.read_bytes();result=C.produce()
        self.assertEqual(result['status'],'PRODUCTION_CAPABILITY_HELD');self.assertEqual(path.read_bytes(),before)
        self.assertEqual(len(C.runs()),1);self.assertEqual(len(self.calls),1)
        self.assertEqual(C.runs()[0]['artistFocus']['artist'],'Freddie Mercury')

    def test_daily_focus_hold_never_substitutes_supported_artist(self):
        self.mixed();self.audio_blocks={'Freddie Mercury'}
        self.path=self.root/'state/daily-editorial-focus.json'
        F.OwnerArtistFocusTests.focus(self,artist='Queen')
        blocked=C.produce();self.assertEqual(blocked['status'],'BLOCKED');self.clock+=timedelta(seconds=1)
        before={p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        result=C.produce();self.assertEqual(result['status'],'PRODUCTION_CAPABILITY_HELD')
        self.assertEqual(len(C.runs()),1);self.assertEqual(len(self.calls),1)
        self.assertEqual(before,{p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_all_artists_held_returns_combined_actionable_hold_without_attempt(self):
        self.mixed();self.audio_blocks={'Freddie Mercury','The Beatles'}
        first=C.produce();self.assertEqual(first['status'],'BLOCKED');self.clock+=timedelta(seconds=1)
        second=C.produce();self.assertEqual(second['status'],'BLOCKED');self.clock+=timedelta(seconds=1)
        before={p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()};result=C.produce()
        self.assertEqual(result['status'],'ARTIST_MIX_CAPABILITY_HELD')
        self.assertEqual({row['artist'] for row in result['artistHolds']},{'Freddie Mercury','The Beatles'})
        self.assertFalse(result['workerStarted']);self.assertEqual(result['newProductionAttempts'],0)
        self.assertEqual(len(C.runs()),2);self.assertEqual(len(self.calls),2)
        self.assertEqual(before,{p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
        out=C._production_readiness(dict(self.cfg,enabled=True),C.runs())
        self.assertEqual(out['status'],'ARTIST_MIX_CAPABILITY_HELD');self.assertIsNone(out['nextArtist'])
        self.assertEqual(out['capabilityHold']['artistHolds'],result['artistHolds'])

    def test_weighted_sequence_reserves_two_freddie_and_four_beatles_in_six_runs(self):
        self.mixed(selectionSequence=['Freddie Mercury','The Beatles','The Beatles'])
        self.cfg['producerQueueTarget']=6;observed=[];indices=[]
        for turn in range(6):
            run=C.produce();self.assertEqual(run['status'],'READY')
            observed.append(run['artistFocus']['artist']);indices.append(run['artistFocus']['selectionSequenceIndex'])
            self.clock+=timedelta(seconds=1)
        self.assertEqual(observed,['Freddie Mercury','The Beatles','The Beatles']*2)
        self.assertEqual(indices,[0,1,2]*2)

    def test_weighted_sequence_skips_held_artist_but_keeps_supported_occurrence_index(self):
        self.mixed(selectionSequence=['Freddie Mercury','The Beatles','The Beatles'])
        self.audio_blocks={'Freddie Mercury'};self.cfg['producerQueueTarget']=6
        first=C.produce();self.assertEqual(first['status'],'BLOCKED')
        indices=[]
        for turn in range(4):
            self.clock+=timedelta(seconds=1);run=C.produce();self.assertEqual(run['status'],'READY')
            indices.append(run['artistFocus']['selectionSequenceIndex'])
            if turn==2:self.assertEqual(run['artistFocus']['skippedArtists'][0]['selectionSequenceIndex'],0)
        self.assertEqual(indices,[1,2,1,2])


if __name__=='__main__':unittest.main()
