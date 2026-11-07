"""Offline retention regressions; fixtures only, no Drive/services/real reels."""
import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import archive_runner as R
import control as C
import test_archive_runner_pressure_derivatives as fixtures


class CurrentEvidenceRetentionTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.DerivedPressureTests('test_selects_only_manifest_covered_derived_members')
        self.f.setUp();self.addCleanup(self.f.doCleanups)
        f=self.f
        for relative in ('qa/current-preflight.png','qa/unreferenced-preflight.png','research/current-contact.jpg'):
            f.write(relative,b'fixture-derived-image'*(R.DERIVED_PRESSURE_MIN_BYTES//20+20))
        C.write(f.project/'qa/crop-preflight.json',{'artifactReviews':[{'file':'qa/current-preflight.png'}]})
        C.write(f.project/'research/current-map.json',{'clauseSupport':{'contactImage':'research/current-contact.jpg'}})
        delivery=C.read(f.project/'delivery.json');delivery['qa']={'cropPreflight':'qa/crop-preflight.json'}
        C.write(f.project/'delivery.json',delivery)
        C.write(f.project/'qa/history-first/superseded-report.json',{'file':'qa/unreferenced-preflight.png'})
        self.bind_gate()

    def bind_gate(self):
        f=self.f
        self.gate={'status':'READY_TO_PUBLISH','projectPath':str(f.project),'videoSha256':f.final_sha,
            'evidenceSha256':{str(f.project/'delivery.json'):'0'*64,
                str(f.project/'research/current-map.json'):C.sha(f.project/'research/current-map.json')}}
        C.write(f.project/'qa/autopilot-gate.json',self.gate);f.reseal()

    def selected(self):return {row['path'] for row in self.f.plan()['files']}

    def test_preserves_current_gate_report_and_delivery_qa_images(self):
        selected=self.selected()
        self.assertNotIn('qa/current-preflight.png',selected)
        self.assertNotIn('research/current-contact.jpg',selected)
        self.assertIn('qa/unreferenced-preflight.png',selected)
        self.assertIn('qa/history-first/large.png',selected)

    def test_retention_plan_does_not_rewrite_gate_reports_or_manifest(self):
        paths=[self.f.project/x for x in ['qa/autopilot-gate.json','delivery.json','qa/crop-preflight.json','research/current-map.json']]+[self.f.mp]
        before={str(p):C.sha(p) for p in paths};self.selected()
        self.assertEqual({str(p):C.sha(p) for p in paths},before)

    def test_apply_retains_current_reports_and_images_while_offloading_only_other_members(self):
        f=self.f;names=['qa/current-preflight.png','research/current-contact.jpg','qa/crop-preflight.json','research/current-map.json','qa/autopilot-gate.json']
        before={name:C.sha(f.project/name) for name in names}
        result=R.release_derived_pressure(f.run,f.project,f.c,apply=True)
        self.assertEqual(result['status'],'VERIFIED_DERIVED_PRESSURE_OFFLOADED')
        self.assertEqual({name:C.sha(f.project/name) for name in names},before)
        self.assertFalse((f.project/'qa/unreferenced-preflight.png').exists())
        self.assertEqual(result['remoteUploadsStarted'],0)
        self.assertEqual(result['socialApiMutations'],0)

    def test_absolute_local_image_reference_is_also_preserved(self):
        f=self.f
        C.write(f.project/'research/current-map.json',{'image':str(f.project/'qa/unreferenced-preflight.png')})
        self.bind_gate();self.assertNotIn('qa/unreferenced-preflight.png',self.selected())

    def test_image_paths_used_as_current_json_keys_are_preserved(self):
        C.write(self.f.project/'research/current-map.json',{'qa/unreferenced-preflight.png':{'role':'current'}})
        self.bind_gate();self.assertNotIn('qa/unreferenced-preflight.png',self.selected())

    def test_semicolon_source_map_evidence_bundle_preserves_each_image(self):
        C.write(self.f.project/'research/current-map.json',{'evidence':'research/current-contact.jpg; qa/crop-preflight.json; qa/unreferenced-preflight.png'})
        self.bind_gate();selected=self.selected()
        self.assertNotIn('research/current-contact.jpg',selected)
        self.assertNotIn('qa/unreferenced-preflight.png',selected)

    def test_changed_current_report_holds_without_unlink(self):
        f=self.f;C.write(f.project/'qa/crop-preflight.json',{'artifactReviews':[]})
        with self.assertRaises(ValueError):self.selected()
        self.assertTrue((f.project/'qa/unreferenced-preflight.png').exists())

    def test_immutable_report_must_still_match_its_gate_hash(self):
        f=self.f;gate=copy.deepcopy(self.gate)
        gate['evidenceSha256'][str(f.project/'research/current-map.json')]='0'*64
        C.write(f.project/'qa/autopilot-gate.json',gate);f.reseal()
        with self.assertRaises(ValueError):self.selected()

    def test_unsafe_current_qa_report_path_holds(self):
        f=self.f;delivery=C.read(f.project/'delivery.json');delivery['qa']['cropPreflight']='../foreign.json'
        C.write(f.project/'delivery.json',delivery);f.reseal()
        with self.assertRaises(ValueError):self.selected()

    def test_missing_archive_covered_current_image_holds(self):
        C.write(self.f.project/'research/current-map.json',{'file':'qa/not-archive-covered.png'})
        self.bind_gate()
        with self.assertRaises(ValueError):self.selected()

    def test_wrong_gate_export_or_unbounded_bindings_hold(self):
        f=self.f
        for change in [{'videoSha256':'0'*64},{'evidenceSha256':{}},{'status':'BLOCKED'}]:
            C.write(f.project/'qa/autopilot-gate.json',dict(self.gate,**change));f.reseal()
            with self.subTest(change=change),self.assertRaises(ValueError):self.selected()

    def test_deep_current_report_holds_without_walking_historical_reports(self):
        value={'file':'qa/unreferenced-preflight.png'}
        for _ in range(35):value={'child':value}
        C.write(self.f.project/'research/current-map.json',value);self.bind_gate()
        with self.assertRaises(ValueError):self.selected()


    def test_unbounded_current_report_string_holds(self):
        C.write(self.f.project/'research/current-map.json',{'observations':'x'*65537})
        self.bind_gate()
        with self.assertRaises(ValueError):self.selected()


if __name__=='__main__':unittest.main()
