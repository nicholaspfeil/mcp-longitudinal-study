"""analysis/survival.py against the Freireich et al. (1963) leukaemia trial.

The textbook survival-analysis dataset (Kleinbaum & Klein, *Survival
Analysis*, ch. 2): weeks in remission, 6-MP drug vs placebo, 21 patients
each. Its Kaplan-Meier values and log-rank statistic are published, so our
code has to reproduce them.
"""

from __future__ import annotations

import unittest

from analysis.survival import kaplan_meier, logrank, median_survival, survival_at

# 6-MP group: + means censored.
SIX_MP = "6 6 6 6+ 7 9+ 10 10+ 11+ 13 16 17+ 19+ 20+ 22 23 25+ 32+ 32+ 34+ 35+".split()
DRUG_T = [float(x.rstrip("+")) for x in SIX_MP]
DRUG_E = [0 if x.endswith("+") else 1 for x in SIX_MP]
PLACEBO_T = [1, 1, 2, 2, 3, 4, 4, 5, 5, 8, 8, 8, 8, 11, 11, 12, 12, 15, 17, 22, 23]
PLACEBO_E = [1] * 21


class KaplanMeier(unittest.TestCase):
    def test_published_values(self):
        rows = kaplan_meier(DRUG_T, DRUG_E)
        for t, expected in [(6, 0.857), (7, 0.807), (10, 0.753), (13, 0.690),
                            (16, 0.627), (22, 0.538), (23, 0.448)]:
            with self.subTest(t=t):
                self.assertAlmostEqual(survival_at(rows, t), expected, places=3)

    def test_flat_between_events(self):
        rows = kaplan_meier(DRUG_T, DRUG_E)
        self.assertEqual(survival_at(rows, 8.5), survival_at(rows, 7))
        self.assertEqual(survival_at(rows, 0), 1.0)

    def test_medians(self):
        self.assertEqual(median_survival(kaplan_meier(DRUG_T, DRUG_E)), 23)
        self.assertEqual(median_survival(kaplan_meier(PLACEBO_T, PLACEBO_E)), 8)

    def test_median_not_reached(self):
        # At t=9, 3 at risk, 1 fix: S = 2/3, never down to 0.5.
        self.assertIsNone(median_survival(kaplan_meier([5, 9, 12, 14], [0, 1, 0, 0])))

    def test_all_censored_means_no_drop(self):
        rows = kaplan_meier([3, 4, 5], [0, 0, 0])
        self.assertEqual(survival_at(rows, 100), 1.0)

    def test_greenwood_standard_error(self):
        # Kleinbaum & Klein: S(6) = 0.857, SE 0.076 for the 6-MP group.
        row = kaplan_meier(DRUG_T, DRUG_E)[0]
        self.assertAlmostEqual(row.std_err, 0.076, places=3)

    def test_lengths_must_match(self):
        with self.assertRaises(ValueError):
            kaplan_meier([1, 2], [1])


class LogRank(unittest.TestCase):
    def test_published_statistic(self):
        chi2, p = logrank(DRUG_T, DRUG_E, PLACEBO_T, PLACEBO_E)
        self.assertAlmostEqual(chi2, 16.79, places=1)
        self.assertLess(p, 0.001)

    def test_identical_groups_are_not_different(self):
        chi2, p = logrank(DRUG_T, DRUG_E, DRUG_T, DRUG_E)
        self.assertAlmostEqual(chi2, 0.0)
        self.assertAlmostEqual(p, 1.0)


if __name__ == "__main__":
    unittest.main()
