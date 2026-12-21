import unittest
from src.baselines import HOUR,WEEK,VAL_END,available_at
from src.compare_models import FIRST_TARGET,examples
from src.delay_sensitivity import delayed_features

class DelaySensitivityTests(unittest.TestCase):
    def test_zero_delay_matches_frozen_features(self):
        t=FIRST_TARGET; s={t-WEEK:4.,t-72*HOUR:8.,t:20.}
        self.assertEqual(list(delayed_features(s,0,t,t+HOUR))[0][1],list(examples(s,t,t+HOUR))[0][1])
    def test_delayed_latest_falls_back(self):
        t=FIRST_TARGET; latest=t-48*HOUR; s={t-WEEK:4.,latest:8.}
        self.assertLessEqual(available_at(latest),t-HOUR)
        self.assertGreater(available_at(latest)+24*HOUR,t-HOUR)
        self.assertEqual(list(delayed_features(s,0,t,t+HOUR))[0][1][0],8.)
        self.assertEqual(list(delayed_features(s,24,t,t+HOUR))[0][1][0],4.)
    def test_no_weekly_no_features(self):
        t=FIRST_TARGET
        self.assertIsNone(list(delayed_features({t-72*HOUR:5.},0,t,t+HOUR))[0][1])
    def test_november_rejected(self):
        with self.assertRaises(ValueError): list(delayed_features({VAL_END:5.},0))
        with self.assertRaises(ValueError): list(delayed_features({},0,VAL_END,VAL_END+HOUR))
    def test_unregistered_delay_rejected(self):
        with self.assertRaises(ValueError): list(delayed_features({},-1))
