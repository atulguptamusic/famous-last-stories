"""Status-only regression checks. All writes remain inside temporary fixtures."""
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent.parent
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    obj=importlib.util.module_from_spec(spec);spec.loader.exec_module(obj);return obj
control=load('status_test_controller',ROOT/'scripts/control.py')
helper=load('status_test_jordan',ROOT/'scripts/jordan-status.py')


class ReportingStatusTests(unittest.TestCase):
    def capture(self,gate,enabled=True,malformed=False):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'notifications').mkdir()
            (root/'notifications/config.json').write_text(json.dumps({'enabled':enabled}))
            if malformed:(root/'notifications/reporting-channel.json').write_text('{broken')
            elif gate is not None:(root/'notifications/reporting-channel.json').write_text(json.dumps(gate))
            settings={'enabled':True,'timezone':'America/New_York','slots':['07:00'],'targetDailyReels':8}
            rows=[{'id':'fixture','status':'READY'}]
            with patch.multiple(control,ROOT=root,WORK=root),patch.object(control,'settings',return_value=settings),patch.object(control,'runs',return_value=rows),patch.object(control.shutil,'disk_usage',return_value=SimpleNamespace(free=2*1024**3)),patch.object(control,'worker',side_effect=AssertionError('Must not start worker')),patch.object(control,'notify',side_effect=AssertionError('Must not send notification')):
                result=control.status(persist=True)
            self.assertEqual(json.loads((root/'state/status.json').read_text()),result)
            self.assertEqual(result['readyCount'],1)
            self.assertEqual(result['runs'],rows)
            self.assertEqual(result['facebookPublicationMode'],'immediate only; no platform schedules')
            return result

    def test_closed_missing_and_malformed_gate_keep_codex(self):
        for gate in [None,{}, {'primary':'jordan','jordanDeliveryEnabled':False}, {'primary':'jordan','jordanDeliveryEnabled':True,'confirmedScheduleIds':[],'verifiedAt':None}]:
            with self.subTest(gate=gate):
                result=self.capture(gate)
                self.assertEqual(result['notificationRouting']['effectivePrimary'],'codex')
                self.assertTrue(result['notificationRouting']['codexQueueActive'])
                self.assertEqual(helper.reporting_channel(gate or {},True)[0],'codex')
        self.assertEqual(self.capture(None,malformed=True)['notificationRouting']['effectivePrimary'],'codex')

    def test_verified_gate_reports_jordan_without_claiming_delivery(self):
        gate={'primary':'jordan','jordanDeliveryEnabled':True,'confirmedScheduleIds':['fixture'],'verifiedAt':'2026-10-03T10:51:40Z','firstRecurringDeliveryVerified':False}
        result=self.capture(gate)
        self.assertEqual(result['notificationRouting']['effectivePrimary'],'jordan')
        self.assertFalse(result['notificationRouting']['codexQueueActive'])
        self.assertFalse(result['notificationRouting']['firstRecurringDeliveryVerified'])
        self.assertIn('not delivery confirmation',result['notifications'])
        self.assertEqual(helper.reporting_channel(gate,True)[0],'jordan')

    def test_disabled_adapter_remains_disabled(self):
        gate={'primary':'jordan','jordanDeliveryEnabled':True,'confirmedScheduleIds':['fixture'],'verifiedAt':'2026-10-03T10:51:40Z'}
        result=self.capture(gate,enabled=False)
        self.assertEqual(result['notificationRouting']['effectivePrimary'],'disabled')
        self.assertFalse(result['notificationRouting']['codexQueueActive'])
        self.assertEqual(helper.reporting_channel(gate,False)[0],'disabled')


if __name__=='__main__':unittest.main()
