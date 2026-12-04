"""Exercise the frozen NX and corrected NX beam with distinct multi-window states."""
from types import SimpleNamespace
from pathlib import Path
import json
import unittest

import numpy as np
import campaign
from adapter import CorrectedPlanner, bind, traced_beam, TRACE

class PrefixFields(unittest.TestCase):
    def test_cross_window_semantics_and_frozen_failure(self):
        identity = np.eye(6)
        planner = SimpleNamespace(counts=((1,0),(2,0),(3,0)), initial=np.full(6,70.), limit=80.,
            proposals={
                (1,0): [((408,614.4,0,0), 3., .27, identity, np.array([11.,0,0,0,0,0]), None)],
                (2,0): [((408,614.4,1,0), 5., .91, identity, np.array([2.,0,0,0,0,0]), None)],
                (3,0): [((408,614.4,1,0), 8., .42, identity, np.array([-5.,0,0,0,0,0]), None)],
            })
        def run(guided, corrected):
            seen = []
            def observe(window, children, chosen, width, methods, saturation):
                self.assertEqual(len(children), 1)
                node = children[0]
                seen.append((node.risk, node.drain, node.energy, node.x[0], width, saturation))
            if corrected:
                got, _ = traced_beam(planner, guided, 1, observe)
                raw, _ = CorrectedPlanner.beam(planner, guided, 1, lambda: 0.)
                self.assertEqual(got[0].recipe, raw[0].recipe)
            else:
                bind(campaign.Planner.beam, (TRACE,), observe)(planner, guided, 1, lambda: 0.)
            return seen
        good = run(True, True)
        self.assertEqual(good, run(False, True))
        self.assertEqual([row[:4] for row in good],
            [(1.,.27,3.,81.),(3.,.91,8.,83.),(3.,.91,16.,78.)])
        self.assertEqual([row[5] for row in good], [0.,1.,1.])
        self.assertEqual([row[4] for row in good], [
            campaign.RULE["beam_start"], campaign.RULE["beam_start"]+7, campaign.RULE["beam_start"]+8])
        bad = run(True, False)
        self.assertEqual([row[:4] for row in bad],
            [(.27,1.,3.,81.),(1.,3.,8.,83.),(3.,1.,16.,78.)])
        self.assertEqual([row[5] for row in bad], [1.,1.,1.])
        out = Path(__file__).resolve().parent / "results"
        out.mkdir(exist_ok=True)
        receipt = dict(columns=["risk","drain","energy","temperature","width","saturation"],
                       corrected=good,frozen=bad)
        (out / "nx_unit_evidence.json").write_text(json.dumps(receipt, indent=2) + "\n",
                                                   encoding="utf8", newline="\n")

if __name__ == "__main__":
    result = unittest.main(argv=["test_fields"], exit=False).result
    if not result.wasSuccessful():
        raise SystemExit(1)
