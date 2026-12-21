import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from src.dashboard import collect, dashboard, render
from src.select_arcs import sha256_file
from src.run_batch import run_batch
from test_run_batch import write,row
from src.baselines import hourly,VAL_END
from src.select_arcs import START,END
from src.compare_models import FIRST_TARGET

class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=TemporaryDirectory();cls.addClassCleanup(cls.tmp.cleanup)
        root=Path(cls.tmp.name);cls.batch=root/'batch'
        tr=[row(a,t,str(10+t.hour)) for a in ('10','2') for t in hourly(START,END)]
        tr += [row('3',START),row('10',START,'40')]
        va=[row(a,t,str(10+t.hour)) for a in ('10','2','3') for t in hourly(END,VAL_END)]
        va += [row('2',FIRST_TARGET,'40')]
        write(root/'train.csv',tr);write(root/'validation.csv',va)
        run_batch(root/'train.csv',root/'validation.csv',cls.batch,'synthetic')
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.batchcopy=self.root/'batch';shutil.copytree(self.batch,self.batchcopy)
    def mutate(self,name,fn,rehash=True):
        p=self.batchcopy/name;d=json.loads(p.read_text());fn(d);p.write_text(json.dumps(d))
        if rehash:
            m=self.batchcopy/'batch_manifest.json';v=json.loads(m.read_text());v['files'][name]={'bytes':p.stat().st_size,'sha256':sha256_file(p)};m.write_text(json.dumps(v))
    def test_real_batch_dashboard(self):
        p=self.root/'dashboard.html';d=dashboard(self.batchcopy,p);h=p.read_text()
        self.assertIn('SYNTHETIC DATA — DEMONSTRATION ONLY',h);self.assertEqual(d['common'],2878)
        self.assertEqual(len(d['monthly']),10);self.assertIn('2 / 100',h);self.assertIn('2,878',h)
        self.assertIn('November not evaluated',h);self.assertIn('not reproduced',h)
        self.assertNotIn('<script',h);self.assertNotIn('https://',h)
    def test_accessible_scroll_and_meter_labels(self):
        h=render(collect(self.batchcopy))
        self.assertEqual(h.count('class="table-scroll" role="region"'),3)
        self.assertEqual(h.count('tabindex="0"'),3)
        self.assertEqual(h.count('meter aria-label="Usable coverage 2026-'),10)
        self.assertIn('aria-label="Usable coverage 2026-10"',h)
    def test_no_overwrite(self):
        p=self.root/'d.html';p.write_text('keep')
        with self.assertRaises(FileExistsError):dashboard(self.batchcopy,p)
        self.assertEqual(p.read_text(),'keep')
    def test_tampered_report_rejected(self):
        self.mutate('validation_report.json',lambda d:d.update(valid_labels=0),False)
        p=self.root/'d.html'
        with self.assertRaisesRegex(ValueError,'integrity mismatch'):dashboard(self.batchcopy,p)
        self.assertFalse(p.exists())
    def test_mixed_origin_rejected(self):
        self.mutate('validation_report.json',lambda d:d.update(input_origin='external_unverified'))
        with self.assertRaisesRegex(ValueError,'status'):collect(self.batchcopy)
    def test_false_certification_rejected(self):
        self.mutate('validation_report.json',lambda d:d.update(real_performance_certified=True))
        with self.assertRaisesRegex(ValueError,'status'):collect(self.batchcopy)
    def test_unequal_support_rejected(self):
        self.mutate('validation_report.json',lambda d:d['common_support_metrics']['ridge'].update(n=2))
        with self.assertRaisesRegex(ValueError,'different support'):collect(self.batchcopy)
    def test_impossible_quality_rejected(self):
        self.mutate('train/manifest.json',lambda d:d['quality'].update(rows=0))
        with self.assertRaisesRegex(ValueError,'Quality total mismatch'):collect(self.batchcopy)
    def test_null_scores_are_not_zero(self):
        def zero(d):
            d['common_support_n']=0
            for m in d['common_support_metrics'].values():m.update(n=0,mae_pp=None,rmse_pp=None)
        self.mutate('validation_report.json',zero)
        self.assertEqual(render(collect(self.batchcopy)).count('<td>N/A</td>'),8)
    def test_invalid_validation_dates(self):
        self.mutate('validation_report.json',lambda d:d.update(validation_end_exclusive_utc='2026-12-01T00:00:00Z'))
        with self.assertRaisesRegex(ValueError,'validation dates'):collect(self.batchcopy)
    def test_external_label(self):
        d=collect(self.batchcopy);d['origin']='external_unverified'
        self.assertIn('EXTERNAL DATA — AUTHENTICITY AND COMPLETENESS NOT VERIFIED',render(d))
    def test_november_manifest_rejected(self):
        p=self.batchcopy/'batch_manifest.json';m=json.loads(p.read_text());m['november_evaluated']=True;p.write_text(json.dumps(m))
        with self.assertRaisesRegex(ValueError,'november_evaluated'):collect(self.batchcopy)

if __name__=='__main__':unittest.main()
