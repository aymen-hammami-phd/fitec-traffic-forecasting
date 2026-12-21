import unittest
from datetime import timedelta
from src.baselines import HOUR, WEEK, available_at, VAL_END
from src.compare_models import FIRST_TARGET
from src.replay_evaluation import replay_arc

class ReplayEvaluationTests(unittest.TestCase):
    def test_receipt_cutoff_inclusive_and_late(self):
        t=FIRST_TARGET-WEEK; issue=FIRST_TARGET-HOUR
        self.assertEqual(list(replay_arc([(t,issue,5.)],FIRST_TARGET,FIRST_TARGET+HOUR))[0][1],(5.,5.))
        self.assertEqual(list(replay_arc([(t,issue+timedelta(seconds=1),5.)],FIRST_TARGET,FIRST_TARGET+HOUR))[0][1],(None,None))
    def test_duplicate_invalidates_only_after_arrival(self):
        t=FIRST_TARGET-WEEK; issue=FIRST_TARGET-HOUR
        out=list(replay_arc([(t,issue,5.),(t,issue+HOUR,7.)],FIRST_TARGET,FIRST_TARGET+2*HOUR))
        self.assertEqual(out[0][1],(5.,5.)); self.assertEqual(out[1][1],(None,None))
    def test_invalid_duplicate_also_invalidates(self):
        t=FIRST_TARGET-WEEK; issue=FIRST_TARGET-HOUR
        self.assertEqual(list(replay_arc([(t,issue,5.),(t,issue,None)],FIRST_TARGET,FIRST_TARGET+HOUR))[0][1],(None,None))
    def test_fallback_to_older(self):
        t=FIRST_TARGET-WEEK; issue=FIRST_TARGET-HOUR
        self.assertEqual(list(replay_arc([(t-HOUR,issue,3.),(t,issue,5.),(t,issue,7.)],FIRST_TARGET,FIRST_TARGET+HOUR))[0][1],(3.,None))
    def test_premature_rejected(self):
        t=FIRST_TARGET-WEEK
        with self.assertRaises(ValueError): list(replay_arc([(t,available_at(t)-HOUR,5.)]))
    def test_november_rejected(self):
        with self.assertRaises(ValueError): list(replay_arc([(VAL_END,available_at(VAL_END),5.)]))
        with self.assertRaises(ValueError): list(replay_arc([],VAL_END,VAL_END+HOUR))
