import unittest
from unittest.mock import patch

from matchup_rank_trial import CHALLENGER, FROZEN, audit_body, side, trials, total_result


class RankTrialTest(unittest.TestCase):
    def test_selection_and_frozen_weights(self):
        baseline, *shifts = trials()
        self.assertEqual(baseline["weights"], FROZEN)
        self.assertEqual(len({r["weights"] for r in shifts}), 30)
        for r in shifts:
            self.assertEqual(sorted(a-b for a,b in zip(r["weights"], FROZEN)), [-5,0,0,0,0,5])
        self.assertEqual(max(shifts,key=lambda r:r["early"]["rank"])["weights"],CHALLENGER)

    def test_paired_receipt_matches_league_ranks(self):
        teams={"MIN":{"frozen":{"rank":16},"challenger":{"rank":11}},
               "MTL":{"frozen":{"rank":14},"challenger":{"rank":12}}}
        row=dict(home="MTL",away="MIN",teams=teams)
        self.assertEqual(side(row,"frozen"),"MTL")
        self.assertEqual(side(row,"challenger"),"MIN")
        self.assertEqual(audit_body(row)["state"]["challenger_home_rank"],12)

    def test_total_boundaries(self):
        self.assertEqual(total_result(6.1,6,6),"Push")
        self.assertEqual(total_result(6,6,7),"Pass")
        self.assertEqual(total_result(5.8,6.5,7),"Miss")
        self.assertEqual(total_result(7,6.5,7),"Hit")
        self.assertEqual(total_result(7,6.5,None),"Pending")
