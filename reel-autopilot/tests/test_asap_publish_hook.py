"""Existing-publisher integration for exact-run ASAP intents; no APIs or media."""
import importlib.util
import json
import tempfile
import types
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('asap_publish_hook_control', BASE/'scripts/control.py')
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)


@contextmanager
def acquired(_):
    yield True


class ASAPExistingPublisherTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.root = self.work/'reel-autopilot'
        (self.root/'state').mkdir(parents=True)
        self.project = self.work/'remotion-auto-test'
        (self.project/'publish').mkdir(parents=True)
        self.clock = datetime(2026,10,11,13,40,tzinfo=timezone.utc)
        self.cfg = {'enabled':True,'timezone':'America/New_York','targetDailyReels':6,
                    'minimumGapMinutes':105}
        self.run = {'id':'20261011T131020Z','status':'READY','projectPath':str(self.project),
                    'videoSha256':'a'*64,'title':'Synthetic ready reel'}
        self.path = str(self.root/'state/immediate-publication-requests'/f"{self.run['id']}.json")
        self.receipt = {'status':'PUBLISHED_VERIFIED','facebook':'https://example.invalid/fb',
                        'youtube':'https://example.invalid/yt'}
        self.upload = Mock(return_value=self.receipt)
        self.intent = Mock(return_value=(self.run['id'],self.path))
        self.binding = Mock(return_value={'overrideMinimumGapForThisRun':False,
                                         'userInstruction':'Post one now','sha256':'b'*64})
        values = {'ROOT':self.root,'WORK':self.work,'NOW':lambda:self.clock,'lock':acquired,
                  'assert_enabled':lambda:self.cfg,'runs':lambda:[self.run],
                  '_queued_owner_publication':lambda _:None,'_pending_story':lambda _:None,
                  '_queued_asap_timing':self.intent,'_owner_artist_focus':lambda:(None,None),
                  'reconcile_ledger':lambda:[], '_immediate_request':self.binding,
                  'due_slot':Mock(return_value=None),'_publication_runtime_hold':lambda _:None,
                  'put':lambda _:None,'write':lambda *a:None,'notify':lambda *a,**kw:None,
                  'module':lambda *a:types.SimpleNamespace(publish_project=self.upload)}
        for name,value in values.items():
            item=patch.object(C,name,value);item.start();self.addCleanup(item.stop)

    def test_ready_intent_uses_canonical_publisher_outside_slot(self):
        result=C.publish()
        self.assertEqual(result['status'],'PUBLISHED_VERIFIED')
        self.upload.assert_called_once()
        self.binding.assert_called_once_with(self.path,self.run)
        C.due_slot.assert_not_called()
        self.assertEqual(self.run['slot'],'user-immediate:'+self.run['id'])

    def test_intent_preserves_publication_gap(self):
        ledger=[{'id':'earlier','at':(self.clock-timedelta(minutes=20)).isoformat()}]
        with patch.object(C,'reconcile_ledger',return_value=ledger):result=C.publish()
        self.assertEqual(result['status'],'WAITING_FOR_GAP')
        self.assertNotIn('publishStartedAt',self.run)
        self.upload.assert_not_called()

    def test_intent_preserves_daily_cap(self):
        ledger=[{'id':str(i),'at':(self.clock-timedelta(hours=3)).isoformat()} for i in range(6)]
        with patch.object(C,'reconcile_ledger',return_value=ledger):result=C.publish()
        self.assertEqual(result['status'],'DAILY_LIMIT')
        self.upload.assert_not_called()

    def test_exact_owner_spacing_exception_is_bound_to_one_run(self):
        ledger=[{'id':'earlier','at':(self.clock-timedelta(minutes=20)).isoformat()}]
        self.binding.return_value.update(overrideMinimumGapForThisRun=True)
        with patch.object(C,'reconcile_ledger',return_value=ledger):result=C.publish()
        self.assertEqual(result['status'],'PUBLISHED_VERIFIED')
        self.upload.assert_called_once()
        audit=self.run['immediateSpacingOverride']
        self.assertEqual(audit['userInstruction'],'Post one now')
        self.assertEqual(audit['requestSha256'],'b'*64)
        self.assertEqual(audit['minimumGapMinutes'],105)
        self.assertEqual(self.cfg['minimumGapMinutes'],105)

    def test_cooldown_precedes_intent_registration(self):
        (self.root/'state/platform-hold.json').write_text(json.dumps({'until':(self.clock+timedelta(minutes=5)).isoformat()}))
        result=C.publish()
        self.assertEqual(result['status'],'PLATFORM_COOLDOWN')
        self.intent.assert_not_called()
        self.upload.assert_not_called()

    def test_explicit_immediate_argument_is_not_replaced(self):
        C.publish((self.run['id'],self.path))
        self.intent.assert_not_called()
        self.upload.assert_called_once()

    def test_no_selected_intent_keeps_ordinary_slot_behavior(self):
        self.intent.return_value=None
        result=C.publish()
        self.assertEqual(result['status'],'WAITING_FOR_SLOT')
        self.binding.assert_not_called()
        self.upload.assert_not_called()


if __name__=='__main__':unittest.main()
