import copy,hashlib,importlib.util,json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace

spec=importlib.util.spec_from_file_location('pre_export_intake',Path(__file__).parents[1]/'scripts/pre_export_repair_intake_v1.py')
I=importlib.util.module_from_spec(spec);spec.loader.exec_module(I)
class NonstoryRefreshTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.p=Path(self.temp.name)
        self.old=self.p/'qa/history/repair-start-20261020T211723Z';self.old.mkdir(parents=True)
        self.C=SimpleNamespace(read=lambda p:json.loads(Path(p).read_text()),sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest())
        self.write('delivery.json',{'createdAt':'2026-10-20T21:25:12+00:00'})
    def write(self,name,value):
        p=self.p/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value));return p
    def novelty(self):
        b={'checkedAt':'2026-10-20T20:54:44+00:00','checks':[{'exactStoryMatches':[],'inventorySha256':'fixed'}]}
        old=self.old/'novelty.json';old.write_text(json.dumps(b));a=copy.deepcopy(b);a['checkedAt']='2026-10-20T21:19:33+00:00'
        return self.write('research/novelty.json',a),self.C.sha(old),a
    def test_timestamp_only_refresh_preserves_findings(self):
        p,h,_=self.novelty();self.assertFalse(I.nonstory_refresh(self.C,self.p,p,h)['renderDrivingOrStoryChange'])
    def test_changed_duplicate_finding_is_rejected(self):
        p,h,a=self.novelty();a['checks'][0]['exactStoryMatches']=['existing'];p.write_text(json.dumps(a))
        with self.assertRaisesRegex(AssertionError,'findings'):I.nonstory_refresh(self.C,self.p,p,h)
    def test_post_handoff_or_future_refresh_is_rejected(self):
        p,h,a=self.novelty();a['checkedAt']='2026-10-21T00:00:00+00:00';p.write_text(json.dumps(a))
        with self.assertRaisesRegex(AssertionError,'time'):I.nonstory_refresh(self.C,self.p,p,h)
    def test_original_snapshot_tampering_is_rejected(self):
        p,h,_=self.novelty();(self.old/'novelty.json').write_text('{}')
        with self.assertRaisesRegex(AssertionError,'snapshot'):I.nonstory_refresh(self.C,self.p,p,h)
    def compiler(self):
        b={'compilerOptions':{'strict':True,'noUnusedLocals':True},'exclude':['remotion.config.ts'],'include':['src/**/*']}
        old=self.old/'tsconfig.json';old.write_text(json.dumps(b));a=copy.deepcopy(b);a['exclude']+=['src/media-diagnostic.tsx','src/MediaDiagnostic.tsx']
        p=self.write('tsconfig.json',a);self.write('qa/render-inputs.json',{'tsconfig.json':self.C.sha(p)});self.write('qa/dependency-version-check.json',{'status':'PASS','typecheckExitCode':0})
        return p,self.C.sha(old),a
    def test_only_standalone_diagnostic_exclusions_are_allowed(self):
        p,h,_=self.compiler();I.nonstory_refresh(self.C,self.p,p,h)
    def test_compiler_option_change_is_rejected(self):
        p,h,a=self.compiler();a['compilerOptions']['strict']=False;p.write_text(json.dumps(a))
        with self.assertRaisesRegex(AssertionError,'compiler'):I.nonstory_refresh(self.C,self.p,p,h)
    def test_excluding_production_source_is_rejected(self):
        p,h,a=self.compiler();a['exclude']+=['src/Video.tsx'];p.write_text(json.dumps(a))
        with self.assertRaisesRegex(AssertionError,'two standalone'):I.nonstory_refresh(self.C,self.p,p,h)
    def test_other_source_or_render_file_change_is_rejected(self):
        p=self.write('src/Video.tsx',{})
        with self.assertRaisesRegex(AssertionError,'Frozen story'):I.nonstory_refresh(self.C,self.p,p,'old')
if __name__=='__main__':unittest.main()
